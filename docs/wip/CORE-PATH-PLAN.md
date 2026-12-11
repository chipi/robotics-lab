# The core path: the plan to make it true and keep it written down

**Status:** Draft, 2026-12-11, revised after the advisor's review (Fable 5.1, overseen by the
operator). Built: the repo's `AGENTS.md` and `CLAUDE.md` (workstream A). The rest is for building in
the order below; ADR-0040 goes to the advisor and then the operator before the fix.

## Why

The operator's model of the lab (AGENTS.md, "The core model"): a library of robots, each with its
profile; one or more simulators; Mission Control drives missions with a selected robot in a
selected simulator, or on the real robot; every run lands in the Observatory. Sessions keep
designing around it (the runner driving the LEGO robots itself, values reaching code around the
profile). Two surveys and a review on 2026-12-11 found why: the path was never finished end to
end, never written down as the rule, and nothing told a new session either.

## What was found

**The seam exists; it stops short.** Mission Control gives a goal, with an optional `start_pose`,
to the robot's `lab-nav-server` over the navigator API (`apps/mission-control/src/mission_control/core.py:380`,
`apps/mission-control/CONTRACT.md:134`). `lab-nav-server` is the runner's and may import `simhost`
(`scripts/check_boundaries.py:89`; `libs/runner/src/labrunner/navapi.py:47`), but it never calls
`simhost.reset`: it takes the start pose as the navigator's belief and leaves the simulated robot
where it is. RFC-0021 (`:67-70`) has the runner reset the host per goal; `lab-challenge` does,
`lab-nav-server` does not. `simhost.reset` takes the start only from the host file
(`libs/simhost/src/simhost/nxt.py:138`, `:213`).

**Nothing brings a simulated robot up for an operator.**

- NXT: only `apps/mission-control/tests/test_nxt_navigator_sim.py` gives it a goal, after writing its
  own installation and host files, resetting the simulator, starting `lab-nav-server` and building
  Mission Control in process (`:137-175`; one leg goes through the HTTP API, `:322-354`).
- EV3: `test_ev3_navigator_sim.py` drives the navigator client directly, no Mission Control (`:167`).
- `make sim-nxt` and `make sim-ev3` drive by hand, no navigator, no goal (`Makefile:419-425`).
- The duck: its goal path through Mission Control works (`apps/mission-control/tests/sim_duck.py`,
  `make sim-duck`, with the real navigator behind `lab-nav-server`); its bring-up is a manual
  sequence.
- `simhost`'s CLI is `show`, `init`, `reset`, `down` (`libs/simhost/src/simhost/cli.py:23-34`); `init`
  writes the duck's host file only.

**One simulated robot per machine.** The installation is per robot (`robots.<name>.navigator`,
`libs/runfile/src/runfile/installation.py:8`, `:133`) and `lab-nav-server` takes one `--robot`, but
the host file is one per machine (`ROBOTICS_LAB_HOST`, `libs/simhost/src/simhost/host.py:62-63`).

**The tests' bypass is allowed by the boundary check.** `TESTS_EXTRA["mission_control"]`
(`scripts/check_boundaries.py:103`) lets Mission Control's tests import `simhost`, `labrunner` and
`duck_lab`; that is how the stack-assembling tests came to exist.

**A truth-rule hole.** The EV3's `sim.truth` is served on the gate's port
(`libs/simhost/src/simhost/ev3.py:4`, `:53`), the port the navigator's connector uses, so
`lab-nav-server`'s count of truth connections cannot see a navigator reading it.

**The documentation has no linchpin.**

- No repo `AGENTS.md` or `CLAUDE.md` before this change; the invariants were scattered.
- `docs/architecture.md` describes two paths into a run (the runner's courses; Mission Control
  through `lab-nav-server`) without ruling on them; says "the operator starts `lab-gate` and
  `lab-nav-server`" (`:249`) and nothing on who starts the simulator; is undated; its "Not yet
  generic" says no navigator has driven the NXT or EV3 (`:314`), stale since RFC-0038 step 10
  (Built 2026-12-10); it omits RFC-0040 to 0045.
- `docs/adr/INVENTORY.md` stops at RFC-0040. ADR-0027 still lists the removed `nxt-kinematic-sim`
  (`:37-39`). RFC numbers 0026, 0027 and 0029 are missing, unexplained in `docs/rfc/README.md`.
