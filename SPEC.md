# RoadGuard SafePace — Specification

**Event:** IIT Madras Road Safety Hackathon 2027  
**Theme:** Theme 1  
**Project:** RoadGuard SafePace

## Purpose

SafePace is a two-wheeler safety concept that estimates a conservative speed
for an upcoming bend and warns when the distance available may be insufficient
to slow down comfortably. Hazard reports can be remembered locally and shared
only after independent phones corroborate them.

This specification defines the model and system contracts. It does not claim
that a prototype has been built, field-tested, or validated for road use.

## Physics model

Use SI units throughout: speed in metres per second (m/s), distance and bend
radius in metres (m), acceleration in metres per second squared (m/s²), and
gravitational acceleration `g = 9.81 m/s²`.

### Conservative bend speed

For estimated bend radius `R` and assumed tyre-road friction coefficient `mu`,
the friction-limited speed is:

```text
v_bend = sqrt(mu * g * R)
```

The estimate assumes a level road and uses lateral friction as the limiting
factor. It is an upper-bound model, not a recommended target speed. The system
must not present it as a guarantee of grip or safety.

### Stopping-distance check

For current speed `v`, reaction time `t`, available distance `d`, and braking
friction coefficient `mu`, the model checks:

```text
v * t + v^2 / (2 * mu * g) <= d
```

The first term represents distance travelled during reaction time; the second
represents idealized constant-deceleration braking distance. If the inequality
does not hold, the modeled stopping distance exceeds the available distance.
This estimate excludes grade, brake condition, load, tyre condition, and other
real-world effects.

### Two-wheeler assumptions

Use the following initial coefficients as conservative prototype assumptions,
not measured local conditions:

| Condition | Bend `mu` | Braking `mu` |
| --- | ---: | ---: |
| Dry | 0.40 | 0.60 |
| Wet | 0.25 | 0.35 |

Use a reaction time of `1.5 s`. The bend and braking coefficients are separate
inputs: do not silently substitute one for the other.

### Comfortable-braking lookahead

Use `2 m/s²` as the comfortable deceleration threshold for lookahead and
warning logic. This is a UX/modeling threshold, distinct from the friction
limited emergency-braking term above. The implementation must disclose the
assumption and avoid implying that every rider or road can achieve it.

## Hazard memory

- A hazard is eligible for shared/retained status only after reports from at
  least **2 distinct phones** corroborate it (two-phone quorum).
- Hazard records expire after **7 days** (TTL); expired records must no longer
  influence current warnings.
- The quorum is based on distinct phone identities, not repeated reports from
  one phone. Identity and privacy handling must be specified before any
  production deployment.
- Simulations may model quorum and expiry using synthetic identities and a
  controllable clock. They must not be described as a live multi-device test.
- Fog-relay simulation payloads have a separate **30-minute TTL**; this does
  not change the seven-day hazard-memory TTL.

## Vision and peer-relay boundaries

- The frame-contrast/haze estimator is a prototype heuristic. Its visibility
  buckets are not calibrated distance measurements.
- Synthetic fog-image runs are **[SIMULATED] calibration-only**; no real-camera
  visibility performance is claimed.
- Blind-curve handshake alerts and fog-relay payloads are **[SIMULATED]**
  in-memory contracts. They must explicitly report that BLE/RF and relay
  hardware were not exercised.

## Honest status tags

Every feature, demo, and result must use one of these explicit tags:

- **[BUILT]** Implemented in this repository and verifiable locally. State the
  exact implementation and its test/demo evidence; do not imply field
  validation.
- **[SIMULATED]** Exercised in software with synthetic inputs, mocks, or a
  virtual clock. It is not evidence of functioning physical hardware or
  real-world performance.
- **[DESIGNED]** Specified as a model, interface, protocol, or planned feature,
  but not implemented and verified end to end.

Do not use these tags interchangeably. In particular, a protocol contract is
not a hardware pilot, and simulated connectivity is not live connectivity.
At repository bootstrap, project features are **[DESIGNED]** unless a
verifiable implementation is subsequently added.

## Initial repository layout

```text
engine/          Safe-speed and stopping-distance model
vision/          Visual-input interfaces and experiments
sim/             Synthetic scenarios and protocol simulations
ui/              User-facing prototype
tests/            Offline automated tests
scripts/          Reproducible local developer commands
docs/             Supporting project documentation
data/synthetic/   Clearly labeled synthetic fixtures only
```

## Constraints

- Work offline; do not require a cloud service for core calculations or tests.
- Keep third-party dependencies absent unless a concrete need is established.
- Label generated or hand-authored test data as synthetic.
- Safety outputs are advisory and must not encourage maintaining speed into a
  bend or replacing rider judgment.

## Synthetic road fixture

The 1.7 km ghat trace in `data/synthetic/ghat_trace.csv` and
`data/synthetic/ghat_trace.json` is **[SIMULATED]**. Coordinates are local
Cartesian metres, not a real road or latitude/longitude. Regenerate the speed
profile offline with `python -m data.synthetic.ghat_generator`; create seeded
GPS-noise and bend-radius error reports with `python -m sim.gps_noise`.
Noise reports retain raw point perturbations and per-hairpin fit outcomes,
including failed fits in `gps_noise_*.csv/json`; they do not represent live GPS
measurements. `fog_benchmark.json` is likewise **[SIMULATED]** and
synthetic-only calibration output.
