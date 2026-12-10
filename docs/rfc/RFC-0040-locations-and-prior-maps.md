# RFC-0040: Locations and prior maps: a site that holds its maps, and a navigator that plans on one before it has been there

**Status:** Accepted, 2026-12-08: the operator answered the ten questions one by one (section 9;
four differ from the recommendations: Q3, Q4, Q5, Q10). Proposed the same day: the design
[RFC-0038](RFC-0038-navigator-for-any-robot.md) revision 3 (D11, D12) and
[ADR-0035](../adr/ADR-0035-a-robot-is-a-type-of-robot.md) (decision 5) leave to a separate RFC.
**Built:** steps S0 (2026-12-08), S1, S2, S3 (2026-12-09), S4 and S6 (2026-12-10; section 4,
"Built"); S5 and S7 are not. The advisor's review of the same day and the operator's eight
answers amend Q7, `goal.start`'s `map`, Q10 and S0's place (section 9, last part).
**Date:** 2026-12-08
**Builds on:** [RFC-0038](RFC-0038-navigator-for-any-robot.md) section 9 (D9 to D12, steps 6d and
6e), [RFC-0016](RFC-0016-objects-and-semantic-map.md) (sites and areas),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule, amended 2026-12-08),
[ADR-0034](../adr/ADR-0034-one-version-of-each-file-format.md) (one version of each file format),
[RFC-0036](RFC-0036-multi-robot.md) (the shared site frame),
[RFC-0039](RFC-0039-lego-sensor-kits.md) (the RPLIDAR C1, the iPhone, the Jetson),
[RFC-0025](RFC-0025-mvp1-to-mvp2.md) (SLAM Toolbox for the Burger; photogrammetry as a separate
project).

## 1. Motivation

The operator, 2026-12-08: "I go to a new apartment and make a plan without robot ever before being
there." Today that cannot be done. A site holds a name, a kind, a dock pose, areas, objects and
guardrails and no map (`apps/mission-control/src/mission_control/store.py:29-43`). The only grid a
navigator plans on is the one its localisation builds from its own sensors: mapd's for the duck
(`robots/duck/src/duck_lab/plugins/mapd.py:173-187`), or, for the LEGO robots, an all-free box of
the scene's size (`robots/lego/src/lego_lab/dead_reckoning.py:94-101`). A robot that has not been
somewhere has no map of it.

RFC-0038 revision 3 settled the shape: the map is the core's, localisation places the robot on it
(D9); a location is a site, extended with its maps and a library view (D11, D12). The operator on
D11: "a library of locations supporting various formats and ad hoc locations, and then we choose
existing, repeaters or new ones". On D12: "Yes, extend sites". This RFC designs what those
decisions left open: what a site gains, which map formats and how they become the core's grid, the
map source interface, frames and alignment, and when the simulator's scene may be a map.

## 2. What there is (read 2026-12-08, on main)

- **A site in Mission Control** is a row (`id`, `name`, `kind`, `frame`, `dock_pose`, `guardrails`,
  `retired`: `store.py:29-32`), with areas, objects and the robot's assignment in three more tables
  (`store.py:33-43`). `Sites.get` returns the row and three counts (`sites.py:65-76`). `kind` is
  required free text (`sites.py:40-42`).
- **The site frame is the first run's dock.** `set_dock_if_unset` stores the pose a run starts at
  (`sites.py:96-99`); `core.py:548-551` calls it for a robot whose localisation is `dock`, with the
  placed start pose if the run had one. `robot_frame` says whether a robot's pose is in that frame:
  `dock`, `placed` (its latest started run began from a `start_pose`), `own`, `unset`
  (`sites.py:107-122`). RFC-0036 section 3.2 draws on the fleet map only robots whose frame is the
  site's.
- **A run names its site** by `body.site`, else the robot's assigned site (`core.py:315-319`); the
  run's row has `site_id` (`store.py:49`); the navigator is seeded with the site's confirmed
  objects and area outlines, not a map (`sites.py:416-420`, `core.py:547`, `:553`).
- **`start_pose` exists**: `{x, y, yaw}` in the site frame, belonging to the run, not the goal
  (`goals.py:62-75`). The navigator places the belief with it and records a `placed` event
  (`robots/duck/src/duck_lab/nav/server.py:216-232`). `place` is a member of the `Localisation`
  Protocol, `None` for a source that cannot be placed (`libs/navcore/src/navcore/interfaces.py:145`);
  mapd's (`mapd.py:55-62`) and `dead_reckoning@1`'s (`dead_reckoning.py:71-76`) implement it.
- **The site file today**: `export_site` writes `format: "mission-control-site"`, `version: 1`
  with areas, labelled objects and guardrails (`sites.py:336-353`; `CONTRACT.md:298`). There is a
  second, older site store: `worldmodel.site.Site`, a folder with `site.json` and
  `semantic_map.json` "until Mission Control stores sites" (`libs/worldmodel/src/worldmodel/site.py:1-7`,
  `:95-99`), used by the duck's `duck-site` command (`robots/duck/src/duck_lab/site_cli.py:1-3`).
- **The grid** the planner reads is a dict: `res_m`, `origin` (the low corner of cell (0, 0)),
  `width`, `height`, `cells` a string of `?` unknown, `.` free, `#` occupied, row-major from the
  lowest y (`libs/navcore/src/navcore/grid.py:1-5`). Unknown costs 15, free 1 (`grid.py:43`,
  `:49`); an empty grid raises `EmptyMap` (`grid.py:142-143`); a goal outside the grid is covered
  with unknown cells (`grid.py:212-233`). The navigator adds its remembered obstacle points on top
  (`with_blocked`, `with_points`: `grid.py:190-210`), whatever the grid's source.
