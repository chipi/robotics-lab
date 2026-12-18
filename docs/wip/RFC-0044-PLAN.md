# RFC-0044: the build plan and its test plan

**Status:** Accepted, 2026-12-18, by the operator. Drafted 2026-12-11; updated 2026-12-18 with
[the advisor's review](RFC-0044-REVIEW-2026-12-11.md) applied and every path checked against main
`e130ca31`. Step 0 (the reference passes) is built; step 1 is built (2026-12-18, read-only); step 2
is built on its branch (below, "Step 2: as built"), the stores' conversion waiting for the operator.
**RFC:** [RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md), sections 4 (the contracts), 8
(what the build must show) and 9 (the steps). This note holds the detail the steps need: what
changes, which tests are written first, how each step is compared before and after, and how it is
undone. A name marked "to be created by step N" does not exist on main yet; every other path,
command and test name here does.

## What changed since 2026-12-11

The first plan was written before the core path was built. Read these before any step.

| Then | Now |
| --- | --- |
| `robots.nxt/nxt-1.json`, `robots.ev3/ev3-1.json`, `robots.ev3-mujoco/ev3-mj-1.json` | gone. A simulated robot has installation `environments` entries (ADR-0040 decisions 4 and 11; `apps/mission-control/src/mission_control/environments.py`); the real NXT and EV3 are `real` entries on `nxt-shooterbot` and `ev3-track3r`. `apps/mission-control/robots.example/` and `robots.real/` hold the fake and the duck's real robot file only |
| P1 and P2 (speeds from a robot file or a flag) | closed (f8225dca, 0daa7c81); `libs/legoconnect/tests/test_profile_only.py` and `apps/mission-control/tests/test_nxt_registered.py` hold them closed |
| `nxt-web --sim`, `apps/nxt-web/src/nxt_lab/*` | the NXT's brick program is `robots/nxt-shooterbot/src/outpost_brick` (ADR-0041); `apps/nxt-web/` keeps the NXC programs and the Docker files |
| the EV3 gate's world, `apps/nxt-web/tests/test_mj_world.py` | the MuJoCo world is `libs/mujoco/src/outpost_mujoco` (`WorldParams` in `world.py`, `MjWorld` in `mj_world.py`), tested in `libs/mujoco/tests/test_mj_world.py`; the gate programs share `libs/gateserver` |
| `scripts/sim-lock` | `outpost-host lock -- COMMAND` (`libs/simhost`) |
| `lego-connect`, `nxt-web`, the old runner commands | `outpost-connect`, `outpost-gate --robot R --env E`, `outpost-runner referee`; Mission Control's variables are `MISSION_CONTROL_*` |
| `make control-sync libs-sync nxt-sync duck-sync` | `make sync-mission-control sync-libs sync-gate sync-robots` |
| `make test-lego-connector test-simhost-nxt test-lego test-control test-unit test-nxt-page test-ev3 test-duck` | see the table below |
| `nav2/bridge.py` read the duck's `calibration/sim.json` | gone; `robots/duck/sim/probes/floor_fit.py`, `robots/duck/tests/test_cliff.py` and `test_profile.py` read it |
| a candidate model needs a runner path | the host service takes `profile_version` in `up` for the connector only (`libs/simhost/src/outpost_host/drivers.py`); the referee, the course and `evaluation run` take none (RFC-0045 Amendment 1) |
| the profile store | copied before each deploy (8a70e6a4); this machine's store, `~/.local/state/outpost/profiles`, holds no version file (checked 2026-12-18); the Mac mini's is not checked |
| ad-hoc before and after runs | `outpost-runner evaluation run profile-check` and `evaluation compare`, against the reference passes (below) |

The Make targets a step names, and what each runs:

| Target | Runs |
| --- | --- |
| `make test-libs` | each library's tests, from `LIBS_TESTS`: `libs/runfile/tests`, `libs/legoconnect/tests`, `libs/simhost/tests`, `libs/runner/tests` and the others |
| `make test-mujoco` | `libs/mujoco/tests` (the world and the odometry) |
| `make test-host` | the host kinds, with `libs/simhost/tests/test_nxt_connector.py` |
| `make test-gate` and `make test-gate ROBOT=ev3-base` | the NXT's gate tests (`robots/nxt-shooterbot/tests`) and the EV3 gate's (`apps/ev3-gate/tests`) |
| `make test-robot ROBOT=duck`, `ROBOT=nxt-shooterbot`, `ROBOT=ev3-base` | `ROBOT_TESTS` of the duck (`robots/duck/tests`), or the LEGO capability plugins in `libs/navcore` |
| `make test-mission-control` | `CONTROL_TESTS` of `apps/mission-control/tests` |
| `make test-runner-sim` | `libs/runner/tests/test_nxt_navigator_sim.py` and `test_ev3_navigator_sim.py` on MuJoCo |
| `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco`, `ROBOT=ev3-base ENV=mujoco`, `ROBOT=duck ENV=pollen` | not in CI: the core path over HTTP; the simulator is the operator's |
| `make test-evaluation`, `make test-evaluation-goals` | not in CI: a smoke pass |

A new test file joins its Make list (`LIBS_TESTS`, `CONTROL_TESTS` or `ROBOT_TESTS`) in the commit
that creates it; one that is not listed does not run in `ci-fast`.

## The rule for every step

1. Write the step's tests first. Run them on the step's base and keep the failing output: a test
   that passes before the change does not test the change (the "equal today" tests of step 1 are
   the one exception, and say so).
2. Make the change. The step's tests pass; `make ci-fast` passes; docs changes pass
   `make docs-validate`.
3. Where the step moves where a value comes from (steps 4 to 6): the resolved-values dump before and
   after is equal, and the before and after passes are made (below).
4. The commit message carries the failing-then-passing test output, the dump comparison and the
   pass comparison's table. EV3-NOPATH.md's "What comparing two runs needed" gets a line for what
   the comparison needed.
5. Push, then watch CI on the pushed commit until it is green.

## The two techniques the tests use

- **Equality:** a consumer's number equals the merged profile's (`load_profile(robot, "sim")`).
  It catches a wrong value, not a bypass that happens to agree (the NXT cone: the world's constant
  30 equals the profile's 30).
- **Perturbation:** copy the profile to a temporary folder under the session's scratch (never
  `/tmp`; `scripts/check_test_tmp.py` fails a test that names it), change one value (the cone to
  25 deg, `cruise_mps` to 0.21), start the consumer on the copy, and check it follows. A consumer
  that reads a constant, a flag or another file fails. This is the guard's real test, written for
  every path in RFC section 2's table. A removed flag being a usage error is not evidence by
  itself: it passes without the profile being read; the perturbation test is the evidence.

## Step 1: the inventory and the guard, read-only

### Step 1: changes

- `scripts/check_profile_sources.py` (to be created by step 1): walks `apps/*/src`, `libs/*/src`,
  `robots/*/src`, `robots/*/sim`, `scripts/`, `apps/ev3-gate`, the robot files in
  `apps/mission-control/robots.example` and `robots.real`, every `registration.json`, and the
  installation's entries. It matches an explicit alias table (a flag or file key to the profile key
  it names, for example `--odom-track-width-m` to `localisation.odometry.track_width_m`) and a
  denylist of removed options and keys (`full_speed_mps`, `full_turn_rps`, `battery_empty_mv`,
  `battery_full_mv`, `odom_sprocket_diameter_m`, `odom_track_width_m`, `--sim-params`). It does not
  match constants by name: they are guarded by the perturbation tests. It generalises
  `libs/legoconnect/tests/test_profile_only.py`, which stays. Report mode only in this step
  (exit 0).
