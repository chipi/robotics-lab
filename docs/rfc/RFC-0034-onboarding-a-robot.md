# RFC-0034: Onboarding a robot (commissioning), calibration procedures that write its error budget into the profile

**Status:** Proposed
**Date:** 2026-12-03
**Builds on:** [RFC-0020](RFC-0020-robot-profiles-and-plugins.md) (one profile per robot, a variant
per environment, every measured number with `measured` and `why`),
[RFC-0012](RFC-0012-look-far.md) §2.3 (each robot's calibration supplies the numbers, the error
budget among them), `libs/runner/CONTRACT.md` 1.3 (the navigator API's `calibration.*`),
[ADR-0027](../adr/ADR-0027-simulator-first.md) (simulator first),
[ADR-0030](../adr/ADR-0030-scenes-from-the-error-budget.md) (scenes from the error budget).
**Asked by the operator, 2026-12-03:** "we have an opportunity to develop a little methodology on how
to onboard a robot ... how do we materialize the results of these learnings? I feel it should be
part of the profile ... we have to have 2 calibration sets per robot, once in sim, once in the
physical world."
**Evidence:** read at 1c8b548: `robots/duck/profile.json`, `libs/runfile/src/runfile/profile.py`
(`validate_profile`, `merge_variant`), `robots/duck/src/duck_lab/nav/calibration.py`, CONTRACT.md
1.3. What I did not verify is in section 8.

## 1. Motivation

What the lab has learned about the duck's errors since 2026-11-14 sits in three places: some numbers
in the profile with their `measured` text (odometry, the pivot's in-place rotation drift per full
turn, the depth sensor's mount), most in `docs/wip/LEARNING-ARC-FINDINGS.md` prose, and the
scripts that measured them in session scratchpads. ADR-0030 needs those numbers to set which
scenes gate milestone A, and a hand-copied number in an ADR goes stale the day a term shrinks. A
second robot, or the real duck, would start from nothing: no list of what to measure, in what
order, or against what reference.

## 2. What exists

| Piece | Where | State |
| --- | --- | --- |
| One profile, a variant per environment | `profile.json` `variants: {sim, real}`, `merge_variant` | built; `real` is empty |
| A strict validator | `runfile.profile`: unknown fields are errors at every level; a number a variant changes needs `measured` and `why` in its block | built |
| The `error_budget` block | `profile.json` (base): 14 derived margins and rings (`cliff_stop_m`, `corridor_m`, `drop_lethal_m`, ...) | built; RFC-0020 meant them "derived from" the following error, localization error p95, in-place rotation drift and corner cutting, and those measured terms never landed in it |
| Calibration motions | navigator API `calibration.*` (`nav/calibration.py` `STEPS`) | built; one motion, `odometry_scale` |
| The reference | the runner adds the host's ground truth (`{by, distance_m, from, to}`, a distance); on a real robot the operator's tape | built for `odometry_scale` only |
| Keeping a value | Mission Control's `keep`: the operator keeps or discards, and it saves a new profile version (`profiles.save`) | built for `odometry_scale`; it does not change the committed `profile.json`, whose `variants.sim` numbers are edited by hand |
| The error terms ADR-0030 uses | findings prose, scratchpad scripts | not in the profile, not reproducible by a command |

The shape is right: a procedure measures, a reference gives the ground truth, the operator keeps
it, the value lands in the variant. What is missing is the measured terms in the profile, the
characterization tests that measure a term over many runs rather than one calibration motion, the
order, and one answer to which store a kept value goes to (open question 2).

## 3. Proposal

### 3.1 The measured terms, inside `error_budget`

`error_budget` keeps its 14 derived margins, unchanged (ADR-0030 decision 3), and gains a sub-block
`terms`: the measured quantities the margins are meant to come from, one shape for every term so a
reader needs no per-term code:

```json
"error_budget": {
  "cliff_stop_m": 0.60,
  "...": "the 14 margins as today",
  "terms": {
    "localization_lateral_m": {"value": null, "stat": "p95 near obstacles", "n": 0,
                               "procedure": "localization_error", "measured": "not measured",
                               "why": "..."},
    "min_passage_width_m": {"value": null, "stat": "narrowest passage (a diameter), success rate at least 9 of 12",
                            "n": 0, "procedure": "traversability", "measured": "not measured",
                            "why": "..."}
  }
}
```

- `value` is a number or `null` (not measured); `stat` says which statistic it is (`mean`, `p95`,
  `max`, or a procedure's own rule); `n` how many samples or runs; `procedure` which one measures it.
- Every term carries `measured` (how, when, at which commit) and `why`, so the validator's rule for
  a number a variant changes holds per term.
- The base block's terms are `null` (the real duck's state); `variants.sim` carries the simulator's.
  Numbers already elsewhere (the circumscribed radius (walking), the odometry scale) are
  referenced, not copied.
- Terms: `localization_lateral_m` (the lateral localization error), `map_discretization_m` (the
  occupancy grid's discretization error), `cross_track_m` (cross-track error, or path-tracking
  error), `rotation_drift_m` (in-place rotation drift) and `min_passage_width_m`. Localization error
  splits into a longitudinal (along-track) and a lateral part, and over a whole run is the absolute
  trajectory error (ATE); a door reads the lateral part. The floor (the minimum passage width) is
  **measured** by its own procedure and **compared** with the sum of the other terms; it is not
  derived from them, because the rules that refuse at doors read the distance ahead and the pivots'
  history as well as the width (ADR-0030).

### 3.2 Two kinds of procedure

- **Calibration motions**: one scripted motion, one number, through `calibration.*`. One exists. A
  new one is not free: `rotation_drift` measures a lateral offset, not a distance, so it needs a step
  list in the navigator (`STEPS`), a rule in Mission Control (`RULES`), and a reference the runner
  pairs for an offset (CONTRACT 1.3 defines a distance only).
- **Characterization tests** (new): a batch of challenge runs on a named calibration course, then an
  analysis over their records that writes one term. Each names its course (challenge, seeds, a set
  parameter such as `--gap-m`), its run count, its statistic, its rule for a sound batch (rtf,
  ground truth paired), and the term it writes. ADR-0030's sweep is the first: `traversability`,
  challenge 24 with its gap set, 12 seeds a gap, writes `min_passage_width_m`.

A characterization test runs under the simulator lock (today a script around `lab-challenge`); its
analysis is a committed tool with a test on recorded runs, not a scratchpad script. Its result goes
to the operator as a proposed change to the profile with the numbers behind it.

### 3.3 The commissioning ladder

In order; each step's procedure assumes the ones before it:

1. **Body**: footprint, circumscribed radius (walking), overhead clearance (from the model's
   meshes in the simulator; a tape on the real robot).
2. **Odometry scale** (`odometry_scale`, calibration motion; built).
3. **In-place rotation drift** (`rotation_drift`, calibration motion).
4. **Depth sensor mount**: pitch offset and range kind (today `sim/probes/floor_fit.py`; becomes a
   characterization test on flat floor).
5. **Map discretization error** (`map_discretization`, characterization test): the map's room
   against the ground truth's beside known walls.
6. **Localization error near obstacles** (`localization_error`, characterization test): over runs,
   ticks within 0.30 m of an obstacle.
7. **Cross-track error** (`cross_track`, characterization test): the ground truth against the
   planned path.
8. **Traversability** (`traversability`, characterization test): the floor (minimum passage width),
   measured, then compared with the sum of steps 1 and 5 to 7 (ADR-0030). A floor well above the sum
   names a rule that does not read width.

Then the robot's gating scenes (those inside its operational design domain, ODD) are drawn from its
floor, and its milestones are run on them.

### 3.4 Two rounds: the simulator, then the physical robot

The ladder runs first in the simulator into `variants.sim` (ADR-0027), then on the physical robot
into `variants.real`. The procedures and analyses are the same; the reference differs. In the
simulator it is the host's ground truth. On a physical robot step 1 and the distance of step 2 can
use the operator's tape (CONTRACT 1.3 allows it for a distance); steps 3 to 8 need the robot's
true pose, which no physical host has today. That is open question 1.

### 3.5 When to calibrate again

A term is re-measured when what it depends on changes: the localiser or mapd's settings (5, 6), the
follower (7), the locomotion plugin or the walker's policy (2, 3, 7), the body or the sensor's mount
(1, 4). Each term's `measured` names the commit it ran at, so a review can see which terms predate a
change. The floor is re-run after any term moves.

## 4. Steps, each with its test

1. The schema: `error_budget.terms` in `runfile.profile` with the one term shape; tests that the base
   and both variants validate, that a variant's term overrides the base's, and that a term without
   `measured` or `why` is refused.
2. `variants.sim.error_budget.terms` filled from the measurements already made, each with its
   source; the floor `null`.
3. The characterization-test runner and the `traversability` analysis, tested on the sweep's records.
4. The floor written from the sweep, by the operator's keep, to the store open question 2 settles.
5. The scene generator reads the floor: `labrunner.challenges` reads no profile today
   (`labrunner.geometry.profile()` does, the `sim` variant), so this adds that read; a physical
   robot's scenes are built on a floor, not generated.
6. `rotation_drift` as a calibration motion: the navigator's steps, Mission Control's rule, the
   offset reference.
7. The remaining characterization tests (steps 4 to 7 of the ladder), one at a time, each
   replacing a findings number.

## 5. Alternatives considered

- **Keep the numbers in the findings.** Rejected: nothing reads them, they go stale, and a second
  robot inherits prose.
- **A new top-level block beside `error_budget`.** Rejected: RFC-0020 already put the terms in
  `error_budget` ("the margins and rings are derived from it"); a second block would split what
  belongs together.
- **A separate calibration file per environment.** Rejected: RFC-0020 replaced
  `calibration/<robot>.json` with the profile's variants for this reason.
- **Calibrate only on the physical robot.** Rejected: the simulator round is where the procedures
  and analyses are made and tested, at no risk to hardware (ADR-0027).

## 6. Open questions

1. **The physical robot's reference for steps 3 to 8.** Options: a measured course with taped marks
   and known box positions (positions only at the marks); an overhead camera with fiducials (whole
   runs; new hardware and a dependency); motion capture (costly). Not decided here; it matters when
   the physical round starts.
2. **Which store a kept value goes to.** Mission Control saves profile versions; the repo's
   `profile.json` is edited by hand. Recommendation: the committed `profile.json` for the simulator's
   terms (reviewed and versioned with the code they measured), Mission Control's versions for the
   physical robot's, until one path writes both.
3. **Do characterization tests go through Mission Control like calibration motions?**
   Recommendation: yes, the operator keeps or discards every profile change, as for
   `odometry_scale`.
4. **One floor, or one per scene kind** (a door, clutter)? Recommendation: one, until a sweep on a
   second layout disagrees with the first by more than a bin.

## 7. What this does not change

The 14 derived margins in `error_budget` and the rules that use them (ADR-0030 decision 3), the
calibration API's existing methods, and how a variant is chosen (the host's kind).

## 8. Not covered

- The validator's leaf kinds for a term object (`_leaf` in `runfile.profile` has no kind for it yet;
  step 1 adds one).
- How Mission Control would show a characterization test's result; its calibration page was not
  read.
- The real duck's circumscribed radius, pivot and sensor: none measured (`profile.json` says so per
  number).
- The cost of steps 4 to 7 in simulator hours.
