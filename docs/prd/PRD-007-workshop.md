# PRD-007: the Workshop, every sensor we own, on a bench, in each simulator and live

**Status:** Proposed, 2026-12-09. Drafted from the operator's brief and three rounds of feedback on
the mockup the same day; the plan, its timing and its phases accepted by the operator 2026-12-09
([the plan](../wip/WORKSHOP-PLAN.md)). Nothing here is built.

- **Authors**: drafted by an agent for Marko Dragoljevic
- **Surfaces**: the Workshop (new; [RFC-0042](../rfc/RFC-0042-the-workshop.md) section 3.1 places it
  against [ADR-0025](../adr/ADR-0025-three-surfaces.md)), Mission Control (leases, the Body
  inspector later), the Observatory (bench cases, sessions as runs)
- **Related RFCs**: [RFC-0042](../rfc/RFC-0042-the-workshop.md) (the app, its seams, its phases),
  [RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) (sensor profiles, units, schemas),
  [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) (the sensor kits the benches serve),
  [RFC-0033](../rfc/RFC-0033-seams-and-standards.md) (the seam register),
  [RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) (`range1d@1`, the navigator's use of a
  range sensor)
- **Mockup**: <https://claude.ai/artifact/GaQCaduKNDyq88t3TSakJg> (twelve boards: inventory,
  sensors, a sensor page, adding a sensor, kinds, benches for the ultrasonic, the depth cameras and
  the lidar, live compare, sessions, profiles, writing an adapter)

## Summary

The lab has sixteen sensors on hand or on order, from a 2006 LEGO ultrasonic to two depth cameras
and a lidar, and each robot's navigator trusts what its profile says about them. Those numbers are
mostly assumed: the EV3 ultrasonic's profile says 2.55 m where LEGO says 250 cm, the NXT's cone of
30° has no source, and MuJoCo's rangefinders are exact where the real sensor is not. There is no
place to look a sensor up, put it in front of a known target in a simulator and in the room, see
where the two disagree, and change the numbers with the evidence attached. The Workshop is that
place.

## Background & Context

- **The operator's brief** (2026-12-09): "inventory of all sensors... see how that particular
  sensor works in the context of a particular sim... calibrate sensor in a real life... live
  mode... expand observatory with more lines per sensor... close the loop". On hand: the OAK-D
  Lite, the D435f, an iPhone 15 Pro, every NXT and EV3 sensor; on order: the duck's 8x8 ToF, a
  BNO085 IMU, an RPLIDAR C1. "I want from start to make it supportable for all of those."
- **Where sensor numbers live today.** A robot profile's `sensors` block holds kind, port, range,
  cone, mount and the navigator's reflex numbers together (`libs/runfile/src/runfile/profile.py`,
  `SENSOR_KINDS`). Two robots with the same sensor repeat its facts; a fact carries no source; a
  physical unit has no identity.
- **What a wrong number costs.** Acceptance gap N7 (fixed in `cb702ae`): cone-edge echoes were
  remembered on the beam's axis, and 11 of 29 points fell in a door gap; the fix needed the cone's
  width, which for the NXT is assumed. The navigator is only as good as these numbers.
- **The simulators.** MuJoCo runs today; its sensor `noise` attribute "does not affect the
  simulation" (MuJoCo's modelling guide), so a simulated ultrasonic or lidar is perfect unless an
  adapter adds the real sensor's faults. Gazebo comes with MVP 2.
