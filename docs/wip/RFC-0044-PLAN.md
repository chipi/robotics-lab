# RFC-0044: the build plan and its test plan

**Status:** Draft, 2026-12-11. Not started: the advisor reviews it first, then the operator.
**RFC:** [RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md), sections 4 (the contracts), 8
(what the build must show) and 9 (the steps). This note holds the detail the steps need: what
changes, which tests are written first, how each step is compared before and after, and how it is
undone.

## The rule for every step

1. Write the step's tests first. Run them on the step's base and keep the failing output: a test
   that passes before the change does not test the change (the "equal today" tests of step 1 are
   the one exception, and say so).
2. Make the change. The step's tests pass; `make ci-fast` passes; docs changes pass
   `make docs-validate`.
3. Where the step moves where a value comes from (steps 4 to 6): the resolved-values dump before and
   after is equal, and the before and after runs are made (below).
4. The commit message carries the failing-then-passing test output, the dump comparison and the
   runs' table. EV3-NOPATH.md's "What comparing two runs needed" gets a line for what the comparison
   needed.
5. Push, then watch CI on the pushed commit until it is green.

## The two techniques the tests use

- **Equality:** a consumer's number equals the merged profile's (`load_profile(robot, "sim")`).
  It catches a wrong value, not a bypass that happens to agree (the NXT cone: the world's constant
  30 equals the profile's 30).
- **Perturbation:** copy the profile to a temporary folder, change one value (the cone to 25 deg,
  `cruise_mps` to 0.21), start the consumer on the copy, and check it follows. A consumer that
  reads a constant, a flag or another file fails. This is the guard's real test, written for every
  path in RFC section 2's table.

## Step 1: the inventory and the guard, read-only

### Step 1: changes

- `scripts/check_profile_sources.py`: walks `apps/`, `libs/`, `robots/*/src`, `nav2/`,
  `scripts/` and the robot and host files. Reports (a) argparse options whose name, with dashes
  as underscores, is a key in any profile; (b) JSON keys in robot, host and calibration files that
  are profile keys; (c) module-level constants whose name contains a profile key's name. Report
  mode only in this step (exit 0).
- `docs/wip/RFC-0044-INVENTORY.md`: the report, each line sorted into the RFC's P1 to P8, a new
  P-number, or "not a robot value" with the reason.
- The resolved-values tests for what agrees today (equality only).

### Step 1: tests, written first

| Test | File | Asserts | On main |
| --- | --- | --- | --- |
| the checker's self-test | `scripts/test_check_profile_sources.py` | fixture files: a parser with `--full-turn-rps` is reported; a robot file with `full_speed_mps` is reported; `us_cone_deg = 30.0` is reported; a clean module is not | fails (no script) |
| EV3 on MuJoCo: adapter | `apps/mission-control/tests/test_profile_resolved.py` | the adapter built from `robots.ev3-mujoco/ev3-mj-1.json` has `max_vx`, `max_vyaw` equal to ev3-base's merged sim profile | passes (equal today; stated) |
| NXT sim: connector | `libs/legoconnect/tests/test_settings_profile.py` | `settings.load(profile=...)` with no flags and no robot file equals the merged sim profile | passes (equal today; stated) |
| duck: navigator kit | `robots/duck/tests/test_profile.py` (extended) | the kit's ToF mount, pivot and odometry equal the merged sim profile | passes (equal today; stated) |

**Validation:** the self-test passes; `make ci-fast`; the operator reviews the inventory before
step 2. The inventory may add paths; each joins step 4, 5 or 6.

**Undo:** revert; nothing reads the new files.

## Step 2: `source`, profile_version 4

### Step 2: changes

- `runfile.profile`: `PROFILE_VERSION` 4. `source` in every block with `measured` (RFC 4.1);
  `DERIVED` with the duck's `min_passage_width_m`; `models.<interface>.options` and its `source`
  (RFC 4.4) accepted, unused until step 6.
- All five profiles: `profile_version` 4, a `source` entry for every number in every block with
  `measured`, kinds from ROBOT-DEFAULTS.md's evidence classes. The NXT's `yaw_gain` text: `chosen`,
  the rule removed. ROBOT-DEFAULTS.md section 7 marked superseded.
- Stored profile versions on machines (`<state>/profiles/<robot>/N.json`) are version 3: the reader
  reads one version only (`profile.py:557`). Before the change, read how the 2 to 3 bump treated
  stored versions and do the same; if it had no path, add `runfile.profile.upgrade(3 -> 4)` (adds
  `source` with every number `assumed`) and run it when the store reads a version 3 file. Which of
  the two is an open item for the advisor.

### Step 2: tests, written first (`libs/runfile/tests/test_profile_schema.py`)

| Test | Asserts |
| --- | --- |
| missing entry | a block with `measured` and a number not in `source` is refused, naming the path |
| unknown kind | `"cruise_mps": "guess"` is refused |
| stray key | a `source` key that is not a number of the block is refused |
| derived | `min_passage_width_m` not equal to its function of the merged profile is refused |
| measured kinds need a record | `real-measured` or `sim-measured` with no record naming the value fails the repo test (step 3 adds the records; until then no value carries those kinds) |
| version 3 | a stored version 3 file is read through the upgrade, or refused as today, per the advisor's answer |
| options | `models.local_controller.options` with an unknown option is refused |

**Validation:** every repo profile validates; a one-off comparison of every numeric leaf of the
five profiles at the base and at the head (`jq '[paths(numbers) as $p | {($p|join(".")):
getpath($p)}]'`) shows `profile_version` as the only number that changed; every profile checksum
changes (expected: the checksum covers the text). `make test-libs test-duck test-control`.

**Undo:** revert. A stored version 4 written on a machine after the change would not read on
version 3; the step lands with no version store write in between, or the upgrade is reversible.

## Step 3: calibration records

**Changes:** the record format (RFC 4.2); `robots/<robot>/calibration/real/` and `sim/`;
`sim/` records for the duck's values whose `measured` text holds value, stat, n, procedure and date
(the error-budget terms; the pivot's creep and the ToF pitch if their texts hold all five), their
`source` `sim-measured`; every other value stays `assumed`.

### Step 3: tests, written first (`libs/runfile/tests/test_calibration_records.py`)

| Test | Asserts |
| --- | --- |
| shape | each record has protocol, protocol_rev, date, by, robot, conditions, raw, values; each value value, stat, n, tolerance |
| names exist | each value a record names is a number in that robot's profile |
| kinds have records | each `real-measured` or `sim-measured` value has a record naming it, of the matching folder |
| LEGO battery | a LEGO robot's `real/` record has `battery_mv_start` and `battery_mv_end` |
| never read at run time | no file under `apps/`, `libs/*/src`, `robots/*/src`, `nav2/` names `calibration/` (P5's readers are the exception until step 5, listed in the test and removed there) |

**Validation:** `make test-libs test-duck`. No running code path touched.

**Undo:** revert.

## Step 4: the LEGO paths (P1 to P4), one commit each

| Commit | Change | Tests written first (fail on the base) |
| --- | --- | --- |
| 4a odometry keys | `localisation.odometry.sprocket_diameter_m`, `track_width_m` in the NXT's and EV3 base's profiles at the host files' values; simhost passes none; host files lose them | `libs/simhost/tests/test_nxt_connector.py`: perturb the profile's `track_width_m`, the connector's odometry follows; a host file naming the geometry is refused |
| 4b lego-connect | reads `load_profile(path, variant)`; `--full-speed-mps`, `--full-turn-rps`, `--odom-*` removed; the robot file's speeds no longer read | `libs/legoconnect/tests/test_settings_profile.py`: a sim variant's `cruise_mps` is the one used; each removed flag is a usage error |
| 4c adapters | `nxt.py` and `ev3.py` read only the profile; a robot file with `full_speed_mps` or `full_turn_rps` is refused; no factsheet fallback; the three robot files lose the keys; the Track3r's profile gains 0.3 and 1.5, `assumed` | `apps/mission-control/tests/test_nxt_adapter.py`, `test_ev3_adapter.py`: the real NXT (`robots.nxt/nxt-1.json`) has `max_vyaw` 1.85 (fails: 1.5 today); a robot file naming the keys is refused; a profile without `cruise_mps` is refused; perturbation of `yaw_max_rad_s` |
| 4d nxt-web | the simulated world reads the profile's cone and speeds; `--sim-params` and `WorldParams`' copies of profile values removed | `apps/nxt-web/tests/test_mj_world.py`: perturb `fov_deg` to 25, the world's ray fan spans 25; `--sim-params` is a usage error |

**Validation:** `make test-lego-connector test-simhost-nxt test-lego test-control test-unit
test-nxt-page test-ev3`; the resolved-values dump equal before and after for the simulated robots;
the before and after runs for the NXT and the EV3. 4c changes one real-robot number on purpose (the
real NXT's turn rate, 1.5 to 1.85), stated in its commit.

**Undo:** revert per commit; 4a and 4b go together if 4b is reverted (the connector needs the
geometry from somewhere).

## Step 5: the duck's `calibration/sim.json` (P5)

**Changes:** `nav2/bridge.py`, `robots/duck/sim/probes/floor_fit.py`, `test_cliff.py`,
`test_nav2_bridge.py`, `test_forget_replay.py` and `test_profile.py` read the merged sim profile;
the file is removed; step 3's exception list loses them.

**Tests, written first:** `test_nav2_bridge.py`: perturb the sim profile's ToF pitch, the bridge's
sensor mount follows (fails: the bridge reads the file); `test_calibration_records.py`'s exception
list is empty.

**Validation:** `make test-duck`; the resolved-values dump equal; the duck's before and after runs.

**Undo:** revert.

## Step 6: learned policies (P6 to P8)

### Step 6: changes

- `runfile.installation`: `models` in `KEYS` (additive); the model folder holds `<sha256>.onnx`
  and `<sha256>.onnx.json`.
- `duck-model import PATH`: checks the checksum, writes the record (RFC 4.3), copies both in. For
  the models trained so far, the record's numbers are today's constants in `learned.py:40-50` (they
  were trained with them), `trained_on` empty.
- `learned.py`: reads the record; the constants and `RATES` go; a record missing a field is
  refused.
- The controller's options come from `models.local_controller.options`.
- Navigator and runner: `--local-controller`, `--model`, `--model-rate`, `--lateral`, `--floor`,
  `--pivot` removed. A candidate is a stored sim profile version naming `learned@<sha8>`.
- `--depth-impairment SEED`: the seed only; a usage error when the profile's impairment is not
  `enabled`.
- Validation of a profile naming a model: if the record's `trained_on.values` differ from the
  profile, it reports the model as trained on other values.

### Step 6: tests, written first

| Test | File | Asserts |
| --- | --- | --- |
| record loads | `robots/duck/tests/test_model_check.py` | the controller built from a record has the record's limits, slew, ages, pose (perturb one: it follows) |
| record refused | same | a record missing `floor_validity_m` is refused |
| by checksum | same | the profile's sha256 finds the file in the folder; a missing file is refused, naming the folder |
| options | `test_local_controller.py` | `options.lateral` true in the profile turns the lateral command on |
| flags gone | `test_navigator_construction.py`, `libs/runner/tests` | each removed flag is a usage error in the navigator and the runner |
| candidate | `libs/runner/tests` | a run given a stored version naming `learned@<sha8>` loads that model, and the run's profile checksum is that version's |
| impairment | `libs/runner/tests` | `--depth-impairment 3` with `enabled` false is a usage error; with `enabled` true, seed 3 is used |
| trained on | `libs/runfile/tests` | a record whose `trained_on.values` differs from the profile is reported |
| parity | `test_local_controller.py` | the existing obs-parity fixtures pass unchanged |

**Validation:** `make test-duck test-libs`; one recorded learned run replayed through the old
controller (flags, a worktree at the base) and the new (profile version), the per-tick commands
equal; the duck's before and after runs with that candidate.

**Undo:** revert; the model folder and imported files are left in place (nothing else reads them).

## Step 7: the guard lands

**Changes:** `check_profile_sources.py` in `make lint` (so in `ci-fast`), exit 1 on a finding.

**Tests:** its self-test; run on the repo, it reports nothing.

**Validation:** `make ci-fast`; CI green on the pushed commit.

## Before and after runs

| Robot | Runs | Arms | Read |
| --- | --- | --- | --- |
| NXT | `test_nxt_navigator_sim.py`'s prior-map goal through the door gap | 6 per arm, alternated, each under `scripts/sim-lock` | reached, gap points, final error |
| EV3 | `test_ev3_navigator_sim.py`'s same goal | 6 per arm | the same |
| duck | challenges 1 to 5, seeds 1 to 10 (`challenge-batch`) | 10 per challenge per arm | pass rate, final error, stalls |

- The before arm is a git worktree at the step's base, synced (`make control-sync libs-sync
  nxt-sync duck-sync`, the ignored mesh folders copied in), as in EV3-NOPATH.md.
- Expected for every step: no difference beyond run-to-run spread. Six runs cannot show a small
  change in a rate; the replay and the resolved-values dump are the primary evidence, the runs a
  smoke test.
- The load average is recorded with each arm; arms alternate so load falls on both.
- Cost: the simulator lock only; the duck's arms are the longest. No GPU, DGX or paid API.

## Open items for the advisor

1. Stored profile versions at version 3 (step 2): upgrade on read, or another path.
2. The checker's rule (c), constants by name: too many false findings to be useful, or needed for
   P4-like constants?
3. Whether six NXT and EV3 runs per arm and ten duck seeds per challenge are worth their time when
   the dump already shows equal values.
4. Step order: should step 6 (learned policies) come before 4 and 5, since it has a training
   workflow depending on it?
5. Anything in the RFC's contracts (section 4) that cannot be built as written.
