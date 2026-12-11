# Consolidation: the inventory (evidence)

**Status:** Evidence, 2026-12-11. Three read-only surveys of main (commands, configuration files,
components), condensed. The proposal built on it: [TARGET-ARCHITECTURE.md](TARGET-ARCHITECTURE.md).
Counts are `grep -c` or `wc -l` estimates; "no reader found" is a fact about the grep, not proof.

## 1. Commands and entry points

**About 30 console commands, four naming schemes.**

- `lab-*` (libs/runner, 13): `lab-challenge`, `lab-eval`, `lab-explore`, `lab-go`, `lab-nav-server`,
  `lab-gate`, `lab-link`, `lab-scenarios`, `lab-rooms`, `lab-score-sheet`, `lab-measure-cpu`,
  `lab-measure-range`, `lab-measure-walk` (`libs/runner/pyproject.toml:22-33`).
- `duck-*` (robots/duck, 6 live): `duck-record`, `duck-to-rerun`, `duck-site`, `duck-replay`,
  `duck-model`, `duck-world`; plus 6 deprecated aliases (`duck-go`, `duck-eval`, `duck-explore`,
  `duck-rooms`, `duck-challenge`, `duck-gate`) that print "X is now lab-X"
  (`robots/duck/pyproject.toml:29-40`, `labrunner/aliases.py`).
- Plain: `mission-control` (serve, token, mcp), `observatory` (19 subcommands), `simhost` (show,
  init, reset, down), `nxt-web`; `miniview` is the Observatory's old name, still installed.
- `lego-connect` (libs/legoconnect).
- Not installed but run: `ev3_gate.py`, `duck_lab/miniview.py` ("duck-pic", documented, no entry),
  `duck_lab/nav/server.py`, `payload.py`, `scripts/deploy.py`, `scripts/sim-lock`, `host-setup`,
  `host-check`, Pollen's `duck-sim`.

**Makefile: 701 lines, 89 targets, mixed conventions.** `test-control` / `test-control-page` /
`test-control-image` against `test-observatory-pages` (plural); the NXT's unit test is
`test-unit`; sync is a suffix (`control-sync`) where test is a prefix; lifecycle words differ
(`control-up`, `control-run`, `render-up` in the foreground, `nxt-web`, `stack-up`, `viewers` with no
`-up`); aliases "until next release" (`viewer-up`, `viewer-down`, `test-viewer`).

**Environment variables, five prefixes:** `ROBOTICS_LAB_` (HOST, INSTALLATION, SIM_LOCK,
SIM_LOCK_HELD, SIM_LOCK_TIMEOUT), `OBSERVATORY_` with the old `MINIVIEW_` still read
(`runfile/env.py:5-14`), `MC_` (not `MISSION_CONTROL_`), `NXT_` and `NXT_LAB_` (two spellings),
`DUCK_`.

**Same meaning, different flags; same flag, different meaning.**

- `--host` is a host file in 8 commands, a network bind address in 4 (nxt-web, ev3-gate,
  mission-control serve, observatory serve), an ssh address in `lab-link`.
- The data folder: `--data` (observatory, lab-nav-server) against `--miniview-data`
  (lab-challenge, duck-replay, nxt-web), plus `NXT_LAB_DATA`.
- Binding: `--listen host:port` against `--host` and `--port`.
- The robot socket: `--robot-socket`, `--socket`, `--gate`, `--upstream`.
- A client's name: `--client`, `--client-name`, `--takeover NAME`, `--takeover-names FILE`.
- Simulated mode: `--fake`, `--sim` (with `--world`), `--sim-mujoco`.
- Output: `--out`, `-o`, `--dir`, `--state`.

**Several ways to do one thing.** Start Mission Control: `mission-control serve`, `make
control-run`, `make control-up`, `make stack-up`, `scripts/deploy.py up`. View a run: Observatory
views, `duck-pic`, `duck-to-rerun`, `duck-world`, `make rerun-export`, `make video`, `observatory
video`. Record: `duck-record`, `observatory import`, nxt-web's recorder. Score: `lab-eval`,
`lab-rooms`, `lab-challenge`, `lab-score-sheet`. Check a host: `scripts/host-check`, `host-setup`,
`simhost show`, `simhost init`.

**Ports:** Mission Control 8060, the Observatory 8070 (render 8071), `lab-nav-server` 8061, nxt-web
8000 with its gate on 8001, the EV3 gate also 8001 (a collision), simhost truth 7801.

## 2. Configuration and description files

