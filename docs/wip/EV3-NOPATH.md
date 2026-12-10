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

## Stage 4: the pose at capture time, for every sensor (measurements, inventory, interface, failing tests)

The operator chose the shared fix: place every frame with the pose at the time it describes, in
navcore. Stage 4 measures, writes the failing tests and a replay harness; nothing of the fix is
built. Numbers below are from run records (the scripts are in the scratchpad `ev3-nopath/`:
`measure.py`, `replay.py`, `residual.py`); each says where it is from.

### What the lag is, per robot (from the run records)

| | EV3 (MuJoCo, 4 fresh runs, 823 frames) | NXT (MuJoCo 623 frames; kinematic 897) | duck (6 recorded runs of 2026-11, 44,058 frames) |
| --- | --- | --- | --- |
| frame period | 50.4 ms (19.9 Hz) = the state period | 50.4 ms (19.8 Hz) | 67.8 ms (14.8 Hz); states arrive 60 ms apart (median), p90 62, max 1071 |
| `pair_dt_ms` (state stamp minus frame stamp) | median -50.3, p10 -50.4, p90 0.0, min -54 | median -50.3, p90 0.0 | median -32.0, p10 -56.2, p90 -8.0, min -264, max +27.5 |
| frames with the paired state more than 25 ms older | 61.5% (13 runs) | 59.5% (6 runs) | 61.7% |
| frames with a state newer than the frame | 0.0% | 0.0% | 0.1% |
| turn rate at the frames (truth) | median 0.55, p90 4.15, max 5.09 rad/s; 300 of 807 above 1 | MuJoCo: p90 1.78, max 2.00 (95 of 611 above 1); kinematic max 0.74 | median 0.04, p90 0.44, p99 1.0, p99.9 4.1 rad/s |
| heading lag (truth at capture minus truth at the paired state) | median 0.006, p90 0.206, max 0.296 rad; frames above 1 rad/s: median 0.112 | MuJoCo p90 0.089, max 0.105; kinematic p90 0.034, max 0.037 | median 0.001, p90 0.018, p99 0.045, p99.9 0.215 rad |
| point misplacement at 0.5 m (range x heading lag + position lag) | median 1.2 cm, p90 10.5 cm, max 15.2 cm (0.7 m: p90 14.7, max 21.1) | MuJoCo p90 4.5 cm, max 5.5 cm; kinematic p90 1.7, max 3.3 cm | median 0.1 cm, p90 1.5 cm |

What these say:

- The pair is a race between two sockets. The connector stamps a range frame and its state alike
  (one gate sample, `legoconnect/state.py` `range_frame(gate, state["t_ns"], ..)`), the frame
  comes on the depth socket and the state on the robot socket, and the navigator pairs a frame
  with the nearest state it has received: about 60% of the time the frame is first and the nearest
  is the previous state, 50 ms old. One of four EV3 runs had a median of 0 (the state won the race
  most of the time): the lag is not constant, it is the order two threads happen to deliver in.
- EV3: the lag is large in a pivot (4.2 rad/s: 0.21 rad a state). NXT on MuJoCo: smaller (the
  pivot is slower), still 4.5 cm at 0.5 m at p90. NXT on the kinematic engine: at most 3 cm at 0.7
  m, too small to make a failing test of (see below). Duck: the median frame is 1 mm off; the
  heading lag is above 0.05 rad in 0.68% of frames and above 0.1 rad in 0.15%; those are in
  `phase1-mac` and `p4b-eval20`, the second with truth jumps up to 1.67 m (falls or resets), so
  the tail is not attributed. The duck's pair is the same code (`navigator._pair`); its error is
  small because it turns slowly, not because the pairing is better.
- The duck records of 2026-11 carry no pose per frame and no per-state odometry (only the ticks'
  `odom_raw` at 10 Hz), so no recorded duck frame can be replayed through `_on_frame`. Together
  with the numbers above (median 1 mm, p99 0.045 rad of heading lag), the duck's replay row is
  dropped, not forced; see the list of tests.

### The repeated finding: constant-velocity extrapolation is not enough

`residual.py` takes every frame of the corpus, pairs it as the navigator does, and replaces the
stale pose with the pose extrapolated from the last two states to the frame's stamp. Against the
stale pose advanced by the truth's own motion over the lag:

- EV3: heading lag today p90 0.210, max 0.270 rad; after extrapolation p90 0.081, max 0.374. For
  frames turning above 1 rad/s that carry a lag over 0.02 rad (841): median 0.201 today, 0.047
  after, p90 0.199 after, max 0.374: it halves the median and does not help the tail, because the
  pivot is bang-bang: the heading rate steps by 3 to 8 rad/s between two states (sequences such as
  0.0 then 4.98, 4.98 then 8.04 rad/s in `prior-lz9e9k0p`).
- NXT on MuJoCo: no gain (median 0.093 today, 0.095 after; p90 0.277).

