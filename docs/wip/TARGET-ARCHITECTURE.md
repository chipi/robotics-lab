# The target architecture: one ecosystem, one naming

**Status:** Proposal, 2026-12-11, for the advisor's review and the operator's decisions. Nothing
is renamed or merged yet. Once accepted, it replaces [`docs/architecture.md`](../architecture.md)
(dated 2026-11-19) as the dated technical authority, and its decisions go into ADRs. The evidence
is in [the inventory](CONSOLIDATION-INVENTORY.md), and the "lab" names are listed in
[the naming note](NAMING.md).

## 1. Why

The operator, 2026-12-11: things look complex, they grew piece by piece, and more robots and
simulators are coming, so the parts should be one ecosystem. Naming should be consistent, the word
"lab" should go, and the decisions should not be rushed. The inventory shows what grew:

- about 30 commands under four naming schemes;
- 89 Make targets under mixed grammars;
- five environment-variable prefixes;
- up to seven files describing one robot, plus a robot file per instance in Mission Control;
- the gate's safety rules implemented three times;
- scenes parsed in four places;
- general run tooling living in the duck's package;
- no owner for bringing a robot up (ADR-0040).

## 2. The model, and one word per concept

The operator's model (AGENTS.md) stays: a library of robots, each with a profile; one or more
simulators; Mission Control drives missions with a chosen robot in a chosen environment; every
run lands in the Observatory. Each concept has exactly one word, used in code, files, commands, the
UI and the docs:

| Word | Means | Replaces |
| --- | --- | --- |
| **robot** | a robot in the library, by its registered name (`duck`, `nxt-shooterbot`, `ev3-base`) | profile `id`, profile `kind` (robot type), Mission Control's `robot`, the run's `robot` |
| **profile** | a robot's values, merged for `sim` or `real` | the factsheet and `control` copies in robot files, `calibration/sim.json` |
| **environment** | where a robot runs: one simulator, or `real` | the robot file binding both (ADR-0040 decision 4) |
| **simulator** | the type of simulated world: `mujoco`, `pollen`, later `gazebo` | host `kind` (`nxt-mujoco-sim`, `ev3-mujoco-sim`, `pollen-duck-sim`) |
| **host** | a machine that runs robots, and the service on it (section 3) | "simhost" as a library only |
| **gate** | a robot's control door: lease, deadman, stop | unchanged |
| **connector** | turns a gate into the sockets a navigator reads | unchanged |
| **navigator** | the part under test; sees only what a real robot gives (ADR-0022) | unchanged |
| **referee** | the process in front of a robot's navigator: places, runs, judges, records | `lab-nav-server`'s unnamed role |
| **run** | one recorded attempt, judged, in the Observatory | unchanged |
| **mission**, **goal** | what Mission Control gives; a mission is goals in order | unchanged |
| **scene** | a simulated world's layout, one format | four scene models (inventory section 3) |
| **site** | a real place a robot knows (rooms, objects) | unchanged |
| **course** | a batch of runs the runner sets and scores (a challenge, a scenario set, an exploration) | `lab-challenge` and the others' unnamed role |

`kind` stays only for what is a type inside one file's own world (a sensor's kind, an object's kind)
and is never used for a robot or a simulator again. A robot instance on a host is
`<robot>@<environment>` (`duck@pollen`, `nxt-shooterbot@mujoco`), not a new string
(`duck-a`, `nxt-1`, `ev3-mj-1`, `duck-sim`).

## 3. The components

```text
                      Mission Control ───────────────── Observatory
                       │  │  └─ asks: environments, up, down ─┐   ▲ reads runs
       goals, status ──┘  └── drive, STOP                      │   │
                ▼                    ▼                          ▼   │
             referee ──starts──▶ navigator             host service │
          (places, judges,        │ sockets                (one per machine:
           records a run) ───────────────────────────────────────────┘
                │ truth            ▼                   starts, places, stops)
                └───────────▶ simulator ◀── gate ◀── connector
```

