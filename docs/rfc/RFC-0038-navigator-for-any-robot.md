# RFC-0038: A navigator for any robot: the duck's navigator split into a core and plugins

**Status:** Built (2026-12-10: every step, 0 to 11; step 8, the last, removed the shims).
Accepted, revision 3, 2026-12-08: the operator accepted D1 to D7 as recommended ("I
accept them all"), after the advisor's review (section 8). The operator decided to do the split
now, in MVP v1, with the LEGO robots as the next plugin sets: "let's now separate nav from duck as
a way to establish better seams in v1". **Built (section 4, "Built"):** steps 0 to 5, milestone 5m,
step 6 (parts a to c, 6d, 6e), milestone 6m, 7a, 7, 8, 9, 9b, 9c and 10 (the NXT in a simulator, not
on a brick) and 11 (the EV3 in MuJoCo, not on a brick, with Mission Control's adapter); nothing
is left unbuilt.
**Revision 3, 2026-12-08:** the operator's principle that a LEGO robot is just a type of robot
amends D2 and D5 (section 9: D8 to D11; steps 6d, 6e, 7a); D12 and D13 of the same
day settle what D11 and step 9 left open. **Revision 4, 2026-12-08:** the advisor's second review
and the operator's eight answers (section 10: D14 to D21) add rows 6c, 9b and 9c, rewrite 6d, 7 and
10, fix the order, and correct D7's count of cases.
**Date:** 2026-12-08
**Builds on:** [RFC-0025](RFC-0025-mvp1-to-mvp2.md) section 3.7 and step 3 (this is the RFC that
step names: "a new RFC, a navigator for any robot"), [RFC-0020](RFC-0020-robot-profiles-and-plugins.md)
(plugins), [RFC-0033](RFC-0033-seams-and-standards.md) (seams),
[RFC-0037](RFC-0037-lego-in-mujoco.md) (the LEGO robots in MuJoCo),
[ADR-0031](../adr/ADR-0031-generalise-at-three-cases.md) (generalise at three cases),
[LEGO-V1.md](../wip/LEGO-V1.md).

## 1. Motivation

Our navigator drives only the duck. Mission Control refuses a goal for the NXT and the EV3
(`apps/mission-control/src/mission_control/nxt.py:345`, `ev3.py:105`: "the NXT has no
navigator"). RFC-0025 planned the split for MVP 2, with the Burger as the second robot. Doing it
now with two LEGO robots in MuJoCo gives three cases (ADR-0031's rule) before the Burger arrives:
a legged robot with a head, a tracked one and a wheeled one, each with different sensing. The
Burger then joins seams that already carry two robots that are not the duck.

## 2. What there is (read 2026-12-08, at 1997f0e)

- **The navigator:** `robots/duck/src/duck_lab/nav` (about 5,200 lines) and `duck_lab/plugins`
  (1,613).
  `run.py` alone is 1,721 lines; RFC-0025 3.7's line citations (written at 1,404) are stale.
- **Robot-neutral in code** (about 1,000 lines): `follow`, `grid`, `frames`, `pace`, `stuck`,
  `sweep`, `explore`, `contract`, `decision`, `camera`. Some carry duck-tuned constants
  (`explore.py:11`, `RETIRED_M` tied to mapd's cell size), and `frames` and `grid` hold a policy
  written for mapd (the fix hold and loop closure, `frames.py:1-23`; an empty grid raises
  `EmptyMap`, `grid.py:143`). SLAM Toolbox's pose will need that policy as a parameter.
- **Duck-specific:** `side_drops`, `runlog` (imports `runfile.adapters.duck`), `calibration`, and
  the plugins `duck_walk`, `duck_head`, `mapd`, `tof8x8`, `depth_impair`, `learned`.
- **Mixed, and the work:** `run.py`, `explore_run.py`, `server.py`, `guardrails.py`, `anomaly.py`,
  `recovery.py`, `body.py`. In `run.py`, the 8x8 frame handling and the reflex and cliff stops, the
  head glance and drop memory, the pivot and kick rules, robotd's zero-move rest, mapd's scale and
  grid, and duck-tuned constants sit in the tick loop beside the neutral goal logic.
- **The five plugin interfaces exist** (`plugins/interfaces.py`), the fifth (the local controller,
  `rules@1`, `learned`) built on 2026-11-26. **They leak:** `run.py` reads plugin attributes the
  Protocols do not declare (range: `reflex_ahead_m`, `obstacle_points`, `impairment`, ...;
  localisation: `belief`, `scale`, `seen`, ...; locomotion: `pivot_*`, `tight_pivot_m`,
  `tight_spots`).
- **The core and the plugins import each other** (`plugins/duck_walk.py:19-20`,
  `plugins/mapd.py:24-25`; `nav/run.py:29` imports `plugins.tof8x8.FrameView`). The boundary
  check cannot see it: both are one unit, `duck_nav`.
- **The navigator's robot side is robotd's:** Unix sockets `robot`, `depth`, `map`; a state with
  `t_ns`, `odom.position`, `odom.yaw`, `imu.quat`, `frames.tof`. A depth-staleness watchdog is
  built unconditionally (`run.py:425`), so a robot with no depth stream trips it. The LEGO gates
  speak TCP JSON-RPC with `robot.move {left, right}` in percent and a state with no pose and no
  clock; they stop forward motion under 15 cm themselves (`apps/ev3-gate/ev3_gate.py:403-409`), a
  robot-side safety the navigator does not see.
- **mapd is Pollen's** (Rust, `/work/pollen/microduck/mapd`). It subscribes itself to robotd's
  `robot.state` and tofd's `tof.frame` (`mapd/src/feed.rs:1`). It drops a state without an IMU,
  the sensor's mount, a non-zero `t_ns`, the requested movement, the policy and the safety flags
  (`maploc/src/input.rs:58-80`), and a frame that is not exactly 8x8 (`:106-109`). It maps only
  at stops and needs robotd's odometry scale block.
- **There is no tick-level replay.** `duck-replay` re-runs only the 8x8 derivation on recorded
  frames (`duck_lab/replay.py:69-116`); `scripts/golden.py` is broken (`:108` imports the deleted
  `nav.cliff`). `run.py` reads the clock and sleeps 40 times and runs threads, so a deterministic
  replay of the loop needs a clock seam first.
- **Profile v2 (RFC-0025 step 2) is not built:** the duck's profile still has `plugins`
  (`robots/duck/profile.json:244`), no `layers`. The navigator contract is 1.9.

## 3. Proposal

### 3.1 Where the core lives

A new library, `libs/navcore` (package `navcore`), registered like `libs/missions` was: its own
`pyproject.toml`, the boundary table (`scripts/check_boundaries.py`), the Makefile's lists, the
README and `docs/architecture.md`. The duck's package depends on it; it depends on nothing
robot-specific. A core inside `robots/duck` would make the duck's package own the other robots'
navigator.

### 3.2 The interfaces, widened

The five interfaces stay; each gains what the core actually asks of it, so nothing is read
around a Protocol:

- **Range sensing:** the core asks for a normalised result (a single range, a scan or an 8x8
  cloud) and for the hazards it acts on (obstacle points, drop points, the reflex). The reflex and
  cliff stops become core guards reading the plugin's hazards, with the plugin's numbers.
  `tof8x8@1` implements it with today's `FrameView`; `range1d@1` (the LEGO ultrasonic: the nearest
  distance, one obstacle point ahead, no drops) is the second shape, and the Burger's 2D scan is
  written down as the third case when the interface is drawn, so it is not duck-shaped again.
- **Localisation:** `belief`, `scale`, `place` and the rest become Protocol members. A map grid
  becomes an optional capability; a new `dead_reckoning@1` gives a pose from odometry and, for the
  planner, a bounded grid: free or unknown inside the site's extent, never `EmptyMap`. Obstacles
  come from the navigator's existing remembered points (`run.py:1017`), fed by the range plugin.
  *Amended by D9 (revision 3): `dead_reckoning@1` gives a pose only; the grid comes from the core's
  map source (step 6e). Step 9 built it with a grid of its own, which 6e removes.*
- **Locomotion:** the pivot and arc numbers move behind methods; the stop and rest move into the
  plugin (robotd's zero-move rule is the duck's). New: one `diffdrive@1` for tracks and wheels
  alike, `{vx, vyaw}` to the gate's `{left, right}`, its track width, speeds and turn scale as
  settings (section 3.12 of RFC-0025: numbers are settings, not plugins).
- **Looking:** `capable = False` already works; `looking@none` for the LEGO robots.
- **Streams:** the staleness watchdog beats only for the streams a robot declares, so a robot
  without depth does not trip it.
- **Local controller:** unchanged; `rules@1` for the LEGO robots.

### 3.3 The plugin sets

| Robot | Locomotion | Range sensing | Localisation | Looking | Local controller |
| --- | --- | --- | --- | --- | --- |
| Duck | `duck-walk@1` | `tof8x8@1` | `mapd@1` | `duck-head@1` | `rules@1` or `learned` |
| NXT Shooterbot | `diffdrive@1` (tracks) | `range1d@1` (ultrasonic) | `dead_reckoning@1` (tachos) | none | `rules@1` |
| EV3 base (when its sim run exists) | `diffdrive@1` (wheels) | `range1d@1` (ultrasonic) | `dead_reckoning@1` (tachos and gyro) | none | `rules@1` |
| Burger (v2, written case) | `diffdrive@1` | 2D scan | SLAM Toolbox via the connector | none | `rules@1` |

The 8x8 sensor on the LEGO robots, and mapd for them, belong to the Pi module's work, not this
RFC. A robot's own plugins live in its own package under `robots/`; the registry resolves `name@N`
through it, with today's `plugins` block, instead of the fixed duck dictionary
(`plugins/__init__.py:18`).

*Amended by D8 and D10 (revision 3): the capability plugins (`diffdrive@1`, `range1d@1`,
`dead_reckoning@1`, `looking@none`, `rules@1`) live in `navcore.plugins`, not in a robot's package;
step 9 built them in `robots/lego` (`lego_lab`), which step 7a dissolves. A robot's own package
keeps only plugins that exist for that one robot. The table's Localisation column for the LEGO rows
is a pose only (D9). Which map source the hybrids get first is
[RFC-0039](RFC-0039-lego-sensor-kits.md)'s (the RPLIDAR C1 with SLAM Toolbox, decided 2026-12-08).*

### 3.4 The robot side for the LEGO robots

A small connector in front of each LEGO gate gives the navigator what it already speaks: Unix
sockets, `robot.subscribe`, `robot.move {vx, vyaw}`, and a state. Its state is the minimum the
core needs, not robotd's whole schema: `t_ns` and `odom` (from the tachos; the EV3's heading from
its gyro) required, everything else optional (the core reads the rest with `.get`,
`nav/body.py:29-155`). It reports the gate's own 15 cm forward stop in the state, and the
robot's safety list names it. The clock and epoch keys of RFC-0025 3.6 are added here.

**Who writes a LEGO goal run:** one writer. nxt-web's recorder already writes runs with truth and
odometry (`apps/nxt-web/src/nxt_lab/recorder.py:197-271`); the navigator's `runlog` is the duck's
(it imports `runfile.adapters.duck`). Step 10 decides which writes and the other does not, so a
goal makes one run. *Decided 2026-12-08 (D13, section 9): the navigator writes it, as the duck's;
nxt-web's recorder stays for driving by hand.*

## 4. Steps, each leaving the duck's behaviour unchanged

| # | Step | Kind | Proof beyond the standard set |
| --- | --- | --- | --- |
| 0 | A baseline: the duck's challenge batch at the commit the split starts from (an existing batch counts only if its navigator code equals that commit's); `scripts/golden.py`'s stale import fixed | baseline | the batch exists; runs under RTF 0.95 excluded |
| 1 | A plugin-set contract test with stub robots, beside `test_contract.py`, the duck's set first | new test | passes for the duck |
| 2 | Cut the plugin-to-core import cycle (`follow`, `grid`, `frames`, `decision`, `client` to where plugins import them without `nav.run`) | relocation | `test_nav`, `test_plugins` |
| 3 | Create `libs/navcore`; move the neutral modules in, with re-export shims in `duck_lab.nav` | relocation | boundaries, `test-libs`, `test-duck` |
| 4 | Close the Protocol leaks; staleness beats per declared stream; defaults keep today's values | refactor | `test_plugins` extended, `test_local_controller` |
| 5 | Move the duck's spots out of `run.py` into its plugins, one slice per change: reflex and cliff; head and drops; pivot and rest; constants | behaviour risk | per slice, characterisation tests written before the move: today's inputs to that code, today's outputs pinned |
| 5m | Milestone | proof | the duck's challenge batch against the baseline |
| 6 | Split `Navigator`, `Explorer`, the server, guardrails, anomaly and recovery into the core and the duck's remainder | relocation and refactor | characterisation tests; `test_contract` |
| 6c | *(Added by D15, revision 4.)* The navigation server, the `Explorer` and the payload into the core, the duck's remainder; tests pinning 6b's three mutant survivors (the `_walking` threshold, `hold_detour`, the edges and suspects merge); `scripts/golden.py` fixed or deleted (M7) | relocation | characterisation tests; `test_contract`; the three survivors killed by named checks |
| 6d | The navigator reads only what a robot has (D10), in four parts (B1, D14). (i) The universal keys (`footprint.lethal_m`, `inflate_m`, `locomotion.stuck`, `slow_clearance_m`, `pace.caution_mps`, the planner's cell, `rest` and the stall rule) are required in every profile, the NXT's and EV3's with assumed numbers marked `measured: "assumed"` and a why (D14). (ii) A capability's keys (`sensors.tof8x8`, `localisation.fix`, `error_budget`, `looking.*`, the head's `footprint` keys) are read only through the plugin that owns them. (iii) The `map` socket is optional, bound only when the localisation declares one. (iv) `RobotKit.tof_cal` and the calibration row's `tof` key are the duck's: the key is written by the duck's kit, a neutral `sensor` key only when a kit gives one (D21) | refactor | the core configured on the NXT profile against a stub connector, no map socket; the watchdog and health threads off without their `anomalies` and `health` blocks (m6); the duck's numbers pinned unchanged |
| 6e | The map is the core's (D9): a map source Protocol (a prior map, a site's map, a live map from a SLAM-capable localisation such as mapd); localisation only places the robot on it. It is RFC-0040's S0 and goes before 6m (D16, M3). It also removes `dead_reckoning`'s scene read (`dead_reckoning.py:94-95`) and adds `runfile.scenefile` to `FORBIDDEN_MODULES` for `navcore` and `lego_lab` (`check_boundaries.py:102-105`) (M1) | refactor and new code | the duck's planning unchanged (a batch); a prior map planned on before the robot moves; the boundary check fails on a `scenefile` import in `navcore` |
| 6m | Milestone | proof | the duck's challenge batch against the baseline, covering 6c, 6d and 6e |
| 7a | The capability plugins move into the core (D8): `diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none` and `rules@1` to `navcore.plugins`; `robots/lego` goes | relocation | the plugin-set tests for the duck, the NXT and the EV3 |
| 7 | The registry resolves plugins through each robot's package, with today's `plugins` block; the navigator takes its sockets and plugin set from the profile and registration. The LEGO profiles' `plugins` blocks are rewritten from `nxt-tracks@1`, `nxt-ultrasonic@1`, `ev3-wheels@1`, `ev3-ultrasonic@1` to the capability names `diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none`, `rules@1` (m3, D8) | loader | `test_plugins`, `test_registration_file`, `test_profile` |
| 8 | Remove the shims and stale references | relocation | boundaries; a grep for old import paths |
| 9 | The NXT's plugins (`diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none`) and its connector (3.4); the run writer decided: the navigator's (D13). *Amended by D8/D9 (revision 3): the plugins end in `navcore.plugins`, not `robots/lego` (step 7a), and `dead_reckoning@1`'s grid goes (step 6e)* | new code | the set passes step 1's contract test on stubs |
| 9b | *(Added by D15, revision 4.)* The NXT's MuJoCo host kind starts the connector and serves the `robot` and `depth` sockets (`simhost/host.py:97-109` has none and starts no connector); the runner's `lab-nav-server` takes the `map` socket as optional (`labrunner/navapi.py:251-252` requires depth and map) | new code | an NXT run in MuJoCo with the connector up, the runner's navigator server answering without a `map` socket |
| 9c | *(Added by D15, revision 4.)* A robot-neutral `RunWriter` and the range-frame record, in `navcore` or `runfile` (`duck_lab/nav/runlog.py:25-28` is the duck's; `lego_lab/range1d.py:63-64` leaves the range record to step 10) | new code | a goal run of the NXT written by the navigator, readable by the Observatory; the duck's run file unchanged |
| 10 | The NXT's registration and Mission Control: `make_navigator` stops answering 501 for it (`nxt.py:345-346`). Depends on 6c, 6d, 7, 9b and 9c | new code | a goal reached by truth on the scene mode or on a prior map (D19), one run per goal; not on the free box (D19) |
| 11 | The EV3 the same way, once its MuJoCo run exists (LEGO-V1 step 2) | new code | the same, for the EV3 |

Step 6 is larger than its row: part a (guardrails, anomaly, recovery and the body) and part b (the
`Navigator`, cb2841b) are on main; the `Explorer`, the server and the payload are still to move
(row 6c). *Corrected by revision 4 (m1): this paragraph said 6b was not on main.* The part plan,
`docs/wip/RFC38-STEP6B-PLAN.md`, lives in the `step6b` worktree
(`/work/robotics-lab/step6b`) and is not linked from here.

**The order (revision 4, D16 as settled the same day):** 6c, 6d, 6e (= RFC-0040's S0), 6m,
7a, 7, 9b, 9c, RFC-0040's S1 and S2, 10, then RFC-0040's S3 to S6, then 11, then 8. Step 10's
proof is a goal reached on the scene mode (S2) or a prior map (S1), so both go before it (the
operator, 2026-12-08: "S1 and S2 before step 10"); the first order given had them after it.

Steps 2 to 6 touch the same files and are strictly in order. Step 9's connector touches
`libs/simhost`, `apps/nxt-web` and `robots/`, none of the duck's, and can start beside step 2; its
plugins wait for step 4's Protocols.

**The proof that the duck is unchanged:** characterisation tests per slice, written before the code
moves; the challenge batch (`lab-challenge` under `scripts/sim-lock`, after the sim-run preflight)
on the baseline's seeds at the two milestones only, compared with the challenge-batch method. A
batch per slice costs hours each and proves no more. The baseline fails about one run in 24, so
one failure is not a regression. A deterministic replay of the tick loop would be stronger but
needs a clock seam in `run.py` first; it is not in this RFC. The operator's night A/B is theirs to
start and is not used.

**Built (2026-12-08):**

- **Step 0:** the baseline batch at 493a086, `avoidance_v1` (challenges 4, 14, 15, 2, 3, 1 x seeds
  1 to 5, depth impairment 1), in `/work/microduck-nav-runs/rfc38-baseline/arm-baseline`: 30 of 30
  passed, every run at RTF 1.0 with 0 unpaired truth. 17 runs record `493a086-dirty`: a doc
  (`docs/wip/PI-MODULE-PLAN.md`) was edited in the checkout during the batch; the navigator code
  was 493a086's in all 30. Good for the milestone comparisons here; eval-harness would refuse the
  dirty ones. `scripts/golden.py` is not fixed: more than its import is stale (`make_run` builds a
  navigator by the old fields), left for step 9 (*revision 4: now row 6c, M7*).
- **Step 1:** `robots/duck/tests/test_plugin_sets.py`, the seam's attributes with their lines.
- **Step 2:** the import direction pinned by `test_plugin_direction.py`. There was no import loop
  at module level: `nav.run` imported `plugins.tof8x8`, and plugins imported the duck's
  `nav.runlog` (for `JOINTS`, now `duck_lab/joints.py`) and `nav.side_drops` (for `head_settled`,
  now in `plugins/duck_head.py`).
- **Step 3:** `libs/navcore` (package `navcore`, depends on `runfile` only) holds `follow`, `grid`,
  `frames`, `pace`, `stuck`, `sweep`, `explore`, `contract`, `decision`, moved by `git mv` with
  one import changed (`pace` imports `navcore.grid`). `camera` stays: it imports the duck's
  `nav.client`. The old `duck_lab.nav.<name>` paths are module aliases until step 8. The boundary
  table has the unit `navcore` (it may import `runfile`, never a robot, the runner or the host
  library, nor the installation readers); `libs/navcore/tests/test_import.py` imports each module
  alone and fails on any robot package loaded. The moved modules' own tests stay in the duck's
  suite for now and reach them through the aliases.
- **Step 4:** every member the navigator reads off a plugin is declared on its Protocol
  (`plugins/interfaces.py`; new `ArcLimits`, `Impairment`, `DerivedView`), checked by
  `test_plugin_sets.py` for the duck's set, with the duck's values pinned for sim and real. The two
  optional members are stated, not defaulted: `lateral` (`Rules`: `False`) and `place` (a source
  that cannot be placed states `None`). The watchdog beats for the navigator's streams, `state`
  always and `depth` when it has a depth socket (`run.streams`); nothing yet declares a robot's
  streams, so the sockets stand in. Gates: `test-duck`, `test-libs`, `lint` PASS; two mutants
  (a tof8x8 number, an unconditional depth beat) fail the new checks. Not covered: a navigator
  with no depth socket still fails at `range.open` (step 7); no simulator run (the milestone at 5m).
- **Step 5, slice 1 (reflex and cliff):** the decisions are `libs/navcore/src/navcore/guards.py`
  (`cliff_stop`, `reflex_stop`, the drop streak), pure functions of the plugin's hazards and
  numbers; `run.py` keeps the streak state, the recording, the survey and the turn to the path.
  `robots/duck/tests/test_stop_guards.py` (35 checks, `go_to` on scripted frames, each limit at,
  under and over) passed on the unchanged code first and unchanged after; three mutants (`<` to
  `<=` on the drop and the block, the streak check dropped) fail it. Not covered: real 15 Hz
  frames, `_arc_clear` and the pivot gate, the sweep guard, what follows a stop.
- **Step 5, slice 2 (head and drops):** the head was already behind the Looking plugin
  (`duck_head.look_at`, `restore`); `glance_at` and `look_along` only read frames and stay in
  `run.py`. `side_drops` turned out to be geometry, not the duck's: it moved whole to
  `navcore.side_drops` (one import changed; the old path an alias until step 8), its numbers still
  tuned for the 8x8 (parameters when a second sensor needs them). The low-band memory and the
  placing of a cliff stop's drops are `navcore.memory`; the navigator keeps the state.
  `robots/duck/tests/test_drop_memory.py` (70 checks) passed on the unchanged code first and
  unchanged after; eleven mutants on the moved comparisons and numbers each fail it. Not
  covered: real frames and the real head, the depth thread's concurrent use of the suspects.
- **Step 5, slice 3 (pivot and rest):** the pivot and kick rules were already in `duck_walk`; their
  decisions are now `navcore.pivot` (`can_pivot`, `tight_pivot_ok`, `arc_clear`, the tight-spot
  ledger passed in), which `duck_walk` calls with the duck's numbers. The rest, robotd's zero-move
  rule, left the tick loop: `Locomotion.come_to_rest` (declared on the Protocol; the duck's sends a
  zero each tick until the odometry is still), judged by `navcore.rest`. The `REST_*` numbers stay
  in `run.py` for the constants slice; `drive` (the kick, hold, restep, deadband) stays the duck's
  gait. `robots/duck/tests/test_pivot_rest.py` (89 checks) passed on the unchanged code first and
  unchanged after; three navigator tests built by `__new__` gained a `locomotion` line. Mutants on
  the comparisons, the numbers and the rest's order each fail named checks, except a rest without
  its sleep, caught only by the test hanging. Not covered: a wheeled robot's rest, real odometry
  timing, the tick loop's call order beyond the scenarios.
- **Step 5, slice 4 (constants):** `run.py`'s module constants were classed duck, neutral or
  unclear. The duck's moved to its profile as new keys with today's values: `locomotion.rest`
  (`window_s` 0.2, `still_m` 0.002, `still_deg` 1.0, `max_s` 2.0), `sensors.tof8x8.drop_frames` 3
  and `layer_m` 0.6; `configure` reads them. The neutral ones (loop timing, the stall rule) stay the
  core's; nine unclear ones stay in `run.py` for a later decision (`SWEEP_HORIZON_S`,
  `STUCK_MAX_GAP_S`, `FOLLOW_SPACING_M`, `PARTED_REPORT_M`, `FLOOR_CELL_M`, `FLOOR_NEAR_M`,
  `SURVEY_TIMEOUT_S`, `STATE_KEEP`, `RANGE_KEEP`). `robots/duck/tests/test_constants.py` pins the
  values as the navigator uses them; it passed on the unchanged code and after; seven mutants of
  the profile values fail it. The keys are required, so a duck profile version stored before this
  lacks them and the navigator refuses it (ADR-0034: such a store is converted in the same change);
  the store on this machine was empty (checked 2026-12-08).
- **Milestone 5m:** the baseline's batch again at 368ec93 (steps 0 to 5), from a worktree held at
  that commit, in `/work/microduck-nav-runs/rfc38-m5/arm-m5`: 30 of 30 passed (the baseline 30 of
  30), every run at RTF 1.0 with 0 unpaired truth, all 30 recording `brain@368ec939fc94` with
  `dirty: false`, no sudo prompt in the journal, the lock free after. Over the 30 runs, baseline
  against 5m: mean time 42.3 against 42.8 s, mean goal error 0.112 against 0.115 m, mean clearance
  0.229 against 0.229 m, lowest clearance 0.143 against 0.146 m; differences within the batch's own
  spread. The duck is unchanged by step 5 as far as this batch can show.
- **Step 6, part a (guardrails, anomaly, recovery, body):** `anomaly` moved whole to
  `navcore.anomaly` (an alias at the old path; its defaults tuned on duck recordings stay
  constructor defaults, listed as unclear). `guardrails` is the core's (`navcore.guardrails`) but
  for mapd's lost reasons: the duck's `RobotSide` passes `MAPD_BREAKS`. `recovery` is split: the
  logic in `navcore.recovery` with its numbers as arguments, the duck's module keeping its numbers
  (the 83 mm footprint, the 8x8's readings) in same-signature wrappers. `body` is split: reading
  robotd's state with `.get` is the core's, the duck's joint list its default. **Boundary:** navcore
  may import `worldmodel` (robot-neutral, standard library only; three fixtures). Proof:
  `robots/duck/tests/test_small_modules.py` passed on the unchanged code first and after; 42
  mutants killed; `make ci-fast` on main EXIT=0. Not covered: the real Navigator against the split
  modules beyond the existing tests (the 6m batch), `body`'s flags being the duck's (the LEGO
  connector's stops are not read there yet).
- **Step 6, part b (the Navigator class), 2026-12-08:** the loop, `go_to`, the goal rules and
  `configure` are `navcore.navigator.Navigator`; the goal rules `navcore.goals`; the robot
  protocol client `navcore.client` (3.4; `duck_lab.nav.client` an alias; navcore may now import
  `robotgate`). What a robot gives the core is a kit (`navcore.interfaces.RobotKit`: its plugin
  loader, local controller, joints, recovery numbers, sensor mount) and a profile source, read
  lazily so the lease still comes first; `RunWriter` and `Recovery` are Protocols there. The
  duck's `run.py` is 51 lines: `Navigator(CoreNavigator)` with `kit = DUCK_KIT`
  (`duck_lab/nav/kit.py`), the old constructor, its profile loaders, `host_links` (the boundary
  table lets only the duck read a host's sockets), and re-exports until step 8. The planner's grid
  is asked of `map_source or localisation` (the 6e seam, the same call today). Eleven commits,
  each gated. Proof: `robots/duck/tests/test_navigator_scenarios.py` (19 `go_to` scenarios on a
  kinematic fake robot and a fake clock, pinning results, events with their decision rules,
  commands and rpc calls) and `test_navigator_construction.py`, green on the unchanged code first
  and unchanged after; `test_navigator_kit.py` for the wiring; mutants: 22 of 25 behaviour
  mutants killed before and after, 13 of 13 move mutants after; `make ci-fast` EXIT=0. Survivors,
  pinned by no test: the `_walking` threshold, `hold_detour` ignored, the edges and suspects
  merge off. Not covered: no simulator run (the 6m batch), the core on a LEGO profile (6d), the
  sweep guard firing, glances, the health and camera threads, the real stream threads and the
  loop at 15 Hz.
- **Step 6, part c (the explorer, the server, the payload), 2026-12-08:** `navcore.camera`
  (`CameraClient`), `navcore.explorer`, `navcore.server` (`NavServer`, `GoalRun`, the API methods,
  `serve()`) and `navcore.payload`; the duck's old paths are aliases or thin subclasses that give
  the name, the run log, the navigator on the profile, the robot-side guardrails with mapd's
  reasons, the odometry scale, the `map.grid` call, calibration, SITES and the CLI. The core's
  defaults: no map (`map_grid()` None), no calibration procedures. The recovery numbers come from
  the kit (`Recovery` gained `START_MARGIN_M` and `away_target`). `scripts/golden.py` fixed (it
  builds its run as `test_replay.py` does; five hashes, the same before and after). The three 6b
  survivors are pinned (`test_navigator_rules.py`, 9 of 9 mutants killed). Proof: characterisation
  of the explorer, the server and the payload (`test_explorer_scenarios.py`,
  `test_server_goals.py`, `test_payload_goals.py`, fixtures generated by the pre-move code), green
  before and after each move; `test_server_defaults.py`; move mutants 18 of 28 killed, then 7 of
  the 9 real survivors killed by new tests; `make ci-fast` EXIT=0 on the rebased branch. Changed:
  `Payload._objects` raises a ValueError naming the missing sites folder (was a TypeError on
  None). Not covered: the explorer's `RETIRE_M` and `GO_TIMEOUT_S` (no scenario reaches them), the
  duck's odometry scale (the sim profile's is 1.0), `go_to_object`, `inventory`, a calibration run,
  any simulator run (6m), the explorer's `map.grid` and the server's coverage still read mapd
  unconditionally (6d, 6e).
- **Step 9, the connector (NXT first):** `libs/legoconnect` (`lego-connect`) in front of nxt-web's
  gate serves the navigator's robot protocol on a Unix socket: `hello`, `gate.*` relayed (each
  client its own gate connection, so the lease is the client's), `robot.move {vx, vyaw}` to the
  gate's `{left, right}`, `robot.state`, `robot.subscribe`. The state: `t_ns`, `wall_ns`, `epoch`
  (up by one when the gate comes back; odometry restarts), `odom` from the tachos, the gate's
  15 cm stop and deadman as `safety`, `move.applied` and `limited_by`. Speeds from the robot file
  and the profile, the wheel geometry from the adapter block or the command line, none built in.
  nxt-web's gate state gained `tacho` (additive; the gate socket did not serve the counts). Tests:
  the conversion and dead reckoning on numbers; nxt-web `--sim` (kinematic) behind the connector:
  a turn, a straight within 3 cm of the truth, the deadman, the 15 cm stop, the lease, a restart;
  five mutants killed. Not covered: MuJoCo end to end (its NXT geometry is in no robot file yet),
  the EV3, a reset that keeps the connection, the range and battery keys, the plugins.
- **Step 9, the plugins:** the Protocols moved to `navcore.interfaces` (relocation; the old path an
  alias until step 8), so a robot's plugins are checked without the duck's package. `robots/lego`
  (`lego_lab`, may import `navcore` and `runfile`) holds the NXT's and the EV3's set:
  `diffdrive@1` (`{vx, vyaw}` to the connector, which converts; a pivot or an arc, no kick; the
  rest by `navcore.rest`), `range1d@1` (the ultrasonic: one point ahead at its mount, no drops, from
  the connector's second socket, `range.stream` / `range.frame`), `dead_reckoning@1` (the
  connector's odometry placed at the start; its grid the site's extent, all free, never
  `EmptyMap`), `looking@none`. The numbers are the robots' profiles', added with `measured:
  "assumed"` and where each comes from (the gates' 15 cm stop, the EV3's 9.5 cm brake, the
  footprint, the duck's values); the schema's `range` kind gained the reflex keys. Both sets pass
  the Protocol conformance in sim and real variants; nxt-web `--sim` behind the connector, driven
  by the plugins: the belief within 3 cm of the truth, the range shrinking at the wall. Five mutants
  killed. Not covered: no navigator has driven them (step 10), the EV3 end to end, the EV3's gyro,
  every number unmeasured.
- **Step 9b (the NXT host's sockets), 2026-12-08:** an NXT host file (kinematic or MuJoCo, one
  code path in `simhost/nxt.py`) may carry a `connector` block naming `sprocket_diameter_m` and
  `track_width_m` (`legoconnect` guesses no geometry), optionally `program`, `profile` and
  `robot_file`; without it nothing changes. With it, reset starts nxt-web, then `lego-connect`,
  and returns once both sockets answer `hello` and `robot.state` has the gate's first state;
  `socket(host, "robot")` and `"depth"` give the duck's names, `map`, `gate` and `camera` stay
  None, the truth stays on nxt-web's port. `lab-nav-server` asks the host for a `map` socket only
  when the profile names `localisation.source` (`robots.declares_map`; the duck's mapd), so the
  NXT and the EV3 are given none and the duck is still refused without one. Proof:
  `libs/simhost/tests/test_nxt_connector.py` (real nxt-web and lego-connect on both kinds, restart
  with new pids, a clean `down`), `test_simhost.py` (the block, a connector that dies or stays
  silent), `test_navapi_notruth.py` (the three real profiles pinned); five mutants killed;
  `make ci-fast` EXIT=0. Not covered: no goal through `lab-nav-server` on a live NXT (step 10),
  `robots.gate_socket` has no default for a host with no `gate` socket (step 10 sets it),
  `remote.py:272-273` still requires `map`, the navigator's own `--map` (6d part iii), the MuJoCo
  geometry (no measured sprocket diameter), the EV3 (step 11: its gate has no `tacho` and the
  connector no gyro path).
- **Step 6d (the navigator reads only what a robot has), 2026-12-08:** (i) `navcore.universal`
  lists the keys the core reads for any robot (D14's, and the follower's lookahead, tolerance and
  turn rate, the pace's two distances and `footprint.radius_m`, which the core also reads); `configure`
  refuses a profile without one, naming it. The NXT's and EV3's profiles carry the missing ones as
  assumed numbers (the duck's, or the duck's margins over each radius), and a `localisation` block
  with only `grid_res_m` (the planner's cell), so their `plugins` name `dead_reckoning@1`, which reads
  the cell. The stall rule's own numbers (`goals.PROGRESS_M`, `NO_PROGRESS_S`) stay the core's policy,
  not keys. (ii) The core reads no capability's keys: the range plugin gives `drops` (`DropRules`,
  `NO_DROPS` for the ultrasonic) and `layer_m`; the localisation `source`, `landmarks`,
  `closure_agree_m`, `assoc_m`, `unique_m` (and the belief's own `fix` numbers); looking `along_m`,
  `continue_m`, `survey_steps`, `survey_step_deg` and the head's `overhead_clear_m`, `standoff_m`;
  locomotion `step_over_m` and `stand_turn_rate` (the explorer's survey turn no longer reads the
  duck's kick). The objects' limits are `None`, and `enable_objects` refuses, for a robot whose
  plugins give none. `libs/navcore/tests/test_capability_keys.py` reads every navcore module with
  `ast` and fails on one of those keys. (iii) The navigator binds the map socket when its
  localisation's `source` is set (the duck's mapd reads `localisation.source`, the key the runner's
  `declares_map` reads), is refused when `source` is set and no socket is given, and has `mapd = None`
  otherwise; the explorer's last grid and a goal's coverage then say `none` in the result
  (`map_grid`, `map`; `cells_explored` null) instead of asking mapd. (iv) `RobotKit.tof_cal` is
  `RobotKit.calibration`, the keys a kit adds to the calibration row (default none); the duck's kit
  writes `tof`. Proof: `robots/duck/tests/test_resolved_numbers.py` (the duck's resolved numbers as
  literals) passed on the unchanged code first and unchanged after, the scenario fixtures byte for
  byte (sha256 of the 19 files before and after) and the duck's profile untouched;
  `robots/lego/tests/test_core_nxt.py` builds the core on the NXT's and EV3's profiles, both
  variants, against a stub connector with a robot and a depth socket: no `mapd` (a map socket handed
  to it is never connected to), no watchdog or health thread, no `tof` or `sensor` key in the
  calibration row, a goal 0.6 m ahead reached on the stub's kinematics, and a profile without a
  universal key refused naming it; 46 mutants of the core, the plugins and the profiles in scratch
  copies, all killed (two weaknesses found by reading, the universal list unpinned and a map socket
  bound when given rather than declared, were pinned before they were run). `make ci-fast` EXIT=0.
  Not covered: no simulator run (the 6m batch); the real NXT or EV3; the health thread still starts
  for any robot given a run log, health block or not (it asks `robot.health`, which the LEGO
  connector does not serve: said once, not an error); `remote.py:272-273` and the duck's own
  `--map` arguments still require `map` (the duck's); the explorer on a LEGO robot beyond its
  survey and grid; Mission Control's NXT page tests were edited for the third plugin and not run
  (headless Chromium); stored profile versions of the NXT and EV3 (ADR-0034) were not looked for;
  every LEGO number is assumed; a profile is not refused at load for a missing universal key, only
  when a navigator is configured on it.
- **Step 6e (the map is the core's), 2026-12-08, RFC-0040's S0:** `navcore.interfaces.MapSource`
  (`ident`, `live`, `describe`, `grid`) and `navcore.mapsource` with `LiveMap(localisation)` and
  `FreeBox`. `Localisation.grid` is optional, declared by a new `live_map` (mapd: true;
  `dead_reckoning@1`: false and `grid = None`, as `place` is stated `None`). `configure` gives the
  navigator the localisation's `LiveMap` when it draws a map, else the free box, unless a run set
  `map_source` first; `mapd_grid` asks the map source alone (the 6b seam `(map_source or
  localisation).grid` is gone). The duck's planning is mapd's grid through `LiveMap`, the same call
  with the same arguments. The free box is all free, `live = False`, a square of the new profile key
  `localisation.free_box_m` (the NXT's and EV3's: 8 m, assumed, with a why; the schema knows the key;
  the duck's profile has none and is never asked) round the pose at the first plan, fixed from then
  on; `FreeBox(site_extent=...)` is the seam for a site's extent and nothing gives it until RFC-0040
  S1. The run records a `map` event (`mode: "free_box"`, `extent`, the cell, the frame) when the
  first goal plans, for any map source but the localisation's own `LiveMap`: the duck's run has no new
  row. `dead_reckoning@1` lost its grid, `bounds()`, its scene read and its `extent`, `scene` and
  `res_m` settings; `runfile.scenefile` is in `FORBIDDEN_MODULES` for `navcore` and `lego_lab`, and
  the checker's self-test fails an import of it in three forms in each. Not renamed: the core's
  `mapd`, `mapd_grid`, `map_grid` and `map_grid.json` (the RFCs do not ask for it, and
  `map_grid.json` is a run file the runner's scoring reads). Proof: the duck's four scenario fixtures
  (navigator, explorer, server, payload; sha256 of all 19 files in `fixtures/`) and
  `test_resolved_numbers.py` identical before the first commit and after each; `test_navigator_kit.py`
  edited for the new seam (it pinned `map_source=None` meaning the localisation); `test_mapsource.py`
  (navcore's own, no robot); `test_core_nxt.py` on the NXT's and EV3's profiles, both variants: the
  free box with an extent round a placed start pose that is not the scene's, recorded once, and
  `runfile.scenefile` never imported; a `MapSource` stub with a wall only it knew: the first plan,
  made from the start pose before any motion, goes round it; 14 mutants of the core, the plugins and
  the checker in scratch copies, all killed (a control copy with no change passes); `make ci-fast`
  EXIT=0 (its EV3 MuJoCo step skipped: no meshes). Two of them, the
  duck's mapd not live and a `LiveMap` never made, are killed by the duck's profile having no
  `free_box_m` (a crash), not by a different plan; a navigator that asks `localisation.grid` directly
  plans the duck the same and is caught only by the NXT test and `test_navigator_kit.py`. Not covered:
  the refusal of the free box where the scene has hazards the robot cannot sense (D19; the RFC gives
  no check that does not need the navigator or the plugin set to know the scene: what is missing is
  the definition of such a hazard in a scene, how the runner learns that a run will plan on the box,
  and the refusal's answer); the site's extent (no site concept in the code); `PriorMap` and a goal's
  `map` (S1); frontiers on a non-`live` source (the explorer and `explore`, `inventory` and
  `go_to_object` are not refused on a free box); the box fixed at the first plan, so a robot placed
  again later in one navigator's life leaves it (one navigator serves one goal today); no simulator
  run (the 6m batch is what shows the duck's grid path unchanged in a run); the real NXT or EV3;
  `duck_nav` is not given the `scenefile` entry; the decision inventory (`docs/adr/INVENTORY.md`
  rows for D9, Q10 and the `MapSource`) still says No. *Update 2026-12-09 (RFC-0040 step S2):
  the scene converter now exists (`runfile.scenemap`, the runner's alone) and gives the hazard a
  definition (a `drop` hazard or a box below the floor, Q3's), but the refusal is not built: how a
  robot "senses" drops is in no profile key and the runner cannot read a plugin set, no runner
  run can plan on the box until step 10 registers the NXT's navigator, and the refusal's answer is
  unspecified. RFC-0040 section 4's S2 Built note says what the operator has to decide.*
  *Update 2026-12-09 (step 10): the refusal is built, in the runner, on the operator's go for a
  `senses` key in `hello` (contract 1.11) and a runner-side refusal, `free_box_blind_hazard`. See
  the Step 10 note below.*
- **Step 6m (the milestone), 2026-12-08:** the duck's challenge batch at 9dc4a94 (6c, 6d and 6e;
  a worktree pinned at that commit, clean), the step 0 batch's method (challenges 4, 14, 15, 2, 3,
  1 x seeds 1 to 5, depth impairment 1), in `/work/microduck-nav-runs/rfc38-6m/arm-6m`: 30 of 30
  passed, every run at RTF 1.0 with 0 unpaired truth (the baseline: 30 of 30). Mean goal error per
  challenge 90 to 133 mm (baseline 99 to 124). Challenge 4's lowest clearances were below the
  baseline's (132, 157, 162 mm against a lowest of 192), so challenge 4 was run again on both
  commits back to back (`recheck/`): the baseline 197 to 271 mm, 6m 212 to 305 mm, 5 of 5 each.
  The batch's low ones are run-to-run spread, not a shift. Not covered: the duck's other
  challenges and arms (the night A/B is the operator's), more than five seeds per challenge, the
  LEGO robots (no navigator drives them before step 10).
- **Step 7a (the capability plugins move into the core), 2026-12-08:** `diffdrive@1`, `range1d@1`,
  `dead_reckoning@1` and `looking@none` (`lego_lab`) and `rules@1` (the duck's `plugins/rules.py`)
  are `libs/navcore/src/navcore/plugins/`, by `git mv` with their imports changed to
  `navcore.plugins`; `robots/lego` is gone, its `pyproject.toml` and lock too, and the Makefile's
  `lego-sync` and `LEGO_DIR`. The duck imports `Rules` from the core in three places (its registry
  and two tests); nothing else of the duck changed. The tests moved with the code to
  `libs/navcore/tests`, all of them: they test plugins on the robots' numbers read from
  `robots/<robot>/profile.json`, not a robot's package, and run in navcore's own environment.
  `make test-lego` stays (CI's `ci-fast` names it) and runs them there, with `test_nxt_sim.py` in
  front of `lego-connect` and `nxt-web --sim`. The boundary table loses the `lego_lab` unit:
  `navcore.plugins` is in the `navcore` unit, so it may not import a robot, the runner, the host
  library, the connector or `runfile.scenefile`; the checker's self-test holds a file in the plugins'
  own folder to each, and `test_import.py` imports each plugin module alone. Proof: the duck's
  plugin-set, plugin and local-controller tests pass with only those three import lines changed;
  `test_plugin_sets.py` for the NXT and the EV3 passes unchanged in what it asserts; the duck's 19
  fixtures and `test_resolved_numbers.py` identical (sha256 before the first commit and after each);
  `make lint`, `test-libs`, `test-duck`, `test-lego` and `test-control` EXIT=0. Mutants in a scratch
  export of the committed tree: a plugin module importing `duck_lab.nav.run`, `labrunner`,
  `simhost`, `legoconnect`, `nxt_lab`, `runfile.scenefile` (two forms) or `runfile.installation` is
  refused by the checker (8 of 8), and the self-test fails when `scenefile` leaves `FORBIDDEN_MODULES`
  or the core may import the duck's navigator unit (2 of 2); the controls pass. Not covered: the
  docs' history (the decisions, the 6d and 6e notes and ADR-0035's context name `robots/lego` as they
  did); the plugin tests still read `robots/` from the repository root, so they do not run from a
  wheel; no simulator run (the 6m batch).
- **Step 7 (the loader), 2026-12-08:** `navcore.plugins.load(profile, own)` builds the set a
  profile's `plugins` block names: each name is looked for in `own`, the robot's package's registry
  of what exists for that robot alone, then in the core's `PLUGINS`; a name or a version neither
  has is a `LookupError` naming the interface and the name, and an object that is not its
  interface's Protocol a `TypeError`. A learned local controller is left to the robot's kit, as the
  duck's loader did; `navcore.plugins.local_controller` gives a robot with only the core's the
  profile's `rules@1` and refuses a run's override. The duck's `plugins.load` is that loader given
  its `REGISTRY` (which still holds `rules@1`, the same class, so its tests are unchanged); the
  duck's numbers and fixtures are untouched. The NXT's and the EV3's profiles name `diffdrive@1`,
  `range1d@1`, `dead_reckoning@1`, `looking@none` and `rules@1`, in place of `nxt-tracks@1`,
  `nxt-ultrasonic@1`, `ev3-wheels@1` and `ev3-ultrasonic@1`; the old names resolve nowhere and a
  test says so for each. **ADR-0034:** no `profile_version` bump and no converter, because the
  `plugins` field keeps its shape (interface to `name@version`) and the one change to the schema
  loosens it (`looking@none` has no version, so the name pattern accepts it, and only that name), so
  every file read before is read now; the old names are values the schema never knew, and no code
  resolved them. `test_profile_schema.py` pins that `looking@none` passes and another name with
  `@none` does not. The navigator now refuses a range sensor given no depth socket by name, in place
  of a `KeyError` at `range.open` (step 4's open item); its map socket was already the localisation's
  (6d). The registration holds neither plugins nor sockets (`REG_KEYS` has no such key) and is not
  changed: the profile names the plugins, the robot's kit gives its package's registry, and the
  host's file gives the sockets. Mission Control's `test_nxt_page.py` (five modules in the Modules
  tab) and `test_nxt_registered.py` read the new names; the EV3 has no page test. Proof:
  `test_plugin_load.py` (navcore's, no robot), `test_plugin_sets.py` and `test_core_nxt.py` on the
  NXT's and EV3's profiles through the loader, `robots/duck/tests/test_plugins.py`,
  `test_profile.py`, `test_registration_file.py` and `test_local_controller.py` for the duck;
  `make lint`, `test-libs`, `test-duck`, `test-lego`, `test-control` and `test-control-page` EXIT=0
  (the page run's `test_nxt_page.py` PASS, not SKIP: the meshes are present). Mutants in scratch
  copies, 17 of 17 killed (the control copies pass): the loader resolving an old name silently, the
  core's names winning over the robot's, the robot's registry ignored, no interface check, a learned
  controller built by the core, the core accepting a learned override, `looking@none` unregistered,
  the loader dropping `rules@1`; the NXT's profile keeping `nxt-tracks@1`, the EV3's keeping
  `ev3-ultrasonic@1`, either dropping `looking@none` or `rules@1`; the schema refusing `looking@none`
  or accepting `@none` for any name; no named refusal of a missing depth socket; the duck's loader
  not giving the core its registry, and its gait registered as the sensor. Not covered: a stored
  profile version of the NXT or the EV3 in a profile store on a machine (the operator's store was not
  opened; one that names an old plugin is refused at load, naming it, and was never run by any
  code); Mission Control's EV3 and the registered NXT robot file beyond the two tests above; a robot
  package of the LEGO kind with its own registry (none exists); no goal driven through the loader on
  a live connector (step 10); a registration or host file declaring a robot's streams (the
  watchdog still takes its streams from the sockets); no simulator run (the 6m batch).
- **Step 9c (the robot-neutral run writer and the range frame), 2026-12-08:** the run writer is
  `navcore.runlog.RunLog`, the `RunWriter` of `navcore.interfaces`: the duck's `RunLog` moved there
  (D13: the navigator's), with what is a robot's passed in. In `navcore`, not `runfile`, because it
  implements the navigator's own Protocol and the boundary table lets `navcore` import `runfile` and
  not the reverse (`runfile` imports nothing of the lab); it needs nothing of the duck. The robot
  record (`robot_record(name, profile)`: the name is the run key's first part, the footprint the
  profile's), the declared signals (`declared_signals(joints, imu, body_state)`: the duck's list in
  the duck's order, or the navigator's four alone for a robot with no IMU, joints or body), the
  writer's name and the record kind of the sensor's frames (`frame_kind`) are arguments. The duck's
  `duck_lab.nav.runlog.RunLog` is the same class with `ROBOT`, `SIGNALS` and `duck-lab`, with its
  old signature and names. **The range frame** is a new record kind, `range_frame`, one JSON message
  on `/miniview/range_frame`: `range_m` (null for nothing in range), `frame_t_ns` (the connector's
  `t_ns`), and a depth frame's optional `seq`, `state_t_ns`, `pair_dt_ms`, `t_src`, `pose` and
  `derived`, which is what `range1d@1`'s `payload()` already gives, so the navigator is unchanged. It
  is written, validated, kept by `RunData` as `ranges` and listed as a `sensors.range` stream only in
  a run that has one. **ADR-0034:** a new record kind changes no field of an old record, which is
  decision 3's addition (ADR-0007's item 7, the signals tick, went the same way), so the format
  stays 2, no run is converted and a duck run has none; ADR-0007 item 9 and the Observatory's
  `CONTRACT.md` say so. Proof, the duck's file: four harness runs (`navsim`: a reach, a doorway, a
  held-off goal, a stuck robot, each with a depth frame and signals before and after the goal) written
  before and after the move are byte for byte the same files (sha256 of each `run.mcap`; the uuid and
  the start time fixed in the script, nothing else normalised); `test_run_shape.py` pins the digest
  of each run's records from the pre-move code. The duck's 19 fixtures and `test_resolved_numbers.py`
  identical (sha256 before the first commit and after each). Proof, the NXT: `test_core_nxt.py`
  gives the core on the NXT's profile (the stub connector, its depth socket reading 2.0 m) the
  writer with the NXT's robot, four signals and `range_frame`, and drives 0.6 m: the run is closed
  under `nxt/unmapped`, the robot is `nxt` with the profile's footprint, it holds its range frames
  (29 in the run read; paired, placed, 2.1 m ahead of the pose), ticks, signals, a `reached`
  segment and no depth frame; `runfile`'s validator accepts every record and the catalog the
  Observatory serves from loads it with no reject; the same run through the Observatory's own
  service (`make_server`, in its environment: the run list, the summary with `sensors.range` 29,
  `rejects` 0, the presence answer) was read once by a script, not kept; `test_range_frames.py` (the
  Observatory's) pins the shape of such a run through its catalog, its service and a followed run.
  Mutants in scratch copies of the committed tree, 24 of 24 killed: the writer naming the robot
  `duck`, dropping or re-kinding the range frames, ignoring `frame_kind`, a record kind missing from
  the reader, the validator or the run store, no `sensors.range` stream or one in every run, a bare
  `range_m` rule, the derived points or a null `range_m` not written, a session or a closed run not
  dropped, `HOLD_S` 0, and the duck's frames without `t_src`, as range frames, its robot, writer,
  signals or `evaluation` changed, the signals in another order, `navcore.runlog` importing the
  duck or `runfile.scenefile` (the boundary check). One was killed by `test_runlog.py` only (the writer's
  radius from the duck's constants); `test_core_nxt.py` now checks the whole robot record.
  `make lint`, `test-libs`, `test-duck`, `test-lego`, `test-observatory`, `test-control` and
  `ci-fast` EXIT=0. The commits are four, not the three their first two messages say. Not covered:
  nothing writes an NXT run in a goal run yet (step 10: `GoalRun.new_runlog` for the NXT, whose
  robot name and writer are then chosen; the name `nxt` is the adapter's, passed in, no kit or
  profile field gives it); no simulator, no live connector, no brick; the Observatory's pages (the
  `runstore.js` list of kinds and its `sensors.range` count, chromium) were edited and no page test
  ran; no range viewer and no `sensors.range` entry in the timeline (`/presence`), and `/sensor`
  still says "no raw depth frames" for such a run; Rerun and Lichtblick were not opened on a range
  frame (`make test-run-compat` not run); the importer (`observatory import`) writes no range
  frames; a depth robot's `frame_kind` is the writer's default, not read from a profile;
  `RunWriter` does not list `finish` and `key`, which the payload and the server call; the signals
  of the NXT omit the IMU and the body by the caller's word, nothing checks them against its state.
- **Step 10 (the NXT's registration and Mission Control), 2026-12-09:** `make_navigator` no longer
  answers 501 for the registered NXT. Three commits: the contract (1.11), the free-box refusal and
  the NXT. **Contract 1.11** (the operator approved both changes, 2026-12-09): `hello` reports
  `senses: {drops}`, derived from the range plugin's `drops` rules (`contract.senses`, one source:
  `range1d@1` gives `NO_DROPS` and so `false`, the duck's `tof8x8` `true`; a server that gives no
  range plugin raises), and a map's `source` may be `scene`, which a scene-mode goal's map record
  now says (`{mode: "scene", source: "scene"}`; the runner hands the navigator that source, so
  RFC-0040 S2's `grid_file` is retired). The duck's behaviour and run file are as before: its
  fixtures, `test_resolved_numbers.py` and `test_run_shape.py` sha256 unchanged, except the one
  approved fixture (`payload_goals.json`, the `hello` lines). **The refusal** (D19, RFC-0040 Q10 as
  answered): `free_box_blind_hazard`, the runner's, in `goal.start` after the `map_mode` checks and
  before the last goal is closed. It applies when the goal would plan on the free box (the
  profile's `localisation.source` is absent and the goal names no `map` or `map_mode`), the host
  simulates the scene (a real host has none the runner knows), the scene has a hazard (a `drop` or a
  box below the floor: `scenemap.hazards`) and the navigator's `hello` says it senses no drops now
  (asked at the goal; a `hello` with no `senses`, a contract below 1.11, is refused too).
  `libs/runner/CONTRACT.md` has the answer. **The NXT:** its registration names `python -m
  navcore.generic`, the core's navigator for a robot that is a plugin set and a profile (no robot
  package; navcore's own environment); its run writer names the robot by the profile's `id`
  (`nxt-shooterbot`), declares the navigator's signals without an IMU or body state, and keeps the
  sensor's frames as `range_frame`. Mission Control's `NxtAdapter.make_navigator` returns the
  duck's `DuckNavigatorClient` at the adapter block's `navigator`, else the installation's
  `robots.<robot>.navigator`, else 127.0.0.1:8061, for a robot file whose profile declares
  `capabilities.navigator` (the NXT's now does: point goals, `within_s`); the old `robots.nxt` file
  declares none and still gets the 501. The 9b items: `simhost.gate` gives a kind's gate, which for
  the NXT's kinds is the connector's robot socket (`Kind.gate_is_robot`), and `gate_socket` takes
  it; `remote.py` hands a navigator `--map` only when the profile's localisation names a source.
  The profile numbers stay `measured: "assumed"`; the profile gains an `evaluator` block (the
  duck's four numbers, assumed too), which the runner's truth guard needs. **Two things the
  operator's brief did not have:** (1) the connector *does* serve `robot.health`, passing it to
  nxt-web, which answers `{ok, battery_mv, link}`; the core's health thread read as robotd's
  recorded "unhealthy" and wrote health signals the NXT's run does not declare, which killed the
  run writer. The thread is now for a robot with joint limits only (`_body`), the duck's rule made
  explicit, and nothing asks `robot.health` of the NXT (a mutant that does is killed). (2) The
  runner's `GoalWatch` built a truth guard that read the duck's `apartment_layout.json` through
  the registration's `sim` folder, which the NXT has none of, and `SystemExit` ended the
  runner's handler thread: the goal ran with no one watching it and no answer. The guard now takes
  the scene's own boxes for a robot with no simulator files (the layout rule `layout_from_boxes`,
  boxes above the robot's `footprint.height_m` pass over it), and a goal the runner cannot watch
  is cancelled with an answer that says so. **Proof:**
  `apps/mission-control/tests/test_nxt_navigator_sim.py`, in `make test-control` (the NXT's
  navigator is started by `lab-nav-server` from the registration; Mission Control's
  `MissionControl` and its `rt.navigator` start and poll every goal; nxt-web `--sim` and
  `lego-connect` through `simhost` on free loopback ports; no duck, no `sim-lock`: that lock is
  taken by the `sim-*` targets only, and `test-lego`'s own simulator tests use free ports without
  it). One run per goal on a freshly reset simulator: (a) the scene mode, the NXT at (0, 2.3) to
  (1.0, 2.3) across the bedroom wall, the plan through the door gap; (b) a prior map, a floor plan
  written as a file of its own (`source: floor_plan`), (-0.4, 2.3) to (1.0, 2.0), the plan through
  the same gap. Each is reached by nxt-web's truth (`/api/sim/truth`: the runner's samples end
  within the profile's `evaluator.reached_m` 0.30 m of the goal and so does nxt-web's truth
  afterwards; the runner's truth guard finds no contact and no approach to the stairs; the stairs'
  rectangle is never entered), the Observatory's catalog loads each run with no reject, range
  frames kept as a `sensors.range` stream and no depth frame, and the map record says
  scene/`scene` or prior/`floor_plan`. The free box, for the NXT on the apartment, is refused by
  the runner's API with `free_box_blind_hazard` naming the robot, the scene, the stairs and what to
  give, and Mission Control's client reports it as a refused goal; the robot does not move and
  the runner counts no goal. **`evaluator.reached_m` is 0.30, not the duck's 0.25, and why:** the
  navigator stops within `goal_tol_m` 0.15 of where it believes it is, and a robot with no
  localisation but its tracks' dead reckoning is further off by truth. With 0.25 the e2e passed 10
  of 10 runs per engine, then missed in 1 of 5 kinematic runs (0.256 m by truth; 5 of 5 MuJoCo);
  the truth's end distances over 60 goal runs were 0.07 to 0.26 m (kinematic prior-map course:
  median 0.22). The number is the profile's, assumed like the rest, and the profile's `measured`
  says so; the navigator never reads it. With 0.35 (the agent's first choice): kinematic 8 of 8
  and MuJoCo 8 of 8 runs passed (30 checks each), end distances up to 0.254 m; the operator chose
  0.30 (2026-12-09), above the worst 0.26 m seen, with less slack: at 0.30 kinematic 5 of 5 and
  MuJoCo 5 of 5 runs passed, every check. A bathroom prior-map course, with a floor
  plan that has a wall the room does not, missed the 0.25 m in 4 of 25 MuJoCo runs (the
  navigator said reached, nxt-web's truth said 0.27 to 0.30 m away, the dead-reckoned heading
  having turned about 0.2 rad more than the robot); it was replaced by the door course above, and
  the error was not tuned away: widening the connector's track width made it worse (8 of 8
  failed). Mutants in
  scratch copies of the committed tree, 13 of 13 killed by the unit tests (`senses.drops`
  hard-coded `true`; a core server that gives no `senses`; the refusal skipped; the refusal
  applied to a robot that senses drops; the scene source recorded as `prior`; the registration
  without its navigator; the health thread asking `robot.health` of the NXT; the gate default
  gone, and the gate default the depth socket; the truth guard with no scene layout; an unwatched
  goal left running; `--map` always given; Mission Control's 501 again), and three of them (the
  registration, the refusal and the source) also by the e2e alone. The duck: 19 fixtures,
  `test_resolved_numbers.py` and `test_run_shape.py` byte for byte as before apart from
  `payload_goals.json`. `make lint`, `test-libs`, `test-duck`, `test-lego`, `test-simhost-nxt`,
  `test-observatory`, `test-control` and `test-control-page` EXIT=0 on part B; `test_prior_goal.py`
  read the navigator's log while it was written and failed twice in a row under `make test-lego`
  on a loaded machine (a half-written line), and now reads complete lines. **Where the RFC was
  silent, the smallest rule:** `senses` missing is "did not say" and is refused; a real host
  (no truth) is not refused; the generic server is `navcore.generic` in navcore's environment,
  not a robot package; `evaluator` numbers the duck's, as assumed; the run key's robot is the
  profile's `id`. **Not covered:** the real NXT or a brick (no run with `variant real`, no
  hardware, no `senses` on a real host's refusal, which is not applied there); the EV3 (step 11:
  `navcore.generic` takes its profile but nothing ran it); `go_to_object`, `go_to_area`,
  `explore` and `inventory` goals on the NXT (the `capabilities.navigator` declares point goals
  only); a prior map whose floor plan has a wall the room does not (tried on the bathroom: 5 of 5
  kinematic runs passed, 4 of 25 MuJoCo runs missed; not in the committed test, so the plan
  going round a wall only the file knows is not proved); a goal the robot
  cannot reach, a stuck robot or a lease taken away on the NXT through Mission Control; Mission
  Control's HTTP API and its page for a goal on the NXT (only the adapter's client was driven;
  `make test-control-page` ran and passed but has no NXT goal test); the Observatory's pages on
  an NXT run (the catalog loaded it; no page, no `sensors.range` viewer); the odometry's accuracy
  (the profile's numbers and the connector's geometry are assumed, the sim's own; the truth ends
  up to 0.26 m from the goal on the kinematic prior-map course, so `reached_m` 0.30 leaves 0.04
  m, chosen from 60 runs, not from a model of the error); a scene other than the apartment; the
  NXT's profile numbers (all `assumed`); the `evaluator` block's other numbers (copied from the
  duck); the stale-profile case (a profile version changed between `hello` and the goal) on the
  NXT; the runner on the tailnet or any machine but this one; and `make test-nxt-page` and `make
  test-run-compat`, which `ci` runs and this did not.
- **Acceptance gap N7 (the ultrasonic's memory on a map), 2026-12-09:** NXT in MuJoCo, scene mode,
  (0.91, 2.22) to (2.0, 0.5): the goal ended `refused`, "no path on the map", after 22 s. The cause,
  from the run's ticks and the simulator's truth: `range1d@1`'s echo is the nearest in the 30 degree
  cone, and the memory put it on the beam's axis. From the hall (truth (0.17, 0.66), heading -1.13
  rad, 0.27 m from the door's wall) the cone's edge read the office's cabinet at 0.73 m, 15 degrees
  off, at (0.67, 0.02), with the axis free for 1.68 m; the point went to (0.41, -0.12), 0.3 m from the
  cabinet and in the door gap (x 0.44 to 0.56, y -0.2 to 0.6). 11 of the 29 points the refusal was
  made on are in the gap, and 4 more lie 0.09 to 0.17 m north of the cabinet, which ends at y 0.18:
  its edge's echoes, put on the axis. The memory is never cleared by a beam that later reads free,
  and the belief was 0.08 m off the truth by then, a second, smaller error. The rule: the sensor may
  declare `sensors.<id>.fov_deg` (the NXT's is 30, nxt-web's `us_cone_deg`), and `range1d@1.map_explains`
  says whether the map's nearest surface across the cone is within the echo plus the lethal ring
  (`footprint.lethal_m`, which the planner grows round every map surface anyway); the navigator's
  `_remember_frame` then adds no point. An echo nearer than the map's surface by more than the ring
  is a new obstacle and goes on the axis as before; a sensor with no declared cone, and the duck's
  8x8, remember as they did. On the recorded beams the memory is 20 points before and 1 after, none
  in the gap, and a path crosses the door (`test_range_memory.py`, which fails before: 8 points in
  the gap). **Not changed, and why:** the end state. `libs/runner/CONTRACT.md` defines `refused`
  as "the navigator would not start or go on, and says why: no path on the map",
  `Navigator.go_to` answers it after any time spent and the duck's explorer reads that same
  answer, so a goal that moved and then lost its path ending `failed` is a change of the
  contract's meaning and of the duck's runs: a version change, left to the operator.
  **A residual case, documented and not changed (the operator did not decide to change the
  rule):** `range1d.map_explains` attributes an echo to the map when any ray across the cone
  meets an occupied cell up to echo plus ring, including a map wall nearer than the echo at the
  cone's edge. A real obstacle behind such a wall that gave no echo of its own is not
  remembered; the brick's 15 cm obstacle stop (`robotd.rxe`, nxt-web's Deadman mode) is the last
  guard against it.
  **Not covered:** MuJoCo runs of this course are not repeatable to the cm: 5 of 5 runs before
  the rule reached the goal (the refusal did not recur) and 3 of 3 after, so no end-to-end test
  is kept and the rule is proved on the recorded beams only; the kinematic engine cannot run the
  course (its odometry's heading drifts, the belief ends 0.8 m from the truth and the goal
  stalls with or without the rule); the EV3's profile declared no cone until 2026-12-10
  (docs/wip/EV3-NOPATH.md: echoes were remembered, a ghost point in the door gap closed it); it
  now declares 30 degrees, which does not remove every such point: live runs still remember 1 to 3
  in the gap (mostly a pose 50 ms stale in a pivot, same file); nxt-web's `us_cone_deg` is "from
  memory of the data sheet", not measured.
- **Step 11 (the EV3, 2026-12-10), all but Mission Control's adapter:** the plan and its decisions
  are `docs/wip/STEP11-EV3.md`. **The gate** (`apps/ev3-gate`) now sends, beside its old keys,
  `motors` (the ports of its two wheel motors, `--left` and `--right` as ev3dev letters, B and C
  by default: the gate's own configuration, as nxt-web's status has the NXT's, so the profile
  holds the names and not the ports), `tacho` (the positions keyed by those ports, the NXT's
  shape), `powers` (the commanded duty by joint name: a power, not an angle), `speeds` (the
  tacho's `speed` in degrees per second, read with `count_per_rot`) and `joint_velocities` (rad/s
  by joint name); the MuJoCo hardware reads the wheel joints' velocity. **The connector** reads
  the EV3 gate: the ports from `motors`, the distance from `tacho`, and the heading from the
  gate's gyro when the profile declares a sensor of kind `gyro` (`Settings.gyro`; the gyro counts
  clockwise, so the yaw turned is its change reversed; a sample with no reading, or the first
  after a gap, takes the tachos' yaw). **simhost's `ev3-mujoco-sim` host** takes the NXT's
  `connector` block, starts `lego-connect` after the gate and serves the `robot` and `depth`
  sockets; the installation takes an `ev3-gate` host:port connection. **ev3-base's profile** names
  `joints.names` (`left`, `right`; the caster is fixed), declares the `stuck`, `time_limit` and
  `max_speed` goal guardrails and a point-goal navigator (the core's, `navcore.generic`: its
  registration names it), says in its description what the gate enforces whoever drives (the
  lease, the 0.6 s deadman, the 15 cm forward stop, an always-accepted STOP: they stay in
  `control` and `sensors.range.emergency_mm`, no schema field was added), and has an `evaluator`
  block (the NXT's numbers, assumed). **ev3-track3r and ev3-spike3r have a profile**, no
  registration and no navigator: factsheet, kind, joints and sensors read from the LDraw model's
  motor and sensor parts (Track3r: two Large Motors and a Medium Motor, one IR sensor, tracks;
  Spike3r: two Large Motors, a Medium Motor, one IR sensor, `LEGGED`, no `body.drive`, which names
  only tracks and wheels), a footprint from the built URDF, no speed (none measured, none
  estimated), no goal guardrail (nothing runs them). Their ports are the EV3 convention, said not
  verified. **Proof:** `make test-ev3` (the new keys, `Ev3devHardware` against a sysfs folder, 25
  mutants killed by `make test-ev3-mutants`); `test_state.py` and `test_ev3_sim.py` (the connector
  in front of the gate on MuJoCo: the belief's yaw is the truth's turn within 0.03 rad, its travel
  the truth's within 3 cm); `test_ev3_connector.py` (simhost); `test_ev3_profiles.py` (the three
  profiles against the schema and their URDFs); and
  `apps/mission-control/tests/test_ev3_navigator_sim.py`, in `make test-control`: the EV3 gate on
  MuJoCo, `lab-nav-server` for `ev3-base`, `navcore.generic` under it, the scene mode through the
  door gap (to (1.0, 2.3)), the free box refused as for the NXT, and a prior map (to (1.0, 2.0)).
  Six consecutive goal runs reached their goal by the gate's truth, 0.05 to 0.15 m from it in 4.9
  to 17.8 s, the runner's truth guard clean; each read back through `runfile`'s catalog (no
  reject, range frames, `joint_left` and `joint_right`, the map record) and one pair through the
  Observatory's own HTTP service (`make_server`: `ended`, `rejects` 0, verdict `reached`,
  `sensors.range` 239 and 96, `signals.joint_left` and `signals.joint_right` 239 and 96). **What
  the first runs found:** with step 9's numbers (yaw_gain 8.02, pivot band 30 over 15 degrees, at
  4.2 rad/s: 24 degrees in a 0.1 s tick) the robot turned left and right by turns, 24 to 58 sign
  changes of the turn rate in four runs, two reached the goal and two ended `stalled` and
  `refused`. The profile now has yaw_gain 3.0 (the NXT's 0.29 a tick) and a pivot band of 60 over
  30 degrees; which of the two matters was not isolated; the test holds the sign changes at 15 or
  fewer (the six runs had 1 to 8). **Not covered:** a brick (nothing ran on one: the ev3dev sysfs
  paths, the `speed` unit and the gyro's sign are from its documentation and belief); the real
  EV3's gyro drift (the simulated one has none, so the heading is exact, and the belief ends 0.04
  to 0.15 m from the truth by the tachos' slip alone); a goal sent through Mission Control's
  `POST /goal-runs` on the EV3 (its adapter was built after this note: `joint_ports`,
  `joint_velocities`, `joint_powers` and `make_navigator`, which gives the EV3 the NXT's client
  when its profile declares a navigator; the end-to-end test drives the navigator client
  directly); a Body tab card for `joint_powers`; the EV3 on the kinematic engine (there is none);
  a goal the robot cannot reach, a stuck robot or a taken lease on the EV3; the cone (declared 30
  degrees after the prior-map run's refusal, a partial fix, docs/wip/EV3-NOPATH.md, still the
  simulator's number, not a brick's; the points that remained were placed with a pose 50 ms
  stale, and every frame is now placed with the pose at its capture time, `navcore.capture`,
  interpolated between the two states round it, not placed when the bracket is wider than 2.5
  spacings: on the frozen corpus the EV3's door-gap points fell from 37 to 26 (the runs recorded
  20), `plan()` found at 139 of 139 ticks against 137, the heading error p90 from 0.21 to 0.05 rad;
  the NXT's heading error is unchanged and 6 closed-loop runs per arm gave 7 and 7 EV3 gap points;
  the points the belief's own drift leaves are not addressed); before it `range1d@1` remembered
  off-axis echoes as the
  NXT's did before N7 (the prior-map run met it, once in nine); the speed and the turn rate are
  assumed (the model's numbers); `reached_m` 0.30 was chosen for the NXT and kept, the six
  runs ended within 0.15; Track3r's and Spike3r's profiles are read from the LDraw file, no robot
  was built or measured, and no gate drives them (the EV3 gate has two
  wheel motors).
- **Step 8 (the shims, 2026-12-10; the operator's go: "you have my explicit go for step 8", after
  being shown the files it deletes):** the plan is `docs/wip/STEP8-SHIMS.md`. The fifteen alias
  files are deleted: `duck_lab.nav.{anomaly, camera, client, contract, decision, explore,
  explore_run, follow, frames, grid, pace, side_drops, stuck, sweep}` and
  `duck_lab.plugins.interfaces` (the duck's `nav` package keeps `body`, `calibration`,
  `controller_args`, `guardrails`, `kit`, `recovery`, `run`, `runlog` and `server`). `run.py` no
  longer re-exports `LeaseLost`, `decision`, the goal rules (`NAV_FIXES`, `nav_fixes`,
  `goal_ring`, `goal_rings`, `plan_narrowing`, `Progress`, `NO_PROGRESS_S`, `PROGRESS_M`,
  `STALLED_WHY`), `LOW_CELL_M`, `LOW_FRAMES`, the navigator's constants or `streams`; what used
  them imports `navcore`. The duck's source, `scripts/golden.py`, `scripts/stabilize/*`,
  `nav2/bridge.py`, every test and every probe import the navcore module (`explore_run` is
  `navcore.explorer`, `plugins.interfaces` is `navcore.interfaces`), and the stale references are
  gone: `duck_lab.nav.cliff`, removed by `b90731dd`, was still named in the Observatory's
  `eye.js`, `exploredepth.js`, `CONTRACT.md` and `test_eye_pages.py`, now the duck's profile
  (`sensors.tof8x8.mount.pitch_offset_deg`). So the "alias until step 8" remarks in step 3, 6 and
  7a above say what was true when written. `test_plugin_direction.py` says what is true now: a
  plugin imports no `duck_lab.nav` module and importing the plugins loads none (the neutral modules
  are navcore's). **The guard:** `scripts/check_boundaries.py` has a text rule, run by `make lint`,
  that fails on any of those fifteen paths or `duck_lab.nav.cliff` in a `*.py`, `*.js`, `*.json`,
  `*.toml`, `*.md`, the `Makefile` or `.github/workflows`, and on `from duck_lab.nav import
  <alias>` (or `cliff`) in a `*.py`; `docs/history`, `adr`, `rfc`, `prd` and `wip` keep the old
  paths as written; its self-test has a hit per file kind and the allowed places.
  **Not covered:** no simulator run
  (no alias was reached by a string a running stack resolves; `registration.json` names
  `duck_lab.nav.server`, which stays), so the duck's navigator is covered by `test-duck` and
  `test-control` only; the guard reads dotted names, not slash paths (`closure_replay.py` and
  `loco_replay.py` read `duck_lab/nav/frames.py` and `follow.py` from an old git revision or base
  checkout, as they were).
  **The Nav2 bridge:** `nav2/bridge.py` had imported `duck_lab.nav.cliff`, which has not existed
  since `b90731dd`, so it could not import. It now builds `Tof8x8(load_profile("sim"))` (the
  mount is the profile's 2.5 degrees, radial, which is `calibration/sim.json`'s `tof` block) and
  calls its `depth_points` and `drop_points`; on 200 random frames the old `nav/cliff.py` and the
  plugin gave the same points. `test_nav2_bridge.py` runs the bridge's depth loop on a flat frame
  and one with a drop, with the ROS modules stubbed. **Not covered:** ROS itself (rclpy is in the
  Nav2 container only), the bridge's sockets, odometry and `send`, and the container: nothing
  provides `navcore`, `runfile` or the duck's profile there, so the spike's image is not shown
  to run it.
  **The probes:** `test_probe_imports.py`, in `make test-duck`, looks up every import of every
  file under `robots/duck/sim` with `find_spec`; `mujoco` and `scipy` are the simulator python's
  and are skipped by name.
  **The other "until step 8" re-exports** went too, on the operator's go for all of step 8:
  `duck_lab.payload` no longer re-exports `KINDS`, `Handler` or `Server`, `duck_lab.nav.server` no
  longer re-exports `Handler`, `Server`, `SeededMap`, `UnixServer`, `bad_start_pose`,
  `interior_point`, `seed_map`, `ENDS` or `GOAL_KINDS`, and `duck_lab.nav.runlog` no longer
  re-exports `HOLD_S` or `NOWHERE`; the four tests that read them there import `navcore`. What
  stays is real: `body.py`, `guardrails.py` and `recovery.py` re-export the core's names as the
  duck's own surface (their docstrings say so, and none promises removal), and `server.Rpc` is
  used by the server.

## 5. Not in this RFC

Profile v2, the `layers` rename and `hello` reporting the layers (RFC-0025 step 2, which migrates
every profile at once: no interim shape here); the Burger's plugins and connector (RFC-0025 steps
5a and 5b); the 8x8 sensor and mapd on the LEGO robots (the Pi module); a learned controller for a
LEGO robot; the real LEGO robots (the same plugins once the robots carry their sensors).

## 6. Decisions (accepted as recommended, 2026-12-08)

- **D1. Split before profile v2?** Recommended: yes. Do the split on today's `plugins` block,
  additively; the `layers` rename and `hello`'s layers stay RFC-0025 step 2's. Cost: step 2
  touches the plugin loading a second time.
- **D2. How do the LEGO robots get a map?** Recommended: no map from a sensor in this RFC:
  `dead_reckoning@1`'s bounded grid and the remembered points from the ultrasonic. mapd for them
  needs a fabricated IMU and an 8x8 stream (section 2), so it moves to the Pi module's work.
  *Amended by D9 (revision 3): the grid is the core's map source's, not `dead_reckoning@1`'s.
  Which sensor maps first on the hybrids: the RPLIDAR C1 with SLAM Toolbox, then the 8x8 with mapd
  ([RFC-0039](RFC-0039-lego-sensor-kits.md), 2026-12-08).*
- **D3. The connector.** Recommended: a connector in front of each LEGO gate speaking the core's
  minimum (3.4), not teaching the navigator TCP.
- **D4. `navcore` a library, or inside the duck's package?** Recommended: a library (3.1).
- **D5. The LEGO range plugin.** Recommended: `range1d@1`, the ultrasonic, first; a simulated 8x8
  sensor later with the Pi module. (Revision 1 recommended the 8x8 first; the advisor showed it
  would test the range interface with one sensor shape only.) *Amended by D8 and D10 (revision 3):
  `range1d@1` lives in `navcore.plugins`, and any sensor's capability is present when it is fed.*
- **D6. The clock and epoch keys** (RFC-0025 3.6) in the LEGO states now. Recommended: yes.
- **D7. Scope.** Recommended: steps 0 to 10 for the NXT; the EV3 at step 11 once its MuJoCo run
  exists. ADR-0031's third case is met by the duck, the NXT and the Burger written as a case,
  with the EV3's run to follow. *Amended 2026-12-08 (the operator: "Fix that conflict with
  current state as base"):* the Burger has no recorded run, and ADR-0031 decision 2.2 says a
  planned robot does not count, so the Burger is not a case. The three cases are the duck, the
  NXT and the EV3, all three recorded today: in the lab's data folder
  (`/work/robotics-lab/data/runs`) 1,551 duck runs and 2 NXT runs; the EV3's one MuJoCo run
  (`ev3/apartment/run-20261208-114820`, LEGO-V1 step 2) is in a scratch folder
  (`/tmp/lego-v1/data/runs`), so it does not count until a run of the EV3 is recorded into the
  lab's data folder. That is the one thing missing before ADR-0031's gate is met in full; the
  split goes on meanwhile, as the operator decided it ("let's now separate nav from duck").
  *Met the same day:* the operator asked for more NXT and EV3 runs; eight MuJoCo and 2D drives
  (`ev3/apartment/run-20261208-163547`, `-163608`, `-163628` and five NXT runs) are now in the
  lab's data folder, so the duck, the NXT and the EV3 all have recorded runs there.
  The Burger is a case as well (the operator, 2026-12-08: "Add burger as case also"): the fourth,
  the one with a 2D lidar and a robot-provided map (SLAM Toolbox), so the core is designed for
  it now; by ADR-0031 2.2 it counts toward the gate once its first run is recorded (MVP 2).
  *Amended 2026-12-08, the advisor's review (M2), the operator's answer D20 (section 10): the two
  notes above counted runs, not axes. ADR-0031 condition 1 asks for cases that differ on the axis
  generalised. On sensing, localisation and locomotion the NXT and the EV3 share one plugin set
  (`diffdrive@1`, `range1d@1`, `dead_reckoning@1`), so they are one case there: two cases (the
  duck and the LEGO set), not three. Condition 1 is not met on those axes. The Burger is the third,
  written now, counted when its first run is recorded. The split goes on by the operator's
  decision, not because the gate is met. The "Met the same day" note is right about runs and wrong
  about the gate.*

## 7. Not verified

- Parts of `run.py` (lines 1262 to 1420), `tof8x8.py`, `learned.py`, `server.py` and
  `side_drops.py` were classified from docstrings and searches, not read line by line.
- No challenge batch was run for this RFC; which existing batch, if any, matches the split's start.
- mapd's worker and its head-pitch assumptions (only `feed.rs` and `input.rs` were read).
- The EV3 on hardware: never run.

## Discussion

- 2026-12-08: written from a read-only survey of the code after the operator chose to split the
  navigator in v1 with the LEGO robots.
- 2026-12-08, revision 2 (section 8): the advisor's review.
- 2026-12-08, revision 4 (section 10): the advisor's second review and the operator's answers,
  D14 to D21.

## 8. The advisor's review (2026-12-08)

Verdict: proceed with changes. Taken in revision 2, each checked against the code: the proof is
characterisation tests per slice and batches at two milestones (no tick replay exists); the LEGO
range plugin is the ultrasonic (`range1d@1`), not a copy of the duck's 8x8; `dead_reckoning@1`
answers with a bounded grid (`EmptyMap`, `grid.py:143`); the connector's state is the core's
minimum, staleness beats per declared stream (`run.py:425`), and the gate's 15 cm stop is surfaced;
one `diffdrive@1` with settings; `hello`'s layers left to RFC-0025 step 2; one writer per LEGO
goal run; the NXT first, the EV3 when its run exists; section 2's line numbers corrected.

## 9. Revision 3: a robot is a type of robot (the operator, 2026-12-08)

The operator: "I don't need LEGO robot specific things. I need LEGO robot is just a type of a
robot. Navigation should work the same for any kind of robot, and all the capabilities should be
the same for everyone, just based on what kind of sensors robot have. Localization should be
different, but the way how we load the map, do the planning and other stuff should be the same for
all of them." And on planning ahead: a robot in a new apartment plans on a map it is given, before
it has been there; not everything is SLAM. Decided the same day, with the plan of step 6 part b
(`docs/wip/RFC38-STEP6B-PLAN.md` in its worktree):

- **D8. Plugins by capability, not by robot.** A plugin is named for what it does (`diffdrive@1`
  for any differential drive, `range1d@1` for any single-beam range sensor, `dead_reckoning@1` for
  any odometry), and the robot-neutral ones live in the core, `navcore.plugins` (the operator's
  choice over a separate library). A robot's folder holds its profile, its registration and only
  the plugins that exist for that one robot (the duck's gait, head, mapd binding, learned
  controller). Amends D5's placement and step 9's `robots/lego` (step 7a).
- **D9. The map is the core's; localisation places the robot on it.** The core gets its grid from
  a map source and plans, keeps out and guards on it the same way for every robot. Sources (the
  operator chose all three): a prior map from a file (a floor plan, the iPhone's LiDAR scan, an
  exported occupancy grid), a site's saved map (Mission Control already keeps a site's semantic
  map, RFC-0016), and, for simulator runs, the scene as a deliberate known-map mode, separate from
  the exploring runs, which never see the scene. A SLAM-capable localisation (mapd; SLAM Toolbox
  for the Burger) is a live map source as well. Amends D2: `dead_reckoning@1` stops building its
  own grid (step 6e).
- **D10. Capabilities follow sensors.** One code path for every robot: a capability is present
  when a sensor feeds it and inert when none does (the cliff guard with a range plugin that reports
  no drops never fires). The navigator reads only the profile blocks a robot has (step 6d).
- **D11. A library of locations** (the operator: "a library of locations supporting various formats
  and ad hoc locations, and then we choose existing, repeaters or new ones"). A run is in a location
  chosen from the library (one seen before, one revisited, or a new one to explore); a location
  holds its maps in whatever format they came in, converted to the core's grid by the map source.
  It grows from RFC-0016's sites and areas; its own design (formats, import, how a location is
  chosen and kept) is a separate RFC, not this one's steps.

Decided on 2026-12-08, after D11, with the operator's choices as recommended (the open register of
that day, `docs/wip/OPEN-REGISTER-2026-12-08.md` in the `closure` worktree, not linked, B3 and
C1):

- **D12. A location is a site.** Asked whether D11's library is RFC-0016's site extended or a second
  store, the operator: "Yes, extend sites". A location is RFC-0016's site, extended with its maps
  (prior grids, scans, scenes) and a library view; one concept, no second store. Settles D11's
  overlap question; the design (formats, import, how a location is chosen and kept) is the
  separate RFC D11 names, RFC-0040, in draft.
- **D13. The navigator writes a LEGO goal run.** The LEGO robots' goal runs are recorded by the
  navigator, as the duck's are: the navigator writes its run and the runner adds the truth. nxt-web's
  recorder stays for driving by hand. This answers step 9's "the run writer decided" and section
  3.4's "who writes a LEGO goal run"; one writer per goal still holds.

## 10. The advisor's review of revision 3 (2026-12-08)

A second review, read-only, on main at fc6c4b4: this RFC at revision 3, ADR-0022, ADR-0031,
ADR-0035 to ADR-0037, RFC-0040 and step 6b's code. The full findings, with file and line evidence,
are in [the review note](../wip/ADVISOR-REVIEW-2026-12-08.md). Each line cited was re-read on main
before it was relied on; they hold. In short:

- **B1, 6d is undersized and mis-framed.** The core binds a `map` socket unconditionally
  (`navcore/navigator.py:216-217`) and reads the duck's profile blocks (`sensors.tof8x8`,
  `localisation.fix`, fifteen `error_budget` keys, `looking.*`, `footprint.*`, `locomotion.*`); the
  NXT and EV3 profiles have none of `error_budget`, `looking`, `localisation`, `anomalies`,
  `joints`, `health`. `RobotKit.tof_cal` is duck-named (`interfaces.py:282`). Step 6d's "a
  capability without its input is inert" is wrong for `lethal_m`, `inflate_m`, `stuck`,
  `slow_clearance_m`, `rest` and the planner's cell: every robot needs them.
- **B2, step 10 had no path.** No navigator API server for a non-duck robot, the runner's
  `lab-nav-server` requires depth and map sockets, the NXT host kind starts no connector, no run
  writer for a LEGO robot, and Mission Control answers 501.
- **M1 to M7.** The scene read in `dead_reckoning` against RFC-0040's extent rule, with no boundary
  test (M1); ADR-0031 condition 1 counted runs, not axes (M2); 6m before 6e would not cover 6e
  (M3); Pillow and a USD reader in every venv (M4); no anchor in `goal.start`'s `map` (M5); the
  free box on a drop-blind robot (M6); 6b's three mutant survivors and `golden.py` with no row
  (M7).
- **m1 to m7.** Stale "not on main" and unlinked wip plans (m1, corrected in 4); RFC-0040's
  dependency list and its seam note (m2); the LEGO profiles' plugin names (m3, step 7); ADR-0035's
  "Not built" list (m4); the loop is 10 Hz, 15 Hz is the 8x8's frame rate (m5); without `anomalies`
  or `health` the watchdog and health threads never start, the gate's 0.6 s deadman covers a stale
  stream (m6, 6d's proof); `RunWriter` and `Recovery` are not `@runtime_checkable`, no gap today
  (m7).

One finding carries a correction for the other documents. M6 shows `dead_reckoning.py:9-10` wrong
that the planner reads outside the grid as infinitely costly: `covering` grows unknown cells at
cost 15 (`grid.py:212-233`, `UNKNOWN_COST` at `:43`). The docstring is wrong and the review is
right; 6e deletes the grid and the sentence with it. (The runner's `navapi.py` is
`libs/runner/src/labrunner/navapi.py`; the review's `labrunner/navapi.py:251-252` is that file.)

The operator's eight answers, all as the advisor recommended:

- **D14. Universal keys.** The keys any robot needs (`footprint.lethal_m`, `inflate_m`,
  `locomotion.stuck`, `slow_clearance_m`, `pace.caution_mps`, the planner's cell, `rest`) are
  required in every profile; the NXT's and EV3's carry assumed numbers marked `measured: "assumed"`
  with a why. A capability's keys are read only through the plugin that owns them. Changes step
  6d to its four parts (B1) and the LEGO profiles by their assumed numbers.
- **D15. Rows 6c, 9b and 9c before step 10.** "Yes, all three": the navigation server, the
  `Explorer` and the payload into the core with the three mutant survivors pinned and `golden.py`
  fixed or deleted (6c); the NXT host kind serving `robot` and `depth` sockets and the runner's
  `map` socket optional (9b); a robot-neutral `RunWriter` and the range-frame record (9c). Changes
  the step table and step 10's dependencies (B2, M7).
- **D16. The order.** 6c, 6d, 6e (= RFC-0040's S0), 6m, 7a, 7, 9b, 9c, 10, then RFC-0040's S1 to
  S6, 11, 8. Changes M3: 6e moves before 6m, so the batch covers it. It also puts S0's scene-read
  removal and the `FORBIDDEN_MODULES` entry for `runfile.scenefile` (navcore, lego_lab) before 7a,
  so the read cannot move into `navcore.plugins` (M1). Settled the same day: S1 and S2 go before
  step 10, whose proof needs one of them (the operator: "S1 and S2 before step 10").
- **D17. Pillow and the USD reader.** A `runfile[maps]` extra, installed by Mission Control only;
  the converters import lazily; the PGM+YAML reader is standard library; a test fails if PIL or
  `pxr` loads in navcore's venv. "Yes" to the advisor's recommendation over M4. Changes RFC-0040's
  Q4, Q5 and Q7 (its section 9). The `usd-core` aarch64 wheels are still not verified.
- **D18. The anchor.** `goal.start`'s `map` is `{path, sha256, source, anchor}` and the navigator's
  prior map is `PriorMap(path, anchor)`; the file's sha256 does not change with the placement.
  Changes RFC-0040 3.1 and 3.3 (M5).
- **D19. The free box on a drop-blind robot.** Step 10 is proved on the scene mode or on a prior
  map, not on the free box; the free box is refused where the host's scene has hazards the robot
  cannot sense. Amends RFC-0040's Q10 (M6) and step 10's proof.
- **D20. ADR-0031 condition 1.** Corrected: two cases on sensing, localisation and locomotion (the
  NXT and the EV3 share one plugin set); the Burger is the third, written now and counted when its
  first run is recorded; the split goes on by the operator's decision. Amends D7 above and
  ADR-0031's applied note (M2).
- **D21. The calibration row's `tof` key.** Duck-only, written by the duck's kit; a neutral
  `sensor` key only when a kit gives one. Settles 6d part (iv).

**Not covered by the review** (its own words): `explore_run.py`, `server.py` beyond its imports and
the placing and map methods, the connector's tests, the Mission Control page, RFC-0039, and
RFC-0040 section 8's unverified format facts.
