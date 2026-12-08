# Day 1, part 1: the two depth cameras on the workstation

**Date:** written 2026-12-08, for the day the cameras arrive. **Asked by the operator:** "write
markdown plans for 1st day with cameras, Pi 5, Jetson, in this order." Part 2 is
[the Pi 5](DAY1-2-PI5.md), part 3 [the Jetson](DAY1-3-JETSON.md).

**The day's goal:** both cameras stream depth and colour on the workstation, each camera's factory
calibration is saved, and a first short recording of a plain wall at known distances exists. This
is the start of RFC-0039's characterisation session (section 2.6) and of each camera's settings
file (section 2.3). Nothing goes on a robot today, and no lab code changes.

**Why the workstation first:** it has USB 3, power and a screen, so a fault is the camera's, not
the Pi's power or the Jetson's setup.

## What to have on the desk

- The OAK-D Lite and its USB-C cable; the D435f and its USB-C cable. Use the cables in the box:
  USB 3 matters for depth, and many spare cables are USB 2 only.
- A tape measure, and a plain wall (no texture: the OAK-D Lite's passive stereo has holes there,
  which is what we want to see), plus one textured surface (a bookshelf, a patterned rug).
- The workstation's own USB 3 ports on the back, not a hub.

## Installs: your call before you run them

Both are new dependencies on the workstation (AGENTS.md: no new dependencies without approval;
here the operator is the one running them).

| Camera | What | How on this workstation (Arch-based) | Notes |
| --- | --- | --- | --- |
| D435f | librealsense (driver, `realsense-viewer`, `rs-enumerate-devices`) | the AUR package `librealsense` | ships its udev rules; the firmware update is done from `realsense-viewer` |
| OAK-D Lite | DepthAI (Python), its viewer | a venv of its own, outside the lab's venvs: `uv venv ~/cameras/oak && uv pip install --python ~/cameras/oak depthai` | needs a udev rule for vendor `03e7` (Luxonis's docs give the line); a viewer package is optional |

Keep both out of the lab's project venvs: the lab's camera adapter (RFC-0039 2.3) is designed
later, from what today shows.

## Steps

### 1. The D435f

1. Plug it into a back USB 3 port. `lsusb -t` should show it at 5000M; at 480M it is on USB 2
   (another cable or port).
2. `rs-enumerate-devices` lists it with its serial and firmware version. Write both down.
3. `realsense-viewer`: turn on Depth and RGB. If it offers a firmware update, take it now, before
   any measurement (a later update would change what was measured).
4. Save the calibration: `rs-enumerate-devices -c > d435f-calibration.txt` (the intrinsics of each
   stream and the extrinsics between them; the depth baseline is in there).
5. Note the depth modes it offers (resolution and frame rate) and pick the one to measure in;
   848x480 at 30 fps is the usual choice for depth on the D4xx (not checked on this unit).

**Done when:** depth and colour stream together for a minute without drops, and the calibration
file exists.

### 2. The OAK-D Lite

1. Plug it into another back USB 3 port; `lsusb -t` at 5000M as above.
2. Run DepthAI's example that lists devices, then its stereo depth example (the examples come with
   the `depthai` package's repository; which ones exist in the installed version is not checked).
3. Save the calibration: DepthAI reads it from the device (`readCalibration()`); its examples
   include one that dumps it to a JSON file. Save it as `oakd-lite-calibration.json`.
4. Note its depth modes, and whether "extended disparity" (closer minimum range) is on.

**Done when:** a depth image and a colour image stream for a minute, and the calibration file
exists.

### 3. The wall test, both cameras the same way

For each camera, on a tripod or a stack of books, looking square at the plain wall:

| Distance (tape, camera's front glass to wall) | Record |
| --- | --- |
| 0.3 m, 0.5 m, 1.0 m, 2.0 m, 3.0 m | 5 seconds of depth at each |

Then the same at 1.0 m on the textured surface. Save what each viewer records (the RealSense viewer
writes a `.bag`; for the OAK-D Lite, the DepthAI recording example, or a few saved depth frames).

**What it shows:** the depth error and noise growing with distance, the holes on the plain wall
(the OAK-D Lite should have more), and each camera's minimum range. These are the first numbers of
RFC-0039 section 2.3's noise models; the full session with the lidar running (2.6) comes once the
lidar is on the Pi.

### 4. Write down

A short note per camera, pasted to me or saved under `~/cameras/`: serial, firmware, the modes
chosen, the calibration file, the recordings' names and the distances. I turn it into
`docs/wip/lego-v1/CAMERAS.md` and the first settings files.

## Not covered today

- Mounting either camera on a robot, the Pi or the Jetson (parts 2 and 3).
- ROS 2: the cameras' ROS 2 drivers come on the Jetson (part 3).
- Fitting the noise models: done from the recordings, at the desk, later.
- Not verified: the package names and example names above against today's releases. The D435f
  has no IMU (the D435if does); check the box's label, since an IMU would matter for RFC-0039 2.4.
