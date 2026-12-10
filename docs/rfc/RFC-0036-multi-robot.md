# RFC-0036: More than one robot: the NXT, the EV3 and a simulated TurtleBot 3 in Mission Control

**Status:** Proposed (2026-12-08), corrected the same day (section 0). Built since, the same day:
the EV3's gate, its adapter and robot file (2.2), the fleet map's poses (3.2) and section 3.5; the
rest is not built and waits for the operator's go. Its navigator part, 3.1 and the last item of
section 5, is overtaken by [RFC-0038](RFC-0038-navigator-for-any-robot.md) (see the note after
section 5).

**Builds on:** [RFC-0033](RFC-0033-seams-and-standards.md) (the seams; ROS stays inside the host
that needs it), [RFC-0034](RFC-0034-onboarding-a-robot.md) (onboarding and the error budget in the
profile), [RFC-0032](RFC-0032-robot-abilities.md) (abilities as data),
[ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md) (robots behind our own interfaces;
image streams outside `run.mcap`).

## 0. Correction (2026-12-08)

The first version of this RFC (de4615f) was written without reading
[ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md) and
[RFC-0025](RFC-0025-mvp1-to-mvp2.md) (accepted 2026-11-23), which already decide two of its
points. It contradicted both:

- **The TurtleBot 3.** It proposed Nav2 behind our navigator API first. ADR-0020 decision 1 and
  RFC-0025 (question 6) put our navigator driving the Burger first, through a ROS 2 connector at
  the robot interface (step 5a, then 5b); Nav2 behind the navigator contract is step 7. Section 2.3
  now follows them.
- **The depth camera.** Section 4 recommended no depth sensor on the LEGO robots. The operator
  decided on 2026-11-24 that the NXT's Pi module carries a depth sensor and maps with mapd
  (RFC-0025 question 16). Section 4 now follows that decision; the buy plan is
  [PI-MODULE-PLAN.md](../wip/PI-MODULE-PLAN.md).
- **Operations.** Section 3.5 listed a thread per robot, STOP ALL within 3 s and a per-robot
  `allow_real_runs` as gaps; all three are built.

## 1. Context

The operator asked to add the LEGO NXT, the LEGO EV3 and a TurtleBot 3 to Mission Control, and what
Mission Control must gain to run several robots together.

What there is today (read in the code, 2026-12-07):

- Adapters: `fake`, `duck`, `duck_real`, `nxt`. A robot file names one
  (`robots.nxt-registered/nxt-1.json`: `"adapter": {"type": "nxt-web"}`).
- Abilities are data: map, navigator (`goal_kinds`, `conditions`), guardrails, recognisers,
  localisation.
- Only the duck has a navigator. `goals.capability_refusal` refuses a goal on a robot without one,
  and `nxt.py` `make_navigator` raises 501 "the NXT has no navigator".