So the interface below places a frame by interpolation between the states round its capture time
when it can, and a frame whose state has not arrived waits for it (at most the cap) before it is
placed; extrapolation is the fallback, not the method. For the LEGO robots the state of the
frame's own sample arrives within a state period, so interpolation is exact; for the duck the
bracketing state is the next one, at most one state period later (60 ms median).

### Inventory: what each sensor's stamp is, from the code and the records

| Sensor (robot) | Feeds | Stamp today, and who sets it | Rate | Latency (what is known) |
| --- | --- | --- | --- | --- |
| EV3 ultrasonic, `sensors.range` (ev3-base) | `_on_frame` (obstacle memory, reflex block) | The connector's wall clock at receipt of the gate's `robot.state` sample, the same value as the state's `t_ns` (`legoconnect/state.py`, `connector.py` `_publish`); so the stamp is later than the capture by the connector's RPC to the gate. | 20 Hz: `POLL_HZ` 20, measured 50.4 ms | Sound flight: 2 d / c = 4 ms at 0.7 m, 15 ms at the 2.55 m range limit (physics, c = 343 m/s assumed). The sensor's own measurement interval: unknown (datasheet not checked). The simulated sensor reads the MuJoCo rays at the gate's sample: no latency of its own. Gate to connector transport: not measured. |
| NXT ultrasonic, `sensors.ultrasonic` (nxt-shooterbot) | the same | The same connector, in front of nxt-web (2D or MuJoCo): same stamp. | 19.8 Hz measured | As above; nxt-web's `us_cone_deg` and rate are from memory of the data sheet (SENSOR-ONBOARDING.md); the NXT's real ultrasonic update interval: unknown. Bluetooth transport: not measured (docs/wip/PHASE5-NEXT-PLAN.md D10 names it). |
| duck tof8x8 (VL53L5CX, 8x8) | `_on_frame` (obstacle and floor memory, drops, side-drop suspects, reflex), the cliff stop | the frame and the state carry stamps (`frame_t_ns`, `state_t_ns`) on one clock that is not wall time; who sets the frame's stamp, and whether it is the capture or the publish: unknown (Pollen's code is not in this repo). | 14.8 Hz measured; 15 Hz is the VL53L5CX's 8x8 maximum (ARCHITECTURE-INPUTS.md, datasheet not checked) | mapd's mapper has `tof_latency_ms`, default 60 (docs/wip/RESEARCH-R1-R2.md, from Pollen's `mapper.rs:184`, read, not measured here); integration time unknown; the simulated impairment `depth_impairment.latency_frames_max: 1` (one frame, 67 ms) is a prior from NVIDIA's recipe, not measured. |
| duck camera (`navcore.camera`) | `enable_objects`: the semantic map, not the obstacle memory | No stamp: `camera.detect` is an RPC; the navigator places the detections with the belief taken right before the look (`navigator.py`, `enable_objects`), period 0.5 s. | 2 Hz | Exposure and pipeline: unknown. Not through `_on_frame`; out of this fix (listed so it is not forgotten). |
| Gyro (EV3) | the state (heading), not a frame | in the state | with the state | The heading is already the gyro's at the state's stamp. |

Consumers of the frame's pose that the same fix covers, since they all read `fv.pose`: the
obstacle memory (`_remember_frame`), the floor and drop points (`floor_seen`, `drops`), the
side-drop suspects (`suspects.add_frame`), the cliff stop. The stuck watch and the pose the plan
starts from use the tick's belief, not a frame, and are not touched.

### The loop rates, and what they imply

- LEGO robots: the state and the frame come from one gate poll at 20 Hz; the largest gap between
  two states is 50.4 ms (arrival gaps up to 71 to 76 ms measured). A frame is bracketed by its own
  sample's state, which follows within one period: the interpolation gap is one state period (50
  ms), and extrapolation is needed only if the next state is late, by up to the next period.
- Duck: states 20 Hz by Pollen's robotd (ARCHITECTURE-INPUTS.md), arriving 60 ms apart in the
  records (stalls up to 1 s), frames 14.8 Hz, navigator tick 10 Hz (`TICK_S` 0.1). A frame is
  bracketed by two states one period (50 to 60 ms) apart; the pairing is 8 to 56 ms behind for 90%
  of frames, and 100 ms or more (twice the median spacing) for under 0.05%.
- The navigator's tick (10 Hz) is slower than both frame streams; it remembers the newest frame at
  each tick (and, during pivots and surveys, more).

### The proposed interface (not built)

Stage 5 changed two things below: there is no extrapolation (a frame is placed by interpolation or
not placed) and the cap is 2.5 spacings of bracket width, not 2 of extrapolation; see stage 5.

- **Declared latency.** `sensors.<id>.latency_ms` (a number, default 0) and
  `sensors.<id>.latency_measured` (one line: measured with where, datasheet with which, or
  unknown) in the profile, for every sensor that feeds the memory. The range plugin and the duck's
  tof8x8 read it as `latency_ms`. Defaults: 0 for the LEGO ultrasonics (the stamp is the sample's;
  the flight time is under 15 ms and the transport is not measured), "unknown" stated; the duck's:
  0 until measured, with Pollen's 60 ms named as the open number, not taken.
