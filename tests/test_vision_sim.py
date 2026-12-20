"""Local, deterministic tests for fog mapping and peer-relay contracts."""

import unittest
from datetime import datetime, timedelta, timezone

from sim.peer_relay import FOG_RELAY_TTL, PeerRelaySimulator
from vision.fog_estimator import (
    run_synthetic_fog_benchmark,
    visibility_bucket_from_haze_score,
)


class FogEstimatorTests(unittest.TestCase):
    def test_haze_score_maps_to_expected_visibility_buckets(self) -> None:
        self.assertEqual(visibility_bucket_from_haze_score(0.1).label, "clear")
        self.assertEqual(visibility_bucket_from_haze_score(0.3).label, "light fog")
        self.assertEqual(visibility_bucket_from_haze_score(0.5).label, "moderate fog")
        self.assertEqual(visibility_bucket_from_haze_score(0.7).label, "dense fog")
        self.assertEqual(
            visibility_bucket_from_haze_score(0.9).label, "very dense fog"
        )

    def test_haze_score_rejects_out_of_range_values(self) -> None:
        for value in (-0.1, 1.1, float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                visibility_bucket_from_haze_score(value)

    def test_synthetic_benchmark_is_reproducible_and_responds_to_haze(self) -> None:
        first = run_synthetic_fog_benchmark()
        second = run_synthetic_fog_benchmark()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 5)
        self.assertTrue(
            all(
                left.haze_score < right.haze_score
                for left, right in zip(first, first[1:])
            )
        )


class PeerRelayTests(unittest.TestCase):
    def test_handshake_returns_two_tagged_simulated_alerts_without_ble(self) -> None:
        simulator = PeerRelaySimulator()
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        alerts = simulator.simulate_blind_curve_handshake(
            "hairpin-1", ("phone-a", "phone-b"), now
        )
        self.assertEqual([alert.recipient_phone_id for alert in alerts], [
            "phone-a",
            "phone-b",
        ])
        self.assertTrue(all(alert.status == "[SIMULATED]" for alert in alerts))
        self.assertTrue(
            all(not alert.ble_used and not alert.rf_validated for alert in alerts)
        )
        self.assertEqual(alerts[0].alert_id, alerts[1].alert_id)

    def test_handshake_rejects_non_distinct_peers(self) -> None:
        simulator = PeerRelaySimulator()
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            simulator.simulate_blind_curve_handshake(
                "hairpin-1", ("phone-a", "phone-a"), now
            )

    def test_fog_payload_expires_at_30_minute_ttl(self) -> None:
        simulator = PeerRelaySimulator()
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        payload = simulator.relay_fog_payload(
            "fog-1", "phone-a", 120.0, 50.0, now
        )
        self.assertEqual(payload.expires_at - payload.created_at, FOG_RELAY_TTL)
        before_expiry = now + timedelta(minutes=30) - timedelta(microseconds=1)
        self.assertEqual(len(simulator.active_fog_payloads(before_expiry)), 1)
        self.assertEqual(
            simulator.active_fog_payloads(now + timedelta(minutes=30)), ()
        )
        self.assertFalse(payload.network_used)
        self.assertEqual(payload.status, "[SIMULATED]")


if __name__ == "__main__":
    unittest.main()
