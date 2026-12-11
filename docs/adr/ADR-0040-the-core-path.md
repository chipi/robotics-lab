# ADR-0040 — The core path: a robot in an environment is brought up, placed and driven through Mission Control, and every run lands in the Observatory

**Status:** Accepted, 2026-12-11, by the operator, after two reviews by the advisor (Fable 5.1).
An architecture ADR. Nothing is built.
**Date:** 2026-12-11
**Context documents:** the repo root's `AGENTS.md` (the core model),
[the plan](../wip/CORE-PATH-PLAN.md) (the surveys and the review behind this),
[RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md) (the simulator host and the payload),
[RFC-0028](../rfc/RFC-0028-host-kind-contract.md) (the host kind contract),
[RFC-0036](../rfc/RFC-0036-multi-robot.md) (more than one robot in Mission Control),
[ADR-0022](ADR-0022-the-truth-rule.md) (the truth rule),
[ADR-0027](ADR-0027-simulator-first.md) (simulator first)

## Context

The operator's model of the lab: a library of robots, each with its profile; one or more
simulators; Mission Control drives missions with a selected robot in a selected simulator, or on the
real robot; every run lands in the Observatory. The path exists in pieces and stops short:

- Mission Control gives a goal, with an optional `start_pose`, to the robot's `lab-nav-server` over
  the navigator API. `lab-nav-server` (the runner's) may import `simhost` but never resets the
  simulator: the start pose becomes the navigator's belief while the simulated robot stays at the
  host file's `start` (`libs/runner/src/labrunner/navapi.py:332-388`;
  `libs/simhost/src/simhost/nxt.py:138`, `:213`).
- Nothing brings a simulated robot up for an operator. The NXT's and EV3's goals run only in tests
  that assemble the stack (`apps/mission-control/tests/test_nxt_navigator_sim.py:137-175`); the
  duck's goal path works (`apps/mission-control/tests/sim_duck.py`) but its bring-up is manual;
  `docs/architecture.md:249` has the operator start `lab-gate` and `lab-nav-server` by hand.
- The host file is one per machine (`libs/simhost/src/simhost/host.py:62-63`).
- Mission Control's tests may import `simhost`, `labrunner` and `duck_lab`
  (`scripts/check_boundaries.py:103`), which is how the stack-assembling tests came to exist.
- The EV3's `sim.truth` is served on the gate's port (`libs/simhost/src/simhost/ev3.py:4`, `:53`),
  which the navigator's connector uses: `lab-nav-server`'s count of truth connections cannot see a
  navigator reading it.

Sessions kept designing around these gaps (a runner driving the LEGO robots itself) because no
document named the path as the rule.

## Decision

1. **The core path is the one way a robot runs.** A robot in an environment is brought up (2),
   Mission Control gives it a mission (or the runner's pass gives it a goal over the same navigator
   API, RFC-0045; the operator, 2026-12-11), the robot's `lab-nav-server` places it (3) and runs the
   navigator, and the run lands in the Observatory. Operators, tests, test runs (RFC-0045), the
   Workshop's benches and agents use it. A gap in it is fixed in it.
2. **One bring-up command per robot and environment** (amended by 11: the host service's `up`
   and `down`, under the library's lock), the runner's: `lab-up <robot> --env <environment>` and
   `lab-down <robot>` (`libs/runner`, whose boundary allows `simhost`, and whose entry points both
   programs it starts are). It runs under `scripts/sim-lock` and starts, in order:
   - **NXT, EV3:** `simhost.reset` (nxt-web or the EV3 gate, then `lego-connect`), then
     `lab-nav-server` on `robots.<robot>.navigator`. No `lab-gate`: the brick's gate is the robot's
     (`libs/simhost/src/simhost/kinds.py:48-52`).
   - **Duck:** `simhost.reset` (the simulator, mapd), `lab-gate` on `robots.<robot>.gate`, then
     `lab-nav-server`.

   The gate's address has one source, the installation (`robots.<robot>.connections`); `lab-up`
   refuses a host file whose gate address differs (today it is written in both,
   `libs/simhost/src/simhost/host.py:21-22`, `:42`; `libs/runfile/src/runfile/installation.py:12-14`).
   `simhost` keeps the simulator's pid files; `lab-up` keeps its own two (`lab-gate`,
   `lab-nav-server`) under the installation's state folder; `lab-down` stops those and calls
   `simhost.down`. Mission Control itself is started as today.
