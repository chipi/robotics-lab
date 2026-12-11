# PRD-004: robot integration, bringing a robot onto the platform

- **Status:** Accepted by the operator on 2026-12-08 ("Accept PRDs");
drafted 2026-11-30; its open questions decided by the operator the same day
- **Authors:** Marko Dragoljevic (operator); drafted by an agent
- **Related UX spec:** none yet (the Settings, Calibration and Layers tabs are covered by
  [RFC-0023](../rfc/RFC-0023-the-views.md); a UXS follows if the operator wants one)
- **Related RFCs:** [RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md) (sections 3.2 to 3.5, 3.8 to 3.10,
  3.12 and 6), [RFC-0020](../rfc/RFC-0020-robot-profiles-and-plugins.md) (profiles and plugins),
  [RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md) (host kinds),
  [RFC-0023](../rfc/RFC-0023-the-views.md) (the robot page, D3, D10, D11),
  [RFC-0032](../rfc/RFC-0032-robot-abilities.md) (facts and abilities)
- **Related ADRs:** [ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md) (robots behind
  our own interfaces), [ADR-0023](../adr/ADR-0023-the-layer-model.md) (the layer model),
  [ADR-0027](../adr/ADR-0027-simulator-first.md) (simulator first),
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) (who can stop or act)
- **Surface map rows:** the robot page's Layers (today Modules), Settings, Calibration, Overview
  facts and Actions; the command line's `lab-measure-*`, `lab-link`, `simhost`
  ([the surface map](../surfaces.md))

## Summary

The operator's goal is "a robot platform where we can load any robot" (ADR-0023). Bringing a
robot on is one piece of work with one shape: describe the robot (its profile and the plugins in
its six layers), join it (the connector, at the interface or at the navigator contract), give it
a simulator (a host kind), register it on a machine and place its software, measure what the
profile says about it, and let it report what it is and can do. This PRD says what the operator
(and later a second person) must be able to do and see while doing that, through the command
line and Mission Control's Settings, Calibration and Layers tabs, with three robots as the proof:
the duck (built), the NXT (built as a connector, with the core's navigator in a simulator), and
the TurtleBot3 Burger,
in Gazebo first and then real. The platform is shaped so a fourth robot is a profile, plugins, a
connector and a host kind, not a fork.

## Background & Context

- **Two robots are on the platform; the third is designed.** The duck (legged, MuJoCo through
  Pollen's `robotd`, our navigator) and the NXT shooterbot (tracked, nxt-web, the core's
  navigator in a simulator) have
  profiles (`robots/duck/profile.json`, `robots/nxt-shooterbot/profile.json`) and registration
  files. The Burger has no code: its design is RFC-0025, its spike notes `docs/wip/MVP2-SPIKE.md`.
- **MVP 2** is the Burger in Gazebo, then real, with our navigator driving it and the NXT too
  (RFC-0025 section 1). The real Burger driving from Mission Control is where MVP 2 ends (step 10).
- **Two joins** (ADR-0020, RFC-0025 section 3.2): an interface join, where our navigator plans and
  sends `robot.move` through a connector; and a contract join, where the robot's own stack (Nav2
  with SLAM Toolbox for the Burger) sits behind the navigator contract. Both are the same profile
  shape with different providers (ADR-0023 decision 7). For the Burger the interface join comes
  first.
- **The layer model** (ADR-0023, RFC-0025 section 3.12, revision L1, 2026-11-30): six layers,
  sensing, localisation and mapping, planning and behaviour, local control, safety, locomotion.
  A robot fills each with named, versioned plugins; a provider (`ours` or `robot`) supplies each.
  The profile's `plugins` block becomes `layers`; Mission Control's Modules tab becomes Layers.
  This changes what the integrator sees: instead of a flat list of four plugins, a per-layer view
  with provider, version, health and the hand-over shares of a run (FR2).
- **Simulator first** (ADR-0027): a simulator is a host kind separate from the connector; a goal
  on a real robot runs only after a passing simulator run of the same goal.
- **Today's integration is by hand.** The profile is edited as JSON or, since RFC-0023 step 4, in
  Settings; one calibration procedure exists; a host file is written by `simhost init`; there is no
  checklist that says a new robot is fit to go.

## Goals

1. **A robot is a profile, plugins, a connector, a host kind and a registration.** Nothing else in
   the platform names the robot (ADR-0023 decision 1).
