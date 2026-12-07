# STABILIZE group E: the summaries against the runs

Started and checked 2026-12-07. The statement is [STABILIZE.md](STABILIZE.md), E1: every count a
summary shows (passes, touches, alerts, closest distances) equals the count taken from the runs
themselves. Each measured over every run on hand (`/work/microduck-nav-runs`), not on examples.
E1a to E1c were found with scratch scripts; the rest is `scripts/stabilize/check_e.py` (E2 to E6)
and `check_b.py` (B2r, B3, B4) over all 877 runs.

## Where summaries are

An inventory of every surface that counts over runs or condenses a run into counts (the runner's
summary file and printout, `result.json`, the run record's `evaluated` event, `lab-eval`,
`explore_score`, `lab-rooms`, `lab-scenarios`, `lab-score-sheet`; the Observatory's run list, scenes
page, run picker, run header, stream counts, lanes, Decided and Moment tabs, its `clearance`,
`tightest` and `anomalies` routes and commands, its MCP tools; the agent-side batch scripts). Not
searched: Mission Control, the NXT pages, `libs/missions`, the live dashboard, hand-written tables
in the docs.

## Found

| # | Surface | What it shows | The runs | Result |
| --- | --- | --- | --- | --- |
| E1a | `lab-challenge`'s `<out>/ch<N>-summary.json` | runs, passed, rate, failures | 110 of 595 files disagree with the runs of their challenge beside them: `sweep-gap/ch24-summary.json` says 1 run, the folder has 48; `minilab-narrow/on/ch24` 1 and 0 passed, the folder 16 and 6 | BROKEN |
| E1b | The Observatory's run list, scenes page, run picker and run header badge | a verdict per run | 876 runs: every challenge run shows `ended`, the 525 that passed and the 348 that failed alike (163 refused, 154 stalled, 24 reached but failed, 5 timeouts, 2 stopped by the guardrail); one shows `stopped_by_guardrail` | BROKEN |
| E1c | The replay page's Alarms count and lane | one per anomaly record | an alert writes an enter and an exit, so it counts twice: `ab-a1/rep1/base/ch24-s3` shows 4 alarms for 2 alerts, its Problems lane 2 | BROKEN |

- **E1a, why:** the file is written per call of `lab-challenge` (`libs/runner/src/labrunner/challenge.py`,
  the end of `main`) and named per challenge, so the next call with the same `--out` overwrites it.
  Every batch script runs one seed a call. The file's own rows agree with its counts (0 of 595
  differ). Also: a run with no verdict counts in `runs`, lowers `rate` and is listed in `failures`.
- **E1b, why:** the list's `verdict` is the navigator's end word (`runfile/store.py`, the `end`
  record), and a challenge run ends its navigator with no verdict, so the word is `ended`. The
  evaluator's PASS, FAIL or NO VERDICT is only in the Decided tab. The Observatory roadmap's stage 7
  says "the run's badge" carries the evaluated verdict; it does not.
- **E1c, why:** `alarmsN` counts every `anomaly` event (`web/shell/shell.js`), and the runner writes
  a proximity alert as two (`phase` enter and exit); the Problems lane pairs them.
- **Checked and not a finding:** the agent-side `batch_scores.py` counts a contact anywhere in a run's
  failed list (`any`), not only the first; the inventory's reading that it took only the first was
  wrong.

## Fixed, 2026-12-07

Each with a check that fails without it, and mutants of the fix that the check kills.

- **E1a, the summary file covers its folder** (`labrunner.challenge.summary`): `ch<N>-summary.json`
  counts every `result.json` of challenge N under `--out`, the runs with no verdict listed apart
  (`no_verdict`) and left out of the rate and the failures; this call's own count is kept as
  `this_call`, and the printed line stays this call's. `libs/runner/tests/test_challenge_summary.py`
  (in `make test-libs`); four mutants killed (only the last run, every challenge, no-verdict runs as
  failures, the rate with no judged run), the fourth after a check was added for a folder of
  no-verdict runs only. On copies of the real folders: `floor-a1` 8 of 8, 7 of 8 (s305), 8 of 8;
  `sweep-gap` 48 of 48 (its file said 1 of 1). The files already on disk are not rewritten.
