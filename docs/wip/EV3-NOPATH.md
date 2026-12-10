# EV3 prior-map run: "no path on the map" (stage 1: diagnosis and proposed fix)

Main's CI at 3ab5c945 (run 48585635335, job "Unit tests", `make ci-fast`):
`apps/mission-control/tests/test_ev3_navigator_sim.py`, "prior map", refused with "no path on the
map" at 12.6 s, belief (0.231, 1.744, -0.488), truth (0.117, 1.793), goal (1.0, 2.0). Status:
diagnosed and reproduced offline; nothing fixed. This file and one failing test are the only
changes.

## Verdict on the hypothesis

The hypothesis (belief drift puts the start inside the door wall's inflation) is **not** what
happened, and the evidence is in the refusal itself.

- navigator.py line 1290: the reason is "start boxed in" when the start cell is lethal and the
  goal is not; otherwise "no path on the map". CI's reason is "no path on the map", so the start
  cell was not lethal in CI.
- I reproduced the refusal locally (below). The refused record says `start_cost: 1.0` (free),
  `goal_cost: 1.0`, ring 0.15, inflate 0.31. The belief was within 0.04 m of the truth in that
  run, so drift was not a factor there either (CI's 0.12 m drift is real, but its refusal is not
  the start-cell kind).
- The start-cell code is not the gap: `grid.plan` already lets a lethal start escape through
  lethal cells within ESCAPE_M = 0.5 m at ESCAPE_COST 100 (never re-entered once out). A start
  inside the inflated ring (cost 1..40) is never a problem: only LETHAL_COST cells are barred.

## What refused: points in the doorway, from an undeclared cone

Reproduction: `scripts/sim-lock -- uv run --frozen python tests/test_ev3_navigator_sim.py --keep`
from `apps/mission-control`, three times: pass, FAIL (prior map, refused at 6.8 s), pass. Six more
with the profile unchanged: 6 pass. So 1 failure in 9 locally; the step 11 agent saw 2 in 4; CI 1.
The failing run's record (ticks.jsonl, truth.jsonl) is kept in the scratchpad
`ev3-nopath/run2-record`.

The refused row carries the map the plan was made on and the memory (`blocked`, 21 points).
Rebuilt with navcore's own `CostGrid.from_map_grid(..) .covering(..).with_points(blocked)` and
`plan()`: **no path with the memory, a path without it** (the floor plan alone). Three of the 21
points are in the door gap, on the wall's line (x 0.42 to 0.50) where the floor plan has no wall:
(0.422, 1.859), (0.439, 1.710), (0.5, 2.07) (`blocked` also holds the off-line ones at y 2.2 to
2.4, which are the wall's end; both are the map's own surface read from the side).

- Gap: the floor plan's wall has an opening from y 1.40 to 2.20 at x 0.425 to 0.525: 0.80 m wall
  to wall. With the EV3's lethal ring 0.15 m each side the planner has a corridor 0.50 m wide (y
  1.55 to 2.05), for a robot 0.22 m across. The gap is wide enough by a margin; the gap is not the
  problem.
- Three lethal discs of 0.15 m at y 1.71, 1.86 and 2.07 (0.15 and 0.21 m apart, under the 0.30 m
  two such discs need to leave a way) close the corridor; the replayed plan on that memory returns
  None, on the floor plan alone it returns a path.
- Why those points exist: the EV3 gate's simulated ultrasonic reads the nearest of nine rays
  across 30 degrees (`apps/nxt-web/src/nxt_lab/mj_world.py`, `us_cone_deg` 30). Approaching the
  gap from the hall at an angle, the cone's edge reads the jamb or the wall's end and the
  navigator places the echo on the beam's axis, in the doorway. `range1d@1` has a defence,
  `map_explains`: an echo the map's own nearest surface within the cone explains (plus the lethal
  ring) adds no point. It needs the profile's `sensors.<id>.fov_deg`, and
  `robots/ev3-base/profile.json` declares none (`"no cone is declared"` in its own `measured`
  text; line 78). With no cone, `half_cone_rad` is 0 and `map_explains` returns False for every
  echo. `robots/nxt-shooterbot/profile.json` declares `fov_deg: 30`.