| Component | Role | Today | Target |
| --- | --- | --- | --- |
| **Mission Control** (app) | robots, missions, sites, STOP; its page, API, MCP | `apps/mission-control` | unchanged; one adapter per gate family; no robot files (environments come from the hosts) |
| **Observatory** (app) | the run index, replay, views, video, Rerun export; page, API, MCP | `apps/observatory` | gains the duck package's run tools (`miniview.py`, `to_rerun`, `world`, `replay`) as subcommands |
| **host** (service + library) | per machine: lists environments, brings a robot up and down, places it, holds the simulator lock; one adapter per simulator | `libs/simhost` + `scripts/sim-lock` + `host-check` / `host-setup` + manual sequences | `simhost serve` (ADR-0040 decision 11), the lock inside it; one adapter for `mujoco` (decision 10) |
| **referee** (in the runner) | in front of one navigator: places, runs, judges against truth, records | `lab-nav-server` | the runner's `referee` command |
| **runner** (library + CLI) | courses: challenges, scenario sets, explorations, scoring, measuring | `libs/runner` (`labrunner`, 13 commands) | one command with subcommands; brings robots up through the host |
| **navigator core** (library) | the robot-neutral navigator and its server | `libs/navcore` | unchanged; takes the duplicated `Rpc` and the learned controller's flags |
| **gate** (library) | the lease, deadman, takeover and stop rules, one implementation | `libs/gate` + nxt-web's lock + `ev3_gate.py`'s copy | nxt-web uses `robotgate`; the EV3's copy stays (Python 3.5 on the brick), checked against it |
| **run format** (library) | the run, profiles, the profile store, the installation, scenes | `libs/runfile` | the one scene model (section 5) |
| **gate programs** (app) | every robot's gate on a workstation (the NXT's, the duck's proxy, the EV3's in simulation), chosen by `robot.json`; the brick's own copy for the EV3 | `apps/nxt-web`, `lab-gate` in the runner, `apps/ev3-gate` | one `gate` app, inside the boundary check |
| **MuJoCo** (library) | the MuJoCo world for any robot that has a MuJoCo model | inside nxt-web (`nxt_lab.mj_world`) | its own library, used by the gate programs and the Observatory's video |
| **connector** (library) | turns a gate into a navigator's sockets | `libs/legoconnect` | renamed by role; robot-neutral |
| **missions**, **world model** (libraries) | goals and planning; the semantic map | `libs/missions`, `libs/worldmodel` | unchanged |
| **robots** (data + plugins) | the library of robots | `robots/<robot>/` | per robot: `robot.json` + `profile.json` (section 6); the duck's package holds only the duck's plugins |

What is removed or retired:

- `robots/lego` (an orphan);
- the `duck-*` deprecated aliases;
- the `miniview` command name;
- `MINIVIEW_*`;
- the `viewer-*` Make aliases.

`nav2/` stays a marked spike, or goes, as the operator chooses.

## 4. Naming convention

One rule per kind of name. `<p>` is the project name, still the operator's choice ([the naming
note](NAMING.md), options A to C).

**Commands: one command per component, `component verb`, and never a robot's name.** A command
is named by its role; the robot is always `--robot`, the environment `--env`. This is already the
shape of `mission-control serve`, `observatory serve` and `simhost reset`. The runner's 13 commands
become subcommands, and the robot-named tools go to the component whose role they have:

| Today | Target |
| --- | --- |
| `lab-nav-server` | `<p>-runner referee --robot R` |
| `lab-challenge`, `lab-explore`, `lab-go`, `lab-eval`, `lab-rooms`, `lab-scenarios` | `<p>-runner challenge`, `explore`, `go`, `eval`, `rooms`, `scenarios` (each `--robot R --env E`) |
| `lab-score-sheet`, `lab-measure-*`, `lab-link` | `<p>-runner score-sheet`, `measure cpu` / `range` / `walk`, `link` |
| `lab-gate` (the duck's gate), `nxt-web` (the NXT's gate), `ev3_gate.py --sim-mujoco` | `<p>-gate --robot R --env E`: one command for every robot's gate on a workstation, the gate program chosen by the robot's `robot.json`; nxt-web's page for the real NXT becomes the gate's `--page` |
| `ev3_gate.py` on the brick | unchanged: a file deployed to the brick, not a workstation command |
| `lego-connect` | `<p>-connect --robot R` (the connector chosen by `robot.json`) |
| `simhost reset` / `down` / `show` / `init`, `host-check`, `host-setup`, `sim-lock` | `<p>-host serve`, `up`, `down`, `status`, `environments`, `check`, `setup` |
| `duck-pic`, `duck-to-rerun`, `duck-world`, `duck-replay`, `duck-record` | `observatory picture`, `rerun`, `world`, `replay`, `record` |
| `duck-site`, `duck-model` | `mission-control site …`; `<p>-runner model …` (models are any robot's, ADR-0028) |
| `mission-control`, `observatory` | unchanged |

**No command, Make target, environment variable or package carries a robot's name** (`duck`,
`nxt`, `ev3`) or a simulator's. Robot names appear only as values: in `robots/<robot>/`, in
`--robot`, in files and runs. Only the components with a generic name (runner, host, gate, connect)
carry `<p>`.

