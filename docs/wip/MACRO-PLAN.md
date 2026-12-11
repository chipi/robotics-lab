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

So the plan runs the chain from the bottom up: settle the design, rename, fix the core path, build
the test runs, then take the reference runs and make RFC-0044's changes.

## 2. The phases

Each phase finishes with a **gate**: a check the operator can see. The next phase does not start
until the gate passes, except where it says "in parallel".

### Phase A. Settle the designs (documents only)

| Item | Document | Done when |
| --- | --- | --- |
| A1. The target architecture: concepts, components, naming, consolidations | [TARGET-ARCHITECTURE.md](TARGET-ARCHITECTURE.md) | the advisor's review is applied and the operator has answered its section 8 |
| A2. The naming and ecosystem decision | a new ADR from A1, sections 2, 4 and 6 | Accepted |
| A3. The core path | [ADR-0040](../adr/ADR-0040-the-core-path.md), amended: decision 10 (one LEGO approach), decision 11 (simhost becomes the host service), consolidations 1 to 3, the new names | Accepted |
| A4. The test runs | [RFC-0045](../rfc/RFC-0045-datasets-arms-and-passes.md), rewritten on the core path (its uncommitted LEGO edits are discarded) and the new names | the advisor's review is applied; Accepted |
| A5. The values | RFC-0044 with [its review](RFC-0044-REVIEW-2026-12-11.md) applied, and [its plan](RFC-0044-PLAN.md) updated | Accepted |
| A6. Dependencies | the `mcp` package for RFC-0045's MCP server | the operator approves or refuses |

**Gate A:** ADR-0040, the naming ADR and RFC-0045 accepted. A5 can finish later, before phase E.

### Phase B. The rename (mechanical, one pass)

Remove "lab", and every robot or simulator name from commands, Make targets, environment
variables and packages (A2). This happens before the core-path fix, so the new code is written once
under the final names.

- Packages and commands, one commit per package with its importers. Retire the aliases, `miniview`,
  `MINIVIEW_*` and `robots/lego` (consolidations 4, 8, 9 and 11).
- Make targets as `verb-component`; flags with one meaning each.
- The other repos in the same pass: robotics-evals, microduck-nav, the homelab.
- The per-machine folders and variables, with the operator's go per machine (this workstation, the
  Mac mini, the DGX).
- The docs, a reviewed sweep; AGENTS.md updated to the new names.

**Gate B:** `make ci` passes. A grep for `lab`, robot-named commands and the old variables finds
only outside names. `docs/guides/command-line.md` lists the new commands. The duck's simulated goal
still runs through Mission Control (`sim_duck.py` today), with the same outcome as before the
rename.

### Phase C. The core path (the LEGO fix and bring-up)

From [CORE-PATH-PLAN.md](CORE-PATH-PLAN.md), on the new names:

1. **C1, the failing test, written first.** In operator shape: pick a robot and an environment,
   bring it up, give a goal with a start pose, and see the run in the Observatory. It fails today:
   there is no bring-up, and the robot is placed 0.40 m off.
2. **C2, one LEGO approach** (ADR-0040 decision 10): one MuJoCo simulator adapter, one truth port
   off the gate, one Mission Control adapter. It also makes the gate programs one component, makes
   the MuJoCo world a library, and gives Mission Control's wire its own module (consolidations 2, 6
   and 10). The existing NXT and EV3 tests keep the same outcomes.
3. **C3, the host service** (consolidation 1): `serve`, `environments`, `up`, `down`, `status`, with
   the simulator lock inside. The installation absorbs the host file.
4. **C4, placement:** the referee's asynchronous `place`, a clean run per placed goal, and the duck
   limited to its dock.
5. **C5, Mission Control:** two choices, robot then environment, from the hosts. The robot files go
   (consolidation 3).
6. **C6, the tests on the core path:** the stack-assembling tests replaced by C1's path, and
   `TESTS_EXTRA` narrowed. The runner's courses bring robots up through the host.

**Gate C:** C1 passes for the NXT, the EV3 and the duck. For each robot, the operator gives one goal
by hand from Mission Control's page and opens the run in the Observatory. `make check-boundaries`
passes with the narrowed table. Challenge outcomes on a few seeds are unchanged before and after.

**In parallel with C:**

- `docs/architecture.md` rewritten from A1 and dated.
- Docs hygiene: the index and handover links, the decision inventory up to RFC-0045, ADR-0027's
  list of kinds, the missing RFC numbers.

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

- one gate implementation (nxt-web's gate on `robotgate`, consolidation 5);
- one scene model (consolidation 7).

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
| A | A1 the target architecture | drafted; the advisor is reviewing | dec57635 |
| A | A2 the naming ADR | not started (waits for A1) | |
| A | A3 ADR-0040 | Proposed; decision 10 added (5601fb4b); decision 11 to add | |
| A | A4 RFC-0045 | committed before the core path (4949d29b); uncommitted LEGO edits to discard; rewrite waits for A3 | |
| A | A5 RFC-0044 | Draft; its review not yet applied | |
| A | A6 the `mcp` dependency | awaiting the operator | |
| B | the rename | waits for gate A | |
| C | C1 to C6 | waits for gate B | CORE-PATH-PLAN.md |
| D | the test runs | waits for gate C | |
| E | step 0 and steps 1 to 7 | waits for gate D (and A5) | RFC-0044-PLAN.md |
| F | later consolidations | unscheduled | |

## 5. Decisions waiting for the operator

1. The project name `<p>` ([NAMING.md](NAMING.md)).
2. One command per component, or a single umbrella command.
3. The simulator names: `mujoco`, `pollen`, `gazebo`.
4. `nav2/`: keep it as a marked spike, or remove it.
5. Whether the rename goes before the LEGO fix. This plan assumes it does; the reason is in
   [TARGET-ARCHITECTURE.md](TARGET-ARCHITECTURE.md) section 7.
6. The `mcp` dependency for RFC-0045.
7. When ADR-0040 is accepted: Mission Control asking the host service for a bring-up (decision 11)
   in place of open item 1.
