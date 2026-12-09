# Onboarding a sensor: the stages, walked through with four sensors

**Status:** design note, 2026-12-09. The operator asked for the flow a sensor goes through, walked
through before anything is built, to find what the design missed. Fourteen gaps came out; each has
a resolution below, and the operator decided gap 4. The stages and the resolutions go into
[PRD-007](../prd/PRD-007-workshop.md), [RFC-0042](../rfc/RFC-0042-the-workshop.md) and
[RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md); the mockup shows them on the sensor page
(<https://claude.ai/artifact/GaQCaduKNDyq88t3TSakJg>, boards "Sensor page" and "Onboarding").
Revised 2026-12-09 after the advisor's review
([the record](ADVISOR-REVIEW-2026-12-09-WORKSHOP.md)); gaps 4, 6, 10 and 11 changed. Nothing here
is built.

## Why the order is a loop, not "simulator first"

MuJoCo's sensors are exact, and its sensor `noise` attribute "does not affect the simulation; it
serves as a convenient location for storing standard deviation information for later use"
([MuJoCo, modelling](https://mujoco.readthedocs.io/en/stable/modeling.html#csensor)). A simulator
cannot say how good a real sensor is. It can say three things: whether the adapter is right
(shapes, units, frames, cone), what the navigator does with the numbers we give it, and how much a
result depends on a setting. The real error comes only from live sessions. So:

simulator conformance → sensitivity → live baseline → fit → the simulator again with the fitted
terms → a held-out live session confirms → settings proposed → in use.

## The stages

Each sensor page shows where its model stands, stage by stage, with the evidence for each stage and
the next action. Stages 2, 3, 5 and 6 are per simulator (MuJoCo now, Gazebo with MVP 2); stages 4
and 6 are per unit as well as per model.

| # | Stage | Done when | Evidence |
| --- | --- | --- | --- |
| 1 | Listed | the sensor page exists; range (or its equivalent), interface and size are sourced | the facts, each with a link and a quote |
| 2 | Modelled | the simulator adapter passes the kind's conformance checks | `conformance.json`, written by the conformance test beside the adapter; CI runs the same test as a gate |
| 3 | Sensitivity | a simulator sweep says which settings change the bench score, and by how much | a sweep session |
| 4 | Live baseline | live sessions with a named truth source, on each unit used | sessions, each with its truth source and its error |
| 5 | Fitted | the adapter's noise and dropout terms fitted from stage 4's sessions | the fit and the sessions it used |
| 6 | Confirmed | a held-out live session, not used in the fit, agrees with the fitted simulator within the gap rules | that session and the simulator's run of the same bench |
| 7 | Settings | our settings proposed with the sessions as evidence, and accepted | the proposal file in the Workshop's state folder, then the pull request (a sensor page) or the accepted unit record (a unit) |
| 8 | In use | the robot profiles that refer to the sensor pick up the settings; the navigator's numbers checked by the navigator's own bench | the A/B run of the navigator, old against new |

A stage can be **done**, **next** (its inputs are ready), **blocked** (it names what it waits for:
a unit on order, a renderer, a dependency not approved), or **stale** (an earlier stage changed
after it was done: a new adapter makes stages 3 to 6 stale for that simulator).

## Walked through: the simulator stages

### The NXT ultrasonic (`range`, on nxt-shooterbot)

- Today's simulator: nine rangefinder rays across `us_cone_deg`, the nearest echo
  (`apps/nxt-web/src/nxt_lab/mj_world.py:87`). Exact; the 30° cone has no source (LEGO states none).
- Stage 2: the conformance checks: metres, no echo as `+inf` not 255 (REP-117), the mount against
  the profile, nothing under the minimum range.
- Stage 3: the "cone width" bench (a 2 cm post swept across at 0.5, 1 and 1.5 m) shows the cone we
  assumed, not the real one; its use is the sweep: the N7 hall scene at 20°, 30° and 40°, and how
  the remembered points and the navigator change.

### The EV3 gyro (`gyro`, on ev3-base)

- The EV3's MuJoCo engine already gives a gyro: the chassis yaw and yaw rate, in degrees,
  clockwise positive as ev3dev's is believed to be ("not verified on a brick"), exact, "no drift
  and no noise" (`apps/ev3-gate/ev3_sim_mujoco.py:11-13`), on the `gyro` site of
  `robots/ev3-base/robot.xml:55`. (A first version of this note said there was none: that came
  from a search whose output was cut short, and it was wrong.) Stage 2 moves it into the shared
  gyro adapter on that site and adds what LEGO documents: ±3° within 90°, unreliable above
  440°/s, drift, hold still on connect. Its sign is a stage-2 check: the engine reads clockwise
  positive, REP-103 has counter-clockwise positive, and neither is verified on a brick.
- Its benches ("turn 90° four times", "rest 5 min") need the body to turn, so they wait for W2c
  (gap 4).

### The OAK-D Lite (passive stereo)

- A MuJoCo camera's depth is perfect. The adapter adds stereo error growing with the square of the
  distance (baseline 75 mm), holes on surfaces without texture (it has "no dot projector, no IR
  illuminator"), and MinZ (about 20 to 80 cm by mode). Sources: the Luxonis product page.
- Benches: a flat board at 0.3 to 4 m (against "<2% below 4 m"), a plain white wall against a
  textured poster (fill rate), edges.
- Stage 3: resolution (400P against 800P) and extended disparity against MinZ and fill: the sweep
  says which modes deserve the operator's time live.

### The D435f (active stereo)

- The same adapter, other terms: baseline 50 mm, MinZ 175 mm at 640×480, depth measured from 4.7 mm
  behind the front glass (a fixed offset), an 850 nm projector (an on/off term). Source: the D400
  series datasheet, March 2026.
- The same benches as the OAK: the point is the comparison, one bench, two sensors, one report.

## Walked through: the live stages

### The NXT ultrasonic

The unit is on the shooterbot (a LEGO sensor is read through a brick). The Workshop reads it on
the connector's path, the robot still, holding the lease (gap 11). It prompts "board at 0.50 m",
the operator measures with a tape and confirms, and 20 readings are kept per step. Live compare
shows simulator, live and tape per step, flagged outside ±3 cm (LEGO's accuracy). Three
sessions fit the cone; a fourth, held out, confirms it; the proposal "`fov_deg` 30 → the measured
value" is a proposal file, then a pull request that edits the sensor page and the robot profiles
naming the sensor; the N7 hall
scene runs again with it, and the navigator's A/B run is stage 8.

### The EV3 gyro

Mission Control runs "turn 90° four times" as a calibration under a lease (gap 4, decided; the
work it needs is W2c); the truth is a marked square on the floor. The D435f looking down at a marker
is a truth only once the D435f is itself at stage 6. Drift at rest over 5
minutes, scale per 90°, a fast spin against the 440°/s limit. The fit sets the adapter's bias and
scale; our settings: a drift rate and when to re-zero.

### The OAK-D Lite and the D435f, on the desk

On USB with depthai and pyrealsense2 (new dependencies: the operator's approval first); no gate, no
lease. The same benches; the board's distance from the tape or the iPhone, never from the camera
under test. Then both at once: the D435f's projector on and off, and the OAK's fill on the plain
wall each way. The fit sets the error per distance and the holes per surface; the driver settings
are tried live only from the short list stage 3 left.

## The fourteen gaps, and how each is covered

| # | Gap | Resolution |
| --- | --- | --- |
| 1 | The order was a straight line, simulator then live | The eight stages above, on the sensor page, per simulator and per unit, with done, next, blocked and stale |
| 2 | A bench needs a sensor with no robot; the simulated ultrasonic lives inside nxt-web's robot | A bench scene has a stand (a body with the sensor's mount); adapters attach to a body, not to a robot model, so the same adapter serves the stand and the robot; the ultrasonic fan moves out of nxt-web into the shared adapters |
| 3 | The gyro has no adapter of its own (the EV3 engine's gyro is exact: no drift, no noise) | An adapter per kind, listed on the Adapters page with its stage: range fan, 2D scan fan, ToF grid, depth camera, gyro and IMU; the EV3's exact gyro moves into the gyro adapter and gains its terms (stage 2) |
| 4 | A bench that needs motion; the Workshop never drives | **Decided (the operator, 2026-12-09):** Mission Control runs it as a calibration, under a lease; the bench file says `needs_motion`; the Workshop asks for it through Mission Control's API and reads the session. **It is real work (W2c, RFC-0042 section 4):** a calibration is driven by the navigator and the LEGO navigator has none (`libs/navcore/src/navcore/generic.py:12`), Mission Control's `PROCEDURES` set a value, and a calibration leaves no run-store run. So: bench procedures in navcore (`turn_deg`, `rest`) under `calibration.list`, the navigator writing a run for a calibration, and `PROCEDURES` allowing a procedure that sets nothing and returns a run key |
| 5 | Headless depth rendering (EGL or OSMesa) unverified | The host check probes `MUJOCO_GL`; a bench says `needs_render`; without a renderer its stage shows blocked, with the reason |
| 6 | Image and depth streams in a session (640×480×16 bit at 30 Hz is about 18 MB/s) | Every step keeps its statistics; raw frames only N per step as 16-bit PNG, N set at record time by role: `sweep` keeps 0, `baseline`, `fit` and `held_out` keep N (5). Nothing is deleted after a time: a recorded run is never rewritten (ADR-0034 decision 4; `libs/runfile/src/runfile/retention.py` deletes nothing) |
| 7 | Comparing sensors on one bench | A comparison session: one bench, several units, a report side by side |
| 8 | "Our settings" mixed three things | Three kinds, each checked its own way: `navigator` numbers (range, cone, MinZ) by the navigator's A/B; `sim.<simulator>` terms (noise, dropouts) by the held-out session; `driver` settings (presets, thresholds, laser power) by the live score |
| 9 | Truth on a live bench | Every bench names its truth source and its error (`tape` ±2 mm, `iphone`, `marker`, `calibration`, `sim`); a gap rule tighter than its truth is refused |
| 10 | LEGO sensors have no serial; a session could be filed under the wrong unit | Every unit has a label, in the Workshop's per-machine units file (the installation file points to it); the robot profile names the `sensor`, not the unit, and the unit on a port is found from the unit record's `where`, with a `history` of moves. A session starts with "confirm the unit": automatic where the device has a serial (the cameras' SDKs, the lidar), the operator's confirmation where it has none |
| 11 | The live read rate through Mission Control is not measured | Stage 4 starts by measuring the rate on the path used; a bench states the rate it needs; below it, the stage is blocked with the measured rate. A LEGO sensor's own rate cannot be measured on either path: `status.sensors` arrives at `rates.state_hz` (2 for the EV3, at most `max_state_hz` 10), and the connector polls the gate at `POLL_HZ` 20 (`libs/legoconnect/src/legoconnect/connector.py:27`); the kind's `rate` test measures the path. W2a uses the connector path for LEGO benches |
| 12 | A session had one unit | A session holds a list of units (with gap 7) |
| 13 | No single number to rank settings | Each bench defines a score from its gap rules (for example the mean depth error under 2 m, plus a penalty for fill under 90 %); a sweep ranks by it |
| 14 | Whether a better setting makes the robot drive better | Stage 8: a proposal of navigator numbers runs the navigator's bench (today `lab-challenge` A/B) with the old and the new profile; the result is the evidence; the seam to the navigator's bench is a profile override and a scenario set |

## Not covered

- How many sessions make a fit trustworthy: no statistical rule yet.
- Rigs of several sensors and their extrinsics, time sync and latency, hardware discovery, and
  checkerboard calibration (OpenCV, a new dependency): in [the plan](WORKSHOP-PLAN.md)'s "Open".
- The iPhone as a truth source: its own accuracy is not measured here; it needs its own tape bench
  before it is a truth source with an error, and a truth unit must itself be at stage 6 or be an
  external instrument.
- The RPLIDAR C1, the 8x8 and the BNO085 are on order; they follow the same stages and are not
  walked through.

## Not verified

- The live rates in gap 11 are read from the robot file, the contract and the connector's constant,
  not measured; whether EGL works on this machine (gap 5).
- That depthai and pyrealsense2 install on this machine's Python.
