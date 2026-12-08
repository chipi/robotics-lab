# Day 1, part 3: the Jetson Orin Nano Super on the desk

**Date:** written 2026-12-08, for the day it arrives. Part 1 is [the cameras](DAY1-1-CAMERAS.md),
part 2 [the Pi 5](DAY1-2-PI5.md). Its role (RFC-0039 section 5, a recommendation the operator has
not decided): the cameras' host at the desk and the place to try Isaac ROS; on a robot only after
a weight and tipping check in MuJoCo.

**The day's goal:** the Jetson boots on current JetPack, in its full power mode, reachable over
SSH, with the GPU usable from Docker; the D435f streams depth on it. Isaac ROS is day 2.

## What to have on the desk

- The developer kit and its power supply.
- **Storage: one thing to decide or buy.** The kit has no storage of its own. A microSD card works
  to start (a fresh one: the 64 GB card is the Pi's, the 32 GB the EV3's); an M.2 NVMe SSD is
  better, since Isaac ROS containers run to tens of GB. Recommendation: an NVMe SSD of 256 GB or
  more for the M.2 slot; a microSD of 64 GB or more if starting before it arrives.
- A screen with DisplayPort (the kit's video out is DisplayPort, not HDMI, as far as known; not
  checked), keyboard and mouse for the first boot; or the headless setup over USB serial in
  NVIDIA's guide.
- The D435f from part 1.

## Steps

### 1. Flash

1. Follow NVIDIA's "Jetson Orin Nano Developer Kit getting started" for the current JetPack: the
   SD card image written with Balena Etcher or the Imager, or SDK Manager from an Ubuntu host for
   NVMe. The Super kit is believed to ship with firmware that boots current JetPack; if it does
   not boot the image, the guide's firmware (QSPI) update comes first.
2. First boot: the Ubuntu setup (user, hostname `jetson`, time zone), then enable SSH with a key.

**Done when:** you log in over SSH.

### 2. Versions and power

1. Write down: `cat /etc/nv_tegra_release` (the L4T version), `lsb_release -a` (Ubuntu),
   `nvcc --version` or the CUDA version in `/usr/local/cuda` (CUDA), and the JetPack version from
   `apt show nvidia-jetpack`.
2. Power: `sudo nvpmodel -q` shows the mode; set the highest ("MAXN SUPER" on this kit, by
   NVIDIA's announcement), with `nvpmodel -m <id>` from the list `nvpmodel` prints. Then
   `sudo jetson_clocks` only for measurements, not left on.
3. Health under load: `tegrastats` while something runs; the fan spins, nothing throttles.

**What the versions decide:** if the Ubuntu is 22.04 (JetPack 6), ROS 2 Jazzy runs only in a
container (Humble is that Ubuntu's native ROS 2); if 24.04, Jazzy can be native. The lab stays on
Jazzy either way (RFC-0025 question 28, its 2026-12-08 note).

### 3. The GPU from Docker

1. JetPack carries Docker and NVIDIA's container runtime (believed; check `docker info` for
   `nvidia` among the runtimes).
2. Run a CUDA sample container for L4T from NVIDIA's NGC catalogue and see it find the GPU, or
   `dusty-nv/jetson-containers`, the community's Jetson images, whose ROS 2 and PyTorch images
   are the usual start (an outside project: your call).
3. A ROS 2 Jazzy container for arm64 runs `ros2 topic list`, as on the Pi.

**Done when:** a container uses the GPU, and ROS 2 runs in one.

### 4. The D435f on the Jetson

1. librealsense on Jetson: the RealSense ROS 2 wrapper's container, or librealsense built with its
   RSUSB backend (the way commonly used on Jetson; not checked for this JetPack).
2. `rs-enumerate-devices` sees it at USB 3 speed; depth at the mode chosen in part 1 streams
   without drops; `tegrastats` shows what it costs.
3. With ROS 2: `realsense2_camera` publishes depth and colour; from the workstation (same
   `ROS_DOMAIN_ID`) RViz2 shows the point cloud.

**Done when:** D435f depth arrives on the workstation from the Jetson over ROS 2.

## Write down

The four versions, the power mode, the storage used, whether the GPU works in Docker, and the
D435f's rate and CPU/GPU load. I put them in RFC-0039 and close the version part of RFC-0025
question 28.

## Day 2 onwards (not today)

- Isaac ROS: cuVSLAM (visual SLAM from the D435f) and nvblox (a 3D map with a 2D slice for
  planning), each a map source under RFC-0038 D9, compared with SLAM Toolbox on the lidar, same
  site, same route.
- The OAK-D Lite on the Jetson (DepthAI), and recording both cameras with the lidar running
  (RFC-0039 2.6).
- Not on a robot until RFC-0039 2.7's weight and tipping check.

## Not covered and not verified

The kit's video output and weight, the firmware state it ships in, the exact power-mode names and
ids, the container and package names above against today's releases, and whether Isaac ROS fits a
Jazzy lab (RFC-0025 question 28).
