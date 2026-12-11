# PRD-002: Mission Control — operating the robots, one place for the operator and for agents

**Status:** Accepted by the operator on 2026-12-08 ("Accept PRDs");
drafted 2026-11-30; its open questions decided by the operator the same day.

- **Authors**: Marko Dragoljevic, drafted by a Claude session
- **Surface**: Mission Control, the page and its MCP server (the first two rows of
  [the surface map](../surfaces.md)); nxt-web's relation to it
- **Related RFCs**: [RFC-0014](../rfc/RFC-0014-mission-control.md) (the control app),
  [RFC-0023](../rfc/RFC-0023-the-views.md) (the journeys J1-J7 and the robot page),
  [RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md) (MVP 2; section 3.12 the layers, section 6 the steps),
  [RFC-0032](../rfc/RFC-0032-robot-abilities.md) (facts, actions),
  [RFC-0031](../rfc/RFC-0031-learning-in-the-lab.md) (training requests, promotion),
  [RFC-0030](../rfc/RFC-0030-missions.md) (missions, Proposed),
  [RFC-0017](../rfc/RFC-0017-robot-access.md) (the gate)
- **Related ADRs**: [ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md),
  [ADR-0023](../adr/ADR-0023-the-layer-model.md),
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md),
  [ADR-0025](../adr/ADR-0025-three-surfaces.md),
  [ADR-0026](../adr/ADR-0026-goals-are-the-unit-of-operation.md),
  [ADR-0027](../adr/ADR-0027-simulator-first.md),
  [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md)
- **Related UX spec**: none yet; the requirements below are what it will lay out

## Summary

Mission Control is where the operator, and an agent acting for the operator, make robots do
things: pick a robot, see whether it is fit to go, give it a goal, watch it, and stop it. It is the
only surface that changes a robot or what it runs
([ADR-0038](../adr/ADR-0038-apps-on-one-platform.md)); the Observatory explains what happened
and never sends a command. It has two faces on one API: a web page and an MCP server. Today it
operates the simulated duck, the NXT and a fake robot, and has an adapter for the real duck
(`duck_real.py`, refused until a robot file sets `allow_real_runs`; no real duck has
run it); in MVP 2 it also
operates the TurtleBot3 Burger (simulated first, real at the end).

The platform now has a layer model ([ADR-0023](../adr/ADR-0023-the-layer-model.md)): every robot
fills six layers with its own plugins, each supplied by us or by the robot's own stack. For this
surface that changes what the operator sees on a robot: the page's Modules tab becomes a Layers tab,
and a robot is read as "these plugins, from these providers, at these versions, with this health"
instead of a bag of parts. This PRD says what the operator and an agent must be able to do; the
design is in the RFCs it cites.

## Background & Context

Mission Control is built: an HTTP API with a live event stream, a page, an MCP server, a gate in
front of every robot, goals with guardrails, sites and areas, profile versions and calibration
([the surface map](../surfaces.md); RFC-0014 and RFC-0023 are Accepted). What is missing is a
statement of what the surface is for that covers MVP 2: a second and third kind of robot, the layer
view of a robot, robot abilities (facts, actions), learning (training requests, promotion), and
later missions. `nxt-web` was the first control page and still exists as the NXT's own playground;
two apps reaching one robot is what the gate's lock exists for (RFC-0014 §3.3.3).

The operator's rules that shape everything here: "we should not allow two things to drive the same
robot" (2026-11-18, RFC-0014 §3.3.3); an agent over MCP "may not fire" (2026-11-17, RFC-0014 §3.8);
and "a robot platform where we can load any robot" (2026-11-19, ADR-0023).

## Goals

1. **One place to operate any robot.** The same page and the same API for the duck, the NXT and the
   Burger; the page shows what a robot has and nothing it lacks.
2. **Know in under a minute whether a robot is fit to go**, or which part is not (journey J1).
3. **Goals at the centre**: given as places and objects, in words or by form, rehearsed in the
   simulator before a real run, with guardrails a goal can add to and never remove.
4. **STOP always works**, from any connection, on every robot, and the safety layer is readable at
   a glance.
5. **Show each robot's layers**: which plugin fills each layer, who provides it, its version and
   health, and which layer decided during a run.
6. **An agent has the same page's powers, with fewer limits lifted**: simulator by default, never
   fires, never promotes.
7. **Run the learning loop's operating side**: ask for training, record promotion by the operator.

## Non-Goals

- Explaining a run: replays, timelines, the Learning view's curves and model lineage are the
  Observatory's ([ADR-0025](../adr/ADR-0025-three-surfaces.md)). Mission Control links to it at the
  same moment and does not copy its views.
