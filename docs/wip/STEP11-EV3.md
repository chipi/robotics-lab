# RFC-0038 step 11: the EV3 the same way as the NXT

**Date:** 2026-12-10. **Branch:** `step11-ev3`, from main e65a6c25. **Scope** (the operator,
ACCEPTANCE-PASS.md, "Step 11 holds"): ev3-base's joint names, motor ports, power and speed, its
guardrails, the connector reading its gate (tacho and gyro), `navcore.generic` running it in
MuJoCo like step 10 ran the NXT, and a profile each for ev3-track3r and ev3-spike3r. Written
before the code; the end of the file is filled in as the steps land.

## What is there (read at e65a6c25)

- The EV3 gate (`apps/ev3-gate/ev3_gate.py`) already sends `left`/`right` (the commanded duty,
  percent), `positions` and `joints` (radians, `left`, `right`), `gyro` `{angle, rate}` (degrees,
  clockwise positive), `range_m`, `stops`. It sends no `tacho`, no ports, no speed. Its motor
  ports are `--left outB --right outC`.
- `legoconnect.state.StateBuilder` refuses a gate state with no `tacho` (`NoTachos`); its odometry
  is the NXT's (`runfile.adapters.nxt.Odometry`, tachos by port letter, default left `C`, right
  `B`). It has no gyro path.
- ev3-base's profile has no `joints`, no `capabilities.guardrails`, no `capabilities.navigator`;
  its registration names no `navigator_api`. Mission Control's EV3 adapter answers 501 to
  `make_navigator`.
- The NXT's profile holds `joints.names`; the ports come from nxt-web's status `motors` as
  `status.joint_ports` (f24e4b51: "the profile holds the names, not the ports").
- `simhost`'s `ev3-mujoco-sim` host has no `connector` block, no `robot`/`depth` sockets (the
  NXT's step 9b has them).

## Decisions

1. **Ports are the gate's.** The gate's state gains `motors` `{left: "B", right: "C"}` (the `outX`
   address without `out`), as nxt-web's status has. The profile names the joints only.
2. **Tacho by port.** The gate gains `tacho` `{B: degrees, C: degrees}` (its positions, keyed by
   the motor's port: the NXT's shape), so the connector's odometry needs no EV3 branch for
   distance. The connector takes the ports from `motors` when the gate sends them, else from its
   settings.
3. **Heading from the gyro** (RFC-0038 3.3 and 3.4: "tachos and gyro"). Distance from the tachos,
   yaw from the gate's `gyro.angle` (clockwise positive: yaw is its negative, from the first
   sample), when the profile declares a `gyro` sensor and the gate sends one; a sample with no
   gyro reading falls back to the tachos' own yaw. Not verified on a brick: the sign, and a real
   gyro's drift.
4. **Power and speed.** The gate gains `powers` `{left, right}` (the commanded duty, percent: a
   power, not an angle) and `speeds`/`joint_velocities` (tacho `speed`, counts per second as
   ev3dev reports it; read as degrees per second and sent as `joint_velocities` in rad/s by joint
   name). MuJoCo: the wheel joints' velocity. Mission Control's adapter passes `joint_velocities`
   as the duck's convention and the commanded power as `joint_powers`, not `joint_targets` (a
   target is an angle): after gaps-mc lands.
5. **Guardrails.** `capabilities.guardrails` is the goal vocabulary (RFC-0014 3.4.8: what a robot
   can enforce for a goal). With `navcore.generic` driving it the EV3 enforces `stuck`,
   `time_limit`, `max_speed`, as the NXT. What the gate itself enforces (the lease, the 0.6 s
   deadman, the 15 cm forward stop, an always-accepted STOP, a range sensor that cannot be read
   stops forward motion) is in `control` (`deadman_s`, `lease_s`), `sensors.range.emergency_mm`
   and the description and subsystem text; no new schema field.