2. **The operator sees, in under a minute, whether a robot is fit to go and which part is not**
   (RFC-0023 J1), including each layer's provider and health.
3. **Every number in a profile says what measured it**, sim and real side by side, and the
   operator can re-measure it from Mission Control without a probe script (RFC-0023 J2, J6).
4. **A robot reports what it is and runs**, and what it can be asked to do, in one shape for all
   robots (RFC-0032).
5. **Three robots prove it**: the duck unchanged through every step, the NXT driven by our
   navigator, the Burger in Gazebo and then on the floor.
6. **A robot with no plugin of ours still joins**: the contract join registers a robot whose own
   stack navigates (ADR-0020 consequences).

## Non-Goals

- Making a new robot's simulator: a host kind is written once per simulator, not per robot
  (RFC-0021 section 3.1).
- Cameras, depth cameras and the image pipeline: designed in the profile from the start, built at
  RFC-0025 steps 11 and 12 after the real Burger arrives. Here only that the profile has room.
- Photogrammetry (RFC-0025 section 5): a separate project.
- Training a learned plugin: that is [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) and the
  training and evaluation PRD. Here only that a learned plugin declares its robot and layer.
- A fleet, several robots at once, or other users' robots (not in any RFC).
- Choosing the Burger's world, courses and scene writer before step 9; a stock TurtleBot3 world is
  used until then (RFC-0025 question 20, decided).
- SROS2 or a security boundary on the ROS graph (RFC-0025 section 3.3: out of scope).

## Personas

- **The operator** owns the lab, owns the hardware, and does every real-robot step (the safety
  review at the robot, tape-measure readings). Wants a robot ready to go without reading JSON.
- **An AI agent over MCP** (the building session, a reviewer): reads profiles, versions, diffs,
  facts and the action catalogue; can start, cancel and keep a calibration; cannot fire, and by
  default cannot run on a real robot (`MC_MCP_ALLOW_REAL`, ADR-0027 decision 5).
- **A second person, later:** takes an exported profile to another installation (RFC-0023 J6) or
  integrates a robot from the documents. Not a user today; named here because the profile export
  and the installation split exist for them.

## User Stories

- As the operator, I register a robot on this machine by a registration file and an installation
  entry, and see it in Mission Control's list with its readiness verdict.
- As the operator, I open the robot's Layers tab and see, for each of the six layers, its provider,
  plugins, versions and health, and which part is the one not fit to go.
- As the operator, I edit a copy of the profile in Settings, see the validator's complaints, save
  it as a new version that applies from the next goal, and compare it with the previous version.
- As the operator, I run the odometry calibration from Mission Control, see the measured value
  beside the current one, and keep it as a new profile version or discard it; on a real robot I
  enter the tape measure's reading.
- As the operator, I move a robot's profile to another machine as one exported file, with its
  version and checksum, and import it there with no path or socket of the first machine.
- As the operator, I start the simulated Burger from a host file, drive it by hand from Mission
  Control, and open the run with truth in the Observatory.
- As the operator, I set where the Burger's software runs (on the robot, split, on the
  workstation) in the installation and see the run record which one it used.
- As the operator, I read a robot's facts (version, battery, what it runs) and its action
  catalogue on its Overview, and see "driven by" turn red when someone else drives.
- As an agent, I list a robot's profile versions, diff two, start a calibration in the simulator
  and keep the result only when the operator allows.
- As the operator, before the real Burger moves, I run the safety checklist at the robot and see
  its results recorded before the first navigator drive.

## Functional Requirements

Status words: **[Built]** exists in code today (the file is cited); **[Approved]** an accepted RFC
decides it; **[Proposed]** a Proposed RFC; **[New]** this PRD proposes it.

### FR1: The robot's profile

- **FR1.1 [Built]** A robot has a profile with identity, factsheet, control, capabilities, evaluator,
  sensors, subsystems, variants `sim` and `real`, and each number carries a `measured` note saying
  what measured it or that it is not measured (`robots/duck/profile.json`,
  `libs/runfile/src/runfile/profile.py`).
- **FR1.2 [Built]** The profile is versioned, with a checksum; a saved edit is a new version that
  applies from the next goal and never during one; versions can be compared, made current,
  exported and imported (`apps/mission-control/src/mission_control/profiles.py`, `api.py`
  `/robots/{id}/profile*`, `web/settings.js`; RFC-0023 D10).
