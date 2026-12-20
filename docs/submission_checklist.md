# Submission checklist

## Repository completeness

- [ ] `engine/`, `vision/`, `sim/`, `ui/`, `tests/`, `scripts/`, `docs/`, and
  `data/synthetic/` are present.
- [ ] `SPEC.md` formulas, assumptions, hazard-memory rules, and status tags are
  consistent with the implementation.
- [ ] `ADR.md` clearly states that BLE and fog-relay behavior is not a hardware
  pilot.
- [ ] Synthetic fixtures are committed, labeled `[SIMULATED]`, and contain no
  real rider or location data.
- [ ] `requirements.txt` pins the direct runtime dependencies.
- [ ] README status/limitations wording matches the final deck/PDF.

## Reproducible run

- [ ] From a clean checkout, follow the README's exact three setup commands.
- [ ] Run `python evaluate.py`; confirm the JSON and Markdown summaries are
  readable and the process exits with code zero.
- [ ] Confirm the report includes all four weather/visibility conditions,
  top-five 100 m cells, all GPS-noise levels, and test pass/fail counts.
- [ ] Regenerate ghat and GPS-noise outputs; verify deterministic results with
  the documented seed.
- [ ] Run the synthetic fog benchmark and ensure it is labeled calibration-only
  and synthetic-only.
- [ ] Launch the Streamlit app and verify the scrubber, condition selector,
  lookahead, map, chart, and honest-status labels.
- [ ] Check that no screen or narration implies live GPS, live BLE/RF, verified
  fog visibility, or field safety validation.

## Slides and video

- [ ] Keep the final deck at **10 slides or fewer**.
- [ ] Use the same `[BUILT]`, `[SIMULATED]`, and `[DESIGNED]` claims in the deck,
  README, demo, and submission PDF.
- [ ] Add citations for physics assumptions and clearly label synthetic data.
- [ ] Record the demo to the two-minute script; review audio, legibility, and
  the final status disclaimer.
- [ ] Upload the final video and test the link in a private/incognito browser.
- [ ] Paste the final video link here before submission: `TODO — add verified link`.
- [ ] Confirm the link permissions allow the intended reviewers to view it.
