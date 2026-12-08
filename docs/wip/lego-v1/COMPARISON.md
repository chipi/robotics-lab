# The NXT Shooterbot on our 2D simulator and on MuJoCo, compared

**Date:** 2026-12-08. **For:** [RFC-0037](../../rfc/RFC-0037-lego-in-mujoco.md) section 2 item 4 and
step 5, [LEGO-V1](../LEGO-V1.md) step 4. **Nothing here says which engine is nearer the brick.**
Only the brick can (NXT-MVP1.md D1; RFC-0037 step 6). Every number of both engines is an assumption
until measured on it.

How to repeat it: `make nxt-sync ldraw-fetch robots-lego`, then
`apps/nxt-web/.venv/bin/python docs/wip/lego-v1/compare_engines.py --table out.md --raw out.json`
(about 12 minutes). The script is [compare_engines.py](compare_engines.py); this run's raw numbers,
every repeat, are [compare_engines.json](compare_engines.json).

## What was run

- Per drive, per engine, per repeat: `nxt-web --sim --engine kinematic|mujoco` is started afresh at
  the start pose (0, 0, 0) on free loopback ports with a scratch config, data folder and scene under
  `/tmp`. The drive goes in through the gate socket's own protocol (`gate.acquire`, then
  `robot.move` every 0.1 s under the brick program's 0.5 s deadman). The 15 cm stop is nxt-web's
  own (`deadman.py:63`).
- The scene is one wall, its face at x = 1.5 m, facing the start. The ultrasonic is 0.10 m ahead of
  the pose on both engines (`WorldParams.us_forward_m`; the MuJoCo model has no sensor site of its
  own).
- Truth and odometry are what nxt-web's recorder wrote into its run at 20 ticks a second
  (`recorder.py:110`, `:208-214`): the simulator's pose, and the belief dead-reckoned from the
  tachos on the geometry the recorder takes for that engine (2D: `WorldParams.track_geometry`,
  `world.py:63`; MuJoCo: `MjWorld.track_geometry`, `mj_world.py:133`).
- "Commanded" for a turn means 1.5 rad/s at power 100, linear in power (`WorldParams.turn_rad_s`):
  the drive's time is that of 90 degrees at it. It is the 2D world's number, used as the common
  yardstick, not a claim about the brick.
- Each drive is repeated 3 times. Both engines run on the wall clock, so what differs between
  repeats is command and tick timing, not the inputs. Cells are the median, with the range of the
  three in brackets when they differ.

## The table

Run 2026-12-08 on 63dce89 plus this script (mujoco 3.10.0, Python 3.12, this workstation).

### Straight at the wall, to the gate's 15 cm stop

| drive | engine | stop fired | ultrasonic at rest (cm) | rest, sensor to wall face by truth (cm) | time from first command to zero (s) | side drift (cm) | end heading (deg) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| power 50 | kinematic | 1 | 14 | 14.4 (14.2 to 14.4) | 8.46 (8.45 to 8.46) | 0.0 | 0.0 |
| power 50 | mujoco | 1 | 14 | 14.4 (14.4 to 14.4) | 8.42 (8.41 to 8.51) | 0.0 | 0.0 |
| power 100 | kinematic | 1 | 14 | 14.1 (14.0 to 14.4) | 4.23 (4.22 to 4.23) | 0.0 | 0.0 |
| power 100 | mujoco | 1 | 14 | 14.3 (13.8 to 14.3) | 4.26 (4.24 to 4.26) | 0.0 | 0.0 |

### Turns on the spot: tracks at minus and plus the power for the time at which 1.5 rad/s at 100 makes 90 degrees

