# AGENTS.md — robotics-lab

This file layers on top of the operator's global AGENTS.md (`~/.config/AGENTS.md`). **Never
duplicate, never contradict** the global rules. It holds only what is specific to this repo: the
lab's core model, its invariants, and where things are written down. Claude Code reads it through
[`CLAUDE.md`](CLAUDE.md); other harnesses read it directly. If a global rule conflicts with this
repo's reality, state the deviation here with its reason.

---

## Project overview

A simulator-first lab for robot autonomy. Robots come from a library, each described by its
profile; they are driven in a simulator first and on the real robot last. **Mission Control**
operates them, the **Observatory** records and replays every run, a challenge course and scenario
sets evaluate a navigator against the simulator's truth, and learned controllers are trained
elsewhere and evaluated here against the rules they would replace. The real robots: a LEGO NXT, a
LEGO EV3 and Pollen's Microduck ("the duck"). Docs site: <https://chipi.github.io/robotics-lab/>.

---

## The core model — GROUND TRUTH, never re-derived from the code

The operator's model of the lab (2026-12-11). Every design is checked against it; code that
does not fit it is a bug, not a second design.

1. **A library of robots.** A registered robot is `robots/<robot>/` with a `registration.json`:
   its profile (`profile.json`), its plugins, its models and meshes. (`robots/ev3-track3r` and
   `ev3-spike3r` have no registration yet; `robots/lego` and `robots/ldraw` are shared parts, not
   robots.)
2. **One or more simulators.** MuJoCo for the LEGO robots (ADR-0039), Pollen's simulator for the
   duck, more later. A simulator is a host kind (ADR-0027, RFC-0021, RFC-0028).
3. **Mission Control drives missions** with a selected robot in a selected simulator, or on the
   real robot. The operator chooses a robot, then one of its environments (a simulator its
   registration supports, or `real`); underneath, the installation keeps one entry per robot and
   environment (ADR-0040, Accepted, not built; today a robot file binds both,
   `apps/mission-control/src/mission_control/robots.py:668-684`). Mission Control gives the goal
   to the robot's `lab-nav-server`; the navigator runs it. Test runs (RFC-0045's passes) give
   their goals to the same `lab-nav-server` over the same API, without Mission Control.
4. **Every run lands in the Observatory**, with what produced it.

Test runs, challenges, before and after comparisons and the Workshop's benches use the same
bring-up, placement and navigator path. A path that works only in a test, a script or a runner that
assembles its own stack is a gap in the core path, fixed there, not a second way to run. The
runner's batch courses (`lab-challenge` and the others) are the evaluator's path to the same
navigator; they must use the same bring-up and placement, not their own.

**Known gaps (2026-12-11):**

- Nothing brings a simulated robot up for an operator: the NXT's and EV3's navigator runs exist
  only in tests that assemble the stack (`apps/mission-control/tests/test_nxt_navigator_sim.py`);
  the duck's goal path through Mission Control works (`apps/mission-control/tests/sim_duck.py`), its
  bring-up is a manual sequence.
- Nothing places a simulated robot at a goal's start: `lab-nav-server` takes the goal's
  `start_pose` but never resets the simulator there; only a host-file edit and `simhost reset` move
  the robot.
- The host file is one per machine (`ROBOTICS_LAB_HOST`), so one simulated robot at a time.

The plan to close these: [`docs/wip/CORE-PATH-PLAN.md`](docs/wip/CORE-PATH-PLAN.md).

---

## Project-specific rules

1. **The profile is the only source of a robot value.** A speed, a turn rate, a sensor's mount or
   cone, a margin, which learned model runs: they reach the code only through the profile, merged
   for `sim` or `real` (`runfile.profile.load_profile(path, variant)`, the path and variant from
   `runfile.registry.profile_file(name)` and `registry.variant(name, default)`). A constant in code,
   a command-line flag, a robot file, a host file or a calibration file that sets one is a bug.
   The simulator and the real robot share one value until a real measurement separates them
   ([RFC-0044](docs/rfc/RFC-0044-simulator-and-real-values.md), Draft).
2. **The navigator sees only what a real robot gives it** (ADR-0022). No simulator truth, no host
   file, no installation file, no scene file reaches it. Kept by three checks: the import table
   (`scripts/check_boundaries.py`: `navcore` may not import `simhost`), `FORBIDDEN_MODULES` (the
   installation, the registry, the scene file), and `lab-nav-server`'s count of connections to the
   truth (`truth_connections`, `libs/runner/src/outpost_runner/navapi.py`). A simulator-only
   method on a robot's gate port is a hole in the third: the EV3's `sim.truth` was one, moved to
   its own port (ADR-0040 decision 8).
3. **Which package may import which is a rule, checked by `make check-boundaries`**
   (`scripts/check_boundaries.py`). Mission Control imports only `robotgate`, `runfile` and
   `missions`, and never opens the data folder or the index: it reads runs through the
   Observatory's API. A gap the boundary exposes is closed by an interface, never by an exception.
