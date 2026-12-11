# The contract — runs (format 2), the API (version 2) and the pages (RFC-0010)

The Observatory (named miniview until RFC-0018's restructure): its command is `observatory`,
and `miniview` still runs it for one release. What the files and the pages call `miniview`
stays as it is: the MCAP topics (`/miniview/*`), schema names and profile, `window.miniview`.
The variables are `OBSERVATORY_*`; the `MINIVIEW_*` names of before the rename are read when the
new one is not set (the new one wins when both are).

Generalising across robots (a 3D pose, a world that plugs in, detectors that declare what they
need) follows ADR-0031: an abstraction is built when three different cases have recorded runs. The
ledger of what is in hand and what is still needed is `docs/wip/PLATFORM-ROADMAP.md`.

`observatory serve` (or `make observatory-up`, in Docker) serves the pages and the API over the
lab's data folder (`--data`, else `OBSERVATORY_DATA`, else the installation file's `data`,
`runfile.installation`; no machine's path in the code, the workstation's `/work/robotics-lab/data`
is the default of the compose file and the Makefile only). The service's own index is at
`OBSERVATORY_INDEX`, else the installation file's `index` (no built-in default: naming neither is an
error saying where to name it), outside the data. The loaded-run cache is bounded by
`OBSERVATORY_CACHE_MB` (default 1024). Units SI (metres,
radians, seconds). Frames: **world** (the scene's, where truth is) and **map** (the robot's own). A
pose
is `[x, y, yaw]`.

## Runs on disk — format 2 (ADR-0006, ADR-0007)

```text
data/scenes/<scene>/scene.json
data/runs/<robot>/<scene>/<run>/run.live.mcap + writer.lock     while written
data/runs/<robot>/<scene>/<run>/run.mcap                        when done (zstd chunks, indexes, summary)
data/runs/<robot>/<scene>/<run>/source/                         an import's original log (ticks.jsonl, ...)
```

- **The key** of a run is its place, `robot/scene/run`; each part is lower case letters, digits, `-`
  and `_`.
- **The first message is `/miniview/run`**: `{format: 2, key, uuid, robot: {name, radius, height},
  scene, kind,
  started_at_ns, started_at_source ("writer", "file_mtime", "importer_clock", "given"), writer:
  {program, version},
  source?: {name, sha256}, signals?, odometry?, no_pose?, goal_run?}`. A run whose record disagrees
  with its folder is broken. `signals` declares a robot's named values (ADR-0013): `[{name, kind:
  "number" | "text", unit?}]`; `odometry` how a pose was computed (`{sprocket_diameter_m,
  track_width_m, left, right, invert_left, invert_right, source}`), `no_pose` why there is none ("no
  wheel geometry ..."). `goal_run` (RFC-0014 §3.11 item 4, question 20) says which goal run of
  Mission Control wrote the run: `{id (integer), name, kind?, robot?, site?}`; it is written when
  the run starts and is part of the run record, so `GET /api/v1/runs/<key>` returns it and a page
  can say "goal run 42, go_to_object fridge". A run with none was not made for a goal run.
  `build` (additive; the runner's, from `runfile.build`) is the run's build identity, one string and
  its parts: `{id, brain, ctrl, walker, sim, tof, seed, dirty}`, where `id` is
  `brain@<robotics-lab commit 12>[-dirty]+ctrl@<local controller, rules@1>+walker@<8 of the walking
  policy's sha256, or unknown>+sim@<simulator commit 8, or real>+tof@<impairment preset, or off>-s<seed>`
  and each other field is the part as the string writes it (`dirty` a boolean: a tracked file differed
  from the commit; an untracked one does not count). It is read at the run's start; a dirty tree is
  recorded, not refused. A part that could not be read is `unknown`, never a guess. A run written
  before it has no `build`, and every reader treats it as absent.
