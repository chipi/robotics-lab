# Handover: the learning arc, 2026-11-26

For the next session, starting from scratch. Written 2026-11-26, last updated 2026-11-29.
This page says where the arc stands, what is still running, what comes next in order, and the rules
that held. Anything marked **in flight** was running when it was written. The living project
status stays in [HANDOVER.md](HANDOVER.md).

**Where it stands (2026-11-29, about 10:30Z):** the operator's goal is M2b at least at M2a's level
(below), then R7 against the rules. Nothing of the M2b line has reached it: on `avoidance_v2` rules
23/40, M2a 21/40, M2c 15/40, M2d 10/40, M2b 10/40, M2bw 9/40 (rounds r3 and r4). The current
experiment splits M2b's two changes against M2a (section 12 of the pre-registration): **M2f**
(lateral only) is trained and **its evaluation was running in the session that wrote this**
(validation done about 11:30Z, test runs next, result due about 13:05Z);
**M2e** (rate only) is **training on the DGX**, due about 12:20Z (its evaluation takes about 3 h at
one simulator run per minute). The pages of the evals catalog
are under <https://robotics-evals.tail6d0ed4.ts.net/.build/catalog/> (tailnet only; the root
redirects there).

**Update, 2026-11-29 evening (session robotics lab):** M2f evaluated (v2 14/40, 2 collisions; v1
29/30; section 12 of the pre-registration, robotics-evals 187b0a7, 95dd277); r4 closed by the
operator, r5 open with `rules_v1`, `m2a_b`, `m2b_b`, `m2f` (aeb9b1a); M2e trained (copied to
`/work/microduck-nav-runs/m2e/`, candidates `model_100`, `model_200`, `model_399` pre-registered).
**The plan changed: read "The plan from 2026-11-29 evening" below before anything else.** The
items 1-3 that follow are done (kept for the record).

**The plan of record is now [the learning arc's plan](LEARNING-ARC-PLAN.md)** (2026-12-01: steps
2b+, 2c, 2d added, step 4 not needed, the gates in force and to build G1 to G6). The step list below
("The plan from 2026-11-29 evening") is history.

**Pick up here (2026-12-01 midday):** step 2b and 2b+ are done and read (robotics-evals e0b486b,
then bbc73a3 with the advisor's corrections; section 14 "Results" and "Step 2b+"). H1 not shown:
M2g `model_399` reached 376 against M2e's 418 (net -42, McNemar p 0.012, in M2e's favour, under the
5-point minimal effect); H2 +48 against zero + guards, below the minimal effect; H3 not worse. M2g
paid the arrival reward about four times as often per training episode and still reaches less at
every equal-walker-step checkpoint; both lines were still rising (M2g at 399 sits where M2e was at
200). Drift: 39 movers under exact zero, associated with the base's centre-of-mass draw along x
(one signal, one seed; the causal test not built). The M2g runs are in evh round r2. **The operator
(2026-12-01): the recommendation taken, the floored request (2c) next on M2e, no longer M2g run
(about 1200 iterations, 7.5 h, not pre-registered) for now.** Next: build G1 (the smoke gate), then
2c's pre-registration, the advisor, the operator. The morning's note follows.

**Earlier (2026-12-01 morning, the operator's DGX window):** step 2b is prepared and
nothing of it has run. Pre-registration section 14 (robotics-evals e1fec57, reviewed by the advisor,
its corrections folded in) waits for the operator's go and one choice (a second evaluation seed, +35
min). microduck-nav c194c75: task `Mjlab-Nav-10Hz-Long-MicroDuck` (M2g = M2e with 60 s training
episodes; `tests/test_m2g_one_change.py`), plan `step2b_parent`; the full suite passed before the
last edits (303 passed) and the covering files after them (19 passed). Training preflight: every
check passes but the window (run at night). The requests, in order, one DGX job at a time:

1. Training: project microduck-nav, commit c194c75c3a72fd2f06a0fb6b5376e4545a6c1040, entry `train`,
   task `Mjlab-Nav-10Hz-Long-MicroDuck`, `--env.scene.num-envs 4096`, args `--agent.max-iterations
   400 --agent.save-interval 50 --agent.logger tensorboard`, max runtime 210m (M2e took 2 h 28 min);
   copy to `/work/microduck-nav-runs/m2g/` with the docker log and STATUS.
2. Evaluation: entry `bar-batch`, task `step2b_parent` (5 arms, about 25 min), same commit, max
   runtime 45m, with `checkout-status.txt` and `checkout-diff.patch`; copy to
   `/work/microduck-nav-runs/bar/step2b_parent/`.
