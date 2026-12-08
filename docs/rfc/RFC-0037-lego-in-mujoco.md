# RFC-0037: The LEGO robots in MuJoCo, beside our 2D simulator, and the two compared

**Status:** Accepted by the operator on 2026-12-08 ("2 is what I am after. I am ok to add mujoco to
our env. Then later we can also compare our own 2D sim with MuJoCo by running same courses"), and its
aim the same day: "MuJoCo with LEGO seems like a good effort for the LEGO community anyway, and trying
to get it to Pollen level is a noble goal" (section 2.0). Steps 1, 1b, 2 and 3 are built (2026-12-08,
section 3), and so are step 4, the host kinds `nxt-mujoco-sim` and `ev3-mujoco-sim` (LEGO-V1 steps 1
and 2), and step 5 for the NXT (the EV3 base's half is not in the comparison); step 6, level 2,
is not.
**Date:** 2026-12-08
**Builds on:** [NXT-MVP1.md](../wip/NXT-MVP1.md) "Options" (B, a MuJoCo model, was the alternative
to the kinematic simulator chosen then: "if B is ever wanted, it can sit behind the same kind"),
[RFC-0028](RFC-0028-host-kind-contract.md) (host kinds), [RFC-0036](RFC-0036-multi-robot.md) (more
than one robot), [ADR-0027](../adr/ADR-0027-simulator-first.md) (simulator first).

## 1. What there is

- **The NXT's simulator today** (`apps/nxt-web/src/nxt_lab/world.py`, `SimRobot` in `robot.py`): a
  2D kinematic world in pure Python. The tracks turn powers into a pose with an assumed turn slip of
  0.9, boxes stop it, the ultrasonic is a 9-ray cone cast. Every number is an assumption, none
  measured (its own docstring). The host kind is `nxt-kinematic-sim` (`libs/simhost/src/simhost/nxt.py`).
- **The duck's simulator** is Pollen's MuJoCo setup, under Pollen's Python. Our Makefile pins MuJoCo
  3.10.0 (`MUJOCO_VERSION`, Pollen's version) in a side venv for the duck's meshes only.
- **The LEGO models:** `robots/nxt-shooterbot` and `robots/ev3-*` have a URDF and meshes from
  LDraw, with the track and idler joints (`kinematics.json`).

## 2. Proposal

### 2.0 The aim: Pollen's level, and a generator others can use

Pollen's duck model is built from the robot's own parts: its meshes, measured masses and inertias,
an actuator model, and a variant fitted to the hardware's backlash
(`robot_allcollisions_backlash.xml`, the file our Makefile fetches). The LEGO robots aim there in
two levels:

- **Level 1, a working model:** the robot's body generated from its LDraw parts (below), tracks as
  rows of driven wheels, the 2D world's power-to-speed scale. Enough to drive, stop at walls and
  be compared with the 2D world (section 2, items 1 to 4).
- **Level 2, Pollen's level:** each part's mass from its mesh volume at the density of ABS plastic,
  overridden where a part's mass is known (the brick with its batteries, the motors); an NXT motor
  model (torque against speed, from published measurements of the motor, to be checked on the
  brick); the tracks' friction and the sensors' noise fitted to the brick's measurements
  (NXT-MVP1.md D1); then the same for the EV3 Track3r. A model at this level can be checked
  against the real robot the way the duck's is.

**The generator is the community's part:** `robots/ldraw/from_ldraw.py` already turns an LDraw
model and its `kinematics.json` into a URDF with meshes. It gains an MJCF output with collision
hulls and inertias, so any LEGO model with a `kinematics.json` becomes a MuJoCo robot. It stays a
tool of this repository until it works for three models (the Shooterbot and the two EV3 builds,
ADR-0031); publishing it on its own is a later choice for the operator.

1. **MuJoCo as a dependency of nxt-web**, as an optional extra (`mujoco`, pinned at
   `MUJOCO_VERSION`), installed by `make nxt-sync` on this workstation and in CI. The Pi on a real
   robot never installs it.
2. **A MuJoCo world with the 2D world's interface** (`pose`, `step(left, right, dt)`, `range_cm`,
   `reset`, `scene_id`, `params`), so `SimRobot` runs either one unchanged: nxt-web
   `--sim --engine mujoco` (the default stays `kinematic`).
   - **The scene:** `scene.json`'s boxes and floor written as MJCF geoms (static), the same scene
     the 2D world reads.
   - **The robot:** the MJCF that `from_ldraw.py` generates (2.0): each link's meshes for show,
     its convex hulls for collision, its mass and inertia (level 1: an assumed total spread by
     volume; level 2: per part); each track as a row of small driven wheels on its side (skid
     steering), velocity-controlled from the motor powers at the 2D world's power-to-speed scale
     (level 2: the motor model). Tracks are a contact problem MuJoCo approximates; the wheel rows
     are the usual stand-in.
   - **The ultrasonic:** MuJoCo rangefinder sensors in a fan matching the 2D world's cone (the same
     parameters), the nearest reading, 255 cm when nothing is in range.
   - **Truth:** the chassis body's pose. **Tachos:** the driven wheels' joint angles, so a track
     that slips on the floor counts rotation the pose does not get, as on the brick.
   - **Real time:** stepped against the wall clock like the 2D world, at MuJoCo's own step; the
     real-time factor is recorded per run (ADR-0020 decision 3).
