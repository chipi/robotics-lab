# Render cost of every 3D and canvas view: the Body tab first, then the rest (plan only, nothing built)

Part 1 is every view, measured the same way, and the plan. Part 2 (below it) is the Body tab's
own diagnosis, which Part 1 builds on. The Observatory numbers were taken after the Body tab's.

## Part 1. All views

### Method

The Body tab: `measure.py` (see Part 2). The Observatory: `measure_obs.py` in the same
scratchpad: the real server (port 8992) over a copy of the committed real-run fixture
`duck/ch24-s2/run-20261202-150710` (tests/fixtures/realruns, a recorded simulator run) with the
duck's meshes from the main checkout, and the NXT recording `run-20261114-145402` imported with
`observatory import --robot nxt`; `/web/three/#scene=..&run=..`, then `miniview.setView(v)`. Each
view is measured **paused** (nothing touched) and **playing** (the transport's Play, looping, 1x),
3 s windows, at 1440 and at 390 px. Counted from an init script: a rAF counter loop (page frame
rate), WebGL `drawArrays`/`drawElements` calls and triangles, `adapter.draw` calls (the shell's
one entry to a render); CDP `Performance.getMetrics` for main-thread busy; ms per frame from a
second pass with a 1-pixel `readPixels` after each draw (that pass adds the stall itself, so its
frame rates are lower than the plain pass). Same host, back to back, **load average 30 to 60 on 32
cores throughout**: an "idle" page that is plainly doing nothing shows 25 to 60 fps from the
compositor alone, so read the idle rate as "not bound by us" and the GL columns as the evidence.

### The table

"Idle" = nothing playing, nothing hovered, state events arriving where the page has any.
Frames per event: GL renders per state event (or per tick when playing).

| View | Idle fps | GL frames per event or tick | Triangles per frame | ms per frame (GL sync) | Verdict |
| --- | --- | --- | --- | --- | --- |
| **MC robot page, Body tab** (1500 and 390 px) | **2 to 8** | **1 per event (4/s), nothing changed** | 797k (the duck) | **300 to 430** | **Bad: redraws on every event.** Part 2 |
| Observatory Look, Top (duck run) | 26 to 45 | 0 paused; 1 per tick playing | 1.59M (body + its ghost) | 470 (390 px) to 700 (1440) | Paused: good (0 GL). Playing: 1.7 to 2.3 frames/s, bound by triangles |
| Observatory Look, 3D / Iso | 45 to 48 | 0 paused; 1 per tick | 1.59M | like Top | same |
| Observatory Look, Chase | 45 | 0 paused; 1 per tick | 1.59M | like Top | same |
| Observatory Look, Three (three panes) | 26 to 60 | 0 paused; 1 per tick | **4.78M** (3 panes) | **1700** | Paused: good. Playing: 0.7 to 1 frame/s |
| Observatory Look, Eye | 60 | 0 paused; 1 per tick | 330 | 50 | GL cheap; playing it is main-thread bound (46 to 100 % busy): `lanes.js nearest` 252 ms/s, `getPropertyValue` 131, `renderInsp` 127 (profile, 390 px) |
| Observatory Watch (Both) | 37 to 45 | 0 paused; 1 per tick | 1.59M | like Top | same as Top |
| Observatory Look, Explore, Body kind (own renderer) | 60 | 0 (dirty flag), 0 GL calls in 3 s | the same body when it draws (not measured: 0 draws in the window) | not measured | Good: renders only when `dirty`; its rAF loop still ticks every frame doing nothing |
| Observatory Look on the NXT run (Top, 3D, Eye) | 60 | 0 paused; 1 per tick | 93 to 466 | not measured | Good: 12 to 15 ticks/s playing at 20 % busy |
| MC home map (2D canvas) | 60 | 2D redraw per state event (4.7 rAF/s asked) | none | not in the top 25 of the profile | Good on the fake robot's empty map; **not measured with a large map**, and maps.js is being rebased, so left alone |
| MC robot page tabs other than Body | 60 | none | none | none | Good: 60 fps measured on Overview |
| `web/proto/proto.js` (UX round 1 prototype) | not measured | `requestAnimationFrame(loop)` renders every frame, unconditionally | | | A prototype page, reachable by URL only; the one unconditional loop in the repository. Not measured |
| Not looked at | | | | | the Observatory's 2D canvases (lanes, explore map, depth, signals) and nxt-web's 2D canvas: they draw on events, none has a WebGL context, none was in a profile |

Not covered: a real GPU (every GL number here is SwiftShader; on a GPU the same frames cost
milliseconds and the Body tab's redraw is a waste, not a stall), live-following runs (a run
being written streams ticks into the Look page; the paused rows are the nearest I measured),
the 390 px Three and Watch rows with playback (run once), a large MC map.

### What shares which cause

1. **Over-invalidation, Body tab only.** Every state event renders the body again, pixels
   unchanged. The Observatory and Explore do not have it: the Observatory draws only when the
   shell asks (paused = 0 GL calls, measured), Explore only when `dirty` (0 GL calls in 3 s).
2. **Triangle count, every view that shows the duck.** 797k triangles a body, drawn twice in the
   Observatory (the body and its belief ghost, `body.clone`, app.js:80), three times over in the
   Three layout. Cost per frame 300 to 1700 ms in software GL. This is why a *playing* Observatory
   runs at 1 to 2 frames/s here, and why the Body tab's frame is so costly that cause 1 matters.
   It is a property of the duck's meshes (21 MB of STL, 38 files), not of any view's code.
3. **Per-frame DOM work while playing (Observatory Eye).** Main-thread bound, not GL: the
   inspector and the lanes' `nearest` run on every playback step. Separate; unrelated to 1 and 2.

### Does render-on-demand belong in the shared stage?

The stage (libs/web/stage, ADR-0021) "adds to the scene and never draws": it owns no renderer,
no loop and no invalidation, and the three renderer owners already differ (MC Body: `draw()`
coalescing one rAF; Observatory: the shell calls `adapter.draw`; Explore: a `dirty` flag and a
permanent rAF loop). The Observatory's rule is already right. The fault in the Body tab is *who
calls* `draw` (every event), not how `draw` schedules. A `libs/web/stage/redraw.js` helper is
worth having for two reasons only: one coalescing implementation with a frame counter the tests
can read, and one `changed(key, value)` helper for the "did anything a pixel depends on change"
comparison. It does not belong inside `createStage`, which has no renderer to call.

### Proposal

**Both, in this order of weight:** the rule in each view (the real fix), a small shared helper
(the pattern and the counter).

1. **Body tab, first** (it is the only view that fails and the one keeping main's CI red): the
   plan in Part 2 (`render`/`place` split; `update()` and `refresh()` ask for a GL frame only on
   a pose, health, style or lit-link change). Land it together with the frame counter and the
   test below. It does not need the shared helper; build the helper only if it falls out of this
   change as a few lines (`redraw(v, render)` with `invalidate()` and `frames`), else leave it.
2. **The helper, second:** `libs/web/stage/redraw.js` (`createRedraw(render) -> { invalidate(),
   frames, dispose() }`), adopted by Explore (replacing its idle rAF loop) and the Body tab; the
   Observatory keeps `adapter.draw` and exposes its existing call count as `frames` for the same
   test pattern (one line in `internals`).
3. **Triangles, third, and only on the operator's decision:** a display level of detail for the
   duck in `make robots` (for example at most 50k triangles in total), used by the web views;
   the full meshes stay for physics and Rerun. It would make a *playing* Look page and every
   software-GL test machine about 15x cheaper per frame. It changes what the operator sees, the
   `triangles` the body parts report and anything that tests mesh counts, so it is a design call,
   not part of the render-on-demand work. A smaller option: draw the ghost only when the belief
   body differs from the truth by more than a pixel (halves the Observatory's frames).
4. **Observatory Eye playback, fourth:** throttle `renderInsp` and the lanes' `nearest` to the
   paint rate they actually need (about 10 Hz or on change). Separate fix, separate test.
5. `proto.js`'s loop: leave unless the prototype is still linked; ask.

### One test pattern for every view

Count renders, never time. Each view exposes a render counter in its test hook (`frames` in
`window.__mc.body.state()`; the number of `adapter.draw` calls the Observatory already routes
through one function; Explore's `exploreView().frames`). The test:

1. Put the view in the state under test; read the counter `n0` and the input counter `e0` (state
   events seen by an `EventSource` listener added with `add_init_script`, or the playhead's tick
   count).
2. **Wait on `e - e0 >= 8`** (a wait on a count, so it is as long as the host needs), with
   nothing changing in the picture. Assert `frames - n0 == 0`. Before the fix this is >= 1 for
   the Body tab.
3. Positive controls in the same test, each followed by "frames grew by >= 1": the thing that
   must redraw (a joint moved by more than the tolerance, a hover, an alarm, a resize, a theme
   change, a camera drag). One negative control per tolerance (5e-5 rad moves nothing).
4. For the Observatory: paused, 8 more `time` polls of the page change nothing (`frames` flat);
   `setTime` once adds exactly 1.

No threshold on seconds or frames per second anywhere; it passes at load 60 and at 2 fps.

### Risks of the plan

- A missed repaint source on the Body tab leaves a stale picture. Mitigated by narrowing only the
  two per-event callers and by the positive controls.
- The shared helper tempts a rewrite of the Observatory's draw path, which is correct and
  heavily tested (look pages). The plan leaves it alone and only adds a counter.
- A level of detail changes pictures; every screenshot-based and mesh-count test moves with it.
- Measurements are software GL on a loaded host: the ratios (0 vs 4 GL frames/s, 300 ms vs
  cheap) are reliable, the absolute rates are not, and CI itself was never profiled.
- Explore's idle loop and `proto.js` are minor next to the Body tab; doing them first would not
  turn main green.

## Part 2. The Body tab

**Trigger:** main's CI failed 3 of 5 runs since 9df36cb on `test_body_duck_page.py:241`, the
`#rp-body-view` screenshot with a dot hovered, timed out at 15 s. A diagnostic run measured the
page's `requestAnimationFrame` rate at 2.4/s in CI and 3.9 to 5.4/s here, hovered or not.

**Corrections to the working theory.** The main thread is not busy, and the cost is not new.

## Measured

Same page and scenario as the test (the duck on the fake robot, joints set to constant angles,
`#robot/duck-1/body`), Chromium with software GL as the tests launch it. Script:
`measure.py` in the session scratchpad (an init script counting events, `requestAnimationFrame`
callers by stack and GL calls; a CDP session for `Performance.getMetrics`, the sampling
`Profiler` and `SystemInfo.getProcessInfo`). 6 s windows. **The host was loaded the whole time
(load average 11 to 64 on 32 cores, other agents), so absolute rates move by a factor of 2 to 3
between runs; the comparisons below are back to back.**

| What | Result |
| --- | --- |
| State events on the stream | 4.0 /s (both fake robots); each `duck-1` event runs `paintBody` then `bodyview.update` |
| Body frames asked for | one per event: `update()` ends in `draw`, `refresh()` ends in `draw`; `draw` coalesces to one per animation frame. rAF callers by stack: `draw < refresh` 4.2 /s, `requestDraw < onEvent` (the map canvas, app.js) 2.5 /s, nothing else |
| Unconditional loop | None. No rAF loop, no `controls.update()` loop, `enableDamping` is not set, the trace and charts redraw only inside `paint`. (An overview page with the same events runs at 60 fps.) |
| Main thread, Body tab, 1500 px, idle or hovered | busy 5 to 11 %: script 2 to 4 %, layout 1 to 2 % (8 /s), style 0 to 1 %. Self time: `(idle)` 956 of 1011 ms/s. Inclusive: `paintBody` 6.6 ms/s (about 1.5 ms per event), `frame` (bodyview.js) 9 ms/s of which `WebGLRenderer.render` 5.7, `overlay.paint` and `panels.paint` about 3 |
| One body frame, JS side | 3 to 5 ms (render call, `shadow.update`, label placement) |
| One body frame, until the GL work is done (a 1-pixel `readPixels` straight after the render) | **300 to 430 ms** at 1500 px (canvas 994 x 628) and **295 to 300 ms** at 390 px (364 x 558); hovered (ghost) the same as solid. 3x the pixels costs 1.4x the time: the cost is per frame, not per pixel |
| What a frame draws | 70 visuals, 38 STL files, **796,844 triangles = 2.39 million vertices, non-indexed**, 70 `drawArrays` per frame (`tris.py`). SwiftShader shades every vertex on the CPU |
| Page rAF rate, Body tab | 8 /s (1500 px) and 15 to 20 /s (390 px) in the first, quieter runs; 2 to 6 /s while the host was loaded |
| Page rAF rate, same page, body frames suppressed (rAF calls from bodyview.js dropped, so nothing is drawn while events keep arriving) | 54 to 60 /s on the quiet runs, 19 to 27 /s at load 60; 390 px: 60 /s |
| Screenshot of `#rp-body-view` | 1.5 to 3.4 s with the frames running (0.3 to 0.8 s at 390 px); 0.13 to 0.78 s with them suppressed |

The GPU process's CPU time was 1400 to 1650 % in the quiet runs, but it was 1447 % in a run with
no body frames at all and 90 to 650 % in others, so I do not use it as evidence.

### Where the 200 to 400 ms goes

Not into the main thread: JS is 3 to 5 ms a frame. It is the WebGL frame, executed in software
(SwiftShader) in the GPU process, 2.4 million vertices a frame. The main thread is idle while
it waits, but the compositor cannot present the next frame until the canvas has, so the page's
animation-frame rate falls to the body's rate, and a screenshot (which needs two stable animation
frames and a fresh composited frame) queues behind a stream of 300 ms frames. DOM work (panels,
labels, leader lines, declutter) is about 3 ms/s and layout thrash is 8 layouts/s, each cheap: not
the cause. On the CI runner (fewer, slower cores) a frame costs more, the screenshot's share of
the pipeline is what timed out.

### Is it new since 9df36cb?

No. 9df36cb changes text formatting only (`wrapped` in bodyparts.js, label and tile text, the
trace heading), no GL, no scheduling. Compared with e65a6c25 (`git archive` into scratch), same
script, back to back, twice each: hovered 1500 px 3.0 to 3.5 /s (e65a6c25) vs 4.0 to 4.3 /s
(main); idle 390 px 8.0 to 8.8 vs 5.5 to 6.8 /s; one-pixel-sync frame 430 to 480 ms vs 370 to
385 ms. The differences are the host's noise (load 50 to 56), not a trend. The per-event redraw
is in e65a6c25's code too (`update` and `refresh` both end in `draw`). The hover-ghost screenshot
in the test is from b94dc9fc (2026-12-09), an ancestor of 9df36cb; I did not check whether
earlier screenshots in that test were as exposed. Why CI went red only since 9df36cb I did not
establish (the runner's speed and load are my best guess; not measured).

## Cause

`bodyview.update()` runs on every state event and ends with `draw()`, and `refresh()` ends with
`draw()`: **every state event renders the whole 800k-triangle body again, whether or not anything
visible changed.** In the test the fake duck's joints are constant, so every one of those frames
is pixel-identical to the last. Under software GL each costs 300+ ms, so the GL pipeline is
saturated at 4 events/s on this host and more on a slower one.

## The fix

Draw only when a pixel can differ. In `bodyview.js` (and `libs/web` untouched):

1. **Split `frame` into `render` and `place`.** `draw(v, what)` ORs two flags and the one queued
   animation frame does what was asked: `gl` (shadow update + `renderer.render`) and `place`
   (anchors + `overlay.place`).
2. **`update()` asks for a render only when the picture changes.** Compare the new joints with
   `view.pose` per joint with a tolerance of 1e-4 rad (0.006 degrees: 10 micrometres on a duck's
   link, under a pixel), and compare the health states by a signature (`JSON.stringify` of the
   states: an alarm's 60 s window running out changes a colour with no pose change). A changed
   pose or state: `gl` + `place`. Neither: nothing for the GL.
3. **`refresh()` asks for what it changed.** The lit link or the style mode changed: `gl` +
   `place`. Only the selection, the readouts or the label text changed: `place` alone (label
   widths move with text, so the declutter pass must still run), no GL.
4. The events that already call `draw` stay as they are and mean `gl` + `place`: camera
   `change`, `moveTo` done, resize, theme, X-ray, Labels, mount.
5. A frame counter in `state()` (`frames`: GL renders done), for the test.

Not proposed: lowering the triangle count (decimating the duck's STLs in `make robots`) would
cut the cost of every real redraw too, but it changes what the operator sees and is a
separate decision; a rate cap on redraws while joints move (for example 10 /s) is a cheap second
step if a real robot streaming motion still stalls on a software-GL machine; neither is needed
for the failure at hand. `app.js requestDraw` (the 2D map canvas, 3 ms/s on this page) is
maps.js territory, which another branch is rebasing; left alone.

## What it should achieve

- Idle Body tab (events arriving, pose unchanged): **0 GL frames**; page rAF rate up to the
  display's (60 /s on this host when it is quiet, 54 to 60 measured with the frames suppressed;
  target >= 30 /s here at any load below 20, and >= 10x today's rate on the same load).
- The hovered screenshot of `#rp-body-view` on this host: **under 1 s** (0.13 to 0.78 s measured
  with frames suppressed, against 1.5 to 3.4 s now); on CI it leaves the 15 s timeout the
  whole budget instead of a queue of 10 s. I cannot measure CI from here: the claim for CI is
  that the screenshot no longer competes with a frame stream, not a number.
- A moving joint still redraws, at most once per animation frame, as before.

## The test that fails before and passes after

In `test_body_page.py` (the fake body, no built meshes needed, so it always runs; the duck test
keeps its screenshot unchanged). It counts work, not time:

1. Open the Body tab, wait for the first frame. Read `frames` and the page's count of `state`
   events (an `EventSource` listener from `add_init_script`, as in the measurement).
2. Wait until **8 more state events** have arrived with the pose unchanged (a wait on a count,
   not a sleep: it takes as long as the host takes). Assert `frames` grew by 0. Today it grows
   by at least 1 (each event asks for a frame; the first animation frame after it renders), so
   it fails.
3. Positive controls, same style: change one joint by 0.05 rad, wait for the pose in `state()`
   to show it, assert `frames` grew by >= 1 and the link's quaternion changed; hover a dot,
   assert `frames` grew by >= 1 and the style is `ghost`; set a joint by 5e-5 rad, wait for 4
   events, assert `frames` did not grow (the tolerance); raise an alarm naming a joint,
   assert `frames` grew and the joint's colour changed; resize the window, assert `frames`
   grew. These guard the risks below.
4. Selection only: click a tile (the sheet changes), assert `frames` did not grow and the
   labels are still inside the view (place ran).

No wall-clock threshold anywhere, and no frame rate; it holds on a host at load 60 and on a
runner at 2 frames/s.

## Risks of the Body tab fix

- **A missed repaint source** leaves the picture stale: a change that today rides on the
  unconditional `draw` (the alarm window expiring, the fresh/stale flag if it ever tints the
  body, a texture or mesh arriving late, a theme or media-query change). Mitigation: every path
  that calls `draw` today keeps meaning `gl + place`; only the two per-event callers narrow, and
  the controls in the test cover pose, health, hover, resize.
- **Tolerance hides a slow creep**: 1e-4 rad per event, with the pose compared against the last
  *drawn* pose (not the last received), so a creep accumulates and draws when it adds up.
- **Label text without a GL frame** (the readouts change while the picture does not): `place`
  must still run; step 3 above keeps it.
- Software-GL hosts will still stall while a joint actually moves (300 ms a frame). That is the
  triangle count, not this fix; it is not hidden by it.
- Not covered by this diagnosis: the CI runner itself (no profile taken there; the 2.4 /s and
  10.45 s are the diagnostic run's), the Observatory's views (Part 1 measures them; not
  here), phone widths with a hovered part (390 px hovered was measured once per version,
  3.5 to 12.5 /s), why the three red CI runs began at 9df36cb, and the GPU process's own CPU
  (unreliable here, see above).

## Part 3. Stage C: a lighter duck for the web views (plan only, nothing built)

Approved by the operator after Part 1 (item 3 was first deferred, then not). This is the plan he
sees before it is built.

### What the prototype measured

Not committed code: `lod_proto.py` in the scratchpad reads the built STLs, clusters vertices on a
grid with a quadric-error representative per cell (numpy only), and writes a light set to scratch
(`lightduck/`, with the duck's real `robot.urdf` beside it). The same measurement scripts then
ran against it, full and light alternating, one at a time, the host at load 22 to 27 (the Body
rows at a quieter moment).

| What | Full set | Light set |
| --- | --- | --- |
| Triangles in the 38 files | 431,802 | 25,776 (6 %) |
| Triangles a view draws (70 visuals) | 797k | about 50k |
| Observatory Look, Top, playing: triangles per draw (body and ghost) | 1.79M and 1.82M | 99k and 100k |
| Observatory Top, ms per draw | 439 and 538 | 89 and 104 |
| Observatory Top, playing, draws per second | 2.7 and 2.3 | 10.3 and 8.3 |
| Observatory Three (three panes), ms per draw | 1260 and 1656 | 138 and 133 |
| Observatory Three, playing, draws per second | 1.3 and 1.0 | 7.7 and 7.3 |
| Body tab, ms per frame while a joint moves (quiet host, 1500 px) | 25.6 and 22.5 | 16.8 and 12.8 |

A frame's cost is mostly vertex work and it scales with load: the playing Look page gains 4x to
10x on a loaded host, the Body tab only 1.5x on a quiet one (it was 300+ ms only under load; its
fix was the redraw rule, not this). On a real GPU none of it matters; this is for the software-GL
machines the tests and CI run on, and for a laptop without a GPU.

Distance of the prototype from the original (a crude bound: original vertices to samples of the
simplified surface; the real check must use true point-to-triangle distance): worst part 5.3 mm
(an `xl330` servo, 4126 to 242 triangles), worst bounding-box shift 2.3 mm. The duck is about
0.25 m tall.

### How the light set is made

- **Tool:** numpy, which `robots/duck/from_mjcf.py` already imports (it comes with MuJoCo in
  `DUCK_VENV`). No trimesh, scipy, open3d or meshoptimizer is in any lock file, so none is added.
  The simplifier is about 60 lines (the prototype's `cluster`/`simplify`), added to `from_mjcf.py`
  as `lighten(verts, faces, budget)`, run on MuJoCo's compiled `mesh_vert`/`mesh_face` (already
  indexed, so no dedupe step) and written with the existing `write_stl`.
- **Target:** at most 50,000 triangles over the 70 visuals a view draws (the prototype: 26k over
  the 38 files, shared between visuals); each mesh gets its share of the budget by its triangle
  count, never fewer than 160 (a part of 12 triangles keeps its 12).
- **Two folders:** `meshes/` stays exactly as today (23 MB, not committed) for the video engine
  and as the reference; `meshes_light/` (about 1.3 MB) is new, same file names, not committed.
- **Checks the generator makes and fails on:** per mesh, bounding box within 3 mm of the
  original, the one-sided Hausdorff distance (2,000 sampled points each way, point to triangle)
  within 5 mm, and the signed volume within 5 %. The numbers are the operator's to change; they
  are the budget of the look, not of the physics. The joint frames cannot change: they come from
  MuJoCo's bodies, not from meshes, and `robot.urdf` and `fk_fixture.json` stay byte-identical,
  which the CI step below proves on every run.
- A one-off picture check (not in CI): the Observatory's Top view of the same pose with the full
  and the light set, overlaid; the silhouette's symmetric difference as a share of the body's
  area, reported with the screenshots.

### Which views use which

- **Light:** every web view of the duck: Mission Control's Body tab (picking and the labels'
  anchors included: they use the meshes' boxes, and the boxes move by under 3 mm), the
  Observatory's Look page in all its views, Explore's body, Watch.
- **Full:** the Observatory's video engine (`video/engines/blender_engine.py`), which renders
  pictures for people and is not interactive; anything that asks `?detail=full`.
- **Never:** physics. MuJoCo loads Pollen's own model (`DUCK_MJCF`); no simulator reads
  `robots/duck/meshes`.
- **How:** `robot.json` names `"display_meshes": "meshes_light"` when that folder exists; the two
  apps' mesh endpoints (`mission_control/api.py`, `observatory/server.py`) serve from it first and
  fall back to `meshes/`; the URL stays `robots/<id>/meshes/<file>`, so no page code changes and
  the committed `robot.urdf` is untouched. The description's `meshes_missing` keeps checking the
  full folder (a machine with only the light set would report them missing: the light set is made
  from the full one in the same run, so they come and go together).

### Tests and CI

- `fk_fixture.json`: unchanged (poses only). `test_kinematics` unchanged.
- Mesh-count tests: the duck's file count (38) and visual count (70) in `test_body_duck_page`
  stay; no test hardcodes the duck's triangle counts (grep: only the 12-triangle stand-in arm).
  `test_body_page`'s check that a served mesh equals the file stays true (its stand-in robot
  has no display set).
- New: a small test that the endpoint serves the display set when `robot.json` names one and the
  full set with `?detail=full`, in both apps (stand-in robot, no duck needed); one for the
  generator's budget and checks on a synthetic mesh (a subdivided box, a sphere): within the
  distance bound, fewer triangles, same bounding box.
- CI: `make robots-duck && git diff --exit-code -- robot.urdf fk_fixture.json` stays, and gains a
  committed `robots/duck/meshes_light.manifest.json` (per file: triangle count and bounding box
  to 0.1 mm; counts and boxes are stable across numpy versions where bytes are not). It then also
  fails when the simplifier's output changes, which is what "meaningful" needs.
- The duck's tests that skip without meshes still skip on the same condition (full set).

### Pictures that move

The simplified surface is visibly coarser only at close zoom; at the views' sizes the silhouette
moves by under 3 mm (a pixel is about 2 mm at 1440 px). Which pictures change: the docs' guide
screenshots of the duck (`docs/assets/screenshots/guides/mission-control/03-robot-body.png`, the
Observatory's `02-run-3d`, `03-belief-truth`, `07-eye`, `09-watch` and the README's, retaken by
`make screenshots`, which runs `scripts/look_shots.py` against the fixture run); the tests' own
pictures in `~/.cache/robotics-lab-tests` (not in git); the acceptance shots under
`/work/robotics-lab-acceptance2` (read only, not retaken). No test compares pixels against a
stored image of the duck.

### Risks of the lighter duck

- Faceting on curved parts (the shells, the sole) shows in the Body tab's close views and under
  X-ray; the budget is a number, and the picture check says by how much.
- A second mesh folder is a second thing that can be stale. It is made in the same run as the
  first and listed in the manifest the CI diffs, so a stale one fails a gate, but a developer
  who copies robot files by hand can miss it (the fallback to `meshes/` keeps it working).
- A machine that runs the MCP or video features on the light set would draw less detail than
  expected: those paths are named above and keep the full one.
- Vertex clustering does not preserve thin parts (the speaker, a bearing's rim) as well as an
  edge-collapse simplifier would; the per-mesh minimum of 160 triangles and the bounding-box check
  catch the worst, not every case.
- Measured on a loaded host with software GL; on a quiet one the Body tab gained 1.5x, not 10x.
- The generator becomes the part of `from_mjcf.py` that takes the longest to review; the
  prototype is 90 lines and ran in under a minute for all 38 meshes.

### As built

Built as planned, with one number that moved: the generator refines any file that fails its
checks, and the volume bound (5 %) made some thin parts keep more triangles than the proration
gave them, and a second rule (below) added more, so the 38 files are **56,490** triangles
(from 431,802), not 26,000; a frame's 70
visuals draw about 170,000 (the Observatory's body and its ghost) instead of the 1.8 million.
Worst file: surface 3.51 mm (bound 5), bounding box 1.31 mm (bound 3), volume 3.7 % (bound 5).

The refine decision and the check are two thresholds: a file is refined until it is inside
2.5 mm of box, 4 mm of surface and 4 % of volume, and the check holds it to the published 3 mm,
5 mm and 5 %. So no file ends at a bound, and a float that differs in its last bits on another
numpy cannot turn a pass into a fail. Every refine decision is also scored by how far it is from
flipping (a pass: its smallest slack; a fail: its largest excess), in units of 0.25 mm and
0.25 % volume; a file with a decision under 1 is refined on another schedule (another first
share, another growth) until none is, and the generator stops if none is found. First pass: two of
the 38 files (`upper_leg_left` at 0.37, `yaw_roll_motion` at 0.07) were knife-edge; after the
schedules, the smallest margin is **1.08** (`ankle_right`, volume 3.73 % against 4 %), the next
1.42 (`seeed_bearing__configuration__22x16x4`) and 1.97 (`xl330`). `make robots-duck` twice gives
the same bytes (manifest, every light STL, the URDF and the fixture).
`robots/duck/lighten.py` is numpy only; `from_mjcf.py` writes `meshes_light/` (2.7 MB, not
committed) and the committed `meshes_light.manifest.json`; the output is byte-identical on a
second run, and `robot.urdf` and `fk_fixture.json` do not change. The CI step's
`git diff --exit-code` names all three. `robot.json` gains `"display_meshes": "meshes_light"`; both
apps serve it by default and the full file with `?detail=full`.

Measured with the committed code, full set against light, alternating, the host at load 23 to 28
(Observatory Look, duck run, 1440 px, playing, 1-pixel sync per draw):

| | Full | Light |
| --- | --- | --- |
| Top: triangles per draw | 1.79M | 172k to 174k |
| Top: ms per draw | 485 and 487 | 124 and 91 |
| Top: draws per second | 2.7 and 2.7 | 7.3 and 10.3 |
| Three: triangles per draw | 6.0M to 6.4M | 529k to 533k |
| Three: ms per draw | 1903 and 1373 | 186 and 205 |
| Body tab, ms per frame while a joint moves | 21.2 and 21.0 | 34.6 and 22.0 |

The Look page is 4x to 10x cheaper a frame. The Body tab shows no gain here: after the redraw
rule its frames are few, and at this size the fixed cost of a frame (70 draw calls, the stage)
dominates; the 34.6 is one run at load 28 and the second is level with the full set. Faceting in
the retaken pictures (the README's three and the guide's Body, 3D, belief and truth, Eye and Watch
steps): none visible at their size; the feet's orange outline and the small green board on the
head are a little more angular in the Body step, which is the cost of the budget.
