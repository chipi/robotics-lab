# The contract: Mission Control's API (version 1, RFC-0014 §3.2)

`mission-control serve` (or `make control-run`; the image of `apps/mission-control/Dockerfile`)
serves the API on
`--host`/`MC_HOST` (default `127.0.0.1`) and `--port`/`MC_PORT` (default 8060). The robot files are
read from `--robots`/`MC_ROBOTS`, the SQLite store and the gates' logs are kept in
`--state`/`MC_STATE`. By default there is no login: the tailnet is the authentication (RFC-0014
§3.9);
`--require-tokens` adds per-client tokens (below).
`tests/test_api.py` drives the API over a real socket; no test reads this file, so a change to
the API and to this file go together by hand. Units SI (metres, radians, seconds).
Every response that carries a position names its `frame`; the one frame so far is `site`.

## Replies and errors

Every reply is JSON. Success is `{"ok": true, ...}` with the resource under a named key. A failure
is `{"ok": false, "error": {"code", "message", ...data}}` with an honest status code:

| Status | Codes |
| --- | --- |
| 400 | `bad_json` (also a body with `NaN` or `Infinity`, or that is not UTF-8), `bad_length` (Content-Length is not a count of bytes), `unknown_method` (a gate's: a method the robot's gate does not have) |
| 403 | `not_allowed` (takeover by a name not on the robot's list), `forbidden_client` (`client`: over HTTP, a token made or revoked for a name that is not the caller's own, or for a name on any robot's takeover list; the message names `mission-control token create --client NAME` on the host) |
| 401 | `unauthorized` (tokens are required and the call has none, or one that is not valid) |
| 404 | `not_found` (`what`, `id`), `no_route`, `no_map`, `no_recogniser`, `no_sighting` (the duck's camera runs with a goal), `no_profile` (the robot's file holds the robot itself: no versions), `no_calibration` (the navigator does not calibrate), `no_calibration_run`, `no_facts` and `no_actions` (RFC-0032: the robot's adapter reads no facts, or it reports no actions and its robot file names none) |
| 405 | `method_not_allowed` |
| 409 | `held` (`holder`, `since`), `lease_ended` (`reason`), `no_lease`, `not_holder`, `unknown_connection` (the gate's: that connection is closed), `robot_busy`, `run_ended`, `goal_running`, `name_taken`, `label_taken`, `site_in_use`, `area_in_use`, `map_in_use` (`runs`: the ids of the queued or running goal runs that name the map), `map_retired` (`site`, `map`: a run names a retired map), `map_files_damaged` (`sha256`: a map's stored files are no longer the map they were kept as), `already_revoked` (a token), `real_runs_not_allowed` (a drive or a calibration on a real robot whose file lacks `allow_real_runs`; a goal run is `refused` instead); the profile versions: `installation` (the installation file is wrong), `no_store` (no version store on this machine; also a map import when Mission Control has no state folder to keep the file in), `profile` (the stored profile cannot be read), `profile_not_writable`; a calibration: `calibration_running`, `not_done`, `reference_by_truth`, `already_kept`, `no_value`, `implausible` (`value`), and the navigator's own refusal under its own code (`refused` when it gives none; `holder`) |
| 413 | `too_large` (a body over 1 MB; the one call that takes a map file, `POST /sites/{s}/maps`, takes 16 MB) |
| 422 | `invalid` (also a drive `vx`/`vyaw` that is null or not finite, and a `site` that is not text), `stand_turn_below_floor` (a hand drive, `min_rad_s`), `bad_goal`, `unknown_kind`, `bad_guardrail`, `bad_outline`, `bad_bundle`, `bad_map` (a map import the reader refuses: its message names the file and the rule), `bad_anchor`, `bad_start_pose`, `bad_map_mode` (a run's `map_mode` or `map`; also `bad_map` for a map of another site), `scene_needs_sim`, `map_needs_site`, `no_default_map` (a run's map: "Goals"), `bad_params` (a calibration's), `profile` (a profile that does not validate) |
| 500 | `internal` (a bug: the server's stderr has the line) |
| 501 | `not_built` (`share: split`, RFC-0014 step 10; an NXT robot file that declares no navigator) |
| 502 | `planner_failed` (the LLM planner did not answer, or not with goals) |
| 503 | `robot_offline`, `navigator_unreachable` (a calibration: the robot's navigator did not answer), `facts_unavailable` (`robot`, `read_at`: the read of the robot's facts failed; `read_at` is when the older facts were read, null if never), `cancel_not_sent` (`goal_run`: the navigator did not take the cancel; the run goes on, and STOP stops the robot) |

A command to an offline robot is an error and nothing is queued. A goal that a robot cannot take is
**not** an error: it is a run in the state `refused` with the reason in `reason` (below).

## Robots

| Call | Meaning |
| --- | --- |
| `GET /api/v1/robots` | `[{id, label, kind, real, online, lock, last_seen_age_s, driven_by}]`, plus `offline_reason` for a robot that is offline. `real` is true when a goal run, a hand drive or a calibration on this robot moves the real one: the profile's variant is `real`, or, for a robot file that holds the robot itself, any adapter but `fake`. The MCP server decides what it refuses on a real robot from it |
| `GET /api/v1/robots/{id}` | the same, plus `capabilities`, `status` (the last state: `pose`, `velocity`, `mode`, `battery_pct`, `link`, `flags`, and `joints` `{name: radians}` when the robot reports its joint angles (the NXT's: its two tracks' and its shooter's motors, from nxt-web's `joints`, in radians: a motor's own angle, the gear to its sprocket is not measured; its idlers have no encoder and are not in it; the EV3's: its two wheels, `left` and `right`, from the gate's `joints`, the wheel motors' positions in radians, the caster is fixed and has no angle): absent when it reports none, `joint_targets`, `joint_velocities` and `joint_currents_ma` (additive, the duck's only: `{name: value}` by the same joint names, the commanded angle in radians, the velocity in rad/s and the current in mA as robotd reports them in `targets`, `velocities` and `currents_ma`; a key is absent when robotd sends that list empty, never zero; the simulator's current is a stand-in, the actuator force and not a servo's current, and the NXT and the EV3 send none of the three), `battery_v` and `motor_temp` (additive, the duck's only, from robotd's `robot.health` polled every few seconds beside `battery_pct`: `battery_v` the battery's volts; `motor_temp` `{hottest, max_c, mean_c}`, the name of the hottest motor and the hottest and mean motor temperatures in degrees C: whole-body values, robotd sends no temperature per motor, so the page says so wherever it shows them; each is absent when robotd leaves it out), `joint_ports` (additive, the NXT's only: `{joint: port}` for the motors in `joints`, the ports nxt-web's Setup has them on, `left` C, `right` B, `shooter` A by default, from nxt-web's status `motors`; it is the connector's configuration, not the profile's, so a change in Setup shows at once), and `sensors` `{id: reading}` under the ids of `capabilities.sensors` when the robot reports them: absent when it reports none; the NXT's `ultrasonic` is `{range_m}` (null when nothing is in range) and its `colour` `{value, label}`; its `flags` are `deadman_stop` and `obstacle_stop`, held until the next motion command or STOP), `guardrails` (the robot's own), `rates`, `site`, `site_frame` (additive: whether its pose is in its site's frame: `dock`, its run set the site's dock; `placed`, its latest started run there began from a placed `start_pose`; `own`, neither, so a client must not draw it against the site's map; `unset`, the site has no dock yet; null, no site), `goal_run`, `alarms` (additive: the last minute's alarms kept from the `anomaly` events, `{window_s, worst, joints}`: `window_s` the window, 60; `worst` the worst alarm of the window (the latest of equal severity) or null; `joints` the worst alarm naming each joint in `anomaly.values.joint`, `{joint: entry}`; an entry is `{at, goal_run, watch, anomaly}`, `at` the event's wall time and `anomaly` RFC-0019's record; `GET /robots` does not carry it. The page seeds its alarm feed, so its readiness verdict and the body's colours, from it, and goes on from the live `anomaly` events without counting one twice), `battery` (additive: the server's own battery rule, one definition for every robot (`battery.py`), so a page copies no threshold: `{pct, low, low_pct, clear_pct}`; `low` is raised under `low_pct` (20) and cleared only above `clear_pct` (25), the same state that raises the `low_battery` alarm; null only for a robot whose status carries no `battery_pct`; the page's readiness card reads it and shows the battery as unknown when it is null), `body` (additive, what the Body tab names the robot's parts from, out of its profile; null for a robot file that holds the robot itself: `{drive, joints, footprint, used_by}`: `drive` the profile's `body.drive`, `tracks` or `wheels`, null when it says none; `joints` the profile's `joints.names`, the joints the robot measures, its motors; `footprint` the profile's `shape`, `radius_m`, `height_m` and its own `measured` note; `used_by` `{sensor id: [plugin]}` for a sensor whose kind feeds a plugin the profile names, a `range` sensor the `range_sensing` one, no entry for one nothing reads), `profile` (`{robot, variant, version, checksum, subsystems}`: the profile this machine runs for the robot, `version` null for the robot's own file, `subsystems` the profile's parts, each `{name, what?, check, logs?, conflicts?}`; null for a robot file that holds the robot itself), `driven_by` (RFC-0032, display only: `{source, ours, autonomous, notice}` from the latest state's `move.source` and `autonomous` as the robot reports them, `ours` whether `source` is a name of ours (the gate's own names, Mission Control, the lease holder); `notice` is the gate's latest `someone_else_drives` `{signal, ..., at}` or null; null when the robot has reported neither and no notice came. The stop is the gate's: nothing here stops anything. A duck names a source only for a client that named itself in `hello` (protocol v60); the gate's own name to robotd is `robotics-lab-gate`, and the robot file's adapter block may add names in `own_sources`), `reads` (`{facts, actions, calibration}`: whether `GET facts`, `GET actions` and `GET calibration` answer for this robot, so a client asks for nothing a robot has none of; `calibration` is false for a robot whose navigator drives no calibration or that has none, the EV3 among them, which `GET calibration` answers `404 no_calibration`: a browser logs every 404 in its console, so the page does not ask, and `calibration` is additive) |
| `PUT /api/v1/robots/{id}/site` | `{site}` (an id, or null): a robot is at one site at a time; refused while a goal run holds it |
| `GET /api/v1/robots/{id}/description` | `{description}`: the robot's body for the page (RFC-0024), as the Observatory's `/api/v1/robots/{robot}` gives it (`name`, `root`, `links` with their visuals, `joints` from the root out, `meshes_missing`); each visual's `url` is a path under the API. `description` is null for a robot whose file holds the robot itself (no registered robot) or whose registration has no `robot.urdf` |
| `GET /api/v1/robots/{id}/meshes/{file}` | a mesh of that description, binary STL (`model/stl`); the robot's lighter display set when its `robot.json` names a `display_meshes` folder that has the file, the full file with `?detail=full` or when the set lacks it; `{file}` is one URL-encoded path inside the robot's folder; `404 not_found` for anything else |
| `GET /api/v1/robots/{id}/map[?max_cells=N]` | the robot's map, `{kind: "occupancy_grid", resolution_m, origin, width, height, data, frame, version}` with data -1 unknown, 0 free, 100 occupied; `404 no_map` when its capabilities have none. With `max_cells` and a grid of more cells, a coarser grid by the smallest whole factor k that fits: each coarse cell is the maximum of its k x k block (so occupied 100 wins over free 0, and unknown -1 only when every cell of the block is; the blocks at the right and top edges are the cells that exist), `resolution_m` is k times larger, `width` and `height` are `ceil(n / k)`, `origin` is the same, and `downsampled: k` is added (absent on a full grid). No `max_cells`: the full grid, as the page asks. `422 invalid` for a `max_cells` that is not a whole number from 1 |
| `GET /api/v1/robots/{id}/map-choices` | what the Goal panel's Map choice offers this robot at its site, and the default with the reason (the maps a run can name: "Goals") |
| `GET /api/v1/robots/{id}/given-map[?choice=KEY]` | the map a robot with no live map of its own has to show (additive; acceptance gap N6): `{map, why}`. `map` is an occupancy grid as `GET /robots/{id}/map` gives it (`kind`, `resolution_m`, `origin`, `width`, `height`, `data`, `frame`) plus `choice` `{key, mode, label}`, one of `map-choices`' non-live choices: `KEY` when named, else the default when it is one, else the first. `scene`: the simulator's scene as the runner's `scene.map` gives it (the grid a `map_mode: scene` goal is handed; `scene`, `scene_sha256`, `band_m` beside); `prior:<id>`: a stored map of the robot's site, its cells 100 occupied, 0 free, -1 unknown, its origin shifted by its anchor (`map`, `sha256` beside; `422 bad_map` for an anchor with a turn, which a grid cannot be drawn with). `map` is null with `why` when there is none to show now (the robot is offered none; the runner did not answer for the scene): 200, not an error. `404 no_map` for a robot that has a live map (its own is `/map`) or a `choice` it is not offered. The page draws it on the home map in place of a live map, and says which it shows or why none |
| `GET /api/v1/robots/{id}/sighting` | the latest camera record (ADR-0019): `pose`, `hfov_deg`, `range_m`, `seen[]` with x ahead and y left of the robot; `404 no_recogniser` |
| `GET /api/v1/robots/{id}/facts[?refresh=1]` | what the robot is and runs (RFC-0032 section 3.1), read only, no lease: `{facts}` with `read_at` (wall clock, when it was read), `identity`, `software [{name, running, installed}]`, `interface`, `behaviours [{slot, artefact, ...}]`, `update`, `battery` where the robot gives them (a part it does not give is left out, never made up), `absent [{method or part, service?, reason}]` (what it could not be asked, with why) and, for the duck, `raw` (robotd's own replies, nothing lost). Read when the robot comes online, kept, and read again with `refresh=1` (`503 facts_unavailable` when that fails: the older facts stay). The NXT's `interface` is `fake` (true) for nxt-web `--fake`, and for `--sim` (additive) `simulated` (true) and `engine` (`mujoco`, as nxt-web's status `simulator.engine` says; a connector older than ADR-0039 may say `kinematic`, which is shown as it is) instead of `fake`, and its `identity.name` is `sim` for the simulated brick. The EV3's is the same under the gate on a simulated brick, `ev3_sim.py` (its `robot.state` carries `simulated` and `simulator {engine}`; `link_detail` says `mujoco simulator`, not "on the brick"): `simulated` true and `engine` `mujoco` instead of `fake`; the brick's own `interface` is unchanged. A run records the facts as read when it started (`facts` of a goal run). `404 no_facts` for a robot whose adapter reads none |
| `GET /api/v1/robots/{id}/actions[?refresh=1]` | the action catalogue (RFC-0032 section 3.3), read only: `{robot, read_at, error, actions}`; an action is `{actionType, kind (motion, expression or effector, null when unknown), blockingTypes, actionScopes, pauseAllowed, cancelAllowed (VDA 5050's names), irreversible, duration_s, params, backed_by, source}`, `source` `robot` (it reported it) or `file` (only the robot file names it: `factsheet.protocolFeatures.mobileRobotActions` and `capabilities.skills`); the robot's fields win, the file fills what it cannot tell. `error` says why the robot's own report could not be read (the file's part is still there). Nothing here runs an action: running one is phase 2, through the gate. `404 no_actions` for a robot that reports none and whose file names none |
| `GET /api/v1/robots/{id}/profile` | the robot's profile on this machine (phase 5 step 1, `profiles.py`): `running {path, checksum}` (the file a goal started now runs), `current`, `versions [{version, checksum, current}]`, `writable` and `why_not`, `profile` (the running file, whole); `404 no_profile` for a robot file that holds the robot itself |
| `POST /api/v1/robots/{id}/profile` | `{profile}`, the whole profile: validated, saved as the next version of the store under the installation's `state` folder and made current (the store seeded with the robot's own file first when empty); `201 {saved {version, checksum, applies}}`. It runs from the next goal. `409 profile_not_writable` when the installation would not run it (no `state`, or `robots.<robot>.profile` is not the store's folder for the robot), saying what to set; nothing is written. `422 profile`: invalid, or the same as the current version |
| `PUT /api/v1/robots/{id}/profile/current` | `{version}`: an existing version made current again (going back), from the next goal |
| `GET /api/v1/robots/{id}/profile/export?version=` | one version (default the current) as `{export, robot, version, checksum, profile_version, profile}`, to import on another machine; the checksum is over the profile as stored (validated, not migrated), its notes included, `profile_version` the schema version it was taken in |
| `POST /api/v1/robots/{id}/profile/import` | `{export}`: the checksum checked against the profile (`422 profile` when it does not match, nothing written), saved as the next version and made current; one with a checksum already in the store is not saved twice |
| `GET /api/v1/robots/{id}/profile/diff?a=&b=[&notes=1]` | `{changes [{path, a, b}], notes_changed, only_notes}`, leaf by leaf; `measured` and `why` only with `notes`; `notes_changed` counts the notes that differ, and `only_notes` is true when nothing but notes does (two checksums, no value changed) |
| `GET /api/v1/robots/{id}/calibration` | the robot's calibration (phase 5 item 4a unit A3, `calibration.py`, navigator contract 1.3): `{robot, variant, procedures, run, writable, why_not}`. A procedure is `{id, title, what, sets, current, bounds, steps [{id, who, text}], available, why_not, params}`: `sets` the profile path a kept value goes to, `current` its value now (the running variant's), `available` whether the robot's navigator drives it (a navigator below 1.3 drives none; one that speaks 1.3 or later may list none, as the NXT's core does), `why_not` when it does not, said from what the navigator reported: the contract its `hello` named, and whether it listed the procedure (never a version guessed), `params` the navigator's defaults. `run` is the latest run or null, read from the navigator when asked; `404 no_profile` for a robot file that holds the robot itself, `404 no_calibration` for a robot whose navigator does not calibrate, `503 navigator_unreachable` |
| `POST /api/v1/robots/{id}/calibration` | `{procedure, params?}`: starts a run, `201 {run}`; the navigator holds the robot while it walks and STOP ends it. `409`: `calibration_running`, `robot_busy` (a goal run holds it), `busy`, `held` (+ `holder`); `422 bad_params`; `404 not_found` for a procedure Mission Control does not have |
| `POST /api/v1/robots/{id}/calibration/cancel` | the robot stands and the run ends `cancelled`: `{run}` |
| `POST /api/v1/robots/{id}/calibration/reference` | `{distance_m}`: the operator's tape, for a run the runner had no truth for (`409 reference_by_truth` when it had; `409 not_done`); `{run}` |
| `POST /api/v1/robots/{id}/calibration/keep` | the measured value as the next profile version, `201 {run}` with `kept {version, applies, writes}`. `409`: `no_value` (nothing measured, no reference yet, or the odometry read no distance: no value is made from it), `implausible` (outside the procedure's `bounds`: nothing written), `already_kept`, `profile_not_writable` (as the profile save) |
| `DELETE /api/v1/robots/{id}/calibration` | forgets the run (`409 calibration_running` while it runs): `{discarded}` |
| `POST /api/v1/robots/{id}/drive` | `{vx, vyaw?, session}`; needs the lease; `409 real_runs_not_allowed` on a real robot whose file lacks `allow_real_runs` (STOP is never refused); `422 stand_turn_below_floor` for `vx` 0 and a `vyaw` under the profile's `locomotion.stand_turn.min_rad_s` (the walking network starts no turn from a stand below it; a robot whose profile has none is not held to it); a command lasts the robot's deadman time, so a driver repeats it |
| `POST /api/v1/robots/{id}/stop` | `{client?}`: accepted always, needs no lock; ends the holder's lease and latches. Returns `{robot, confirmed, online}`; `confirmed` is the gate's word that the robot answered `robot.stop` (below) |
| `POST /api/v1/stop` | every robot at once, each reported, a silent one after 3 s: `{robots: [...], all_confirmed}` |

`confirmed` is read from the gate's reply to the STOP, never inferred from the call to the gate
returning: a gate whose robot did not answer `robot.stop` still returns, and says `confirmed:
false`. It is false too when the gate does not answer, speaks another protocol, or sends no
`confirmed` (a gate from before this field). The STOP is accepted in every case: the lease
ended and the zero move was sent. The event stream's `stop` event carries the same `confirmed`.

Mission Control reads a pointer robot's factsheet, control, capabilities, guardrails and rates once,
at start: a version saved since changes what the navigator runs and the poses' scale from the next
goal, and what `GET /robots/{id}` shows only after Mission Control restarts.

**`online`** is a measured fact: the last answer from the robot was within the robot file's
`online_after_s`. It is never a flag the adapter sets. A robot that has not answered since start-up
is offline.

**The client's name** for STOP is `client` in the body, else the `X-Client` header, else `api`; it
is
logged and on the event stream. A STOP's body is never a reason to refuse it: a body that is not JSON,
not an object, not UTF-8, too large or with a bad `Content-Length` is read as empty, so the client
is the `X-Client` header or `api`.

### The lock

The exclusive control lock of RFC-0014 §3.3.3 and RFC-0017 is the gate of `robotgate` in front
of every robot. Mission Control's HTTP API has no connection to tie a lease to, so a lease is tied
to a **session**: a random id that `acquire` returns and the holder sends with each drive. The
robot's `lock` field is the gate's `who`: `{protocol, holder, since, lease_id,
expires_in_s}`, or `{protocol, holder: null, lease_id}`, and additive `goal_run` (the run's id)
while the holder is the navigator of the robot's own running goal run, so a page can tell a robot
busy with its own goal from one someone else holds. Mission Control keeps no second copy.

| Call | Meaning |
| --- | --- |
| `POST /robots/{id}/lock` | `{client}`: acquire, `{session, lease_id, expires_in_s}`; `409 held` names the holder and when |
| `POST /robots/{id}/lock/renew` | `{session}` |
| `DELETE /robots/{id}/lock` | `{session}`: release; the robot is stopped, then free |
| `POST /robots/{id}/lock/takeover` | `{client}`: only for the client names in the robot file's `takeover`; the robot is stopped, the old holder's next call is `lease_ended` with `taken_over_by <name>` |

The lease lasts `lease_s` (10 to 30 s, default 20) without a command or a renew. It also ends on
release, STOP and takeover. After any end the session is dead (`lease_ended`, with the reason) and
the holder must acquire again, which works only if the robot is free. A goal run holds the robot
through its navigator, in the name of that navigator (the fake's is `fake-navigator`).
A lease also ends with the connection it was taken on: a gate that goes away and comes back has
no holder, and the old session's next command is `409 no_lease` (RFC-0017), never an internal
error; the client acquires again.

## Goals

A goal: `{name, folder, kind, params, done_when, must_not, expect, budget?, scene?, sim_first?}`. A
`GET` returns it with `id`, `created_at`, `updated_at`, and a `PUT` accepts that back. An unknown
field or kind is a 422.

| `kind` | `params` | `done_when` defaults | `budget` |
| --- | --- | --- | --- |
| `point` | `{x, y, frame?: "site" \| "map"}` | `within_m` 0.25, `within_s` 60 | none |
| `go_to_object` | exactly one of `kind`, `id`, `label`; `area?` | `within_m` 0.35, `facing_deg` 45, `within_s` 300 | `{minutes}`, default 5: the exploring |
| `go_to_area` | `{area}` (an id or a name) | `within_s` 300 | none |
| `explore` | `{area}` or `{site: true}` | none | `{minutes}`, default 5 |
| `inventory` | `{areas?: [...]}` (none: the whole site) | none | `{minutes}`, default 5 |

`expect` is `reach` (default) or `refuse`. `folder` is a path such as `tests/course`.

| Call | Meaning |
| --- | --- |
| `GET /goals?folder=` | the library; a folder lists itself and its subfolders |
| `POST /goals` | define one: 201; a name is unique in its folder |
| `GET`, `PUT`, `DELETE /goals/{id}` | read, change, retire; neither change nor retire while a run of it is active |
| `POST /goals/{id}/runs` | `{robots: [id], target?: "sim" \| "real", site?, start_pose?, map_mode?, map?}`: 201, a goal run (`start_pose`, `map_mode` and `map`: below) |
| `POST /goal-runs` | `{goal, robots, target?, site?, start_pose?, map_mode?, map?}`: a goal that is not in the library; saves none |
| `POST /goal-runs/{id}/save` | `{name, folder?}`: the run's goal goes in the library and the run links to it |
| `GET /goal-runs?robot=&state=&goal=&parent=&limit=&before=` | `{runs, more}`: runs, newest first; the children of a group are listed on their own only with `robot` or `parent`. `limit` 1 to 500 (default 100), `before` a run id (only runs with a lower id); `more` is whether older runs match too, so the next page is `before=` the last id. `422 invalid` outside those ranges |
| `GET /goal-runs/{id}[?decisions_since=K]` | one run, with its `decisions` and `anomalies`; a group with its `children`. `decisions_since=K` (a whole number from 0): only the decisions whose `n` is above K, plus `decisions_n` (how many it has; only given with `decisions_since`), so a poller starts with 0 and then passes the `decisions_n` it last saw |
| `POST /goal-runs/{id}/cancel` | the navigator is sent `goal.cancel` and the answer comes as soon as it has taken it, not when the run has ended (the answer never waits on the navigator's timing): the run in the answer is `cancelled` when the navigator had ended it already, else still `running` with `cancel_requested_at` (wall time; "cancelling"), and its end follows by the tick and the event stream; a group's children are all cancelled. `503 cancel_not_sent` when the navigator did not take it (never a 200 with no cancel sent). A STOP ends the robot's run too, a run whose start was in flight when the STOP came included |
| `POST /plan` | `{text, robot?, site?}`: words in, goals out, nothing run (below) |

`robots` names one robot, or several, or `team` names a team (the robots whose files list it in
`teams`); `share` (below) applies to several. `site` defaults to the robot's site. A `target` of
`real` is refused for the fake robot.

**`start_pose`** (phase 5 item 4b unit B7) is where the operator says the robot stands on the map
when the run starts: `{x, y, yaw}`, the site frame, metres and radians (`yaw` is taken modulo a
turn; a `frame` other than `site` or any other key is a `422 bad_start_pose`). It belongs to the
run, not the goal, and is kept in the run's `conditions.start_pose`. It is one robot's: with a team
or several robots it is a 422. A robot with no truth cannot read where it stands, so the navigator
takes the word and sets the run's frame by it ([navigator contract
1.5](../../libs/runner/CONTRACT.md));
the run says so in a decision (`placed`), the robot's pose and map on the page are in that frame
until a run without one, and a navigator that does not speak 1.5 refuses the run (the reason says
so) rather than run it in the wrong frame. The fake robot is set down at the pose. Refused, as the
run's reason: inside a no-go area, and for the fake outside its world or inside an object. The
robot's dock is the first start pose a site sees, when it has none: the site's `dock_pose` is
`{x, y, yaw, frame, robot, set_from}`, `set_from` `placed_start` for that and `robot_pose` for a
dock
taken from the robot's own pose when no start pose was sent; the site page says which.

**`map_mode` and `map`** (RFC-0040 section 3.1, acceptance gap N1) say which map the run plans on.
Like the start pose they belong to the run, not the goal (the same goal is run in another flat
tomorrow): a saved goal carries none (`422 bad_goal`), and they are one robot's (several robots or a
team: `422 bad_map_mode`). `map_mode` is absent (today's: the navigator is handed neither key) or:

- `live`: the robot's own live map, nothing handed over. For a robot with no live map (the NXT's
  dead reckoning) this is the all-free box, which the runner refuses where the scene has hazards the
  robot cannot sense (RFC-0038 D19, `free_box_blind_hazard`).
- `scene`: the simulator's scene as a known map (RFC-0040 section 3.5). The navigator is handed
  `map_mode: "scene"`; the runner converts the scene. A real robot cannot be given it (below).
- `prior`: a stored map of the run's site (above), by `map: {id}` or, with none named, the site's
  default map. `map` is `{site?, id?}` and takes `prior` alone (a `map` with another or no
  `map_mode`, or any other key: `422 bad_map_mode`); `site`, if given, must be the run's site. The
  navigator is handed `map: {path, sha256, source, anchor}` from the stored files: `path` the
  stored YAML (`<state>/site-maps/<sha256>/map.yaml`), `sha256` the pair's, `source` and `anchor`
  `{x, y, yaw}` the map's. The path is read by the navigator's server, which Mission Control
  assumes runs on the same machine and sees the same `--state` folder (a navigator in a container
  or on another host does not).

The run keeps the mode in `conditions.map_mode` and, for `prior`, the map's id in `conditions.map`,
which is what a map's retire checks (`409 map_in_use`). A navigator below contract 1.10 would ignore
a map and plan on none: the run is refused, the reason says so. Refused before any run exists:
`404 not_found` (`what: "map"`) an unknown map, `409 map_retired` a retired one, `422 bad_map` a map
of another site than the run's, `422 map_needs_site` a `prior` run with no site, `422
no_default_map` no map named and the site has no default, `422 scene_needs_sim` the scene for a
real target or robot. Refused as a run (a `refused` goal run with the reason, as `start_pose`'s are):
a `scene` or `prior` run with no `start_pose` ("the robot placed on it": a given map is in the site
frame, navigator contract 1.10) and one whose goal is `explore`, `inventory` or `go_to_object` (they
need a map that grows while the robot moves: RFC-0040 section 3.3). The navigator's and the
runner's own refusals (`bad_map`, `scene_map_needs_truth`, `free_box_blind_hazard`) come as the
run's reason, whole.

`GET /robots/{id}/map-choices` is what the page's Map choice offers this robot at its site: `{ok,
robot, site, choices: [{key, mode, label, map?}], default, why, senses_drops}`. `live` (the robot's
own map) for a robot that has one; `scene` for a simulated robot whose navigator is the runner's
(not the fake's); the site's stored maps (`mode: "prior"`, `map: {site, id}`), the default first.
A robot with no live map whose navigator does not say it senses drops (`hello`'s `senses.drops`,
contract 1.11, read once and kept: `senses_drops` true, false or null when it did not say) is
offered no all-free box: `default` is the scene for a simulated robot, else the site's default
map, and `why` says so in one line (null when the default needs no reason). `choices` is empty and
`why` says to import a map for a real robot with nothing to plan on. A page hides the choice at
one entry or none, and sends the one entry's `mode` and `map` unless it is `live`.

### One goal on several robots

`share: "each"` (the default) has every robot do the whole goal, independently; `share: "any"` ends
the goal when the first robot reaches it and cancels and stops the others; `share: "split"` is
`501 not_built`. The reply is a **group run**: a parent with `share`, `robots` and `children`, one
child run per robot, each an ordinary goal run with `parent_id`. The children start in the order of
the robot ids.

- A robot that cannot take part (offline, busy, or refused by its capabilities) is left out: its
  child
  is a run in the state `refused` with the reason. If no robot can, the group is `refused`; it is
  judged only once every child exists, so an early refusal does not end it while a later robot runs.
- If a robot is **held** by another client, the children already started are cancelled and the
  group is `refused`, naming the robot (RFC-0017 §3.5.3).
- The group ends when its children have. `each`: `reached` or `done` when every robot that took part
  did, one state for all when they ended alike, else `failed` with each robot's state in `reason`;
  `result` is `{robot: {state, reason, result, run}}`. `any`: the winner's state, `result` is
  `{winner, result, robots}`; when no robot reaches it, as for `each`.
- STOP of one robot ends its child `cancelled` and the group goes on with the others.

### Goals in words

`POST /plan` returns `{plan: {goals: [{goal, read_back}], dropped, source, llm_configured,
confirm_required, message, site}}`. The goals are proposals: each is a valid goal, read back in
words, and nothing runs until the operator starts it (`POST /goal-runs` with the goal). The
**phrase matcher** (no model, always there) understands "go to the kitchen" (an area), "go to my
desk" (a label), "go to the fridge" (a kind), "go to 1.5, 0.5", "explore" and "explore the
kitchen", "take an inventory" and "inventory of the study", with "without touching anything" adding
the guardrail `contact`. It matches against the site's own areas, labels and kinds and the kinds
the robots' recognisers know. Only when it finds nothing, and an **LLM planner is configured**, is
the model asked. The LLM is off unless `planner.json` sits beside the robot files:
`{"base_url", "model", "api_key_env" | "api_key_file", "timeout_s"}`, an OpenAI-compatible chat
completions endpoint. What the model says is validated like any goal: an unknown kind, field or
guardrail is dropped (listed in `dropped`), and a plan's guardrails only add to the site's and the
robot's. The planner module imports no robot code: it cannot drive, stop or fire.

### A goal run

`{id, goal_id, goal (a copy), robot, site, target, state, reason, progress, result, broken,
guardrails, conditions, run_key, watch, expect, as_expected, created_at, started_at, ended_at,
parent_id, share, client, facts, no_verdict}`. `client` is the name of the API client that started
the run (the client name as for STOP: a token's, else `client` in the body, else `X-Client`, else
`api`); `parent_id` is the group run a child belongs to (null for any other), and `share` is set on
the group run itself and null otherwise (above); `no_verdict` is described below with the states. A
group run also has `robots` and `children`. A run whose cancel the navigator has taken and that has
not ended yet has `cancel_requested_at` (wall time, "cancelling") in every read; kept in memory
only, so a restart, which ends the run, drops it. `facts` is what the robot was read to be when the
run started (`GET /robots/{id}/facts`, read again at the start; the older reading if that read
failed, with its `read_at`; null for a robot that reads none), so a run says what the robot ran.

States: `queued`, `running`, then one of the navigator contract's ends
([`libs/runner/CONTRACT.md`](https://github.com/chipi/robotics-lab/blob/main/libs/runner/CONTRACT.md)):
`reached`, `done`, `refused`, `not_found`, `timeout`, `stalled`, `stopped_by_guardrail`,
`cancelled`, `interrupted`, `failed`. `reason` says why for every end that is not `reached` or
`done`.

- `reached` and `done` are the successes: `done` is for `explore` and `inventory`, which have no
  target to reach and end `done` whether no frontier is left or the budget is spent.
- `refused`: the run could not start (a capability the robot lacks, the robot is held, no path, an
  area that is not there). It is an ended run.
- `timeout`: the time limit of `done_when` was spent before the goal was reached. `stalled`: the
  robot stopped getting closer by its own map (its belief, not the truth).
- `failed`: anything else the navigator could not do: an error, the robot trapped, an object found
  but not got to, a navigator answering a state its contract does not have, a `goal.start` the
  navigator never answered (it may have started the goal: Mission Control sends it a `goal.cancel`
  and says so in `reason`; a `refused` run is one the navigator answered it would not start).
- `stopped_by_guardrail`: a guardrail broke; `broken` is `{name, detail}`. Not the same as `failed`.
- `not_found`: an object goal whose exploring ended without finding it.
- `cancelled`: `cancel`, or a STOP (the latch). `interrupted`: a takeover, the robot stopped
  answering, or Mission Control restarted while the run was `queued` or `running` (at start every such
  run, and its group, ends so, and each robot that had one is told to cancel on its navigator, for up
  to 3 s in all).
- `as_expected` is null while running, then true when the end matches `expect` (`reach`: `reached`
  or
  `done`; `refuse`: `refused`). It stays null for a run that has **no verdict**: the navigator
  raised
  `rtf_low` (its runner measured the simulator under real time:
  [libs/runner/CONTRACT.md](../../libs/runner/CONTRACT.md),
  1.6), so the run's timing and truth pairing are not what they say. The run keeps the state the
  navigator gave it, and `no_verdict` says why (`rtf_low: ...`); it is null for every other run.
- **The simulator-first flag.** A goal runs on the real robot only after a rehearsal, unless it says
  `sim_first: false` (on by default since 4e E1: absent is true for a real robot; false is kept, as
  the opt-out; the page's box is ticked and always sends it). The rehearsal is a run of the same
  goal
  in the simulator that ended as expected, within 24 h. A run is *real* when its `target` is `real`,
  or its robot is a registered robot whose variant is `real`; a goal run on any other is a simulator
  run and is not held to the flag. A run *rehearses* when it ran the same goal content (its
  `version`: everything but `name`, `folder` and `sim_first`: an edit drops it, a rename keeps it),
  `target` `sim`, on a robot of the same registered kind in the `sim` variant, for the same site,
  ended with `as_expected` true and a verdict, within 24 h; the newest is named. Without one the run
  is `refused`, `reason` saying which robot to rehearse on. Every run on a real robot records
  `conditions.rehearsal`: `{flagged, state: "rehearsed" | "not_rehearsed", run (the simulator run
  that rehearsed it), robot, goal_version, rehearse_on}`; for a goal with `sim_first: false` it is
  information, never a refusal. A rehearsal is not used
  up. A group's robots are held one by one (a child run refused).
- `progress`: `elapsed_s`, `pose`, `area` (the area it believes it is in, by the operator's
  outlines,
  or null), `guardrails_ok`, `distance_left_m`, `plan` (additive, only when the navigator reports
  one: `[[x, y], ...]`, the path it is following, in the frame of `pose`; the fake's is the
  straight line to its target; the home map draws it, with the run's goal point and the robot,
  while the run is live), and for exploring `waypoints_visited`, `cells_explored`. Written at
  most once a second.
- `result` by kind: `go_to_object` `{object: {id, kind, x, y, label, frame}, stand: {x, y, yaw,
  frame}}`
  (the id is the site's stable one); `inventory` `{areas: [{area, name, objects}], none_defined,
  cells_explored, objects_found, ended_by}`; `explore` `{cells_explored, objects_found, ended_by}`
  where `ended_by` is `no_frontier_left` or `budget`; `point` and `go_to_area` none.
- `conditions`: `{done_when, not_checkable}`; `not_checkable` lists the `done_when` keys the robot's
  navigator cannot check. A run also keeps, when it had them, `start_pose`, `map_mode` and `map`
  (the stored map's id), and `rehearsal` for a real run (above).
- `run_key` and `watch` are null for the fake robot: it writes no Observatory run.

### Guardrails

A goal's `must_not` is a list of names or `{name, limit}` objects. At every run the robot's own
(its file), the site's and the goal's are merged: a goal can add and never remove or loosen, and of
two limits of one name the stricter wins. The run's `guardrails` is the merged list, each entry with
`from` (the levels that name it). The robot's navigator checks them while it runs.

| Name | Limit | Stricter |
| --- | --- | --- |
| `contact`, `fall`, `stuck` | none | |
| `time_limit` | `seconds` | smaller |
| `max_speed` | `mps` | smaller |
| `drop_clearance` | `m` | larger |
| `no_go_area` | `area` (an area of the site) | |

`drop` is accepted as `fall` and `stall` as `stuck` (RFC-0014 §3.4.1's example). A goal that needs a
guardrail the robot's `capabilities.guardrails` does not list is `refused`, naming it.

## Sites, areas and objects

Several sites, any kind of place (`kind` is free text). Ids are slugs of the name and do not change
when it does. **Only the operator's calls create, change or delete an area;** a goal run never does.

| Call | Meaning |
| --- | --- |
| `GET`, `POST /sites` | list, create `{name, kind?, map?}`: `kind` is optional (default `place`), and `map` is a map import body (below): the site and its first map are made in one transaction, a refused map leaves no site, `201 {site, map}` (an ad hoc site, RFC-0040 section 3.1; this call takes the map bound, 16 MB). A site is `{id, name, kind, frame, dock_pose, counts: {areas, objects, labelled}, maps, default_map}`: `maps` the number of its maps (retired ones not counted), `default_map` the id of its default map or null (RFC-0040, "A site's maps" below) |
| `GET`, `PUT`, `DELETE /sites/{s}` | read, change `{name?, kind?}`, retire (refused while a robot is at it) |
| `GET`, `POST /sites/{s}/maps` | a site's maps (below): list `{site, frame, maps: [map]}` (`?retired=1` includes the retired ones); import a grid file `{name, yaml, pgm, sha256?, anchor?, provenance?}`, `201 {map}` |
| `GET`, `PUT`, `DELETE /sites/{s}/maps/{m}` | read `{map}` (a retired map too); change `{name?, default?, anchor?}`; retire (never a delete) |
| `POST /sites/{s}/maps/save` | keep a finished goal run's live map as a map of the site: `{run, name?, parent?, default?}`, `201 {map}` ("Save a run's live map" below) |
| `GET /sites/{s}/maps/{m}/files/yaml`, `.../files/pgm` | the stored pair, as it was uploaded (`text/yaml`, `image/x-portable-graymap`) |
| `GET /sites/{s}/maps/{m}/files/original` | a floor plan's picture, byte for byte as received (`image/png`, `image/jpeg`, ...); `404` for a map with none |
| `GET /sites/{s}/maps/{m}/image` | the stored grid as a PNG, in the map's own frame (occupied dark, free near white, unknown grey, the first row the top: the page places it by the anchor) |
| `POST /floor-plans/preview` | a floor plan body (below, without `name`, `source`, `anchor`, `accept_leak`): what it would become, stored nowhere, no site needed: `{preview: {png (base64), width, height, resolution_m, origin, extent_m, metres_per_pixel, rotation_rad, image_size, free_cells, occupied_cells, unknown_cells, free_area_m2, leaks}}` |
| `GET`, `POST /sites/{s}/areas` | list (with the object ids in each), create `{name, type?, outline}` |
| `GET`, `PUT`, `DELETE /sites/{s}/areas/{a}` | read, change `{name?, type?, outline?}`, delete |
| `POST /sites/{s}/areas/{a}/merge` | `{other, name?, type?, outline?}`: `other` is folded in; the outline is the convex hull of both unless given |
| `POST /sites/{s}/areas/{a}/split` | `{line: [[x, y], [x, y]], name, name_kept?}`: the area keeps the left of the directed line, a new area `name` takes the right |
| `GET /sites/{s}/areas/at?x=&y=` | which area holds the point (of nested areas the smallest), or `area: null` and `message: "none defined"` |
| `GET /sites/{s}/objects` | `[{id, kind, label, x, y, frame, parts, confirmed, landmark, confidence, n, unique, first_seen, last_seen, seen_by, evidence, area}]` |
| `POST /sites/{s}/objects/{id}/label` | `{label}` (null clears); unique in the site, case-insensitively |
| `GET /sites/{s}/inventory` | the confirmed objects by area, and `none_defined` |
| `POST /sites/{s}/export` | the site, the operator's areas, its labelled objects and its guardrails as one JSON document: `{bundle}` with `format: "mission-control-site"`, `version: 1`, `site`, `areas`, `objects`, `guardrails` (no-go areas by name), and `maps` (additive: `[{name, sha256, source}]` of the site's maps, a list only: no file is in it, the pair downloads from `.../files`; an import ignores it). Objects nobody named are not in it |
| `POST /sites/{s}/import` | `{bundle}` (or the bundle as the body), merged into this site, all or nothing. An area of the same name has its type and outline replaced; a labelled object joins an unnamed object of its kind within the association gate and names it, else becomes a new confirmed object; a label another object here has is skipped and reported; the guardrails are added. Returns `{imported: {areas: {created, updated}, objects: {created, labelled, skipped}, guardrails}}`; a file that is not a site file is `422 bad_bundle` |
| `GET`, `PUT /sites/{s}/guardrails` | `{guardrails: [...]}`, including `no_go_area`; an area that a guardrail names is not deleted, merged away or split |

An **outline** is a list of at least three `[x, y]` in the site frame, simple (no crossing), with an
area above zero; it is stored counter-clockwise. A split line must cross the outline in exactly two
places and miss every corner. An object's `area` is the outline that holds its position, by
geometry,
or null.

Objects get Mission Control's own stable ids (`obj-1`, ...). A run's objects are merged into the
site's:
the same kind within 0.5 m (1.5 m for a kind the navigator calls unique) is the same object, and a
label is never touched by a merge.

### A site's maps

A map (RFC-0040 section 3.1, step S3) belongs to one site: a record and a pair of files, a ROS
`map_server` PGM and YAML. It never changes. Its name, whether it is the site's default and where
it sits in the site frame (`anchor`) can be changed; its files cannot, and a revision is a new map.
The pair is kept exactly as uploaded in `<state>/site-maps/<sha256>/` (read-only; `--state`), under
the sha256 of the pair (the YAML's bytes, a NUL, the PGM's bytes: `runfile.gridfile.pair_sha256`),
so the same pair imported twice, under any name, anchor or site, is one folder, never written
over. A site has any number of maps and at most one default. A retired map leaves the list and the
site's count and is never the default again; its record and its files stay, since a run's record
names the map it used by its sha256.

| Field of a `map` | Meaning |
| --- | --- |
| `id`, `site`, `name` | the id is a slug of the name, unique in the site for good (a retired map's id is not reused); names are unique among the site's maps that are not retired, case-insensitively |
| `source` | `grid_file`, an exported occupancy grid; `floor_plan`, an image converted here (S4); `live`, a goal run's map, from the save call (S6); `scan` is a later step's (S5) |
| `original` | the file as received: `{format, sha256}` for a grid file (the stored pair); `{format, name, sha256, bytes, file, width, height}` for a floor plan (the picture, kept in `<state>/site-originals/<sha256>.<ext>`, read only) |
| `format`, `frame` | `"pgm+yaml"`; `"site"`, always |
| `anchor` | `{x, y, yaw, by}`: the pose of the file's frame (where its YAML `origin` is given) in the site frame, metres and radians; `by` is `identity` (the import gave none: the file's frame is the site's; or the run was placed with a start pose: below), `hand` (placed by the operator), or null (a saved live map of a run that was not placed: no place in the site frame yet) |
| `resolution_m`, `width`, `height`, `origin` | the grid as stored: metres a cell, cells, and `[x, y]` of the lower-left corner in the file's frame |
| `created_at`, `sha256` | when it was imported (wall clock) and the pair's sha256 |
| `provenance` | the object the import gave, as given (`{}` when none); for a floor plan what the server made of the operator's marks: `{scale: {from, to, length_m, metres_per_pixel}, origin, x_axis, inside, resolution_m, wall_below, leaks, free_cells, occupied_cells}`; for a saved live map, the save's (below) |
| `parent` | the map this was revised from, or null (a save sets it: below) |
| `default`, `retired` | booleans |

**Import** (`POST /sites/{s}/maps`): `name` (required), `yaml` (the YAML file's text, UTF-8) and
`pgm` (the PGM file, base64 in the standard alphabet with no line breaks), both required; `source`
(`grid_file`, the default); `sha256` (optional: the pair's as the sender computed it, refused unless
it is the pair received); `anchor` (`{x, y, yaw?}`, placed by hand; else the identity); `provenance`
(an object). Any other key is refused. The pair is read whole by `runfile.gridfile` before anything
is kept: the YAML subset it takes (six flat keys, trinary mode, `origin` with a yaw of 0), a binary
8-bit `P5` PGM whose size is the header's. This call alone takes a body of up to 16 MB (the others 1
MB). The answer is `201 {map}`. **Change** (`PUT`): `name`, `default` (true makes it the site's
default and takes the default from the map that had it; false leaves the site with none) and
`anchor` (`{x, y, yaw?}`, so `by` becomes `hand`); anything else is `422 invalid`. A map whose
`anchor.by` is null is not made the default (`422 map_not_placed`) until an anchor is given, in this
call or an earlier one. **Retire** (`DELETE`): `200 {ok: true}`; `409 map_in_use` while a queued or
running goal run of the site names the map in its `conditions.map` (a run with `map_mode: "prior"`
sets it: "Goals" above), `404` for a map already retired. A retired map can still be read (`GET`)
and its files downloaded, but a run cannot name it (`409 map_retired`).

| Answer | When |
| --- | --- |
| `404 not_found` | the site or the map (`what: "map"`), a retired map for a change or a retire, a file that is not `yaml` or `pgm` |
| `409 name_taken` | an import or a rename to the name of a map the site has |
| `409 no_store` | an import when Mission Control has no state folder to keep the file in |
| `409 map_files_damaged` | an import of a pair whose folder exists and no longer reads as its sha256, or a download of such a map: nothing is overwritten or served |
| `409 map_in_use` | a retire (above) |
| `413 too_large` | a body over 16 MB (over 1 MB for the other calls) |
| `422 floor_plan_leaks` | a floor plan whose fill reaches the picture's edge (above) |
| `409 no_image_reader` | a floor plan or a preview when Pillow is not installed |
| `422 bad_map` | a field of the import that is missing or not of its type, a key it does not take, `pgm` that is not base64, a YAML or PGM the reader refuses (the message names the file and the rule), a `sha256` that is not the pair's (the message gives both), a `source` that is not `grid_file` or `floor_plan` |
| `422 bad_anchor` | an anchor that is not `{x, y, yaw?}` of finite numbers |
| `422 invalid` | an empty `name`, `default` that is not a boolean, a key a change does not take |
| `422 map_not_placed` | `default: true` on a map whose `anchor.by` is null, in a change or a save; and a run naming such a map as its prior map (`POST /goal-runs`, `/goals/{id}/runs`). The Goal panel's Map choice does not offer one |

**A floor plan** (`source: "floor_plan"`, step S4, `runfile.floorplan`; Pillow, the `runfile[maps]`
extra): `name`, `image` (the picture file in base64: PNG, JPEG and what Pillow reads; at most 40
million pixels), `scale {from: [u, v], to: [u, v], length_m}` (two points on the picture and the
distance between them), `origin [u, v]` (the point that is the map's origin), `inside [u, v]` (a
point in the middle of a room: the free space is a flood fill from it), and optional `x_axis [u, v]`
(a point along +x from the origin; default the picture's right), `resolution_m` (the cell, default
0.05, 0.005 to 1), `wall_below` (a grey level, 1 to 255, default 128: darker is wall), `image_name`,
`anchor` as for a grid file and `accept_leak`. Points are the picture's own pixels, u right and v
down from its top left corner, after the camera's EXIF turn (what a browser shows). Wall cells are
occupied, the fill's cells free, everything else (outside the building, shut-off rooms, off the
picture) unknown; a cell is a wall when any sample of it is. The result is stored as an ordinary
pair (`floor_plan.pgm` and `map.yaml`), the picture beside it. A fill that reaches the picture's
edge is `422 floor_plan_leaks` unless `accept_leak: true`. Other answers: `422 bad_map` for a
picture Pillow does not read, a scale of two equal points, a length not above zero, a point outside
the picture or `inside` on a wall, a map of over 1500 cells a side, a key it does not take (`yaml`,
`pgm` and `sha256` are a grid file's); `409 no_image_reader` when Pillow is not installed.

#### Save a run's live map

`POST /sites/{s}/maps/save` `{run, name?, parent?, default?}` keeps the map a finished goal run
built as a map of the site (RFC-0040 3.2.5, 3.4, step S6): `201 {map}`, `source: "live"`. `run` is a
goal run's id (Mission Control's, a whole number); `name` defaults to `"<robot> run <id>"` and is
unique as an import's is; `parent` is the id of a map of this site (a retired one too) that this one
revises, never inferred; `default: true` makes it the site's default in the same call (default
false: a revisit does not replace the default, the operator's click does, Q6).

Where the grid comes from: Mission Control asks the Observatory (ADR-0038 rule 4: runs are read
through its API, never its files) for the run (it is read once its `status` is `ended` or `stopped`:
a goal run ends before the Observatory has followed the run to its end record), its `state` (the
last tick and the map in force at it, `world_index`) and then the `frames` of that tick, which hold
the map: the last grid the navigator recorded, in the belief's frame, `?` unknown, `.` free, `#`
occupied, row-major from the lowest y. The Observatory is the robot adapter's `observatory` (the
duck's), else the installation file's; it is read on this machine's network, so a save needs one
running. The grid is written as a PGM and YAML (`runfile.gridfile.encode`, the image `map.pgm`) and
stored exactly as an import is, so the same grid saved from two runs is one folder.

The anchor rule: a run that was given a `start_pose` had its belief placed in the site frame, so its
grid is in the site frame already and the anchor is `{x: 0, y: 0, yaw: 0, by: "identity"}`. A run
with none is in the robot's own frame: its anchor is the same numbers with `by: null`, the map is
saved and listed, and it is not made the default or planned on until the operator gives it an anchor
(`PUT .../maps/{m}`, `by` becomes `hand`). A robot whose run set the site's dock is not treated as
placed (only a start pose is).

The map's `provenance`: `{goal_run, run_key, robot, start_pose, from: {t, world}, observatory,
mapper}`: the run, its Observatory key, its start pose (or null), the tick and map index the grid
was read at, where the Observatory was, and the robot's profile `localisation.source` (the duck's
`mapd`; null when not known).

| Answer | When |
| --- | --- |
| `201 {ok, map}` | saved |
| `404 not_found` | the site, the goal run or the `parent` map |
| `409 run_not_finished` | the goal run is queued or running: its map is not final |
| `409 already_saved` | a map of this site not retired was saved from this run (`map`: its id) |
| `409 no_run_key` | the goal run never started, so the Observatory has no run |
| `409 run_not_final` | the Observatory still reads the run as `live`: try again in a moment |
| `409 run_broken` | the Observatory reads the run as `broken` |
| `409 no_observatory` | none is named for the robot or in the installation file |
| `409 run_not_in_observatory` | the Observatory has no such run |
| `409 name_taken`, `409 no_store` | as an import's |
| `422 bad_run` | `run` missing or not a whole number; the run is of another site |
| `422 not_a_live_map` | the run planned on a map it was given (`conditions.map_mode` `prior` or `scene`), its robot has no map of its own, or it is a group |
| `422 no_live_map` | no map in force at the run's last tick, no ticks, or a map with no known cell |
| `422 map_not_placed` | `default: true` for a run with no start pose |
| `422 invalid` | a key the call does not take, `name` or `parent` that is not text, `default` that is not a boolean |
| `502 observatory_unreachable`, `502 observatory_bad_answer` | the Observatory did not answer (the message names where), or its answer is not the run, `state` and `frames` the Observatory's contract gives (or the run is another goal run's) |

Not in this step: a scan import (S5), the page's "Save this run's map" button and the site's extent
for a robot with no map. The MCP server calls none of these, and its run tools take no `map_mode` or
`map`.

## The event stream

`GET /api/v1/events` is server-sent events. Each event is `id: <seq>`, `event: <kind>` and `data:`
the
JSON `{seq, t, kind, robot, ...}`. Query:

- `since=<seq>`: replay what the ring (the latest 5000) still holds after it, then go live.
  Without it the stream starts from the `Last-Event-ID` header (a browser's EventSource sends it
  when it reconnects), else from now. When the ring no longer holds all of it, or the id is ahead of
  the server's own (Mission Control restarted since the client last saw it), an `event: gap` comes
  first and the ring is replayed from its start.
- `robots=a,b`, `goal_run=<id>`: filters.
- `state_hz=<n>`: lowers the state rate of this subscription. It cannot raise it above the robot's.

| Kind | When |
| --- | --- |
| `state` | each robot's status at its `rates.state_hz` (default 2): `pose`, `velocity`, `mode`, `battery_pct`, `link`, `flags`, and `joints` `{name: radians}` when the robot reports them (the duck: robotd's angles under the profile's `joints.names`; with `joint_targets`, `joint_velocities` and `joint_currents_ma` beside them when robotd sends them; the NXT: `left`, `right` and `shooter`, nxt-web's measured motor angles; the EV3: `left` and `right`, its gate's; the EV3 also sends `joint_velocities` {name: rad/s}, `joint_ports` {name: port letter} from its gate's `motors`, and `joint_powers` {name: percent}, the duty cycle it was last told, a power and never a `joint_targets`, which holds angles); the NXT adds `sensors` (see `GET /robots/{id}`) and raises `anomaly` events itself: `low_battery` (major, under 20 %, for every robot that reports a percent: see `battery` above), `link_lost` (major), `deadman_stop` (major) and `obstacle_stop` (minor), source `robot` |
| `map` | when a robot's map changes, at most `rates.map_hz` (default 1) |
| `robot-online`, `robot-offline` | a change, with the error |
| `lock` | the gate's log: `event` is `acquired`, `refused`, `released`, `expired`, `taken_over`, `lease_ended`, `stop`, `stop_failed`, `not_watched`, `disconnected` (a holder dropped), and `holder` (a remote gate's poll: who holds it now, none included) |
| `stop`, `stop-all` | every STOP, with the client's name |
| `goal-run` | a state change or progress, with `goal_run` |
| `decision` | the navigator's decisions with their reasons, with `goal_run` |
| `anomaly` | an anomaly the navigator raised (`anomaly`: RFC-0019's record, its `t` the run's clock), with `goal_run` and `watch` (the Observatory's page for the run at `#t=`); the kinds the runner and the robot's own guards add are below |
| `objects` | objects merged into a site (`changes`) |
| `object-named` | an operator's label |
| `error` | something a robot's loop raised, with `message`; counted, and logged by telemetry |

A comment line `: keepalive` comes every 15 s.

`GET /api/v1/events/recent?since=SEQ&kinds=a,b&robot=ID&limit=N` is the ring as one JSON answer,
`{ok, events, seq, gap}`, for a client that cannot hold a stream (the MCP server's `get_events`).
Read only; it is not the stream and does not replace it. `events` are the same `{seq, t, kind,
robot, ...}`, oldest first; `seq` is the bus's newest number. `kinds` and `robot` filter before
`limit` (1 to 1000, default 100). With `since`: the first `limit` events after it (read on from the
last `seq` you saw); without: the newest `limit`. `gap` is true when the ring no longer holds all of
what follows `since` (or, without `since`, once it has dropped any), or `since` is ahead of the bus
(a restart): the ring holds only the latest 5000 events, state events included, so older ones are
gone. `422 invalid` for a `since` or `limit` out of range.

### Anomalies from a run: `robot_guard`, `rtf_low`

Mission Control has no code of its own for any anomaly kind. Each one the navigator reports in
`goal.status` is stored with the goal run (`anomalies` of `GET /goal-runs/{id}`), sent as an
`anomaly` event and counted in the robot's `alarms` of the last minute, whatever its kind; the
page's readiness card counts a major or critical one. Two kinds matter for what a run means:

- **`robot_guard`** (navigator contract 1.7; source `robot`; `values {guardrail, detail,
  enforced}`): the robot's own sensors broke a guardrail (`fall`, `contact`, `drop_clearance`).
  `enforced: true` is **critical**: the runner has no truth for that name (a robot with no truth,
  such as the real duck, lists it in `not_enforced`), so the robot's sensors are the only evaluate,
  and the run ends `stopped_by_guardrail` with `broken {name, detail}`. The critical alarm makes
  the robot not ready for 60 s. `enforced: false` is **minor**: a truth is present and evaluates;
  the robot's check only records what it would have done (once per guardrail per goal), the run
  is not stopped by it, and the readiness card does not count it. Where the truth agrees, its
  `guardrail_broken` is the critical alarm.
- **`rtf_low`** (contract 1.6; source `harness`, minor): the runner measured the simulator
  under real time. The run goes on and has no verdict (`as_expected` null, `no_verdict`; see
  A goal run).

A navigator below 1.7 never raises `robot_guard`; a robot-side stop is then only the run's
`stopped_by_guardrail`.

## Telemetry

Mission Control sends what its event bus sees to the operator's observability stack
(OpenTelemetry over OTLP/HTTP; `telemetry.py`, design in
[TELEMETRY-RETENTION-DESIGN](https://github.com/chipi/robotics-lab/blob/main/docs/wip/TELEMETRY-RETENTION-DESIGN.md)).
It is **off** unless the installation file has a `telemetry` block (`environment`, and at least
one of `traces`, `metrics`, `logs`: an http(s) URL each; `metrics_interval_s`, 5 to 300, default
15). The file is read once, at start: a change needs a restart; a bad file prints one line
(`telemetry: off (...)`) and Mission Control still starts. The service is `mission-control`.
Nothing here is an API: no route, no reply changes, and a telemetry failure never reaches a
caller.

The hook is one listener on the bus. It runs on the emitting thread, only hands points to a
queue (a point the sink cannot record is counted as dropped), and catches everything: it never
blocks and never
raises. Every point of a robot carries `robot_id`, `robot_kind` and `host_kind`, from the
adapter type: `duck-sim` is `legged` on `pollen-duck-sim`, `duck-real` `legged` on `microduck`,
`nxt-web` `tracked` on `nxt-brick`, `fake` `fake` on `fake`; any other type is `unknown`.
Python's `mission_control` logger goes to the logs signal too.

| Event | Metrics | Spans | Log record (`kind`) |
| --- | --- | --- | --- |
| `robot-online`, `robot-offline` | gauge `robotics_lab.robot.online` 1 or 0 | | `robot-online` (info), `robot-offline` (warn, with the error) |
| `lock` | gauge `robotics_lab.robot.lock_held` 1 or 0: `acquired` and a gate's `holder` poll with someone set it, `released`, `expired`, `taken_over`, `lease_ended`, a gate's `disconnected` and a poll with nobody clear it | | `lock` (info, with `event`); `refused`, `not_watched`, `stop` and `stop_failed` leave none |
| `goal-run`, first `running` of a run | gauge `robotics_lab.goals.active` per robot | `goal.run` opens (`goal_run`, `run_key`, `client`) | `goal-run`, `state` running |
| `goal-run`, an end | counter `robotics_lab.goals` (`state`); histogram `robotics_lab.goal.duration` in seconds (`state`) from the run's `running` to its end; the active gauge | the span closes: error status for `failed`, `stalled`, `timeout`, `not_found`, `stopped_by_guardrail`, `interrupted`, or any end with a `broken` must-not; `reached`, `done`, `cancelled` and `refused` are not errors | `goal-run` (warn for an error end, else info; `reason`) |
| `goal-run` `refused` (it never ran) | the counter | a `goal.refused` span of no length (`reason`, `client`) | as above |
| `anomaly` | counter `robotics_lab.anomalies` (`anomaly`, `severity`, `source`) | an `anomaly` event on the goal run's span | `anomaly`, at the anomaly's severity |
| `stop` | counter `robotics_lab.stops` | | `stop` (info if `confirmed`, else warn) |
| `stop-all` | none: each robot's own `stop` is counted | | one `stop-all` (warn if a robot was not confirmed) |
| `error` | counter `robotics_lab.errors` | | `error` (error) |

A goal on several robots (`share`) has no signal of its own: its children, one per robot, do.
A severity the stack does not know is sent as `info`.

## The MCP server

`mission-control mcp [--url http://127.0.0.1:8060]` (stdio; env `MC_URL`) is the way in for an
outside
agent. It is a client of this API: every tool is one allowed call, and the server calls nothing else
(`ALLOWED` in `mcp_server.py`, 42 routes; `tests/test_mcp.py` holds the count). It needs the `mcp`
package,
which only this command imports. [MCP-COVERAGE](../../docs/wip/MCP-COVERAGE.md) lists every route
of this API against the tools, with the reason for each one that is not a tool.

| Tools | Calls |
| --- | --- |
| `list_robots`, `get_robot`, `get_robot_map`, `get_sighting`, `get_robot_description`, `get_health` | the robot reads (the description is the body the page draws; its meshes are binary and not served) |
| `get_robot_facts`, `get_robot_actions` | what the robot is and runs and what it can be asked to do (RFC-0032), read only; `refresh` reads the robot again. No tool runs an action |
| `get_alarms` | the robot's alarm feed of the last minute (`alarms` of `GET /robots/{id}`); there is no acknowledge: an alarm ages out |
| `get_events` | `GET /events/recent`: the recent past from the event ring as one answer (`since`, `kinds`, `robot_id`, `limit`); `gap` true means older events were dropped. Not a stream, and no stream tool exists |
| `acquire_lock`, `renew_lock`, `release_lock`, `drive` | the lock and manual driving, as the client `mcp-agent`; `drive` is refused for a real robot without the operator's switch |
| `stop_robot`, `stop_all` | STOP: always accepted, never needs the lock |
| `list_goals`, `get_goal`, `create_goal`, `run_goal`, `run_adhoc_goal` | the library and runs; `run_goal` and `run_adhoc_goal` take `start_pose` (a placed start; the first one a site sees is its dock, in `get_site`) |
| `list_runs`, `get_run`, `cancel_run`, `save_run` | goal runs; a real run's `conditions.rehearsal` is the simulator-first state. `list_runs` takes `limit` and `before_id` and says `more`; `get_run` takes `decisions_since`; `get_robot_map` takes `max_cells` (default 10000 for the agent: a larger grid comes back coarser, null for the full one) |
| `list_sites`, `get_site`, `list_areas`, `get_area`, `area_at`, `list_objects`, `get_inventory`, `get_site_guardrails`, `export_site` | the sites, read only |
| `label_object` | name an object (RFC-0014 §3.5.2) |
| `get_profile`, `get_profile_version`, `diff_profile_versions` | the robot's profile versions, read |
| `use_profile_version` | make a saved version current again (`PUT .../profile/current`); a real robot only with the operator's switch |
| `get_calibration` | the procedures and the latest run, read |
| `start_calibration`, `cancel_calibration`, `keep_calibration` | start, end and keep a run (`odometry_scale`); start and keep a real robot's only with the operator's switch |

An API error is a tool error whose text is `code: message`, so an agent can read why. What an agent
may not do, and how:

- **Fire** (O21, RFC-0014 §3.8): there is no tool for it and no allowed route could do it.
- **Take a robot another client holds** (RFC-0017 §3.5.7): there is no takeover tool; the client
  name
  is fixed by the operator (`--client` or `MC_MCP_CLIENT`, default `mcp-agent`) and no tool takes
  one.
  A held robot is refused to the agent, naming the holder.
- **Draw, change or delete areas, make or delete sites, import a site, set a site's guardrails,
  assign a robot to a site** (RFC-0014 §3.5.3: the operator's): not tools, not allowed routes.
- **Write a profile** (save, import): a profile carries the robot's limits, which a goal may only
  add
  to. Not tools, not allowed routes; an agent reads versions, diffs them, chooses among the saved
  ones
  and keeps what a calibration measured (the procedure's bounds still apply). Nor give a calibration
  the operator's tape (`reference`), discard a run, edit or retire a goal, plan in words (`/plan`),
  or touch tokens.
- **Run on a real robot** (RFC-0014 §3.8, RFC-0002 §3.5): `target` is `sim` unless the operator
  started the server with `--allow-real` or `MC_MCP_ALLOW_REAL=1`; anything else is refused before
  the
  call leaves the process. Without the switch, `drive`, `run_goal`, `run_adhoc_goal`, a calibration
  start or keep and `use_profile_version` are also refused for a robot whose `real` (in `GET /robots`
  and `GET /robots/{id}`) is true, whatever `target` says: the server reads `real` from the API
  before the call, so `target: sim` does not make a real robot a simulator.
- **Opt a goal out of its rehearsal**: `sim_first: false` in `create_goal` or `run_adhoc_goal` is
  refused before the call leaves the process. `run_goal` also refuses a real run (`target: real`,
  or a real robot) of a library goal saved with `sim_first: false`, with the switch on too: the
  operator runs that goal.
- **Refuse a STOP** or be refused one: not possible; the tools have no limit.

## Per-client tokens

`mission-control serve --require-tokens` (env `MC_REQUIRE_TOKENS=1`; `true`, `yes`, `on` and `all`
in any case mean the same, `0`, `false`, `no`, `off` or empty mean none, and any other value refuses
to start, so a typo never turns tokens off) makes every call carry a token that names its client:
`Authorization: Bearer mc_...`, or `?token=` on the event stream, which a browser cannot give a
header. It refuses to start while no token exists. Without the flag nothing changes: every call
works and a client names itself in the body.

- **A token for actions only** (RFC-0024 question 4): `--require-tokens actions` (env
  `MC_REQUIRE_TOKENS=actions`). Every read, `GET`, is open, the event stream included (reading and
  watching stay open on the LAN and the tailnet); every call that is not a read (moving the robot,
  the lock, a goal, a site, a profile save, a token) needs one. STOP stays open. `GET /tokens` says
  `required` and `scope` (`all` or `actions`; `null` when none). It refuses to start with no token
  made, as the other scope does. A server before this scope knows only `1`, and `actions` reads
  there as no tokens at all: the deploy's smoke compares `scope` with what it asked.

- **Make, list, revoke**: `mission-control token create --client NAME` prints the token once; only
  its sha256 is kept. `token list` shows id, client and state, never the token. `token revoke ID`
  ends it. Over the API (with a token): `GET /tokens` (`required`, `tokens`: every client's, never a
  secret), `POST /tokens {client}` (201, the token shown once) and `DELETE /tokens/{id}` (a second
  revoke is 409, an unknown id 404). Over HTTP a client makes and revokes tokens of its **own** name
  only: the name of the token the call carries or, when tokens are not required, its `X-Client`
  (else `api`). A token for any other name, and for any name on any robot's takeover list (the
  caller's own included), is `403 forbidden_client`, and so is revoking another client's token; that
  is `mission-control token create --client NAME` / `token revoke ID` on the host, which can name
  anyone. The MCP server cannot reach these routes.
- **Always open, with no token or a wrong one**: STOP (`POST /robots/{id}/stop`, `POST /stop`),
  `GET /health` and the page's own files (it has to load to ask for a token). A STOP with a valid
  token is logged under the token's client, otherwise under the name it gave.
- **The token is the identity**: a lock, a takeover, a goal run and a STOP are recorded under the
  token's client, whatever `client` the body says. A takeover is therefore for the names on a
  robot's
  list only by token. The run carries `client`; so do the `goal-run` and `stop` events.
- **The MCP server** takes `--token` / `MC_TOKEN` and speaks as that client.
- **The page** shows a token box when a call is answered 401, keeps the token in `localStorage`
  (`mc-token`), and STOP and STOP ALL work before any token is entered.
- Tokens are not encryption: over plain HTTP a token is as visible as the tailnet lets it be.

## The page

`GET /` is the page: `index.html` at `/` and the files of `src/mission_control/web/` under `/web/`
(`app.js`, `settings.js`, `bodyview.js`, `readiness.js`, `layout.js`, `palette-verbs.js` and
`style.css`), plain files with no build step, served by the same server.
It is a client of this API and the event stream and has no
call of its own. It shows the robots (online, status, lock holder), the selected robot's map with
the
objects and areas layers, a point goal by tapping the map and the other goal kinds by form, the
library, the goal runs with their progress and decisions (and the map a run planned on), the Goal
panel's Map choice (`GET /robots/{id}/map-choices`: shown at two choices or more, with the reason
for a default that is not the robot's own live map; a run's body carries the choice as `map_mode`
and `map`), area drawing, renaming and deleting, site
export and import, STOP for the selected robot and STOP ALL (always on screen), and a Watch link
that
is disabled while a run's `watch` is null. A robot's card links to its page, `#robot/<id>`
(RFC-0023 D3): six sections, of which Overview (the Readiness card and the header verdict that
follows it, one verdict: ready, check first, not ready or not known, each check with a glyph and a
word: online, its gate, held, the link, the battery (the server's `battery` rule), a status flag, a
major or critical alarm in the last minute, guardrails (ok when the robot's file sets its own
limits, or when it sets none but declares the guardrails it can enforce, `capabilities.guardrails`;
a warning only for a robot with neither), settings; an absent field is unknown, never
ok; from `GET /robots/{id}` and the alarm feed) and Parts (the profile's subsystems, and who holds
the robot) and Facts (what `GET .../facts` read; its Behaviours row is the number of slots and their
names, each slot's artefact and path in a list that is closed until asked)
work, Modules lists the profile's four plugins (`plugins`, each with the block it answers for and
that
block's numbers as the running variant has them; no source reports a plugin's own state to Mission
Control, so each says "live state not reported"), Settings is the profile API as a page (no endpoint
of its own: the versions, a version's profile through `export?version=`, a save, going back, the
diff, export as a download and import of a file): a version block by block with the base beside the
`sim` and `real` variants (the numbers the running variant overrides marked), a form that edits a
copy
of the shown version in one layer (the base or a variant) with each number's unit and its dict's
`measured` and `why`, a refusal shown at the field it names, a save marked "from the next goal",
Body (RFC-0024 step 2) draws the robot's own 3D model from `GET /robots/{id}/description` and
its meshes, posed from the state's `joints`, each joint coloured by the worst alarm in the last
minute
that names it (`joint_overload`, `joint_tracking`, `motor_hot`: its `values.joint`; major and
critical
the error colour, minor the warn colour; the joints not ok are listed in words), and Calibration
(unit A3: the calibration API above) has a card per procedure with its value now and what it sets,
the profile's measured lines under them, and the same side drawer as Settings for a run: the step
guide, the parameters, the run polled while it walks (Cancel), what it measured beside the value
now,
the operator's tape where the runner had no truth, what keeping it changes, and Keep as the next
settings version. three.js is loaded only when
a robot with a description is opened. The shared web library, `libs/web`, is served at `/lib/`
(`/lib/tokens.css`, `/lib/ui.css`, `/lib/fonts/`, `/lib/vendor/`, `/lib/body/` and the other
modules named below). The page fits a 390 px phone. `window.__mc` is a hook for the page test.

**The shared UI.** The pages of Mission Control and of the Observatory are built from the same
library: the design tokens and the one stylesheet of shared components (`tokens.css`, `ui.css`),
the status vocabulary (`status.js`: one glyph, word and colour per status, so a verdict reads the
same in both apps), the command palette (`palette/`), the layout store (`layout/store.js`: panels
and saved layouts, in the browser's storage only), the time model and `freshness` (Mission
Control uses only `freshness`, for how old a robot's state is), the 3D stage and body modules, the
confirm guard (`confirm.js`) and the evidence links to an Observatory moment (`evidence.js`). For
Mission Control that means: a colour or a status comes from the tokens and `status.js`, not from
`web/style.css`; STOP is never behind a confirm and never disabled by staleness, and in the
palette it is the first row but not selected when the palette opens (an Enter on open runs
nothing); and a change to a shared module is a change to both apps. The contracts of each
module and the amendments made after they shipped
are in [LOOK-AND-FEEL-PLAN](../../docs/wip/LOOK-AND-FEEL-PLAN.md) (Frozen contracts, Amendments).

**One origin** (RFC-0024 step 3): the page's addresses are relative (`api/v1/...`, `web/...`), so
the
same page works at `/` here and at `/control/` behind the Observatory, which forwards `/control/...`
to this server as it is (the page, the API, the event stream, the `Authorization` header). The
library stays absolute, `/lib/`: the Observatory serves the same files.

## The simulated duck and the navigator API

The adapter type `duck-sim` (`duck.py`; example `robots.sim/duck-sim.json`) puts two processes
between Mission Control and the simulator, both the runner's (`libs/runner`, RFC-0022):

- **`lab-gate`** (RFC-0017; `duck-gate` for one release): the one door to robotd. Mission Control
  is a client of it as `mission-control`; the lock, STOP and takeover of the API are the gate's own
  (the robot file's `lease_s` and `takeover` do not apply: they are the gate's flags). A robot's
  `lock` is the gate's `who`; `unreachable` appears in it when the gate does not answer, and the
  robot is then offline. A gate socket that is missing at start does not stop Mission Control: the
  robot is offline with the reason (`the gate does not answer at <path>: ...`), Mission Control's
  own connection is made again every 2 s, and the robot comes online when the gate is there.
- **`lab-nav-server`** (O22; RFC-0021 step 6, RFC-0022: `outpost_runner.navapi`; `duck-nav-server` for
  one release): the runner in front of the navigator, JSON-RPC over TCP on loopback (newline
  framed, RFC-0003's shape). It reads the host file and the simulator's truth, serves the simulated
  camera on the host file's camera socket, and starts the robot's navigator API
  (`duck/nav/server.py` for the duck) as its own process with only the robot's sockets; every
  call below passes through to it. The navigator takes the lease from the gate (as
  `lab-nav-server`) at `goal.start` and gives it back at the end. Each goal run's Observatory run,
  `duck/<scene>/mc<id>-<time>`, is the runner's copy of the navigator's run with the truth put in,
  and the guardrails only the truth can check (`contact`, `fall`, `drop_clearance`, the robot inside
  a `no_go_area`) are the runner's. On a host file with `truth_port: null` (a real robot) it has no
  truth: no sampler, no camera server and no `--camera`, no truth guardrails, the official run
  copied
  with no tick paired; a goal that asks for a truth guardrail still runs, and the run records it
  as `not_enforced` (runner.json) and in `evaluator_truth {available, reason, unenforced}` beside
  `evaluator_profile` and `evaluator_scene`, and `build` (the run's build identity,
  apps/observatory/CONTRACT.md); the official run's record also says `official: true` (the
  marker retention keeps by). The navigator is always handed `--profile` (the installation's
  `robots.<name>.profile`, else the registration's) and `--variant` (the installation's
  `robots.<name>.variant`, else `sim` with a truth and `real` without); the evaluator reads the same.

A `duck-sim` robot file is a pointer to the robot's profile (`robot`, `variant`; see Robot files).
Adapter options, each optional: `gate_socket`, `navigator` (host:port), `observatory` (the base of
the Watch links). An address the robot file names is used as it is; one it does not name is this
machine's installation file's (`runfile.installation`: `robots.<robot>.gate`,
`robots.<robot>.navigator`, `observatory`), and the navigator's default is `127.0.0.1:8061`. A gate
named in neither is an error at start saying where to name it. The adapter imports neither the
duck's navigator nor the host library, and opens nothing of the robot's past its gate and its
navigator API. The state is built from robotd's `robot.subscribe` stream through the gate (robotd
has no `robot.state` request); the gate streams each subscriber at its own rate, so Mission
Control's stream never slows the navigator's. Mission Control subscribes at the whole number
`ceil(rates.state_hz)`, at most `rates.max_state_hz`; the gate refuses a rate that is not a whole
number above 0 (`bad_rate`, in its own words, robotd not asked), and a refused subscription is
said as the robot's state error, not waited out. The map is the navigator API's `map` with
`units: "site"` (the grid in true metres, in the frame the latest goal's start pose set) at the
robot's `map_hz`. The pose is the navigator API's `site_pose` of robotd's odometry: the navigator
owns the frame and the scale (navigator contract 1.8), and Mission Control scales and places
nothing. A navigator that answers neither (below 1.8) gives no map and a state with no `pose` and a
`pose_error` saying why; the robot stays online, as its gate answers, and the pose is not made up
from a scale of Mission Control's. When `goal.start` says the navigator runs another version
(another checksum) than Mission Control read (for the joints' names and rates), the goal run gets
a decision saying so, with both versions. `GET /robots/{id}/sighting` is `404 no_sighting` (the
camera runs with a goal, and its sightings are in the Observatory run).

The navigator API, as the server speaks it: navigator contract **1.9**
(`runfile.navcontract.CONTRACT`; the version history is in
[`libs/runner/CONTRACT.md`](../../libs/runner/CONTRACT.md)). What each minor version added, for what
Mission Control does with it: 1.1 `anomalies` in `goal.status`; 1.2 `not_enforced` in `goal.start`;
1.3 the `calibration.*` methods (a navigator below it drives no calibration); 1.4 the robot checks
`contact`, `fall` and `drop_clearance` for a name the runner cannot evaluate; 1.5 `start_pose` (a
navigator below it refuses a run that has one); 1.6 `goal.anomaly` and the `rtf_low` no-verdict run;
1.7 the `robot_guard` anomaly; 1.8 `site_pose` and `map` with `units: "site"` (the one owner of the
frame and the scale); 1.9 `conditions.clearance_m` on a point goal, its own lethal ring in place of
the profile's (Mission Control does not send it yet). A minor version adds and never changes, so
Mission Control accepts any navigator of major version 1 and refuses another major.

| Method | Meaning |
| --- | --- |
| `hello` | `{name, version, contract, kinds, camera}`: asked before every goal; a navigator speaking another major version of the contract is refused, both versions said, and no goal starts |
| `goal.start {kind, params, budget, conditions {done_when, guardrails}, seed {objects, areas}, goal_run {id, name, kind}, not_enforced?, start_pose?}` | `{run_key, profile {checksum, version, source}, placed?}` at once (the profile version the goal runs, as its run records it; `placed {pose, frame}` when a `start_pose` was taken, contract 1.5), or `{error: {code, message, holder?}}`: `held` (another client holds the robot: the gate's own refusal), `busy`, `unknown_kind`, `no_camera` (a goal that looks for objects, on a navigator with no camera), `bad_start_pose` (not three finite numbers, or inside a no-go area the goal carries); `not_enforced` (contract 1.2) is the runner's: the guardrails it cannot check, each a `guardrail_unenforced` anomaly |
| `goal.status {decisions_since, objects_since, anomalies_since}` | `{state, reason, progress, result, broken, run_key, decisions, decisions_n, anomalies, anomalies_n, objects, objects_v}`; `anomalies` the run's since `anomalies_since` (RFC-0019's record, contract 1.1); `objects` is the navigator's whole map, only when it changed |
| `goal.cancel {reason?}` | the navigator stops, ends the run `cancelled`, gives the lease back |
| `goal.break {name, detail}` | the runner's: a guardrail it checks by the truth broke; the run ends `stopped_by_guardrail` |
| `goal.anomaly {kind, summary, values?}` | contract 1.6, the runner's: an anomaly it measured and the navigator cannot see. The one kind is `rtf_low` (`values {sim_s, wall_s, rtf, below}`, minor, source `harness`), sent after 5 s of wall time when the simulator runs under the runner's threshold. It is recorded once per run and comes back in `goal.status`'s `anomalies`; another kind is `{error: {code: "bad_anomaly"}}`, and a goal that is not running ignores it. Mission Control never sends it: it sees the anomaly, and the run has no verdict |
| `runner.status` | the runner's own: `{navigator_pid, truth_connections {checks, max}, goals, last_goal}` |
| `state`, `objects`, `inventory` | what the navigator sees now, while a run is active |
| `map {units?}` | the robot's map (mapd's grid): the active run's, or, between runs, read by the navigator API from mapd; with `units: "site"` (1.8) in true metres, which Mission Control asks for |
| `site_pose {odom {x, y, yaw}}` | contract 1.8: robotd's odometry pose in the site frame, placed and scaled by the navigator (the frame of the latest goal's start pose, the scale that goal ran); Mission Control asks it at each state poll and shows the answer |
| `calibration.list`, `calibration.start {procedure, params?}`, `calibration.status`, `calibration.cancel` | contract 1.3: a procedure the navigator drives, its measurement, and (from the runner) the reference by the truth; Mission Control's calibration routes above are its client (`libs/runner/CONTRACT.md`, 1.3) |

`seed.objects` are the site's confirmed objects (their ids Mission Control's; they come back as
`seed`); `seed.areas` are the operator's outlines `{id, name, type, outline}`. A goal run's
`run_key` is the Observatory run's key and `watch` is `<observatory>/watch/<run_key>`. The
Observatory run carries `goal_run {id, name, kind, robot}` in its record
([`apps/observatory/CONTRACT.md`](../observatory/CONTRACT.md)).

The navigator takes a goal only where the robot's map knows a way: a point or an area in space the
robot has not seen is `refused` ("no path on the map"), as the navigator has always refused it;
exploring first is a goal of its own.

## The real duck

The adapter type `duck-real` (`duck_real.py`, `RealDuckAdapter`; example
`robots.real/duck-real.json`) is `duck-sim` for the Microduck on its own board. The way to the
robot is the same: every command passes the gate (`lab-gate` on this machine, upstream the
robotd socket that `lab-link` forwards over ssh), the navigator API is `lab-nav-server` run from
a host file with `truth_port: null` (so no truth, no truth guardrails and no camera: see above),
and the state is the gate's subscription. The robot file is a pointer too; its adapter block
takes the options of `duck-sim` and `link_dir` (default `~/.cache/duck-real`, where `lab-link`
puts `<robot>.sock`, `<robot>-tof.sock` and `<robot>-map.sock`), and `allow_real_runs` (below).
What differs is that the robot is far away and can go away:

- **The link can be down and Mission Control starts without it.** The ssh window lasts 30
  minutes and the gate exits when its upstream closes. The adapter asks the four sockets (the
  robot's, its depth and map daemons and the gate's: the read-only questions of `lab-link check`,
  every 5 s, on a thread of its own) and while any is dead the robot is **offline**, with the
  failed ones named in the reason. That is a 503 `robot_offline` for a command, never an error
  that stops Mission Control. The gate's socket may be missing at start; Mission Control's own
  connection is made when the gate is there.
- **It never reads the simulator's addresses.** The installation file's entry for the robot
  (`robots.<robot>.gate`, `.navigator`) is used only when it names the variant `real`. The
  defaults are the link folder's gate socket and the navigator `127.0.0.1:8062` (the simulator's
  is 8061), so a gate or a navigator of the simulator cannot answer for the real duck. A
  `duck-real` file on a machine whose installation runs the duck as `sim` does not load: the
  error says to remove the variant from the installation or the robot file.
- **A real run is refused unless the robot file allows it.** `adapter.allow_real_runs` (a
  boolean, default `false`; any adapter may carry it). A robot is real when its profile's variant
  is `real`, or, when its file has no `robot` pointer (it holds the robot itself, as the NXT's
  does), when its adapter is not `fake` (operator, 2026-11-26). The key is what a person writes
  after the first-run safety review
  (`docs/wip/REAL-DUCK-SAFETY-REVIEW.md`). Without it a goal run is `refused` with the reason,
  whatever its `target` (a `sim` target does not make it a simulator run), a drive is
  `409 real_runs_not_allowed` and so is a calibration (it walks with no wall or cliff check).
  STOP is never refused. With it, the goal still needs its rehearsal unless `sim_first` is false.
- **It needs no truth:** the odometry scale is the profile's (the real variant's), the map is
  mapd's through the navigator API, and a calibration's reference is the operator's tape
  (`POST .../calibration/reference`).

With no truth, a goal that names `contact`, `fall` or `drop_clearance` is evaluated by the robot's
own sensors: a break ends the run `stopped_by_guardrail` with a critical `robot_guard` (see
Anomalies from a run). The runner records the three as `not_enforced` in its own check.

## The NXT

`adapter {"type": "lego", "gate_program": "nxt-web", "gate": "127.0.0.1:8001", "full_speed_mps", "full_turn_rps"}`
(`robots.nxt/nxt-1.json`) is the NXT behind `nxt-web`, which is the only process on the brick's
link, so nxt-web is the robot's gate (RFC-0017): its lock, its STOP and its takeover list
(`--takeover-names`) are the robot's, and the file's `control.takeover` and `control.lease_s` do not
apply to it.

**The link is JSON-RPC 2.0 in the gate protocol** (RFC-0033 gap 4), newline-delimited over TCP, to
nxt-web's gate socket (`--gate-host`, default `127.0.0.1`, and `--gate-port`, default nxt-web's HTTP
port plus one). Its HTTP API stays for nxt-web's own page; Mission Control no longer calls it. Both
transports front the one lock in nxt-web, so a lease taken on either is seen on the other. `gate` is
that socket's `host:port`; the registered NXT's address is the installation's
`robots.<robot>.connections.nxt-gate`. The `url` this block used to take is refused with a message
naming `gate`, and an installation that names only `connections.nxt-web` is refused naming
`connections.nxt-gate`: the gate port is not derived from the page's, which would be a guess.
Mission Control sends `hello {client}` first and checks the answered `protocol` with
`robotgate.check_protocol`; a gate of another protocol is refused.

Mission Control is a client of that socket. `POST /robots/{id}/lock` is `gate.acquire` (or
`gate.takeover`) on a connection of its own for that API client, and the lease lives and ends with
the connection (RFC-0017 §3.4); drive is `robot.move` with the two tracks in percent, STOP is
`robot.stop` (never refused; `{ok, confirmed, errors}`), and who holds the lock is `gate.who`,
polled at the state rate (a lease that ended at nxt-web, by its own page's STOP, expiry or takeover,
ends the API's session with nxt-web's reason; a connection that closed ends it as `disconnected`).
A refusal is the error `-32000` with `data {gate: <code>, protocol}`, the codes of the gate. State,
health, the recording a drive session leaves and the facts are `robot.state`, `robot.health`,
`robot.record.start`, `robot.record.stop` and `robot.diagnostics`, which need no lease. The methods
are listed in `apps/nxt-web/README.md`.

`vx` and `vyaw` become the tracks in percent here, not at nxt-web: both tracks at 100 is
`full_speed_mps`, the tracks 50 apart each way is `full_turn_rps`. Those two are the factsheet's
`maximumSpeed` and `maximumAngularSpeed` when the file has them; the NXT's speeds are not measured,
so its factsheet has none and the file sets the two as assumed values (0.3 and 1.5). The state has
`mode`, `velocity` (computed from the tracks), `tracks {left, right}`, `link`, `battery_mv` and no
`pose`; `battery_pct` is null (the voltage to percent curve of the cells is not known).
The registered NXT has a navigator (RFC-0038 step 10): its profile's `capabilities.navigator`
(point goals, `within_s`) gives it one, the core's own (`python -m navcore.generic`, which
`lab-nav-server` starts, from the NXT's registration), reached by the duck's client at the
adapter block's `navigator`, else the installation's `robots.<robot>.navigator`, else
`127.0.0.1:8061`. A goal for it is judged by the simulator's truth in a simulator and runs on a
map the goal names (`map_mode: scene` or a `map`: the free box is refused where the scene has a
hazard it cannot sense, `libs/runner/CONTRACT.md`). It has no map of its own and no recogniser. A
robot file that holds the robot itself and declares no navigator (the old `robots.nxt` file) is
refused as before: a goal for it is a run in the state `refused` ("this robot has no navigator").
It is reached through nxt-web only, never through a device; nxt-web offline is the robot
offline, and STOP is then accepted and not confirmed.

## Robot files

JSON, one per robot, `<id>.json` (RFC-0014 §3.3.1; decided 2026-11-18 from
`docs/wip/ROBOT-FILE-FORMAT-PROPOSAL.md`, VDA 5050 3.0.0 and Open-RMF read). A `factsheet` that is a
subset of VDA's, with **VDA's names verbatim** (camelCase, SI units), and our own snake_case blocks
beside it. An unknown field anywhere is an error naming it; a file of the first format says where
the field went.

| Field | What |
| --- | --- |
| `id`, `label`, `kind` | ours. `id` is lower case, digits and dashes (no `manufacturer` or `serialNumber` until a VDA robot is added); `kind` keys `robots/<kind>/` |
| `robot`, `variant` | a pointer (phase 5 step 1): the robot's registered name (`robotics_lab.robots`). The profile's environment is not the file's: it is the installation's `robots.<robot>.variant`, else `sim` for the `duck-sim` adapter (it runs on a host with a truth; Mission Control does not read the host file) and `real` for any other adapter. A file that names a `variant` other than that is refused, saying which; one that names the same is accepted. `kind`, `factsheet`, `control`, `capabilities`, `guardrails` and `rates` are then the profile's, from the version this machine runs (the installation's `robots.<robot>.profile`, else the robot's own file), and the file may not repeat them; `label` defaults to the profile's |
| `adapter {type, call_timeout_s?, allow_real_runs?, ...}` | ours: `fake`, `duck-sim`, `duck-real`, `lego` (its `gate_program`, `nxt-web` or `ev3-gate`, naming the robot; ADR-0040 decision 10), and each one's options; `allow_real_runs` is a boolean (default false) for a real robot: one whose variant is `real`, or, with no `robot` pointer (the file holds the robot itself, as the NXT's does), any adapter but `fake` |
| `factsheet.typeSpecification` | VDA: `seriesName`, `seriesDescription`, `mobileRobotKinematics` (`DIFFERENTIAL`, `OMNIDIRECTIONAL`, `THREE_WHEEL`, and **`LEGGED`, which is ours** and not in VDA), `localizationTypes` (VDA's list), `navigationTypes` (open) |
| `factsheet.physicalParameters` | VDA: `maximumSpeed` [m/s], `maximumAngularSpeed` [rad/s], `maximumAcceleration`, `maximumDeceleration`, `width`, `length`, each a number above 0. Left out when not measured |
| `factsheet.protocolFeatures.mobileRobotActions[]` | VDA: `actionType`, `actionScopes` (`INSTANT`, `NODE`, `EDGE`), `blockingTypes` (`NONE`, `SOFT`, `HARD`), `pauseAllowed`, `cancelAllowed`; **`irreversible` is ours** (RFC-0003 §2.3) |
| `control {deadman_s, lease_s, takeover, open_methods}` | ours: the deadman (default 0.5 s), the lease (10 to 30 s, default 20), the client names that may take a robot over (default none), and `open_methods`, the robot's own read methods its gate passes without a lease (default none; `gate.*`, `robot.move` and `robot.stop` are refused there). VDA has no control lock |
| `capabilities {sensors, recognisers, localisation, map, navigator, guardrails, skills, description}` | ours: VDA has no field for them. For a robot file that points at a profile, `sensors` is the profile's `sensors` block as a list, `[{id, kind, ...}]`: the entries that carry a `kind` (the duck's two named blocks, `tof8x8` and `camera`, are the navigator's numbers and are not listed) |
| `guardrails` | the robot's own, each of them in `capabilities.guardrails`. A `max_speed` of them may not be above `factsheet.physicalParameters.maximumSpeed`: the file does not load |
| `rates {state_hz, map_hz, max_state_hz}`, `online_after_s`, `teams [names]` | ours |

`GET /robots/{id}` returns `factsheet`, `control` and `capabilities`. The first format's
`capabilities.drive {max_vx, max_vyaw, deadman_s}` is now
`factsheet.physicalParameters.maximumSpeed`
and `maximumAngularSpeed` and `control.deadman_s`; its top-level `lease_s` and `takeover` are
`control.lease_s` and `control.takeover`. There is no VDA adapter.

`state_hz` may not exceed `max_state_hz`, which is what the robot's interface allows. A call that
does not answer within `adapter.call_timeout_s` is abandoned on its own thread and counts as an
error;
a late answer may still arrive, and the robot's deadman covers it.
