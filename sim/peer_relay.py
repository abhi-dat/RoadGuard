"""Deterministic in-memory blind-curve and fog-relay simulator.

These contracts simulate message behavior only. They do not use BLE, RF,
Wi-Fi, cellular services, or external APIs and do not validate hardware.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math


FOG_RELAY_TTL = timedelta(minutes=30)


def _require_aware(name: str, value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


def _require_id(name: str, value: str) -> None:
    if not value.strip():
        raise ValueError(f"{name} must not be empty")


@dataclass(frozen=True, slots=True)
class BlindCurveAlert:
    """An in-memory alert addressed to one simulated peer."""

    alert_id: str
    curve_id: str
    recipient_phone_id: str
    peer_phone_ids: tuple[str, str]
    issued_at: datetime
    message: str
    status: str = "[SIMULATED]"
    transport: str = "in-memory contract"
    ble_used: bool = False
    rf_validated: bool = False


@dataclass(frozen=True, slots=True)
class FogRelayPayload:
    """A simulated visibility payload with a strict 30-minute expiration."""

    payload_id: str
    hazard_id: str
    source_phone_id: str
    station_m: float
    visibility_m: float
    created_at: datetime
    expires_at: datetime
    status: str = "[SIMULATED]"
    relay: str = "in-memory simulator"
    network_used: bool = False


@dataclass(slots=True)
class PeerRelaySimulator:
    """Produce deterministic protocol-shaped objects without any networking."""

    _next_alert: int = field(default=1, init=False, repr=False)
    _next_payload: int = field(default=1, init=False, repr=False)
    _fog_payloads: dict[str, FogRelayPayload] = field(
        default_factory=dict, init=False, repr=False
    )

    def simulate_blind_curve_handshake(
        self,
        curve_id: str,
        phone_ids: tuple[str, str],
        issued_at: datetime,
    ) -> tuple[BlindCurveAlert, BlindCurveAlert]:
        """Return one deterministic alert per distinct simulated participant."""
        _require_id("curve_id", curve_id)
        _require_aware("issued_at", issued_at)
        if len(phone_ids) != 2 or phone_ids[0] == phone_ids[1]:
            raise ValueError("handshake requires exactly two distinct phone IDs")
        for phone_id in phone_ids:
            _require_id("phone_id", phone_id)
        alert_id = f"BLE-SIM-{self._next_alert:04d}"
        self._next_alert += 1
        message = "Simulated peer approaching a blind curve; reduce speed."
        return (
            BlindCurveAlert(
                alert_id=alert_id,
                curve_id=curve_id,
                recipient_phone_id=phone_ids[0],
                peer_phone_ids=phone_ids,
                issued_at=issued_at,
                message=message,
            ),
            BlindCurveAlert(
                alert_id=alert_id,
                curve_id=curve_id,
                recipient_phone_id=phone_ids[1],
                peer_phone_ids=phone_ids,
                issued_at=issued_at,
                message=message,
            ),
        )

    def relay_fog_payload(
        self,
        hazard_id: str,
        source_phone_id: str,
        station_m: float,
        visibility_m: float,
        created_at: datetime,
    ) -> FogRelayPayload:
        """Store a local fog payload that expires exactly 30 minutes later."""
        _require_id("hazard_id", hazard_id)
        _require_id("source_phone_id", source_phone_id)
        _require_aware("created_at", created_at)
        if not math.isfinite(station_m) or station_m < 0:
            raise ValueError("station_m must be finite and nonnegative")
        if not math.isfinite(visibility_m) or visibility_m < 0:
            raise ValueError("visibility_m must be finite and nonnegative")
        payload = FogRelayPayload(
            payload_id=f"FOG-SIM-{self._next_payload:04d}",
            hazard_id=hazard_id,
            source_phone_id=source_phone_id,
            station_m=station_m,
            visibility_m=visibility_m,
            created_at=created_at,
            expires_at=created_at + FOG_RELAY_TTL,
        )
        self._next_payload += 1
        self._fog_payloads[payload.payload_id] = payload
        return payload

    def purge_expired(self, now: datetime) -> int:
        """Delete expired payloads and return how many were removed."""
        _require_aware("now", now)
        expired_ids = [
            payload_id
            for payload_id, payload in self._fog_payloads.items()
            if now >= payload.expires_at
        ]
        for payload_id in expired_ids:
            del self._fog_payloads[payload_id]
        return len(expired_ids)

    def active_fog_payloads(self, now: datetime) -> tuple[FogRelayPayload, ...]:
        """Return current payloads in creation order; future payloads are inactive."""
        _require_aware("now", now)
        self.purge_expired(now)
        return tuple(
            payload
            for payload in self._fog_payloads.values()
            if payload.created_at <= now
        )
