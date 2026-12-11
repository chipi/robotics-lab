# The target architecture: one ecosystem, one naming

**Status:** Proposal, 2026-12-11. The operator's seven decisions are recorded in section 8, and the
advisor's review (2026-12-11) is applied. Its decisions go into
[ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md) (naming and layout) and
[ADR-0040](../adr/ADR-0040-the-core-path.md) decision 11 (the host service). Once those are
accepted, it replaces [`docs/architecture.md`](../architecture.md) (dated 2026-11-19) as the dated
technical authority. Nothing is renamed or merged yet. The evidence is in
[the inventory](CONSOLIDATION-INVENTORY.md).

## 1. Why

The operator, 2026-12-11: things look complex, they grew piece by piece, and more robots and
simulators are coming, so the parts should be one ecosystem. Naming should be consistent, the word
"lab" should go, no command should carry a robot's name, and the decisions should not be rushed.
The inventory shows what grew:

- about 30 commands under four naming schemes;
- 89 Make targets under mixed grammars;
- five environment-variable prefixes;
- up to seven files describing one robot, plus a robot file per instance in Mission Control;
- the gate's safety rules implemented three times;
- scenes parsed in four places;
- five run writers;
- no owner for bringing a robot up.

## 2. The model, and one word per concept

The operator's model (AGENTS.md) stays: a library of robots, each with a profile and its own code;
one or more simulators; Mission Control drives missions with a chosen robot in a chosen
environment; every run lands in the Observatory. Each concept has exactly one word, used in code,
files, commands, the UI and the docs.

