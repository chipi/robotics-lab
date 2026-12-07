# RFC-0035: The duck's odometry reads long because of its joints' play; correct it where it starts

**Status:** Accepted in part (2026-12-06). A2 was tried first, as the operator asked, and could not
be built (section 8); A1 is built as our patch to robotd (section 9) and A/B-tested on challenges 24
and 28 (section 10): the odometry and mapd's pose are right; mapd's walls sit 1 to 2 cm past their
faces and the memory's 1 cm short, offsets, not a scale (sections 11, 12); challenge 24 fails on
doors narrower than one map cell for the planner (section 12), and stays the stretch set; on the gating
challenges 29 to 31 A1 passes as before it (section 13).
**Date:** 2026-12-04
**Asked by the operator, 2026-12-04:** "Are we solving the root cause here or symptoms", then "Trace
it", "Lets run both checks and I am leaning toward A", and "make an RFC just for this problem since
very crucial".
**Builds on:** [RFC-0034](RFC-0034-onboarding-a-robot.md) (a robot's measured errors in its profile,
one set in the simulator and one on the real robot),
[ADR-0027](../adr/ADR-0027-simulator-first.md) (simulator first),
[ADR-0030](../adr/ADR-0030-scenes-from-the-error-budget.md) (scenes from the error budget).
**Evidence:** at b82075e; Pollen's microduck at 094d4bb4 and microduck_rl at 0daab160 (the pins).
The work log is [STABILIZE-AB.md](../wip/STABILIZE-AB.md), "Why the map had no path" and "Where
the map's metres go wrong". What is not verified is in section 7.

## 1. The problem

16 of the 45 "no path on the map" refusals that can be replayed from their records (section 3) have
the true room open: doors 0.27 to 0.45 m wide, where the duck needs 0.24 m. In all 16 the map's wall
cells and the depth memory together close the way; either alone leaves it open. They put the same
faces a few centimetres apart, and the planner keeps both.

The first answer offered was a second scale on mapd's grid, ×1.04 on top of the 0.911 already
applied. The operator asked whether that would solve the cause or a symptom. A symptom: the 4 % is
what is left of a correction made in the wrong place. This RFC traces the cause and proposes the fix
there.

## 2. The chain, from the cause to the refusal

1. **The joints have play.** In the simulator's walking scene each servo is followed by a passive
   backlash hinge of ±1° (microduck_rl `add_backlash.py`; the walking policy needs it to walk). Under
   load the play sits near its limit: within 10 % of it in 62 to 66 % of the leg joints' samples
   while walking.
2. **robotd's odometry does not see the play.** Its contact odometry (microduck `odometry` crate)
   takes the leg's shape from the joint angles the body server reports, which are the servo's side,
   as a real servo's encoder would be. The legs are taken to reach further than they do, and the
   stride is counted long: 10 to 15 % long, more at low speed.
3. **mapd keeps the odometry's scale.** mapd's keyframes are linked by that odometry, and scan
   matching does not correct the scale. At every stop the navigator's belief is the raw odometry
   ×0.910 (504 runs), so mapd's pose is the odometry's.
4. **We correct afterwards, with one number.** `calibration/sim.json` `odom_scale` 0.911 (measured
   2026-11-14, straight walks at 0.3 m/s) shrinks the odometry, mapd's pose and mapd's grid alike.
   The navigator walks mostly at 0.2 m/s, where the over-read is larger, so the belief still reads
   about 3 % long. mapd's grid comes out about 4 % short. A likely reason, not measured: the grid
   places true-metre depth readings at odometry-metre poses, and the one scale shrinks both.
5. **The grid and the memory disagree.** The navigator's depth memory is true-metre readings from
   the believed pose. A face 1.4 m from the start lands up to about 11 cm from where the grid has
   it. Where they differ by more than half a cell, `CostGrid.from_map_grid` keeps both, and a door
   closes.

## 3. Evidence

