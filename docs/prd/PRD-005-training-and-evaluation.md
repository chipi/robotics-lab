# PRD-005: training and evaluation, making a plugin, evaluating it, adopting it

**Status:** Accepted by the operator on 2026-12-08 ("Accept PRDs");
drafted 2026-11-30; its open questions decided by the operator the same day.

- **Authors**: drafted by an agent for Marko Dragoljevic
- **Surfaces**: the command line, Mission Control (requests, promotion), the Observatory (the
  Learning view); see [the surface map](../surfaces.md)
- **Related RFCs**: [RFC-0031](../rfc/RFC-0031-learning-in-the-lab.md) (learning in the lab,
  Accepted), [RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md) (section 3.7 the local-controller seam,
  section 3.12 the layers), [RFC-0023](../rfc/RFC-0023-the-views.md) (the views),
  [RFC-0030](../rfc/RFC-0030-missions.md) (Proposed; approval modes),
  [RFC-0032](../rfc/RFC-0032-robot-abilities.md)
  (the same approval shape for any artefact a robot runs)
- **Related ADRs**: [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (the learning lifecycle),
  [ADR-0023](../adr/ADR-0023-the-layer-model.md) (the layer model),
  [ADR-0025](../adr/ADR-0025-three-surfaces.md) (three surfaces),
  [ADR-0024](../adr/ADR-0024-who-can-stop-or-act.md) (who can stop or act)
- **Related guides**: [the training guide](../training/index.md)
- **Outside this repository**: microduck-nav `docs/BAR.md` (the recipe-bar harness), robotics-evals
  `docs/R5-PREREGISTRATION.md` (the pre-registered evaluation)

## Summary

The lab makes a learned local controller for a robot, and has to decide whether to let that robot
run it. Today a person does every step with a terminal and messages: choose training scenarios, ask
the homelab for a GPU window, train, copy the files back, test them in the training scenes, run the
lab's evaluation against the rules, read a comparison, and edit a profile. The records of one model
(its training, its tests, its evaluation, its use) are joined from memory. This PRD says what the
operator and an agent must be able to do and see across that loop, and which of the three surfaces
holds each part. It keeps the rules that do not move: the operator promotes, the DGX is the
homelab's, a learned controller never has the last word, and a model is its checksums.

## Background & Context

- **The method moves, the model does not.** ADR-0028 decision 1: for a learned local controller,
  "train in simulation on the robot's own body and sensor, test it in its training scenes with the
  recipe-bar harness, evaluator it in the lab against the rules with the evaluation harness, then plug
  it
  into the layer". A model is trained on one body and one sensor and is bound to that robot and
  layer (ADR-0028 decision 3). In MVP 2 only the duck has a learned plugin of ours
  (RFC-0025 section 3.12).
- **Three things do three jobs.** The trainer (microduck-nav, on the DGX) makes a checkpoint. The
  recipe-bar harness (microduck-nav `docs/BAR.md`) measures a checkpoint in its training scenes,
  paired scene by scene, with no lab simulator and no navigator in the loop. The lab's evaluation
  (robotics-evals, built on eval-harness 0.8.1, plus `lab-challenge` and `lab-scenarios` here) runs
  the plugin in the real navigator on frozen scenario sets and compares it with the rules. Only the
  third can promote.
- **Two systems that differ in one layer.** ADR-0023 decision 6: a system is a robot and its
  layers' plugins, and the rules against a learned controller on the duck is "the comparison the
  platform is built for" (RFC-0025 section 3.12): same sensing, localisation, planning, safety and
  locomotion, one local controller changed.
- **What the operator asked for** (RFC-0031, 2026-11-26): "a learning interface, how we can drive
  this learning and somehow integrate with the results".
- **Where it stands.** RFC-0031 is Accepted and says "Nothing here is built yet". The pieces below
  marked Built are the ones this PRD found in code or in the sibling projects. No Mission Control
  training code, no `libs/learning` and no Learning view exist (searched 2026-11-30:
  `libs/learning` absent; no "training" or "learn" in
  `apps/mission-control/src/mission_control/*.py`;
  no learning module in `apps/observatory/web/shell/`).

## Goals

1. **One place per fact.** For any model, the operator can see what trained it, how it scored, and
   which robot runs it, without joining three records by hand.
2. **Evaluation by pre-registered evidence.** A model reaches a robot only through the rule fixed
   before its result was read, on frozen scenarios the training never saw; the training reward and
   the harness are not the verdict.
3. **The boundary holds.** Nothing in the platform logs in to the DGX, stops the trainer, or lets an
   agent change what a robot runs.
4. **One comparison shape for every robot.** The rules against a learned controller today, a
   second plugin on the Burger or the NXT tomorrow: two systems differing in one named layer, shown
   the same way.
5. **Cheap to run again.** What has been done by hand twice becomes a record or a command; what has
   not stays by hand (RFC-0031 section 2's principle).

## Non-Goals

- Training on a real robot or from real-home data; the sim-to-real work (R8) and its safety review
  (RFC-0031 section 13; ADR-0028 decision 6).
- Moving a trained model to another robot (ADR-0028, alternatives). The pipeline moves.
- Retraining Pollen's walker, which would invalidate every trained controller; it counts as a
  learned plugin provided by the robot (RFC-0025 section 3.12, answer 7), not a model to promote.
- A third app (a Lab Bench), MLflow or any adopted model registry (ADR-0028 decision 7). RFC-0031
  section 8 lists when to split.
- Automatic promotion by a metric (ADR-0028, alternatives).
- Running the DGX, its swaps, its windows or its nightly: the homelab's.
- A STOP control for a training request (RFC-0031 section 7.4).
- A new general experiment tracker. TensorBoard keeps the raw curves.
- Evaluation runs on a real robot. An evaluation is a simulator job (RFC-0031 section 7.5).

## Personas

- **The operator** (one person, owner of the lab): asks for training, gives each GPU window, reads
  comparisons, promotes or does not, and reverts. Wants one place that says what a robot runs and
  why.
- **An AI agent over MCP** (the building agent and the reviewing advisor): prepares specs and
  evaluations, reads the records, may propose a promotion as a record the operator reads, and never
  makes one (RFC-0031 section 7.1; ADR-0028 decision 5).
- **A second person, later.** RFC-0031 section 11, Q5 names a second reviewer's note "when there is
  a second person". Not a user of this PRD today.

The homelab session (an agent that owns the DGX) is a counterparty, not a user of these surfaces.

## User Stories

- As the operator, I ask for a training run, see it in a list of its own with its state, and see
  when the window ends, in Mission Control.
- As the operator, I open the Learning view, pick a training run and see its headline curves and
  whether its curves, replay and ONNX shape agree.
- As the operator, I open a model and see the chain: the pool it trained on, the training run, the
  checkpoint, the replay runs, the comparison with its interval and collision count, and where it is
  promoted.
- As the operator, I see two systems side by side with the one layer that differs named, and the
  paired result.
- As the operator, I promote a model to a robot, with the comparison on the screen, or I decline;
  later I revert to `rules@1` by making an earlier profile version current.
- As the operator, I open a robot's Layers tab and see that its local control is `learned@c9d682d4`,
  and follow it to the model's page.
- As the building agent, I freeze a scenario set, mine failures into a pool, run an evaluation batch
  under the simulator lock and read the comparison, from the command line.
- As the building agent, I list training requests and models and read a model's record as JSON, and
  I propose a promotion that the operator reads.
- As the reviewing agent, I check a claim ("it is better") against the comparison, its interval, its
  collision count and the frozen set it names.

## Functional Requirements

Each requirement names its status and its surface. Statuses: [Built] exists in code or data today
(file cited); [Approved] an accepted RFC or ADR decides it (cited, with the RFC-0025 step that
builds it if any); [Proposed] is in a Proposed RFC; [New] this PRD proposes it, with a reason.
Surfaces: CLI (the command line), MC (Mission Control), OBS (the Observatory).

### FR1: Training requests

- **FR1.1** [Built] CLI. A preflight checks a request before a window is asked for (clean and
  pushed commit, lock, walker SHA-256, `--agent.save-interval`, logger, runtime syntax, window) and
  prints the request block:
  `.claude/skills/dgx-training-run/scripts/preflight.py`.
- **FR1.2** [Approved] CLI, MC. A train spec is a validated document (project and full commit,
  task, environments, trainer arguments, maximum runtime, pool manifest hash, walker SHA-256,
  GPU-hours ceiling), with the preflight's checks as rules. RFC-0031 section 6.1; step 2 of its
  section 10.2 (`libs/learning`). It is not a goal kind.
- **FR1.3** [Approved] MC. A request form and a list of training requests of their own, with their
  own states, `stopped_with_checkpoint` distinct from `failed`; the operator sets the states by
  hand from the homelab's messages until a machine interface exists. RFC-0031 sections 6.1 and 6.4,
  step 5 of section 10.2; question 6 decides the read-only slice first and the adapter after MVP 2.
- **FR1.4** [Approved] MC. A request whose window overlaps the nightly, or whose
  `start + max_runtime + swap_back` passes 23:20Z, is refused by validation before anything is sent.
  RFC-0031 section 7.5.
- **FR1.5** [Approved] MC. No STOP control on a training request, and STOP and STOP ALL do not reach
  the trainer; the homelab's `timeout` is the bound. RFC-0031 section 7.4. Why it is a requirement:
  a control that does nothing reads as one that works.
- **FR1.6** [Approved] MC. The operator gives each window and each swap is announced; after three
  windows without a manual correction, a training plan may be approved once with a GPU-hours budget.
  RFC-0031 section 11, Q4 (decided A, then B). The budget plan uses RFC-0030's approval modes, which
  are Proposed; the budget half waits on them.
- **FR1.7** [Approved] CLI. The record of the manual runs (smoke, M1, M2a, M2b) is kept by hand
  before any code: commit, seed, pool, walker SHA-256, window, swap-back. RFC-0031 sections 10.1 and
  10.2 step 1. Today the training guide holds the smoke test and M1
  (`docs/training/running-and-results.md:8`).

### FR2: The DGX boundary

- **FR2.1** [Approved] all. Nothing in the platform logs in to the DGX, runs docker there, runs the
  swap script, edits the stack's `.env` or touches the production socket; the platform sends a
  commit, a task, arguments and a window and waits. ADR-0028 decision 8; RFC-0031 section 7.5. It
  holds today because no such code exists.
- **FR2.2** [Approved] CLI, OBS. Training artefacts come back by hand and are imported as files into
  a `training/` folder beside the runs, by an import command with M1's folder as its fixture. The
  folder's contents are RFC-0031 section 6.2's (step 2 of section 10.2).
- **FR2.3** [Approved] MC. A trainer adapter (request, status, stop after save, fetch) is a later,
  separate piece, not built before the homelab offers a machine interface. RFC-0031 sections 6.2 and
  11 Q6 (B for the adapter).

### FR3: The recipe-bar harness, in the training scenes

- **FR3.1** [Built] CLI. A command runs a checkpoint, or a zero residual, over many paired episodes
  of a training task under chosen deployment conditions and compares two arms, refusing arms whose
  scenes are not the same: `bar run`, `bar compare` in
  `/work/microduck-nav/src/microduck_nav/bar.py`; described in `/work/microduck-nav/docs/BAR.md`.
- **FR3.2** [Built] CLI. A committed plan runs on the DGX as a stack entry, every checkpoint named
  by path and SHA-256 and checked before the first arm, a rerun skipping finished arms, each arm in
  its own process: `bar-batch` and `/work/microduck-nav/plans/bar/step2.json`. The GPU path has
  run: 27 arms on the DGX on 2026-11-30 (microduck-nav `d4e812d` and `0d65b35`), results in
  `/work/microduck-nav-runs/bar/step2-rerun/` (its `STATUS`: "copy matches: 27").
- **FR3.3** [Built] CLI. The harness's measure and its comparisons are pre-registered before any
  counted run: `/work/robotics-evals/docs/R5-PREREGISTRATION.md`, section 13.
- **FR3.4** [Approved] all. A harness result is evidence about the policy in its training scenes. It
  is never the promotion evidence, which is the lab's evaluation (FR4). ADR-0028 decision 1;
  RFC-0025 section 3.12. BAR.md says why: no lab simulator and no navigator is involved.
- **FR3.5** [New] OBS. A training run page shows the recipe-bar result files imported for that run
  (arms, outcome counts, the discordant pairs), labelled as training-scene evidence. Why: the
  method's
  second step has no place on any page, and the model page would otherwise jump from curves to the
  lab.

### FR4: The lab's evaluation against the rules

- **FR4.1** [Built] CLI. Freeze a set of challenge scenarios as one JSON each plus a manifest; turn
  failed runs into training scenarios; write a training pool excluding evaluation sets by manifest:
  `lab-scenarios export`, `mine`, `pool` in `libs/runner/src/outpost_runner/scenarios.py`.
- **FR4.2** [Built] CLI. Run a challenge N times on its generated scenes, evaluated by truth, each run
  an Observatory run with its build identity; a real-robot host refuses a learned controller:
  `lab-challenge` in `libs/runner/src/outpost_runner/challenge.py`.
- **FR4.3** [Built] CLI. Frozen sets and the rule's goals exist in the evaluation project:
  `/work/robotics-evals/data/datasets/avoidance_v1.json`, `avoidance_v2.json`, `avoidance_val.json`,
  and `/work/robotics-evals/data/goals/r5_avoidance_v2.yaml` and `r5_avoidance_v1_safety.yaml`. A
  set
  is frozen when its file hashes are in the dataset; a change is a new id (RFC-0031 section 7.2).
- **FR4.4** [Built] CLI. An evaluation batch runs the arms on the same items with the same settings
  from a clean tree, differing in the local controller only, scored by
  `.claude/skills/challenge-batch/scripts/batch_scores.py`. A run without a build identity is not
  imported: decided in robotics-evals (R5-PREREGISTRATION section 3), a rule in a document, not
  code.
- **FR4.5** Decided in robotics-evals (R5-PREREGISTRATION section 4), a rule in a document, not
  code. CLI. A checkpoint is chosen on a separate validation set only, by a rule written before the
  first validation run, never on the sets that decide.
- **FR4.6** [Approved] CLI, MC, OBS. The promotion rule, decided by the operator on 2026-11-26:
  primary `success` on the harder set (`avoidance_v2`), the learned arm must beat the rules; safety
  on `avoidance_v1` with no regression (30 of 30 scenarios, 0 collisions); at least 10 scenarios per
  arm; the comparison is `evh comparison-show` with its interval and collision count; the training
  reward is not consulted. RFC-0031 sections 7.2 and 11 Q5; ADR-0028 decision 5. Where the two ever
  differ, R5-PREREGISTRATION governs (it also says a null is "not shown", not "equal").
- **FR4.7** [Approved] CLI. An eval spec is a document the skill fills (frozen set by manifest hash,
  arms with model files and checksums, seeds, sensor setting, primary metric); Mission Control does
  not run the batch. RFC-0031 sections 6.1 and 11 Q3 (decided C: by hand now; a runner process with
  an API later, after three hand runs).
- **FR4.8** [Approved] CLI. An evaluation runs under the simulator lock and never on a real robot;
  `robotics-evals`' data folder changes only through `evh`. RFC-0031 section 7.5.
- **FR4.9** [Approved] OBS. The eval result enters the Observatory as an imported summary file (the
  `evh comparison-show` output with the evh run ids and the `robotics-evals` commit); the
  Observatory
  reads the summary, not the ledger, and writes nothing to `robotics-evals`. RFC-0031 section 6.2;
  step 4 of section 10.2.
- **FR4.10** [Approved] CLI. Failure mining as a command closes the loop; as a button, later.
  RFC-0031 section 10.2 step 6. The command exists (FR4.1).

### FR5: Selection and identity of a model

- **FR5.1** [Built] CLI. A model is named by the SHA-256 of its files; the first eight characters
  are the `ctrl@learned@<sha8>` of every run's build identity:
  `libs/runfile/src/runfile/build.py`, `robots/duck/src/duck_lab/plugins/learned.py`.
- **FR5.2** CLI. [Built] A failing model brakes: a non-finite input or output, or an exception in
  the model, gives the brake (`robots/duck/src/duck_lab/plugins/learned.py`, its docstring and
  `brake_action`). [Approved] The failure is an anomaly, and the rules and the navigator's guards
  stay around the model (ADR-0028 decision 4; RFC-0025 section 3.7). Unverified: ADR-0028's "Built"
  section lists the anomaly as built, but I found no anomaly raised in `learned.py`.
- **FR5.3** [Built] CLI. A model with no embedded declaration loads when its sidecar supplies the
  rate and limits, and is refused with none: `model_spec` in `learned.py`.
- **FR5.4** [Approved] CLI, MC. A learned plugin declares its robot (profile id, variant), layer,
  sensor layout and training run; a model that declares another robot or layer is refused, before a
  goal start. RFC-0025 section 3.12; RFC-0025 step 3 builds the check. ADR-0028 decision 3.
- **FR5.5** [Approved] OBS. A model record is derived, not stored: id, code, pool, training run,
  body (robot kind, walker SHA-256, observation layout, policy step, lateral limit), sidecar, replay
  runs, eval results, promotions. RFC-0031 section 6.3; step 4 of section 10.2.
- **FR5.6** [Approved] OBS. Replay and eval runs join to a model by the build identity without its
  seed tail, so a model page lists its runs. RFC-0031 section 6.6 (the run index's change is its
  design). Whether the index can gain it without a rebuild rule is not verified (RFC-0031
  section 13).
- **FR5.7** [Approved] all. The build identity names every layer's plugin, so a system is that list
  and two systems differ in a named layer. RFC-0025 section 3.12 ("it gains the remaining layers'
  plugins and versions"); no step is named for this part. Today it names `ctrl@` and `walker@` only
  (`libs/runfile/src/runfile/build.py`).

### FR6: Promotion, the operator's

- **FR6.1** [Approved] MC. A promotion is a Mission Control record: model SHA-256, robot, profile
  version, token identity, comparison shown. Only the operator's named token identity can make one,
  and tokens are on for it (PRD-002 open question 6). RFC-0031 section 7.1; ADR-0028 decision 5;
  step 5 of section 10.2.
- **FR6.2** [Approved] MC. Promotion refuses a robot whose profile or walker disagrees with the
  model record's body. RFC-0031 sections 6.3 and 7.1; ADR-0028 consequences.
- **FR6.3** [Approved] MC, MCP. An agent may propose a promotion, as a record the operator reads,
  and cannot perform one; a version switch through the MCP that changes the local controller is
  refused. RFC-0031 section 7.1 and Q5 (decided A with this refusal).
- **FR6.4** [Approved] MC. A profile that names a learned controller on a `real` variant is refused
  at save and at promotion, with a contract test, until R8's safety review and the operator lift it.
  RFC-0031 section 7.3; ADR-0028 decision 6. Today the refusals are at `lab-challenge` and at the
  plugin's construction only (`challenge.py`, `learned.py`), not at save.
- **FR6.5** [Built] MC. The promoted model reaches the robot as a saved profile version made
  current,
  and an earlier version made current again is the rollback: profile versions and the
  `PUT /robots/{id}/profile/current` route in `apps/mission-control/src/mission_control/profiles.py`
  and `api.py` (route list in the surface map). The model naming moves to the profile's `layers`
  block at RFC-0025 step 2.
- **FR6.6** [Approved] MC. The record shown at promotion carries the comparison, its interval and
  the
  collision count, not a summary sentence, and links to the model page (FR7.3). RFC-0031 section
  6.1 and 7.1. PRD-002 FR9.6 refers here.

### FR7: The Learning view (the Observatory)

This PRD owns what the Learning pages carry; the view in the Observatory is PRD-003 FR14's
(PRD-002 question 7).

- **FR7.1** [Approved] OBS. A Learning list of training runs and models: state, task, commit, GPU
  time, headline eval result, where each model is promoted. The unit is the training run. RFC-0031
  section 6.4 and Q8; step 3 of section 10.2.
- **FR7.2** [Approved] OBS. A training run page: headline curves (reward, episode length,
  terminations) from the JSON extracted at import, and the three agreement signals: curves, replay
  and ONNX shape. RFC-0031 section 6.4; the raw curves stay in TensorBoard (section 5).
- **FR7.3** [Approved] OBS. A model page with lineage, once a first learned arm has a comparison:
  pool, training run, checkpoint, replay runs (each a link to the ordinary run page), the
  comparison with its interval, the promotions. RFC-0031 section 6.4; step 4 of section 10.2.
- **FR7.4** [Approved] OBS. The Learning view is read-only and changes nothing on a robot or in
  `robotics-evals`; it is a panel module of its own, additive to the shell. RFC-0031 sections 6.4
  and 12; RFC-0023 D1 (the Observatory explains, Mission Control operates).
- **FR7.5** [New] OBS. A comparison page for two systems, which names the layer where they differ
  (read from the build identities), shows each system's layer list, and shows the paired result and
  its limits. Why: ADR-0023 makes this the platform's central comparison, and RFC-0031 only
  specifies the model page. Depends on FR5.7. This requirement owns the two-system comparison;
  PRD-003 FR12.4 (two runs of one scene side by side) refers here.
- **FR7.6** [Approved] OBS. Per run and per robot, hand-over shares, which is how "the learned
  controller needs the rules less" is measured: see PRD-003 FR12 (per run) and PRD-002 FR3.7
  (the live or chosen run). RFC-0025 section 3.12; step 3 builds the decider, step 8 the
  Observatory's view.
- **FR7.7** [New] OBS, CLI. The Learning view's records are available to an agent as commands and
  MCP tools with the same content (the two faces of PRD-001): list training runs, list models, a
  model's record as JSON, a comparison. Why: an agent cannot read a page, and every other
  Observatory view has a command face (PRD-001 FR2). Like the Observatory's other faces they are
  read-only and need no token, by design (RFC-0023 D1).
- **FR7.8** [Built] OBS. The ordinary run page exists for each replay and eval run, with its signals
  lane: `apps/observatory/web/shell/signals.js`, `shell.js` (the surface map's run workbench row).

### FR8: Mission Control shows the layers and what runs in them

- **FR8.1** [Approved] MC. The Modules tab becomes Layers: see PRD-002 FR3, which owns the view.
  For local control the operator sees `rules@1` or `learned@<sha8>` there (ADR-0023 consequences).
- **FR8.2** [New] MC, OBS. A learned plugin in the Layers tab links to its model page in the
  Learning
  view, and a model page links back to each robot's Layers tab where it is current. Why: the
  operator's question is "what is this robot running and why", which crosses the two surfaces.

## How the layer model changes what the user sees

| Where | Without layers (today) | With layers (RFC-0025 section 3.12, ADR-0023) |
| --- | --- | --- |
| A robot's configuration | A Modules tab listing plugins | A Layers tab: six layers, each with provider (`ours` or `robot`), plugin, version, health; promotion changes the local-control entry |
| A model's identity | `ctrl@learned@<sha8>` in the build string | The same, plus a declared robot and layer; a mismatch is refused before a goal start |
| A comparison | Two arms named by `system_id` and a build string | Two systems, with the one differing layer named; FR7.5 |
| A run | Verdict, events, steering signals | Plus which layer decided each tick and the hand-over shares (decider) |
| A second robot | None has a learned plugin | The same method applies; a new robot brings its own plugin and its own training project, not the duck's model |
| The walker | `walker@` in the build string | A learned plugin in locomotion, provider `robot`; compared as a layer, never promoted by this PRD |

## Success Criteria

Each is checkable; none is met today unless it says so.

1. For the first model that has a comparison, the operator opens one page in the Observatory and
   reads, without a terminal, its commit, pool hash, training run, checkpoint, replay runs,
   comparison
   with interval and collisions, and promotions (FR7.3). Acceptance: the operator's.
2. A test shows that an agent over MCP cannot make a promotion and cannot switch a robot's version
   to one with a different local controller (FR6.3), and a test shows a `real` profile naming
   `learned` is refused at save (FR6.4).
3. A test shows a model that declares another robot or layer is refused before a goal start (FR5.4).
4. A test shows `core.stop_all` and the training request list share no path: STOP ALL leaves a
   training request's state unchanged (FR1.5).
5. A request whose `start + max_runtime + swap_back` passes 23:20Z is refused by a test with the
   measured swap-back (6 min 18 s at RFC-0031's measurement) and no message is sent (FR1.4).
6. The import CLI, run on M1's folder, produces a `training/` folder whose model id equals the
   SHA-256
   of the ONNX file, under a contract test (FR2.2).
7. The comparison page for two builds that differ only in `ctrl@` names that layer, and for two that
   differ in two layers says so and refuses the one-layer claim (FR7.5).
8. For one promoted model, the number of terminal commands the operator needs to see its lineage is
   zero, and to revert is one profile version switch (FR6.5). Measured by walking it once.
9. Every number in a "better" claim on the Learning view comes from an imported comparison file
   that names its `robotics-evals` commit (FR4.9); a page with no such file shows "no comparison",
   not a verdict.

## Open questions for the operator

**Decided 2026-11-30:** the operator accepted every recommendation below, and confirmed the
"Confirm" items as written. The recommendations are now this PRD's decisions.

1. **(Answered: RFC-0031 section 10.2 step 5 and Q6.)** Confirm: the request ledger's form (FR1.3)
   lands with the promotion record, after the read-only slice (decided A in Q6, 2026-11-26) and
   before any adapter (decided B).
2. **Should a recipe-bar result be imported and shown (FR3.5)?** It is a measurement of the
   policy, not the lab. Recommendation: yes, labelled; it is the method's second step and costs a
   file import. Decide after the learning arc's harness work is reviewed.
3. **Does the two-system comparison page (FR7.5) belong to the Learning view or to the run list,
   and which part is the Observatory's and which robotics-evals'?** Recommendation: the Learning
   view, where the evaluation lives, and a link from each run's page; the shares of two runs side
   by side are the Observatory's (PRD-003 FR12.4), while the statistics (intervals, wins and
   losses) stay in robotics-evals and are imported (RFC-0031 6.2). This merges PRD-003's former
   question 4.
4. **(Answered: FR7.7.)** The Observatory's faces are read-only and need no token, by design; an
   agent reads the Learning records the same way as the other views.
5. **Is the homelab's machine interface for a swap to be asked for now?** RFC-0031 says "a thing to
   ask the homelab for, not to build around". Recommendation: ask once the ledger has run three
   windows, so the request is shaped by use.

## Not covered

- Not built and not run: this PRD ran nothing. Every Built status above rests on a file I confirmed
  exists (listed in each requirement); I did not run the commands, the tests or `evh`.
- I did not report any result of the learning arc's step 2 (written in R5-PREREGISTRATION section
  13) or of any evaluation round; this PRD states requirements, not results. I read
  R5-PREREGISTRATION's sections 1 to 8 and 13 for the rule and the design, not sections 9 to 12.
- Not read: robotics-evals `docs/EVAL-HARNESS-0.8.1.md`, microduck-nav's source other than the BAR
  document and the existence of `bar.py` and `plans/bar/step2.json`, the homelab's recipe, the
  skills' scripts beyond their existence, RFC-0023's full text (I took D1 from RFC-0031), RFC-0030's
  text, and the code for `learned.py` beyond the symbols named.
- Divergences found, not fixed (my brief allows one file; rule 28 says they need a fix):
  - RFC-0031 section 6.1 says the migration is schema 4 to 5; `SCHEMA_VERSION` is already 5 in
    `apps/mission-control/src/mission_control/store.py:10` (for another change), so
    `training_requests`
    would be 5 to 6.
  - The training guide's page 0 ("Does a trained model exist? No result yet") and page 5 (the rule
    "beat the rules on `success`", and a third arm "the learned controller with the rules as the
    guard") disagree with RFC-0031 section 7.2 and R5-PREREGISTRATION section 3, where the guards
    are
    always on and there is no guard-free arm. I did not check the rest of the guide for the same.
  - The training guide and RFC-0031 say "slot" and "plugins"; ADR-0023 renames the block `layers`
    and
    drops "slot" (RFC-0025 step 2). The guide's heading "Into the navigator, through the slot" is
    stale in that sense.
- Not decided here: the exact model record fields, the training-run retention rule, who may cancel a
  request after the homelab answered (RFC-0031 section 13); the Burger's and the NXT's own learned
  plugins (none exist).
- Not covered by this PRD: the UX specs for the Learning view and the request form (UXS to be
  written; none exists for either) and the contracts' versions. Mission Control's and the
  Observatory's PRDs (PRD-002, PRD-003) own the rest of those surfaces; the ownership map is
  PRD-002 open question 7.

## Related Documents

[RFC-0031](../rfc/RFC-0031-learning-in-the-lab.md), [RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md)
(sections 3.7 and 3.12), [RFC-0023](../rfc/RFC-0023-the-views.md),
[RFC-0030](../rfc/RFC-0030-missions.md), [RFC-0032](../rfc/RFC-0032-robot-abilities.md),
[ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md),
[ADR-0023](../adr/ADR-0023-the-layer-model.md), [the surface map](../surfaces.md),
[the training guide](../training/index.md), [PRD-001](PRD-001-miniview.md),
[PRD-002](PRD-002-mission-control.md), [PRD-003](PRD-003-observatory.md),
[PRD-004](PRD-004-robot-integration.md).