- **Capture time.** `capture_ns(stamp_ns, latency_ms)` = the stamp less the latency, in integer
  nanoseconds (the stamps are 1.8e18: a float loses 256 ns, which put the capture a hair after its
  own state in the first prototype and made the exact pose unreachable).
- **The pose.** `pose_at(states, capture_ns)`: linear between the two states round the capture
  time (the yaw the short way round); a frame whose capture is past the newest state waits for the
  state that brackets it, at most `extrapolation_cap_ns` = two median state spacings (100 ms at 20
  Hz, about 120 ms at the duck's 60 ms); if the wait would pass the cap it is placed by constant
  velocity from the last two states, up to the cap. Why two spacings: one spacing is the normal
  wait (the race), the second absorbs one late or dropped state; the measured pair_dt of the three
  robots is within it for all but 0.1% of frames.
- **Beyond the cap.** The frame is flagged (`fv.placed` False, no pose) and its points are not
  remembered; its reflex distance (`block`) still counts, since the reflex does not need a pose.
  Dropped from the memory, not placed with a stale pose: a wrong point is worse than a missing one
  that the next frame, 50 to 67 ms later, replaces.
- **Not a tuned 50 ms:** nothing in it names 50 ms; the cap and the wait come from the states' own
  spacing, the latency from the profile.

### The failing tests (committed, none in the Makefile)

All fail today, for the reasons below; a throwaway prototype in the scratchpad (a `capture.py` and
a 25-line change to `_on_frame`, `_on_state` and `_remember_frame`, in a worktree of its own, not
committed) makes every check of the first two pass (the third needs the profiles edited), so each
can be passed.

| Test | What it covers | Today |
| --- | --- | --- |
| `libs/navcore/tests/test_capture_pose.py` | `capture_ns`, `extrapolation_cap_ns`, `pose_at`: the stamp less latency (0, 60, 12.5 ms, and a 1.8e18 stamp in integers), interpolation, extrapolation to the cap and refusal past it, an explicit cap, a pivot at 4.2 rad/s, the wrap at +-pi (both ways), a start and a stop inside the gap | FAIL: `No module named 'navcore.capture'` |
| `libs/navcore/tests/test_capture_replay.py` + `capture_cases.json` | recorded frames and the states round them through `_on_state` and `_on_frame` with the profile's own plugin: the EV3 (13 gap frames) and the NXT on MuJoCo (15 turning frames), zero latency and a declared 25 and 60 ms, the 13 gap frames leave at most 5 points in the door gap, a frame 4 spacings past the newest state is not placed, a control with the state first | FAIL, 9 of 10 checks (the control passes): EV3 zero latency, 8 of 10 lagged frames off by up to 0.31 rad (and 0.011 m); the points 0.22 m off; NXT 3 of 15 off by up to 0.375 rad; the EV3 with 25 ms 8 of 10 (0.16 rad), the NXT with 60 ms 4 of 15; the gap holds 12 points, not at most 5; both too-old frames unflagged |
| `libs/navcore/tests/test_capture_profiles.py` | every sensor that feeds the memory (ev3-base `range`, nxt-shooterbot `ultrasonic`, duck `tof8x8`) declares `latency_ms` and a `latency_measured` line | FAIL: all three declare neither |

Tolerances: 1 mm and 1 mrad on the pose (the expected pose is a recorded belief, or the straight
line between two, not a truth), 2 mm on the point. The expected 5 gap points with the exact pose
is a measured number (13 EV3 frames: 12 at the stale pose, 5 at the pose of their own sample): the
fix halves the gap points of those frames, it does not remove them. What remains is the belief's
own position and heading error against the wall end (the two position-drift points and three
others of stage 3), the case for option 3 or 6 of stage 3, a separate step.

Dropped, with the numbers: (1) the duck's tof8x8 replay, because the records carry no pose per
frame (above) and the measured lag is 1 mm at the median, 1.5 cm at p90 (0.5 m), 4.5 cm of heading
at p99; (2) the NXT on the kinematic engine, whose lag is at most 3.7 cm at 0.7 m; (3) the camera,
which has no stamp and does not go through `_on_frame`. A duck replay would need the run record to
log the paired pose per frame (the navigator already has it: `RangeView.record`); that is a
recording change, built in stage 5 (the duck case is `test_capture_duck.py`).

### The replay harness and its baseline

`replay.py` (scratchpad, not committed): per run of a frozen corpus (13 EV3 runs: the nine
prior-map runs of stage 3 and four fresh; 6 NXT runs: both engines, each with the scene, prior-map
and free-box goals), it builds the states from the run's own frames (frame k records the state it
was paired with, so every state and its pose is known), feeds the frames through the navigator's
`_on_frame` and `_remember_frame` (ticks: the newest frame at each tick; frames: every frame, a
superset for what pivots and surveys remember), and reports the memory against the run's recorded
memory, the gap points, the placement lag error against the truth-advanced reference, and whether
`plan()` finds a path from the recorded tick poses on the replay's memory (every tenth tick). The
code under test is the `navcore` it imports: the baseline is a git worktree at bd2ad029, the
commit before the fix (`PYTHONPATH=<worktree>/libs/navcore/src`); after the fix the same command
on the fix's worktree.

