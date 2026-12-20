"""Streamlit SafePace advisor for the synthetic ghat route."""

from __future__ import annotations

import streamlit as st

from data.synthetic.ghat_generator import TracePoint, generate_ghat_trace
from engine.safe_pace import (
    DEFAULT_SCENARIOS,
    CorridorRank,
    RoadSegment,
    SegmentEvaluation,
    UNSAFE_SPEED_GAP_KMH,
    backward_brake_aware_lookahead_m,
    bend_safe_speed_kmh,
    evaluate_segment,
    rank_fix_first_corridor,
    stopping_distance_sight_cap_kmh,
)


TRACE = generate_ghat_trace()
SIGN_SPEED_KMH = TRACE[0].sign_speed_kmh
SCENARIO_LABELS = {
    "Dry": "dry",
    "Wet": "wet",
    "Wet + 50 m fog": "wet+50m fog",
    "Wet + 25 m dense fog": "wet+25m dense fog",
}
SCENARIOS_BY_NAME = {scenario.name: scenario for scenario in DEFAULT_SCENARIOS}
VOICE_PREVIEWS = {
    "English": "Sharp bend ahead. Slow down now.",
    "Malayalam": "മുന്നിൽ വളവ്. വേഗം കുറയ്ക്കുക.",
    "Hindi": "आगे तीखा मोड़ है। गति कम करें।",
    "Tamil": "முன்னால் வளைவு. வேகத்தைக் குறைக்கவும்.",
}


def _hairpin_segments() -> tuple[RoadSegment, ...]:
    segments: list[RoadSegment] = []
    seen: set[str] = set()
    for point in TRACE:
        if point.hairpin_id is None or point.hairpin_id in seen:
            continue
        seen.add(point.hairpin_id)
        points = [
            candidate
            for candidate in TRACE
            if candidate.hairpin_id == point.hairpin_id
        ]
        if point.radius_m is None:
            raise ValueError(f"{point.hairpin_id} is missing its bend radius")
        segments.append(
            RoadSegment(
                segment_id=point.hairpin_id,
                start_m=points[0].station_m,
                end_m=points[-1].station_m,
                radius_m=point.radius_m,
                sign_speed_kmh=point.sign_speed_kmh,
            )
        )
    return tuple(segments)


def _route_sections(
    trace: tuple[TracePoint, ...],
) -> tuple[tuple[str, float, float, float | None], ...]:
    sections: list[tuple[str, float, float, float | None]] = []
    cursor = trace[0].station_m
    straight_index = 1
    for hairpin in _hairpin_segments():
        if hairpin.start_m > cursor:
            sections.append(
                (f"S{straight_index:02d}", cursor, hairpin.start_m, None)
            )
            straight_index += 1
        sections.append(
            (
                hairpin.segment_id,
                hairpin.start_m,
                hairpin.end_m,
                hairpin.radius_m,
            )
        )
        cursor = hairpin.end_m
    if trace[-1].station_m > cursor:
        sections.append(
            (f"S{straight_index:02d}", cursor, trace[-1].station_m, None)
        )
    return tuple(sections)


ROUTE_SECTIONS = _route_sections(TRACE)


def _section_evaluations(scenario_name: str) -> tuple[SegmentEvaluation, ...]:
    scenario = SCENARIOS_BY_NAME[scenario_name]
    evaluations = []
    for segment_id, start_m, end_m, radius_m in ROUTE_SECTIONS:
        if radius_m is not None:
            segment = RoadSegment(
                segment_id=segment_id,
                start_m=start_m,
                end_m=end_m,
                radius_m=radius_m,
                sign_speed_kmh=SIGN_SPEED_KMH,
            )
            evaluations.append(evaluate_segment(segment, scenario))
            continue

        safe_speed = SIGN_SPEED_KMH
        if scenario.sight_distance_m is not None:
            safe_speed = min(
                safe_speed,
                stopping_distance_sight_cap_kmh(
                    scenario.sight_distance_m, scenario.braking_mu
                ),
            )
        speed_gap = SIGN_SPEED_KMH - safe_speed
        evaluations.append(
            SegmentEvaluation(
                segment_id=segment_id,
                start_m=start_m,
                end_m=end_m,
                scenario=scenario.name,
                sign_speed_kmh=SIGN_SPEED_KMH,
                safe_speed_kmh=safe_speed,
                speed_gap_kmh=speed_gap,
                unsafe=speed_gap > UNSAFE_SPEED_GAP_KMH,
            )
        )
    return tuple(evaluations)


