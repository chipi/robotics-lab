# Test fixtures: grow them from what the checks miss

Operator, 2026-12-04: think along the way about what makes a good fixture, bring in more of
them, and keep the fixture base evolving with what we need. This note is where that is
tracked.

## Why

Synthetic fixtures check what we thought of. On stage 4 a check by hand on real runs found
what they missed: the found pins were not drawn on a run that recorded no anomaly of its own
(ch24-s2, ch3-s2; corrected in `fcfb773`), and the first version of the check itself compared
the wrong frame's belief. A real recording carries what a generator does not: epochs that
move, gaps, event orders, the scene as the run had it.

## The practice

- **A check by hand on a real run becomes a fixture.** When we verify something against real
  recordings, cut the runs we used into fixtures and turn the script into a test in the gate,
  rather than leaving it in a scratch directory.
- **Trim to what the check reads.** Keep only the channels the code under test reads (poses,
  events, the run record, the scene file); drop depth frames, signals and maps unless the check
  needs them. Commit the script that cut them, as `make_anomaly_fixtures.py` does, with a
  README that names each fixture's source run, window and what it is for.
- **Record the size.** Every fixture's bytes are in its README. The Observatory's committed
  fixtures were 712 KB before the real runs, 1.06 MB with the first two and 1.11 MB with the
  touch run (2026-12-04, the committed files' bytes; an earlier count here, 796 KB and 1.2 MB,
  was wrong); a new one
  that adds more than a few hundred KB gets asked about first.
- **Review the set when a stage ends**: what the stage's checks needed that no fixture had,
  and which fixtures no test reads any more (remove them).

## Fixtures

| Fixture | For | Status |
| --- | --- | --- |
| `tests/fixtures/anomalies/` | the detectors on slices of real navigator logs (RFC-0019) | in the gate |
| `tests/fixtures/realruns/`: ch24-s2 `run-20261202-150710`, ch3-s2 `run-20261202-162935`, trimmed (346 KB, with the plans since stage 5) | stage 4's found pins on real runs, world and map frame, and stage 5's tightest point (`test_realrun_pages.py`, `test_tightest_route.py`) | in the gate, 2026-12-04 |
| `tests/fixtures/realruns/`: ch31-s304-probe-4d212a `run-20261204-172459`, trimmed (55 KB) | the first real recorded touch: its span, the Moment's line and its cross, for a contact begun before the run file (`test_realrun_pages.py`) | in the gate, 2026-12-04 |

## Candidates

Not cut yet; each needs a check that would read it.

- A long run, for the analysis's cost: duck/ch25-s5 `run-20261202-085041` (122 s) takes 0.6
  to 1.0 s per ask; a fixture would let a test hold a bound on it.
- A real run whose map is re-anchored mid-run (a second epoch), for the map frame's pins and
  tracks. Not looked for yet.
- A real run with a contact that begins during the run (an enter and an exit) and a proximity
  alert, for the alert's ring. The touch run above has neither: its contact began before the
  run file, and it recorded no proximity alert.