4. **Built and decided are kept apart.** A document says whether what it describes is built.
   Code that disagrees with an accepted document is a bug in one of them.
5. **A change that can move a robot's behaviour is compared before and after**, the same runs on
   both sides (`docs/wip/EV3-NOPATH.md` is the worked example). What the comparison needed and the
   Observatory could not show is recorded there.
6. **Robot hardware is the operator's.** Never move a real robot, run a calibration session or
   change a real profile variant without the operator's go in this conversation. Simulators run
   under `scripts/sim-lock`; the `sim-run` skill covers the duck's simulator only.
7. **Learned controllers are the simulator's** until the real-robot safety review (ADR-0028
   decision 6); a model is named by its checksum, never by a path or "the newest".

---

## Stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Language | Python 3.10+, standard library first | every project in the repo |
| Packages | one `uv` project per app, lib and robot, each with its own lock and venv | `make *-sync` |
| Simulators | MuJoCo (LEGO), Pollen's duck simulator (pinned, `robots/duck/sim/pollen-pins.json`) | ADR-0039, RFC-0021 |
| Run format | MCAP plus a JSON record (`libs/runfile`) | the Observatory reads it |
| Tests | each project's own tests, run by Make; Playwright for pages | `make ci-fast` every push, `make ci` every merge |
| Docs | MkDocs Material, strict build, markdownlint | `make docs-validate` |
| CI | GitHub Actions | the `chipi` standard |

---

## Code layout

| Path | What |
| --- | --- |
| `apps/mission-control/` | Mission Control: robots, goals, STOP, its page, HTTP API and MCP |
| `apps/observatory/` | the Observatory: the run index, replay, its page, API and MCP |
| `apps/nxt-web/`, `apps/ev3-gate/` | the LEGO bricks' gates and their MuJoCo simulators |
| `libs/runfile/` | the run format, profiles, the profile store, the installation file |
| `libs/runner/` | the navigator server (`lab-nav-server`), the runner's courses, scenario sets |
| `libs/simhost/` | simulator hosts: one kind per simulator, `simhost reset` |
| `libs/navcore/`, `libs/legoconnect/`, `libs/gate/` | the robot-neutral navigator, the LEGO connector, the gate protocol |
| `libs/missions/`, `libs/worldmodel/`, `libs/web/` | goals and planning, geometry, the shared web pieces |
| `robots/<robot>/` | the robot library: profile, registration, meshes, models; the duck's own code |
| `scenes/` | simulated worlds |
| `scripts/` | checks (`check_boundaries.py`), `sim-lock`, host setup |

---

## Where to look — read these before answering, do not re-derive

| If the question is about… | Read, in this order |
| --- | --- |
| How the pieces fit, who owns what | [`docs/architecture.md`](docs/architecture.md) (check its date against the code), then the ADR it names |
| Where the work stands, what is next | the newest `docs/wip/HANDOVER-*.md`, then [`docs/wip/README.md`](docs/wip/README.md) |
| A robot's values | its `robots/<robot>/profile.json`, [RFC-0044](docs/rfc/RFC-0044-simulator-and-real-values.md), [`docs/wip/ROBOT-DEFAULTS.md`](docs/wip/ROBOT-DEFAULTS.md) |
| Simulators and hosts | ADR-0027, ADR-0039, RFC-0021, RFC-0028 |
| Mission Control | `apps/mission-control/CONTRACT.md`, RFC-0014, RFC-0030 |
| The navigator and its contract | `libs/runner/CONTRACT.md`, RFC-0038 |
| Learned controllers | ADR-0028, `docs/wip/LEARNING-ARC-PLAN.md` |
| Running a simulator, a batch, reading a run | the skills in `.claude/skills/` (`sim-run`, `challenge-batch`, `robotics-run-read`, `dgx-training-run`) |
| What every command does | [`docs/guides/command-line.md`](docs/guides/command-line.md) |
| Which document holds what | [`docs/process.md`](docs/process.md) |

---

## Named ADR anchors

- [ADR-0022](docs/adr/ADR-0022-the-truth-rule.md) — the truth rule: the navigator sees only
  what a real robot gives it.
- [ADR-0027](docs/adr/ADR-0027-simulator-first.md) — simulator first; a simulator is a host kind.
- [ADR-0028](docs/adr/ADR-0028-the-learning-lifecycle.md) — the learning lifecycle.
- [ADR-0039](docs/adr/ADR-0039-lego-simulated-in-mujoco-only.md) — the LEGO robots in MuJoCo only.

---

## Commands

- `make ci-fast` is what every push must pass; `make ci` is the merge gate (`make help` lists the
  targets each runs).
- `make check-boundaries` after moving an import.
- `make docs-validate` for any change under `docs/`, `mkdocs.yml` or a Markdown file.
- Simulators only under `scripts/sim-lock -- <command>`.

---

## What overrides this file

- A direct instruction in chat; a one-off ask is not a new default.
- The operator's global AGENTS.md for universal rules: this file only narrows or adds.
- Persistent memory of the operator's preferences.