6. **Track3r and Spike3r profiles** (no navigator, no registration): factsheet, `kind`,
   `body.drive` (Track3r `tracks`; Spike3r has legs, and `body.drive` is `tracks` or `wheels`
   only: omitted, kinematics `LEGGED`), `joints.names` for the motors the URDF has an axis for,
   sensors, `control`, footprint and locomotion as unmeasured assumptions. Ports are not in the
   MPD: stated as LEGO's EV3 convention, not verified.

## Steps, one commit each

| # | Step | Files | Proof |
| --- | --- | --- | --- |
| 1 | The gate sends ports, tacho, powers and speeds | `apps/ev3-gate/ev3_gate.py`, `ev3_sim_mujoco.py`, tests, README, `apps/nxt-web` only if MjWorld needs a velocity | `make test-ev3`; test first (red: no `tacho`) |
| 2 | The connector reads the EV3 gate: tacho, ports, gyro heading | `libs/legoconnect` (`state.py`, `settings.py`, `cli.py`), `CONTRACT.md` | `make test-lego-connector`; red tests first |
| 3 | ev3-base's profile: joints, guardrails, navigator, registration; track3r and spike3r profiles | `robots/*/profile.json`, `registration.json`, profile tests | `make test-libs`, `test-lego` |
| 4 | simhost: the EV3 host starts the connector and serves `robot` and `depth` | `libs/simhost` | `make test-simhost-nxt`-style test on the EV3 kind |
| 5 | A goal on the EV3 in MuJoCo through `lab-nav-server`, read by the Observatory | a test, the run | one run per goal; Observatory catalog loads it |
| 6 | Mission Control: `ev3.py` (joint_ports, joint_velocities, joint_powers, `make_navigator`), the Body page | **waits for gaps-mc** | `make test-control`, `test-control-page` |
| 7 | RFC-0038 Built, status; CONTRACT.md files | docs | `make docs-lint docs-build` |

## Risks

- A load of 30 to 90: gates run one at a time; a failure gets its output and an isolated rerun.
- The EV3 MuJoCo model's yaw rate and dead reckoning may miss `evaluator.reached_m` as the NXT's
  did; the gyro should help; if not, the number is reported, not tuned.
- The ev3-base profile's `locomotion.why` says "No navigator has driven this robot yet":
  rewritten.
- Real hardware is untouched: nothing here ran on a brick.

## Outcome

Steps 1 to 5 and 7 are built (the commits are in `git log step11-ev3`, `RFC-0038` has the Built
note). Step 6, Mission Control, waits for the Mission Control agent's changes to land on main:

- `ev3.py`: `joint_ports` from the gate's `motors`, `joint_velocities` from its `joint_velocities`,
  `joint_powers` from its `powers` (a power in percent, never in `joint_targets`, which holds
  angles), `make_navigator` for a robot whose profile declares a navigator.
- `web/*`: the Body tab's motors and ports, power and speed for the EV3.
- `apps/mission-control/CONTRACT.md`: the three additive keys, and the EV3's navigator.
- The Mission Control level of `test_ev3_navigator_sim.py` (its `rt.navigator` and `POST
  /goal-runs`), as the NXT's test has it.

What differed from the plan: the connector adopts the ports from the gate's `motors` and rebuilds
its odometry when they change; the first runs of the navigator on the EV3 turned it left and right
by turns, and the profile's turn numbers (yaw_gain 3.0, pivot band 60 over 30 degrees) were changed
for it (RFC-0038 step 11's Built note has the runs); the installation file had to learn an
`ev3-gate` connection. `capabilities.guardrails` is the goal vocabulary: the gate's own rules are
in the description, `control` and `sensors.range.emergency_mm`.

## Step 6, built after gaps-mc (main 9df36cb9)

`ev3.py` sends `joint_velocities`, `joint_ports` and `joint_powers`, and `make_navigator` gives a
robot that declares a navigator the duck's client (the NXT's), else 501. `CONTRACT.md` has the
three keys. Not done: the Body page shows velocity and port for the EV3 already (its readout and
its Hardware line read those keys) but has no card for `joint_powers`; and the end to end test
still drives the core through `DuckNavigatorClient` directly, not through Mission Control's
`POST /goal-runs`.
