# The learning arc: findings

**Status:** the log of dated readings behind [the plan](LEARNING-ARC-PLAN.md), moved out of it on
2026-12-02 (the operator: split the plan into a short plan page and a findings log). New readings
are added here, dated; the plan carries only what they change. "Below" and "above" refer to this
page; "section N" is robotics-evals `docs/R5-PREREGISTRATION.md`.

## The sideways track: the reads

The track's steps (S1 to S6) are in [the plan](LEARNING-ARC-PLAN.md).

**S1 read (2026-12-01, `robots/duck/sim/probes/sideways.py`, duck-sim, apartment scene, one run
per leg, each leg 4 s from a fresh reset; logs `~/.local/state/long-job/s1-walking2.log` and
`s1-sideways.log`):** robotd accepts `vy` and the walker uses it.

- **While walking forward at 0.2 m/s** (as a residual would add it), the duck moves sideways at
  16 to 25 % of the sideways speed asked, both ways: vy +-0.05 gives +3.6 / -4.9 cm in 4 s, +-0.10
  gives +9.8 / -6.8 cm, +-0.12 (M2a's limit) gives +7.8 / -8.1 cm; the three forward-only legs
  drift +0.3, -0.9, -0.6 cm. Forward tracks at 41 to 44 % measured the same way, so sideways is
  about half as responsive as forward. No leg fell; forward speed is unchanged by the sideways part.
- **Standing (vx 0)**, sideways alone does nothing at 0.05, 0.1 and 0.2 m/s (0.0 cm) and moves the
  duck at 0.3 m/s (+17.8 / -15.6 cm in 3 s, 17 to 20 %), with 7 cm of forward creep: a standing
  floor for sideways between 0.2 and 0.3 m/s, as forward has one at 0.2.
- **What it means for the track:** S3 is worth doing (the command reaches a walker that uses it).
  S5a's effect is bounded: M2a's 0.12 m/s limit buys about 2 cm/s sideways. A rules design (S4)
  that sidesteps from standing needs 0.3 m/s.
- **Not covered:** one scene and one start pose; one run per leg (the forward legs' drift, -0.9 to
  +0.3 cm, is the only noise measure); the yaw drift of the walk (-3 to -12 deg over 4 s in the
  forward legs) mixes into "across"; the real walker is S6. The first `walking` run, legs back to
  back without a reset, walked the duck into the scene's furniture and it fell: discarded.

**S2 read (2026-12-01, desk, `robots/duck/src/duck_lab/plugins/tof8x8.py` and `nav/guardrails.py`):**
the depth sensor is a 45-degree square wedge looking ahead from the head; at 0.3 m ahead it covers
about 0.12 m either side of the centre line, and the duck's footprint radius is 0.083 m. The space
beside the duck, and under the head, is never in the wedge. Every forward-looking check covers the
way ahead only: the cliff check, the depth reflex (the corridor the duck sweeps ahead) and "look
before you step" (`floor_view`, a strip ahead checked against floor seen). The map (mapd) and the
planner hold what was seen earlier, so a sideways step is covered only by what the duck saw on its
way in. What exists to look sideways: the head's glance (`robot.look` at a floor point beside the
duck; `sim/probes/glance_floor.py` aims 0.45 m aside). So: S5a's sidestep while walking (about 2 cm
per second, drifting out of the swept corridor by a few cm over a few seconds) is a small risk in
the simulator, where the truth guard stops contact and falls; S4's rules design must look before a
sideways step (a glance, or only into map cells seen as floor recently); a real-robot run (S6)
needs that before any sidestep of more than a few cm.

**No room to turn, read (2026-12-01, desk, `robots/duck/sim/probes/refusals.py` over the
`avoidance_v2` test runs of rules `r5/rules_v1-v2` and M2a `r5b/m2a/test/v2`; the operator: "we come
back to no room to turn that we also have in manual mode").** It is the top v2 failure of both: 8 of
the rules' 17 failures and 13 of M2a's 19 (v1 has none). For each refusal the script rebuilds the
seed's scene, pairs the refusal with the truth sample nearest it (within 24 ms) and measures the
trunk centre's distance to the nearest obstacle surface, as the map's room is measured; a turn on
the spot needs `locomotion.pivot.tight_m` 0.15 m.

| | rules (8) | M2a (13) |
| --- | --- | --- |
| map's room at the refusal | 0.141 to 0.150, every one just under 0.15 | 0.126 to 0.250; 5 at 0.25, the most it measures (no obstacle in the map within 0.25) |
| truth's room at or over 0.15 | 5 | 12 |
| `room_disagrees` noted (K36) | 2 | 0 |
| refused within 0.3 s and 0.015 m of a granted tight pivot | 0 | 9 |
| a 5 cm sidestep to the better side gives truth's room at or over 0.15 | 8 | 12 |
| a 10 cm creep ahead does | 4 | 11 |

- **M2a: 9 of 13 are the learned controller, not the room.** The navigator granted the tight pivot
  and refused in the same leg within 0.3 s. During a granted pivot the follower sends a kick (vx 0,
  1.2 rad/s) for 1 s, then a hold (vx -0.06, 0.8 rad/s); the refusal fires only on a forward command
  after the controller (`nav/run.py:1303`). The learned plugin passes a pivot through only when vx
  is exactly 0 and the turn at least `stand_turn.min_rad_s` 1.1 (`plugins/learned.py:329`), so the
  hold goes to the model; in M2a's v2 runs 24 of 174 hold ticks came out with vx over 0. The
  refusal tick itself is not recorded as a tick, so its forward command is deduced from the code,
  not read. The advisor flagged the hold going through the model (section 15, change 18) as out of
  that round's scope; it is this failure's main cause. The rules never refuse this way (their hold
  is -0.06).
- **Rules: the map's room sits just under the limit; the truth's is over it in 5 of 8**, by up to
  0.13 m (ch28-s1: map 0.145, truth 0.274). K36's map-tighter-than-truth again; `room_disagrees`
  noticed 2.
- **The tricks from the rules navigator, and where they stand in a goal leg.** The tight pivot (Nav2's
  spin with a collision check) and one tight pivot per spot (the operator, 2026-11-18) are in
  `go_to`. The recovery ladder (creep, arc away, survey, 3 attempts, `nav/recovery.py`) runs only in
  exploration (`explore_run.py:140`): a lab goal leg ends at its first refusal. `room_disagrees`
  is a note, it changes no decision.
- **What would have freed them, by the truth:** a 5 cm sidestep to the side away from the nearest
  obstacle, 20 of 21; a 10 cm creep ahead, 15 of 21 (4 of the rules' 8).

Proposed, cheapest first (each its own change, the operator's go):

1. **The learned plugin passes the whole pivot through** (the hold as well as the kick, as the
   rules controller does). Targets 9 of M2a's 13; a deployment change, no training; replaces the
   floor arm of section 15 as the next lab round on M2a.
2. **Goal legs get the recovery ladder** on "no room to turn", then replan, as exploration does.
   Helps rules and every learned line; the creep alone reaches the room in 4 of the rules' 8.
3. **A sidestep rung in the ladder** (S4): from standing at 0.3 m/s (S1: about 17 cm in 3 s, so a
   5 cm step is about a second), away from the nearest obstacle, only into floor seen (S2).

Not covered: v2 only, one seed per scene; M2e and M2f not read; "the better side" is chosen by the
truth, the duck would choose by its map; the sidestep is a straight displacement of the trunk
centre, not the walker's (S1: forward creep of about 7 cm per 3 s while sidestepping from standing);
room is centre to the scene's collision geometry, the evaluator's, not the navigator's cost map.

## The open items and where they close

1. **Wrong as framed (the audit, 2026-12-01, below): `no_progress` is not the policy's. The zero
   arm, which never commands under the floor (share 0.023), has 1541 of 2048.**
   **Commands under the walker's floor** (`no_progress` in 1495 to 1752 of 2048 scenes and
   `under_floor_share` 0.28 to 0.58 in every trained arm; the CPU pilot's zero arm was under the
   floor on 3 % of steps, so the policy pulls the request under): **step 2d**. Neither 2b nor 2c
   addresses it.
   **2d's diagnosis, first part (2026-12-01, the lab's own records, robotics-evals
   `tools/bar/floor_diag.py`):** in the lab's test runs (v1 and v2, 70 runs per arm, ticks 0.1 s
   apart) the navigator never requests a forward speed under the floor; every forward command under
   it comes from the learned residual pulling a request at or above 0.2 m/s under (99.0 to 99.4 %).
   Ticks commanded under the floor: rules 0, M2a `model_200` 9.6 % of all ticks (21 % of the ticks
   with a forward request), M2f 19.2 %, M2e 26.0 %. That order is the lab's order of the three
   (M2a best, M2e worst): descriptive, three points. So the answer to 2d's first question is "the
   residual pulls it under", and the change 2d tests is on the residual's side (an action floor, or
   the reward's balance), not the request's.
2. **The walker walks under a zero command** in about 2 % of environments (env 513 walked 12 m
   sent exactly zero from its first step; the randomisation is the surviving hypothesis):
   **step 2b+**. The harness's `draws` (microduck-nav, 2026-12-01) records every environment's
   randomised values after its reset: the startup draws (`foot_friction`, `encoder_bias`,
   `base_com`, `randomize_mass_inertia`, `expand_bam_friction_fields`) and the reset draws
   (`randomize_com`, `randomize_head_com`, `randomize_joint_friction`, `randomize_armature`,
   `reset_base`, `reset_robot_joints`), as the model fields mjlab expands per environment, the
   encoder bias, the joints' reset positions and the start pose. A stand arm with `draws` on runs in
   M2g's evaluation plan (about 4 min), and the drifting environments are compared with the standing
   ones. It closes as "these draws walk it" or
   "no draw separates them". It does not block any reading: the stand arm measures the floor.
   **Read 2026-12-01 (section 14, step 2b+):** 39 of 2048 moved; the draws that separate them are
   one signal, the base's centre of mass along x (AUC 0.79) and the rotational inertia it sets. An
   association from one seed: the causal test (a stand arm with that draw held fixed) is a harness
   change, not yet scheduled. The item stays open, narrowed to that draw.
