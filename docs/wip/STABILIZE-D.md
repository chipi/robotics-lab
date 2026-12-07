# STABILIZE group D: the replay page against the simulator's own logs

Written 2026-12-06. Scripts: `scripts/stabilize/select_d.py` (which runs hold D's cases) and
`scripts/stabilize/check_d.py` (the checks). Data: 16 of the imported runs under
`/work/microduck-nav-runs/r6`. The statements are [STABILIZE.md](STABILIZE.md), D; C is in
[STABILIZE-C.md](STABILIZE-C.md).

## How the checks stay independent

Each run's record and scene are copied to a scratch data directory and served by the Observatory
as it is. The page is opened in headless Chromium and the playhead set a quarter of the way from
one navigator tick to the next. What the page drew there is read from the page (the solid and
see-through duck's positions, the ring, the touch marks, the panel's values, the boxes, the bars'
pixels and the playhead's) and compared with values computed from `truth.jsonl`, `ticks.jsonl`,
`scene.xml` and `result.json`, and for the alerts from the record's own events (`runfile.mcapio`).
No page code is called to compute an expected value.

```bash
OBSERVATORY_CHROMIUM=~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome \
  nice apps/observatory/.venv/bin/python scripts/stabilize/check_d.py [--every N] [--only S] [--json F]
```

The system Chromium (`/usr/lib/chromium/chromium`, 152) hangs on this host after the first
module loads of any Observatory page; the Observatory's own page tests hang the same way
(`tests/test_realrun_pages.py`, `Page.goto: Timeout 30000ms`). Playwright's bundled Chromium
loads the same page in 2 s. Neither the binary nor `~/.config/chromium-flags.conf` changed since
September; the cause is not found.

## The runs

`select_d.py` over the 874 imported runs: 10 with a touch in `truth.jsonl`, 35 with alert events,
319 with a record tick without truth (most of them only the first tick), 676 in the format before
alert and contact events. The 16 checked: the two probes that touch from the start, four older
runs that touched, five with alerts, three with ticks without truth, two plain ones (one stalled).
2 to 465 samples a run, every second navigator tick.

## Results

| Statement | Result | Evidence |
| --- | --- | --- |
| D1 the solid duck is at a `truth.jsonl` row around the tick; the see-through duck is the navigator's pose by one rigid transform | BROKEN (1 run, 5 samples) | 15 runs: the solid duck within 1.5 mm of a truth row at every sample; the see-through duck fits one transform per run with a residual of 0.01 mm at most. The 5: below (D4) |
| D2 the ring shows exactly while the record's alert is on, centred on the solid duck, radius `alert_m` | HOLDS | 13 runs; 3 have no `alert_m` |
| D3 a mark per touch, at its point, past from its time | BROKEN (4 runs) | The probes: holds (their touches began before the truth log and are not judged). The four older runs: below |
| D4 nothing drawn that is not known; nothing known hidden by an absence | BROKEN | Three findings below |
| D5 the panel's truth, belief and distance are the drawn ducks | HOLDS, with one wording error | 16 runs; the wording below |
| D6 truth green, belief blue, the see-through duck in the belief colour, the legend lists the drawn problem layers | HOLDS | 16 runs |
| D7 the drawn boxes are `scene.xml`'s; the truth's centre is never inside one | HOLDS | 16 runs |
| D8 the bars start and end at the episode's times | BROKEN (3 runs) | Below |

### D4: a solid duck where the truth is not known

At a record tick without truth the page draws the solid duck at the belief and hides the
see-through duck (`app.js` `placeBody`, by design for a run that has no truth at all, a real
robot's). In a simulator run the solid duck means where the duck really was; there it stands where
the duck thought it was. Seen in `ab-a1/rep3/cur/ch24-s6` (t 54.145 s, no `truth.jsonl` row within
0.1 s) and on 5 samples of `item7-slow/ch1-s4` (the run C1u found, before the hold fixed the truth
copy: a truth row exists, the record has none; the panel's truth is `None` and the solid duck is
at the belief to 0.1 mm). The panel says "Truth: none in this run" at such a tick of a run that
has a truth elsewhere; its next line says "no truth at this tick".

### D3 and D4: the older records hide their touches and their missing alerts

Four runs of 2026-12-02 (`baseline-a/rep1/v2/ch24-s3`, `baseline-a/rep1/v1/ch3-s2`,
`diag-refuse/rep2/diag/ch24-s7`, `ab-regress-6/rep2/base/ch25-s2`) were recorded before contact
and alert events. `truth.jsonl` has 3 to 12 touch episodes in each; the page draws no mark and no
bar, and the problems lane is hidden. Only the verdict's text says it ("0.065 m from door_n, then
touched it"). `diag-refuse` spent time inside its `alert_m` with no alert event, and nothing on the
page says that this record cannot have one. The clearance lane draws "alert 0.130 m" on the three
runs that had no alert distance at all: the server falls back to the profile "as it is now"
(`server.py`, the clearance route) and the lane does not say so.

### D8: short bars are drawn long

A problems-lane bar has `min-width: 14px` (`shell.css`), so an alert shorter than 14 px of
timeline is drawn longer than it was: 0.15 s alerts end 0.42 to 0.73 s late on the page in three
runs (`item6-touch/ch25-s2`, `ab-a1/rep1/base/ch24-s3`, `ab-a1/rep1/cur/ch28-s8`). Their starts are
right.

### Info

- **B4's matter, not the page's:** two runs have samples with the truth more than 5 mm inside
  `alert_m` and no alert in the record: `item6-touch/ch31-s304-probe` (53 samples; the probe starts
  inside and never enters) and `diag-refuse/rep2/diag/ch24-s7` (34; older format).
- The record's alerts are fewer than the truth's stretches inside `alert_m` (2 against 3 in
  `ab-a1/rep1/base/ch24-s3`): the harness did not close and reopen over a 0.1 s exit. Not judged.

## Fixed, 2026-12-07

Each fix has a page test that fails without it; `make test-observatory-pages` passes (30 files),
and `check_d.py` over the same 16 runs: every statement HOLDS.

- **No solid duck where the truth is not known** (`app.js`, `truthGap`): at a tick of a run that has
  a truth somewhere, in the world frame, with none at this tick, the solid body is not drawn and the
  see-through body stands at the belief alone. A run with no truth at all (a real robot's) keeps its
  one body at the belief. `test_body_truth_pages.py`'s gap run asserted the old behaviour under the
  heading "nothing real is drawn where it is not known"; it now asserts the heading. On the real
  runs: `ab-a1/rep3/cur/ch24-s6` at 54.145 s draws no solid duck, and `item7-slow/ch1-s4`'s 5
  samples (the record without truth, `truth.jsonl` with a row: C1u's run) neither.
- **The panel's word** (`shell.js`): "none at this tick" at a tick without truth, "none in this run"
  only for a run without truth (`test_body_truth_pages.py`).
- **A bar as long as its span** (`shell.css`): the bar's minimum is 3 px (its border); the 14 px is
  an invisible click area round it, and the glyph may stand past a short bar's end.
  `test_problems_pages.py`: a 0.1 s alert in a 60 s run, its bar 14 px before, 3 px after, and the
  click still seeks.
- **An older record says what it lacks** (`shell.js`, the problems lane): a record whose verdict has
  only its words shows the lane with "Touches and alerts not recorded: this run predates their
  events. Its verdict: ..." (`test_problems_pages.py`). D3 and D4a now judge the older runs by that
  note.

**Not changed, the operator's to decide:** the clearance lane's "alert 0.130 m" on runs with no
alert distance of their own. The server reads the profile "as it is now" when a run has none, says
so in the line's tooltip, and `test_clearance_route.py` asserts it. Those runs alerted at the
footprint radius, if at all, so the line is a distance they never used; hiding it, or labelling it
in the lane rather than the tooltip, reverses a tested decision.

## The 3D, eye and chase views, 2026-12-07 (the operator: "check also 3d, eye and chase")

`check_d.py --view 3d|chase|eye`: the page opened in that view, the same checks (the objects are
the scene's; the view changes the camera), every tenth tick of the 16 runs, and the tick without
truth (`ab-a1/rep3/cur/ch24-s6`) every second tick. With the fixes above, in all three views D1 to
D8 hold, and each view's own:

| Statement | Result | Evidence |
| --- | --- | --- |
| V3d the solid duck, where drawn, projects inside the window | HOLDS | 16 runs |
| Vchase the chase camera 0.9 m behind the drawn duck, 0.55 m up, by the truth's heading; the duck on screen | HOLDS | 16 runs, within 3 mm of the camera from either truth row around the tick (the record's truth is one of the two, C1; 0.9 m behind, their headings' difference is millimetres) |
| Veye the eye camera within 0.15 m of the duck | HOLDS | 16 runs |

**The eye rides on the belief, as designed.** RFC-0013 places it at "the sensor's recorded pose",
the robot's own. Measured: in the belief's frame the eye camera stays at 75 to 85 mm ahead and 22 mm
left, wandering a median 11 to 18 mm (the raw frame's time against the tick's); in the truth's
frame it wanders a median 15 to 38 mm and up to 150 mm, with the localisation error. So the eye
view draws the known room from where the duck thought its sensor was: a wall can stand a few
centimetres off where the sensor's returns put it, by the localisation error at that moment.

Mutant: the chase camera 0.8 m behind instead of 0.9 m (`app.js`): Vchase BROKEN, 29 samples,
"99.9 mm from 0.9 m behind the truth rows".

## Planted errors: each check can fail

`mutate.py` on `floor-a1/ch30-s302`, which passes every check (exit 0); each mutant exit 1, for
its own reason:

| Mutant | Caught by |
| --- | --- |
| the solid duck 1 cm off its truth (`app.js`) | D1, 29 samples: "solid duck [0.0654, 0.0061] ... truth rows around [[0.0554, 0.0061] ..." |
| the see-through duck at the truth (`app.js`) | D5: "panel belief ... but the see-through duck is at ..." |
| the ring 10 % large (`build.js`) | D2: "r 0.143 ... alert_m 0.13" |
| a bar 0.5 s late (`shell.js`) | D8: "+0.474 s" at both ends |

## Not covered

- The map frame (where no truth is drawn) was not checked; the three views were sampled every tenth
  tick; whether the eye view's returns land where the cliff check put them (RFC-0013 step 4).
- Whether what is drawn is visible: positions are read from the page's objects (`adapter.body()`,
  `bodies()`, `problems()`), not from pixels, except the bars and the playhead.
- Live (still recording) runs, the NXT robot, the real duck.
- D3's place for the older runs' touches: their `truth.jsonl` has no touch point.
- 16 runs of 874; the runs without any of D's cases were sampled by two.
