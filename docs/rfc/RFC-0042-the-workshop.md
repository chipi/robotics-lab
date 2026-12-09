# RFC-0042: The Workshop: a bench for every sensor, its seams with Mission Control and the Observatory, and its phases

**Status:** Proposed, 2026-12-09. The plan, its timing and its phases accepted by the operator the
same day ([the plan](../wip/WORKSHOP-PLAN.md)); the product is
[PRD-007](../prd/PRD-007-workshop.md); the sensor profile and unit formats are
[RFC-0043](RFC-0043-sensor-profiles-and-units.md). Nothing here is built.
**Date:** 2026-12-09
**Builds on:** [ADR-0025](../adr/ADR-0025-three-surfaces.md) (three surfaces; amended by this RFC
if accepted, section 3.1), [RFC-0033](RFC-0033-seams-and-standards.md) (the seam register),
[RFC-0039](RFC-0039-lego-sensor-kits.md) (the sensor kits),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (`range1d@1`),
[ADR-0021](../adr/ADR-0021-one-design-system-and-3d-stage.md) (one design system and 3D stage).

## 1. Motivation

PRD-007 says what the Workshop is for: every sensor listed with sourced facts, benched in a
simulator and live, the two compared, and our settings changed with evidence. This RFC says where
it runs, what it reads and writes, which seams it uses or adds, and in what order it is built.

## 2. What there is (read 2026-12-09, on main)

- **Sensor numbers** are in each robot profile's `sensors` block, validated by `SENSOR_KINDS`
  (`libs/runfile/src/runfile/profile.py:202-231`): kinds `tof8x8`, `camera`, `range`, `colour`,
  `gyro`, `imu`, `odometry`, `scan2d`, `image`, `depth_image`, with ROS-shaped fields
  ([SENSORS-VS-ROS](../wip/SENSORS-VS-ROS.md)). The EV3 base's `range` says `range_m: 2.55` and
  "assumed, not measured" (`robots/ev3-base/profile.json`).
