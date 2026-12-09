# RFC-0039: Sensor kits for the LEGO robots: one body, many sensor sets, the same in sim and on the floor

**Status:** Proposed, 2026-12-08. Written now so the decisions of the day are kept; the operator
decided it is built after [RFC-0038](RFC-0038-navigator-for-any-robot.md) step 10 (the NXT to a
goal in MuJoCo with its ultrasonic). Nothing is built. **Decided 2026-12-08 (the operator, the
recommended option):** the first map source on the LEGO and Pi robots is the RPLIDAR C1 with SLAM
Toolbox, the Burger's path in MVP 2, built once for both; the 8x8 with mapd comes second (section 3,
the note after the steps). The RFC itself stays Proposed until the operator accepts it.
**Date:** 2026-12-08
**Builds on:** [RFC-0037](RFC-0037-lego-in-mujoco.md) (the LEGO robots in MuJoCo),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (the range interface, D2 and D5: the 8x8 and mapd
for the LEGO robots belong to the Pi module), [the Pi module plan](../wip/PI-MODULE-PLAN.md),
[sensors against ROS](../wip/SENSORS-VS-ROS.md).

**Revision note, 2026-12-09:** the Workshop ([RFC-0042](RFC-0042-the-workshop.md),
[RFC-0043](RFC-0043-sensor-profiles-and-units.md)) overlaps this RFC. The camera noise model and
the characterisation (steps 3 and 4, sections 2.3 and 2.6) are now the Workshop's stages 4 and 5
(live baseline, fitted); a camera's settings file (2.3) is the sensor page's `sim.<simulator>`
block. Steps 2 and 5 build their MuJoCo sensors (the 8x8 grid, the lidar fan) in `libs/sensorsim`.
The rest of this RFC stands.

## 1. Why

The LEGO robots are generic moving platforms that a Raspberry Pi 5 turns into hybrids (the
operator, 2026-12-08). The sensors for them are bought or on the way: a VL53L8CX 8x8 time of
flight, an RPLIDAR C1, an OAK-D Lite, an Intel RealSense D435f, an IMU, and the operator's
iPhone 15 Pro. Each sensor changes what a robot can do; which one is worth mounting is a question
the simulator can answer before anything is built, if a robot is its body plus a sensor set and
both run the same in MuJoCo and on the floor.

RFC-0038 D5 keeps the ultrasonic (`range1d@1`) first, so the range interface is not drawn around
the duck's 8x8 alone. This RFC is the second and third sensor shapes on that interface.

## 2. Proposal

### 2.1 A robot is a body and a mount kit

The body is what `robots/ldraw/from_ldraw.py` writes today (`robots/<robot>/robot.xml`). A mount
kit is a small file per sensor set that places sensors on the body: a site and its pose for each
sensor (an 8x8 here, a depth camera there, a lidar on top), and the sensor's settings. A body with
a kit is a robot file and a profile variant in Mission Control ("NXT + 8x8", "EV3 + OAK-D"). The
same challenge on each combination says what each sensor buys.

### 2.2 The sensors, in MuJoCo and in the navigator

