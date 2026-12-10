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
