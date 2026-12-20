"""Tests for the verification report data shape."""

import unittest

from evaluate import _evaluate_route


class EvaluateReportTests(unittest.TestCase):
    def test_report_contains_condition_percentages_top_five_and_noise_levels(
        self,
    ) -> None:
        report = _evaluate_route()
        self.assertEqual(
            set(report["unsafe_road_percent_by_condition"]),
            {"dry", "wet", "wet+50m fog", "wet+25m dense fog"},
        )
        self.assertEqual(len(report["top5_fix_first_100m"]), 5)
        self.assertEqual(
            [
                row["target_median_position_error_m"]
                for row in report["gps_radius_error_rates"]
            ],
            [0.0, 1.0, 2.0, 3.0],
        )
        self.assertTrue(
            all(
                0.0 <= percentage <= 100.0
                for percentage in report["unsafe_road_percent_by_condition"].values()
            )
        )
        self.assertGreater(
            report["unsafe_road_percent_by_condition"]["wet+50m fog"],
            report["unsafe_road_percent_by_condition"]["wet"],
        )
        self.assertGreaterEqual(
            report["unsafe_road_percent_by_condition"]["wet+25m dense fog"],
            report["unsafe_road_percent_by_condition"]["wet+50m fog"],
        )


if __name__ == "__main__":
    unittest.main()