| Step | What was measured | Result | Script |
| --- | --- | --- | --- |
| 5 | The 45 refusals re-planned with the navigator's own `CostGrid` and `plan()` | 16 refuse again; for the other 29 the record holds no map from the moment of the refusal (the last is 0.1 to 8 s older) | `scripts/stabilize/nopath_replan.py` |
| 5 | The same 16, the grid stretched ×1.02, ×1.04, ×1.06 | 9, 13, 16 find a way | same |
| 5 | Memory points with a wall cell under them, 589 runs | 0.25 as the navigator had it; 0.37, 0.40, 0.41 stretched ×1.02, ×1.04, ×1.06 | `scripts/stabilize/map_agree.py` |
| 4 | The grid's walls against the real boxes, 375 runs | best fit ×1.04 (quartiles 1.025, 1.055); mean wall-to-face distance 3.2 cm, 1.6 cm at the fit | `scripts/stabilize/map_scale.py` |
| 3 | Odometry, belief and truth, 504 runs | truth / odometry 0.881 (quartiles 0.875, 0.888); belief / odometry at stops 0.910 | `scripts/stabilize/odom_vs_mapd.py` |
| 1, 2 | Four straight walks, robotd's own odometry code replayed on the logged angles | the table below | `robots/duck/sim/probes/odom_play_slip.py`, `odom_play_slip_report.py`, `odom_replay/` |

Truth over each, per walk:

| vx m/s | robotd live | replay, servo angles | replay, servo + play | mapd's pose |
| --- | --- | --- | --- | --- |
| 0.2 | 0.845, 0.853 | 0.845, 0.853 | 0.985, 0.986 | 0.845, 0.861 |
| 0.3 | 0.906, 0.902 | 0.906, 0.902 | 1.003, 1.000 | 0.922, 0.902 |

The servo replay equals robotd's live odometry, so the replay is robotd's code. With the play, the
error drops from 10 to 15 % to 1.5 % or less, which bounds foot slip and everything else. The body
server's probe op that reads the play is our patch, v3 (`robots/duck/sim/patches/body-server-touches.patch`;
`scripts/host-setup` applies it).

## 4. Options

