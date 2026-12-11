# RFC-0044: The simulator and the real robot: one value until a measurement separates them

**Status:** Draft, 2026-12-11, for the operator's review. Nothing here is built. Section 9 is the
build plan; it changes no number a run uses (section 8).
**Date:** 2026-12-11
**Builds on:** [RFC-0020](RFC-0020-robot-profiles-and-plugins.md) (profiles and `variants`),
[RFC-0034](RFC-0034-onboarding-a-robot.md) (a measured term: value, stat, n, procedure),
[RFC-0043](RFC-0043-sensor-profiles-and-units.md) (unit records, per-machine profile versions),
[ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (a model is its checksums),
[ADR-0039](../adr/ADR-0039-lego-simulated-in-mujoco-only.md) (LEGO simulated in MuJoCo only).

## 1. Problem

1. **No value is measured on a real robot, and it is unclear which to trust.** The profiles'
   values are simulator measurements, datasheet figures or assumptions
   ([ROBOT-DEFAULTS.md](../wip/ROBOT-DEFAULTS.md), 88 values), and nothing on a value says which.
2. **There is no agreed way to bring a real measurement in:** where it is recorded, whether it
   replaces the shared value, what it does to the simulator.
3. **Values reach the code around the profile,** so the profile does not say what a robot runs
   with. The NXT's turn rate was one (fixed in 501f9889); section 2 lists the others found.
4. **Learned policies are chosen and configured around the profile** (section 2), and nothing
   records which robot values a policy was trained on.

## 2. What there is (main, 2026-12-11; read from the code, not a full sweep)

**The profile.** A base, `variants.sim` and `variants.real`, merged by `merge_variant`
(`libs/runfile/src/runfile/profile.py:448`). A block whose number differs between variants must
carry `measured` and `why` (`profile.py:12`). A block mixes kinds: the NXT's `locomotion` holds
robot values (`cruise_mps`), navigator tuning (`lookahead_m`) and a policy (`goal_tol_m`).

**Paths around the profile:**

| # | Path | Where | What it sets today |
| --- | --- | --- | --- |
| P1 | robot file `adapter.full_speed_mps`, `full_turn_rps`, then the factsheet's limits | `mission_control/nxt.py:279`, `ev3.py:79` | `robots.nxt/nxt-1.json`: 0.3 and **1.5** (the profile says 1.85); `robots.ev3/ev3-1.json` (Track3r): 0.3 and 1.5, its profile declares none; `robots.ev3-mujoco/ev3-mj-1.json`: 0.497 and 4.2, equal to the profile |
| P2 | lego-connect `--full-speed-mps`, `--full-turn-rps`, robot file, then the profile's base read raw, no variant merged | `legoconnect/settings.py:60-72` | the profile's values today, unless a flag or robot file is given |
| P3 | odometry geometry, no profile key: `--odom-sprocket-diameter-m`, `--odom-track-width-m` or the robot file | `settings.py:70`, `simhost/nxt.py:157` (from the host file) | the host file's numbers |
| P4 | `nxt-web --sim-params` and the world's own constants | `nxt_lab/web.py:553`, `nxt_lab/world.py:30` | `us_cone_deg` 30, a constant; the profile declares `fov_deg` 30 and the world does not read it |
| P5 | the duck's `calibration/sim.json`, a copy of its sim variant | read by `nav2/bridge.py:41`, `floor_fit.py`, three tests | equal to the profile (`test_profile.py` holds them equal) |
| P6 | the navigator's and runner's `--local-controller learned --model PATH`, `--model-rate`, `--lateral`, `--floor`, `--pivot` | `duck_lab/nav/controller_args.py`, `labrunner/remote.py:54` | any model, on a profile naming `rules@1` |
| P7 | the learned controller's training constants in code | `plugins/learned.py:40-50` | limits, slew, frame age, lateral ratio, floor validity depth, default pose, rate table |
| P8 | runner `--depth-impairment SEED` | `remote.py:48` | turns on the profile's impairment block whatever its `enabled` says |

P1 means a real NXT driven from Mission Control today turns on 1.5, not the one value 1.85 the
operator set: 501f9889 did not reach the robot file.

**Learned policies.** A profile can name a learned plugin by checksum for any of its five
interfaces: `plugins.<interface>` `learned@<sha8>`, `models.<interface>.sha256`; loading refuses
another file; a real variant naming one is refused (ADR-0028 decisions 2 and 6, `profile.py:632`,
`:671`). The model's own facts (robot, layer, observation layout, policy step, lateral limit) are in
its ONNX metadata or sidecar `<model>.onnx.json` (`learned.py`, `model_spec`, `declaration`). The
duck's walker is a policy from Pollen's `microduck_rl`, pinned by commit in
`robots/duck/sim/pollen-pins.json`.

**Derived values.** The NXT's `yaw_gain` 2.87 is described by its text as `yaw_max_rad_s` over
`pivot_first_deg`, which at 1.85 is 3.53. The EV3's 3.0 was chosen in runs, against the rule's 8.02.

## 3. The position

1. **The simulator stands in for one real robot.** A difference between them is a defect of the
   simulator's model, to be made smaller.
2. **One value per robot value.** The base holds it; simulator and real robot both use it.
   `variants` hold a robot value only after a real measurement differs and the simulator cannot
   follow, and the duck's three sim values the operator accepted (ToF pitch, pivot creep, joint
   current).
