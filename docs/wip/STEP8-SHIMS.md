# RFC-0038 step 8: remove the shims and stale references (plan)

Plan written 2026-12-10 at origin/main `1cdd24c`, from root-scoped searches (`rg`, excluding
`.venv`, `site/`, `.claude/`). The operator approved the plan and the build in one go.

## What is a shim

Fifteen modules are pure aliases: seven or eight lines that put a `navcore` module in their place
(`sys.modules[__name__] = navcore.x`).

| Old path (file) | Now |
| --- | --- |
| `duck_lab.nav.anomaly` | `navcore.anomaly` |
| `duck_lab.nav.camera` | `navcore.camera` |
| `duck_lab.nav.client` | `navcore.client` |
| `duck_lab.nav.contract` | `navcore.contract` |
| `duck_lab.nav.decision` | `navcore.decision` |
| `duck_lab.nav.explore` | `navcore.explore` |
| `duck_lab.nav.explore_run` | `navcore.explorer` |
| `duck_lab.nav.follow` | `navcore.follow` |
| `duck_lab.nav.frames` | `navcore.frames` |
| `duck_lab.nav.grid` | `navcore.grid` |
| `duck_lab.nav.pace` | `navcore.pace` |
| `duck_lab.nav.side_drops` | `navcore.side_drops` |
| `duck_lab.nav.stuck` | `navcore.stuck` |
| `duck_lab.nav.sweep` | `navcore.sweep` |
| `duck_lab.plugins.interfaces` | `navcore.interfaces` |

Also a shim: `duck_lab/nav/run.py` lines 15 to 20, names re-exported "until step 8"
(`LeaseLost`, `decision`, `NAV_FIXES`, `NO_PROGRESS_S`, `PROGRESS_M`, `STALLED_WHY`, `Progress`,
`goal_ring`, `goal_rings`, `nav_fixes`, `plan_narrowing`, `LOW_CELL_M`, `LOW_FRAMES`,
`FLOOR_CELL_M`, `FLOOR_NEAR_M`, `SWEEP_HORIZON_S`, `TICK_S`, `streams`).

**Real code that stays:**

- `run.py`'s `Navigator`, `host_links`, `load_scale`, `load_tof` and `load_pivot_vx`;
- `body.py` (the duck's joints) and `guardrails.py` (mapd's `lost` reasons). Their re-exported
  names stay too: each module is the duck's own and documents them as its surface;
- `kit.py`, `runlog.py`, `recovery.py`, `server.py`, `calibration.py` and `controller_args.py`;
- `duck_lab.plugins` and its `REGISTRY`.

## Users (163 references)