| Option | Where | What it fixes | Against it |
| --- | --- | --- | --- |
| **A1.** A per-robot odometry scale in robotd, by speed, before mapd | robotd (Pollen's) | mapd builds in true metres, the grid and the memory agree, 0.911 goes | still a fitted number, by speed (0.849 to 0.930); the simulator's and the real duck's differ |
| **A2.** The play in robotd's odometry: a loaded joint's link taken at its play limit, on the side the load pushes it | robotd (Pollen's) | the same, from the robot's measured play rather than a speed table | needs a signal robotd has that says which way each joint is loaded; untested |
| B. The simulator reports the link's angle | the body server | the simulator's odometry | hides from the simulator what a real servo would show: rejected |
| C. Our side only: stretch the grid (×1.04), or put the memory into mapd's metres | the navigator | the planner's consistency | a second correction on the first; the map's metres stay wrong; a symptom |
| D. The narrow fix's 0.10 m ring (`--nav-fix narrow`) | the navigator | opens all 16 | cuts the safety margin; a symptom |
| E. Log the grid each plan used, at a refusal | the navigator | every refusal can be replayed (29 of 45 cannot now) | none; independent of the rest |

## 5. Proposal

A2, tested before robotd is touched, with A1 as the fallback, and E in any case.

1. **The best A2 can do, offline.** Replay the logged walks with each link at its play limit on
   the side it really sat. If that is not within about 2 % of the truth, A2 is not worth building:
   go to A1.
2. **Whether robotd can tell the side.** Add the servo targets to the probe and check whether the
   servo's position error (target minus measured) predicts which side the play sits on. This needs
   one probe walk with the simulator, on the operator's word.
3. **The patch.** A2 (or A1) as our patch to robotd, applied by `scripts/host-setup` like the body
   server's, with a test that replays the logged walks through it. The play per joint comes from
   the profile (RFC-0034): the simulator's from the MJCF, the real duck's measured.
4. **Remove the after-the-fact scale.** `odom_scale` and `odom_by_speed` go from
   `calibration/sim.json`, and the navigator stops scaling mapd's pose and grid.
5. **Check it.** `odom_vs_mapd.py`, `map_scale.py` and `map_agree.py` on new runs: truth / odometry
   near 1, the grid's best fit near ×1.00, memory on the walls well above 0.25. Then an A/B on
   challenges 24 and 28 against the current navigator, on the operator's word.
6. **E**, as its own change in the navigator.
7. **Upstream.** A draft for Pollen ([UPSTREAM-ODOMETRY-DRAFT.md](../wip/UPSTREAM-ODOMETRY-DRAFT.md)),
   rewritten from these measurements. Nothing is sent: the operator approves it, with the rest of
   what we have to tell Pollen.

## 6. Questions for the operator

1. A2 first, with A1 as the fallback, or A1 now? **Answered 2026-12-04: A2 first.**
2. The fix lives as our patch to robotd (as the body server's does), offered to Pollen, or only
   upstream? **Answered 2026-12-06: our patch to robotd, to make it work for us; for Pollen only a
   draft, sent on the operator's explicit approval, with the rest of what we have to tell them.**
3. Step 2's probe walk and step 5's A/B: simulator time, each on your word.

## 7. Not verified

- The grid being short because true-metre depth is placed at odometry-metre poses (section 2,
  step 4). Consistent with the numbers; not measured.
- Foot slip on its own. It is bounded (1.5 % or less), not measured: a contact point moves as the
  foot rolls, so its travel is not slip.
- Turns. The four walks are straight; the yaw is the IMU's, but turning steps were not replayed.
- The real duck. Its play is not measured; ±1° is the simulator model's figure.
- That fixing the odometry ends the 16 refusals. It is expected from section 3 (the stretched grid
  opens them); it is shown only by step 5.
- The other 29 refusals: their maps are not in the records (E).

## 8. A2 tried, 2026-12-04: not buildable from what robotd has, in the simulator

Steps 1 and 2 of section 5, on the first probe walks (`odom-play-slip`) and a second set with the
servos' targets and signed forces (patch v4, `odom-play-side`). robotd's own odometry code replayed
on each model of the link's angle; truth over each, the four walks (0.2, 0.2, 0.3, 0.3 m/s) of the
second set:

| The link's angle taken as | Truth / replay | Script |
| --- | --- | --- |
| the servo's (robotd today) | 0.854, 0.852, 0.918, 0.908 | `odom_play_slip.py` |
| the servo's + the play, exact | 0.986, 0.988, 1.004, 0.998 | same |
| at its limit on the true side | 0.990, 0.982, 1.011, 1.001 | `odom_play_model.py` |
| a fixed offset per joint (the play's mean) | 0.854, 0.850, 0.919, 0.908 | `odom_play_offset.py` |
| at the limit the servo's position error says, per joint | 0.851, 0.861, 0.928, 0.921 | `odom_play_side.py` |
| at the limit the servo's signed force says, per joint | 0.852, 0.866, 0.930, 0.924 | same |
| at the limit the leg's phase (stance, swing) says, per joint | 0.823, 0.830, 0.887, 0.882 | `odom_play_stance.py` |

- **Step 1 passes.** With the true side, and the link between when less than half the play is used
  (`three50` on the first set: 0.992, 0.995, 1.006, 1.008), the model reads within 1 %. So knowing
  the side would be enough.
- **Step 2 fails.** No signal robotd has predicts the side: the position error and the force agree
  with the play's state in 54 % of the leg-joint samples (fitted per joint on 0.2 m/s, tested on
  0.3 m/s); the leg's phase in 68 to 70 %. Each moves the replay by 1 % at most, or makes it worse.
  The play sits mostly on one side of each joint, mirrored left and right, but where it sits on
  average does not change the stride: the over-read comes from its switching sides within a step,
  and none of these signals times the switches.
- **Not covered.** The simulator's force is its MJCF position actuators', not the servo model the
  walking policy was trained on (microduck `docs/design/simulation.md`), and its `read` drops the
  current's sign; a real servo's signed current may carry the side. A model of the leg's dynamics
  (the load from the gait, not a sign) was not tried.

By section 5, step 1's rule, A2 goes no further: **A1 is next**, a per-robot odometry scale by
speed in robotd, before mapd. Question 2 of section 6 was answered on 2026-12-06: our patch.

## 9. A1 built, 2026-12-06: robotd scales its odometry by speed

Our patch, `robots/duck/sim/patches/robotd-odometry-scale.patch`, applied by `scripts/host-setup`
(step 4, marked in `odometry/src/lib.rs`) on Pollen's pinned microduck:

- **The odometry crate** gets `ScaleBySpeed`: each update's step in X and Y is multiplied by the
  table's scale at the forward speed commanded while it was walked (its size; linear between the
  table's speeds, held beyond them); Z and the yaw pass through. An empty table is no scale.
- **robotd** keeps the raw odometry and publishes the scaled position everywhere it published the
  raw one: `robot.state`'s `odom` (what mapd reads), the laser's pose and the vet tally's facts.
  The speed is the previous tick's command, the one the legs were walking to.
- **`[odometry] scale_by_speed`**, a new section of robotd's settings, holds the table. duck-sim
  appends a file the lab names (`DUCK_SIM_ROBOTD_EXTRA`) to every duck's settings; simhost names
  `robots/duck/sim/robotd-sim.toml` and refuses to start a duck whose settings have no
  `[odometry]` (an unpatched duck-sim would ignore the file and walk uncorrected, silently).
- **The table**: 0.851 at 0.2 m/s and 0.908 at 0.3 (the means of section 3's walks), 0.930 at 0.4
  (2026-11-14).
- **The navigator's scale goes**: `odometry.scale` 1.0 and no `by_speed` in the sim variant of the
  profile and in `calibration/sim.json`. The mapd plugin's scaling code stays, for a robot whose
  robotd does not scale.

Measured, the same probe walk as section 3 with the patched robotd, two 8 s walks at each speed
(`odom_play_slip_report.py` on `/work/microduck-nav-runs/r6/odom-a1`):

| Walk | Truth (m) | Truth / robotd | Truth / mapd | Truth / replay of the unpatched code |
| --- | --- | --- | --- | --- |
| 0.2 m/s, 1 | 0.764 | 1.000 | 1.000 | 0.851 |
| 0.2 m/s, 2 | 0.748 | 0.996 | 0.996 | 0.847 |
| 0.3 m/s, 1 | 1.046 | 1.010 | 1.010 | 0.915 |
| 0.3 m/s, 2 | 1.049 | 0.999 | 0.999 | 0.905 |

Tests: the crate's three tests of the scale (an empty table, the table read between and beyond its
speeds, each step at its own speed with the height passing through), each killed by a mutant (no
scale; the signed speed; the height scaled); simhost's check of the settings file and of the
refusal; the duck's tests with the navigator's scale gone (`make test-duck`).

Not covered by these:

- Navigation. No challenge has run with the patch: not the trend over 504 runs (`odom_vs_mapd.py`),
  not the grid's fit (`map_scale.py`), not the memory's agreement with the walls (`map_agree.py`),
  not the 16 refusals. Step 5, on the operator's word.
- Turns and arcs. The table is from straight walks; a step walked while turning is scaled by the
  forward speed commanded with it.
- Below 0.2 m/s and above 0.4: held at the ends, not measured.
- K41: in navigation the odometry read about 3 % longer at 0.2 m/s than the straight-walk table
  (0.824 against 0.849); the patch does not address that.
- The real duck: its table is not measured; its robotd runs without the section (no scale).

## 10. The A/B, 2026-12-06: challenges 24 and 28

On the operator's word: seeds 1 to 8 of challenges 24 and 28, three repeats, interleaved per scene,
96 runs, none under the real-time floor, no touches. Before A1 is 54cb414 (robotd unscaled, the
navigator scaling by 0.91); A1 is 9b45da1. Both ran the same patched robotd: 54cb414's simhost passes
no table, so robotd's scale is empty, which is no scale (the crate's test of an empty table).
`/work/microduck-nav-runs/r6/ab-a1`, `ab_a1.sh`; `scripts/stabilize/ab_summary.py`.

| | Before A1 | A1 | Two-sided p (Fisher) |
| --- | --- | --- | --- |
| Passed | 19 of 48 (40 %) | 25 of 48 (52 %) | 0.31 |
| Challenge 24 | 8 of 24 | 9 of 24 | |
| Challenge 28 | 11 of 24 | 16 of 24 | 0.24 |
| "No path on the map" | 12 | 6 | 0.19 |
| ... on challenge 28 | 6 | 0 | 0.022 |
| ... on challenge 24 | 6 | 6 | |
| Truth / odometry, per run (`odom_vs_mapd.py`) | 0.881 (quartiles 0.873, 0.889; 32 runs) | 1.008 (1.000, 1.012; 44 runs) | |
| Truth / mapd's pose at stops | 0.883 (0.872, 0.891) | 1.007 (0.995, 1.015) | |
| The grid's best fit to the boxes (`map_scale.py`) | ×1.04 (1.03, 1.055; 44 runs) | ×0.97 (0.96, 0.975; 48 runs) | |
| Wall cells' median distance to a face, as the navigator had them | 3.5 cm | 2.8 cm | |
| Memory points on a wall cell, the grid as had (`map_agree.py`) | 0.32 | 0.40 | |
| ... the grid's best stretch for the memory | ×1.04 | ×0.98 or less (the lowest tried) | |

Per scene, A1 passed more in 6 scenes and fewer in 4 (sign test p 0.75); the 16 scenes' table is
`ab_summary.py`'s output.

What this shows:

- **The odometry and mapd's pose are in true metres** with A1, in navigation (turns and both speeds
  included), within 1 %.
- **Challenge 28's "no path" refusals are gone** (6 to 0; challenge 28 is where section 3's 16
  reproducible refusals were). Challenge 24's are not (6 and 6): not looked into yet.