**Flags: one meaning each, everywhere.**

| Flag | Means | Replaces |
| --- | --- | --- |
| `--robot` | a registered robot | instance names in flags |
| `--env` | an environment | `--sim`, `--sim-mujoco`, `--fake` (`--env fake` where a fake exists) |
| `--bind host:port` | where a server listens | `--host` + `--port`, `--listen` |
| `--host-file` | the host file (until the installation absorbs it, section 6) | `--host` as a file |
| `--data` | the data folder | `--miniview-data`, `NXT_LAB_DATA` |
| `--out` / `-o` | where output goes | `--dir`, `--state` used for output |
| `--gate` | a gate's address | `--robot-socket`, `--socket`, `--upstream` |
| `--client` | a client's name | `--client-name`, `--takeover` |
| `--json` | machine output | unchanged |

**Environment variables:** `<P>_` for machine-wide settings (`<P>_INSTALLATION`, `<P>_HOST`), and
`<APP>_` for an app's own (`MISSION_CONTROL_*`, `OBSERVATORY_*`). This drops `MC_`, `NXT_LAB_`,
`MINIVIEW_` and the `ROBOTICS_LAB_` prefix.

**Make targets: `verb-component`, always.** `sync-<c>`, `test-<c>`, `test-<c>-pages`,
`test-<c>-image`, `up-<c>` and `down-<c>` (in containers), `run-<c>` (in the foreground),
`docs-*` and `ci*` as now, with the robot as a variable where a target is per robot
(`make test-gate ROBOT=nxt-shooterbot`). For example, `control-sync` becomes `sync-control`,
`test-unit` and `nxt-web` become `test-gate` and `run-gate`, `duck-sync` becomes `sync-robots`,
`viewers` becomes `up-viewers`, and `render-up` becomes `run-render`.

