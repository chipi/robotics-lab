# ADR-0041 — One ecosystem, one naming: outpost, components by role, no robot names in commands

**Status:** Accepted, 2026-12-11, by the operator, after the advisor's review. Items marked "(the
operator)" were the operator's own choices; the rest were proposed and accepted with the ADR. An
architecture ADR. Nothing is renamed.
**Date:** 2026-12-11
**Context documents:** [the target architecture](../wip/TARGET-ARCHITECTURE.md) (the proposal this
records, with the advisor's review applied), [the inventory](../wip/CONSOLIDATION-INVENTORY.md) (the
evidence), [ADR-0040](ADR-0040-the-core-path.md) (the core path),
[ADR-0022](ADR-0022-the-truth-rule.md), [ADR-0027](ADR-0027-simulator-first.md),
[ADR-0034](ADR-0034-one-version-of-each-file-format.md)

## Context

The system grew piece by piece. The inventory (2026-12-11) found:

- about 30 commands under four naming schemes (`lab-*`, `duck-*`, plain names, `lego-connect`);
- 89 Make targets under mixed grammars;
- five environment-variable prefixes;
- `--host` meaning a host file, a bind address or an ssh address, depending on the command;
- up to seven files describing one robot;
- "robot" spelled as seven different strings for one robot;
- `kind` meaning five different things.

The word "lab" names nothing in the system (the operator: "this is not a lab"), and commands named
after robots (`duck-record`, `nxt-web`) make adding a robot a matter of new commands. More robots
and simulators are planned (the Track3r, the Spike3r, Gazebo), so the names must hold for them.

## Decision

1. **The system is called outpost** (the operator, 2026-12-11). The name appears only where a name
   must be unique on a machine:
   - the commands of components with generic names (`outpost-runner`, `outpost-host`,
     `outpost-gate`, `outpost-connect`);
   - the packages `outpost_*`;
   - the folders `~/.config/outpost/` and `~/.local/state/outpost/`;
   - machine-wide environment variables (`OUTPOST_*`).

   Mission Control and the Observatory keep their names. The repository's name and the docs site's
   address are not changed by this ADR.