- **Who owns what** ([architecture](../architecture.md#who-owns-what-and-where-each-part-shows-itself)):
  Mission Control operates robots, the navigator navigates, the Observatory shows what happened, the
  Workshop owns sensors. It never drives a robot.

## Goals

1. Every sensor we own or order is listed, with its maker's facts, each linked to where it was read.
2. Any sensor can be put on a bench: a known scene, a known target, a procedure, in MuJoCo first and
   live, and the two compared with written gap rules.
3. The numbers a robot uses ("our settings") come from bench sessions, are proposed with the
   session as evidence, and are reviewed like code.
4. A sensor's profile is one file per model, a unit's record one entry per physical sensor, and a
   robot profile refers to both; standards (ROS messages, REPs, JSON Schema) decide field names and
   units.
5. Writing a simulator adapter for a new sensor is a guided job with a test that says when it is
   done, which Claude can be handed.

## Non-Goals

- Driving a robot, holding STOP, or planning anything: Mission Control's and the navigator's.
- Replacing the Observatory's run views: a session is a run, and the Observatory shows it.
- Factory calibration (intrinsics from a checkerboard): later, it needs OpenCV, a new dependency.
- Firmware updates, drivers we write from nothing, or sensors we do not own.
- The navigator's own bench (testing a navigator version against scenes): a separate PRD, after
  this one and before MVP 2 (the operator, 2026-12-09).
- Gazebo before MVP 2.

## Personas

- **The operator** owns the sensors, mounts them, runs live sessions, and accepts or rejects
  proposals.
- **An agent** (Claude) drafts a new sensor page from the maker's documents, writes and fixes
  simulator adapters against conformance checks, runs simulator sessions, and writes proposals.
- **The navigator** (a reader, not a person): consumes the resolved numbers through the robot
  profile.

## User Stories

1. As the operator, I search the inventory for "lidar" and see each unit, its maker, where it is,
   since when, and its last session.
2. As the operator, I open a unit and go to its sensor's page: the maker's documents, the facts
   with sources, pictures from several sides with measurements, which simulators model it, our
   settings.
3. As the operator, I add a unit of a known model: label, serial, where, when; nothing changes in
   the repository.
4. As the operator, I add a new model: an agent drafts its page from the maker's documents, each
   fact with a quote and a link; I keep or drop each; it is proposed to the repository.
5. As the operator, I run the ultrasonic's "wall at distances" bench in MuJoCo, then live with the
   same unit, and see per step where live leaves the simulator's tolerance.
6. As the operator, I accept a proposal that sets the EV3 ultrasonic's cone from three sessions;
   the robot profiles that use it pick it up through the resolution chain.
7. As an agent, I scaffold the RPLIDAR C1's MuJoCo adapter, run its conformance checks, and fix the
   failing ones.
8. As the operator, I see in the Observatory a moment where the robot misjudged a wall, and send it
   to the Workshop as a bench case.
9. Later: in Mission Control's Body inspector, a part shows its sensor's facts and its unit's
   calibration (D7's follow-up).

## Functional Requirements

### FR0: The onboarding stages, on the sensor page

Every sensor goes through eight stages ([Onboarding a sensor](../wip/SENSOR-ONBOARDING.md)):
listed, modelled, sensitivity, live baseline, fitted, confirmed, settings, in use. The order is a
loop, not "simulator first": a simulator's sensors are exact, so the real error comes from live
sessions, is fitted into the adapter, and a held-out live session confirms the fit. Stages 2, 3, 5
and 6 are per simulator; stages 4 and 6 also per unit. The sensor page leads with the stages: each
one done, next, blocked (with what it waits for) or stale (an earlier stage changed), its evidence,
and the next action as a button. The catalog shows each sensor's furthest stage.

### FR1: Inventory of units

A list of every physical unit: label, sensor model (linked to its page), maker, kind, where it is
(a robot and port, a shelf, on order), since when, last session, status (traffic light: green ok,
yellow not sure or no data, red not working). Search, facets (kind, maker, where, live), sortable
columns, paging. A details panel: serial, purchase and mount dates, history,
its calibration, its sessions. No simulator column: that is the sensor page's.

### FR2: Sensor pages and the catalog

One page per model, shared by its units, listed under "Sensors" with the same list behaviour as
FR1. A page holds: official documents (datasheets, guides, developer kits, SDKs, product pages);
facts, each with a value, a unit, a source link and a quote; pictures (small in lists, large from
several axes with measurements, to help mount it); the simulators that model it and how well;
the live driver; our settings with their evidence.

### FR3: Adding a sensor

A known model: a unit record, in the installation file. A new model: its page first, drafted by an
agent from the maker's documents, every fact with a quote and a link, kept or dropped one by one,
then proposed to the repository and reviewed like code.

### FR4: Benches

A bench is a file (the scene, the procedure, the truth source, the gap rules, the score),
independent of the UI. Each kind has standard tests ([RFC-0042](../rfc/RFC-0042-the-workshop.md)
section 3.5: range error, cone width, dark and glossy, frame and direction, rate, close range and so
on). A bench runs in MuJoCo, later Gazebo, and live, with the same scene and procedure; in a
simulator the sensor sits on a stand, so no robot is needed. Each session writes a report with
renders of the bench scene (the sensor, its beam, frustum or rays, the targets, the hits).

- **Truth:** every bench names its truth source and its error (a tape ±2 mm, the iPhone, a marker,
  a Mission Control calibration, the simulator); a gap rule tighter than its truth is refused.
- **Score:** every bench defines one number from its gap rules, so a sweep ranks settings.
- **Motion:** a bench that needs the robot to move (a gyro turned 90°) is run by Mission Control as
  a calibration under a lease; the Workshop asks for it and reads the session (the operator,
  2026-12-09).

### FR5: Live mode and live compare

Live mode reads a unit on a robot through Mission Control, the robot still (a bench that moves it
is Mission Control's calibration), and a unit on the desk through its maker's SDK; it first
measures the read rate and stops if the bench needs more. Live compare shows,
step by step, the simulator's value, the live value and the ground truth, and flags each step
outside the gap rules. Cameras first (they need depthai and pyrealsense2: new dependencies, the
operator's approval first).

### FR6: Sessions

Every bench run is a session, recorded as a run (the run format, extended): which units (one, or
several in a comparison), which bench, which simulator or live, which settings, the result per
step. A live session starts by confirming the unit: from its serial where the device reports one,
by the operator where it has none (LEGO sensors). Image and depth streams keep their statistics
per step and only a few raw frames. A sessions list with the FR1 list behaviour; each session
opens in the Observatory.

### FR7: Our settings and proposals

Settings are of three kinds, each checked its own way: the **navigator's** numbers (range, cone,
MinZ) by the navigator's A/B run with the old and the new profile; the **simulator's** terms
(noise, dropouts) by a held-out live session; the **driver's** settings (presets, thresholds, laser
power) by the live bench score. From one or more sessions, the Workshop proposes a change to a
sensor page's settings or a unit's calibration, with the sessions as evidence. The operator
accepts or rejects; an accepted change lands as a commit (a sensor page) or an installation-file
edit (a unit).

### FR8: Writing an adapter

For each kind, a conformance test from its contract (the ROS message's shape, units, frames,
REP-117's special values, rates). The Workshop writes a scaffold from the sensor page (the MJCF and
the adapter code), runs the checks, replays a recording of a real unit against it, fits noise and
dropout terms from sessions, and can hand the failing checks to Claude.

### FR9: Bench cases from the Observatory

A moment of a run (pose, target, window of streams) is sent to the Workshop as a bench case, and a
session can be run against it.

## Success Criteria

- Every one of the sixteen sensors in the 2026-12-09 research has a sensor page with at least its
  range (or its equivalent) and its interface sourced.
- The EV3 ultrasonic's range and the NXT ultrasonic's cone are set from bench sessions, not
  assumed, and the robot profiles read them through the resolution chain.
- The RPLIDAR C1's MuJoCo adapter passes its kind's conformance checks.
- One live session per depth camera matches its MuJoCo bench within written gap rules, or the
  report names the gap.
- A bench file, a session and its report can be read without the Workshop running.
- The NXT ultrasonic, the EV3 gyro, the OAK-D Lite and the D435f each reach stage 6 (confirmed) in
  MuJoCo, and the sensor page shows every stage's evidence.

## Open questions for the operator

1. **The third app.** ADR-0025 says "no third app, container or origin for a new feature unless a
   named trigger fires", and makes Mission Control "the only surface that changes anything"
   (calibration included). RFC-0042 section 3.1 proposes the trigger and an amendment; this PRD
   assumes it is accepted.
2. **Where a unit's record lives.** The installation file (per machine, not in the repository), as
   assumed here, or a store the Workshop owns.
3. **Who writes an accepted unit calibration.** The Workshop, or Mission Control (today's owner of
   calibration). Decided already: a bench that needs motion is Mission Control's calibration (the
   operator, 2026-12-09); this question is only about who writes the accepted result.

## Not covered

- Rigs of several sensors (extrinsics between them), time synchronisation and latency measurement,
  hardware discovery (finding a plugged sensor): listed in the plan's "Open", not designed.
- Checkerboard calibration, sensor pictures from makers' STEP files (a converter is a new
  dependency), the Gazebo column's details.
- How the navigator's bench shares code with this one.
- Costs: no paid API or GPU is needed; live mode needs the robot leased, which blocks missions on it.

## Related Documents

- [The Workshop plan](../wip/WORKSHOP-PLAN.md)
- [Onboarding a sensor: the stages and the fourteen gaps](../wip/SENSOR-ONBOARDING.md)
- [The profile's sensor kinds against ROS](../wip/SENSORS-VS-ROS.md)
- [The architecture: who owns what](../architecture.md#who-owns-what-and-where-each-part-shows-itself)
