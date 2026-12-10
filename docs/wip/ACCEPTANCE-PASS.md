# Acceptance pass after RFC-0038 step 10

A hands-on pass through Mission Control and the Observatory, robot by robot, before more code
(the operator's ask, 2026-12-09): drive each robot the way the operator would, read the run in the
Observatory, take the pictures, and write down every gap. The operator's word on the list
(2026-12-09): every item is a real gap, to be fixed one at a time, before step 11 and RFC-0040 S4.
D7 (the new inspector) is built last, after every other gap. Its colours, as the operator set
them: a part's dot is a traffic light (green ok, yellow not sure or no data, red not working);
orange marks only the selected part, its leader line and highlights; every other colour comes
from `libs/web/tokens.css`. The bar it is accepted against (the operator, 2026-12-09): the mockup
as it stands, working on the real page: clicking any part (its label, its dot, or its tile in the
strip) updates the part sheet on the right, with everything the mockup shows there, the trace of
angle and target included.

## Milestones (the operator, 2026-12-09)

1. **Milestone 1: the eight open gaps** (N2, N6, N7 b, N12, N13, D1, D4, and N3 with N9's joint
   angles), each marked below when fixed.
2. **Then every fix left for later:** N11 for the duck (record the simulator's full layout in the
   run), the EV3's joint angles, the undiagnosed `test_duck_adapter.py` flake, the guide's
   readiness screenshot after N5, and whatever the milestone-1 reports leave open.
   - Done: the EV3's joint angles reach Mission Control (fb3fc29; an EV3 run carries none until
     the connector reads its gate, RFC-0038 step 11); the readiness screenshot (c33806c).
   - Done since: N11 for the duck (fbcca14: the run records the layout its simulator ran); D1's plan
     from the real navigators (a3c5400, navigator contract 1.12; no live run drew one yet).
   - Open, for the second review (the operator, 2026-12-10: carry them): tests that fail on a
     loaded host and pass alone. `test_duck_adapter.py` answers `robot_offline` (captured; the
     tick thread was idle and the link answered again within milliseconds, so not CPU and not a
     dead thread; c6403bb prints the link's age and the tick stacks next time);
     `test_mcp.py` and `test_duck_real.py` time out on Mission Control for seconds (the same
     signature); `test_observatory/test_server.py` took 1.133 s against 0.75 s at load 13
     (0.24 s alone, three times); `test_prior_sim.py` read a `ticks.jsonl` mid-write once;
     `test_page_gaps.py` "late: refreshRobot" once. The common signature is a process stalled
     for seconds while the host's IO pressure was high (`full avg300` near 10 %); unproven.
3. **Milestone 2: D7**, the Body inspector, with N3's part details and D2 folded in. Built
   (row D7); after it the advisor (Fable) reviewed the whole session's work and its findings
   were fixed (b2091b5..c6403bb, eae0921), N7's residual case documented, not changed.
4. **A second review** that walks every gap again and closes them all.
5. Only then the plan after the gaps: RFC-0038 step 11 and the EV3 pass, step 8, RFC-0040 S4 to
   S6, then an RFC on test tiers and the kinematic engine, then Workshop Phase 0, the navigator's
   bench.
   - The RFC on test tiers (the operator, 2026-12-10, after S4's review): which tier runs where
     (the kinematic engine on every merge, MuJoCo by hand or nightly under the simulator lock,
     the real robot by hand); whether the kinematic engine (today the NXT's only, nxt-web
     `world.py`) becomes an engine any differential-drive profile can run; and its use as the
     navigator bench's fast tier and as a reference model of motion (kinematics against MuJoCo
     against the floor). Written, not built.
   - Superseded 2026-12-10/11: steps 11, 8, S4 and S6 are on main (RFC-0038 Built). The
     operator dropped the kinematic engine; the LEGO robots are simulated in MuJoCo only
     (ADR-0039, ba5c76ae). The EV3 door-gap failure got the capture-time pose fix (gap points 37
     to 26 on the frozen corpus; the drift points remain; the door-gap evidence rule is not
     decided; docs/wip/EV3-NOPATH.md). The order now: an inventory of every robot default, each
     value from research (datasheet, physics) or a measuring protocol, none chosen; then
     RFC-0044 on test tiers, MuJoCo only, with the rule that a closed-loop flake becomes a
     replay test; then Workshop Phase 0, the navigator's bench, the MC Body inspector.
   - From now on an agent stops after its plan; the plan is read, and the operator sees it,
     before anything is built (S4 was built on a plan nobody had read).
   - Step 11 holds (the operator, 2026-12-10): ev3-base's joint names, motor ports, power and
     speed (the D7 sheet's "not sent yet"), its guardrails (N5: what the gate enforces, the
     lease, the 0.6 s deadman, the 15 cm stop, an always-accepted STOP), and the connector
     reading its gate; and a profile each for ev3-track3r and ev3-spike3r, which have a URDF and
     meshes but no profile (factsheet, kind and `body.drive`, motors, sensors, guardrails).

## Setup (the same for every robot)

- Code: a detached worktree at `5ce0a0e` (`/work/robotics-lab/accept`), meshes copied in.
- A scratch installation, host file and data folder under `/work/robotics-lab-acceptance/<robot>/`;
  nothing of the operator's (`~/.config/robotics-lab`, `/work/robotics-lab/state`, ports 8060 and
  8070) is read or written.
