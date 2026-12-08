# LEGO v1: three robots in MuJoCo, in Mission Control, with sim runs

**Date:** 2026-12-08. **Asked by the operator:** "first pass on these 3 models, build them into
MuJoCo, integrate, define profiles in control tower, and we try to do some sim runs ... prepare the
ground so that later I can be more engaged on physically playing with these robots and using our
tooling while we are building MVP v2." Design: [RFC-0037](../rfc/RFC-0037-lego-in-mujoco.md).

## The three robots

| Robot | Built from | Runs behind | State |
| --- | --- | --- | --- |
| NXT Shooterbot (tracked) | NXT 2.0 set, owned and modelled | nxt-web | in MuJoCo (1997f0e), in Mission Control, a run recorded |
| EV3 two-wheel base | Rebrickable MOC-155950 (jbeisser) on 31313; ultrasonic forward, gyro on the back instead of the line follower (operator, 2026-12-08) | the EV3 gate | model being placed |
| NXT arm | a 3-motor arm (turntable, lift, claw); candidate: [nxtprograms.com Robot Arm](https://nxtprograms.com/robot_arm/index.html), parts against 9797 + 9648 not checked | nxt-web, the second NXT brick | not started |

All physical numbers are assumptions until the operator weighs and measures the built robots
(RFC-0037 step 6): assumptions first, then fine-tuning in parallel with MVP v2.

## What "a sim run" means in this pass

Mission Control has no navigator for the LEGO robots (`nxt.py`: "the NXT has no navigator"); goal
runs come with the robot-generic navigator of MVP v2 (RFC-0025 step 5b). Here a run is driven by
hand from Mission Control or by a script (the RFC-0037 comparison drives), recorded with truth, and
opened in the Observatory.

## Steps

1. **NXT Shooterbot in Mission Control on MuJoCo:** the host kind `nxt-mujoco-sim` (RFC-0037 step
   4) beside `nxt-kinematic-sim`; a robot file (`robots.nxt-mujoco/`); a driven run recorded with
   truth and opened in the Observatory.

   **Built (2026-12-08):**

   - The host kind `nxt-mujoco-sim` (`libs/simhost/src/simhost/nxt.py`, `kinds.py`): one module,
     two kinds that differ only in `Kind.engine`; `reset` passes `--engine kinematic` or `--engine
     mujoco` to nxt-web. Its parse refuses the file, naming `uv sync --extra mujoco`, when MuJoCo
     does not import in nxt-web's own venv (asked of that interpreter, not of simhost's).
   - The engine is in the run: nxt-web's recorder writes `simulator: {"engine": ...}` into the run
     record (`runfile.adapters.nxt.run_record`), and the Observatory's run view carries it
     (`runfile/store.py` whitelist). Hardware and fake runs have no `simulator` key.
   - The robot file `apps/mission-control/robots.nxt-mujoco/nxt-mj-1.json`: the registered
     shooterbot in the installation's sim variant (so Mission Control does not call it a real
     robot), label "NXT Shooterbot (MuJoCo)", one difference from `nxt-1`: `full_turn_rps` 1.85,
     because MuJoCo's tracks turn 3.7 rad/s at 100 percent, so 1 rad/s asked is 1 rad/s made
     (the profile's 1.5 would give about 1.2). The profile's sim description now names both
     engines and says the numbers are assumptions.
   - `tests/sim_nxt.py --kind nxt-mujoco-sim`, `make sim-nxt-mujoco` (not in CI, as `sim-nxt`
     is not): all six scenarios PASS on MuJoCo (41 checks); the 15 cm stop fired with the sensor
     at 0.14 m and the robot's centre at y = 2.70 for a wall face at 2.94.
   - A recorded drive of each kind (`record_nxt_run.py`, `shot_nxt_run.py` here; a scratch
     installation and data folder under `/tmp/lego-v1`, nothing of the operator's read): forward
     to the wall stop, 1.57 s turn left at 1 rad/s asked, forward 3 s or to a stop. Runs
     `nxt/apartment/run-20261208-094125` (MuJoCo) and `nxt/apartment/run-20261208-094136`
     (kinematic), both `ended`, truth on every tick, engine in the record. Both open in the
     Observatory: [MuJoCo](lego-v1/nxt-mujoco-run.png), [kinematic](lego-v1/nxt-kinematic-run.png).
   - What the drive shows (the start of the comparison, step 4): the wall stop is the same
     (0.14 m on the sensor, centre at y = 2.70 on both); the turn is not: MuJoCo turned 1.63 rad
     (94 degrees), the kinematic world 0.70 rad (40 degrees) for the same commands, because the
     2D world turns 0.45 rad per 1 rad/s asked (its slip and its power scale).
   - Odometry fixed (2026-12-08, needed before the NXT's first goal, RFC-0038 step 9): the belief
     on MuJoCo had the 2D world's 0.4 m track width (`recorder.py` took
     `WorldParams.track_geometry()` for any engine). `MjWorld.track_geometry()` now measures the
     model's effective width, 0.160 m, by a turn on the spot on first use. The same drive recorded
     again: belief against truth 0.40 m to 0.024 m at the 95th percentile, heading 54 to 3.6
     degrees; `test_mj_odometry.py` guards it.
2. **EV3 base:** the model (LDraw, URDF, MJCF, tests); then a simulated hardware for the EV3 gate
   on MuJoCo (the workstation only; the brick's file stays Python 3.5 stdlib), a host kind, a robot
   file, a run.
3. **NXT arm:** choose and check the build against the sets; the model (a fixed base, three hinge
   joints, the claw); nxt-web drives single motors for it; a robot file whose profile is an arm
   (no pose, no goals; joint angles from the tachos), a run that moves each joint.
4. **The comparison:** the same scripted drives on both engines for the two mobile robots, a table
   in `docs/wip/` (RFC-0037 step 5): what the 2D simulator gets right, what it misses, and why.

## Not in this pass

The Pi hybrids, level-2 physics, the legged robot. Goal runs for the LEGO robots come from the
navigator split, decided for v1 on 2026-12-08: [RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md)
(the NXT to a goal in MuJoCo first, then the EV3).