- **FR1.3 [Built]** Settings shows the profile by block, sim and real side by side, with the
  version list, edit, compare, make current, import and export
  (`web/settings.js`; RFC-0023 D3, D10).
- **FR1.4 [Approved]** Profile v2: required blocks shrink to identity, factsheet, control,
  capabilities and layers; a robot with no plugin of ours validates; locomotion, footprint and
  sensors become per-kind; the evaluator's fall rule comes from kinematics, so a wheeled robot's fall
  is a tilt (RFC-0025 step 2, section 3.4 end).
- **FR1.5 [Approved]** Sensors are declared per robot and variant, each with an id, a kind, a
  mount, a rate, a range, noise per variant, and a source (a socket, a ROS topic, or an HTTP
  address), so a robot with two sources (the NXT's brick and a Pi) is expressible (RFC-0025
  sections 3.9, 3.10; step 2).
- **FR1.6 [Approved]** The mapper is declared in the profile (what it reads, the map it makes, its
  reset); a profile naming a map kind the platform cannot convert is refused at start
  (RFC-0025 section 3.9, S4; step 2).
- **FR1.7 [Approved]** A stored profile is migrated, never read in two shapes; a recorded run's
  embedded profile is upgraded on read and runs from step 2 write `layers` (RFC-0025 section 3.12,
  answer 6; ADR-0023 decision 8).

### FR2: The layers

- **FR2.1 [Built]** The profile names the plugin filling each of five plugin kinds,
  `range_sensing`, `looking`, `localisation`, `local_controller`, `locomotion`, and the robot page
  lists them in a Modules panel that says no source yet reports a plugin's own state
  (`robots/duck/profile.json` `plugins`; `web/settings.js` `paintModules`).
- **FR2.2 [Approved]** The profile's `plugins` block becomes `layers`: per layer a provider (`ours`
  or `robot`) and plugins, each with its settings under it; safety is one ordered list of
  robot-side entries, each with what it reads, what it does, its position and its provider; the
  truth guardrails stay the evaluator's (RFC-0025 section 3.12; step 2).
- **FR2.3 [Approved]** The Modules tab becomes **Layers**: see PRD-002 FR3, which owns the view
  (RFC-0025 step 2).
- **FR2.4 [Approved]** The navigator reports the layers with providers and versions, so the Layers
  tab reads them live (RFC-0025 step 3).
- **FR2.5 [Approved]** Planning and behaviour is shown as one layer whose provider is the
  navigator's core (`ours`) or the robot's own stack (`robot`); no per-robot plugin of ours is
  asked for (ADR-0023 decision 4).
- **FR2.6 [Approved]** A learned plugin declares its robot, layer, sensor layout and training run;
  one declaring another robot or layer is refused, and one without a declaration loads when its
  sidecar supplies it (RFC-0025 section 3.12, answer 5; step 3).
