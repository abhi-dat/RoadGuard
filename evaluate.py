"""Run offline regression tests and print a concise SafePace evaluation."""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
from typing import Any

from data.synthetic.ghat_generator import TracePoint, generate_ghat_trace
from engine.safe_pace import (
    DEFAULT_SCENARIOS,
    RoadSegment,
    SegmentEvaluation,
    UNSAFE_SPEED_GAP_KMH,
    evaluate_conditions,
    rank_fix_first_corridor,
    stopping_distance_sight_cap_kmh,
)
from sim.gps_noise import DEFAULT_NOISE_MEDIANS_M, simulate_gps_noise


ROOT = Path(__file__).resolve().parent


def _route_sections(
    trace: tuple[TracePoint, ...],
) -> tuple[tuple[str, float, float, float | None], ...]:
    """Return contiguous curve spans and the straight gaps between them."""
    curves: list[tuple[str, float, float, float]] = []
    for hairpin_id in dict.fromkeys(
        point.hairpin_id for point in trace if point.hairpin_id is not None
    ):
        if hairpin_id is None:
            continue
        curve_points = [point for point in trace if point.hairpin_id == hairpin_id]
        radius_m = curve_points[0].radius_m
        if radius_m is None:
            raise ValueError(f"hairpin {hairpin_id} is missing its bend radius")
        curves.append(
            (
                hairpin_id,
                curve_points[0].station_m,
                curve_points[-1].station_m,
                radius_m,
            )
        )

    sections: list[tuple[str, float, float, float | None]] = []
    cursor = trace[0].station_m
    straight_index = 1
    for hairpin_id, start_m, end_m, radius_m in curves:
        if start_m > cursor:
            sections.append((f"S{straight_index:02d}", cursor, start_m, None))
            straight_index += 1
        sections.append((hairpin_id, start_m, end_m, radius_m))
        cursor = end_m
    if trace[-1].station_m > cursor:
        sections.append((f"S{straight_index:02d}", cursor, trace[-1].station_m, None))
    return tuple(sections)


def _evaluate_route() -> dict[str, Any]:
    trace = generate_ghat_trace()
    sections = _route_sections(trace)
    total_distance_m = trace[-1].station_m - trace[0].station_m
    evaluations: list[SegmentEvaluation] = []
    unsafe_length_by_condition = {scenario.name: 0.0 for scenario in DEFAULT_SCENARIOS}

    for segment_id, start_m, end_m, radius_m in sections:
        sign_speed = 60.0
        if radius_m is None:
            for scenario in DEFAULT_SCENARIOS:
                safe_speed = sign_speed
                if scenario.sight_distance_m is not None:
                    safe_speed = min(
                        safe_speed,
                        stopping_distance_sight_cap_kmh(
                            scenario.sight_distance_m, scenario.braking_mu
                        ),
                    )
                speed_gap = sign_speed - safe_speed
                result = SegmentEvaluation(
                    segment_id=segment_id,
                    start_m=start_m,
                    end_m=end_m,
                    scenario=scenario.name,
                    sign_speed_kmh=sign_speed,
                    safe_speed_kmh=safe_speed,
                    speed_gap_kmh=speed_gap,
                    unsafe=speed_gap > UNSAFE_SPEED_GAP_KMH,
                )
                evaluations.append(result)
                if result.unsafe:
                    unsafe_length_by_condition[result.scenario] += end_m - start_m
            continue

        road_segment = RoadSegment(
            segment_id=segment_id,
            start_m=start_m,
            end_m=end_m,
            radius_m=radius_m,
            sign_speed_kmh=sign_speed,
        )
        section_results = evaluate_conditions(road_segment)
        evaluations.extend(section_results)
        for result in section_results:
            if result.unsafe:
                unsafe_length_by_condition[result.scenario] += end_m - start_m

    unsafe_percentages = {
        scenario: round(unsafe_length / total_distance_m * 100.0, 2)
        for scenario, unsafe_length in unsafe_length_by_condition.items()
    }
    ranking = rank_fix_first_corridor(evaluations)
    top_five = [
        {
            "start_m": int(cell.start_m),
            "end_m": int(cell.end_m),
            "max_speed_gap_kmh": round(cell.max_speed_gap_kmh, 2),
            "worst_segment_id": cell.worst_segment_id,
            "worst_scenario": cell.worst_scenario,
            "unsafe_segment_ids": list(cell.unsafe_segment_ids),
        }
        for cell in ranking[:5]
    ]

    noise = simulate_gps_noise(
        trace,
        target_median_errors_m=DEFAULT_NOISE_MEDIANS_M,
    )
    gps_error_rates = []
    for metrics in noise.metrics:
        total_fits = metrics.successful_fits + metrics.failed_fits
        gps_error_rates.append(
            {
                "target_median_position_error_m": metrics.target_median_error_m,
                "measured_position_error_median_m": round(
                    metrics.measured_position_error_median_m, 3
                ),
                "measured_position_error_p90_m": round(
                    metrics.measured_position_error_p90_m, 3
                ),
                "radius_error_median_m": (
                    round(metrics.radius_error_median_m, 3)
                    if metrics.radius_error_median_m is not None
                    else None
                ),
                "radius_error_p90_m": (
                    round(metrics.radius_error_p90_m, 3)
                    if metrics.radius_error_p90_m is not None
                    else None
                ),
                "failed_fit_rate_percent": round(
                    metrics.failed_fits / total_fits * 100.0, 2
                )
                if total_fits
                else 100.0,
                "successful_fits": metrics.successful_fits,
                "failed_fits": metrics.failed_fits,
            }
        )

    return {
        "route_length_m": round(total_distance_m, 2),
        "unsafe_road_percent_by_condition": unsafe_percentages,
        "top5_fix_first_100m": top_five,
        "gps_radius_error_rates": gps_error_rates,
    }