- `docs/wip/RFC-0044-INVENTORY.md` (to be created by step 1): the report, each line sorted into the
  RFC's P1 to P9, a new P-number, or "not a robot value" with the reason.
- The resolved-values tests for what agrees today (equality only).

### Step 1: tests, written first

| Test | File | Asserts | On main |
| --- | --- | --- | --- |
| the checker's self-test | `scripts/test_check_profile_sources.py` (to be created by step 1; run from `make lint` as `scripts/test_check_test_tmp.py` is) | fixture files: a parser with `--odom-track-width-m` is reported; a robot file with `full_speed_mps` is reported; a key in the alias table is reported; `us_cone_deg = 30.0` is not; a clean module is not | fails (no script) |
| the adapters, NXT and EV3 base | `apps/mission-control/tests/test_profile_resolved.py` (to be created by step 1; in `CONTROL_TESTS`) | the LEGO adapter made as `environments.py` makes it for each of `nxt-shooterbot` and `ev3-base`, in `sim` and in `real`, has `max_vx` and `max_vyaw` equal to the merged profile's `cruise_mps` and `yaw_max_rad_s` | passes (equal today; stated; `test_nxt_registered.py` already holds the NXT's 0.3 and 1.85) |
| the connector | `libs/legoconnect/tests/test_profile_only.py` (extended) | `settings.load(profile, ...)` has the speeds of the merged sim profile | passes (equal today; stated) |
| the duck's navigator kit | `robots/duck/tests/test_profile.py` (extended) | the kit's ToF mount, pivot and odometry equal the merged sim profile | passes (equal today; stated; the file already holds the sim variant equal to `calibration/sim.json`) |
| the NXT cone, equality | `robots/nxt-shooterbot/tests/test_sim.py` (exists) | the profile's `fov_deg` equals `WorldParams().us_cone_deg` | passes (stated: it is the equality that hides P4) |

**Validation:** the self-test passes; `make lint` and `make ci-fast`; the operator reviews the
inventory before step 2. The inventory may add paths; each joins step 4, 5 or 6.

**Undo:** revert; nothing reads the new files.

### Step 1: as built (2026-12-18)

Built on main `bce4ef17`, read-only: no profile, value or consumer changed.

- `scripts/check_profile_sources.py`, report mode (exit 0), and its self-test
  `scripts/test_check_profile_sources.py` (run from `make lint`). The self-test was written first and
  failed with no script (`ModuleNotFoundError: No module named 'check_profile_sources'`), then
  passed. Its report on main: 21 options (A), 18 file keys (B), 42 constants (C), `nav2/` skipped
  (gone).