- **The pass rate rose, but not beyond chance** at 48 runs a side (p 0.31).
- **The grid's best fit moved to ×0.97, which read at first as "about 3 % long". It is not a
  scale** (section 11): the stretch about the map's origin reads a constant offset as a scale.

Not covered: why challenge 24 still refuses; the real duck.

## 11. What section 10's ×0.97 is, 2026-12-06: an offset of 2 to 3 cm, not a scale

The stretch fit (`map_scale.py`) cannot tell a scale from an offset: a wall drawn 2 cm off its face
reads as a few % of scale at the 1 to 2 m these maps span. Taken apart, on the A/B's runs:

- **The grid, by distance from the map's origin** (`grid_by_distance.py`; + short of the face as
  seen from the origin, − past it; median, cm):

  | From the origin | Before A1 | A1 | The memory, A1 |
  | --- | --- | --- | --- |
  | 1.0 to 1.5 m | +3.7 | −2.3 | +1.2 |
  | 1.5 to 2.0 m | +1.9 | −2.1 | +1.0 |
  | 2.0 to 2.5 m | +3.4 | −3.4 | |
  | 2.5 to 3.0 m | +3.4 | −2.1 | |

  With A1 the walls sit 2 to 3 cm past their faces at every distance (a 3 % scale would grow from
  4 to 8 cm across these rows). Before A1 they sat about 3 cm short. The depth memory sits about
  1 cm short. Between the two, about 3 cm: what can still close a door the memory leaves open.