- This is the NXT's acceptance gap N7 (libs/navcore/tests/test_range_memory.py: "a cabinet at the
  cone's edge, seen from the hall, became a point in the doorway beside it"), fixed for the NXT by
  declaring the cone; the EV3 profile, written later for the same sensor model, does not have it.

Offline replay (`scratchpad/ev3-nopath/replay.py`, deterministic): the truth poses of the failing
run with the gate's 9-ray fan on the floor plan, fed to `Range1d.map_explains`: without `fov_deg`
25 echoes within 0.8 m are remembered as points (including ones on free cells beside the wall);
with `fov_deg 30` none. The failing test below does the same through the navigator's own
`_remember_frame`.

Live A/B, weak evidence: with `fov_deg: 30` in the EV3 profile, six runs of the EV3 test passed;
with the profile unchanged, the second batch of six passed too. At about 1 failure in 9 the live
runs cannot tell the two apart; they are not what the diagnosis rests on.

## What I could not establish

- The CI run itself: it kept no run record (the working folder is deleted), so the 3 points that
  closed the gap there are not seen. What I have for CI is the reason string (not "start boxed
  in") and the match with the locally refused run. Same root cause is the likeliest reading, not
  shown.
- Whether the real EV3 ultrasonic has a 30 degree cone: the number is the simulator's, "from
  memory of the data sheet" (SENSOR-ONBOARDING.md), as for the NXT. Declaring it in the EV3
  profile says what the simulated sensor does, and for a brick it is the same unverified
  assumption the NXT carries.
- The belief's drift is not examined: the EV3 localises by tachos and gyro and no fix here changes
  it (localisation correction is out of scope).

## How the planner treats a lethal or inflated start, and who else is exposed

- `grid.plan(grid, start, goal)` (libs/navcore/src/navcore/grid.py): the goal may not be lethal;
  the start may. A* 8-connected; an infinite cell is never entered; a LETHAL_COST cell is entered
  only from a lethal cell and within ESCAPE_M (0.5 m) of the start, at ESCAPE_COST 100. Inflated
  cells (1 < cost < LETHAL) are ordinary, priced by `margin_cost` (40 at the lethal edge,
  quadratic to 1 at inflate_m).
- Navigator (navigator.py ~1288): no plan: `start_cost >= LETHAL_COST and goal_cost < LETHAL_COST`
  gives "start boxed in", else "no path on the map". Both refuse the leg; they differ only in the
  word.
- The same code serves the duck, the NXT and the EV3 (navcore). A drifted start inside a wall's
  lethal ring escapes through at most 0.5 m of lethal cells to free floor; beyond that, or if the
  way out leads through an obstacle point's disc, it is "start boxed in". The NXT therefore has
  the same start-cell behaviour as the EV3, and its belief drifts too. What the NXT does not have
  is this ghost-point exposure, because its profile declares the cone. The EV3's footprint (radius
  0.11, lethal 0.15, inflate 0.31) is the NXT's (0.10, 0.14, 0.30) plus a centimetre; the gap is
  far wider than either needs.
- Not tested here: a start-cell escape on a prior map under drift. The code reads as above; I did
  not run it.

## Proposed fix (not built)

Recommended: **declare the cone in the EV3 profile**: `sensors.range.fov_deg: 30` in
`robots/ev3-base/profile.json` (and its `measured` text, which now says no cone is declared,
rewritten to say the number is the simulator's, as the NXT's). One line of data, no navcore
change, so it does not touch the step 8 agent's files. It is exactly the NXT's N7 fix.

Why this and not the options in the brief:

