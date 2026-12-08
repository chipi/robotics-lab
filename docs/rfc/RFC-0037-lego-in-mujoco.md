# RFC-0037: The LEGO robots in MuJoCo, beside our 2D simulator, and the two compared

**Status:** Accepted by the operator on 2026-12-08 ("2 is what I am after. I am ok to add mujoco to
our env. Then later we can also compare our own 2D sim with MuJoCo by running same courses"), and its
aim the same day: "MuJoCo with LEGO seems like a good effort for the LEGO community anyway, and trying
to get it to Pollen level is a noble goal" (section 2.0). Nothing in it is built yet.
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
5. **Later, not in this RFC's steps:** the EV3 Track3r the same way; courses with goals once the
   NXT has our navigator (RFC-0025 step 6).

## 3. Steps, each with its test

1. The dependency and the MJCF scene writer: `scene.json` to MJCF, loaded by MuJoCo, every box
   present at its pose.
1b. `from_ldraw.py`'s MJCF output for the Shooterbot: it loads, its links and joints match the
   URDF's, its total mass is the stated one, its collision hulls sit inside the visual meshes'
   bounds.
2. The MuJoCo world: straight drive reaches about the commanded speed; a wall stops the robot; the
   rangefinder reads the wall's distance within the 2D world's resolution; reset is exact.
3. `SimRobot` on it: nxt-web `--sim --engine mujoco`; the 15 cm stop fires on a wall; nxt-web's
   tests pass on both engines.
4. The host kind and a recorded run with truth, opened in the Observatory.
5. The comparison script and its first table, in `docs/wip/`.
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

- That a skid-steer wheel-row model at MuJoCo's default contact settings gives a stable, real-time
  NXT on this workstation.
- The NXT's mass, its centre of mass and the tracks' friction: assumed until measured.
- MuJoCo 3.10.0's wheels for this machine's Python and CI's (believed, since the side venv installs
  them).
- Whether LDraw meshes are watertight enough for MuJoCo's volume-based inertia (level 2), and the
  density of LEGO's ABS (about 1.05 g/cm3 is the usual figure, not checked here).
- Published NXT motor measurements: their source and numbers are not read here.

## Discussion

- 2026-12-08: written after the operator chose option 2 of the "LEGO in the duck's simulator"
  question; the course comparison is scripted drives until the NXT has a navigator.
- 2026-12-08: the operator's aim, Pollen's level and a tool for the LEGO community, added (2.0):
  the model is generated from LDraw, not drawn by hand, in two levels.
