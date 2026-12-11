# RFC-0045: Datasets, arms and passes: the same test runs before and after a change

**Status:** Draft, 2026-12-11. Revised after the advisor's review (Fable 5.1, overseen by the
operator); the operator accepted its two cuts (Mission Control out, Observatory tags later) and
asked for a documented client interface and MCP. Nothing is built.
**Date:** 2026-12-11
**Builds on:** [RFC-0008](RFC-0008-challenge-course.md) (the challenge course),
[RFC-0042](RFC-0042-the-workshop.md) (the Workshop's proposals).
**Used by:** [RFC-0044](RFC-0044-simulator-and-real-values.md) (its reference pass, step 0).

## 1. Problem

A change to a robot's values (RFC-0044's build, a Workshop sensor finding, a model retune) is
judged by running the same scenarios before and after and comparing. Today that is done by hand
each time (EV3-NOPATH.md, baseline A): the scenarios, robots and counts are chosen anew, the runs
are not marked as belonging together, and the next comparison cannot repeat the last one.

What is needed is a small evaluation harness inside the lab for this one use: a fixed set of
scenarios, played by a system under test, recorded with what it was, and compared by hand before
any comparison tool is built.

## 2. Terms

- **Test runs, not missions.** Mission Control is for missions: goals the operator gives a robot.
  These are test runs of the lab itself, owned by the runner (`libs/runner`), which already runs
  challenges and resets simulators. Mission Control does not run, list or show them (the operator,
  2026-12-11).
- **Dataset:** a fixed list of scenarios for one or more robots, in a file in the repo.
- **Item:** one scenario of a dataset: a robot and a challenge with its seeds, or a robot, a
  scene, a start and a goal with a number of repeats.
- **Arm:** the system under test: everything that can change a run's behaviour, recorded (4.2).
- **Pass:** one arm playing every item of a dataset once.
- **Comparison:** two passes of the same dataset, item by item. By hand first (4.7).

## 3. What there is (main, 2026-12-11)

- **Duck challenges** are generated in code (`labrunner/challenges.py:733`) and run by
  `lab-challenge <id> --runs N --seed S` (`labrunner/challenge.py:198`), which writes `result.json`
  per run (`:149`) and a summary (`:251-279`), and keeps the simulator-health rows apart (real-time
  factor too low, no verdict; `:181-184`, `:243`). `lab-scenarios` writes a scenario in canonical
  form (`scenarios.py:83-115`, `item`, `text_of`). The data folder keeps one `scene.json` per
  challenge and seed and rewrites it on every run (`challenge.py:66-68`); a run's own `scene.xml` is
  a copy (`:72`).
- **LEGO goal runs** exist only in Mission Control's tests. The simulated robot's start pose is the
  host file's `start`, applied by `simhost.reset` (`libs/simhost/src/simhost/nxt.py:138`,
  `:213-242`); the tests write one host file per start, reset, start their own `lab-nav-server`
  and start the goal (`apps/mission-control/tests/test_nxt_navigator_sim.py:137-175`, `:281-297`;
  `test_ev3_navigator_sim.py:272-273`). Nothing outside the tests assembles that stack.
- **LEGO runs are not repeatable.** The simulated world advances by the wall clock
  (`apps/nxt-web/src/nxt_lab/robot.py:446`, `mj_world.py:159-166`), the navigator runs over sockets
  in real time, and the fake sensors draw unseeded random numbers (`robot.py:387-389`). The NXT
  test misses about one run in ten (`test_nxt_navigator_sim.py:18-19`). Repeats measure spread.
- **Identity.** The build identity (`runfile/build.py:82-100`: `brain@<commit>+ctrl+walker+sim+tof`)
  counts tracked changes only (`:39`). A run records the evaluator's and the navigator's profiles
  separately (`labrunner/navapi.py:206`). The runner reads only the profile store's current version
  (`runfile/registry.py:126-152`, `labrunner/robots.py:96-114`).
- **Tagging.** A run's `goal_run {id, name}` already rides the record end to end
  (`runfile/validate.py:47-50`), and challenge runs take extra run fields (`labrunner/remote.py:271`).
  The Observatory index has no tag column (`runfile/index.py:48-49`) and no compare route
  (`observatory/mcp_server.py:164-173`).
- **Boundaries.** Mission Control may import only `robotgate`, `runfile` and `missions`, and never
  the data folder or index (`scripts/check_boundaries.py:91`, `:117`). The runner may import
  `simhost` (`:89`).
- **MCP.** Mission Control and the Observatory each serve MCP over stdio with `mcp>=2.3.0`
  (`apps/*/pyproject.toml`); the runner has none.

## 4. Proposal

### 4.1 The dataset file

`datasets/<name>.json` at the repo root, beside `scenes/` and `robots/`, reviewed like code:

