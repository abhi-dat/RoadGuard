"""Generate a deterministic, local-coordinate 1.7 km synthetic ghat trace."""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Iterable

from engine.safe_pace import bend_safe_speed_kmh


TOTAL_LENGTH_M = 1700.0
DEFAULT_SAMPLE_SPACING_M = 5.0
DEFAULT_SIGN_SPEED_KMH = 60.0
DEFAULT_BEND_MU = 0.25
HAIRPIN_RADII_M = (18.0, 22.0, 15.0, 25.0, 20.0, 17.0, 24.0, 19.0)
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True, slots=True)
class TracePoint:
    """One synthetic road-centerline sample in a local Cartesian frame."""

    station_m: float
    x_m: float
    y_m: float
    segment_type: str
    hairpin_id: str | None
    radius_m: float | None
    sign_speed_kmh: float
    safe_speed_kmh: float


def _interpolate_straight(
    x_m: float, y_m: float, heading_rad: float, distance_m: float
) -> tuple[float, float]:
    return (
        x_m + math.cos(heading_rad) * distance_m,
        y_m + math.sin(heading_rad) * distance_m,
    )


def _validate_positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and greater than zero")


def _csv_value(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.6f}"
    return value


def generate_ghat_trace(
    total_length_m: float = TOTAL_LENGTH_M,
    sample_spacing_m: float = DEFAULT_SAMPLE_SPACING_M,
    hairpin_radii_m: Iterable[float] = HAIRPIN_RADII_M,
    sign_speed_kmh: float = DEFAULT_SIGN_SPEED_KMH,
    bend_mu: float = DEFAULT_BEND_MU,
) -> tuple[TracePoint, ...]:
    """Build straight links and alternating 180-degree hairpins.

    The route is synthetic, un-georeferenced, exactly ``total_length_m`` long,
    and sampled at no more than ``sample_spacing_m`` between adjacent points.
    """
    _validate_positive("total_length_m", total_length_m)
    _validate_positive("sample_spacing_m", sample_spacing_m)
    _validate_positive("sign_speed_kmh", sign_speed_kmh)
    _validate_positive("bend_mu", bend_mu)
    radii = tuple(float(radius) for radius in hairpin_radii_m)
    if not radii:
        raise ValueError("at least one hairpin radius is required")
    for radius in radii:
        _validate_positive("hairpin radius", radius)
    arc_length_m = sum(math.pi * radius for radius in radii)
    if arc_length_m >= total_length_m:
        raise ValueError("hairpins must leave positive length for straight links")

    straight_length_m = (total_length_m - arc_length_m) / (len(radii) + 1)
    points: list[TracePoint] = [
        TracePoint(
            station_m=0.0,
            x_m=0.0,
            y_m=0.0,
            segment_type="straight",
            hairpin_id=None,
            radius_m=None,
            sign_speed_kmh=sign_speed_kmh,
            safe_speed_kmh=sign_speed_kmh,
        )
    ]
    x_m = y_m = heading_rad = station_m = 0.0

    def append_straight(distance_m: float) -> None:
        nonlocal x_m, y_m, station_m
        steps = max(1, math.ceil(distance_m / sample_spacing_m))
        start_x, start_y, start_station = x_m, y_m, station_m
        for step in range(1, steps + 1):
            distance = distance_m * step / steps
            px, py = _interpolate_straight(
                start_x, start_y, heading_rad, distance
            )
            points.append(
                TracePoint(
                    station_m=start_station + distance,
                    x_m=px,
                    y_m=py,
                    segment_type="straight",
                    hairpin_id=None,
                    radius_m=None,
                    sign_speed_kmh=sign_speed_kmh,
                    safe_speed_kmh=sign_speed_kmh,
                )
            )
        x_m, y_m = _interpolate_straight(
            start_x, start_y, heading_rad, distance_m
        )
        station_m = start_station + distance_m

    for index, radius_m in enumerate(radii):
        append_straight(straight_length_m)
        hairpin_id = f"H{index + 1:02d}"
        safe_speed = min(
            sign_speed_kmh, bend_safe_speed_kmh(radius_m, bend_mu)
        )
        turn = 1.0 if index % 2 == 0 else -1.0
        center_x = x_m - turn * math.sin(heading_rad) * radius_m
        center_y = y_m + turn * math.cos(heading_rad) * radius_m
        radial_heading = heading_rad - turn * math.pi / 2
        arc_length = math.pi * radius_m
        steps = max(1, math.ceil(arc_length / sample_spacing_m))

        # Re-label the shared straight/curve boundary as part of the curve.
        points[-1] = TracePoint(
            station_m=station_m,
            x_m=x_m,
            y_m=y_m,
            segment_type="hairpin",
            hairpin_id=hairpin_id,
            radius_m=radius_m,
            sign_speed_kmh=sign_speed_kmh,
            safe_speed_kmh=safe_speed,
        )
        for step in range(1, steps + 1):
            distance = arc_length * step / steps
            angle = radial_heading + turn * distance / radius_m
            x_m = center_x + radius_m * math.cos(angle)
            y_m = center_y + radius_m * math.sin(angle)
            station_m += distance - (arc_length * (step - 1) / steps)
            points.append(
                TracePoint(
                    station_m=station_m,
                    x_m=x_m,
                    y_m=y_m,
                    segment_type="hairpin",
                    hairpin_id=hairpin_id,
                    radius_m=radius_m,
                    sign_speed_kmh=sign_speed_kmh,
                    safe_speed_kmh=safe_speed,
                )
            )
        heading_rad += turn * math.pi

    append_straight(straight_length_m)
    if not math.isclose(station_m, total_length_m, abs_tol=1e-8):
        raise ArithmeticError("generated route length did not match requested length")
    points[-1] = replace(points[-1], station_m=total_length_m)
    return tuple(points)


def write_trace_outputs(
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, Path]:
    """Write deterministic speed-profile CSV and JSON fixture files."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    trace = generate_ghat_trace()
    csv_path = destination / "ghat_trace.csv"
    json_path = destination / "ghat_trace.json"
    columns = ("status", "synthetic", *TracePoint.__dataclass_fields__)
    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for point in trace:
            row = asdict(point)
            writer.writerow(
                {
                    "status": "[SIMULATED]",
                    "synthetic": True,
                    **{key: _csv_value(value) for key, value in row.items()},
                }
            )

    payload = {
        "metadata": {
            "status": "[SIMULATED]",
            "synthetic": True,
            "coordinate_system": "local Cartesian metres; not latitude/longitude",
            "total_length_m": round(trace[-1].station_m, 6) if trace else 0.0,
            "sample_spacing_max_m": DEFAULT_SAMPLE_SPACING_M,
            "hairpin_radii_m": list(HAIRPIN_RADII_M),
            "sign_speed_kmh": DEFAULT_SIGN_SPEED_KMH,
            "safe_speed_model": "min(sign speed, sqrt(bend_mu * 9.81 * radius_m))",
            "bend_mu": DEFAULT_BEND_MU,
            "external_api": False,
        },
        "points": [
            {
                key: round(value, 6) if isinstance(value, float) else value
                for key, value in asdict(point).items()
            }
            for point in trace
        ],
    }
    json_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return csv_path, json_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="directory for ghat_trace.csv and ghat_trace.json",
    )
    args = parser.parse_args()
    for output in write_trace_outputs(args.output_dir):
        print(output)


if __name__ == "__main__":
    main()