def _svg_corridor_map(
    trace: tuple[TracePoint, ...], position_m: float, gaps: dict[str, float]
) -> str:
    width, height, padding = 820.0, 330.0, 24.0
    xs = [point.x_m for point in trace]
    ys = [point.y_m for point in trace]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    scale = min((width - 2 * padding) / span_x, (height - 2 * padding) / span_y)
    drawn_width, drawn_height = span_x * scale, span_y * scale
    offset_x = (width - drawn_width) / 2
    offset_y = (height - drawn_height) / 2

    def project(point: TracePoint) -> tuple[float, float]:
        return (
            offset_x + (point.x_m - min_x) * scale,
            height - offset_y - (point.y_m - min_y) * scale,
        )

    def color(gap_kmh: float) -> str:
        if gap_kmh > 15.0:
            return "#c62828"
        if gap_kmh > 5.0:
            return "#ef6c00"
        if gap_kmh > 0.0:
            return "#f9a825"
        return "#2e7d32"

    segments = []
    for start, end in zip(trace, trace[1:]):
        x1, y1 = project(start)
        x2, y2 = project(end)
        midpoint_m = (start.station_m + end.station_m) / 2
        section_id = next(
            (
                candidate_id
                for candidate_id, section_start, section_end, _ in ROUTE_SECTIONS
                if section_start <= midpoint_m < section_end
            ),
            None,
        )
        gap = gaps.get(section_id, 0.0) if section_id else 0.0
        segments.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" '
            f'y2="{y2:.1f}" stroke="{color(gap)}" stroke-width="5" '
            'stroke-linecap="round" />'
        )

    rider = min(trace, key=lambda point: abs(point.station_m - position_m))
    rider_x, rider_y = project(rider)
    svg = (
        f'<svg viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
        'aria-label="Synthetic local-coordinate ghat corridor map">'
        '<rect width="100%" height="100%" fill="#f7f9fc" rx="14" />'
        + "".join(segments)
        + f'<circle cx="{rider_x:.1f}" cy="{rider_y:.1f}" r="8" '
        'fill="#1565c0" stroke="white" stroke-width="3" />'
        '<text x="20" y="24" font-size="13" fill="#263238">'
        "Blue dot: scrubber position</text></svg>"
    )
    legend = (
        '<div style="display:flex;gap:14px;flex-wrap:wrap;font-size:13px;'
        'margin:8px 0 0 4px">'
        '<span style="color:#2e7d32">● ≤ 0 km/h gap</span>'
        '<span style="color:#f9a825">● 0–5 km/h</span>'
        '<span style="color:#ef6c00">● &gt;5–15 km/h</span>'
        '<span style="color:#c62828">● &gt;15 km/h</span></div>'
    )
    return svg + legend


def _top_five(scenario_name: str) -> tuple[CorridorRank, ...]:
    return rank_fix_first_corridor(_section_evaluations(scenario_name))[:5]


