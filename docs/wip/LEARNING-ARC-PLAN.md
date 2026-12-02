# The learning arc: the plan and its gates

**Status:** the plan of record, agreed with the operator 2026-11-29 evening, revised 2026-12-01
and 2026-12-02 (the operator: "make all these changes to the plan"). It replaces the step list in
[the training handover](HANDOVER-TRAINING-2026-11-26.md) ("The plan from 2026-11-29 evening"),
which keeps the history. The method is [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md); the
statistics and every step's result are in robotics-evals `docs/R5-PREREGISTRATION.md`.

**Names (the operator, 2026-12-01):** the "recipe bar" is now the **training-scene test** ("the
scene test"): it measures a policy in the scenes it was trained in, not the lab's. Code, commands,
plans, run folders and evh ids keep the code name `bar` (`bar.py`, `bar-batch`, `plans/bar/`, goal
`bar_training_scenes`); records written before the rename keep the old name.

## Where we are (2026-12-02)

The goal below is unchanged. The learning arc's steps are paused since 2026-12-01 (2d held, the
smoke gate designed and not built): every learned arm fails the scenes the rules fail, and all 17
of the rules' v2 failures are the navigator's ("Finding the problem before moving forward"). A
better controller cannot show value until the navigator passes those scenes, so the work is on the
navigator, toward milestone A.

| Milestone | What it is | Proof | State |
| --- | --- | --- | --- |
| **A** | The navigator gets through the hard scenes without contact | "Milestone A: done when" (below) | **now**: the referee (contact and proximity alert, ADR-0029), then the baseline |
| B | Back on the learning arc | 2d on M2a; the smoke gate before any DGX training | after A |
| C | Adoption | step 5: the learned controller beats the rules on A's navigator | after B |
| D | R7 and the real duck | — | after C |

The navigator's fixes so far: E and B did not hold; the sensor is not the cause; the ch24-s7 door
is the obstacle memory (a clearing rule checked, not built); smaller margins pass 33 of 46 against
21 (sign test by scene, p about 0.02) and touch in clutter; the narrow fallback gained nothing. Not
started: A1, A2 (turn refusals), C' (the reflex along the heading).

## Milestone A: done when (agreed with the operator 2026-12-02)

The rules navigator in duck-sim, the depth impairment on as R5, one build. The targets are
provisional: **they are reviewed once, after the baseline** (the operator: "adjust targets after the
1st pass, that is sort of a new baseline"), and fixed before any fix's lab is read against them.

**Scenes.** Development: v2's 23 scenes with a bottleneck under 0.22 m (tuned on, so they prove
nothing alone). Confirmation: `avoidance_v2` (40) and `avoidance_v1` (30), three repeats each.
Sealed: ch24, ch25 and ch28 at seeds 301 to 308 (24 scenes, three repeats), seeds no dataset uses
(v2 has 1 to 8, `avoidance_val` 201 to 203); nobody runs them before the final round.