| Word | Means | Replaces or keeps |
| --- | --- | --- |
| **outpost** | the whole system (the project name) | "the lab", "the platform" |
| **robot** | a robot in the library, by its registered name (`duck`, `nxt-shooterbot`, `ev3-base`) | profile `id`, profile `kind`, Mission Control's `robot`; instance names (`duck-a`, `nxt-1`, `ev3-mj-1`, `duck-sim`) go |
| **profile** | a robot's values, merged for a **variant** (`sim` or `real`) | the factsheet and `control` copies in robot files, `calibration/sim.json` |
| **environment** | where a robot runs: a simulator's name, or `real`. A simulator environment uses the profile's `sim` variant, `real` the `real` one | the robot file binding robot and environment |
| **simulator** | the simulator program, behind one adapter in the host: `mujoco` (ours, on MuJoCo), `pollen` (Pollen's, also on MuJoCo), later `gazebo` | host `kind` (`nxt-mujoco-sim`, `ev3-mujoco-sim`, `pollen-duck-sim`) |
| **engine** | the physics library a simulator runs on, recorded in each run (`mujoco`) | already recorded (ADR-0027) |
| **host** | a machine that runs robots, and the service on it that brings them up and down (section 3) | `simhost` as a library only; the host file |
| **gate** | a robot's control door: lease, deadman, takeover, stop. Each robot's `robot.json` names its **gate program** | "gate family" |
| **connector** | turns a gate into the sockets a navigator reads | unchanged |
| **navigator** | the part under test; sees only what a real robot gives (ADR-0022) | unchanged |
| **payload** | what runs on the robot beside the navigator (ADR-0022) | unchanged |
| **referee** | the process in front of one robot's navigator: asks for placement, runs the navigator, judges the run against truth (the **evaluator** is its judging part), writes the run | `lab-nav-server`; ADR-0022's "runner (the evaluator)" for this role |
| **runner** | the courses: challenges, scenario sets, explorations, scoring, measuring | `labrunner`'s batch commands |
| **placement** | putting a simulated robot at a goal's **start pose** before a run: the referee asks, the host restarts the simulator there | unchanged (ADR-0040 decision 3) |
| **dock** | where a robot rests at a site; the duck's only start | unchanged |
| **run** | one recorded attempt, judged, in the Observatory | unchanged |
| **mission**, **goal** | what Mission Control gives; a mission is goals in order | unchanged |
| **scene** | a simulated world's layout, one format | four scene models |
| **site** | a real place a robot knows (rooms, objects) | unchanged |
| **adapter** | the code that speaks to one kind of thing: a simulator (in the host), a gate (in Mission Control) | unchanged |

`kind` stays only for a type inside one file's own world (a sensor's kind, an object's kind). It is
never used for a robot or a simulator again. A robot brought up somewhere is
`<robot>@<environment>` (`duck@pollen`, `nxt-shooterbot@mujoco`). `fake` is a Mission Control
adapter for tests, not an environment.

## 3. The components

```text
 Mission Control ── environments, up, down ──▶ host service (one per machine)
   │  │                                            │ starts, stops, restarts at a start pose
   │  └── drive, STOP ──▶ gate ◀── simulator ◀─────┘ (for the LEGO robots, the simulator runs
   │                       │                          inside the gate's process)
   │                       └──▶ connector ──▶ sockets ──▶ navigator
   └── goals ──▶ referee ──starts──▶ navigator
                   │ asks the host to place; reads truth on its own port; writes the run
                   └──────────────────────────────────────────▶ Observatory ◀── Mission Control reads
```

| Component | Role | Today | Target |
| --- | --- | --- | --- |
| **Mission Control** (app) | robots, environments, missions, sites, STOP; page, API, MCP | `apps/mission-control` | one adapter per gate program's protocol; its robot list from the library, its environments from the host services; no robot files |
| **Observatory** (app) | the run index, replay, views, video, Rerun export; page, API, MCP | `apps/observatory` | gains the generic run tools (section 5, item 8) |
| **host** (service + library) | per machine: lists environments, brings a robot up and down, restarts its simulator at a start pose, holds the simulator lock; one adapter per simulator | `libs/simhost`, `scripts/sim-lock`, `host-check`, `host-setup`, manual sequences | `outpost-host serve` (ADR-0040 decision 11); simulator adapters as modules inside it (`mujoco`, `pollen`) |
| **referee** (in the runner) | in front of one navigator: asks for placement, runs, judges against truth, writes the run | `lab-nav-server` | `outpost-runner referee` |
| **runner** (library + CLI) | courses: challenges, scenario sets, explorations, scoring, measuring | `libs/runner` (`labrunner`, 13 commands) | one command with subcommands; brings robots up through the host |
| **navigator core** (library) | the robot-neutral navigator and its server | `libs/navcore` | unchanged; takes the duplicated `Rpc` and the learned controller's flags |
| **gate rules** (library) | lease, deadman, takeover, stop: one implementation | `libs/gate` (`robotgate`) + nxt-web's lock + the EV3 brick's copy | nxt-web's gate on `robotgate` (later, item 5); the brick's copy stays, Python 3.5, checked against it |
| **gate** (app) | runs a robot's gate program on a workstation, chosen by the robot's `robot.json`: the NXT's gate, the duck's gate proxy, the EV3's brick program in simulation | `apps/nxt-web`, `lab-gate` in the runner, `apps/ev3-gate` | `outpost-gate --robot R --env E`; it loads the EV3's brick file by path and supplies the MuJoCo hardware object itself, so the brick file is unchanged on the brick, with one import changed on the workstation (`ev3_gate.py:558`'s sibling import of the simulator leaves it); the brick file moves to `robots/ev3-base/`, kept Python 3.5 by the syntax test |
| **MuJoCo world** (library) | our simulated world for any robot with a MuJoCo model | inside nxt-web (`nxt_lab.mj_world`) | a module of the host's `mujoco` adapter library, used by the gate and the Observatory's video |
| **connector** (library) | gate to a navigator's sockets | `libs/legoconnect` | renamed by role, robot-neutral |
| **run format** (library) | the run, profiles, the profile store, the installation, scenes | `libs/runfile` | the one scene model (item 7) |
| **missions**, **world model** (libraries) | goals and planning; the semantic map | `libs/missions`, `libs/worldmodel` | unchanged |
| **robots** (library) | each robot: `robot.json`, `profile.json`, models, meshes, and its own code (plugins, gate program) | `robots/<robot>/` | unchanged in place: a robot's code stays in its folder, in a package of its own, loaded by name through `robot.json` |

The truth stays on its own port for every simulator, apart from the gate's socket. The referee's
count of truth connections (`libs/runner/src/labrunner/navapi.py:121`) still sees a navigator that
reads it (ADR-0040 decision 8).

Retired: `robots/lego` (an orphan), `nav2/` (decision 4), the `duck-*` deprecated aliases, the
`miniview` command, `MINIVIEW_*`, the `viewer-*` Make aliases.

## 4. Naming convention

**The rule:** no command, Make target, environment variable or package carries a robot's name
(`duck`, `nxt`, `ev3`, `lego`), and none carries "lab". A simulator's name appears only as an
adapter module inside the host library (`host.adapters.mujoco`), never in a command, a target or a
variable. Robot and simulator names are values: in `robots/<robot>/`, in `--robot` and `--env`, in
files and runs. A robot's own package, inside `robots/<robot>/`, is named by its robot, because
that is the one place a robot's name is the role.

**Commands: one per component, `component verb`** (decision 2). Components with a generic name carry
`outpost-`; apps named by role keep their names.

| Today | Target |
| --- | --- |
| `lab-nav-server` | `outpost-runner referee --robot R` |
| `lab-challenge`, `lab-explore`, `lab-go`, `lab-eval`, `lab-rooms`, `lab-scenarios` | `outpost-runner challenge`, `explore`, `go`, `eval`, `rooms`, `scenarios` (each `--robot R --env E`) |
| `lab-score-sheet`, `lab-measure-*`, `lab-link` | `outpost-runner score-sheet`, `measure cpu` / `range` / `walk`, `link` |
| `lab-gate`, `nxt-web`, `ev3_gate.py --sim-mujoco` | `outpost-gate --robot R --env E`; nxt-web's page for the real NXT becomes `--page` |
| `ev3_gate.py` on the brick | unchanged: a file deployed to the brick |
| `lego-connect` | `outpost-connect --robot R` |
| `simhost reset` / `down` / `show` / `init`, `host-check`, `host-setup`, `sim-lock` | `outpost-host serve`, `up`, `down`, `status`, `environments`, `check`, `setup` |
| `duck-to-rerun`, `duck-record` | `observatory rerun`, `observatory record` (generic: they read only the run file) |
| `duck-pic`, `duck-world`, `duck-replay` | `observatory picture`, `world`, `replay`, once their robot-specific parts reach them through the profile and the robot's plugin by name (item 8) |
| `duck-site` | `mission-control site …`, through Mission Control's API (its boundary does not allow `worldmodel`; item 8) |
| `duck-model` | `outpost-runner model …` (models are any robot's, ADR-0028) |
| `mission-control`, `observatory` | unchanged |

**Flags: one meaning each, everywhere.**

| Flag | Means | Replaces |
| --- | --- | --- |
| `--robot` | a registered robot | instance names |
| `--env` | an environment | `--sim`, `--sim-mujoco` |
| `--fake` | Mission Control's and the gate's test double | unchanged |
| `--bind host:port` | where a server listens | `--host` + `--port`, `--listen` |
| `--data` | the data folder | `--miniview-data`, `NXT_LAB_DATA` |
| `--out` / `-o` | where output goes | `--dir`, `--state` used for output |
| `--gate` | a gate's address | `--robot-socket`, `--socket`, `--upstream` |
| `--client` | a client's name | `--client-name`, `--takeover` |
| `--json` | machine output | unchanged |

The `--host FILE` flag goes with the host file (section 6).

**Environment variables:** `OUTPOST_` for machine-wide settings (`OUTPOST_INSTALLATION`,
`OUTPOST_SIM_LOCK…` until the lock moves into the host service). An app's own settings use
`MISSION_CONTROL_*` and `OBSERVATORY_*`. Dropped: `ROBOTICS_LAB_*`, `ROBOTICS_LAB_HOST` (with the
host file), `MC_`, `NXT_`, `NXT_LAB_`, `DUCK_`, `MINIVIEW_`. A robot-specific variable becomes a
profile or `robot.json` value.

**Make targets: `verb-component`, with the robot as a variable.** The verbs are `sync-<c>`,
`test-<c>`, `test-<c>-pages`, `test-<c>-image`, `up-<c>` and `down-<c>` (containers) and `run-<c>`
(foreground); `docs-*` and `ci*` stay as now. A per-robot target takes `ROBOT=` (`make test-gate
ROBOT=nxt-shooterbot`). The robot-named targets go:

| Today | Target |
| --- | --- |
| `nxt-sync`, `duck-sync` | `sync-gate`, `sync-robots` |
| `nxt-web`, `nxt-web-fake`, `test-unit` | `run-gate ROBOT=…`, `run-gate FAKE=1`, `test-gate` |
| `test-ev3`, `test-ev3-mutants` | `test-gate ROBOT=ev3-base`, `test-gate-mutants` |
| `sim-duck`, `sim-nxt`, `sim-ev3`, `sim-savemap` | the core-path test per robot (ADR-0040 decision 7): `test-core-path ROBOT=…` |
| `nxt-programs`, `nxt-image` | `build-brick-programs ROBOT=…`, `build-gate-image` |
| `duck-model-fetch`, `duck-mujoco-version`, `duck-model-sha` | `fetch-simulator ENV=pollen`, `show-simulator ENV=pollen` |
| `robots-duck`, `robots-lego`, `screenshots-nxt` | `build-robot ROBOT=…`, `screenshots-gate` |
| `test-duck`, `test-lego` | `test-robot ROBOT=…` (a robot's own package's tests) |
| `test-nxt-page`, `nxt-image-run` | `test-gate-pages`, `run-gate-image` |
| `test-lego-connector`, `test-simhost-nxt` | `test-connect`, `test-host` |
| `control-sync`, `control-up`, `test-control`, `viewers`, `render-up` | `sync-mission-control`, `up-mission-control`, `test-mission-control`, `up-viewers`, `run-render` |

Makefile variables follow the same rule: `NXT_DIR`, `EV3_DIR`, `NXT_PY`, `DUCK_VENV` and `DUCK_RL_*`
become per-component (`GATE_DIR`, `GATE_PY`) or per-robot values read from `robots/<robot>/`.

**Packages:** `labrunner` → `outpost_runner`; `simhost` → `outpost_host`; `legoconnect` →
`outpost_connect`. `nxt_lab` is split: the gate server becomes `outpost_gate`, the MuJoCo world
goes to the host's `mujoco` adapter, and the NXT-only parts go to `robots/nxt-shooterbot/` (the
brick link, its configuration, its recorder and its page). A robot's own package stays in its
folder: `duck_lab` → `robots/duck/src/duck/`. `runfile`, `navcore`, `robotgate`, `missions`, `worldmodel`,
`mission_control` and `observatory` carry neither "lab" nor a robot and stay. Folders:
`~/.config/outpost/`, `~/.local/state/outpost/`.

**Ports:** one default per role, never shared:

- Mission Control 8060;
- the Observatory 8070 (render 8071);
- the host service 8050;
- each robot's environment entry names its gate, referee and truth ports;
- the code defaults no longer collide (both gates on 8001 today).

## 5. Consolidations

Ranked by what they remove against their risk. Each goes in under the before and after rule
(AGENTS.md rule 5) where it can move a robot.

| # | Consolidation | Removes | Risk | When |
| --- | --- | --- | --- | --- |
| 1 | **Host service** owns bring-up, restart at a start pose, the lock, host checks (ADR-0040 decision 11) | manual sequences, stack-assembling tests, `sim-lock` and `host-check` as separate tools | medium | phase C |
| 2 | **One LEGO approach**: one simulator adapter, one truth port, one Mission Control adapter, one test (ADR-0040 decision 10) | `simhost/nxt.py` + `ev3.py` duplication, the EV3's `sim.truth`, the `nxt.py` + `ev3.py` adapters | medium | phase C |
| 3 | **No robot files in Mission Control**: the robot from the library, the environment from the hosts | `robots.*/*.json` (two forms), the third copy of gate addresses and speeds | medium | phase C |
| 4 | **The rename** (section 4), in two parts (decision 5): the global names first, the commands that survive after phase C | four naming schemes, five prefixes, the flag collisions | low (mechanical) but wide, and it touches production (the Mac mini) | B1 before C, B2 after |
| 5 | **One gate rules implementation**: nxt-web's gate on `robotgate` | nxt-web's own lock (`nxt_lab/lock.py`) | high (safety rules); pinned by the gate's tests and a before and after | phase F |
| 6 | **Mission Control's wire** in its own module | `nxt.py:24` importing the duck adapter's private `_Wire` | low | with 2 |
| 7 | **One scene model** in `runfile` | `labrunner/scene.py`'s and `nxt_lab/world.py`'s models, raw JSON reads in the Observatory | medium (the navigator may not import it: ADR-0022) | phase F |
| 8 | **Generic run tools to the Observatory, robot parts by name** | generic tools in `robots/duck/src` | low to medium; see below | B2 |
| 9 | **One `Rpc`**; the learned controller's flags in `navcore` | two copies each | low | B1 |
| 10 | **One gate app**; the MuJoCo world into the host's `mujoco` adapter library | the unchecked `ev3-gate` → `nxt_lab` import, the duck's gate living in the runner | low | with 2 |
| 11 | **Retire** `robots/lego`, `nav2/`, the aliases, `miniview`, `MINIVIEW_*`; archive the duck's one-off probes | dead weight | low | B1 |
| 12 | **One run writer per run** (ADR-0022 decision 3: the referee writes the run) | nxt-web's recorder and `duck-record` as separate writers of judged runs | medium | phase F, after 7 |
| 13 | **Scene to physics** (four builders) | not proposed now: each targets a different engine; revisit with Gazebo | — | later |

**Item 8, tool by tool** (the advisor, 2026-12-11):

- `to_rerun` and `record` read only the run file: they move as they are.
- `replay` imports the duck's ToF plugin and profile (`replay.py:24-25`), and `miniview` imports the
  duck's apartment layout (`miniview.py:35`). They move once the plugin is loaded by the robot's name
  and the layout comes from the run's scene.
- `site_cli` (`duck-site`) uses `worldmodel`, which Mission Control may not import. It becomes
  Mission Control API calls, with the site logic staying behind the API.
- The Observatory's import boundary (`{runfile}`) is widened only if a tool needs it. Any widening is
  named in ADR-0041.

## 6. Files: what describes a robot, a machine, a run

**Per robot:**

- `robots/<robot>/robot.json` describes who the robot is and how it runs:
  - its name and label;
  - its gate program and connector;
  - its navigator command and plugins;
  - the simulators it supports;
  - its meshes;
  - `stand_z`.

  It merges `registration.json` with today's `robot.json`, and every robot gets one.
- `robots/<robot>/profile.json` holds every value (AGENTS.md rule 1).

Generated files stay (`robot.urdf`, `robot.xml`), and so does the generator's input
(`kinematics.json`). Three files go:

- `calibration/sim.json`, a copy of the profile;
- nxt-web's `config.json`, into the profile;
- the Observatory's `video/robots.json` duck block, read from `robot.json`.

**Per machine, one file:** the installation. It has one entry per robot and environment, holding:

- its simulator fields: scene, start, simulator checkout;
- its ports;
- the gate's address, written once.

The host file goes. Neither file ever holds a robot's speed or geometry.

**Per run:** names the robot, environment, simulator, engine, profile checksum, scene checksum and
build. Recorded runs keep the strings they were written with: `kind: pollen-duck-sim` stays in a run
from before the rename. The run format's version does not change: `environment`, `simulator` and
`engine` are new optional fields (ADR-0034 decision 3), and the Observatory shows old values as
data, unmapped (ADR-0041 decision 10). The same applies to recorded outputs in robotics-evals.

## 7. Order (decision 5, option c)

1. **Designs:** this proposal, ADR-0041 and the amended ADR-0040, reviewed and accepted.
2. **B1, the global names:** the prefix, the environment variables, the config and state folders,
   the packages, and items 9 and 11, across this repo and robotics-evals, microduck-nav and the
   homelab. The production deploy on the Mac mini (`scripts/deploy.py`, the compose files) goes
   with a rollback and the operator's go. Commands keep their old names for now, and so do the
   host-file and simulator-lock variables, which the fix removes.
3. **C, the core-path fix** under those names: consolidations 1, 2, 3, 6 and 10.
4. **B2, the commands that survive,** the Make targets, the flags, and item 8.
5. **D, the test runs** (RFC-0045), then **E, RFC-0044** (step 0, then its steps).
6. **F:** items 5, 7 and 12, each with its own before and after.

## 8. The operator's decisions, 2026-12-11

1. The project name is **outpost**.
2. One command per component (`outpost-runner challenge`), not an umbrella: each project keeps its
   own venv.
3. Simulators are named by program (`mujoco`, `pollen`, later `gazebo`), with the engine recorded
   separately. Old runs keep their recorded names as history.
4. `nav2/` is removed; git keeps it.
5. The rename is split: global names first, the core-path fix on them, then the commands that
   survive.
6. `mcp` is approved for the runner, pinned as in the two apps. Whether passes are driven from
   Mission Control or the runner is settled in RFC-0045's rewrite.
7. Mission Control asks the host service for environments and bring-up: ADR-0040 decision 11.