- Holding the long-term telemetry (the operator's observability stack does).
- Starting, stopping or observing a trainer, and anything on the DGX: the homelab runs it
  ([ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) decision 8).
- A language model in the motion loop: "an LLM never moves the robot"
  ([ADR-0026](../adr/ADR-0026-goals-are-the-unit-of-operation.md)).
- Replacing nxt-web: the NXT's drive, sensors, programs on the brick and setup stay there
  (FR8).
- A per-robot remote control page: pages are built from what a robot reports
  (RFC-0014 §3.3.2, RFC-0032 §5).
- Several people with accounts or roles: one operator on the tailnet, tokens per client
  (RFC-0014 §3.9).

## Personas

- **The operator**: one person, owner of the lab. Sets robots up, gives goals, watches, stops,
  decides what runs on a real robot and what is promoted.
- **An AI agent over MCP**: a session that lists robots, reads maps and facts, runs goals in the
  simulator and stops. It has the operator's API with the limits of
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) and RFC-0014 §3.8.
- **A second person, later**: named by RFC-0014 §3.9 only as a possible mobile or agent client with
  its own token; no role is designed. Not a persona of this PRD.

## User Stories

- As the operator, I open Mission Control, see every robot and who holds each, and open one robot's
  page to see in one view whether it is ready, what is alarming and what it runs (J1).
- As the operator, I open a robot's Layers tab and see, for sensing, localisation and mapping,
  planning, local control, safety and locomotion, what fills each and who provides it, so I know
  whether the duck runs `rules@1` or `learned@c9d682d4` and whether the Burger's map comes from its
  own stack.
- As the operator, I type "go to the fridge" or fill a form, read back the goal, run it in the
  simulator, then on the real robot, and open its run in the Observatory (J3).
- As the operator, I press STOP on one robot or STOP ALL and the robot stops, whatever else is
  running.
- As the operator, I click the alarm badge, see what, where and since when, and go to the run at
  that moment (J4).
- As the operator, I calibrate a robot by a guided procedure and keep the result as a new profile
  version (J2), and move a robot to another installation by export and import (J6).
- As the operator, I ask for a training run, record where it stands, and promote a model to a robot
  after reading its comparison with the rules.
- As an agent, I list robots, read facts and the map, plan and run a goal on a simulated robot, and
  stop it, and I am refused a real robot, a fire action or a promotion.

## Functional Requirements

Status words: **[Built]** exists in code today (file cited); **[Approved]** an Accepted RFC decides
it (RFC and section, and the RFC-0025 step that builds it); **[Proposed]** it is in a Proposed RFC;
**[New]** this PRD proposes it, with the reason. Built page files are under
`apps/mission-control/src/mission_control/web/`, Python files under
`apps/mission-control/src/mission_control/`.

### FR1: Operating several robots

- **FR1.1 [Built]** A robots list with each robot's online state, state and lock holder, live from
  the event stream. `web/app.js`, `api.py` (`GET /robots`), RFC-0014 §3.3.
- **FR1.2 [Built]** Four robot adapters behind one adapter protocol: the simulated duck
  (`duck.py`), the real duck (`duck_real.py`, a run refused unless the robot file sets
  `allow_real_runs`),
  the NXT through nxt-web's gate socket (`nxt.py`) and a fake robot (`fake.py`). RFC-0014 §3.7.
- **FR1.3 [Built]** The page offers only what a robot has: Facts and the Actions tab are hidden
  when the robot reports none (`web/app.js`, the comment at "a 404 says the robot gives none").
  RFC-0014 §3.3.2, RFC-0032 §2.
- **FR1.4 [Approved]** The Burger is listed, shown and driven by hand from Mission Control in
  the simulator (Gazebo), with its goals, maps and runs, in MVP 2. RFC-0025 steps 5a and 5b.