| drive | engine | commanded (deg) | achieved by truth (deg) | achieved / commanded | achieved rate (rad/s) | position drift (cm) |
| --- | --- | --- | --- | --- | --- | --- |
| left on the spot at 50, 2.09 s | kinematic | 90 | 80.7 (80.6 to 81.0) | 0.90 (0.90 to 0.90) | 0.67 (0.67 to 0.67) | 0.0 |
| left on the spot at 50, 2.09 s | mujoco | 90 | 223.5 (223.5 to 224.4) | 2.48 (2.48 to 2.49) | 1.86 (1.86 to 1.87) | 2.0 (2.0 to 2.2) |
| right on the spot at 50, 2.09 s | kinematic | -90 | -80.8 (-80.8 to -80.8) | 0.90 (0.90 to 0.90) | 0.67 (0.67 to 0.67) | 0.0 |
| right on the spot at 50, 2.09 s | mujoco | -90 | -223.5 (-224.3 to -223.5) | 2.48 (2.48 to 2.49) | 1.86 (1.86 to 1.87) | 2.0 (2.0 to 2.2) |
| left on the spot at 100, 1.05 s | kinematic | 90 | 80.9 (80.6 to 81.0) | 0.90 (0.90 to 0.90) | 1.35 (1.34 to 1.35) | 0.0 |
| left on the spot at 100, 1.05 s | mujoco | 90 | 229.1 (226.7 to 229.1) | 2.55 (2.52 to 2.55) | 3.82 (3.78 to 3.82) | 2.3 (2.3 to 2.5) |
| right on the spot at 100, 1.05 s | kinematic | -90 | -80.8 (-81.0 to -80.5) | 0.90 (0.89 to 0.90) | 1.35 (1.34 to 1.35) | 0.0 |
| right on the spot at 100, 1.05 s | mujoco | -90 | -228.6 (-228.8 to -224.7) | 2.54 (2.50 to 2.54) | 3.81 (3.74 to 3.81) | 2.1 (1.9 to 2.2) |

### Square: four legs of 3.0 s at 50 and four left turns of 2.09 s at minus and plus 50, 0.4 s pauses

| drive | engine | path by truth (m) | path commanded at the nominal speed (m) | end position error (cm) | end heading against start (deg) | turned in all by truth (deg) |
| --- | --- | --- | --- | --- | --- | --- |
| square | kinematic | 1.80 (1.80 to 1.80) | 1.80 | 21.4 (21.4 to 21.4) | -36.0 (-36.0 to -36.0) | 324 (324 to 324) |
| square | mujoco | 1.98 (1.98 to 1.98) | 1.80 | 51.8 (51.3 to 51.8) | 173.3 (173.3 to 174.0) | 893 (893 to 894) |

### Straight on open floor (speed)

| drive | engine | commanded speed (m/s) | mean speed over the drive (m/s) | speed over the last 1.5 s (m/s) | travelled (m) | side drift (cm) | end heading (deg) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| power 100 for 3 s | kinematic | 0.300 | 0.297 (0.296 to 0.298) | 0.298 (0.297 to 0.298) | 0.900 | 0.0 | 0.0 |
| power 100 for 3 s | mujoco | 0.300 | 0.297 (0.297 to 0.298) | 0.299 (0.298 to 0.299) | 0.895 | 0.0 | 0.0 |
| power 50 for 4 s | kinematic | 0.150 | 0.149 (0.148 to 0.149) | 0.149 (0.149 to 0.149) | 0.600 (0.600 to 0.600) | 0.0 | 0.0 |
| power 50 for 4 s | mujoco | 0.150 | 0.149 (0.149 to 0.149) | 0.149 (0.149 to 0.149) | 0.597 (0.597 to 0.597) | 0.0 | 0.0 |

### Odometry against truth: the recorder's dead-reckoned belief (from the tachos, on each engine's own track geometry) against the simulator's pose, at every 20 Hz tick of the recording (the settle after the drive included)

