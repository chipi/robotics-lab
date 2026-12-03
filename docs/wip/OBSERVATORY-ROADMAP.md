# The Observatory: roadmap from the simulated duck to the real robots

**Date:** 2026-12-03. **Asked by the operator, 2026-12-03:** keep the ideas, the roadmap, the
strategy and the plans for the Observatory without side-stepping the current work. Builds on
[RFC-0019](../rfc/RFC-0019-anomaly-telemetry.md) (detectors), [RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md)
(MVP 2: the TurtleBot3 Burger in Gazebo), [RFC-0034](../rfc/RFC-0034-onboarding-a-robot.md)
(calibration, the physical robot's reference) and [ADR-0030](../adr/ADR-0030-scenes-from-the-error-budget.md).

## The strategy

- **What the Observatory is for:** replaying a run so we can see where the problem is. It shows what
  the robot believed against what was true, the decisions it made with their reasons, and the alerts
  and contacts. It measures the error terms the robot's profile is calibrated from.
- **What is general in it today:** runs as MCAP; one timeline; estimate against truth per tick;
  decisions with their reasons; detectors over a recording.
- **What is ours to the duck today:** scenes as boxes on a floor; a 2D pose `(x, y, heading)`;
  top-down map views; the 8x8 depth sensor; detectors that assume a walking robot.
- **The rule (operator, 2026-12-03):** generalise only when there are three real, different cases.
  Today there are two, the simulated duck and the NXT, and both are ground robots on a flat floor.

## The ledger: when an abstraction is generalised

The rule is [ADR-0031](../adr/ADR-0031-generalise-at-three-cases.md): an abstraction is built when
three cases that differ on its axis have recorded runs in the data folder, from a design written
from those recordings and with the operator's go. The abstractions cross the parts (the pose is in
the navigator API, the run format and the Observatory at once), so the ledger is the platform's:
[`PLATFORM-ROADMAP.md`](PLATFORM-ROADMAP.md), "The platform's ledger". A change that generalises
checks it first.

**The drone** is the operator's own and can fly now, so it is the nearest third case for the pose
and the views: one recorded flight, imported, opens half of that gate. Which drone it is and what
its log holds is not known here; its GPS is an estimate, not a truth, so its estimate/truth pair
needs a reference of its own. **The real ducks**, arriving soon, bring the outside reference and
height.

## MVP v1: the simulated duck (now)

The question it answers: where in the navigator or the controller does a run fail, and which error
term made it fail?

1. Challenge runs read their own scene as the true walls (`scenefile.layout_from_boxes`): built
   (7c1da7e).
2. `observatory clearance`: each run's tightest point, split into the plan's clearance, the
   cross-track error and the localization error (longitudinal, lateral, normal): built (7c1da7e).
   Over the 48-run sweep, pooled over 3617 ticks near obstacles, the localization error's p95 is
   0.047 m lateral, 0.056 m normal and 0.076 m as a distance, against the 0.116 m distance in
   ADR-0030's table (baseline A, other scenes).
3. A clearance lane on the replay's timeline, with the alert distance and the footprint radius.
4. Alerts, reflex stops, refusals and contacts as markers on the map at their pose.
5. Detector findings on the replay page (RFC-0019 steps 2b and 3).
6. Course procedures from RFC-0034 run their analysis through the Observatory, so the profile's
   measured terms come from a command, not a scratchpad.

### What the replay does not show yet (inventory, 2026-12-03)

The operator: "I need complete observatory solution ... we need to close all the gaps". Items 3 to 5
above, opened up: what a run records, judges or detects that a person replaying it cannot see, or
cannot see at its time and place. Read from the code on main and the item 5 commit (4dcbffd, which
records the alerts and contacts and adds `GET .../clearance`; it closes no gap on the page).

- **Contacts.** `contact.replay` puts them in the `judged` event's raw, but the run store keeps an
  event's raw only for `anomaly` events (`libs/runfile/src/runfile/store.py`, `apply`), so the page
  never receives them.
- **The judge's verdict, `no_verdict` and its guards.** The `judged` event reaches the page as its
  text only; the run record's `judge_truth` and `judge_profile` are not copied by `apply`.
- **Proximity alerts.** Recorded as anomaly events; the map draws their pins for the whole run, with
  no ring of the alert's radius and no span from enter to exit.
- **The clearance line.** Served, not drawn; the Moment tab's nearest obstacle says "not in the data".
- **Detector findings and the tightest point.** `observatory anomalies` and `observatory clearance`
  on the command line only.
- **The timeline lanes.** `lanes.js` keeps error, alert and warn, so an alert's exit (info) and every
  kind `status.js` does not map (`invariant`, `judged`, `stalled`, `recovery`) are left out.