- **Time**: `log_time = started_at_ns + t` (UTC nanoseconds; `t` is the run's time and only grows);
  `publish_time` is the source's own clock (each tick also keeps `t_src`).
- **Writer**: one, with `writer.lock` (`{pid, host, started_at_ns}`) created exclusively; it refuses
  a run that exists.
  Every record is flushed when it is written; a crash loses at most the tick being written. At the
  end: `end`
  (`{verdict}`; a runner's run adds `truth_copy`,
  `{ticks, paired, unpaired, after_truth, max_gap_ms, max_gap_t}`, how well its truth was paired
  with its ticks: `unpaired` the ticks the truth missed while it ran, `after_truth` those after its
  last sample (the navigator's last tick, as it is closed after the verdict), `max_gap_t` the run's
  time of the widest gap, null when none was wider than 0, ADR-0033), then `run.mcap`, then the
  live file and the lock are
  removed. `observatory repair <key>` closes a dead
  writer's run with the verdict `stopped`.
- **Messages**: the Foxglove channels (`/belief/pose`, `/truth/pose`, `/depth`, `/depth/raw`,
  `/depth/status`, `/tf`, `/map`) are
  protobuf with a
  `FileDescriptorSet` schema (the `foxglove-schemas-protobuf` package); ours (`miniview.*`) are JSON
  with JSON schemas.
  Foxglove's published JSON schemas stay copied in `libs/runfile/src/runfile/schemas/` as the
  reference tests check against.
  **The tick protocol** (the recorder enforces it, the reader checks it): (1) a tick's first message
  is
  `/belief/pose`; (2) then at most one each of `/truth/pose`, `/depth`, `/miniview/command`,
  `/miniview/tilt`, in that order; (3) its last message is `/miniview/tick_extra`; (4) nothing else
  between the first and the last; (5) a world is `/map` then `/miniview/memory`; (6) one flush per
  tick; (7) **a signals tick** (ADR-0013) is the robot's `/<robot>/signals` message, then
  `/miniview/tick_extra`, nothing between: a tick of named values with no pose
  (`begin_signals(t, values)`, `end_tick()`, or `add(t, "signals", {"values": {...}})`). A tick
  another message interrupts is dropped and counted as a reject. Frames: `/belief/pose`,
  `/depth`, `/map` in `map`; `/truth/pose` in `world`; `/tf` is `world` <- `map` (parent `world`,
  child `map`). The recorder: `begin_tick`, `tick_truth`, `tick_depth`, `tick_command`, `tick_tilt`,
  `end_tick`, or `add(t, "tick", ...)`. **Clocks:** `t` only grows; `t_src` is the source's own clock
  (monotonic or wall, whichever stamped the record), may restart between goals, and is kept for
  provenance (it is the messages' `publish_time`), never used to order records. **Depth kinds:** one
  ASCII character, `f` floor, `o` obstacle, `v` overhead, `b` below the floor; any other is written
  as it is and drawn as `o`. The messages:

  | Topic | Schema | Holds |
  | --- | --- | --- |
  | `/belief/pose` | `foxglove.PoseInFrame` (frame `map`) | a tick's belief; **first** message of a tick |
  | `/truth/pose` | `foxglove.PoseInFrame` (frame `world`) | the simulator's truth (if any) |
  | `/depth` | `foxglove.PointCloud` (frame `map`; fields x, y, z, `kind` = the ASCII of f/o/v/b) | the tick's depth returns |
  | `/miniview/command` | `miniview.command` | `{vx, vyaw}` |
  | `/miniview/tilt` | `miniview.tilt` | `{tilt}` |
  | `/<robot>/signals` | `miniview.Signals` (protobuf, built from the run's `signals`) | one optional field per declared signal (a double or a string); absent = no value; **first** message of a signals tick |
  | `/miniview/tick_extra` | `miniview.tick_extra` | `{t_src, raw}`: every other source field; **last** message of a tick |
  | `/tf` | `foxglove.FrameTransform` (`world` <- `map`) | an epoch: the map to world transform from this time on |
  | `/map` + `/miniview/memory` | `foxglove.Grid` (cells as bytes) + `miniview.memory` (`{obstacles, drops, raw}`) | a map snapshot; `memory` last |
  | `/miniview/plan` | `miniview.plan` | `{path, t_src, raw}` |
  | `/miniview/objects` | `miniview.objects` | the semantic map (ADR-0019): `{objects, changes, t_src, raw}`; an object `{id, kind, x, y, n, confirmed, landmark, permanence, first_t, last_t, confidence, sources, evidence, parts}` in the map frame, a part `{x, y, hx, hy, yaw, z0, z1}` (a list in the record), a change `{change: "new" or "confirmed", id}`; the whole map at that time. No Foxglove schema |
  | `/miniview/sighting` | `miniview.sighting` | a camera sighting (ADR-0019; `/miniview/look` in a file written before the rename is read as this): `{pose, hfov_deg, range_m, seen, t_src, raw}`; `pose` the belief `[x, y, yaw]` in the map frame, `seen` `{kind, x, y, radius, z0, z1, range_m, confidence, source}` relative to the robot (x ahead, y left). No Foxglove schema |
  | `/depth/raw` | `foxglove.RawImage` (frame `tof`, `16UC1`, one row per sensor row) | **a depth frame** (ADR-0014): the sensor's raw distances in mm, the first message of the frame; a negative distance is kept as the int16's 16 bits |
  | `/depth/status` | `foxglove.RawImage` (frame `tof`, `mono8`) | the frame's per-zone statuses (5 and 9 are "range valid") |
  | `/miniview/depth_frame` | `miniview.depth_frame` | `{rows, cols, frame_t_ns, seq?, state_t_ns?, pair_dt_ms?, t_src?, state?, pose?, derived?}`: **last** message of a depth frame. `frame_t_ns` is the sensor's own clock (CLOCK_MONOTONIC), `state_t_ns` the robot state the frame was paired with (the nearest by time among those received, as Pollen's `autod` does) and `pair_dt_ms` that state's time minus the frame's; `state` is what a replay needs of it (`quat`, `odom_z`, `tof: {pos, quat}`), `pose` the robot's map pose the frame's points were placed with, `derived` what the robot made of the frame (`points` as `{x, y, z, k}` in the map frame, `drop_points` as `{ahead, left, h}`, `block_m`) |
  | `/miniview/range_frame` | `miniview.range_frame` | **a range frame** (RFC-0038 step 9c, an addition: no version change, ADR-0034 decision 3), one message and nothing else, of a robot whose range sensor reads one distance (the NXT's and EV3's ultrasonic, `range1d@1`): `{range_m, frame_t_ns, seq?, state_t_ns?, pair_dt_ms?, t_src?, pose?, derived?}`. `range_m` is metres, or null for nothing in range; `frame_t_ns` is the connector's own clock (`range.frame`'s `t_ns`); the rest as a depth frame's. A robot with an 8 x 8 sensor writes depth frames, never these. The reader's view of a run lists them as `sensors.range` (only a run that has one) |
  | `/miniview/event` | `miniview.event` | `{kind, text, notable, t_src, raw, decision?, room?, votes?, area?, site?}` (`room` and `votes` on a `room` event: the room the robot believes it is in, or null, and its votes, ADR-0019; the duck's `area_type` event, its new name since RFC-0016 revision 3, is read as a `room` event; `area` on an `area` event: `{id, name, type, guess, agrees}`, which of the operator's areas the pose is in and whether the objects' guess agrees); `site` on a `site` event: `{id, name, kind, areas}`, the site the run works at and the operator's areas (`{id, name, type, polygon}`, the polygon in the map frame), drawn as the `semantic.areas` stream; routine events have `notable: false`; `decision` is `{rule, reason, values}`: the rule that fired and the values it compared (ADR-0014) |
  | `/miniview/segment` | `miniview.segment` | a goal's span: `{index, goal?, outcome?, origin_src, t_start, t_end}`, written when it ends (a goal-ending event with a goal) |
  | `/miniview/end` | `miniview.end` | `{verdict, source_sha256?}` |

  **A depth frame** (ADR-0014) is a record of its own, not a part of a tick: `/depth/raw`,
  `/depth/status`, `/miniview/depth_frame` in that order, nothing between, one flush; it may be
  written between two ticks (a robot that sees 15 frames a second and moves 10 times a second writes
  both as they come). The tick's `/depth` stays: the frame's derived points as the viewer draws them.
  A frame another record interrupts is dropped and counted as a reject. The reader's view of a frame
  is `{rows, cols, distance_mm, status, frame_t_ns, seq?, state_t_ns?, pair_dt_ms?, state?, pose?}`
  (`distance_mm` and `status` as lists, row-major); `state` (the paired state: `quat`, `odom_z`,
  `tof: {pos, quat}`) and `pose` (the map pose the frame's points were placed with) are kept for the
  robot's eye (RFC-0013: where the sensor was), `derived` and `t_src` are for a replay (a reader with
  `keep_raw`), not for the pages.

  **The runner's own events** (a challenge run, `outpost_runner.challenge`; no format change:
  events, as the navigator's):
  - `anomaly` with `raw.source` `harness`, `module` `runner`, `detector` and `anomaly`
    `proximity_alert`, `version` 1: the ground-truth trunk centre entering and leaving the alert
    ring (`footprint.alert_m`, ADR-0029) round an obstacle's outline, written live at the run's time
    of the truth sample (a record is held until the copy of the payload's run passes its time, so
    the file stays in time order). The record is RFC-0019's, so the alarms lane and the jump read it
    as any anomaly: `severity` `minor` entering and `info` leaving, `summary`, `margin` (the ring
    less the clearance, or less the episode's tightest when leaving), `truth` `[x, y]` (the world
    frame), and `values` `{phase: "enter" | "exit", obstacle, clearance_m, alert_m, truth_t, t}`; at
    `exit` also `min_clearance_m` and the `obstacle` it was tightest to. It has no `where.belief`
    (the runner does not ask the payload where it thinks it is while it samples), so the map draws
    its ring at `truth` in the world frame and no diamond. `truth_t` is the sampler's clock, the one
    `result.json`'s `proximity.t` and `contact.first_t` are on, which starts about 0.1 s after the
    run's. A run that ends inside the ring has its `enter` and no `exit`. Leaving is said once the
    trunk has stayed outside for `ONSET_GAP_S` (0.5 s, `outpost_runner.contact`); back inside
    sooner, the episode goes on. So an `exit`'s `truth_t`, `truth` and `clearance_m` are the first sample
    outside, exact, but its time in the file can be later by up to 0.5 s and one sample period
    (about 0.55 s at the sampler's 20 Hz): the copy has passed that sample's time, and a record
    already held for a later time (an invariant) goes first. A run's end says a waiting `exit` at
    once. So `values.t` is the run's time of `truth_t`, the moment the record is about (absent in a
    run written before 2026-12-03); the page's problems lane, the alert's ring and its pins use it,
    as they use a `contact`'s `t`, and the record's own time only when it is absent.
    `observatory anomalies` reads them with the robot's own (`--detector proximity_alert`).
  - `invariant`, each rule's breach at its onset (ADR-0033), at the run's time of the truth sample
    it broke on, held as an alert is, so an alert and an invariant from one sample keep their order.
    `raw`: `{rule, why, first}`, `first` true for the run's first breach, the one its verdict
    names. A rule that breaks again after 0.5 s clear (`ONSET_GAP_S`) is a new onset; at most 50 a
    run, the rest counted in the `evaluated` event's `invariant_events_omitted`. A run written before
    2026-12-03 has only its first breach, with no `first`.
  - `contact`, each touching episode of a part against an obstacle as the simulator reports it
    (ADR-0033; the `mujoco` checker's are only in `evaluated`), twice: `raw.phase` `enter` at its
    first touch, `{phase, t, truth_t, part, obstacle, depth_m, by, truth, pos?}`, and `exit` at its
    last, `{phase, t, truth_t, part, obstacle, by, deepest_m, deepest_t, steps, duration_s,
    deep_pos?}`, `deepest_t` the time of the deepest touch as the sampler read it (the first step of
    the 50 ms it took the touch in). `truth` is the trunk's `[x, y]` at the sample that read it;
    `pos` and `deep_pos` the contact point `[x, y, z]` (the world frame) of the first and the
    deepest touch, absent from a simulator whose body server does not report it. Episodes are
    grouped as `contacts` are (a touch within 0.5 s of the part's last); at most 200 a run, the
    rest counted in the `evaluated` event's `contact_events_omitted`. A contact is a reading, not a
    verdict: what it does to the verdict is the `evaluated` event's.
  - `evaluated`, at the end, with the evaluator's verdict in `raw`: `pass` (true, false, or null for
    no verdict), `failed` (each rule it failed, apart; the event's text joins them), `no_verdict`
    (why there is none, else null); a run written before 2026-12-03 has none of the three. And the
    contact the run was evaluated by: `contacts_checked`
    (bool), `contacts_by` (`simulator`, `mujoco`, `circle`, `none`); when checked, `contacts`,
    `[{t, truth_t, part, obstacle, depth_m, by}]`: the first touch of each touching episode of a
    part against an obstacle (a touch within 0.5 s of the part's last one is the same episode), at most
    40, and the run's deepest touch (`deepest: true`) when it is not one of them, `t` the run's time
    (null while no tick was paired with a timed truth sample), `truth_t` the sampler's;
    `contacts_omitted` counts the onsets over 40. An empty list is a run checked with no touch. When
    not checked (a dead touches op, a failed checker, a host with no source, the footprint circle),
    no list: `contacts_checked` false and `contacts_why`. And where the run came closest (ADR-0033):
    `min_drop` and `lowest_trunk`, each `{m, truth_t, x, y, t}`, the drop margin's least and the
    trunk's lowest with the sample that set it (`t` the run's time); `invariant_events_omitted` and
    `contact_events_omitted` when the run left some out. `raw` of an event other than `anomaly`,
    `evaluated`, `invariant` and `contact` (`wire.RAW_KINDS`) is read with `keep_raw` only
    (`mcapio.read(..., keep_raw=True)`).

  `raw` holds every source field a message has no field of its own for; non-finite numbers in it are
  the strings
  `"inf"`, `"-inf"`, `"nan"`. A tick is read only when its last message has arrived.
  The duck's tick says what it commanded in two places, additive: `cmd` (`/miniview/command`) is, as
  it always was, the command the caller of `move` gave (the follower's, or a guard's zero); the
  tick's `raw.requested` and `raw.applied` (`{vx, vyaw}` each) are the command asked of the
  robot and the one sent after the speed cap, and differ in `vx` when the cap applies. A run
  written before them has neither in `raw`.
- **Reading** (ADR-0008): every record is checked per kind (required fields, types, lengths, finite
  numbers, time that
  does not go back); a bad one is skipped and counted (`rejects`, `first_error`). A run is
  **broken** when its file is
  not MCAP, its run record is missing or invalid, or its key is not its folder's: listed with its
  `error`, not loaded.
  A file replaced or cut is read again from the start (`rewritten`).

## The index and run states (ADR-0009)

Tables `runs` (key, uuid, robot, scene, kind, status, verdict, started_at_ns, t0, t1, ticks, events,
rejects,
first_error, error, rewritten, epochs, size, mtime_ns, inode), `streams`, `events`, `segments`,
`scenes`. WAL with a busy
timeout; `observatory index` (the rebuild) refuses while a service holds the index. States: `live` (a
writer whose PID is
alive, or growth in the last 120 s), `ended`, `stopped` (no live writer, no growth for 120 s),
`broken`; the last three
are final until the file changes (size, mtime, inode). A restart opens only runs that changed.

## The API, version 2 (ADR-0010)

| Endpoint | Answers |
| --- | --- |
| `GET /api/v1/health` | `{"ok": true, "runs": n, "data": path, "cache_mb": n}` |
| `GET /api/v1/scenes` | `{"format": 2, "scenes": [...]}` the scenes with their runs, newest first |
| `GET /api/v1/scenes/{id}` | a scene (below) |
| `GET /api/v1/runs?robot=&scene=&status=` | the runs, from the index; each with `verdict` (the navigator's) and `outcome` (the evaluator's, below) |
| `GET /api/v1/runs/{robot}/{scene}/{run}` | the run (below), with `status` and `seq` |
| `.../frames?from=&to=` | the ticks in the window and only the plans and worlds they refer to (below) |
| `.../signals?from=&to=` | the signals ticks in the window, columnar (below) |
| `.../sensor?t=` | the raw depth frame at or before t, with its number, the count, the pairing (`state_t_ns`, `pair_dt_ms`) and, when recorded, the paired `state` and the `pose` (404 when the run has none) |
| `GET /watch/{robot}/{scene}/{run}` and `.../latest` | the watch page (below), HTML; `latest` is the scene's newest run; 400 for a part that is not `[a-z0-9_-]+`, 404 for a run that does not exist or a scene with no run yet |
| `.../state?t=` | belief, truth, distance, depth returns, the last event at t (a `room` event is not one: it is in `semantic`), and for a run with a semantic map its `semantic` (below) |
| `.../semantic?from=&to=` | the semantic map (ADR-0019): `{"objects": [{t, objects, changes}], "sightings": [{t, pose, hfov_deg, range_m, seen}]}`, the records with a time in the window (both optional; 400 for `from` after `to`), whole map snapshots and camera sightings, parts as lists, objects in the robot's map frame; `{"objects": [], "sightings": []}` for a run with neither |
| `.../events?kinds=` | what happened, when |
| `.../clearance` | the ground truth's clearance to the nearest obstacle at every tick with a truth, columnar (below): `{"available": true, "t": [s], "clearance_m": [m], "obstacle": [index], "obstacles": [names], "tick_s": the run's median step over all its ticks (a step over 2.5 of it is a hole in the line; null for a run of fewer than two ticks), "alert_m", "radius_m", "source": {"layout": [paths], "alert_m", "radius_m"}}`, or `{"available": false, "why"}` (no layout the run is known to have been evaluated in, no truth, no ticks yet; `why` is one sentence naming the scene file, e.g. that it has changed since the run, or a duck run made before `evaluator_layout`: its simulator's layout is named with `OBSERVATORY_LAYOUT`). The layout is `OBSERVATORY_LAYOUT`, else the run's `evaluator_layout` (the layout its simulator ran, read whole from the data folder's copy while that has the recorded checksum), else the scene file's boxes when the run recorded that file's checksum (`evaluator_scene`) and the scene is one the runner built (`kind: challenge`) or the robot has no simulator of its own (the registry's `simulator` is null, looked up by the run's `robot.name`, which a runner's run takes from the registry; the NXT importer's `nxt` is that by name: its simulator reads the scene's own `scene.json`, as the runner's truth guard does). A robot whose name is not registered here is unknown: no layout is claimed for it and `why` says so, then less the boxes whose underside is above the robot's height, which it passes under. The ring is the run's `proximity_alert` events', else its `evaluator_profile`'s (read only while that file still has the recorded checksum), else the robot's profile file as it is now; `source.alert_m` says which; 409 for a broken run, 404 for a run that does not exist |
| `.../tightest` | the run's tightest point (the replay's stage 5), as `observatory clearance` measures it, against the truth `.../clearance` reads: `{"available": true, "tightest": {"t", "clearance_m", "obstacle", "truth": [x, y, yaw], "belief": [x, y, yaw], "longitudinal_m", "lateral_m", "normal_m", "cross_track_m", "split": {"plan_m", "belief_m", "truth_m", "following_m", "localization_m"}}, "near": {"n", "within_m", "<term>_p95_m", "<term>_n"}, "layouts": [paths]}`; the split adds up: `plan_m - following_m - localization_m = truth_m`; `plan_m`, `following_m` and `cross_track_m` are null where no plan was in force. Read from the whole run, so kept, one answer per run (the last 32 asked), until the run's files or the layout's change. `{"available": false, "why"}` with no layout, no truth or no ticks yet |
| `.../anomalies?on=&off=` | what the analysis found in the run (RFC-0019 section 3.2): the default track's detectors, with those named in `on` added and those in `off` left out (comma lists of detector ids; any other name is a 400), over the run as recorded so far, as `observatory anomalies` runs them, against the truth `.../clearance` reads: `{"available": true, "found": [records (RFC-0019 section 2.1) whose source is "analysis"], "chosen": [ids], "ran": [ids], "not_applied": {id: why}, "failed": {id: error}, "not_run": {id: why}, "detectors": {id: {"version", "rule", "default", "note"}}, "layouts": [paths], "why_no_layout"}`; a detector that raises is in `failed` and the others still run; what the robot and the harness tagged are the run's events, not in it. Computed on request and kept, one answer per run and choice of detectors (the last 32 asked), until the run's files, the layout's files or a detector's version change. `{"available": false, "why"}` when the layout or the run cannot be read |
| `.../presence` | per stream, the spans or times it has data |
| `.../live?since=SEQ` | Server-Sent Events, below |
| `GET /api/v1/robots` | the robots with a description (`robots/<robot>/robot.urdf` under `OBSERVATORY_ROBOTS`, default the repository's `robots/`): `[{"name", "label", "description": true, "links", "joints", "meshes", "meshes_missing", "simulator", "backend"}]` (RFC-0011 §3.4; the rest from `robot.json`) |
| `GET /api/v1/robots/{robot}` | its description: `{"name", "label", "root", "links": [{"name", "visuals": [{"mesh", "url", "origin": {"pos", "quat"}, "rgba"}]}], "joints": [{"name", "type", "parent", "child", "origin", "axis", "lower", "upper"}] (from the root out), "meshes_missing": [...], "stand_z": m \| null}` (`stand_z`: the root's height standing, from `robot.json`); 404 for an unknown robot |
| `GET /api/v1/robots/{robot}/meshes/{file}.stl` | a mesh of the description (`model/stl`, with an ETag); the robot's lighter display set when its `robot.json` names a `display_meshes` folder that has the file (the duck's `meshes_light/`, made by `robots/duck/from_mjcf.py`), the full file with `?detail=full` or when the set lacks it; 404 for a missing mesh, a file that is not a mesh or a path out of the robot's folder |
| `GET /api/v1/render` | the render service's `GET /engines` (`{"engines": [{"name", "available", "why", "robots"}]}`), or `{"available": false, "why": "no render service configured" \| "render service not answering: ..."}` |
| `POST /api/v1/runs/{robot}/{scene}/{run}/video` | body `{"engine", "from"?, "to"?, "size"?: "1280x720"}`; 202 `{"id"}`; the render service's 400, 404, 409 (one job at a time) and 503 come through with its reason |
| `GET /api/v1/videos/{id}` | the job: `{"id", "run", "engine", "status": "queued" \| "running" \| "done" \| "failed", "error", "file"}` |
| `GET /api/v1/videos/{id}/file` | the finished video, `video/mp4`; 409 until the job is done |

- **Errors are JSON** (`{"error": ...}`): 400 (a number that is not one, `from` after `to`, a key
  with other
  characters, a negative `since`), 404, 405, 409 (no ticks yet; a broken run), 500 with an `id` that
  is also in the log.
  The connection is never dropped without an answer.
- **gzip** for JSON over 1 KB when the client accepts it; static files carry an ETag
  (`If-None-Match` answers 304),
  vendored libraries and fonts are cached for a day; request sockets time out after 30 s except live
  streams.
- **Live.** `live` sends one event per record, named by its kind (`tick`, `signals`, `plan`, `world`,
  `event`, `depth_frame`, `range_frame`, `objects`, `sighting`, `epoch`, `segment`, `end`), the
  record (with its `t`) as data and its `seq`
  as the event id; then
  `status` (`{"status", "seq", "t1", "generation"}`, with `"done": true` last, and `error` for a broken
  run). It resumes after `Last-Event-ID` (what a reconnecting client has just seen), or after `since`
  when there is no such header. A heartbeat comment every 15 s; a client that stops reading is dropped
  after 60 s. A run whose file was rewritten has a new `generation` (in its summary and in every
  status): the stream sends `rewritten` and ends, and the client starts over. `HEAD` answers with the
  headers only.

- **Video (ADR-0017).** The four routes above pass through to the render service
  (`observatory render-serve`, `GET /engines`, `POST /jobs`, `GET /jobs/{id}[/file]`) whose
  address is the environment variable `OBSERVATORY_RENDER` (read at each request; unset: no render
  service). The Observatory writes nothing: the service reads the runs from the same data folder
  and keeps the videos in its own `<state>/videos/`. One job at a time. `from` and `to` are run
  times in seconds (the whole run when absent); `size` is `1280x720` or any `WIDTHxHEIGHT`.
- **A run of a scene with no `scene.json`** (the NXT's `unmapped`, ADR-0013) is listed under its scene
  (`kind` `no layout`); `GET /scenes/{id}` for it is a 404 and the pages draw none of a scene.
- **Signals.** `.../signals?from=&to=` (time window, both optional; 400 for `from` after `to`)
  answers `{"i0": 12, "n": 281, "t": [...], "v": {"power_left": [50.0, null, ...], ...}}`: the
  samples in the window, `i0` the first one's number in the run, `n` how many the run has, `null`
  where a sample had no value for that signal. `state` adds `signals` (`{t, index, n, values}`: the
  sample at or before `t`); a run with no pose answers `state` with `tick: null` and the signals;
  `presence` has `signals.<name>`
  spans; `frames` of a run with no pose is an empty window.
- **The semantic map in `state`** (ADR-0019). `.../state?t=` of a run with `objects` or `sighting` records
  or `room` events adds `semantic` (a run with none has no such key), what the pages show at that time:
  `{"objects_t": 2.0, "objects": [{"kind", "id", "x", "y", "confirmed", "landmark", "confidence"}],
  "sighting": {"t", "pose", "hfov_deg", "range_m", "seen": [{"kind", "range_m", "confidence"}]} | null,
  "room": {"t", "name", "votes"} | null,
  "area": {"t", "id", "name", "type", "guess", "agrees"} | null}`. `objects` is the snapshot in
  force (the last at or before
  `t`, `objects_t` its time; `[]` and null before the first), `x` and `y` in the robot's map frame in
  metres (3 decimals), `confirmed` a boolean, `landmark` the value the robot holds (a landmark is 0.7
  or more). `sighting` is the camera's last sighting when it is at or before `t` and not more than 1
  s older
  (`SIGHTING_FRESH_S`, the pages' and the video's too), else null; its `seen` entries say here only
  what was seen, how far
  (`range_m`) and how sure (`/semantic` has each one's place relative to the robot). `room` is the
  last `room`
  event at or before `t`, `name` null when the robot believed it was in none; `area` the last `area`
  event at or before `t` (null in a run without the operator's areas). The page's Script API
  `state()` has the same `semantic`.

### `GET /api/v1/scenes/{id}` — what is really there (world frame)

```json
{"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "frame": "world",
 "bounds": [-4.0, 4.0, -3.0, 3.0],
 "rooms": [{"name": "kitchen", "x0": -4.0, "x1": -1.0, "y0": 0.5, "y1": 3.0}],
 "boxes": [{"name": "off_cabinet", "cx": 0.85, "cy": 0.0, "z0": 0.0, "z1": 0.6,
            "hx": 0.18, "hy": 0.18, "yaw": 0.0}],
 "hazards": [{"name": "stairs", "kind": "drop", "x0": -0.4, "x1": 0.0, "y0": -1.4, "y1": -0.7,
              "depth": 0.4}]}
```

`boxes` are oriented boxes (centre, half sizes in x and y, bottom and top z, yaw). Cylinders are
given
as boxes with equal half sizes. A hazard is the rectangle `x0..x1` × `y0..y1`, turned by an optional
`yaw` (radians) about its centre: a challenge scene's drop is turned with the start's jitter
(ADR-0015). `rooms` (the rooms' rectangles, in order: a point on a shared wall is the first's) is
in a scene the repository describes; a challenge's scene has none.

A scene the repository describes (the apartment) is versioned at `scenes/<id>/scene.json` and checked
by `runfile.scenefile`; `observatory scene <id>` copies it into the data folder, so the Observatory,
the runner's evaluator, guard and scores read one description.
A runner (`lab-nav-server`, `lab-explore`, `lab-go`) that starts a run on a data folder with no
file for the run's scene writes that copy itself (`runfile.scenefile.provide`); a copy already
there is never replaced (ADR-0034: runs recorded its checksum). The apartment's boxes are made
from the duck's simulator layout (`runfile.scenefile.boxes_from_layout`; the duck's `test_scene_layout`
fails when the two part).

### `GET /api/v1/runs/{key}` — the run's summary

```json
{"id": "explore12", "key": "<robot>/<scene>/<run>", "uuid": "<36 characters>", "scene": "apartment",
 "robot": {"name": "duck", "radius": 0.083, "height": 0.272}, "kind": "exploration", "status": "ended", "seq": 516,
 "started_at_ns": 1794737292087483947, "started_at_source": "file_mtime", "t0": 24.962, "t1": 83.44, "ticks": 464,
 "verdict": "trapped", "rejects": 0, "first_error": null, "error": null, "rewritten": 0,
 "epochs": [{"from_t": 0.0, "map_to_world": [-0.018, 0.0, 0.0]}],
 "events": [{"t": 44.613, "kind": "cliff_stop", "text": "cliff_stop drop_m 0.589"}],
 "segments": [{"index": 0, "goal": [0.5, 0.14], "outcome": "refused", "t_start": 24.96, "t_end": 32.5}],
 "streams": [...]}
```

- `samples` is the number of signals ticks (0 for a robot with none), `signals` the declared signals,
  `odometry` and `no_pose` as in the run record.
- `evaluator_scene` (a runner's run): the scene file it was evaluated in, `{id, path, checksum}`
  (`runfile.scenefile.describe`). `scene_changed`: `true` when the data folder's scene file is no
  longer that one, `false` when it is, `null` when the run recorded none or there is no file.
  `evaluator_profile` and `evaluator_truth` (a runner's run): the profile it was evaluated by and
  the truth the evaluator had (`{available, reason, unenforced}`), as the run record has them.
  `evaluator_layout` (additive; a run of a robot with its own simulator, the duck's, in a scene the
  repository describes; not a challenge's, not the NXT's): the layout its simulator ran,
  `{name, path, checksum}` (`runfile.scenefile.describe_layout`, from the robot's
  `sim/apartment_layout.json`: the world's geoms and the free bodies, the balls, at their start
  poses; the stream carries no later pose of a body that moves). The runner also copies the file
  into the data folder as `layouts/<sha256>.json`, named by its content, so a changed layout is
  another file and a recorded run keeps its own (ADR-0034); a run written before it has none.
  lab-nav-server reads the layout file when each goal starts (not once at server start), so a
  layout changed while it runs is the next goal's record.
- `t0`, `t1`: the span of every record (poses, signals, plans, maps, events), not only the poses.
  While a run is live,
  `verdict` is `live`. `status` is `live`, `ended`, `stopped` or `broken`.
- `outcome`: the evaluator's verdict in one word, `pass`, `fail` or `no_verdict`, from the run's
  `evaluated` event; `null` for a run with none or recorded before its fields. `verdict` is the
  navigator's own end, which a challenge run ends `ended` whether it passed or failed, so the page's
  badge shows the outcome where there is one (STABILIZE-E, E1b). A goal run the runner copied
  (`lab-nav-server`) ends with the goal's state, the one the runner saw: `reached`, `refused`,
  `timeout`, `stalled`, `failed`, `cancelled`, `stopped_by_guardrail` (acceptance pass 2026-12-09,
  N8); no evaluator judged it, so its `outcome` stays `null` and the badge shows that word.
  The data keeps `refused` (the navigator contract's word for a goal that would not start or go on);
  the pages say `stopped after N s: why` for a `refused` run that moved: `why` is the reason of
  its last `refused` event (`decision.reason`) and N that event's time from the run's start; the run
  list holds no events, so it says "stopped after N s: refused" with N the run's span, and a run
  that did not move reads `refused` (N7b, wording only).
- `epochs`: the map to world transform from a time on (a reset simulator starts a new map; phase-1
  evaluations have one
  epoch per goal). The data view ignores epochs and draws the map frame as it is.
- `events`: the notable ones only (stops, refusals, recoveries, ends, the navigator's glances); every
  event is in the file. A recording that wrote a `glance` as not notable is read as notable all the
  same (`wire.ALWAYS_NOTABLE`). The evaluator's events carry their record: an `evaluated` event `evaluated`
  (`pass`, `failed`, `no_verdict`, the `contacts*` fields, `min_drop`, `lowest_trunk` and the
  `*_events_omitted` counts, those it has), an `invariant` event `invariant` (`{rule, why, first}`),
  a `contact` event `contact` (its `raw`, above); an `anomaly` event `anomaly`. `truth_copy`: the
  run's `end` has one (above). A file written before 2026-12-03 calls the evaluator's event `judged`
  and the run record's `evaluator_profile`, `evaluator_scene` and `evaluator_truth` `judge_profile`,
  `judge_scene` and `judge_truth`; they are read with the names used since
  (`wire.BEFORE_EVALUATOR`).
- `streams`: what the run holds, one entry per stream in tree order, counts kept as records arrive:

  ```json
  [{"id": "belief.pose", "group": "Robot (belief)", "name": "pose", "frame": "map", "count": 464,
    "rate_hz": 8.8, "missing": false, "time_modes": ["at", "window", "upto"], "default_mode": "at"},
   {"id": "sensors.tilt", "group": "Sensors", "name": "tilt", "frame": "robot", "count": 0,
    "missing": true, "why": "not in this run"}]
  ```

  Ids: `scene.boxes`, `scene.hazards`, `belief.pose`, `belief.track`, `truth.pose`, `truth.track`,
  `sensors.depth` with children `sensors.depth.floor|obstacle|overhead|below`, `sensors.tilt`,
  `sensors.raw` (the raw depth frames: count, rate, spans; shown in the inspector, drawn in no view),
  `world.grid`, `world.obstacles`, `world.drops`, `world.gaps` (derived by the page, not recorded:
  the unknown cells of the map in force within 0.45 m of the plan in force; its count is the number
  of maps, 0 while the run has no plan), `plan.path`, `events`, and one per declared signal,
  `signals.<name>` (group `Signals`, frame `time`, with `kind` and `unit`, no time modes). A stream
  of a run with no pose says why in `why` (the run's `no_pose`). Time modes: `at`, `window` (the
  last N seconds before t), `upto` (everything up to t).

### `GET /api/v1/runs/{key}/frames` — a window, by tick

```json
{"t": [0.1, 0.2], "i0": 120, "ticks": 464,
 "belief": [[x, y, yaw], ...],            "map frame (the robot's own)"
 "truth": [[x, y, yaw] | null, ...],      "world frame; null on a real robot"
 "truth_3d": [{"z": m, "quat": [w, x, y, z]} | null, ...],   "the truth's height and whole orientation (ADR-0016); null when not recorded"
 "tilt": [[pitch_deg, roll_deg] | null, ...],
 "cmd": [[vx, vyaw], ...],
 "depth": [[[x, y, z, "f|o|v|b"], ...] | null, ...],   "map frame; null = no new frame that tick"
 "plan_at": [i, ...],                     "per tick: the number of the plan in force, or -1"
 "world_at": [i, ...],                    "per tick: the number of the map in force, or -1"
 "plans": {"5": {"t": 1.0, "path": [[x, y], ...]}},    "only the plans the window's ticks refer to, by number; map frame"
 "worlds": {"3": {"t": 1.0, "grid": {"res": 0.0455, "origin": [x, y], "w": 82, "h": 92, "cells": "?.#..."},
                  "obstacles": [[x, y], ...], "drops": [[x, y], ...]}}}  "the maps (world model snapshots), same way"
```

- `i0` is the first tick's index in the run, `ticks` the run's tick count at the time of the answer.
  `t` is the run's time,
  increasing (evaluation runs are laid end to end). Without `from` and `to` the window is the whole
  run. The frames of a run with no ticks yet are a
  200 with empty lists (`state` and `presence` are a 409).
- Depth kinds: `f` floor, `o` obstacle, `v` overhead, `b` below the floor (a hole).
- Grid cells are row-major from the lowest y: `?` unknown, `.` free, `#` occupied; cell (i, j) has
  its
  centre at `origin + ((i + 0.5) res, (j + 0.5) res)`.

### `/control/...`: Mission Control behind this origin (RFC-0024 step 3)

`OBSERVATORY_CONTROL` (an `http://host:port`, read at each request) names Mission Control. Then
`/control/<path>` goes to `<that>/<path>` with any method, and the answer comes back as it is, a
stream a chunk at a time: `/control/` is its page, `/control/api/v1/...` its API,
`/control/api/v1/events` its event stream. Forwarded: the method, the path and query, the body (at
most 1 MB, else 413), and the headers `Authorization`, `Content-Type`, `Accept`, `If-None-Match`,
`Last-Event-ID` and `X-Client`; nothing else of the request (no cookie). The Observatory holds no
token, makes no decision and reads nothing of Mission Control's: its tokens, STOP and lock stay its
own. `/control` is a 301 to `/control/`. A Mission Control that does not answer is a 502,
`{"ok": false, "error": {"code": "control_unreachable", "message": ...}}`, in its own error shape.
With no `OBSERVATORY_CONTROL` the path is a 404. The Observatory's own routes keep their rules:
`GET` and `HEAD`, and the one video `POST`.

### MCP: `observatory mcp` (read only)

`observatory mcp [--url U]` (or `OBSERVATORY_URL`, default `http://127.0.0.1:8070`) is
an MCP server over stdio for an agent. It is a client of this API and has no path of its
own: every call goes through an allow-list of `GET` routes (`/health`, `/scenes[/{id}]`,
`/runs`, `/runs/{robot}/{scene}/{run}` and its `events`, `state`, `semantic`, `presence`,
`clearance`, `tightest`, `anomalies`, `/robots[/{robot}]`), so a `POST`, a video, the index,
`/control/...` (Mission Control has its own MCP) and the heavy windows are not reachable by
any tool. The names in a path are `[a-z0-9_-]+`; anything else is refused before a request is
made. Results are objects (`{"runs": [...], "total": n}`, `{"events": [...]}`,
`{"robots": [...]}`); errors carry the API's status and message.

| Tool | Route |
| --- | --- |
| `get_health` | `GET /health` |
| `list_runs(robot?, scene?, status?, kind?, outcome?, started_after_ns?, started_before_ns?, limit?)` | `GET /runs`; robot, scene, status are the API's; kind, outcome (`pass`, `fail`, `no_verdict`, or `none` for a run nobody judged) and start time are filtered by the server; the newest `limit` (default 50) with `total`, how many matched |
| `get_run(robot, scene, run)` | `GET /runs/{robot}/{scene}/{run}` |
| `get_run_events(…, kinds?)`, `get_run_state(…, t?)`, `get_run_presence(…)`, `get_run_semantic(…, t_from?, t_to?)` | `.../events`, `.../state`, `.../presence`, `.../semantic` |
| `get_run_clearance(…)`, `get_run_tightest(…)`, `get_run_found_anomalies(…, on?, off?)` | `.../clearance`, `.../tightest`, `.../anomalies?on=&off=`, as the replay page reads them |
| `compare_runs(a, b)` | two `GET /runs/...`: both summaries side by side without their `streams` and `signals`, with a note that the API has no compare route |
| `list_scenes(runs?)`, `get_scene(scene)` | `GET /scenes` (each scene's runs counted by outcome, with its newest run's key; `runs` true lists them), `GET /scenes/{id}` |
| `list_robots`, `get_robot(robot)` | `GET /robots`, `GET /robots/{robot}` |

Not covered: the archive's dry run (`observatory archive`) is CLI only, with no HTTP route, and the
server does not shell out; the robot's own anomalies paired into one record each (`observatory
anomalies`; through the MCP they are the run's `anomaly` events, an enter and an exit, as
`get_run_events` says); a diff of two runs; `frames`, `signals`, `sensor` and `live`.

## The pages (ADR-0011)

The pages share a web library with Mission Control, `libs/web` (RFC-0024), served at `/lib/` like `/web/`:
the design tokens (`/lib/tokens.css`, loaded before `shell.css`), the vendored three.js (`/lib/vendor/`,
cached for a day; the pages' import maps point at it) and the robot body component (`/lib/body/`). The
CSP is unchanged: it is the same origin.

**The shared UI.** The Observatory's pages and Mission Control's are built from the same kit: the
design tokens and the stylesheet of shared components (`tokens.css`, `ui.css`), the status
vocabulary (`status.js`: one glyph, word and colour per status, so a verdict reads the same in both
apps), the command palette (`palette/`), the layout store (`layout/store.js`: panels, widths and
named layouts, in the browser's storage only, `rl.layouts.observatory`), the time model
(`time/timemodel.js`: the Live and Replay modes of the badge, below) and the evidence links to a
moment (`evidence.js`, the format `momentLink()` writes and the pages read from the hash). A colour
or a status in the workbench comes from the tokens and `status.js`, not from `shell.css`; a change
to a shared module is a change to both apps. The contracts of each module and the amendments made
after they shipped are in [LOOK-AND-FEEL-PLAN](../../docs/wip/LOOK-AND-FEEL-PLAN.md) (Frozen
contracts, Amendments).

The page is one workbench (`web/shell/`: top bar, outliner, properties, inspector, timeline,
themes) with a renderer adapter (`web/three/app.js`; one renderer, ADR-0032). The view area is the element
`#stage`; the status chip
`#runinfo` reads "robot · kind · length · N ticks" (and "N samples" for a run with signals; the
verdict is on the Run button beside it, which reads a recorder's run id `run-YYYYMMDD-HHMMSS` as
its start, `MM-DD HH:MM`, with the id in its tooltip); the **Live / Replay badge** (`#tm-badge`,
with `#tm-behind` "N s behind" and `#tm-golive` "Return to live") is the Follow live switch,
shown while a run is still being written: Live while following its edge, Replay anywhere else. A
finished run has nothing to follow, so its badge is disabled and hidden, and the top bar keeps the
room for the run info at 1440 px. `#exportBtn` ("Export") is enabled when the
render service lists an available engine
for the run's robot (its title says why when not); it opens a panel (engine, from, to, size, Start;
then the job's status, a `<video>` and a download link). Fonts (Inter, JetBrains Mono; OFL, licences
in `libs/web/fonts/`) are served by the service: no request leaves the machine.

**The run store** (`web/shell/runstore.js`, shared by both renderers): the run's summary; then the
window of ticks
around the playhead, from 30 s before it to 30 s after, wherever in the run it is, so the page draws
at once; then the
rest in the background, in windows of 60 s outwards from what is loaded, nearest the playhead first;
plans and worlds
by number as ticks refer to them; then the live stream, applied in order. `seq` is checked: a gap
reconnects from the
last seq held. The frames the renderers read are indexed by the tick's number in the run and have
holes where a tick is
not loaded (`frames.ranges` lists what is, as sorted `[first, end)` pairs). A seek into a part that
is not loaded loads
the window around it first (`setTime` waits for it); the playhead shows the nearest loaded tick meanwhile.

**Script API.** Every page exposes `window.miniview` and sets `window.__ready = true` after its
first draw, and again after
each call once it has drawn (set it to `false` before calling, then wait for `true`):

```text
load(scene, run)            setTime(t)                  setView("top|front|back|left|right|three|3d|eye|chase|watch")
setFrame("world|map")       setVisible(streamId, bool)  setTimeMode(streamId, "at|window|upto", seconds)
setRelation("belief_truth|depth_pose", bool)            setViewVisible(view, streamId, bool)
setOverlay("coords|gizmo|legend|hazards_top", bool)     any other overlay the page has (the three.js page: floor, open_scene, trail, xray, inspector); false for an unknown name
setData(bool)               true is setFrame("map"), false setFrame("world") (the older name)
setBelief(bool)             the Belief switch: the belief group in the world frame (pose, track, ghost, line to the truth)
select({kind, index})       scenes()                    jump(dir, kind?)   next (1) or previous (-1) event mark, of one kind or any; resolves with t
focus("robot")              the 3D camera on the robot at the playhead (true, or false for another value or a run with no pose)
momentLink({focus?})        the link `<page>#scene=..&run=..&view=3d&t=<s>&focus=robot` to the playhead, or null with no run open (opening it lands there, paused, framed; an unknown focus is ignored)
setSection(id, open)        setAngles(bool)
explore(robot?)             explorePart(link|null)      explorePose("recorded|hand")
exploreJoint(name, radians) exploreHide(link, bool)     exploreIsolate(link|null)
exploreKind("robot|depth|map")   exploreView(kind?) -> the depth frame's or the map's view (state, screenOfCell, screenOfPoint, canvas), for scripts
exploreScreenOf(link)       where a part's centre is on the screen, `[clientX, clientY]`, to click a part by name (null before Explore opens or for a link the body lacks)
state()     -> {tab, angles, robot, sections, run, scene, status, seq, follow, time, loaded, t, tick, ...}   every key below
config()    -> {modes, on, vv, size, kinds, play, rel, overlays, view, frame, theme, follow, scene, run}   plain data
whenLoaded() -> resolves with {ticks} when every tick of the open run is loaded
exploreState() -> for the robot body {robot, kind: "robot body", pose, selected, hidden, isolated, why, links, drawn, values, poses}; for "depth frame" {kind, shown, why, index, n, t, rows, cols, distance_mm, status, derived, derivedWhy, tickT, color, cell, kinds}; for "map" {kind, shown, why, worldN, worldCount, worldT, w, h, res, counts, obstacles, drops, plan, belief, objects, areas, view, layers, cell}   (null before Explore opens)
exploreSnapshot() -> the body as a PNG data URL
```

- **The keys of `state()`** (`web/shell/shell.js` `state()`, `identity()`, `panels()`):
  - `tab`: the right panel's tab (`moment`, `sel`, `explore`, `decided`); `angles`: the
    joint-angle switch; `robot`: the open robot's name or null; `sections`:
    `[{id, name, open, streams}]`, the left panel's five sections.
  - `run`: the run's key (null on the scenes page); `scene`: its scene; `status`: `live`, `ended`,
    `stopped` or `broken`; `seq`: the last record applied; `follow`: whether the playhead follows
    the edge (the badge pressed); `time`: `{mode: "live" | "replay", can_live, behind_s}` or null
    with no run open.
  - `loaded`: `{ticks, of, complete, ranges, samples}`, the ticks held, the run's count, whether all
    are held, the `[first, end)` pairs, and the samples held; null with no run open.
  - `t`: the playhead (run seconds); `tick`: the 0-based index at it (0 with no pose); `tick_t`: that
    tick's time; `frame`: `world` or `map`; `view`; `t_range`: `[t0, t1]`.
  - `belief` (the belief carried to the world frame through the epoch in force), `belief_map` (as
    recorded, the map frame) and `truth` (the world frame, null on a real robot): `[x, y, yaw]`;
    `distance`: how far the belief is from the truth, in metres (null with no truth);
    `last_event`; `selection`: what `select` chose, as described, or null; `hidden`: the ids of the
    streams the run has and the viewer switched off.
  - `raw_frame`: `{i, n, t, frame_t_ns, state_t_ns, pair_dt_ms}` for the raw depth frame at the
    playhead, or null.
  - `eye`, `alerts`, `decided`: the eye camera, the alerts and the Decided tab, as below.
  - `signals?`: `{i, n, t, values}` for the sample at or before the playhead (a run with signals);
    `signals_view?`: whether the Signals view is showing (see Signals below); `semantic?`: the
    semantic map at the playhead (a run with one).
  A run with no ticks loaded (no pose, or the scenes page) answers `tick: 0`, `belief`, `truth`,
  `distance` and `selection` null, and has no `tick_t`, `belief_map`, `raw_frame`, `eye`, `alerts`,
  `decided` or `hidden`.
- **The left panel by meaning** (UXS-001, 2026-11-16). The outliner's top level is five sections:
  World (`sec.world`: the scene's `g.scene`, the truth's `g.truth`), Body (`sec.body`: the robot's
  3D model `body.model`, its joints by chain `g.chain.<chain>`, from the robot's description, or
  `g.joints`), Senses (`sec.senses`: the range sensor `sensors.range`, depth, the raw frame, `g.imu`;
  a robot with one range sensor, the NXT's ultrasonic, is a run with range frames and no raw depth
  frame: its Senses list only the streams it has, and its Moment has a Range block in place of the
  Depth frame and Raw depth frame blocks; every other run lists them all, present or not), Mind
  (`sec.mind`: `g.belief`, `g.world` the world model, the plan, the events) and Other values
  (`sec.other`: the signals that belong to none). A joint is the signal `joint_<name>` (ADR-0016),
  shown by its name with its angle at the playhead in degrees (`[data-angle]`; `setAngles(false)`
  hides them). Sections are
  closed until a viewer opens them, except the one holding the selected stream; what a viewer
  opened and the angles switch are remembered in the layout store (`localStorage`
  `rl.layouts.observatory`, `panels.open` and `panels.angles` of the layout in use). The older key
  `miniview.left` is read once, by the store, when no layout is saved yet, to carry `open` and
  `angles` over into a layout named `default`; it is not written for them again. The three.js page
  still writes its own viewer preferences there (the floor, `open_scene`).
  The timeline's rows and the Moment's signals follow the same order. `setVisible` and
  `setSection` take a node id or a name; the names before the sections still resolve (`Sensors`
  is Senses, `Robot` Body, `Signals` Other values).
- **The Belief switch** (the view's own bar, beside Signals; key B; `setBelief`): in the world
  frame it shows or hides the whole belief group: the belief pose, the belief track, the translucent
  ghost and the line from the belief to the truth. It is off until a viewer turns it on, and the
  choice is kept in this browser (`rl.belief`). In the map frame the robot is the belief, so the
  belief is drawn there whatever the switch says, and the button is disabled.
- **The Robot layer** (RFC-0011 §3.2, the three.js page): the run's robot's body in the views
  (`body.model`, its eye in the Body section), drawn where the robot really is: in the world frame,
  at a tick with a truth, the root link (the trunk) at the truth's whole pose (`truth_3d`) or, with
  a plane truth only (x, y, yaw), at that x, y and yaw, upright, at the registry's `stand_z`; the
  belief is then the translucent ghost beside it (with the Belief switch on), and the proximity
  alert's ring (round the truth) is centred on the body's floor position. With no truth at the tick
  (a real robot's run) or in the map frame (the truth is not drawn there), one body at the belief's
  x, y and yaw in the frame looked at, tilted by `tilt`, at `stand_z`, no ghost. The joints at the
  playhead, each joint's link in the colour of its worst state (RFC-0024 step 2): the worst anomaly
  naming it (`joint_overload`, `joint_tracking`, `motor_hot`: `values.joint`) at or before the
  playhead, major and critical the error colour, minor the warn colour; a joint none names keeps its
  own colour. The robot's footprint, from the run's `robot.radius` (every run's robot has one; none
  is drawn for a radius of 0 or none), is drawn for the belief and the truth on the floor round
  each: a ring of that radius two pixels wide and a wedge pointing the way the robot faces, in the
  robot's colour, so the top view, which looks straight down, shows the robot's size and heading
  and not a dot. The Body section lists the robot's joints only when the run records them (the
  `joint_*` signals): a run that records none (the NXT's, whose navigator's kit declares no joints)
  has the 3D model row and no streams under Body.
- **The robot's eye, what it decided and the watch page** (RFC-0013, prototype; the three.js page
  only, `createShell(adapter, {eye: true, watch})`).
  - **Views `eye`, `chase`, `watch`** (`setView`, `#view=` of the URL hash; the layout switch has Eye
    and Chase buttons): perspective cameras in the **world frame** (choosing one sets the frame to
    world; `setFrame("map")` is refused while one is on). `eye` is the depth sensor's camera at the
    playhead: the pose comes from the depth frame at or before it (`/sensor?t=`, `state` + `pose`,
    through the epoch in force: the navigator's own geometry, `web/shell/eye.js`, with the 3 degree
    pitch offset of the duck's profile (`sensors.tof8x8.mount.pitch_offset_deg`; `source: "recorded"`),
    else is **estimated** from the tick's trunk pose (`truth_3d` and truth, else belief and tilt)
    and a nominal mount (`eye.js` `NOMINAL_MOUNT`; `source: "estimated"`). While the frame is being
    asked for the camera
    stays where it was. The robot's own markers and body are not drawn in `eye`. Outside the sensor's
    45 degree square (`#eyecone`) the view is darkened. `chase` is 0.9 m behind and 0.55 m above the
    robot (truth, else belief). `watch` is the eye with the top view as an inset (`watch` layout).
  - **The HUD** (`#eyehud`, over `eye` and `watch`): `#hudtxt` (pace = the tick's `cmd`, the newest
    event with its rule and reason, the numbers of its `decision.values`, this frame's returns by
    kind, where the sensor pose came from) and `#hudcv` (the 8 x 8 distances, one pixel per zone).
    Recorded values and values computed from them only. Over them, an **alert** (`.alert` in
    `#hudtxt`, `state().alerts` `[{kind, phase, t, rule, html}]`, the two newest) for what the
    navigator did that RFC-0012 calls attention: a `cliff_stop` (STOPPED) and a `glance` (a look
    with the head at a suspected drop). An event is written when it ends, so a glance is LOOKING for
    its decision's `values.time_s` before its event (bearing and distance only, no result yet) and
    LOOKED after (what it saw and the edge); both are held 4 s after (`eye.js` `attentionAt`). Only
    recorded events, never what a rule would have done.
  - **Gaps** (`world.gaps`, in the World model group, drawn by the three.js page only): the map
    in force's unknown cells within `GAP_MARGIN_M` = 0.45 m (RFC-0012's drop margin,
    `web/shell/gaps.js`, which also holds the pure `gapCells(grid, path, margin)`) of the plan in
    force, tinted orange with a hatch; the other unknown cells as a faint fog. The adapter's
    `gaps()` says how many of each are drawn. **`setOverlay("hazards_top", true)`** (the Overlays
    popover, "Real hazards over the model"; off in the explorer, on in the watch page) draws the
    scene's hazards again as a dashed outline over the other layers.
  - **Decided** (`#tabDecided`, the right panel's fourth tab, `state().tab === "decided"`): the run's
    events (those not switched off in the Events popover) as `.dec` rows with `data-t` = the event's
    time: the rule (the decision's, else the kind), the reason, the values it compared; a stop is
    `.hot`, the evaluator's `invariant` (its rule under its why) and the final **verdict** row (a
    run that is not live) `.evaluator`; the last row at or before the playhead is `.now`; a click
    (or Enter) seeks to its time. An `evaluated` event with the verdict's fields is the **evaluator's
    verdict** row (`.dec.evaluated`: a status badge PASS, FAIL or NO VERDICT with its reason, and
    each failed rule, `.dfail li`, under a NO VERDICT headed as not a FAIL), and the final row is
    then labelled **navigator's verdict** (the run's `end`: the payload's own, or `ended` when it
    wrote none). Under the
    evaluator's row, `.devaluator`: the contacts it was evaluated by (`.dcontacts`, one row per
    contact with its time, part, obstacle and depth, the deepest `.deepest`; a row with a run time
    is `[data-ct]`, and a click or Enter seeks to it; how many were not listed), or why they were
    not checked; and the run's `evaluator_truth` (the simulator's truth, or why there was none, and
    the guardrails asked for and not enforced). An `evaluated` event without those fields (an older
    run) is a plain row with the contacts under it when it has them; a run with `evaluator_truth`
    and no `evaluated` event shows the truth after the final row, and a run with no events says
    "Nothing decided yet." above its verdict. An event pushed live is the event the run's summary
    has, every kind (`runstore.eventOf`). The list is rebuilt on a live event and, with a selection,
    on a time step; a focused row keeps the focus (so does a lane control when the lanes are drawn
    again). `state().decided` is `{n, now}` (the events listed, not counting the verdict or contact
    rows, and the time of the one at the playhead or null);
    `state().eye` is the eye camera as drawn `{source, frame_t, position, forward, up, fov}` while
    `eye` or `watch` is the view, else null.
  - **The watch page**: `GET /watch/<robot>/<scene>/<run>` or `.../latest` serves
    `web/three/watch.html` (the same `app.js`, which reads the run from the path; `<base>` keeps
    its files under `/web/three/`). Layout: the `watch` view (the eye, the top view inset, real
    hazards on), the Decided tab as the whole right panel, the timeline with the events marked (no
    data rows), buttons Eye, Above (top) and Both (watch); Follow live is on, as in the explorer, and
    a live run is followed. `latest` opens the scene's newest run (`/api/v1/runs?robot=&scene=`,
    newest first) and, once that run is not live, checks every 4 s for a newer one and opens it.
  - **Links at the same moment**: the explorer's `#watchLink` ("Watch") is
    `/watch/<robot>/<scene>/<run>#t=<playhead>`; the watch page's `#exploreLink` ("Explorer") is
    `/web/three/#scene=&run=&view=eye&frame=world&t=<playhead>`. A page opened with `#t=<seconds>` in
    its hash puts the playhead there once the run is open (Follow live turns off, as with any seek).