3. **No value changes without a measurement.**
4. **The profile is the only source** of a robot value and of the choice of a learned policy,
   merged for its variant. No constant, flag, robot, host or calibration file sets one.

## 4. Contracts

### 4.1 `source` on every value

Every block that carries `measured` gains `source`, an object naming each number directly in the
block and its kind:

```json
"locomotion": {"cruise_mps": 0.3, "yaw_max_rad_s": 1.85, "yaw_gain": 2.87, "goal_tol_m": 0.15,
  "source": {"cruise_mps": "assumed", "yaw_max_rad_s": "assumed", "yaw_gain": "chosen",
             "goal_tol_m": "chosen"},
  "measured": "...", "why": "..."}
```

Kinds: `real-measured`, `sim-measured`, `datasheet`, `derived`, `chosen`, `assumed`.

- The validator (`validate_profile`) refuses a block with `measured` whose numbers are not all in
  `source`, a kind outside the set, or a `source` key that is not a number of the block.
- `real-measured` and `sim-measured` need a record (4.2) naming that value; a repo test checks it.
- `derived` values are listed in code, `runfile.profile.DERIVED`, each a function of the merged
  profile; a test checks each equals its function. Today one entry: the duck's
  `min_passage_width_m`.
- `chosen` covers tuning and the lab's own policy values alike; their `why` says why.
- An error-budget term keeps its own fields (value, stat, n, procedure) and gains `source`.

### 4.2 The calibration record

One file per session, never read at run time:

- `robots/<robot>/calibration/real/<date>-<protocol>.json` for robot values on the real robot;
- `robots/<robot>/calibration/sim/<date>-<protocol>.json` for the same protocol run in the
  simulator;
- a sensor unit's reading: RFC-0043's unit record instead.

```json
{"protocol": "nxt-d1-turn", "protocol_rev": 1, "date": "2026-12-22", "by": "operator",
 "robot": "nxt-shooterbot", "units": ["NXT-1"],
 "conditions": {"battery_mv_start": 8120, "battery_mv_end": 7950},
 "raw": "<path of the raw data>",
 "values": {"locomotion.yaw_max_rad_s": {"value": 1.71, "stat": "median", "n": 10,
                                          "tolerance": 0.05}}}
```

The tolerance is the protocol's, copied into the record. A repo test checks every record against
this shape, that each value it names exists in that robot's profile, and that no code under
`apps/`, `libs/` or `robots/*/src` reads `calibration/`.

### 4.3 The model record

A learned plugin's model file lives in the installation's model folder (a new installation key,
`models`), as `<sha256>.onnx` with its record `<sha256>.onnx.json`. The profile never holds a path.
The record holds everything the model is:

```json
{"sha256": "...", "robot": "duck", "layer": "local_controller", "task": "Mjlab-Nav-MicroDuck",
 "obs_layout": "nav-1343-v1", "policy_step_s": 0.02, "lateral_limit": 0.12,
 "residual": {"limits": [0.35, 0.12, 0.75], "slew": [1.0, 1.0, 3.0], "max_age_s": 0.25,
              "lateral_ratio": 0.35},
 "floor_validity_m": 0.556, "default_pose": {"left_hip_yaw": 0.0, "...": 0.0},
 "trained_on": {"profile_checksum": null, "values": {}}}
```

- The loader reads these from the record; `learned.py:40-50`'s constants go. A record missing a
  field is refused.
