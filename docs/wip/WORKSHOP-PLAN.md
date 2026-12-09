# The Workshop: plan

**Status:** plan, accepted by the operator 2026-12-09 (timing and phases). The PRD and RFCs below
are drafted (Proposed); nothing is built. The stages a sensor goes through, and the fourteen gaps a
walk-through found: [Onboarding a sensor](SENSOR-ONBOARDING.md). Mockup:
<https://claude.ai/artifact/GaQCaduKNDyq88t3TSakJg> (inventory, the ultrasonic's bench, kinds,
live compare, sessions, profiles). The advisor reviewed the PRD and the RFCs on 2026-12-09 and the
operator accepted all its findings
([the record](ADVISOR-REVIEW-2026-12-09-WORKSHOP.md)); the seams below follow them.

The Workshop is an app added under [ADR-0038](../adr/ADR-0038-apps-on-one-platform.md) rule 7:
an inventory of every sensor we own or have ordered, a bench per sensor in each simulator
(MuJoCo first, Gazebo with MVP 2) and live, a comparison of the two that finds gaps, and the
settings we choose, written back to a sensor profile with the session as evidence.

## Who owns what

The full answer, with why the navigator has no UI of its own, is in
[the architecture document](../architecture.md#who-owns-what-and-where-each-part-shows-itself).

- **Mission Control:** robots, leases, sites, goals and mission planning (`libs/missions`).
- **The navigator:** navigation: localise, plan the path, drive to the goal (`libs/navcore`).
- **The Observatory:** reading runs; it turns a moment of a run into a bench case.
- **The Workshop:** sensors, units, bench sessions, and proposals to change a sensor profile. It
  never drives a robot.

## Seams

| Seam | Use | New? |
| --- | --- | --- |
| Sensor profile (`runfile`, JSON Schema) | read by Mission Control, the runner and the navigator; the Workshop writes proposal files, reviewed like code | new (19 in RFC-0033's register, added with W0a) |
| Run format (8) | a bench session is a run; missions record more per sensor | extended |
| Gate and leases (3), LEGO connector (18), camera socket (7) | every live session on a robot takes the lease (`POST /robots/{id}/lock`) and never calls drive; a desk unit takes none | existing |
| Simulator host (5), scene file (12) | bench scenes are scene files | existing |
| Bench case | the Observatory hands a pose, a target and a window of streams to the Workshop | new, small |
| Unit record | the Workshop's per-machine units file, pointed to by the installation file | new (20, added with W0a) |
| Workshop API | pages and agents to the Workshop | new (21, added with W0b) |

## Order (accepted 2026-12-09)

1. Now: the acceptance gaps, then D7 (the Body inspector), then RFC-0038 steps 11 and 8 and
   RFC-0040 S4 to S6, as planned.
2. **Phase 0, before RFC-0039 is built:** sensor profiles, units and their schemas (the robot
   profile refers to them); the inventory, read only. The order is RFC-0040 S4 to S6, then
   Phase 0, then RFC-0039 built (ACCEPTANCE-PASS.md's milestone 5 lists the same sequence and
   does not name RFC-0039).
3. **Phase 1, with RFC-0039's lidar step:** MuJoCo benches for the ultrasonic and the lidar; sessions
   as runs.
4. **Phase 2:** live mode, the cameras first (depthai and pyrealsense2 are new dependencies: the
   operator's approval first); live compare and its gap rules; proposals.
5. **The navigator's bench, after the Workshop and before MVP 2** (the operator, 2026-12-09): the
   Workshop's equivalent for the navigator, a place to test it on purpose (a navigator version
   against chosen scenes, runs compared; today the command line's `lab-challenge`, frozen scenarios
   and A/B nights). Its own PRD and RFC; the point is to round out the portfolio and settle its seams
   and core functions before MVP 2.
6. **With MVP 2:** the Gazebo column, each Gazebo sensor model benched as MVP 2 adds it.

## Documents to write

- PRD-007: the Workshop (PRD-006 is reserved for the language models, RFC-0041).
- RFC-0042: the Workshop app, its seams and its phases.
- RFC-0043: sensor profiles, units and the profile schemas, aligned with standards (ROS
  `sensor_msgs`, REP-103, 105, 117, 118, 145, URDF, SDFormat, MJCF, the `camera_info` YAML; SensorML
  and IEEE 1451 TEDS read before deciding).
- Then a review of the three by the advisor (Fable), its findings brought to the operator: done
  2026-12-09, all accepted ([the record](ADVISOR-REVIEW-2026-12-09-WORKSHOP.md)).
- Later, before MVP 2: a PRD and an RFC for the navigator's bench.

## Decided on the mockup (the operator, 2026-12-09)

- **Units and sensors.** The inventory lists units (each physical sensor: label, serial, where it
  is and since when, its history, its own calibration and sessions). A sensor page is per model
  (the maker's facts and documents, a model per simulator, our settings), shared by all its units.
  Several units map to one sensor page. The tab is "Sensors", not "sensor sheets".
- **Every list is generic in data and access:** search, filters (kind, maker, where, live),
  sortable columns, paging, a maker column; the inventory and the sensor catalog behave the same.
  Simulator status is not an inventory column: it belongs to the sensor page.
- **Official documents** (datasheets, guides, developer kits, product pages, SDKs) are listed on
  the sensor page, and every fact links to where it was read.
- **Adding a sensor:** a known model gets a unit (the Workshop's units file, which the installation
  file points to; nothing in the repo); a
  new model gets its sensor page first, its facts drafted from the maker's documents with a quote
  and a link each, kept or dropped one by one, proposed to the repo and reviewed like code.
- **Benches are documented apart from the UI:** a bench is a file (the scene, the procedure, the
  gap rules), a session is a run, and each session writes a report with renders of the bench scene
  (the sensor, its beam or frustum or rays, the targets, the hits), since most sensors are about
  3D space.
- **After the Workshop:** Mission Control's Body inspector (D7) reads the same sensor pages and
  units, so a part shows its sensor's facts and its unit's calibration.

## Open

- Sensor pictures: rendered from 3D models (LDraw for LEGO; the makers' CAD where official). A STEP
  converter would be a new dependency.
- Missing for full use: hardware discovery, time sync and latency, rigs (extrinsics), checkerboard
  calibration (OpenCV, a new dependency).

Settled since: writing simulator adapters (RFC-0042 section 3.6, the mockup's Adapters board);
CI re-runs of the simulator benches and a report per session (RFC-0042 sections 3.4 and 3.5); a
bench that moves the robot is Mission Control's calibration (the operator, 2026-12-09).