- Start-cell escape (Nav2 style): navcore already has it (ESCAPE_M 0.5). Widening it would not
  help; the refused start was free. It also carries a real risk: a robot that really touches a
  wall being allowed to plan out through it is what ESCAPE_M's "a 50 cm escape walked through a
  wall in a test" note records. Not changed.
- Clearance that fits the gap: the gap already fits (0.50 m corridor for 0.22 m). Shrinking
  lethal_m would hide this by letting three points leave a 0.3 m hole; it would also change what
  the EV3 may graze. Not recommended.
- Localisation correction: out of scope, and not the cause here.

Risks of the recommended fix:

- `map_explains` drops an echo the map's surface within the cone explains, so a new obstacle that
  is within the lethal ring of a map surface (a box against the jamb) is not remembered as a
  point. Not new: the NXT has the same rule (its test checks that an echo nearer than the surface
  by more than the ring is still remembered). The EV3's reflex (emergency stop at 150 mm, corridor
  stop at 0.33 m ahead) is unchanged.
- It makes the EV3 test depend on the simulated cone being 30 degrees. If the gate's cone changes,
  the profile must.
- It does not fix a ghost point from an echo that no map surface explains; no such case was seen.

## The test (committed, failing now)

`libs/navcore/tests/test_range_memory_ev3.py`, fixture `libs/navcore/tests/ev3_hall_beams.json`.
Deterministic, no robot, no simulator, no ports: 73 beams (the truth poses of the failing run,
with the echo the gate's 9-ray 30 degree fan reads from each on the apartment's scene map,
computed, not recorded) fed through the navigator's own `_remember_frame` with the EV3 profile as
it is, then with `fov_deg 30` declared. Four checks:

| Check | Now | After the profile line |
| --- | --- | --- |
| the map alone has a way through the gap | PASS | PASS |
| the EV3 profile declares the 30 degree cone (`half_cone_rad` = 15 degrees) | FAIL (0.0) | PASS |
| the beams leave no point in the gap | FAIL ([(0.43, 2.03), (0.39, 2.05)], 44 points kept against 0) | PASS |
| control: the same beams with `fov_deg` 30 give none, and a plan | PASS | PASS |

Limits: the beams are truth poses, not the belief's, so the points that closed the gap in the
failing run are not all among them (two are in the gap, not three); the plan through the gap still
exists with this memory, which is why the test judges the points and not the plan. The test is not
in the Makefile's `LEGO_TESTS` yet (it would turn `make test-lego` red until the profile line
lands); stage 2 adds it with the fix. After the fix, run `test_ev3_navigator_sim.py` repeatedly
under `scripts/sim-lock`: it cannot prove the absence of a 1-in-9 failure, so the unit test is the
guard and the simulator runs only confirm nothing else broke.

## Files

- Added: `docs/wip/EV3-NOPATH.md`, `libs/navcore/tests/test_range_memory_ev3.py`,
  `libs/navcore/tests/ev3_hall_beams.json`.
- Navcore source: untouched. (A fix would touch `robots/ev3-base/profile.json` only.)

## Outcome (stage 2): a partial fix