- **The sensor's own returns** (`range_kind.py`, `range_by_zone.py`): every recorded frame through
  the navigator's Tof8x8 at the true pose. Read radial (how the simulator casts its rays,
  `mjlab_microduck/sim/tof.py`), the returns sit 0.9 to 1.2 cm short of the faces at every angle
  off the axis (5° to 30°) and 1.6 cm at 0.1 m to 0.8 cm at 0.6 m of range: an offset of about 1 cm,
  the same in the memory. Read axial (mapd's default), each return moves out by r(1/cos − 1), 0.2 to
  4.6 cm by angle at these ranges.
- **mapd's axial reading is the candidate for the grid's 2 to 3 cm, not yet measured on mapd.**
  It has the right sign and size on average; K34's bench (two sessions before A1, true pose) put
  mapd's axial walls 0.4 and 1.6 cm past the surface and radial 2.6 and 0.1 cm short. The test on
  mapd itself is its replay bench, axial against radial, on sessions recorded with A1's odometry.
- **The 1 cm the radial returns fall short** is not explained: the scene's boxes against the
  collision geometry, the sensor's origin, or the trunk's reference point are each possible.

## 12. The two tests the operator asked for, 2026-12-06

### mapd's depth reading, on mapd itself

Four sessions recorded with A1's robotd on the reset apartment (`range_a1.sh`, under the lock;
`/work/microduck-nav-runs/r6/range-a1`), each replayed through `maploc`'s bench (mapd's own mapper)
with its ranges read axial (mapd's default) and radial, with robotd's odometry and with the
simulator's truth as the odometry (`range_bench.sh`). Scored by `sim/probes/map_range.py`: the
occupied cells' median distance to the apartment's surfaces, signed from the duck's side (+ short of
the surface, − past it; a new column, as the old sign said inside or outside a footprint only).