3. **A host kind `nxt-mujoco-sim`** beside `nxt-kinematic-sim`: the same reset, connections and
   truth, the engine named in the kind and recorded in the run.
4. **The comparison:** the same scripted drives on both engines from the same start pose: straight
   into a wall to the 15 cm stop, turns on the spot, a square. Compared: the truth path, the stop
   distance, the turn achieved against commanded, and odometry against truth. A script writes the
   table; nothing here decides which engine is right. Only the brick can (NXT-MVP1.md D1).
5. **Later, not in this RFC's steps:** the EV3 two-wheel base (`robots/ev3-base`, see Discussion)
   the same way, in place of the Track3r; courses with goals once the NXT has our navigator
   (RFC-0025 step 6; now [RFC-0038](RFC-0038-navigator-for-any-robot.md), the navigator split).

## 3. Steps, each with its test

1. The dependency and the MJCF scene writer: `scene.json` to MJCF, loaded by MuJoCo, every box
   present at its pose.
   - **Built (2026-12-08):** `mujoco==3.10.0` is the optional extra `mujoco` of apps/nxt-web (the
     Makefile's `MUJOCO_VERSION`; `uv.lock` updated; `make nxt-sync` installs it; its other new
     packages are numpy, glfw, pyopengl, etils's importlib-resources, fsspec, zipp and
     typing-extensions). `nxt_lab/mj_scene.py` writes the floor and the boxes as static geoms (a box
     geom of half-sizes (hx, hy, (z1-z0)/2) at the box's centre, turned by yaw). Test
     `test_mj_scene.py`: all 61 boxes of the apartment are there, at their pose, size and yaw, a ray
     hits a yawed box, the pin equals the Makefile's.
1b. `from_ldraw.py`'s MJCF output for the Shooterbot: it loads, its links and joints match the
   URDF's, its total mass is the stated one, its collision hulls sit inside the visual meshes'
   bounds.
   - **Built (2026-12-08):** `robots/nxt-shooterbot/robot.xml`, committed, written by
     `from_ldraw.py` from an `mjcf` block of `kinematics.json`. Every URDF link is a body and every
     URDF joint a hinge at the same offset and axis. The assumptions, all in that block and the
     file's header: a total mass of 0.7 kg ("assumed, not measured"), spread over the bodies by the
     volume of their bounding shape (chassis 0.6135 kg, 9.6 g a wheel); a convex hull of the
     chassis' (and the shooter's) meshes for collision, the track links left out so the hull rides
     10 mm above the floor; meshes visual only (those under 4 triangles left out, MuJoCo needs a
     volume); the tracks as two rows of four wheels each, 22 mm radius (the sprocket's height in
     the URDF) and 20 mm wide, the URDF's `left`, `left_idler`, `right`, `right_idler` plus two road
     wheels a side, all velocity-driven (kv 0.2, torque limit 0.5 N m a wheel, both assumed), wheel
     friction 1.0; the shooter's hinge held by a spring. Timestep 0.002 s, `implicitfast`. At rest
     it falls 5.7 mm in a bounce and sits 0.1 mm into the floor, six of the eight wheels bearing
     (the hull reaches 5 cm ahead of the wheels, so the centre of mass is ahead of the wheel rows
     and the rear idlers carry nothing). `test_mj_scene.py` also checks that the committed file is
     what the generator writes, and that robot.urdf is unchanged (skipped without the LDraw
     library).