Built: `sensors.range.fov_deg: 30` in `robots/ev3-base/profile.json` (its `measured` texts say the
30 degrees is the simulator's assumption, unverified on a brick, as for the NXT),
`tests/test_range_memory_ev3.py` in the Makefile's `LEGO_TESTS`, and RFC-0038's step 9 and step 11
"Not covered" notes updated.

What it does: the cone rule removes the cone-edge echoes of the computed fixture (44 remembered
points without it, 0 with it, none in the gap). What it does not do: in six live runs with it the
navigator still remembered 1 to 3 points in the door gap each (all six passed). The refusal is not
shown to be gone: 6 clean runs in a row happen about half the time at 1 failure in 9. Stage 3
explains the remaining points below.

## Stage 3: why 17 points remain in the gap

Nine live prior-map runs (one refused and two passed before the cone was declared, six with it)
have 17 remembered points in the door gap box (x 0.35 to 0.60, y 1.55 to 2.05). For each I took
the range frame that made it from the run's own record (the mcap `range_frame`: its range, the
pose it was paired with, the state's age), the simulator's truth interpolated to the frame's
capture time, the 9-ray 30 degree fan from that truth pose on the floor plan, and `map_explains`
from the belief pose and from the truth pose. The scripts and the per-point output are in the
scratchpad (`ev3-nopath/why2.py`, `gap_points.json`); the 16 frames the current code still
remembers are the fixture `libs/navcore/tests/ev3_gap_frames.json`, recorded, not computed.

| Why the point is kept | Points | Where |
| --- | --- | --- |
| The heading paired with the frame is 0.28 to 0.43 rad off the truth's; the truth's pose explains the echo, the belief's does not | 11 | before the cone: refused run 2, g7nb81fh 2, s15979n1 1; with it: fix 1, 2, 3, 4 (2), 5 (1) |
| The heading is right (0.006 and 0.011 rad) but the position is 0.08 m off; the wall end falls just outside the belief's cone | 2 | fix 5 (0.507, 1.971) and (0.553, 1.952) |
| Not reproduced: the fan from the interpolated truth does not read the frame's range (frames in the first pivot, and one at 6.2 s) | 3 | s15979n1 2, fix 6 1 |
| Explained by `map_explains` with the cone declared; kept only because the cone was not declared then | 1 | s15979n1 (0.499, 2.047) |

What the points are. In the 13 of 16 where the truth reproduces the echo (within 8 cm), the fan
hits the wall's end: the lower face of the bedroom wall's north half (`wC_n`, y 2.2, x 0.40 to
0.56), at 0.46 to 0.79 m. So the echo is real geometry, a wall end at the cone's edge, not a
sensor or simulator artefact. The map has that wall; the point is in the gap because it is placed
on the beam's axis with the wrong heading: 0.7 m of range times 0.3 to 0.4 rad of heading error
puts it 0.2 to 0.3 m from the wall end, i.e. in the doorway (fix 1: the echo of the wall end at
(0.45, 2.2) became the point (0.451, 1.752)).

Why the heading is wrong. `navigator._pair` pairs a frame with the received state nearest its
capture. In eight of the nine runs the median `pair_dt_ms` is -50 (the state is 50 ms older than
the frame; range -100 to 0; fix 4's median is 0, but its two gap frames are at -50 ms, as are fix
1's, fix 3's and fix 5's first; the two position-drift frames of fix 5 are at 0.0): the next state
has not arrived when the frame does. Over a run, the truth shifted by -50 ms matches the belief's
heading best (median error 0.008 rad against 0.038 at no shift; 90th percentile 0.13 against
0.33). The frame's range does not tell the two apart (the fan at the truth matches it for 58 of 60
and 71 of 76 frames at no shift, 57 and 73 at -50 ms), so the evidence for a stale pose is the
heading and the logged age, not the range. At 4.2 rad/s, the EV3's pivot rate, 50 ms is 0.21 rad;
the navigator's own note (2026-11-16) put the same effect at 0.08 rad for the duck's 0.8 rad/s.
`map_explains` then casts its cone from the stale heading and finds no wall within the echo plus
the lethal ring (belief cone's nearest wall at 1.0 to 1.75 m against 0.64 to 0.95), so the echo is
a "new obstacle". The refused run's two gap points are these (frames at 1.7 s and 3.9 s,
pivoting).

The three I could not reproduce are frames at the start of the run (0.74 to 0.82 s), in the first
pivot from north, and one at 6.2 s; the truth timeline there does not give the range. I did not
establish why; they may be the same cause with a larger skew than my interpolation resolves.

## The test for it (committed, failing)

`libs/navcore/tests/test_range_memory_ev3_live.py` with `ev3_gap_frames.json` (16 recorded frames:
range, the paired belief pose, the truth at capture time). With the cone declared, remembering the
frames at the paired pose leaves 14 points in the gap (red, for this reason). Controls that pass:
the 13 frames whose echo the truth reproduces, remembered at the truth's pose, leave none; the
same 13 at the paired pose leave 12. So the difference is the pose, not the frames or the cone. It
is not in `LEGO_TESTS` (it would turn `make test-lego` red); the fix brings it in.

## Proposal for the remaining points (not built)

Options, against the evidence:

1. **Pose at the frame's capture time.** Place the echo, and ask the map, with the belief at the
   frame's time: interpolate between the bracketing states, or, since the frame is always newer
   than the last state, extrapolate from the last two (constant rate over about 50 ms), or hold
   the frame until the next state arrives and interpolate (exact, 50 ms later). This is the cause
   for 11 of 17 points and is what the 2026-11-16 review already named for pivots. Risks: `_pair`
   and `_on_frame` are shared with the duck's depth path (the duck pivots slower, 0.8 rad/s, and
   its frame cadence differs), and the file is in the step 8 agent's area; extrapolation is wrong
   where the robot starts or stops within the 50 ms. Does not help the two position-drift points
   or the three unreproduced ones.
