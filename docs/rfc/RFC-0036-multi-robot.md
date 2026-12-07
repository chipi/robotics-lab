# RFC-0036: More than one robot: the NXT, the EV3 and a simulated TurtleBot 3 in Mission Control

**Status:** Proposed (2026-12-08). Nothing in it is built. Code waits for the operator's go.

**Builds on:** [RFC-0033](RFC-0033-seams-and-standards.md) (the seams; ROS stays inside the host
that needs it), [RFC-0034](RFC-0034-onboarding-a-robot.md) (onboarding and the error budget in the
profile), [RFC-0032](RFC-0032-robot-abilities.md) (abilities as data),
[ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md) (robots behind our own interfaces;
image streams outside `run.mcap`).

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

- **NXT:** an NXT 2.0 Shooterbot with our gate (JSON-RPC over the web bridge).
- **EV3:** arrived 2026-12-07; its firmware and which set it came from (home 31313 or education
  45544) are not known yet.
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

Not chosen: Pybricks (its ev3dev build is frozen at 2.0, and its v4 EV3 firmware is in beta),
LEGO's own firmware over Bluetooth direct commands (no program on the brick, so no brick-side stop
when the link drops).

### 2.3 TurtleBot 3: a bridge in a container, ROS kept inside it

RFC-0033 rejected ROS 2 topics on every seam and kept ROS inside the host that needs it. The
TurtleBot 3 follows that:

- One container: ROS 2 Jazzy, Gazebo, the TurtleBot 3 Burger model, Nav2.
- In it, a bridge node that speaks our gate and navigator API outward (the duck's API: `goal.start`,
  `goal.cancel`, the map, the pose) and Nav2's actions and topics inward.
- Mission Control gains a `tb3` adapter that talks to the bridge like the duck adapter talks to the
  duck. Mission Control takes no ROS dependency.
- `docs/wip/SENSORS-VS-ROS.md` already maps our sensor kinds to the Burger's messages (`scan2d` to
  `LaserScan`, `odometry`, `imu`).

This is the first robot with a navigator that is not the duck's; it tests that the navigator API is
really robot-neutral.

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
highlighted. Today the map draws the selected robot only.

### 3.3 A shared site frame

The first run sets a site's frame. A second robot needs to be placed in it: a known dock per robot,
or a placed start (the operator puts the robot on a marked spot and says which).

### 3.4 Split goals and reservation

`share` (a goal divided among robots) answers 501. With two robots that move, two paths can cross:
an area or corridor reservation, held by one run at a time, keeps them apart.

### 3.5 Operations

- One worker per robot, so a slow robot never holds another's commands.
- STOP ALL answers within 3 s for every robot, and says which ones it could not reach.
- `allow_real_runs` per robot, not per installation.

## 4. Depth cameras

The operator asked (2026-12-08) whether navigation on the LEGO robots needs extensions for depth
cameras.

- **Not for a first navigation.** What blocks it is a pose and a navigator (section 3.1), not depth.
- **The data model has the kind already:** `depth_image` (with `range_min_m`), and ADR-0020 decided
  how image and depth streams are stored (lossless, outside `run.mcap`).
- **What is missing is the step from depth to the map:** a depth image projected into occupancy on
  the host. The duck's map comes from its own sensors on the duck; no host-side step does this today.
- **The bricks cannot run a depth camera.** Neither the NXT nor the EV3 has the USB bandwidth or the
  compute for one. A depth camera on a LEGO robot means a small computer riding on it (a Raspberry
  Pi class board) beside the brick: in effect a second robot computer, with its own power and link.
- **A fixed camera over the floor** gives more for less: it is the pose source of section 3.1 for
  every robot at once, and it sees obstacles from above.

Recommendation: no depth camera on the LEGO robots now. Use odometry, the gyro where there is one,
and a swept range sensor; add an overhead tag camera when the pose drift is measured and found too
large. The TurtleBot 3 Waffle has a depth camera in simulation; if depth is wanted, try the
projection step there first, where it costs nothing.

## 5. Order

1. NXT: meshes and the page test; the fleet map (3.2).
2. EV3: the gate against a fake, then on the brick once the firmware is known.
3. TurtleBot 3 in simulation through the container bridge.
4. Shared frame, `share` split, reservation (3.3, 3.4) with the duck and the TurtleBot 3, both of
   which have navigators.
5. The host navigator for the NXT and the EV3 (3.1).

Section 3.5 is built along the way, each part with the first step that needs it.

## 6. Open questions

1. The EV3's firmware and its set (home 31313 or education 45544): the set decides whether there is
   a gyro and an ultrasonic or only the IR sensor.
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