- Ports: Mission Control 8160, the Observatory 8170 (8171 for the duck), nxt-web 8164, the LEGO gate
  8165, `lab-nav-server` 8166.
- The pictures: `shoot_mc.py` (every tab, the body with x-ray and the inspector on a part, desktop
  dark and phone light), `goal_mc.py` (a goal typed into the home page), `shoot_obs.py` (the catalog,
  then Top, Iso and Chase at several times). The scripts and pictures are in
  `/work/robotics-lab-acceptance/`.

## The NXT (MuJoCo), 2026-12-09

What ran: `simhost reset` with an `nxt-mujoco-sim` host file; the runner (`labrunner.navapi`) for
`nxt-shooterbot`; Mission Control with one robot file (`nxt-mj-1`); the Observatory on the scratch
data folder.

| Run | How | Goal | End |
| --- | --- | --- | --- |
| goal run #1 | the home page, Run now | (1.0, 2.3) | refused before moving (N1) |
| `mc101-20261209-134606` | Mission Control's navigator client, `map_mode: scene` | (0, 2.3) to (1.0, 2.3) | reached in 11.7 s; truth 0.12 m from the goal |
| `mc102-20261209-134802` | the same | (2.5, -1.0) | refused, "no path on the map" (the point is in furniture: fair) |
| `mc103-20261209-134809` | the same | (0.9, 2.2) to (2.0, 0.5) | drove 22 s, then ended "refused, no path on the map" (N7) |

### What works on the NXT

- The robot page: every tab renders, desktop and phone, no page error and no console error (`[]` in
  both `*-errors.json`). The body is the LDraw NXT, solid and x-ray; the inspector lists the six
  parts and marks the one chosen; on a phone it sits under STOP and STOP ALL as the U21 test says.
- The free-box refusal (D19) reaches the page as a refused goal run with the runner's whole reason:
  what it would plan on, the stairs, that the NXT senses no drops, and what to name instead.
- A scene-mode goal through the door gap: the plan goes round the wall, the truth never enters the
  stairs, the runner's `truth_copy` pairs 115 of 115 ticks, and the Observatory shows belief, truth,
  the plan, the scene map and the obstacle memory; the Chase view draws the NXT's own mesh driving.

### Gaps on the NXT

