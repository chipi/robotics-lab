# LEGO v1: three robots in MuJoCo, in Mission Control, with sim runs

**Date:** 2026-12-08. **Asked by the operator:** "first pass on these 3 models, build them into
MuJoCo, integrate, define profiles in control tower, and we try to do some sim runs ... prepare the
ground so that later I can be more engaged on physically playing with these robots and using our
tooling while we are building MVP v2." Design: [RFC-0037](../rfc/RFC-0037-lego-in-mujoco.md).

## The three robots

| Robot | Built from | Runs behind | State |
| --- | --- | --- | --- |
| NXT Shooterbot (tracked) | NXT 2.0 set, owned and modelled | nxt-web | in MuJoCo (1997f0e), in Mission Control, a run recorded |
| EV3 two-wheel base | Rebrickable MOC-155950 (jbeisser) on 31313; ultrasonic forward, gyro on the back instead of the line follower (operator, 2026-12-08) | the EV3 gate | in MuJoCo, behind the EV3 gate, in Mission Control, a run recorded |
| NXT arm | a 3-motor arm (turntable, lift, claw); candidate: [nxtprograms.com Robot Arm](https://nxtprograms.com/robot_arm/index.html), parts against 9797 + 9648 not checked | nxt-web, the second NXT brick | not started |

All physical numbers are assumptions until the operator weighs and measures the built robots
(RFC-0037 step 6): assumptions first, then fine-tuning in parallel with MVP v2.

## What "a sim run" means in this pass

Mission Control has no navigator for the LEGO robots yet (`nxt.py`: "the NXT has no navigator");
goal runs come with the navigator split ([RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md),
decided for v1 on 2026-12-08: the NXT first, step 10; the EV3 at step 11), not with MVP v2's step 5b
as first written. Here a run is driven by hand from Mission Control or by a script (the RFC-0037
comparison drives), recorded with truth, and opened in the Observatory. A goal run is recorded by
the navigator (RFC-0038 D13); nxt-web's recorder stays for driving by hand.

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

   **Built (2026-12-08):** the model (LDraw placement, URDF, MJCF, `test_mj_ev3_base.py`) was
   already in; the rest of this step:

   - The sim hardware is `apps/ev3-gate/ev3_sim_mujoco.py`, not `ev3_gate.py`: the brick's file
     stays Python 3.5 standard library, and `--sim-mujoco <robot.xml>` (with `--world`, `--start`)
     imports the module lazily. It needs `nxt_lab` and MuJoCo, which only nxt-web's venv has
     (the `mujoco` extra), so the gate runs under that interpreter; no new dependency. It is
     FakeHardware's interface (`set_duty`, `brake`, `read`) over `MjWorld`, on a real-time clock
     that advances the world lazily at each call. The gate's own deadman and 15 cm stop act on
     what it reads. `robot.state` says `simulated: true, fake: false`; `sim.truth` and
     `sim.geometry` are read-only methods with no lease.
   - Sensors: positions are the wheel joints' degrees; the gyro is the chassis yaw accumulated
     without wrapping, CLOCKWISE POSITIVE as ev3dev's is believed to be (not verified on a brick),
     so a left turn reads negative, no drift or noise; the range is the ultrasonic site's ray fan
     (255 is none); the battery is a fixed 7400 mV, marked simulated.
   - Measured on the model: 0.497 m/s at power 100 (the wheel's 17.8 rad/s on 28 mm), 8.2 rad/s
     turning at plus and minus 100 (the ideal 2v/track is 10.1), 4.2 rad/s at plus and minus 50,
     which is the robot file's `full_turn_rps` (the adapter turns the wheels 50 apart for it);
     effective track width 0.114 m against the wheels' 0.098 m apart; the model rocks 1.2 mm onto
     its caster after a reset.
   - A finding about the model: braked hard from 0.25 m/s (wheels held at zero speed at the
     0.4 N.m stall torque) it pitches 20 degrees onto its nose and stays there; the ultrasonic
     then reads the floor 7 cm ahead and the gate's forward stop refuses forward moves. The sim
     hardware therefore slews a falling power at 250 per second (assumed; from full power a stop
     takes 9.5 cm, level). With it the wall stop from 0.45 m/s leaves the sensor 6.5 cm from the
     wall, the robot not touching. The real brake is unmeasured.
   - The host kind `ev3-mujoco-sim` (`libs/simhost/src/simhost/ev3.py`, `host.py`'s `Ev3Host`):
     reset restarts the gate under nxt-web's interpreter at the start pose; truth is `sim.truth`
     on the gate's port; the engine is `mujoco`; parse refuses a project whose venv has no
     MuJoCo. A profile and registration for the robot, `robots/ev3-base/profile.json` and
     `registration.json`, give it the sim variant (so Mission Control does not call it a real
     robot); `gyro` is now a sensor kind in the profile schema. The robot file is
     `apps/mission-control/robots.ev3-mujoco/ev3-mj-1.json`, "EV3 base (MuJoCo)".
   - Tests: `apps/ev3-gate/tests/test_sim_mujoco.py` (in `make test-ev3`; skips without meshes or
     MuJoCo), 23 mutants in `make test-ev3-mutants` all killed (gyro sign, gyro wrapping, the
     range stop in the move and in the watchdog, the deadman, an instant brake, reset),
     `tests/sim_ev3.py` / `make sim-ev3` through Mission Control (21 checks; not in CI, as
     `sim-nxt` is not). It has no replay scenario: nothing records the EV3 yet.
   - Who records the EV3's runs: nothing. nxt-web's recorder is the NXT's sampler, Mission
     Control's EV3 adapter reports `recording: None`, and the gate serves no `robot.record.*`.
     `record_ev3_run.py` here is the stand-in: a sampler reading the gate's `robot.state` and
     `sim.truth` every 100 ms and writing them with `runfile.adapters.nxt`'s run pieces under
     `ev3/<scene>/<run>`. A real recorder (in the gate or in Mission Control) is not built; the goal
runs will be the navigator's own (RFC-0038 D13), the hand-driven ones need a recorder still.
   - The recorded drive (scratch installation and data folder under `/tmp/lego-v1`): forward to
     the wall stop, 1.57 s turn left at 1 rad/s asked, forward again. Run
     `ev3/apartment/run-20261208-114820`, `ended`, 84 ticks over 8.3 s, truth on every tick,
     engine `mujoco`; [screenshot](lego-v1/ev3-mujoco-run.png). The turn made 1.43 rad (81.7
     degrees) against the 90 asked, and the gyro read -81.7; the last leg ended on the gate's
     obstacle stop at 13 cm and the robot yawed 16 degrees while stopping (not diagnosed).
3. **NXT arm:** choose and check the build against the sets; the model (a fixed base, three hinge
   joints, the claw); nxt-web drives single motors for it; a robot file whose profile is an arm
   (no pose, no goals; joint angles from the tachos), a run that moves each joint.
4. **The comparison:** the same scripted drives on both engines for the two mobile robots, a table
   in `docs/wip/` (RFC-0037 step 5): what the 2D simulator gets right, what it misses, and why.

   **Built for the NXT (2026-12-08):** [COMPARISON.md](lego-v1/COMPARISON.md), written by
   [compare_engines.py](lego-v1/compare_engines.py) (wall stops, turns, a square, straights, three
   repeats each, through the gate socket). The wall stop and the straight speed agree; the same
   powers for the same time turn the 2D world 81 degrees and MuJoCo 224 to 229 for a commanded 90.
   It says nothing of which is nearer the brick. The EV3 base's half is not built.

## Not in this pass

The Pi hybrids, level-2 physics, the legged robot. Goal runs for the LEGO robots come from the
navigator split, decided for v1 on 2026-12-08: [RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md)
(the NXT to a goal in MuJoCo first, then the EV3). The sensors on the hybrids (the 8x8, the
OAK-D Lite and D435f with their sim adapters, the lidar, the IMU, the iPhone 15 Pro as truth and
as an apartment scanner) come after that: [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md).
