"""OpenCV haze heuristic and synthetic-only calibration benchmark.

The score is an image-contrast heuristic, not a calibrated measurement of
real-world visibility. Frames are processed locally; this module makes no
network requests.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class VisibilityBucket:
    """A human-readable visibility interval assigned from a haze score."""

    label: str
    min_visibility_m: int
    max_visibility_m: int | None


VISIBILITY_BUCKETS = (
    VisibilityBucket("clear", 1000, None),
    VisibilityBucket("light fog", 500, 1000),
    VisibilityBucket("moderate fog", 200, 500),
    VisibilityBucket("dense fog", 50, 200),
    VisibilityBucket("very dense fog", 0, 50),
)


@dataclass(frozen=True, slots=True)
class FogEstimate:
    """Frame-derived contrast/haze features and their visibility bucket."""

    haze_score: float
    frame_contrast: float
    brightness: float
    saturation: float
    visibility: VisibilityBucket
    status: str = "[BUILT]"


@dataclass(frozen=True, slots=True)
class SyntheticFogBenchmarkRow:
    """One synthetic veil-strength result; never a real-camera calibration."""

    synthetic_fog_strength: float
    haze_score: float
    visibility_bucket: str
    visibility_min_m: int
    visibility_max_m: int | None


def visibility_bucket_from_haze_score(haze_score: float) -> VisibilityBucket:
    """Map a normalized heuristic score to a broad visibility range."""
    if not math.isfinite(haze_score) or not 0.0 <= haze_score <= 1.0:
        raise ValueError("haze_score must be finite and between 0 and 1")
    if haze_score < 0.20:
        return VISIBILITY_BUCKETS[0]
    if haze_score < 0.40:
        return VISIBILITY_BUCKETS[1]
    if haze_score < 0.60:
        return VISIBILITY_BUCKETS[2]
    if haze_score < 0.80:
        return VISIBILITY_BUCKETS[3]
    return VISIBILITY_BUCKETS[4]


def estimate_frame_visibility(frame_rgb: Any) -> FogEstimate:
    """Estimate a visibility bucket from a uint8 RGB or grayscale OpenCV frame.

    The blended score combines grayscale contrast, brightness, and color
    desaturation. It is a lightweight prototype heuristic and must not be
    presented as a road-certified or calibrated visibility reading.
    """
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            "OpenCV is required for frame estimation; install requirements.txt"
        ) from exc

    if not hasattr(frame_rgb, "shape") or not hasattr(frame_rgb, "dtype"):
        raise ValueError("frame must be a uint8 image array")
    if str(frame_rgb.dtype) != "uint8":
        raise ValueError("frame must use uint8 pixel values")
    if len(frame_rgb.shape) not in (2, 3):
        raise ValueError("frame must be a grayscale, RGB, or RGBA image")
    if frame_rgb.shape[0] == 0 or frame_rgb.shape[1] == 0:
        raise ValueError("frame must not be empty")
    if len(frame_rgb.shape) == 2:
        gray = frame_rgb
        saturation = 127.5
    elif len(frame_rgb.shape) == 3 and frame_rgb.shape[2] == 3:
        gray = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2GRAY)
        hsv = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2HSV)
        saturation = float(cv2.mean(hsv[:, :, 1])[0])
    elif len(frame_rgb.shape) == 3 and frame_rgb.shape[2] == 4:
        gray = cv2.cvtColor(frame_rgb, cv2.COLOR_RGBA2GRAY)
        hsv = cv2.cvtColor(frame_rgb, cv2.COLOR_RGBA2RGB)
        hsv = cv2.cvtColor(hsv, cv2.COLOR_RGB2HSV)
        saturation = float(cv2.mean(hsv[:, :, 1])[0])
    else:
        raise ValueError("frame must be a non-empty grayscale, RGB, or RGBA image")

    mean_gray, standard_deviation = cv2.meanStdDev(gray)
    brightness = float(mean_gray[0, 0]) / 255.0
    frame_contrast = min(float(standard_deviation[0, 0]) / 255.0, 1.0)
    saturation_normalized = saturation / 255.0
    low_contrast = 1.0 - min(float(standard_deviation[0, 0]) / 64.0, 1.0)
    low_saturation = 1.0 - saturation_normalized
    haze_score = min(
        max(0.65 * low_contrast + 0.20 * brightness + 0.15 * low_saturation, 0.0),
        1.0,
    )
    return FogEstimate(
        haze_score=haze_score,
        frame_contrast=frame_contrast,
        brightness=brightness,
        saturation=saturation_normalized,
        visibility=visibility_bucket_from_haze_score(haze_score),
    )


def create_synthetic_fog_frame(
    fog_strength: float,
    seed: int = 2027,
    size: tuple[int, int] = (240, 320),
) -> Any:
    """Create a deterministic synthetic RGB texture with a white haze veil."""
    if not math.isfinite(fog_strength) or not 0.0 <= fog_strength <= 1.0:
        raise ValueError("fog_strength must be finite and between 0 and 1")
    height, width = size
    if height <= 0 or width <= 0:
        raise ValueError("synthetic frame dimensions must be positive")
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError(
            "NumPy and OpenCV are required for the synthetic benchmark"
        ) from exc

    rng = np.random.default_rng(seed)
    base = np.zeros((height, width, 3), dtype=np.uint8)
    cell = max(8, min(height, width) // 10)
    for row in range(0, height, cell):
        for column in range(0, width, cell):
            brightness = int(rng.integers(20, 236))
            color = (
                brightness,
                (brightness + int(rng.integers(0, 100))) % 256,
                (brightness + int(rng.integers(0, 160))) % 256,
            )
            cv2.rectangle(
                base,
                (column, row),
                (min(column + cell - 1, width - 1), min(row + cell - 1, height - 1)),
                color,
                thickness=-1,
            )
    veil = np.full_like(base, 235)
    return cv2.addWeighted(base, 1.0 - fog_strength, veil, fog_strength, 0.0)


def run_synthetic_fog_benchmark(
    fog_strengths: Iterable[float] = (0.0, 0.25, 0.50, 0.75, 1.0),
    seed: int = 2027,
) -> tuple[SyntheticFogBenchmarkRow, ...]:
    """Measure heuristic response on generated textures only."""
    results = []
    for strength in fog_strengths:
        frame = create_synthetic_fog_frame(strength, seed=seed)
        estimate = estimate_frame_visibility(frame)
        results.append(
            SyntheticFogBenchmarkRow(
                synthetic_fog_strength=strength,
                haze_score=estimate.haze_score,
                visibility_bucket=estimate.visibility.label,
                visibility_min_m=estimate.visibility.min_visibility_m,
                visibility_max_m=estimate.visibility.max_visibility_m,
            )
        )
    return tuple(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help="optional JSON output path; generated data is synthetic calibration only",
    )
    args = parser.parse_args()
    rows = run_synthetic_fog_benchmark()
    report = {
        "status": "[SIMULATED]",
        "calibration_only": True,
        "synthetic_only": True,
        "real_world_calibrated": False,
        "external_api": False,
        "benchmark": [asdict(row) for row in rows],
    }
    rendered = json.dumps(report, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print("SYNTHETIC-ONLY CALIBRATION — not validated on real roads or camera footage")
    print(rendered)


if __name__ == "__main__":
    main()