3. **Placement is the runner's, through the navigator API, and asynchronous.** No call on the core
   path blocks longer than Mission Control's call timeout (`CALL_TIMEOUT_S`, 5 s,
   `apps/mission-control/src/mission_control/duck.py:36`); a reset takes 15 to 60 s
   (`libs/simhost/src/simhost/nxt.py:27`, `ev3.py:25`) and a navigator start up to 60 s
   (`libs/runner/src/labrunner/navapi.py:70`). So:
   - `lab-nav-server` gains `runner.place {start_pose}`, answered at once, and a
     `placement {state: placing | placed | failed | by_hand, pose, reason}` in `runner.status`.
   - Placing stops the navigator process, resets the simulator at the pose
     (`simhost.reset(host, scene=None, start=None)`), starts the navigator again and checks its
     `hello`. While it places, the navigator API's methods answer `{error: placing}`, not "the
     navigator API died". (`NavRunner` gains `_start_navigator` and `_stop_navigator`; the goal's
     watch, its truth sampler and the camera server are per goal or reconnect, `navapi.py:110`,
     `:121`, `:371`.)
   - Mission Control's client places, polls `runner.status`, then sends `goal.start` from its step
     loop while the run is `queued` (the row is inserted `queued`, `core.py:659-662`); `goal.start`
     keeps its shape.
   - A kind that can place takes `start`: both LEGO kinds restart at a pose already, today only the
     host file's (`nxt.py:138`, `:204-216`; `ev3.py:98`, `:104-110`), so the kind places a copy of the
     host with the given start. **The duck's simulator cannot place:** its body server fixes the
     trunk at the duck's spawn pose and has no placement operation
     (`pollen/microduck_rl/src/mjlab_microduck/sim/body_server.py:300-303`, `:489-514`). A duck goal
     with a `start_pose` other than the dock's is refused `cannot_place`; a duck reset would also
     restart `lab-gate`, whose one upstream connection it ends (`labrunner/gate.py:12`).
   - **A placed goal is a clean run** (the operator, 2026-12-11): a fresh simulator process at the
     start, no physics, contact or drift state left from the run before. A goal with no
     `start_pose` continues where the robot stands (several goals in a row); the choice is per
     mission, not a setting.
   - A host with no truth (a real robot) answers `placement: {state: "by_hand"}`: `start_pose` keeps
     RFC-0036's meaning, the operator placed it there. Mission Control never knows the kind.
   - With placement, `start_pose` equals the truth at the start: the navigator learns no more than
     the operator's word tells it on a real robot.
   - **The frame:** `start_pose` is in the site frame (`apps/mission-control/src/mission_control/goals.py:87-95`);
     for a simulated entry the site frame is the scene's, by the identity anchor the runner already
     assumes (`libs/runner/src/labrunner/scenemode.py:15`, `navapi.py:329`). The reset takes the pose
     as scene coordinates. Invariant: a simulated entry's dock is set from a placed start, never from
     the robot's own pose (`core.py:684-686` allows `robot_pose`), or its site frame parts from the
     scene's.