- **Code to repoint** (8 imports in the duck's source): `world.py:30`, `site_cli.py:11`,
  `miniview.py:34`, `nav/calibration.py:15`, `plugins/__init__.py:15`, `plugins/mapd.py:24-25`,
  `plugins/learned.py:31`, `plugins/duck_walk.py:19-20` and `plugins/duck_head.py:21`.
  `payload.py:15` imports `NAV_FIXES` and `nav_fixes` from `run`.
- **Scripts:** `scripts/golden.py:108,111`; `scripts/stabilize/{nopath_replan,map_agree,
  door_closed}.py`; `nav2/bridge.py:37`.
- **Tests and sims:** 75 references in `robots/duck/tests`, and 34 in `robots/duck/sim`
  (probes). About 15 tests and 11 probes import re-exported names from `run`.
- **Strings:** `robots/duck/tests/test_plugin_direction.py:17-18` names the old paths in its
  `NEUTRAL` and `LOADER` sets; `scripts/test_check_boundaries.py:86,87,106` uses
  `duck_lab.nav.client` as a sample forbidden import. No `mock.patch` or `monkeypatch` string
  names an alias.
- **Comments:** `libs/runner/src/labrunner/{remote,frames,camera}.py`,
  `libs/navcore/src/navcore/{contract,client}.py`, `libs/legoconnect/tests/test_nxt_sim.py:3`
  and `apps/observatory/tests/test_anomalies.py:252`.

## Stale references (no module at all)

`duck_lab.nav.cliff` was removed by `b90731dd` (the numbers moved to the duck's profile), but it is
still named in:

- `apps/observatory/web/shell/eye.js:4`;
- `apps/observatory/web/shell/exploredepth.js:12`;
- `apps/observatory/CONTRACT.md:619`;
- `apps/observatory/tests/test_eye_pages.py:25`;
- `scripts/test_check_boundaries.py:93`.

Its pitch offset is now `robots/duck/profile.json` `sensors.tof8x8.mount.pitch_offset_deg`
(read by `duck_lab.plugins.tof8x8`). `robots/duck/sim/phase1_goals.json` names
`duck_lab.nav.evaluate` in an `about` string: recorded data, left as written.

## Recorded data and readers

No run fixture, golden file, profile or JSON stores an alias path. The one JSON reference,
`robots/duck/registration.json:6`, runs `-m duck_lab.nav.server`, which is real code and stays.
So readers keep nothing (ADR-0034 is not engaged), and no lock file or pyproject changes.

## History

These keep the paths as they were when written: `docs/history`, `docs/adr` (the decision
inventory included), `docs/rfc`, `docs/prd` and `docs/wip`. Live docs (the guides,
`architecture.md`, CONTRACT.md files and READMEs) are corrected. The search found live-doc hits
only in `apps/observatory/CONTRACT.md` (the cliff).

## Commits (each green)

1. Repoint the duck's source, scripts and `nav2/bridge.py` to `navcore`, and drop `run.py`'s
   re-exports with their users (`payload.py`, the tests and probes that import them).
2. Repoint the duck's tests and probes, and the strings in `test_plugin_direction.py`.
3. Delete the fifteen alias files.
4. Fix the stale references (the cliff and the comments). `test_check_boundaries.py`'s samples
   name real duck modules (`duck_lab.nav.server`, `duck_lab.nav.kit`).
5. The guard: `scripts/check_boundaries.py` gains a text rule (it is AST-only today and cannot see
   strings) that fails on any of the fifteen old paths or `duck_lab.nav.cliff`. It applies to
   `*.py`, `*.js`, `*.json`, `*.toml`, the `Makefile` and `.github/workflows`, and to live docs
   (CONTRACT.md files, `docs/guides`, `architecture.md`, READMEs). The places allowed to keep them
   are `docs/history`, `docs/adr`, `docs/rfc`, `docs/prd`, `docs/wip` and recorded `about`
   strings. Self-test cases go in `scripts/test_check_boundaries.py`: one hit and one allowed
   place each.
6. RFC-0038: step 8 in Built, and the status "Built" in full, since step 8 is the last step.

## Gates

`make lint` (includes check-boundaries), `docs-lint`, `docs-build`, `test-libs`, `test-duck`,
`test-lego`, `test-ev3`, `test-control`, `test-control-page`, `test-observatory`,
`test-observatory-pages`, `test-run-compat` and `ci-fast`.

A simulator run is not needed: no alias is reached by a string a running stack resolves (the
registration's `program` names `duck_lab.nav.server`, which stays), and the duck's navigator
imports are covered by `test-duck` and `test-control`'s simulated-navigator tests. One duck
`lab-challenge` scenario under `scripts/sim-lock` is optional, as a smoke check.

## Size

About 60 files and 200 lines changed; 15 files deleted.

## Risks

- A probe in `robots/duck/sim` that no test imports breaks silently. `make lint`'s compileall
  catches syntax, not a missing module, so the build runs `python -c`-free import checks of every
  probe (a script that imports each file's module list with `importlib.util.find_spec`).
- `nav2/bridge.py` runs in the Nav2 container, so it is checked by import only.