```json
{"dataset": "profile-check", "rev": 1,
 "about": "The robots' simulated behaviour, for comparing before and after a profile change",
 "items": [
   {"id": "duck-ch1", "robot": "duck", "challenge": 1, "seeds": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]},
   {"id": "nxt-door", "robot": "nxt-shooterbot", "scene": "apartment", "prior_map": true,
    "start": [-0.4, 2.3, 0.0], "goal": [1.0, 2.0], "repeats": 6},
   {"id": "ev3-door", "robot": "ev3-base", "scene": "apartment", "prior_map": true,
    "start": [-0.4, 2.3, 0.0], "goal": [1.0, 2.0], "repeats": 6}],
 "measures": ["outcome", "final_error_m", "duration_s", "stops", "contacts"]}
```

- Two item kinds: a challenge with seeds, a goal with repeats. More only when a dataset needs one.
- `rev` changes whenever an item changes; passes of different revs are not compared.
- The loader refuses an unknown key, robot, challenge or scene, and a start or goal outside its
  scene.

### 4.2 The arm

Written before the first item, `arm.json`:

- the commit, and a refusal of any change in the working tree, tracked or untracked (the build
  identity counts tracked changes only);
- the build identity's parts (ctrl, walker, sim, tof);
- per robot, the evaluator's and the navigator's profile: path, store version, checksum;
- sha256 of the host file, the installation file, each `scene.json` and `robot.xml` used;
- the environments: each venv matches its project's lock (`uv sync --check` or its equivalent),
  the MuJoCo version, Pollen's checkout heads and the patches applied (`robots/duck/sim/patches`),
  `scripts/host-check`'s output;
- the load average at the start and end of the pass.

A pass runs from the checkout that is the arm, after `make control-sync libs-sync nxt-sync
duck-sync`. A before arm is a git worktree at the earlier commit, synced the same way, with the
ignored mesh folders copied in (as in EV3-NOPATH.md).

**An arm that differs only in a profile** runs on a stored profile version given to the runner:
`--profile-version N` reads `<store>/<robot>/N.json` and leaves the store's `current` as it is, so a
pass never changes what other runs on the machine use. The runner has no such option today; it is
step 2.

### 4.3 Running a pass

`lab-pass run <dataset> --label <words>` (libs/runner):

- Takes the simulator lock (`scripts/sim-lock`) for the whole pass; refuses when it is held.
- **Challenge items:** through the challenge runner, one run per seed.
- **Goal items:** as the tests do, owned by the runner: a host file per start in the pass's folder,
  `simhost.reset`, the robot's own `lab-nav-server`, `goal.start` on the navigator API with the
  pass's tag (4.5), the verdict from the simulator's truth.
- Simulator-health rows (real-time factor too low, no verdict) are kept apart and listed; `lab-pass
  run --resume <pass id>` replays only items with no verdict.
- Simulated robots only: a host whose variant is `real` is refused.

### 4.4 Frozen scenes

Each pass writes the scenes it played into its folder: challenge scenarios in `lab-scenarios`'
canonical form (`scenarios.item`, `text_of`), and the sha256 of each goal item's `scene.json` and
the robot's `robot.xml`. The data folder's `scene.json` is rewritten by every run, so these copies
are the record of what was played. A comparison checks the two passes played the same scenes and
says which differ.

### 4.5 Tags

No change to the run format or the index for now. A run's `goal_run.name` (goal items) or the
challenge runner's run fields (challenge items) carry `pass:<pass id>/<item id>/<seed or repeat>`.
The pass record lists every run key. The Observatory's pass column, filter and pass page come later
(section 6).

### 4.6 The pass record

`<data>/passes/<pass id>/`: `pass.json` (dataset, rev, label, arm, start and end, each item's run
keys, verdicts and measures), `arm.json` (4.2), `scenes/` (4.4), the host files used. The pass id
is a timestamp and the commit's first 8 characters.

### 4.7 Comparing by hand

`lab-pass compare <pass A> <pass B>` writes one Markdown table per robot: per item, each pass's
outcomes and measures side by side, the rates per item and per robot, the simulator-health rows,
the scenes check and the arms' differences. Nothing more. Rows that differ are then opened in the
Observatory run by run. Whatever the hand comparison needed and could not get is added to
EV3-NOPATH.md's "What comparing two runs needed", the input for the comparison feature later.

With six or ten runs a rate shows only a large change; the table says so on every rate.

### 4.8 The client interface

One command, `lab-pass`, every subcommand with `--json` (machine-readable output on stdout,
messages on stderr) and documented exit codes (0 done, 1 refused with a reason, 2 usage, 3 the
simulator lock is held):