- Deviation from the RFC's decision 20 and the changes list above: the report also matches module
  level constants by name (kind C), at the operator's instruction, as leads for the inventory. Most
  are another quantity with the same words (27 of 42); the step-7 guard decides whether any kind C
  rule stays. The alias table and the denylist are in the script.
- [`RFC-0044-INVENTORY.md`](RFC-0044-INVENTORY.md): the 81 lines sorted: P1 (the factsheet part,
  2), P3 (4), P4 (1), P5 (10), P6 (4), P8 (6), P9 (6), a new P10 (10: a robot's number copied as a
  constant beside the profile's key), 38 not a robot value; P2 and P7 none (P7 is not visible to
  the checker). P1 and the speed half of P2 are closed by f8225dca and 0daa7c81.
- The equal-today tests, all passing on main by design:
  `apps/mission-control/tests/test_profile_resolved.py`
  (in `CONTROL_TESTS`: the adapter made as `environments.py` makes it, `nxt-shooterbot` and
  `ev3-base`, `sim` and `real`; `robots.ev3-mujoco/ev3-mj-1.json` is gone, the entry replaces it),
  `libs/legoconnect/tests/test_profile_only.py` (`settings.load` against the merged sim profile) and
  `robots/duck/tests/test_profile.py` (the kit's ToF mount, the pivot creep and the odometry scale).
  The NXT cone's equality was already in `robots/nxt-shooterbot/tests/test_sim.py`.
- A finding the inventory raises, not tested here: the NXT brick's deadman is 0.5 s (`robotd.nxc`,
  `deadman.py`) and its profile says `control.deadman_s` 0.6.
- Next: the operator reviews the inventory; step 2 is not started.

## Step 2: `provenance`, profile_version 4

### Step 2: changes

- `libs/runfile/src/runfile/profile.py`: `PROFILE_VERSION` 4. `provenance` in every block with
  `measured` (RFC 4.1), with its counted numbers and its key-by-key merge in `_merge`; `DERIVED`
  with the duck's `min_passage_width_m`; `models.<interface>.options` (RFC 4.4) accepted, unused
  until step 6a. `_check_version` is unchanged: it refuses any other version.
- All five profiles (`robots/nxt-shooterbot`, `ev3-base`, `ev3-track3r`, `ev3-spike3r` and `duck`,
  each `profile.json`): `profile_version` 4, a `provenance` entry for every counted number, kinds
  from ROBOT-DEFAULTS.md's evidence classes. The NXT's `yaw_gain` text: `chosen`, the rule removed;
  `slowest_mps` and `pivot_done_deg` `chosen` with their rule in `why`. ROBOT-DEFAULTS.md section 7
  marked superseded. Texts edited here still pass `libs/runfile/tests/test_profile_texts.py`.
- The converter (to be created by step 2): a one-off script, not a reader. It converts the repo's
  files and every fixture that holds a profile (`git grep -l '"profile_version": 3' -- . ':!docs'`
  lists them: `libs/runfile/tests/helpers.py`, `test_profile_schema.py` and the profile fixtures
  under `libs/runner/tests`) and each machine's store (`<state>/profiles/<robot>/N.json`, where
  `state` is the installation's). Read how the 2 to 3 bump (32a2ba17) converted the stores and do
  the same. Every number is `assumed`, except a value Mission Control's calibration keep wrote.
  This machine's store has no version file; the Mac mini's is checked by the operator before the
  step lands. The script is deleted when every store is converted (ADR-0034 decision 2: no
  conversion code stays behind).
- The duck's own reader (`robots/duck/src/duck/profile.py`) takes `profile_version` from the file:
  no change expected, covered by `robots/duck/tests/test_profile.py`.

### Step 2: tests, written first (`libs/runfile/tests/test_profile_schema.py`)

| Test | Asserts |
| --- | --- |
| missing entry | a block with `measured` and a counted number not in `provenance` is refused, naming the path |
| counted numbers | an error-budget term's `n` has no entry; a list or a table is one entry; a `seed` is `chosen` |
| unknown kind | `"cruise_mps": "guess"` is refused |
| stray key | a `provenance` key that is not a number of the block is refused |
| variant merge | a variant that changes `cruise_mps` without its kind in its own `provenance` is refused; a variant's other numbers keep the base's kinds; a variant's error-budget term replaces the base's whole with its `provenance` |
| derived | `min_passage_width_m` not equal to its function of the merged profile is refused |
| version 3 | a stored version 3 file is refused with the message naming version 4 (ADR-0034 decision 1), not upgraded |
| options | `models.local_controller.options` with an unknown option, or a non-boolean, is refused |
| measured kinds need a record | in step 3's test file: until then no value carries `real-measured` or `sim-measured` |