- `trained_on` names the profile checksum and the values training read. Empty for the models
  trained so far (it was not recorded). When a value in `trained_on.values` differs from the
  current profile, the profile's validation reports the model as trained on other values; a
  promotion then needs a retrain or the operator's accepted `why`.

### 4.4 The profile names the policy and its options

```json
"plugins": {"local_controller": "learned@1a2b3c4d"},
"models": {"local_controller": {"sha256": "<64 hex>",
                                "options": {"lateral": false, "floor": false, "pivot": false},
                                "source": {"lateral": "chosen", "floor": "chosen", "pivot": "chosen"}}}
```

A candidate model is evaluated under a stored sim profile version that names it (the profile store,
`runfile.profilestore`), so the run's profile checksum records the model and its options.

### 4.5 New profile keys

- `localisation.odometry.sprocket_diameter_m`, `track_width_m` (P3), for the tracked and wheeled
  robots, at the host file's current values.
- The Track3r's `locomotion.cruise_mps` 0.3 and `yaw_max_rad_s` 1.5, `source` `assumed`: the values
  its robot file gives today (P1).

## 5. The process for a real value (when sessions start)

1. Run the protocol on the real robot; write the record (4.2).
2. **Within tolerance:** the value's `source` becomes `real-measured`; no number changes.
3. **Outside it:** the real value goes into the base profile; derived values are recomputed in
   the same change; models whose `trained_on` holds it are marked.