3. **The harness's scenes are training's, not the lab's** (the CPU pilot: the harness does not
   predict the lab's ranking): **step 5**, with the calibration check. Until the check passes, the
   harness screens candidates and does not choose between them. **Added 2026-12-01 (the operator:
   "yes"):** two kinds of overfitting are watched. Risk 1, the policy fits the training scenes and
   not the lab's: a desk check (G2a) before 2c's readings, G2 at step 5. Risk 2, we fit the scene
   test's own 2048 scenes by reading them after every step: G4's second seed is a sealed dataset,
   opened once to confirm the chosen line before step 5. **G2a read 2026-12-01 (robotics-evals
   `tools/bar/g2a.py`; descriptive, not pre-registered):** three arms match by checkpoint (rules
   through the zero residual, M2e `model_100`, M2f `model_399`). The scene test reached 0.163,
   0.151, 0.107; the lab's success on `avoidance_v2` 0.575, 0.325, 0.350, on `avoidance_v1` 1.000,
   0.733, 0.967. Rules first everywhere agrees. M2e against M2f does not: the scene test puts M2e
   ahead by 4.4 points (about 90 of 2048 scenes, far beyond its noise), the lab puts M2f ahead on v1
   (7 items to 0 of 30, sign-flip p 0.016, uncorrected) and level on v2 (6 to 5 of 40, p 1.0). M2a
   is left out: the lab ran `model_100`, the scene test never did. Three arms can warn, not certify;
   this is the warning the plan names. It touches 2c directly: 2c is on M2e because the scene test
   ranked it best, and the lab's 2x2 (section 12) found the 10 Hz rate is what costs. Which line 2c
   builds on is the operator's call again. **Corrected the same day:** the first reading left out
   `m2a_b`, M2a `model_200` (the R5b deployment), the lab's best learned arm, which the scene test
   did run (`a03`). With it, four arms: the scene test 0.163 (rules), 0.151 (M2e), 0.116 (M2a),
   0.107 (M2f); the lab's v2 23, 21, 13, 14 of 40, v1 30, 30, 22, 29 of 30. The scene test puts M2e
   above M2a by about 72 scenes; the lab puts M2a above M2e (v2 21 against 13, p 0.057; v1 30
   against 22, p 0.0078). Pairs in the same order: 4 of 6 on v2, 3 of 6 on v1. The candidate parents
   for 2c are M2a (the lab's best learned line), M2e (the scene test's) and M2f. **The advisor's
   review (2026-12-01):** the three learned pairs are a fair ranking inside the scene test (same
   checkpoints by sha256, all under training's port: the straight-line request, hold 5, lateral 0,
   no planner), not the lab's deployment. The zero arm is not the rules (no planner), so "rules
   first in both" is not an agreement: the scene test's zero arm wins by colliding (168 against
   about 55), the lab's rules with 0 collisions. Only two cross-line pairs are beyond the scene
   test's noise (8 to 14 scenes): M2e above M2a (73 to 77) and above M2f (91); the lab orders both
   the other way. The pair counts (4 of 6, 3 of 6) count noise as order and are withdrawn. **The
   disagreement was already on record on 2026-11-30** (section 13: M2e's scene-test reached rose
   258, 314, 419 at 50, 100, 399 iterations while its lab validation fell 12, 6, 4 of 33), before 2b
   was put on M2e; this session did not weigh it then. `g2a.py` now pairs only step 2's own arms
   (rule B) and labels the arms as above. The advisor backs M2a as 2c's parent, with a cost: 2c's
   named target, stalls 0.2 to 0.5 m from the goal, is 15 scenes on M2a200 against 101 to 111 on
   M2e399, at the noise floor, so on M2a 2c must be read on training's arrivals, the scene test's
   reached against its own parent rerun under 2c's task, and the lab (v2, v1 against `m2a_b`); the
   scene test can stop 2c but not advance it. Its G1 review (below) moves most of G1 to CPU tests
   and the watched run. **Paused by the operator (2026-12-01) to assess the scene test against the
   lab before going on.** **Resumed the same day: the operator chose M2a as the line and 2d as the
   next step; 2c is set aside; the sideways track (S1) starts in parallel.**

## The audit of the plan's conclusions (2026-12-01)

The operator, after three diagnoses in a row that each replaced the one before: every conclusion the
plan acts on, checked against the records, with the command. Scripts are in the session's scratchpad
(`tally.py`: every `result.json`; `bararms.py`: every scene-test record) and robotics-evals `tools/bar/`.

| Conclusion | Verdict | Check |
| --- | --- | --- |
| The lab's 2x2: v2 rules 23, M2a 21, M2f 14, M2e 13, M2b 10 of 40; v1 30, 30, 29, 22, 15 of 30 | verified | `tally.py` over `r5/rules_v1-v2`, `r5/rules_v1`, `r5b/m2a/test`, `r5b/m2b/test`, `r5e/m2e/test`, `r5e/m2f/test`: the same counts, 40 and 30 runs each, no duplicate scene |
| The v2 failure reasons: rules 8 no room to turn, 5 stalls, 3 no path, 1 stuck; M2a 13, 1, 3, 2 contacts; M2e 6, 14, 3, 2 stuck, 2 said reached 0.26 to 0.29 m out; M2f 12, 3, 5, 1 stuck, 5 said reached or contact | verified (the earlier "?" for M2e and M2f are those) | `tally.py`, the `why` of each `result.json` |
| Ticks commanded under the floor: rules 0 (v1 and v2), M2a 9.6 %, M2f 19.2 %, M2e 26.0 %; 99.0 to 99.4 % pulled under by the residual | verified | `floor_diag.py` on the same folders |
| Open item 1 and section 13: "the dominant failure is `no_progress`, the policy commanding below the walker's floor" | **wrong** | `bararms.py` on `bar/step2`: zero + guards `no_progress` 1541 (`z01` 1564) with under-floor 0.023; trained arms 1495 to 1752. `no_progress` (`bar.py:426`) is every episode that neither reached nor got 0.05 m closer, collisions included, so it is close to "not reached" in every arm. What the trained arms add over zero is `stand_still` (497 to 1054 against 81 to 83) and fewer collisions (48 to 87 against 157 to 168) |
| Step 2d's target in the lab | **small** | the floor reaches a goal only through a stall: 1 of M2a's 19 v2 failures (M2e: 14 of 27) |
| Step 2b: M2g 376 against M2e 418 reached | verified | `bararms.py`: `g399` 376, `e399` 418, one scene hash, `dirty: false` |
| Step 2b+: 39 of 2048 movers; the base's centre of mass along x separates (AUC 0.79) | verified | `drift.py` on `s02.json`: 39 movers, `body_ipos[6]` 0.793, threshold 0.164; body 2 is the root (section 14) |
| Step 2's records say `dirty: true` | accounted for | sections 13 and 14: the checkout's diff was empty, the flag was the run's own output (fixed `28b3d1a`) |
| G2a: the scene test 0.163 rules-zero, 0.116 M2a200, 0.107 M2f399, M2e100 0.151 | verified, with a caveat | step 2's `a12` M2e100 is 314 (0.153); 0.151 is `step2b_parent`'s `e100` (310), another process: `g2a.py` now pairs step 2's own arms |
| S1's sidestep numbers | verified | `~/.local/state/long-job/s1-walking2.log` lines as quoted |
| "No room to turn": 9 of M2a's 13 are the turn's hold through the model | verified from the records, one link deduced | `refusals.py`; the refusal tick is not logged, its forward command is deduced from `run.py:1303` and `learned.py:329` |

Not covered by this audit: section 12's statistics (the Holm and sign-flip p-values) and section 14's
arrival tables were not recomputed; S2's reading of the sensor's field of view was not re-read; the
G1 design and the advisor's reviews are designs, not conclusions; M2e's and M2f's refusals were not
read.

## Where the arc stands in outcomes (2026-12-01): no value shown

The operator: "we build things and in terms of outcomes we see no value". That is the state, and the
reports before this section framed it as progress ("works", "verified", "green"). They were true about
the mechanisms and said nothing about outcomes.

- **The lab, the only outcome measure:** no learned arm beats the rules. v2: rules 23, M2a 21, M2f 14,
  M2e 13, M2b 10 of 40. v1: rules 30, M2a 30, then 29, 22, 15 of 30 (`tally.py`, the audit above).
- **Fix 1, `--pivot` (`937a6c5`):** one M2a run (ch25-s8). The refusal went, the run then stalled for
  15 s. 0 passes gained.
- **Fix 2, `--recover-refusals` (`92fe977`), the rules on the 8 v2 "no room to turn" scenes, one run
  each with the flag (`r6/probe3`, `probe4`, `probe5`):** 3 refused (ch25-s1, s2, s6); the recovery
  fired on all 3. ch25-s1 passed after one arc (0.072 m); ch25-s2 was refused again after 3 attempts
  (moved 0.0, 0.068, 0.011 m); ch25-s6 timed out. The other 5 were not refused at all (2 passed, 2
  stalled, 1 no path), so the same scenes do not repeat their refusal. 1 pass after a recovery, not
  shown to be caused by it: there is no paired run without the flag.
- **What was skipped:** before building either fix, nobody checked the records for what a run does
  after its refusal, whether removing the refusal leaves it a way to the goal. The probes say a run
  freed from the refusal mostly stalls or times out next. That check was possible from the records and
  was not made; a day of work went into the two fixes on the strength of a failure count alone.
- **The rule from this:** a fix is proposed only with the records' answer to "and then what": for the
  runs it targets, what the run would face next, and how many of them that leaves a path to a pass.

Not covered: the 5 v2 rules scenes that did not refuse with the flag were not run without it; M2a was
not run with `--recover-refusals`; s2's 0.0 m arc ("obstacle") and s6's first refusal at 0.169 m room
(over the 0.15 limit) are not explained; the lab round of step 4 has not run.

## Finding the problem before moving forward (the operator, 2026-12-01)

"No point to move forward until we know what the problem is." The order: (1) validate that the
scenes can be passed; (2) validate the whole stack with the operator's manual controls; (3) place
each failure in the navigator or the controller. Nothing else moves until then.

