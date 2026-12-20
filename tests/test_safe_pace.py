"""Focused tests for the offline SafePace physics and memory models."""

import unittest
from datetime import datetime, timedelta, timezone

from engine.safe_pace import (
    DEFAULT_SCENARIOS,
    HazardMemory,
    RoadSegment,
    backward_brake_aware_lookahead_m,
    bend_safe_speed_kmh,
    evaluate_conditions,
    evaluate_corridor,
    rank_fix_first_corridor,
    stopping_distance_m,
    stopping_distance_sight_cap_kmh,
)


class SafePacePhysicsTests(unittest.TestCase):
    def test_bend_speed_and_sight_cap_use_specified_units(self) -> None:
        self.assertAlmostEqual(
            bend_safe_speed_kmh(100.0, 0.25),
            (0.25 * 9.81 * 100.0) ** 0.5 * 3.6,
        )
        cap = stopping_distance_sight_cap_kmh(50.0, 0.35)
        self.assertAlmostEqual(stopping_distance_m(cap, 0.35), 50.0)

    def test_sight_cap_handles_zero_distance_and_invalid_inputs(self) -> None:
        self.assertEqual(stopping_distance_sight_cap_kmh(0.0, 0.35), 0.0)
        with self.assertRaises(ValueError):
            stopping_distance_sight_cap_kmh(-1.0, 0.35)
        with self.assertRaises(ValueError):
            stopping_distance_sight_cap_kmh(10.0, 0.0)

    def test_backward_lookahead_includes_reaction_and_comfortable_braking(self) -> None:
        self.assertAlmostEqual(
            backward_brake_aware_lookahead_m(60.0, 45.0), 55.3819444444
        )
        self.assertEqual(backward_brake_aware_lookahead_m(40.0, 45.0), 0.0)

    def test_lookahead_ramps_up_and_rejects_negative_speed(self) -> None:
        distances = [
            backward_brake_aware_lookahead_m(speed, 30.0)
            for speed in (40.0, 50.0, 60.0)
        ]
        self.assertLess(distances[0], distances[1])
        self.assertLess(distances[1], distances[2])
        with self.assertRaises(ValueError):
            backward_brake_aware_lookahead_m(-1.0, 30.0)

    def test_conditions_cap_speed_and_flag_only_gaps_over_five(self) -> None:
        segment = RoadSegment(
            segment_id="bend-a",
            start_m=0.0,
            end_m=100.0,
            radius_m=200.0,
            sign_speed_kmh=60.0,
        )
        results = evaluate_conditions(segment)
        expected_scenarios = [
            "dry",
            "wet",
            "wet+50m fog",
            "wet+25m dense fog",
        ]
        self.assertEqual([result.scenario for result in results], expected_scenarios)
        self.assertEqual(
            [scenario.name for scenario in DEFAULT_SCENARIOS], expected_scenarios
        )
        self.assertGreater(results[1].safe_speed_kmh, results[2].safe_speed_kmh)
        self.assertGreater(results[2].safe_speed_kmh, results[3].safe_speed_kmh)
        self.assertFalse(results[0].unsafe)
        self.assertTrue(results[2].unsafe)

        exactly_five_gap = RoadSegment(
            segment_id="threshold",
            start_m=0.0,
            end_m=10.0,
            radius_m=(55.0 / 3.6) ** 2 / (0.40 * 9.81),
            sign_speed_kmh=60.0,
        )
        dry_result = evaluate_conditions(exactly_five_gap, DEFAULT_SCENARIOS[:1])[0]
        self.assertAlmostEqual(dry_result.speed_gap_kmh, 5.0)
        self.assertFalse(dry_result.unsafe)

    def test_fix_first_ranking_uses_worst_gap_per_100m_cell(self) -> None:
        segments = (
            RoadSegment("gentle", 0.0, 100.0, radius_m=100.0),
            RoadSegment("hairpin", 100.0, 200.0, radius_m=25.0),
        )
        evaluations = evaluate_corridor(segments)
        ranking = rank_fix_first_corridor(evaluations)
        self.assertEqual((ranking[0].start_m, ranking[0].end_m), (100.0, 200.0))
        self.assertEqual(ranking[0].worst_segment_id, "hairpin")
        self.assertTrue(ranking[0].unsafe_segment_ids)
        self.assertEqual(len(ranking), 2)


class HazardMemoryTests(unittest.TestCase):
    def test_quorum_requires_two_distinct_reporters(self) -> None:
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        memory = HazardMemory()
        memory.report("pothole-1", "phone-a", now)
        memory.report("pothole-1", "phone-a", now + timedelta(hours=1))
        self.assertFalse(memory.is_confirmed("pothole-1", now + timedelta(hours=1)))

        memory.report("pothole-1", "phone-b", now + timedelta(hours=1))
        self.assertTrue(memory.is_confirmed("pothole-1", now + timedelta(hours=1)))

    def test_quorum_expires_at_seven_days(self) -> None:
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        memory = HazardMemory()
        memory.report("pothole-1", "phone-a", now)
        memory.report("pothole-1", "phone-b", now)
        before_expiry = now + timedelta(days=7) - timedelta(microseconds=1)
        self.assertTrue(memory.is_confirmed("pothole-1", before_expiry))
        self.assertFalse(memory.is_confirmed("pothole-1", now + timedelta(days=7)))
        self.assertEqual(memory.confirmed_hazards(now + timedelta(days=7)), ())

    def test_hazard_memory_rejects_naive_timestamps(self) -> None:
        memory = HazardMemory()
        with self.assertRaises(ValueError):
            memory.report("hazard", "phone-a", datetime(2026, 12, 20))

    def test_physics_functions_reject_invalid_parameters(self) -> None:
        with self.assertRaises(ValueError):
            bend_safe_speed_kmh(0.0, 0.25)
        with self.assertRaises(ValueError):
            bend_safe_speed_kmh(15.0, -0.1)
        with self.assertRaises(ValueError):
            stopping_distance_m(-1.0, 0.35)
        with self.assertRaises(ValueError):
            RoadSegment("bad", 10.0, 5.0, radius_m=20.0)


if __name__ == "__main__":
    unittest.main()
