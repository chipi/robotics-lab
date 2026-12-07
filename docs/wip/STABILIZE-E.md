# STABILIZE group E: the summaries against the runs (in progress)

Started 2026-12-07. The statement is [STABILIZE.md](STABILIZE.md), E1: every count a summary shows
(passes, touches, alerts, closest distances) equals the count taken from the runs themselves. Found
so far, each measured over every run on hand (`/work/microduck-nav-runs`), not on examples; nothing
fixed yet. The checks are scratch scripts so far; `scripts/stabilize/check_e.py` is to come.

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

## Still to check

The Problems count, the contacts listed and the clearance minimum on the page against own counts
from `truth.jsonl` and `scene.xml`; `result.json`'s `min_clearance_m` against the same; the
`anomalies` command's count (it counts an alert's enter and exit too); the MCP tools (they see the
list's verdict only). Then the fixes, each with a check that fails without it.