**The same scenes fail for everyone** (`overlap.py` over the R5 v2 `result.json`s): the rules fail
17; M2e and M2f fail all 17 of them, M2b 16, M2a 11. M2a against the rules is a reshuffle: 6 scenes
it passes that the rules fail, 8 the other way. The rules pass all 16 of ch26 and ch27; their
failures are ch24 (5), ch25 (6) and ch28 (6). One run per scene, and scenes flip between runs
(ch28-s1 with the rules: refused 2 of 2, then 0 of 4), so a few scenes' difference is not resolved.

**Step 1, done: every v2 scene can be passed on its true geometry.** `bottleneck.py` (the session's
scratchpad): per scene, the largest disc radius `challenges.reachable` still passes from start to
goal (bisected, 2 cm grid). The narrowest is 0.134 m against the footprint's 0.083 m.

| Scenes | Bottleneck (m) | Rules pass | M2a pass |
| --- | --- | --- | --- |
| ch24 s2 s4 s7 s8 | 0.134 to 0.147 (under the 0.15 turn room) | 0 of 4 | 4 of 4 |
| ch24 s1 s3 s5 s6 | 0.154 to 0.159 | 3 of 4 | 0 of 4 |
| ch25 | 0.172 to 0.240 | 2 of 8 | 1 of 8 |
| ch28 | 0.151 to 0.183 | 3 of 8 | 3 of 8 |
| ch26, ch27 | 0.222 to 0.400 | 16 of 16 | 14 of 16 |

- The scene generator accepts a scene when a 0.103 m disc passes (`challenges.py:484`); the
  planner's lethal ring is 0.12 m and the turn on the spot needs 0.15 m (`profile.json`). No v2
  scene is under 0.12, so the generator's looser radius did not make a scene impossible.
- ch25 and ch28 fail with room: every rules failure there has a bottleneck of 0.151 m or more, and
  the refusals say "no room to turn (0.15 m)". The cause is in the stack (map, planner, follower),
  not the geometry.
- Not covered: the check is a disc that turns anywhere and follows its path exactly. Walker drift,
  tracking error and the sensor's view are not in it: "passable" here is geometric, not drivable.
  Step 2 settles drivable.

**Step 2, the whole stack with the rules controller:** R5's rules arm is that run: 23 of 40 on v2,
its 17 failures all in scenes step 1 shows passable (one run per scene).