Baseline, on bd2ad029 (`baseline.txt`, `baseline.json`):

- Does it reproduce the recorded memories? Per frame: EV3 86 of 103 recorded points (all of them
  in 10 of the 13 runs; the three older runs, which are the ones with 21 to 35 points, 13 of 21,
  31 of 33, 28 of 35), NXT 17 of 17 (6 of 6 runs); every frame as a source also adds points the
  run did not remember (115 EV3, 31 NXT: the frames between ticks). Per tick (the newest frame at
  each tick, the loop's rule): EV3 76 of 103, NXT 12 of 17; it misses the frames a pivot loop
  remembers. So the replay reproduces the recorded gap points as a superset (per frame: 20
  recorded, 37 replayed), not the whole memory of every run: it is a superset for the frame path,
  and a lower bound per tick.
- The refused run (`prior-mtg6kn02`, before the cone): the replay finds no path at t = 4.5 s and
  5.7 s on its memory, the refusal the run made at 6.25 s. All other runs: a path at every checked
  tick (EV3 137 of 139 ticks, NXT 73 of 73).
- Placement lag against the truth-advanced reference: EV3 p90 0.075 to 0.23 rad, max 0.26 to 0.27
  (runs whose state won the race: median 0); NXT MuJoCo p90 0.07 to 0.09, max 0.10; NXT kinematic
  max 0.035.

Stage 5 compares the same corpus replayed on the fix, and closed-loop runs of the same scenes,
starts and goals, several per robot, as rates (reached, gap points per run, final error).

### Open for the operator

- The field names (`latency_ms`, `latency_measured`) and the cap (two median spacings) are
  proposals; the cap's only evidence is the measured pair_dt.
- The wait for the bracketing state changes when `fv` is complete by up to a state period; the
  reflex distance can be set at once (it needs no pose).
- The duck's latency number is unknown; the profile check accepts a stated 0 with the word
  "unknown" and nothing more.

## Stage 5: the fix, built (placement at capture time)

Built as the stage 4 proposal with the advisor's review applied. Where this section and the stage
4 interface text differ, this section is what is in the code.

### What changed

- **`navcore/capture.py` (new).** `capture_ns(stamp_ns, latency_ms)`, `bracket_cap_ns(samples,
  hz)` and `pose_at(samples, t_ns, ...)`, in integer nanoseconds. **No extrapolation**: the stage
  4 text had a constant-velocity branch; it is gone, because the pivot is bang-bang and the
  measurement said it barely helps. A frame is placed by interpolation between the two states
  round its capture time, or not placed. The cap bounds the **bracket**: `s_after - s_before` at
  most 2.5 median state spacings (125 ms at 20 Hz), or 2.5 periods of the declared 20 Hz until two
  spacings are held. 2.0 was the first value; on the frozen corpus it refused every bracket across
  one lost state (101 to 105 ms against a cap of 101), because the stamps jitter by a millisecond
  or three. 2.5 admits one lost state and refuses two; the corpus (which lacks the states no frame
  was paired with, about 20% of them) then places every frame.
- **The navigator (`navigator.py`).** `_on_frame` derives the frame as before and sets `self._fv`
  at once, with `block`, `drops` and `nearest_mm` (none needs a pose), then puts the frame in a
  bounded `_pending` deque (4). `_on_state` appends the state, then resolves the pending frames
  whose capture time the states now bracket. A frame is decided **once** (`_decide`): placed
  (`fv.place(pose)` fills the same `fv` in place, so the drop streak counts one frame, and
  `floor_seen`, the side-drop suspects and the returns are fed once), or not placed. No clock is
  read: the decisions are the arrival of a state, or a fifth frame pushing the oldest out, so a
  replay is deterministic.
- **Not placed**, with the reason in the record: a capture earlier than the oldest state held; a
  bracket wider than the cap (a state was lost); the two states are of different `epoch` (the gate
  reconnected and the odometry restarted: nothing is interpolated across it); no belief to map the
  odometry with; pushed out of the 4. Odometry is interpolated in odom space and `to_map` is
  called once.
- **The tick drains a queue, not `_fv`.** Placed frames go to `_placed` (8); the three places the
  tick remembered `self._fv` now call `_take_placed`, which remembers every frame placed since the
  last tick. A frame still waiting at a tick is remembered by the next tick after its state
  arrives, not lost. A frame that was not placed leaves no obstacle points.
- **The three `fv.pose or pose` fallbacks.** `_remember_frame`: an unplaced frame's points are
  dropped. The cliff stop: its drops are placed with the pose of the state nearest the frame when
  the frame is not placed (drop memory is never lost), and the `cliff_stop` record carries
  `drops_pose: "nearest_state"` then. The reflex point: an unplaced frame takes the pose-free
  straight-ahead branch that was already there.
- **Not changed:** `_pair`, the reflex, the stop paths. A frame no `capture` decision was asked of
  (a test's, a replay's, derived with or without a pose) keeps the pairing it always had.
- **The plugins.** `RangeView` and the duck's `FrameView` get `place(pose)`, `placed` and
  `capture`; `Range1d` and `Tof8x8` read `latency_ms` from their sensor's profile block.
- **The reflex and the stop are not delayed.** `_on_frame` assigns `self._fv` before it takes the
  capture lock, and the reflex and the drop guard read `_fv` (block, drops, nearest echo), none of
  which needs a pose. The lock is held only for `_resolve` and `_decide`. The test: a frame with
  no state after it returns from the call in 0.0 ms, `fv.block` and the sensor's nearest echo are
  set, and the frame waits (`placed` is `"waiting"`, no pose); a threaded test places the same
  frames on three threads.

### The run record

A depth or range frame record gets an optional `capture` object: `ns` (the time it describes),
`latency_ms`, `placed`, `why`, and `states`: the bracketing states as `{t_ns, odom: [x, y, yaw]}`
in the odometry's frame. `pair_dt_ms`, `state_t_ns` and `pose` are as they were (`pose` is now the
capture-time pose; it was the paired state's). It passes through `runfile.wire` (both directions),
`validate` (`capture` is checked when present; a malformed one is refused, one that is absent is
not an error) and the MiniView schemas. ADR-0034 decisions 3 and 4: an optional field needs no new
format version and recorded runs are never rewritten. **A reader that finds no `capture`** (every
run recorded before this) reads the record as it was: the paired state's pose, and says "not
recorded" if it shows the placement at all; a reader must not infer "placed" from the absence. The
Observatory page was not changed to show it.

### Profiles

`sensors.<id>.latency_ms` (default 0) and `latency_measured` (one line) for ev3-base `range`,
nxt-shooterbot `ultrasonic` and the duck's `tof8x8`. All three say 0, "unknown, not measured";
nothing was measured here. The ultrasonic's flight time, 2 x range / 343 m/s (4 ms at 0.7 m, 15 ms
at 2.55 m), is range-dependent: it is mentioned in the text and **not** baked in as a constant
(that would need a latency per frame, modelled from `range_m`). The duck's number should **not**
be mapd's `tof_latency_ms` 60 for now: that is Pollen's default for their sensor on a real duck
(it is in our research notes, not a measurement of ours), the simulator's returns are
instantaneous (a 60 ms correction would put each simulated frame 60 ms early, and the replay of a
simulated run could not show it was right), and the real duck's value should be measured, then
written with "measured" and where. The schema field is additive (no new profile version).