- `docs/index.md:25` and `docs/wip/README.md:15` send a new session to `HANDOVER.md` (last changed
  2026-12-08); the 2026-12-11 handover is linked from nowhere.

## What ADR-0040 decides

Each earlier decision, what it protected, and what replaces it. Recommendations from the advisor's
review; the operator decides.

1. **Placement is the runner's, through the navigator API.** A goal with a `start_pose` given to a
   `lab-nav-server` whose host has a truth makes it reset the simulator at that pose (RFC-0028's
   `reset` grows a `start`). A kind that cannot place says so and the goal is refused
   (`cannot_place`), never run from the default start. Mission Control imports nothing new; the
   navigator still gets only the goal (ADR-0022); RFC-0021's "the runner resets per goal" becomes
   true for Mission Control's goals. Cost: a LEGO reset restarts the gate, so links drop and
   reconnect (as `apps/mission-control/tests/sim_nxt.py:162-164` already handles); the ADR accepts
   that or asks the kinds for a placement without a restart.
   Rejected: a separate simulator service (it duplicates `lab-nav-server`); Mission Control
   starting `simhost` (Mission Control would name hosts and kinds, against ADR-0027 decision 1); a
   simulator-only method on the robot's gate (against ADR-0027 decision 2, and it widens the
   truth-rule hole above).
2. **Two choices, a robot then an environment** (the operator, 2026-12-11), with one installation
   entry per robot and environment underneath (a robot file binds both today, `robots.py:668-684`).
   RFC-0036's placed start stays the real robot's meaning; in a simulator, decision 1 puts the robot
   there, and a placed goal is a clean run on a fresh simulator (the operator, 2026-12-11).
3. **One bring-up command per robot and environment**, the runner's: it reads the installation and that
   robot's host file and brings the simulator, the gate or connector and `lab-nav-server` up on the
   installation's addresses, and down again. It replaces "the operator starts `lab-gate` and
   `lab-nav-server`" (`architecture.md:249`).
4. **A host file per robot:** `robots.<name>.host` in the installation, so several simulated robots
   run on one machine. `ROBOTICS_LAB_HOST` stays as the default for one.
5. **The runner's batch courses stay** as the evaluator's path to the same navigator (a batch needs
   no operator app), but use the same bring-up and placement functions, not their own.
6. **The tests use the standard path.** `TESTS_EXTRA["mission_control"]` narrows to `runfile` and
   `observatory` once the LEGO and duck tests run through bring-up, Mission Control's API and the
   Observatory's API.
7. **No simulator-only method on a robot's gate port.** The EV3's `sim.truth` moves off it.
8. **What stays:** the truth rule; Mission Control never imports `simhost` or the runner.

## The workstreams, in order

### A. The agent entry point (done)

`AGENTS.md` (the core model as ground truth, the invariants with their checks, the known gaps,
where to look) and `CLAUDE.md` (imports it). Modelled on the homelab, flotilla, podcast and orrery
repos. **Validation:** `make docs-lint`.

### C1. The failing test, now

Revised 2026-12-11 for ADR-0040 decision 11 and amendment 1 (the host service) and ADR-0041's
names.

One test, `apps/mission-control/tests/test_core_path.py`, run by `make test-core-path ROBOT=<robot>
ENV=<environment>` under the simulator lock. It is parameterised by robot and environment: the NXT
on `mujoco`, the EV3 on `mujoco`, the duck on `pollen`. It is shaped like an operator's session,
each stage its own check:

1. **Inputs:**
   - What the test starts: a scratch installation that names the robot and the host service's
     address; the host service (`outpost-host serve`); Mission Control (`mission-control serve`);
     the Observatory (`observatory serve`). These are the processes an operator starts.
   - The test never starts a gate, a connector, a referee or a simulator, and never writes a host
     file.
   - It speaks only HTTP: the host service's API, Mission Control's API, the Observatory's API.
   - A check that the test module imports none of `outpost_host`, `outpost_runner`,
     `outpost_connect` or `duck`.
2. **Bring-up:** Mission Control lists the robot's environments from the host service. Asking for
   the environment brings it up (`POST /up`), and Mission Control reports it up.