**Step 3, the navigator or the controller: the navigator, in all 17** (`last15.py`, the session's
scratchpad: each failed run's last 15 s, the share of ticks commanding motion, the truth's net and
walked distance, the navigator's events).

| Failure | Runs | What the last 15 s show | Where |
| --- | --- | --- | --- |
| Refused, no room to turn | ch25 s1 s2 s4 s6 s8, ch28 s1 s3 s7 | the duck was moving (truth walked 0.78 to 1.76 m), then the map's room under 0.15 m ended the leg; the truth's bottleneck is 0.151 m or more in all 8 | navigator: the map and the 0.15 rule |
| Stalled, moving but not closer | ch24-s3, ch24-s7, ch28-s6 | commanding 63 to 82 % of ticks, truth walked 1.24 to 1.80 m, 0.60 to 1.07 m net; 12, 1 and 21 replans for new obstacle points | navigator: the plan churns as obstacle points appear |
| Stalled, standing | ch24-s2, ch25-s5 | commanding 2 % and 22 %; `reflex_stop` 6 and 4 times ("an obstacle in the corridor within 0.3 m") at a narrow passage | navigator: the reflex stop holds it |
| No path on the map | ch24-s4, ch24-s8, ch28-s8 | ch24-s4 refused at its start (bottleneck 0.142 m), the others after moving | navigator: the map and the planner's rings |
| Stuck, walking without moving | ch28-s5 | the truth walked 1.44 m, 0.88 m net, in the last 15 s | navigator: its stuck check fired while the duck moved (its odometry against the truth, not read) |

- In no failed run did the controller command motion while the duck stayed put: every run that
  commanded 35 % of ticks or more walked 0.78 m or more in its last 15 s.
- ch24-s4's "no path" is a deduction, not read from the planner: a 0.142 m bottleneck is a door
  about 0.28 m wide; less the 0.12 m lethal ring on each side leaves about 0.04 m, under one 0.05 m
  map cell.
- Not covered: how closely the controller follows its path (a follower that drifts toward obstacles
  could cause the new obstacle points and the churn); ch28-s5's odometry against its truth; one run
  per scene.

## The navigator's failures: analysis and the plan to fix them (2026-12-01, draft for the operator)

The operator: "make a good analysis and plan how to fix these and quickly validate each category",
"reproduce each one somehow and have failing tests, then use them to validate the fix". Each
category: its mechanism (verified, or marked deduced), "and then what" (what the run meets after the
fix), a failing unit test (no simulator, deterministic) and a mini lab test (the category's scenes,
the rules, three runs each before and after: one run per scene cannot show a change, scenes flip).

`refusal_truth.py` (the session's scratchpad): at each refusal, the truth pose; the room there by the
truth (the nearest box outline, under the 0.30 m overhead) and by the map; and the bottleneck of the
best way from that pose to the goal.

| Scene | Why | Map room | Truth room | Way on: bottleneck | Best from the start |
| --- | --- | --- | --- | --- | --- |
| ch25-s4 | no room to turn | 0.149 | 0.160 | 0.163 | 0.187 |
| ch25-s8 | no room to turn | 0.148 | 0.213 | 0.174 | 0.172 |
| ch28-s1 | no room to turn | 0.145 | 0.274 | 0.168 | 0.173 |
| ch28-s3 | no room to turn | 0.141 | 0.155 | 0.150 | 0.178 |
| ch28-s7 | no room to turn | 0.145 | 0.181 | 0.167 | 0.164 |
| ch25-s1 | no room to turn | 0.150 | 0.132 | 0.136 | 0.215 |
| ch25-s2 | no room to turn | 0.150 | 0.139 | 0.143 | 0.240 |
| ch25-s6 | no room to turn | 0.148 | 0.140 | 0.136 | 0.200 |
| ch24-s4 | no path | — | 0.673 | 0.138 | 0.142 |
| ch24-s8 | no path | — | 0.436 | 0.143 | 0.147 |
| ch28-s8 | no path | — | 0.292 | 0.152 | 0.151 |

### The categories (corrected after the advisor's review, Fable 5.1, 2026-12-01)

The first draft had three mechanisms wrong (A1's fix, B, E) and C and D apart; the advisor read
them from the code and the ticks, and each correction below was checked against the code here.

| # | Category | Runs | Mechanism | And then what | Failing unit test | Fix to try |
| --- | --- | --- | --- | --- | --- | --- |
| E | Stuck after a stop | ch28-s5 | verified in the code: `StuckWatch` clears its window only on an update with no forward command (`stuck.py:31`); the look and glance branches `continue` before `stuck.update` (`run.py:1245-1249`, `1343-1359` against `1384`), so the window spans a stop. The advisor: the truth moved 0.036 m in the 3.2 s before `stuck`, about 2 s of it standing for a look (not re-read here). The draft's "it walked 1.44 m in 15 s" was the wrong window | the leg goes on | `StuckWatch` fed walking, then nothing for 2 s, then walking: today it reports stuck | reset the watch on every branch that stops the duck |
| B | Stalled on a detour | ch24 s3 s7, ch28-s6 | verified in the code: `Progress` compares the path left with the best of the whole leg and resets only when the known drops change (`run.py:60-67`); the stall event of ch28-s6 says `path_left_m` 5.77 against `best_left_m` 1.83 (ch24-s3: 3.36 against 1.65, the advisor's). The short way closed as obstacle points gathered, the planner took a long detour, and the 15 s rule ended a duck walking 63 to 82 % of ticks. The draft's "replan churn from the 0.17 m trigger" was wrong: the replans happen anyway (every 3 s, and when a path cell turns lethal) | not known: the duck walks the detour; whether it arrives is the test. Why the short way closed is C+D's | `Progress` with a new plan 2 m longer than the best: today it stalls 15 s later | reset the best when a new plan (not a kept one) replaces the route, as for new drops |
| C+D | A narrow door: no path, or a reflex stop | ch24 s2 s4 s8, ch28-s8; ch25-s5 differs (below) | the door is under 0.30 m. D: ch24-s4 was refused at its start with no blocked points and no drops (start cost 1, goal cost 15), from `mapd`'s grid alone: the 0.12 m lethal ring on each side leaves about a cell. C: at ch24-s2 the reflex stopped the duck 6 times at one pose (`block_m` 0.27 to 0.28): its corridor is 0.123 m to each side against the door's 0.134. Fixing one hands the run to the other, so they are one category | the way on is the door; through it the goal is open | the planner on a 0.05 m grid with a 0.28 m door (today no path); the reflex with the duck 2 cm off a 0.27 m door's centre (today it stops) | both together: the lethal ring and the reflex's corridor sized from the footprint and the measured tracking error, inside a passage the map has seen on both sides |
| C' | Reflex along the heading, the path bending | ch25-s5 | the advisor's reading (one run, not re-read here): 6 stops while advancing 0.26 m, the heading turning 0.35 to 0.81 rad, nearest 219 to 523 mm, in a 0.40 to 0.48 m gap: the reflex looks along the heading while the path bends | not known | the reflex with a path that bends past an obstacle straight ahead: today it stops | check the corridor along the path ahead, not the heading |
| A1 | Turn refused, the map too tight | ch25 s4 s8, ch28 s1 s3 s7 | verified: the map's room 0.141 to 0.149 against the truth's 0.155 to 0.274. `clearance` already measures to the cell's edge (`grid.py:306-309`): the draft's fix was already the code. Only s4 (1.1 cm) and s3 (1.4 cm) are within a cell's quantisation; s7 (3.6 cm), s8 (6.5 cm) and ch28-s1 (12.9 cm) are the map's or the memory's error (the advisor: `blocked` grew 180 to 256 with the memory moved 3 to 4 cm) | the way on is 0.150 to 0.174 | to choose after the reading | not chosen: the profile's `room_disagrees` work (`profile.json:223`, the probe `room_rule.py`) is the prior art to read first |
| A2 | Turn refused in a real pocket | ch25 s1 s2 s6 | verified: the truth room 0.132 to 0.140, the way out 0.136 to 0.143, the best way from the start 0.200 to 0.240 | freeing the turn does not help (probe 5) | to choose after the reading | not chosen: `margin_cost` (`grid.py:24-38`) already weighs clearance; first read why the plan still took the narrow way |

**M2a and the ch24 doors:** the draft's "M2a passes 4 of 4" is `r5b`'s run (the plan's M2a); `r5`'s
M2a run fails s2, s7 and s8, with s8 refused for no path as the rules were. The same stack: these
doors flip between runs, roughly half the time (the advisor's estimate).

### The order (corrected)

1. **E, then B:** one-line fixes, each with its failing unit test first, behind a flag.
2. **C+D together**, with their two failing unit tests.
3. **Read before choosing A1's and A2's fixes:** `room_disagrees` (A1), why `margin_cost` let the
   plan take the narrow way (A2). Then C'.
4. **The mini lab, pooled per category** (three runs per scene cannot decide a scene: 3 of 3 to 0
   of 3 is p 0.05 only at a total flip): the category's scenes, three runs each, before and after
   its fix. A fix held when its category's passes after minus before reach half the runs on each
   side, with no new contact or fall: a loosened margin fails by contact, not refusal, and is
   counted. E and B are small (1 and 3 scenes): pool them with their runs and read the records.
5. Then the whole v2 and v1 with the fixes that held, the rules and M2a.

Not covered: C' rests on one run the advisor read and this session did not; the ch24 doors' flip
rate is an estimate; whether the duck's walk holds a line within a 0.27 m door (C+D's fix assumes
it; the mini lab answers it).

### The E+B mini lab (2026-12-01): neither fix held

The rules at `10fd26e`, the impairment seeded per scene as R5, off against `--nav-fix
stuck-gap,detour`, interleaved, three repeats (`/work/microduck-nav-runs/r6/minilab-eb`):

| Scene | Category | Off | On |
| --- | --- | --- | --- |
| ch28-s5 | E | 2 of 3 | 3 of 3 |
| ch24-s3 | B | 2 of 3 | 2 of 3 |
| ch24-s7 | B | 0 of 3 (3 stalled) | 0 of 3 (2 refused no path, 1 contact at door_n, 0.080 m) |
| ch28-s6 | B | 2 of 3 (1 contact, 0.076 m) | 2 of 3 (1 timeout) |
| Total | | 6 of 12 | 7 of 12 |

E: +1 against the +2 the rule needs. B: 4 against 4. Neither held; both stay off (the default).
The off arm passed 6 of 12 runs of scenes that all failed in R5: these scenes flip, and the R5
failure list is one run each.

### The ch24-s7 door (2026-12-01, from the records)

ch24-s7 failed all six runs and R5: the one consistent failure. Its stall (off) and its refusal
(on) have one cause, the door closing in the duck's obstacle memory:

- Every run that reached the door ended with 4 to 15 remembered points in its opening, 2 to 6
  cm inside it (`scratchpad/door_points.py`). Some were placed wrong when seen (up to 4.5 cm);
  others were placed within 1.5 cm and were 4 to 5 cm off by the end.
- The goal navigator's memory only grows: `_remember` keeps the first point of each spacing key and
  ignores a later, nearer sighting of the same place; nothing is forgotten during a goal leg (only
  the explorer's recovery calls `forget_blocked_near`). A point placed into the door stays there.
- On the recorded refusal (on, rep 1; `tests/fixtures/door_ch24_s7.json`): no path with the points
  as remembered; a 1.5 m path straight through the door, at today's rings (0.12 and 0.28 m), with
  only the points within 3 cm of the truth (`scratchpad/accurate_memory.py`).
- Measured and ruled out as the difference: the memory's error over the whole map (median 1.2 cm,
  10 % over 5.4 cm) is no worse in failed runs than in passed ones; the memory moves (229, 2 to 6
  cm, 1 to 2.5 degrees) leave the points' error worse after 52 and better after 65.

Not covered: whether the depth frames at the door look through its opening past those points (the
condition a clearing rule needs: Nav2's obstacle layer clears what a ray passes through); the
other doors (ch24 s2, s4, s8; ch28-s8), where one refusal (ch24-s4) came before the duck saw the
door from near; whether clearing would add contacts (the one run that got through touched door_n).

Checked after: a rule that clears a remembered point when a depth return passes through it does not
pick the wrong points out. With the returns as recorded (map metres; checked against the truth:
median 2.0 cm, p90 3.9 cm from the boxes), a return passing within 1.5 cm and ending 5 cm beyond
clears 102 of 193 wrong points and 96 of 368 right ones; ending 15 cm beyond, 26 and 19. Not built.

### Sensor error or navigator (2026-12-01): not the sensor

The rules at `10fd26e` on v2's 23 scenes with a bottleneck under 0.22 m, the depth impairment on
(seeded per scene, as R5) against off, interleaved, two repeats, no fix
(`/work/microduck-nav-runs/r6/minilab-imp`, `scratchpad/imp_tally.py`):

| Bottleneck | Scenes | Impairment on | Impairment off |
| --- | --- | --- | --- |
| under 0.155 m | 6 | 4 of 12 | 1 of 12 |
| 0.155 to 0.22 m | 17 | 16 of 34 | 14 of 34 |
| Total | 23 | 20 of 46 (6 contacts) | 15 of 46 (2 contacts) |

With an exact depth sensor the rules pass no more of these scenes (15 against 20; the difference
is within the flips, not a finding that the clean sensor is worse). The simulated sensor's error is
not what fails them: the navigator against the geometry is. With impairment off the failures are
17 refused, 10 stalled, 2 contacts, 2 stopped over 0.25 m from the goal.

### Smaller margins (2026-12-02): passes the doors, touches in clutter

The same 23 scenes, impairment off, today's margins (`footprint.lethal_m` 0.12,
`locomotion.pivot.tight_m` 0.15) against smaller ones (0.10, 0.13; a scratch profile copy through a
scratch installation; `footprint.radius_m`, the evaluator's 0.083, unchanged), interleaved, two
repeats (`/work/microduck-nav-runs/r6/minilab-margin`, `scratchpad/margin_tally.py`). Every run
has a verdict (rtf 1.0); every run's ticks carry its arm's `lethal_m`.

| | Today's margins | Smaller margins |
| --- | --- | --- |
| Bottleneck under 0.155 m (6 scenes) | 4 of 12 | 9 of 12 |
| Bottleneck 0.155 to 0.22 m (17 scenes) | 17 of 34 | 24 of 34 |
| ch24 doorway (8 scenes) | 7 of 16 | 14 of 16 |
| ch25 dense boxes (7 scenes) | 6 of 14 | 7 of 14 |
| ch28 box behind a door (8 scenes) | 8 of 16 | 12 of 16 |
| Total | 21 of 46 | 33 of 46 |
| Contacts | 1 (ch24-s5, `door_n`) | 5 (ch25 2, ch28 3; none at a door) |
| Refused / stalled | 13 / 10 | 4 / 5 |

Today's margins give 21 of 46 here against 15 of 46 in the impairment-off arm above, the same
setting: the flips between runs are that large. The smaller margins turn refusals and stalls into
passes, all ch24 doors but two runs, and add contacts away from the doors: the dense boxes (`dense1`,
`dense9`) and the hidden box in ch28 (three), closest approach 0.060 to 0.078 m. Why those five
touched is not examined yet: whether the obstacle was in the memory, and how far the plan kept from
it, are the next read, from their records, before any change. Not a fix to ship: one ring for
both a doorway and open clutter is the trade-off this measures, and 5 contacts in 46 fail runs too.

### The narrow fallback (2026-12-02): refusals become stalls, not passes

`run.py --nav-fix narrow` (68e236d, off by default): when no way exists at the profile's lethal ring
(0.12), plan again at `footprint.narrow_lethal_m` 0.10; the tight pivot stays 0.15. The same 23
scenes, off against on, interleaved, two repeats (`/work/microduck-nav-runs/r6/minilab-narrow`,
`scratchpad/arm_tally.py`). Every run has a verdict.

| | Off | On (fallback) |
| --- | --- | --- |
| Bottleneck under 0.155 m (6 scenes) | 4 of 12 | 4 of 12 |
| Bottleneck 0.155 to 0.22 m (17 scenes) | 15 of 34 | 13 of 34 |
| Total | 19 of 46 | 17 of 46 |
| Refused / stalled | 15 / 10 | 8 / 19 |
| Contacts (the circle) | 0 | 2 (ch24-s2, ch25-s3) |
| ch24-s7 (the fixture door) | 0 of 2 | 0 of 2 |

The fallback turns half the refusals into stalls ("15 s without getting closer"), and no more
passes; ch24-s7 fails in both. Not a fix to ship. The smaller-margins arm above (33 of 46) also had
the tight pivot at 0.13; the fallback changes only the ring, so the pivot may carry the gain. That is
a hypothesis, not tested.

My mistake, the first attempt at repeat 2: 42 runs crashed with `FormatError: unknown fields
['narrow_lethal_m']`, because the lab read main's working-tree profile through main's registration
while the code ran from the worktree. Fixed with a scratch installation pointing at the worktree's
registration (`scratch/installation-wt.json`, `INSTALL=` in `minilab.sh`); the rerun had no
FormatError. The table counts the rerun only.

### Contact and proximity alert (2026-12-02, ADR-0029 Accepted)

Until today "contact" was the footprint circle: the trunk centre within `radius_m` 0.083 of an
obstacle's outline. That is a disc, not the duck, and the circle's "contact" was never a touch the
physics saw. The evaluator now separates the two
([ADR-0029](../adr/ADR-0029-contact-and-proximity.md), c150944):

- **Contact**: MuJoCo's collision, a duck collision geom into an obstacle, at the recorded pose of a
  truth sample (truth rows keep the 15 joint positions since 5fe7a08; a run dir keeps `scene.xml`).
  It fails the run. `robots/duck/sim/contacts.py`, under Pollen's venv (MuJoCo is in no repo venv).
- **Proximity alert**: the circle, recorded (`proximity`, `proximity_samples`) and failing nothing.
- No check (the checker crashed, no joints recorded) is `pass: null`, `no_verdict: contact_unchecked`.
  A host without a Pollen checkout (the NXT's) keeps the circle as the contact (`contact.by: circle`).

Checks: `make test-contacts` (a wall 0.10 m ahead of the keyframe pose: no contact, gap 24.8 mm; at
0.06 m: contact, `jaw_soft` 12.8 mm deep); a positive control moving a recorded pose 2 mm into a door
gives 1.1 mm, 5 mm gives 3.9 mm. End to end on ch24-s2 with `--clearance 0.1`
(`r6/e2e-contact/ch24-s2/run-20261202-130559`): pass, `contact.by` mujoco, checked, 0 contacts,
gaps `door_s` 55.8 mm and `door_n` 59.1 mm, joints on 1262 of 1262 rows, rtf 1.0.

**Every circle contact in the r6 labs, read again** (`scratchpad/old_contacts.sh`): 18 runs. Those
runs recorded no joints, so the body is posed at a keyframe, read twice (STAND and INIT):

| MuJoCo reading | Runs |
| --- | --- |
| Contact at both keyframes | 9 (deepest 0.7 to 7.6 mm; two at ch28's hidden box in contact for 4 s) |
| Not shown to touch at either | 8 (ch24-s7 twice, ch25-s4 twice, ch28-s4, ch28-s5, ch24-s5 `door_n`, ch25-s3) |
| Contact at INIT only | 1 (narrow on ch24-s2, `upper_leg_right` into `door_s`, 1.1 mm) |

Of the smaller-margins arm's 5 contacts, 3 are MuJoCo contacts at both keyframes (ch25-s5 `dense1`,
ch28-s1 and ch28-s7 the hidden box) and 2 are not (ch25-s4, ch28-s5). The base arm's one (ch24-s5,
`door_n`) is not. The narrow arm's two are not at STAND, and ch24-s2 is at INIT: inconclusive.
The parts that touch are legs (`upper_leg_*`, `ankle_left`) and, in ch28, the jaw. These old readings
are approximations; a run recorded from today on is posed as it was. "Not shown to touch" is not
"did not touch": a keyframe pose is not the pose the duck had.

**The circle as a detector** (the advisor, 2026-12-02; all 92 margin-lab runs posed at STAND,
`all_runs_STAND.txt`): every run MuJoCo found in contact was circle-flagged (3 of 3, all in the
smaller-margins arm), so the circle missed none there; of the 18 circle contacts across the r6 labs,
9 touched at both keyframes. Recall 100 % on 3 positives, precision 50 % on 18: a proximity alert,
not an evaluator. The body reaches 117.5 mm from the trunk walking (the advisor's measure; 75 mm
standing), so a circle of 83 mm cannot see a leg's reach either way.

**The simulator's touches (2026-12-02, the operator's go for the advisor's item 1).** Both limits
below are gone where the patch is applied: our patch to Pollen's body server
(`robots/duck/sim/patches/body-server-touches.patch`, applied by `scripts/host-setup`, checked by
`scripts/host-check`) records every 5 ms physics step's penetrations of a duck geom into a world geom;
the sampler polls them with each truth sample, the run keeps them in `truth.jsonl`, and they decide
contact (`contact.by: simulator`); the re-pose check still runs, for the gaps and the (trunk, body)
pairs, its contacts recorded as `contact.repose`. Obstacles are the scene's `boxes` by name (the
checker's `--obstacles`), so a raised slab is never one. A duck host with neither source gives no
verdict instead of the circle. Checks: `make test-touches` (the patch applied to a copy of Pollen's
file: a wall at 0.06 m touched by `jaw_soft` 12.8 mm deep, as `contacts.py` reads it; at 0.10 m in 40
steps no touch; the floor reported and left out by the runner), `make test-contacts`, `make test-libs`.
Live, on the running simulator through the runner's own sampler (`scratchpad/probe_touch.py`,
under the sim lock): a wall whose face is at the spawn origin is touched (`neck_pitch` 30.7 mm deep,
the duck falls into it), at 0.02 m too (`jaw_soft` 54.6 mm); at 0.04 m the spawn's overlap throws
the duck clear before the first poll, which drops what touched before the run, so nothing is
recorded; at 0.06 m there is no touch (the trunk settles 40 mm behind the spawn origin, so the wall
is 100 mm from it). Five challenge runs on the new code (`r6/e2e-touch`, `r6/e2e-touch2`):
`contact.by` simulator on all, a foot on the floor in 918 to 1093 samples a run (`floor_samples`;
none in a whole run gives no verdict: a dead op), rtf 1.0, no obstacle touched. The margin lab's
three touching scenes (ch25-s5, ch28-s1, ch28-s7, smaller margins, clean depth) did not touch again:
a stall, a refusal and a pass at 133 mm, so a live obstacle touch in a challenge run is still unseen.

**Not covered**: where the patch is not applied, the truth is sampled at 20 Hz, so a touch under 50
ms can fall between samples, and the backlash hinges (about 1 degree) are posed at 0; the re-pose
depth saturates near 4.6 mm when a pose is pushed 10 to 20 mm in (unexplained, so a depth over about
5 mm is a lower bound); `evaluate.py` and the explore runs still evaluate with the circle; the
proximity alert's distance is the circle's `radius_m`, not yet placed where it helps planning (the
operator's aim: as small a margin as avoids contacts, the alert where it can be planned and
validated against).

### Baseline A (2026-12-02): 171 of 210, three contacts, every run evaluated

Milestone A's baseline (the plan's "done when", order step 2): the rules navigator in duck-sim, the
default profile, the depth impairment on as R5, `avoidance_v2` (ch24 to ch28, seeds 1 to 8) and
`avoidance_v1` (ch1 to ch4, ch14, ch15, seeds 1 to 5), three repeats, repeat-major
(`/work/microduck-nav-runs/r6/baseline.sh`, `baseline-a/rep*/v*/`), 14:30 to 19:19 UTC. All 210 runs
have a verdict; the job ended `ALLDONE`, `EXIT=0`.

| # | Criterion (provisional target) | Baseline A |
| --- | --- | --- |
| 1 | v2: at least 108 of 120, no scene failing all three | **84 of 120 (70 %)**; ch24-s3, ch24-s6 and ch25-s5 fail all three |
| 2 | Sealed set | not run (by design, the final round only) |
| 3 | v1: at least 88 of 90, no scene failing twice | 87 of 90 as run; **88 of 90** with ch2-s2's unsound run rerun (below); no scene fails twice |
| 4 | 0 contacts, 0 falls | **3 contacts**; no run ended in a fall (no fall guardrail; lowest trunk 0.112 m in any run) |
| 6 | Every run sound | rtf 0.999 to 1.0, `truth_copy.unpaired` 0, `contact.by` simulator and checked in all 210, `floor_samples` above 0 in all; 0 no-verdict |
| 7 | Proximity alerts reported | 5 runs, closest clearance 0.076 to 0.081 m (below) |
| 8 | Every failure explained | by status only so far (below); not yet per run from the records |

Per challenge, passes of all runs over three repeats: ch1 15/15, ch2 14/15, ch3 14/15, ch4 15/15,
ch14 15/15, ch15 14/15; ch24 11/24, ch25 11/24, ch26 21/24, ch27 24/24, ch28 17/24. By repeat: 59,
56 and 56 of 70. 19 of the 70 scenes changed outcome across the three repeats (16 of them on v2):
near a threshold the simulator is not deterministic (K13), so one repeat of a scene is not a result.

The 39 failures by the run's status: 22 refused (ch25 10, ch24 6, ch28 4, ch26 1, ch3 1), 15
stalled (ch24 6, ch25 3, ch28 3, ch26 2, ch15 1), 1 reached with a contact (ch24), 1 stopped by a
guardrail (ch2-s2, repeat 3).

**The contacts**, each the simulator's touches op at the 5 ms step:

- repeat 1, ch3-s2 (v1): the left ankle into the box, 1.8 mm deep, in 74 samples of 50 ms;
- repeat 1, ch24-s3: the jaw into `door_n`, 1.9 mm, 81 samples;
- repeat 2, ch24-s4: the right upper leg into `door_s`, 1.4 mm, 7 samples.

All three are under 2 mm deep, at a door or a box. None repeated in the other two repeats of its
scene.

**The proximity alerts** (body within the alert distance of an obstacle): the three contact runs
(94, 104 and 23 samples) and two passes, repeat 1 ch25-s4 (7 samples, `dense2`, 0.076 m) and
repeat 2 ch26-s2 (4 samples, a chair leg, 0.078 m). Each contact run also raised the alert, but
the alert's recorded time (`proximity.t`) is after the touch in two of the three (ch3-s2 42.90 s
against 42.69 s, ch24-s3 41.90 s against 41.88 s) and before it in one (ch24-s4 45.90 s against
46.32 s); whether `t` is the alert's first sample or its closest is not checked.

**The ch2-s2 guardrail stop is not the navigator's.** robotd reported its control loop at 43 Hz,
under the 45 Hz floor, at 18:55. The machine was loaded then: from 18:55 to 18:59 an implementer
agent of this session ran the repository's test gates (`test-libs`, `lint`, `test-duck`,
`test-control`, `test-unit`), and other projects' CI runners and test suites share the machine (a
load average of 14 on 32 cores at 19:22, all of it theirs). Which load starved the loop is not
known: no CPU trace was kept. The run's rtf was still 0.999. Rerun alone at 19:22 (183530e, clean
tree, `baseline-a/rerun/v1/ch2-s2/`): reached, rtf 1.0, contact checked by the simulator with none,
truth paired, no proximity alert. A guardrail stop for the robot's own control rate is the host's,
not the navigator's; it should give no verdict, as an rtf under 0.95 does, rather than a failure.

