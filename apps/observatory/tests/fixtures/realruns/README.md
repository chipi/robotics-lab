# Real-run fixtures

Whole simulator runs, trimmed by `../../make_realrun_fixtures.py` and read by
`../../test_realrun_pages.py` (docs/wip/TEST-FIXTURES.md). A run keeps the channels the found
anomalies, the tightest point and the map's pins read: the run record and its end, events,
segments, `/tf`, the belief and the truth, the command, the tilt, the tick extras, the map
snapshots (`/map` and `/miniview/memory`) and the plans (`/miniview/plan`). The depth frames, the
depth channels and the signals are dropped. Each run's own scene file is beside it, under
`data/scenes/`. The script checks its cut: the anomalies and the tightest point routes answer the
same on the trimmed run as on the whole one (without the plans, the tightest point's plan
clearance was missing, and the check said so).

| Run | Source | Bytes (whole, trimmed) | What it is for |
| --- | --- | --- | --- |
| `duck/ch24-s2/run-20261202-150710` | the scratch installation, 2026-12-02 | 1,765,124, 189,556 | no anomaly recorded; the analysis finds the odometry at 0.941 and a near miss to `door_n` at 44.338 s |
| `duck/ch3-s2/run-20261202-162935` | the scratch installation, 2026-12-02 | 1,430,088, 155,128 | no anomaly recorded; the analysis finds two near misses (42.657 s, 49.014 s) |
| `duck/ch31-s304-probe-4d212a/run-20261204-172459` | the scratch installation, 2026-12-04 | 307,950, 53,690 | a real recorded touch: the duck started beside the hidden box, its jaw on it from -0.145 s, so the run has the contact's exit and no enter |

The first two are the runs a check by hand found the found pins missing on (stage 4, corrected
in `fcfb773`). The third was made for item 6 of the screenshot audit (2026-12-04), with
`lab-challenge 31 --seed 304 --start 1.45,-0.21,1.417 --goal 0.3,0.0 --recover-refusals`.