- **FR1.5 [Approved]** The real Burger is operated from Mission Control only after the operator's
  safety review (STOP latency over Wi-Fi, link loss, the Pi's watchdog) run at the robot.
  RFC-0025 step 10.
- **FR1.6 [Approved]** The NXT's goals run with our navigator (tracked plugins), first against the
  kinematic NXT simulator, then on the real NXT. RFC-0025 step 6.
- **FR1.7 [Built]** The robot's card shows "driven by pad" (or whoever else drives) when the
  control source is not ours, and a goal run stops with the end `interrupted` and an alarm.
  RFC-0032 §3.2 and phase 1. The rule is in `libs/gate` (`Gate.observe_state`); the API carries
  `driven_by` (`GET /robots`, the state event) and the card shows it, red when not ours
  (`web/app.js` `drivenBad`); tests: `tests/test_core.py` (the lease ends and a critical
  `someone_else_drives` alarm is raised), `tests/test_duck_adapter.py`. The duck adapter feeds the
  gate robotd's `move.source` and `autonomous` (`duck.py`) and the gate names itself to robotd,
  so its own commands read as ours. Not checked: the run's `interrupted` end for this cause, and
  any of it against a real robotd (RFC-0032 §3.2, correction, is the older state).
- **FR1.8 [Built]** One driver per robot: the page shows the holder, the lease and its expiry
  (`web/app.js`, `holderText`); the lock, renew and takeover routes exist in `api.py`. The page
  itself never drives or takes over (the surface map, "Routes no page uses"). RFC-0014 §3.3.3.
- **FR1.9 [Approved]** Driving by hand from Mission Control's page, for a robot with no page of its
  own (the Burger). RFC-0025 step 5a ("driving by hand from Mission Control"). The page has no
  drive control today; see open question 3.

### FR2: The robot page and its tabs

The page is `#robot/<id>/<tab>`; its tabs today are overview, body, modules, settings, calibration
and actions (`web/app.js`, `TABS`).

- **FR2.1 [Built]** Header: the readiness verdict, the facts line, the holder and the profile
  version (`web/app.js`, `web/readiness.js`). RFC-0023 D3.
- **FR2.2 [Built]** Overview: Readiness, the last 60 seconds of Alarms, and Parts (the subsystems)
  (`web/readiness.js`, `alarms.py`). RFC-0023 D3.
- **FR2.3 [Built]** Facts on Overview: identity, versions, update state and "read N s ago", hidden
  when the robot gives none (`web/app.js`, `paintFacts`; `GET /robots/{id}/facts`).
  RFC-0032 §3.1, phase 1.
- **FR2.4 [Approved]** The facts' digest goes into every run's build identity, so a result says
  what it ran on (the robot's side: PRD-004 FR7.2). RFC-0032 §3.1 and phase 1.
- **FR2.5 [Built]** Body: the robot's own 3D model from its meshes, with joints in health colours
  (`web/bodyview.js`, `GET /robots/{id}/description`). RFC-0023 D4 and the operator's comment on D3
  ("when we show robot it should be very realistic", RFC-0023 lines 136-137), RFC-0011.
- **FR2.6 [Built]** Settings tab on the robot's page (`web/settings.js`). The profile's versions,
  variants, edit, compare, make current, export and import are PRD-004 FR1.2-1.3; this PRD owns
  the tab's place on the page. RFC-0023 D10, J6.
- **FR2.7 [Built]** Calibration tab on the robot's page (`web/settings.js`). The procedures and the
  measured values are PRD-004 FR6; this PRD owns the tab's place on the page. RFC-0023 D11, J2.
- **FR2.8 [Built]** Actions tab: the robot's action catalogue, read only, shown only when the
  robot has one (`web/app.js`, `GET /robots/{id}/actions`), the robot's side being PRD-004 FR7.
  RFC-0032 §3.3, phase 1.
- **FR2.9 [Approved]** Actions can be run from the tab, through the gate, with a confirmation for
  an irreversible one, each recorded as an action run that STOP cancels (the robot's side:
  PRD-004 FR7.3). RFC-0032 §3.3, phase 2.
- **FR2.10 [Approved]** A Record tab: one lifetime timeline per robot (its own record, our runs and
  action runs, the facts as they changed, approvals, alarms), read only (the robot's side:
  PRD-004 FR7.5). RFC-0032 §3.6, phase 3.
- **FR2.11 [Approved]** A Behaviours card on the Layers tab: the artefact behind each plugin or
  behaviour, ours and the robot's (PRD-004 FR7.6 refers here). RFC-0032 §5, phases 2 and 4. Loading
  another artefact into a plugin waits for approvals and R7 (RFC-0032 phase 4).
- **FR2.12 [Built]** A layout menu for the page's panels, kept in the browser (`web/layout.js`).
  RFC-0024.

### FR3: The Layers tab (the layer model, on the robot's page)

This section owns the view. PRD-004 FR2.3 and FR7.6 and PRD-005 FR8.1 refer to it; PRD-004 FR2
owns what the profile and the plugins declare.

Today the tab is called Modules and lists the profile's plugins; no source reports a plugin's own
state to Mission Control (`web/settings.js`, `paintModules`: "no source reports a plugin's own
state"). RFC-0025 §3.12 and [ADR-0023](../adr/ADR-0023-the-layer-model.md) change what it shows.

- **FR3.1 [Built]** A tab that lists the profile's plugins from `GET /robots/{id}/profile`
  (`web/settings.js`, `paintModules`), named Modules. It is the tab FR3.2 renames.
- **FR3.2 [Approved]** The tab is named Layers and groups the robot's plugins under the six layers
  (sensing; localisation and mapping; planning and behaviour; local control; safety; locomotion),
  each layer showing its provider (`ours` or `robot`). RFC-0025 §3.12 and step 2; the profile's
  `plugins` block becomes `layers` in the same step, every stored profile migrated, no interim
  state.
- **FR3.3 [Approved]** Each plugin is shown with its name and version (`tof8x8@1`, `mapd@1`,
  `rules@1`, `learned@<sha8>`) and, for a learned plugin, the robot and layer it declares and its
  files' checksum. RFC-0025 §3.12 and §3.7, step 2 and step 3;
  [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md)
  decision 2 and 3.
- **FR3.4 [Approved]** Each layer shows its health where a plugin reports one (mapd's `map.status`,
  robotd's `robot.health`). RFC-0025 §3.12 "Mission Control", step 5b. That a plugin that reports
  none says so, rather than showing "ok", is this PRD's reading of §3.12. Whether every plugin can
  report health is not verified (RFC-0025 §3.12).
- **FR3.5 [Approved]** The tab shows the layers the robot reports now, not only the stored
  profile's. RFC-0025 §3.12, step 3 and step 5b (the contract's field is the RFC's design).
- **FR3.6 [Approved]** Safety is shown as the ordered list of the robot's declared entries (what it
  reads, what it does, where it sits, who provides it): local control, the navigator's guards, the
  speed cap, the gate. The gate's lease and STOP are shown as always ours, above everything; the
  lab's truth guardrails are not shown as the robot's, because they are the evaluator's alone.
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) decisions 4 and 6, RFC-0025 §3.12, step 2.
- **FR3.7 [Approved]** The hand-over shares of the current or a chosen run: how often each layer
  (path follower, local control, looking, a named guard, recovery) had the last word. RFC-0025
  §3.12, step 5b for the view and step 3 for the derived decider. This requirement owns the live
  or chosen run in Mission Control; PRD-003 FR12 owns the per-run view in the Observatory
  (step 8), and PRD-004 FR9.3 and PRD-005 FR7.6 refer to it.
- **FR3.8 [Approved]** The per-provider difference is visible: for the Burger the mapper is a
  plugin with provider `robot` (SLAM Toolbox), and under the contract join localisation, planning,
  local control and the stack's own safety show provider `robot`; where the wrapper cannot derive
  a category it says `robot`, and the run says which categories it could not derive. RFC-0025
  §3.12, steps 5b and 7.
- **FR3.9 [New]** Editing a plugin's settings is part of Settings, under the layer: the duck's
  kick, pivot and restep numbers sit under `duck-walk@1`. Why: RFC-0025 §3.12 and step 2 put a
  plugin's settings under the plugin in the profile; that the Settings tab shows them under the
  layer is this PRD's inference from RFC-0023 D10. A real-variant profile that names a learned
  controller is refused at save (PRD-005 FR6.4; RFC-0031 §7.3;
  [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) decision 6).
- **FR3.10 [New]** What the tab shows for a layer a robot does not have. RFC-0025 §3.12's table
  fills every layer for the duck, the Burger and the NXT (the NXT has dead reckoning and no map,
  question 16; planning and behaviour is `ours` for all three, `robot` under the contract join),
  so for these three the tab lists all six. A robot whose plugin set is empty (a plugin-less
  profile validates, step 2; PRD-004 FR1.4) is the case this requirement is about: a row marked
  "none", or no row, as open question 2 decides, consistent with FR1.3 and PRD-004 FR8.3 ("only
  what a robot has").
- **FR3.11 [New]** The robot's header says which systems a goal will run: the robot and its layers'
  plugin names, the same list the run's build identity carries, so the operator reads what is about
  to be tested before starting a goal. Why: "a system is a robot and its layers"
  (ADR-0023 decision 6) and the page is where a run is chosen.

### FR4: Goals

- **FR4.1 [Built]** A goal by kind (`point`, `go_to_object`, `go_to_area`, `explore`, `inventory`)
  or in words, with its `must_not` guardrails, run or saved (`web/app.js`, `goals.py`;
  `POST /goal-runs`, `POST /goals`). RFC-0014 §3.4;
  [ADR-0026](../adr/ADR-0026-goals-are-the-unit-of-operation.md).
- **FR4.2 [Built]** Goals in words go through a planner that returns data: the operator reads the
  goal back and presses Run; nothing runs before (`web/app.js`, "the planner proposes, the operator
  reads it back"; `planning.py`). The planner has not been called against a real endpoint
  (ADR-0026, Built). RFC-0014 §3.4.5.
- **FR4.3 [Built]** Simulator first: a goal on a real robot runs only after a passing simulator run
  of the same goal, unless it opts out, and the run shows "Rehearsed in the simulator by run #N" or
  "Not rehearsed" (`web/app.js`, `sim_first`; `robots.py`, `real_run_refusal`).
  [ADR-0027](../adr/ADR-0027-simulator-first.md).
- **FR4.4 [Built]** A goal a robot cannot do is refused with a reason before it starts, including a
  guardrail the robot cannot enforce (`goals.py`, `capability_refusal`).
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) decision 5. Which guardrails a robot can
  enforce is read from its declared safety entries once step 2 lands (FR3.6).
- **FR4.5 [Built]** Goal runs: a list, each run's decisions, cancel, save, and a link to the
  Observatory's run (`web/app.js`, `GET /goal-runs`). A run says which outcome it had: reaching,
  `done`, `not_found` and a guardrail stop are not failures; `refused` and `failed` are.
- **FR4.6 [Built]** A library of saved goals in folders, run again from the library
  (`web/app.js`, `GET /goals`). RFC-0014 §3.4.2.
- **FR4.7 [New]** The goal form offers the goal kinds a robot reports and refuses one it cannot
  serve. The goal kinds come from the navigator's `hello` (RFC-0025 §3.12; refusal at the adapter,
  RFC-0014 §3.7). That the form reads the robot's layers is this PRD's proposal: no RFC says so.
  With RFC-0025 step 3 the planning and behaviour layer is named in the core with provider `ours`
  (or `robot` under the contract join, step 7).
- **FR4.8 [Approved]** An action can be a step of a goal run or of a mission, offered from the
  catalogue. RFC-0032 §3.3 ("offered to the MCP server and to RFC-0030's missions as steps"); how
  a mission takes an action is not decided (RFC-0032 §9).

### FR5: Sites, areas and objects

- **FR5.1 [Built]** A map per robot with the site's objects and areas as layers; a tap makes a
  point goal (`web/app.js`; `GET /robots/{id}/map`, `GET /sites/{s}/objects`).
  RFC-0014 §3.5-3.6, RFC-0016.
- **FR5.2 [Built]** Sites: choose a robot's site, create a site, export and import a site as one
  file (`web/app.js`; `POST /sites`, `PUT /robots/{id}/site`, `POST /sites/{s}/export`).
  RFC-0014 §3.5.
- **FR5.3 [Built]** Areas the operator draws, renames and deletes on the map; objects named by the
  operator, whose names win (`web/app.js`; `POST/PUT/DELETE /sites/{s}/areas`).
  RFC-0014 §3.5.2-3.5.3.
- **FR5.4 [Built]** A no-go area keeps the robot out: the navigator plans around it and, in the
  simulator, the evaluator's truth guardrail catches the robot inside it
  (`robots/duck/src/duck_lab/nav/guardrails.py`, `libs/runner/src/outpost_runner/guard.py`).
  [ADR-0022](../adr/ADR-0022-the-truth-rule.md),
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) decision 5.
- **FR5.5 [Approved]** A site is one frame for every robot: the Burger's SLAM map and the duck's map
  are both read through the site's frame, and a robot with no map (the NXT, dead reckoning, RFC-0025
  question 16) takes only goals that need none. RFC-0014 §3.5.1, RFC-0025 §3.12 table.