- **Recorded nowhere with a time or place.** Every broken invariant after the first, the drop margin
  (`min_drop_m`, `lowest_trunk_m`), the truth copy's integrity (`unpaired`, `max_gap_ms`).

Stages, by what each shows of where a run went wrong; each ends with a page test and a must-fail case:

| Stage | What the replay gains | Work | Size |
| --- | --- | --- | --- |
| 1 | The judge's verdict, failed list and `no_verdict` reason, the contacts listed (part, obstacle, depth), the truth guards' state | store and page | S |
| 2 | Contacts and alerts on the map at their time: a marker at the truth pose, the alert's ring from enter to exit, pins that follow the playhead, a problems lane | page | M |
| 3 | The clearance lane with the alert and radius lines, the minimum marked, the nearest obstacle named | page | M |
| 4 | Detector findings from a route computed on request and cached (the operator's yes, 2026-12-03), drawn apart from what the runner recorded | server and page | M/L |
| 5 | The tightest point: a jump to it and its error terms, as `observatory clearance` gives them | server and page | S/M |
| 6 | Recorded by the runner: each contact as its own event with its position, every invariant, the drop margin, the integrity figures (an ADR first: it changes what a run records) | runner | M |
| 7 | The navigator's own events in the lanes, from a read of what `robots/duck` emits | page | S |

Choices made unless the operator says otherwise: a contact's marker at the truth pose of its tick
until stage 6 records its own; the judge's verdict beside the navigator's, labelled apart; the ring
from the alert distance the run recorded, not the profile as it is now. Open: whether the deck page
is in scope (recommended no, with the limit in the Observatory's CONTRACT).

**Not covered by the inventory**: the navigator's event kinds were not listed from `robots/duck`;
whether clicking a pin selects it is not checked; no test was run.

## MVP v2: the TurtleBot3 Burger in Gazebo (ROS 2, SLAM)

The question it answers: does the same replay and the same measurement work for a second kind of
robot with another sensor and another truth source?

- Import ROS 2 bags; Gazebo's true pose as the truth; the Gazebo world as the true layout.
- The lidar (the Burger's LDS) as a scan view on the map and on the timeline.
- The first SLAM measure: the map SLAM Toolbox built against Gazebo's world.
- The estimate/truth pair and detectors that declare their needs are designed here, from three
  robots' data (the duck, the NXT, the Burger).
- Not decided: whether the Burger's runs are recorded by our runner or by `ros2 bag`.

## MVP v3: the real duck (apartment, building, maybe outside)

The question it answers: what went wrong on a real run when there is no simulator truth?

- **The reference** replaces the simulator's truth: RFC-0034's open question 1 (taped marks, an
  overhead camera, a measured floor plan). Without one, only detectors that need no truth run
  (dithering, contacts from the IMU, refusals).
- **Height:** stairs, steps, thresholds, ramps and curbs. The pose gains height, pitch and roll (the
  duck has an IMU); the world gains heights; the views gain a side or 3D view.
- **The world:** the apartment and the building as measured floor plans that plug in, with drops.
- **Long runs:** hours, not minutes; retention and search over many runs.
- **Sim against real:** the same course in both, the two profiles' terms side by side (RFC-0034's
  two rounds).

## MVP v4: the real TurtleBot3 (apartment, building, outside, SLAM)

The question it answers: how good is the map, and where did the robot think it was against where
it was?

- The SLAM map against a reference map (a measured floor plan or a reference scan).
- The trajectory against a reference: absolute and relative trajectory error, the standard SLAM
  measures.
- Loop closures and relocalizations as events on the timeline and markers on the map.
- Not checked: whether the Burger's small wheels manage outside.

## Later: lidars and beyond

- **More lidars:** 3D point clouds, a lidar on the duck; the views and the world grow to 3D.
- **Robots working together:** one shared map and frame (ROADMAP "Later" 2 and 7).
- **The drone:** a case for the gate above as soon as one flight is recorded.
- **AUVs:** an autonomous underwater vehicle is a robot. Its pose has six degrees of freedom, and
  it has no GPS underwater: it estimates its position from its own motion and sensors, so the
  estimate/truth pair fits it directly. Not planned.

## Not covered

- No milestone has dates or costs.
- The v2 to v4 items come from the operator's plan and RFC-0025, not from a design: none is checked
  against the Observatory's code beyond the "ours to the duck" list above.
- The reference for the real robots (v3, v4) is open (RFC-0034 open question 1).
- Whether the Observatory reads live runs, not only recorded ones, is not considered here.
