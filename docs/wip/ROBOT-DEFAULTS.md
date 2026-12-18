# The robots' physical defaults: what each value is, and what it should be

**Status:** inventory and research, 2026-12-11. Nothing in a profile, a robot file or the code was
changed. No simulator was run and no robot was touched. Every figure is either read from a file
named here, taken from a source with a URL, or calculated with the working shown. Where a source
could not be read, the row says so (class `3*`, section 2.4).

**The rule (the operator's):** a robot's physical characteristics are not chosen. Each value comes
from evidence, in this order of preference:

| Class | Meaning |
| --- | --- |
| 1 | A datasheet or an official specification |
| 2 | Physics or a calculation from class 1 (or from a stated model number), the working shown |
| 3 | A published community measurement, cited as such (`3*`: the source is named but I could not read it) |
| 4 | Our own recorded measurement in this repository (a simulator measurement is marked `4s`) |
| 5 | Unknown: a measurement protocol is given in section 6 |

The `Cls` column is the class of the best evidence for the **real robot's** value. A value that is
only measured in the simulator is `4s` and, for the real robot, still unknown; the Agreement column
says so. The word "conflated" marks a place where a simulator value stands in for a real-robot
value (section 4).

## 1. What was searched

Scope: `robots/`, `apps/`, `libs/`, `docs/`, excluding `.venv`, `site`, meshes, `*.stl`, `*.mcap`.
Profiles: `robots/nxt-shooterbot`, `ev3-base`, `ev3-track3r`, `ev3-spike3r`, `duck` (`profile.json`,
`kinematics.json`, `robot.json`, `robot.xml`, `duck/calibration/sim.json`). Code constants: `libs/simhost`,
`libs/legoconnect`, `libs/navcore`, `libs/runner`, `apps/nxt-web`, `apps/ev3-gate`,
`robots/duck/src/duck_lab`, and Pollen's microduck sources under `/work/pollen` (read-only, for
the duck's sensors). The duck's MJCF is Pollen's (`microduck_rl`), not in this repository.

No file of the repository records a measurement made on a real NXT, a real EV3 or a real duck.
The NXT's D1 visit ([NXT-D1-CHECKLIST](NXT-D1-CHECKLIST.md)) and the duck's
[REAL-DUCK-MEASURE](REAL-DUCK-MEASURE.md) scripts are prepared and, by every file read, not run
(`K16` in [KNOWN-ISSUES](KNOWN-ISSUES.md) is open). Everything labelled `4s` below is a
simulator measurement. Class `P` marks a constant of the lab's own brick or gate program (the 15 cm
stop, for instance): it is not a physical characteristic and is not counted.

## 2. Sources

### 2.1 Official (class 1)