def main() -> None:
    st.set_page_config(page_title="RoadGuard SafePace", page_icon="🛣️", layout="wide")
    st.title("RoadGuard SafePace")
    st.caption(
        "[SIMULATED] Synthetic 1.7 km ghat trace · local-only prototype · "
        "not a live navigation or safety system."
    )

    condition_label = st.sidebar.selectbox("Road condition", tuple(SCENARIO_LABELS))
    scenario_name = SCENARIO_LABELS[condition_label]
    scenario = SCENARIOS_BY_NAME[scenario_name]
    position_m = st.sidebar.slider(
        "Rider position along synthetic ghat (m)",
        min_value=0,
        max_value=1700,
        value=0,
        step=5,
    )

    segments = _hairpin_segments()
    upcoming = next(
        (segment for segment in segments if segment.end_m >= position_m), None
    )
    if upcoming is None:
        target_speed_kmh = SIGN_SPEED_KMH
        distance_to_bend_m = None
        bend_cap_kmh = SIGN_SPEED_KMH
        sight_cap_kmh = None
        trigger = None
    else:
        bend_cap_kmh = bend_safe_speed_kmh(upcoming.radius_m, scenario.bend_mu)
        sight_cap_kmh = (
            stopping_distance_sight_cap_kmh(
                scenario.sight_distance_m, scenario.braking_mu
            )
            if scenario.sight_distance_m is not None
            else None
        )
        evaluation = evaluate_segment(upcoming, scenario)
        target_speed_kmh = evaluation.safe_speed_kmh
        distance_to_bend_m = max(0.0, upcoming.start_m - position_m)
        trigger = evaluation

    lookahead_m = backward_brake_aware_lookahead_m(
        SIGN_SPEED_KMH, target_speed_kmh
    )
    gap_kmh = SIGN_SPEED_KMH - target_speed_kmh
    warning_active = gap_kmh > 5.0 and (
        distance_to_bend_m is None or distance_to_bend_m <= lookahead_m
    )

    left, right = st.columns((2, 1))
    with left:
        st.subheader("Synthetic corridor map")
        st.markdown(
            _svg_corridor_map(
                TRACE,
                position_m,
                {
                    item.segment_id: item.speed_gap_kmh
                    for item in _section_evaluations(scenario_name)
                },
            ),
            unsafe_allow_html=True,
        )
        st.caption(
            "Local coordinates only; colors show sign-minus-safe-speed gap. "
            "No basemap, GPS feed, BLE, or RF is connected."
        )
    with right:
        st.subheader("Speed vs. sign")
        st.metric("Modeled safe pace", f"{target_speed_kmh:.1f} km/h")
        st.metric(
            "Posted sign speed",
            f"{SIGN_SPEED_KMH:.0f} km/h",
            f"{gap_kmh:+.1f} km/h gap",
        )
        st.progress(
            min(target_speed_kmh / SIGN_SPEED_KMH, 1.0),
            text="Safe pace relative to posted speed",
        )
        st.bar_chart(
            {
                "Speed source": ["Modeled safe", "Posted sign"],
                "km/h": [round(target_speed_kmh, 1), SIGN_SPEED_KMH],
            },
            x="Speed source",
            y="km/h",
        )

    metric_left, metric_right = st.columns(2)
    with metric_left:
        st.metric(
            "Brake-aware lookahead",
            f"{lookahead_m:.1f} m",
            help="Reaction travel plus 2 m/s² comfortable braking distance.",
        )
    with metric_right:
        st.metric(
            "Distance to next bend",
            f"{distance_to_bend_m:.1f} m"
            if distance_to_bend_m is not None
            else "No bend ahead",
        )
    if warning_active:
        st.warning(
            "Slow down before the bend — modeled safe speed is more than "
            "5 km/h below the sign."
        )
    elif trigger is None:
        st.success("No upcoming hairpin in the synthetic route.")
    else:
        st.info("The model does not currently trigger a >5 km/h speed-gap warning.")

    with st.expander("Cited trigger breakdown", expanded=True):
        if trigger is None or upcoming is None:
            st.write("No upcoming bend is being evaluated at this scrubber position.")
        else:
            sight_cap_text = (
                f"{sight_cap_kmh:.1f} km/h for "
                f"{scenario.sight_distance_m:.0f} m"
                if sight_cap_kmh is not None
                else "not applied in this condition"
            )
            st.markdown(
                f"""
                - **Bend cap:** `sqrt(mu × g × R)` = {bend_cap_kmh:.1f} km/h
                  (`mu={scenario.bend_mu:.2f}`, `R={upcoming.radius_m:.0f} m`).
                - **Sight cap:** {sight_cap_text}.
                - **Selected cap:** min(bend cap, sight cap, posted sign) =
                  {target_speed_kmh:.1f} km/h.
                - **Trigger:** sign minus selected cap = {gap_kmh:.1f} km/h;
                  warning threshold is strictly greater than 5 km/h.

                Source: `SPEC.md` — Physics model and Comfortable-braking lookahead.
                """
            )

    st.subheader("Top-5 fix-first 100 m cells")
    ranked = _top_five(scenario_name)
    if ranked:
        labels = [f"{int(cell.start_m)}–{int(cell.end_m)} m" for cell in ranked]
        gaps = [round(cell.max_speed_gap_kmh, 2) for cell in ranked]
        st.bar_chart(
            {"100 m cell": labels, "Maximum speed gap (km/h)": gaps},
            x="100 m cell",
            y="Maximum speed gap (km/h)",
        )
        st.dataframe(
            [
                {
                    "Range": label,
                    "Max gap (km/h)": gap,
                    "Worst segment": cell.worst_segment_id,
                    "Condition": cell.worst_scenario,
                }
                for label, gap, cell in zip(labels, gaps, ranked)
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No bend segments are available for ranking.")

    st.subheader("Voice prompt preview")
    st.code(f"English preview: “{VOICE_PREVIEWS['English']}”")
    st.caption(
        "English, Malayalam, Hindi, and Tamil labels are planned text/TTS stubs; "
        "localized wording and audio are not independently validated or generated."
    )
    voice_columns = st.columns(4)
    for column, language in zip(voice_columns, VOICE_PREVIEWS):
        column.markdown(f"**[DESIGNED] {language}** · planned / TTS stub")
        if language != "English":
            column.caption(VOICE_PREVIEWS[language])

    st.subheader("Honest Status")
    st.markdown(
        """
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <span style="background:#e8f5e9;color:#1b5e20;padding:6px 10px;
                       border-radius:12px">
            [BUILT] local physics
          </span>
          <span style="background:#e3f2fd;color:#0d47a1;padding:6px 10px;
                       border-radius:12px">
            [SIMULATED] synthetic road / GPS
          </span>
          <span style="background:#fff3e0;color:#e65100;padding:6px 10px;
                       border-radius:12px">
            [DESIGNED] live GPS / BLE-RF / relay / TTS
          </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "The displayed route and conditions are synthetic. This prototype is "
        "not field-validated and must not replace rider judgment."
    )


if __name__ == "__main__":
    main()