- **Explore** (RFC-0011 §3.3): the right panel's third tab (`#tabExplore`, `#explore`), a detail
  view whose first kind is a robot's body (the run's robot, or any of `GET /api/v1/robots`). The
  description's meshes placed by the pages' forward kinematics (`libs/web/body/robot.js`, served at
  `/lib/body/robot.js`, the same as
  `observatory.kinematics`, checked against `robots/duck/fk_fixture.json`), posed **as recorded** (the
  joints' values at the playhead, following it) or **by hand** (a slider per joint by chain, within
  its limits; it starts from the recorded pose). A part is picked in the body or in the list of
  parts; its details: what moves it (joint, type, axis, angle, limits) or what it is fixed to, what
  it hangs from and carries, where it is from the root, its meshes (no mass: the description has
  none). Isolate, hide, show all, focus; "Expand" widens the right panel. three.js is loaded when
  Explore first opens.
- **The semantic map** (RFC-0016, ADR-0019). Two streams in the Mind section's group "Semantic map",
  `semantic.objects` (a timeline row at each snapshot) and `semantic.sighting` (spans), missing in a
  run
  with no such records. The run store loads both lists when the run opens (`GET .../semantic`) and takes
  later records from the live stream (`objects`, `sighting` events; a stream that was missing gets
  its count
  and stops being missing). The three.js page draws them in the world frame through the epoch (the
  adapter's `semantic()` says what is drawn: `objects`, `confirmed`, `labels`, `landmarks`,
  `sighting`, both layers'
  visibility, `labelPx`): each part of each object a box from its bottom to its top, a confirmed object
  solid-ish and labelled with its kind, an unconfirmed one faint, a landmark (a landmark value of
  0.7 or more, `LANDMARK_MIN` in `web/shell/semantic.js`; the video's is in `overlay.py`) in its own
  colour; and the
  current sighting (1 s) as its field-of-view wedge on the floor from the belief pose with each
  detection a
  box and a label with the kind and confidence. A label is a sprite of a fixed height on the screen
  (20 px) at
  any zoom or distance, in every view. The **legend** adds Object, Object, not yet, Landmark (with
  `semantic.objects` shown) and Field of view, Detection (with `semantic.sighting` shown); the
  colours are
  `web/shell/semantic.js`, not themed. **The Eye's panel** (`#hudtxt`) says SEES (the current sighting's
  detections with range and confidence, "nothing in view", "no sighting yet"), ROOM (the room with its
  votes strongest first, "not told yet") and OBJECTS (n confirmed, n not yet) under DOING and
  NUMBERS; DOING
  is the last decision and never a `room` event. A run with no semantic map shows none of it. A `room`
  event is a row of the Decided tab.
