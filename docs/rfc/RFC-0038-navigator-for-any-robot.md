# RFC-0038: A navigator for any robot: the duck's navigator split into a core and plugins

**Status:** Accepted, revision 3, 2026-12-08: the operator accepted D1 to D7 as recommended ("I
accept them all"), after the advisor's review (section 8). The operator decided to do the split
now, in MVP v1, with the LEGO robots as the next plugin sets: "let's now separate nav from duck as
a way to establish better seams in v1". **Built (section 4, "Built"):** steps 0 to 5, milestone 5m,
step 6 part a, and step 9 (the connector and the plugins); not built: the rest of step 6, 6d, 6e,
7a, 7, 8, 10 and 11. **Revision 3, 2026-12-08:** the operator's principle that a LEGO robot is just
a type of robot amends D2 and D5 (section 9: D8 to D11; steps 6d, 6e, 7a); D12 and D13 of the same
day settle what D11 and step 9 left open.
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
| 6d | The navigator reads only what a robot has (D10): `configure` takes each block the profile has, and a capability without its input is inert, not an error | refactor | the core configured on a LEGO profile; the duck's numbers pinned unchanged |
| 6e | The map is the core's (D9): a map source Protocol (a prior map, a site's map, a live map from a SLAM-capable localisation such as mapd); localisation only places the robot on it | refactor and new code | the duck's planning unchanged (a batch); a prior map planned on before the robot moves |
| 6m | Milestone | proof | the duck's challenge batch against the baseline |
| 7a | The capability plugins move into the core (D8): `diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none` and `rules@1` to `navcore.plugins`; `robots/lego` goes | relocation | the plugin-set tests for the duck, the NXT and the EV3 |
| 7 | The registry resolves plugins through each robot's package, with today's `plugins` block; the navigator takes its sockets and plugin set from the profile and registration | loader | `test_plugins`, `test_registration_file`, `test_profile` |
| 8 | Remove the shims and stale references | relocation | boundaries; a grep for old import paths |
| 9 | The NXT's plugins (`diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none`) and its connector (3.4); the run writer decided: the navigator's (D13). *Amended by D8/D9 (revision 3): the plugins end in `navcore.plugins`, not `robots/lego` (step 7a), and `dead_reckoning@1`'s grid goes (step 6e)* | new code | the set passes step 1's contract test on stubs |
| 10 | The NXT's registration and Mission Control: `make_navigator` stops answering 501 for it | new code | a goal reached by truth in MuJoCo; one run per goal |
| 11 | The EV3 the same way, once its MuJoCo run exists (LEGO-V1 step 2) | new code | the same, for the EV3 |

Step 6 is larger than its row: part a (guardrails, anomaly, recovery and the body) is built; the
`Navigator`, the `Explorer`, the server and the payload are still to move, planned in parts b and c
(`docs/wip/RFC38-STEP6B-PLAN.md`, on the branch `rfc38-step6b`, not on main yet).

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
  navigator by the old fields), left for step 9.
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
that day, `docs/wip/OPEN-REGISTER-2026-12-08.md`, B3 and C1):

- **D12. A location is a site.** Asked whether D11's library is RFC-0016's site extended or a second
  store, the operator: "Yes, extend sites". A location is RFC-0016's site, extended with its maps
  (prior grids, scans, scenes) and a library view; one concept, no second store. Settles D11's
  overlap question; the design (formats, import, how a location is chosen and kept) is the
  separate RFC D11 names, RFC-0040, in draft.
- **D13. The navigator writes a LEGO goal run.** The LEGO robots' goal runs are recorded by the
  navigator, as the duck's are: the navigator writes its run and the runner adds the truth. nxt-web's
  recorder stays for driving by hand. This answers step 9's "the run writer decided" and section
  3.4's "who writes a LEGO goal run"; one writer per goal still holds.