- **FR2.7 [Approved]** A run's build identity lists every layer's plugin and version, so two
  systems differing in one layer are two named systems (RFC-0025 section 3.12, "it gains the
  remaining layers' plugins and versions"; ADR-0023 decision 6). Section 3.12 names no step for
  it, and today the identity names `ctrl@` and `walker@` only (PRD-005 FR5.7).
- **FR2.8 [Approved]** For the duck, where Pollen's walker is a policy the robot provides, it is
  shown as a learned plugin with provider `robot` (RFC-0025 section 3.12, answer 7).
- **FR2.9 [Approved]** Under the contract join, the Layers tab shows localisation, planning, local
  control and the stack's own safety as provider `robot`, and the decider reads the stack's own
  signals where it can and reports `robot` for a category it cannot (RFC-0025 section 3.12; step 7).

### FR3: The joins and the connector

- **FR3.1 [Approved]** The robot interface is a written contract with a number: `robot.move`,
  `robot.stop`, `robot.state` (with the clock and epoch keys), `robot.health`, `robot.do`, and the
  sensors the robot declares; the duck's connector and the NXT's are brought to it, and one
  contract test runs against the fake, duck and NXT adapters (RFC-0025 section 3.3; step 1).
- **FR3.2 [Approved]** A ROS 2 connector joins the Burger at the interface: our move commands reach
  the base, and its odometry, IMU and scan reach the platform, with STOP and one lease; only the
  connector can drive the base, another publisher raises `someone_else_drives`, and the robot's
  ROS graph is isolated from other traffic (RFC-0025 section 3.3; step 5a).
- **FR3.3 [Approved]** A last-hop watchdog stops the robot when commands go stale, on the computer
  wired to the motor controller in every placement: the connector in the simulator, a node on the
  Pi on the real Burger (ADR-0020 decision 2; RFC-0025 section 3.3; steps 5a and 10).
- **FR3.4 [Approved]** The Burger joins at the contract after the interface: the robot's own Nav2
  stack takes our goals and reports our end states, under the lease for the goal's duration, and
  its output reaches the base only through the connector (RFC-0025 sections 3.2, 3.3; step 7).
- **FR3.5 [Built]** The NXT joins at the interface through nxt-web, as the third connector that
  has neither robotd nor ROS behind it (`apps/mission-control/src/mission_control/nxt.py`,
  `robots/nxt-shooterbot/registration.json`). It had no navigator; since RFC-0038 step 10
  (2026-12-09) its registration names the core's, in a simulator.
- **FR3.6 [Approved]** Our navigator drives the NXT on tracked plugins, first in its kinematic
  simulator, then on the real NXT with no map until the Pi module is designed (RFC-0025 step 6,
  question 16).
- **FR3.7 [Built]** A robot whose sockets are on another computer is reached over an ssh forward
  that checks each socket is alive and reconnects with back-off, `lab-link`
  (`libs/runner/src/outpost_runner/link.py`).
- **FR3.8 [Approved]** The robot's software can run on the robot, split, or on the workstation; the
  registration lists the placements the robot supports, the installation says which this machine
  uses, and the run records it; the split comes first (RFC-0025 section 3.8, question 18; steps 1
  and 2). Today the registration reads `placements` and the installation reads `placement` and
  `connections` (`libs/runfile/src/runfile/registry.py`, `installation.py`), with `workstation` the
  only value the NXT lists.

### FR4: Host kinds and the simulator

- **FR4.1 [Built]** A host kind provides reset, the robot's connections, a truth reader and the
  sensor kinds it simulates; two kinds exist, `pollen-duck-sim` and `nxt-kinematic-sim`
  (`libs/simhost/src/simhost/kinds.py`), and `simhost show`, `init`, `reset`, `down` manage a host
  (`libs/simhost/src/simhost/cli.py`).
- **FR4.2 [Built]** A new machine is set up by `scripts/host-setup` and checked by
  `scripts/host-check`, which prints PASS or FAIL per requirement, including the simulator's
  real-time factor (RFC-0021 section 4).
- **FR4.3 [Approved]** The host kind is written as a contract, with a module per kind, and a stub
  Gazebo host that proves lease, STOP and state in Mission Control (RFC-0025 step 4).
- **FR4.4 [Approved]** The `gazebo-turtlebot3` kind starts Gazebo with the robot in its world,
  resets the world and the mapper, and returns from a reset only when the simulator is settled
  (RFC-0025 sections 3.4, 3.6; steps 4 and 5a).
- **FR4.5 [Approved]** A host kind declares which sensor kinds it can simulate, and a profile that
  needs one it cannot is refused at start. The field exists today and is recorded, not enforced
  (`kinds.py` `simulates`; RFC-0025 section 3.9, step 2 and step 4).
- **FR4.6 [Built]** A run whose real-time factor falls below the threshold is the anomaly
  `rtf_low` and gets no verdict (`robots/duck/src/duck_lab/nav/anomaly.py`; ADR-0027 decision 4).
  A goal on a real robot runs only after a passing simulator run of the same goal: see PRD-002
  FR4.3, which owns it (ADR-0027 decision 5).
- **FR4.7 [Approved]** The platform keeps wall time; the simulator's time and the real-time factor
  are recorded per run, and a reset records a clock epoch so belief and truth keep moving after it
  (ADR-0020 decision 3; RFC-0025 section 3.6; steps 4 and 5a).
- **FR4.8 [Approved]** Gazebo's scenes are written from `scene.json` by a scene writer, so a
  challenge course runs in Gazebo (RFC-0025 step 9).

### FR5: Registration, the installation and placement

- **FR5.1 [Built]** A robot is registered by a registration file the installation names (name,
  profile, optional payload and navigator commands, optional simulator, optional placements), with
  no code installed into Mission Control or the runner; a robot with no navigator leaves those out
  (`libs/runfile/src/runfile/registry.py`, `robots/duck/registration.json`,
  `robots/nxt-shooterbot/registration.json`).
- **FR5.2 [Built]** The installation file holds what one machine holds (data folder, services,
  per robot the navigator address, gate socket, profile folder, registration file, variant) so a
  robot's profile exports clean (`libs/runfile/src/runfile/installation.py`; RFC-0023 D9).
- **FR5.3 [Approved]** Registration names the robot's connector and the placements it supports
  (RFC-0025 step 2, section 3.8).
- **FR5.4 [Built]** A robot is one id with variants `sim` and `real`; the variant is the
  installation's, else the adapter's default; a real run needs `allow_real_runs` in the robot file,
  set only after the first-run safety review
  (`apps/mission-control/src/mission_control/robots.py`).
- **FR5.5 [New]** A command that checks a registration against the installation and the profile
  and says what is missing, before the robot is first opened in Mission Control (why: today a bad
  registration is found by the error it raises when Mission Control starts; RFC-0020 and the
  registry give the rules, nothing prints them as a checklist).

### FR6: Calibration and measured values

- **FR6.1 [Built]** Calibration is a guided procedure in Mission Control: steps naming who does
  each (operator, robot, runner), a measured value beside the current one, a plausibility bound, and
  keep (a new profile version) or discard; the navigator drives and STOP ends it
  (`apps/mission-control/src/mission_control/calibration.py`, `web/settings.js`, navigator contract
  1.3; RFC-0023 D11). One procedure exists, `odometry_scale`.
- **FR6.2 [Built]** In the simulator the runner's truth is the reference; on a real robot the
  operator enters a tape measure's reading (`calibration.py` step `measure`, `POST
  /robots/{id}/calibration/reference`).
- **FR6.3 [Built]** Command-line measurements exist for what a procedure does not yet cover:
  `lab-measure-cpu`, `lab-measure-range`, `lab-measure-walk`, `lab-score-sheet`
  (`libs/runner/pyproject.toml`).
- **FR6.4 [Approved]** The depth sensor's pitch and the pivot's creep become guided procedures
  too, as RFC-0023 J2 names them ("the odometry by speed, the depth sensor's pitch, the pivot's
  creep") and D11 decides; only the odometry exists (`calibration.py` `PROCEDURES`), and no
  RFC-0025 step builds the others.
- **FR6.5 [Approved]** A calibration record per sensor per run, and sensor intrinsics and
  extrinsics, are designed in the profile and built with the cameras (RFC-0025 section 3.5,
  step 11).
- **FR6.6 [New]** For a robot with no `real` variant yet (the duck's `real` block is empty, the
  Burger's will be), Settings and the integration checklist list which numbers are still "not
  measured on the real robot", so the operator sees what the real variant lacks before the first
  real run (why: today that is only readable in each number's `measured` note).

### FR7: The robot's facts and abilities

- **FR7.1 [Built]** `GET /robots/{id}/facts` and `GET /robots/{id}/actions` are read-only,
  need no lease, and answer `404` for a robot whose adapter reports none; the robot's own record of
  who drives it (`driven_by`) is on the robot's detail, and the page shows Facts only when a robot
  has them (`api.py`, `apps/mission-control/CONTRACT.md`; RFC-0032 phase 1).
- **FR7.2 [Approved]** The build identity gains the facts' digest, and in the simulator the body and
  actuator model, so a run says what it ran on (RFC-0032 section 3.1; phase 1).
- **FR7.3 [Approved]** Actions run through the gate with a lease, are recorded as action runs, are
  cancelled by STOP, and an irreversible action asks for confirmation and is never offered to an
  agent; the NXT's `fire` moves under Mission Control (RFC-0032 section 3.3; phase 2).
- **FR7.4 [Approved]** A robot's abilities are one catalogue, generic first and specialised in the
  adapter; a robot lacking a concept leaves it out and the page offers only what is there
  (RFC-0032 principle 1).
- **FR7.5 [Approved]** The robot record, the lifetime timeline of runs, action runs, facts changes
  and alarms, read-only (RFC-0032 section 3.6; phase 3). Approvals of artefacts follow after the
  learning arc's promotion rule is proved (RFC-0032 phase 4).
- **FR7.6 [Approved]** The artefact behind each behaviour, the robot's and ours, is listed on the
  Layers tab: see PRD-002 FR2.11 (RFC-0032 section 5).

### FR8: The readiness verdict and the robot page

- **FR8.1 [Built]** The robot page header and Overview show a readiness verdict from named checks
  computed from what the robot reports, with "an unknown is not a pass", plus alarms for the last
  60 seconds and parts (`web/readiness.js`; RFC-0023 D3).
- **FR8.2 [Built]** The Body tab draws the robot from its own 3D model and meshes, joints coloured
  by state (`web/bodyview.js`; RFC-0011, RFC-0023 D4).
- **FR8.3 [Approved]** For a robot with no head, no mapd and a scan sensor, the page is built from
  capabilities and shows no panel the robot lacks (RFC-0025 section 3.2 table; RFC-0014 section
  3.3.2; step 5b).
- **FR8.4 [New]** The readiness verdict includes the integration items that decide whether a robot
  may leave the simulator: a passing simulator run of the goal, the real variant's unmeasured
  numbers, the safety-review checklist's recorded results, and the facts being readable (why: the
  verdict today checks parts and alarms, and ADR-0027 decision 5 and RFC-0025 question 19 put these
  gates elsewhere, so the operator sees them in four places).

### FR9: The command line and agents

- **FR9.1 [Built]** The command line has the runners (`lab-go`, `lab-eval`, `lab-explore`,
  `lab-challenge`, `lab-scenarios`, `lab-rooms`), the gate (`lab-gate`), the navigator server
  (`lab-nav-server`), the link (`lab-link`), measurements, `simhost`, `mission-control serve, token,
  mcp`, and the `observatory` commands ([Command line](../guides/command-line.md), the surface map).
- **FR9.2 [Built]** The MCP server reads and drives a robot's profile and calibration and reads
  its facts and actions: see PRD-002 FR11, which owns the server and its limits
  (`apps/mission-control/src/mission_control/mcp_server.py`).
- **FR9.3 [Approved]** Hand-over shares by layer, so "a learned controller needs the rules less" is
  a number: see PRD-003 FR12 (per run) and PRD-002 FR3.7 (the live or chosen run). Not a command
  line requirement; RFC-0025 section 3.12, step 8.
- **FR9.4 [New]** One guide, "Bringing a robot onto the platform", walks the steps in the order of
  FR3 to FR7 with the command or tab for each (why: no document does, and a second person needs
  one; `docs/guides/` has none).

## Success Criteria

Each criterion is checkable by a command, a test or the operator's acceptance.

**The platform, per RFC-0025 section 6's proofs:**

- **Step 1:** one contract test runs green against the fake, duck-gate and NXT adapters, and
   `make sim-duck` is unchanged.
- **Step 2:** every stored profile loads; the duck's numbers are unchanged; a plugin-less stub
   profile validates; `grep` finds no `plugins` for the profile block outside recorded runs (read
   through `upgrade`) and RFCs written before it with an amendment note.
- **Step 3:** the duck's challenge verdicts match the last batch; one contract test passes against
   all three plugin sets.
- **Step 4:** the robot page shows the stub Gazebo host; a run opens in the Observatory; the
   duck's verdicts match.

**The Burger in Gazebo (RFC-0025's own proofs):**

- **Step 5a:** the operator drives the Burger from Mission Control; a recorded run carries truth;
   a reset in the middle of a run leaves belief and truth still moving afterwards; `map`-to-`world`
   from the spawn pose is checked against truth.
- **Step 5b:** a goal reaches by truth on our navigator; the duck's verdicts still match.
- **Step 7:** a `point` goal reaches by truth through the contract join; the contract test passes
   against the wrapper; the duck still passes.
- **Step 8:** the Observatory draws the scan and the map, and shows a run's hand-over shares; the
   list of `wire.py` and `mcapio.py` changes of RFC-0025 section 3.5 is done.
- **Step 9:** challenge verdicts match; the `scene` test (61 boxes equal) is extended; a
   challenge runs in Gazebo.

**The real Burger, the end of MVP 2:**

- **Step 10:** the operator and the robot: STOP and a lost link measured on the real base. Pull
    the Wi-Fi, and the base stops within X s, where X is set in the safety review (RFC-0025
    step 10). The review's checklist (the Pi watchdog, a Wi-Fi pull test, STOP latency, the OpenCR
    firmware version read, `/cmd_vel`'s type, a first drive by hand) is run by the operator and
    its results are checked by an independent reviewer agent before the first navigator drive
    (RFC-0025 question 19).

**The three robots, in this PRD's own terms:**

- **The duck:** its challenge verdicts match the last batch after every step above.
- **The NXT:** a goal is reached by the real NXT under our navigator (RFC-0025 step 6).
- **Layers:** for each of the three robots Mission Control's Layers tab lists the layers the robot
    has (PRD-002 question 2) with provider, plugin and version, and `hello` returns the same list;
    checked by a page test per robot.
- **Measured values:** the Burger's profile has a `measured` note on every number, and the
    simulator calibration run keeps a measured odometry scale as a new version (the operator
    accepts it on the Settings tab).
- **Facts:** `GET /robots/{id}/facts` answers for the duck, the NXT and the Burger; each run's
    build identity carries the digest.

**Time to integrate (the operator's acceptance):** a fourth robot needs a profile, plugins, a
connector, a host kind and a registration and nothing in the navigator's core, the runner, the
Observatory or Mission Control's pages changes. Checked by `scripts/check_boundaries.py` and a
review of the diff.

## Open questions for the operator

**Decided 2026-11-30:** the operator accepted every recommendation below, and confirmed the
"Confirm" items as written. The recommendations are now this PRD's decisions.

Only real decisions; the rest is in the RFCs.

1. **Is FR5.5, a registration check command, wanted?** Today a bad registration is found at
   startup. Recommended: yes, as part of `simhost`-style checks that print PASS or FAIL per item.
2. **Should the integration checklist sit in the readiness verdict (FR8.4) or in a separate
   "Integration" tab?** Recommended: in the verdict, so the operator looks in one place.
3. **Which calibration procedures come before the Burger's real arrival** (FR6.4)? Only the
   odometry scale exists. Recommended: the Burger's wheel odometry and the scan's mounting offset
   in the simulator first, since the Burger's real odometry slips and Gazebo's does not (RFC-0025
   section 3.5).
4. **Who is the second person?** RFC-0023 J6 names a second installation, not a person. If a
   second person integrates a robot, FR9.4's guide is a requirement; otherwise it can wait.
   Recommended: write the guide after step 5a, from the Burger's integration.

**Follow-up (a task, not a question):** a UX spec for the Layers tab before RFC-0025 step 2
changes it, as [How we decide and document](../process.md) rule 1 requires for a changed screen;
Settings and Calibration change less and are covered by RFC-0023's views.

## Not covered

- I did not read RFC-0020's full text, RFC-0014, RFC-0017, RFC-0030, RFC-0031 or NXT-MVP1.md;
  RFC-0020 and RFC-0014 are cited through other documents.
- I read RFC-0025 sections 1, 3.0 to 3.5, 3.8 to 3.10, 3.12, 6 and the headings of 9, not sections
  3.6, 3.7, 3.11, 7, 8 or the questions' full answers.
- I did not run any command: no test, no build, no `make docs-validate`. Every [Built] was checked
  only by the file existing and, for FR4.1, FR6.1 and FR7.1, by reading the cited lines.
- I did not verify that the MCP server's listed profile and calibration tools match the 42-tool
  list beyond the surface map; I did not open `libs/gate` to confirm `driven_by`'s source.
- I did not check that `rtf_low` is raised by a code path outside the duck's `anomaly.py`, or that
  `sim_first` is enforced in `goals.py` beyond the name appearing there.
- The Burger's real hardware, its firmware and the Pi's node version are unknown here
  (RFC-0025 section 3.3).
- No UX spec exists for these tabs; the Layers tab's layout is not specified.
- Overlaps with the sibling PRDs (Mission Control, the Observatory, training and evaluation) are
  settled by the ownership map in PRD-002 open question 7; each requirement here that refers to
  a sibling was not re-checked line by line against it.

## Related Documents

[RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md), [RFC-0020](../rfc/RFC-0020-robot-profiles-and-plugins.md),
[RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md), [RFC-0023](../rfc/RFC-0023-the-views.md),
[RFC-0032](../rfc/RFC-0032-robot-abilities.md),
[ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md),
[ADR-0023](../adr/ADR-0023-the-layer-model.md), [ADR-0027](../adr/ADR-0027-simulator-first.md),
[the surface map](../surfaces.md), [How we decide and document](../process.md),
[PRD-002](PRD-002-mission-control.md), [PRD-003](PRD-003-observatory.md),
[PRD-005](PRD-005-training-and-evaluation.md).