**Validation:** every repo profile validates; a one-off comparison of every numeric leaf of the
five profiles at the base and at the head (`jq '[paths(numbers) as $p | {($p|join(".")):
getpath($p)}]'`) shows `profile_version` as the only number that changed; every profile checksum
changes (expected: the checksum covers the text). `make test-libs test-robot ROBOT=duck
test-mission-control`. A run recorded before the bump still opens: the Observatory's and the
duck's replay tests (`make test-observatory`, `robots/duck/tests/test_replay.py` in `make test-robot
ROBOT=duck`) pass unchanged on the run fixtures that name a version 3 checksum.

**Undo:** revert. A stored version 4 written on a machine after the change would not read on
version 3, so the step lands with no store write in between, and each store's pre-conversion copy
is kept until the step has been green for a day.

### Step 2: as built (2026-12-18)

Built on main `77707387`, branch `rfc0044-step2`. No value changed; no simulator was run (none was
needed: the resolved values are equal, so an evaluation would compare a robot with itself).

- `libs/runfile/src/runfile/profile.py`: `PROFILE_VERSION` 4; `KINDS`; `provenance` in every block
  with `measured` (a sensor's entry, a nested block with its own `measured` and an error-budget term
  included; `counted` is the rule for which numbers); `_merge` lays a variant's `provenance` on the
  base's key by key, and a number a variant changes or adds must name its kind in the variant's own
  (`_check_moved`); `DERIVED` with the duck's `min_passage_width_m` (checked only for a value whose
  kind is `derived`); `models.<interface>.options` (booleans among `lateral`, `floor`, `pivot`),
  unused until step 6a. `_check_version` is unchanged and refuses version 3 naming version 4.
- The five profiles are in version 4 with 171 entries: 155 `assumed`, 15 `chosen` and 1 `derived`
  (per robot: duck 66, NXT 48, EV3 base 47, Track3r 6, Spike3r 4). No `datasheet`, `real-measured` or
  `sim-measured` yet: no value has a record (step 3), and no ROBOT-DEFAULTS value is class 1 for a
  number in a block with `measured`. `chosen`:
  `slowest_mps`, `pivot_done_deg`, `yaw_gain`, `goal_tol_m`, `reached_m` and a seed, status code or
  count (the EV3 base's `pivot_first_deg` too: its text says so). The NXT's `locomotion` text no longer
  gives `yaw_gain`, `slowest_mps` or `pivot_done_deg` as derived; their rule is in its `why`. A block
  with no `measured` of its own (the duck's `footprint`, `looking`, most of the `tof8x8` entry) carries
  no `provenance`: RFC 4.1 asks for it in a block with `measured` only, and step 7's guard is where
  that is decided.
- Mission Control's calibration keep writes the kind of what it keeps, `real-measured` in the `real`
  variant and `sim-measured` in `sim` (`calibration.py`; `test_calibration_api.py`): without it a keep
  would write a profile the reader refuses.
- The converter, `scripts/convert_profiles_v4.py` (test: `libs/runfile/tests/test_convert_profiles_v4.py`,
  in `LIBS_TESTS`): a one-off, not a reader. Every number `assumed`, except what the calibration keep
  wrote (a `variants.<env>.localisation.odometry` whose `measured` is the keep's line: `scale` and
  `by_speed`, kind by the variant). Idempotent (a version 4 file is left as it is), all or nothing
  (every file converted and validated in memory first), a dry run by default, and it refuses a
  store it does not understand: a stray file or folder, a `current` that names no version, a file
  that is not JSON, not version 3 or 4, or that does not validate once converted. `--apply` copies
  the store to `<store>.before-v4` first and refuses if that copy exists. Delete it when every
  store is converted.
- The two other items of the branch: `scripts/check_notice_pins.py` (the duck's `NOTICE.md` against
  `robots/duck/sim/pollen-pins.json`, with its self-test, in `make lint`), and the "Before and after
  passes" section above, which now names the evaluations in the installation's data folder.
- ROBOT-DEFAULTS.md section 7 is marked superseded; ADR-0034 has a line for version 4.

**The operator's command for each store** (this machine: `~/.local/state/outpost/profiles`, empty on
2026-12-18; the Mac mini's: check it first, `ls` of `<its installation's state>/profiles/*`). From a
checkout at this step's commit or later, on the machine whose store it is:

```sh
cd libs/runfile && uv run --frozen python ../../scripts/convert_profiles_v4.py --store <state>/profiles          # a dry run: lists each file it would convert
uv run --frozen python ../../scripts/convert_profiles_v4.py --store <state>/profiles --apply  # converts; the store as it was is <state>/profiles.before-v4
```

Keep `profiles.before-v4` until the step has been green for a day. Run it before the deploy of this
step, not after: a version 3 file in the store is refused by the reader, naming version 4. A version's
checksum changes with its text, so an exported version's checksum no longer matches its old export.

## Step 3: calibration records

**Changes:** the record format (RFC 4.2); `robots/<robot>/calibration/real/` and `sim/`; `sim/`
records for the duck's values whose `measured` text holds value, stat, n, procedure and date (the
error-budget terms; the pivot's creep and the ToF pitch if their texts hold all five), their
`provenance` `sim-measured`; every other value stays `assumed`. Mission Control's calibration keep
(`apps/mission-control/src/mission_control/calibration.py`) writes `provenance` for the values it
keeps.