- **Signals** (ADR-0013). A run with `signals` has a row and an eye per signal in the outliner
  (in its section; a run with signals only selects the first, so its section is open), the values
  at the playhead in the inspector's Moment (the sample at or before it,
  with its number), and a data row per signal in the timeline. A run with signals and **no pose**
  has no spatial view: the viewport is the **Signals view** (`#sigview`, `web/shell/signals.js`): a
  chart per numeric signal and a band per text signal on one time axis with the playhead; a click
  or a drag on a chart (`.sg-p`) seeks; the layout and frame buttons are hidden, the streams the
  run lacks are hidden ("Show them"), "tick" reads "sample" and the status chip counts samples.
  A run with signals **and** a pose keeps its views and has the **Signals switch** (`#sigBtn`, off
  when a run opens): it lays the Signals view over the viewport
  (`.signals-over`), so a joint's chart shows its limit bands.
  The run store loads every
  sample when the run opens (`GET .../signals`, in windows) and takes the later ones by record.
  `state()` adds `signals` (`{i, n, t, values}` for the sample at or before the playhead) and
  `loaded.samples`; a run with no pose answers `tick: 0` and `belief: null`. `signals_view` is true
  when the Signals view is showing (always for a run with no pose, the switch for one with a pose).
- `load(scene, run)`: `run` is the key, or a name only one run of that scene has. It **rejects** (an
  `Error`) for an unknown
  scene, an unknown run or an ambiguous name (listing the keys), and leaves the open run as it was.
  `load()` with no
  arguments shows the scenes page; `load(scene)` opens the scene's newest run.
