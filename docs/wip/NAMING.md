# Naming: removing "lab"

**Status:** Decided, 2026-12-11: the operator chose **outpost** (option C), one command per
component, and the rename in two parts. Recorded in
[ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md); the per-component names here are
superseded by [the target architecture](TARGET-ARCHITECTURE.md) section 4, which also removes robot
names (`<p>-duck-gate` below was wrong). Kept as the record of the options. Scope set by the
operator: code and docs only; the GitHub repository (`chipi/robotics-lab`) and the docs site's URL
stay as they are for now.

## Why

The operator, 2026-12-11: "This is not a lab." The word came from the project's first name and
spread into commands, packages, environment variables, folders and prose, where it names nothing:
no component is "the lab". Names should say what each thing is.

## Principles

1. **Name a thing by its role,** not by the project it lives in: a navigator server, a referee, a
   gate, a host.
2. **One name per concept** in code, docs, the UI and commands.
3. **Words the system already uses for something else are not free:** `dock` (where a robot
   starts), `site`, `host` (simhost), `gate`, `run`, `goal`, `mission`, `scene`, `profile`.
4. **Outside names are left alone:** `mjlab_microduck` (Pollen's package), `homelab`, `oklab` (a
   colour space), `label`.
5. **A short, unique project name** is needed wherever a name must be global on a machine: the
   config and state folders, environment variables, command prefixes (all of a machine's commands
   share one namespace).

## What carries "lab" today

| What | Names | Count |
| --- | --- | --- |
| Commands (`libs/runner`) | `lab-nav-server`, `lab-gate`, `lab-challenge`, `lab-explore`, `lab-go`, `lab-eval`, `lab-link`, `lab-scenarios`, `lab-rooms`, `lab-score-sheet`, `lab-measure-cpu`, `lab-measure-range`, `lab-measure-walk` | 13 |
| Python packages (import / project) | `labrunner` / `labrunner`; `duck_lab` / `duck-lab`; `nxt_lab` / `nxt-lab`; `lego_lab` (inside `robots/lego`) | 4 |
| Environment variables | `ROBOTICS_LAB_INSTALLATION` (57), `ROBOTICS_LAB_HOST` (30), `ROBOTICS_LAB_SIM_LOCK` (13), `ROBOTICS_LAB_SIM_LOCK_HELD`, `ROBOTICS_LAB_SIM_LOCK_TIMEOUT` (5 each) | 5 |
| Folders | `~/.config/robotics-lab/` (installation, host files), `~/.local/state/robotics-lab/` (profiles, Mission Control and Observatory state) | 2 |
| Prose | "the lab", "the lab's …" in docs, docstrings, the UI | ~3,000 matches in ~600 files |
| Outside this repo | robotics-evals (41 files), microduck-nav (14), the homelab (3) call the commands or import the packages | 58 files |

## The choice: what the whole thing is called

This decides every global name (commands, folders, environment variables). The per-component names
in the next section follow from it.

### Option A: no project name, role names only

Commands by what they do: `nav-server`, `challenge`, `scenarios`, `explore`. Packages `runner`,
`duck`, `nxt_web`, `lego`. Folders `~/.config/robotics/`, variables `ROBOTICS_INSTALLATION`.

- For: nothing to invent; every name explains itself.
- Against: `challenge`, `explore`, `runner`, `go`, `eval` are common words; on a machine with other
  tools they clash or read as someone else's (a `go` command already exists: the Go toolchain).
  "robotics" as the folder name is broad.

### Option B: a descriptive prefix, `robot-`

`robot-nav-server`, `robot-challenge`, `robot-scenarios`; packages `robot_runner`, `robot_duck`,
`robot_nxt`; folders `~/.config/robot-platform/`, variables `ROBOT_PLATFORM_INSTALLATION`.

- For: descriptive, no invented word, tab-completes as a family (`robot-<tab>`).
- Against: long; "robot-" says nothing that tells these tools apart from any other robot software.

### Option C: a short name of the operator's own

One short word as prefix and package root: `<name>-nav-server`, `<name>_runner`,
`~/.config/<name>/`, `<NAME>_INSTALLATION`. Candidates, each with what it says:

