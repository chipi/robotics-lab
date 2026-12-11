# The core path: the plan to make it true and keep it written down

**Status:** Draft, 2026-12-11, for the advisor's review (Fable 5.1), then the operator's. Nothing
is built except the repo's `AGENTS.md` and `CLAUDE.md` (workstream A).

## Why

The operator's model of the lab (AGENTS.md, "The core model"): a library of robots, each with its
profile; one or more simulators; Mission Control drives missions with a selected robot in a
selected simulator, or on the real robot; every run lands in the Observatory. Sessions keep
designing around it (the runner driving the LEGO robots itself, values reaching code around the
profile). Two surveys on 2026-12-11 found why: the model was never written down as the rule, the
path it needs was never decided end to end, and nothing tells a new session either.

## What the surveys found

**The core path does not exist for a simulated robot.**

- Nothing brings a simulated robot up for an operator. The NXT's and EV3's navigator runs through
  Mission Control exist only in tests that write their own installation and host files, reset the
  simulator, start `lab-nav-server` and build Mission Control in process
  (`apps/mission-control/tests/test_nxt_navigator_sim.py:111-175`; `test_ev3_navigator_sim.py`
  does not build Mission Control at all). `make sim-nxt` and `make sim-ev3` start Mission Control
  with no navigator and no goal (`Makefile:419-425`). The duck has a four-command manual sequence
  and no single way either (`make sim-duck` is a test harness, `tests/sim_duck.py:99-140`).
- Nothing places a simulated robot at a start. A goal's `start_pose` declares where the robot
  stands (`libs/runner/CONTRACT.md:283-299`); the gate and the navigator contract have no reset or
  place; the only placement is `simhost reset` after editing the host file's `start`
  (`libs/simhost/src/simhost/nxt.py:134-142`). `simhost` has `show`, `init`, `reset`, `down`; no
  `up` or `status`, and `init` is the duck's only.
- Nothing selects a simulator from Mission Control. The selector is the host file, one per machine
  (`libs/simhost/src/simhost/host.py:62-63`), read by the runner and `lab-nav-server`; the default
  navigator port is one (8061). One robot per machine at a time.
- Mission Control may not import `simhost` (`scripts/check_boundaries.py:91`), and no interface
  replaces the import, so the gap was invisible.

**The decisions behind it, to be questioned (the operator, 2026-12-11: earlier decisions may be
wrong):**

1. RFC-0021 (`:67-70`): the runner resets the host per goal and starts the payload; Mission Control
   neither selects a simulator nor places a robot.
2. RFC-0036 (`:139-142`): a placed start is the operator putting the robot on a marked spot; in a
   simulator nothing puts it there.
3. `scripts/check_boundaries.py:91`: Mission Control never imports `simhost`. Probably right; but
   no service stands in for it.
4. `docs/architecture.md:249`: the operator starts `lab-gate` and `lab-nav-server` by hand; nothing
   says who starts the simulator.
5. One host file and one navigator port per machine: a single-robot assumption.

**The documentation has no linchpin.**

- No repo `AGENTS.md` or `CLAUDE.md` until this change; the invariants were scattered (the profile
  rule in a handover and a draft RFC, the import rule in a lint script).