- `state()` names the run (`run` is its key, null on the scenes page), its `status`, the `seq` the
  page has applied, and
  `follow`. `tick` is the 0-based index; the page shows it 1-based, "tick 457 of 464".
- **Follow live is a mode**: it pins the playhead to the newest tick of a live run. Any change of
  time (`setTime`, a click on
  the timeline or the transport, a key, playback) turns it off, and the Live / Replay badge shows
  it (Replay, with "N s behind"); pressing the badge or "Return to live" turns it on again.
  `state().follow` and `state().time` say which.
- `setTime(t)` waits for the ticks up to `t` to be loaded. `select` takes a depth return (`{kind:
  "depth", index}`, the index being `tick * 100000` plus
  the point's place in its tick), a robot (`{kind: "robot", index: 0 belief | 1 truth}`) or a map cell
  (`{kind: "cell", index, world}`) or a pin on the map (`{kind: "pin", pin: "contact" | "anomaly" |
  "found" | "tightest", side: "at" | "belief" | "truth", index}`, the index in the run's contacts, its
  anomalies or the analysis' findings, 0 for the run's tightest point; a click on a pin moves the
  playhead to it and selects it, the nearer mark winning and the tightest point a tie within 2 px;
  its description has `pin`, `side` and `rows`, the fields the Selection tab lists);
  `select(null)` clears.
  `setVisible` takes a stream id, a group or a section (`g.belief`, `Senses`, `sec.mind`, ...).
- `miniview.internals` (the model, the store and the renderer adapter) is **for this repository's
  tests only**; scripts use
  the functions above.
- Display > Point size and Line width, per stream in pixels, apply in both renderers
  (`config().size`). A 1 m scale bar
  (`#scale`, `data-m`, `data-px`) sits at the bottom-left of the viewport in the orthographic views;
  the cursor readout
  (`#readout`) names the axes of the view under the pointer. In the timeline, hatched bands
  (`#dlanes .gap`) mark where
  the run has ticks but no depth frames.
- Event kinds from a file are compared as text, never used as code or as a pattern.

### Renderer adapters (what `web/shell/shell.js` calls)

```text
init(stage, shell)      setScene(scene)         setRun(run, frames)     append(range)       setLayout(view, frame)
draw(sync)              settled() -> Promise    resize()                fit()               theme(palette)
describe(sel)           cursor(clientX, clientY) -> {axes, v, note?} | null
gizmo() -> {x, y, z}    camera-space axes (3D only)
scale() -> px per metre of the first orthographic pane, or null (3D)
fillsDrawn(pane) -> bool   whether the faint box faces are drawn in the pane named so
project([x, y, z]) -> [clientX, clientY] | null   where a world point falls in the first pane (tests probe pixels there)
eye() -> {source, frame_t, position, forward, up, fov} | null   the eye camera as drawn (three.js page; the shell gives it `shell.eyePose()` and
                           is called back with `shell.drawn()` after each draw)
eyeView() -> {fov, h} | null   the eye camera's field of view and its pane's height in pixels      gaps() -> {gap, fog, visible} | null
returns(i) -> {f, o, v, b: [[x, y, z]]} | null   tick i's returns as drawn, by class, in the world frame
```

`setRun(run, frames)` gives the run and the frames loaded so far (ticks by their number in the run,
holes where a tick
is not loaded, `frames.ranges` saying where; plans and worlds by number, only those a loaded tick
refers to; the frames
also carry `tickAt(t)`, `firstAt(t)` and `firstAfter(t)` over the loaded ticks).
`append({i0, i1, plans: [k, ...], worlds: [k, ...]})` says what was added: the ticks `i0..i1-1`,
**wherever they are in
the run** (a window in the middle of a long run, or the next tick of a live one), and the plan and
world numbers that
became available. Nothing is rebuilt: three.js packs ticks into buffers indexed by tick (a track's
segment exists once
both its ticks do) and depth returns per stretch of loaded ticks. An epoch that arrives behind
drawn ticks makes the shell call `setRun` again: what depends
on the epoch is drawn
again. The shell gives the adapter `M` (the model), `shown(id, view)`, `cfg(id)`, `size(id)`, `pick(sel)`,
`viewChanged()`, `tickAt(t)` and `palette()`.

## Commands (the agent's face)

`observatory scenes | runs <scene> | events <key|name> [--kinds a,b] | events --all --kind K |
anomalies <run> [--detector a,b] [--min-severity S] [--experimental] [--layout F] |
clearance <runs...> [--layout F] [--near M] [--json] |
state <run> --at t | objects <run> --at t [--json] | sensor <run> --at t [--json] |
frame <run> --at t | film <run> --at t [--span S --n N] | video <run> -o F | import | repair <key> |
compact <key> | index | archive | serve | render-serve | mcp | scene <id> [--file F]`
(`scene`: the repository's `scenes/<id>/scene.json`, or F, copied into the data folder). The
command is `observatory`; `miniview` is the same entry point (`pyproject.toml`
`[project.scripts]`). `scenes`, `runs`, `events`, `anomalies`, `clearance`, `state`, `objects` and
`sensor` take `--json`. `anomalies` runs the detectors of RFC-0019 over the recording and writes
nothing; `clearance` (`observatory.clearance`, ADR-0030) gives each run's tightest point (its
ground-truth clearance and obstacle) split into the plan's clearance, the cross-track error and the
localization error (longitudinal and lateral, in the truth's heading frame, and the normal error:
the room it overstated toward the obstacle nearest the truth; and the plan loss, the plan's
clearance less the truth's, which is both together), the 95th percentiles over the ticks
within `--near` (0.30 m) of an obstacle, and the same pooled over every run named (`--json`:
`{runs, pooled}`); it writes nothing. Both take
the truth from `--layout`, else `OBSERVATORY_LAYOUT`, else the layout the run recorded
(`evaluator_layout`, the duck's: its simulator's whole layout), else, for a run on a scene the
runner built
(`kind: challenge`) or of a robot with no simulator of its own (the NXT), that scene's file in the
data folder when its checksum is the one the run recorded (`evaluator_scene`; for the NXT, the
boxes that pass over its height left out); otherwise the detectors that need a layout say they did
not apply;
`archive [--days N] [--archive P] [--robot R] [--apply]` is a dry run unless `--apply`, and leaves
official, young and live runs; `video` renders a run with an engine (`--engine`, `--fps`,
`--size`, `--from`, `--to`, `--inset`, `--intro`, `--hide`, ADR-0017) and `render-serve` is the
service the pages' Export video uses (port 8071, `--state` or `OBSERVATORY_STATE` for the videos).
`frame` and `film` take `--view`, `--frame`, `--hide` and `-o`.
`import <duck run folders> [--scene S] [--follow] [--idle SECONDS]` imports a duck's log (a live
run with `--follow`); `import --robot nxt <run>.csv [--scene S] [--tz ZONE]
[--sprocket-diameter M --track-width M] [--config PATH]` imports an nxt-web recording (ADR-0013);
`state` of a run with signals prints
them, of a run with a semantic map its objects, current sighting and room; `objects` prints the
same three alone (`--json`: the API's `semantic`). While a service holds the
index the
commands read it and write nothing (one index, ADR-0012); `compact` closes a finished run whose
writer did
not, `repair` a run whose writer died, both only for a file that has not grown in the last two
minutes. A run
is named by its key or by a name only one run has;
otherwise the command lists the candidates. `--data` or `OBSERVATORY_DATA` names the data folder.

## Colours (UXS-001)

The values live in `libs/web/tokens.css`, one per theme; the page reads them, so this list names the
tokens, not the hues. One meaning per colour (ADR-0021). Belief `--data-belief`, truth `--data-truth`,
plan `--data-plan`. An obstacle and a drop are each three things: the scene's real one (boxes
`--data-box`, hazards `--data-hazard`), the depth camera's points (obstacle `--data-depth-obstacle`,
below the floor `--data-depth-below`), and the robot's memory (`--data-obstacle`, `--data-drop`). Depth
floor `--data-floor`, overhead `--data-depth-overhead`; map cells `--data-occupied` and `--data-free`,
gaps near the plan `--data-gap`; a contact's cross `--data-contact`, an alert's ring `--data-ring`;
the belief-to-truth line `--scene-rel`; axes `--axis-x`, `--axis-y`, `--axis-z`. Data colours never
carry a status, so the contact and the ring do not borrow the error and warn colours.
`libs/web/tests/test_tokens.py` checks that any two colours the 3D view draws are at least 0.045 apart
in OKLab, also under deuteranopia and protanopia (the ring 0.10 from obstacle memory and depth), and
that each reads on the scene's background and floor: 4.5:1 in dark, 3:1 in light and for the semantic
colours, which are one value for both themes. Five original colours under that bar (belief, truth and
plan in light; boxes and objects) are held at their 2026-12-03 contrast.
