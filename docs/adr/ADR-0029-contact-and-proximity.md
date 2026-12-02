# ADR-0029 — Contact is MuJoCo's collision on the recorded pose; the footprint circle is a proximity alert

**Status:** Proposed (the operator approved the plan in chat on 2026-12-02: "We should definitely be
able to know if real contact or our proximity alarm", "lets also adjust terminology to use
proximity alert and contact"; the details below are for their review)
**Date:** 2026-12-02
**Context documents:** [ADR-0015](ADR-0015-scenario-runner.md) ("No contact list": truth is the
trunk pose), [`docs/wip/LEARNING-ARC-PLAN.md`](../wip/LEARNING-ARC-PLAN.md) (smaller margins; the
real-touch check), `libs/runner/CONTRACT.md` 1.9 (`conditions.clearance_m`)

## Context

The referee (`labrunner.judge`) fails a run with `contact` when the trunk's centre comes within
`footprint.radius_m` (0.083 m) of a box's outline. That is a circle round the trunk, not the
body: the duck reaches 0.075 m forward and 0.071 m to the side standing (Pollen's collision meshes).
ADR-0015 took the circle because the body server exposes no contact list.

The circle and the body disagree, both ways, in the records:

- Of 17 referee contacts across the margin labs (2026-12-01 and 02), the duck's convex outline at the
  truth pose overlapped the box in 9 (1 to 7 mm), came within 1 mm in 3, and stayed 4 to 10 mm clear
  in 5 (`real_touch.py`, the outline at two keyframes).
- The operator's goal: "minimise margins to avoid actual contacts and to put proximity alarms in good
  places we can use them to plan and validate navigation and controls". A margin sweep needs to know
  whether the body touched, and a near pass is information, not a failure.

What exists now (commit 5fe7a08): the truth records the body server's 15 joint positions per sample;
a challenge run keeps the world it simulated (`scene.xml`); `robots/duck/sim/contacts.py` poses
Pollen's model at every sample and runs MuJoCo's collision (`make test-contacts`). It runs in
Pollen's venv: MuJoCo is in no repo venv.

## Decision

1. **Contact** is a duck collision geom penetrating an obstacle (a world box whose top is above the
   floor) by MuJoCo's collision on a recorded truth sample. It fails the run. It is checked after the
   run, by the robot's checker (`contacts.py`, run with the host's MuJoCo python), from the run's
   `truth.jsonl` and `scene.xml`. The result records `contact`: `{checked, samples, first_t, deepest_m,
   obstacle, part}` and `gap_m` per nearby obstacle (the body's smallest distance to it).
2. **Proximity alert** is the footprint circle: the trunk's centre within `footprint.radius_m` of an
   outline. It is recorded (`proximity`: its first time, the obstacle, the distance) and fails
   nothing. It no longer takes the judge's one `broken` slot, so it cannot hide a fall or a drop
   after it. `min_clearance_m` and `nearest` stay as they were.
3. **No check, no verdict.** A run whose contact check could not run (no joints recorded, no
   `scene.xml`, the checker failed) has `pass: null` and `no_verdict: "contact_unchecked: <why>"`,
   as `rtf_low` does. A host with no checker at all (the NXT, a real robot) judges contact by the
   circle as before, and its result says `contact.by: "circle"`.
4. **Old results stay comparable**: a circle contact is `min_clearance_m < footprint.radius_m`, which
   every result already has. A tally reports both columns.

## Consequences

**Positive.** A margin can be lowered until the body touches, and the run says which part touched
which box and how deep. The proximity alert stays where it was, so a lab can count near passes and
contacts separately, and move the alert (a profile threshold) without changing what fails.

**Negative.** A touch shorter than one truth period (50 ms at 20 Hz) between two samples is missed;
the backlash hinges (±1°) are not recorded and sit at 0. The check needs the host's Pollen venv; a
lab on a host without it gets the circle. A run takes about 10 s more (1,000 to 1,600 samples).

**Neutral.** Pass rates from before this change counted circle contacts as failures; a comparison
across the change recomputes one side from `min_clearance_m`.

## Alternatives considered

- **A contacts op in the body server.** Exact (every physics step), but Pollen's code: a patch the
  operator applies on each host (`scripts/host-setup`). Kept as the later step if the 50 ms sampling
  misses touches that matter.
- **A larger circle or the outline at two keyframes** (`real_touch.py`): cheaper, but still a guess
  at the legs and head; the recorded joints make the guess unnecessary.
- **A live check that stops the goal on contact.** The circle never stopped a run (`STOPS` is fall and
  bounds), so a post-run check changes no run's course; live stopping can come with the body
  server op.