4. **The simulator follows.** Retune the model values (`robot.xml`, Pollen's setup) once against
   the whole session; accept the retune only if every value measured before still agrees within
   its tolerance when the protocol is run in the simulator. The duck's retune is a recorded patch
   in `robots/duck/sim/patches/`; one that would be large or touch the walker becomes a sim variant.
5. **Only if the simulator cannot follow:** the simulator's value goes in `variants.sim`, with `why`.
6. **A difference in one unit, not the model** (one brick's motors): RFC-0043's per-machine profile
   version, not the repo's profile.
7. Every step that changes a number is landed with before and after runs (section 8).

## 6. Decisions

Made by the operator: sections 3.2 to 3.4; the three duck sim values stay; the simulator using
another value is a bug fixed outside this RFC; no real sessions before about 2026-12-21; learned
policies belong in the profile.

Taken by the author, 2026-12-11, for review:

1. Records by kind (4.2): robot values beside the robot, sensor units in RFC-0043's records.
2. Retune first; a sim variant only when the model cannot follow (section 5, items 4 and 5).
3. One retune per session, accepted only if earlier values stay in tolerance.
4. Small recorded Pollen patches are acceptable; large ones become sim variants.
5. A simulator number is `sim-measured` only with a record, `assumed` until then.
6. Derived values are listed in code and checked. The NXT's `yaw_gain` stays 2.87 as `chosen`: every
   run used it and section 3.3 forbids a change without a measurement; its text loses the rule.
7. A tolerance per protocol, copied into each record.
8. Per-unit corrections on the machine; battery voltage in every LEGO record.
9. `source` per number, from a fixed set (4.1).
10. `calibration/sim.json` removed (P5).
11. Odometry geometry in `localisation.odometry` (4.5).
12. Robot-file speeds and the factsheet fallback removed (P1, P2); the real NXT then turns on 1.85
    and the Track3r keeps 0.3 and 1.5, now in its profile.
13. `--sim-params` removed; nxt-web's simulated world reads the profile's cone and speeds (P4).
14. ROBOT-DEFAULTS.md kept as research input, its section 7 marked superseded.
15. Learned policies: 4.3 and 4.4; the flags removed (P6, P7).
16. `--depth-impairment` keeps only the seed; whether the impairment is on is the profile's
    `enabled` (P8), so an impaired run is a profile version.
17. The runner's `--clearance` stays: it is a goal's condition in the navigator contract (1.9),
    recorded with the goal, not a robot value.

## 7. Out of scope

- The measuring protocols (ROBOT-DEFAULTS section 6 drafts them; each is reviewed with its
  tolerance before a session).
- The test-tier RFC.
- The duck's walker as a named policy: how Pollen's code loads it was not read; it gets its own
  step once read.
- microduck-nav writing the full model record and reading the lab's profile (another repo).
- The real-robot safety review for learned policies (ADR-0028 decision 6).
- The NXT's odometry reading 9 to 11 % short at low power in MuJoCo.

## 8. What the build must show

The build moves where values come from; it changes no number any simulated run uses. Two
exceptions, both on real robots only: the real NXT's turn rate becomes the profile's 1.85 instead
of the robot file's 1.5 (P1), and nothing else on a real robot changes.

Each step is validated three ways:

1. **Its tests,** written first, failing on main, passing after (the Make target named in the step).
2. **Resolved values unchanged.** A test, built in step 1, starts each simulated robot's stack
   (NXT and EV3 on MuJoCo via simhost, the duck's navigator against its profile) and reads back the
   numbers each consumer uses: the adapter's `max_vx` and `max_vyaw`, the connector's `Settings`,
   the world's parameters, the navigator's kit. It compares them with the merged sim profile. It
   lands green on main where the paths already agree, and each step adds the consumers it moves.
   The same dump, taken before and after a step, must be equal.
3. **Before and after runs,** as in [EV3-NOPATH.md](../wip/EV3-NOPATH.md): a git worktree at the
   step's base and the step's head. NXT and EV3: the prior-map goal through the door gap, six runs
   per arm, under `scripts/sim-lock`. Duck (steps 6 and 7): challenges 1 to 5, ten seeds per arm.
   Expected: the same outcomes within run-to-run spread. Each comparison adds to EV3-NOPATH.md's
   "What comparing two runs needed".

Every step passes `make ci-fast`; docs changes pass `make docs-validate`. The tests each step
writes first, and how each is undone, are in [the build plan](../wip/RFC-0044-PLAN.md).

## 9. Steps

| Step | Changes | Validation |
| --- | --- | --- |
| 1. The guard, read-only | `scripts/check_profile_sources.py`: lists flags and file keys that name a profile key, and constants equal to one; its self-test on fixtures. Run in report mode to complete section 2's table (`docs/wip/RFC-0044-INVENTORY.md`). The resolved-values test (section 8, item 2), for what agrees today | Self-test passes; the inventory reviewed by the operator before step 2; resolved-values test green on main |
| 2. `source` | Validator (4.1), `DERIVED`, `source` for every number in every block with `measured`, in all five profiles; the NXT's `yaw_gain` text; ROBOT-DEFAULTS section 7 marked superseded | `make test-libs` (validator cases: missing, unknown kind, stray key, derived mismatch); every profile validates; profile checksums change, no value does (a test compares every numeric leaf before and after) |
| 3. Calibration records | The format (4.2), its repo test, `calibration/real/` and `calibration/sim/`; records for the duck's sim values whose text already holds value, stat, n, procedure and date; the rest `assumed` | `make test-libs`, `make test-duck` |
| 4. LEGO paths (P1 to P4) | One commit each: odometry keys (4.5) and the host files without them; lego-connect reads the merged profile, flags gone; adapters without robot-file speeds or factsheet fallback, the Track3r's values in its profile, the three robot files without them; nxt-web's world reads the profile, `--sim-params` gone | `make test-lego-connector test-simhost-nxt test-lego test-control test-unit test-nxt-page`; resolved values equal; NXT and EV3 before and after runs |
| 5. Duck `calibration/sim.json` (P5) | `nav2/bridge.py`, `floor_fit.py`, the tests read the merged sim profile; the file removed | `make test-duck`; resolved values equal; duck before and after runs |
| 6. Learned policies (P6 to P8) | Installation key `models`; model folder and `duck-model import`; the record (4.3), its loader, existing models' records written from today's constants; `models.<interface>.options` (4.4); the six flags removed from navigator and runner; `--depth-impairment` seed only; a candidate is a stored profile version | `make test-duck test-libs`; `test_local_controller.py`'s parity fixtures pass unchanged; one candidate run before (flags) and after (profile version), same seeds, same per-tick commands on a recorded run's replay; duck before and after runs with that candidate |
| 7. The guard lands | `check_profile_sources.py` in `make lint`, failing on any new path | `make ci-fast`; the script reports nothing |

Steps 2 and 3 touch no running code path. Steps 4 to 6 each land with their before and after
comparison in the commit message and a line in EV3-NOPATH.md's list. Step 1's inventory may add
paths; each joins step 4, 5 or 6 before step 7.

Cost: the before and after runs take the simulator lock; the duck's take the longest (challenges 1
to 5 times ten seeds, twice, per step). No GPU, no DGX, no paid API.
