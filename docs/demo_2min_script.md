# Two-minute SafePace demo script

**Target duration:** 120 seconds  
**Evidence label:** Synthetic/local simulation only. Do not imply field testing,
live GPS, BLE/RF operation, or real fog calibration.

| Time | On screen / action | Narration |
| --- | --- | --- |
| 0:00–0:15 | Title, synthetic ghat trace, and a blind-hairpin illustration. | “A posted speed can miss the risk of a tight ghat bend, especially for a two-wheeler in wet or foggy conditions. SafePace explores a conservative, explainable advisory.” |
| 0:15–0:35 | Show the physics trigger breakdown and dry/wet selector. | “The bend cap uses the friction model `sqrt(mu × g × R)`. The sight cap solves reaction distance plus braking distance against visible distance. These are simplified assumptions, not a safety guarantee.” |
| 0:35–0:50 | Switch from dry to wet, then wet plus 50 m fog and 25 m dense fog. | “Changing the condition lowers the modeled cap. Fog adds a sight-distance constraint. The UI shows which cap is active and the sign-to-safe-speed gap that triggers a warning.” |
| 0:50–1:15 | Scrub rider position toward a hairpin; pause when the lookahead warning activates. | “The route scrubber is deterministic synthetic data. As the bend gets closer, the readout compares distance to the bend with reaction travel and comfortable braking at two metres per second squared. The warning is a prototype prompt, not a live navigation instruction.” |
| 1:15–1:35 | Show the color-coded route and Top-5 100 m fix-first chart. | “The fix-first view ranks 100 metre cells by their largest posted-minus-safe speed gap. It is a prioritization view over the synthetic route, not a surveyed road-risk map.” |
| 1:35–1:50 | Show GPS perturbation report for 0, 1, 2, and 3 m target median error. | “The GPS experiment injects seeded synthetic offsets and reports measured median and 90th-percentile position error plus per-hairpin radius-fit error. Raw perturbations and failed fits remain visible.” |
| 1:50–2:00 | End on Honest Status badges and limitations. | “The route and GPS experiment are simulated. BLE, fog relay, live GPS, and speech are not hardware pilots. SafePace is not field validated and does not replace rider judgment.” |

## Recording notes

- Keep the condition selector, scrubber, trigger breakdown, map, and status
  badges visible long enough to read.
- Use a clean test run of `python evaluate.py` for the evaluation view; do not
  edit or omit failed results.
- If the app or evaluator is unavailable, state that plainly rather than
  substituting a fabricated live-data screen.
- Replace this script's route names/values only when the committed synthetic
  fixture or model assumptions change.
