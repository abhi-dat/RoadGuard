# RoadGuard SafePace

RoadGuard SafePace is an offline-first prototype for two-wheeler bend-speed
advisories and a synthetic ghat-road fix-first map. It is an IIT Madras Road
Safety Hackathon 2027, Theme 1 project. It is **not** a certified safety system
or a field-tested navigation product.

## Three-command setup (Windows PowerShell)

Requires Python 3.12 or newer.

Run these three commands from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run ui\app.py
```

The app runs locally. Dependency installation may need packages already
available to pip; core models and the evaluator make no network calls.

## Verification

Run the offline unit tests and print the JSON plus Markdown evaluation report:

```powershell
python evaluate.py
```

The evaluator exits non-zero if any discovered regression test fails. To
regenerate the deterministic route fixtures and seeded GPS-noise reports:

```powershell
python -m data.synthetic.ghat_generator
python -m sim.gps_noise
```

To run the explicitly synthetic-only fog-image calibration benchmark:

```powershell
python -m vision.fog_estimator --output data\synthetic\fog_benchmark.json
```

## Known Limitations & Status

| Area | Status | Limitation / evidence |
| --- | --- | --- |
| Bend speed, stopping-distance sight cap, and lookahead | [BUILT] | Local formulas and unit tests; simplified level-road assumptions, not field validated. |
| 1.7 km ghat route and speed profile | [SIMULATED] | Deterministic local coordinates; not a mapped or surveyed road. |
| GPS-noise and bend-radius report | [SIMULATED] | Seeded synthetic offsets; not live GPS accuracy or a real-world performance claim. |
| Fog estimator and synthetic image benchmark | [BUILT] / [SIMULATED] | Contrast/haze heuristic plus synthetic-only benchmark; not calibrated for actual visibility. |
| Blind-curve BLE handshake and fog relay | [SIMULATED] | In-memory message contracts only; no BLE, RF, or relay hardware validation. |
| Streamlit advisor | [BUILT] | Local UI over synthetic inputs; no live position or cloud service. |
| Localized prompts / speech output | [DESIGNED] | Text previews only; no verified localization or TTS. |
| Live GPS, hardware BLE/RF, production fog relay | [DESIGNED] | Future integration; no field pilot is claimed. |

No submission PDF is present in this repository yet. This status table follows
the taxonomy in `SPEC.md` and should be kept word-for-word aligned with the
final deck/PDF before submission.

## Safety and evidence

The dry/wet friction values, 1.5 s reaction time, and 2 m/s² comfortable
deceleration are explicit prototype assumptions. The estimates exclude
important real-world conditions such as grade, tyres, brakes, load, and
visibility uncertainty. Outputs are advisory and never replace rider
judgment. See [SPEC.md](SPEC.md) and [ADR.md](ADR.md) for formulas, status
definitions, and hardware-integration decisions.