4. **Two choices: a robot, then an environment** (the operator, 2026-12-11; amended by 11:
   Mission Control asks the host service for an `up`, it does not only offer what is up). Mission
   Control's page and API choose a robot from the library, then one of its environments: a
   simulator its registration supports (MuJoCo for the LEGO robots, Pollen's for the duck, later
   others) or `real`. Underneath, the installation keeps one entry per robot and environment, with
   its host file and addresses; today's robot files, whose adapter type binds the environment
   (`apps/mission-control/src/mission_control/robots.py:668-684`), become those entries. Mission
   Control shows which environments are up (brought up by `lab-up`) and offers only those; it never
   starts one itself (9).
5. **A host file per robot** (amended by 11: an installation entry per robot and environment,
   and the lock in the library): `robots.<robot>.host` in the installation, read by `lab-up`, the
   runner's courses and `lab-nav-server`; `ROBOTICS_LAB_HOST` stays the default for a machine with
   one. Several robot entries are configured on one machine; **one simulator is up at a time** while
   `scripts/sim-lock` is one lock per machine (`scripts/sim-lock:1-8`). Two ducks cannot share a
   machine yet in any case: `simhost` passes the simulator no state folder or port of its own
   (`libs/simhost/src/simhost/simulator.py:45-50`, against `scripts/duck-sim:41`, `:43`).