### FR6: STOP and the lock

- **FR6.1 [Built]** STOP (one robot) and STOP ALL are always visible on the page and need no
  confirmation (`web/index.html`, `stop-all`; `POST /robots/{id}/stop`, `POST /stop`).
  RFC-0014 §3.8.
- **FR6.2 [Built]** STOP is accepted from any connection in every state, latches (the holder's next
  move is refused until it acquires the lock again), and there is no flag to refuse it. A failing
  robot is reported and the others still stop. [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md)
  decision 2, RFC-0017 (`libs/gate/src/robotgate/__init__.py`, the STOP that "latches").
- **FR6.3 [Built]** When a robot does not answer a STOP, the page says "STOP sent, but the robot
  did not answer, so it cannot be confirmed" (`web/app.js`); a robot whose state is missing or
  stale cannot start a goal, and STOP still works. RFC-0014 §3.8.
- **FR6.4 [Built]** Takeover is by name and recorded; peers cannot eject each other
  (`api.py`, `POST /robots/{id}/lock/takeover`; `libs/gate`). The page does not offer it today.
  RFC-0017, [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) decision 3.
- **FR6.5 [Approved]** Safety declared per entry is readable on the robot's page next to STOP
  (FR3.6), so the operator sees what stops the robot before STOP is needed. RFC-0025 §3.12.