2. **No command, Make target, environment variable or package carries a robot's name or "lab".** A
   robot is always a value: `--robot`, `ROBOT=`, `robots/<robot>/`, files, runs. A robot's own
   package lives in its folder (`robots/duck/src/duck/`), the one place its name is its role. So
   the NXT-only parts of nxt-web go to `robots/nxt-shooterbot/` (the operator, 2026-12-11): the
   brick link (`robot.py`), its configuration, its recorder and its page. Only the gate server
   and the MuJoCo world become generic (`outpost_gate`, the host's `mujoco` adapter). A
   simulator's name appears only as an adapter module inside the host library, never in a
   command, a target or a variable. Mission Control is named "Mission Control" everywhere, and
   "control" is not a third name for it (`sync-mission-control`, not `sync-control`).
3. **One word per concept,** as defined in the target architecture's section 2: robot, profile and
   variant, environment, simulator, engine, host, gate and gate program, connector, navigator,
   payload, referee (with the evaluator as its judging part), runner, placement, dock, run, mission,
   goal, scene, site, adapter. `kind` is never again used for a robot or a simulator.
4. **One command per component, `component verb`** (the operator): `outpost-runner challenge`,
   `outpost-host up`, `outpost-gate --robot R --env E`, `mission-control serve`, `observatory
   serve`. There is no umbrella command, because each project keeps its own venv and an umbrella
   would have to launch commands across them. The full mapping is in the target architecture's
   section 4.
5. **Flags have one meaning each:**

   | Flag | Means |
   | --- | --- |
   | `--robot` | a registered robot |
   | `--env` | an environment |
   | `--bind host:port` | where a server listens |
   | `--data` | the data folder |
   | `--out` / `-o` | where output goes |
   | `--gate` | a gate's address |
   | `--client` | a client's name |
   | `--fake` | the test double |
   | `--json` | machine output |

6. **Environment variables:** `OUTPOST_` for machine-wide settings; `MISSION_CONTROL_` and
   `OBSERVATORY_` for each app's own. A robot-specific variable becomes a profile or `robot.json`
   value.
7. **Make targets are `verb-component`,** with the robot as a variable (`make test-gate
   ROBOT=ev3-base`).
8. **Simulators are named by program** (the operator): `mujoco` (ours, on MuJoCo), `pollen`
   (Pollen's, also on MuJoCo), later `gazebo`. The engine is recorded separately in each run. An
   environment is a simulator's name or `real`. A simulator environment uses the profile's `sim`
   variant; `real` uses its `real` variant.
9. **Two files per robot:**
   - `robot.json` (who it is and how it runs), merged from `registration.json` and today's
     `robot.json`; every robot gets one;
   - `profile.json` (every value).

   Generated models stay. One file per machine, the installation, with an entry per robot and
   environment; the host file goes.
10. **Recorded runs keep their history, with no version bump** (the operator's decision 3,
    reconciled with ADR-0034). The run format's version stays.
    - New runs add the optional fields `environment`, `simulator` and `engine`. ADR-0034 decision 3
      needs no version for optional fields.
    - `kind` keeps the string each run was written with (`pollen-duck-sim` in an old run).
    - The Observatory shows those values as data and maps nothing: no conversion code, no
      re-import.
11. **The rename runs in two parts** (the operator):
    - **First the global names:**
      - the prefix, the variables, the folders and the packages;
      - with them, the retirements in 12 and the duplicate `Rpc`.

      Two exemptions: the host-file and simulator-lock variables (`ROBOTICS_LAB_HOST`,
      `ROBOTICS_LAB_SIM_LOCK*`) are not renamed here, because the core-path fix removes them.
    - **Then the core-path fix** (ADR-0040), written under those names.
    - **Then the commands, targets and flags that survive it.**

    This way no command, robot file or host file the fix deletes is renamed first. The package
    rename is a prefix change, and it does carry modules the fix later merges or moves: simhost's
    `nxt.py` and `ev3.py`, the runner's `gate.py`, nxt-web's MuJoCo world. The production deploy on
    the X3 (this machine) is renamed with a rollback and the operator's go. No other repo changes:
    robotics-evals, microduck-nav and the homelab only cite this repo's module paths in comments and
    dated documents, and import nothing from it (checked 2026-12-11).
12. **Retired:**
    - `nav2/` (the operator; git keeps it, and a ROS navigator would return as one in a ROS
      environment);
    - `robots/lego`;
    - the `duck-*` deprecated aliases;
    - the `miniview` command and `MINIVIEW_*`;
    - the `viewer-*` Make aliases.

## Consequences

### Positive

- Adding a robot or a simulator adds values and an adapter, not commands.
- A flag means the same thing everywhere; an agent or operator reading one command can read all.
- No command is renamed twice, and nothing the core-path fix deletes is renamed first.

### Negative

- Every command, package and variable changes. The rename touches every machine's folders and the
  production deploy, and each machine needs the operator's go.
- Old runs carry the old simulator names; reading the history needs the table in the target
  architecture's section 2.
- For about one phase (the core-path fix), the commands keep "lab" names while the packages and
  folders are already renamed.

### Neutral

- The duck's run tools move to the Observatory tool by tool (target architecture, section 5, item 8).
  The ones that use the duck's plugins move once those load by the robot's name.

## Alternatives considered

- **No project name, role names only** (`runner challenge`): clashes on a shared machine (`runner`,
  `go`).
- **A `robot-` prefix:** long, says nothing distinctive.
- **One umbrella command** (`outpost runner challenge`): needs a dispatcher across venvs.
- **Renaming everything before the core-path fix:** renames code the fix deletes (the two LEGO
  simulator adapters, the robot files, the host file).
- **Converting old runs to the new names:** forbidden by ADR-0034; it would rewrite history.
- **Raising the run format's version:** under ADR-0034 a reader refuses other versions, so every
  old run would be locked out or re-imported.

## Not checked

- Package indexes for an existing `outpost` package (it matters only if one is installed beside it).
- The Make mapping (target architecture, section 4) covers the robot-named targets found by grep,
  including `test-duck`, `test-nxt-page`, `test-lego`, `test-lego-connector`, `test-simhost-nxt`,
  `nxt-image-run` and the variables `NXT_DIR`, `EV3_DIR`, `NXT_PY`, `DUCK_VENV`, `DUCK_RL_*`. It was
  not checked against a full parse of the Makefile.