3. **Placement:** a goal given through Mission Control's API with a `start_pose` that differs from
   the environment's spawn pose. The simulator's truth pose equals the goal's start before the
   robot moves.
   - The NXT: spawn `(0, 2.3, π/2)`, goal `start_pose` `(-0.4, 2.3, π/2)`, the first truth within
     0.05 m of `(-0.4, 2.3)`. Today it is 0.40 m off.
   - The duck: a `start_pose` away from the spawn pose is refused `cannot_place`. Today the run is
     `running`.
4. **The run:** listed by the Observatory's API, with a verdict.
5. **Down:** `POST /down`; the host service's `status` says the robot is down, and the lock is free.

The host service's HTTP API (decision 11 and amendment 1), on port 8050, loopback by default:

| Method | Path | Body | Answer |
| --- | --- | --- | --- |
| GET | `/environments` | | each robot and environment, whether up; an up one's addresses |
| POST | `/up` | `{robot, environment, scene?, profile_version?, referee?}` | at once, `{state: starting}`; poll `/status` |
| POST | `/down` | `{robot, force?}` | at once |
| POST | `/place` | `{robot, start?, scene?, force?}` | at once; poll `/status` |
| GET | `/status` | | per robot: `down`, `starting`, `up`, `placing`, `failed` with its reason; who holds the lock |

Committed failing. It fails first because there is no host service.

### B. ADR-0040 and `architecture.md` as the technical authority

- ADR-0040 as above; the advisor reviews it against the code, the operator accepts it.
- `docs/architecture.md` becomes the one map: a header with its date and "current as of" commit;
  a section "The core path" with an owner table (bring-up, selection, placement, the run to the
  Observatory; the ADR or RFC behind each row); a "Known gaps" list that AGENTS.md links instead of
  repeating; `:249` and `:308-331` brought up to date.
- **Validation:** `make docs-validate`.

### C2. The fix, all three robots

First the LEGO robots made one approach (ADR-0040 decision 10): one LEGO-on-MuJoCo host kind with
the gate program and model as parameters, one truth port off the gate for both, one Mission Control
adapter for a LEGO gate. Validated by the existing NXT and EV3 tests unchanged in outcome, before
the tests themselves move.

Then, in the macro plan's order:

- C3: the host service, with the lock in the library;
- C4: placement in the referee, through the host service;
- C5: Mission Control's environments from the host services;
- C6: the tests on the core path.

The installation absorbs the host file. The stack-assembling tests (`test_nxt_navigator_sim.py`,
`test_ev3_navigator_sim.py`, `sim_duck.py`'s own assembly) are replaced by C1's path or moved to
the runner's tests; `TESTS_EXTRA["mission_control"]` narrowed. The runner's courses switched to
the same bring-up and placement.

- **Validation:** C1 passes for the three entries; `make check-boundaries` with the narrowed table;
  `make test-control test-simhost-nxt test-lego-connector test-duck`; for each entry one goal
  given by hand from Mission Control's page and its run opened in the Observatory;
  `lab-challenge` on a few seeds before and after, same outcomes.

### E. Documentation, alongside

- `docs/index.md:25` and `docs/wip/README.md:15` point to the newest handover; `HANDOVER.md` marked
  as history.
- `docs/adr/INVENTORY.md` brought up to RFC-0045.
- ADR-0027's kind list marked against ADR-0039.
- The missing RFC numbers explained in `docs/rfc/README.md`.
- **Validation:** `make docs-validate`.

### F. Then RFC-0045 and RFC-0044

RFC-0045 (test runs) rewritten on the core path: every item a mission given to Mission Control for
a robot and environment, with its start placed by decision 1; `lab-pass` a client of Mission
Control's API and the bring-up command. Its uncommitted edits are superseded. Then RFC-0044's
reference pass.

## What the operator decides

- ADR-0040, after the advisor's review; decision 2 (the selection unit) in particular.

## Not covered

- The real robots on the core path (bring-up on the brick, placement by hand): named in ADR-0040,
  not built here.
- Whether Pollen's simulator can place the duck away from its dock: not checked; decision 1 refuses
  a goal it cannot place.
- A status-word sweep over every RFC: dropped; it prevents no drift.