- **FR6.6 [Approved]** STOP cancels a running action, and an irreversible action needs a
  confirmation on the page (the robot's side: PRD-004 FR7.3). RFC-0032 §3.3, phase 2;
  RFC-0014 §3.8.

### FR7: Alarms

- **FR7.1 [Built]** An alarms badge in the header and an inspector listing what, where, since when,
  with the worst alarm and the worst per joint; the last 60 seconds per robot are kept so a page
  opened late still shows them (`web/index.html`, `alarms.py`). RFC-0019, RFC-0023 D5.
- **FR7.2 [Built]** An alarm links to the run at that moment in the Observatory
  (`web/app.js`, evidence links "open in the Observatory at this moment"). RFC-0023 J4.
- **FR7.3 [Approved]** From the inspector the operator can act: stop, take over, open the run
  at that moment. RFC-0023 D5, journey J4 ("from alarm to cause in two clicks"). Stop and the
  run link are in the page today; take over is not (the page never calls the lock routes).
- **FR7.4 [Approved]** The alarm feed has every source: the navigator, the runner, the subsystems,
  the joints, and a control-source alarm (`someone_else_drives`). RFC-0023 D5, RFC-0032 §3.2.
- **FR7.5 [Approved]** A learned controller that fails brakes, and the failure is an alarm.
  [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) decision 4.

### FR8: nxt-web's relation to Mission Control

- **FR8.1 [Built]** nxt-web stays the NXT's own playground: drive, sensors and log, programs on
  the brick, setup (`apps/nxt-web/src/nxt_lab/web.py`). It has no goals, sites or other robots.
  [The surface map](../surfaces.md), RFC-0001.
- **FR8.2 [Built]** One driver for the NXT across both apps: Mission Control's NXT adapter uses
  nxt-web's lock, and a drive, fire or program command with no lease is refused
  (`apps/nxt-web/src/nxt_lab/web.py`, `LOCKED_PATHS`; `nxt.py`). RFC-0014 §3.3.3.
- **FR8.3 [Built]** The shooter fires 2 cm balls a dog can swallow, so firing is off unless switched
  on in nxt-web's Setup (`apps/nxt-web/src/nxt_lab/config.py`, the comment on the firing settings).
- **FR8.4 [Approved]** `fire` moves under Mission Control: it becomes an `effector` action marked
  irreversible, run through the gate and logged (the robot's side: PRD-004 FR7.3), and nxt-web
  calls it through Mission Control instead of its own lock. The operator checks it at the brick.
  RFC-0032 §3.3, phase 2, answered Q2 (2026-11-28). Not built.
- **FR8.5 [Approved]** The MCP server keeps "no fire": irreversible actions stay off the agent's
  tools. RFC-0014 §3.8, RFC-0032 §3.3.
- **FR8.6 [New]** nxt-web's page says, near its fire control, that firing is also a Mission
  Control action and which of the two holds the robot. Why: two pages reaching one shooter is the
  case the operator's "two things" rule is about, and the holder must be readable on either.

### FR9: Training requests and promotion

This section owns only where the operating side sits on the page. PRD-005 owns the requests and the
promotion; each line below keeps its number and refers there.

- **FR9.1 [Approved]** Mission Control carries the operating side of learning (the list of training
  requests, the request form, the promotion record), as PRD-005 FR1 and FR6 define. RFC-0031 §6.1,
  §10.2 step 5; [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) decision 7. Not built. Its
  place on the page is open question 1.
- **FR9.2 [Approved]** The request form and its hand-set states: see PRD-005 FR1.3, FR1.4.
- **FR9.3 [Approved]** A training request shows no STOP control: see PRD-005 FR1.5.
- **FR9.4 [Approved]** The promotion record, made only by the operator's token identity with tokens
  on (open question 6): see PRD-005 FR6.1, FR6.3.
- **FR9.5 [Approved]** Refusals before a promotion is saved: see PRD-005 FR6.2, FR6.4.
- **FR9.6 [Approved]** What the promotion shows, the pre-registered rule and the comparison, which
  the record holds as shown: see PRD-005 FR4.6, FR6.6.
- **FR9.7 [Approved]** A version switch that changes a robot's local controller over MCP: see
  PRD-005 FR6.3.
- **FR9.8 [Approved]** The Layers tab shows the promoted plugin as `learned@<sha8>` on the layer it
  fills (FR3.3), so a promotion is visible where the operator looks at a robot. RFC-0025 §3.12.
- **FR9.9 [Approved]** A GPU-hours approval, failure mining as a button and a trainer adapter come
  later: see PRD-005 FR1.6, FR2.3, FR4.10.

### FR10: Missions and auto mode (Proposed only)

[RFC-0030](../rfc/RFC-0030-missions.md) is Proposed. Nothing in this section is built or decided;
the operator decided only the two mode names and the sequencing (RFC-0030 §6.1, §7).

- **FR10.1 [Proposed]** Two modes named manual and auto. Manual is today's way and stays first
  class; auto changes who proposes the next goal, not who may start it. RFC-0030 §6.1.
- **FR10.2 [Proposed]** Auto mode plans, is reviewed (an automated reviewer, then the operator per
  the approval mode), then runs one step at a time through the same entry as a hand-made goal; a
  changed plan goes back through review. RFC-0030 §6.2.
- **FR10.3 [Proposed]** Three approval modes per mission: confirm each step, confirm when the plan
  changes, autonomous within a budget; the third is refused unless the target is the simulator.
  RFC-0030 §6.5.
- **FR10.4 [Proposed]** STOP and STOP ALL win outside the loop, and after a STOP no mission step
  that could move the stopped robot starts until the operator starts a new mission (the latch).
  RFC-0030 §6.5.
- **FR10.5 [Proposed]** A mission's budgets (steps, wall time, LLM cost, distance) end it, and the
  loop never extends its own. RFC-0030 §6.5.

### FR11: The MCP server

- **FR11.1 [Built]** An MCP server over the same API, 42 tools in the groups of the surface map:
  robots, profile and calibration, lock and STOP, goals and goal runs, sites and the world model
  (`mcp_server.py`). RFC-0014 §3.2, §3.9.
- **FR11.2 [Built]** It runs on a simulated robot by default and refuses a real robot unless
  started with `MC_MCP_ALLOW_REAL=1` (`mcp_server.py`).
  [ADR-0027](../adr/ADR-0027-simulator-first.md)
  decision 5.
- **FR11.3 [Built]** It has no fire tool and no allowed route that could fire; it cannot take a
  robot from another client, draw areas, write a profile, opt a goal out of its rehearsal, or run
  on a real robot (`mcp_server.py`, its instructions and `ALLOWED`).
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) decision 7.
- **FR11.4 [Built]** It reads a robot's facts and actions (the tool groups of the surface map;
  `GET /robots/{id}/facts` and `/actions` are in the allow-list). RFC-0032 §3.1, §3.3.