- **E1b, the badge is the evaluator's** (`runfile.store.outcome_of`, the index's `outcome` column,
  the list, `web/shell/shell.js` `runBadge`, `runstore.js` live): a run with an `evaluated` verdict
  shows PASS, FAIL or NO VERDICT in the evaluator's colours on the scenes page, in the run picker and
  in the run's header, the navigator's word in its tooltip; a run without one shows the navigator's
  word as before. An index from before the column gains it and reads its runs once more (adding, not
  rebuilding, so an older service on the same index keeps working). `test_store_evaluated`,
  `test_index`, `test_evaluated_pages`; five mutants killed.
- **E1c, an alert counts once** (`shell.js`, the Alarms count): an alarm's exit record is not
  counted. `test_problems_pages` (two alerts, one with its exit, and a jump: 3, was 4; the Problems
  count 5); one mutant killed. The Alarms lane still draws a mark per record, the exit's in the info
  colour.

## Checked, 2026-12-07 (later)

`check_e.py` runs the page's own code (the stored record as the events route answers it, the
page's `problems.js` under node, the tightest-point route, `anomalies.analyse`) and compares it
with counts from `truth.jsonl` and `scene.xml` (`common.py`, `check_b.py`). Records written
before the 2026-12-03 importer have no alert or contact events, so E2, E3 and E6 judge the 201
written since; 316 runs have no `scene.xml`.

| # | Surface | The runs | Result |
| --- | --- | --- | --- |
| E2 | The page's alerts (Problems lane, ring) | 201: one per true stretch inside `alert_m`; one probe recorded before 229bd42, below | HOLDS |
| E3 | The page's contacts | 201: listed exactly when the simulator listed a touch, the same part and obstacle pairs | HOLDS |
| E4 | The page's Problems count | 877: one per alert and contact episode the record states, counted here from its events | HOLDS |
| E5 | The page's clearance minimum (tightest point) | 561: never under the true closest distance; over it by up to 11.2 mm, by more than 5 mm in 7 | HOLDS, see below |
| E6 | `observatory anomalies` | 34 of 201 runs listed each alert twice (its enter and its exit) | BROKEN, fixed |
| E7 | The MCP tools | the evaluator's verdict reaches `list_runs` and `get_run` (since E1b); three of the page's views were not tools | fixed, see the MCP review |
| B3 | `result.json` `min_clearance_m` | 561: the true closest over the evaluator's window (B3-window, 0 violations); the 10 known rows after the verdict | HOLDS |

- **E2, the one run:** `item6-touch/ch31-s304-probe-4d212a`, the probe placed touching a box,
  inside the ring from its first sample (`result.json`: 201 of 201 samples inside). Its record has
  neither the alert's enter nor the contact's: both are said at the first sample, before the
  payload's run is open, and the runner dropped what it said then. Fixed in 229bd42 the same
  evening (the runner holds them until the run is open; `test_run_records`); this run was recorded
  at 17:25, before it. Replayed on today's code with this run's own files, both enters are written.
- **E4, the check itself (the review, 2026-12-07):** it first compared the page's count with the
  page's own two kinds, which cannot differ. It now counts the record's alert enters and contact
  episodes (an enter, or an exit with none open, or the evaluated list) from its events, apart from
  `problems.js`; a mutant of `problems.js` that counts exits too makes it fail (11 of 32 runs).
- **E3, the older records:** 8 runs from 2026-12-02 had a simulator touch that their records name
  only in the evaluated text; the page lists none for them. Test runs, not re-imported (the
  operator, 2026-12-07).