### Validation: the replay on the frozen corpus (the primary evidence)

The same harness as stage 4 (`replay2.py`: a copy that delivers the state after each frame after
the frame, as the sockets did, and reads the placed frames), on the baseline (worktree at
bd2ad029: the code of stage 3, the cone declared, no placement) and on the fix; same 13 EV3 and 6
NXT runs. Gap points are the points in the door gap's box (0.35 to 0.60 x, 1.55 to 2.05 y) after
every frame is remembered ("per frame": the comparable row; recorded: what the run itself had).

The "per tick" row of the stage 4 baseline (the newest frame at each tick, a lower bound)
**changes meaning** on the fix: the tick now drains every frame placed since its last tick, so per
tick and per frame coincide and the stage 4 per-tick numbers (76 of 103 reproduced) are not
comparable with the fix's. The comparable row is per frame.

EV3, 13 runs; NXT, 6 runs (`compare.md` in the scratch folder has every column):

| Run | Gap pts, recorded | Replayed before | Replayed after | Heading err p90 before | after | `plan()` ok before | after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ev3 5i3yrbuv | 2 | 3 | 2 | 0.172 | 0.036 | 13/13 | 13/13 |
| ev3 6y6ucfzq | 1 | 4 | 1 | 0.226 | 0.091 | 13/13 | 13/13 |
| ev3 e6y13o7x | 1 | 2 | 2 | 0.198 | 0.045 | 12/12 | 12/12 |
| ev3 fresh-a | 1 | 2 | 1 | 0.211 | 0.052 | 11/11 | 11/11 |
| ev3 fresh-b | 1 | 2 | 1 | 0.208 | 0.046 | 12/12 | 12/12 |
| ev3 g7nb81fh | 2 | 3 | 2 | 0.209 | 0.052 | 13/13 | 13/13 |
| ev3 lz9e9k0p | 3 | 4 | 4 | 0.205 | 0.047 | 13/13 | 13/13 |
| ev3 m5nh_efk | 1 | 4 | 1 | 0.213 | 0.072 | 10/10 | 10/10 |
| ev3 mtg6kn02 | 2 | 4 | 5 | 0.218 | 0.089 | 3/5 | 5/5 |
| ev3 s15979n1 | 4 | 6 | 5 | 0.210 | 0.052 | 13/13 | 13/13 |
| ev3 xjewxokk | 1 | 1 | 1 | 0.075 | 0.027 | 7/7 | 7/7 |
| ev3 scene fresh-a | 1 | 2 | 1 | 0.206 | 0.045 | 9/9 | 9/9 |
| ev3 scene fresh-b | 0 | 0 | 0 | 0.199 | 0.020 | 8/8 | 8/8 |
| nxt kinematic-mc10 | 0 | 0 | 0 | 0.034 | 0.034 | 15/15 | 15/15 |
| nxt kinematic-mc2 | 0 | 0 | 1 | 0.034 | 0.034 | 15/15 | 15/15 |
| nxt kinematic-mc20 | 3 | 4 | 4 | 0.034 | 0.034 | 13/13 | 13/13 |
| nxt mujoco-mc10 | 0 | 0 | 0 | 0.072 | 0.072 | 12/12 | 12/12 |
| nxt mujoco-mc2 | 0 | 0 | 0 | 0.090 | 0.091 | 12/12 | 12/12 |
| nxt mujoco-mc20 | 0 | 0 | 0 | 0.091 | 0.093 | 6/6 | 6/6 |

