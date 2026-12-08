# The decision inventory

Every decision the RFCs made, one row each: 352 rows from 37 RFCs, extracted on 2026-11-30
(RFC-0033's and RFC-0028's added on 2026-12-02, RFC-0034 to RFC-0039's on 2026-12-08, RFC-0040's
and RFC-0038's D14 to D21 on 2026-12-08 after the advisor's review). Built, by row: Yes 149,
Partial 82, No 101, Unknown 10, n/a 10. (The header of 2026-12-02 said 255 rows from 29 RFCs; the
file had 265 rows from 30 sections, counted on 2026-12-08.)
An RFC is a long read and carries several decisions; this is the list of them, with where each
is recorded as an architecture decision, whether it is built, and whether a later RFC changed it.

- **Architecture ADR:** the strategic ADR the row belongs to ([the index](README.md)). Most rows
  have none: they are design decisions, findable here and in their RFC.
- **Other ADRs:** design records that cover the row fully or in part.
- **Built:** Yes, Partial, No or Unknown, from an existence check (a file or a symbol named by
  the RFC), not from running anything.
- **Changed:** a later RFC or ADR amended, extended or replaced it; the row's detail names it.
- **RFC status:** the RFC's own status (several early RFCs stayed Proposed while their decisions
  were built or replaced).

Each RFC's heading links to its rows in full: what was decided, why, how, the alternatives
rejected, who decided and when, and what changed it later.

**Not covered.** The rows were extracted by six reviewers reading the RFCs in full; the
"changed later" column comes from searching later RFCs for each RFC's number, so a later
change that does not cite the RFC can be missing. The RFC-0025 section 3.12 rows (35 to 42)
describe an uncommitted revision whose advisor second review is pending. Code checks were
existence checks only.

**Not re-extracted on 2026-12-08.** RFC-0034 to RFC-0039's rows were written then, by one agent
reading each RFC and checking each row's Built by a file or symbol. The older RFCs' rows were not
re-read: the RFC-0003 rows marked No, the RFC-0025 section (mostly No) and the RFC-0033 rows
marked Partial predate the builds of RFC-0028, RFC-0033 gap 4 and RFC-0038 (the NXT's
JSON-RPC link, `libs/navcore`, the LEGO connector), so some read lower than the code. The
statuses of RFC-0001 to RFC-0009 and RFC-0030 were updated to the RFCs' own.

## RFC-0001

