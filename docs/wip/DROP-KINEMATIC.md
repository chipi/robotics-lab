# Drop the NXT's kinematic simulator

Decision (operator, 2026-12-10), recorded as
[ADR-0039](../adr/ADR-0039-lego-simulated-in-mujoco-only.md): the lab simulates the LEGO robots in
MuJoCo only. This note was the plan, approved with three answers, and is now the record of what was
built.

## The operator's answers

1. `turn_rad_s`, `turn_slip` and `track_geometry` are refused by name in `--sim-params`
   (`WorldParams.from_dict`), saying they went with the kinematic engine. Test first.
2. One robot folder: `robots.nxt-registered` (id `nxt-1`); `robots.nxt-mujoco` is removed and its
   users repointed. (Later answer: the file keeps no turn rate, the real brick's 1.5 stays, and the
   simulator path overrides it with MuJoCo's 1.85: commit 5.)
3. The decision is ADR-0039 (the repo has no `docs/history/0002-decisions.md` and no D-NNNN
   entries).

## What was built, in four commits

1. `nxt-web --sim` defaults to MuJoCo. Red first: `test_sim_mujoco.py` starts `--sim` with no
   `--engine` and asks for `mujoco`. The recorder, connector and navcore NXT tests that took the
   2D default judge the model's own track width (0.1599 m) and its coasting tracks.
2. The host kind `nxt-kinematic-sim` is gone (red first: `test_simhost.py`). `robots.nxt-mujoco`
   merged into `robots.nxt-registered`; `sim-nxt-mujoco` and `FP_ENGINE` folded into `sim-nxt` and
   `test-floor-plan-sim`; the navigator, prior-map, scene-map and floor-plan tests lose their
   kinematic leg.
3. The engine is deleted (red first: four checks in `test_sim_mujoco.py`). `nxt_lab/world.py`
   keeps `WorldParams`, `Box`, `load_scene` and `check_start` (what `MjWorld` asked the 2D `World`
   for); `World`, `ray_box_distance`, `--engine` and the kinematic test legs go. `test_sim.py` keeps
   the server smoke, the parameters and the FakeRobot interface check; its physics half was
   duplicated by `test_sim_mujoco.py`.
4. The guard, the SKIP rule in CI, the docs and ADR-0039 (below).

## The guard and the CI rule

- `scripts/check_boundaries.py` fails a live file that names `nxt-kinematic-sim`,
  `--engine kinematic`, `nxt-web ... --engine mujoco`, `nxt_lab.world.World`, a `World` import from
  `nxt_lab.world`, `robots.nxt-mujoco` or `nxt-mj-1`. A line marked `boundaries: allow-removed`
  passes (the refusal that names the old kind, the tests of that refusal). The history folders are
  not read. Self-test: `scripts/test_check_boundaries.py`.
- `ci.yml`, job `unit`: `make ci-fast` is run through `tee`, and a line starting `SKIP` fails the
  job. `test_sim.py`, which can now skip, prints its SKIP through the Makefile like the others.

## Recorded data

A run recorded on the kinematic engine keeps `simulator: {"engine": "kinematic"}`. No reader
branches on the value (runfile `store.py` passes it through; Mission Control's Facts show it as it
is); `test_nxt_facts_sim.py` keeps a `kinematic` status as the old-value case. Nothing was
rewritten (ADR-0034). `docs/wip/lego-v1/compare_engines.py` calls `--engine kinematic`, no longer
runs, and stays as the record of how `COMPARISON.md` was made.

## Not covered

- A real brick: the registered robot file names no turn rate, so a real NXT keeps the profile's 1.5
  (assumed, not measured, as before). The simulator's 1.85 comes from the profile's `sim` variant
  (Mission Control) and from `simhost.nxt.MUJOCO_FULL_TURN_RPS` (lego-connect); a test holds the two
  equal. A connector started by hand on the sim without `--full-turn-rps` would resolve 1.5.
- Docker: whether nxt-web's image carries MuJoCo was not checked; the image test runs `--fake`.
- Other worktrees and `~/.config/robotics-lab` files that may name the removed kind were not read.

## Measured

Machine load average was 8 to 20 throughout (shared with other agents), so the numbers are
indicative. Seconds, wall clock, each run under `scripts/sim-lock`.

| Test | Before (kinematic present) | After (MuJoCo only) |
| --- | --- | --- |
| `test_sim.py` | 4.4, 4.4 | 5, 6, 4 (HTTP smoke only; the physics half is below) |
| `test_sim_mujoco.py` | 8.7, 7.6, 8.8 | 7, 5, 5 (with the four new refusal checks) |
| `test_nxt_navigator_sim.py` | 50.3 kinematic + 40.7 MuJoCo = 91.0 | 40.1, then 39, 39, 39 |

The navigator test on MuJoCo was already faster than on the kinematic engine, so dropping the
engine took about 51 s out of that test. In CI the same test was 89 s for both engines (run
48612364232).

Flakiness, after the change, under that load: `test_nxt_navigator_sim.py` 4 of 4 passed and
`test_nxt_page.py` (the sim variant included) 4 of 4 passed (21 to 25 s each). One earlier
`test-control-page` run failed `test_one_origin_page` with `net::ERR_NETWORK_CHANGED` (the host's
network changed mid-run, a page test that starts no simulator); the rerun in the gate passed.

Odometry: the tests that judge the 0.1599 m track width, all passing, are `libs/legoconnect`
`test_nxt_sim.py` (the odometry's turn within 10 percent of the truth's), `libs/navcore`
`test_nxt_sim.py` (belief against truth, and the on-the-spot steering, which needed a quarter of
the turn rate because MuJoCo's tracks coast), `test_mj_odometry.py` (the geometry is the model's
and the belief follows the chassis), `test_recorder_sim.py` (the belief's heading is the truth's
to 0.1 rad) and `test_sim_mujoco.py`. `test_nxt_navigator_sim.py`, `test_floor_plan_sim.py`
and `test_prior_sim.py`/`test_scene_sim.py` hand the connector that width and judge by the truth.

Gates on the final tree, one at a time, each exit 0: lint (with check-boundaries), docs-lint,
docs-build, test-libs (269 s), test-lego (54 s), test-ev3 (15 s), test-control (231 s),
test-control-page (315 s), test-nxt-page (15 s), test-observatory (74 s), test-run-compat (263 s),
ci-fast (957 s, no `SKIP` line in its log).