def _run_tests() -> unittest.TestResult:
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(ROOT / "tests"), pattern="test*.py"
    )
    return unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)


def _render_markdown(report: dict[str, Any]) -> str:
    tests = report["tests"]
    lines = [
        "# RoadGuard SafePace Evaluation",
        "",
        f"**Result:** {report['status']}  ",
        "",
        "| Tests | Passed | Failed | Errors | Skipped |",
        "| ---: | ---: | ---: | ---: | ---: |",
        (
            f"| {tests['total']} | {tests['passed']} | {tests['failed']} | "
            f"{tests['errors']} | {tests['skipped']} |"
        ),
        "",
        "## Unsafe road share (distance-weighted)",
        "",
        "| Condition | Unsafe road |",
        "| --- | ---: |",
    ]
    lines.extend(
        f"| {condition} | {percentage:.2f}% |"
        for condition, percentage in report["unsafe_road_percent_by_condition"].items()
    )
    lines.extend(
        [
            "",
            "## Top 5 fix-first 100 m cells",
            "",
            "| Range (m) | Max gap (km/h) | Worst segment | Condition |",
            "| --- | ---: | --- | --- |",
        ]
    )
    lines.extend(
        (
            f"| {cell['start_m']}–{cell['end_m']} | "
            f"{cell['max_speed_gap_kmh']:.2f} | {cell['worst_segment_id']} | "
            f"{cell['worst_scenario']} |"
        )
        for cell in report["top5_fix_first_100m"]
    )
    lines.extend(
        [
            "",
            "## GPS radius error",
            "",
            (
                "| Target GPS median (m) | Measured P50/P90 (m) | "
                "Radius error P50/P90 (m) | Failed fits |"
            ),
            "| ---: | ---: | ---: | ---: |",
        ]
    )
    lines.extend(
        (
            f"| {row['target_median_position_error_m']:.0f} | "
            f"{row['measured_position_error_median_m']:.3f}/"
            f"{row['measured_position_error_p90_m']:.3f} | "
            f"{row['radius_error_median_m']}/"
            f"{row['radius_error_p90_m']} | "
            f"{row['failed_fits']} ({row['failed_fit_rate_percent']:.1f}%) |"
        )
        for row in report["gps_radius_error_rates"]
    )
    if report["test_failures"]:
        lines.extend(["", "## Regression failures", ""])
        lines.extend(f"- `{failure}`" for failure in report["test_failures"])
    return "\n".join(lines)


def main() -> int:
    result = _run_tests()
    failures = [test.id() for test, _ in result.failures]
    errors = [test.id() for test, _ in result.errors]
    failed_count = len(failures) + len(errors)
    skipped_count = len(result.skipped)
    test_counts = {
        "total": result.testsRun,
        "passed": result.testsRun - failed_count - skipped_count,
        "failed": len(failures),
        "errors": len(errors),
        "skipped": skipped_count,
    }
    report = {
        **_evaluate_route(),
        "status": "PASS" if failed_count == 0 and result.testsRun > 0 else "FAIL",
        "tests": test_counts,
        "test_failures": failures + errors,
    }
    print(json.dumps(report, indent=2, allow_nan=False))
    print()
    print(_render_markdown(report))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
