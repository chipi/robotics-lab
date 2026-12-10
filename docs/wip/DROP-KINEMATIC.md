# Drop the NXT's kinematic simulator: plan

Status: PLAN, nothing built. Decision (operator, 2026-12-10): delete the kinematic engine, run every simulated LEGO
run on MuJoCo, rewire everything that used it. Searched with `rg` scoped to apps, libs, scripts, Makefile, .github, docs, robots.

## 1. Code

**nxt_lab/world.py (209 lines) splits.**
- Stays (renamed content, same module so imports of `nxt_lab.world` in mj_world.py:19, mj_scene, tests keep working): `WorldParams`
  (:16-62), `Box` (:65-83), `load_scene` (:103-111), and a small start-pose check.
- Start-pose check: `MjWorld` builds a whole 2D `World` only to ask whether a start is free (mj_world.py:41, :116, :119). That
  needs `World._free` (:167) and the blockers filter (:136-137). It becomes a function `start_is_free(boxes, bounds, params, pose)`
  raising the same ValueError text (:159-160, tests assert it).
- Deleted: `World` (:114-209: `step`, `range_cm`, `engine = "kinematic"`, `reset`, `pose`), `ray_box_distance` (:86-100), `_wrap`.
- `WorldParams` fields that do not apply to MuJoCo (mj_world.py docstring :6-9): `turn_rad_s`, `turn_slip`, and the method
  `track_geometry` (:50-56, MjWorld has its own at mj_world.py:74). Proposal: delete them, so an old `--sim-params` file naming them is
  refused ("unknown world parameter") instead of silently ignored. Open question for the operator (a silent ignore is the alternative).
  `body_height_m` stays (the start check uses it).
- The "World interface" is duck-typed: SimRobot (robot.py:446-533) calls `pose, step, range_cm, reset, params.step_s,
  track_geometry, scene_id, tacho_deg`. `from nxt_lab.world import World` in robot.py:17 and web.py:33 goes; `world=` is typed `MjWorld`.
  robot.py:444 `link_detail = "kinematic simulator"` and the `getattr(..., "kinematic")` defaults (robot.py:452, web.py:238,
  recorder.py:210) become plain `mujoco`.

**`nxt-web --sim` today.** `--engine {kinematic,mujoco}`, default kinematic (web.py:552-554); `--engine` without `--sim` refused
(:568); mujoco branch imports MjWorld, FileNotFoundError becomes a parser error (:583-593). After: `--engine` removed (an old
caller gets argparse exit 2; only simhost passes it, nxt.py:148). `--sim` always builds MjWorld; the "needs mujoco / needs meshes"
parser errors stay, worded without `--engine`. Status still reports `simulator.engine = "mujoco"` (web.py:238) so readers and Facts
are unchanged.

**simhost.** `ENGINES` (nxt.py:27) and `engine_of` (:32) go; `build_command` (:146-148) drops `--engine`. `KINDS["nxt-kinematic-sim"]`
(kinds.py:49-50) is deleted; `nxt-mujoco-sim` (kinds.py:52, today a `dataclasses.replace` of the kinematic Kind) becomes the base
Kind. Default NXT kind = `nxt-mujoco-sim` (same naming as `ev3-mujoco-sim`; no rename, so no host-file churn for the MuJoCo kind). A
host file naming `nxt-kinematic-sim` fails with "unknown kind". `has_mujoco` (nxt.py:36-47) check applies to every NXT host.
host.py:14-28, 124 docstrings are rewritten. `Kind.engine` (kinds.py:32) stays: the EV3 and NXT both set it.