**The build drifted, the code did not.** The runs record 22 `brain` commits, 9 runs of them
`-dirty`: the job ran from `/work/robotics-lab/main` while this session committed docs there. From
2b79322 to 13ef080 the only Python changes in what a run executes are comments naming a renamed
doc (499d672: `remote.py`'s `NAV_FIXES` comment, `run.py`, `learned.py`). What was uncommitted at
the 9 dirty runs is not recorded; this session's uncommitted edits then were docs. A later baseline
runs from its own worktree at a fixed commit.

**Not covered**: the sealed set; the failures' causes beyond the status (criterion 8 needs each
run's records read); the alert's distance against the measured body reach (criterion 7's
placement); what loaded the machine at ch2-s2's 43 Hz control loop (no CPU trace).

### The proximity alert sits inside the walking body (2026-12-02, read from baseline A's records)

Asked by the operator after baseline A: why the alert's time is after the touch in two of the three
contact runs. Read from the recorded files with the runner's own `Evaluator`, nothing re-run; the
recomputed alert counts and minimum clearances equal the recorded ones in all 210 runs.

**The alert is a point check with the standing reach.** It fires when the trunk's centre is within
`footprint.radius_m` (0.083 m, `profile.json:53`) of an obstacle's outline (`evaluator.py:48-60`), at
the first such 50 ms sample. 0.083 m is the standing duck's reach (`geometry.py:8-10`); walking,
the body reaches 0.1175 m from the trunk (`robots/duck/sim/contacts.py:34`, the advisor's measure,
not reproduced here). The re-pose pairs give at least 0.089 to 0.097 m toward the obstacle in the
three contact runs (a lower bound). At the first alert sample the body was already 1 to 17 mm from
the obstacle. The duck's speed is not the cause: it closed at 6 to 7 cm/s, at most 1.2 cm a sample.

| Run | First touch (part) | Trunk clearance then | Alert | Alert minus touch |
| --- | --- | --- | --- | --- |
| ch3-s2 | 42.686 s (`jaw_soft`) | 0.093 m | 42.900 s | +0.214 s, a real inversion |
| ch24-s3 | 41.881 s (`jaw_soft`) | 0.078 m | 41.900 s | +0.019 s, one sample, within the clock's error |
| ch24-s4 | 46.321 s (`upper_leg_right`) | 0.068 m | 45.900 s | -0.421 s, alert first |

**Four faults in the evaluator's records** (none changes a verdict): the truth log starts 0.251 s
after the evaluator's clock (the watcher is attached after `Sampler.start()`, `challenge.py:81` and
`:104`); the re-pose check counts from the first logged row (`contacts.py:112`), a different origin;
`contact.part` and `deepest_m` name the deepest touch, not the first (ch3-s2's first was the jaw,
the recorded part the left ankle); 31 to 40 truth rows are logged after the verdict, while the
checker runs.