| Subcommand | Does |
| --- | --- |
| `datasets` | lists the datasets with rev and item counts |
| `check <dataset>` | validates a dataset (4.1) without running it |
| `run <dataset> --label L [--profile-version R=N ...]` | runs a pass (4.3) |
| `run --resume <pass id>` | replays items with no verdict |
| `status [<pass id>]` | a running pass's progress, or the last pass |
| `passes [--dataset D]` | lists passes with label, arm commit and verdict counts |
| `show <pass id>` | a pass record |
| `compare <pass A> <pass B>` | the comparison (4.7) |

Documented in `docs/guides/command-line.md`, a section "Test runs: datasets and passes", with the
`profile-check` dataset as the worked example; the JSON shapes in `libs/runner/PASSES.md`.

### 4.9 MCP

`lab-pass mcp` serves the same subcommands as MCP tools over stdio, as Mission Control and the
Observatory do: `list_datasets`, `check_dataset`, `start_pass`, `pass_status`, `list_passes`,
`show_pass`, `compare_passes`. Each calls the same function as its subcommand, so the CLI and MCP
cannot drift. `start_pass` starts the pass detached under the simulator lock and returns its id at
once; it refuses a held lock and a real host, as the CLI does. It needs `mcp>=2.3.0` in
`libs/runner` (already a dependency of Mission Control and the Observatory): a new dependency of
that project, for the operator's approval.

### 4.10 The first dataset: `profile-check`

- Duck: challenges 1 to 5, seeds 1 to 10 (50 runs).
- NXT and EV3 on MuJoCo: the prior-map goal through the door gap and the scene-mode goal, six
  repeats each (24 runs).
- The Track3r and Spike3r have no simulator and are not in it.

Used by RFC-0044: the reference pass before its step 1, the same dataset after its step 7. For
steps that change no simulated number, RFC-0044's resolved-values check is the gate and the pass a
smoke test and the Observatory exercise. Then by any change that can move a robot's behaviour: a
Workshop proposal (RFC-0042 section 3.7), a model retune, a new learned policy.

## 5. Steps

| Step | Changes | Validation |
| --- | --- | --- |
| 1 | The dataset format, its loader and validator (libs/runner, which knows the challenges); `datasets/profile-check.json` | Unit tests: a valid file loads; an unknown key, robot, challenge or scene, and a start or goal outside its scene are refused |
| 2 | The runner's `--profile-version N` | A test: a run given version N records N's checksum as both profiles; the store's `current` is unchanged after it; a missing version is refused |
| 3 | `lab-pass run`, `status`, `show`, `passes`, `compare`; the arm, the pass record, the frozen scenes, the tags; the goal-item runner | A two-item dataset (one duck seed, one NXT goal) end to end under the simulator lock: both runs tagged, the record complete, compare of a pass with itself shows no difference; a dirty tree, a held lock and a real host refused; `--resume` replays only the missing item |
| 4 | The reference pass: `profile-check` on main, labelled as RFC-0044's reference | Every item recorded or listed as a simulator-health row; the scenes check passes against itself |
| 5 | `--json` on every subcommand, the guide section and `PASSES.md`; `lab-pass mcp` | Each subcommand's JSON checked against `PASSES.md`'s shapes; the MCP tools tested in-process as the Observatory's are; `start_pass` refuses a held lock; `make docs-validate` |

Steps 4 and 5 are independent: the reference pass can run before the interface is documented. Each
step passes `make ci-fast` (and `make check-boundaries`: nothing in Mission Control imports the
runner).

## 6. Not in this RFC

- Mission Control: it does not run, list or show test runs (section 2).
- The Observatory's pass column, filter and pass page, and its serving of pass records (and so its
  MCP reading them): after the reference pass, designed from what the hand comparison needed.
- Comparison tools beyond the Markdown table.
- Statistics beyond the rates: intervals and the run counts a small change would need.
- Real-robot passes.
- The external evaluation harness: a pass's challenge runs can be exported to it with
  `lab-scenarios` and `evh import-run` as today.

## 7. Open questions

1. The `mcp` dependency in `libs/runner` (4.9): the operator's approval.
2. Whether the duck's simulator and the LEGO robots' MuJoCo run one after another on one machine
   within one pass (the lock is one; the stacks are different): not verified.
3. What `simhost.checkout` gives as the build identity's `sim@` part for a LEGO host: not read.

## 8. The advisor's review, applied

F1 (Mission Control cannot drive a LEGO goal item: the runner owns it, 4.3), F2 (LEGO runs are not
repeatable: repeats measure spread, 3 and 4.7), F3 (Mission Control out, 2), F4 (tags in
`goal_run.name`, the index later, 4.5), F5 (the arm's identity, 4.2), F6 (frozen scenes with
`lab-scenarios`, 4.4), F7 (a pass runs from the arm's checkout; the pass is a smoke test where the
resolved values are the gate, 4.2 and 4.10), F8 (a cheaper order, section 5). From RFC-0044's
review, A4: a profile arm by `--profile-version`, not by changing the store's `current` (4.2).