[The RFC](../rfc/RFC-0001-nxt-web-ui.md) · [its rows in full](inventory/RFC-0001.md)
status: Accepted in practice (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The NXT UI is a standard-library Python server and one HTML file, with a fake brick behind the same methods | - | - | Yes | yes |
| 2 | PC-side motor safety: hold-to-drive watchdog, stop on exit and on connect, program interlock, clamped power | - | - | Yes | yes |
| 3 | The shooter is off unless switched on in Setup | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Partial | yes |
| 4 | NXC programs on the stock firmware, compiled by `nbc` in Docker; the firmware is not replaced | - | - | Yes | - |
| 5 | The UI binds to localhost only; remote access is an ssh tunnel until there is a login | - | - | Partial | yes |

## RFC-0002

[The RFC](../rfc/RFC-0002-robot-brain.md) · [its rows in full](inventory/RFC-0002.md)
status: Accepted in part, superseded in part (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Two modes, one switch: the duck's own autonomy and our navigator never drive at the same time | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Partial | yes |
| 2 | Layers: the LLM never sends a twist; the navigator moves; the robot balances | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 3 | The navigator is ours, in pure functions, and closes its loop on measured odometry, never on commanded speed | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 4 | The same code drives the simulator and the real duck: ssh-forwarded sockets, JSON-RPC unchanged | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 5 | Frames follow ROS (trunk, odom, map); position is dead reckoning with fixes | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md) | Yes | yes |
| 6 | The navigator moves onto the robot mid-term; the brain stays off-board | - | - | No | yes |
| 7 | The brain's API is the one door and every UI is a client; one driver per robot with a lock | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 8 | Odometry is calibrated per robot, and mapd's poses and grid are scaled by the measured factor | - | - | Yes | yes |

## RFC-0003

[The RFC](../rfc/RFC-0003-robot-interface.md) · [its rows in full](inventory/RFC-0003.md)
status: Accepted in part, superseded in part (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Every robot speaks the duck's JSON-RPC shape; the NXT gets the subset the brain needs, with the same names | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | yes |
| 2 | A deadman program on the brick (robotd-lite) stops the motors after 0.5 s without a command; it is the default drive mode | - | - | Yes | yes |
| 3 | The robotd-lite mailbox protocol is fixed-width: `D`/`S`/`Q` commands, a `seq,left,right,dist,flags,ms` reply | - | - | Yes | - |
| 4 | robotd-lite is the one program under which driving is allowed; any other program keeps the interlock | - | - | Partial | - |
| 5 | The NXT interface lives in a Python service on the PC; an ESP32 would be a dumb Wi-Fi to Bluetooth byte bridge | - | - | No | - |
| 6 | Two bricks, one robot: a robotd-lite on each brick, whole-robot stop if either trips, an `arm.*` namespace | - | - | No | - |
| 7 | Firing is irreversible: always `propose` in a mission and refused unless the shooter is enabled | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Partial | yes |

## RFC-0004

[The RFC](../rfc/RFC-0004-perception-and-planning.md) · [its rows in full](inventory/RFC-0004.md)
status: Accepted in part, superseded in part (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A mission in words becomes a fixed, validated spec; the LLM only translates and plans; the operator confirms a read-back | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Yes | yes |
| 2 | Models sit behind LiteLLM under aliases the brain owns, with a scoped key; open-weight models first | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Partial | yes |
| 3 | The vision model answers questions and labels objects; it never controls motion; image to map uses bearing from the box plus depth | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | [ADR-0019](ADR-0019-semantic-map-records.md) | Partial | yes |
| 4 | The planner has a fixed tool allowlist and sees summaries, not raw frames or the full grid | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Partial | yes |
| 5 | The world model segments rooms from the map and the vision model labels them | - | - | No | yes |

## RFC-0005

[The RFC](../rfc/RFC-0005-missions.md) · [its rows in full](inventory/RFC-0005.md)
status: Proposed

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | flotilla decides whether and which mission, never twists; the brain never decides its own autonomy | - | - | No | yes |
| 2 | The simulated duck is a second flotilla host at `auto`; every mission rehearses there first; shadow keeps its meaning | - | - | Partial | yes |
| 3 | Build identity of a run is `brain@<commit>+model@<alias>+policies@<set>` | [ADR-0023](ADR-0023-the-layer-model.md) | [ADR-0006](ADR-0006-run-identity.md) | Unknown | yes |

## RFC-0006

[The RFC](../rfc/RFC-0006-mission-control.md) · [its rows in full](inventory/RFC-0006.md)
status: Historic, superseded by RFC-0014 (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The product line: everything robot-specific is in mission control; whether an agent may act is flotilla's | [ADR-0025](ADR-0025-three-surfaces.md) | - | Yes | yes |
| 2 | Four jobs with four owners: command (mission control), show and store (viewer), evaluator (eval-harness), govern (flotilla) | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0002](ADR-0002-viewers-rerun-and-lichtblick.md) | Yes | yes |
| 3 | Recordings stay local; nothing goes to a cloud by default | - | [ADR-0002](ADR-0002-viewers-rerun-and-lichtblick.md) | Unknown | yes |
| 4 | Three interfaces from the start (page, MCP, Slack); a drivers-per-robot product shape | - | - | Partial | yes |

## RFC-0007

[The RFC](../rfc/RFC-0007-platform.md) · [its rows in full](inventory/RFC-0007.md)
status: Accepted in practice (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The platform is five needs, each with one owner, assembled from our tools plus a few open-source projects | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0002](ADR-0002-viewers-rerun-and-lichtblick.md) | Partial | yes |
| 2 | Platform principles: local-first, open formats (MCAP, JSON-RPC, ROS-shaped messages), each component stands alone, open source | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md) | Partial | - |
| 3 | A logbook is a new local-first recording store; "show and store" is owned by it and the chosen viewer | - | [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md), [ADR-0009](ADR-0009-index-and-lifecycle.md) | Partial | yes |
| 4 | MCAP is the one recording format; the viewer is Rerun or Lichtblick, chosen by a spike; Foxglove is an interim viewer | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0002](ADR-0002-viewers-rerun-and-lichtblick.md) | Yes | yes |

## RFC-0008

[The RFC](../rfc/RFC-0008-challenge-course.md) · [its rows in full](inventory/RFC-0008.md)
status: Accepted in practice (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The navigator is evaluated on one small generated scene per challenge, by the simulator's truth, as pass rates over jittered runs | - | [ADR-0015](ADR-0015-scenario-runner.md) | Yes | - |
| 2 | The bar: 100 % on the safety invariants and at least 8 of 10 reach-or-refuse per challenge; challenges 1 to 11 are the commit gate; invariants are checked throughout each run | - | [ADR-0015](ADR-0015-scenario-runner.md) | Partial | yes |
| 3 | Challenges follow the robot's body: walk over what it can step over, never round; a "too high" bar is a stop, not a fall | - | - | Yes | yes |
| 4 | One clearance model and an error budget per robot; drops are edges (suspected or confirmed); invalid depth is unknown, not a drop | - | [ADR-0014](ADR-0014-replay-logging.md) | Yes | yes |
| 5 | The navigator logs for replay: each depth frame paired with the nearest state, raw distances, statuses, trunk pitch, roll and pitch rate | - | [ADR-0014](ADR-0014-replay-logging.md) | Yes | yes |
| 6 | The robot does not segment rooms; the operator defines areas; the course closes at challenge 23 | - | - | Partial | yes |

## RFC-0009

[The RFC](../rfc/RFC-0009-miniview.md) · [its rows in full](inventory/RFC-0009.md)
status: Historic (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | One run format for every robot, one adapter per robot, with a scene builder that all views share | - | [ADR-0006](ADR-0006-run-identity.md), [ADR-0007](ADR-0007-run-file-format-2.md), [ADR-0013](ADR-0013-nxt-runs-in-format-2.md) | Yes | yes |
| 2 | One scene builder, two renderers, so the agent's pictures and the operator's page cannot disagree | - | [ADR-0003](ADR-0003-miniview-drawing-three-js.md) | Yes | yes |
| 3 | One API over one database, two pages, live from the start (SSE); this replaces "files in, files out, no server" | - | [ADR-0005](ADR-0005-miniview-api-live-from-the-start.md) | Yes | yes |
| 4 | Runs are stored as MCAP, with a derived SQLite index (the "storage of runs" decision) | [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md) | [ADR-0009](ADR-0009-index-and-lifecycle.md) | Yes | yes |
| 5 | Scenes are named, first-class things that runs refer to; a run with no known scene is shown as its data alone | - | [ADR-0006](ADR-0006-run-identity.md) | Yes | yes |
| 6 | The viewer is its own package that the robots depend on for adapters, and it depends on neither; Docker runs one image on loopback port 8070 | - | [ADR-0012](ADR-0012-docker-read-only-data.md) | Yes | yes |

## RFC-0010

[The RFC](../rfc/RFC-0010-run-store-v2.md) · [its rows in full](inventory/RFC-0010.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A run is `robot/scene/run` and says who it is | [ADR-0006](ADR-0006-run-identity.md) | - | Yes | - |
| 2 | The run file, format 2: one writer, a lock, flushed per tick, absolute time, segments, Foxglove shapes, nothing dropped, compacted at the end | [ADR-0007](ADR-0007-run-file-format-2.md) | - | Yes | - |
| 3 | Reading is validated and isolated: a bad run is "broken", never fatal; rewrites are detected | [ADR-0008](ADR-0008-reading-runs.md) | - | Yes | - |
| 4 | The index lives outside the data, is owned by the service, is read, and run states and a memory-bounded cache are defined | [ADR-0009](ADR-0009-index-and-lifecycle.md) | - | Yes | - |
| 5 | API version 2: windows with their own plans and maps, snapshots outside the lock, JSON errors, live by record with resume, gzip | [ADR-0010](ADR-0010-api-2.md) | - | Yes | yes |
| 6 | The page loads a run by window first, then by record; appends; follow is a mode | [ADR-0011](ADR-0011-loading-into-the-ui.md) | - | Yes | yes |
| 7 | Docker: the data is mounted read only, the index sits on its own volume, imports happen on the host | [ADR-0012](ADR-0012-docker-read-only-data.md) | - | Yes | - |
| 8 | Every review finding gets a fault test; no fixed sleeps; a perf check outside CI | - | [ADR-0008](ADR-0008-reading-runs.md) | Partial | - |

## RFC-0011

[The RFC](../rfc/RFC-0011-robot-models.md) · [its rows in full](inventory/RFC-0011.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A robot's body is a URDF plus STL meshes per robot, in `robots/<robot>/` | - | [ADR-0016](ADR-0016-joints-and-whole-truth-pose.md), [ADR-0017](ADR-0017-video-export.md) | Yes | yes |
| 2 | Descriptions are generated from the upstream model, never hand-edited (the NXT is the one hand-written approximation) | - | - | Yes | - |
| 3 | Link poses are derived on read and on export, not stored in the run; a run names its robot and the description's hash, and meshes are not copied into runs | - | [ADR-0016](ADR-0016-joints-and-whole-truth-pose.md) | Partial | - |
| 4 | One robot registry, `robots/<robot>/robot.json`; every run says which robot, sim or real, and from where | - | - | Partial | yes |
| 5 | The page's forward kinematics is JavaScript, kept equal to the Python one by tests | - | - | Yes | - |
| 6 | The Robot view is the first kind of the right panel's Explore tab, not a view mode | - | - | Yes | yes |

## RFC-0012

[The RFC](../rfc/RFC-0012-look-far.md) · [its rows in full](inventory/RFC-0012.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A look is triggered by what the map does not know and the next move needs, not by a timer | - | [ADR-0019](ADR-0019-semantic-map-records.md) | Partial | yes |
| 2 | Look before you step: the robot walks only over floor its depth sensor has seen | - | - | Partial | - |
| 3 | Rules for every look: only once the sensor is there; standing if it blinds the forward check; every look logged with a budget | - | - | Partial | - |
| 4 | Pace is a few named speeds chosen from the map ahead: cruise, caution, creep, stop and look | - | - | Yes | - |
| 5 | The policy code holds no numbers; each robot's calibration supplies them | - | - | Partial | yes |

## RFC-0013

[The RFC](../rfc/RFC-0013-robot-eye.md) · [its rows in full](inventory/RFC-0013.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Eye, Above and Watch are drawn from what a run already records; nothing new in the run files, and nothing is narrated | - | - | Yes | - |
| 2 | One 3D scene for live and replay, with layers and cameras (orbit, above, eye, chase) | - | [ADR-0003](ADR-0003-miniview-drawing-three-js.md), [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 3 | One URL per run: `/watch/<robot>/<scene>/<run>` and `.../latest`, which follows live | - | - | Yes | yes |
| 4 | The gap rule is one rule shared by the brain and the page, and the truth is drawn dashed | - | - | Partial | - |

## RFC-0014

[The RFC](../rfc/RFC-0014-mission-control.md) · [its rows in full](inventory/RFC-0014.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Mission Control is a new app, separate from the Observatory and from `nxt-web` | [ADR-0025](ADR-0025-three-surfaces.md) | - | Yes | yes |
| 2 | One HTTP JSON API with a live SSE stream that every client uses equally, versioned, written down in a CONTRACT.md | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0005](ADR-0005-miniview-api-live-from-the-start.md) | Yes | yes |
| 3 | The robot file is JSON with a VDA 5050 3.0.0 `factsheet` block using VDA's names verbatim, ours beside it; no VDA adapter | - | - | Yes | yes |
| 4 | Capabilities are data in the robot file, and the page and MCP tools offer only what is there; object and area goals need a navigator plus a recogniser or a site-localised robot | - | - | Yes | yes |
| 5 | One exclusive control lock per robot, a lease at the robot's own gate; nothing else may drive it | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 6 | STOP goes straight to the robot, is always accepted and latches; the deadman is the backstop | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 7 | An MCP agent may not fire; firing is irreversible and always the operator's explicit call | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 8 | Goals are the centre: a kind plus a validated schema, defined once and run anywhere, kept in a library of folders, with ad-hoc runs saved on request | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | [ADR-0015](ADR-0015-scenario-runner.md) | Yes | yes |
| 9 | Goal runs have outcomes: `not_found`, `done` and `stopped_by_guardrail` are distinct from `failed` and `refused`, with a per-kind `result` | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Yes | yes |
| 10 | One goal on several robots: `each` and `any` now, `split` later; chosen by capability, not by name | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Partial | - |
| 11 | Goals in words go through an independent, optional planner that returns data to be confirmed; a no-model phrase matcher handles the simple ones | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Yes | yes |
| 12 | Guardrails are first-class: three merged levels, a goal can add and never remove, checked in the navigator, a broken one ends the run `stopped_by_guardrail` | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | - |
| 13 | Real runs are simulator-first by default (added 2026-11-24) | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | - |
| 14 | Mission Control owns each site's stored semantic map; sites and areas replace "home" and "room", and nothing is hard-coded to a home | - | [ADR-0019](ADR-0019-semantic-map-records.md) | Yes | yes |
| 15 | Areas are the operator's alone; the robot never creates or suggests one; its object votes are an "area type guess" used as a check | - | - | Yes | yes |
| 16 | The navigator API is its own process (`duck-nav-server`) in JSON-RPC shape, and Mission Control reaches robots through adapters, one connection per robot | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 17 | Mission Control draws its own small 2D map and links to the Observatory's Watch for the deep view | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 18 | Mission Control's own state is SQLite; a goal run points at the Observatory run and does not store its record again | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md) | Yes | - |
| 19 | Access in v1 is the tailnet and one operator; per-client tokens come later and name who commanded | - | - | Yes | yes |
| 20 | Each app is a container image and they run together from one compose file; nothing is tied to a host | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0012](ADR-0012-docker-read-only-data.md) | Yes | yes |
| 21 | Licence MIT; Mission Control stays in this repository until a second program uses its API, then splits out | - | - | Yes | yes |

## RFC-0015

[The RFC](../rfc/RFC-0015-nav2-comparison.md) · [its rows in full](inventory/RFC-0015.md)
status: Parked

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | ROS 2 may run in a container as a comparison and learning tool; nothing of ours depends on it | - | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0018](ADR-0018-ros2-in-a-container-for-comparison.md) | Yes | yes |
| 2 | Both brains face the same tests, the same evaluator and scoreboard, and write the same format-2 run record through a `Brain` interface | - | [ADR-0018](ADR-0018-ros2-in-a-container-for-comparison.md) | No | - |
| 3 | Nav2's configuration is a closed list of adapted parameters, frozen by a functional gate, not tuned to win or lose | - | - | Partial | yes |
| 4 | A locomotion adapter, shared by both brains, applies the duck's calibration facts in a fixed order | - | - | Partial | - |
| 5 | Two depth sources: marking from obstacle returns, clearing from floor returns; drops are their own never-cleared layer | - | - | Partial | yes |
| 6 | The bridge runs at wall-clock pace and stamps ROS messages from the duck's monotonic `t_ns` | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |

## RFC-0016

[The RFC](../rfc/RFC-0016-objects-and-semantic-map.md) · [its rows in full](inventory/RFC-0016.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Everything in a room is an object; a landmark is a role (landmark value 0.7 or more), and kinds live in one data catalogue | - | [ADR-0019](ADR-0019-semantic-map-records.md) | Yes | yes |
| 2 | The semantic map is the object layer over the occupancy grid: association, confirmation, rooms by weighted votes | - | [ADR-0019](ADR-0019-semantic-map-records.md) | Yes | - |
| 3 | A recogniser feeds the map only through one `Detection` record (a kind, a disc relative to the duck, a height band, a range), with no name and no world coordinate | - | [ADR-0019](ADR-0019-semantic-map-records.md) | Yes | yes |
| 4 | The semantic cost layer in the planner is off by default | - | - | Unknown | - |
| 5 | A site is a named place of a kind with its own frame, and its semantic map is kept between runs; nothing is hard-coded to a home | - | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | Yes | yes |
| 6 | Rooms have a name, not an extent | - | - | Unknown | - |
| 7 | Forgetting: a confirmed object expected in view and not matched loses confidence; eight misses in a row mark it `gone`; operator-named objects are only flagged `missing` | - | - | Yes | - |
| 8 | Relocalisation: a large mapd fix is held, never taken by agreement alone; landmarks (and only landmarks) can accept a mapd loop closure | - | - | Partial | - |
| 9 | One frame for the grid, the belief and the navigator's memory: the memory moves rigidly with the belief's frame | - | - | Yes | - |

## RFC-0017

[The RFC](../rfc/RFC-0017-robot-access.md) · [its rows in full](inventory/RFC-0017.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | One gate process in front of each robot, a pass-through that every command of our clients must pass; it is the one door for our clients, not a security boundary on the duck | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 2 | The lease is bound to the connection, with no fencing token; it ends on release, disconnect, STOP, takeover or 10-30 s of silence by the gate's own clock | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 3 | STOP is accepted from any connection, always; it latches by ending the holder's lease; there is no flag to refuse it | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 4 | Peers cannot eject each other; only names on a per-robot takeover list may take a robot, and the takeover is recorded and announced | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | - |
| 5 | v1 is dev / home-lab mode: the tailnet is the trust; pairing, keys, TLS, roles and discovery are cut and wait for a second person's laptop | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | - |
| 6 | One client holding many robots acquires one lease per robot in the order of the robot ids and releases all on a failure | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Unknown | - |
| 7 | The gate protocol carries a number (`protocol: 1`); a client refuses a newer one and accepts a missing one as 0 with a warning | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 8 | "An MCP agent may not fire" is enforced by Mission Control, not the gate; an agent is Mission Control's client and cannot take over | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Unknown | - |

## RFC-0018

[The RFC](../rfc/RFC-0018-lab-projects-and-seams.md) · [its rows in full](inventory/RFC-0018.md)
status: Built

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The monorepo is restructured into `apps/`, `libs/` and `robots/`, each unit with its own `pyproject.toml` and `uv.lock`, path-sourced, with no split into repositories yet | - | - | Yes | yes |
| 2 | Package import rules between units are enforced by a boundary check that fails CI | - | - | Yes | yes |
| 3 | The run format is its own library (`runfile`), cut from the viewer; robots depend on it, never on the Observatory | - | [ADR-0007](ADR-0007-run-file-format-2.md) | Yes | yes |
| 4 | A contract changes only by adding; each carries a number; a reader accepts its own and earlier numbers and refuses a newer one | [ADR-0036](ADR-0036-one-register-of-seams.md) | [ADR-0007](ADR-0007-run-file-format-2.md), [ADR-0010](ADR-0010-api-2.md) | Yes | yes |
| 5 | The Observatory's robot adapters go to each robot, loaded by name; they stayed in `runfile` until RFC-0020's plugin loader | - | - | Partial | - |
| 6 | The Observatory rename keeps old runs and fixtures byte-for-byte readable: the MCAP topics, schema names, the signals proto and storage keys keep `miniview` until format 3 | - | [ADR-0003](ADR-0003-miniview-drawing-three-js.md), [ADR-0005](ADR-0005-miniview-api-live-from-the-start.md), [ADR-0019](ADR-0019-semantic-map-records.md) | Unknown | - |

## RFC-0019

[The RFC](../rfc/RFC-0019-anomaly-telemetry.md) · [its rows in full](inventory/RFC-0019.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | One anomaly record serves two sources (robot-tagged live, found by analysis after the run) and a third, the harness | - | [ADR-0014](ADR-0014-replay-logging.md) | Yes | yes |
| 2 | A found anomaly never writes back into the robot's run log; it lives beside the run in the Observatory's derived index and is rebuilt when a detector's version changes | - | [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md), [ADR-0009](ADR-0009-index-and-lifecycle.md) | Partial | - |
| 3 | A detector earns its place on the default track by staying quiet on clean runs; each carries a version and thresholds read from recordings | - | - | Yes | yes |
| 4 | Contact and fall are evaluator outcomes, not anomalies; an anomaly links to them through `related`; `where` carries both belief and truth, and truth is absent on a real robot | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | yes |
| 5 | The NXT and EV3 tag the gate's anomalies and their adapter's own from the first build; map- or pose-needing detectors "say so" instead of reporting nothing | - | - | Unknown | - |

## RFC-0020

[The RFC](../rfc/RFC-0020-robot-profiles-and-plugins.md) · [its rows in full](inventory/RFC-0020.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A robot brings two things, a profile (data) and capability plugins (code); the shared parts hold no robot's numbers | [ADR-0023](ADR-0023-the-layer-model.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 2 | One profile file per robot under `robots/<robot>/`, with a variant block per environment (`sim`, `real`) | [ADR-0023](ADR-0023-the-layer-model.md) | - | Yes | yes |
| 3 | Four capability plugin interfaces (locomotion, range sensing, localisation and map, looking); the shared navigator decides, plugins only answer | [ADR-0023](ADR-0023-the-layer-model.md) | - | Yes | yes |
| 4 | Plugins are Python classes named `name@version` in the profile and loaded by name; a process boundary comes later only if a robot needs one | [ADR-0023](ADR-0023-the-layer-model.md) | - | Yes | yes |
| 5 | Each run records the profile and plugin versions it ran with, and the views draw a robot from its profile, not from the duck's constants | [ADR-0023](ADR-0023-the-layer-model.md) | - | Partial | yes |

## RFC-0021

[The RFC](../rfc/RFC-0021-sim-host-and-payload.md) · [its rows in full](inventory/RFC-0021.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The simulator host is separated from the payload: a host file (`host.json`) names the robot's sockets, a reset and the truth; the payload gets sockets and a goal and nothing else | [ADR-0022](ADR-0022-the-truth-rule.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 2 | The truth never reaches the payload; the runner is the run's one writer, copying the payload's run into the official run with truth added | [ADR-0022](ADR-0022-the-truth-rule.md) | [ADR-0007](ADR-0007-run-file-format-2.md), [ADR-0015](ADR-0015-scenario-runner.md) | Yes | yes |
| 3 | The payload contract is one small newline-JSON-RPC contract that any navigator can implement, later unified with Mission Control's navigator API | [ADR-0027](ADR-0027-simulator-first.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 4 | A host file's `kind` names the simulator, and everything that knows a simulator lives behind that kind (reset, connections, a truth reader, a scene writer) | [ADR-0027](ADR-0027-simulator-first.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | yes |
| 5 | A host is set up by one idempotent script and checked by a read-only script, from Pollen's repositories at commits pinned in this repository; we distribute none of Pollen's code | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | yes |

## RFC-0022

[The RFC](../rfc/RFC-0022-platform-layout-and-names.md) · [its rows in full](inventory/RFC-0022.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Platform pieces live in libraries, not in the duck's package; a robot's package is imported by no platform piece | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 2 | The boundary check has two units: the runner may import libraries but never a robot's package, and the navigator imports neither the runner nor the simulator host | - | - | Yes | yes |
| 3 | A robot is found by name through a registration file, with a Python entry point as the fallback; the profile does not name code | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 4 | The platform's commands are `lab-*`, take the robot as an argument, and the old `duck-*` names live on as aliases for one release | - | - | Yes | yes |
| 5 | The navigator stays the duck's until a second robot runs it | [ADR-0023](ADR-0023-the-layer-model.md) | - | Partial | yes |
| 6 | Libraries stay pure: the gate proxy and the scene writer sit in the runner, not in `libs/gate` or `simhost` | - | - | Yes | yes |
| 7 | The apartment's scene files and the run keys name the robot, and stay the duck's | - | [ADR-0006](ADR-0006-run-identity.md) | Yes | yes |

## RFC-0023

[The RFC](../rfc/RFC-0023-the-views.md) · [its rows in full](inventory/RFC-0023.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Three surfaces, one job each: Mission Control operates, the Observatory explains, the operator's observability stack keeps the long term | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0012](ADR-0012-docker-read-only-data.md), [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 2 | The robot's page belongs to Mission Control, live and editable; the Observatory shows a run's robot as it was, read-only | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 3 | One body component, drawn from the robot's own 3D model and coloured by each joint's worst state; the run records what health needs | - | [ADR-0016](ADR-0016-joints-and-whole-truth-pose.md), [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Partial | yes |
| 4 | One alarm feed, in RFC-0019's shape, from every source, shown where the operator is | - | [ADR-0019](ADR-0019-semantic-map-records.md), [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 5 | Telemetry goes out by OpenTelemetry to the operator's own stack; the 20 Hz record stays in the run, only low-rate health goes to metrics | - | - | Yes | yes |
| 6 | Telemetry names in the stack follow the homelab contract: `namespace=robotics-lab`, one `service` per deployable, `environment` dev/prod; robot identity as attributes | - | [ADR-0010](ADR-0010-api-2.md) | Yes | yes |
| 7 | A machine's settings live in one installation file per machine; the robot's profile holds only the robot | - | - | Yes | yes |
| 8 | A setting change is a new, versioned, checksummed profile version that applies from the next run, never during one | - | - | Yes | yes |
| 9 | Calibration is a guided procedure; the navigator drives the motion, the runner adds the truth's reference, Mission Control keeps the meaning | - | - | Yes | yes |
| 10 | One navigator contract with one vocabulary of end states; Mission Control's adapter imports no robot's navigator or host library | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | yes |
| 11 | The runs over time: keep the data folder with a retention rule; an object store only when a second machine writes runs | - | [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md), [ADR-0009](ADR-0009-index-and-lifecycle.md), [ADR-0012](ADR-0012-docker-read-only-data.md) | No | - |

## RFC-0024

[The RFC](../rfc/RFC-0024-one-platform.md) · [its rows in full](inventory/RFC-0024.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | One web shell and library in front of two separate backends and one origin; Mission Control and the Observatory stay two processes | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 2 | One body component with a pose source: live from the state stream in Mission Control, recorded at the playhead in the Observatory | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | yes |
| 3 | The Observatory proxies Mission Control's API at `/control/`; Mission Control's process never fronts the run reader | [ADR-0025](ADR-0025-three-surfaces.md) | - | Yes | - |
| 4 | One rule for who may look: reads are open on the LAN and tailnet, every action needs Mission Control's token, STOP is always allowed | - | [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | Yes | - |
| 5 | Mission Control reads runs only through the Observatory's API, never the files; the container mounts no data | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0012](ADR-0012-docker-read-only-data.md) | Partial | - |
| 6 | The containers run on the host's network, loopback only, because the navigator is a TCP port | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0012](ADR-0012-docker-read-only-data.md) | Yes | yes |
| 7 | Phone: Mission Control in full plus the Observatory's watch page; the workbench says "open on a larger screen" | [ADR-0025](ADR-0025-three-surfaces.md) | [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) | No | - |

## RFC-0025

[The RFC](../rfc/RFC-0025-mvp1-to-mvp2.md) · [its rows in full](inventory/RFC-0025.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Two ways to join, both first-class, our own navigator first | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | Partial | - |
| 2 | The robot interface is ours: a written, versioned contract, one connector per robot | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | No | - |
| 3 | The connector owns the velocity path; "sole publisher" is a convention, narrowed and watched, not a guarantee | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | Partial | - |
| 4 | The deadman is a last-hop watchdog on the computer wired to the motor controller, in every placement | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | No | - |
| 5 | Where a robot's software runs is a per-robot setting: registration lists supported placements, installation picks one; the split first | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | No | - |
| 6 | The NXT gets our navigator and maps with mapd from a Pi-module depth camera; three robot shapes are held by the model | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | Partial | - |
| 7 | The Burger's mapper under our navigator is SLAM Toolbox, and the stack stays in containers behind the connector with pinned versions | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | [ADR-0018](ADR-0018-ros2-in-a-container-for-comparison.md) | No | yes |
| 8 | The contract join goes through a wrapper, and the navigator contract gains a goal heading (`yaw`) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | No | yes |
| 9 | Our navigator drives any robot: split `duck_lab.nav` into a robot-free core and per-robot plugins | [ADR-0023](ADR-0023-the-layer-model.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | yes |
| 10 | The Burger and the NXT declare no drop sensing; the drop memory and the head glance are gated on a capability | [ADR-0023](ADR-0023-the-layer-model.md) | - | Partial | - |
| 11 | A fifth plugin interface, the local controller, with `rules@1` the default; a learned controller never has the last word | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Yes | yes |
| 12 | A failing learned model brakes; the failure is recorded as an anomaly | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Yes | - |
| 13 | A learned model is named by its files and checksums, refused on mismatch, and is part of the run's identity | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Yes | yes |
| 14 | A run records the requested, adjusted and applied command per tick | [ADR-0023](ADR-0023-the-layer-model.md) | [ADR-0007](ADR-0007-run-file-format-2.md) | Partial | yes |
| 15 | The mapper is a declared binding in the profile, not SLAM Toolbox hard-coded in the connector | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | - |
| 16 | The drop-and-fall evaluating rules become per robot kind (kinematics-aware fall rule, a truth reader per host kind) | - | - | No | - |
| 17 | A simulator is a host kind, separate from the connector; the connector does not know it is in a simulator | [ADR-0027](ADR-0027-simulator-first.md) | - | Partial | - |
| 18 | The platform stays on wall time; inside the ROS graph `use_sim_time` is true and the connector is where the two clocks meet | [ADR-0027](ADR-0027-simulator-first.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | yes |
| 19 | A real-time factor below a threshold is the anomaly `rtf_low`, and the evaluator gives no verdict | [ADR-0027](ADR-0027-simulator-first.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | - |
| 20 | The clock epoch is first-class in the run: the pair (epoch, t_src), with a `clock_epoch` event and a `map_to_world` record per reset | [ADR-0027](ADR-0027-simulator-first.md) | [ADR-0007](ADR-0007-run-file-format-2.md), [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 21 | The reset is an ordered sequence the connector must prove, including the mapper's declared reset and a stale-epoch filter | [ADR-0027](ADR-0027-simulator-first.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 22 | The 2D scan is its own additive channel in the run, with points until step 8 and the range limits in the profile | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | - |
| 23 | Profile v2: required blocks shrink, per-kind blocks, a plugin set may be empty, every stored profile migrated, never read in two shapes | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | yes |
| 24 | Robots declare sensors, each host kind declares what it can simulate, and a profile asking for more is refused at start | [ADR-0023](ADR-0023-the-layer-model.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | yes |
| 25 | Image streams never enter `run.mcap`; each is a companion MCAP per stream with retention per run folder and per stream | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 26 | Depth is never recorded lossy; defaults are JPEG q80 for colour and lossless 16-bit PNG for depth | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 27 | Capture settings are declared in the profile and the camera's actual values are recorded per frame | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 28 | The recorded image stream is the camera's output before any pipeline; a pipeline is named, versioned, per consumer, recorded in the run and re-run on replay | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 29 | Mission Control shows each camera's captured, recorded and processed summary before a run, and the run's start record keeps it | - | - | No | - |
| 30 | `scene.json` is the source; each host kind writes its own format; Gazebo's world is not canonical; goals first, courses later | [ADR-0027](ADR-0027-simulator-first.md) | - | Partial | - |
| 31 | MVP 2's scope and its end: the simulated Burger first, the real Burger after an operator-run safety review checked by an independent reviewer agent | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 32 | Photogrammetry is a separate project connected by a file contract and a command line; this RFC fixes only the capture-set handoff and what comes back | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 33 | The gap-list handoff: the tool advises, our planner owns goals; a `capture_view` goal kind, a minted frame identity per map | - | - | No | - |
| 34 | The words: connector, interface join, contract join, mapper, companion streams, model job, wrapper; and "driver" keeps its lease meaning | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | Partial | yes |
| 35 | The navigation stack has six layers, the same for every robot; each robot fills them with plugins from a provider; the profile's `plugins` block becomes `layers` | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | - |
| 36 | Planning and behaviour is one layer with no per-robot plugin; looking belongs to sensing; recognising objects is a capability, not a layer | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | - |
| 37 | Safety is cross-cutting, declared entry by entry with a position and a provider; the lab's truth guardrails are the evaluator's alone | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 38 | Every tick's decider is derived from the existing records, and under the contract join from the robot stack's own signals where possible | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | - |
| 39 | A system is a robot and its layers' plugins; what transfers between robots is the method of building a plugin, not the plugin | [ADR-0023](ADR-0023-the-layer-model.md) | - | Partial | - |
| 40 | A learned plugin declares its layer and its robot, and a mismatch is refused; a model without a declaration loads when its sidecar supplies one | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |
| 41 | The navigator's `hello` reports the layers, and Mission Control shows each robot's layers, providers, health and hand-over shares | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | - |
| 42 | The words layer, plugin, provider replace slot and module | [ADR-0023](ADR-0023-the-layer-model.md) | - | No | - |

## RFC-0028

[The RFC](../rfc/RFC-0028-host-kind-contract.md) · [its rows in full](inventory/RFC-0028.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The host kind answers everything the runner asks of a simulator | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | - |
| 2 | Nothing outside simhost reads a kind's fields, and a boundary check enforces it | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | - |
| 3 | A contact source says what it is: its name and its time resolution go into the result | - | [ADR-0029](ADR-0029-contact-and-proximity.md) | Yes | - |
| 4 | The simulated camera reads the pose from the kind's truth, not the duck's body server | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | - |
| 5 | A test-only third kind exercises the contract in the runner's tests | - | - | Yes | - |
| 6 | The duck's probes may use the duck's kind directly | - | - | n/a | - |
| 7 | The kind's world writer takes the scene it needs, read by shape, and an output folder | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | RFC-0028 §6 q1 amended |
| 8 | A kind gives physics-step contacts before its runs count toward a milestone | - | [ADR-0029](ADR-0029-contact-and-proximity.md) | No | - |
| 9 | Gazebo's reset and its clock epoch are designed in the Gazebo kind's own step | [ADR-0027](ADR-0027-simulator-first.md) | - | n/a | - |
| 10 | Gazebo is not made to look like Pollen's body server | [ADR-0027](ADR-0027-simulator-first.md) | - | n/a | - |

## RFC-0030

[The RFC](../rfc/RFC-0030-missions.md) · [its rows in full](inventory/RFC-0030.md)
status: Accepted (set 2026-12-08)

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Planning lives in a stdlib-only library `libs/missions` that imports nothing of the lab; the build enforces the wall | - | - | Yes | - |
| 2 | Config (robot files, profiles, sites, goal library) stays in Mission Control; the planner gets a snapshot as arguments | - | - | Yes | - |
| 3 | `guardrails.merge` moves with `_LIMITS` unchanged; a plan can only add guardrails, folded into each step's `must_not`; no fourth level | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Partial | - |
| 4 | The library raises its own `PlanError(code, message)` with no HTTP status; Mission Control maps it at one seam | - | - | Yes | - |
| 5 | Mission Control and the planner meet at one versioned plan document with a full-digest checksum, provenance and a site stamp | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 6 | Step outcomes: `cancelled` and `interrupted` end the mission `stopped` and never replan; failure ends follow `on_failure` | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 7 | `sim_first` stays per goal; a replanned step is a new goal version and is refused on a real robot until rehearsed | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | [ADR-0027](ADR-0027-simulator-first.md) | Yes | - |
| 8 | Plan state machine and approval live in Mission Control; an approval is a record made only by a named token identity, and auto mode needs tokens on | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 9 | Mission records (plans, reviews, approvals, decisions) live in Mission Control's store, not in the run file; the run gets only additive `goal_run` keys and one `why` event | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | [ADR-0007](ADR-0007-run-file-format-2.md) | No | - |
| 10 | The platform has two modes, manual and auto; manual stays first-class and both end in Mission Control starting a run | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Partial | - |
| 11 | Auto mode is plan, review, then execute one step at a time; a changed plan always goes back through review | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 12 | Replans happen at step boundaries on defined triggers; the loop proposes, Mission Control executes | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 13 | STOP and STOP ALL win outside the loop, and a mission stop latch in Mission Control blocks any further step; only a new mission clears it | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 14 | Three approval modes per mission; mode 3 (autonomous within a budget) is refused in code unless target and every bound robot are the simulator; default is confirm each step | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 15 | A mission has hard budgets it cannot extend itself; an LLM auto mission needs a per-mission cost ceiling in `planner.json`; the LLM planner is optional and off by default | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | Partial | - |
| 16 | The auto loop first runs in Mission Control's process as a runner thread that holds no lease; thread failure and restart end the mission `failed` | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | No | - |
| 17 | Planning becomes its own process only when a named trigger fires, and then Mission Control stays the only starter of runs; the planner never holds the lease | [ADR-0026](ADR-0026-goals-are-the-unit-of-operation.md) | - | n/a | - |
| 18 | RFC-0030 stands on its own and uses "mission" for a plan run, distinct from RFC-0005's flotilla case; the flotilla relation is deferred | - | - | n/a | - |

## RFC-0031

[The RFC](../rfc/RFC-0031-learning-in-the-lab.md) · [its rows in full](inventory/RFC-0031.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Learning is added by extending Mission Control and the Observatory (option A), not as a third app or an adopted MLflow; the Lab Bench is deferred with named triggers | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |
| 2 | The first version is a request ledger plus an artefact import, not a trainer adapter; training is not a goal kind and has its own table and states | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | yes |
| 3 | Data path and no registry store: Mission Control holds operational rows, the Observatory imports artefacts as files, the model record is derived, and no data has two writers | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | [ADR-0004](ADR-0004-runs-in-mcap-with-derived-index.md), [ADR-0012](ADR-0012-docker-read-only-data.md) | No | - |
| 4 | A model is keyed by its files and checksums, and replay and eval runs join by the build identity without the seed | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | [ADR-0006](ADR-0006-run-identity.md) | Partial | yes |
| 5 | `libs/learning` is a stdlib-only library named `learning`, with the record named "model" and the view "Learning" | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |
| 6 | Eval runs outside Mission Control (the skill and `robotics-evals`); the eval spec is a document; a Mission Control runner is deferred to a separate process after three manual batches | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Partial | - |
| 7 | Promotion of a model is a Mission Control record, operator only, by a named token identity, with tokens on; the MCP may not switch a version that changes `plugins.local_controller` | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | yes |
| 8 | The promotion rule: the learned arm must beat the rules on `success` on a harder frozen set `avoidance_v2` and not regress on `avoidance_v1` (30 of 30, 0 collisions); sets are pre-registered and frozen | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Partial | - |
| 9 | A learned controller is simulator only until R8, and the refusal is a rule in the profile save path | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Partial | yes |
| 10 | STOP does not reach the trainer, and the UI shows no STOP control on a training request | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | n/a | - |
| 11 | Nothing in the platform touches the DGX: the homelab session runs swaps; a training request is valid only if it ends, with the swap back, before the nightly window | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Partial | - |
| 12 | GPU budget approval: each window by the operator first, then a training plan approved once with a GPU-hours budget after three windows without a manual correction | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |
| 13 | Scope and placement: the read-only Learning slice runs beside MVP 2 and starts when M2a and M2b are recorded; the request form and any adapter come after MVP 2; the first UI unit is the training run | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |

## RFC-0032

[The RFC](../rfc/RFC-0032-robot-abilities.md) · [its rows in full](inventory/RFC-0032.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | Generic first, specialised in the adapter: each ability has one shape in Mission Control's contract, a robot that lacks one leaves it out, and the page offers only what is there | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | yes |
| 2 | Everything that makes a robot do something passes the gate; actions are one concept (VDA 5050's vocabulary plus our `irreversible` flag) run through `POST /robots/{id}/actions/{actionType}` | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | - |
| 3 | The NXT's `fire` moves under Mission Control as an irreversible effector action; the MCP server keeps "no fire" | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | No | - |
| 4 | Control source: a goal run stops when the robot is not driven by us or its own autonomy is on, and the page shows "driven by" | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | - |
| 5 | Facts: a read-only record of what the robot is and runs goes into the run's build identity, including the simulator's body and actuator model | [ADR-0023](ADR-0023-the-layer-model.md) | [ADR-0007](ADR-0007-run-file-format-2.md) | Partial | yes |
| 6 | Artefacts and slots: what implements a behaviour is one generic record; ours (`learned@<sha8>`) is an artefact too | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | yes |
| 7 | An artefact may run only after a four-step approval: contract check, simulator rehearsal, frozen-set scoring, the operator's signature | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |
| 8 | Measured, not declared; read before write; no code of ours on the robot | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Unknown | yes |
| 9 | A robot's lifetime record is one read-only timeline assembled from what we already keep plus the robot's own report | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | No | - |

## RFC-0033

[The RFC](../rfc/RFC-0033-seams-and-standards.md) · [its rows in full](inventory/RFC-0033.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A register of the seams: each has an owner, a version, one machine-readable shape and a test that runs both sides | [ADR-0036](ADR-0036-one-register-of-seams.md) | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | - |
| 2 | JSON-RPC 2.0, one object per line, on every socket between our parts; HTTP only where a browser is the client; records in MCAP run format 2; names after ADR-0001 | [ADR-0036](ADR-0036-one-register-of-seams.md) | [ADR-0001](ADR-0001-ros-aligned-foxglove.md), [ADR-0007](ADR-0007-run-file-format-2.md), [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | - |
| 3 | One error table: -32700 parse (id null), -32600 invalid, -32601 unknown method, -32603 an exception, -32000 a server's refusal with data; the request's id in every reply | [ADR-0036](ADR-0036-one-register-of-seams.md) | - | Yes | - |
| 4 | Every socket answers `hello` with its name, version and the number of the contract it speaks (`protocol` for the gate, `contract` for a navigator) | [ADR-0036](ADR-0036-one-register-of-seams.md) | - | Partial | - |
| 5 | Versions: a minor adds only; a reader accepts its major and refuses another; every seam carries a number | [ADR-0036](ADR-0036-one-register-of-seams.md) | - | Partial | - |
| 6 | A JSON Schema per method, kept by the seam's owner, the navigator API first; a seam's test runs the real client against the real server | [ADR-0036](ADR-0036-one-register-of-seams.md) | - | Partial | - |
| 7 | One vocabulary: the goal kinds and guardrail names in `runfile.navcontract`; `missions` keeps standard-library copies held equal by a test | [ADR-0036](ADR-0036-one-register-of-seams.md) | - | Yes | - |
| 8 | The host kind contract (RFC-0028): the scene writer and the contact source behind the kind, before Gazebo | [ADR-0027](ADR-0027-simulator-first.md) | - | Yes | - |
| 9 | The model check: a model's expected sha256 is written in the profile's layer entry, and loading refuses a mismatch or another robot's or layer's model | [ADR-0028](ADR-0028-the-learning-lifecycle.md) | - | Yes | - |
| 10 | The NXT reaches Mission Control over JSON-RPC in the gate protocol; nxt-web's HTTP stays for its own page | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | - | Yes | - |
| 11 | The gate's open (read) methods come from the robot's profile, not from the gate's code | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | - | Yes | - |
| 12 | The two SE2 implementations stay; the three RPC clients become one in runfile after the host kind contract | [ADR-0036](ADR-0036-one-register-of-seams.md) | - | Yes | RFC-0028 §4 step 6 amended |

## RFC-0034

[The RFC](../rfc/RFC-0034-onboarding-a-robot.md) · [its rows in full](inventory/RFC-0034.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The measured terms live in `error_budget.terms`, one record shape per term (value, stat, n, procedure, measured, why); the 14 derived margins stay | - | [ADR-0030](ADR-0030-scenes-from-the-error-budget.md), [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Yes | - |
| 2 | Terms are named after the statistic computed: `plan_loss_m`, `normal_error_m`, `cross_track_m` measured; `map_discretization_m` and `rotation_drift_m` not yet | - | [ADR-0030](ADR-0030-scenes-from-the-error-budget.md), [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |
| 3 | The floor `min_passage_width_m` is derived (twice the reach plus the plan loss, 0.46 m) and becomes measured only when a sweep finds a failing gap | - | [ADR-0030](ADR-0030-scenes-from-the-error-budget.md), [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |
| 4 | A profile file is read in one version only; a stored version-1 block is converted once, with no migration code | - | [ADR-0034](ADR-0034-one-version-of-each-file-format.md) | Yes | yes |
| 5 | Two kinds of procedure: calibration motions (one scripted motion, one number) and characterization tests (a batch of runs, an analysis, one term) | - | [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |
| 6 | The commissioning ladder: body, odometry scale, rotation drift, sensor mount, map discretization, plan loss and localization error, cross-track error, traversability | - | [ADR-0030](ADR-0030-scenes-from-the-error-budget.md), [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |
| 7 | Two rounds: the ladder runs in the simulator into `variants.sim`, then on the physical robot into `variants.real` | - | [ADR-0027](ADR-0027-simulator-first.md), [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |
| 8 | A term is re-measured when what it depends on changes; each term's `measured` names the commit it ran at | - | [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |
| 9 | The scene generator reads the floor from the profile and challenges 29 to 31 are drawn from it | - | [ADR-0030](ADR-0030-scenes-from-the-error-budget.md), [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Yes | - |
| 10 | A kept value goes to the committed `profile.json` for the simulator; the physical robot's store, and its reference for steps 3 to 8, stay open | - | [ADR-0037](ADR-0037-onboarding-writes-the-error-budget.md) | Partial | - |

## RFC-0035

[The RFC](../rfc/RFC-0035-odometry-play.md) · [its rows in full](inventory/RFC-0035.md)
status: Accepted in part

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The odometry's length error (10 to 15 percent long, from the joints' play) is corrected where it starts, in robotd, not downstream in the navigator | - | - | Yes | - |
| 2 | A2 first (the play taken from the loaded side), A1 as the fallback; A2 was tried and cannot be built from what robotd has in the simulator | - | - | No | yes |
| 3 | A1: robotd scales its odometry by the commanded speed, from a table, before mapd builds from it | - | - | Yes | - |
| 4 | The fix is our patch to robotd, applied by `scripts/host-setup`; for Pollen only a draft, sent on the operator's explicit approval | - | - | Partial | - |
| 5 | The navigator's after-the-fact odometry scale goes (`odometry.scale` 1.0, no `by_speed`) | - | - | Yes | - |
| 6 | E: the grid each plan used is logged at a refusal, so every refusal can be replayed | - | - | Unknown | - |
| 7 | The A/B of A1 on challenges 24 and 28 runs on the operator's word | - | - | Yes | - |
| 8 | Challenge 24's narrow doors stay as the stretch set; challenge 29 draws a wider door from the same seed; A1 is measured on challenges 29 to 31 | - | [ADR-0030](ADR-0030-scenes-from-the-error-budget.md) | Yes | - |
| 9 | `--nav-fix detour` stays off by default until measured on challenges 29 to 31 overnight, its rule fixed before the data | - | - | Partial | - |

## RFC-0036

[The RFC](../rfc/RFC-0036-multi-robot.md) · [its rows in full](inventory/RFC-0036.md)
status: Proposed

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The EV3 runs ev3dev from a microSD card (the LEGO firmware stays untouched); not Pybricks, not LEGO's Bluetooth direct commands | - | - | Partial | - |
| 2 | The EV3's gate is a stdlib-only Python 3.5 program speaking the NXT's JSON-RPC protocol; Mission Control gets an `ev3` adapter on the NXT adapter's shape | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Yes | - |
| 3 | The EV3's safety is the NXT's: a 0.6 s deadman and the stop under 15 cm on the brick | - | - | Yes | - |
| 4 | The TurtleBot 3 follows RFC-0025 and ADR-0020: our navigator drives it first through a ROS 2 connector, Nav2 later | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 5 | A host-side navigator gives the NXT and the EV3 goals; it comes last | - | [ADR-0031](ADR-0031-generalise-at-three-cases.md) | No | yes |
| 6 | A fleet map: every robot of a site on one map, with its pose, goal and path | - | - | Partial | - |
| 7 | A shared site frame: a placed start or a known dock per robot | - | - | Partial | - |
| 8 | `share` (a goal divided among robots) and an area or corridor reservation | - | - | No | - |
| 9 | Operations: a thread per robot, STOP ALL within 3 s, `allow_real_runs` per robot | - | [ADR-0024](ADR-0024-who-can-stop-or-act.md) | Yes | - |
| 10 | The NXT's Pi module carries a depth sensor and maps with mapd (the operator, 2026-11-24, as RFC-0025 question 16) | - | - | No | yes |

## RFC-0037

[The RFC](../rfc/RFC-0037-lego-in-mujoco.md) · [its rows in full](inventory/RFC-0037.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | The LEGO robots get MuJoCo models in two levels: level 1 a working model, level 2 Pollen's level with each term from a measurement | - | [ADR-0027](ADR-0027-simulator-first.md) | Partial | - |
| 2 | The MuJoCo model is generated from LDraw by `from_ldraw.py` (an MJCF output), so any LEGO model with a `kinematics.json` becomes a MuJoCo robot | - | [ADR-0031](ADR-0031-generalise-at-three-cases.md) | Yes | - |
| 3 | MuJoCo is an optional extra of nxt-web, pinned at the Makefile's `MUJOCO_VERSION`; the Pi never installs it | - | - | Yes | - |
| 4 | A MuJoCo world with the 2D world's interface, so `SimRobot` runs either: `--engine mujoco`, the default stays `kinematic` | - | - | Yes | - |
| 5 | A host kind `nxt-mujoco-sim` beside `nxt-kinematic-sim`, the engine named in the kind and recorded in the run | - | [ADR-0027](ADR-0027-simulator-first.md) | Yes | - |
| 6 | The two engines are compared on the same scripted drives; a script writes the table; nothing decides which is right, only the brick can | - | - | Partial | - |
| 7 | Level 2, one term at a time, each changing the model only with its measurement beside it | - | - | No | - |
| 8 | The EV3 model is the two-wheel base of MOC-155950 with an ultrasonic in front and a gyro behind, not the Track3r | - | - | Yes | - |
| 9 | Rejected: the LEGO robot inside Pollen's duck world, and two simulators side by side | - | - | n/a | - |

## RFC-0038

[The RFC](../rfc/RFC-0038-navigator-for-any-robot.md) · [its rows in full](inventory/RFC-0038.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | D1: split the navigator before profile v2, on today's `plugins` block | - | [ADR-0031](ADR-0031-generalise-at-three-cases.md) | Partial | - |
| 2 | D2: the LEGO robots get no map from a sensor in this RFC; mapd for them moves to the Pi module | - | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | Partial | yes |
| 3 | D3: a connector in front of each LEGO gate speaks the core's minimum, the navigator does not learn TCP | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | Partial | - |
| 4 | D4: the core is a library, `libs/navcore` | - | - | Yes | - |
| 5 | D5: the LEGO range plugin is the ultrasonic, `range1d@1`, first; a simulated 8x8 later | - | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | Yes | yes |
| 6 | D6: the clock and epoch keys of RFC-0025 3.6 are in the LEGO states now | - | - | Yes | - |
| 7 | D7: steps 0 to 10 for the NXT; the EV3 at step 11 once its MuJoCo run exists | - | [ADR-0031](ADR-0031-generalise-at-three-cases.md) | Partial | yes |
| 8 | D8: plugins are named for the capability and the robot-neutral ones live in `navcore.plugins`; a robot's folder keeps only what exists for it | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 9 | D9: the map is the core's, from a map source (a prior map, a site's map, a live map, the scene in a known-map mode); localisation only places the robot on it | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 10 | D10: a capability is present when a sensor feeds it and inert when none does; the navigator reads only the profile blocks a robot has | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 11 | D11: a library of locations, each holding its maps in the format they came in, converted to the core's grid by the map source | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 12 | D12: a location is RFC-0016's site, extended with its maps and a library view; no second store (the operator, 2026-12-08) | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 13 | D13: the navigator writes a LEGO goal run; nxt-web's recorder stays for driving by hand (the operator, 2026-12-08) | - | - | No | - |
| 14 | D14: the keys any robot needs are required in every profile, the NXT's and EV3's with assumed numbers marked `measured: "assumed"`; a capability's keys are read only through its plugin (step 6d's four parts) | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 15 | D15: rows 6c, 9b and 9c (the server, `Explorer` and payload in the core; the NXT host's sockets; a neutral `RunWriter`) come before step 10 | - | - | No | - |
| 16 | D16: the order is 6c, 6d, 6e (= RFC-0040's S0), 6m, 7a, 7, 9b, 9c, RFC-0040 S1 and S2, 10, S3 to S6, 11, 8 | - | - | n/a | - |
| 17 | D17: Pillow and the USD reader are a `runfile[maps]` extra for Mission Control only; lazy imports; the PGM+YAML reader is standard library; a test fails if PIL or pxr loads in navcore's venv | - | - | No | - |
| 18 | D18: `goal.start`'s `map` is `{path, sha256, source, anchor}` and the navigator's prior map is `PriorMap(path, anchor)` | - | - | No | - |
| 19 | D19: step 10 is proved on the scene mode or a prior map; the free box is refused where the host's scene has hazards the robot cannot sense | - | - | No | - |
| 20 | D20: ADR-0031 condition 1 is not met on sensing, localisation and locomotion (the NXT and EV3 share one plugin set); the Burger is the third case, counted when recorded | - | [ADR-0031](ADR-0031-generalise-at-three-cases.md) | n/a | yes |
| 21 | D21: the calibration row's `tof` key is the duck's, written by the duck's kit; a neutral `sensor` key only when a kit gives one | - | - | No | - |

## RFC-0039

[The RFC](../rfc/RFC-0039-lego-sensor-kits.md) · [its rows in full](inventory/RFC-0039.md)
status: Proposed

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A robot is a body plus a mount kit, a small file per sensor set placing sensors on the body | - | - | No | - |
| 2 | Each sensor has its MuJoCo form and its navigator plugin: the 8x8 with `tof8x8@1` and mapd, the cameras as a virtual 8x8 or a scan, the RPLIDAR C1 as a 2D scan with SLAM Toolbox | - | - | No | - |
| 3 | One camera adapter, one settings file per camera; a simulated camera produces exactly the messages its real driver does | - | [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md) | No | - |
| 4 | The IMU is a BNO085 in UART-RVC mode on the Pi; the quaternion is computed from heading, pitch and roll | - | - | No | - |
| 5 | The iPhone 15 Pro is truth for real runs (ARKit pose) and a scanner for the apartment as a MuJoCo scene | - | - | No | - |
| 6 | A characterisation session records both cameras beside the lidar before any noise model is fitted | - | - | No | - |
| 7 | A LEGO sensor deck carries the Pi, bank and sensors, modelled in MuJoCo before it is built | - | - | No | - |
| 8 | The first map source on the LEGO and Pi robots is the RPLIDAR C1 with SLAM Toolbox, the 8x8 with mapd second (the operator, 2026-12-08) | - | - | No | - |
| 9 | The RFC is built after RFC-0038 step 10 (the operator, 2026-12-08) | - | - | n/a | - |

## RFC-0040

[The RFC](../rfc/RFC-0040-locations-and-prior-maps.md) · [its rows in full](inventory/RFC-0040.md)
status: Accepted

| Row | Decision | Architecture ADR | Other ADRs | Built | Changed |
| --- | --- | --- | --- | --- | --- |
| 1 | A location is a site, extended with its maps and a library view; one concept, no second store | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | - |
| 2 | Q1: many maps per site, one default | - | - | No | - |
| 3 | A run names its site, a map and a map mode (`live`, `prior`, `scene`); `goal.start` carries `map {path, sha256, source, anchor}`; the run records it | - | - | No | yes |
| 4 | A map is stored as PGM+YAML in the site frame, the original kept, each format converted at import | - | [ADR-0034](ADR-0034-one-version-of-each-file-format.md) | No | - |
| 5 | Q2: a floor plan's free space by flood fill from a point the operator marks | - | - | No | - |
| 6 | Q3: drops are in the map in the scene mode (the operator, against the recommendation) | - | - | No | - |
| 7 | Q4: USDZ now beside OBJ and PLY; a USD reader approved (the operator, against the recommendation), in the `runfile[maps]` extra | - | - | No | yes |
| 8 | Q5: Pillow reads floor plan images on the server, approved (the operator, against the recommendation), in the `runfile[maps]` extra | - | - | No | yes |
| 9 | Q6: a revisit's saved map is a new map, the default by the operator's click | - | - | No | - |
| 10 | Q7: the converters live in `runfile`; the heavy readers in a `runfile[maps]` extra for Mission Control only, with a test that PIL and pxr never load in navcore's venv | - | - | No | yes |
| 11 | Q8: the older folder store (`worldmodel.site.Site`, `duck-site`) is retired in its own change | - | [ADR-0034](ADR-0034-one-version-of-each-file-format.md) | No | - |
| 12 | Q9: a site's `kind` is optional, default `"place"` | - | - | No | - |
| 13 | Q10: a robot with no map plans on an all-free box (`free_box@1`), not refused (the operator, against the recommendation) | - | - | No | yes |
| 14 | The `MapSource` Protocol in `navcore.interfaces`, `PriorMap(path, anchor)`, `LiveMap(localisation)`; `Localisation.grid` optional | [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) | - | No | yes |
| 15 | Prior plus live is not in v1; discovery goals are refused on a prior map | - | - | No | - |
| 16 | The scene as a map is a named mode with four conditions; the runner converts; a boundary test keeps `runfile.scenefile` out of `navcore` | - | [ADR-0022](ADR-0022-the-truth-rule.md) | No | - |
| 17 | `goal.start`'s `map` carries `anchor`; `PriorMap(path, anchor)` (the advisor's answer 5, RFC-0038 D18) | - | - | No | - |
| 18 | The free box is refused where the host's scene has hazards the robot cannot sense; step 10 is proved on the scene mode or a prior map (RFC-0038 D19) | - | - | No | - |
| 19 | S0 is RFC-0038's 6e and goes before 6m and 7a (RFC-0038 D16) | - | - | No | - |