| Session, odometry the truth | Axial | Radial | Cells on the surface, axial / radial |
| --- | --- | --- | --- |
| s1 (6 stops, 0.2 m/s) | +1.8 cm | +3.4 cm | 31 / 13 % |
| s2 (14 stops, 0.2 m/s) | −1.0 | −0.4 | 49 / 72 % |
| s3 (10 stops, 0.3 m/s) | −0.8 | −0.2 | 34 / 51 % |
| s4 (10 stops, 0.2 m/s, turning faster) | −1.0 | +0.7 | 27 / 23 % |

- Axial puts mapd's walls 0.6 to 1.7 cm farther than radial in every session: real, the size
  section 11 expected for part of the gap.
- With the true pose mapd's walls sit within 2 cm of the surfaces either way, past them in three
  sessions of four; neither reading is better in all four.
- With robotd's odometry (A1) the frame residuals are 4 to 9 cm; the walls move with them.

Section 11's A/B measure, signed from the duck's path instead of the map's origin
(`grid_by_distance.py`): with A1 the grid's walls sit 1.1 to 1.6 cm past their faces where most of
its cells are (1 to 2 m from the origin), the memory 0.8 to 1.3 cm short. So the grid and the
memory are about 2.5 cm apart at a wall: mapd's axial reading about half of it, the navigator's own
centimetre short (not explained) most of the rest.

### What challenge 24 refuses on

The refused row now carries the map it refused on (03ceca7). Challenge 24's three seeds that refused
in the A/B, six times each with A1 (`ch24_refmap.sh`, `/work/microduck-nav-runs/r6/ch24-refmap`):
2 reached, 2 refused, 14 stalled.

- **The refusals replay now.** Both refuse again rebuilt from their own row (`nopath_replan.py`);
  each finds a way without the grid's wall cells and again without the memory: the two together
  close the door. The 0.10 m ring does not open either; no stretch of the grid does.
- **The doorway is the variable.** The duck's centre keeps 0.12 m from each jamb, so a door leaves
  it the gap less 0.24 m: 3.1 to 4.8 cm on seeds 7, 2 and 4 (0.271 to 0.288 m gaps), less than one
  5 cm map cell; 5.8 to 8.0 cm on the other five. In the A/B the narrow three passed 0 of 9, the
  others 9 of 15. The duck itself (radius 0.083 m) would fit through every one.
- **What closes them** (`door_closed.py`: the doorway's centre on the planner's grid, as had, the
  grid alone, the memory alone, for every map a run logged), the first closing in each of the 31
  failed runs with A1 (15 in the A/B, 16 here): mapd's grid alone in 12, early, 1.1 to 1.5 m from
  the door; the memory alone in 14, close, 0.4 to 1.0 m from it, as the duck sees the jambs (the
  memory's points there lie 1 to 4.5 cm in front of a jamb's end, inside the gap); the two only
  together in 2; never, by this test, in 3 (they stalled with the door open on the map; not looked
  into).
- **The stalls are the same closing.** In every failed run the first plans go through the door and
  the later ones do not: the planner routes round through unmapped space and the duck walks away
  from the goal until the stall watch ends the run.

