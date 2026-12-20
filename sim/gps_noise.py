"""Deterministic GPS-noise injection and unfiltered bend-radius error reports."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from typing import Iterable, Sequence

from data.synthetic.ghat_generator import (
    DEFAULT_OUTPUT_DIR,
    TracePoint,
    generate_ghat_trace,
)


DEFAULT_NOISE_MEDIANS_M = (0.0, 1.0, 2.0, 3.0)
DEFAULT_SEED = 2027


@dataclass(frozen=True, slots=True)
class NoisyTracePoint:
    """A synthetic GPS sample and its unhidden positional perturbation."""

    target_median_error_m: float
    station_m: float
    original_x_m: float
    original_y_m: float
    noisy_x_m: float
    noisy_y_m: float
    position_error_m: float
    hairpin_id: str | None
    true_radius_m: float | None
    safe_speed_kmh: float


@dataclass(frozen=True, slots=True)
class HairpinRadiusError:
    """Radius fit for one hairpin at one noise level, including failed fits."""

    target_median_error_m: float
    hairpin_id: str
    true_radius_m: float
    estimated_radius_m: float | None
    absolute_error_m: float | None
    fit_status: str


@dataclass(frozen=True, slots=True)
class NoiseLevelMetrics:
    """Measured position-noise and bend-radius error for one noise level."""

    target_median_error_m: float
    measured_position_error_median_m: float
    measured_position_error_p90_m: float
    radius_error_median_m: float | None
    radius_error_p90_m: float | None
    successful_fits: int
    failed_fits: int


@dataclass(frozen=True, slots=True)
class NoiseSimulation:
    """Full summary plus every per-hairpin estimate and perturbed GPS sample."""

    seed: int
    metrics: tuple[NoiseLevelMetrics, ...]
    radius_errors: tuple[HairpinRadiusError, ...]
    samples: tuple[NoisyTracePoint, ...]


def _validate_nonnegative(name: str, value: float) -> None:
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and nonnegative")


def _percentile(values: Sequence[float], percentile: float) -> float | None:
    """Linearly interpolated percentile on the complete, untrimmed sample."""
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def inject_gps_noise(
    points: Iterable[TracePoint],
    target_median_error_m: float,
    seed: int = DEFAULT_SEED,
) -> tuple[NoisyTracePoint, ...]:
    """Add isotropic Gaussian offsets with the requested radial median error.

    Independent east/north offsets are normal-distributed. Their radial error
    is Rayleigh-distributed; sigma is chosen so its theoretical median equals
    ``target_median_error_m``. No clipping, smoothing, or outlier rejection is
    applied.
    """
    _validate_nonnegative("target_median_error_m", target_median_error_m)
    rng = random.Random(seed)
    sigma = target_median_error_m / math.sqrt(2 * math.log(2))
    noisy: list[NoisyTracePoint] = []
    for point in points:
        if target_median_error_m == 0:
            dx = dy = 0.0
        else:
            dx = rng.gauss(0.0, sigma)
            dy = rng.gauss(0.0, sigma)
        noisy_x = point.x_m + dx
        noisy_y = point.y_m + dy
        noisy.append(
            NoisyTracePoint(
                target_median_error_m=target_median_error_m,
                station_m=point.station_m,
                original_x_m=point.x_m,
                original_y_m=point.y_m,
                noisy_x_m=noisy_x,
                noisy_y_m=noisy_y,
                position_error_m=math.hypot(dx, dy),
                hairpin_id=point.hairpin_id,
                true_radius_m=point.radius_m,
                safe_speed_kmh=point.safe_speed_kmh,
            )
        )
    return tuple(noisy)


def fit_circle_radius_m(coordinates: Sequence[tuple[float, float]]) -> float | None:
    """Fit an unweighted algebraic circle; return ``None`` for singular fits.

    All points are retained. The centered normal-equation fit is intentionally
    simple and deterministic; it is not a robust estimator and does not mask
    errors caused by noisy or pathological coordinates.
    """
    if len(coordinates) < 3:
        return None
    if any(not math.isfinite(x) or not math.isfinite(y) for x, y in coordinates):
        return None
    mean_x = sum(x for x, _ in coordinates) / len(coordinates)
    mean_y = sum(y for _, y in coordinates) / len(coordinates)
    centered = [(x - mean_x, y - mean_y) for x, y in coordinates]
    xx = sum(x * x for x, _ in centered)
    xy = sum(x * y for x, y in centered)
    yy = sum(y * y for _, y in centered)
    sx = sum(x for x, _ in centered)
    sy = sum(y for _, y in centered)
    count = float(len(centered))
    squared = [x * x + y * y for x, y in centered]
    matrix = [
        [xx, xy, sx],
        [xy, yy, sy],
        [sx, sy, count],
    ]
    rhs = [
        -sum(x * value for (x, _), value in zip(centered, squared)),
        -sum(y * value for (_, y), value in zip(centered, squared)),
        -sum(squared),
    ]

    # Gaussian elimination with partial pivoting for the 3x3 normal system.
    augmented = [row + [value] for row, value in zip(matrix, rhs)]
    for column in range(3):
        pivot = max(range(column, 3), key=lambda row: abs(augmented[row][column]))
        pivot_value = augmented[pivot][column]
        scale = max(abs(value) for row in augmented for value in row[:3])
        if scale == 0 or abs(pivot_value) <= scale * 1e-12:
            return None
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(3):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * augmented[column][index]
                for index, value in enumerate(augmented[row])
            ]

    a, b, c = (augmented[row][3] for row in range(3))
    radius_squared = (a * a + b * b) / 4 - c
    if not math.isfinite(radius_squared) or radius_squared <= 0:
        return None
    return math.sqrt(radius_squared)


def _group_hairpin_points(
    points: Sequence[NoisyTracePoint],
) -> dict[str, list[NoisyTracePoint]]:
    grouped: dict[str, list[NoisyTracePoint]] = {}
    for point in points:
        if point.hairpin_id is not None:
            grouped.setdefault(point.hairpin_id, []).append(point)
    return grouped


def simulate_gps_noise(
    points: Iterable[TracePoint],
    target_median_errors_m: Iterable[float] = DEFAULT_NOISE_MEDIANS_M,
    seed: int = DEFAULT_SEED,
) -> NoiseSimulation:
    """Run reproducible noise levels and retain every raw/derived error value."""
    trace = tuple(points)
    if not trace:
        raise ValueError("at least one trace point is required")
    levels = tuple(float(level) for level in target_median_errors_m)
    if not levels:
        raise ValueError("at least one noise level is required")
    for level in levels:
        _validate_nonnegative("target median GPS error", level)

    metrics: list[NoiseLevelMetrics] = []
    radius_errors: list[HairpinRadiusError] = []
    samples: list[NoisyTracePoint] = []
    for level in levels:
        noisy = inject_gps_noise(trace, level, seed=seed)
        samples.extend(noisy)
        position_errors = [point.position_error_m for point in noisy]
        level_radius_errors: list[float] = []
        successful_fits = failed_fits = 0
        for hairpin_id, hairpin_points in sorted(_group_hairpin_points(noisy).items()):
            true_radius = hairpin_points[0].true_radius_m
            if true_radius is None:
                continue
            estimate = fit_circle_radius_m(
                [(point.noisy_x_m, point.noisy_y_m) for point in hairpin_points]
            )
            if estimate is None:
                failed_fits += 1
                radius_errors.append(
                    HairpinRadiusError(
                        target_median_error_m=level,
                        hairpin_id=hairpin_id,
                        true_radius_m=true_radius,
                        estimated_radius_m=None,
                        absolute_error_m=None,
                        fit_status="failed",
                    )
                )
            else:
                error = abs(estimate - true_radius)
                successful_fits += 1
                level_radius_errors.append(error)
                radius_errors.append(
                    HairpinRadiusError(
                        target_median_error_m=level,
                        hairpin_id=hairpin_id,
                        true_radius_m=true_radius,
                        estimated_radius_m=estimate,
                        absolute_error_m=error,
                        fit_status="ok",
                    )
                )
        metrics.append(
            NoiseLevelMetrics(
                target_median_error_m=level,
                measured_position_error_median_m=median(position_errors),
                measured_position_error_p90_m=_percentile(position_errors, 0.90) or 0.0,
                radius_error_median_m=median(level_radius_errors)
                if level_radius_errors
                else None,
                radius_error_p90_m=_percentile(level_radius_errors, 0.90),
                successful_fits=successful_fits,
                failed_fits=failed_fits,
            )
        )
    return NoiseSimulation(
        seed=seed,
        metrics=tuple(metrics),
        radius_errors=tuple(radius_errors),
        samples=tuple(samples),
    )


def write_noise_outputs(
    simulation: NoiseSimulation, output_dir: str | Path = DEFAULT_OUTPUT_DIR
) -> tuple[Path, Path, Path, Path]:
    """Write summary JSON, summary CSV, per-hairpin errors, and raw GPS offsets."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    summary_csv = destination / "gps_noise_metrics.csv"
    error_csv = destination / "gps_noise_radius_errors.csv"
    sample_csv = destination / "gps_noise_samples.csv"
    summary_json = destination / "gps_noise_metrics.json"

    def write_csv(path: Path, rows: Iterable[dict[str, object]]) -> None:
        records = tuple(
            {"status": "[SIMULATED]", "synthetic": True, **row} for row in rows
        )
        if not records:
            path.write_text("", encoding="utf-8")
            return
        with path.open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(
                csv_file, fieldnames=tuple(records[0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(records)

    write_csv(summary_csv, (asdict(item) for item in simulation.metrics))
    write_csv(error_csv, (asdict(item) for item in simulation.radius_errors))
    write_csv(sample_csv, (asdict(item) for item in simulation.samples))
    payload = {
        "metadata": {
            "status": "[SIMULATED]",
            "synthetic": True,
            "seed": simulation.seed,
            "noise_model": (
                "independent isotropic Gaussian offsets; no clipping or smoothing"
            ),
            "noise_level_meaning": "target median radial position error in metres",
            "radius_estimator": (
                "unweighted algebraic circle fit; all hairpin samples retained"
            ),
            "external_api": False,
        },
        "metrics": [asdict(item) for item in simulation.metrics],
        "hairpin_radius_errors": [asdict(item) for item in simulation.radius_errors],
    }
    summary_json.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return summary_csv, error_csv, sample_csv, summary_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    simulation = simulate_gps_noise(generate_ghat_trace(), seed=args.seed)
    for output in write_noise_outputs(simulation, args.output_dir):
        print(output)


if __name__ == "__main__":
    main()
