"""Pure, offline speed and hazard-memory models for SafePace.

All speed arguments and results are in kilometres per hour. Distances are in
metres, times in seconds, and accelerations in metres per second squared.
These estimates are advisory models, not guarantees of road safety.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import floor, isfinite, sqrt
from typing import ClassVar, Iterable


GRAVITY_MPS2 = 9.81
REACTION_TIME_S = 1.5
COMFORTABLE_DECELERATION_MPS2 = 2.0
UNSAFE_SPEED_GAP_KMH = 5.0
_SPEED_GAP_EPSILON_KMH = 1e-9
CORRIDOR_WIDTH_M = 100.0


def _require_finite_positive(name: str, value: float) -> None:
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and greater than zero")


def _require_finite_nonnegative(name: str, value: float) -> None:
    if not isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and nonnegative")


def _require_aware_datetime(name: str, value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


def bend_safe_speed_kmh(radius_m: float, bend_mu: float) -> float:
    """Return friction-limited bend speed from ``sqrt(mu * g * radius)``."""
    _require_finite_positive("radius_m", radius_m)
    _require_finite_positive("bend_mu", bend_mu)
    speed_mps = sqrt(bend_mu * GRAVITY_MPS2 * radius_m)
    return speed_mps * 3.6


def stopping_distance_m(
    speed_kmh: float,
    braking_mu: float,
    reaction_time_s: float = REACTION_TIME_S,
) -> float:
    """Return reaction plus idealized friction-limited braking distance."""
    _require_finite_nonnegative("speed_kmh", speed_kmh)
    _require_finite_positive("braking_mu", braking_mu)
    _require_finite_nonnegative("reaction_time_s", reaction_time_s)
    speed_mps = speed_kmh / 3.6
    return speed_mps * reaction_time_s + speed_mps**2 / (
        2 * braking_mu * GRAVITY_MPS2
    )


def stopping_distance_sight_cap_kmh(
    sight_distance_m: float,
    braking_mu: float,
    reaction_time_s: float = REACTION_TIME_S,
) -> float:
    """Return the maximum speed whose modeled stopping distance fits sight distance.

    This solves ``v*t + v^2/(2*mu*g) <= distance`` for its nonnegative
    velocity root, then converts metres per second to kilometres per hour.
    """
    _require_finite_nonnegative("sight_distance_m", sight_distance_m)
    _require_finite_positive("braking_mu", braking_mu)
    _require_finite_nonnegative("reaction_time_s", reaction_time_s)
    deceleration_mps2 = braking_mu * GRAVITY_MPS2
    speed_mps = deceleration_mps2 * (
        sqrt(
            reaction_time_s**2
            + 2 * sight_distance_m / deceleration_mps2
        )
        - reaction_time_s
    )
    return speed_mps * 3.6


def backward_brake_aware_lookahead_m(
    approach_speed_kmh: float,
    target_speed_kmh: float,
    reaction_time_s: float = REACTION_TIME_S,
    comfortable_deceleration_mps2: float = COMFORTABLE_DECELERATION_MPS2,
) -> float:
    """Return the distance upstream of a bend where slowing must start.

    The distance accounts for reaction travel at approach speed followed by
    constant comfortable braking to the target speed. It is measured backward
    from the bend; for example, 60 km/h to 45 km/h is about 55 m with the
    specified 1.5 s reaction time and 2 m/s² comfortable deceleration.
    """
    _require_finite_nonnegative("approach_speed_kmh", approach_speed_kmh)
    _require_finite_nonnegative("target_speed_kmh", target_speed_kmh)
    _require_finite_nonnegative("reaction_time_s", reaction_time_s)
    _require_finite_positive(
        "comfortable_deceleration_mps2", comfortable_deceleration_mps2
    )
    approach_mps = approach_speed_kmh / 3.6
    target_mps = target_speed_kmh / 3.6
    if approach_mps <= target_mps:
        return 0.0
    reaction_distance_m = approach_mps * reaction_time_s
    braking_distance_m = (
        approach_mps**2 - target_mps**2
    ) / (2 * comfortable_deceleration_mps2)
    return reaction_distance_m + braking_distance_m


@dataclass(frozen=True, slots=True)
class ConditionScenario:
    """Road friction and optional available sight distance for one scenario."""

    name: str
    bend_mu: float
    braking_mu: float
    sight_distance_m: float | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("name must not be empty")
        _require_finite_positive("bend_mu", self.bend_mu)
        _require_finite_positive("braking_mu", self.braking_mu)
        if self.sight_distance_m is not None:
            _require_finite_nonnegative("sight_distance_m", self.sight_distance_m)


DEFAULT_SCENARIOS = (
    ConditionScenario("dry", bend_mu=0.40, braking_mu=0.60),
    ConditionScenario("wet", bend_mu=0.25, braking_mu=0.35),
    ConditionScenario(
        "wet+50m fog", bend_mu=0.25, braking_mu=0.35, sight_distance_m=50.0
    ),
    ConditionScenario(
        "wet+25m dense fog",
        bend_mu=0.25,
        braking_mu=0.35,
        sight_distance_m=25.0,
    ),
)


@dataclass(frozen=True, slots=True)
class RoadSegment:
    """A fixed-sign road segment with a representative bend radius."""

    segment_id: str
    start_m: float
    end_m: float
    radius_m: float
    sign_speed_kmh: float = 60.0

    def __post_init__(self) -> None:
        if not self.segment_id.strip():
            raise ValueError("segment_id must not be empty")
        _require_finite_nonnegative("start_m", self.start_m)
        _require_finite_positive("end_m", self.end_m)
        if self.end_m <= self.start_m:
            raise ValueError("end_m must be greater than start_m")
        _require_finite_positive("radius_m", self.radius_m)
        _require_finite_nonnegative("sign_speed_kmh", self.sign_speed_kmh)


@dataclass(frozen=True, slots=True)
class SegmentEvaluation:
    """Safe-speed estimate and sign-speed gap for one segment/scenario pair."""

    segment_id: str
    start_m: float
    end_m: float
    scenario: str
    sign_speed_kmh: float
    safe_speed_kmh: float
    speed_gap_kmh: float
    unsafe: bool


def evaluate_segment(
    segment: RoadSegment,
    scenario: ConditionScenario,
    unsafe_gap_kmh: float = UNSAFE_SPEED_GAP_KMH,
) -> SegmentEvaluation:
    """Evaluate bend and optional sight-distance caps for one road scenario."""
    _require_finite_nonnegative("unsafe_gap_kmh", unsafe_gap_kmh)
    safe_speed = bend_safe_speed_kmh(segment.radius_m, scenario.bend_mu)
    if scenario.sight_distance_m is not None:
        sight_cap = stopping_distance_sight_cap_kmh(
            scenario.sight_distance_m, scenario.braking_mu
        )
        safe_speed = min(safe_speed, sight_cap)
    speed_gap = segment.sign_speed_kmh - safe_speed
    return SegmentEvaluation(
        segment_id=segment.segment_id,
        start_m=segment.start_m,
        end_m=segment.end_m,
        scenario=scenario.name,
        sign_speed_kmh=segment.sign_speed_kmh,
        safe_speed_kmh=safe_speed,
        speed_gap_kmh=speed_gap,
        unsafe=speed_gap > unsafe_gap_kmh + _SPEED_GAP_EPSILON_KMH,
    )


def evaluate_conditions(
    segment: RoadSegment,
    scenarios: Iterable[ConditionScenario] = DEFAULT_SCENARIOS,
) -> tuple[SegmentEvaluation, ...]:
    """Evaluate one segment under each supplied weather/visibility scenario."""
    return tuple(evaluate_segment(segment, scenario) for scenario in scenarios)


def evaluate_corridor(
    segments: Iterable[RoadSegment],
    scenarios: Iterable[ConditionScenario] = DEFAULT_SCENARIOS,
) -> tuple[SegmentEvaluation, ...]:
    """Evaluate all segments under the supplied scenarios."""
    scenario_list = tuple(scenarios)
    return tuple(
        evaluation
        for segment in segments
        for evaluation in evaluate_conditions(segment, scenario_list)
    )


@dataclass(frozen=True, slots=True)
class CorridorRank:
    """A 100 m map cell ranked by its largest sign-minus-safe-speed gap."""

    start_m: float
    end_m: float
    max_speed_gap_kmh: float
    worst_segment_id: str
    worst_scenario: str
    unsafe_segment_ids: tuple[str, ...]


@dataclass(slots=True)
class _CorridorBucket:
    max_speed_gap_kmh: float
    worst_segment_id: str
    worst_scenario: str
    unsafe_segment_ids: list[str] = field(default_factory=list)


def rank_fix_first_corridor(
    evaluations: Iterable[SegmentEvaluation],
    corridor_width_m: float = CORRIDOR_WIDTH_M,
) -> tuple[CorridorRank, ...]:
    """Rank 100 m corridor cells by their maximum ``sign - safe`` speed gap.

    Evaluations spanning a cell boundary contribute to each cell they overlap.
    Ties are ordered by increasing corridor start distance.
    """
    _require_finite_positive("corridor_width_m", corridor_width_m)
    cells: dict[float, _CorridorBucket] = {}
    for evaluation in evaluations:
        first_cell = floor(evaluation.start_m / corridor_width_m)
        cell_start = first_cell * corridor_width_m
        while cell_start < evaluation.end_m:
            cell_end = cell_start + corridor_width_m
            if min(evaluation.end_m, cell_end) > max(evaluation.start_m, cell_start):
                bucket = cells.get(cell_start)
                if bucket is None:
                    bucket = _CorridorBucket(
                        max_speed_gap_kmh=evaluation.speed_gap_kmh,
                        worst_segment_id=evaluation.segment_id,
                        worst_scenario=evaluation.scenario,
                    )
                    cells[cell_start] = bucket
                elif evaluation.speed_gap_kmh > bucket.max_speed_gap_kmh:
                    bucket.max_speed_gap_kmh = evaluation.speed_gap_kmh
                    bucket.worst_segment_id = evaluation.segment_id
                    bucket.worst_scenario = evaluation.scenario
                if evaluation.unsafe:
                    if evaluation.segment_id not in bucket.unsafe_segment_ids:
                        bucket.unsafe_segment_ids.append(evaluation.segment_id)
            cell_start = cell_end

    ranked = (
        CorridorRank(
            start_m=start_m,
            end_m=start_m + corridor_width_m,
            max_speed_gap_kmh=bucket.max_speed_gap_kmh,
            worst_segment_id=bucket.worst_segment_id,
            worst_scenario=bucket.worst_scenario,
            unsafe_segment_ids=tuple(bucket.unsafe_segment_ids),
        )
        for start_m, bucket in cells.items()
    )
    return tuple(sorted(ranked, key=lambda cell: (-cell.max_speed_gap_kmh, cell.start_m)))


@dataclass(slots=True)
class HazardMemory:
    """In-memory distinct-reporter quorum with a seven-day report TTL.

    Callers provide timestamps explicitly so expiration is deterministic and
    does not require a clock service or network access.
    """

    QUORUM: ClassVar[int] = 2
    TTL: ClassVar[timedelta] = timedelta(days=7)
    _reports: dict[str, dict[str, datetime]] = field(
        default_factory=dict, repr=False
    )

    def report(
        self, hazard_id: str, reporter_id: str, reported_at: datetime
    ) -> None:
        """Record a reporter once; repeated reports update, but do not add votes."""
        if not hazard_id.strip():
            raise ValueError("hazard_id must not be empty")
        if not reporter_id.strip():
            raise ValueError("reporter_id must not be empty")
        _require_aware_datetime("reported_at", reported_at)
        reporters = self._reports.setdefault(hazard_id, {})
        previous = reporters.get(reporter_id)
        if previous is None or reported_at > previous:
            reporters[reporter_id] = reported_at

    def purge_expired(self, now: datetime) -> None:
        """Remove reports at or beyond their seven-day TTL."""
        _require_aware_datetime("now", now)
        for hazard_id, reporters in tuple(self._reports.items()):
            active = {
                reporter_id: reported_at
                for reporter_id, reported_at in reporters.items()
                if reported_at <= now and now - reported_at < self.TTL
            }
            if active:
                self._reports[hazard_id] = active
            else:
                del self._reports[hazard_id]

    def is_confirmed(self, hazard_id: str, now: datetime) -> bool:
        """Return whether two distinct, unexpired reporters corroborate a hazard."""
        _require_aware_datetime("now", now)
        self.purge_expired(now)
        return len(self._reports.get(hazard_id, {})) >= self.QUORUM

    def confirmed_hazards(self, now: datetime) -> tuple[str, ...]:
        """Return all currently corroborated hazards in deterministic order."""
        _require_aware_datetime("now", now)
        self.purge_expired(now)
        return tuple(
            sorted(
                hazard_id
                for hazard_id, reporters in self._reports.items()
                if len(reporters) >= self.QUORUM
            )
        )