- The map draws the selected robot only (`web/app.js`, the map's draw).
- A site's frame is set by the first run on it (`sites.py`, `set_dock_if_unset`).
- A goal split across robots: `each` and `any` are built; `share` answers 501 (`core.py`).
- `robots/ev3-spike3r` and `robots/ev3-track3r` have a URDF and kinematics from the LEGO models; no
  driver, no safety design (`MISSION-CONTROL-REQUIREMENTS.md`, the EV3 line).

The robots, as the operator stated them:

- **NXT:** an NXT 2.0 Shooterbot with our gate (JSON-RPC over the web bridge), and an NXT
  education set (the operator, 2026-12-08).
- **EV3:** arrived 2026-12-07, with a gyro sensor (the operator, 2026-12-08); its firmware and its
  set are not known yet.
- **TurtleBot 3:** simulation only for now. ROS 2 may run in a container (operator, 2026-12-07).

## 2. Per robot

### 2.1 NXT: finish what exists

The adapter, the gate and the page exist. Left: the meshes (`make robots-lego`, so the page test
stops skipping), and the robot on the fleet map (section 3.2).

### 2.2 EV3: a gate on ev3dev, the NXT's protocol

- **Firmware:** ev3dev on a microSD card. The brick boots from the card and the LEGO firmware stays
  untouched; taking the card out returns the brick to LEGO's firmware. Needs a microSD or SDHC card
  of 2 to 32 GB, and a network: a USB Wi-Fi dongle, or the USB cable as a network link (the EV3 has
  no Wi-Fi of its own).
- **The gate:** a stdlib-only Python program on the brick speaking the NXT's JSON-RPC gate protocol
  (drive, stop, read sensors, heartbeat). Mission Control then reuses the NXT adapter's shape with an
  `ev3` adapter type. The brick's Python is believed to be 3.5 on the last ev3dev release; not
  verified, so the gate is written for 3.5.
- **Safety:** the NXT's two deadmen (`docs/wip/NXT-MVP1.md`): the gate stops the motors after 0.6 s
  without a drive command, and the stop happens on the brick, so a dropped link stops the robot.
  The NXT's stop under 15 cm on the ultrasonic carries over where the EV3 has a range sensor.
- **First step without the brick:** the gate against a fake motor layer, tested on this machine.
  **Built (2026-12-08):** `apps/ev3-gate/ev3_gate.py` (one stdlib file, Python 3.5 syntax, ev3dev's
  sysfs or `--fake`), Mission Control's `ev3` adapter (`ev3.py`, on the NXT adapter's gate client)
  and a robot file (`robots.ev3/ev3-1.json`). The NXT's method names; the 0.6 s deadman and the
  15 cm forward stop on the brick, and a range sensor that cannot be read stops forward motion too.
  `make test-ev3` in CI, `make test-ev3-mutants` (15 mutants, all killed); the `ev3` adapter in the
  adapter contract test. Never run on a brick or under Python 3.5; the sysfs paths are from ev3dev's
  documentation; the speeds in the robot file are assumed. How to run it:
  [apps/ev3-gate/README.md](https://github.com/chipi/robotics-lab/blob/main/apps/ev3-gate/README.md).

Not chosen: Pybricks (its ev3dev build is frozen at 2.0, and its v4 EV3 firmware is in beta),
LEGO's own firmware over Bluetooth direct commands (no program on the brick, so no brick-side stop
when the link drops).

### 2.3 TurtleBot 3: RFC-0025's MVP 2, as accepted

The Burger in Gazebo is RFC-0025's MVP 2 and ADR-0020's ROS 2 connector; this RFC adds nothing to
that design. In short, from those documents:

- ROS 2 Jazzy, Gazebo Harmonic, `turtlebot3_gazebo` and SLAM Toolbox in a container (the versions:
  ADR-0020; the spike: [MVP2-SPIKE.md](../wip/MVP2-SPIKE.md)), on this workstation first (RFC-0025
  question 12).