6. **The runner's batch courses stay** (`lab-challenge` and the others: a batch needs no operator
   app), on the same bring-up and placement, not their own resets (amended by 11: through the
   host service's `up` and `place`).
7. **Tests use the core path** (amended by 11: through the host service, not `lab-up`). Mission
   Control's tests reach a simulated robot through `lab-up`,
   Mission Control's HTTP API and the Observatory's API; `TESTS_EXTRA["mission_control"]` narrows to
   `{runfile, observatory}` once they do. The runner's own tests keep `simhost`.
8. **No simulator-only method in a robot's gate program** (ADR-0027 decision 2). The EV3 gate
   carries `sim.truth` and `sim.geometry` (`apps/ev3-gate/ev3_gate.py:24`, `:60`); both move to a
   port of their own, as the NXT's truth is on nxt-web's HTTP port, not its gate. The navigator
   cannot read them today (`lego-connect` relays only the gate's own methods,
   `libs/legoconnect/src/legoconnect/connector.py:30`, and a direct connection would be counted by
   `truth_connections`, `libs/runner/src/labrunner/remote.py:155-160`); the EV3's navigator test
   gains that count, which it does not check today.
9. **What stays:** the truth rule (ADR-0022: the navigator gets only the goal and the robot's
   sockets); Mission Control never imports `simhost` or `labrunner` (`scripts/check_boundaries.py:91`);
   a simulator is a host kind (ADR-0027).
10. **The LEGO robots share one approach; only the gate program differs** (the operator,
    2026-12-11). Each simulator keeps its robot's real gate program, with MuJoCo in place of the
    brick, so the simulation runs the same lease, deadman and stop rules the robot does: the NXT's
    gate is nxt-web on the PC (the NXT brick cannot run it), the EV3's is `ev3_gate.py` on the
    brick (ev3dev runs it). Already shared: the MuJoCo world (`nxt_lab.mj_world.MjWorld`, which
    `apps/ev3-gate/ev3_sim_mujoco.py:26` imports), `lego-connect`, the gate protocol, the navigator.
    Made one:
    - **one host kind**, LEGO on MuJoCo, with the gate program and the robot's model as parameters,
      in place of `nxt-mujoco-sim` and `ev3-mujoco-sim` (`libs/simhost/src/simhost/nxt.py`, `ev3.py`:
      the same restart, wait for the start pose, then `lego-connect`);
    - **one truth port** of the same shape for both, off the gate (with 8), in place of nxt-web's
      HTTP truth and the EV3 gate's `sim.truth`;
    - **one Mission Control adapter** for a LEGO gate, configured by what the gate reports, in place
      of `nxt.py` and `ev3.py` (`ev3.py` is already the NXT adapter on another socket);
      nxt-web's own page and recording stay the NXT's, because they are the real NXT's;
    - **one test**, run per robot and environment (7).

    A third LEGO robot (the Track3r, the Spike3r) is then a profile, a model and a choice of gate
    program, not new code.
11. **The host service: one per machine, and Mission Control asks it** (the operator,
    2026-12-11). This amends 2, 4 and 5 and reverses the first alternative below.
    - **What it is:** `simhost` becomes a service (`outpost-host serve`, ADR-0041), not a new
      component. It already starts the simulators and the gate programs, keeps their pid files and
      knows the robot's sockets.
    - **Its API:**
      - `environments`: robots and their environments on this machine, which are up, and for each
        up entry the gate's and the referee's addresses as the caller can reach them;
      - `up {robot, environment}`: answered at once, then polled;
      - `down {robot}`;
      - `status`: up, starting, failed and why, and who holds the lock;
      - `place {robot, start}`: restart the simulator at a start pose. It does not restart the
        referee that asked for it. For the LEGO robots the simulator runs inside the gate's
        process, so the gate and the connector restart with it.
    - **`down` and `place` refuse while the robot's referee has a goal running,** unless `force` is
      given.
    - **Reach and authentication** (the operator, 2026-12-11):
      - The host service binds loopback by default, as the referee and the EV3 gate do today
        (`libs/runner/src/labrunner/navapi.py:480`, `apps/ev3-gate/ev3_gate.py:11-12`), because they
        have no login.
      - When it is bound beyond loopback, so that Mission Control on another machine can reach
        it, `up`, `down` and `place` need a shared token (`OUTPOST_HOST_TOKEN`).
      - `environments` and `status` stay open, as Mission Control's STOP is.
      - The gate and the referee it starts follow the same rule.
    - **Mission Control's list of host services** is in the installation (`runfile.installation`,
      inside Mission Control's import boundary).
    - **The lock stays in the library:** `outpost_host` takes the per-machine lock in its reset and
      down, and the service is one holder of it. So the runner's tests, which call the library
      (7), stay serialised against the service. Only the wrapper `scripts/sim-lock` is retired.
    - **It starts the gate program and the referee as programs, not imports,** so it does not
      depend on the runner. It reads the installation, which adds `runfile` to its import table.
    - **What it replaces in 2:** `lab-up` and `lab-down` become the host service's `up` and `down`.
      The command line calls the same service.
    - **What it replaces in 4:** Mission Control lists the environments from its configured host
      services and asks for an `up` when the chosen one is not up. It still never names a
      simulator: it calls a URL, as it calls the referee and the Observatory.
    - **What it replaces in 5:** the host file per robot becomes the installation's entry per robot
      and environment (ADR-0041 decision 9).
    - **Placement (3) is split:** the referee still owns `runner.place` and its placement state.
      Placing, it asks the host service to restart the simulator at the start, instead of calling
      `simhost.reset` itself.
    - **Why the alternative is now chosen:** it was rejected as "a second process that duplicates
      `lab-nav-server`". It does not: the referee sits in front of one navigator for one run; the
      host service owns a machine's simulators and processes, which nothing owned (the gap this ADR
      exists for). It also lets the simulator sit on another machine.
    - **Real robots:** the host service on the machine beside a real robot brings up its gate
      program (nxt-web against the brick) and the referee. Placement answers `by_hand` (3).

### Amendment 1 (proposed, 2026-12-11, for the operator)

The advisor's review of RFC-0045 found that decision 11's API cannot carry a test run or the
runner's challenge course without a host file:

- the scene is a flag fixed when the referee starts (`libs/runner/src/labrunner/navapi.py:490`);
- the course builds each seed's world and resets on it (`libs/runner/src/labrunner/challenge.py:64-74`);
- the course reads the truth from a host file (`challenge.py:81-82`, `:99`).

The proposed API changes:

