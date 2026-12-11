# RFC-0045: Datasets, arms and passes: the same runs before and after a change

**Status:** Draft, 2026-12-11, for the advisor's review (Fable 5.1), overseen by the operator.
Nothing is built.
**Date:** 2026-12-11
**Builds on:** [RFC-0030](RFC-0030-missions.md) (goals; its plan document, step 2, not built),
[RFC-0008](RFC-0008-challenge-course.md) (the challenge course),
[RFC-0042](RFC-0042-the-workshop.md) (the Workshop's proposals and its navigator A/B).
**Used by:** [RFC-0044](RFC-0044-simulator-and-real-values.md) (its reference pass, step 0).

## 1. Problem

A change to a robot's values (RFC-0044's build, a Workshop sensor finding, a model retune) is
judged by running the same scenarios before and after and comparing. Today that is done by hand
each time (EV3-NOPATH.md, baseline A): the scenarios, the robots and the counts are chosen anew,
the runs are not marked as belonging together, and the next comparison cannot repeat the last one.

What is needed is a mini evaluation harness inside the lab, for this one use: a fixed set of
scenarios, played by a system under test, recorded in the Observatory with what they were, and
compared by hand before any comparison tool is built.

## 2. Terms

- **Dataset:** a fixed list of scenarios for one or more robots, in a file in the repo. It does not
  change between the two sides of a comparison.
- **Item:** one scenario of a dataset: a robot, a challenge and seed, or a goal in a scene.
- **Arm:** the system under test: the code commit, each robot's merged profile, the simulator and
  its model files, Pollen's pins for the duck, any model a profile names. An arm is identified by
  those, recorded, never by a date or a name alone.
- **Pass:** one arm playing every item of a dataset once. Its runs are tagged with the pass.
- **Comparison:** two passes of the same dataset, item by item. By hand first (section 6).

## 3. What there is (main, 2026-12-11)

- **Duck challenges** are generated in code (`labrunner/challenges.py:733`), run by `lab-challenge
  <id> --runs N --seed S` (`labrunner/challenge.py:198`), which writes to the Observatory's data
  (`--miniview-data`). `lab-scenarios export` freezes challenges and seeds into canonical scenario
  files with a manifest of sha256s and the commit (`labrunner/scenarios.py:1-12`), for the external
  evaluation harness. Challenges need the robot's simulator folder; the NXT and EV3 have none
  registered (`labrunner/robots.py:60-67`).
- **NXT and EV3 goal runs** exist only as Mission Control tests: the prior-map goal through the door
  gap and the scene-mode goal (`apps/mission-control/tests/test_nxt_navigator_sim.py:70-71`,
  `test_ev3_navigator_sim.py:275-291`), started by `POST /goal-runs`, judged by the simulator's
  truth.
- **Mission Control** keeps goals in SQLite (`mission_control/store.py:60-67`); it has no file
  import for goals and no run command (`cli.py:71-95`). RFC-0030's plan document, a file of goals
  with order and budgets, is specified, not built (`RFC-0030:180-190`, `:685`).
- **Identity.** A run carries the build identity (`runfile/build.py:82-90`:
  `brain@<commit>+ctrl+walker+sim+tof-s<seed>`) and the profile it was evaluated with
  (`evaluator_profile`: path, checksum, version; `profilestore.py:154`).
- **The Observatory index** has no tag, label or group column (`runfile/index.py:48-49`) and no
  compare route (`observatory/mcp_server.py:164-173`).

## 4. Proposal

### 4.1 The dataset file

`datasets/<name>.json` at the repo root, reviewed like code:

```json
{"dataset": "profile-check", "rev": 1,
 "about": "The robots' simulated behaviour, for comparing before and after a profile change",
 "items": [
   {"robot": "duck", "challenge": 1, "seeds": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]},
   {"robot": "nxt-shooterbot", "scene": "apartment", "prior_map": true,
    "start": [-0.4, 2.3, 0.0], "goal": [1.0, 2.0], "repeats": 6},
   {"robot": "ev3-base", "scene": "apartment", "prior_map": true,
    "start": [-0.4, 2.3, 0.0], "goal": [1.0, 2.0], "repeats": 6}],
 "measures": ["outcome", "final_error_m", "duration_s", "stops", "contacts"]}
```

- Two item kinds: a challenge with seeds (the duck), a goal in a scene with repeats (any robot
  Mission Control drives in a simulator). More kinds are added when a dataset needs one.
- `rev` changes whenever an item changes; passes of different revs are not compared.
- **Freezing.** Challenges are code, so the same id and seed could draw a different scene on another
  commit. Each pass writes the scenes it played (the `lab-scenarios` canonical form for
  challenges, the scene file's sha256 for goals) into its record; a comparison checks the two
  passes played the same scenes and says so when they did not.

### 4.2 Running a pass

`lab-pass run <dataset> --label <words>` (libs/runner, beside `lab-challenge`):

- Refuses a dirty tree: an arm is a commit.
- Records the arm first: commit, each robot's merged sim profile checksum (from the profile store
  the run will use), Pollen's pins, `robot.xml` sha256 per LEGO robot, model sha256s.