What the numbers say, and what they do not:

- **Gap points (EV3, 13 runs):** the runs themselves recorded 20; replayed on the baseline per
  frame, 37; on the fix, 26: 11 fewer (30%) than the baseline replay, 6 more than the runs
  recorded (the replay remembers every frame, the loop did not). Per run: fewer in 8 runs, equal
  in 4, **more in 1** (`mtg6kn02`, the run that was refused: 4 on the baseline, 5 on the fix). The
  fix does not close the gap: 9 of 13 runs are at or below the points they recorded, 4 are above
  (`e6y13o7x` 2 against 1, `lz9e9k0p` 4 against 3, `mtg6kn02` 5 against 2, `s15979n1` 5 against
  4). With the exact pose 5 of the 13 gap frames of stage 3 still left a point; the rest is the
  belief's own position and heading error (see "What the doorway still shows").
- **Heading error of the placement, against the truth at the capture time (EV3):** the p90 of each
  run is 0.075 to 0.226 rad on the baseline (median of the 13 p90s 0.208) and 0.020 to 0.091 on
  the fix (median 0.047). The **maximum is not reduced** (0.21 to 0.28 on the fix, 0.26 to 0.27 on
  the baseline): the corpus lacks the states no frame was paired with (about 20%), so a frame
  between two held states may interpolate across a gap in a turn; the maximum is an upper bound on
  the live error, not the live error.
- **NXT: no improvement is claimed.** MuJoCo p90 0.07 to 0.09 on both arms, unchanged. Of 13
  lagged frames printed from one NXT-MuJoCo run (`mc20`), 11 had the same heading in the paired
  state as in the frame's own state, so the placement cannot move them; why the belief's heading
  is flat over those 50 ms while the truth turns was not investigated. Kinematic p90 0.034 on both
  arms; its maximum goes from 0.035 to 0.12 (an interpolation across the missing states). NXT gap
  points: 4 on the baseline replay, 5 on the fix (3 recorded): `kinematic-mc2` has 1 on the fix
  where the baseline had 0.
- **`plan()` found (EV3, every tenth tick):** 137 of 139 on the baseline (the two misses are the
  refused run at 4.5 s and 5.7 s), 139 of 139 on the fix. NXT 73 of 73 on both.
- **Points kept (all points, not the gap):** EV3 201 on the baseline per frame, 181 on the fix
  (recorded 103); NXT 48 and 42 (recorded 17). I did not establish why there are fewer; a
  placement at the sensor's true pose could explain more points falling on the map's own walls,
  which the map then explains, but that was not checked.
- **Unplaced frames on the corpus:** 0 in every run. The branches that place none (a lost state,
  an epoch change, the waiting pushed out) are unit-tested, not exercised by the corpus.
- **Not covered by the replay:** the planner's decisions (nothing is replayed through it), the
  closed-loop effect of a changed memory, any run recorded after this change, a brick or a real
  duck. The corpus is the stage 4 corpus, chosen before the fix; `mtg6kn02` is one refused run.

### Validation: closed-loop runs (a smoke test, not a rate)

Six runs per robot per arm, the same scenes, starts and goals; the before arm is a git worktree at
bd2ad029 (`ev3-nopath-base` was not used: the worktree is under the scratch folder, synced with
`make control-sync libs-sync nxt-sync duck-sync`, with the ignored mesh folders of ev3-base,
ev3-spike3r and nxt-shooterbot copied in), the after arm this worktree. Arms alternated, each run
under `scripts/sim-lock`, on a machine whose load average was 6 to 19 (not mine: other jobs). EV3
and NXT: the prior-map goal (start (-0.4, 2.3), goal (1.0, 2.0)) through the door gap, run by
`test_ev3_navigator_sim.py` and `test_nxt_navigator_sim.py --engine mujoco`; duck: the point goal
(1.5, 0.5) of `sim_duck.py --only point` (an open floor: no door gap). "Gap points" are the points
in the gap's box in the last `world` record of the prior-map run; "final error" is the simulator's
truth against the goal.