**Alert distances against the record** (trunk clearance series of all 210 runs):

| Alert distance | Fires a sample before the first touch | Runs alerting (of 210) |
| --- | --- | --- |
| 0.083 m (today) | 1 of 3 | 5 |
| 0.109 m | 3 of 3 (ch3-s2 0.035 s ahead) | 13 |
| 0.13 m (walking reach plus one sample's travel) | 3 of 3, 0.29 to 1.1 s ahead | 46 (36 passes) |

**The navigator's 0.12 m ring is kept in its belief, and the belief is off by more than the
margin.** `lethal_m` (0.12) is 2.5 mm above the walking reach, measured in the belief pose
(scaled odometry and localisation fixes, `run.py:913-966`). Near obstacles (truth clearance under
0.30 m, 26,621 ticks in 191 runs) the belief was off the truth by 6 cm on average, 11.6 cm at p95,
16.8 cm at most; the split between drift since the run's start and the localiser's own error is
not made. The ch24 doors leave ±2.4 cm (ch24-s4) and ±3.8 cm (ch24-s3) between two 0.12 m rings.
In ch24-s4 the accepted plan put a waypoint 0.090 m from the true door edge; in ch24-s3 the duck
was 12 to 17 cm off a stale plan at the touch. No baseline run used the narrow ring (210
`clearance` events at 0.12 m, 0 `narrowed`). A larger `lethal_m` would close these doors in the
plan and turn contacts into refusals.

**Decided (the operator, 2026-12-02: "proximity alert ring should be bigger"; the plan accepted):**
the alert gets its own profile distance, 0.13 m, beside `radius_m` (which the navigator's depth
reflex also uses, `run.py:133`, so it stays); the alert stays a record that fails nothing
(ADR-0029); the four record faults are fixed with failing tests from these records first. The
first contact fix to try is a clearance check in the depth sensor's own frame, which no belief
error enters (the reflex corridor is 0.123 m today), in a mini lab on the three contact scenes.

**Not covered**: which body part sets each protrusion outside the three contact runs (needs the
model); the 0.1175 m reach not reproduced; low obstacles (3D against 2D clearance); why ch24-s3's
plan was stale; the cell size inferred (about 4.5 cm), not read.

**The merge's review** (Fable 5.1, `seams` d263948..3e7d51d): no verdict path changed. Every
post-merge run records a different `evaluator_profile.checksum` (gap 5 added `open_methods` to the
profile), so runs after the merge are not grouped with baseline A by profile identity; each mini
lab carries its own control arm.

### The three contacts came from memory, not from the sensor's view (2026-12-02, read from baseline A's records)

Asked before building the first contact fix the operator agreed (a clearance check in the depth
sensor's frame). Read from the recorded depth frames (`depth_frame` in each run's MCAP, replayed
with 0 diffs) and frames ray-cast from the truth pose; scripts in the session's scratchpad
(`depthview/`). Exposure on the recorded trajectories, not outcomes: no stop was simulated.

**The sensor never saw the touched faces before the touches.** The ToF's field is 45 deg; the
touched faces were 60 to 123 deg off its axis (ch3-s2: the jaw into `box` after a pivot; ch24-s3:
the jaw into `door_n` in an arc at 1 rad/s; ch24-s4: the right upper leg along `door_s`, 80 deg to
the side). Each left the view 3.6 to 4.6 s before its touch. A sensor-frame stop at 0.12, 0.13 or
0.15 m fires in no frame before any touch, recorded or ray-cast; across the 210 runs it fires in 0
or 1 run and never while walking. **Dropped as the first fix.**

**Two navigator faults instead:**

1. **It walks on against its own memory.** In ch24-s3 and ch24-s4 the touched post was in the
   obstacle layer (`blocked`), 1 to 6 cm from its true outline; the navigator's own clearance to it
   was under its 0.12 m ring for the last 0.3 s (ch24-s3) and 1.5 s (ch24-s4) and nothing between
   plans checks the body against memory. A per-tick check (a 0.1175 m disc swept 0.5 s along the
   commanded motion, against `blocked`) flags ch24-s3 2.1 s and ch24-s4 2.5 s before the touch.
   Memory kept on raw odometry instead of the belief would be worse (its points 7 to 14 cm off the
   outline at the touch, against -3 to +10 cm).
2. **What the duck sees while it stands is never remembered.** `_remember_frame` runs only in
   `go_to`'s loop (`run.py` 1226, 1365); a glance or step-look blocks that loop (`glance_at`,
   `run.py:862-865`), and `_on_frame` keeps only floor. In ch3-s2 the duck stood twice with the
   touched end of `box` in view (evaluator 30.9 to 32.7 s and 36.1 to 38.1 s, the trunk 0.11 to 0.18
   m from it, 407 obstacle-band returns on it in the second); none reached memory, whose nearest
   `box` point was 24 cm from the touch. Remembering those frames (an upper bound: every frame)
   puts a point 1.2 cm from the touch, and the swept check then flags 0.7 s before it.

**Cost of the swept check over the 210 runs** (memory rebuilt from the frames, matching the
recorded snapshots to within 3 cm for 97 % of points):

| Disc | Passing runs flagged (ticks) | Contact runs flagged | Other failures flagged |
| --- | --- | --- | --- |
| 0.105 m | 4 of 171 (59) | 2 of 3 | 1 of 36 |
| 0.1175 m | 15 of 171 (152) | 2 of 3 | 2 of 36 |
| 0.13 m | 22 of 171 (378) | 2 of 3 | 10 of 36 |

At 0.1175 m the 15 flagged passes are ch24 doors (5), ch28 doors (7), clutter (2) and a chair: real
approaches, 12 to 21 cm from the obstacle at the first flag (median 16). What a flag would do to
them (a replan round, or a refusal) is the mini lab's question.

**Not covered**: no stop simulated; the ch3-s2 fix is an upper bound (every frame); the per-run
time offset between frame content and truth (-0.55 s in ch3-s2, up to +0.3 s in ch24-s4) is not
explained, and the drift-since-sighting numbers that depend on it were withdrawn; only trunk discs
were swept (no jaw or leg geometry); the 0.1175 m reach is the advisor's figure, not re-derived;
one passing run reads 0.0 cm true clearance, unexplained.

**Built (2026-12-02), not yet run in any simulator:** both fixes are behind `--nav-fix`, off unless
named. `--nav-fix stand-memory`: a glance or step-look remembers the frames it sees, each with its
own pose (`Navigator._hold`). `--nav-fix sweep-guard`: each walking or arcing tick sweeps a disc of
`footprint.reach_m` (0.1175 m) along the command for 0.5 s against the memory (`nav/sweep.py`); a
point it closes on stops the duck and replans (event `sweep_guard`). Tests replay the recorded
frames and ticks only.

### The contact mini lab stopped; main against the baseline commit; what refuses at the doors (2026-12-02/03)

**The contact mini lab (control, stand, both; 3 contact scenes and 5 guard scenes) was stopped after
15 of 72 runs were evaluated (rep 1, 5 scenes x 3 arms; a 16th was cut mid-run).** The fix arms had
0 contacts in the 4 runs on ch3-s2 and ch24-s3, the sweep guard fired in none of the 15, and the
control arm passed 1 of 5. It was stopped because its control arm passed less than baseline A had,
and not resumed: contacts were 1 of 21 failures in the A/B below, so 9 runs per arm on the 3 contact
scenes could not show the fixes work, and their recorded-data tests already cover the contacts they
were built for. The fixes stay behind `--nav-fix`, off.