### Step 3: tests, written first

| Test | File | Asserts |
| --- | --- | --- |
| shape | `libs/runfile/tests/test_calibration_records.py` (to be created by step 3; in `LIBS_TESTS`) | each record has protocol, protocol_rev, date, by, robot, conditions, raw, values; each value value, stat, n, tolerance |
| names exist | same | each value a record names is a number in that robot's profile |
| kinds have records | same | each `real-measured` or `sim-measured` value has a record naming it, of the matching folder |
| LEGO battery | same | a LEGO robot's `real/` record has `battery_mv_start` and `battery_mv_end` |
| never read at run time | same | no file under `apps/*/src`, `libs/*/src`, `robots/*/src`, `robots/*/sim` or `scripts/` names a file of a `calibration/` folder (the folder literals, not Mission Control's `/calibration` routes); P5's reader `robots/duck/sim/probes/floor_fit.py` is the one exception until step 5, listed in the test and removed there |
| keep's kind | `apps/mission-control/tests/test_calibration_api.py` (exists) | after a keep, the stored version's `localisation.odometry` has `provenance` for `scale` and for the `by_speed` entry: `sim-measured` for a simulated robot, `real-measured` for a real one (fails: nothing is written today) |

**Validation:** `make test-libs test-robot ROBOT=duck test-mission-control`. No running code path
touched.

**Undo:** revert.

### Step 3: as built (2026-12-18)

Built on origin/main `8c51a289`, branch `rfc0044-step3`. No value changed (the resolved-values dump
of every robot, sim and real, minus `measured`, `why`, `provenance` and `profile_version`, is equal
before and after); no simulator was run.

- `robots/duck/calibration/sim/2026-12-03-observatory-clearance.json`: the one record. It names the
  three error-budget terms whose `measured` text holds value, stat, n, procedure and date
  (`error_budget.terms.plan_loss_m.value`, `normal_error_m` and `cross_track_m`: p95; n 192 runs,
  then 26,699 ticks twice; `observatory clearance`; 2026-12-03). Their `provenance` is `sim-measured`
  (`assumed` before). The record's fields the text does not hold are marked so: `by` says the text
  names no one, `tolerance` is null (no procedure sets one), `protocol_rev` is 1 (the first record of
  the procedure), and `raw` names baseline A's runs and the findings document, not a path. The
  profile texts are unchanged.
- Left `assumed` for an incomplete text: the pivot's `vx_mps` (the text has the creep, 0.27 m per
  turn, and one sample each at three speeds: no stat or n for -0.06, which its `why` took from a
  trial); the ToF `pitch_offset_deg` (a scan of 0 to 4 deg over 40 runs, 2.5 deg the smallest mean
  error: a fit, no stat of the value, and step 5's); `stand_turn.min_rad_s` (1.1 is 0.05 above the
  first rate that started 10 of 10: a rule on a sweep, no stat); the sim `joints.limits` (the text has
  what the runs saw, p99.9, and the limits are not those); the sim `odometry` and every sensor and
  guard value whose text says "not measured" or is a note. `min_passage_width_m` stays `derived`.
- `libs/runfile/tests/test_calibration_records.py` (in `LIBS_TESTS`): the shape, that each named value
  is a number of the robot's profile in the record's environment, that each `real-measured` or
  `sim-measured` value has a record in the matching folder, the LEGO battery fields (on fixtures: no
  `real/` record exists, nothing being measured on a real robot), and "never read at run time" by
  parsing each file (string constants, not docstrings, comments or Mission Control's routes). The
  plan's one exception, `robots/duck/sim/probes/floor_fit.py`, is listed; so is
  `scripts/check_profile_sources.py` (step 1's inventory, which scans `calibration/*.json` for
  constants and never runs with a robot): the plan did not know of it.
- Mission Control's calibration keep already wrote the kind (step 2: `real-measured` in the `real`
  variant, `sim-measured` in `sim`), so the plan's "fails: nothing is written today" no longer holds
  and no source changed. `test_calibration_api.py` gained the real variant with a table: `scale` and
  the table's entry both `real-measured`, `at_speed_mps` keeping its kind. It was seen failing against
  a keep that wrote `sim-measured` always.

## Step 4: the LEGO paths (P2, P3, P1's rest, P4, P9), one commit each

