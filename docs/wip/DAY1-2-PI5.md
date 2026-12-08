# Day 1, part 2: the Raspberry Pi 5 on the bench

**Date:** written 2026-12-08, for the day the Pi arrives. Part 1 is
[the cameras](DAY1-1-CAMERAS.md), part 3 [the Jetson](DAY1-3-JETSON.md). The kit:
[PI-MODULE-PLAN.md](PI-MODULE-PLAN.md) (a Pi 5 8 GB set, the Active Cooler, a 64 GB card).

**The day's goal:** the Pi boots headless from the 64 GB card, runs cool, is reachable over the
network with its clock in step with the workstation's, and runs ROS 2 Jazzy in a container. If the
RPLIDAR C1 has arrived, its scan shows on the workstation. Nothing goes on a robot today.

## What to have on the desk

- The Pi 5, the Active Cooler, the 64 GB microSD, the 27 W supply, the HDMI cable (only if
  something goes wrong; the plan is headless).
- The set's 32 GB card stays sealed for the EV3 (ev3dev takes SDHC, up to 32 GB). The set's card
  comes with Pi OS on it; we flash the 64 GB card fresh instead.
- If here: the RPLIDAR C1 and its USB adapter and cable.

## Decision before you flash: the OS

| | A. Raspberry Pi OS (64-bit, Lite) + ROS 2 Jazzy in Docker | B. Ubuntu Server 24.04 + Jazzy from apt |
| --- | --- | --- |
| Pi 5 hardware (cooler, Camera Module 3, firmware updates) | the reference: best supported | supported; the camera stack is less smooth (not checked on 24.04) |
| ROS 2 Jazzy | in a container (`ros:jazzy` images exist for arm64) | native, Tier 1 for Ubuntu 24.04 |
| Matches the plan | yes: RFC-0039 names "the ROS 2 container on the Pi" | no |

**Recommendation: A.** It is what RFC-0039 assumed, keeps the Pi's own hardware on the reference
OS, and the container is the same image on the Pi, the workstation and the Jetson.

## Steps

### 1. Flash (on the workstation)

1. Raspberry Pi Imager: device Pi 5, OS "Raspberry Pi OS Lite (64-bit)", the 64 GB card.
2. In its settings before writing: hostname `lego-pi`, your user, **an SSH public key** (no
   password login), Wi-Fi with the country set, the time zone.
3. Fit the Active Cooler to the Pi (its clips and its fan cable to the FAN header) before the
   first boot.

**Done when:** the card is written and verified by the Imager.

### 2. First boot

1. Card in, power on, wait two minutes; `ssh <you>@lego-pi.local` (or find its address on the
   router).
2. `sudo apt update && sudo apt full-upgrade`, then `sudo rpi-eeprom-update` (the bootloader);
   reboot if either says so.
3. Health: `vcgencmd measure_temp` at idle (expect roughly 40 to 50 C with the cooler; not checked),
   `vcgencmd get_throttled` must print `throttled=0x0` (anything else: power or heat).
4. Load test for five minutes (`stress-ng --cpu 4 --timeout 300s`, an apt package): the
   temperature levels off, the fan spins up, `get_throttled` stays `0x0`.

**Done when:** it is reachable by SSH with your key, up to date, and stays unthrottled under load.

### 3. Time and network

1. `timedatectl` shows the clock synchronised. The lab records runs with wall time on two
   machines, so the Pi and the workstation must agree: compare `date +%s.%N` on both, or
   `chronyc tracking` if chrony is installed. Under 10 ms apart is good on a LAN (a target, not a
   measured number).
2. Tailnet: whether the Pi joins your tailnet is yours to decide; the lab only needs the LAN today.

### 4. Docker and ROS 2 Jazzy

1. Docker from Docker's own apt repository for Debian (the convenience script also works); add
   your user to the `docker` group on the Pi.
2. `docker run --rm -it --net=host ros:jazzy-ros-base ros2 topic list` prints `/parameter_events`
   and `/rosout`.
3. Across the LAN: in the container on the Pi `ros2 run demo_nodes_cpp talker` (needs
   `ros:jazzy` with the demos, or the `ros-jazzy-demo-nodes-cpp` package added), and on the
   workstation the listener in the same image; both with the same `ROS_DOMAIN_ID`. If the
   listener hears nothing, it is DDS discovery on Wi-Fi (multicast): note it, do not fix it today.

**Done when:** a ROS 2 message crosses from the Pi to the workstation, or the failure is written
down.

### 5. If the RPLIDAR C1 is here

1. Plug it in; `ls /dev/ttyUSB*` shows its adapter.
2. Its ROS 2 driver is SLAMTEC's `sllidar_ros2`, built in the Jazzy container (the C1's launch
   file is `sllidar_c1_launch.py` in that repository; not checked against today's release). The
   container needs `--device /dev/ttyUSB0`.
3. On the workstation, RViz2 on `/scan` with the fixed frame `laser`: the room's walls appear.

**Done when:** a scan of the room shows on the workstation. SLAM Toolbox is day 2.

### 6. Optional, if time is left: the EV3's card

Flash ev3dev's image to the set's 32 GB card with the Imager's "use custom" (ev3dev's latest
image; which Python it carries, believed 3.5, is checked then). That card goes in the EV3 on its
own day (PI-MODULE-PLAN order step 1).

## Write down

The OS and version, `uname -a`, the idle and loaded temperatures, the clock difference to the
workstation, whether ROS 2 crossed the LAN, and the lidar's result. I put them in
`docs/wip/PI-MODULE-PLAN.md` and RFC-0039.

## Not covered today

- The VL53L8CX: its breakout's supply voltage is not verified, so it waits for its own careful
  session (3.3 V from the Pi until checked).
- The BNO085, the cameras on the Pi, nxt-web or the connector on the Pi, power from a power bank,
  mounting on LEGO (RFC-0039 2.7).
- Not verified: the expected temperatures, the package and launch-file names, the Imager's menus.