**Main (3e13da0) against baseline A's commit (2b79322), control, interleaved, 6 scenes x 3 reps: 9
of 18 for base, 6 of 18 for main, one-sided Fisher p = 0.25.** No regression shown at this power
(only a drop of about 50 % to 15 % would have shown). On ch28-s7 main was 0 of 7 against 3 of 7
across two A/Bs (p = 0.096), then 2 of 3 in the diagnostic below. Main had 2 first-plan refusals
before any walk, base 0. Both commits ran below baseline A on the same scenes (11 of 18), and their
first maps are narrower: the 10th percentile of the widest lethal ring that still leaves a path is
0.14 m for base and 0.20 m for main, against 0.24 m in baseline A. Main's figure leaves out its two
first-plan refusals, which recorded no map and are its narrowest (counted as 0, main's is at or
under base's); 0.24 m is the top of the rings tried, so baseline A's is a floor. Cause unknown, so
baseline A is no yardstick for a later day; only an interleaved control is.

**What fails on the four worst scenes (main, ch24-s7, ch25-s2, ch28-s1, ch28-s7, 3 reps): 5 of 12
pass; 3 stalls, 3 "no room to turn", 1 door contact; no "no path" refusal.** Read with the runs'
truth (the 9 "no room to turn" refusals and the stalls across the A/B and this run):

1. **ch25-s2 (clutter), 6 of 9 refusals: mostly a real squeeze.** The truth's room at the refusal
   was under the 0.15 m a tight pivot needs in 4 (0.026 to 0.144 m) and over it in 2 (0.166 and
   0.208 m). The duck walked too close to the boxes; whether the plan or the path following put it
   there is not determined. The belief was 5.9 to 11.1 cm off, and the map's room 0.139 to 0.150 m
   in 5 of 6: the belief sat at the threshold while the true position scattered around it.
2. **ch28 (door), 3 of 9 refusals: mostly the turn rules, not the map.** The truth had 0.214 m of
   room in each. In 2 the depth sensor read under the arc's 300 mm (189 and 217 mm, `duck_walk.py`
   `arc_clear`), so no arc; in one of them the map's room (0.165 m) was over the tight pivot's 0.15
   m and the one-tight-pivot-per-spot rule refused it (a tight pivot 2.6 s earlier, 6 cm away). Only
   1 (the sensor at 406 mm, the map's room 0.140 m) was the map's room alone. The map's room reads 4
   to 5 cm short of the truth's from the clearance model (it measures to a wall cell's square, up to
   a cell short, `CLEARANCE-MODEL.md`) and 0 to 3 cm from the belief (5 to 7 cm off).
3. **Stalls (ch24-s7, ch28-s1): a replan loop.** New obstacle points near the door move the plan
   onto a longer way (the diagnostic's rep 1 on ch24-s7: 3.3 m to 6.5 m) until "15 s without getting
   closer".
4. **ch24-s7: a 0.271 m door** leaves 5.3 cm a side for the footprint's 0.083 m radius and 1.8 cm
   for the walking reach (0.1175 m), with a belief and map 3 to 7 cm off; 0 of 9 across both commits
   (one run reached the goal with a door contact).

**Every one of the 9 was an arc refused and a tight pivot refused.** The arc: by the depth sensor's
300 mm in 3 (189, 217, 295 mm), by the grid or the drops otherwise (not split). The tight pivot: by
the room under 0.15 m in 7, by the one-per-spot rule in 2 (the map's room 0.165 and 0.150 m). By the
advisor's reading (not re-checked here), in 7 of 9 a tight pivot had been granted 0.1 to 2.6 s
earlier at 0.151 to 0.170 m and the room then read 0.139 to 0.149 m: the pivot's creep. These are
the locomotion plugin's rules (`duck-walk@1`), not the local controller's (`rules@1` passes the
follower's command unchanged). They are there for contacts (b7 r2: four tight pivots took the room
from 0.206 to 0.034 m), so loosening them is a safety trade, not a fix.

The map's door is narrower than the real one on ch28 (0.34 to 0.41 m against 0.43 to 0.45 m) in
passing and failing runs alike: the clearance model's constant shortfall, not what decides the
outcome. The belief runs ahead of the truth along the track (+0.048 m median at 40 s, 39 of 44 runs
over the A/B, the diagnostic and the earlier ch28-s7 A/B), the same as in baseline A (+0.050 m, 95
of 113). It is not the walking odometry: belief over truth while walking is 0.997 over 153 m in the
same runs and 0.997 over 400 m in baseline A. Where it comes from (pivots, standing, the map's
fixes) is not measured.

**The operator's decision (2026-12-03), on a reading since corrected.** Taken on "these four scenes
are at the edge of what the current localisation allows", with door gaps under about 0.30 m out of
the milestone A target for now. The advisor's review (Fable 5.1) corrected the reading: the belief
costs ch28 0 to 3 cm of room, and the turn rules, not the map, refused at ch28's doors. As worded,
the decision covers ch24-s7 (0.271 m) only; ch28 (0.43 to 0.45 m) and ch25-s2 (clutter) are not
under 0.30 m, and are back with the operator. The failures sit in the navigator stack (the map, the
belief, path clearance and the locomotion plugin's turn rules), not in the local controller
`rules@1`. An odometry-scale experiment was agreed and dropped before it ran: its premise (a 3.5 %
scale error) was false, as above.

**How experiments run from here (the operator, 2026-12-02).** Before each: the question; the
decision each result leads to; the budget in runs and time; the result that means a dead end. At a
dead end the work stops and goes to the operator, not into a further side check.

**Side findings, open:**

- Stopping a `long-job` leaves the navigator's payload process running (it is in its own session):
  one drove the simulated duck for 60 s after its job was stopped. On a real duck that is a safety
  fault; the runner's SIGTERM path should stop its payload.
- A scratch installation's `registration.json` resolves the profile and navigator from the checkout
  it names, not from the worktree a job runs in: baseline A and the mini lab ran main's checkout
  (which was at the stated commits, so the code matched).
- A refusal for "no path" records no `world`: `_record_world` runs only after a plan (`run.py`
  1352). Recording it before the refusal is a one-line change, tried uncommitted in this diagnostic
  (it never fired: no "no path" refusal happened).
- `truth_copy.unpaired` is 1 in 18 of the A/B's 36 runs and in all 12 of the diagnostic's; the
  sim-run checklist wants 0. Which sample it is, not checked.
- `robots/duck/sim/odom_by_speed.py` reads the truth from `ticks.jsonl` and finds none in runs from
  the payload-process runner (the truth is in `truth.jsonl`); it ends in a division by zero.

**Not covered**: the A/B's 6 refusals of other kinds (on ch28-s1, ch28-s7, ch24-s7 and ch24-s5; 2 of
them before any walk), not read; the A/B's power (18 runs a side); the cause of the narrower first
maps; the stall reading rests on the timelines read in full, and at least one of main's ch28-s7
stalls is not that pattern (the A/B's rep 1: no plan in its last 9 s); whether the sensor's 189 and
217 mm were the door's face or a spurious return; the door-gap reading of ch24 is not valid (it
assumed a door in a wall along y).

### The error terms near obstacles, measured per tick (2026-12-03, `observatory clearance`)

Asked for ADR-0030's term table: what of the 11.6 cm is localization error, what is cross-track
error, and what the two cost together. Measured with `observatory clearance` (7c1da7e, ad6d377)
over two sets of existing recordings in the scratch data folder; no new runs.

**The measure.** At each tick whose ground-truth clearance is under 0.30 m, against the one obstacle
nearest the truth: the localization error in the truth's heading frame (lateral, longitudinal, the
distance), the **normal error** (the belief's clearance less the truth's: the room the belief
overstated), the **cross-track error** (the belief from the plan in force) and the **plan loss**
(the plan's clearance less the truth's: following and localization together, measured per tick, not
added). 95th percentiles pooled over every near tick.

**The check against the old figure.** The old figure was read with the runner's own evaluator from
baseline A's 210 run folders (`truth.jsonl`, `ticks.jsonl`); this one from 211 run files (MCAP) and
the scene files, the 211th being ch2-s2's rerun (52 near ticks). Over them the command finds 26,699
near ticks in 192 runs (19 have none) and a distance p95 of 0.1162 m, against 26,621 ticks, 191 runs
and 11.6 cm. Of the 78 more ticks, 52 are the rerun's; 26 are not accounted for (the pairing of the
belief to the truth is the likely place, not checked). Baseline A ran on 16 commits from 2b79322 to
183530e whose navigator and runner code differ only in comments; 9 runs were on a tree with
uncommitted changes, which are not known. The sweep ran on 1c8b548 with the uncommitted challenge 28
gap change (committed as e0330d0).

| Set | Runs (with near ticks) | Near ticks | Lateral | Longitudinal | Distance | Normal | Cross-track | Plan loss |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline A, all chapters | 211 (192) | 26,699 | 0.097 | 0.094 | 0.116 | 0.089 | 0.060 | 0.096 |
| ADR-0030's sweep, ch24 at 0.40 to 0.58 m | 48 (48) | 3,617 | 0.047 | 0.074 | 0.076 | 0.056 | 0.054 | 0.067 |