| Tag | Source | What was read |
| --- | --- | --- |
| S1 | [VL53L5CX datasheet DS13754 Rev 2, ST](https://cdn.sparkfun.com/assets/6/e/3/0/6/vl53l5cx-datasheet.pdf) (SparkFun's mirror of ST's PDF) | Table 1: ranging 2 to 400 cm per zone, 60 Hz capability. Table 2: detection volume 45 by 45 degrees, 63 diagonal; exclusion zone 55.5 by 61, 82 diagonal; measured with an 88 % target at 1 m, dark, 8x8, 15 Hz. Table 18: maximum ranging at 15 Hz, 8x8, full FoV, white 88 %: typical 3500 mm dark and 1100 mm at 5 klux (inner zones), 3100 and 1000 (corners); grey 17 %: 1300 and 800 (inner), 1100 and 650 (corners). Accuracy table: 20 to 200 mm, 8x8 15 Hz: plus or minus 15 mm (grey 17 %); 201 to 4000 mm: plus or minus 5 % (white) and 5 to 11 % (grey) |
| S2 | [UM2884, ST's VL53L5CX driver guide](https://core-electronics.com.au/attachments/localcontent/um2884-a-guide_75701dc7b2e.pdf) (mirror) | Table 2: ranging frequency 1 to 60 Hz at 4x4, 1 to 15 Hz at 8x8. Integration time: Autonomous mode only, default 5 ms, 8x8 is four integration times, their sum plus 1 ms must fit the period |
| S3 | [LSM6DSV16X datasheet DS13510 Rev 4, ST](https://www.st.com/resource/en/datasheet/lsm6dsv16x.pdf) | Gyroscope: 17.50 mdps/LSB at plus or minus 500 dps, zero-rate level plus or minus 1 dps, zero-rate drift plus or minus 0.006 dps per degree C, rate noise density 2.8 mdps per root hertz |
| S4 | [LEGO EV3 help: Gyro block](https://ev3-help-online.api.education.lego.com/Retail/en-us/Gyro.html) | "Small inaccuracies in the rotation rate will add up over time and cause the rotation angle to drift"; the advice is to reset. No number is given on the page |

### 2.2 Community and library documentation (class 3)

| Tag | Source | What was read |
| --- | --- | --- |
| C1 | [ev3dev lego-linux-drivers, sensor data](https://docs.ev3dev.org/projects/lego-linux-drivers/en/ev3dev-stretch/sensor_data.html) | EV3 gyro: rate range plus or minus 440 deg/s, whole numbers; angle in whole degrees. EV3 ultrasonic: `US-DIST-CM` 0 to 2550 in tenths of a cm (255.0 cm). NXT ultrasonic: `US-DIST-CM` 0 to 255, whole cm. EV3 ultrasonic: mode writes every 100 ms can lock it up, 250 ms recommended |
| C2 | [ev3dev lego-linux-drivers, motors](https://docs.ev3dev.org/projects/lego-linux-drivers/en/ev3dev-stretch/motors.html) | `max_speed` is "the speed of the motor at 9V with no load"; the page prints no per-motor number |
| C3 | [python-ev3dev `wheel.py` (Radboud mirror)](https://www.cs.ru.nl/lab/api/ev3dev2_version2.1.0/source+ev3dev2.wheel.py.html) | `EV3Tire`: part 44309, set 31313, 43.2 mm by 21 mm. `EV3EducationSetTire`: part 41897, set 45544, 56 mm by 28 mm |
| C4 | [LDraw `56145.dat`](https://library.ldraw.org/library/official/parts/56145.dat) | "Wheel Rim 20 x 30", keyword `43.2 x 22` (the tire it carries); BrickLink's listing names the rim "30.4mm D. x 20mm" ([BrickLink 56145](https://www.bricklink.com/v2/catalog/catalogitem.page?P=56145), title only, page not read) |
| C5 | [leJOS `NXTUltrasonicSensor`](https://lejos.sourceforge.io/ev3/docs/lejos/hardware/sensor/NXTUltrasonicSensor.html) | Theoretical range 0.04 to 2.54 m; a sample every 30 ms in distance mode, about 70 ms in ping mode |
| C6 | [EV3 gyro sensor accuracy (one experimenter)](https://www.sites.google.com/site/ev3basic/ev3-basic-programming/using-sensors/gyro-sensor-accuracy) | 40 or more hand-rotated trials: clockwise turns under-read by about 2.5 %, counter-clockwise nearly right, differing between power-ups; once the reading "started wandering" at -0.5 deg/s. The angular rate is rounded to whole degrees per second, so slow turns lose more |
| C7 | [Mindboards forum, "Ultrasonic versus infrared"](https://mindboards.org/viewtopic.php?t=345) | One NXT, a block at 30 inches, the sensor stepped in 2 degree increments: detected from 45 degrees left to 45 degrees right, "about a 90 degree field of view". A target-dependent detection window, not a beam angle |

### 2.3 The duck's maker (class 1 for identities, 3 for their assumptions)

Pollen's source under `/work/pollen/microduck` (read 2026-12-11, not copied): `tof/src/sensor.rs`
(the ToF is a VL53L5CX or a VL53L8CX, one interface), `tof/src/main.rs` (ranging 15 Hz, 8x8, a frame
every 66 ms), `maploc/src/mapper.rs:184` (`tof_latency_ms: 60.0`, their assumption, not a
measurement), `duck-control/src/imu.rs` (the trunk IMU is the `imu_to_dxl` v2 board, an LSM6DSV16X,
plus or minus 500 dps at 17.5 mdps/LSB, read in the servo bus's `sync_read`),
`duck-ipc-proto/src/lib.rs:1248` (the head IMU is a BMI088 on the `zero3` HAT or an LSM6DSV16X on
the `beta` face board). Which board this lab's duck has is not stated in the repository.

### 2.4 Named but not read (class `3*`), and what failed

- LEGO's published figures for the EV3 Large Motor (160 to 170 rpm, 20 N.cm running, 40 N.cm stall)
  reached me only as a search-result summary attributed to
  [Brickimedia 45502](https://en.brickimedia.org/wiki/45502_EV3_Large_Servo_Motor); the page itself
  answered "Access Denied" (Anubis) when fetched.
- The NXT motor's figures (about 170 rpm no load, 50 N.cm stall, 16.7 N.cm at maximum power) are
  Philippe Hurbain's measurements ([motor comparison](https://www.philohome.com/motors/motorcomp.htm),
  [NXT motor internals](https://philohome.com/nxtmotor/nxtmotor.htm)); both answered HTTP 403 to the
  fetch tool, so the numbers reached me only as a search summary. The repository's own test says of
  170 rpm "an assumption" (`apps/nxt-web/tests/test_mj_ev3_base.py:122`).
- The EV3 ultrasonic's "3 to 250 cm, plus or minus 1 cm" is repeated on retailer pages
  (for example [Galaxus](https://www.galaxus.ch/en/s5/product/lego-mindstorms-ev3-ultrasonic-sensor-lego-5838512));
  I did not read an official LEGO page that says it.
- The EV3 gyro's "1 kHz sample, 440 deg/s": the 440 is confirmed by ev3dev (C1); the 1 kHz is a
  search-result statement only.
- The NXT ultrasonic's official beam angle, range and update period (LEGO's Hardware Developer Kit,
  Appendix 7): not found as readable text. The brick's own "NXT HDK" PDFs were not retrieved.
- BMI088's datasheet (Bosch): the fetch timed out. No BMI088 number is used.
- Numbers for the EV3 Infrared Sensor (the Track3r and Spike3r profiles' `range_m` 0.7): no source
  was searched.
- The duck's servo (Dynamixel XL330) datasheet: not read; the profile's text quotes Pollen's code.

## 3. Calculations

Notation: `r` wheel or effective sprocket radius, `W` the effective track width (ADR-0013: the number
that makes a measured turn come out right, not the distance between the track centres), `p` the
power percent, `v100` the forward speed at power 100.

**C1. Motor shaft speed.** 170 rpm is 170 x 2 pi / 60 = 17.80 rad/s; 160 rpm is 16.76 rad/s. Inputs:
no-load speed at 9 V, `3*` for both motors (section 2.4). A DC motor's no-load speed falls roughly
in proportion to the supply voltage, so at the sim gate's 7.4 V (`apps/ev3-gate/ev3_sim_mujoco.py:29`)
the 9 V figure scales by 7.4 / 9 = 0.82 (physics, not measured on this brick).

**C2. NXT top speed.** Direct drive, `v = omega x r`. With the tire of rim 56145 (43.2 mm, C4, so
`r` = 0.0216 m): 17.80 x 0.0216 = **0.385 m/s no load at 9 V**; with the model's `r` 0.022 m:
0.392. The profile's 0.3 m/s is 78 % of 0.385. The simulator's own wheel speed at power 100 is
0.3 / 0.022 = 13.64 rad/s = 130 rpm, 77 % of 170 (`apps/nxt-web/src/nxt_lab/mj_world.py:65`). A load
does not explain the gap: rolling resistance of 0.7 kg at 0.1 is 0.7 x 9.81 x 0.1 x 0.0216 = 0.015
N.m on a shaft with a stall torque of about 0.5 N.m, a 3 % speed loss. Battery voltage can
(a 7.5 to 8.4 V pack gives 83 to 93 % of 9 V: 0.32 to 0.36 m/s) and so can the treads. So
**0.30 to 0.38 m/s is the plausible range; the value is not derived by anything.** This is a
bound, not a measurement (class 2 bound, class 5 value).

**C3. The NXT's tacho ratio and the 0.0382 m "sprocket".** `WorldParams.tacho_deg_s_per_power` is
9.0 (`apps/nxt-web/src/nxt_lab/world.py:34`), "about an NXT motor unloaded". At power 100 that is
900 deg/s = 150 rpm. A 170 rpm motor is 1020 deg/s, 10.2 deg/s per power: the assumed 9.0 is
**12 % low** against the figure the repository itself uses elsewhere. The sim's tacho ratio is
9.0 x 100 / degrees(13.636) = 1.152 (`mj_world.py:68`), and the sprocket diameter the sim host gives
the connector (`libs/simhost/src/simhost/host.py:34`, 0.0382 m) is 2 x 0.022 / 1.152 = 0.0382. So
**0.0382 m is not a measured sprocket: it is an artefact of two assumptions (0.3 m/s and 9.0
deg/s per power).**

**C4. Full-turn rate, tracks at plus and minus `p` percent.** Each track moves `v = (p/100) x v100`,
and `omega = 2 v / W`. At p = 50:

| `v100` (m/s) | `W` (m) | omega (rad/s) | Note |
| --- | --- | --- | --- |
| 0.3 | 0.14 (the model's track spacing, `robot.xml:58-65`) | 2.14 | geometric, no scrub |
| 0.3 | 0.1599 (`host.py:34`, measured by the sim's own turn-on-the-spot) | 1.88 | agrees with 1.85 within 1.4 % |
| 0.3 | 0.200 | 1.50 | the `W` the profile's 1.5 rad/s would need: 43 % wider than the spacing |
| 0.385 | 0.14 | 2.75 | no-load speed |
| 0.385 | 0.1599 | 2.40 | no-load speed |

So **1.85 is reproducible from the model's own geometry (class 4s); 1.5 is not derived from
anything**: it needs a scrub factor `W/spacing` of 1.43 where MuJoCo gives 1.14 (class 5).
For the EV3 base (wheels, not tracks): `v100` = 17.8 x 0.028 = 0.498 m/s (the profile's 0.497),
`omega` at p = 50 is 2 x 0.249 / 0.0984 = **5.07 rad/s geometric**, against the profile's 4.2
(0.83 times it, "the contact's scrub in it"): the profile's `W` is 0.1187 m, 1.21 times the
spacing. A two-wheel base on a ball caster scrubs little in reality, so the real rate is between
4.2 and 5.07 before the battery factor of C1 (at 160 rpm: 4.77); none of it is measured.

**C5. EV3 range of top speed.** 16.76 to 17.80 rad/s x 0.028 m = **0.469 to 0.498 m/s** no load at
9 V; at 7.4 V, x 0.82: 0.38 to 0.41 m/s. The profile's 0.497 is the top of the range at 9 V.

**C6. Motor stiffness in the model.** The simulated motors are velocity servos, torque =
`kv x (command - speed)` clipped at `forcerange`. A real DC motor's slope is stall torque over
no-load speed: NXT 0.5 / 17.8 = 0.0281 N.m.s/rad (stall `3*`, 50 N.cm), EV3 0.4 / 17.8 = 0.0225. The
model's `kv` is 0.2 (NXT, `kinematics.json:17`) and 0.05 (EV3, `kinematics.json:12`): **7.1 times and
2.2 times stiffer**. A simulated track holds its commanded speed under a scrubbing load that a real
motor would slow under, so the simulated turn is faster than a real one at equal commanded power.
The stall torques themselves match the model's `forcerange` (0.5 and 0.4 N.m).

**C7. EV3 braking.** The simulator slews the brake at 250 % per second so that it does not pitch
over (`ev3_sim_mujoco.py:36`): a stop from 0.498 m/s takes 0.4 s and 9.5 cm, an average deceleration
of 0.498 squared over (2 x 0.095) = 1.31 m/s squared (class 4s; "the real brake is unmeasured",
`docs/wip/LEGO-V1.md:97`). The ev3 gate's real stop is `stop_action brake` (`ev3_gate.py:152`).

**C8. Point misplacement from latency and turn rate.** A sensor sample taken `t` seconds ago was taken
at a heading `omega x t` earlier than the pose it is placed with. A return at range `d` lands
`d x sin(omega t)` to the side of where it is; along the heading, translation misplaces it `v x t`.
The simulator sensor has `latency_ms` 0 in every profile.

| omega (rad/s) | t = 30 ms | 50 ms | 80 ms | 100 ms |
| --- | --- | --- | --- | --- |
| NXT 1.5: angle / lateral at 1 m | 2.6 deg / 0.045 m | 4.3 / 0.075 | 6.9 / 0.12 | 8.6 / 0.15 |
| NXT 1.85 (sim): angle / lateral at 1 m | 3.2 / 0.055 | 5.3 / 0.092 | 8.5 / 0.147 | 10.6 / 0.184 |
| EV3 4.2: angle / lateral at 1 m | 7.2 / 0.126 | 12.0 / 0.208 | 19.3 / 0.33 | 24.1 / 0.408 |

The duck, 1.0 rad/s asked (about 0.65 achieved in the simulator): 3.4 degrees at 60 ms and 5.7 at
100 ms (2.2 and 3.7 at 0.65); at 1 m that is 0.06 and 0.10 m. At 2 m, double the lateral figures.
Along the heading at 0.3 m/s: 0.9, 1.5, 2.4 and 3.0 cm for the
same four latencies. The repository's own EV3 record (sim, `docs/wip/EV3-NOPATH.md` section
"heading lag") has a median heading lag of 0.201 rad for frames turning above 1 rad/s, which
is 12 degrees, the 50 ms row.

What the latency is made of, per sensor, and what is known:

- NXT ultrasonic: the sensor's own sample, 30 ms in distance mode (C5, `3`), the connector's
  poll (20 Hz, so up to 50 ms, measured 19.8 Hz, class 4), the brick's mailbox and the USB or
  Bluetooth hop (not measured). Sound flight is 2 x 2.55 / 343 = 15 ms at the range limit. A floor
  of about 30 ms and a ceiling of about 100 ms is arithmetic on those pieces, not a measurement.
- EV3 ultrasonic: the sensor's own interval is not in any source I read (class 5); the gate reads
  every 50 ms (`ev3_gate.py:58`).
- Duck ToF: frames every 1000 / 15 = 66.7 ms (S2, the 8x8 ceiling; measured 14.8 Hz, 67.6 ms), the
  data of a frame is ready at the end of its ranging period, so a frame is up to one period old when
  read, plus the bus transfer (Pollen counts about 5 % of a 400 kHz bus at 15 Hz, `tof/src/main.rs`)
  and robotd's pairing with a state. Pollen's own mapper assumes 60 ms.

**C9. Gyro bounds.** The duck's LSM6DSV16X: noise 2.8 mdps per root hertz over a 30 Hz half
bandwidth is 2.8e-3 x sqrt(30) = 0.015 deg/s rms, negligible; the zero-rate level is plus or minus
1 dps uncorrected (S3), which is 60 degrees per minute, so the chip's own bias estimation (the
SFLP block, per `imu.rs`) carries the heading; its residual is not in the datasheet. The EV3
gyro: C6's one case of -0.5 deg/s is 30 degrees in 60 s, which at 1 m is a 0.5 m lateral error.
The gate's `GYRO-G&A` angle is a whole number of degrees (C1), a quantum of 0.0175 rad.

**C10. Heading error from a wrong track width.** The odometry heading is
`(right travel - left travel) / W_assumed`. If the real `W` is `k` times the assumed one, a true 90
degree turn reads `90 / k`: with the sim's 0.1599 given to a brick whose `W` is 0.200, it reads
72 degrees; with 0.14 against 0.1599, 103 degrees.

## 4. Where a simulator value and a real-robot value are conflated

| # | Where | What stands in for what | Evidence in the repository |
| --- | --- | --- | --- |
| F1 | NXT `locomotion.yaw_max_rad_s` 1.5 against `variants.sim` 1.85 (`profile.json:25`, `:126`; `simhost/nxt.py:31`) | The split is made correctly, but neither is measured: 1.85 is MuJoCo's (reproduced by C4), 1.5 is K16's assumption. The real brick keeps a number nothing supports | `test_simhost.py:803` holds the two together |
| F2 | EV3 base `cruise_mps` 0.497 and `yaw_max_rad_s` 4.2 (`profile.json:21-22`) | The profile's own text says they are "the MuJoCo model's own numbers, taken from the model, not from the brick". There is no sim variant for them, so the real brick inherits the simulator's. The Track3r's real robot file takes the NXT's 0.3 and 1.5 (`apps/mission-control/robots.ev3/ev3-1.json:5`) | |
| F3 | NXT `sprocket_diameter_m` 0.0382 and `track_width_m` 0.1599 (`simhost/host.py:34`) | The simulator host's connector settings are the MuJoCo model's calibrated geometry (C3, `mj_world.py:131`); the legoconnect test file and `cli.py:4` use 0.038 and 0.16. A real brick needs its own (D1 step 3 and 4); C10 shows what a copy costs | |
| F4 | NXT `reflex_ahead_m` 0.35 and `arc.clear_mm` 250 (`profile.json:81`, `:69`) | The 0.10 m "to stop in" is the EV3 simulator's 9.5 cm stop (`profile.json` `measured` cites `LEGO-V1.md`); the NXT's stop is not measured | `NXT-D1-CHECKLIST.md` E.2 measures it |
| F5 | EV3 gate simulator battery 7400 mV (`ev3_sim_mujoco.py:29`) against the 170 rpm figure at 9 V | The model's no-load speed is a 9 V number, the simulated battery is 7.4 V | C1 |
| F6 | EV3 gyro: "simulated, without drift or noise" (`ev3-base/profile.json` sim description) | A noiseless sim gyro stands in for one that drifts (C6, C9) | |
| F7 | Ultrasonic cone 30 degrees (`profile.json:76`, `nxt_lab/world.py:30`, `mj_world.py` rays) | The simulator's assumption "from memory of the data sheet" is the real brick's declared `fov_deg`, the NXT's `pivot_first_deg` 30, and the EV3's ray fan | `NXT-D0.md:122`; community values range from 22 to 90 degrees (C7, search summaries) |
| F8 | `latency_ms` 0 in all five profiles | The simulated sensor has none; the field is the real robot's. The profile text says "a default, not a finding" | C8 |
| F9 | Duck `tof8x8.range_m` 4.0 (`profile.json:118`) and the runner's `TOF_RANGE_M` 4.0 (`libs/runner/src/labrunner/scene.py:16`) | The simulator returns a clean range to 4 m on any surface; the datasheet's typical limit for a 17 % grey target is 0.65 to 1.3 m (S1 Table 18) | |
| F10 | Duck ToF range kind and pitch: real `axial` and 3.0 degrees (mapd), sim `radial` and 2.5 (`profile.json:132`, `:331`) | Two different values for two different things; correct as a variant, and the real one is unmeasured | `lab-measure-range` exists, not run |
| F11 | Duck `locomotion.stand_turn.min_rad_s` 1.1 and the `odometry` scales (`profile.json:104`, `:314`) | Measured in the simulator (`4s`), written where the real robot reads it; the text says "Not measured on the real duck" | `drive_response.py`, `odom_by_speed.py` |
| F12 | NXT and EV3 `evaluator.reached_m` 0.30 | Derived from simulator goal runs, some on the kinematic engine that ADR-0039 deleted (the profile text counts "both engines") | `profile.json:104` text |
| F13 | NXT `tacho_deg_s_per_power` 9.0 (`world.py:34`) | The fake robot's number is the simulated tacho's, and through C3 sets the geometry given to the connector | |
| F14 | EV3 ultrasonic mount (`robot.xml:54`) | The simulator model's site, a hand placement on a frame that "our additions" (not the MOC) put there, is the profile's `mount` | `ev3-base/README.md` section E |
| F15 | Duck error budget terms (`profile.json:252-300`) | All measured in the simulator ("2026-12-03, in the simulator") and held under `variants.sim` only; the base `error_budget` carries none of them. The LEGO robots have no error budget at all | |

## 5. The inventory and the table

Columns: **Today** is the value and its `file:line`; **Used by** is what reads it;
**`measured` today** is what the file says (quoted or abbreviated, `none` when the file says
nothing); **Evidence** is the evidence value or range and its working; **Source** names section 2
or 3; **Agreement** is matches, differs by X, or unknown; **If corrected** is what changes. Profile
paths are relative to `robots/<robot>/`. `P` is `profile.json`, `K` is `kinematics.json`.

### 5.1 NXT Shooterbot (`robots/nxt-shooterbot`)

| ID | Parameter | Today | Used by | `measured` today | Evidence | Cls | Source | Agreement | If corrected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| N1 | Wheel radius | 0.022 m (`robot.xml:7`, `:63`) | MuJoCo wheel, `rad_s_at_100` (`mj_world.py:52`), odometry | none (kinematics "approximation") | Rim 56145 carries the 43.2 mm tire: r = 0.0216 m | 3 | C4, C3 | Differs by 0.4 mm (1.9 %) | Sim speed per rad/s; small |
| N2 | Effective sprocket diameter (what the tacho reads as distance) | 0.0382 m (`simhost/host.py:34`); `nxt-web` config unset (`config.py:40`) | connector odometry, Observatory pose | `mj_world.py:131`: "the wheel's, over the tacho ratio" | Unknown; the motor-to-sprocket gear is "not measured" (`profile.json` joints); 0.0382 is an artefact (C3) | 5 | C3 (calc), D1 step 3 | Unknown (F3) | Distance error of the dead reckoning, 1:1 |
| N3 | Track spacing (track centres) | 0.14 m (`robot.xml:58-65`) | Turning geometry in the sim | `kinematics.json` "APPROXIMATION", placed by hand | Unknown; ruler | 5 | | Unknown | Sets N4 |
| N4 | Effective track width W | 0.1599 m in the sim host (`host.py:34`); `nxt-web` unset | connector heading, Observatory pose | `mj_world.py:131-141`: measured by a turn on the spot in MuJoCo, 0.157 against 0.14 | Sim: 0.1599 (4s). Real: unknown; 1.5 rad/s would need 0.200 (C4) | 5 | D1 step 4 | Unknown (F1, F3) | Heading of every dead-reckoned pose (C10) |
| N5 | Motor no-load speed | none in the MJCF; implied 13.64 rad/s = 130 rpm (`mj_world.py:65`) | sim wheel speed at power 100 | none | About 170 rpm at 9 V (17.80 rad/s) | 3* | section 2.4 (Philo), C2 | Differs by -23 % (implied 77 % of 170) | Sim speed range; see N8 |
| N6 | Power-to-speed mapping | Linear: `ctrl = power/100 x rad_s_at_100` (`mj_world.py:162`) | sim; the connector's `to_tracks` (`legoconnect/settings.py:50`) assumes the same | D1 step 1: "the model assumes speed is linear in power (not verified)" | Real: robotd's mailbox power (regulation, deadband, curve) not read or measured | 5 | D1 step 1 | Unknown | The whole speed command; the minimum moving power |
| N7 | Tacho rate | 9.0 deg/s per power (`world.py:34`) | Sim tacho, N2 | "about an NXT motor unloaded, not measured" | 170 rpm = 1020 deg/s = 10.2 deg/s per power (C3) | 3* | C3 | Differs by -12 % | Sim odometry geometry (F13) |
| N8 | Top speed `cruise_mps` | 0.3 m/s (`P:24`), robot file `nxt-1.json:5`, `world.py:22` | MC adapter and connector scaling, time limits, stuck window | "assumed, not measured (K16)" | 0.385 m/s no load at 9 V; plausible 0.30 to 0.38 m/s (C2) | 5 | D1 step 1; bound C2 | Unknown; the value is inside the plausible range | Every duration the navigator estimates from speed |
| N9 | Full-turn rate `yaw_max_rad_s` | 1.5 rad/s (`P:25`) | Adapter, `yaw_gain`, pivot rules | "assumed, not measured (K16)" | Nothing supports 1.5 (needs W = 0.200, C4); geometry gives 1.88 to 2.14 | 5 | D1 step 2; C4 | Unknown; sim differs by +23 % (F1) | Pivot gain and band, turn timing, heading prediction |
| N10 | Full-turn rate in the simulator | 1.85 rad/s (`P:126`, `simhost/nxt.py:31`) | MC adapter and connector in the sim | "the MuJoCo model's value, not the brick's" | 1.88 from 0.1599 and 0.3 (C4) | 4s | C4 | Matches the sim within 1.4 % | none while it stays a sim value |
| N11 | `slowest_mps` and `pace.caution_mps` | 0.1 (`P:28`, `:43`) | Navigator pace | "a third of cruise" | The slowest speed at which the tracks move reliably (deadband); unknown | 5 | D1 step 1 (extended, 6.2) | Unknown | Pace near drops and passages |
| N12 | Accelerations | none in the profile; the sim's is emergent (velocity servo, `kv` 0.2, wheel inertia) | the sim's start and stop; the reflex distance | none | Real: unknown | 5 | protocol 6.2 | Unknown | Reflex stopping budget, odometry at speed changes |
| N13 | Slip | none in the profile (`turn_slip` 0.9 went with the kinematic engine, `world.py:15`); in MuJoCo it is `wheel_friction` and scrub, W/spacing = 1.14 | sim odometry error | none | Real: unknown | 5 | D1 step 4 gives it as W / centre distance | Unknown | Dead-reckoning error |
| N14 | Footprint radius | 0.10 m (`P:16`) | Planner (lethal and inflate rings), pivot clearances, start-pose check (`world.py:24`) | "not measured: the run format's FOOTPRINT, nominal" | Unknown; the model's extents were not computed; the circle must be round the turning centre, which for tracks is mid-track, not the body origin | 5 | protocol 6.2 | Unknown | The base of every planner ring |
| N15 | Footprint height | 0.12 m (`P:17`) | Run format drawing | same | Ruler | 5 | | Unknown | Cosmetic (no overhead logic) |
| N16 | `lethal_m` / `inflate_m` | 0.14 / 0.30 (`P:18-19`) | Planner rings | "assumed: the duck's margins (+0.037, +0.16) on this radius" | Not a physical size: absorbs pose error, so it is the robot's error budget. The duck's budget terms (simulator): plan loss 0.113, normal error 0.089, cross track 0.060 m. The NXT has none | 5 | protocol 6.2 (square test) | Unknown | Which gaps are passable; goals refused or collided |
| N17 | `reached_m` | 0.30 m (`P:104`) | Runner's truth evaluator | "operator's choice (2026-12-09)... truth ended 0.07 to 0.26 m from the goal in 60 runs" | Same: depends on dead-reckoning error | 4s | the profile's text | Sim only (F12) | Whether runs count as reached |
| N18 | Ultrasonic range | 2.55 m (`P:76`), `us_max_cm` 255 (`world.py:32`) | Range plugin, sim | none | Register ceiling 255 cm (C1, C5: 2.54 m); the echo range is shorter and unmeasured | 3 | C1, C5 | Matches the register; real echo range unknown | Free-space extent of a no-echo reading |
| N19 | Ultrasonic cone `fov_deg` | 30 degrees (`P:76`), `us_cone_deg` (`world.py:30`) | `range1d@1` map-explains, `pivot_first_deg`, sim rays (9) | "from memory of the data sheet", declared unverified | Unknown: reports 22 to 90 degrees depending on target and threshold (C7, search summaries) | 5 | D1 E.5 | Unknown (F7) | What the reflex sees at the side; pivot band; map-explains |
| N20 | Ultrasonic mount | x 0.10, z 0.08, no pitch (`P:79`, `world.py:28-29`) | Sim ray origin, planner `arc.clear_mm` | "NXT-D0.md: guesses; D1 measures" | Unknown; no ultrasonic is in the instructions (`shooterbot.ldr` header) | 5 | D1 E.6 | Unknown | Reflex distance, map placement of returns |
| N21 | Ultrasonic update period | `rates.state_hz` 2 (not the sensor); connector poll 20 Hz (`legoconnect/connector.py:27`), measured 19.8 Hz | Frame stamping | "the sensor's own interval is unknown" | 30 ms per sample in distance mode (C5); the poll is ours | 3 | C5 | Sensor side differs by an unknown; poll matches its own 20 Hz | Frame age; C8 |
| N22 | `latency_ms` | 0 (`P:77`) | Frame placement (RFC-0038 capture interpolation) | "unknown, not measured: 0 is a default, not a finding" | 30 to about 110 ms by arithmetic (C8); unknown | 5 | D1 E.9 (new) | Differs by at least 30 ms if C5 is right | Up to 0.15 m of lateral misplacement at 1 m (C8) |
| N23 | Obstacle-stop distance | `emergency_mm` 150 (`P:80`; brick `MIN_CM 15`, `deadman.py:10`) | Brick stop; planner reflex | "the brick's own forward stop under 15 cm" | It is the lab's own program constant; the sensor minimum is about 4 cm (C5) | P | | Matches itself | none |
| N24 | Reflex distance `reflex_ahead_m` | 0.35 m (`P:81`) | Reflex plugin | 0.15 + 0.10 mount + 0.10 "to stop in" | The stop-in-run distance at speed is unmeasured; 0.10 is the EV3 sim's (F4) | 5 | D1 E.2 | Unknown | The reflex either fires late or blocks needlessly |
| N25 | Deadman and watchdog | `control.deadman_s` 0.6 (`P:13`), robotd 0.5 (`deadman.py:9`), nxt-web 0.6 (`web.py:38`) | Safety stops | D1 B3 expects 0.4 to 0.9 s | Our program constants; the observed stop time is unmeasured | 5 | D1 B3 (`hw_deadman.py`) | Unknown | Safety timing |
| N26 | Mass | 0.7 kg (`K:7`; `robot.xml:7`) | Sim inertia, stopping | `mass_basis`: "from memory; to be weighed" | Unknown | 5 | protocol 6.2 (scale) | Unknown | Stopping distance, motor load, tip |
| N27 | Wheel friction | 1.0 (`K:16`) | Sim traction and scrub | none | Unknown | 5 | protocol 6.2 (incline) | Unknown | Scrub, W, slip |
| N28 | Motor stall torque and `kv` | `torque_nm` 0.5, `kv` 0.2, armature 0.0001 (`K:17`) | Sim actuator | none | Stall about 50 N.cm = 0.5 N.m (`3*`); real slope 0.028 against 0.2 (C6) | 3* | section 2.4 (Philo) | Torque matches; `kv` differs by 7.1 times | How a loaded turn slows; N9 |
| N29 | Shooter joint stiffness and damping | 0.2 and 0.005 (`K:18`) | Shooter arm in the sim | none | none; irrelevant to navigation | 5 | | Unknown | Cosmetic |
| N30 | Other kinematics keys | `wheel_width_m` 0.02, `road_wheels` 2, `drop_m` 0.004 (`K:14-19`) | Model build, spawn height | none | Width: rim 20 mm (C4, `3`); `drop_m` is a spawn height, not physical | 3 | C4 | Matches (20 mm) | Cosmetic |
| N31 | Evaluator `fall_z_m` | 0.02 m (`P:102`) against `stand_z` 0.052 | Truth guard | "under the root link's stand height" | Model-derived | 2 | `robot.json` | Matches | Cosmetic |
| N32 | Dead-reckoning drift | no key | Odometry belief | none | Unknown; NXT has no gyro | 5 | protocol 6.2 (square test) | Unknown | N16 and N17 |

### 5.2 EV3 two-wheel base (`robots/ev3-base`)

| ID | Parameter | Today | Used by | `measured` today | Evidence | Cls | Source | Agreement | If corrected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| E1 | Wheel diameter | 56 mm (`robot.xml:7`, radius 0.028001; `robot.json` "a 56 mm cylinder, an estimate") | Sim wheel, `v100` | `README.md` section E: "an estimate from the PDF" | The EV3 Education tire 41897 is 56 by 28 mm (C3); which wheel the MOC uses is not confirmed | 3 | C3 | Matches if the 56 x 28 wheel is fitted | Speed 1:1, odometry |
| E2 | Wheel width | 28 mm (`robot.xml:58-62`) | Sim contact | same | 28 mm (C3) | 3 | C3 | Matches | Cosmetic |
| E3 | Wheel-centre spacing | 98.4 mm (`robot.xml:10` `track_m`; body y plus and minus 0.0492) | Turn geometry | `README.md` E: "the model has 98.4 mm" | Unknown; ruler | 5 | `README.md` E | Unknown | Turn rate (C4), odometry heading |
| E4 | Motor no-load speed | 17.8 rad/s = 170 rpm (`K:12`; `robot.xml:11`) | Sim wheel speed | `test_mj_ev3_base.py:122`: "an assumption" | 160 to 170 rpm at 9 V (16.76 to 17.80 rad/s) | 3* | section 2.4 (Brickimedia), C2 | Matches the top of the range | Speed range, C5 |
| E5 | Power-to-speed | Linear, `ctrl = power/100 x 17.8` (`mj_world.py:62`); real gate sets `duty_cycle_sp` (open loop, `ev3_gate.py:185`) | Command scaling | none | Real: speed depends on duty, battery volts, friction deadband; not measured | 5 | protocol 6.2 | Unknown | Speed and turn commands |
| E6 | Top speed `cruise_mps` | 0.497 (`P:21`) | Adapter, navigator | "the MuJoCo model's own numbers, taken from the model, not from the brick" | 0.469 to 0.498 m/s at 9 V; 0.38 to 0.41 at 7.4 V (C5) | 5 | protocol 6.2; bound C5 | Sim-only value (F2); real unknown, at most -6 % at 9 V | Reflex, time limits, stuck |
| E7 | Full-turn rate `yaw_max_rad_s` | 4.2 (`P:22`) | Adapter, `yaw_gain`, pivot | same | Geometric 5.07 (C4, 4.77 at 160 rpm); the sim's 4.2 includes contact scrub | 5 | protocol 6.2 | Sim-only (F2); differs by -17 % from geometric | Pivot behaviour: 24 degrees per 0.1 s tick at 4.2 |
| E8 | Slowest speed | 0.17 (`P:25`, `:40`) | Pace | "a third of cruise" | The minimum duty that moves it; unknown | 5 | protocol 6.2 | Unknown | Pace |
| E9 | Acceleration and stop | no profile value; sim brake slew 250 %/s: 0.4 s, 9.5 cm from full power (`ev3_sim_mujoco.py:36`) | Reflex budget (`reflex_ahead_m` 0.33) | "the real brake is unmeasured" (`LEGO-V1.md:97`) | Sim: 1.31 m/s squared (C7); real: unknown | 5 | protocol 6.2 | Unknown (F4 analogue) | Reflex distance |
| E10 | Footprint radius | 0.11 m (`P:13`) | Planner rings | "the model's size 0.172 by 0.126 by 0.115 m, as a circle round the wheel axle's neighbourhood" | Model: half the diagonal of 0.172 by 0.126 m is 0.107 m (arithmetic on the model's extents) | 2 | `robot.json` | Matches the model; the real robot is unmeasured | Planner rings |
| E11 | `lethal_m` / `inflate_m` | 0.15 / 0.31 (`P:15-16`) | Planner | the duck's margins on this radius | An error budget, not a size (as N16); gyro heading should make it smaller than the NXT's | 5 | protocol 6.2 | Unknown | Passable gaps |
| E12 | Ultrasonic range | 2.55 m (`P:73`) | Range plugin | none | EV3 register 255.0 cm (C1); LEGO figure 3 to 250 cm plus or minus 1 cm (`3*`) | 3 | C1 | Matches the register; differs by +5 cm from 2.50 | Cosmetic |
| E13 | Ultrasonic cone | 30 degrees (`P:73`), a nine-ray fan in the sim | `range1d`, reflex | "the simulator's assumption, unverified on a brick" | Unknown (EV3 is reported as similar to the NXT, search summary) | 5 | D1 E.5 | Unknown (F7) | Side visibility |
| E14 | Ultrasonic mount | x 0.08609 (0.0766 ahead of the axle), y 0.0004, z -0.0094 from the chassis, 0.052 m above the floor (`robot.xml:54`; `P:76`) | Sim origin, reflex | "the model's site; hand placement" | Unknown | 5 | `README.md` E, D1 E.6 | Unknown (F14) | Reflex distance, return placement |
| E15 | Sensor update | gate reads every 0.05 s (`ev3_gate.py:58`); connector 20 Hz, measured 50.4 ms | Frames | "the sensor's own interval is unknown (datasheet not checked)" | EV3 ultrasonic interval: not found | 5 | protocol 6.2 | Unknown | C8 |
| E16 | `latency_ms` | 0 (`P:74`) | Frame placement | as N22 | EV3 heading lag in the sim: median 0.201 rad (turning above 1 rad/s) | 4s | `EV3-NOPATH.md` | Real unknown (F8) | Misplacement up to 0.2 m at 1 m (C8) |
| E17 | Obstacle stop | `emergency_mm` 150 (`P:77`; `MIN_RANGE_CM` 15.0, `ev3_gate.py:55`) | Gate | the gate's own constant | Lab constant | P | | Matches itself | none |
| E18 | `reflex_ahead_m` | 0.33 (`P:78`) = 0.15 + 0.086 + 0.095 | Reflex | "9.5 cm in the sim hardware" | Real stop unmeasured | 5 | protocol 6.2 | Unknown (F4) | Reflex |
| E19 | Gyro rate and resolution | no key; gate reads `GYRO-G&A` (`ev3_gate.py:157`) | Heading | none | Range plus or minus 440 deg/s, 1 deg/s steps, angle in whole degrees (C1). The base's 5.07 rad/s turn is 290 deg/s, inside it | 3 | C1 | Matches | Heading quantum 0.0175 rad |
| E20 | Gyro drift and scale | no key; the simulated gyro has none | Heading belief | "the gyro without drift or noise" (`P` sim description) | LEGO: it drifts (S4); one experimenter: -0.5 deg/s wandering, 2.5 % scale error (C6) | 3 | S4, C6 | Unknown (F6) | Heading over a run; a 60 s run at 0.5 deg/s is 30 degrees |
| E21 | Mass | 0.85 kg (`K:7`) | Sim inertia | "from memory; to be replaced by a kitchen-scale weighing" | Unknown | 5 | `README.md` E | Unknown | Stop distance |
| E22 | Wheel friction; caster | 1.0; caster sphere radius 3.2 mm, `condim` 1 (`robot.xml:67`; `K:9-11`) | Sim traction, scrub | none | Unknown; `condim` 1 is frictionless contact in the sim | 5 | protocol 6.2 | Unknown | Real turn scrub (E7) |
| E23 | Motor stall torque, `kv` | 0.4 N.m, `kv` 0.05 (`K:12`) | Sim actuator | none | Stall 40 N.cm (`3*`); real slope 0.0225 against 0.05 (C6) | 3* | section 2.4 (Brickimedia) | Torque matches; `kv` differs by 2.2 times | Loaded turn |
| E24 | Battery | none in the profile; the sim's 7400 mV (`ev3_sim_mujoco.py:29`) | `robot.state` | "a fixed value" | Six AA cells: the pack's voltage sets the speed (C1); not measured | 5 | protocol 6.2 | Unknown (F5) | Every speed |
| E25 | Evaluator `reached_m` 0.30 | `P:101` | Truth guard | the NXT's number; "gyro should leave it nearer" | Same as N17 | 4s | profile text | Sim only (F12) | Reached verdicts |
| E26 | `fall_z_m` | 0.02 vs `stand_z` 0.0618 (`P:99`) | Truth guard | from the model | Model-derived | 2 | `robot.json` | Matches | Cosmetic |

### 5.3 EV3 Track3r and Spike3r (`robots/ev3-track3r`, `robots/ev3-spike3r`)

Neither robot runs in a navigator (`capabilities.guardrails` is empty); each profile states its
locomotion "not measured and not estimated". Rows:

| ID | Parameter | Today | Used by | `measured` today | Evidence | Cls | Source | Agreement | If corrected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | Track3r footprint radius and height | 0.172 m, 0.107 m (`ev3-track3r/profile.json`, footprint) | Drawing only | "the farthest vertex of any link... the rotor arm included" | The same, from LEGO's 31313 model (OMR, Philo) | 2 | model meshes | Matches the model | Cosmetic until it navigates |
| T2 | Spike3r footprint radius and height | 0.209 m, 0.268 m | Drawing | "the legs are rigid in the model... a walking robot sweeps more" | Model only | 2 | model meshes | Matches the model | Cosmetic |
| T3 | Track3r speed and turn rate | `ev3-1.json:5`: 0.3 m/s, 1.5 rad/s (the NXT's numbers) | MC adapter for the real Track3r | "assumed" | Unknown | 5 | protocol 6.2 | Unknown (F2) | Drive scaling |
| T4 | Spike3r locomotion | none ("crank-driven legs, no speed follows") | none | not measured and not estimated | Unknown | 5 | | Unknown | Not used |
| T5 | Infrared `range_m` | 0.7 m (both; `ev3_gate.py:214`: IR-PROX is 0 to 100 percent of "about 70 cm") | Gate state | "the EV3 gate's own reading... the factor assumed there too" | Not searched | 5 | | Unknown | The IR reading's metre scale |
| T6 | Infrared `emergency_mm` | 150 (the gate's stop) | Gate | the gate's constant | Lab constant | P | | Matches itself | none |

### 5.4 The duck (`robots/duck`, Pollen's Open Duck Mini)

| ID | Parameter | Today | Used by | `measured` today | Evidence | Cls | Source | Agreement | If corrected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | Footprint radius | 0.083 m (`P:54`; hard-coded 0.083 in `labrunner/challenges.py:485`, K32) | Planner, evaluator contact radius, challenge paths | none | The collision meshes' extent in Pollen's MJCF (`robots/duck/sim/measure_duck.py`, "used for the evaluation's contact distance") | 2 | Pollen MJCF | Matches the model; a real duck is unmeasured | Planner |
| D2 | Height, overhead clear | 0.272 m, 0.30 m (`P:55-56`) | Overhead checks | none | Same model | 2 | Pollen MJCF | Matches the model | Low |
| D3 | `lethal_m`, `narrow_lethal_m`, `alert_m`, `reach_m`, `inflate_m`, `standoff_m`, `goal_clearance_m` | 0.12, 0.10, 0.13, 0.1175, 0.28, 0.25, 0.35 (`P:57-63`) | Planner rings, evaluator | none beside the budget | `error_budget.terms`: plan loss 0.113, normal error 0.089, cross track 0.060, minimum passage 0.46 m (`P:252-290`), from 211 simulator runs | 4s | `profile.json` | Real unknown (F15) | Passable gaps on the real duck |
| D4 | `cruise_mps`, `slowest_mps` | 0.3, 0.2 (`P:66-67`) | Navigator, pace | none | "the duck does not walk below 0.2 m/s" (`P` pace text, from Pollen's policy); real unmeasured | 4s | pace text | Unknown | Pace, stuck window |
| D5 | `yaw_max_rad_s`, `kick_rad_s`, `stand_turn.min_rad_s` | 1.0, 1.2, 1.1 (`P:68`, `:70`, `:104`) | Navigator turn control | `stand_turn`: 70 simulator runs; a turn starts from a stand only above 1.0; once stepping, 40 to 55 deg/s (0.7 to 0.96 rad/s), "about 0.65 of the asked rate". "Not measured on the real duck" | 1.0 and 1.2: no measured text | 4s | `P:104` text | Real unknown (F11); the sim achieves about 0.65 of what is asked | Turn timing, pivot |
| D6 | Pivot drift `pivot.vx_mps` | 0.0 base, -0.06 sim (`P:83`, `:323`) | Navigator pivot | "a turn on the spot creeps... 0.27 m per full turn, p95 0.54 m" (sim) | The real duck pivots backward by upstream | 4s | profile text | Real unknown | Corridor U-turns |
| D7 | Odometry scale | 1.0 (`P:160`, `P:314`, `calibration/sim.json:2`); sim table by speed 0.849 / 0.911 / 0.930 | Map and belief | "not measured on the real duck: no scale applied" | Real: `lab-measure-walk --real --interactive` with a tape | 5 | `REAL-DUCK-MEASURE.md` | Unknown (F11) | Every map |
| D8 | ToF field of view | 45 degrees (`P:111`) | Depth projection, floor, drops | none | 45 x 45 detection volume, 63 diagonal (S1 Table 2); a zone is 5.6 degrees, 7.2 cm wide at 0.7 m | 1 | S1 | Matches | none |
| D9 | ToF resolution | 8 x 8 (`P:114-115`) | Frames | none | 8x8 (S1, S2) | 1 | S1 | Matches | none |
| D10 | ToF rate | measured 14.8 Hz (`P` text); `VIEW_MAX_AGE_NS` three periods at 15 Hz (`navcore/navigator.py:133`) | Frame bracketing | "at most 15 Hz (datasheet, not checked); measured 14.8" | 8x8 maximum 15 Hz (S2 Table 2) | 1 | S2 | Matches; 14.8 against 15 differs by -1.3 % | none |
| D11 | ToF `range_m` | 4.0 m (`P:118`; runner `scene.py:16`) | No-target handling, sim depth | none | 2 to 400 cm per zone (S1). Typical maximum, 8x8 at 15 Hz, grey 17 %: 1.3 m dark and 0.8 m at 5 klux (inner), 1.1 and 0.65 (corners) | 1 | S1 Table 18 | Matches the specification; differs by 3 to 6 times for a grey wall (F9) | How far the real duck sees walls |
| D12 | ToF accuracy | sim impairment bias 0.02, scale 0.02, off (`P:337-345`) | Sim only | "NVIDIA's priors, uncalibrated" | Plus or minus 15 mm to 200 mm; plus or minus 5 % (white) to 11 % (grey) beyond (S1) | 1 | S1 | The sim's 2 % is tighter than the datasheet's 5 to 11 % | Drop-detection margins `floor_margin_per_m` |
| D13 | ToF latency | `latency_ms` 0 (`P:112`) | Frame placement | "unknown... Pollen's mapd takes 60 ms" | One period (66.7 ms) plus transfer (C8); Pollen assumes 60 ms (`3`) | 5 | C8, Pollen `mapper.rs:184` | Differs by at least 60 ms if Pollen's value holds | 0.06 to 0.12 m at 1 m (C8) |
| D14 | ToF integration time and mode | not in the profile | The real frame period and noise | none | Default 5 ms in Autonomous mode, 4 of them in 8x8 (S2); what Pollen sets: not found in `tof/src` | 5 | S2 | Unknown | Noise, max range |
| D15 | ToF mount pitch and range kind | real 3.0 degrees axial (`P:132-133`); sim 2.5 radial (`P:331-332`) | Floor and drop projection | real "not measured: mapd's own settings"; sim `floor_fit.py` over 40 runs | Real: unmeasured; `lab-measure-range` decides radial against axial | 4s | `calibration/sim.json` | Sim and real differ by design | Drop and floor placement to 2 cm |
| D16 | ToF reflex | `emergency_mm` 150, `reflex_ahead_m` 0.30, margin 0.04 (`P:126-128`) | Reflex | none | The duck's stop distance: unmeasured | 5 | protocol 6.5 | Unknown | Reflex |
| D17 | Trunk IMU | LSM6DSV16X on the `imu_to_dxl` v2 board; no numbers in the profile (`P:36` names an IMU) | Heading, falls | none | Plus or minus 500 dps, 17.5 mdps/LSB (S3, matches Pollen's `imu.rs`); zero-rate plus or minus 1 dps before the chip's bias estimate; noise 2.8 mdps/root Hz | 1 | S3, Pollen | Matches the part | none |
| D18 | Head IMU | BMI088 (`zero3`) or LSM6DSV16X (`beta`); which is fitted is not in the repository | Head orientation | none | BMI088 numbers: not read | 5 | Pollen | Unknown | The head's pitch |
| D19 | Heading drift | no key | Belief, Observatory | none | Not in a datasheet (SFLP game rotation, no magnetometer); unmeasured | 5 | protocol 6.5 | Unknown | Belief heading |
| D20 | Footprint-related evaluator | `reached_m` 0.25, `fall_z_m` 0.06, `drop_margin_m` 0.15 (`P:214`) | Truth guard | none | Sim-derived | 4s | | Sim only | Verdicts |
| D21 | Camera | hfov 60, range 3.0 m, p_detect 0.8, noise 0.05, 2 degrees, period 0.5 s (`P:352-358`; `calibration/sim.json`) | Simulated camera | "not measured: guesses until a real camera and detector are" | The real camera's numbers: not read | 5 | | Unknown | Object detection |
| D22 | Servo and body limits | `current_ma` 900 of the XL330's 1000 mA setting and 1750 mA factory limit; `hot_c` 60 (shutdown 70); control loop 50 Hz (`P:12-20`) | Anomaly watch | "from Pollen's code (microduck, read 2026-11-23)" | Pollen's code | 3 | Pollen | Matches the maker's code | none |
| D23 | Battery | `battery_min_pct` 15 (about 6.8 V of a 6.6 to 8.2 V span); sim constant 7.4 V (`P:24-26`) | Goal stop | "Not measured: a proposal" | Pollen's span (code); sag under load unmeasured | 5 | Pollen | Unknown | Battery stop |
| D24 | Mass, friction, actuator in the MJCF | Trunk 0.199 kg, joint `frictionloss` 0.0048 to 0.032, `kp` 0.55 and `forcerange` 0.96 (class `chosen_actuator`), foot contact friction MuJoCo's default (no `friction` in `robot_walk_backlash.xml`) | Sim (Pollen's, not edited here) | none in this repository | Not read as measurements; the total mass is not summed here (one line of `mujoco`, `body_subtreemass`, would give it) | 5 | Pollen MJCF | Unknown | Walking realism |

### 5.5 Hard-coded constants outside the profiles

| ID | Where | Value | What reads it | Class and status |
| --- | --- | --- | --- | --- |
| X1 | `libs/legoconnect/src/legoconnect/connector.py:27` | `POLL_HZ` 20 | State and frame period, interpolation | 4: measured 19.8 Hz (NXT) and 50.4 ms (EV3). It is our poll rate, not the sensor's |
| X2 | `libs/simhost/src/simhost/nxt.py:31` | `MUJOCO_FULL_TURN_RPS` 1.85 | Sim connector turn scale | 4s (N10) |
| X3 | `libs/simhost/src/simhost/host.py:34` | sprocket 0.0382, track 0.1599 | Sim connector geometry | 4s artefact (C3, F3) |
| X4 | `apps/nxt-web/src/nxt_lab/world.py:20-36` | `speed_m_s` 0.3, body radius 0.10, height 0.12, `us_forward_m` 0.10, `us_height_m` 0.08, cone 30, max 255 cm, resolution 1 cm, 9 rays, tacho 9.0, `step_s` 0.02 | NXT sim | The rows N1 to N22 above; "Every number in WorldParams is an assumption until D1" |
| X5 | `apps/nxt-web/src/nxt_lab/deadman.py:9-10`, `web.py:38` | 0.5 s, 15 cm, 0.6 s | Brick program, nxt-web | Lab constants; observed timing in D1 B3 |
| X6 | `apps/ev3-gate/ev3_gate.py:54-58` | deadman 0.6 s, 15 cm, lease 20 s, tick 0.02 s, sensor every 0.05 s | EV3 gate | Lab constants |
| X7 | `apps/ev3-gate/ev3_sim_mujoco.py:29-36` | battery 7400 mV, `MAX_STEP_S` 0.25, `CHUNK_S` 0.02, brake slew 250 per s | EV3 sim | 4s or assumed (E9, F5) |
| X8 | `libs/navcore/src/navcore/navigator.py:46` | `TICK_S` 0.1 | The control period | With E7: 24 degrees per tick at 4.2 rad/s |
| X9 | `apps/mission-control/robots.nxt/nxt-1.json:5`, `robots.ev3/ev3-1.json:5`, `robots.ev3-mujoco/ev3-mj-1.json:5` | 0.3 and 1.5; 0.3 and 1.5; 0.497 and 4.2 | Adapters (override the profile) | F2 |
| X10 | `libs/runner/src/labrunner/scene.py:16`, `challenges.py:485` | `TOF_RANGE_M` 4.0; `PATH_R_M` 0.083 + 0.02 | Runner | F9; K32 (a copy of the duck's radius) |

### 5.6 Tuning keys that sit in the profiles but are not physical

These are chosen, derived from a physical value, or the navigator's own. They carry no evidence
class. They need recomputing when their physical parent changes:

- `yaw_gain`: NXT 2.87 = `yaw_max_rad_s` over `pivot_first_deg` in radians (1.5 / 0.5236); with
  1.85 it would be 3.53. EV3 3.0 was tuned in the simulator (the profile says the rule value 8.02
  oscillated).
- `pivot_first_deg` and `pivot_done_deg`: NXT 30 and 15 are the ultrasonic cone (F7) and half; EV3
  60 and 30 were tuned because the robot turns 24 degrees per tick; duck 45 and 15.
- `slowest_mps`, `pace.caution_mps`: one third of cruise. `slow_clearance_m`: `lethal_m` + 0.13.
- `lookahead_m`, `lookahead_near_m`, `goal_tol_m`, `stuck`, `rest`, `pace.look_m`,
  `pace.unknown_reach_m`, `pivot.obstacle_margin_m`, `tight_spot_m`, `tight_gap_s`,
  `localisation.grid_res_m`, `free_box_m`, `rates`: the duck's values copied to the LEGO robots.
- `pivot.drop_clear_m`, `edge_clear_m`, `tight_m`: the footprint radius.

## 6. Measurement protocols for every value that stays class 5

Grouped by session. Every session records the battery voltage (the Setup tab of nxt-web or the
gate's `battery_mv`) at the start and end of each run, because speed and turn rate scale with it
(C1); a run without it is not comparable. "Tolerance" is the spread across the three repeats beyond
which the value is not accepted and the run is repeated.

### 6.1 Extensions to the NXT D1 checklist

[NXT-D1-CHECKLIST](NXT-D1-CHECKLIST.md) sections D and E already measure the speeds (D.1, D.2),
the sprocket (D.3), the track width (D.4), the 15 cm stop (E.2), the cone (E.5), the mount (E.6)
and the sensor's minimum and maximum (E.7). Add these steps, in this order, so the day's runs are
made once:

| New step | Place | What | Measures |
| --- | --- | --- | --- |
| D.0 | before D.1 | Record the battery voltage before and after every run | all speed values |
| D.1b | after D.1 | Repeat the straight run at power 25, 50, 75 and 100; also the least power at which the tracks start from rest (raise by 5 until both move) | N6, N11 |
| D.2b | after D.2 | The turn at plus and minus 25, 50, 75, 100 | N9, N13 |
| D.7 | new | Acceleration: record the run (Record button, tacho at 20 Hz) from rest to power 100 on the floor and read the speed trace; time to 90 % of the steady speed | N12 |
| D.8 | new | Coast: from steady speed at 100 and at 50, stop sending (the deadman stops at 0.5 s); mark the floor where the stop is commanded and where the robot ends | N12, N24 |
| D.9 | new | Mass on a kitchen scale with batteries and sensors; wheel and tread outer diameter with callipers; track spacing centre to centre; the footprint: the farthest point of the body from the turning centre (the point the robot rotates about in D.2, marked with a pen on a sheet taped to the floor) | N3, N14, N26 |
| D.10 | new | Friction: the robot on a board, raise the board until it slides; coefficient is tan of the angle at which it starts to slide (three angles) | N27 |
| E.9 | new | Sensor update period and latency: a flat board on a ruled slide in front of the sensor, filmed at 120 or 240 frames per second by a phone beside the page showing `dist`; move the board from 1.5 m to 0.5 m by hand and read the frame at which the board moves and the frame at which the reading changes; 10 repeats; latency is the median difference. The update period is the median step interval of `dist` in `GET /api/status` polled at 100 Hz with a static scene and a small movement | N21, N22 |
| E.10 | new | The dead-reckoning square (the UMBmark idea, cited from memory, not fetched): drive a 1 m square under the robot's own odometry, three times clockwise and three counter-clockwise, measure the end offset from the start with a tape; the mean offset is the budget's position term | N16, N17, N32 |

Computation: speed at power `p` = tape length / time over the steady part (skip 0.3 s); turn rate =
N x 2 pi / time for N at least 3 spins; `D` and `W` by D.3 and D.4; friction coefficient = tan of the
slip angle; latency = median of ten differences; acceleration = steady speed / time to 90 %.
Tolerance: three repeats within 5 % of their mean for speeds and turn rates (the checklist's mean of
three), within 1 degree for the slip angle, within 10 ms for the latency (one film frame at 120 fps
is 8 ms).

### 6.2 One session with the EV3 base (no make target for the real EV3; the gate runs on the brick)

Run the gate on the brick (`apps/ev3-gate/ev3_gate.py`, `--host` the link's address) and drive it
through the gate's socket, as `docs/wip/lego-v1/record_ev3_run.py` does in the simulator, polling
`robot.state` at 20 Hz into a file; the same steps as 6.1 apply, with these differences:

1. The wheel diameter with callipers across the tire; the wheel-centre spacing with a ruler (E1, E3;
   `README.md` section E lists both).
2. Speed at power 25, 50, 75, 100 over 2 m, and the turn at plus and minus 50 and 100 for N spins (E5,
   E6, E7). Compute the effective `W` from the tachos as in ADR-0013 (the same formula as D.4) and
   compare with the ruler's spacing.
3. Stop: from steady 100 and 50, send `robot.stop` and mark the floor (E9); this also measures the
   gate's brake. The 15 cm line stays the gate's own.
4. Gyro: (a) 10 minutes still on the floor, `GYRO-G&A` angle at the start and end: drift in deg/min;
   (b) ten spins by the wheels at 50 and ten by hand, angle against the marked turns: scale error in
   percent, clockwise and counter-clockwise separately (C6's asymmetry). Record the power-up each
   time: C6 found the bias differed between power-ups.
5. Ultrasonic cone, mount, minimum and maximum, latency and update period by D1 E.5 to E.9 above
   (E12 to E16).
6. Mass, footprint (as D.9), friction (as D.10), battery voltage at each run (E21, E22, E24).
7. The IR sensor of the Track3r: reading against a ruler at 10, 20, 40 and 70 cm on a white board
   (T5). Not needed for navigation.

Tolerance: as 6.1; drift is accepted when two 10-minute runs agree within 30 %.

### 6.3 One session with the Track3r (T3)

Only when it is to navigate: the 6.2 speed and turn steps, with the sprocket and `W` by ADR-0013.
The Spike3r (T4) has no protocol: it is not driven.

### 6.4 One session with the duck (REAL-DUCK-MEASURE and additions)

[REAL-DUCK-MEASURE](REAL-DUCK-MEASURE.md) already gives `lab-measure-range` (radial or axial, the
pitch: D15), `lab-measure-walk --real --interactive` (the speed gain and the odometry scale with a
tape: D4, D7), `lab-measure-cpu` and `lab-score-sheet`. Add:

| New step | What | Measures |
| --- | --- | --- |
| a | ToF latency: the duck standing, a board on a slide at 0.5 m; the `tof.stream` frame stamps and a phone film of the board moving beside a terminal printing the nearest zone; frame at which the board moves against the frame whose zone changes; ten repeats. The lab-link path adds its own delay, so also run it on the duck itself against the on-duck clock | D13 |
| b | ToF range on a typical wall: a grey (17 %) card and a white card at 0.5, 1.0, 1.5 and 2.0 m, the fraction of valid zones (status 5 or 9) at each; once under the lab's lighting, once under a window | D11, D12 |
| c | Heading drift: the duck standing, the trunk quaternion's yaw logged 10 minutes; then ten full pivots by command against a mark | D19, D5 |
| d | Turn rate: pivot in place at 0.5, 0.8, 1.0 and 1.2 rad/s asked, five full turns each by the mark; achieved rate against asked (the simulator's 0.65 is the value to compare) | D5, D6 |
| e | Stop distance: walk at 0.2 and 0.3 m/s, send a stop, tape the extra distance; five repeats | D16 |
| f | Mass on a scale; the footprint as the largest extent from the turning centre with the legs in the stand pose; the head IMU part (the board's label) | D1, D18, D24 |
| g | Battery voltage at rest, walking and at the first brown-out | D23 |

Compute: the achieved rate as the mean of five full turns; latency as the median; drift as the
slope of a linear fit of yaw against time. Tolerance: 10 % for speeds and turn rates, 10 ms for the
latency, drift within 30 % across two runs.

### 6.5 Which session measures what

| Value | NXT visit | EV3 visit | Duck visit |
| --- | --- | --- | --- |
| Wheel or sprocket size, track spacing, mass, friction, footprint | N1 to N4, N14, N26, N27 | E1 to E3, E10, E21, E22 | D1, D24 |
| Speed, turn rate, power curve, acceleration, stop | N6, N8, N9, N11 to N13, N24 | E5 to E9, E18 | D4, D5, D16 |
| Ultrasonic cone, mount, latency, update | N19 to N22 | E13 to E16 | |
| ToF latency, range, integration | | | D11 to D14 |
| Gyro and dead-reckoning drift | N32 | E20 | D7, D19 |
| Battery | all runs | all runs | D23 |

## 7. The order of corrections

**Superseded (2026-12-18, RFC-0044 step 2).** Where a value came from is now written beside it, in
each profile's `provenance` ([RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md) section 4.1),
and the order in which the values are measured is the RFC's steps and
[RFC-0044-PLAN.md](RFC-0044-PLAN.md), not this list. The list is kept as the research it was: the
reasons each value matters, as of 2026-12-11.

The test: does the value reach a margin the planner keeps, a goal the evaluator accepts, or a
timing the navigator relies on? What does an error of the size found here do?

**First: the values that move the planner's margins and the pose.**

1. **Effective sprocket and track width (N2, N4, E1, E3)**: they set the heading and distance of
   every dead-reckoned pose; a 14 % error in `W` makes a 90 degree turn read 78 or 103 degrees
   (C10). Everything the planner believes about where walls are depends on it. D1 steps 3 and 4
   and 6.2 step 2 fix it in minutes.
2. **The full-turn rates (N9 against N10, E7)**: a 23 % gap on the NXT between what is assumed
   (1.5) and what the model does (1.85) makes the pivot gain and the commanded turns wrong by that
   amount in whichever world is wrong; the EV3's 4.2 against a geometric 5.07 moves its pivot from 24
   degrees per tick toward 30, past the band that was tuned (`P:27-28`).
3. **Latency (N22, E16, D13)**: 0 today; 30 ms or more is certain for the NXT and the duck
   (C5, S2); at 4.2 rad/s a 50 ms delay is a 12 degree error, 0.21 m of lateral misplacement at 1 m;
   returns are placed wrongly in the map during every turn. It enters the planner's margin as
   unmodelled error.
4. **The dead-reckoning error budget (N16, N32, E11)**: `lethal_m` and `inflate_m` for the LEGO robots
   are the duck's margins, not a measure of their own error, and `reached_m` 0.30 was chosen from
   simulator runs, partly on an engine since deleted. The square test (E.10) is the measurement;
   the duck's `error_budget` terms are the pattern.
5. **The ultrasonic cone and mount (N19, N20, E13, E14)**: the cone feeds the reflex, the
   map-explains test (N7 in the acceptance gaps) and `pivot_first_deg`; the 30 degree value is a
   memory of a datasheet, with reports from 22 to 90 degrees.
6. **The ToF range and pitch (D11, D15)**: the simulator sees 4 m on any surface, the real sensor
   0.65 to 1.3 m on a grey wall: free-space and frontier logic depends on how far the real sensor
   sees; the radial or axial question moves floor placement by up to 12 % of the range at the corners.

**Second: values that change timings and distances.**

- (7) Top speeds (N8, E6, D4) and the power curve (N6, E5): they set the time limits, the stuck
   window's meaning and the reflex distance. The NXT's range is 0.30 to 0.38 m/s, the EV3's 0.38 to
   0.50 m/s depending on the battery (C2, C5).
- (8) The stop distances and accelerations (N12, N24, E9, E18, D16): `reflex_ahead_m` is built from
   a 9.5 cm stop measured on the EV3 simulator (F4) and used for the NXT.
- (9) The footprint radius and turning centre (N14, E10): the base of every ring; the NXT's is a
   nominal figure.
- (10) Battery (E24, D23): a covariate of every value above; measure it with each run.

**Third: simulator fidelity and cosmetic.**

- (11) Mass, friction, motor `kv` and torque curve (N26 to N28, E21 to E23, D24): they change how the
    simulator scrubs and slows, so they shift the simulator's turn rate toward the real one; do
    them with the stop and turn runs, no extra session.
- (12) Gyro drift (E20, D19): important for long runs (a half degree per second is 30 degrees in a
  minute, a metre of error at 2 m), not for the single legs the navigator now drives.
- (13) Cosmetic: heights (N15, D2), the shooter's joint (N29), `drop_m`, `fall_z_m`, the footprints
  of the Track3r and Spike3r (T1, T2, T4), the IR scale (T5), the camera (D21), the evaluator's
  `bounds_margin_m` and the record rate `state_hz`.

## 8. Counts by evidence class

The `Cls` column of section 5, one count per row (5.1 to 5.4; 5.5 is a list of constants and is not
counted). Rows with two parts carry the class of the part that matters for navigation.

| Class | Total | NXT | EV3 base | Track3r and Spike3r | Duck |
| --- | --- | --- | --- | --- | --- |
| 1 datasheet | 6 | 0 | 0 | 0 | 6 |
| 2 calculation | 7 | 1 | 2 | 2 | 2 |
| 3 community | 10 | 4 | 5 | 0 | 1 |
| 3* named, not read | 5 | 3 | 2 | 0 | 0 |
| 4 our real measurement | 0 | 0 | 0 | 0 | 0 |
| 4s our simulator measurement | 10 | 2 | 2 | 0 | 6 |
| 5 unknown, protocol given | 47 | 21 | 14 | 3 | 9 |
| P lab program constant (not physical) | 3 | 1 | 1 | 1 | 0 |
| Total rows | 88 | 32 | 26 | 6 | 24 |

Read the table this way: 47 of 85 physical rows (55 %) have no evidence at all, and the 10 rows at
`4s` are simulator values that are unknown for the real robot too. So 57 of 85 (67 %) have no
evidence about the real robot. Every datasheet row (class 1) is the duck's sensors; none of the
LEGO robots' sensors is at class 1 because no official LEGO page could be read (section 9).
Every one of the 5 rows at `3*` rests on a figure I did not read at its source.

## 9. What could not be established

- Any number measured on a real NXT, EV3 or duck: none exists in the repository, and I measured
  nothing.
- The NXT and EV3 motors' figures from the sources that carry them (Philo's pages, Brickimedia):
  fetches returned 403 or an access-denied page. The 170 rpm, the stall torques and the EV3's
  160 to 170 rpm are class `3*`.
- LEGO's own figures for the NXT ultrasonic (beam angle, update interval, range) and for the EV3
  ultrasonic (any official page): not found as readable text. No source I read gives the EV3
  ultrasonic's measurement interval.
- Whether the real EV3 base's wheels are the 56 mm Education tire; the real wheel-centre spacing; the
  Shooterbot's tread geometry (the sprocket diameter); the gear between motor and wheel.
- The duck's ToF integration time as Pollen sets it (searched in `tof/src`, no value); which board
  (`zero3` or `beta`) the lab's duck carries; the BMI088's figures; the XL330 datasheet; the real
  camera.
- The duck's total mass and foot friction in Pollen's MJCF: reading them needs a `mujoco` call,
  which would settle the model's value (not the real one); I did not run it.
- The EV3 infrared sensor's range and scale.
- The geometric radius around the turning centre of the NXT: the model's extents were not
  computed. A script over the meshes (as `measure_duck.py` does for the duck) would settle the model's
  value.
- Whether anything in section 4's list has been fixed since the snapshot (origin/main at
  `7601d6f7`).