- **FR11.5 [Built]** It can stop and stop all, with the same latching STOP as the page
  (`mcp_server.py`). RFC-0014 §3.8.
- **FR11.6 [Approved]** The MCP server offers the actions a robot has, except an irreversible one:
  irreversible actions stay off the agent's tools, with no switch (the robot's side: PRD-004
  FR7.3). RFC-0032 §3.3; open question 4 asks the operator to confirm.
- **FR11.7 [Approved]** The MCP server shows an agent a robot's layers (read) and may propose a
  promotion as a record, never make one (FR9.4, FR9.7). RFC-0025 §3.12 (layers in `hello`),
  RFC-0031 §7.1.
- **FR11.8 [New]** Every MCP call that changes something names its client in the event stream and
  the goal-run record, so the operator sees "an agent started this" next to "the operator started
  this". Why: tokens exist (`GET/POST/DELETE /tokens`, `cli.py` token command) but the surface map
  does not say whether the page shows who commanded; this PRD asks that it does.

### FR12: Everything that moves a robot passes the gate

- **FR12.1 [Built]** Every command of ours that reaches a robot passes the gate, so one client at a
  time drives a robot and STOP always gets through. `libs/gate`,
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) decision 1, RFC-0017 (the lease's rules).
- **FR12.2 [Approved]** A goal, a drive and an action all pass it; an action takes the lease or
  uses the caller's. RFC-0032 §2 principle 3 and §3.3.

## Success Criteria

Each criterion is a check that can be run, or the operator's acceptance.

1. **Fit to go in under a minute (J1).** The operator opens a robot (duck, NXT, then Burger) and
   names its readiness verdict and, when not ready, the failing part; the operator accepts it on a
   timed run of each robot.
2. **STOP.** For every robot kind, `POST /robots/{id}/stop` and `POST /stop` return within one
   deadman period with a confirmation or an explicit "not confirmed", with no lock held and with
   a goal running; covered by the contract tests in `apps/mission-control/tests`, and for the
   Burger by RFC-0025 step 10's STOP-latency measurement at the robot.
3. **Simulator first.** A goal started on a real robot with no passing simulator run of the same
   goal is refused, over the page and over MCP; checkable with `mission-control` tests and by the
   MCP server's refusal of a real robot with `MC_MCP_ALLOW_REAL` unset.
4. **No fire from an agent.** A list of the MCP server's tools and its allow-list contains no fire
   action and no route that could fire; after FR8.4 the same list contains no irreversible action.
5. **Layers tab (after RFC-0025 steps 2 and 5b).** For each of the duck, the Burger and the NXT,
   the tab lists the layers the robot has (as open question 2 decides) with provider, plugin and
   version; the duck's `rules@1` and a
   `learned@<sha8>` system are told apart at a glance, and the hand-over shares of a chosen run are
   shown. Checked by a page test per robot and by the operator's acceptance.
6. **No behaviour change from the rename.** After step 2 the duck's challenge-batch verdicts match
   the batch before it (RFC-0025 §6: "verdicts must match the last batch"), and no stored profile
   is read in the old shape.
7. **One driver.** Two clients asking to drive the NXT, one from nxt-web and one from Mission
   Control, get one grant and one refusal naming the holder; after FR8.4 `fire` from nxt-web goes
   through Mission Control and appears in its log. The operator checks the shot at the brick.
8. **Promotion.** The checks are PRD-005's (its criterion 2); here they are run through Mission
   Control: a promotion made with an agent's token is refused, one made with the operator's token
   is recorded, which needs tokens on (open question 6).
9. **An agent's day.** An agent lists the robots, reads a robot's facts and layers, plans and runs
   a goal in the simulator, reads the result and stops it, with every call recorded under its own
   token; the operator reads the record.

## Open questions for the operator

**Decided 2026-11-30:** the operator accepted every recommendation below, and confirmed the
"Confirm" items as written. The recommendations are now this PRD's decisions.

1. **Where do training requests live on the page?** (PRD-005 owns what they are.) Choices: a list
   on the overview page beside goal runs, or a tab on each robot. A request is about a robot kind
   and a task, not about one robot. Recommendation: a list on the overview page, with the promotion
   button on the robot's Layers tab, where the result is visible (FR9.1, FR9.8).
2. **Does the Layers tab show a layer a robot does not have as a row, or leave it out?** RFC-0025
   §3.12's table fills all six layers for the duck, the Burger and the NXT, so the question is
   about a robot with an empty plugin set (FR3.10). Choices: a row marked "none", or no row.
   Recommendation: no row, as FR1.3 and PRD-004 FR8.3 say a page shows only what a robot has; the
   counter-argument is that the layer model is the same for every robot and a gap is information.
3. **Should the page drive a robot by hand?** RFC-0025 step 5a lists "driving by hand from Mission
   Control" for the Burger, but the page never drives today (the drive route is used by the MCP
   server and other clients). Choices: a hold-to-drive control on the robot page, with the lease
   and the deadman visible, or leave hand-driving to the API and the command line. Recommendation:
   a hold-to-drive control for robots with no page of their own, off for the NXT (nxt-web keeps
   it), behind the same lease (FR1.9).