Baseline A by chapter (p95, m; "tight" is the median over runs of the tightest point's clearance):

| Chapter | Runs (with near ticks) | Near ticks | Lateral | Distance | Normal | Cross-track | Plan loss | Tight |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ch1 | 15 (13) | 485 | 0.025 | 0.036 | 0.017 | 0.051 | 0.055 | 0.286 |
| ch2 | 16 (14) | 608 | 0.048 | 0.078 | 0.073 | 0.042 | 0.061 | 0.217 |
| ch3 | 15 (15) | 2,013 | 0.082 | 0.100 | 0.086 | 0.054 | 0.095 | 0.147 |
| ch4 | 15 (15) | 1,562 | 0.053 | 0.061 | 0.052 | 0.061 | 0.063 | 0.224 |
| ch14 | 15 (15) | 927 | 0.051 | 0.065 | 0.051 | 0.064 | 0.065 | 0.208 |
| ch15 | 15 (14) | 1,228 | 0.065 | 0.079 | 0.063 | 0.059 | 0.070 | 0.196 |
| ch24 | 24 (17) | 1,574 | 0.076 | 0.097 | 0.082 | 0.065 | 0.079 | 0.137 |
| ch25 | 24 (24) | 9,512 | 0.109 | 0.131 | 0.105 | 0.056 | 0.114 | 0.127 |
| ch26 | 24 (21) | 2,777 | 0.081 | 0.098 | 0.078 | 0.065 | 0.087 | 0.222 |
| ch27 | 24 (24) | 2,781 | 0.040 | 0.077 | 0.042 | 0.068 | 0.065 | 0.206 |
| ch28 | 24 (20) | 3,232 | 0.099 | 0.109 | 0.106 | 0.050 | 0.092 | 0.138 |

What this says:

- **The 11.6 cm is mostly localization error, and its size depends on the scene.** The cross-track
  error is 4 to 7 cm in every chapter and in the sweep; the normal error runs from 1.7 cm (ch1) to
  10.6 cm (ch28). ch25 (the lattice) holds 36 % of the near ticks (9,512 of 26,699), so it weighs
  most in the pooled figure.
- **The distance overstates the room lost.** The normal error, the part that costs room toward the
  nearest obstacle, is 0.089 against the distance's 0.116 over baseline A.
- **The two errors do not add.** Following and localization together cost 0.096 at p95 over baseline
  A (0.067 in the sweep); added as percentiles they would be 0.149 (0.110).
- **ch24 in baseline A against ch24 in the sweep: 0.082 against 0.056 normal.** The sweep's doors
  are wider (tightest 0.169 m median at 0.40 m, against 0.137 m), it ran on another commit, and
  it drew 12 seeds against baseline A's 8 (3 repetitions each). Which of these lowers the error is
  not separated.
- **The planner can put the plan off the passage's middle.** In ch24-s10-gap400 the plan's
  clearance at the tightest point was 0.132 m where the middle of the 0.40 m door has 0.200 m
  (from the run's scene file); that offset is not one
  of the terms above and is not measured as a population.

**Not covered**: the near population is the ticks under 0.30 m of truth clearance, so a run that
lingers near walls (ch25) weighs more than one that passes; per-run weighting is not computed. The
normal error is to the obstacle nearest the truth, not to the one nearest the belief. The map
frame is anchored to the truth at the first paired tick, so the localization error is drift since
the start plus the localizer's error, not split. No real-robot data. The planner's offset and the
in-place rotation drift are not measured here. The cross-track and plan-loss columns leave out the
near ticks with no plan in force; in baseline A there were none (26,699 of 26,699 had a plan, counted
2026-12-03 when the tool began to report each error's count, RFC-0034 step 2). The plan loss is a signed
series (its upper tail), the distance columns are sizes. A p95 from 15 to 24 runs per chapter has no
interval here. The JSON outputs are not committed; `observatory clearance` over the same runs
remakes them.

### Challenge 24's calibration sweep: 48 of 48 (2026-12-03)

ADR-0030's sweep, its outcome (the error terms it gave are in the table above). `sweep_gap.sh`, main
1c8b548 (the script's check: no uncommitted code; the build reads `-dirty` for files outside the
code), seeds 1 to 12 at door gaps 0.40, 0.46, 0.52 and 0.58 m set with `lab-challenge 24 --gap-m`,
48 runs from 08:09 to 09:00 UTC. Run folders: `/work/microduck-nav-runs/r6/sweep-gap` (not committed).

| gap (m) | runs | passed | contact | rtf under 0.95 | proximity alert | min clearance, lowest / median (m) |
| --- | --- | --- | --- | --- | --- | --- |
| 0.40 | 12 | 12 | 0 | 0 | 1 | 0.127 / 0.174 |
| 0.46 | 12 | 12 | 0 | 0 | 0 | 0.136 / 0.194 |
| 0.52 | 12 | 12 | 0 | 0 | 0 | 0.152 / 0.228 |
| 0.58 | 12 | 12 | 0 | 0 | 0 | 0.145 / 0.258 |

- Every run reached; contact by the simulator's touches, checked in all 48.
- By the ADR's protocol, 12 of 12 at 0.40 m is the branch "a term is overstated". The operator kept
  0.46 m, the terms' value (2026-12-03); which term is overstated is not found.
- `truth_copy.unpaired` is 1 in every run (the open item above). `evaluator_truth` is not in these
  results: `lab-challenge` does not write it (navapi does).

**Not covered**: no gap under 0.40 m, so where challenge 24 starts to fail is not placed; 12 seeds a
gap, no interval on the pass rate.

### Challenge 28 at the clearances where challenge 24 passed: 24 of 24 (2026-12-03)

Asked (the operator's go, 2026-12-03): does challenge 28's layout pass at the clearance at which
challenge 24's does, so that the floor is a clearance for any layout? Decided beforehand: at least
9 of 12 at 0.58 m sets the floor as a clearance; failures with room to spare would put the turn
rules, not the margins, in question. `sweep_gap28.sh`, main ad6d377 (no uncommitted code), seeds 1
to 12 at door gaps 0.58 and 0.70 m (median clearance 0.204 and 0.229 m, as ch24's at 0.40 and
0.46), depth impairment seeded per seed, 24 runs in 27 minutes.

- **24 of 24 passed**, all reached, no contact (the simulator's touches, checked), real-time factor
  1.0. The floor holds for this layout too: ADR-0030's question is answered yes for ch24 and ch28.
- **The margin was spent in three runs.** The ground truth came within 0.072 m (ch28-s4-gap700),
  0.077 m (s7-gap580) and 0.113 m (s7-gap700) of the hidden box, under the circumscribed radius
  (0.1175 m), the first two under the evaluator's 0.083 m circle; the simulator found no touch. Five
  runs raised the proximity alert (0.13 m), all at the hidden box.
- **The hidden box, not the door, is where the room goes.** The tightest point was the hidden box in
  11 of 24 runs (8 of 12 at 0.70 m). Its localization error is large: in s4-gap700 the normal error
  was 0.069 m and the cross-track error -0.086 m at the tightest point; in s7-gap580 the normal
  error 0.098 m.
- **ch28's error terms are ch28's, not ch24's, at the same clearance.** Pooled over 3,988 near ticks:
  lateral 0.093, distance 0.107, normal 0.093, cross-track 0.060, plan loss 0.114 m p95, against
  ch24's sweep at 0.047, 0.076, 0.056, 0.054 and 0.067. Baseline A's ch28 had a normal error of
  0.106. The plan loss here (0.114) is at the accepted term (0.113): the floor has no slack on this
  layout, and a run in the tail can touch.
- `truth_copy.unpaired` is 1 in every run (the open item above); not read further.

**Not covered**: why the localization error is larger near the hidden box (the box seen late, a
pivot near it, or the map; not read); 12 seeds a gap, no interval on the pass rate; no gap under
0.58 m on this layout, so where ch28 starts to fail is not placed.

## G1, the smoke gate: design (draft 2026-12-01, for the advisor and the operator)

**What it is for.** The checks in force catch a broken setup at the start of a run (the preflight:
the lock, the logger, the save interval). G1 catches what shows only later or never: an ONNX export
that breaks at the end of a 2.5 h run, a term that logs nothing, a run that will not fit its
window, and a change that does not do what its step says. It does not evaluate learning: 20 iterations
say nothing about a policy (G3 reads the curves at about 100).

**One DGX job, entry `smoke`** (a new script in microduck-nav, no new dependency), about 15 min
plus the swaps, run in the same window just before the step's training: homelab starts the training
only on `SMOKE PASS`. Three parts:

1. **Train the step's task briefly**: 4096 environments, 20 iterations, save interval 10, the real
   run's other arguments (`train_check.py`'s command, on the GPU). Fails on: exit not 0; a scalar
   not finite or `nan_state` above 0; a reward or termination term of the parent's task missing from
   the logs; checkpoints `model_0`, `model_10`, `model_19` or their ONNX missing; an ONNX not `(1,
   1343) -> (1, 3)`, not finite on a fixed input, or not naming the task in its metadata; the
   projected run (median iteration time x the planned iterations, plus 10 %) over the planned max
   runtime.
2. **Replay the last smoke checkpoint** (`replay`, 16 environments, 600 steps): exit 0 only, the
   path from checkpoint to played ONNX works; no M1 verdict is read.
3. **The change exercised**: the scene test under the step's task, 2048 environments, one process
   per arm: the zero residual (the change alone, no policy in the way) and the parent's best
   checkpoint, each compared with its own arm in the parent's last plan. Fails on: a scene hash
   other than the parent plan's; the step's mechanism measure, named in its pre-registration, not
   moving as the change says. For 2c (the request held at the walker's 0.2 m/s near the goal,
   `commands.py:128`): the zero arm's `under_floor_share` (steps with a forward request above 0 and
   under the walker's floor; `z01` 0.023) falls; the band is set in 2c's pre-registration, because
   the guards can still slow the request under the floor. Reached and collided are reported, not
   gated: the change may move them, and section 13's noise (2.3 % flips, collisions 12 to 24) is the
   yardstick.

**Output**: `SMOKE PASS` or `SMOKE FAIL: <part>: <reason>` as the last line, and a JSON with every
number, copied back with the run.

**Not this gate**: the 128-environment harness smoke agreed 2026-11-30 (tracker `lr-smoke-gate`), a
cheap screen of every training run's candidates. It is a different job (evaluation, not training);
whether it is still wanted is the operator's call, not decided here.

**Not covered**: whether 20 iterations is long enough for every failure to show (an ONNX export
failure shows at the first save, a slow leak in memory would not); the bands for part 3's mechanism
measure are per step, so each step's pre-registration must name them.

**The advisor's review of this draft (2026-12-01), not yet applied (the operator paused):** parts 1
and 2 mostly repeat CPU tests that exist (`tests/test_c7_training.py`, `tests/test_m1_dry_run.py`;
they need the step's task as a parameter) or what the watched real run shows in its first minutes
(the ONNX export runs at every save, so `model_0` shows it); part 2 as written fails every time
(`replay` exits 1 under its 80 % M1 verdict); part 3 is the step's baseline scene-test plan, to run
before its pre-registration as `step2b_parent` was, and its mechanism measure should be the task's
own request in (0, 0.2), zero by construction, plus a CPU unit test of the request law, not
`under_floor_share` (read after the residual and the guards, its noise never measured).