| Commit | Change | Tests written first (fail on the base) |
| --- | --- | --- |
| 4a odometry keys | `localisation.odometry.sprocket_diameter_m` and `track_width_m` in `robots/nxt-shooterbot/profile.json` and `robots/ev3-base/profile.json`, at the numbers the simulator measures (RFC section 11, decision 3), with `provenance` and a record in `calibration/sim/`; the recorder (`libs/runfile/src/runfile/adapters/nxt.py`) and the Observatory import (`apps/observatory/src/observatory/cli.py`) read them; the host service passes none (`libs/simhost/src/outpost_host/host.py` loses the `connector` geometry); the gate config's `odom_*` keys (`robots/nxt-shooterbot/src/outpost_brick/config.py`) are refused | `libs/simhost/tests/test_nxt_connector.py` (exists; `make test-host`): perturb the profile's `track_width_m`, the connector's odometry follows; a host `connector` block naming the geometry is refused. `apps/observatory/tests/test_nxt.py` (exists): the geometry comes from the profile, a config naming `odom_*` is refused. `libs/mujoco/tests/test_mj_odometry.py` (exists; `make test-mujoco`): `MjWorld.track_geometry` equals the record, and the profile's key, within the record's tolerance |
| 4b lego-connect | `libs/legoconnect/src/outpost_connect/settings.py` reads the profile in the robot's variant (`runfile.registry.variant`), not the base raw; `--odom-sprocket-diameter-m` and `--odom-track-width-m` removed from `cli.py` | `libs/legoconnect/tests/test_settings_profile.py` (to be created by step 4; in `LIBS_TESTS`): a copy of the profile whose `variants.sim` changes `cruise_mps` to 0.21 gives the connector 0.21 in `sim` and the base's in `real` (fails: it reads the base); each removed flag is a usage error (the weak check, beside the perturbation) |
| 4c adapters | `LegoAdapter` (`apps/mission-control/src/mission_control/lego.py`) loses the factsheet fallback: a LEGO robot whose profile lacks `cruise_mps` or `yaw_max_rad_s` is refused, naming what is missing (the Track3r already is, with its profile's reason). The LEGO robot files in `apps/mission-control/tests/test_adapter_contract.py` and `test_robotfile.py` stop carrying `physicalParameters` for the LEGO adapter | `apps/mission-control/tests/test_nxt_adapter.py`, `test_ev3_adapter.py`, `test_nxt_registered.py` (exist): a profile without `cruise_mps` and a factsheet with `maximumSpeed` is refused (fails: the factsheet is used); the Track3r is refused; the perturbation of `yaw_max_rad_s` (exists in `test_nxt_registered.py`) stays green. The real NXT's 1.85 is already held there |
| 4d simulated worlds | `WorldParams.from_profile(profile)` (to be created by step 4d, in `libs/mujoco/src/outpost_mujoco/world.py`): the cone, the range, the body radius and, for the NXT, the speed and the mount come from the merged profile; the NXT's gate (`robots/nxt-shooterbot/src/outpost_brick/web.py`) and the EV3 gate (`apps/ev3-gate/ev3_sim_mujoco.py`) build it from their profile; `--sim-params`, its `REMOVED` note in `world.py` and the sentence in `apps/nxt-web/README.md` go; `us_rays`, `step_s` and `tacho_deg_s_per_power` stay | `libs/mujoco/tests/test_mj_world.py` (exists; `make test-mujoco`): a copy of the NXT's profile with `sensors.ultrasonic.fov_deg` 25, the world built the way the gate builds it, has a ray fan spanning 25 (fails: `from_profile` is missing; a test that builds `WorldParams(us_cone_deg=25)` directly passes today and proves nothing). `robots/nxt-shooterbot/tests/test_sim_mujoco.py` and `apps/ev3-gate/tests/test_sim_mujoco.py` (exist; `make test-gate`): the gate started on the copy follows it; `--sim-params` is refused. The EV3 base's `robot.xml` speed (`no_load_rad_s` and the wheel) and its `ultrasonic` site equal the profile's `cruise_mps` and mount |
| 4e gate constants | tests only: each gate's stop constant equals its profile's `emergency_mm` | `apps/ev3-gate/tests/test_constants.py` (exists): `MIN_RANGE_CM` times 10 equals `emergency_mm` of `ev3-base` and `ev3-track3r`; `robots/nxt-shooterbot/tests/test_deadman.py` (exists): `MIN_CM` times 10 equals the NXT's, and `apps/nxt-web/programs/robotd.nxc`'s `MIN_CM` read as text equals it. Pass today (equal today; stated) |

**Validation:** `make test-libs test-mujoco test-host test-mission-control test-runner-sim`,
`make test-gate`, `make test-gate ROBOT=ev3-base`, `make test-robot ROBOT=nxt-shooterbot`, `make
test-robot ROBOT=ev3-base`, `make check-boundaries`; the resolved-values dump equal before and
after for the simulated robots; `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` and `ROBOT=ev3-base
ENV=mujoco` (not in CI); the pass of the LEGO items (below). 4a is the one place a real robot's
number could move (the gate config's geometry against the profile's): its commit says whether a
real brick's number differs; per RFC section 11, decision 3, it then keeps its own number in a
per-machine version, and the repo's value does not change. Writing that per-machine version, and
reading the real brick's `config.json` to find the difference, are the operator's (AGENTS.md rule
6): an agent proposes the number, the operator writes it.

**Undo:** revert per commit; 4a and 4b go together if 4b is reverted (the connector needs the
geometry from somewhere).

## Step 5: the duck's `calibration/sim.json` (P5)

**Changes:** `robots/duck/sim/probes/floor_fit.py`, `robots/duck/tests/test_cliff.py`,
`robots/duck/tests/test_profile.py` and `robots/duck/tests/test_forget_replay.py` read the merged
sim profile (`duck.profile.load("sim")`); `robots/duck/calibration/sim.json` is removed; step 3's
exception list loses `floor_fit.py`. `test_forget_replay.py`'s `HFOV` and `RANGE` become reads of
`sensors.camera`, and the guard's alias table names them (a grep catches a copy, a perturbation
test does not).