**Mission Control robot folders.** `robots.nxt-registered/nxt-1.json` differs from `robots.nxt-mujoco/nxt-mj-1.json` only in id,
label and `full_turn_rps: 1.85` (the MuJoCo robot's turn rate; the registered one defaults to 1.5, nxt.py:255). Every sim use of
`nxt-registered` (look_shots.py:62/746, test_nxt_page.py, test_nxt_facts_sim.py) would drive MuJoCo with the kinematic turn rate.
Not established: whether `nxt-registered` also stands for the real brick. Decision needed: fold `robots.nxt-mujoco` into it (and
set `full_turn_rps`) or keep both. Plan assumes: keep `nxt-mujoco` as the sim robot, `nxt-registered` stays the real/pointer
robot, and every sim test points at `nxt-mujoco`.

## 2. Tests and targets

Delete with the engine (they test kinematic physics only):
- nxt-web/tests/test_sim.py :54-225 (World physics: ray cone, wall contact, slip, step, params). Its SimRobot half (deadman,
  obstacle stop at 15 cm, STOP, inverted ports, :140-225) is rewired to `MjWorld` (clock injected, no sleep), and the
  `--sim` HTTP smoke (:228-300) keeps, minus its engine assumptions. The file merges into test_sim_mujoco.py where they overlap; I will
  diff the two before deleting anything.
- test_mj_world.py:75 (`cls=World` comparison), test_mj_odometry.py:80-90 (kinematic vs MuJoCo geometry): the kinematic halves go.
- Rewire (kinematic -> MuJoCo, or the test is engine-parametrised and loses its kinematic loop): test_recorder_sim.py:88 (expects
  `{"engine": "kinematic"}`) and :122-127 (`World.from_scene`), test_mj_ev3_base.py/test_mj_scene.py/test_sim_mujoco.py (imports
  only), mission-control test_nxt_navigator_sim.py (:65-75, `--engine`, GEOMETRY table), test_floor_plan_sim.py (:56-64, 136),
  test_nxt_facts_sim.py (keeps its `kinematic` status fixture ONLY as the old-run reader case, see 4), sim_nxt.py (:50-60),
  test_nxt_page.py (already needs meshes, SKIPs without, :55/72), legoconnect test_nxt_sim.py, navcore test_nxt_sim.py,
  test_prior_sim.py :183-185, test_scene_sim.py (the two prove("kinematic") calls go; prove("mujoco") stays), simhost test_nxt_connector.py:122-128,
  test_simhost.py :299-340, :715, runner test_navapi_notruth.py:287, test_no_navigator.py:41, test_profile_source.py:294-305,
  test_third_kind.py:380 (the kinds list changes).
- Odometry constants: the legoconnect/navcore/connector tests use the kinematic geometry (0.0382 m sprocket, 0.4 m track,
  `D = 0.3/(100*9.0)*360/pi`). MuJoCo's measured track width is 0.1599 (test_nxt_navigator_sim.py:69). Each test that judges
  odometry must take that width; tests that only check plumbing need no change. Not yet established which of the six judge it.
- Tests that run WITHOUT meshes today and would then need them: test_sim.py, test_recorder_sim.py (it also runs in `make test-unit`
  without any skip), legoconnect test_nxt_sim.py, navcore test_nxt_sim.py, test_prior_sim.py/test_scene_sim.py (their kinematic leg),
  test_nxt_connector.py (kinematic leg), sim_nxt.py default, test_floor_plan_sim.py and test_nxt_navigator_sim.py default. Each must
  FAIL, not SKIP, without meshes in CI (below).
- Makefile (line numbers at origin/main 53071152): `test-floor-plan-sim` (:158-159) drops `FP_ENGINE`; `sim-nxt` (:420-421) runs
  `--kind nxt-mujoco-sim`; `sim-nxt-mujoco` (:424-425) is deleted (one target left); help text of `test-unit` (:199-243) keeps its
  list minus nothing, `test-control` (:147), `test-lego-connector` (:258), `test-simhost-nxt` (:268), `nxt-sync` (:69-71, already
  `--extra mujoco`) edit their wording. `make video ENGINE=mujoco` (:508) is the Observatory's render engine: unrelated, untouched.
- scripts/look_shots.py:62, 407, 746: starts `nxt-web --sim` without `--engine`; the screenshots now show MuJoCo; no code change
  beyond the robot folder above.

## 3. CI

Both jobs that start `nxt-web --sim` already build the meshes: `unit` (ci.yml:49-50, step 12 s on the run below) and `pages`
(:77-78, 11 s). `compat` and `images` do not run `--sim` (`images` runs `nxt-web --fake`, Makefile:297). No new job and no new
mesh step. The meshes are cached on the LDraw hash (ci.yml:43-48, 69-76). What changes: `pages` greps `^SKIP test_nxt_page` (ci.yml:99-100); `unit` has
no such guard, and the `ci-fast` tests print SKIP and exit 0 without meshes. Add the same guard to the `unit` step: make
every sim test fail (not SKIP) when `CI` is set. Also `ldraw-fetch` is a network fetch from ldraw.org on a cache miss (unchanged risk).

Cost, from run 48612364232 (main 53071152, success; unit 17m35s, `make ci-fast` 16m50s): test_sim.py (kinematic) 4.5 s, test_sim_mujoco.py
6.2 s, test_mj_* 2-4 s each; test_nxt_navigator_sim.py 89 s for BOTH engines, test_prior_sim and test_scene_sim 6 s each for both; legoconnect
test_nxt_sim 10 s. Removal drops one engine leg from the dual-engine tests, so the net CI change is a saving. Per-engine split inside
the 89 s is unmeasured (the log has one PASS line per test).

## 4. Recorded data and readers

A run recorded on the kinematic engine carries `simulator: {"engine": "kinematic"}` in its run record (adapters/nxt.py:143-153,
passed through by runfile store.py:92 as an opaque dict; Mission Control Facts show it, mission_control/nxt.py:450-453). The
engine name is never validated by a reader: no reader branches on it. So after the removal old runs open as before and show
"kinematic"; the value is just never written again. ADR-0034: no rewrite. Changes: the docstring at adapters/nxt.py:148 says
"kinematic" is historical; test_nxt_facts_sim.py keeps its `kinematic` fixture as the "an old run's value is shown, not rejected"
case. `robots/nxt-shooterbot/profile.json` lines 120, 128 describe both engines: rewritten to MuJoCo only (the profile is live, not
history; its `measured` notes at :65 and :104 say "assumed", unaffected). I did not read ~/.config/robotics-lab/*.

## 5. Speed

From the CI log above: per-test times are in section 3. A clean local comparison is not in the logs, so the cheap measurement,
named and NOT run: `time` of `apps/nxt-web/.venv/bin/python apps/nxt-web/tests/test_sim.py` (kinematic) against `.../test_sim_mujoco.py`,
three runs each on a machine with the meshes built. The page and navigator tests are real-time bound, so MuJoCo (real time, 0.02 s
step) should cost the same wall time; unproven.

## 6. Guard against it coming back

scripts/check_boundaries.py gets a second text rule beside step 8's `REMOVED` (:139-145, scanner :241-275, history dirs excluded
:147-148): live text files may not contain `nxt-kinematic-sim`, `--engine kinematic`, `engine = "kinematic"`, or
`from nxt_lab.world import ... World\b`. Allowed: the `kinematic` string in the old-run reader case (test_nxt_facts_sim.py and
adapters/nxt.py docstring), via a one-line exemption list. A case in scripts/test_check_boundaries.py first (red), then the rule. Runs in `make lint`.

## 7. Docs

Live: docs/architecture.md:319 (names `nxt-kinematic-sim`), apps/nxt-web/README.md:45-66, apps/mission-control/CONTRACT.md:50,
nxt-web pyproject comment :12, simhost docstrings, Makefile help, the robot profile. Untouched (history): docs/adr, rfc, prd, wip,
history (docs/adr/inventory/* and ADR-0027 named in the search are adr). Decision record: there is NO `docs/history/0002-decisions.md`
and no D-NNNN entry anywhere in the repo (`docs/history` holds 0001-genesis.md and a README that says "one file per arc"). So the
dropped RFC-0037 aim is recorded as a new ADR-0039 ("The NXT is simulated on MuJoCo only"), indexed in docs/adr/README.md and docs/adr/INVENTORY.md; it links RFC-0037's
quote and COMPARISON.md, which stays as the last comparison ever made. Alternative if the operator prefers: a new docs/history/0002-decisions.md,
but that creates the D-NNNN scheme. `docs/wip/lego-v1/compare_engines.py` calls `--engine kinematic` and will stop running; it is wip and
stays as the record of how COMPARISON.md was made, with the ADR saying so.

## 8. Commits, each green

1. nxt-web: `--sim` defaults to MuJoCo (the kinematic still selectable); test-first: a test that `nxt-web --sim` says `simulator.engine
   == "mujoco"` without flags (red). Rewire every consumer to MuJoCo explicitly (geometry constants, robot folder, kinds). Gate:
   `make test-unit test-lego-connector test-simhost-nxt test-lego test-control test-nxt-page`.
2. simhost: remove `nxt-kinematic-sim`; test-first: test_simhost asserts the kind is unknown (red). Makefile `sim-nxt`, FP_ENGINE, runner tests, look_shots. Gate: `make test-libs test-simhost-nxt test-control test-floor-plan-sim`.
3. nxt-web: delete the engine (world.py cut, `--engine`, kinematic tests); test-first: `--engine` is refused (red). Gate: `make test-unit test-lego test-lego-connector test-ev3` (ev3 imports nxt_lab.world).
4. Guard rule + self-test, then the docs and ADR-0039; gate `make lint docs-preflight`.
Then `make ci-fast`, rebase, push, watch with ci-watch.

## 9. Risks

- Page and navigator tests: MuJoCo runs real time and builds a model per start (a few seconds); flakier under CI load
  than pure-Python 2D. Mitigation: keep the existing sim-lock and timeouts; watch two consecutive CI runs.
- By-hand workflow: `make sim-nxt`, `nxt-web --sim`, look_shots now need meshes (`make ldraw-fetch robots-lego`) and nxt-web's mujoco extra; a fresh checkout
  without them gets the parser error, not a sim. The Pi never installs mujoco: `--sim` is workstation-only, as before for `--engine mujoco`.
- Test hardware (`test-hardware`, hw_*.py): untouched; none starts `--sim`.
- Overlap: ev3-nopath currently diffs only Makefile (one line), RFC-0038, docs/wip/EV3-NOPATH.md, navcore capture tests and robots/ev3-base/profile.json
  (not yet navigator.py or capture.py on that branch). My navcore touch is only tests test_{nxt,prior,scene}_sim.py; mission-control
  test_nxt_navigator_sim.py is shared in effect, since their validation runs it: land commit 1/2 before or after, rebase, never in parallel edits of that file.

## Not established

Which odometry-judging tests need the 0.1599 m width; whether `robots.nxt-registered` is also the real robot; whether anything
outside the scoped search (Dockerfiles in other projects, ~/.config files, other worktrees) starts `nxt-kinematic-sim`; the per-engine
split of the 89 s navigator test; whether MuJoCo-timed tests are flakier (no repeated-run data).
