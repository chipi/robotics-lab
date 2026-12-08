# ADR-0037 — A robot is onboarded by procedures that write its measured error budget into its profile, in two rounds

**Status:** Accepted by the operator on 2026-12-03, as [RFC-0034](../rfc/RFC-0034-onboarding-a-robot.md)
revised ("accepted revisited 034"). Written as an ADR on 2026-12-08. A design record, not an
architecture ADR.
**Date:** 2026-12-08
**Context documents:** [RFC-0034](../rfc/RFC-0034-onboarding-a-robot.md) (sections 3 and 4),
[ADR-0030](ADR-0030-scenes-from-the-error-budget.md) (scenes from the error budget),
[ADR-0034](ADR-0034-one-version-of-each-file-format.md) (one version of the profile),
[ADR-0027](ADR-0027-simulator-first.md) (simulator first),
[RFC-0020](../rfc/RFC-0020-robot-profiles-and-plugins.md) (a profile per robot, a variant per
environment)

## Context

What the lab had learned about the duck's errors sat in three places: a few numbers in the profile
with their `measured` text, most in `docs/wip/LEARNING-ARC-FINDINGS.md` prose, and the scripts that
measured them in session scratchpads. ADR-0030 needs those numbers to set which scenes gate a
milestone, and a number copied by hand into an ADR goes stale the day a term shrinks. A second
robot, or the real duck, would start from nothing: no list of what to measure, in what order, or
against what reference.

The operator, 2026-12-03: "we have an opportunity to develop a little methodology on how to onboard
a robot ... how do we materialize the results of these learnings? I feel it should be part of the
profile ... we have to have 2 calibration sets per robot, once in sim, once in the physical world."

## Decision

1. **A robot's measured errors are in its profile**, in `error_budget.terms`, beside the 14 derived
   margins, which do not change. Each term is one record: `value` (a number, or `null` when not
   measured), `stat` (the statistic, and what `n` counts), `n`, `procedure` (which one measures it,
   `null` when derived), and its own `measured` and `why`. The numbers are not kept in findings
   prose, and not copied into other documents; a reader of the profile needs no code per term.
2. **A term is named after the statistic computed** (the operator): `plan_loss_m`, `normal_error_m`,
   `cross_track_m` are measured; `map_discretization_m` and `rotation_drift_m` are not yet. No
   measured term is derived from another.
3. **The floor** (`min_passage_width_m`, ADR-0030) is recorded as derived (twice the reach plus the
   plan loss, 0.46 m), and becomes measured when a sweep finds a gap that fails.
4. **Two kinds of procedure.** A *calibration motion*: one scripted motion, one number, through the
   navigator API's `calibration.*`. A *characterization test*: a batch of challenge runs on a named
   calibration course, then a committed analysis over their records that writes one term; it names
   its course, run count, statistic and rule for a sound batch, runs under the simulator lock, and
   its result goes to the operator as a proposed change to the profile with the numbers behind it.
5. **The commissioning ladder**, in order, each step assuming the ones before: body (footprint,
   reach, overhead clearance); odometry scale; in-place rotation drift; depth sensor mount; map
   discretization error; plan loss and localization error near obstacles; cross-track error;
   traversability (the floor).
6. **Two rounds.** The ladder runs first in the simulator into `variants.sim`, then on the physical
   robot into `variants.real`. The procedures and analyses are the same; the reference differs: the
   host's ground truth in the simulator, the operator's tape (a distance only) on a robot.
7. **A term is measured again when what it depends on changes** (the localiser, the follower, the
   locomotion plugin, the body or a sensor's mount). Each term's `measured` names the commit it ran
   at, so a review sees which terms predate a change. A derived floor is recomputed when a term in
   its formula moves.
8. **The operator keeps or discards each change.** For the simulator a kept value goes to the
   committed `robots/<robot>/profile.json`, reviewed and versioned with the code it measured.

## Consequences

Positive:

- A new robot has a list of what to measure and in what order; a number has a source, a statistic
  and a commit.
- The scene generator reads the floor from the profile, so a shrunk error term moves the scenes
  without an edit to a document.

Negative:

- A characterization test costs simulator hours (not measured); the real robot's rounds need a
  reference no physical host has today.
- Terms are added as single values, not a joint distribution (ADR-0030, "Not covered").

## Alternatives considered

- **Keep the numbers in the findings:** nothing reads them, they go stale, a second robot inherits
  prose.
- **A new top-level block beside `error_budget`:** it would split what RFC-0020 put together.
- **A flat block, a number per term with one `measured` and `why`:** rejected by the operator on
  2026-12-03; a term measured again alone could not say so.
- **A calibration file per environment:** RFC-0020 replaced it with the profile's variants.
- **Calibrate on the physical robot only:** the simulator round is where the procedures are made and
  tested, at no risk to hardware.

## Built

Partly (RFC-0034 steps 1, 2, 4 and 5 done 2026-12-03; checked 2026-12-08). Built: the term record
(`libs/runfile/src/runfile/profile.py`, `TERM`, `Terms`); `variants.sim.error_budget.terms` in
`robots/duck/profile.json` (the plan loss 0.113 over 192 runs, the normal error 0.089 and the
cross-track error 0.060, each `clearance`; the floor derived; the two unmeasured terms `null`);
`observatory clearance`; the one calibration motion, `odometry_scale`; the scene generator reading
the floor (challenges 29 to 31). Not built: the characterization-test runner and the `traversability`
analysis (step 3), `rotation_drift` as a motion (step 6), the other characterization tests (step
7), any value in `variants.real` (it is `{}`), the physical robot's reference and store (RFC-0034
questions 1 and 2). The sim terms were measured before RFC-0035's A1 changed the odometry; the plan
loss is to be measured again ([ADR-0030](ADR-0030-scenes-from-the-error-budget.md), amended
2026-12-08).

## Inventory

RFC-0034-1 to -3 and -5 to -10 ([the inventory](INVENTORY.md)).