- **Live readings** already reach Mission Control: `GET /api/v1/robots/{id}` carries
  `status.sensors` under the ids of `capabilities.sensors` (the NXT's ultrasonic as `{range_m}`),
  read with no lease (`apps/mission-control/CONTRACT.md`). The LEGO connector streams the range as
  frames on a second socket (`libs/legoconnect/src/legoconnect/connector.py:92-154`).
- **Leases** are the gate's; Mission Control's `POST /robots/{id}/lock` acquires one; STOP needs
  none (`apps/mission-control/CONTRACT.md:90-100`).
- **Runs**: format 2, written by every writer and read by the Observatory
  (`apps/observatory/CONTRACT.md`, "Runs on disk"). Mission Control reaches the Observatory only
  through its API (ADR-0025 decision 4).
- **Simulators**: `libs/simhost` (host kind, seam 5), scene files `runfile.scenefile` (seam 12),
  the LEGO robots in MuJoCo ([RFC-0037](RFC-0037-lego-in-mujoco.md)).
- **Apps**: `apps/mission-control`, `apps/observatory`, `apps/nxt-web`, `apps/ev3-gate`; one web
  library `libs/web` and one origin, the Observatory forwarding `/control/` to Mission Control.

## 3. Proposal

### 3.1 A third job, and the trigger ADR-0025 asks for

ADR-0025: "No third app, container or origin for a new feature unless a named trigger fires", and
Mission Control "is the only surface that changes anything: robots, goals, sites and areas, profile
versions, calibration, STOP".

The Workshop's job is neither operating a robot nor explaining a run: it is **testing a sensor**,
and most of its sensors are not on a robot (a camera on the desk, a lidar on order). Proposed
amendment, the trigger named:

1. **The trigger:** a job with its own objects (sensor models, units, benches, sessions) that
   exist without a robot. The Workshop is the third job: "the Workshop tests sensors".
2. **Same platform:** one more process behind the same origin and shell (`/workshop/`, forwarded
   as `/control/` is), the same `libs/web`, ADR-0021's design system. No new container.
3. **What it may change:** sensor pages and unit records only, and only as proposals the operator
   accepts (section 3.7). It never drives, never holds STOP, never edits a robot profile's
   robot-side numbers (port, mount, reflex), never writes a profile version.
4. **Robot calibration stays Mission Control's** (odometry, the error budget's terms), and so does
   every bench that needs the robot to move: **decided by the operator 2026-12-09**, a bench file
   that says `needs_motion` is run by Mission Control as a calibration under a lease; the Workshop
   asks for it through Mission Control's API and reads the session. A unit's sensor calibration (a
   range offset, a camera's intrinsics) is the Workshop's to propose. Open question Q2.

The alternative, the Workshop as Mission Control pages, is in section 6.

### 3.2 What it holds

| Object | Where | Owner |
| --- | --- | --- |
| Sensor page (a model) | `sensors/<id>/sensor.json` in the repository (RFC-0043) | reviewed like code |
| Unit (a physical sensor) | the installation file's `units` (RFC-0043) | the operator's machine |
| Bench | `sensors/benches/<kind>/<name>.json` plus its scene file | reviewed like code |
| Session | a run, format 2, extended (section 3.5) | the run store |
| Proposal | a branch and a pull request, or a pending installation-file edit | the operator accepts |
| Adapter | `libs/sensorsim` (new): one adapter per kind, attached to a body, so the same code serves a bench stand and a robot; RFC-0039's kits use it | reviewed like code |

The Workshop keeps a small SQLite index (search, facets, last session) rebuilt from these; it is
never the source.

### 3.3 Seams

| Seam | Use | New? |
| --- | --- | --- |
| Sensor profile (`runfile`, JSON Schema) | read by Mission Control, the runner and the navigator; the Workshop proposes changes | new, 19 in RFC-0033's register |
| Unit record (the installation file) | read by Mission Control (the Body inspector, later) and the runner | new, 20 |
| Run format (8) | a session is a run: `kind: "bench"`, `unit`, `sensor`, `bench`, `mode` (simulator name or `live`), per-step results | extended, additive |
| Gate and leases (3), LEGO connector (18), camera socket (7) | live mode on a robot reads through Mission Control's API with no lease; a bench that needs the robot still (a mounted lidar) takes a lease, so no mission starts on it | existing |
| Simulator host (5), scene file (12) | bench scenes are scene files; one simulator job under the lock | existing |
| Bench case | the Observatory hands a run key, a tick window, a pose and a target to the Workshop | new, small: a URL with the run key and window, no new store |
| Mission Control calibration (10) | a `needs_motion` bench: the Workshop asks Mission Control to run it as a calibration of kind `bench`, which takes the lease, drives, and records the session | existing API, a new calibration kind |
| Navigator A/B | stage 8: a proposal of navigator numbers runs the navigator's bench (today `lab-challenge` A/B) with the old and the new profile, the new one as a profile override | existing command; the override is new, and becomes the navigator bench's seam |
| Workshop API | pages and agents ↔ the Workshop: HTTP JSON, versioned in `apps/workshop/CONTRACT.md`, an MCP server like the Observatory's | new, 21 |

A sensor on the desk (a camera on USB) is read by the Workshop directly with the maker's SDK; no
gate is involved and no robot is leased.

### 3.4 The onboarding stages

A sensor goes through eight stages ([Onboarding a sensor](../wip/SENSOR-ONBOARDING.md), where they
were walked through with the NXT ultrasonic, the EV3 gyro, the OAK-D Lite and the D435f): 1 listed,
2 modelled, 3 sensitivity, 4 live baseline, 5 fitted, 6 confirmed, 7 settings, 8 in use. Stages 2,
3, 5 and 6 are per simulator; 4 and 6 also per unit.

- **A stage's state is computed, never stored**: from the sensor page (stage 1), the adapter's
  conformance report in CI (2), sessions and their roles (`sweep`, `baseline`, `fit`, `held_out`:
  3 to 6), the proposal's pull request (7) and the navigator A/B run (8). The Workshop's index
  caches it.
- **States:** done; next (its inputs are ready); blocked, naming what it waits for (a unit on
  order, `needs_render` without a renderer, a dependency not approved, a live rate below the
  bench's); stale (an input changed after it was done: a new adapter version makes stages 3 to 6
  stale for that simulator; a new unit calibration makes stage 6 stale for that unit).
- **A held-out session** is chosen before the fit and never used by it; the fit records the
  sessions it used.
- The sensor page leads with the stages and the next action; the catalog shows the furthest stage.

### 3.5 Benches and sessions

- **A bench** is a file: the kind, the scene (a scene file with a stand: a body carrying the
  sensor's mount, so no robot is needed in a simulator), the targets and their true poses, the
  procedure (steps: move a target, wait, record N readings), the gap rules (per kind:
  `range_error_mm`, `lost_returns`, `angle_error_deg`, `rate_hz`, ...), and:
  - `truth`: the source and its error (`tape` ±2 mm, `iphone`, `marker`, `calibration`, `sim`); a
    gap rule tighter than the truth's error is refused when the file is read;
  - `score`: one number from the gap rules (for example the mean depth error under 2 m plus a
    penalty for fill under 90 %), so a sweep ranks settings;
  - `needs_motion` (Mission Control runs it, section 3.1), `needs_render` (a renderer: the host
    check probes `MUJOCO_GL`), `rate_hz_min` (the live path's measured rate must reach it).

  The same file runs in every simulator and live; live replaces the target moves with prompts to
  the operator ("put the board at 0.50 m").
- **Standard tests per kind** (the mockup's Kinds board): a range sensor: range error at distances,
  cone width (a post swept across), surfaces (dark, glossy, angled), close range, rate. A 2D lidar:
  range error, dark and glossy, angular step, frame and direction, rate, close range. A depth
  camera: depth error by distance, fill rate, edges, IR interference, extrinsics to colour. An IMU:
  bias at rest, scale on a turntable, drift.
- **A session** is a run with `kind: "bench"`: its `units` (a list: one, or several in a
  comparison session, two cameras on one bench), its role (`sweep`, `baseline`, `fit`,
  `held_out`), the readings, the truth, the settings used, a result per step and the score, and a
  report (`report.json` and renders of the bench scene: the sensor, its beam,
  frustum or rays, the targets, the hits). The Observatory lists and opens sessions like any run;
  the Workshop links to them (ADR-0025 decision 5).
- **Unit confirmation:** a live session starts by confirming its units: from the serial where the
  device reports one (the cameras' SDKs, the lidar), by the operator where it has none (LEGO
  sensors, by the label on the unit).
- **Live rate:** a live session first measures the rate on the path it uses (Mission Control's
  `status.sensors`, or the device's SDK); under the bench's `rate_hz_min` it stops, blocked.
- **Image and depth streams:** each step keeps its statistics; raw frames only N per step (5 by
  default) as 16-bit PNG (640×480×16 bit at 30 Hz would be about 18 MB/s); sessions with the role
  `fit` or `held_out` keep their frames, the others drop them after 30 days.
- **Live compare** runs the same bench in a simulator and live and plots both against the truth per
  step, flagging steps outside the gap rules.

### 3.6 Writing a simulator adapter

- **Adapters per kind** in `libs/sensorsim`, each attached to a body: range fan (the NXT's nine
  rays move here from `apps/nxt-web/src/nxt_lab/mj_world.py`), 2D scan fan, ToF grid, depth camera
  (stereo error by distance and baseline, holes, MinZ, a projector term), gyro and IMU (none exists
  today: the EV3 gate's gyro is a stand-in set by parameter, `apps/ev3-gate/ev3_gate.py:119`).
- **A conformance test per kind**, from the kind's contract: the message's shape and units (ROS
  `sensor_msgs`), the frame (REP-103), special values (REP-117: `+inf` beyond range, `-inf` too
  close, `NaN` invalid), the rate, the mount against the robot profile.
- **A scaffold** from the sensor page: the MJCF body and sites (size and mass from the facts), the
  rangefinders, the adapter function into the kind's shape, with TODOs where the sensor differs
  from MuJoCo (MuJoCo returns -1 for no hit; the RPLIDAR C1's frame is left-handed and clockwise).
- **Golden recordings**: a live session replayed into the adapter's scene; the gap rules compare.
- **Noise fitting**: MuJoCo's sensor `noise` "does not affect the simulation" (its modelling
  guide), so noise and dropouts are the adapter's; the Workshop fits them per surface from
  sessions and proposes them.
- **Claude**: handed the sensor page, the kind's contract, the scaffold and the failing checks;
  its change is a proposal like any other.

### 3.7 Settings and proposals

Settings are of three kinds (RFC-0043 section 3.2), each checked its own way before it is
proposed:

| Kind | Examples | Checked by |
| --- | --- | --- |
| `navigator` | range, cone, MinZ, a reflex distance | the navigator A/B run, old profile against new (stage 8) |
| `sim.<simulator>` | noise, dropouts per surface, bias, scale | the held-out live session against the fitted simulator (stage 6) |
| `driver` | depthai's preset and confidence, RealSense's visual preset and laser power | the live bench score |

A proposal names the field, the old and new value, the sessions as evidence, and the robot
profiles affected through the resolution chain (RFC-0043 section 3.4). A sensor-page change is a
branch and a pull request (the operator merges). A unit change is an edit to the installation file
shown as a diff and written only on the operator's accept.

### 3.8 Where it shows itself

- The Workshop's own pages: Inventory, Sensors, a sensor page, Benches, Adapters, Sessions.
- The Observatory: sessions as runs; "send to the Workshop" on a moment of a run (the bench case).
- Mission Control: after the Workshop, the Body inspector (D7) reads sensor pages and units, so a
  part shows its sensor's facts and its unit's calibration.

## 4. Steps

Ordered as the operator accepted, 2026-12-09 ([the plan](../wip/WORKSHOP-PLAN.md), "Order").

| Step | What | When |
| --- | --- | --- |
| W0a | RFC-0043's schemas: `sensor.json`, units, the robot profile's reference; the sixteen sensor pages from the 2026-12-09 research | Phase 0, before RFC-0039 is built |
| W0b | `apps/workshop`: Inventory and Sensors, read only; the index; the API and its MCP; the stages, computed (stage 1 only, the rest blocked) | Phase 0 |
| W1a | `libs/sensorsim`: the range fan moved out of nxt-web, the gyro adapter, conformance tests per kind in CI (stage 2); bench stands in scene files | Phase 1, with RFC-0039's lidar step |
| W1b | Bench files (truth, score, `needs_*`), sessions as runs with roles and units, reports with renders, sweeps (stage 3); the host check's renderer probe | Phase 1 |
| W1c | The lidar's and the depth cameras' adapters; the Adapters page | Phase 1 |
| W2a | Live mode, the cameras first (depthai, pyrealsense2: approval first), then the LEGO sensors through Mission Control; unit confirmation; the rate check (stage 4) | Phase 2 |
| W2b | Fitting, held-out confirmation, live compare, comparison sessions (stages 5, 6) | Phase 2 |
| W2c | Proposals of the three kinds; `needs_motion` benches as Mission Control calibrations; the navigator A/B for stage 8 | Phase 2 |
| W2d | The bench case from the Observatory | Phase 2 |
| W3 | The Body inspector reads sensor pages and units | after the Workshop |
| W4 | The Gazebo column | with MVP 2 |

## 5. Open questions

1. **ADR-0025.** Accept the amendment in section 3.1 (a third job behind the same origin), or keep
   two surfaces and build the Workshop as Mission Control pages? Recommended: the amendment.
2. **Unit calibration's owner.** The Workshop (recommended: it is a sensor's, not a robot's) or
   Mission Control (today's owner of calibration).
3. **Where units live.** The installation file (recommended: per machine, the operator's, nothing
   private in the repository) or the Workshop's own store.
4. **Sessions in the run store.** One run store (recommended: one reader, one format) or a
   separate one for benches.
5. **Live on a robot.** Read through Mission Control's API with no lease (recommended for still
   benches), or always take a lease so nothing else runs during a session. (A bench that moves the
   robot is Mission Control's calibration, with its lease: decided 2026-12-09.)
6. **How many sessions a fit needs**, and how far a held-out session may differ before stage 6
   fails: no rule yet; recommended to start with three fit sessions, one held out, and the bench's
   own gap rules.

## 6. Alternatives considered

- **Workshop pages in Mission Control.** No new process; but Mission Control holds the lock and
  STOP, and ADR-0025 keeps the heavy readers out of that process. Benches render 3D scenes and
  replay recordings.
- **Workshop pages in the Observatory.** Breaks ADR-0005: the Observatory sends no commands, and
  live mode and proposals are actions.
- **A database of sensors instead of files.** Facts with sources are reviewed like code; a file in
  the repository is diffable and needs no migration.
- **ROS 2 for live mode.** A new runtime for the lab; the drivers we need have SDKs we can call
  directly.

## 7. Not covered

- Rigs of several sensors, time sync and latency, hardware discovery, checkerboard calibration
  (OpenCV), sensor pictures from STEP files: in the plan's "Open".
- The navigator's bench: its own PRD and RFC, before MVP 2.
- Access control beyond the operator and agents (one operator today).
- How many sessions a fit needs to be trusted.

## 8. Not verified

- That the Observatory's run reader accepts `kind: "bench"` runs without change: not checked.
- That `status.sensors` is fast enough for a bench (its rate is the robot's state rate): not
  measured.
- That depthai and pyrealsense2 install on this machine's Python: not tried (new dependencies).
