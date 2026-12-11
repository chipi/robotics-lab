# The macro plan: from here to RFC-0044's reference runs

**Status:** Living plan, 2026-12-11. It tracks every phase between today and the goal, so the work
does not get lost in its own detours. Each phase has its own document; this one holds only the
order, the dependencies, the gates and the status. Update the tracker (section 4) when a phase
moves.

## 1. The goal, and why we went backwards

**The goal:** a robot's values (speeds, turn rates, sensor cones, margins, the learned model) come
only from its profile, with simulator and real values kept apart
([RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md)). Every change to a value is checked by
the same reference runs before and after, compared in the Observatory.

**The chain that brought us here,** each link needing the next:

```text
RFC-0044's changes                    need a before and after on the same runs
  └─ step 0: reference runs           need a repeatable set of runs: datasets, arms, passes
      └─ test runs (RFC-0045)          need every robot to run through the standard path
          └─ the core path (ADR-0040)  needs bring-up, placement and the LEGO robots fixed
              └─ one ecosystem         needs the architecture, the names and the seams settled first,
                                       so the fix is written once
```

So the plan runs the chain from the bottom up: settle the design, rename the global names, fix the
core path, rename the commands, build the test runs, then take the reference runs and make
RFC-0044's changes.

## 2. The phases

Each phase finishes with a **gate**: a check the operator can see. The next phase does not start
until the gate passes, except where it says "in parallel".

### Phase A. Settle the designs (documents only)

| Item | Document | Done when |
| --- | --- | --- |
| A1. The target architecture: concepts, components, naming, consolidations | [TARGET-ARCHITECTURE.md](TARGET-ARCHITECTURE.md) | the advisor's review is applied and the operator has answered its section 8 |
| A2. The naming and ecosystem decision | [ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md), from A1 | the advisor's review is applied; Accepted |
| A3. The core path | [ADR-0040](../adr/ADR-0040-the-core-path.md), amended: decision 10 (one LEGO approach), decision 11 (the host service; Mission Control asks it) | the advisor's review is applied; Accepted |
| A4. The test runs | [RFC-0045](../rfc/RFC-0045-datasets-arms-and-passes.md), rewritten on the core path (its uncommitted LEGO edits are discarded) and the new names; passes go straight to the referee (the operator, 2026-12-11) | the advisor's review is applied; Accepted |
| A5. The values | RFC-0044 with [its review](RFC-0044-REVIEW-2026-12-11.md) applied, and [its plan](RFC-0044-PLAN.md) updated | Accepted |
| A6. Dependencies | `mcp` for the runner, pinned as in Mission Control and the Observatory | approved by the operator, 2026-12-11 |

**Gate A:** ADR-0040, ADR-0041 and RFC-0045 accepted. A5 can finish later, before phase E.

### Phase B1. The global names (before the core-path fix)

The names that live on every machine and in production, so they are changed once
(ADR-0041 decision 11):

- the packages: `labrunner` → `outpost_runner`, `simhost` → `outpost_host`, `legoconnect` →
  `outpost_connect`, `duck_lab` → `robots/duck/src/duck/`; one commit per package with its
  importers and the boundary table (and its text rule's self-test). `nxt_lab` moves in C2
  instead. Its split (the gate server to `outpost_gate`, the MuJoCo world to the host's adapter,
  the NXT-only parts to `robots/nxt-shooterbot/`) is the one-gate-app work, and renaming it in B1
  would rename it twice (2026-12-11);
- the variables `ROBOTICS_LAB_*` → `OUTPOST_*`, except `ROBOTICS_LAB_HOST` and
  `ROBOTICS_LAB_SIM_LOCK*`, which phase C removes; `MINIVIEW_*` dropped;
- the folders `~/.config/outpost/` and `~/.local/state/outpost/`, with the operator's go per
  machine (this workstation, the X3, is the only one with them; checked 2026-12-11);
- the production deploy (`scripts/deploy.py`, the compose files), with a rollback and the
  operator's go;
- other repos: none to change. robotics-evals, microduck-nav and the homelab only cite this
  repo's old module paths in comments and dated documents, and import nothing from it (checked
  2026-12-11);
- the retirements: `nav2/`, `robots/lego`, the `duck-*` aliases, `miniview`; the duplicate `Rpc`
  (consolidations 9 and 11);
- new optional run fields `environment`, `simulator` and `engine`, with no version change; old
  runs keep their strings (ADR-0041 decision 10).

Commands, Make targets and flags keep their names until B2.

**Gate B1:**

- `make ci` passes and `make check-boundaries` passes.
- A grep for `labrunner`, `duck_lab`, `nxt_lab`, `ROBOTICS_LAB` and `MINIVIEW` finds only recorded
  runs, history and the two exempt variables.
- The duck's simulated goal runs through Mission Control (`sim_duck.py` today) with the same outcome
  as before.
- The deployed stack on the X3 is redeployed under the new names and its smoke passes
  (`scripts/deploy.py smoke`).

### Phase C. The core path (the LEGO fix and bring-up)

From [CORE-PATH-PLAN.md](CORE-PATH-PLAN.md), on B1's package and folder names:

1. **C1, the failing test, written first.** In operator shape: pick a robot and an environment,
   bring it up, give a goal with a start pose, and see the run in the Observatory. It fails today:
   there is no bring-up, and the robot is placed 0.40 m off.
2. **C2, one LEGO approach** (ADR-0040 decision 10): one MuJoCo simulator adapter, one truth port
   off the gate, one Mission Control adapter. It also makes the gate programs one component, makes
   the MuJoCo world a library, and gives Mission Control's wire its own module (consolidations 2, 6
   and 10). The existing NXT and EV3 tests keep the same outcomes.
