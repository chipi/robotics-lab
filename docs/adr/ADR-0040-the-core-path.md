# ADR-0040 — The core path: a robot entry is brought up, placed and driven through Mission Control, and every run lands in the Observatory

**Status:** Proposed, 2026-12-11, for the advisor's review (Fable 5.1) and the operator's decision.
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

1. **The core path is the one way a robot runs.** A robot entry is brought up (2), Mission Control
   gives it a mission, the robot's `lab-nav-server` places it (3) and runs the navigator, and the run
   lands in the Observatory. Operators, tests, test runs (RFC-0045), the Workshop's benches and
   agents use it. A gap in it is fixed in it.
2. **One bring-up command per robot entry**, the runner's: `lab-up <robot>` and `lab-down <robot>`
   (`libs/runner`). It reads the installation (`robots.<robot>`: host file, gate, navigator
   address, data folder), resets the simulator through `simhost` (which starts the simulator and,
   for the LEGO robots, the connector), starts the gate where the robot has one (the duck's
   `lab-gate`), and starts `lab-nav-server` on the installation's navigator address. `lab-down`
   stops what `lab-up` started, by its pid files. Mission Control itself is started as today.
3. **Placement is the runner's, through the navigator API.** A `goal.start` with a `start_pose`, on
   a `lab-nav-server` whose host has a truth, stops the navigator process, resets the simulator at
   that pose, starts the navigator again and then starts the goal. `simhost.reset(host, scene=None,
   start=None)`: a kind that can place takes `start` (both LEGO kinds restart at a given pose
   today); a kind that cannot answers so, and the goal is refused with `cannot_place`, never run from
   another start. A goal with no `start_pose` runs where the robot stands. On a real robot,
   `start_pose` keeps RFC-0036's meaning: the operator placed it there.
4. **A robot entry is the selection unit:** one robot in one environment ("the NXT in MuJoCo",
   "the NXT on its brick", "the duck in Pollen's simulator"), today a robot file whose adapter type
   binds the environment (`apps/mission-control/src/mission_control/robots.py:668-684`). A second
   simulator for a robot is another entry. Mission Control has no simulator selector at mission
   time.
5. **A host file per robot:** `robots.<robot>.host` in the installation, read by `lab-up`, the
   runner's courses and `lab-nav-server`; `ROBOTICS_LAB_HOST` stays the default for a machine with
   one. Several simulated robots run on one machine, each on its own addresses.
6. **The runner's batch courses stay** (`lab-challenge` and the others: a batch needs no operator
   app), on the same bring-up and placement functions, not their own resets.
7. **Tests use the core path.** Mission Control's tests reach a simulated robot through `lab-up`,
   Mission Control's HTTP API and the Observatory's API; `TESTS_EXTRA["mission_control"]` narrows to
   `{runfile, observatory}` once they do. The runner's own tests keep `simhost`.
8. **No simulator-only method on a robot's gate port.** The EV3's `sim.truth` moves to its own port,
   as the NXT's truth is on nxt-web's HTTP port, not its gate.
9. **What stays:** the truth rule (ADR-0022: the navigator gets only the goal and the robot's
   sockets); Mission Control never imports `simhost` or `labrunner` (`scripts/check_boundaries.py:91`);
   a simulator is a host kind (ADR-0027).

## Consequences

### Positive

- An operator, a test and a test run drive a simulated robot the same way, so a test that passes
  proves the operator's path.
- RFC-0021's "the runner resets the host per goal" holds for Mission Control's goals too.
- Several robots can be up on one machine.

### Negative

- A placed goal restarts the simulator and the navigator: seconds per goal, and the gate's link
  drops; Mission Control's adapters reconnect (`apps/mission-control/tests/sim_nxt.py:162-164`
  already does).
- The duck's simulator may not place away from its dock (not checked); until it can, its goals with
  a `start_pose` are refused.
- The NXT's and EV3's navigator tests and `sim_duck.py` are rewritten on `lab-up`.

### Neutral

- The real robots: `lab-up` for a real entry starts only `lab-nav-server` (and the duck's gate on the
  robot); placement is the operator's hand. Built when a real robot runs.

## Alternatives considered

- **A simulator service with its own API that Mission Control calls:** a second process that
  duplicates `lab-nav-server`, which already sits between Mission Control and the host.
- **Mission Control starting `simhost` as a separate process:** Mission Control would name hosts and
  kinds, against ADR-0027 decision 1 ("Mission Control the same for every kind").
- **A simulator-only placement method on the robot's gate:** against ADR-0027 decision 2, and it
  widens the truth-rule hole the EV3's `sim.truth` already is.
- **Selecting the simulator at mission time:** a runtime selector Mission Control does not have and
  no robot needs yet; an entry per environment gives the same choice.

## Open for the operator

1. The selection unit (4): a robot entry, or robot and simulator chosen separately per mission.
2. Whether a placed goal may restart the simulator (3), or the kinds must learn to place without a
   restart first.
3. The frame of `start_pose` in a simulator: the scene's frame, which the LEGO tests use today
   (`test_nxt_navigator_sim.py:70-71`), against a site's frame for a robot with a site; not checked.