- **The seam is on main since step 6b (cb2841b)**: `Navigator.map_source = None` ("None is the
  localisation plugin's own map; anything with its `grid` call", `navcore/navigator.py:171`), and
  `mapd_grid()` asks `(self.map_source or self.localisation).grid(self.frames_on, self.fix_fault,
  self.fault_grid, self._t0)` (`navigator.py:861-867`; first read in `/work/robotics-lab/step6b` at
  83f9e52, re-read on main at fc6c4b4 on 2026-12-08). The plan wants a `MapSource` Protocol and a
  `live_map` flag on the localisation (`docs/wip/RFC38-STEP6B-PLAN.md:174-175` in that worktree).
- **How mapd's grid reaches the duck's navigator:** the navigator opens mapd's `map` socket
  (`duck_lab/nav/run.py:328`), the localisation plugin calls `map.grid {res_m}`, scales it like the
  odometry and moves it into the belief's frame (`mapd.py:173-187`); the planner asks for it at
  each replan (`run.py:788`, `:981`). The navigator also serves it as `map`, in the placed frame,
  between goals (`server.py:587-592`).
- **The scene file** is `scenes/<id>/scene.json`: `bounds`, `rooms`, `hazards` (drops) and `boxes`
  with `cx, cy, z0, z1, hx, hy, yaw`; walls are boxes 1.6 m tall (`scenes/apartment/scene.json:18-34`);
  `scenefile.checksum` is its identity (`libs/runfile/src/runfile/scenefile.py:76`). One scene exists.
- **The scene already reaches one navigator plugin**: `dead_reckoning.bounds()` loads the scene's
  bounds when no extent is given (`dead_reckoning.py:94-95`), in every run, exploring or not. 6e
  removes it (the grid leaves that plugin).
- **Import boundaries** (`scripts/check_boundaries.py:75-85`): `navcore` may import `runfile`,
  `worldmodel` and `robotgate`; `mission_control` may import `robotgate`, `runfile` and `missions`;
  `labrunner` may import `runfile`, `robotgate`, `worldmodel` and `simhost`. Only `runfile` is
  common to all three. (Corrected 2026-12-08, the advisor's m2: this said `navcore` imports
  `runfile` and `worldmodel` only; `robotgate` came with step 6b, cb2841b.)
- **Dependencies**: no `pyproject.toml` lists Pillow, NumPy or an image library; `navcore` depends
  on `runfile`, `worldmodel` and `robotgate` (`libs/navcore/pyproject.toml:6`). PyYAML is imported
  by two scripts, not by a library (`nav2/merge_params.py:8`, `scripts/check_workflows.py:8`).

## 3. Proposal

### 3.1 A location is a site, extended

**What a site gains: maps.** A map is an immutable record plus its files, belonging to one site:

| Field | Meaning |
| --- | --- |
| `id`, `name` | slug and the operator's name ("floor plan from the agent", "first walk") |
| `source` | `floor_plan`, `scan`, `grid_file` (an exported occupancy grid), `live` (a run's map) |
| `original` | the file as received (kept untouched; its format and sha256) |
| `format` | the stored raster: `pgm+yaml` always (3.2) |
| `frame` | `site`, always: the map's origin is placed in the site frame by `anchor` |
| `anchor` | `{x, y, yaw}` of the map's origin in the site frame, and `by`: `identity`, `hand` |
| `resolution_m`, `width`, `height`, `origin` | the grid, as stored |
| `created_at`, `sha256` | when, and of the stored PGM+YAML pair |
| `provenance` | by source: the scale the operator gave; the app and export of a scan (if said); for `live`: the goal run id, robot, mapper (`mapd`, `slam_toolbox`, `nvblox`) and its version, and the start pose |
| `parent` | the map this one was revised from (a revisit's saved map), or null |

A site has any number of maps and at most one **default** map, which a run takes unless it names
another. Maps never change after they are written; a revision is a new map with a `parent`, so a run
that recorded a map's sha256 can always say which map it used (the scene's `checksum` does this
for scenes, `scenefile.py:76`). The scene is not a site map: it is the repository's, and the
known-map mode (3.5) converts it per run.

**Storage.** A `site_maps` table in Mission Control's SQLite beside `sites`, the files in a folder
of Mission Control's data directory (its path: not checked). The table is a new migration in
`MIGRATIONS` (`store.py:13`, `:84-104`), ADR-0034's rule: one version, converted on open.
`worldmodel.site.Site`'s folder store gets no maps: Mission Control's store is the one (RFC-0016
named it the owner); what becomes of the folder store is a question (section 5, Q8).

**The library** is the sites list with a map summary. `GET /sites` returns for each site its
counts today (`sites.py:70-75`); it gains `maps` (count) and `default_map`. New calls, in the shape
of the existing ones (`CONTRACT.md:281-300`):

| Call | Meaning |
| --- | --- |
| `GET`, `POST /sites/{s}/maps` | list; import `{name, source, file, ...}` (a file upload with the scale and origin a floor plan needs) |
| `GET /sites/{s}/maps/{m}` | the record; `/image` a PNG preview; `/files/pgm` and `/files/yaml` the stored pair |
| `PUT /sites/{s}/maps/{m}` | `{name?, default?, anchor?}`: rename, make default, place by hand |
| `DELETE /sites/{s}/maps/{m}` | retire (refused while it is a run's active map) |
| `POST /sites/{s}/maps/save` | `{run}`: store a finished run's live map (3.2, step S6) |

**Choosing a location, the operator's four cases:**

- **Existing:** a site with a default map. The run plans on it before the robot moves.
- **Repeater (revisit):** a site a live run has been to and saved. Its saved map is a prior map
  (`source: live`); the run may save a revised one with `parent` set.
- **New:** a site with no map. The run explores live; its map can be saved at the end.
- **Ad hoc:** a site made on the spot. One call creates the site and imports a map file. `kind`
  becomes optional (default `"place"`) so a name and a file suffice; today it is required
  (`sites.py:40-42`). No second concept: an ad hoc location is a site nobody has named areas in.

**How a run names its site and map.** The run already names a site (`core.py:315-319`). It gains an
optional `map` (an id; default the site's default map) and `map_mode`: `live` (today: no prior map),
`prior` (plan on the named map), `scene` (the known-map mode, simulator only, 3.5). Both belong to
the run, as `start_pose` does (`goals.py:62-65`): the same goal is run in another apartment
tomorrow. Mission Control hands the navigator `map: {path, sha256, source, anchor}` in
`goal.start`, an optional field of the navigator contract (1.9 at RFC-0038 section 2: a new minor,
optional, no conversion of old runs). *Amended 2026-12-08 (section 9, answer 5): the anchor is in
the field; the stored file's sha256 is of the PGM+YAML pair and does not change with the
placement, so a map placed twice is one file.* The run records `map {mode, source, id, sha256,
anchor}` in its header.

**What Mission Control shows and does:** the site selector exists (`web/index.html:55-70`); beside
it a Map selector (the site's maps, "none: explore"); a Maps panel on the site (list, preview drawn
under the areas and objects in the site frame, upload, rename, make default, retire, place by hand
with an overlay); on a finished run that built a live map, "Save this run's map". The start pose
control exists (`index.html:104`). Refusals, in `goals.capability_refusal`'s form
(`goals.py:27-47`): a `prior` run with no start pose ("a prior map needs the robot placed on it"); an
`explore`, `inventory` or `go_to_object` goal (the last explores: `CONTRACT.md:116`) with a
`prior` or `scene` map in v1 (3.3); `scene` on a robot
whose host has no truth port (`CONTRACT.md:592`); a map whose frame is not the site's.

Alternatives:

- **A second store for locations** (a `locations` table beside `sites`): rejected by the operator
  ("Yes, extend sites"); two ids for one place.
- **Maps in the site export bundle** (`mission-control-site`, `sites.py:336-353`): a map is a
  binary pair; base64 in JSON is ugly and a re-import would collide with existing maps. Recommended:
  the bundle stays as is (optional new fields need no version, ADR-0034 decision 3) and carries
  `maps: [{name, sha256, source}]` as a list only; the PGM+YAML pair downloads separately.
- **One map per site:** simpler, but a floor plan and a scan of one flat are both wanted, and a
  revisit makes a second. Recommended: many, one default.

### 3.2 Map formats and their conversion to the core's grid

**Stored format: ROS `map_server`'s PGM+YAML.** An 8-bit PGM image (`P5`) and a YAML file with
`image`, `resolution` (metres per pixel), `origin` (`[x, y, yaw]` of the lower-left pixel),
`negate`, `occupied_thresh` and `free_thresh`; the image's first row is the top (the highest y),
so the reader flips it into the core's lowest-y-first rows. This is the de facto interchange of the
ROS world (`map_saver`, Nav2's map server, SLAM Toolbox's saved maps), all from memory of ROS
documentation, not checked here against an installed version. A reader takes the trinary mode and
refuses any other, naming it. The grid dict is converted from it by
`pixel -> occupancy -> #, ., ?` with the file's thresholds: lossless for the three states the
planner knows. The
YAML subset (six flat keys) is read by a small reader, not PyYAML (no new dependency,
section 2).

Alternatives: **the core's grid dict as JSON** (zero conversion; but ours alone, and every outside
tool needs a converter); **PNG plus a sidecar** (no standard); **store only the original and convert
on every load** (a conversion per run, and an original that is a mesh cannot be previewed or
diffed). Recommended: PGM+YAML stored; the original kept beside it as provenance, so a converter
fix can reconvert it as a new map.

**Resampling.** The planner's cell is the profile's `localisation.grid_res_m`, 0.05 m for the duck
(`robots/duck/profile.json:156`); the LEGO profiles carry no `localisation` block and use 0.05
(`dead_reckoning.py:32`). `PriorMap` resamples the stored map to the robot's cell on load, an
occupied source cell winning over free and free over unknown, so a thin wall survives.

**What free, occupied and unknown mean, per source** (the planner treats unknown as expensive,
not forbidden, and a drop can hide in it: `grid.py:40-49`):

| Source | Occupied | Free | Unknown |
| --- | --- | --- | --- |
| Exported occupancy grid (`pgm+yaml`) | pixels over `occupied_thresh` | pixels under `free_thresh` | between, and outside the image |
| Floor plan (PNG) | dark pixels (walls, drawn doors' leaves not) | the white region connected to a point the operator marks inside, not crossing a wall | all other white (outside the building, shut-off rooms) and outside the image |
| iPhone scan (3.2.3) | mesh triangles in the robot's height band | cells with a floor surface at the main floor's height, not occupied | cells the scan has no floor for |
| Simulator scene (3.2.4) | boxes whose `z0..z1` overlaps the band | every other cell inside `bounds` | outside `bounds` |
| Live map: mapd | mapd's `#` | mapd's `.` | mapd's `?` (its grid already is the core's: `grid.py:1-5`) |
| Live map: SLAM Toolbox | cells over its occupied threshold | under its free threshold | its unknown (`-1`) |
| Live map: nvblox's slice | the distance field at or below the robot's radius, at a height band | the distance field above it, where a voxel was observed | unobserved voxels |

None of the first four knows furniture, people or anything moved: furniture is free in a floor plan
and in a scene without it. The navigator's remembered obstacle points still go on top of any grid
(`with_blocked`, `with_points`: `grid.py:190-210`), so the range sensor finds what the map lacks.
No source lets the live sensing erase a prior wall in v1 (3.3).

#### 3.2.1 The occupancy grid file

Read as above. `origin`'s yaw: a nonzero yaw is refused in v1 (the core's grid is axis aligned,
`grid.py:1-5`); the operator rotates it with `anchor.yaw`, and the resampler turns it (the way
`move_grid` already resamples a turned grid onto an axis-aligned one: RFC-0016 revision 3, "one
frame", `docs/rfc/RFC-0016-objects-and-semantic-map.md:259-267`).

#### 3.2.2 A floor plan image

An image has no scale and no origin; the operator gives both at import: two points on the image
and the distance between them (a doorway, a wall length), a point to be the map's origin and a
direction for +x, and a point inside the flat for the flood fill. The converter thresholds to wall and
not-wall, fills, writes PGM+YAML at 0.05 m, and records the scale and points as provenance. A
floor plan's scale is only as good as its dimension: the operator sees the result drawn over the
image and can measure a known wall in it. Image decoding: no image library exists in the
repository (section 2). Recommended: the page re-encodes any image the browser can show to an 8-bit
grey PNG (a canvas) before upload, and the server reads non-interlaced 8-bit PNG and PGM with
`zlib`; JPEG and PDF reach the server only as that PNG. Alternative: Pillow, which needs the
operator's approval (Q5).

#### 3.2.3 An iPhone scan

RFC-0039 section 2.5 names "a scanning app's OBJ or USDZ export" (`RFC-0039:83-85`). A mesh, not a
grid, so it is sliced. Recommended first export: **OBJ**, or PLY: both plain, readable with the
standard library. **USDZ** is a zip around USD files and needs a USD reader (a new dependency); it
waits for the operator's approval (Q4). Metres and gravity-aligned z-up are what ARKit scans are
(from memory, not checked, and what a given app writes is not known: the operator's app is not
named anywhere in the repository, not checked). Slicing: find the floor as the lowest large
near-horizontal surface; the band is from a few centimetres above it (so the floor itself is not
a wall) to the robot's height (the duck's `footprint.height_m` is 0.272, `profile.json:55`; the
LEGO profiles' footprint: not checked for a height); triangles that cross the band mark their
cells occupied; floor triangles at the main floor's height mark free. Where the floor is at a
different height (stairs down) the cell is occupied: conservative, decided in step S5 with a real
scan in hand. A scan is aligned to the world by the phone's start: its origin and yaw are
arbitrary, so `anchor` is by hand. Photogrammetry (RFC-0025 section 5, a separate project) is not
a source here; its mesh would arrive by this same path as OBJ or PLY.

#### 3.2.4 The simulator scene

`scenes/<id>/scene.json` to a grid: rasterise each box whose `[z0, z1]` overlaps the band (with
its yaw) as occupied, every other cell inside `bounds` free. **Drops are left out**
(`hazards` of kind `drop`, and boxes below the floor such as the stairs, `z1 <= 0`): a drop is
what the cliff guard and the side sensing are tested against, and a map that already knew it would
hide a failure the batches exist to find (Q3). The converter is a pure function in `runfile`
beside `scenefile`, not in `navcore`, and only the runner calls it (3.5).

#### 3.2.5 A map saved from a live run

The navigator already serves `map` between goals, in the site frame when `units: "site"` is asked
(`server.py:587-592`); the saved map is that grid written as PGM+YAML (`#` to 0, `.` to 254, `?` to
205, the usual `map_saver` values: from memory), with provenance from the run. mapd's is the duck's
(res 0.05: `server.py:552`). SLAM Toolbox's, for the Burger, reaches the navigator through the
connector's `map` (RFC-0025 3.9, section "The map has a declared kind"); a Toolbox serialised pose
graph (not checked) is a later attachment for scan-matching localisation. **nvblox publishes a
distance map slice, not an occupancy grid** (RFC-0025 section 3.9, "the connector refuses the
profile at start" for `distance_map`; whether `nvblox_nav2` can emit a grid is not verified there
either); a threshold slice is a fair conversion in the table above, decided when the Jetson has
produced one (not v1). Nothing in v1 depends on the Jetson.

### 3.3 The MapSource interface in navcore

The navigator asks for the grid at each replan (`run.py:788`, `:981`), so the call is made often
and a source answers from memory. The Protocol in `navcore.interfaces`, beside `Localisation`:

```python
class MapSource(Protocol):
    ident: str           # "prior_map@1", "live_map@1"
    live: bool           # True: the grid grows while the robot moves (frontiers mean something)

    def describe(self) -> dict:
        """Once, at the start of a run: mode, source, id, sha256, resolution, extent, frame."""

    def grid(self, frames_on=True, fault=None, fault_grid=False, t0=0.0) -> dict:
        """The grid dict (res_m, origin, width, height, cells) in the belief's frame."""
```

`grid` keeps today's signature because the seam on main already calls it that way
(`navigator.py:867`) and `Localisation.grid` has it (`interfaces.py:157`); the fault arguments are
test injection and a prior map ignores them; they go when fault injection moves out of the
plugin. `describe` is new and is what the run records. 6e makes `Localisation.grid` optional,
flagged by `live_map` as `place` is optional (the step 6b plan's line 175).

- **`PriorMap(path, anchor)`**: reads the PGM+YAML once, resamples once, places the grid in the
  site frame by `anchor` (`{x, y, yaw}` of the map's origin; the same `anchor` the goal carries),
  returns the same dict every call; `live = False`. No `EmptyMap`: an image of unknown cells is a
  valid map. (Amended 2026-12-08, section 9, answer 5: it was `PriorMap(path)`, which cannot place
  the grid in the site frame.)
- **`LiveMap(localisation)`**: wraps a localisation's `grid` (mapd's today, unchanged, including
  its scale and `move_grid`); `live = True`. For SLAM Toolbox, a plugin that returns the
  connector's grid, with the fix and loop-closure policy as parameters (RFC-0038 section 2:
  `frames.py:1-23`).
- **No map**: `map_source` stays None for a navigator with neither, as the seam has it. A robot
  with only odometry then plans on nothing and says so (it is refused at start, not given an
  all-free box). *Amended 2026-12-08 by Q10 (section 9): the operator chose the all-free box
  (`free_box@1`) over a refusal; the advisor's review then bounded it (answer 6: refused where
  the host's scene has hazards the robot cannot sense).*

**Per tick or once:** the navigator calls `grid` per replan; `describe` once. A prior map's
`grid` is a cached dict.

**Prior plus live.** The live map overlays the prior: per cell, the live map wins where it knows
(free or occupied), the prior stands where it does not. It needs both in one frame (the live
grid placed by `place`, `mapd.py:55-62`), one resolution, and a rule for a conflict (a prior
wall the live sensor sees through: the door the plan drew shut, or a prior free cell the
sensor sees a wall in). It also changes the explorer (frontiers on a map that is partly known by
a file). **Not in v1.** The reasons: no robot needs both before the RPLIDAR C1 is mounted
(RFC-0039's first map source); the duck can plan on a prior map with its own mapd pose, and the
LEGO robots have no live map; and the conflict rule wants a recorded disagreement to learn from.
Until then a prior-map run is `prior` only: no live grid is built over it, a wrong prior wall
stays a wall, and a run says so in its record. The `explore`, `inventory` and `go_to_object`
goals need `live`
(`goals.py:45`: "explore needs a robot with a map") and are refused on a `prior` map.

Alternatives: **a MapSource that is the localisation itself with an optional `grid`** (what the
step 6b plan's S4 does): kept as the default for `LiveMap`; rejected as the only form, because a
file has no pose. **A Nav2-style layered costmap** (static layer, obstacle layer, inflation): the
shape this converges on (the static layer is the prior, the obstacle layer is the remembered
points the core has), but a layer stack is more than v1 needs; `describe` and `grid` leave room
for it.

### 3.4 Frames and alignment

**The site frame becomes the map's frame when the site has a map.** Today the first run's dock
sets it (`sites.py:96-99`). With a default map, the map's origin (through `anchor`) is the site
frame, and a run on it starts `placed`: a `prior` run has a `start_pose` by the refusal above, so
`robot_frame` says `placed` (`sites.py:120-122`) and the fleet map draws it (RFC-0036 section 3.2).
`set_dock_if_unset` still stores the dock when a run has none; it no longer defines the frame
for a site that has a map. A site with no map is as today.

**Placing a robot on a prior map: by hand in v1.** The operator gives `start_pose` in the site
frame (a click on the map preview, then yaw); the navigator's `place` makes the belief that pose
composed with the odometry (`dead_reckoning.py:71-76`; mapd the same for its own frame,
`mapd.py:55-62`), and records it as the operator's word (`server.py:228-231`). No truth reads it.
Later, two ways, neither in v1:

- **Scan matching against the prior grid** (a localisation plugin that matches the lidar scan to
  the map, as Nav2's AMCL or SLAM Toolbox's localisation mode do: from memory, not checked). It
  needs a scan, so it follows the RPLIDAR C1 and the Burger.
- **Landmarks:** worldmodel's `Relocaliser` corrects drift from fixed landmarks whose anchors the
  site's objects hold (`libs/worldmodel/src/worldmodel/relocalise.py:37`); it matches sightings
  within 1.0 m of where the belief puts them (`relocalise.py:32`), so it corrects a drifted
  belief and does not find a robot that does not know where it is. It needs objects, which a new
  apartment does not have yet.

**A saved live map into the site frame.** A live map is in the frame its run's localisation had.
A run started with a `start_pose` (placed) is in the site frame already: `anchor` is the
identity. A run with none (`own`, `sites.py:122`) is in the robot's own frame: it can be saved
and shown, but not made the default until the operator places it by hand (`anchor` x, y, yaw, an
overlay on the existing default to line walls up). Recommended: refuse "default" on a map whose
`anchor.by` is not set.

**Two maps of one site** (a floor plan and a scan): each has its `anchor`; the operator aligns the
second to the first by hand with the overlay. Suggesting an alignment (matching the two grids) is
a later helper, not v1.

**Two robots in one site** (RFC-0036 section 3.3): both are placed in the site frame, each by its
own `start_pose`, and both plan on the same default map; their frames agree to the accuracy of the
two placements. A known dock per robot (RFC-0036 3.3 "not built") is the same thing as the
placement, and can reuse `start_pose`. Their live maps are not merged: each is its own saved
map. Merging two robots' maps is out of this RFC.

### 3.5 The truth rule

ADR-0022 decision 1 gives a payload "a goal, and nothing else"; it was amended on 2026-12-08 so
that a navigator may be given a map a real robot could be given and, in a simulator, the scene "as a
deliberate known-map mode, named in the run and never taken by an exploring run"
(`ADR-0022:5-10`). This RFC makes the amendment concrete. Two cases are different and
must not blur:

- **A prior map from a file in a simulated run** (a floor plan, a scan, a saved live map): an
  ordinary `prior` run. The scene is the world the physics runs in; the file is what the
  operator brought. They need not agree, and a floor plan with a wrong wall in it is a good test.
  No truth reaches the navigator.
- **The scene as the map:** `map_mode: scene`. The map is derived from the world the robot is in,
  so the run is known-map by construction. This is the one place the scene is the navigator's
  map; it is allowed only when all of the following hold:
  1. the host has a truth port (a simulator; `CONTRACT.md:592`): a real robot cannot be given it;
  2. the goal is not `explore`, `inventory` or `go_to_object`: discovery goals are scored on what
     the robot
     finds, and a known map makes that trivially complete;
  3. the **runner** converts the scene and hands the navigator a map file, as for any prior map:
     the navigator never reads `scenes/` (and 6e removes the one read there is,
     `dead_reckoning.py:94-95`); a boundary test pins that `navcore` does not call the scene
     converter, which `runfile` hosts and the boundary table would allow (`check_boundaries.py:75`).
     The test is RFC-0038 step 6e's: `runfile.scenefile` joins `FORBIDDEN_MODULES` for `navcore`
     and `lego_lab` (`check_boundaries.py:102-105`), so it exists before S2 and before 7a (the
     advisor's M1);
  4. the run records `map {mode: "scene", scene, scene_sha256}` in its header and the runner's
     evaluator record, so the evaluator, the Observatory and the batch tooling read it from the
     file; a `known_map` run is never pooled with exploring runs in a comparison (the challenge-batch
     method), and the scoreboard shows the mode.

The truth stays the runner's alone (ADR-0022 decision 2); the converted map is not truth about
the robot, it is truth about the walls, which is why it is a named mode. **Why exploring runs
stay blind:** the batches that prove the duck unchanged (RFC-0038 section 4: 30 of 30 at
493a086 and at 368ec93) were run with no map given. A navigator that read the scene in one of
them would make its comparison with the baseline meaningless, and an exploring score (rooms
found, recall) measures discovery, which a given map does away with.

What the mode is for: planning tests in the simulator on a given map, as the LEGO robots' first
goal runs before any sensor maps (RFC-0038 step 10), and a rehearsal of a run's plan on a known
world (`core.py:519`, `_rehearsal`; its relation to this mode is not checked).

Alternatives: **let any simulated run read the scene when asked** (a flag on the navigator):
rejected, it is the leak ADR-0035 warns of ("a way to leak the scene into a run"). **No scene mode
at all; hand-draw a floor plan of each scene:** honest, and it is exactly the `prior` case above;
the scene mode saves the drawing and costs the label. Recommended: the named mode as above.

## 4. Steps

After RFC-0038 6b, 6c and 6d (the Navigator in `navcore`, the core reading only the blocks a robot
has). Each leaves the duck's behaviour unchanged; the duck's proof is RFC-0038's (characterisation
tests and the milestone batch). **S0 is RFC-0038's 6e and goes before 6m and 7a** (RFC-0038
section 10, D16): the order is 6c, 6d, 6e (= S0), 6m, 7a, 7, 9b, 9c, S1, S2, 10, then S3 to S6
(S1 and S2 before 10, settled the same day: step 10 is proved on one of them). S0 before
6m, so the batch covers the change to the duck's grid path; before 7a, so the scene read leaves
`dead_reckoning` before that plugin moves into `navcore.plugins`.

| # | Step | Gate | v1 |
| --- | --- | --- | --- |
| S0 | 6e's seam: the `MapSource` Protocol, `LiveMap(localisation)`, `Localisation.grid` optional with `live_map`; `dead_reckoning@1` loses its grid and its scene read. **Built 2026-12-08** (RFC-0038 step 6e, its Built note), with `free_box@1` (Q10) in the core; not built: the free box's refusal where the scene has hazards the robot cannot sense, and the site's extent | the duck's batch unchanged; the plugin-set contract test | yes |
| S1 | `PriorMap` from PGM+YAML: reader, resampler, YAML subset; `goal.start`'s optional `map`; the run's `map` record; the refusal for a prior map with no start pose. **Built 2026-12-09** (section 4, "Built"); the contract's minor is not raised yet | unit tests on fixture maps; a goal planned on a prior map before the robot moves (NXT in MuJoCo, `place` at a start pose) | yes |
| S2 | The scene converter in `runfile`; `map_mode: scene` in the runner; the four conditions of 3.5. **Built 2026-12-09** (section 4, "Built"); the contract is not changed | a test that an explore goal and a real host refuse it; the record names the mode; `navcore` does not import it | yes |
| S3 | Site storage: `site_maps`, the files, the migration, the calls of 3.1 (list, import a grid file, get, make default, retire). **Built 2026-12-09** (section 4, "Built"); the page's Maps panel, the PNG preview, `maps/save` and the free box's site extent are not | `test_sites`; the migration test; the page's contract | yes |
| S4 | Mission Control's library: the Maps panel, the Map selector, ad hoc site creation with a file, the floor plan import (scale, origin, flood fill). **Built 2026-12-10** (section 4, "Built") | page tests; a floor plan of the simulated apartment imported by hand and planned on in MuJoCo | yes |
| S5 | The iPhone import: OBJ and PLY slicing; the operator's scan of a room | a real scan, the free check RFC-0039 2.5 names; USDZ only if Q4 says so | waits |
| S6 | Save a live map: `POST /sites/{s}/maps/save`, `parent`, the anchor rule. **Built 2026-12-10** (section 4, "Built") | a duck exploring run saved and then planned on as a prior map, in the site frame | yes |
| S7 | Prior plus live; scan-matching placement; map alignment help; SLAM Toolbox's and nvblox's saved maps | each needs its robot or sensor running | waits |

**v1 is S0 to S4 and S6.** The motivating case needs S1, S3 and S4 (a floor plan, a site, a run
planned before the robot is there); the repeater needs S6; S2 is small and is what lets the
NXT's first goal run in MuJoCo (step 10) have a map at all once S0 removes the all-free grid. The
iPhone waits for a scan and the operator's choices (Q4); the two live map sources of RFC-0039 and
the Jetson wait for their hardware.

**Built (2026-12-09):**

- **S1, the prior map (six commits on `rfc40-s1`):** `runfile.gridfile` reads the ROS pair with the
  standard library only: the YAML subset (six flat keys and `mode: trinary`; any other key, an
  indented line or a nested value refused, naming the line), a `P5` PGM (P2, 16 bits and a wrong
  body length refused), the trinary rule with `negate` and the thresholds (strict at a threshold;
  the image's first row the top), and `pair_sha256`, checked against the one a goal names from the
  bytes it parsed. `navcore.mapsource.PriorMap(file, anchor, res_m)` (`prior_map@1`, not `live`)
  resamples once to the planner's cell and places the grid by the anchor through
  `frames.move_grid`. `goal.start`'s `map {path, sha256, source, anchor}` is checked by
  `NavServer.start` before the robot is leased: `map_needs_start_pose` for a map with no start pose,
  `bad_map` for a field that is not a map, a file the reader refuses, a wrong `sha256` (both
  named) and a goal that explores. The run's `map` event (6e's, at the first plan) carries mode
  `prior`, path, `sha256`, `source`, `anchor`, both cells, the extent and `frame: "site"`; it is an
  event's `raw`, so the run format stays at 2 (ADR-0034: nothing to convert).
- **Where the RFC was silent, the smallest rule:** the anchor is the pose of the file's frame (the
  frame its YAML `origin` is given in) in the site frame, so the identity anchor leaves a map where
  its file puts it; the pair's sha256 is that of the YAML's bytes, a NUL and the PGM's bytes; all
  six keys are required and `image` is a file name in the YAML's folder; a source cell gives its
  state to every target cell it overlaps, the strongest state winning; `id` in the record is the
  reader's `prior_map@1` (a site map's id is S3's); the map source is set after the navigator is
  built, before the robot is placed and before the first plan, not "before `configure`" (it needs
  the profile's cell, which `configure` reads); the explore kinds are refused on a prior map in the
  navigator too, not only by Mission Control (3.3), since the explorer reads mapd, not the map
  source; a goal with a map waits (10 s) for the robot's first state before it places the robot
  (a placement without the robot's odometry is a guess: below).
- **The contract is 1.10** (3.1: "a new minor"; the operator's go, 2026-12-09): `hello` says a
  navigator takes `map`; the duck payload's fixture (`payload_goals.json`) and
  `test_server_goals.py` changed in the version string only. `navcontract` has `MAP_SOURCES` and
  `LIVE_MAP_KINDS`; Mission Control sends none yet. The payload takes none, as it takes no
  `start_pose`.
- **Proof:** `test_gridfile.py` (49 checks, fixture maps written by the test), `test_prior_map.py`
  (38), `test_prior_goal.py` (the API on the NXT's profile against a stub connector: 28), and
  `test_prior_sim.py`, the row's proof: nxt-web (kinematic and MuJoCo) and lego-connect on free
  loopback ports, `goal.start` with a start pose and a map whose wall only the file knows, the
  first plan from the placed pose round the wall's south end, and nxt-web's truth, sampled every
  20 ms from before the goal, at its start to 5 mm when that plan was written (8 checks per
  engine); 12 of 12 runs, then it drives. Mutants on scratch copies: 34 of 34 killed (the
  resampler's edges and rule, the threshold comparisons, `negate`, the row order, the sha256 in
  the reader, in `PriorMap` and at `goal.start`, the anchor and its yaw, `live`, the no-start-pose
  refusal, the map not set, the record missing or late, the first-state wait); one, a message of
  the P2 refusal, survived until its test named the message. The duck: its fixtures and the two
  digest tests are byte for byte as before, `test-duck` PASS after each commit.
- **Found on the way:** an NXT goal run through the whole stack in a simulator stops writing its
  Observatory run when the connector's state has `move.limited_by` ("signal `move_limited_by` is
  not declared": `navcore.body.state_values` records it, `declared_signals(body_state=False)`
  does not declare it); `ticks.jsonl` goes on. RFC-0038 step 9c's run was checked against a stub
  with no such key. Not touched here. A first run of the e2e test also showed two of its own
  flaws, both fixed: a wall that stopped short of the map's edge left a north way round about as
  cheap as the south one, and a goal started before the first state was refused for having no
  pose (the wait above).
- **Not covered:** a start pose on an occupied or unknown cell, or outside the map (the planner
  refuses at the plan); a turned anchor on a robot (the yaw is tested on cells, not driven); a map
  larger than a few hundred cells a side (the resampler is a Python loop, not timed); a PGM with
  other than the trinary reading, `origin` yaw, `P2`; the prior and the live map together (3.3);
  the duck on a prior map (its mapd is still its localisation and its `map` method still serves
  mapd's grid, not the prior); the real NXT or EV3; Mission Control sending a `map` (S3, S4); a
  navigator that is not this one reading a `map`; a goal outside the map's extent (outside it the
  cost grid has no cells: what the plan says is not tested); the MuJoCo robot driving the whole
  detour (the test cancels once it has moved); S2's scene map.
- **S2, the scene map (three commits on `rfc40-s2`):** `runfile.scenemap` turns a scene into the
  core's grid for a robot (the profile's `localisation.grid_res_m` and `footprint.height_m`) and
  writes it as an S1 pair (`gridfile.write`, new): occupied are the boxes with `z0` under the
  robot's height (the band, and the boxes below the floor, which Q3 adds; one rule, since `z0 <
  z1`) and the `drop` hazards, each with its yaw, over every cell it overlaps by more than a
  rounding error (a touch along an edge is not an overlap); every other cell of the scene's
  `bounds` is free; nothing is unknown. `labrunner.scenemode` is the runner's side: `goal.start`
  of `lab-nav-server` takes `map_mode: "scene"`, converts the evaluator's scene, writes the pair
  under its own `scene-maps/` folder (named for the scene's checksum, the cell and the height),
  removes `map_mode` and hands the navigator a `map` (`source: "grid_file"`, the identity anchor).
  The navigator never sees the mode or the scene. 3.5's conditions: a host with no truth (a real
  robot) is refused `scene_map_needs_truth` and a goal of kind `explore`, `inventory` or
  `go_to_object` `scene_map_explores`, each before the navigator is asked, a file is written or the
  last goal is closed; the conversion is the runner's and `runfile.scenemap` is in
  `FORBIDDEN_MODULES` for `navcore` (the checker's self-test fails an import of it in six forms,
  and `navcore`'s import test fails a module that loads it or `scenefile`); the goal's record, the
  official run's record (`map {mode: "scene", scene, scene_sha256, map_path, map_sha256,
  resolution_m, band_m, extent, frame}`), `runner.json` and the answer to `goal.start` name the
  mode, and a goal with no `map_mode` has none of it. `libs/runner/CONTRACT.md` describes the
  runner's parameter; the navigator's contract is not changed (it stays 1.10). *Update
  2026-12-09 (RFC-0038 step 10): the source the runner hands is now `scene`, not `grid_file`
  (contract 1.11 adds `scene` to `MAP_SOURCES`, the operator's go), and the navigator's `map` event
  says `mode: "scene"`, `source: "scene"`; the runner's record is unchanged.*
- **Where the RFC was silent (S2), the smallest rule:** the band is `[floor, footprint.height_m]`
  (the NXT's 0.12; the duck's 0.272); the scene's frame is the site's, so the anchor is the
  identity; a start pose is required, as for any `map` (the navigator's `map_needs_start_pose`
  comes through: the runner does not read the robot's place from the truth); the only `map_mode`
  the runner takes is `scene` (`live` is no `map` and `prior` is a `map`, so neither is a mode
  here; any other value is `bad_map_mode`, as is a goal that names a `map` as well); the host is
  looked at before the goal's kind (an explore goal on a real host is refused for the host); the
  evidence of the mode is the runner's record, not the navigator's header: 3.5 says "in its
  header", but the navigator's `map` event says `mode: "prior"`, `source: "grid_file"` (it was
  handed a file) and making it say `scene` needs `scene` in the contract's `MAP_SOURCES`, a change
  the operator decides; the key rides in the official run's record as `build` does, which the
  Observatory's reader does not list, so the run format stays at 2 and nothing is converted.
- **Proof (S2):** `test_scenemap.py` (43 checks: each rule of the band on a one-box scene, a turned
  box, the thin wall at two cells, the drop, the pair written and read back, the apartment's wall,
  door gap and stairs), `test_gridfile.py` (the writer), `test_scenemode.py` (28) and
  `test_navapi_scene_map.py` (18: the runner's call path with a stand-in navigator, a host with and
  without a truth), and `test_scene_sim.py`, the row's proof: nxt-web (kinematic and MuJoCo), the
  NXT at (0, 2.3) and the goal at (1.0, 2.3) across the bedroom's wall, `goal.start` with a start
  pose and the converted map, the first plan from the placed pose through the door gap (it crosses
  the wall at y 1.875; a free grid goes straight at 2.3) with the simulator's truth, sampled 27
  times before the plan, at its start; then it drives; 18 of 18 checks. Mutants on scratch copies:
  38 of 38 killed (the band's three edges, the drop, a box below the floor, the yaw, the touch
  rule, the sides, the origin, the writer's row order; the real-host and the explore refusals,
  one kind only, any mode, two maps, the record's mode, its checksum, the missing `map` in the
  answer, the official record and `runner.json`, the mode left in the goal, no map handed, the
  anchor, the height, the cell, the folder's name, the refusal after the last goal is closed; the
  checker without the entry and a navigator module importing the converter or the scene reader),
  with the control unchanged passing; one mutant of the first draft, a separate branch for boxes
  below the floor, survived because the branch was redundant (`z0 < z1`), and the rule was made
  one condition. The duck: its 19 fixtures and the two digest tests byte for byte as before,
  `test-duck` PASS after each commit.
- **Free box, built in RFC-0038 step 10 (2026-12-09; was "not built", RFC-0038 6e's open
  item):** the runner refuses it as `free_box_blind_hazard`. The operator approved the `hello`
  key (`senses: {drops}`, contract 1.11, from the range plugin) and the runner-side refusal; the
  rule that a run plans on the box (no `localisation.source` in the profile, and the goal names no
  `map` or `map_mode`) and the message are the smallest rule, in `libs/runner/CONTRACT.md`.
  RFC-0038's Step 10 note has the rest. What stood before: the converter exists, but the refusal
  of the free box where the scene has hazards the robot cannot sense was undecided in three
  places, and none was the runner's to invent. (1) What "cannot sense" reads: the robot's drop
  sensing is the range plugin's (`range1d@1` gives `NO_DROPS`, `navcore.interfaces`); the profile
  names the plugin and no profile key says whether a robot senses drops, and the runner may not
  import the plugin set. A table of plugin names in the runner would be a second copy of a
  plugin's fact; a `senses_drops` the navigator reports in `hello` is a contract change. (2)
  Where the refusal
  stands: today no runner run can plan on the box, since the runner starts only a robot that has a
  navigator and the NXT's registration names none (step 10 gives it one), so the refusal has
  nothing to refuse until step 10; the runner would know a run plans on the box when the profile
  has no `localisation.source` and the goal names neither a `map` nor `map_mode`. (3) The answer's
  code and message. What is decided and was reused: a hazard of the scene is Q3's (a `drop` hazard
  or a box below the floor, the cells `scenemap` marks as drops).
- **Not covered (S2):** the free box's refusal (built since: RFC-0038 step 10); the duck in scene
  mode (its conversion at 0.272 is tested on cells, no duck run was made, and its `map` method
  still serves mapd's grid);
  any scene but the apartment (the EV3's, a challenge's: the converter reads `boxes` and `hazards`,
  `scenefile.load` wants rooms); that the scene the runner loads (`--scene`) is the world the host
  simulates (the truth guard assumes it already); a turned drop (the converter turns it; only
  boxes are tested turned); a start pose or goal on an occupied cell or outside the bounds (the
  planner refuses at the plan); the time or memory of a large scene (the apartment's 160 by 120
  cells was not timed); `go_to_area` on a scene map (allowed, not run); the Observatory and the
  batch tooling reading the key: 3.5's "never pooled with exploring runs" and "the scoreboard
  shows the mode" are not built (the Observatory's reader drops the key; no test reads it);
  Mission Control sending `map_mode` (S3, S4); a real host's refusal against a real host (the test
  uses a host file with `truth_port: null`); the real NXT or EV3; the MuJoCo robot driving the
  whole way through the gap (the test cancels once it has moved).
- **S3, site storage (four commits on `rfc40-s3`):** Mission Control's store is at schema version
  6. The migration adds `site_maps` (a row per map: 3.1's record, the grid as stored, the sha256 of
  the pair, `anchor`, `provenance`, `parent`, `is_default`, `retired`) and a unique partial index,
  so the store itself refuses a second default for a site. Nothing is converted (ADR-0034
  decision 5): a site that exists has no map. `Sites` (`sites.py`) holds the maps. `import_map`
  takes a PGM+YAML upload, reads it whole with `runfile.gridfile.parse` (new: `read`'s checks on
  bytes already in memory; `read` is the files plus `parse`, its messages and the order of its
  checks unchanged) and keeps the pair exactly as received in `<state>/site-maps/<sha256>/`
  (`map.yaml` and the image the YAML names, read-only). The folder is the content: a pair
  imported again under another name, anchor or site is the one folder, checked and never written
  over, and a folder that no longer reads as its sha256 is refused (`map_files_damaged`), not
  repaired. A map's name, default flag and anchor (placed by hand) change; its files never. One
  default per site: making another the default takes it. Retire keeps the record and the files (a
  run names its map by sha256), clears the default, and is refused while a queued or running goal
  run of the site names the map in `conditions.map`. The calls are in `api.py`; their JSON, errors
  and bounds are in `CONTRACT.md` ("A site's maps"): `GET`, `POST /sites/{s}/maps`, `GET`, `PUT`,
  `DELETE .../maps/{m}`, `GET .../files/{yaml,pgm}`. The site's view gains `maps` and
  `default_map`, the export bundle `maps: [{name, sha256, source}]` (3.1's recommendation; an
  import ignores it).
- **Where the RFC was silent (S3), the smallest rule:** the files are in `site-maps/` of
  Mission Control's `--state` folder (3.1 left the path unchecked), the folder named for the sha256
  of the pair, so the stored pair is the uploaded one and the sha256 is the one a goal names; the
  upload is JSON (`yaml` text, `pgm` base64, no line breaks), not multipart, as every call of the
  API is, and the import alone has its own body bound, 16 MB, since a 1100 by 1100 grid is a
  megabyte and a third in base64 (the others keep 1 MB); `maps` in a site's view is a count of
  maps that are not retired and sits beside `counts`, as 3.1 words it; an id is a slug of the
  name, unique in the site for good (a retired map's id is not reused), a name is unique among
  maps not retired; an import with no `anchor` is the identity, `by: "identity"`, one given is
  `by: "hand"`; `GET` of a retired map answers (a run's record may name it), a change or a second
  retire is `404`; `?retired=1` lists them; `source` other than `grid_file` is `422 bad_map`
  ("needs its own converter": S4 to S6); a store with no state folder imports nothing (`409
  no_store`); the files of one sha256 are shared by every record and site that has the pair, and
  nothing deletes them; `kind` stays required (the ad hoc site is S4's); the older folder store
  (Q8) is untouched.
- **Proof (S3):** `test_sites.py` (161 checks: the record, the files as received and read-only,
  the folder shared and not written again, a damaged folder, each refusal keeping nothing, one
  default, rename and place by hand, retire keeping the files, the running-run refusal, the
  export, a restart), `test_site_maps_migration.py` (16: the fixture of the version 5 store,
  `tests/fixtures/store-v5.sql`, with its rows compared before and after, the index, the schema and
  the migration making the same table, a map imported into a site that came from the old store),
  `test_api_site_maps.py` (65: the page's contract over a socket, key by key, the errors, the
  bound), and four checks of `parse` in `test_gridfile.py`. Mutants on scratch copies: 41 of 41
  killed (a folder written over, a damaged folder trusted, files left writable, the sender's sha256
  not checked, the record's sha256 of the PGM alone, retire deleting the files or the record or
  keeping the default or ignoring a running run or only a running not a queued one, the old default
  not cleared with and without the index or cleared across sites, the migration dropping retired
  sites or areas or forgetting the index or differing from the schema or not raising the version,
  a floor plan taken by the grid call, a name not unique or unique by case, a retired id reused or
  a retired map unreadable, files kept before the name is checked, the anchor's `by` or yaw, any
  key allowed in a change or an import, a download not checked, the site's `default_map`, count and
  export wrong, the files swapped, the list including the retired, the import's bound missing or
  applied to every call, a file name other than `yaml` or `pgm`, `200` for `201`, a map found
  under another site, lenient base64, an image named `map.yaml`), the control unchanged passing.
  Two of them, files kept before the name is checked and lenient base64, survived the first
  tests (their pair was the one already stored; a lenient reader gave the same error from the PGM
  check) and were killed once the tests used a new pair and a character the lenient reader
  drops. The first run of the mutants also showed a flaw of the runner, not of the code: a
  same-size mutant's `.pyc` outlived its restore within a second and failed the next mutants
  (`PYTHONDONTWRITEBYTECODE`; the whole set was run again). The duck: its fixtures and the two
  digest tests byte for byte as before (the digest of the fixtures and the two files is the same
  before and after each commit), `test-duck` PASS after each commit.
- **Not built, and not covered (S3):** the site's extent for the free box (`FreeBox(site_extent=)`
  stays as S0 left it: nothing in the contract carries an extent to the navigator, 3.1 gives S3
  no such call, and the runner's side is step 10's); a run naming a map (`map` and `map_mode` in
  the goal's body, 3.1's refusals, Mission Control handing the navigator `map {path, sha256,
  source, anchor}`, the run's `map` record: no step's row of section 4 names it, S4's Map selector
  needs it, and the operator decides where it goes; until then `conditions.map` is written by
  nothing, and the retire refusal is tested with a row put in the store by the test); the Maps
  panel, ad hoc site creation and `kind` optional (S4); the PNG preview `.../image` (S4); `POST
  .../maps/save`, `parent` and 3.4's refusal of a default with no `anchor.by` (S6: every map an
  S3 call makes has one); a floor plan or a scan import (S4, S5); an MCP tool for maps (the
  allow-list has no map call; an agent cannot import, change or retire one, a read tool was not
  asked for); the folder store (Q8); a map larger than 16 MB in base64 (413) or the time and memory
  of a large one (a 1100 by 1100 import was run once in the tests, not timed); two Mission Controls
  on one state folder; a disk that fills mid-import (the staging folder is removed, the record not
  written; not tested); `chmod` where the file system has no modes; a `.incoming-*` folder left by
  a crash (harmless, not cleaned up); the Observatory and the runner reading a stored map; tokens
  on the new routes (the generic rule applies, no map-specific test); the real browser upload
  (`btoa`, `FileReader`: S4).
- **A run names a map (acceptance gap N1, 2026-12-09; closes the first item of "Not built" above,
  and the run-naming part of S4's Map selector):** a run's body (`POST /goal-runs`, `POST
  /goals/{id}/runs`) takes `map_mode` (`live`, `scene`, `prior`) and, for `prior`, `map {site?,
  id?}` (none: the site's default). 3.1's words, taken as they are: it belongs to the run, as
  `start_pose` does, so a saved goal carries none. Mission Control hands the navigator
  `map_mode: "scene"` or `map {path, sha256, source, anchor}` from the stored files, writes
  `conditions.map_mode` and `conditions.map` (the id: what S3's retire reads, now reached by a real
  run), and refuses an unknown, retired or other site's map, a prior run with no site or default,
  and the scene for a real robot before a run exists; a placed start and the goal kinds that need a
  growing map are refused as a run, in `capability_refusal`'s form. The Goal panel's Map choice
  (`GET /robots/{id}/map-choices`) offers the robot's live map, the scene for a simulated robot,
  and the site's maps, the default first; a robot with no live map whose navigator does not say it
  senses drops is offered no empty box (D19) and takes the scene, else the site's default map, with
  the reason in a line. Where the RFC was silent, the smallest rule: the navigator reads the stored
  YAML by its path, so Mission Control and the navigator's server share a machine and a `--state`
  folder; `conditions.map` stays the id (S3's contract) and the sha256 follows from it, since a map
  never changes; a team or several robots take no map. Proof: `test_run_map.py`, the Map choice in
  `test_page.py` and `test_nxt_page.py`, and `test_nxt_navigator_sim.py` taking a goal through
  `POST /goal-runs` with `map_mode: scene` to `reached` by the simulator's truth. Not built: the
  recorded `map {mode, source, id, sha256, anchor}` of the run's header (the runner's own record is
  `map` in `runner.json`; Mission Control keeps the two `conditions` keys), the MCP tools'
  `map_mode`, a stored map run end to end against the runner (its spec is tested at the client's
  seam; only the scene went all the way: S4's acceptance has since taken a stored floor plan all the
  way, and the navigator's `map` event is the run's record of it), the Maps panel and the rest of S4
  (built: S4, below).

- **S4, the library on the page (2026-12-10, branch `s4-maps-panel`; the plan is
  `docs/wip/RFC-0040-S4.md`):**
  - *The converter.* `runfile.floorplan` (Pillow imported inside `convert`: the approved
    `runfile[maps]` extra, Mission Control's dependency only; `apps/mission-control/uv.lock` is the
    one lock changed, and a test pins that importing the module loads no `PIL`). A picture's pixels
    (u right, v down, after the EXIF turn: what a browser shows, so the page's clicks and the
    server's reads are the same pixels) become the core's grid: scale `length_m / |p2 - p1|`, `+x`
    by the optional third point (else the picture's right), the grid's corner the picture's corner
    floored to a cell, each cell a wall when any of `ceil(cell / pixel)` samples a side is darker
    than `wall_below` (128), a plan far finer than the cell reduced first so a thin line is not
    skipped, transparency flattened on white. The free space is a four-connected flood fill from the
    point marked inside, through cells that are not wall and have a picture under them (Q2);
    everything else is unknown. `leaks` is the fill reaching the picture's edge: a gap in an outer
    wall (the import is refused as `floor_plan_leaks` unless `accept_leak`). The pair is written by
    `gridfile.encode` (new; `write` is now it plus the files), so a floor plan is stored exactly
    like any grid file.
  - *The calls* (`CONTRACT.md`, "A site's maps"): `POST /sites/{s}/maps` takes `source:
    "floor_plan"` (the picture in base64, `scale {from, to, length_m}`, `origin`, `inside`, optional
    `x_axis`, `resolution_m`, `wall_below`, `anchor`, `accept_leak`); `POST /floor-plans/preview`
    (no site: an ad hoc site previews before it exists; nothing is stored); `POST /sites` takes
    `kind` optional (`place`, Q9) and `map`, the site and its map in one transaction (a refused map
    leaves no site, no name taken); `GET .../image` (a PNG of the stored grid,
    `runfile.floorplan.preview_png`, standard library) and `.../files/original` (the picture as
    received, kept read only in `<state>/site-originals/<sha256>.<ext>`). The record keeps `original
    {format, name, sha256, bytes, file, width, height}` and a `provenance` of the operator's marks.
    `POST /sites` and the preview take the 16 MB body bound the import has; the MCP allow-list still
    has no map call.
  - *The page* (`web/maps.js`, loaded before `app.js`, wired by `Maps.init()`): a Maps panel (list;
    Show, rename, Make default, Place, Retire with the two presses; an import of a `.yaml` with its
    `.pgm`, or one picture), a **Stored map** choice in the Map card's bar that draws the map in the
    site frame under the areas and objects (the PNG, unknown transparent, placed by the anchor,
    turned maps included; it follows the Goal panel's Map choice one way: picking a map there shows
    it here (`prior:<id>`; `live` shows none), while this choice only changes the canvas and never
    the run's map, the operator's decision), place by hand (x, y, turn: the map drawn at them over
    the shown one as you type), and the floor plan steps on a canvas (two ends of a length and its
    metres, the origin, `+x` optional, a point inside; Preview draws the converted grid over the
    picture, with the size, the free area and whether it leaks; "import anyway" for a leak). *Into a
    new site* is the ad hoc site: a name and a file, and the selected robot put there when its box
    is ticked. A change of the maps reads the Goal panel's choices again.
  - *Where the RFC was silent, the smallest rule:* Q5 as the operator decided (Pillow on the server,
    the page sends the file as it is; the sixty-line PNG reader is not written); the anchor is
    identity at import and placed by hand afterwards (the picture's origin is rarely the site's);
    the fill's leak is a refusal with an override, not silent; the stored pair's name inside the
    YAML is `floor_plan.pgm`; the image is the stored grid and the anchor is applied by the page, so
    one picture serves any placement; the guide's shots and the acceptance use one more process of
    Mission Control (below).
  - *Proof:* `test_floor_plan.py` (65 checks: the scale from two points on any axis, the origin and
    `+x`, a one-pixel wall at a 5 cm cell, the fill and a gap leaking, a turned room leaking, the
    four-connected fill on a one-cell diagonal, the thresholds at their edge, grey, RGBA with black
    transparent pixels, palette, JPEG, an EXIF turn, a 1 mm plan, every refusal, no Pillow: a
    message naming `runfile[maps]`, the preview PNG's rows and shades), `test_api_floor_plan.py`
    (49), the page tests `test_maps_page.py` (the panel in process: import, selector, rename,
    default, retire, place by hand read back from the canvas's pixels, the Goal panel following, an
    ad hoc site, a refused pair, 400 px) and `test_floor_plan_page.py` (the wizard against Mission
    Control in its own process and environment: marks clicked on the canvas, preview, a leak refused
    and then accepted, the apartment's plan, an ad hoc site with a plan). Mutants on scratch copies
    of the converter: 17 of 17 killed after the first round (which left eight alive: a fill that
    leaks into cells the picture does not cover, an origin rounded not floored, transparency not
    flattened, the threshold's comparison, an eight-connected fill, a scale from one axis, and the
    preview's row order and shades, each now a check).
  - *The acceptance* (`test_floor_plan_sim.py`; `make test-floor-plan-sim` is in `make ci` with the
    kinematic engine, the quick version; the MuJoCo proof below was run once by hand under
    `scripts/sim-lock`, and is run again with `scripts/sim-lock -- make test-floor-plan-sim
    FP_ENGINE=mujoco` (needs `make robots-lego`); MuJoCo is not in CI): the page, in a headless
    Chromium, imports the simulated apartment's plan (walls and the stairs drawn from
    `scenes/apartment/scene.json`, 100 px a metre, furniture left off: `tests/floorplan_fixture.py`)
    by hand: the picture, the south wall's two ends and 8 m, the origin at the outer wall's
    south-west corner, a point in the corridor, Preview ("185 x 145 cells of 0.05 m, 43.08 m2 free,
    3095 wall cells"), Import, Place at (-4, -3) (the scene's corner, so the site frame is the
    scene's), Make default; picks it in the Goal panel's Map choice, places the NXT at (-0.4, 2.3)
    facing north, sets the goal (1.0, 2.0) across the bedroom's wall and presses Run now. The
    imported map is `floor-plan-of-the-apartment`, sha256
    `a2fbcc4bb9c3944cde410c2e285b025341dc35f9842f040707ca598655198114` (the same in both runs: the
    page's clicks landed on the same pixels both times). Goal run 1, state `reached`, as expected,
    `conditions.map_mode` `prior`, `conditions.map` that id. MuJoCo: run key
    `nxt-shooterbot/apartment/mc1-20261210-105339`, 171 truth samples, the last (0.898, 1.977)
    within the profile's 0.3 m of the goal, the runner's truth guard finds no contact and no drop
    approached, the first plan goes through the door gap at (0.525, 1.825) (a free grid goes
    straight across at y 2.0), the track never enters the stairs the plan drew, the run's `map`
    event says mode `prior`, source `floor_plan`, that sha256, frame `site`, anchor (-4, -3);
    `runfile.catalog` loads the run (ended, no reject), the validator takes every record, and
    `observatory runs apartment --json` lists it. The kinematic engine passes the same 16 checks
    (run key `.../mc1-20261210-105105`, 268 samples, last (0.995, 2.192)). The plan agrees with the
    scene: 100% of 654 sampled points inside a wall box are occupied cells of the plan and no
    occupied cell of the plan stands where the scene's own map for the NXT is free (a stair's edge
    aside). The two page bugs the run found are fixed with page tests: the Goal panel's Map choice
    was not read again after a map was imported, so the prior map was not offered until a reload;
    and the stored map was not drawn when the Map layer was off for a robot given that map. The
    guide step and its two shots (`make screenshots-guides`, the guide's 19 and 20; 01 and 06 to 10
    retaken for the Stored map choice) are in `docs/guides/mission-control.md`.
  - *Not covered (S4):* the page's "Save this run's map" button, which S6's contract assigns to S4
    and which was not built (the Maps panel lists a saved map and says when it is not placed, but
    only the API saves one); a drawn door's leaf and swing: the converter takes every dark pixel as
    wall (the table in section 3.2 says drawn doors' leaves are not), so a doorway drawn with its
    swing is closed and the leak check cannot see it; the guide and the wizard say to erase door
    arcs or lower `wall_below` first, and no detection is built; a real flat's plan, a photographed
    or perspective-skewed one, a PDF (the page says to save it as a picture), a plan with a scale
    bar; the marks by keyboard (the canvas takes clicks and taps only); two maps of one site aligned
    (the overlay is by eye); a plan over 1500 cells a side (refused, the limit tested on a small
    one) and the time of the fill on one (a 184 x 144 plan converts in about 0.01 s); the duck on a
    prior map (its mapd is still its map); the real NXT or EV3; a token on the new routes; a stored
    map drawn over the robot's live map (the live layer is above, and the two are never merged:
    prior plus live is S7); `kind` on an old site; the Observatory drawing the prior under a run
    (its reader drops the `map` event's content: the run is found by its key and the record read
    from the file); `POST /sites/{s}/maps/save` and S6; the Observatory's reason text and the other
    agents' edits to `app.js`; the browser's EXIF turn in a real phone photo (the server's turn is
    tested on a JPEG with the tag, not against a browser's).
  - *Slips:* the first run of the floor plan page test and the guide's Mission Control subprocess
    read the operator's installation file (`ROBOTICS_LAB_INSTALLATION` was unset), which could name
    a telemetry stack (`sink_from_installation` reads it); fixed (both now get a scratch
    installation). I did not check whether this machine's file has a telemetry block, so I do not
    know whether a metric was sent. One acceptance run listed runs with the Observatory's CLI before
    its index was set, reading the operator's index (read only; fixed the same way).
- **S6, save a live map (nine commits on `s6-save-map`; the plan is `docs/wip/RFC-0040-S6.md`):**
  `POST /sites/{s}/maps/save` `{run, name?, parent?, default?}` keeps a finished goal run's last live
  map as a site map, `source: "live"`. **Where the grid comes from** (ADR-0038 rule 4: Mission Control
  reads runs through the Observatory's API, never its files): the Observatory's `GET /runs/{key}`
  (read only once its `status` is `ended` or `stopped`: a goal run ends before the Observatory has
  followed the run's `end` record, and a live run is served as a prefix; `live` is `409
  run_not_final`, `broken` `409 run_broken`), then `state` (the last tick's `t` and `world_index`)
  and `frames?from=t&to=t` for that world's grid (`res`, `w`, `h`, `origin`, `cells`). No Observatory
  route was added. This is not 3.2.5's wording ("the navigator already serves `map` between goals"):
  that call is mapd's current grid in the latest placed goal's frame, not the finished run's, so the
  recorded `world` is what a save reads; in substance both are the same grid. The grid is written by
  `runfile.gridfile.encode` (new; `write` is encode and two file writes, the same bytes) as `map.pgm`
  and `map.yaml` and stored by the path an import takes (`Sites._store_map`, factored out of
  `import_map`: one folder named for the pair's sha256; the same grid saved from two runs is one
  folder). **The anchor rule (3.4):** a run with a `start_pose` had its belief placed in the site
  frame, so its grid is in it: anchor `{0, 0, 0, by: "identity"}`; a run with none is in the robot's
  own frame: the same numbers with `by: null`. A map with no `by` is saved and listed, and is refused
  as the default (`422 map_not_placed`, at save and in `PUT`) and as a run's prior map
  (`MissionControl._map_choice`, the one change in `core.py`), and the Goal panel's choice does not
  offer it; placing it by hand (`PUT` with an `anchor`, `by: "hand"`) lifts all three. A run whose
  robot set the site's dock (`robot_frame` `dock`) is not treated as placed: only a start pose is.
  **Refusals** (all before the Observatory is asked, or before anything is kept): unknown site, run
  or parent; a run of another site; a group; queued or running; a run that planned on a map it was
  given (`conditions.map_mode` `prior` or `scene`: the world event records the map source's grid,
  so a save would store the prior again) or whose robot has no `map` capability (the free box is
  all free cells and would pass the known-cell check); no run key, no Observatory (the robot
  adapter's `observatory`, else the installation file's), an Observatory that is down or answers
  something else; no map in force at the last tick, or a map with no known cell; the same run twice
  at a site (`409 already_saved`); a name in use. `parent` is the operator's word, never inferred
  (a prior run builds no live map: 3.3), and it may name a retired map. `default: true` in the
  body, beyond the row's "`parent`, the anchor rule", is the operator's act in the same call;
  Q6's "revisit does not replace the default" holds when it is left false. The provenance is
  `{goal_run, run_key, robot, start_pose, from: {t, world}, observatory, mapper}` (`mapper`: the
  profile's `localisation.source`, `mapd` for the duck; the version 3.1 asks for is not recorded).
  The call is in `apps/mission-control/CONTRACT.md` ("Save a run's live map").
- **Proof (S6):** `test_gridfile.py` (`encode`: 4 checks), `test_sites.py` (about 30 more: the
  record, the stored pair, the anchor rule at save and in `PUT`, `parent`, the duplicate, each
  refusal keeping nothing), `test_map_save.py` (52 checks over a real socket against a stand-in
  Observatory that answers the three routes in the Observatory's documented shape: the happy path,
  the exact calls made, 29 refusals each leaving the map list and the folders as they were, an
  Observatory that is down, none named), `test_run_map.py` (an unplaced map refused as a prior map,
  not offered, offered once placed), and `tests/sim_savemap.py` (`make sim-savemap`, under
  `scripts/sim-lock`, not in CI), the row's proof on the real stack: the duck in the simulator, the
  real navigator behind `lab-nav-server`, an Observatory of its own on a free port, Mission
  Control. Run `duck/apartment/mc1-20261210-094916`: `explore` with a start pose (the duck's true
  pose, read by the test, so the site frame is the simulator's world), 2 minutes, `done`, 2885
  cells; saved as `first-walk`, sha256
  `6465b078254bb0583296a1a608f9c26eb60feafb6943bef1245b91789236cd3d`, 97 x 110 cells at 0.05 m,
  anchor identity by identity, provenance `mapper: mapd`, equal cell for cell to the Observatory's
  last map of the run; made the default; the simulator reset; run `duck/apartment/mc2-20261210-095131`:
  a `point` goal 2.89 m from the start with `map_mode: prior` and the site's default map, `reached`,
  the simulator's truth 0.20 m from the goal in the site frame. The Observatory's first map of the
  second run is the saved map cell for cell (size, cell, origin to 1e-6) and its first plan runs
  from the start pose (0.02 m) to the goal (under 1 mm); the navigator's own record
  (`ticks.jsonl`) has one `map` event: mode `prior`, source `live`, the saved sha256, the identity
  anchor, frame `site`.
  Of five runs of the harness, the fifth passed and four failed: the goal-picker wanted a clearance
  the dock's pocket does not have (runs 1 and 3), the second timed out on a `GET` of the goal run
  under load 50 to 100 (the 30 s client bound; "Cannot operate on a closed database" in the server as
  the harness shut it down; not diagnosed, not seen in the next three), the third compared a start
  pose Mission Control had normalised by 1e-17 exactly, and the fourth asserted that the Observatory
  lists the navigator's `map` event, which it does not (below). Every other check passed in the
  fourth run, the whole chain included.
- **Not covered (S6):** the page's "Save this run's map" button and the maps panel (S4); a run
  whose last `world` was recorded after its last tick (the Observatory has no route that serves it;
  the navigator writes a tick after every world, except when the localisation has no pose); a robot
  other than the duck's mapd (SLAM Toolbox's and nvblox's maps: S7); the `mapper`'s version; a
  second Observatory host (the call is a client of its HTTP API; a firewall or a proxy between is
  untested); a revisit saved with a `parent` on the real stack (the unit tests save one against the
  stand-in); `anchor` for a run whose frame is the dock's, not a start pose's; the real duck; a
  second run planned on the saved map that is not a `point` goal (`explore`, `inventory` and
  `go_to_object` are refused on a prior map, 3.3); the map's use in the duck after a long walk (the
  harness did one 25 to 32 s goal); mutants (S1 to S3 ran them; this step did not). **The
  Observatory does not list the navigator's `map` event** (its reader's `EVALUATOR_FIELDS` has no
  `map`, as S2 noted): the second run's record of its map is in the navigator's `ticks.jsonl` and,
  indirectly, in the first `world` the Observatory serves; showing the event there, and the
  scoreboard's "never pooled" rule, are still not built. The harness's reset runs `sudo -n systemctl
  stop duck-ether` (18 lines "a password is required" in the journal over the five runs of this
  step, no `pam_faillock` entry; it is `robots/duck/sim/reset_sim.py`'s, as for `sim-duck`).

## 5. Open questions

Each with a recommendation; the operator decides.

- **Q1. Several maps per site, one default?** Recommended: yes (3.1). The alternative, one map
  per site, would force a revisit to overwrite.
- **Q2. A floor plan's free space: flood fill from a point the operator marks, or all non-wall?**
  Recommended: flood fill; the rest unknown. A flat's outside is not free ground, and a missed
  wall gap shows at once as the fill leaking.
- **Q3. Drops in the scene mode: in the map or out?** Recommended: out (3.2.4); the cliff guard
  and the side sensing stay what is tested. If the operator wants a fully known map for planning
  tests, a second mode name, not a flag on this one.
- **Q4. The iPhone export: OBJ or PLY first, USDZ later?** Recommended: OBJ or PLY, no new
  dependency; USDZ needs a USD reader, and a dependency is the operator's to approve. Which
  scanning app: not known.
- **Q5. Pillow for floor plan images, or the browser re-encodes to PNG?** Recommended: the
  browser re-encodes, the server reads PNG and PGM with `zlib`; Pillow is a dependency needing
  approval. The cost: a PNG decoder of about sixty lines to keep, non-interlaced 8-bit only.
- **Q6. Does a revisit's saved map replace the old default?** Recommended: no; it is a new map
  with a `parent`, and making it the default is the operator's click.
- **Q7. Where the converters live:** `runfile` (next to `scenefile`: the one library `navcore`,
  Mission Control and the runner may all import), a new `libs/mapfile`, or `navcore` (which
  Mission Control may not import: `check_boundaries.py:84`). Recommended: `runfile`, split later
  if it outgrows the run format.
- **Q8. The older folder store** (`worldmodel.site.Site`, `duck-site`): migrate its sites into
  Mission Control and retire it, or leave it and say so? D12 says "no second store" and today
  there are two. Recommended: retire it in its own change under ADR-0034 (convert the existing
  folders once); not part of this RFC's steps. Whether the navigator's `SITES` default still reads
  it: not checked.
- **Q9. `kind` optional for an ad hoc site** (default `"place"`)? Recommended: yes.
- **Q10. Is a robot with no map and no live source (an NXT on odometry alone) refused a goal
  run?** Recommended: yes, naming the missing map; it was given an all-free box only because
  the old plugin built one (D2, amended).

## 6. Alternatives considered

Per decision in 3.1 to 3.5. Rejected whole: **a map service apart from Mission Control** (a map
server as in Nav2) - another process and store for what is a few files per site, and the robots'
navigators would still need a source that reads a file; **converting every format at run time
in the navigator** - the navigator then knows meshes and images, and the stored file cannot be
checked before a run; **the Jetson's mappers as the first map sources** - nothing of them is
running (RFC-0039 section 5), and nvblox's output is not a grid (RFC-0025 section 3.9).

## 7. Not covered

- **Prior plus live** (3.3): the overlay's rule for a conflict, the frontiers on a partly known
  map, and whether live sensing may clear a prior wall.
- **Global localisation** (scan matching, AMCL-like) and landmarks as a first fix (3.4).
- **Multiple floors, stairs and elevators**; a map is one flat plane at one height band.
- **Merging two robots' live maps** (3.4), and a site's map changing over time (a moved wall).
- **USDZ, a real iPhone scan, photogrammetry meshes** (S5, Q4).
- **SLAM Toolbox's pose graph, nvblox, cuVSLAM** as map sources (S7).
- **Doors** as map features, **semantic layers on the grid** beyond the areas Mission Control
  already keeps, **no-go areas on the map** (guardrails already name areas: `CONTRACT.md:270-279`).
- **Map access control, sharing sites between operators, backup** (the site export is the only
  backup today, `sites.py:336-353`).
- **The runs' maps in the Observatory** (drawing the prior under a run): not designed here.
- **Costs**: the size of a map on disk and its load time are small by the arithmetic (an
  8 x 8 m flat at 0.05 m is 160 x 160 cells) but were not measured.

## 8. Not verified

- The ROS map_server's file format and thresholds, the `map_saver` pixel values, SLAM Toolbox's
  saved maps and posegraph, AMCL and nvblox's output: from memory or from RFC-0025's research,
  not checked against an installed ROS 2 here.
- The iPhone scan: units, axes and what the operator's app exports; no scan exists in the
  repository (not checked beyond a search of the docs).
- That `navcore`'s planner behaves on a prior map as it does on mapd's: the duck's cost layers
  were tuned on mapd's grid (`grid.py:11-49`); only a run will show it.
- The LEGO profiles' robot height for the band, and the EV3's scene (one scene exists).
- Where Mission Control keeps its data folder, and whether the page's canvas re-encoding can be
  tested in its page tests.
- `core.py:519`'s rehearsal against the scene mode (3.5).
- The seam was first read on `rfc38-step6b` at 83f9e52; it is on main since cb2841b and its line
  numbers were re-read on main at fc6c4b4 (2026-12-08, the advisor's m2). The step 6b plan it cites
  lives in the `step6b` worktree, not on main.
- The existing site folder store's current use by the navigator (Q8).

## 9. Decisions (the operator, 2026-12-08, one by one)

| Q | Decision | As recommended |
| --- | --- | --- |
| Q1 | Many maps per site, one default | yes |
| Q2 | A floor plan's free space by flood fill from a point the operator marks | yes |
| Q3 | **Drops are in the map** in the scene mode: drop hazards and boxes below the floor become occupied cells | no |
| Q4 | **USDZ now**, beside OBJ and PLY; a USD reader is approved as a dependency | no |
| Q5 | **Pillow** reads floor plan images on the server; approved as a dependency | no |
| Q6 | A revisit's saved map is a new map; it becomes the default by the operator's click | yes |
| Q7 | The converters live in `runfile`; refined 2026-12-08 to the `runfile[maps]` extra, below | yes |
| Q8 | The older folder store (`worldmodel.site.Site`, `duck-site`) is retired in its own change, its sites converted into Mission Control once | yes |
| Q9 | A site's `kind` is optional (default `"place"`), so an ad hoc site is a name and a file | yes |
| Q10 | **A robot with no map source and no live map plans on an all-free box**, not refused | no |

What the four changes do to the design:

- **Q3.** 3.2.4's converter marks drops occupied, so a scene-mode run plans around a stair it was
  told about. The cliff guard and the side sensing are then rarely what stops the robot in that
  mode; the exploring runs and the `prior` runs from files still test them. The table in 3.2
  reads, for the scene: occupied are the boxes in the band and the drops.
- **Q4.** Step S5 reads USDZ as well as OBJ and PLY; the reader (Pixar's `usd-core` is the usual
  one; its size and platforms not checked) is pinned in `runfile`'s lock when S5 is built.
- **Q5.** Step S4 reads JPEG, PNG and the other formats Pillow knows on the server; the page sends
  the file as it is, and the sixty-line PNG reader of 3.2.2 is not written. PDF floor plans are
  not covered by Pillow alone (not checked); a PDF is converted to an image before upload.
- **Q10.** Step S0 keeps an all-free box as a map source of the core (`free_box@1`, `live =
  False`), the fallback when a run names no map and the robot has no live map. Its extent must not
  come from the scene file (ADR-0022; today `dead_reckoning.bounds()` reads it,
  `dead_reckoning.py:94-95`): the site's extent when a site has one (its default map's, or its
  areas'), else a square around the start pose of a size the profile gives. The run records
  `map {mode: "free_box", extent}` so it is never mistaken for a planned-on map.
  *Corrected 2026-12-08: this bullet ended "RFC-0038 step 10 can therefore go before S0 and S2:
  the NXT plans on the box as today." That contradicted the extent rule just above it (today's
  box is the scene's bounds, which the rule forbids) and the free box's blind spot: see the
  advisor's answers below (M1, M6). The sentence is withdrawn.*

### The advisor's review and the operator's answers (2026-12-08)

The advisor's review of RFC-0038 revision 3 and this RFC
([the review](../wip/ADVISOR-REVIEW-2026-12-08.md)) gave the operator eight questions; they answered
all as recommended (RFC-0038 section 10, D14 to D21). Four touch this RFC:

- **Q7 refined (answer 4, RFC-0038 D17): the `runfile[maps]` extra.** The converters live in
  `runfile` (Q7 stands), but what they need beyond the standard library is an optional extra,
  `runfile[maps]` (Pillow for floor plan images, Q5; the USD reader for USDZ, Q4), installed by
  Mission Control only. The converters import it lazily, inside the function that needs it. The
  PGM+YAML reader, the one the navigator uses, is standard library only. A test fails if `PIL`
  or `pxr` is imported in `navcore`'s venv, so the navigator, the duck, the connector, nxt-web,
  the Pi and the Jetson never carry them (the advisor's M4). The approvals in Q4 and Q5 stand;
  `usd-core`'s aarch64 wheels are still not verified, and with the extra Mission Control's host is
  the only place that has to have them.
- **`goal.start`'s `map` carries `anchor` (answer 5, D18).** `map: {path, sha256, source,
  anchor}` and `PriorMap(path, anchor)`; 3.1 and 3.3 are amended in place. The anchor is
  `{x, y, yaw}` of the map's origin in the site frame; placing is not baked into the file, so its
  sha256 is stable (M5).
- **The free box and step 10 (answer 6, D19; amends Q10).** The free box is refused where the host's
  scene has hazards the robot cannot sense: a drop-blind robot (`range1d` reports no drops) in a
  scene with stairs, where nothing keeps it off them and a goal reached on the box is luck (M6).
  RFC-0038 step 10 is proved on the scene mode (S2) or on a prior map (S1), not on the box. (The
  unknown cells beyond the grid cost 15, not infinity: `grid.py:43`, `:212-233`.) This replaces
  the sentence Q10's note above withdraws.
- **S0's place (answer 3, D16).** S0 is RFC-0038's 6e and goes before 6m and 7a; the order is in
  section 4. S1 and S2 go before step 10, whose proof needs one of them (the operator, the same
  day: "S1 and S2 before step 10"); S3 to S6 follow it.

## Discussion

- 2026-12-08: written after the operator's decisions D9 to D12 (RFC-0038 section 9, ADR-0035) from
  a read of the code named in section 2; the operator's motivating case: "I go to a new apartment
  and make a plan without robot ever before being there."