- `up {robot, environment, scene?, profile_version?, referee?}`:
  - `scene` is sent by content, as the canonical scene JSON, and the service writes the world file;
  - `profile_version` selects a stored profile version, not a value (rule 1);
  - `referee: false` brings up the simulator, the gate and the connector without a referee, for
    the challenge course, which is its own referee (6). This avoids two navigators on one gate.
- `place {robot, start?, scene?}`: a simulator that cannot place (the duck) takes a scene with no
  start, as the course's re-framed scene (`libs/runner/src/labrunner/challenges.py:760-775`).
- `environments` also gives each up entry's truth address. The course reads the truth there with
  the library's readers.

## Consequences

### Positive

- An operator, a test and a test run drive a simulated robot the same way, so a test that passes
  proves the operator's path.
- RFC-0021's "the runner resets the host per goal" holds for Mission Control's goals too.
- Several robot entries on one machine, brought up one at a time.

### Negative

- A placed goal restarts the simulator and the navigator: 15 to 60 s before the run leaves
  `queued`. The gate's link and the navigator's lease drop with it; Mission Control's adapters
  reconnect (`apps/mission-control/src/mission_control/nxt.py:345-352`, `duck.py:272-280`).
- The duck cannot be placed: its goals start at the dock until Pollen's body server can place the
  trunk (a patch to Pollen's simulator, its own decision). Re-framing the scene so the start is its
  origin (RFC-0028 open question 3, `challenges.py`) was not chosen: it moves the site frame.
- The NXT's and EV3's navigator tests and `sim_duck.py` are rewritten on the host service (11).

### Neutral

- The real robots: the host service beside a real robot brings up its gate program (where the gate
  is not on the robot itself) and the referee (11); placement is the operator's hand. Built when a
  real robot runs.
- Another simulator (Gazebo, for one) is one more host kind: bring-up, reset at a start, down, its
  truth on its own port, the robot's sockets. Gazebo can set a pose without a restart, so its kind
  may place faster. Its connector (Gazebo's topics to the gate and depth sockets, as `lego-connect`
  does for the bricks) is the work; Mission Control, `lab-nav-server`, the navigator and the
  Observatory do not change.

## Alternatives considered

- **A simulator service with its own API that Mission Control calls:** first rejected as a second
  process duplicating `lab-nav-server`; chosen on 2026-12-11 as the host service (11), which
  owns a machine's processes, not a run.
- **Mission Control starting `simhost` as a separate process:** Mission Control would name hosts and
  kinds, against ADR-0027 decision 1 ("Mission Control the same for every kind").
- **A simulator-only placement method on the robot's gate:** against ADR-0027 decision 2, and it
  widens the truth-rule hole the EV3's `sim.truth` already is.
- **One combined choice, a robot entry ("the NXT in MuJoCo"):** simpler, as robot files are today;
  the operator prefers a robot and an environment chosen apart, and the entries stay underneath.

## Open for the operator

Decided by the operator on 2026-12-11: two choices, robot then environment (4); a placed goal
restarts the simulator, a clean run (3); the duck's goals start at its dock until Pollen's simulator
can place it (3).

Also decided on 2026-12-11:

- the LEGO robots on one approach (10);
- Mission Control asks a host service per machine for environments and bring-up (11);
- the host service is local-only by default, and needs a token for `up`, `down` and `place` when
  reachable from the network (11). The tailnet as the only protection, and same-machine-only, were
  not chosen.

Still open:

1. The restart's real cost: 15 to 60 s is read from the code's timeouts, not measured.

The names in decisions 1 to 10 are today's (`lab-nav-server`, `lab-up`, `simhost`); ADR-0041 maps
them to the new ones. "A simulator is a host kind" (9, ADR-0027) is, in ADR-0041's words, "a
simulator is an adapter of the host".

## Not checked

Whether nxt-web and the EV3 gate can serve a second port as written in 8; the NXT's dead reckoning
after a placement; Mission Control's step loop for a `queued` run that has not called the
navigator yet. Nothing was run.