| drive | engine | odometry position error, last tick (cm) | odometry position error, 95th pct (cm) | odometry heading error, last tick (deg) | odometry heading error, 95th pct (deg) |
| --- | --- | --- | --- | --- | --- |
| wall, power 50 | kinematic | 0.0 (0.0 to 0.0) | 0.0 (0.0 to 0.0) | 0.0 | 0.0 |
| wall, power 50 | mujoco | 0.5 (0.5 to 0.5) | 0.5 (0.5 to 0.5) | 0.0 | 0.0 |
| wall, power 100 | kinematic | 0.0 (0.0 to 0.0) | 0.0 (0.0 to 0.0) | 0.0 | 0.0 |
| wall, power 100 | mujoco | 0.7 (0.7 to 0.7) | 0.8 (0.7 to 0.8) | 0.0 | 0.0 |
| left on the spot at 50, 2.09 s | kinematic | 0.0 | 0.0 | 8.9 (8.9 to 9.0) | 8.9 (8.9 to 9.0) |
| left on the spot at 50, 2.09 s | mujoco | 2.0 (2.0 to 2.2) | 2.4 (2.4 to 2.5) | 0.9 (0.9 to 1.9) | 1.0 (1.0 to 1.9) |
| right on the spot at 50, 2.09 s | kinematic | 0.0 | 0.0 | 9.0 (8.9 to 9.0) | 9.0 (8.9 to 9.0) |
| right on the spot at 50, 2.09 s | mujoco | 2.0 (2.0 to 2.2) | 2.4 (2.4 to 2.5) | 0.9 (0.9 to 1.7) | 1.0 (1.0 to 1.7) |
| left on the spot at 100, 1.05 s | kinematic | 0.0 | 0.0 | 9.0 (8.9 to 9.0) | 9.0 (8.9 to 9.0) |
| left on the spot at 100, 1.05 s | mujoco | 2.2 (2.2 to 2.5) | 2.5 (2.5 to 2.6) | 5.4 (2.7 to 5.4) | 5.4 (2.7 to 5.4) |
| right on the spot at 100, 1.05 s | kinematic | 0.0 | 0.0 | 9.0 (9.0 to 9.1) | 9.0 (9.0 to 9.1) |
| right on the spot at 100, 1.05 s | mujoco | 2.1 (1.9 to 2.2) | 2.5 (2.4 to 2.6) | 4.6 (0.9 to 5.2) | 4.6 (2.1 to 5.2) |
| square | kinematic | 21.4 (21.4 to 21.4) | 21.4 (21.4 to 21.4) | 36.0 (36.0 to 36.0) | 36.0 (36.0 to 36.0) |
| square | mujoco | 4.1 (4.0 to 4.1) | 4.1 (4.0 to 4.1) | 2.6 (2.2 to 3.3) | 2.6 (2.2 to 3.5) |
| straight, power 100 for 3 s | kinematic | 0.0 (0.0 to 0.0) | 0.0 (0.0 to 0.0) | 0.0 | 0.0 |
| straight, power 100 for 3 s | mujoco | 0.6 (0.6 to 0.7) | 0.7 (0.6 to 0.7) | 0.0 | 0.0 |
| straight, power 50 for 4 s | kinematic | 0.0 (0.0 to 0.0) | 0.0 (0.0 to 0.0) | 0.0 | 0.0 |
| straight, power 50 for 4 s | mujoco | 0.3 | 0.3 (0.3 to 0.3) | 0.0 | 0.0 |

## What the table shows (measured)

- **The wall stop is the same on both.** The gate's rule fired on every run; the ultrasonic read
  14 cm at rest and the sensor rested 13.8 to 14.4 cm from the wall face by truth, at both powers.
  The two engines' ranges overlap. Not resolved: whether the 0.3 cm differences between engines are
  anything but timing (the repeats alone span 0.2 to 0.6 cm).
- **The turn is not.** The same powers for the same time turned the 2D world 80.6 to 81.0 degrees
  (0.90 of the commanded 90) and MuJoCo 223.5 to 229.1 degrees (2.48 to 2.55 times), at both powers
  and both ways. Rates: 0.67 and 1.35 rad/s against 1.86 and 3.82 rad/s at power 50 and 100,
  a factor of 2.8 on every pair.