- `docs/architecture.md` comes closest but describes two paths into a run side by side (the
  runner's courses, and Mission Control through `lab-nav-server`) without ruling on them; it is
  undated and stale in "Not yet generic" (`:308-331`: says the NXT's and EV3's layers are not built;
  RFC-0038 is built) and omits RFC-0040 to 0045.
- Statuses do not say what is built: 29 RFCs are "Accepted" whether built or not; RFC-0036 is
  "Proposed" and mostly built; the decision inventory (`docs/adr/INVENTORY.md`) stops at
  2026-12-08 and RFC-0040; superseded parts are not marked (RFC-0002 to 0004 in part, RFC-0036's
  navigator part, ADR-0027's `nxt-kinematic-sim`); RFC numbers 0026, 0027, 0029 are missing,
  unexplained.
- The governing decisions sit inside RFCs of 1,000 to 2,600 lines (RFC-0014, RFC-0025).
- New sessions are sent to `docs/wip/HANDOVER.md` (last changed 2026-12-08) by `docs/index.md:25`
  and `docs/wip/README.md:15`; the 2026-12-11 handover is linked from nowhere.
- Decisions kept only in wip notes: the platform loop in `PLATFORM-ROADMAP.md`, the navigator's
  bench (`architecture.md:150-152`), the Workshop plan accepted while RFC-0042 and RFC-0043 stay
  Proposed.

## The workstreams, in order

### A. The agent entry point (done in this change)

`AGENTS.md` (the core model as ground truth, the invariants, where to look) and `CLAUDE.md` (imports
it), modelled on the operator's other repos: the homelab's and flotilla's layering on the global
rules, the podcast project's ground-truth and where-to-look sections, orrery's reading order.
**Validation:** `make docs-lint`; a new session's first answer about how to run a simulated robot
names the core path.

### B. Decide the core path (one ADR) and make `architecture.md` the technical authority

- **ADR-0040, the core path.** Decides each of the five questioned decisions above: what it was
  protecting, whether that still holds, what replaces it. Its subject:
  - who brings up a robot in a simulator, and with what (one command or one Mission Control action
    per robot and simulator);
  - how Mission Control selects a simulator and a scene and places a robot without importing
    `simhost` (the options to weigh: a simulator service with its own API that Mission Control
    calls; a simulator-only placement method behind the robot's gate; Mission Control starting
    `simhost` as a separate process);
  - how several robots run on one machine (a host file and a navigator address per robot, in the
    installation);
  - that the runner's courses, tests, test runs (RFC-0045) and the Workshop's benches use the same
    path, or which are kept as legacy and why;
  - what stays: the truth rule (the navigator never sees the simulator's truth; the evaluator does).
- **`docs/architecture.md` as the technical authority**, as orrery's `TA.md` is: a header with its
  date and "current as of" commit; one section, "The core path", with an owner table (who starts,
  selects and places a simulator and a robot; how a run reaches the Observatory; the ADR or RFC
  behind each row); RFCs anchor to its sections. "Not yet generic" brought up to date.
- **Validation:** the advisor reviews the ADR against the code; the operator accepts it; `make
  docs-validate`.

### C. Fix the LEGO robots on the core path (a bug, repro first)

1. **The failing test first**, shaped like an operator's session, not a test harness: bring up the
   NXT in MuJoCo the standard way, Mission Control places it at a start and gives it a goal over
   HTTP, the run appears in the Observatory with its verdict. It fails today at bring-up. This can
   be written while B is reviewed: it states the operator's model, not the ADR's design.
2. **The fix** as ADR-0040 decides; the existing tests move to the standard path (they stop
   assembling the stack).
3. **The EV3** on the same path, with its own failing test first.

- **Validation:** the new tests pass; `make test-control test-simhost-nxt test-lego-connector
  check-boundaries`; one goal driven by hand from Mission Control's page for each robot, its run
  opened in the Observatory; before and after: the existing NXT and EV3 navigator tests' outcomes
  unchanged.

### D. The duck on the same path

The duck brought up, placed and driven the same way; then the runner's courses (`lab-challenge` and
the others) become clients of Mission Control's path or are marked as kept and why (ADR-0040).
**Validation:** the same operator-shaped test for the duck; a challenge run through the core path
matches `lab-challenge`'s outcome on the same seeds.

### E. Documentation hygiene (independent; can run any time)

- Every RFC's status line says Built, Partial or Not built; RFC-0036 and the superseded parts of
  RFC-0002 to 0004 marked; ADR-0027's kinematic kind marked removed by ADR-0039; the missing RFC
  numbers explained in `docs/rfc/README.md`.
- `docs/adr/INVENTORY.md` brought up to RFC-0045.
- `docs/index.md` and `docs/wip/README.md` point to the newest handover; `HANDOVER.md` marked as
  history.
- The decisions held only in wip notes promoted or marked as proposals.
- **Validation:** `make docs-validate`; a grep that every RFC status line has a built word.

### F. Then RFC-0045 and RFC-0044

RFC-0045 (test runs) rewritten on the core path: every item a mission sent to Mission Control with a
selected robot, simulator, scene and start; `lab-pass` a client of Mission Control's API (its
uncommitted LEGO edits are superseded by this). Then RFC-0044's reference pass (its step 0).

## What the operator decides

- This plan's order.
- ADR-0040, after the advisor's review.

## Not covered

- The real robots: the core path for a real NXT, EV3 or duck (bring-up on the brick, placement by
  hand) is named in the ADR but not built here.
- A second simulator for the same robot; the Workshop's benches beyond saying they use the core
  path.