3. After training: `checkpoint_report.py` on M2g, then plan `step2b_m2g` (g100, g200, g399 with the
   copies' sha256), committed, then its evaluation (about 15 min), then section 14's readings, the
   advisor, the operator.

**Earlier (2026-11-30 night):** the two short GPU runs are done (robotics-evals 1866f88,
section 13 "Before step 2b"; microduck-nav 1d7b032 the `stand` policy, 28b3d1a the `dirty` fix).
The stand control stands in 2008 of 2048 (reached 0) and replaces the brake as the stand control;
env 513 walks 12 m under exact zero from its first step, so randomisation is the surviving drift
hypothesis (unrecorded draws). M2a200 repeated: 12.5 % of environments differ; the primary's noise is
symmetric, but collisions went 55 to 79 (p 0.003), so an arm's place in step 2's one long process may
change its collisions. The operator chose both: `order_check` (11 arms in one process, a03 11th)
collided 67, between 55 and 79, so no place-in-process effect is shown and the spread is run-to-run
noise (robotics-evals 930e17d); 2b runs one process per arm and compares only such arms (f7fc2d4).
Next: step 2b's pre-registration (longer training episodes first, `reached` primary, the stand arm
as the floor, thresholds above the measured noise). The earlier evening's note follows.

**Earlier (2026-11-30 evening):** step 2 ran on the DGX's GPU and its result is written
(robotics-evals 0aee158, 6dfa07d and a6a1dee, pre-registration section 13 "Step 2 result";
microduck-nav d89d3e6 adds a per-step `trace` to the harness). In short: C1a and C3 against the
prediction (C3 reversed on `reached`), C1b and C6 as predicted, C2a/C2b/C4 informative nulls (no
effect near 10 points, half-width about 2); longer training helps M2e, not M2a; the dominant failure
is sub-floor commands along the route. Two findings about the harness: **the brake arm steers** (it
zeroes `vx` only; its one arrival walked to the goal under a yaw request) and **Pollen's walker walks
on under an exact zero command** in about 13 of 2048 environments, not the same ones each run (two
hypotheses, unchecked: the walker does not stop once stepping, or the per-environment randomisation);
**the GPU is not deterministic** (every trajectory differs; outcomes flip in 28 of 2048 on the brake
arm, a lower bound for a walking arm). The 22 "rerun" files in `bar/step2-rerun/` are copies (the plan
resumed), not a rerun. The advisor's second look is folded in. Next, the operator's go on two short
GPU runs before step 2b (no training): a true zero-command arm, (0, 0, 0) from the first step, which
separates the two drift hypotheses; and M2a200 repeated once, the run-to-run noise on a walking arm,
which sizes the smoke gate (`lr-smoke-gate`) and 2b's thresholds. Then step 2b (agreed shape): longer
training episodes first, the floored request second, pre-registered with `reached` primary; both leave
the sub-floor command cause open. Save the DGX checkout's `git status` and `git diff` beside each
plan's output (every step 2 arm says `dirty: True`). Beside the arc the same day: RFC-0025 revision
L1 (the layers), ADR-0022 to ADR-0028, the decision inventory, `docs/process.md`, `docs/surfaces.md`
(pushed), and PRD-002 to PRD-005 drafted (uncommitted, under review).