4. **Confirm: no switch for an agent on an irreversible action in MVP 2.** Answered by RFC-0032
   §3.3: irreversible actions stay off the agent tools, and RFC-0014 §3.8 says an agent may not
   fire. The MCP server stays without a switch (FR8.5, FR11.6). Say so if that is wrong.
5. **Should the page show who commanded (operator or which agent) on every goal run?**
   Recommendation: yes (FR11.8); it needs tokens on (question 6).
6. **Are tokens on (`--require-tokens`) for Mission Control in MVP 2?** They are off by default
   (RFC-0014 §3.9). FR9.4, FR11.8, question 5 and PRD-005 FR6.1 depend on the answer.
   Recommendation: yes, because a promotion is made only by the operator's token identity
   (RFC-0031 §7.1).
7. **Confirm the ownership map.** One owner per capability, the others refer:
   - The Layers tab (the view): PRD-002 FR3.
   - Training requests and promotion: PRD-005 FR1 and FR6.
   - Hand-over shares: PRD-003 FR12 per run; PRD-002 FR3.7 for the live or chosen run.
   - The two-system comparison: PRD-005 FR7.5.
   - The robot's facts, actions and record: PRD-004 FR7.
   - Settings, calibration, simulator first, the MCP server: PRD-004 FR1 and FR6; PRD-002 FR4.3
     and FR11.
   - The Learning view: PRD-005 FR7 owns what its pages carry; PRD-003 FR14 owns the view in the
     Observatory (its place, its links to runs).