- **The square follows from the turn.** With the same commands the 2D world turned 324 degrees in
  all and ended 21 cm and 36 degrees from the start; MuJoCo turned 893 degrees and ended 52 cm
  and 173 degrees from it. Neither drew a square; the commanded one needs a turn of the angle the
  engine makes, which these timings (set from the 2D world's nominal rate) do not give MuJoCo.
- **Straight speed is the same to 1 percent.** 0.298 against 0.299 m/s over the last 1.5 s at power
  100 and 0.149 against 0.149 at 50. Over a whole 3 s drive the 2D world travelled 0.900 m and
  MuJoCo 0.895 m (0.600 and 0.597 over 4 s at power 50). Neither drifted sideways at the table's
  precision (0.0 cm).
- **Odometry reads differently.** On the 2D world it is exact on straights and wrong in heading
  after every turn: 9.0 degrees for the 81 degree turn, 36 degrees and 21 cm over the square. On
  MuJoCo its position error is 0.3 to 0.8 cm on straights, 2.0 to 2.5 cm after a turn on the spot,
  and its heading error 0.9 to 5.4 degrees on turns (the higher at power 100) and 2.6 degrees and
  4.1 cm over the square.
- **Earlier measurements, not this script's** (LEGO-V1 step 1 Built notes, RFC-0037 Discussion):
  MuJoCo 94 degrees against 40 for the 2D world on a 1.57 s turn at 1 rad/s asked through Mission
  Control; an effective track width of 0.160 m on MuJoCo against the 2D world's 0.4 m; odometry's
  95th percentile 0.024 m after the fix on the apartment drive. This script drives the gate at
  powers, not at rates through a robot file, so its ratio (2.5) is not that run's (94 over 40, 2.35):
  Mission Control converts a rate asked into powers with the robot file's `full_turn_rps` (1.5 for
  `nxt-1`, 1.85 for `nxt-mj-1`), which changes the power each engine is given.

## Why, as far as the code shows (explained; no run isolates these)

- **The turn rate.** The 2D world turns at `(right - left) / 200 * turn_rad_s * turn_slip`
  (`world.py:180`) with `turn_rad_s` 1.5 and `turn_slip` 0.9 (`world.py:22-23`), so 1.35 rad/s at
  plus and minus 100, which the table shows (1.35). `turn_rad_s` of 1.5 at 0.3 m/s is a track
  width of 0.4 m (`world.py:67`: `2 * speed / turn_rad_s`), a footprint circle of the radius 0.10
  the run format draws. MuJoCo does not read `turn_rad_s` or `turn_slip` (`mj_world.py:6-8`):
  each track is a row of driven wheels (`mj_world.py:65`, `:164`), whose rows are 0.14 m apart
  (RFC-0037 step 2), and the contact turns it. Ideal for 0.14 m: 2 * 0.3 / 0.14 = 4.3 rad/s;
  for the measured effective width 0.160 m: 3.75 rad/s, against 3.8 measured here. So the factor
  2.8 is arithmetic on two different widths (0.4 and about 0.16, times the 2D world's 0.9). Which
  width the brick has is not known here.
- **The square.** Only the turn: the legs match (path 1.80 m in the 2D world), and the heading
  after each turn differs by the factor above. The MuJoCo path is 1.98 m against 1.80, 0.18 m
  longer than the legs; why is not diagnosed (the turns' 2 cm of drift each, and the pauses
  between, would be the places to look).
- **The belief.** The 2D world's tachos count the commanded motion and know nothing of the slip
  (`robot.py:511-515`, `world.py:5-6` says so), and the belief's width is the 0.4 m of
  `track_geometry` (`world.py:67`), so after a turn it reads 90 where the truth made 81:
  the 0.9 slip is exactly the heading error (9 degrees in 90). On MuJoCo the tachos are the wheels'
  own angles (`mj_world.py:129-131`), counted through an assumed 1.152 motor-to-track ratio
  (`mj_world.py:68`), and the belief uses the width measured by a turn on the spot
  (`mj_world.py:133-158`), so it follows the chassis closely. The 2 to 5 degrees left at power 100
  are what the chassis slides on after the wheels stop (RFC-0037 Discussion, 2026-12-08).
- **The straight speeds.** Both use 0.3 m/s at power 100: the 2D world through `speed_m_s`
  (`world.py:179`), MuJoCo by setting the wheel speed from it (`mj_world.py:65`, `:164`). MuJoCo's
  0.5 percent shorter whole-drive distance fits a start-up ramp of the velocity actuators
  (`robot.xml:116`: kv 0.2, force limit 0.5 N m, both assumed) against the 2D world's instant
  speed; the ramp itself was not measured here.
- **The stop.** Both stop on the gate's rule, a reading under 15 cm with forward motion
  (`deadman.py:63`), tested at the world's step (`robot.py:500-507`): 0.02 s for the 2D world, and
  MuJoCo advances 0.02 s in ten 2 ms steps (`robot.xml:5`). The rest distance is that rule plus
  whatever braking follows; the braking was not measured separately.

## What the 2D simulator gets right, and what it misses

Right, against MuJoCo's model, on these drives:

- Straight speed and the whole-drive distance, to 1 percent.
- The 15 cm stop: fired, at the same distance within the repeats' spread, at both speeds.
- Odometry on straight drives and on the stop: exact (0.0 cm).
- Its own consistency: the repeats are within 0.5 degrees on every turn, and the turn is symmetric,
  left against right.

Misses, against MuJoCo's model on these drives:

- The turn rate by a factor of 2.8: the 2D world's 1.35 rad/s at plus and minus 100 against
  3.8. A drive that turns by time lands nowhere near the same pose on the two engines. Which is
  nearer the brick is not measured.
- Contact in turns: MuJoCo's chassis moves 2 cm off its spot while turning (skid steering); the 2D
  world's turn is exactly about the pose, drift 0.0 cm.
- The belief's source: on the 2D world the tachos cannot disagree with the commands, so odometry
  is wrong exactly by the slip parameter and by nothing else; MuJoCo's wheels slip on the floor and
  its odometry has its own, differently shaped, errors (position after a turn, heading after a fast
  one).
- Acceleration: none (instant speed), against a ramp on MuJoCo; here 0.5 percent of a 3 s drive.

MuJoCo's model is the one that misses things the 2D world is not asked to: it is level 1, with
assumed mass, friction, actuator gains and ratios (RFC-0037 2.0), so "the 2D world misses" above
means "differs from that model", not "differs from the robot".

## Not covered

- **Which engine is nearer the brick:** not measured. No run of the brick backs either (RFC-0037
  step 6). The factor 2.8 may be wrong on both.
- **Anything on the real NXT:** tracks, mass, friction, the ultrasonic's cone, noise (neither
  engine has noise), battery sag, the brake.
