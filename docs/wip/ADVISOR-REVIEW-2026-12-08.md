# The advisor's review of RFC-0038 revision 3, RFC-0040 and step 6b, 2026-12-08

**Asked by the operator:** "at some point we need review by advisor". The advisor (Fable 5.1),
read-only, on main at fc6c4b4: RFC-0038 (revision 3, D7 as amended, the step table, the Built
notes), ADR-0022, ADR-0031, ADR-0035, ADR-0036, ADR-0037, RFC-0040 with the operator's ten
answers, and step 6b's code. The operator answered its eight questions the same day, all as the
advisor recommended (the table at the end). Line numbers are main at fc6c4b4.

## Blockers

**B1. The core still requires the duck's profile blocks and the duck's socket set; 6d is
undersized and mis-framed.** `navcore/navigator.py:216-217` binds a `map` socket unconditionally
(the LEGO connector serves `--socket` and `--depth-socket` only, `legoconnect/cli.py:22-23`);
`:233`, `:282-312` read `sensors.tof8x8`, `localisation.fix`, fifteen `error_budget` keys,
`looking.*`, `locomotion.pace/rest/step_over_m`, `footprint.overhead_clear_m/standoff_m`; the loop
reads `footprint.lethal_m/inflate_m` (`:871`, `:1096`), `locomotion.stuck` (`:1137`),
`slow_clearance_m` (`:1286`), `pace.caution_mps` (`:1359`). The NXT and EV3 profiles have none of
`error_budget`, `looking`, `localisation`, `anomalies`, `joints`, `health`. `RobotKit.tof_cal` is a
duck-named member of the core's interface (`interfaces.py:282`). 6d's row ("a capability without
its input is inert") is wrong in kind: `lethal_m`, `inflate_m`, `stuck`, `slow_clearance_m`, the
planner's cell, `rest` and the stall rule are not capabilities; the planner needs them for any
robot. 6d has four parts: (i) universal keys every profile carries; (ii) capability keys read only
through the plugin that owns them; (iii) the `map` socket optional, bound only when the
localisation declares one; (iv) `tof_cal` and the calibration row's key.

**B2. Step 10 has no path: prerequisites are rows nowhere.** No navigator API server for a
non-duck robot (`duck_lab/nav/server.py:53-62`; "6c" only in prose). The runner's `lab-nav-server`
requires depth and map sockets (`labrunner/navapi.py:251-252`) and the NXT host kind has no
sockets and starts no connector (`simhost/host.py:97-109`). No run writer for a LEGO robot
(`duck_lab/nav/runlog.py:25-28` is the duck's; `lego_lab/range1d.py:63-64` leaves the range
record to step 10). Mission Control answers 501 for the NXT's navigator (`nxt.py:345-346`).

## Major

- **M1. Truth rule.** `lego_lab/dead_reckoning.py:94-95` reads the scene's bounds as the default
  extent in every run. RFC-0040 section 9 Q10 said step 10 could plan "on the box as today" while
  forbidding the scene as the extent: a contradiction. 7a before S0 would move the read into
  `navcore.plugins`. RFC-0040 3.5(3)'s boundary test has no step; `check_boundaries.py:102-105`
  FORBIDDEN_MODULES lists nothing for `runfile.scenefile`.
- **M2. ADR-0031 condition 1** (cases that differ on the axis) is not met on sensing,
  localisation and locomotion: the NXT and the EV3 share one plugin set. The record counted runs,
  not axes.
- **M3. 6m before 6e** would not cover 6e, which changes the duck's grid path.
- **M4. Pillow and a USD reader in `runfile`** reach every project's venv (navcore, the duck, the
  connector, nxt-web, the Pi, the Jetson); `usd-core`'s aarch64 wheels are not verified.
- **M5. `goal.start`'s `map` has no anchor** (RFC-0040:149), so `PriorMap(path)` cannot place the
  grid in the site frame; baking it in would change the file's sha256.
- **M6. The free box on a drop-blind robot** (`range1d` reports no drops) in a scene with stairs:
  nothing keeps the NXT off them; a goal reached on the box is luck. `covering` grows unknown cells
  at cost 15, not infinite (`grid.py:212-233`, `:43`), so `dead_reckoning.py:9-10`'s docstring is
  wrong.
- **M7. Known debt with no row:** 6b's three mutant survivors (`_walking` threshold
  `navigator.py:335`, `hold_detour` `:1210`, the edges and suspects merge `:1273-1274`);
  `scripts/golden.py:108` still imports the deleted `nav.cliff`.

## Minor

- m1. RFC-0038 and RFC-0040 cite `docs/wip/RFC38-STEP6B-PLAN.md` and
  `docs/wip/OPEN-REGISTER-2026-12-08.md`, which are not on main; RFC-0038:164-166 still says 6b
  is not on main.
- m2. RFC-0040:87-88 omits navcore's `robotgate` dependency; its section 8 says the seam is on a
  branch (it is on main, cb2841b).
- m3. The LEGO profiles' `plugins` blocks name `nxt-tracks@1`, `nxt-ultrasonic@1`,
  `ev3-wheels@1`, `ev3-ultrasonic@1`, against D8; step 7 must rewrite them.
- m4. ADR-0035 decision 1 ("no duck-specific code" in the core) against `tof_cal`,
  `sensors.tof8x8` and mapd in core events; its "Not built" list should name them.
- m5. The loop is 10 Hz (`TICK_S`, `navigator.py:45`); 15 Hz is the 8x8's frame rate.
- m6. With no `anomalies` or `health` block the watchdog and health threads never start
  (`navigator.py:314-324`, `:558-560`); the gate's 0.6 s deadman covers a stale stream. 6d's proof
  should say so.
- m7. `RunWriter` and `Recovery` are not `@runtime_checkable` (`interfaces.py:234`, `:246`); no gap
  today.

## What is sound

The kit and the lazy profile source with the lease first, pinned by tests; the
`(map_source or localisation).grid(...)` cut; RFC-0040's `describe` once and `grid` per replan,
the cached `PriorMap`, prior plus live deferred, placing by hand in v1; the scene mode's four
conditions with the runner converting; characterisation tests plus milestone batches as proof.

## The operator's answers, 2026-12-08

| # | Question | Answer |
| --- | --- | --- |
| 1 | Universal keys for the NXT and EV3 | required in every profile, assumed numbers marked `measured: "assumed"` with a why; capability keys read only through their plugin |
| 2 | Rows 6c, 9b, 9c before step 10 | yes, all three |
| 3 | Order | 6c, 6d, S0 (= 6e), 6m, 7a, 7, 9b, 9c, 10, then RFC-0040 S1 to S6, 11, 8 |
| 4 | Pillow and the USD reader | a `runfile[maps]` extra installed by Mission Control only; converters import lazily; the PGM+YAML reader standard library; a test fails if PIL or pxr loads in navcore's venv |
| 5 | The anchor | in `goal.start`'s `map: {path, sha256, source, anchor}`; `PriorMap(path, anchor)` |
| 6 | The free box on a drop-blind robot | step 10 is proved on the scene mode or a prior map; the free box is refused where the host's scene has hazards the robot cannot sense |
| 7 | ADR-0031 condition 1 | corrected: two cases on those axes; the Burger the third, written now, counted when recorded |
| 8 | The calibration row's `tof` key | duck-only, written by the duck's kit; a neutral `sensor` key only when a kit gives one |

Not covered by the review: `explore_run.py`, `server.py` beyond its imports and the placing and
map methods, the connector's tests, the Mission Control page, RFC-0039, and RFC-0040 section 8's
unverified format facts.