| Robot | Arm | Reached | Gap points per run | Final error per run (m) |
| --- | --- | --- | --- | --- |
| EV3 | before | 6 of 6 | 2, 1, 1, 1, 1, 1 (7) | 0.22, 0.012, 0.005, 0.063, 0.053, 0.015 |
| EV3 | after | 6 of 6 | 0, 0, 1, 1, 2, 3 (7) | 0.085, 0.058, 0.036, 0.010, 0.103, 0.098 |
| NXT (MuJoCo) | before | 6 of 6 | 0, 0, 0, 1, 1, 0 (2) | 0.106, 0.142, 0.137, 0.070, 0.131, 0.140 |
| NXT (MuJoCo) | after | 6 of 6 | 1, 0, 0, 0, 1, 0 (2) | 0.123, 0.095, 0.103, 0.114, 0.122, 0.105 |
| Duck | before | 6 of 6 | n/a | 0.111, 0.151, 0.149, 0.059, 0.098, 0.158 |
| Duck | after | 6 of 6 | n/a | 0.133, 0.024, 0.081, 0.076, 0.152, 0.089 |

What this shows: nothing refused, every run reached its goal by the truth, in both arms. **The
closed-loop gap points did not fall**: 7 against 7 for the EV3 (6 runs of 6 had at least one
before, 4 of 6 after), 2 against 2 for the NXT. Six runs is not a rate and the one failure this
work started from (a refusal in about one run in nine) did not occur in either arm, so these runs
cannot show the fix removed it; the replay, not this table, is the evidence for the reduction. The
"before" EV3 run 1 ended 0.22 m from the goal. The first six NXT "before" runs failed to start
(the mesh folder of nxt-shooterbot was missing in the baseline worktree) and were rerun after
copying it. The late `_fv` ordering edit of `_on_frame` (the frame is marked waiting before it is
published to the tick) landed during the EV3 after runs; EV3 after runs 1 and 2 ran on the code
without it.

### What the doorway still shows

The fix removes the stale-pose points, not the belief-drift ones. On the replay, 12 of 13 EV3 runs
still have at least one point in the gap's box on the fix (26 points in all), and `plan()` found a
path at every checked tick (139 of 139): the points do not close the gap in those runs. In the
closed-loop EV3 runs, 4 of 6 after-runs and 6 of 6 before-runs held at least one such point, and
none was refused. How often a drift point closes the gap is not measured: the refusal needs the
points of two sides to meet across a 0.5 m door, and it occurred once in the nine runs of stage 3
and in none of the 12 closed-loop EV3 runs here. The doorway rule of stage 3 (option 3 or 6) is
not built and not decided by these numbers.

### Changes after an independent review

Eight findings, read against the code; all were right. What changed (each with a test in
`test_capture_replay.py`, run in `make test-lego`):

- **Depth in the tick record.** `_depth` was copied from the newest frame, which usually waits and
  has no points, and the drop guard then marked it seen. It is now the newest placed frame's
  returns, set by `_take_placed`.
- **The newest frame is usually "waiting", and three consumers wanted its geometry.**
  `_last_placed` is published by `_decide`; `_newest_view()` gives the newest frame when it has
  its pose and else the newest placed one. The reflex's obstacle points and the glance
  (`duck_head`'s `look_at`) read that view; `_fv` stays pose-free for the blocking distance, the
  drops and the nearest echo, so the stop's timing is unchanged. **One place differs from the
  review's wording:** the cliff stop's drops are placed with the pose of the state the frame was
  **paired with** (what the drops are relative to), not with `_last_placed`'s pose, which belongs
  to another frame; the record says `drops_pose: "paired_state"` (the frame still waits) or
  `"nearest_state"` (it was not placed). Glance: 10 frames, each followed by its state, give 10
  distinct frames with a pose through the view.
- **No I/O under the capture lock.** `_decide` is decisions only (the pose, `placed`, the queues)
  and queues an effect; `_run_effects` runs them after the lock is released: the floor, the
  suspects, the returns and the run log. Order: effects are queued in decision order, one thread
  at a time applies them (a second lock, taken without waiting), and a thread that finds it taken
  leaves its entries to the holder, which looks at the queue again before it lets go; a test
  records the log's order for six frames and that the capture lock was free for every write.
- **`_resolve` is exception-safe.** A frame leaves the pending deque before it is decided, and the
  rest is put back in a `finally`; the frame that raised is flagged not placed. A test makes one
  decision raise and checks no frame is decided twice.
- **Order.** The states are sorted by stamp (`self._states.copy()`, as `_pair` does) so a state
  that arrives out of order cannot bracket wrongly; pending frames are decided in arrival order,
  which is the order their effects run in: the floor and the suspects count frames, not times.
- **The unstamped path.** Unchanged in behaviour and now said in the record: a frame with no stamp
  (or before any state) is placed with the paired state's pose when it can be mapped; when it
  cannot (no state, or no belief) it keeps `placed` unset and the tick remembers it with the
  tick's pose, as before, and `capture.why` says so.
- **Placed frames at the tick.** All obstacle points of every placed frame are remembered; the low
  band's persistence (`LOW_FRAMES`) counts the newest placed frame once per tick, as before (a
  test); frames are drained whether or not the newest frame is usable.