- A **ROS 2 connector** joins the Burger at our robot interface (the gate's `robot.*`), with the
  last-hop watchdog and the `Twist` relay; ROS stays behind it (ADR-0020 decisions 1 and 2).
- The `gazebo-turtlebot3` host kind under RFC-0028's host-kind contract.
- **Our navigator drives it first** (step 5b, after the navigator split of step 3); Nav2 behind
  the navigator contract comes later (step 7).
- Step 5a (the Burger driven by hand from Mission Control, a run with truth, the reset sequence)
  needs RFC-0025 steps 1 and 4 only.

## 3. What Mission Control must gain

### 3.1 A navigator for drive-only robots

The NXT and the EV3 can drive but cannot take a goal. A host-side navigator gives them one: it runs
on the host, reads the robot's pose and range readings, plans, and sends drive commands through the
gate. It needs two things the bricks do not give well:

- **A pose.** Wheel odometry alone drifts (worse on tracks, the Track3r). Options: odometry plus the
  gyro (EV3 education set only) for heading; an overhead camera reading a tag on the robot for an
  absolute pose.
- **Obstacles.** One ultrasonic or IR beam is a single range, not a scan. Swept on a motor it
  becomes a slow `scan2d`, a kind that exists already.

### 3.2 A fleet map

All robots of a site on one map, each with its pose, its goal and its path; the selected robot
highlighted.

**Built (2026-12-08), poses only:** the map draws every robot of the selected robot's site whose pose
is in the site's frame, and names under the map the ones it leaves off. The server says which per
robot (`site_frame` in the robot view, CONTRACT.md): `dock`, its run set the site's dock; `placed`,
its latest started run there began from a placed start pose; `own`, neither. A robot in a frame of
its own is not drawn, since its pose would put it in the wrong place. Tests: `test_core.py` (the
rule), `test_page_fleet.py` (the map); four mutants killed. Not built: the other robots' goals and
paths. Not known from here: a robot restarted since its last run (its frame is what that run left).

### 3.3 A shared site frame

The first run sets a site's frame. A second robot needs to be placed in it: a known dock per robot,
or a placed start (the operator puts the robot on a marked spot and says which). The placed start
exists already (a run's `start_pose`) and is what the fleet map counts (3.2); a known dock per robot
is not built.

### 3.4 Split goals and reservation

`share` (a goal divided among robots) answers 501. With two robots that move, two paths can cross:
an area or corridor reservation, held by one run at a time, keeps them apart.

### 3.5 Operations

Built already, which the first version listed as gaps (section 0):

- Two threads per robot (`core.py`, `robot-<id>-read` and `robot-<id>-drive`), so a slow robot never
  holds another's commands.
- STOP ALL sends to every robot at once and answers within 3 s (`STOP_ALL_WAIT_S`), robot by robot.
- `allow_real_runs` is per robot, in its robot file (`robots.py`, `real_run_refusal`).

## 4. Depth sensors on the LEGO robots

The operator asked (2026-12-08) whether navigation on the LEGO robots needs extensions for depth
cameras.

- **Decided already:** the NXT's Pi module carries a depth sensor and the NXT maps with mapd, the
  duck's path (the operator, 2026-11-24; RFC-0025 question 16).
- **The sensor:** the duck's own, a VL53L8CX 8x8 time-of-flight sensor, is the one mapd reads
  today (RFC-0002), so on the Pi it needs no new mapping code. A depth camera would need a new step
  from a depth image to mapd's grid, which does not exist. The options and the buy list are in
  [PI-MODULE-PLAN.md](../wip/PI-MODULE-PLAN.md); the recommendation there is the VL53L8CX first.
- **The bricks cannot run a depth sensor of their own** in our stack: the Pi does, beside the brick
  (RFC-0025 section 3.10, the third robot shape).
- **The data model has the kinds:** `depth_image` (with `range_min_m`), and ADR-0020 decided how
  image and depth streams are stored (lossless, outside `run.mcap`).
- **First navigation needs no depth:** the NXT drives and reaches goals with our navigator,
  ultrasonic for stops, and no map, until the Pi module (RFC-0025 question 16, 2026-11-23).

## 5. Order

1. NXT: meshes and the page test; the fleet map (3.2).
2. EV3: the gate against a fake, then on the brick once the firmware is known.
3. TurtleBot 3 in simulation: RFC-0025 steps 1, 4 and 5a (MVP 2; the operator keeps v1 first,
   2026-12-08).
4. Shared frame, `share` split, reservation (3.3, 3.4) with the duck and the TurtleBot 3, both of
   which have navigators.
5. The host navigator for the NXT and the EV3 (3.1).

Section 3.5 is built.

**Overtaken (2026-12-08, later the same day):** item 5 ("the host navigator for the NXT and the
EV3, last") and 3.1 are replaced by [RFC-0038](RFC-0038-navigator-for-any-robot.md), accepted after
this RFC: the operator chose to split the duck's navigator into a core and plugins now, in v1, and
the NXT goes first (the EV3 at its step 11), through a connector in front of each gate, not a
navigator written for the bricks. Section 4's "the NXT maps with mapd" is overtaken by RFC-0038 D2
and D9 (the map is the core's; localisation places the robot on it) and
[RFC-0039](RFC-0039-lego-sensor-kits.md): the first map source on the Pi hybrids is the RPLIDAR C1
with SLAM Toolbox, the 8x8 with mapd second (the operator, 2026-12-08). The first navigation without
depth (section 4's last point) stands: the ultrasonic, and a prior map when one is given (D9).

## 6. Open questions

1. The EV3's firmware (it has a gyro, the operator, 2026-12-08).
2. A microSD card and a Wi-Fi dongle for the EV3: available?
3. The go for code, step by step from section 5.
4. The overhead camera: wanted, and where would it hang?

## 7. Not verified

- The ev3dev release's Python version (believed 3.5) and its Wi-Fi dongle support.
- That Jazzy, Gazebo and Nav2 for the Burger run in one container on this workstation at a usable
  real-time factor.
- That the duck's navigator API covers Nav2's outcomes without new error codes.
- The pose drift of the NXT and the EV3 on this floor: not measured, so "add the camera when drift is
  too large" has no number yet.
- Whether a swept ultrasonic gives a usable `scan2d` at the brick's motor speed.

## Discussion

- 2026-12-08: written after the operator's answers: EV3 arrived, firmware unknown; TurtleBot 3 in
  simulation; ROS 2 in a container approved; the depth camera question (section 4).
- 2026-12-08: corrected (section 0): sections 2.3 and 4 now follow ADR-0020, RFC-0025 and the
  operator's decision of 2026-11-24; the NXT education set and the EV3's gyro recorded.