| Sensor | In MuJoCo | Range plugin | Map |
| --- | --- | --- | --- |
| Ultrasonic (built) | one rangefinder fan | `range1d@1` (RFC-0038 step 9) | dead reckoning and remembered points |
| VL53L8CX 8x8 (bought) | 64 rangefinders in the sensor's grid at its pose | `tof8x8@1`, the duck's, unchanged | mapd, the duck's path |
| OAK-D Lite, D435f | MuJoCo's depth and colour rendering from a camera at the mount, then a noise model | a virtual 8x8 (the depth image reduced to the 8x8 grid: `tof8x8@1` and mapd reused), or a scan from the image | mapd, or SLAM Toolbox |
| RPLIDAR C1 | a fan of rangefinders over 360 degrees | the 2D scan plugin (the Burger's, RFC-0025) | SLAM Toolbox |

### 2.3 The camera adapter: one adapter, one settings file per camera

A simulated camera produces exactly the messages its real driver does (ROS 2 `Image` and
`CameraInfo`, or our socket format), so the navigator cannot tell the two apart, the rule the
LEGO gates already follow. Both cameras are stereo depth with colour, so it is one adapter with a
file per camera: field of view, resolution, baseline, frame rate, and the noise:

- **OAK-D Lite (passive stereo):** holes on surfaces without texture (the apartment's plain walls
  and doors), error growing with the square of the distance.
- **D435f (active stereo, an infrared projector):** fewer holes on plain walls, weaker in sunlight,
  noise at edges.

MuJoCo's depth is exact; the noise parameters are not guessed but fitted from a recording of both
cameras in the apartment with the lidar running (section 2.6). MuJoCo's rendering needs OpenGL:
headless rendering on the workstation is expected to work; whether CI can render is not checked.
Rendering is slower than rangefinder rays, so camera runs are slower.

### 2.4 The IMU

mapd reads the trunk's orientation (`imu.quat`: the tilt places the 8x8's beams, the yaw is the
heading). The NXT has no IMU and the EV3's gyro has one axis. In MuJoCo an IMU is a sensor site.
On the hybrids: the Adafruit BNO085 (4754), chosen 2026-12-08 over the SparkFun LSM6DSV16X at the
same price because it arrives sooner and fuses on the chip. On the Pi it runs in UART-RVC mode
(the P0 jumper), because the BNO08x's I2C clock stretching is known to fail on Raspberry Pis
([Adafruit](https://learn.adafruit.com/raspberry-pi-i2c-clock-stretching-fixes?view=all)).
UART-RVC gives heading, pitch and roll; the quaternion is computed from them. It is mounted rigidly
near the centre between the wheels.

### 2.5 The iPhone 15 Pro: truth for real runs, and the apartment as a scene

- **Truth on the floor.** In MuJoCo every run has truth; on the apartment floor there is none, so
  the dead reckoning's error on hardware cannot be measured. ARKit's visual-inertial pose, with the
  phone fixed to the robot, recorded beside the robot's odometry, is a truth reference for real
  runs (RFC-0037 step 6, the calibration). About 187 g (not checked): the EV3 base, low on the
  chassis, not the tracked NXT. Getting the data off the phone needs a streaming or recording app
  (Record3D streams colour and depth to Python over USB or Wi-Fi; its current features and price
  are not checked).
- **The apartment as a MuJoCo scene.** A LiDAR scan of the rooms (a scanning app's OBJ or USDZ
  export) turned into a scene replaces the hand-made boxes, so sim runs happen in the real
  apartment. A first, free check: scan one room and look at the mesh's quality.

### 2.6 The characterisation session

Before the noise models: the OAK-D Lite and the D435f recorded side by side in the apartment with
the RPLIDAR C1 (and the iPhone's pose) as the reference, over the cases that matter: plain walls,
edges, glossy floor, dark corners, sunlight. The recording is kept and the models are fitted to it.

### 2.7 The mechanical side: a deck on top, and the phone

**A sensor deck.** One LEGO Technic deck per robot, pinned to the body at fixed points, carries
the Pi, the power bank and the sensors; it comes off with the pins, so the robot stays a LEGO
robot. Technic holes are on an 8 mm grid; the Pi 5's mounting holes (58 x 49 mm, M2.5) are not
(58 / 8 is 7.25), so the Pi needs an adapter between the two: a 3D-printed or laser-cut plate
with Technic pin holes on one side and the Pi's holes on the other, or, without a printer, a flat
plate with Technic pins glued in, or the Pi in its case strapped to a Technic frame. The
non-LEGO sensors take the same adapter: the BNO085 and the 8x8 breakouts on M2.5 standoffs, the
cameras on their 1/4-inch tripod thread, the lidar on its own holes.

**Where each part goes:**

| Part | Place | Why |
| --- | --- | --- |
| RPLIDAR C1 | the highest point, nothing around it | it scans a flat 360-degree plane; anything at its height is a blind sector |
| OAK-D Lite or D435f | the front, tilted down a little | it must see the floor ahead for drops as well as obstacles |
| VL53L8CX | the front, low, as on the duck | its 45-degree cone covers the floor just ahead |
| BNO085 | near the centre between the wheels, screwed down | an IMU reads the frame it sits on: wobble is noise |
| Power bank | low and centred | it is the heaviest part |
| Pi 5 | where the cooler has air and the cables are short | the cooler blows up and out |

**Weight and balance.** The payload is heavy for a LEGO robot. Weights below are from memory and
not checked: a 20 000 mAh bank about 350 to 450 g, the lidar about 110 g, a camera 60 to 75 g, the
Pi with its cooler about 50 g, the phone about 187 g. A full deck can match the EV3 base's own
0.85 kg (an assumption itself). The model already shows the danger: braked hard, the bare EV3 base
pitches 20 degrees onto its nose (LEGO-V1 step 2). So the deck is modelled before it is built: in
MuJoCo each part is a body with its mass at its mount pose (the mount kit of 2.1 carries both), and
the sim says whether the robot tips on a brake, how much slower it accelerates, and where the
centre of mass must stay. A smaller bank (10 000 mAh) is the first answer if it tips.

**The iPhone.** A phone clamp with a 1/4-inch thread (or a cradle of Technic frames with rubber
pads) on the deck, low and at the front of the EV3 base, facing forward. Two rules: it is rigid to
the chassis, because ARKit's pose is truth for the robot only when the phone cannot move on it; and
the offset from the phone to the robot's base frame is measured once and kept with the kit (a pose
in the mount file), so its pose converts to the robot's. It must not block the lidar's plane or a
camera's view. The phone is not carried by the tracked NXT (narrow, top-heavy).

## 3. Steps

1. Mount kits: the file, its loader, one kit per robot with today's ultrasonic (no behaviour
   change).
2. The 8x8 on the NXT in MuJoCo: the grid of rangefinders, `tof8x8@1` and an IMU site, mapd.
3. The characterisation session (2.6), when both cameras are here.
4. The camera adapter with the two settings files, fitted to step 3.
5. The lidar in MuJoCo and the scan plugin.
6. The iPhone: the truth recording on a real run, and an apartment scene from a scan.
7. The deck in MuJoCo (2.7): the payload's masses at their poses; the brake, tipping and
   acceleration checked; then the deck built in LEGO with its adapters.
8. The hybrids on the floor: each kit on the real robot, the same challenges as in sim.

**Order, amended 2026-12-08 (the operator):** step 5 (the lidar in MuJoCo, the scan plugin, SLAM
Toolbox as the map source) comes before step 2 (the 8x8 with mapd). It supersedes
[RFC-0025](RFC-0025-mvp1-to-mvp2.md) question 16's "depth, mapd" (2026-11-24) as to order only; both
sensors stay allowed, each by what feeds it ([RFC-0038](RFC-0038-navigator-for-any-robot.md) D10),
and the Pi module's buy order follows ([PI-MODULE-PLAN.md](../wip/PI-MODULE-PLAN.md)). The RPLIDAR
C1 was ordered 2026-12-08. The step numbers above are kept, so references to them hold.

## 4. Not in this RFC

The navigator's core (RFC-0038); learned controllers for the LEGO robots; object detection on the
OAK-D (the semantic map, RFC-0025 section 5); a third-party lidar beyond the C1 (the Hokuyo
UST-10LX and the Livox Mid-360 were looked at on 2026-12-08 and not bought); the real car
recordings the operator mentioned (a separate idea).

## 5. Open questions

- Which messages the sim adapters publish: ROS 2 topics only, or our sockets as well (decided with
  the ROS 2 container on the Pi).
- Whether the virtual 8x8 from a depth image is good enough for mapd, or the cameras need their
  own grid step.
- Whether CI can render (2.3); if not, camera tests run on the workstation only.
- The Pi's adapter plate (2.7): printed, cut, or improvised, depending on whether the operator has
  a 3D printer or access to one.
- **The Jetson (added 2026-12-08):** the operator has a Jetson Orin Nano Super developer kit
  coming. Where it serves: (a) on the desk, as the camera host: the D435f sends raw depth to its
  host, which the Jetson's GPU handles easily and a Pi 5 only tightly; (b) Isaac ROS, which makes
  RFC-0025 question 28 a live choice; (c) on a robot, only one that carries it: the developer kit
  is several times a Pi 5's weight and power (not measured), which section 2.7's deck and tipping
  check were not sized for. Recommendation: the Pi stays the LEGO robots' compute; the Jetson
  starts at the desk as the cameras' host and the place to try Isaac ROS, and goes on a robot only
  after a weight and tipping check in MuJoCo (2.7). The operator decides.