- **A frame not placed keeps its pose-free fields** in the record: `derived.block_m` and
  `drop_points`, empty `points`, no `pose`.
- **`__getattr__` is gone.** `Navigator._init_capture()` (called by `__init__`) creates the
  members, the locks eagerly; the tests, `scripts/golden.py` and `navsim.py` that build a
  navigator with `__new__` call it.
- **Tests.** The 40-interleaving threaded test is replaced by a deterministic one (an event
  between the frame's append and the state, both orders) and by six frames against two states (the
  4-deep waiting, the push-out, the order).

The replay on the frozen corpus after these changes: the same numbers (EV3 gap points 37, 26 and
20 recorded; `plan()` 139 of 139; heading error p90 median 0.208 and 0.047).

The duck on the simulator, `sim_duck.py --only drop`, once per arm (bd2ad029 and this tree, under
`sim-lock`, load 20 to 25): both runs reached, the same 10 checks pass, and neither made a cliff
stop (0 `cliff_stop` and 0 `reflex_stop` records in both), so this scenario does **not** exercise
the changed cliff or reflex paths; those are covered by `test_drop_memory.py`,
`test_stop_guards.py` and the local-controller tests in `make test-duck`, which pass. The tick
records with a `depth` field: 152 of 304 ticks on the baseline, 151 of 282 after.

### The LEGO-only alternative

For the LEGO robots alone, frame and state could travel in one message (the connector stamps a
range frame and its state alike, so one message would carry the exact pairing). That is exact for
LEGO and does nothing for the duck, whose frame and state come from two of Pollen's processes with
their own clocks; the capture-time placement is the one change that serves all three.

### What comparing two runs needed

The facts of doing the comparison (baseline against fix, on a frozen corpus and on closed-loop
runs), not a wish list. "Used" is what a number or a table in this document came from.

| View or number | Used? | What it was for, or why not |
| --- | --- | --- |
| The runs' own tick rows (`ticks.jsonl`), the truth rows, the frames (from the MCAP) frozen into one folder per run | Essential | The replay is only possible on a frozen copy; the replay's input is those three files plus the profile |
| Remembered points of both (the `blocked` of the last `world` record, or of the `refused` one), counted in the door gap's box | Essential | The question was whether the gap closed; the points are the evidence, the count the number |
| Heading error of the frame's placement against the truth at its capture time | Essential | The only number that says the pose is right, not just different; needs the truth advanced to the capture time |
| `plan()` found per tick, from the recorded tick poses on the replayed memory (every tenth tick) | Essential | The refusal is a `plan()` failure; the only way to say the fix removes it without a closed loop |
| The replayed memory against the recorded one (points reproduced, extra) | Used, as a check | Says whether the replay is faithful before trusting a difference; it was not exact (see above) |
| Rates over N runs (6 per robot, closed loop) | Used, as a smoke test | Reached, gap points and final error per run; 6 is not a rate, and the arms were run on a machine at load 10 to 19 |
| Tracks overlaid, before and after | Not used | Two closed-loop runs never take the same path; a track overlay would show noise. The replay holds the track fixed instead |
| Decisions aligned by time | Not used | The replay changes no decision (it replays the memory, not the planner); the closed-loop runs diverge within a second, so alignment by time compares different situations |
| Heading error over time | Not used | The per-run percentiles (median, p90, max, and the turning frames) answered it; a series would have been needed to find one bad pivot, and none was looked for |

What was awkward to get from a run record:

- **The states.** A LEGO run's frame record names the state it was paired with and its pose, but
  not the state after it, so about 20% of the states (those no frame was paired with) are not in
  the record, and the replay interpolates across a missing one. The duck record now carries the
  bracketing states with their stamps and odometry poses (`capture.states`); the LEGO frames of
  the runs recorded after this change do too. Before it a replay of placement could only be an
  upper bound on the error.
- **The truth and the run on two clocks.** The truth rows carry `wall_ns`; the ticks carry the
  run's own clock and, for some, `wall_ns`. Joining them is an interpolation over the ticks'
  pairs, written for this; nothing in the run record does it.
- **The memory at a moment.** The obstacle points are in the `world` records and the refusal only;
  there is no per-frame or per-tick "what the memory is now", so which frame added which point is
  rebuilt by the replay, and a closed-loop run can say only what the memory held at its end.
- **The belief's own offset.** The map-from-odometry offset at a frame is not recorded; the duck
  fixture fits it from the recorded pose and odometry.
- **The frames of a run.** `mcapio.read(..., keep_raw=True)` gives them; there is no reader that
  returns "the depth frames of this run with their pairing", so each script wrote its own.
- **Two worktrees.** The baseline needed its own venvs (`make control-sync libs-sync nxt-sync
  duck-sync`) and the ignored mesh folders copied from the other worktree.