- **E5, the 7 runs over 5 mm:** the page's clearance line and tightest point read the truth at
  the navigator's ticks (about one every 0.1 s, `tick_s`); `result.json` reads every `truth.jsonl`
  row of the evaluator's window. Where each run's closest `truth.jsonl` row is:

  | Run | Page, m | `truth.jsonl`, m | The closest row |
  | --- | --- | --- | --- |
  | `ab-regress-6/rep3/base/ch24-s5` | 0.386 | 0.3809 | 665, after the evaluator's 662 |
  | `baseline-a/rep2/v2/ch24-s2` | 0.2843 | 0.2792 | 929, after the evaluator's 928 |
  | `baseline-a/rep3/v2/ch24-s3` | 0.2896 | 0.2836 | 944, after the evaluator's 943 |
  | `e2e-touch2/small/ch28-s1` | 0.2437 | 0.2325 | 919, after the evaluator's 918 |
  | `minilab-contact/rep1/both/ch24-s4` | 0.3994 | 0.3923 | 804 of 805, the last |
  | `verify-touch/ch24-s4` | 0.2086 | 0.2008 | 988 of 989, the last |
  | `ab-a1/rep3/cur/ch24-s6` | 0.2959 | 0.2904 | 1093 of 1109, in a 0.85 s gap of the ticks |

  Four are B3's rows logged after the verdict (runs of 2026-12-02, before 207dbe9), outside what
  the evaluator read too. Two are the run's last `truth.jsonl` row: the record's tick before it is
  0.04 to 0.06 s earlier, its next and last tick 0.65 to 0.86 s later with no truth left to pair
  (`truth_copy`: verify-touch `after_truth` 1; minilab-contact, an older record, its one unpaired
  tick), so no tick carries that row. In the last, the record has no tick from 54.32 to 55.17 s
  and the page's line shows that hole (f71d2e8). The page never shows a closer approach than the
  truth had.
  Not changed: the record holds the truth only at its ticks, so the page cannot find a closer one.
- **B2r, 2 runs off by one sample:** a truth sample 0.02 to 0.03 mm under 0.13 m in each
  (0.12997, 0.12998), under `truth.jsonl`'s 0.1 mm rounding: the check was stricter than the file.
  `check_b.py` now allows the samples within 0.1 mm of `alert_m` either way and counts them as
  info: B2r holds on `ab-a1/rep2` (32 runs, the 2 counted).
- **E6, fixed:** `anomalies.robot_records` writes one record per alert, from its enter to its
  exit, with the tightest distance, the margin and the summary its exit gives (the review: at
  first it kept the enter's margin, which understated how deep the alert went); an enter with no
  exit is its own record, an exit with no enter is kept. `test_anomalies` (failing first: one
  record, not two; the exit's margin and summary; a second alert still open; an enter while one is
  open; the run's own event untouched); seven mutants killed. Over the 201 runs: 34 runs listed
  each alert twice, 0 now.
- **E1a, again (the review):** the summary counted a probe (`--start`/`--goal`, one moment of a
  seed's run) as a run of the challenge, ended with a KeyError on a `result.json` with no `run`,
  and dropped one it could not read. Probes are counted apart now (`probes`), a missing `run` is
  the folder's name, an unreadable file is listed (`unreadable`); `test_challenge_summary`, three
  checks failing first, three mutants killed.
- **E1b, again (the review):** the index's new column was added outside a write lock: two
  processes opening the same old index at once (the service and a command) both added it, and the
  second failed with `duplicate column name`. The look, the add and the reset are one `begin
  immediate` transaction now; `test_index` (another connection adding the column while this one
  opens: failing first with that error).
- **E7, the MCP:** `test_mcp` checks that `list_runs` and `get_run` carry `outcome` (a mutant
  that drops the index's outcome is killed). The review of the MCP against the page, the same day,
  is in [MCP-COVERAGE.md](MCP-COVERAGE.md): the clearance line, the tightest point and the found
  anomalies are tools; the run and scene lists are bounded.