2. The MuJoCo world: straight drive reaches about the commanded speed; a wall stops the robot; the
   rangefinder reads the wall's distance within the 2D world's resolution; reset is exact.
   - **Built (2026-12-08):** `nxt_lab/mj_world.py`, `MjWorld`, the 2D world's interface plus
     `tacho_deg(side)`. Measured here (`test_mj_world.py`): full power reaches 0.299 m/s over the
     second second (2D: 0.300); the turn on the spot at -100/+100 is 3.7 rad/s (ideal for rows
     0.14 m apart: 4.3; the 2D world: 1.35, which is 1.5 times its slip of 0.9), so `turn_rad_s`
     and `turn_slip` do not apply to MuJoCo; driven into a wall at full power it stops with its
     hull at the face (x = 0.9086 for a face at 1.0, expected 0.9085) and hops by about a
     millimetre while stalled;
     the rangefinder fan reads walls at 0.4, 1.2345 and 2.0 m to the centimetre (40, 123, 200; the
     2D world reads the same on the apartment's north wall, 84 cm); `reset(start)` leaves the pose
     exactly the start, no velocity, wheels at zero. The tachos are the sprocket angle times 1.152,
     an assumed motor-to-track ratio that makes full power read the 2D world's 900 deg/s (the sprocket
     diameter is then the 2D world's; the track width is not: see the 2026-12-08 odometry line in
     the Discussion). Real-time factor on this workstation: about 70 (10 s of
     simulated driving and a range read every 20 ms in 0.14 s) in the apartment.
3. `SimRobot` on it: nxt-web `--sim --engine mujoco`; the 15 cm stop fires on a wall; nxt-web's
   tests pass on both engines.
   - **Built (2026-12-08):** `nxt-web --sim --engine mujoco` (`--engine kinematic` is the default and
     unchanged). `SimRobot` takes the tachos from a world that has `tacho_deg`; its other code is
     unchanged. `test_sim_mujoco.py` repeats the key tests of `test_sim.py` on MuJoCo: the wall in
     direct mode, the 15 cm stop (the robot rests 1 cm past the 15 cm point, 0.7604 m for 0.7500 m,
     because it brakes over about a centimetre), STOP, the deadman, inverted ports, reset, and over
     HTTP the stop in the apartment. The tachos keep counting against a wall (8937 degrees after a
     10 s drive) and odometry on the 2D world's track width reads 0.59 rad for a turn the truth made
     as 1.53 rad. Level 1 numbers all; no run of the brick backs any of them. `test_mj_*` and
     `test_sim_mujoco` skip, printing why, when the meshes are not built; CI builds them in its
     `pages` job only, not in the `unit` job that runs `make test-unit`.
4. The host kind and a recorded run with truth, opened in the Observatory.
   - **Built (2026-12-08):** `nxt-mujoco-sim` (`libs/simhost/src/simhost/nxt.py`, `kinds.py`) and,
     for the EV3 base, `ev3-mujoco-sim` (`simhost/ev3.py`); a recorded drive of each, as
     [LEGO-V1.md](../wip/LEGO-V1.md) steps 1 and 2 say. The EV3's drive is recorded by a stand-in
     script; nothing records its runs in the product.
5. The comparison script and its first table, in `docs/wip/`.
   - **Built for the NXT (2026-12-08):** [COMPARISON.md](../wip/lego-v1/COMPARISON.md) and its
     script `docs/wip/lego-v1/compare_engines.py`; the EV3 base is not in it.
6. Level 2, one term at a time, each from a measurement of the brick: masses, the motor model, the
   tracks' friction, the ultrasonic's noise. Each changes the model only with its measurement
   beside it, as the duck's profile numbers do (RFC-0034).

## 4. Alternatives considered

- **The LEGO robot inside Pollen's duck world (one process):** shared physics, but it changes how
  Pollen's simulator loads its world, which is Pollen's code. Rejected by the operator's choice.
