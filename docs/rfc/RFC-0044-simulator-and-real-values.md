# RFC-0044: The simulator and the real robot: one value until a measurement separates them

**Status:** Draft, 2026-12-11, for review and discussion. Theory only: nothing here is built, and
no profile value changes because of it.
**Date:** 2026-12-11
**Builds on:** [RFC-0020](RFC-0020-robot-profiles-and-plugins.md) (robot profiles and their
`variants`), [RFC-0034](RFC-0034-onboarding-a-robot.md) (an error-budget term carries value, stat, n,
procedure), [RFC-0043](RFC-0043-sensor-profiles-and-units.md) (a sensor model's facts and one unit's
calibration), [ADR-0039](../adr/ADR-0039-lego-simulated-in-mujoco-only.md) (the LEGO robots are
simulated in MuJoCo only).

## 1. Motivation

Two problems:

1. **No value is measured on a real robot, and it is unclear which defaults to trust.** All 88
   values in the profiles are simulator measurements, datasheet figures or assumptions
   ([ROBOT-DEFAULTS.md](../wip/ROBOT-DEFAULTS.md)). A real NXT, EV3 or duck would drive on
   simulator-tuned numbers.
2. **There is no agreed way to bring a real measurement in.** Nothing says where a measured value
   is recorded, whether it replaces the shared value, or what it does to the simulator. So every
   change becomes an ad hoc decision, and simulator results can drift from the real robot unseen.

## 2. What there is (main, 2026-12-11)

- **Variants.** A profile has a base and `variants.sim` and `variants.real`; a variant is laid on
  the base (`merge_variant`, `libs/runfile/src/runfile/profile.py:448`). The validator already
  demands `measured` and `why` in a block whose number differs between variants (`profile.py:12`).
- **What differs today.**
  - The duck's sim variant holds its error-budget terms, measured in the simulator.
  - The EV3 base's and the NXT's sim variants describe the simulator's subsystems.
- **Simulator-side files.** The duck's `calibration/sim.json` holds what the Pollen simulator was
  measured to do (odometry scale, the pivot's creep, the ToF's pitch and range kind). The MuJoCo
  robot files (`robot.xml`) hold the models' physics: friction, motor gains, masses. Every one of
  those is an assumption (ROBOT-DEFAULTS section 4).
- **Measuring tools.** The NXT's D1 checklist and the duck's `lab-measure-range` and
  `lab-measure-walk` exist; none has been run on a real robot.

## 3. Two kinds of number

1. **Robot values,** which the navigator and Mission Control read: speeds, turn rates, footprint
   and margins, sensor range, cone and latency, stop distances. They live in `profile.json`.
2. **Model values,** which make the simulator behave: friction, motor gains, masses, sensor ray
   fans, noise. They live in the simulator's files (`robot.xml`, `calibration/sim.json`, Pollen's
   setup).

A robot value describes the robot. A model value is the simulator's attempt to be that robot.
When the two disagree, the simulator is testing a different robot from the one the profile
describes.

## 4. The position

1. **The simulator stands in for one real robot.** A difference between the simulator and the real
   robot is a defect of the model, to be made smaller, not a feature to keep.
2. **One value per robot value, by default.** The base profile holds it; the simulator and the
   real robot both use it. `variants` stay empty of robot values until a measurement on the real
   robot gives a reason.
3. **No value changes without a measurement.** A new estimate, a datasheet or a rule of thumb is
   recorded beside a value (its `measured` text says what it is) but does not replace a value the
   lab's runs are built on.

## 5. The process

### 5.1 The starting point

- A robot's starting values are the values its runs use today. They are the baseline every result
  so far was measured against.
- Each carries a `measured` text that says what it is: simulator-measured, datasheet, calculated,
  or assumed. The research in ROBOT-DEFAULTS.md fills those texts; it changes no number.
- Where the profile and the simulator's model disagree today, the starting value is the one the
  simulator actually does, so the profile describes the robot the runs have tested.

### 5.2 Discovering a real value

- A real value comes from a calibration session on the real robot, by a written protocol (the
  NXT's D1 checklist, the duck's measuring scripts, ROBOT-DEFAULTS section 6 for the rest).
- A session's result is a record: the value, the statistic, n, the procedure, the date, the unit
  measured (RFC-0043's unit record), and the raw data's location. RFC-0034 already uses this shape
  for the error budget; the same shape serves every robot value.
- Until a robot value is measured, the real robot runs on the shared value. Caution on a first real
  run comes from the guardrails (speed cap, deadman, the operator's hand), not from changed numbers.

### 5.3 A measured real value

- **It agrees with the shared value** within the procedure's tolerance: the `measured` text
  records the session; nothing else changes.
- **It differs:** the real value goes into the profile, and then the simulator is brought to it.

### 5.4 Bringing the simulator to the real robot

- **First choice: retune the model.** Change the model values (a motor gain, a friction, a sensor
  latency or cone) until the simulator reproduces the measured real value by the same procedure,
  run in the simulator. The robot value is then one value again, in the base profile.
- **Second choice: a sim variant.** Only when the simulator cannot reproduce it (the engine lacks
  the effect, or retuning breaks something measured earlier), the simulator keeps its own value in
  `variants.sim`, with `measured` saying what the simulator does and `why` saying why the model
  cannot follow.
- **Either way, the runs move.** A retuned model or a new value changes simulator behaviour, so the
  closed-loop tests and recorded baselines are run again before and after, and the change is landed
  with that comparison.

## 6. What the rules check (proposed)

- **The profile is the only source.** A robot value reaches the code only through the profile,
  merged for its variant (`load_profile(robot, variant)`). No constant in code, command-line flag,
  host or robot file, or separate calibration file may set or override one. A lint rule fails on
  such overrides, and a test checks that a simulated robot runs with exactly its merged sim profile.
- A robot value that differs between `variants.sim` and `variants.real` (or the base) needs a
  calibration record behind the real side and a `why` on the sim side. Today's validator checks
  only that `measured` and `why` are present.
- A robot value's `measured` text names its kind: simulator-measured, datasheet, calculated,
  assumed, or measured on the real robot (with the record).

## 7. Decisions for discussion

1. **Where calibration records live:** beside the robot (`robots/<robot>/calibration/real/`), or as
   RFC-0043's unit records. Recommendation: RFC-0043's unit records, so one physical unit's
   measurements stay together.
2. **Retune or sim variant as the default** (section 5.4). Recommendation: retune first.
3. **The duck.** Its simulator is Pollen's, which the lab patches but does not own. Retuning there
   means a patch to Pollen's setup; say whether that is acceptable or the duck uses sim variants.
4. **ROBOT-DEFAULTS.md (on main since d7b23116):** keep it as the research input to 5.1's
   `measured` texts, or remove it.

## 8. Not covered

- The measuring protocols themselves (ROBOT-DEFAULTS section 6 drafts them; each needs its own
  review before a session).
- Test tiers and which simulator runs gate a change (the earlier test-tier RFC, now unwritten).
- Values that are the lab's own choices rather than physics (goal tolerances, guardrail limits):
  they are policy, the same in the simulator and on the robot by definition.
- Noise models: how noisy the simulator's sensors should be is a model value, retuned by 5.4 once
  real noise is measured.