3. **C3, the host service** (ADR-0040 decision 11 and amendment 1, consolidation 1): `serve`, `environments`,
   `up`, `down`, `status`, `place`, with the simulator lock inside. The installation absorbs the
   host file.
4. **C4, placement:** the referee's asynchronous `place`, which asks the host service to restart
   the simulator at the start; a clean run per placed goal; the duck limited to its dock.
5. **C5, Mission Control:** two choices, robot then environment, from the host services, and it asks
   for `up` when the environment is not up. The robot files go (consolidation 3).
6. **C6, the tests on the core path:** the stack-assembling tests replaced by C1's path, and
   `TESTS_EXTRA` narrowed. The runner's courses bring robots up through the host.

**Gate C:** C1 passes for the NXT, the EV3 and the duck. For each robot, the operator gives one goal
by hand from Mission Control's page and opens the run in the Observatory. `make check-boundaries`
passes with the narrowed table. Challenge outcomes on a few seeds are unchanged before and after.

**In parallel with C:**

- `docs/architecture.md` rewritten from A1 and dated.
- Docs hygiene: the index and handover links, the decision inventory up to RFC-0045, ADR-0027's
  list of kinds, the missing RFC numbers.

### Phase B2. The commands that survive (after the core-path fix)

- The commands per component (`outpost-runner`, `outpost-host`, `outpost-gate`,
  `outpost-connect`).
- The Make targets as `verb-component`, with `ROBOT=`.
- The flags, one meaning each.
- The ports, one default per role.
- The generic run tools moved to the Observatory, tool by tool (consolidation 8).
- `docs/guides/command-line.md` and AGENTS.md updated to the new names.

**Gate B2:**

- `make ci` passes.
- A grep for `lab-`, `duck-`, `nxt-` and `ev3-` in commands, targets and variables finds only
  recorded runs and history.
- C1's test still passes for the three robots.

### Phase D. The test runs (RFC-0045)

Datasets (a set of runs: robot, environment, goals or a course, seeds), arms (the system under test:
simulator, profile version, model, build), and passes (one arm run over one dataset). Runs are
tagged in the Observatory. A documented client and its MCP server. Everything goes through the core
path: the test runs are missions and courses, never a second way to run.

**Gate D:** a pass for each robot runs from the client and from MCP, and its runs are tagged and
shown together in the Observatory. Running the same pass twice gives the same outcomes within the
seeds' spread.

### Phase E. RFC-0044: the values

1. **Step 0, the reference pass:** the agreed dataset for each robot, on today's profiles: the
   "before".
2. **Steps 1 to 7:** each change with its tests written first, then the same pass again: the
   "after". Compare in the Observatory and record the reading.

**Gate E:** every bypass in RFC-0044's table is closed, each with its before and after recorded.

### Phase F. Afterwards (not scheduled)

These are the consolidations that need before and after runs, which phase D makes cheap:

- one gate rules implementation (nxt-web's gate on `robotgate`, consolidation 5);
- one scene model (consolidation 7);
- one run writer per run (consolidation 12).

Also after phase E:

- the Workshop and sensor calibration;
- real-robot calibration, not before 2026-12-21 (the operator's date).

## 3. Rules that keep the plan honest

- **One active phase.** Work outside it goes to the tracker as a note, not into the code.
- **A newly found gap goes in the tracker with its phase,** never fixed on the side. A test or
  script that assembles a stack is a gap in phase C, not a workaround.
- **Every gate is shown to the operator** with the command and its output (global rule 0.2).
- **A design that changes during a later phase goes back to its document in phase A first.**

## 4. Tracker

| Phase | Item | Status | Where |
| --- | --- | --- | --- |
| A | A1 the target architecture | the advisor's review applied; the operator's seven decisions recorded | TARGET-ARCHITECTURE.md |
| A | A2 ADR-0041 | Accepted, 2026-12-11 | ADR-0041 |
| A | A3 ADR-0040 | Accepted, 2026-12-11, with decisions 10 and 11 | ADR-0040 |
| A | A4 RFC-0045 | revision 2 with the advisor's review applied; ADR-0040 amendment 1 accepted 2026-12-11; RFC-0045 accepted 2026-12-11 | |
| A | A5 RFC-0044 | Draft; its review not yet applied | |
| A | A6 the `mcp` dependency | approved for the runner, 2026-12-11 | |
| B1 | the global names | done, gate B1 passed 2026-12-11: retirements (ca50b94a); packages (bc15dfc4, 768ae6f9, 6fbc4391, 05fa8069); variables and folders (f423cc7e); this machine's folders moved, old paths linked for rollback; the X3 stack redeployed at f423cc7e, smoke PASS. `make ci`: ci PASS; `make sim-duck`: 77 PASS, 0 FAIL, rtf 1.0, truth_copy unpaired 0, truth_connections max 0, no sudo failure, lock free. The old folder paths stay linked for rollback until phase C ends | |
| C | C1 to C6 | active from 2026-12-11 | CORE-PATH-PLAN.md |
| B2 | the commands that survive | waits for gate C | |
| D | the test runs | waits for gate B2 | |
| E | step 0 and steps 1 to 7 | waits for gate D (and A5) | RFC-0044-PLAN.md |
| F | later consolidations | unscheduled | |

## 5. Decisions

Taken by the operator on 2026-12-11 (recorded in TARGET-ARCHITECTURE.md section 8):

1. the name **outpost**;
2. one command per component;
3. simulators named by program (`mujoco`, `pollen`, `gazebo`), with the engine recorded and old
   runs kept as history;
4. `nav2/` removed;
5. the rename split around the core-path fix;
6. `mcp` approved for the runner;
7. Mission Control asks the host service (ADR-0040 decision 11).

Waiting: the acceptance of ADR-0040 and ADR-0041 after the advisor's review.