**Tests, written first:** `robots/duck/tests/test_cliff.py`: the simulated sensor's mount follows
a copy of the sim profile with another ToF pitch (fails: the test reads the file);
`robots/duck/tests/test_profile.py`: `robots/duck/calibration/sim.json` does not exist (fails
today); `libs/runfile/tests/test_calibration_records.py`'s exception list is empty.

**Validation:** `make test-robot ROBOT=duck`; the resolved-values dump equal; the pass of the duck's
items (below).

**Undo:** revert.

## Step 6: learned policies (P6 to P8), in two parts

### Step 6a: additive, nothing removed

- `libs/runfile/src/runfile/installation.py`: `models` in `KEYS`; the model folder holds
  `<sha256>.onnx` and `<sha256>.onnx.json`.
- `outpost-runner model import PATH` (to be created by step 6a; the draft's `duck-model` is
  forbidden by ADR-0041 decision 2; RFC section 11, decision 7): checks the checksum, writes the record
  (RFC 4.3), copies both in. For the models trained so far, the record's numbers are today's
  constants in `robots/duck/src/duck/plugins/learned.py` (they were trained with them),
  `trained_on` empty.
- The runner reads `models` and hands the folder to the navigator as `--models DIR`
  (`libs/runner/src/outpost_runner/remote.py`, `navapi.py`; `robots/duck/src/duck/nav/controller_args.py`
  and `libs/navcore/src/navcore/generic_payload.py` take it). The navigator's environment still
  holds no installation (`NOT_INHERITED`).
- `learned.py` reads the record when there is one, the constants otherwise; a record missing a
  field is refused. The controller's options come from `models.local_controller.options` when the
  profile has them.

### Step 6b: the flags go

- `--profile-version N` on `outpost-runner referee`, `challenge` and `evaluation run`
  (`--profile-version R=N` as in RFC-0045 section 4.8): the file is `<store>/<robot>/N.json`
  (`runfile.profilestore.Store.path`), `current` untouched, the evaluator and the navigator reading
  one file. A command that writes a candidate version into the store, `outpost-runner profile
  candidate` (to be created by step 6b; RFC section 11, decision 7), with the shape of RFC 4.4's
  `variants.sim`.
- `--local-controller`, `--model`, `--model-rate`, `--lateral`, `--floor` and `--pivot` removed
  from the navigator and the runner; `learned.py`'s constants and `RATES` go. This step waits for
  robotics-evals and microduck-nav to name stored versions (RFC section 11, decision 6).
- `--depth-impairment SEED`: the seed only; a usage error when the profile's impairment is not
  `enabled`. `outpost-runner scenarios export` takes the seed only, and a frozen item whose
  `sensor.impairment` disagrees with the profile's `enabled` is refused when played.
- Validation of a profile naming a model: if the record's `trained_on.values` differ from the
  profile, it reports the model as trained on other values.

### Step 6: tests, written first

| Test | File | Asserts |
| --- | --- | --- |
| record loads | `robots/duck/tests/test_model_check.py` (exists) | the controller built from a record has the record's limits, slew, ages, pose (perturb one: it follows) |
| record refused | same | a record missing `floor_validity_m` is refused |
| by checksum | same | the profile's sha256 finds the file in the folder; a missing file is refused, naming the folder |
| the folder | `libs/runner/tests/test_models_folder.py` (to be created by step 6a; in `LIBS_TESTS`) | the command the runner builds for the navigator holds `--models` with the installation's folder, and its environment still lacks `OUTPOST_INSTALLATION` |
| import | `libs/runner/tests/test_model_import.py` (to be created by step 6a) | a file whose checksum is not its name is refused; the record written for an existing model equals `learned.py`'s constants |
| installation | `libs/runfile/tests/test_installation.py` (exists) | `models` is a key; a value that is not a folder is refused |
| options | `robots/duck/tests/test_local_controller.py` (exists) | `options.lateral` true in the profile turns the lateral command on |
| parity | same | the existing observation-parity fixtures pass unchanged |
| flags gone (6b) | `robots/duck/tests/test_navigator_construction.py`, `libs/runner/tests/test_remote_contract.py` (exist) | each removed flag is a usage error in the navigator and the runner (the weak check) |
| candidate (6b) | `libs/runner/tests/test_profile_source.py` (exists) | a run given `--profile-version N` naming `learned@<sha8>` in `variants.sim` loads that model, the run's profile checksum is that version's, and the store's `current` is unchanged |
| impairment (6b) | `libs/runner/tests` (a new file, `test_impairment_enabled.py`, to be created by step 6b) | `--depth-impairment 3` with `enabled` false is a usage error; with `enabled` true, seed 3 is used |
| frozen items (6b) | `libs/runner/tests/test_scenarios.py` (exists) | an item whose `sensor.impairment` disagrees with the profile's `enabled` is refused; the export takes the seed only |
| trained on | `libs/runfile/tests` (a new file, `test_trained_on.py`, to be created by step 6a) | a record whose `trained_on.values` differs from the profile is reported |