2. **Do not remember echoes while turning faster than a bound** (the point's bearing error is yaw
   rate times the lag times the range). Cheap and local; but it throws away real obstacle echoes
   for the length of every pivot (the robot looks again when it stops, about a second later), and
   it tunes a number to the lag instead of removing the lag.
3. **More evidence for a point inside a free doorway on a prior map**, as `memory.persistent_low`
   asks several frames before a low point joins the memory. A wall end seen in a pivot does not
   repeat in the same cell frame after frame; a real obstacle in the gap is seen by many. Covers
   all 17 including the unreproduced and the drift cases, with a rule that works whatever the
   cause of the pose error. Risks: a real new obstacle in a gap is remembered a few frames (a few
   tenths of a second) later (the reflex at 0.33 m ahead is not in the memory path, so the robot
   still stops); a rule special to "free doorway on a prior map" is more code and one more thing
   to explain; points that are wrong in the same cell repeatedly (a wall end seen the same way
   each pass) would pass it.
4. **A smaller lethal ring round a remembered point than round a mapped wall.** Not recommended:
   the point is exact, the ring is the robot's footprint plus margin, so a smaller ring is a
   smaller margin for real obstacles; and these points are 0.2 to 0.3 m from where the wall end
   is: a smaller ring would let a plan squeeze past them, not remove them (not measured here).
5. **Decay of remembered points with time.** Not recommended: the failing plans were made seconds
   after the points were made, and a real static obstacle must stay.
6. **A pose-error margin in `map_explains`** (explain an echo when the map's surface is within the
   cone widened by the belief's error, say 0.1 m sideways). For the two drift points only; hides a
   real obstacle that sits next to a wall end by that margin.

Recommendation: **option 1**, because it is the cause of most of the points and also makes every
point's placement right, not only the ones in this gap; then re-measure with the same scripts and
the live frames, and add option 3 only if points remain in the gap (the two drift points are the
likely ones; option 6 is the alternative for them). Localisation drift (belief position error of
0.06 to 0.12 m) stays out of scope.

The test that fails before and passes after option 1: a unit test on the pairing, in navcore, no
simulator. The fixture gets the two odometry states bracketing each frame (their times and poses,
in the record's ticks/`odom_raw`), so the test calls the navigator's own `_on_frame` with a stub
state history and checks the frame's pose is the interpolated one and the remembered points leave
the gap; plus a pure unit test of the interpolation at a constant yaw rate (0.21 rad of 50 ms at
4.2 rad/s) and of its edges (no later state, a stopped robot). `test_range_memory_ev3_live.py` as
written stays the statement of the symptom and is rewritten to feed frames through the pairing.