| # | Where | What | Seen in |
| --- | --- | --- | --- |
| N1 | Mission Control, Goal panel | **Fixed** in 267f988 and 9e066c0: a run takes `map_mode` (`live`, `scene`, `prior`) and a stored map, the Goal panel offers the Map choice, and an NXT goal through `POST /goal-runs` in scene mode reached; not covered: a stored map end to end against the runner, the MCP tools. **Blocker.** The page cannot name a map or `map_mode`, so every NXT goal falls to the free box and is refused (D19). No NXT goal can be run from Mission Control at all. S3's "Not covered" names the same gap (no step owns "a run names a map"). | `goal1/g12.png` |
| N2 | Robot page, Overview: Facts and Parts | **Fixed** in 42b56db: nxt-web reports its simulator engine; Facts say `simulated true`, `engine` mujoco or kinematic (a plain `--fake` still says fake); Parts name both engines. The MuJoCo engine checked with a stubbed status only. The MuJoCo robot is described as the kinematic one: Parts says "the connector, run with --sim: the kinematic world", Facts says `name fake` and `fake true`. | `mc/desktop-dark-01-overview.png` |
| N3 | Robot page, Body | **Inspector part done with D7.** **Angles fixed** in fb3390e: the NXT reports the left, right and shooter motors' angles (its tachos; the gear to the sprocket is not measured); the idlers have no encoder and read "not measured". **The inspector part goes with D7.** Every joint's angle is "-" (the tracks, idlers and shooter report none), and choosing a part in the inspector shows only its name: no data about the part (what it is, its mesh, its joint, its limits). | `mc/desktop-dark-02c-body-inspector-6-parts.png` |
| N4 | Robot page, Calibration | **Fixed** in c631b04: the page says why from the navigator's own hello (the contract it speaks, or "lists no calibration procedure for this robot"); checked with stub navigators, not the real NXT navigator. "this robot's navigator does not drive it (contract 1.3 or later does)" on a navigator that speaks 1.11; the real reason is that the core's server has no calibration calls. | `mc/desktop-dark-05-calibration.png` |
| N5 | Robot page, header and Readiness | **EV3 open, for step 11**: its profile declares no guardrails, so it reads "check first". **Fixed** in f96fc04: no limit of its own is a declared state when the robot declares what it can enforce (`capabilities.guardrails`); it moves the duck's idle baseline to ready too. "check first" for good: the guardrail row warns "none declared" for the NXT, which declares none. | `mc/desktop-dark-01-overview.png` |
| N6 | Home page, robot card and Map | **Fixed** in 0370303: the card says why there is no pose ("none, no localisation"), shows the navigator's belief while a goal runs; the map shows the scene or stored map the robot was offered (`GET /robots/{id}/given-map`, the runner's new `scene.map`). Tested with the fake adapter and a stubbed `scene.map`, not a live NXT. The card says `pose -` and the map is empty for the NXT while it stands in the simulator (it has no live map; the scene map the runner builds is not shown). | `mc/desktop-dark-00-home.png` |
| N7 | The navigator, a longer goal | From the bedroom to (2.0, 0.5): the NXT drove 22 s into the hall, the ultrasonic's 30-degree cone put obstacle memory across the hall (orange points at x 0.6), the plan was blocked, and the goal ended **refused** after it had moved. Two things: the memory closes a passage the scene map says is open, and "refused" is the word for a goal that never started. **(a) Fixed in cb702ae** (cause: the cone's off-axis echo of the cabinet and the wall end, put on the beam's axis, in the door gap; the map now explains such an echo, RFC-0038's N7 note). **(b) Decided by the operator 2026-12-09: wording only.** The contract keeps `refused` ("would not start or go on"); Mission Control and the Observatory will say "stopped after N s: no path on the map" from the time the refusal carries. No version change, the duck untouched. **Fixed**: Mission Control in eed1752 (badge "stopped", the run's own reason), the Observatory in 2056a29 and bb83762 (the run page: "stopped after N s: (the recorded reason)"; the run list, which holds no reasons: "stopped after N s: refused"). | `obs103/desktop-top-02-t020.9.png` |
| N8 | Observatory, catalog and run header | **Fixed** in bba3093: the runner ends the official run with the goal's state (reached, refused, failed, timeout, stalled, cancelled); outcome stays the evaluator's; the truth's distance is not shown yet. The run that reached its goal shows verdict "ended", outcome none; the runner's `runner.json` says `state: reached`. | `obs101b/desktop-00-catalog.png` |
| N9 | Observatory, Body section | **Top view fixed** in 2ef0099: a ring of the footprint and a heading wedge for any robot with a radius (the duck too). **Body streams fixed** in fb3390e: the NXT's runs declare `joint_left`, `joint_right`, `joint_shooter` (seen in three kinematic simulator runs; the Observatory's Body page itself not opened). The Body section has no streams for the NXT, and Top view draws no footprint: in Top the robot is a dot (belief) and a dot (truth). The "small robot" (footprint and heading on the map) shows only in Chase, as the mesh. | `obs101b/desktop-top-01-t005.8.png` |
| N10 | Observatory, streams | **Fixed** in 09a560c: a run with range frames and no raw depth frame lists `sensors.range` first under Senses and only the streams it has; its Moment shows a Range block; the duck unchanged. Not built: a range viewer. `sensors.range` (the ultrasonic, the NXT's only sense) is filed under "Other values", while Senses lists six depth streams the NXT does not have, all missing. The Moment panel has a "Depth frame" block for it. | `obs101/desktop-top-02-t005.8.png` |
| N11 | Observatory, Clearance | **Duck fixed** in fbcca14 and f9e34a2 (the layout read when each goal starts); a robot not registered here is unknown (b2091b5). **Fixed for the NXT** in 0bad112: a robot with no simulator of its own reads the recorded scene file's boxes (less what passes over its head); the sentence is no longer garbled. **Open for the duck:** its own simulator's layout has free bodies the scene file lacks, so it still needs `--layout`; reading the scene file for it too is a few lines and a decision on the missing spheres. **Decided by the operator 2026-12-09: left for later**; when the duck's turn comes, size recording its simulator's full layout in the run, so the Observatory reads it with no layout named by hand. "Clearance not available: 'apartment' is a 'apartment' scene, not one the runner built: name the simulator's layout": the sentence is garbled, and clearance, nearest obstacle and tightest point are never available for an NXT run. | `obs101b/desktop-top-01-t005.8.png` |
| N12 | Observatory, a fresh data folder | **Fixed** in 6f53947: the runner writes the repository's scene into the data folder when it is absent, never replacing a copy (`runfile.scenefile.provide`); tested with stubs, no live simulator run. The first run on a new data folder has no scene drawn ("no layout") until `observatory scene apartment` is run by hand; the runner does not copy it. | `obs101/desktop-00-catalog.png` |
| N13 | Mission Control, Settings | **Fixed** in d20e19e: the message names the key and gives an example of what to add. With the scratch installation, versions cannot be saved (`robots.nxt-shooterbot.profile` not set). The page says so clearly; noted only because a new installation hits it. | `mc/desktop-dark-04-settings.png` |

### Not covered on the NXT

- A prior map (a floor-plan file) goal: nothing in Mission Control can name one (N1), and the
  runner path is proved by step 10's e2e; not repeated here.
- The kinematic engine; only MuJoCo ran.
- Failure paths through Mission Control (a stuck robot, a lease taken away, STOP during a goal),
  because no goal can be started from the page (N1).
- The real brick.
- The Observatory's phone layout was shot (`obs*/phone-*`) but not read closely.

## The duck (Pollen's simulator), 2026-12-09

What ran, under the simulator lock for the whole pass: `simhost reset` (the operator's host file,
read only), `labrunner.gate` on a scratch socket, the runner on 8166, Mission Control on 8160 with
the robot file `sim_duck.py` uses, the Observatory on 8171. The lock was free again afterwards and
the journal had no `pam_unix(sudo:auth)` line.

| Run | How | Goal | End |
| --- | --- | --- | --- |
| goal run #1, `mc1-20261209-135224` | the home page, Run now | (1.0, 0.3) from the dock | reached in 23.8 s, 0.10 m left |

### What works on the duck

- A goal typed into the page runs end to end: the lease goes to `lab-nav-server`, the card shows the
  navigator's decisions as it walks ("floor about to be walked on was never seen: look first", "a
  suspected drop near the way: looked at it with the head and saw floor"), Cancel run is offered,
  and the run ends reached.
- The robot page: the live map, the pose, every joint's angle, and the inspector pairs each link
  with its joint and angle. No page or console error.
- The Observatory: objects (shelf, cabinet, office chair) with labels, the head's field of view, the
  sightings, the plan, belief and truth 0.015 m apart at 16.5 s, and the duck's mesh walking in
  Chase.

### Gaps on the duck (N8, N9 and N11 above hold for the duck too)

| # | Where | What | Seen in |
| --- | --- | --- | --- |
| D1 | Mission Control, home map | **Done** with a3c5400 (the navigators report their plan, contract 1.12) and 694c9ba (no stale plan between legs); no live run has drawn a real plan yet. **Fixed** in bfcad3f: the map draws the robot with no site chosen, the run's goal point, and its plan (`progress.plan`, additive). **Open:** the duck's and the NXT's navigators report no plan, so only the robot and the goal are drawn for them (a navcore change). During a goal the map draws neither the robot, the goal point nor the plan: only the grid. The card's pose is the only sign of where the duck is. | `duck/shots/goal1/g01.png` |
| D2 | Robot page, Body inspector | **Fixed with D7**: the part sheet shows limits, meshes, chain, hardware, velocity, current, the duck's hottest motor; per-joint temperature is "not sent yet". A chosen part shows its joint and angle and nothing else (no limits, no mesh name, no mass, no temperature or load though the duck reports motor temperatures). | `duck/shots/mc/desktop-dark-02c-body-inspector-15-parts.png` |
| D3 | Robot page, Facts | **Fixed** in a2942c7: a count and the slot names, the paths in a list opened on demand; checked with 15 synthetic slots. The Behaviours row lists every policy file path in full, wrapping across fifteen lines. | `duck/shots/mc/desktop-dark-01-overview.png` |
| D4 | A fresh worktree | **Fixed** in 1e5b0e8: `make robots` builds the duck's meshes with no Pollen checkout (it falls back to `robots-duck`); seen in a fresh worktree (38 meshes in 5.8 s); the fallback's own fetch and install not run. The duck's 38 meshes are not in a new worktree, and the body says "not built on this machine (make robots)"; copying `robots/duck/meshes` fixed it. | first `desktop-dark-02-body.png` |
| D5 | Robot page, Body (and every 3D view's Iso) | **Fixed** in 5136ee5: the Body view opens from a front three-quarter (`front3q`), Front ¾ is its first preset. The default view looks at the robot's back: `libs/web/stage/camera.js` puts Iso at `[-5.5, -7.5, 6.5]`, behind and left of a robot that faces +x. The operator wants the front by default; the Front preset (`[1, 0, 0]`) is right. Fix: a front three-quarter default. | `duck/shots/mc/desktop-dark-02-body.png` |
| D6 | Mission Control, start | **Reconnect fixed** in e296d8b: after the gate comes back a client's next command is the gate's `no_lease`, not an internal error (the advisor's review found the ledger claimed it untested). **Fixed** in 5d5ca85: the robot starts offline with the reason and comes online when the socket appears; a lease held on the old connection is lost on reconnect, as with the real duck. With a duck robot file whose gate socket is missing, `mission-control serve` exits (`FileNotFoundError` in `duck.py` `_open`) instead of starting with that robot offline. | `front-mc` log, 2026-12-09 |
| D7 | Robot page, Body inspector | **Built**, 97e6fef..eae0921: labels, leader lines, dots, hover ghost, pin by label, dot or tile, the part sheet with limits and the angle and target trace, the legend; with the operator's review: Part sheet and Joints tabs, the column as tall as the left, parts named by robot kind (tracks, idlers, motors), `--status-unsure` yellow, every mockup difference but the trace's clock axis. Not tried on a live robot or the EV3. The inspector is a plain table. The operator's idea (mockup: <https://claude.ai/artifact/J6vLEQZqCJDvvNJAB48o1o>): hover highlights the part on the model, labels with leader lines give an overview, a pinned part sheet shows live values against its limits, a trace, its chain and hardware, and what is not sent yet. | the operator, 2026-12-09 |

## The second review, 2026-12-10

Two walks on main at `1a196cc` (the NXT and the duck, then the missing items and the EV3 base on
MuJoCo; evidence under `/work/robotics-lab-acceptance2/`).

- **Closed by evidence:** N2, N3, N5 (NXT), N6, N7 a (one run), N7 b (both apps: a duck goal
  "stopped after 34.3 s: no path on the map"), N8, N10, N12, N13, D1 (the NXT's plan is delivered
  and drawn, 30 points down to 4), D3, D4, D5, D6 (live on the duck: the old session gets
  `no_lease`, a fresh lock works), D7 (the operator's bar, on the NXT).
- **Partly:** N1 (an NXT goal with no start pose is refused; the box is further down the panel),
  N4 (no calibration procedure for the NXT; the button says why), N9 (the duck's ring is about
  6 px), N11 (the NXT's tightest point names no obstacle).
- The duck's two stalled goals did not reproduce from the page; both targets are tight but
  reachable.

| # | Where | What | Seen in |
| --- | --- | --- | --- |
| N14 | Robot page, header and Readiness | While its own goal run holds the lease the duck reads "check first" (the "Nobody holds it" row warns). The operator: a robot busy with its own goal reads busy, not a warning. | `duck/shots/item2/` |
| N15 | Observatory, Decided | `votes [object Object]` for every `area_type` decision. | `duck/shots/item6/desktop-tab-Decided.txt` |
| N16 | Robot page, Overview (EV3 on MuJoCo) | Facts say "link local · ev3dev, on the brick · fake false" for a simulation; readiness calls the link "local" unknown. | `ev3/shots/mc/` |
| N17 | Robot page, Calibration (EV3) | The page asks for `/calibration` and logs a 404 in the console. | `ev3/shots/mc/` |
| N18 | Mission Control and the Observatory | One run's stop reads three different N (34.3, 33.9 and 33.4 s). | `duck/shots/item3b*/` |
| N19 | Observatory, Top and Chase | Scene labels overlap; N9's ring is about 6 px for the duck; the phone header is cut off. | `duck/shots/item6/` |
| N20 | Robot page, Body (NXT) | A continuous joint reads unwrapped: "+316.498 rad · +18134°". | `nxt/shots/` (first walk) |
| N21 | Robot page, Body (EV3) | The wheels read as idlers ("Motors 0 · idlers 2"): its profile names no motors. RFC-0038 step 11. | `ev3/shots/body/` |
| N22 | Tests on a loaded host | Six tests failed only under load. Four fixed (05ca18e, 708c709, 29f6b10 with 745ca91, and the two-thread tick without WAL); the `test_mcp` and `test_duck_real` timeouts not reproduced; a stalled store write still holds readers (one connection). Later the same day: `test_page.py` failed 4 times with its temp folder on disk and passed on tmpfs (the gaps-obs gates); `test_body_duck_page` timed out once in CI on 9df36cb (a 15 s screenshot of the hovered Body view), passed on 0eec048's CI and 5 of 5 times here, also with Chromium's CPU slowed 4 and 8 times: cause not found, not retried or relaxed. | the flaky-tests report |