- **Other robots and scenes:** the EV3 base is not in this table (LEGO-V1 step 4 names both mobile
  robots; this is the NXT's half). One scene only: a flat floor and one wall facing the robot, at
  right angles. No angled wall, no corner, no clutter, no apartment.
- **Other drive shapes:** turns with arcs (one track stopped), reversing into a wall, braking from
  other speeds than 50 and 100, a wall at an angle (the 9-ray cone reads it differently on the two
  engines' contact), driving over thresholds or ramps.
- **The ultrasonic's reading beyond the stop:** only the reading at rest, at 1 cm resolution, was
  tabled; the range at other distances and angles was not compared here (RFC-0037 step 2 has the
  MuJoCo side's checks).
- **Causes:** the explanations above are read from the code and checked only by arithmetic against
  the table (the turn rate); no parameter was changed to see its effect. The square's extra path on
  MuJoCo and the start-up ramp are not diagnosed. No ablation (for example `turn_slip` 1.0 with
  `turn_rad_s` 3.8, which would show how much of the turn gap the width explains) was run.
- **The commanded turn's yardstick:** the 2D world's nominal 1.5 rad/s is a convenience; another
  yardstick (the robot files' `full_turn_rps`, the model's own ideal) would change the ratios, not
  the angles in degrees.
- **Run-to-run spread:** 3 repeats on one machine, one day; both engines are deterministic apart
  from timing, so the spread is the wall clock's and this machine's, not a model of variance. The
  spread of CI's machine was not measured, nor MuJoCo's real-time factor in these runs.
- **Timing of the commands:** a command every 0.1 s over a local socket; the commanded duration
  is the client's clock, accurate to a few tens of milliseconds, which is 0.5 to 3 degrees of
  turn at the rates above.
- **Odometry's percentile:** over every 20 Hz tick of the recording including the idle settle at
  the end, which dilutes the 95th percentile of short drives; with a recording of 20 to 60 ticks
  the percentile and the last tick are nearly the same number.
- **The odometry geometry is each engine's own,** as the recorder chooses it for a sim; a
  calibrated one (config's `odom_*`) would change the belief's errors.