**Packages, named by role:** `labrunner` → `<p>_runner`; `nxt_lab` → `<p>_gate` (the gate
programs, with the duck's gate proxy moved in from the runner); the MuJoCo world → `<p>_mujoco` (the
simulator library, any robot's); `legoconnect` → `<p>_connect`. A robot's own code (the duck's
plugins today, in `duck_lab`) is plugins loaded by the navigator core by the robot's name from
`robots/<robot>/`, in one package `<p>_plugins` with a module per plugin, not a package per robot.
Folders are `~/.config/<p>/` and `~/.local/state/<p>/`.

## 5. Consolidations

Ranked by what they remove against their risk. Each goes in with the before and after rule
(AGENTS.md rule 5) where it can move a robot.

| # | Consolidation | Removes | Risk | When |
| --- | --- | --- | --- | --- |
| 1 | **Host service** owns bring-up, placement, lock, host checks (ADR-0040) | manual sequences, stack-assembling tests, `sim-lock` and `host-check` as separate tools | medium | the core-path fix |
| 2 | **One LEGO approach**: one simulator adapter, one truth port, one Mission Control adapter, one test (ADR-0040 decision 10) | `simhost/nxt.py` + `ev3.py` duplication, EV3 `sim.truth`, `nxt.py` + `ev3.py` adapters | medium | the core-path fix |
| 3 | **No robot files in Mission Control**: robot + environment from the installation and hosts | `robots.*/*.json` (two forms), the third copy of gate addresses and speeds | medium | the core-path fix |
| 4 | **Rename** (section 4) | four naming schemes, five prefixes, the flag collisions | low (mechanical), wide | before the core-path fix, so new code is written once under the new names |
| 5 | **One gate implementation**: nxt-web on `robotgate` | nxt-web's own lock (`nxt_lab/lock.py`) | high (safety rules); pinned by the gate's tests and a before and after | after the core-path fix |
| 6 | **Mission Control's wire** in its own module | `nxt.py:24` importing the duck adapter's private `_Wire` | low | with 2 |
| 7 | **One scene model** in `runfile`, used by the runner, nxt-web and the Observatory | `labrunner/scene.py`'s and `nxt_lab/world.py`'s models, raw JSON reads in the Observatory | medium (the navigator may not import it: ADR-0022) | after 4 |
| 8 | **Run tools to the Observatory** | generic tools in `robots/duck/src` | low | with 4 |
| 9 | **One `Rpc`**, the learned controller's flags in `navcore` | two copies each | low | with 4 |
| 10 | **One gate app and a MuJoCo library**: the gate programs together, the MuJoCo world out of nxt-web | the unchecked `ev3-gate` → `nxt_lab` import, the duck's gate living in the runner | low | with 2 |
| 11 | **Retire** `robots/lego`, the aliases, `miniview`, `MINIVIEW_*`; decide `nav2/`; archive the duck's one-off probes | dead weight | low | with 4 |
| 12 | **Scene to physics** (four builders) | not proposed now: each targets a different engine; revisit with Gazebo | — | later |

## 6. Files: what describes a robot, a machine, a run

**Per robot, two files:**

- `robots/<robot>/robot.json` describes who the robot is and how it runs:
  - its name and label;
  - its gate family and connector;
  - its navigator command and plugins;
  - the environments it supports;
  - its meshes;
  - `stand_z`.

  It merges today's `registration.json` with today's `robot.json`, so registration exists for every
  robot.
- `robots/<robot>/profile.json` holds every value (AGENTS.md rule 1).

Generated files stay: `robot.urdf`, `robot.xml`, `kinematics.json` (the generator's input). Three
things go:

- `calibration/sim.json`, a copy of the profile;
- nxt-web's `config.json` (ports and sensors), into the profile;
- the Observatory's `video/robots.json` duck block, read from `robot.json`.

**Per machine, one file:** the installation, with one entry per robot and environment (ADR-0040
decision 4). The host file's per-simulator fields (scene, start, simulator checkout) become the
environment's entry, so a robot's gate address is written once. A robot's speed or geometry never
sits in either file.

**Per run:** unchanged. The run names the robot, environment, profile checksum, scene checksum and
build.

## 7. Order

1. **This proposal:** the advisor's review, then the operator's decisions (section 8).
2. **ADRs:** one for naming and the ecosystem layout (sections 2, 4, 6), with ADR-0040 amended
   (decisions 10 and 11, consolidations 1 to 3). Then `docs/architecture.md` is rewritten from this
   document and dated.
3. **The rename** (consolidation 4, with 8, 9 and 11), one pass across this repo, robotics-evals,
   microduck-nav and the homelab, plus the config folders on each machine with the operator's go.
4. **The core-path fix** on the new names (consolidations 1, 2, 3, 6, 10), then RFC-0045, then
   RFC-0044 step 0.
5. **Then** consolidations 5 and 7, each with its own before and after.

The operator set this order on 2026-12-11: architecture, then removing "lab", then consolidation. It
puts the rename before the LEGO fix the operator ordered first earlier the same day, because fixing
first would write the new bring-up code under names that change a week later. If the LEGO fix must
come first, step 3 moves after step 4 at the cost of renaming that code too.

## 8. Decisions for the operator

1. The project name `<p>` (the naming note's options A, B or C).
2. Commands: one command per component (`<p>-runner challenge`, recommended), or a single umbrella
   (`<p> runner challenge`).
3. The simulator names: `mujoco`, `pollen`, `gazebo`?
4. `nav2/`: keep as a marked spike, or remove.
5. Whether the rename goes before the LEGO fix (section 7).