So challenge 24 does not fail on the odometry: it fails where a wall placed a centimetre or two
wrong, by mapd or by the memory, closes a strip narrower than one map cell. What to change (where
the walls are placed, the ring at a door, the cell, or these doors as the limit of this planner) is
the operator's choice.

## 13. Challenge 24's doors stay; A1 on the gating challenges, 2026-12-06

The operator, on section 12: "we need to accept some margin, and we should just make the doors a
little bit bigger to fit into the margin of error that we are aware of". That scene exists:
[ADR-0030](../adr/ADR-0030-scenes-from-the-error-budget.md) keeps challenge 24's 0.27 to 0.33 m doors
as the stretch set (decision 4) and draws challenge 29 from the same seed with a 0.46 to 0.52 m door.
The operator chose it over widening challenge 24 or a new challenge between the two: challenge 24's
failures are the known margin, and A1 is measured on challenges 29 to 31.

What the known error asks of a door, for the record: the centre's strip (the gap less 2 × 0.12 m)
at least one 5 cm cell plus the wall error on each side, about 0.32 m with the grid's 1.6 cm, about
0.38 m with the memory's 4.5 cm at a jamb's end. Challenge 29's narrowest, 0.46 m, clears both.

Challenges 29 to 31, seeds 301 to 308, one repeat, as the 2026-12-03 baseline was run
(`floor_a1.sh`, `/work/microduck-nav-runs/r6/floor-a1`, at 03ceca7), against that baseline's first
repeat (`baseline-floor-loaded/rep1`, before A1):

| | Before A1 | A1 |
| --- | --- | --- |
| ch29 | 8 of 8 | 8 of 8 |
| ch30 | 7 of 8 (s308 stalled) | 7 of 8 (s305 stalled) |
| ch31 | 8 of 8 | 8 of 8 |
| "No path", touches, runs under RTF 0.95 | 0, 0, 0 | 0, 0, 0 |

- **A1 changes nothing measurable here**; 24 runs a side cannot show a small change either way.
- **ch30-s305's stall is not the margin.** The gap between its boxes dense11 and dense12 stays open
  on the planner's grid in every map the run logged: 0.20 to 0.40 m between the lethal cells at x 2.62
  m, every cell of it inflated (cost 8 to 33). From (2.41, 0.25) the plan, rebuilt from the logged
  map, goes round the upper box through free cells, away from the goal, and the stall watch ends the
  run 15 s later. The planner's choice of a long free way over a short inflated one, not a wall.
  ch30-s308's stall before A1 is not this pattern (its last plan, at 37 s, heads for the goal); not
  traced.
- **Not covered:** one repeat; the baseline's other repeats (its second stopped after five runs);
  whether the inflated-gap detour recurs on other seeds; the ADR's target counts, which need the
  full baseline (decision 8).

**ch30-s305's stall, traced, 2026-12-07.** Two causes, both from the run's records:

- **The stall rule.** The detour plans had 2.18 m (t 73.5) and 2.39 m (t 76.5) left against a best
  of 1.75 m; walking them brought the path left to 1.19 m, never 0.10 m under the best, and the rule
  ended the run at t 90.6. `--nav-fix detour` (off by default) counts a longer reroute from its own
  length. Over every recorded stall (`scripts/stabilize/detour_stalls.py`), its reset puts off all
  148; what those runs would have done next is not in the records, and the 12 runs made with it on
  the stretch set failed otherwise (3 refused, 1 timeout). It is measured on challenges 29 to 31
  overnight, its rule fixed before the data ([the handover](../wip/HANDOVER-2026-12-07.md)).
- **The gap looked narrower than it is.** 13 remembered points stood 2 to 9.4 cm outside dense12, in
  the 0.461 m gap, and the margin cost sent the plan round. They were placed there when first seen
  (t 71.3 and 73.5), not moved later: the position estimate was 8.4 and 8.8 cm off the truth then,
  about 2 cm at t 54. With A1 the localisation error still grows enough in 20 s to narrow the gap;
  every gating run drifts that much (`scripts/stabilize/drift.py`, floor-a1: the largest error per run
  5.5 to 17.1 cm, median 8.9; s305 10.4), so s305 failed because the drift met its gap.