- **Two simulators side by side, each in its own world:** rejected by the operator ("not
  interested").
- **The LDraw meshes as collision geometry:** hundreds of small parts; slow. Convex hulls per link
  keep the shape at a cost MuJoCo handles.
- **A box-and-wheels body by hand:** quicker, but a model per robot by hand, nothing another LEGO
  build could reuse, and no road to Pollen's level. It was this RFC's first draft.

## 5. Not verified

- ~~That a skid-steer wheel-row model at MuJoCo's default contact settings gives a stable, real-time
  NXT on this workstation.~~ Checked on this workstation 2026-12-08 (section 3, step 2): stable,
  about 70 times real time. Not checked on CI's machine.
- The NXT's mass, its centre of mass and the tracks' friction: assumed until measured.
- ~~MuJoCo 3.10.0's wheels for this machine's Python and CI's~~ Installs and runs here (Python
  3.12, `uv sync --extra mujoco`); CI's run has not happened yet.
- Whether LDraw meshes are watertight enough for MuJoCo's volume-based inertia (level 2), and the
  density of LEGO's ABS (about 1.05 g/cm3 is the usual figure, not checked here).
- Published NXT motor measurements: their source and numbers are not read here.

## Discussion

- 2026-12-08: written after the operator chose option 2 of the "LEGO in the duck's simulator"
  question; the course comparison is scripted drives until the NXT has a navigator.
- 2026-12-08: the operator's aim, Pollen's level and a tool for the LEGO community, added (2.0):
  the model is generated from LDraw, not drawn by hand, in two levels.
- 2026-12-08: steps 1, 1b, 2 and 3 built as level 1 (section 3). The model's turn rate is 2.8 times
  the 2D world's: the 2D world's 1.5 rad/s is a guess for a body of 0.2 m, the model's wheel rows
  are 0.14 m apart. Step 5's comparison will show it; nothing here says which is nearer the brick.
- 2026-12-08: the EV3 model is the two-wheel base of MOC-155950 (jbeisser's "31313 EV3 Base Robot",
  the operator's choice), not the Track3r: `robots/ev3-base/base.ldr` is placed by hand from steps 1
  to 16 of its PDF, with our additions, an ultrasonic sensor in front and a gyro sensor behind,
  instead of its line-follower sensors. `from_ldraw.py` writes its robot.xml with two wheel joints and
  a frictionless ball for the caster; `apps/nxt-web/tests/test_mj_ev3_base.py` runs it in
  `MjWorld` (rests on its wheels and ball, drives at the motor speed times the tyre radius, turns
  at 0.81 of 2v/track, reads a wall). The mass (0.85 kg), the motor's 17.8 rad/s and the 56 mm tyre
  are assumptions until it is built and weighed; the EV3 itself runs behind the EV3 gate, and this
  model is not wired into nxt-web or Mission Control.
- 2026-12-08: the NXT's odometry on MuJoCo reads its own geometry: `MjWorld.track_geometry()` gives
  the sprocket diameter from the model (0.0382 m) and an effective track width measured by a turn
  on the spot on a bare floor, 0.160 m (0.155 to 0.161 over powers 20 to 100; the rows are 0.14 m
  apart, the skid-steer scrubs), which the recorder uses where the config has none. Before, the 2D
  world's 0.4 m: the apartment drive's belief sat 0.40 m (95th percentile, 54 degrees) from the
  truth; after, 0.024 m and 3.6 degrees. `test_mj_odometry.py`: 1 m straight within 1 cm, 90 degree
  turns within 2 degrees (7 at full power), a square within 1 cm.
- 2026-12-08: the EV3 base runs in Mission Control on MuJoCo (LEGO-V1 step 2): `ev3_gate.py
  --sim-mujoco` puts `MjWorld` behind the gate's own deadman and 15 cm stop
  (`apps/ev3-gate/ev3_sim_mujoco.py`), host kind `ev3-mujoco-sim`, robot file
  `robots.ev3-mujoco/ev3-mj-1.json`. Measured on the model: 0.497 m/s at power 100 and 8.2 rad/s at
  plus and minus 100 (4.2 at plus and minus 50, which is what the adapter's `full_turn_rps` is). The
  model's stop is hard: wheels held at zero speed at the 0.4 N.m stall torque pitch it 20 degrees
  onto its nose from 0.25 m/s, where the ultrasonic then reads the floor 7 cm ahead and the gate's
  forward stop holds it there. The sim hardware slews a falling power at 250 per second (an
  assumption; level, 9.5 cm to stop from full power) until the brick's brake is measured.