- Plays each item under `scripts/sim-lock`: challenge items through the challenge runner, goal
  items through Mission Control's `POST /goal-runs` against the robot's simulated host.
- Tags every run (4.3) and writes the pass record: `<data>/passes/<pass id>.json` with the
  dataset, its rev, the arm, the label, the load average at start and end, and each item's run keys
  and outcome.
- A pass can be resumed: items already recorded are skipped.

### 4.3 Tags on runs

- A run's header gains a `pass` block: `{id, dataset, rev, item, seed_or_repeat, label}`.
  Additive to the run format.
- The Observatory index gains `pass_id`, `dataset` and `label` columns; the run list filters by
  them, and a pass page lists its runs by item.
- The label is free text ("reference before RFC-0044", "after RFC-0044 step 7"); the identity is
  the arm, not the label.

### 4.4 Mission Control

Mission Control lists the datasets and the passes, and starts a pass (`POST /passes {dataset,
label}`), running the same code as `lab-pass`. This is the operator's "load the instructions for a
run" from a file. It comes after the CLI (section 7, step 4).

### 4.5 The first dataset: `profile-check`

- Duck: challenges 1 to 5, seeds 1 to 10 (50 runs).
- NXT and EV3 on MuJoCo: the prior-map goal through the door gap and the scene-mode goal, six
  repeats each (24 runs).
- The Track3r and Spike3r have no simulator and are not in it.

Used by RFC-0044 (the reference pass before its step 1, the same dataset after its step 7), and
afterwards by any change that can move a robot's behaviour: a Workshop proposal (RFC-0042 §3.7, in
place of its `lab-challenge --profile` A/B), a model retune, a new learned policy.

## 5. How an arm's profile is chosen

A pass runs each robot on the profile its machine's profile store makes current (RFC-0043, RFC-0044
section 4.4). An arm that differs only in a profile is a stored profile version made current for
the pass, not a flag. The pass records the version and checksum it ran.

## 6. Comparing by hand, first

`lab-pass compare <pass A> <pass B>` writes one Markdown table per robot: per item, each pass's
outcome and measures side by side, the rates per item and per robot, and the scenes check (4.1).
Nothing more. The two passes are then opened in the Observatory run by run where a row differs.
Whatever the hand comparison needed and the Observatory could not show is added to EV3-NOPATH.md's
"What comparing two runs needed", the input for the comparison feature later.

## 7. Steps

| Step | Changes | Validation |
| --- | --- | --- |
| 1 | The dataset format, its loader and validator; `datasets/profile-check.json` | Unit tests: a valid file loads; an unknown key, an unknown robot, an unknown challenge, a goal outside its scene are refused |
| 2 | The `pass` block in the run header; the index columns; the run list's filter and the pass page | `make test-libs test-observatory test-observatory-pages`: a tagged run indexes with its pass; an untagged run reads as before |
| 3 | `lab-pass run` and `lab-pass compare`, the pass record, the arm record, resume | A two-item dataset (one duck challenge seed, one NXT goal) run end to end under the simulator lock; its runs tagged; compare of a pass with itself shows no difference; a dirty tree refused |
| 4 | Mission Control: list datasets and passes, start a pass | `make test-control test-control-page` against the fake robot |
| 5 | The first reference pass: `profile-check` on main, labelled as RFC-0044's reference | The pass record complete; every item recorded; the scenes check passes against itself |

Step 5 is RFC-0044's step 0. Steps 1 to 3 are enough for it; step 4 can follow.

## 8. Not in this RFC

- Comparison tools beyond the Markdown table (designed later from the hand comparisons).
- Statistics: rates over 6 or 10 runs show large changes only; a rate's interval and the counts a
  small change would need are for the comparison feature.
- Real-robot passes (a dataset item on a real robot, the guardrails it needs).
- The external evaluation harness: a pass's runs can be exported to it with `lab-scenarios` and
  `evh import-run` as today; nothing here replaces it.
- RFC-0030's plan document: a dataset is not a mission plan; if the plan document is built, a goal
  item may name one.

## 9. Open questions

1. `datasets/` at the repo root, or under `docs/` or `libs/runner/`? Recommendation: the root, as
   `scenes/` and `robots/` are: data the lab runs on.
2. Does `lab-pass` live in libs/runner and call Mission Control's API for goal items, or in Mission
   Control? Recommendation: libs/runner, which already runs challenges, records the build identity
   and knows the simulator hosts; Mission Control calls it (4.4). Check against the package
   boundaries (`scripts/check_boundaries.py`).
3. Can Mission Control drive the NXT's and EV3's simulated hosts outside a test (the tests start
   their own stacks on free ports)? Not checked; step 3 depends on it.
4. Are the LEGO goal runs repeatable (MuJoCo deterministic for the same start), so that six
   repeats measure the same thing six times, or do they need a seed? Not checked.