**Per robot, up to seven files:** `profile.json` (values), `registration.json` (navigator command,
profile path, payload, simulator; only 3 of 5 robots have one), `robot.json` (label, backend,
`stand_z`, ports; read by the Observatory and Mission Control's description), `robot.urdf` and
`robot.xml` (generated), `kinematics.json` (input to the LEGO model generator), and the duck's
`calibration/sim.json` (a copy of its profile's sim variant). Mission Control adds a robot file per
instance (`apps/mission-control/robots.*/*.json`): a pointer form (id, label, robot, adapter) and an
older full form that repeats the profile (`robots.nxt`, `robots.ev3`, `robots.example`). nxt-web
has its own `config.json` (ports, sensors).

**Per machine:** `installation.json` (data, index, observatory, state, robots with navigator, gate,
profile, registration, variant, placement, connections, telemetry), `host.json` (one per machine:
kind, robot instance, state, simulator fields, scene, start, connector geometry), the profile store
(`<state>/profiles/<robot>/N.json`), Mission Control's SQLite, the Observatory's index (still in a
folder named `miniview`), the simulator lock file.

**One concept, several files:**

| Concept | Held in | Which wins |
| --- | --- | --- |
| Robot identity | registration `name`, profile `id` and `kind`, the robot file's `id` and `robot`, host `robot` (`duck-a`), the installation key, the run's `robot` | the installation key (registered name); instance names (`duck-a`, `nxt-1`, `ev3-mj-1`, `duck-sim`) are separate strings |
| Speed | profile `locomotion`, factsheet, robot file `adapter`, `calibration/sim.json` | robot file, then profile, then factsheet (RFC-0044 P1, P2) |
| Gate address | installation `gate` / `connections`, host `sockets` or `nxt_web.gate` / `ev3_gate.gate`, robot file `adapter.gate` | Mission Control and the runner use different orders (`duck.py:497`, `labrunner/robots.py:70`) |
| Navigator address | installation, robot file, code default 8061 | robot file, then installation, then default |
| Scene | `scenes/apartment/scene.json`, its copy in the data folder, host `scene`, the duck's `apartment_layout.json`, Pollen's model, challenges in code | per kind |
| Start pose | host `start`, `TRUNK_START` in `labrunner/scene.py`, the duck's STAND keyframe | per kind, not resolved |
| Sensors and ports | profile `sensors`, robot file `capabilities`, `robot.json` `ports`, nxt-web `config.json` | the profile for pointer files; nxt-web reads its own |
| `stand_z` | duck `robot.json`, the Observatory's `video/robots.json` twice, the simulator keyframe | each reader its own |

**Names:** "robot" is seven different strings for one robot; `kind` means five things (profile
type, simulator type, scene type, sensor type, object type); `robot.json`, `registration.json` and
"the robot file" are three different things.

## 3. Components

| Project | Lines (src) | Role |
| --- | --- | --- |
| libs/gate (`robotgate`) | 367 | lease, deadman, takeover, STOP rules |
| libs/runfile | 6,492 | run format, profiles, profile store, installation, scenes, JSON-RPC |
| libs/missions | 429 | goals, guardrails, planner |
| libs/worldmodel | 760 | semantic map, sites, relocalisation (no lock file) |
| libs/simhost | 1,405 | host file and simulator kinds |
| libs/navcore | 7,013 | the robot-neutral navigator and its server |
| libs/legoconnect | 654 | the LEGO connector |
| libs/runner (`labrunner`) | 6,504 | `lab-nav-server`, the duck's gate proxy, batch courses, challenges, scenarios, measuring |
| apps/mission-control | 7,863 (+4k JS) | Mission Control |
| apps/observatory | 4,897 | the Observatory |
| apps/nxt-web (`nxt_lab`) | 2,394 | the NXT's gate, web page and recorder; the LEGO MuJoCo world |
| apps/ev3-gate | 713 | the EV3's gate (Python 3.5 on the brick); no project file, outside the boundary check |
| robots/duck (`duck_lab`) | ~3.3k src, ~6.8k `sim/` (91 probes) | the duck's plugins and tools |
| nav2/ | 234 | a Nav2 learning spike; "nothing of ours depends on it" (`README.md:131`) |
| robots/lego | 0 tracked | an orphan: an untracked venv and an empty `src/lego_lab/` |

**Duplicated responsibilities:**

- **The safety rules three times:** `robotgate`; nxt-web's own lock (`nxt_lab/lock.py`, "the same
  rules as robotgate"); `ev3_gate.py`'s own `Gate` (forced by Python 3.5 on the brick; constants
  checked against robotgate by `apps/ev3-gate/tests/test_constants.py`).
- **An identical `Rpc` class** in `labrunner/rpc.py` and `navcore/client.py`.
- **Mission Control adapters:** `ev3.py` subclasses `nxt.py`; `nxt.py:24` imports the duck
  adapter's private `_Wire`.
- **Scenes parsed in four models** (`runfile/scenefile.py`, `labrunner/scene.py`,
  `nxt_lab/world.py`, raw JSON in four Observatory modules) and turned into physics in four or five
  places (nxt-web `mj_scene`, the Observatory's MuJoCo and Blender engines, `simhost/duckworld.py`,
  the duck's `sim/layout.py`).
- **simhost's `nxt.py` and `ev3.py`** near-parallel; `kinds.py:7-19` defers a base class "until a
  third kind".
- **Run writers:** `runfile.mcapio`, `navcore.runlog` (+ the duck's wrapper), nxt-web's recorder
  with `runfile/adapters/nxt.py`, `duck-record`, Rerun exporters.
- **Generic run tooling in the duck's package:** `miniview.py` ("meant for any robot"), `to_rerun`,
  `world`, `record`, `replay`, `site_cli`.
- **The learned controller's flags** defined twice (`labrunner/remote.py:54-63`,
  `duck_lab/nav/controller_args.py`).

**Tests acting as products:** `apps/mission-control/tests/sim_duck.py` (719), `sim_nxt.py` (411),
`sim_ev3.py` (286), `sim_savemap.py` (305), `sim_deployed.py` (181): the `make sim-*` harnesses,
which assemble stacks.

**Layering:** the import table is coherent and has no cycles; the one unchecked edge is ev3-gate's
simulator importing `nxt_lab` (`apps/ev3-gate/ev3_sim_mujoco.py:26-27`); `scripts/` and `nav2/` are
not scanned.
