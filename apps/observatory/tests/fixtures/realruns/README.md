# Real-run fixtures

Whole simulator runs, trimmed by `../../make_realrun_fixtures.py` and read by
`../../test_realrun_pages.py` (docs/wip/TEST-FIXTURES.md). A run keeps the channels the found
anomalies and the map's pins read: the run record and its end, events, segments, `/tf`, the
belief and the truth, the command, the tilt, the tick extras, and the map snapshots (`/map` and
`/miniview/memory`). The depth frames, the depth channels and the signals are dropped. Each
run's own scene file is beside it, under `data/scenes/`. The script checks its cut: the
anomalies route answers the same on the trimmed run as on the whole one.

| Run | Source | Bytes (whole, trimmed) | What it is for |
| --- | --- | --- | --- |
| `duck/ch24-s2/run-20261202-150710` | the scratch installation, 2026-12-02 | 1,765,124, 187,882 | no anomaly recorded; the analysis finds the odometry at 0.941 and a near miss to `door_n` at 44.338 s |
| `duck/ch3-s2/run-20261202-162935` | the scratch installation, 2026-12-02 | 1,430,088, 154,272 | no anomaly recorded; the analysis finds two near misses (42.657 s, 49.014 s) |

Both are the runs a check by hand found the found pins missing on (stage 4, corrected in
`fcfb773`).