**Validation:** `make test-robot ROBOT=duck`, `make test-libs`; one recorded learned run replayed
through the old controller (flags, a worktree at the base) and the new (profile version), the
per-tick commands equal; the candidate's before is a `challenge-batch` on the base worktree with
the flags, its after the same challenges and seeds with `--profile-version` (a pass cannot carry
the flags); the pass of the duck's items on the unchanged profile (below).

**Undo:** revert; the model folder and imported files are left in place (nothing else reads them).
Step 6b's flags are restored by the revert; the stored candidate versions stay.

## Step 7: the guard lands

**Changes:** `scripts/check_profile_sources.py` in `make lint` (so in `ci-fast`), exit 1 on a
finding, with its self-test run beside it as `scripts/test_check_test_tmp.py` is.

**Tests:** its self-test; run on the repo, it reports nothing.

**Validation:** `make ci-fast`; CI green on the pushed commit.

## Before and after passes

The mechanism is RFC-0045's. The "before" is the reference evaluations of RFC-0044 step 0, on main
`6309ac75`, in the installation's data folder, `data/evaluations/<id>` (the ids and the result are in
the RFC, "Step 0, the reference pass: as built"; the data folder is outside the repo and not backed
up, OPEN-ITEMS). The "after" is an evaluation of the same dataset rev (`datasets/profile-check.json`,
rev 2) from the step's checkout; it lands in the same folder, so `evaluation compare` finds both by
id.

```sh
# the arm: a git worktree at the step's head, synced, the ignored mesh folders copied in
make sync-libs sync-gate sync-robots
# the evaluation, under the simulator lock; the record goes to <data>/evaluations/<id>, the data folder
# being the installation's (`--data` only to name another)
OUTPOST_POLLEN_DIR=/work/pollen outpost-host lock -- outpost-runner evaluation run profile-check \
  --arm ARM --label "RFC-0044 step N after" --only ITEM,ITEM
# the comparison, against reference evaluation B and against reference evaluation A, by id
outpost-runner evaluation compare B_ID AFTER_ID
```

A smoke of the whole path, not a reference: `make test-evaluation ROBOT=nxt-shooterbot` (one seed of
challenge 1, compared with itself; `ROBOT=ev3-base` or `duck`) and `make test-evaluation-goals`. Neither
is in CI.

| Step | Items (`--only`) | Against |
| --- | --- | --- |
| 4 | `nxt-ch1,nxt-ch2,nxt-ch3,nxt-ch4,nxt-ch5,nxt-gap,ev3-ch1,ev3-ch2,ev3-ch3,ev3-ch4,ev3-ch5,ev3-gap` | B, and A |
| 5, 6a, 6b | `duck-ch1,duck-ch2,duck-ch3,duck-ch4,duck-ch5` | B, and A (for `duck-ch1`, A is the rerun, whose id is in the RFC) |

- Each item is read within its band (the difference in its passed count): 2 for the duck, 1 for
  the LEGO robots. Exit 0 means within every band of the seeds both passes judged; read "Seeds set
  aside for load" before trusting it. Exit 1 is a band exceeded: the step does not land until the
  cause is found.
- Read the seeds step 0 names, not only the counts: `duck-ch5` seeds 7 and 10 and `nxt-ch5` seed 2
  differ between A and B; `nxt-ch2` seed 4 fails in both, so it is in the "before"; `nxt-ch4` seeds
  4 and 5 are thin. A seed that moves among them is the spread, not the step; a seed that moves and
  is not among them is opened in the Observatory (`evaluation:<evaluation id>/<item>/<seed>` is its
  tag).
- A pass is refused above a 1-minute load of 8, and a seed that runs above it is set aside; it
  needs a quiet machine and, for the duck, Pollen's simulator with the operator's duck down. About
  an hour per pass. No GPU, DGX or paid API.
- If main's behaviour has moved since `6309ac75` for a reason outside this RFC, take a fresh
  "before" pass on the step's base commit in a worktree: the reference passes then show only the
  spread. The passes are a smoke test: the dump and the replay are the primary evidence, as they
  were for EV3-NOPATH.md.

## The review's answers to the five open items (2026-12-18)

The first plan asked the advisor five questions; the answers are applied above, and the RFC's
section 10 lists every finding.

1. Stored version 3: converted once with the repo's files, not upgraded on read (step 2).
2. The checker's constants rule: dropped; an alias table and a denylist instead (step 1).
3. The runs: the dump and the replay are the gate; the passes are the smoke, for steps 4 to 6 over
   the items of the robots a step moves.
4. Order: 4 and 5 before 6, and 6 in two parts.
5. The contracts of RFC section 4: the findings A1 to A8 are applied there.
