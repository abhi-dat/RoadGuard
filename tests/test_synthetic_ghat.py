"""Offline tests for synthetic ghat generation and GPS-noise analysis."""

import csv
import json
import math
import tempfile
import unittest
from pathlib import Path

from data.synthetic.ghat_generator import (
    HAIRPIN_RADII_M,
    TOTAL_LENGTH_M,
    generate_ghat_trace,
    write_trace_outputs,
)
from sim.gps_noise import (
    fit_circle_radius_m,
    simulate_gps_noise,
    write_noise_outputs,
)


class GhatGeneratorTests(unittest.TestCase):
    def test_committed_fixture_is_a_tagged_offline_speed_profile(self) -> None:
        fixture_dir = Path(__file__).resolve().parents[1] / "data" / "synthetic"
        json_path = fixture_dir / "ghat_trace.json"
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        with (fixture_dir / "ghat_trace.csv").open(
            newline="", encoding="utf-8"
        ) as csv_file:
            rows = list(csv.DictReader(csv_file))
        self.assertEqual(payload["metadata"]["status"], "[SIMULATED]")
        self.assertTrue(payload["metadata"]["synthetic"])
        self.assertFalse(payload["metadata"]["external_api"])
        self.assertAlmostEqual(payload["metadata"]["total_length_m"], TOTAL_LENGTH_M)
        self.assertEqual(len(payload["points"]), len(rows))
        self.assertTrue(all(row["status"] == "[SIMULATED]" for row in rows))
        self.assertTrue(all(row["synthetic"] == "True" for row in rows))

    def test_trace_is_reproducible_1700m_and_contains_hairpins(self) -> None:
        first = generate_ghat_trace()
        second = generate_ghat_trace()
        self.assertEqual(first, second)
        self.assertAlmostEqual(first[-1].station_m, TOTAL_LENGTH_M)
        self.assertLessEqual(
            max(
                point.station_m - previous.station_m
                for previous, point in zip(first, first[1:])
            ),
            5.0,
        )
        hairpins = {
            point.hairpin_id: point.radius_m for point in first if point.hairpin_id
        }
        self.assertEqual(len(hairpins), len(HAIRPIN_RADII_M))
        self.assertTrue(all(15.0 <= radius <= 25.0 for radius in hairpins.values()))
        self.assertTrue(
            all(
                point.safe_speed_kmh < point.sign_speed_kmh
                for point in first
                if point.hairpin_id
            )
        )

    def test_trace_writers_produce_repeatable_csv_and_json(self) -> None:
        with (
            tempfile.TemporaryDirectory() as first_dir,
            tempfile.TemporaryDirectory() as second_dir,
        ):
            first_paths = write_trace_outputs(first_dir)
            second_paths = write_trace_outputs(second_dir)
            for first, second in zip(first_paths, second_paths):
                self.assertEqual(Path(first).read_bytes(), Path(second).read_bytes())

    def test_committed_gps_noise_fixture_keeps_all_levels_and_samples(self) -> None:
        fixture_dir = Path(__file__).resolve().parents[1] / "data" / "synthetic"
        report = json.loads(
            (fixture_dir / "gps_noise_metrics.json").read_text(encoding="utf-8")
        )
        with (fixture_dir / "gps_noise_samples.csv").open(
            newline="", encoding="utf-8"
        ) as sample_file:
            samples = list(csv.DictReader(sample_file))
        with (fixture_dir / "gps_noise_radius_errors.csv").open(
            newline="", encoding="utf-8"
        ) as errors_file:
            radius_errors = list(csv.DictReader(errors_file))
        self.assertEqual(report["metadata"]["status"], "[SIMULATED]")
        self.assertFalse(report["metadata"]["external_api"])
        self.assertEqual(
            [row["target_median_error_m"] for row in report["metrics"]],
            [0.0, 1.0, 2.0, 3.0],
        )
        self.assertEqual(len(samples), 4 * len(generate_ghat_trace()))
        self.assertEqual(len(radius_errors), 4 * len(HAIRPIN_RADII_M))
        self.assertTrue(all(row["status"] == "[SIMULATED]" for row in samples))
        self.assertTrue(all(row["status"] == "[SIMULATED]" for row in radius_errors))


class GpsNoiseTests(unittest.TestCase):
    def test_circle_fit_recovers_clean_hairpin_radius(self) -> None:
        points = [
            (
                12.0 + 20.0 * math.cos(math.pi * index / 20),
                -7.0 + 20.0 * math.sin(math.pi * index / 20),
            )
            for index in range(21)
        ]
        self.assertAlmostEqual(fit_circle_radius_m(points) or 0.0, 20.0, places=8)

    def test_noise_reports_keep_all_levels_and_per_hairpin_errors(self) -> None:
        trace = generate_ghat_trace()
        result = simulate_gps_noise(trace, seed=44)
        repeated = simulate_gps_noise(trace, seed=44)
        self.assertEqual(result, repeated)
        self.assertEqual(
            [metric.target_median_error_m for metric in result.metrics],
            [0.0, 1.0, 2.0, 3.0],
        )
        self.assertEqual(len(result.radius_errors), 4 * len(HAIRPIN_RADII_M))
        self.assertEqual(result.metrics[0].measured_position_error_median_m, 0.0)
        self.assertAlmostEqual(
            result.metrics[0].radius_error_median_m or 0.0, 0.0, places=8
        )
        self.assertGreater(
            result.metrics[3].measured_position_error_median_m,
            result.metrics[1].measured_position_error_median_m,
        )
        self.assertGreater(
            result.metrics[3].measured_position_error_p90_m,
            result.metrics[3].measured_position_error_median_m,
        )
        self.assertEqual(
            sum(
                metric.successful_fits + metric.failed_fits
                for metric in result.metrics
            ),
            4 * len(HAIRPIN_RADII_M),
        )
        with tempfile.TemporaryDirectory() as output_dir:
            output_paths = write_noise_outputs(result, output_dir)
            self.assertTrue(
                all(
                    path.exists() and path.stat().st_size > 0
                    for path in output_paths
                )
            )
            self.assertTrue((Path(output_dir) / "gps_noise_samples.csv").exists())


if __name__ == "__main__":
    unittest.main()
