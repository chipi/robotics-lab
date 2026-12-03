# The platform: how the parts evolve with the Observatory, MVP v1 to v4

**Date:** 2026-12-03. **Asked by the operator, 2026-12-03:** reflect on how Mission Control and the
other parts evolve in parallel with the Observatory as we set the strategy. Builds on
[`OBSERVATORY-ROADMAP.md`](OBSERVATORY-ROADMAP.md) (the milestones),
[ADR-0031](../adr/ADR-0031-generalise-at-three-cases.md) (when an abstraction is built),
[RFC-0033](../rfc/RFC-0033-seams-and-standards.md) (the register of seams),
[RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md) (the pieces of MVP 2) and
[RFC-0034](../rfc/RFC-0034-onboarding-a-robot.md) (calibration). A proposal: nothing here is
decided beyond ADR-0031.

## The loop every milestone turns

Each milestone runs the same loop for a new robot or a new place:

1. **The navigator decides** (its planner, its rules controller), and records each decision with
   its reason.
2. **The runner and its evaluator** run a course and evaluate the run against the truth (the simulator's,
   or a reference on a real robot).
3. **The run store** records it all in one run file (MCAP, format 2).
4. **The Observatory** replays the run and measures the error terms.
5. **Mission Control** puts each measured term to the operator, who keeps or discards it.
6. **The profile** holds the kept terms, per variant (`sim`, `real`).
7. **The navigator and the scene generator** read the profile: the margins, the floor of the
   scenes.

A part that moves alone breaks the loop. A navigator rule the run does not record cannot be seen
in the replay. A term the Observatory measures but nothing keeps goes stale in a findings note.

## Three rules for moving together

1. **Every new behaviour ships with its record (proposed).** A navigator decision comes with an
   event and its reason in the run. A new sensor comes with its stream in the run and a view. A
   new robot is recorded before anything is generalised for it. Today's gap shows why: the
   runner's proximity alerts and contacts are in `result.json` only, not in the run file, so the
   replay cannot show them (Observatory v1 item 4).
2. **An abstraction across robots follows ADR-0031,** and its ledger is the platform's, below,
   because the abstractions cross the parts: the pose is in the navigator API, `ticks.jsonl`, the
   run format and the Observatory at once.
3. **A change to a seam follows RFC-0033:** its version, its shape and a test that runs both
   sides.

## Each part, by milestone

| Part | v1: the simulated duck | v2: the Burger in Gazebo | v3: the real duck | v4: the real Burger, SLAM |
| --- | --- | --- | --- | --- |
| Navigator and its rules controller (`robots/duck`, `duck_lab.nav`) | rules on the measured error budget; gating scenes above the floor (ADR-0030) | a differential-drive plugin; the lidar into the mapper; Nav2 as a comparison (RFC-0015) | real sensors; drops and stairs; the real variant's terms | the Burger's localization from SLAM; Nav2 as its own navigator |
| Mission Control (`apps/mission-control`) | keeps a course procedure's term (RFC-0034 question 3); from a run to its replay | the Burger's adapter through a ROS 2 connector (RFC-0025 §3.8) | the lease, STOP and deadman with the operator in the room; every real run recorded into the data folder | maps for SLAM missions (keep, load, name the rooms); goals on a SLAM map; missions (RFC-0030) |
| Runner and evaluator (`libs/runner`) | course procedures (`traversability`); proximity and contacts into the run file | the `gazebo-turtlebot3` host kind (RFC-0028) | no simulator truth: a reference (RFC-0034 question 1); contacts from the IMU or the operator | a map evaluated against a reference map |
| Simulator host and scenes (`libs/simhost`, `scenes/`, `runfile.scenefile`) | boxes; chapters 29 to 31 from the floor | a scene writer to Gazebo's SDF (RFC-0028) | the apartment as a measured floor plan with heights; its simulated twin | the reference map of the apartment and the building |
| Profile (`profile.json`, `runfile.profile`) | `error_budget.terms` (RFC-0034) | the Burger's profile; its sensors declared | `variants.real` filled from the physical round | the Burger's `variants.real` |
| Run store and format (`libs/runfile`) | proximity and contact events | ROS 2 bags in; the scan as a stream | height, pitch and roll, once ADR-0031's gate for the pose opens; long runs and retention | map snapshots; loop closures as events |
| Gate (`libs/gate`) | unchanged | the ROS 2 connector's last-hop watchdog (RFC-0025 §3.3) | the real duck's safety: the deadman, STOP | the same for the real Burger |
| Observatory (`apps/observatory`) | its v1 items ([roadmap](OBSERVATORY-ROADMAP.md)) | lidar, Gazebo truth, the first SLAM measure | no truth: a reference; height | the SLAM map and trajectory against a reference |

## The platform's ledger (ADR-0031)

One row per abstraction across robots: its axis, the seams it crosses (RFC-0033's register), the
cases with recorded runs, and the cases still needed. An abstraction is built when three cases that
differ on its axis are in hand.

| Abstraction | Axis | Seams it crosses | Cases in hand | Cases still needed |
| --- | --- | --- | --- | --- |
| Estimate against truth, for any quantity | where the truth comes from | truth reader (6), run format (8) | the duck's simulator (MuJoCo) | Gazebo (v2); an outside reference on a real robot (v3) |
| The pose | its dimensions | navigator API (1), `ticks.jsonl` (13), run format (8) | 2D on a flat floor (duck, NXT) | a legged robot on stairs (v3); the drone, six degrees of freedom |
| The world | what it is made of | scene file (12), host kind (5) | boxes | a Gazebo world (v2); a measured floor plan with heights (v3) |
| Sensors, declared | the sensor kinds | profile (16), run format (8) | the duck's 8x8 depth; the NXT's sensors | the Burger's lidar (v2) |
| A robot behind Mission Control | how it is driven | gate (3), NXT (15), Mission Control API (10) | the duck (robotd), the NXT (HTTP), `fake` | the Burger (ROS 2, v2) |
| Recordings in | the format | run format (8) | our runs; the NXT's CSV | a ROS 2 bag (v2); the drone's flight log |
| Views by what a run holds | what a run holds | Observatory API (9) | a 2D pose and a depth grid | a lidar scan (v2); height (v3 or the drone) |

The row "a robot behind Mission Control" is the nearest to its gate: the Burger is a third robot
that is driven differently, and RFC-0025 already plans the robot interface for it.

## Not covered

- No dates or costs. RFC-0025's robot interface (RFC-0026), profile v2 (RFC-0027) and the Nav2
  navigator contract (RFC-0029) are named there but not written.
- I read RFC-0025's piece tables, RFC-0033's register and the headings of RFC-0028, RFC-0030 and
  RFC-0032; not their full text, and not Mission Control's code.
- The old [roadmap](ROADMAP.md) of 2026-11-14 is not updated by this note.
- Rule 1 is my proposal, not a decision. The one ledger is decided (ADR-0031, decision 4).