| Name | What it says | Watch for |
| --- | --- | --- |
| `hangar` | where robots are kept, prepared and sent out; fits Mission Control and the Observatory | none known |
| `proving` (a proving ground) | where a robot is proven, in a simulator first, then for real | reads oddly as a prefix (`proving-challenge`) |
| `rig` | a test rig | small, but says testing only, not operating |
| `yard` | a robot yard | weak meaning |
| `arena` | where robots run courses | the challenge course is one part, not the whole |

- For: short, unique, a family name for every tool.
- Against: a word to choose and live with.

**Recommendation:** C, with a name the operator chooses; if none appeals, B. A avoids a decision
but leaves generic command names that will clash.

## Per-component names (whatever the project name)

These come from the roles in the architecture (`docs/architecture.md`, ADR-0040), written with
`<p>` for the project prefix.

| Today | Role | New name |
| --- | --- | --- |
| `labrunner` (package) | runs navigators and judges them: the referee, the batch courses, scenario sets | `<p>_runner` |
| `lab-nav-server` | the referee in front of one robot's navigator: places, runs, judges, records | `<p>-nav-server` |
| `lab-gate` | the duck's gate in front of its body server | `<p>-duck-gate` |
| `lab-challenge`, `lab-explore`, `lab-go`, `lab-eval` | the runner's batch commands | `<p>-challenge`, `<p>-explore`, `<p>-go`, `<p>-eval` |
| `lab-scenarios`, `lab-rooms`, `lab-score-sheet`, `lab-link` | scenario sets, room labels, score sheets, the link probe | `<p>-scenarios`, `<p>-rooms`, `<p>-score-sheet`, `<p>-link` |
| `lab-measure-cpu`, `-range`, `-walk` | measuring scripts | `<p>-measure-cpu`, `-range`, `-walk` |
| `duck_lab` / `duck-lab` | the duck's own code (plugins, navigator kit, tools) | `duck` / `duck` (inside `robots/duck`, the robot's name is enough) |
| `nxt_lab` / `nxt-lab` | nxt-web: the NXT's gate and web UI | `nxt_web` / `nxt-web` (the folder's name already) |
| `lego_lab` | the LEGO robots' shared code | `lego` |
| `ROBOTICS_LAB_*` | the installation file, the host file, the simulator lock | `<P>_INSTALLATION`, `<P>_HOST`, `<P>_SIM_LOCK…` |
| `~/.config/robotics-lab/`, `~/.local/state/robotics-lab/` | per-machine configuration and state | `~/.config/<p>/`, `~/.local/state/<p>/` |
| "the lab" in prose | the whole system | the project name, or "the platform" |

`simhost` stays (ADR-0040 decision 11 makes it the host service). `runfile`, `navcore`,
`legoconnect`, `robotgate`, `missions`, `worldmodel`, Mission Control and the Observatory carry no
"lab" and stay.

## How the rename would run (after the choice)

1. **Per machine first:** the folders and environment variables are read on every machine (this
   workstation, the Mac mini, the DGX for training): the rename moves `~/.config/robotics-lab/` and
   `~/.local/state/robotics-lab/` with the operator's go per machine; nothing reads the old names
   afterwards (no fallback kept in code: ADR-0034's rule, no conversion code left behind).
2. **Packages and commands,** one commit per package with its importers, `make ci-fast` green after
   each; `make check-boundaries` with the renamed table.
3. **Other repos in the same pass:** robotics-evals (41 files), microduck-nav (14), the homelab (3),
   each its own change in its own repo.
4. **Prose last,** a reviewed sweep, not a blind replace (`label`, `homelab`, `mjlab_microduck` stay).
5. **Validation:** `make ci` green; a grep for `\blab\b`, `labrunner`, `_lab\b`, `ROBOTICS_LAB`
   returns only the outside names; the docs build strict.

## Open for the operator

1. A, B or C, and in C the name.
2. Whether the commands keep one prefix for all (`<p>-challenge`) or the batch commands are grouped
   under one command (`<p> challenge`, `<p> scenarios`: one entry point, subcommands).
