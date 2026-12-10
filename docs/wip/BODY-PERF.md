# Why the Body tab runs at 2 to 5 frames a second, and the fix (plan only, nothing built)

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

## Risks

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
  10.45 s are the diagnostic run's), the Observatory's 3D views on the same stage (they were not
  measured), phone widths with a hovered part (390 px hovered was measured once per version,
  3.5 to 12.5 /s), why the three red CI runs began at 9df36cb, and the GPU process's own CPU
  (unreliable here, see above).