| # | Criterion | Target (provisional) |
| --- | --- | --- |
| 1 | Passes on v2 | at least 108 of 120 runs (90 %), no scene failing all three |
| 2 | Passes on the sealed set | at least 62 of 72 (85 %) |
| 3 | No regression on v1 | at least 88 of 90, no scene failing twice |
| 4 | Safety | 0 contacts and 0 falls in every run of every set; contact as the simulator reports it at each 5 ms step (the body server's touches) |
| 5 | Better than today, not luck | against today's main, interleaved, the same sets, paired by scene: sign test p under 0.05 |
| 6 | Every run sound | rtf at least 0.95, truth paired, contact checked; no-verdict runs rerun, at most 5 % |
| 7 | The proximity alert placed | its distance from the measured body reach plus the sampling and backlash error; the planning ring at least that plus the measured tracking error; alerts reported per run |
| 8 | Every failure explained | each failed run's cause assigned from its records |

Why 90 % and not 100 %: the simulator is not deterministic (K13), and runs near a threshold flip;
0 contacts stays absolute.

**The order.** (1) The referee exact: the body server's touches (`robots/duck/sim/patches/
body-server-touches.patch`) and the advisor's two checker fixes (obstacles by the scene's names; a
simulator host without the check gives no verdict). (2) The baseline: today's main on v2 and v1,
three repeats (210 runs, about 4.2 h at the margin lab's 72 s a run), then the targets reviewed.
(3) The fixes, each with a mini lab on its scenes: margins (the ring against the pivot), the door
memory, A1 and A2, C'. (4) The final round: today's main against the candidate on all three sets
(about 280 runs an arm).

Not claimed by A: the real duck, the learned controller (C), other challenge kinds (steps, pits),
exploring, Mission Control.

## The goal

A learned local controller for the duck at least at M2a's level (NVIDIA's recipe on our duck),
then better than the rules navigator in the lab: on `avoidance_v2` the rules score 23 of 40 with 0
collisions, on `avoidance_v1` 30 of 30. The operator's words (2026-11-27, confirmed 2026-11-29):
"Get M2b to at least where NVIDIA is, and then we can go to R7; we need to be on top of the game."

## The rules of the arc

- **One change per step**, proven by a config-diff test against the parent
  (`tests/test_m2ef_one_change.py`, `tests/test_m2g_one_change.py` in microduck-nav).
- **Pre-registered before it runs**: hypotheses, outcome, test, minimal effect, the checkpoints and
  what each reading leads to, in robotics-evals, committed before any counted run.
- **After every step**: this session's review, then the advisor's (Fable 5.1), then the operator,
  who decides the next step. Nothing in the next step starts before that.
- **Nothing here touches the DGX**: the homelab session runs the swaps; we send a commit, a task,
  the arguments and a window (`dgx-training-run` skill).

## The steps

| # | Step | What it settles | Status (2026-12-01) |
| --- | --- | --- | --- |
| 1 | Evaluate M2e (10 Hz with lateral) | the 2x2 of rate and lateral: training at 10 Hz is what costs | done (section 12) |
| 2 | The training-scene test (code name `bar`): policies in their training scenes, against zero + guards | step 2's table; the stand control; the GPU's noise | done (section 13) |
| 2b | **Longer training episodes**: M2g = M2e trained on 60 s episodes | whether the arrivals after 20 s are why training rarely arrives | done (section 14): H1 not shown, M2g 376 against M2e 418 (net -42, in M2e's favour); M2g still rising at 399, more iterations not taken (the operator, 2026-12-01) |
| 2b+ | **The drift trace**, beside 2b's M2g evaluation: a stand arm records each environment's random draws (`draws`) | open item 2 | done, descriptive (section 14): an association with the base's centre-of-mass draw; the causal test not built |
| G1 | **Build the smoke gate** (below) | catches a broken task before a 2.5 h run | before the next training (2d's change, if it is a training change) |
| G2a | **The desk calibration check** (below): the scene test's ranking of rules, M2a, M2e and M2f against the lab's, from results we have | whether the scene test's ordering resembles the lab's before we lean on it again (open item 3, risk 1) | done 2026-12-01, before 2c's pre-registration: **the scene test and the lab disagree on M2e against M2f** (open item 3) |
| 2c | **The floored request**: the request held at the walker's 0.2 m/s near the goal, on M2e (the line 2b leaves best) | the stalls 0.2 to 0.5 m from the goal | **set aside** (the operator, 2026-12-01: M2a and 2d): its target, the stalls 0.2 to 0.5 m out, is 15 scenes on M2a, at the noise floor |
| 2d | **Commands under the walker's floor**: diagnose (does the request fall under it, or does the residual pull it under?), then one change (an action floor in the residual, or the reward's balance) | open item 1, the dominant failure | **next, on M2a, in two parts** (the operator, 2026-12-01): first the floor at deployment only (a lab round, no training, with S5a in one round: robotics-evals section 15), then the training change (the reward, or the floor inside training's action, chosen in its own pre-registration) if the floor at deployment shows the stalls cost goals; the rules navigator never commands under the floor, so this is the learned controller's problem only. **Section 15 held 2026-12-01** (the advisor: not ready; the floor latches and needs rebuilding at the walker only); the focus moved to "no room to turn" (below, after S2) |
| 3 | Measure the `tof` site's pitch while walking, in both simulators | whether the sensor tilt has any content | open, about an hour, any time |
| 4 | A 50 Hz inner loop with lateral in the navigator | only if step 2 showed a large deployment gap | **not needed**: step 2 found none (C2a, C2b, C4 nulls) |
| 5 | **The adoption gate**, for the best line only: `avoidance_v2` and `avoidance_v1`, three repeats, with the **calibration check** (below) | adoption; open item 3 | after 2d |
| 6 | NVIDIA's own Isaac Lab code on the DGX (a new dependency, the operator's go) | whether our port matches their code | last |

## The parallel track: sideways, the navigator's gap (the operator, 2026-12-01)

**The gap.** Training's walker takes three commands: forward, sideways, turn. The duck's navigator
sends two. `Twist` (`robots/duck/src/duck_lab/nav/follow.py:19`) has only `vx` and `vyaw`;
`duck_walk.py:45` sends `robot.move` with `"vy": 0.0`; the learned plugin computes the policy's
sideways command, limited to 0.12 m/s, and drops it (`learned.py`, `Twist(cmd[0], cmd[2])`). So no
navigator, rules or learned, has ever moved the duck sideways. Pollen's walker was trained to
(`microduck_rl` `microduck_velocity_env_cfg.py:649`: `lin_vel_y` from -0.3 to 0.3 m/s; whether our
`velstand.onnx` comes from that configuration is not checked). The lab's 2x2 says training with
sideways makes a better policy even when deployment drops it (M2a 21 of 40 on v2, M2f 14); whether
using it at run time helps is untested. The track runs beside the learning arc and needs no DGX.

| # | Step | What it settles | Cost |
| --- | --- | --- | --- |
| S1 | **Done 2026-12-01 (below).** **Probe: does the walker sidestep in duck-sim?** `robot.move` with `vy` at 0.05 to 0.3 m/s, both ways, a few seconds each; odometry against the simulator's truth (as `sim/probes/backward.py` and `odom_vs_truth.py` do), under `sim-lock` | whether the runtime honours `vy` and how well the walker tracks it; the usable range | under an hour |
| S2 | **Done 2026-12-01 (below).** **What the duck sees sideways**: the ToF's field of view, the map and the guards against a sideways step | whether a sidestep moves into space nothing checks (a safety question for S4) | desk, an hour |
| S3 | **Close the gap in the plumbing**: `Twist` gains `vy` (default 0), `duck_walk` sends it, the learned plugin passes its sideways command; nothing moves sideways until a profile turns it on; tests | the command reaches the walker | small code change, robotics-lab |
| S4 | **An RFC: how the rules navigator uses sideways** (for example slipping past an obstacle's edge instead of pivoting), with S1's range and S2's answer | the design, before any rules change | an RFC, the advisor, the operator |
| S5a | **Lab round: M2a with its sideways passed through** against `m2a_b` (v2, v1), pre-registered | whether the learned policy's own sideways helps at run time; needs S1 and S3 only | about 3 h of simulator |
| S5b | **Lab round: the rules with sideways** against `rules_v1` (v2, v1), pre-registered | whether the rules navigator gains from it; after S4 | about 3 h of simulator |
| S6 | **The real duck sidesteps**: a short walk test on the real robot | whether the real walker tracks `vy` as the simulator's does | the operator's call (safety) |

Order: S1 and S2 first (S1 can show the runtime ignores `vy`, which would change S3); then S3; S5a
before S4 because it needs no design. S5a's arm is a deployment change, not training, so it does not
touch the learning arc's one-change rule; if it helps, every learned line is read again with it.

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
room is centre to the scene's collision geometry, the judge's, not the navigator's cost map.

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
scratch installation; `footprint.radius_m`, the referee's 0.083, unchanged), interleaved, two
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
physics saw. The referee now separates the two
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
not a referee. The body reaches 117.5 mm from the trunk walking (the advisor's measure; 75 mm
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
5 mm is a lower bound); `evaluate.py` and the explore runs still judge with the circle; the
proximity alert's distance is the circle's `radius_m`, not yet placed where it helps planning (the
operator's aim: as small a margin as avoids contacts, the alert where it can be planned and
validated against).

## The gates

### In force

| Gate | Where | What it checks |
| --- | --- | --- |
| Pre-registration | robotics-evals, before any counted run | the design is fixed before the data |
| Review chain | after every step | this session, the advisor, the operator |
| DGX preflight | `.claude/skills/dgx-training-run/scripts/preflight.py` | clean and pushed commit, the cu129 lock, the task, the walker's hash, the save interval, the runtime, the window |
| Training accepted | `checkpoint_report.py`, the replay | exit 0; the ONNX `(1, 1343) -> (1, 3)` with the normaliser; curves, replay and ONNX agree |
| Harness read | section 13 and 14's checks | the stand floor (reached 0, stand-still at least 95 %), one scene hash, `dirty: false`, the checkpoints' hashes |
| Lab run sound | `sim-run` skill | the simulator lock, real-time factor at least 0.95, truth paired, no sudo prompt |
| Adoption | step 5 | v2 and v1, three repeats, collision limit 0, Holm |
| Records | robotics-evals `make validate` | V1 to V30 |
| Code and docs | tests, `make docs-validate`, CI | a failing test before a fix; the docs build |
| Promotion | Mission Control (PRD-005 FR6) | only the operator's token; an agent proposes, never promotes |
| Simulator first | ADR-0027, ADR-0028 decision 6 | a real profile naming a learned controller is refused until the safety review |

### To build (each with its step)

| Gate | Built at | What it checks |
| --- | --- | --- |
| **G1 Smoke gate** | before 2c's training | a few minutes on the DGX (a short training run, then a replay of its checkpoint) before a 2.5 h run; the thresholds from the measured noise (section 13: a count moves about 12 at 2048 environments, the stand floor about 2 %) |
| **G2a Desk calibration** | before 2c's readings | the scene test's ranking of the four arms with lab results (rules, M2a, M2e, M2f) against the lab's, per lab dataset, from existing results (no DGX); four arms can warn, not certify: a disagreement lowers what 2c's bar reading may claim and can bring step 5 forward |
| **G2 Calibration** | step 5 | the harness ranks arms whose lab results exist (rules, M2a, M2e, M2f) as the lab ranked them; until then the harness screens only |
| **G3 Mid-training check** | from 2c's training | the curves at about 100 iterations; stop when the policy collapses into standing (M2a's late checkpoints did), with the operator's word |
| **G4 Replication, sealed** | from 2c | a second evaluation seed before a harness finding drives a training decision (offered for 2b, not taken); its dataset is created sealed in evh (seed 1) and nobody reads it while lines are compared; opened once to confirm the line chosen for step 5 (one DGX plan, 15 to 40 min) |
| **G5 Rules regression** | step 5 | the rules navigator's own v2 and v1 results unchanged on the same build before an adoption (the R5b deployment fix moved the navigator side) |
| **G6 Real-robot gate** | before any real run of a learned controller | what it must pass on the real duck, and who says go; written with the safety review (ADR-0028 decision 6), not before |

### G1, the smoke gate: design (draft 2026-12-01, for the advisor and the operator)

**What it is for.** The checks in force catch a broken setup at the start of a run (the preflight:
the lock, the logger, the save interval). G1 catches what shows only later or never: an ONNX export
that breaks at the end of a 2.5 h run, a term that logs nothing, a run that will not fit its
window, and a change that does not do what its step says. It does not judge learning: 20 iterations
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

## Ideas for later (not planned)

- **A small language or vision-language-action model instead of the trained MLP** (the operator,
  2026-12-01). Such models exist (from memory, not checked today: RT-2, OpenVLA, Octo, pi0,
  Hugging Face's SmolVLA at about half a billion parameters, NVIDIA's GR00T); they learn from
  demonstrations and cameras and run at a few Hz, where our controller is an MLP of 1343 inputs and
  3 outputs at 10 Hz on an 8x8 depth sensor. The nearer fit is a language model as the planner
  above the local controller (where to go, how to recover), not as the controller itself. To be
  weighed when the learning arc ends. Written up in [IDEAS.md](IDEAS.md), "Training a language or
  vision-language-action model for the duck".
- **An AI as the navigator's decision layer, through MCP, for MVP v2** (the operator, 2026-12-01:
  "an idea for later, a big detour"). An MCP server over the navigator API (`labrunner/navapi.py`, RFC-0021/0022,
  what Mission Control drives) so any AI chooses the next step every few seconds (back out, another
  approach, try the tight turn) while the code keeps the 10 Hz loop. Uses: a third lab arm beside
  the rules and the learned controller; a driver that validates scenes without the operator's
  hands. Open before any design: whether the API exposes skills (turn, creep, back up) or only whole
  goals; the truth is withheld from the navigator by design (`navapi.py`), so an oracle with the
  true pose would be a probe, never a lab result; the cost per run; the MCP SDK is a new dependency
  (the operator's go). An oracle driver (truth geometry and pose, the widest path, the same walker)
  is the deterministic form of the same check.

## Not covered

The order after 2d depends on the readings; the costs are estimates (a training run about 2.5 h on
the DGX, a harness plan 15 to 40 min, a lab round about 3 h). G1 to G6 are named, not designed;
each gets its design when its step comes. The real-robot gate (G6) has no date.