## Not covered

- I read `docs/process.md`, `docs/surfaces.md`, `docs/architecture.md` (the first 200 lines and the
  layers, pieces and flow sections), ADR-0023 to ADR-0028, RFC-0023 sections 1 to 5, RFC-0025
  §3.12 and §6, RFC-0032 in full, RFC-0014's header and §3.3.3, §3.4.1-3.4.2, §3.7-3.9, RFC-0030's
  header and §6.1-6.5, and RFC-0031's header, §6.1, §6.4, §7 and §10. I did not read the rest of
  RFC-0014 (sites §3.5, goal outcomes §3.4.3-3.4.8, §3.10-3.13), RFC-0017, RFC-0019, RFC-0020,
  RFC-0016, RFC-0001 or RFC-0030's other sections; statuses that depend on them are taken from
  `docs/surfaces.md`.
- Built claims rest on the files named and on their comments and route lists (`api.py`, `web/*.js`,
  `alarms.py`, `goals.py`, `robots.py`, `mcp_server.py`, nxt-web's `web.py` and `config.py`). I
  did not start the app, run a test, or count the MCP tools (the 42 is the surface map's).
- Not checked: that the page offers each goal kind, `share` for several robots, areas' merge and
  split, or the takeover in a UI; the telemetry path to the operator's stack (RFC-0023 D6 to D8);
  the Burger's, the real duck's and the NXT's behaviour on a real robot (none was run here);
  whether `facts` in the run's build identity is built; the exact words on the page.
- No UX spec exists, so layouts, keys and states are not specified here.
- The success criteria's thresholds (one deadman period, the timed readiness check) are this
  draft's, not the RFCs'; none was measured.

## Related Documents

[RFC-0014](../rfc/RFC-0014-mission-control.md), [RFC-0023](../rfc/RFC-0023-the-views.md),
[RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md), [RFC-0032](../rfc/RFC-0032-robot-abilities.md),
[RFC-0031](../rfc/RFC-0031-learning-in-the-lab.md), [RFC-0030](../rfc/RFC-0030-missions.md),
[RFC-0017](../rfc/RFC-0017-robot-access.md),
[ADR-0023](../adr/ADR-0023-the-layer-model.md), [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md),
[ADR-0025](../adr/ADR-0025-three-surfaces.md), [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md),
[the surface map](../surfaces.md), [How we decide and document](../process.md),
[PRD-003](PRD-003-observatory.md), [PRD-004](PRD-004-robot-integration.md),
[PRD-005](PRD-005-training-and-evaluation.md).