**Pick up here (2026-11-30 morning, done since):** step 1 is done (M2e: v2 13/40, 0
collisions; v1 22/30; the reviews are in
the pre-registration's section 12 addendum). Step 2, the recipe-bar harness, is built and pushed
(microduck-nav 03f6d69, `docs/BAR.md`; 265 tests pass) and pre-registered (robotics-evals bc816fd,
section 13). The 2026-11-30 finding that shaped it: at the training's 20 s episodes arrivals are
2-5 % of episodes in M2a, M2e and M2f (TensorBoard `goal_arrival`, 1.5 per arrival as logged), and a
32-env smoke of M2a `model_200` reached 0; the goal is 2.6 m and the walker gives ~46 % of a 0.2-0.35
m/s request. So the primary is reached within 60 s (eval-only `episode_s`), behind a 128-env pilot gate
with a closed-fraction fallback (the advisor's review: the near-goal ramp `min(1, d/0.5)` drops the
request under the walker's floor 0.29-0.50 m out). **The pilot** (`/work/microduck-nav-runs/bar/pilot.sh`,
results in `bar/pilot/`, seed 100, not counted) runs first; then the 14 arms (seed 0, 512 envs, about
2.3 h each estimated, as parallel processes). Unverified hypothesis to read from step 2's descriptives:
the 20 s episode plus the floor keep the arrival reward from firing in training (a recipe gap).
**Step-2 follow-up agreed with the operator (2026-11-30):** a smoke version of the harness (about 128
envs) as a standing gate on every training run's candidates, the full run for close calls; size and
thresholds from step 2's results, built only after step 2's reviews (tracker `lr-smoke-gate`).

**Pick up here, first (in flight when the session was cleared, morning; done since):**

1. **M2f's evaluation, stopped at 11:45Z on the operator's call to clear.** Done and pushed:
   candidates, probe, validation (99 runs) and the selection, **`model_399`, 22 of 33**
   (robotics-evals 05508d7). Committed but **not pushed**: robotics-evals a5abb49, the `m2f`
   model, deployment and system (V20 fails until a run is imported; push it with the import).
   Not done: the test runs; `/work/microduck-nav-runs/r5e/m2f/test/v2/` holds 2 runs from the
   interrupted batch: move them to `r5e/interrupted/` and run v2 (40) and v1 (30) from the start.
   The 8560dba worktree and the scratch installation are in the old session's scratchpad
   (`/tmp/claude-1000/-work-robotics-lab-main/4fb24ee1-5b25-44ab-9cf9-02449c10e291/scratchpad/`:
   `wt-r5e`, `installation-r5e.json`, `data-r5e`, `state-r5e`); reuse them or make fresh ones.
   No simulator job was left; the lock is free (the simulator itself is up, as every run leaves
   it). Check what it left: `git -C /work/robotics-evals log --oneline -5` (section 12's "M2f
   candidates", selection, `m2f` system, imports) and `/work/microduck-nav-runs/r5e/` (its scripts
   and logs). Make sure no simulator job is left (`pgrep -a -f lab-challenge`, the sim-run
   preflight's lock line) before starting again; resume from the last pushed step, by section 11's
   recipe (robotics-lab 8560dba in a fresh worktree, the scorer of robotics-lab main with
   `--scorer-file`, never open or close a round).
2. **M2e.** The homelab session runs it (`Mjlab-Nav-10Hz-MicroDuck`, microduck-nav 0b0f89b, 400
   iterations, save every 50); an X3 unit `m2e-end` saves its log, copies it to
   `/work/microduck-nav-runs/m2e/`, checks the copy and swaps the DGX to prod; backstop 23:15Z.
   The homelab messages the session named **robotics lab**; a new session should tell the homelab
   its own name. Then evaluate M2e exactly as M2f.
3. **Round r4 is open** (M2d carried in); **r5** (M2e, M2f, with `rules_v1`, `m2a_b`, `m2b_b`
   carried) opens only after the operator closes r4. Closing and promoting are the operator's.
   Act in evh as `EVH_ACTOR=agent:claude EVH_FOR=person:marko`, never as a person.

## The arc in one paragraph

A LinkedIn post about NVIDIA's learned obstacle-avoidance controller for the Microduck became a
research programme ([the plan](RESEARCH-LEARNED-AVOIDANCE.md)): read their code (R1), match our
simulated sensor to theirs (R2), give our navigator a slot for a learned local controller (R3),
train it ourselves on the DGX (R6), compare it with our rules on frozen scenarios (R5), then our
own variants (R7a-e), the real duck last (R8). Track E built the evaluation side: a private eval
repository on eval-harness and public datasets later. All of it, R1-R7 and S1-S5, runs before
MVP 2 (the operator's decision).

## Repositories

| Repo | What | State |
| --- | --- | --- |
| robotics-lab (this one, public, MIT) | The platform; the navigator's local-controller slot (`robots/duck/src/duck_lab/plugins/learned.py`, fixed afa5fab); `lab-scenarios export/mine/pool` (`libs/runner`); the training guide (`docs/training/`); user guides (`docs/guides/`) | main at 8560dba or later; worked from the worktree `/work/robotics-lab/mission-control`, pushed `HEAD:main` |
| [chipi/microduck-nav](https://github.com/chipi/microduck-nav) (public) | NVIDIA's task ported to mjlab against Pollen's walker; tasks `Mjlab-Nav-OneWall-`, `-Nav-`, `-Nav-Deploy-`, `-Nav-Deploy-Room-` (M2bw, M2d), `-Nav-Ours-MicroDuck` (R7); `docs/M1.md`, `M2.md`, `M2D.md`, `R7.md`, `CHECKS.md` | main at 32ac389; 235 fast CPU tests; no CI |
| chipi/robotics-evals (private) | evh project on eval-harness **0.8.2**: datasets, imported runs, models, deployments, systems, goals with rounds, the pre-registration (`docs/R5-PREREGISTRATION.md`, sections 9 R5b and 10 M2c/M2bw), the workflow (`docs/EXPERIMENTS.md`) | main at aecbd99 or later; gate `make validate`; no CI; served on the Mac mini (catalog above, MCP at `/mcp`), rebuilt from main every 5 minutes |
| `/work/microduck-nav-runs/` (local, not a repo) | Training run folders and evaluation evidence | `m1/`, `m2a/`, `m2b/`, `m2c/`, `m2bw/`, `m2d/` (tonight), `r5/`, `r5b/`, `r5c/` (r3), `pools/` |

## What ran today, with results

| Run | Task, size | Result |
| --- | --- | --- |
| Smoke | OneWall, 64 x 20 | First try failed: mjviser 0.0.17 pulled mujoco-core 4.0.1, which overwrote mujoco 3.10.0 (fixed b5a9fa9). Second: passed, 0.64 s/iteration |
| M1 | OneWall, 4096 x 200, 15:55Z | **Passed**: progress 0.20 to 0.35, collisions 0.74 to 0.16, replay 13 of 16 stopped before the wall (81 %), 4.76 s/iteration. Folder `m1/2026-11-26_15-55-36/` |
| M2a | `Mjlab-Nav-MicroDuck` (NVIDIA-faithful, 50 Hz, sidestep), 4096 x 1500, 16:15Z to 18:14Z, commit b5a9fa9 | **Done**, exit 0, 16 checkpoints (every 100) in `m2a/2026-11-26_16-15-00/`, each with a rate sidecar. Progress rose (0.44 to 0.49) but collisions per iteration were lowest at 250-499 (0.27) and rose to 0.52 by the end, the approach penalty growing: it learned to push closer. The end is not the best model; candidates by the pre-registered rule (lowest 100-wide collision window, 100-199 at 0.208): `model_100`, `model_200`, `model_1499`, selected on `avoidance_val` |
| M2b | `Mjlab-Nav-Deploy-MicroDuck` (10 Hz policy, no sidestep), 4096 x 400, 18:15Z to 20:43Z, commit 8399be8 | **Done**, exit 0, checkpoint_report PASS, 9 checkpoints (every 50) in `m2b/2026-11-26_18-15-16/`, each with a sidecar. Collisions per iteration 0.93 (0-99) to 0.107 (200-299, lowest) then 0.163; progress 0.49 to 0.59; goal arrivals doubled. Unlike M2a it got safer. Candidates (pre-registered, robotics-evals a48ff3c): `model_200`, `model_300`, `model_399`. The DGX released to prod after it |
| R5 rules arm | `rules@1` on `avoidance_v1` (30 items) | **30 of 30**, 0 collisions, min clearance 0.094 m, mean 43 s; imported as `rules_v1` (robotics-evals f3d68a7) |
| R5 rules arm, v2 | `rules@1` on `avoidance_v2` (40 items, challenges 24-28 x seeds 1-8, robotics-lab e97edbe) | **23 of 40** (57.5 %), 0 collisions: narrow_doorway 3/8, dense_boxes 2/8, chair_cluster 8/8, slalom 8/8, box_behind_door 2/8. Two families at 8/8 cannot show a gain (four pilot seeds overstated them; not changed after seeing test seeds). Imported (robotics-evals a111bba) |
| R5 validation | Candidates on `avoidance_val` (33 items) | M2a: `model_100` 22/33 0 coll., `model_200` 22/33 1 coll., `model_1499` **0/33 (never moved)**. M2b: `model_200` 22/33 2 coll., `model_300` 0/33, `model_399` 0/33. Selected M2a `model_100`, M2b `model_200` (robotics-evals 8337114, db3b3e4) |
| **R5 result** | Selected checkpoints on v2 and v1, Holm across the two arms (d64a775, 69f8c17) | **Neither learned arm beats the rules.** v2: rules 23/40, M2a 20/40 (not significant, p 0.50), M2b 9/40 (**worse**, Holm p 0.025). Each learned arm had 1 collision on v2 (the same item, `dense_boxes-s2`, 1 mm inside the footprint), so both fail the collision limit. v1 safety (30/30, 0 collisions): M2a 26/30, M2b 21/30 with 1 collision; both fail |
| **R5b** (2026-11-27) | The same checkpoints re-selected on robotics-lab afa5fab (the floor rule and pivot pass-through) | M2a `model_200`: v2 21/40 (not significant vs rules), 2 collisions, v1 30/30. M2b `model_300`: v2 10/40 (**worse**), v1 15/30. Rounds r2, closed, nothing promoted |
| M2c (2026-11-27) | `Mjlab-Nav-Deploy-MicroDuck`, 4096 x 1500, commit 8399be8 | Done, `m2c/2026-11-27_08-08-02/` (sidecars written, log kept). Candidates `model_200`, `model_300`, `model_1499`; in r3 |
| M2bw (2026-11-27) | `Mjlab-Nav-Deploy-Room-MicroDuck`, 4096 x 400, commit 32ac389 | Done, `m2bw/2026-11-27_17-43-37/`; its docker log was lost before it was copied. Candidates `model_100`, `model_200`, `model_399`; in r3 |
| M2d (2026-11-28) | `Mjlab-Nav-Deploy-Room-MicroDuck`, 4096 x 1500, commit 32ac389 | **In flight**, due about 17:54Z |

The DGX: the operator gave it to us for the whole series ("it stays yours until you're done with
M1 and M2"); the homelab session runs every swap and copies folders to `/work/microduck-nav-runs/`.
Prod must be back by 23:20Z; the nightly 23:45Z to 03:00Z stays clear.

## Decisions taken today (all recorded where they belong)

- RFC-0030: questions 1-6 decided (`missions`; areas in config; LLM planner off; spike capped at
  $1 per mission and two sessions; approval A by default; the loop in Mission Control). The
  `libs/missions` carve-out landed (1cd9e8c).
- MCP rules R6-R8 kept. The real sensor's failed floor zones stay a drop until R8.
- Review round 4 all A: look-and-feel closed for MVP 1; step 4.9 ready; the Observatory fronts both.
- S5: four skills in `.claude/skills/` (`robotics-run-read`, `sim-run`, `challenge-batch`,
  `dgx-training-run`).
- Zone grid `mixed` by default. A failing learned model **brakes** (RFC-0025 3.7).
- M2 as two runs, M2a (NVIDIA-faithful, the blog baseline) and M2b (deploy-matched, for R5).
- R5 evaluated on a harder set: `avoidance_v2` primary (success), `avoidance_v1` a safety regression
  (30/30, 0 collisions), checkpoint chosen on `avoidance_val`; written in robotics-evals
  `docs/R5-PREREGISTRATION.md` **before** any learned arm runs.
- R7a-e before MVP 2; R7d is Pollen's simulated apartment; **the operator's home is not in the
  plan**.
- RFC-0031 (learning in the lab) accepted, all eight answers as recommended: option A, a read-only
  training-run page first as an MVP 2 side lane; the trainer adapter after MVP 2.

## What R5 found (read before R7)

- **Later checkpoints stop walking.** M2a's last checkpoint (`model_1499`) applied forward speed 0
  in all 33 validation runs; M2b's `model_300` and `model_399` barely moved. Training's own
  collision curve looked fine for M2b to the end, so "safe" in training partly meant "stands
  still" in the navigator.
- **Diagnosed (2026-11-27, `/work/microduck-nav-runs/r5/standstill-diagnosis.md`): two deployment
  defects of ours, not the training.**
  1. *The depth frame is out of distribution.* Training's impairment drops floor returns beyond
     about 0.556 m (microduck-nav `impairments.py:39,108-112`) and its scenes rarely show walls
     beyond 2 m; the navigator's frame has floor returns at 0.8-1.2 m and walls at 2.5-3.1 m.
     `model_1499`'s raw output was exactly (-1, 0, 0) on 150 of 150 traced ticks; with those
     returns removed from the recorded frames, all five checkpoints tested drive forward. R4's
     parity fixture checked the observation code on constructed states, not the impairment, so it
     missed this.
  2. *Pivots are clipped.* `learned.py` clips yaw to 0.75 rad/s, under the profile's
     `stand_turn.min_rad_s` 1.1, so a pivot request never turns the duck (pose yaw 0.02 to -0.19
     rad over a whole run; rules turns 2.83 rad on the same item). This is most of the selected
     checkpoints' stand-stills, independent of the model.
  R5's recorded result stands as run; it measured the models behind these two defects. The fair
  test is **R5b**: fix both, pre-register, redo selection on `avoidance_val`, then v2 and v1.
  R7 trains under the same impairment, so the deployment fix applies to it too.
- Stand-stills also in the selected checkpoints: applied vx 0 for a whole run in 10 of 70 M2a and
  7 of 70 M2b test runs. Two "reached" calls 0.25-0.27 m from the goal were evaluated failures.
- The comparison is fair on v2: rules and learned ran on navigator code with no change between
  e97edbe and 26097d2. On v1 the rules ran at 54defc1; the changes since touch only the learned
  path and new challenges.
- Evidence: `/work/microduck-nav-runs/r5/{m2a,m2b}/{validation,test}/`. One infrastructure fault:
  `/tmp`'s quota refused writes for 3 minutes; 16 M2b validation runs were re-run on the same
  seeds (recorded in the pre-registration).

## The goal (the operator, 2026-11-27)

"Get M2b to at least where NVIDIA is, and then we can go to R7; we need to be on top of the game."
Measured: **M2b (deploy-matched) at least M2a's level** (NVIDIA's recipe on our duck; NVIDIA's own
published numbers are from another robot and scenes, not comparable) on `avoidance_v2`, selection on
`avoidance_val`: success at least M2a's, collisions no more than M2a's, no whole-run stand-stills.
Then R7, whose bar is the rules arm (23/40, 0 collisions).

**One change per experiment (the operator, 2026-11-27, after M2d's first build changed three
things).** Every training is a child of one parent and differs from it in one thing, proved before
it trains: M2d's `tests/test_m2d_same_draws.py` shows obstacles, start and goal bit-identical to
M2b's per seed, and `docs/M2D.md` lists the complete difference. The lineage:

| Experiment | Parent | The one change | State |
| --- | --- | --- | --- |
| M2a | (NVIDIA's recipe) | | R5, R5b evaluated |
| M2b | M2a | 10 Hz policy, no sidestep | R5, R5b evaluated |
| M2c | M2b | 1500 iterations instead of 400 (8399be8) | r3: `model_200`, v2 15/40, 1 collision, v1 25/30 |
| M2bw | M2b | four room walls round every scene, 400 iterations (32ac389) | r3: `model_200`, v2 9/40, 0 collisions, v1 23/30 |
| M2d | M2c | the same four walls, 1500 iterations (32ac389) | r4 (open): `model_1499`, v2 10/40, 3 collisions, v1 22/30 |
| M2e | M2a | the rate only: 10 Hz, lateral kept (0b0f89b) | r5 (open): `model_100`, v2 13/40, 0 collisions, v1 22/30 |
| M2f | M2a | the lateral only: none, at 50 Hz (0b0f89b) | r5 (open): `model_399`, v2 14/40, 2 collisions, v1 29/30 |
| R7 | (later) | our challenge pool and the guards in training | parked until the goal is met |

M2a, M2e, M2f and M2b make a 2x2 (rate by lateral); `tests/test_m2ef_one_change.py` proves each new
task's one change by a field-by-field config diff and bit-identical draws.

Doors and joined rooms are not a separate M2e: R7 and R7d bring them; reconsider only if M2d still
fails the two door families on v2.

## The plan from 2026-11-29 evening (agreed with the operator; reviewed by the advisor)

**The operator's question:** align our training with NVIDIA's and see whether we can repeat what
they got, as a better baseline around our stack. **What we found first:**

- NVIDIA published no evaluation numbers (the article, fetched 2026-11-29: training commands only,
  16,384 envs x 1,500 iterations or 4,096 x 3,000 in about 6 h). "Repeat what they got" can only
  mean their recipe, measured by us.
- M2a has never run as trained: `learned.py` asks the model once per 0.1 s navigator tick, not
  every 0.02 s, and returns `Twist(vx, vyaw)`; `duck_walk.py:45` sends `"vy": 0.0`. `ResidualCommand`
  also shrinks vx to make room for a lateral that is then dropped (up to about 7 %).
- **Retracted claims** (the session's, corrected by the advisor): (1) "longer training first" was
  the cheapest change, not the best-supported one (M2c +5 over M2b, not significant; M2a's training
  collisions rose after about 500 iterations; selection picked early checkpoints). (2) "Our level
  sensor mount is the root of R5's depth defect": false. Training and the navigator share Pollen's
  MJCF and the walking pose pitches the sensor down (training's bottom row 74-87 % valid at
  0.14-0.35 m, `r5/standstill-diagnosis.md:80-81`); R5's defect was the unapplied far-floor
  dropout. A 20 deg retilt is a fidelity item, not a fix.
- The 2x2 so far says training at 10 Hz is what costs: `m2a_b` (deployed mismatched) 21/40 beats
  `m2f` 14/40 (p 0.064), and the one deploy-matched arm, `m2b_b`, is the worst (10/40, v1 15/30).

**How we measure (agreed):**

1. **The recipe bar, the controller alone**, in microduck-nav's training scenes: deterministic
   replay, 500+ episodes per checkpoint; goals reached, collisions, stand-stills, and the share of
   ticks whose command is under the walker's floor (Pollen's walker gives about 46 % of the ask and
   nothing under 0.2 m/s). Paired against a **zero-residual arm with the navigator's guards**
   (microduck-nav `action.py:54` has them): a rules proxy in training scenes that separates
   avoidance from planning. Not a reproduction of NVIDIA (no numbers exist): our bar for their recipe.
2. **The adoption gate, our stack:** `avoidance_v2` and `avoidance_v1` as now (bar: rules 23/40,
   0 collisions; v1 30/30), for the winner only, with **3 repeats** (one run per item cannot detect
   less than about 0.25 in success, and the same seed gives different outcomes run to run). v2 is
   the adoption gate, not the avoidance measure: most of its failures are the navigator's refusals,
   which a local controller cannot undo.

**After every step (the operator, 2026-11-29):** the session reviews the step's findings itself,
then asks the advisor (Fable 5.1) for a second review, and brings both to the operator before the
next step starts.

**The steps, in order (one change each; each step's result decides the next):**

1. **Evaluate M2e** (section 12 of the pre-registration; simulator, about 3 h). Closes the 2x2:
   the rate's effect with the lateral command.
2. **The recipe-bar harness** in microduck-nav (about half a day; DGX or CPU minutes per run).
   Revised 2026-11-30 after step 1's reviews (pre-registration section 12, the M2e addendum):
   - checkpoints: M2e `model_50`, `model_100`, `model_399`; M2f `model_200`, `model_399`; M2a
     `model_200` and `model_500` (`model_500` is the simulated-time match for M2e's `model_100`: at
     10 Hz an iteration is 2.4 s of simulation against 0.48 s); each against the zero-residual +
     guards arm, 500+ episodes. If the harness ranks M2e's checkpoints as training did while the
     lab reversed them, the gap is training simulator to lab simulator, not the rate.
   - **deploy-mimic as a 2x2** on M2a `model_200`: (action held 5 steps or not) x (lateral kept or
     0), history spacing as trained; plus M2e `model_100` native against lateral 0. It isolates the
     cost of dropping the lateral command, which the trained 2x2 cannot.
   - outcomes: goals reached, collisions, falls, stand-still, **no-progress** (goal distance not
     falling over a window: M2e's failure mode is stalling, 16 of 27 v2 failures), the share of
     ticks under the walker's floor, and the **guard-override share** (applied vx under requested:
     M2e 711 of 9750 ticks, M2f 142 of 9291).
   - pre-registered in robotics-evals before any harness run (a new section), as every round was.
3. **Measure the `tof` site's pitch while walking**, in both simulators (about an hour). Settles
   whether the tilt has any content.
4. **Only if step 2 shows a large deployment gap:** a 50 Hz inner loop with `vy` in the navigator,
   guards at the same rate (a day or more). First verify that `robotd` passes `vy` through (Pollen's
   walker was trained with `lin_vel_y` in +-0.3) and its state stream's rate.
5. **The adoption gate** (v2, v1, 3 repeats) for the winner only.
6. **NVIDIA's own Isaac Lab code on the DGX**, last, with the operator's go on the new dependency.
   It tells whether our port matches their code, not whether our policy is as good (their walker is
   not Pollen's).

**Stopped until step 2 exists:** more wall arms (M2d style), longer training, and new 33-run
selections.

## Next, in order (before 2026-11-29 evening; steps 1-2 are replaced by the plan above)

Done since R5: the deployment fix (afa5fab) and R5b; eval-harness 0.8.2; the experiments moved
onto the harness (models, systems with hypotheses, rounds r1 = R5 and r2 = R5b on both goals,
closed by the operator's decision, nothing promoted); v2's collisions limit set to 0 (the operator,
2026-11-27); M2c and M2bw trained. R5b's result: M2a 21/40 on v2 (not significantly below rules),
30/30 on v1, but 2 collisions; M2b 10/40, 15/30, significantly worse. Record in section 9.

Done 2026-11-28 and 29: r3 (M2c, M2bw; section 10) and r4 (M2d; section 11) evaluated; r3
closed by the operator, nothing promoted; r4 open. Neither longer training nor walls brought the
M2b line to M2a. The operator chose to split M2b's two changes (section 12).

1. **Finish R5e** (M2e and M2f; the "Pick up here" list at the top), then read section 12's
   factors: the rate's effect (M2e against `m2a_b`) and the lateral's (M2f against `m2a_b`).
2. **Decide the next experiment** with the operator. **The target stays M2a's level first** (the
   operator, 2026-11-29, confirming 2026-11-27), then R7 against the rules (23/40, 0 collisions).
   The proposal: R5e picks the deployment settings (keep the change that costs nothing, drop the
   one that costs); if both factors cost, look at the navigator side (asking the model at 50 Hz)
   before more training.
3. **Failure metrics in the scorer: done 2026-11-28.** `batch_scores.py` writes `stand_still`
   (never 0.10 m from the start) and `pivot_fail` (a pure-turn request held 30 ticks that turned
   under 0.2 rad) per item; import them with `--metric-kind <name>=descriptive`. They apply from
   M2d's import (r4) on; r3 keeps the scorer it started with, and runs already imported cannot
   get them (gap 2). On R5's folders: rules v2 1 and 0; M2a test 11 and 14, M2b test 14 and 16;
   after the fix (R5b) M2a 1 and 0, M2b 6 and 0.
4. **R7a + R7b**: parked until the goal is met; the request is ready (microduck-nav 4248b0e, the
   pool's gz sha256 `0b23ce53...`).
5. **R7c**: mine the R5 rules and learned failures on v2 into training scenarios (`lab-scenarios
   mine`, excluding v1, v2 and val).
6. **R7d** (Pollen's apartment as a static scene, about 1-2 weeks) and **R7e** (teacher and
   student), after R7a/b.
7. **The MVP 1 close-out**: done except steps 6 (NXT at the brick) and 7 (staging), which wait for
   hardware and the X3 window. Done 2026-11-26: the README and docs pass with screenshots, user
   guides for every app (`docs/guides/`), the MIT licence, the GitHub description and topics, the
   RFC-0024 review's recommendation 5 (RFC-0018 §6.1). The name stays `robotics-lab` for now.
8. **E5, after the close-out** (the operator, 2026-11-26): the blog post (M2a vs rules vs M2b vs
   R7 on our duck) and public Hugging Face datasets (`avoidance_v1`, `v2` as
   `robotics-avoidance-v1/-v2`).

## Known gaps and traps

- **Rate and sidestep.** A model trained at 50 Hz with sidestep (M2a) runs in a 10 Hz navigator
  with no lateral command; `learned.py` handles the rate per model, but the mismatch is real and is
  why M2b exists.
- **A fresh worktree needs `make duck-sync`** before `lab-challenge` (the navigator runs from
  `robots/duck/.venv`); the sim-run preflight now checks it.
- **Never swap a checkout under a running training process** (prepare.sh between runs only).
- **`Train/mean_reward` is noisy** with 1000-step episodes; read per-term curves over windows
  (`scratchpad` reader: `windows.py`, worth moving into the dgx-training-run skill).
- **No evaluation set may enter training**: every `pool` and `mine` passes `--exclude-dataset` for
  v1, v2 and val.
- **Pool file**: `ours-v1.jsonl` is 29.7 MB, not in git (2.2 MB gzipped; the loader reads
  `.jsonl.gz`); its sha256 is in microduck-nav's `data/pools/ours-v1.manifest.json`.
- **Save the docker log before anything else** when a training ends: M2bw's was lost when its
  container went. M2d's log, copy and prod swap run on X3 timers that do not depend on any
  session; the prod swap after M2bw came late (00:46Z against 23:20Z).
- **Rounds are closed by the operator only.** An evaluation agent's brief says "leave the round
  open"; r1 and r2 were closed by a brief of mine and the operator kept them closed.
- **No custom tracking.** Experiments live in the harness's records (`docs/EXPERIMENTS.md`); gaps go
  to the eval harness session as feature asks (sent: lineage, failure metrics on imported runs,
  `import-run` then `round-carry` on a new training). The old run ledger is retired.
- **Loose ends, closed 2026-11-28:** the stray file `/work/robotics-lab/main/0:` deleted; the
  `rl-hostsetup-proof` container removed by the homelab (`docker --context dev rm -v`); the artifact
  link was an account mix-up, the operator is bringing the connectors in.
- **No PRs and no extra branches** (the operator, again 2026-11-28): push to main after the gates;
  GitHub has only `main`. CI runs on pushes to main only.
- **The scorer and old runs.** The 10 R5/R5b runs were imported without `--scorer-file`, so every
  comparison with r3 and later prints the different-scorers note. The script is byte-identical
  (sha256 prefix 6cb0fa5bfafe at all four commits), so their numbers stand. eval-harness 0.9.0
  will not attach a scorer file to an imported run (the owner's decision, 2026-11-29); making them
  one scorer means re-importing them, which is the operator's call, and the eval harness session
  must check the V8 path first. Recommended and current: leave them.
- **eval-harness 0.9.0** (branch 090, not released) brings: V20 accepting a hypothesis before the
  first run (until then: import the first run, then set `hypothesis.measure`), `parent: {system,
  change}` on systems and `evh lineage`, `evh chart progression` (an arm out on a limit drawn
  crossed), `metrics-add` for descriptive metrics on frozen runs. Adopt each when it ships.
- **`evh import-run`'s default run id is per second**: a second import in the same second fails
  `would-overwrite`; pass `--run-id`.
- **The mission-control worktree's upstream is `origin/main`** (its own remote branch was deleted).
- **Unverified in training**: the sensor mount pitch (Pollen's level vs NVIDIA's 20 degrees down),
  prop heights, the guard-intervention weight (-2), lambda at 10 Hz, `command_rate`'s 5x cost at
  10 Hz.

## Beside the arc: RFC-0032, robot abilities (2026-11-28)

From a gap analysis of Pollen's microduck stack against the lab
([MICRODUCK-GAP-ANALYSIS](MICRODUCK-GAP-ANALYSIS.md)), [RFC-0032](../rfc/RFC-0032-robot-abilities.md)
was accepted with all six questions as recommended: a generic model (facts, control source,
actions, artefacts and slots, approvals, the robot record), specialised per robot.

- **Phase 1 is on main** (21cf068, fe72cf3; CI green): the gate reads robotd's fields as Pollen
  sends them and says hello with `api_version: 61` and its name, so the someone-else-drives watch
  evaluates `autonomous`, `move.applied` and (once someone moves) `move.source`; Mission Control has
  facts, a read-only action catalogue and "Driven by", and a goal run records the facts. `make
  sim-duck` passed on 21cf068 with no false someone-else-drives; after fe72cf3 a `--only point`
  run showed `autonomous` watched.
- **Not verified:** the duck's facts and actions against a live robotd's replies (stub shapes from
  duck-ipc-proto only); NXT facts against a real brick; Pollen's emotions and sounds are not in
  `robot.skills`, so not in the catalogue.
- **Next, phase 2:** running actions through the gate, with the NXT's `fire` moved under Mission
  Control (checked at the brick by the operator). Not started.

## Sessions and people

- **homelab** session: DGX swaps, `prepare.sh`, the stack's `.env`, copies of run folders.
- **eval harness** session: eval-harness gaps and releases; we are beta users.
- The advisor (Fable 5.1) reviewed RFC-0024, RFC-0030 and RFC-0031; reviews in `docs/wip/`.

## Where to read first

[The research plan](RESEARCH-LEARNED-AVOIDANCE.md), [the training guide](../training/index.md),
microduck-nav's `docs/M2.md` and `docs/R7.md`, robotics-evals' `docs/R5-PREREGISTRATION.md`, and
[RFC-0031](../rfc/RFC-0031-learning-in-the-lab.md).
