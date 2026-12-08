# RFC-0041: Language and vision models in the lab: one configuration, a flag per use, and never in the motion loop

**Status:** Proposed, 2026-12-08; built after the current navigator work (RFC-0038 through step
10), by the operator's plan. Nothing here is built.
**Date:** 2026-12-08
**Builds on:** [ADR-0026](../adr/ADR-0026-goals-are-the-unit-of-operation.md) (goals are the unit;
an LLM never moves the robot; LiteLLM), [ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth
rule), [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (the learning lifecycle),
[ADR-0034](../adr/ADR-0034-one-version-of-each-file-format.md) (one version of each file format),
[RFC-0030](RFC-0030-missions.md) (missions and auto mode),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (D10: capabilities follow sensors),
[RFC-0039](RFC-0039-lego-sensor-kits.md) (the Jetson),
[RFC-0040](RFC-0040-locations-and-prior-maps.md) (locations and prior maps),
[RFC-0016](RFC-0016-objects-and-semantic-map.md) (areas and their name votes)

## 1. Motivation

The operator, 2026-12-08: "Let's plan after all current work to expand with this, and main
scenario is through LiteLLM on DGX where we have both general LLM and vision model. Idea is to
have some sort of config to turn AI on; provide OpenAI-compatible endpoints and then feature flag
turns these capabilities on, maybe also flag for each."

Today one model use exists, the mission planner, and it is switched on by the presence of a file.
The operator wants more uses, each a separate decision: reading a run for the reason it failed,
labelling a map, planning across sites and robots, advising a stuck navigator, writing a mission
plan, trying a vision-language-action model. Seven roles were listed; one, "turn failures into
tests" (a model grouping batch failures and proposing challenge scenes), is left out by the
operator. This RFC designs the six that remain on one shared base: one configuration, one flag per
role, one record of every call, one rule for failure.

The line every role keeps is ADR-0026 decision 4: no model call is in the motion loop, and a slow
or failed call means the robot stands and waits.

## 2. What there is (read 2026-12-08, on main)

- **The planner, off unless a file exists.** `libs/missions/src/missions/planner.py:7-9`: an LLM is
  "one more way to plan, never required, and off unless `planner.json` is configured". The phrase
  matcher is always there (`:60`). `LlmPlanner` (`:100`) is an OpenAI-compatible chat completions
  client, nothing called until `plan` is; `load_planner` (`:132`) reads `base_url`, `model`,
  `api_key_env` or `api_key_file`, `timeout_s` (default 30 s, `:25`). `plan` (`:158`) asks the model
  only when the matcher found nothing. Output is goal specs, validated like any goal
  (`goals.validate`), read back (`read_back`, `:145`), `confirm_required: True`.
- **Where planner.json lives.** Beside the robot files: `cli.py:82` (`--planner`, env
  `MC_PLANNER`), `cli.py:121` (`args.planner or args.robots / "planner.json"`), and
  `robots.py:194` skips that name when it loads `robots/*.json`. `api.py:391-394` serves
  `POST /plan`.
- **The rules.** ADR-0026 decision 4 (`ADR-0026-...md:28`): no model in the motion loop, the planner
  has no path to drive, a slow or failed call means the robot stands and waits, the planner speaks
  the OpenAI-compatible API (LiteLLM by default), so no model client is part of Mission Control.
  ADR-0022: the navigator sees only what a real robot gives it, checked per run; the runner is the
  run's one writer and the truth is its alone. ADR-0028 decision 6: a learned controller is
  simulator only until a safety review. ADR-0034 decisions 1 and 2: one version of a format; the
  change that raises it converts the files.
- **The Observatory's MCP server.** `apps/observatory/src/observatory/mcp_server.py:80`
  (`build_server`): read-only tools over the HTTP API, an allow-list of GET routes (`:30`):
  `list_runs`, `get_run`, `get_run_events`, `get_run_state`, `get_run_semantic`,
  `get_run_clearance`, `get_run_tightest`, `get_run_found_anomalies`, `compare_runs` (`:97-164`).
  `compare_runs` returns both summaries and computes no difference (`:165-167`). The `mcp` package
  is already a dependency of the Observatory (`apps/observatory/pyproject.toml:8`, `mcp>=2.3.0`).
- **Decisions are recorded.** The navigator names a rule with each decision: `decision(rule,
  why, ...)` (`libs/navcore/src/navcore/navigator.py:406-474`, `:642`).
- **The navigator's API.** `libs/runner/src/labrunner/navapi.py:222` (`NavRunner`): what Mission
  Control drives; it exposes whole goals, not skills (LEARNING-ARC-PLAN "Ideas for later").
- **Area names are suggestions.** RFC-0016: the room the robot is in comes from the votes of
  confirmed objects, and the operator accepts or renames it (`RFC-0016-...md:45`, `:91`).
- **The map import.** RFC-0040 section 4: S4 is the floor plan import (scale, origin, flood fill),
  S5 the iPhone scan import; both unbuilt.
- **Missions.** RFC-0030 section 6: auto mode is plan, review, execute step by step, simulator only
  for autonomous; the plan document (4.2), the state machine (4.5) and the stop latch (6.5) are not
  built.
- **The Jetson.** RFC-0039 section 5: an Orin Nano Super developer kit is coming; at the desk first.
- **The earlier ideas.** `docs/wip/LEARNING-ARC-PLAN.md:196-215` ("Ideas for later") and
  `docs/wip/IDEAS.md:240`: a small VLA model, and an AI as the navigator's decision layer through
  MCP, with four open points (skills or whole goals, truth withheld, cost per run, the MCP SDK a new
  dependency).

## 3. Proposal

### 3.1 The configuration: `ai.json`

One file, `ai.json`, beside the robot files, where `planner.json` is today, replacing it
(ADR-0034: one version of each format). The master switch is off by default, and with it off, or
the file absent, nothing calls any address: the planner's rule today, kept.

```json
{
  "version": 1,
  "enabled": true,
  "endpoints": {
    "llm":    {"base_url": "http://dgx.example:4000/v1", "model": "lab-llm",
               "api_key_env": "LAB_AI_KEY", "timeout_s": 30},
    "vision": {"base_url": "http://dgx.example:4000/v1", "model": "lab-vision",
               "api_key_file": "~/.config/lab/ai.key", "timeout_s": 60}
  },
  "features": {
    "explain_runs": true,
    "label_maps": false,
    "plan_missions": true,
    "recovery_advisor": false,
    "auto_missions": false,
    "vla_spike": false
  }
}
```

The host and the aliases above are examples. What the DGX serves, and how LiteLLM there is
configured, is not checked (section 8); the file holds an alias, and the alias is LiteLLM's to map
(ADR-0026).

The rules:

1. **A feature is live only when all hold:** `enabled` is true; its flag is true; the endpoint it
   needs (`llm` for explain, plan, advisor, auto; `vision` for label) is present; and, for the two
   that drive a run, the target is the simulator (rule 3).
2. **Every flag is off by default,** and a missing flag is off. An unknown key is an error naming
   it, so a misspelt flag cannot read as off by accident.
3. **`recovery_advisor` and `auto_missions` are refused on a real robot whatever the flag says.**
   The refusal is in code at the place a run is started (as ADR-0028 decision 6 refuses a learned
   profile on a real robot), not in the file; the file cannot lift it. A safety review and a new
   decision lift it, not this RFC.
4. **An optional `model` on a feature** overrides its endpoint's alias (a bigger model to explain,
   a small one to advise). Absent, the endpoint's alias is used.
5. **The key** is read from a file or an environment variable, as `load_planner` does; a key is
   never in the file's body and never recorded.
6. **`vla_spike` has no endpoint.** The spike runs its model on the Jetson (3.7); the flag only
   admits the spike's tool.

**Conversion.** An existing `planner.json` becomes an `ai.json` with `enabled: true`,
`endpoints.llm` from its fields, `plan_missions: true` and every other flag off, so the behaviour of
today is kept exactly. A command (`mission-control ai-convert`, name to be settled) writes it and
removes the old file; after that change lands, a start that finds `planner.json` and no `ai.json`
refuses, naming the command (ADR-0034 decisions 1 and 2). `--planner` and `MC_PLANNER` become
`--ai` and `MC_AI`.

Who reads it:

| Process | Reads | Flags it sees |
| --- | --- | --- |
| Mission Control | `ai.json` beside the robot files | `plan_missions`, `label_maps`, `auto_missions`; it reports the effective state of all six at `GET /ai` |
| The Observatory | the same format, by `--ai` or `OBSERVATORY_AI` (it does not know the robot directory) | `explain_runs` only; it is read-only and holds no key for another use |
| The runner | no file; the launching side (Mission Control, or a batch's config) passes the advisor's settings in the run's start, with the key by environment | `recovery_advisor`, as a controller choice (3.5) |
| The Jetson tool | none | `vla_spike` is checked by a flag in the tool's own command, off unless given |

A process never reads another's flags. The navigator (core and plugins) imports no model client and
reads no `ai.json`: ADR-0026's "no model client is part of Mission Control" is extended to "none is
part of the navigator".

### 3.2 Role 1: explain a run (the Observatory)

- **Inputs.** A run's events, the decisions (each tick names its rule), the found anomalies, the
  clearance summary, the tightest point, the verdict: the tools `mcp_server.py` already has. For a
  comparison, two runs' summaries and events.
- **Output.** Text: why the run stalled or failed, naming the decision rules and the times it read;
  for two runs, where they parted. A structured part lists the evidence it cites (tick, rule,
  event), so the page can link each and the operator can check the claim.
- **Where it runs.** In the Observatory: a button on the replay page, and the same through its MCP
  server for an outside agent. A new route, `POST /api/v1/runs/.../explain`, is the one write-shaped
  call in an otherwise GET-only API. The MCP allow-list (`:30`) is GET only, so the explain tool
  needs one deliberate addition to it (or a GET route that returns a stored explanation); settle
  at build, and keep the server unable to start, stop or rebuild anything. The model itself reads
  through the existing GET routes only.
- **Which model.** `endpoints.llm`, alias from `features.explain_runs.model` if set.
- **May.** Read. Say what the evidence shows, and say it does not know.
- **May not.** Start, stop, rebuild, change a run, or reach Mission Control's `/control/` routes.
  Nothing it says is stored in the run: a recording is never rewritten (ADR-0034 decision 4).
- **The truth rule (ADR-0022).** A recording includes the truth (clearance is the ground truth's).
  An explanation that uses it is a reading of the recording by an outside observer, not of what the
  robot knew. The answer carries `truth_included: true` and the page labels it "read with the
  truth"; an explanation must separate "the robot could not see this" from "the truth shows this".
  For a run without a truth (a real robot), it says so.
- **Recorded.** In the Observatory's own log (3.8), not in the run.
- **First step.** One run, the stalled batch case: ch30-s305, a stall on a detour round a gap the
  drift narrowed (LEARNING-ARC-PLAN, 2026-12-07). The explanation, on a stand-in model, is a fixed
  string and the test checks the route, the record and the label.
- **Proof.** The operator reads the explanations of ten failed runs whose cause is already known
  from the batch notes and counts how many name it and how many invent one. No threshold is set here
  (Q9).

### 3.3 Role 3: plan across locations and robots (Mission Control)

- **Inputs.** The request in words; the sites (RFC-0040: each with its maps, areas, objects); the
  robots' capabilities by sensor (RFC-0038 D10: a robot "that can see drops" is one whose
  `range1d` reports drops); each robot's type and whether it is free.
- **Output.** Goal specs as today, each now with a `site`, a `map` (a site map by id, RFC-0040's
  `goal.start` `map`) and a `robot` (or the capability the run needs), validated, read back in
  words: "go to the kitchen in the new flat, on its floor plan, with the NXT with the drop sensor".
- **Where it runs.** `libs/missions/src/missions/planner.py`, extended. The matcher still answers
  first and always; the model only when it finds nothing, as `plan` (`:158`) does today. The
  Context (`:34`) gains sites, maps and capabilities.
- **Which model.** `endpoints.llm`.
- **May.** Choose among what exists: the model's output is checked against the list, so a robot, a
  site or a map it invents is dropped (as an unknown kind is today, `dropped` in `plan`).
- **May not.** Start anything. Output is data, not action; nothing runs until the operator starts
  it (ADR-0026 decision 3). A plan's guardrails join the goal's and never loosen them
  (`guardrails.merge`).
- **Recorded.** In the goal run it leads to (3.8); a plan never started is in Mission Control's AI
  log.
- **First step.** One site with two maps and two robots; the context gains the capability list; the
  existing planner tests pass unchanged.
- **Proof.** Tests on a loopback stand-in (as `test_planner.py` does) for the choosing and the
  dropping; then a hand check that "go to the kitchen with a robot that can see drops" picks the
  right pair among three robots.

### 3.4 Role 2: label a map on import (Mission Control, with RFC-0040 S4 and S5)

- **Inputs.** A floor plan image (S4) or the render of the iPhone scan (S5), after the operator
  has set scale and origin; the site's existing area names.
- **Output.** Suggestions: rooms (a polygon in map coordinates and a name), doors (a segment), and
  objects (a kind, a position), each with the model's confidence in words. Shown over the map in the
  Maps panel.
- **Where it runs.** Mission Control, in the import dialog, after the import and before anything is
  saved.
- **Which model.** `endpoints.vision`.
- **May.** Suggest. Each suggestion is accepted, edited or dropped by the operator, one at a time or
  all; only accepted ones become site areas and objects, with `source: "ai"` and the model alias
  (so a later look can tell them from the operator's, and from the robot's own votes in RFC-0016).
- **May not.** Change the map's grid, its scale, its origin or its anchor; a suggestion is on top
  of the map, never in it. Mark a cell free or blocked.
- **Recorded.** In the site's history beside the import record (RFC-0040 3.1), with the image's
  hash.
- **First step.** The floor plan of the simulated apartment (RFC-0040 S4's proof): suggestions on
  it, none accepted by default.
- **Proof.** The operator counts rooms correct, wrong and missed on three plans. A wrong room
  accepted by mistake is not a model failure but is counted: the dialog must make acceptance
  deliberate.

### 3.5 Role 5: a recovery advisor (the runner, simulator only)

- **Inputs.** What the navigator sees, and no more: the goal and its status, the belief's pose and
  map, the last decisions with their rules, the stuck state and what has been tried. Not the truth
  (ADR-0022).
- **Output.** One choice from a short fixed list of skills, with a reason: `back_out`,
  `another_approach`, `replan_to_waypoint {x, y}`, or `give_up`. Never a speed, never a heading.
- **Needs.** The navigator to expose skills: new navigator code, after RFC-0038 step 10. Each skill
  is a bounded behaviour the navigator itself runs at 10 Hz with its own guardrails (the rules sit
  behind it, as for a learned controller, ADR-0028 decision 4); the advisor names it and the
  navigator executes it. This answers the first open point of LEARNING-ARC-PLAN (skills or whole
  goals): skills, a few.
- **Where it runs.** A third controller family beside `rules@1` and `learned@`, `advisor@1`, so a
  batch compares the three on the same scenes. It is consulted only when the navigator reports
  `stuck`, `no_path` or `stalled`, and at most once every few seconds (a setting, 5 s to start); in
  between, the navigator runs on its rules. The call is made by a process beside the navigator, not
  in it, and it sees the navigator's view through `navapi.py`.
- **Which model.** `endpoints.llm`, with a small alias by `features.recovery_advisor.model`.
- **May.** Choose among the skills and `give_up`. A choice not on the list, or malformed, is
  treated as no answer.
- **May not.** Set speeds, steer, or fire a guardrail's override. Run on a real robot (3.1 rule 3).
  Read the truth: the process is checked per run for any truth read, as the navigator's is
  (ADR-0022 decision 4); a truth-reading oracle is a probe, never a lab result (LEARNING-ARC-PLAN).
- **Failure.** A call that is slow (past `timeout_s`) or fails is no answer: the navigator goes on
  by its rules or stands, as it would with no advisor (ADR-0026 decision 4). A limit on calls per
  run (a setting, 20 to start) ends the consulting; the run then ends as the rules end it. The
  limit and a tokens-per-batch total answer the cost point.
- **Recorded.** Each consult is a run record (3.8), with the skill chosen and the navigator's
  state; each skill's start and end are the navigator's own decisions, naming the rule
  `advisor_skill`.
- **The MCP point.** LEARNING-ARC-PLAN asks whether the MCP SDK is a new dependency. The Observatory
  already has `mcp` (`pyproject.toml:8`); the runner's environment does not. Proposal: the advisor
  speaks chat completions with a fixed JSON answer, as the planner does, and needs no SDK; MCP over
  `navapi.py` stays an option that needs the operator's go (Q5).
- **First step.** The skills in the navigator, driven by a scripted chooser (no model) on the
  stalled challenge scenes, so the skills are tested before any model is.
- **Proof.** A batch on the challenge scenes the rules fail: `rules@1`, `learned@`, `advisor@1`
  compared by outcome, with every model call recorded and replayable (3.8). A replay serves the
  recorded answers, so a batch can be re-run without the model.

### 3.6 Role 6: multi-step missions with a model writing the plan (Mission Control)

RFC-0030's auto mode: plan, review, execute step by step, autonomous only on the simulator. This
role is the model being the planner in that loop.

- **Inputs.** The mission in words; the site and maps; robots and capabilities (as 3.3); on a
  replan, the step results.
- **Output.** A plan document (RFC-0030 4.2): ordered goals with `after` and `on_failure`.
- **Where it runs.** Mission Control, RFC-0030's loop. Needs RFC-0030's plan document, state
  machine (4.5) and stop latch (6.5), none built, and its steps 1 to 3 before this one.
- **Which model.** `endpoints.llm`.
- **May.** Propose a plan and a changed plan on a trigger (RFC-0030 6.4).
- **May not.** Approve its own plan: the automated reviewer and the operator's approval stand
  between it and a run (RFC-0030 6.2, 6.5). Extend its own budget (RFC-0030 6.5). Run on a real
  robot (3.1 rule 3). A plan edited after approval, or a replan not yet approved, starts nothing.
- **Recorded.** The plan document records the model, the prompt and the answer; each replan is a
  new plan version, with the trigger.
- **First step.** RFC-0030's auto-mode spike (its 6.7), with this role's model in place of its
  rules planner, after the rules planner and rule reviewer have run once.
- **Proof.** RFC-0030's: the apartment explored in the simulator, replanning on new sightings, with
  the cost per mission read from the record.

### 3.7 Role 7: a vision-language-action model (a spike, offline, on the Jetson)

- **Inputs.** Recorded camera frames and an instruction in words, from stored runs; nothing live.
- **Output.** The action the model would have taken at each frame, as numbers written to a file.
  Nothing is sent to any robot.
- **Where it runs.** On the Jetson Orin Nano Super (RFC-0039 section 5), as a separate tool, when
  the Jetson is set up. The model runs there, not through LiteLLM; which model is not decided
  (LEARNING-ARC-PLAN names RT-2, OpenVLA, Octo, pi0, SmolVLA, GR00T "from memory, not checked").
- **May.** Produce predicted actions to compare with what the recorded controller did.
- **May not.** Control anything. Control needs demonstrations and training on the DGX, a later RFC
  and ADR-0028's lifecycle: named by checksums, the operator's promotion, the rules behind it,
  simulator only until a safety review.
- **Recorded.** The tool's output file, with the model's identity and checksum (ADR-0028 decision
  2), the frames' run keys and the Jetson's measured rate and memory.
- **First step.** One model, one recorded run, its frame rate and memory on the Jetson measured.
- **Proof.** The rate and memory the Jetson reaches, and an agreement figure between predicted and
  recorded actions. The result is a number to decide the later RFC with, not a controller.

### 3.8 Recording

Every model call writes one record:

```json
{"event": "ai_call", "seq": 3, "t": 41.2, "feature": "recovery_advisor",
 "endpoint": "llm", "alias": "lab-llm", "prompt": [...], "answer": "...",
 "latency_ms": 840, "tokens": {"prompt": 912, "completion": 41},
 "status": "ok", "choice": "back_out"}
```

- `status` is `ok`, `timeout`, `error` or `refused` (the answer was not usable); `tokens` is what
  the endpoint reports, absent when it reports none (not checked for the DGX's setup).
- The prompt and the answer are stored whole, so a call can be read and replayed. An image is
  stored as a file beside the record, named by its hash; the key never is.
- **Where.** Roles 3, 5 and 6: in the run or the plan, by the run's one writer (ADR-0022 decision
  3); for the advisor, the runner writes the record, so there is no second writer. Role 2: the
  site's history. Role 1: the Observatory's own log, a file of its own beside its index, never a
  recording (path to settle at build). Role 7: the tool's file.
- **Replayable.** A replay mode serves the recorded answers in order, so a batch re-runs without
  the model; a model that is called again may answer otherwise even with temperature 0 (not
  checked), which is why the record, not a second call, is the evidence.
- **Comparable.** A batch's table gains the columns feature, alias, calls and tokens per run, so
  two batches on different aliases can be set side by side.
- The record format is a new optional event kind; an optional addition needs no version (ADR-0034
  decision 3).

### 3.9 Safety and the boundaries

- **No model in the motion loop.** The advisor names a skill every few seconds; the navigator keeps
  its 10 Hz loop and its guardrails. No role sets a speed (ADR-0026 decision 4).
- **A slow or failed call: the robot stands and waits,** or goes on by its rules. No call is waited
  on inside a tick. `timeout_s` bounds every call; there is no retry in a tick.
- **Off means off.** With `enabled` false, no process opens a connection; a test per process starts
  it with the switch off and a listening socket and asserts no connection.
- **Real robots.** The advisor and auto missions are refused on a real robot in code (3.1 rule 3).
  Roles 1, 2 and 3 do not move a robot, and role 3 only proposes. Role 7 moves nothing.
- **The truth rule.** On the navigator's side a model sees only what the robot sees, and the process
  is checked. In the Observatory a model reads recordings that include the truth and says so (3.2).
- **Prompt and data.** What a model sees goes to the endpoint the file names; on a LAN's DGX that is
  the operator's own machine. A site's names, a floor plan of a home and camera frames are in
  prompts. The file's `endpoints` is the whole list of where they can go.
- **A model's words are data.** An answer is parsed against a schema and anything else is dropped,
  never evaluated or run.

### 3.10 In the interfaces

The operator's decisions of 2026-12-08; the visuals are for a coming UXS-002, not decided here.

- **Off is hidden.** When AI, or one feature, is off, its buttons, panels and chips are not drawn.
  Only Mission Control's Settings shows the switches (`GET /ai`, 3.1).
- **One "AI" chip.** Anything a model made carries it, naming the model alias; it opens the
  recorded call (3.8).
- **Suggestions are provisional.** A suggestion (3.4) is drawn dashed and lighter until the
  operator accepts it.
- **"Explain this run" in three places.** (a) The Observatory's run view: a panel beside the Moment
  section, every claim linked to its moment. (b) A short "why it ended" on Mission Control's
  finished goal-run cards, linking to the Observatory. (c) An explain tool on the Observatory's
  MCP server, for agents (it needs the allow-list addition 3.2 names).

## 4. Steps

| # | Step | Gate |
| --- | --- | --- |
| A0 | `ai.json`: the loader in `libs/missions` (one reader, the rules of 3.1), the `ai-convert` command, `GET /ai`, `LlmPlanner` taking its endpoint from it; `planner.json`'s reader removed | the planner's tests unchanged on a converted file; an unknown key refused; a start with `planner.json` refused; the off-means-off test |
| A1 | The `ai_call` record and its replay, shared by every role: a small helper that wraps a call and writes it | a loopback stand-in; a call recorded with latency and tokens; a timeout recorded as `timeout` |
| P1 | Role 1: explain a run, in the Observatory | 3.2's proof on ten runs |
| P2 | Role 3: plan across locations and robots (after RFC-0040 S3, the site maps) | 3.3's tests |
| P3 | Role 2: label a map (with RFC-0040 S4; S5 when the scan exists) | 3.4's count on three plans |
| P4 | Role 5: skills in the navigator, then `advisor@1` (after RFC-0038 step 10) | 3.5's proof batch |
| P5 | Role 6: the model as RFC-0030's planner (after RFC-0030 steps 1 to 3, the plan document, the state machine and the stop latch) | 3.6's proof |
| P6 | Role 7: the offline spike on the Jetson, when it is set up | 3.7's measures |

The order is A0, A1, P1, P2, P3, then P4, P5, P6 as their prerequisites land. The three roles that
move nothing come first because they need no navigator change; P2 needs RFC-0040's site maps, P3
RFC-0040's S4. P4 needs new navigator code and is the first to touch a run. Each phase ends with
the flag still off by default; turning one on is the operator's act in `ai.json`.

## 5. Open questions

1. **Does the Observatory read the same `ai.json`?** It does not know the robot directory.
   Recommendation: yes, the same format, given by `--ai` or `OBSERVATORY_AI`, and it reads only
   `explain_runs` and `endpoints.llm`.
2. **Explain with the truth, or without?** The recording holds it. Recommendation: with, labelled
   (3.2), since an explanation without the clearance cannot name a collision's cause; and the label
   states which sentences rest on the truth.
3. **Are prompts and answers stored whole?** They hold camera frames and a home's layout.
   Recommendation: whole, in the run, as the evidence a batch needs; images as files by hash; the
   key never.
4. **The advisor's skills.** Recommendation: four (`back_out`, `another_approach`,
   `replan_to_waypoint`, `give_up`), each a bounded navigator behaviour, no more until a batch shows
   a gap.
5. **The MCP SDK for the advisor.** Recommendation: not first; chat completions with a fixed JSON
   answer need no dependency. MCP over `navapi.py`, so any outside agent can drive, needs the
   operator's go for the runner's environment.
6. **The cost per run.** Recommendation: a calls-per-run limit (20) and a consult interval (5 s)
   in `ai.json`'s advisor section, and the tokens in the batch table; the operator sets the real
   numbers after the first batch.
7. **Where does the VLA spike's flag live,** since it has no endpoint? Recommendation: in
   `features`, as above, for one place to see what is on; the tool refuses without it.
8. **A model alias per feature or one per endpoint.** Recommendation: per endpoint, with an
   optional override per feature (3.1 rule 4).
9. **What counts as good enough** for roles 1 and 2? Recommendation: no threshold now; the operator
   reads the first ten and three and sets one from what is seen.
10. **`ai-convert` or convert on start.** Recommendation: the command, with a refusal naming it,
    since ADR-0034 converts the files rather than the readers.

## 6. Alternatives considered

- **One flag, all roles on together.** Rejected by the operator's "maybe also flag for each": the
  advisor and a label suggestion carry different risks.
- **A flag per role in Mission Control's database.** Rejected: the planner's file is beside the robot
  files so a machine's settings are one visible file, and the Observatory and the runner do not read
  Mission Control's database.
- **Keep `planner.json` and add `ai.json`.** Rejected: two files for one set of endpoints, and two
  versions of a format (ADR-0034).
- **An agent in every process with its own client library.** Rejected: ADR-0026 puts the model
  behind an OpenAI-compatible API so no client library belongs to any process.
- **The model chooses speeds or steers.** Rejected (ADR-0026 decision 4; RFC-0002 section 6).
- **The advisor through MCP from the start.** Deferred (Q5): the SDK is a dependency in the runner.
- **A VLA as the controller now.** Rejected: it needs demonstrations and DGX training first
  (ADR-0028; IDEAS.md).
- **Turn failures into tests.** Left out by the operator.

## 7. Not covered

- **Turn failures into tests** (a model grouping batch failures and proposing challenge scenes):
  left out by the operator.
- A model controlling a real robot at all, in any role: a safety review and its own decision.
- Training or fine-tuning any model; the VLA's control stage (a later RFC, ADR-0028).
- Which model the DGX serves, and LiteLLM's configuration, keys, rate limits or fallbacks.
- A cloud endpoint: nothing here forbids one but nothing designs for it (data leaves the LAN; 3.9).
- Voice, a chat panel as a general assistant, and a model writing code or editing files.
- The Observatory log's path and format beyond 3.8; the batch table's columns beyond 3.8.
- Roles 5 and 6 on the real robot; multi-robot plans beyond what RFC-0030 and RFC-0036 cover.
- Costs in money: tokens are recorded, a price per token is not.

## 8. Not verified

- **What the DGX serves,** which model aliases exist, whether one is a vision model, and how LiteLLM
  there is configured: not checked. The example aliases and host are made up.
- **That the endpoint returns token counts** for these models: not checked; the record leaves
  `tokens` absent when none come.
- **That a model reads a floor plan or a scan render well enough** to be useful, or explains a run
  correctly: not checked; the proofs are what check it.
- **That a stalled run's decisions carry enough to be explained:** read in the code (`decision` in
  `navigator.py`), not on a real run through the Observatory's tools.
- **That the Jetson runs any VLA model** in its memory and at a usable rate: not checked.
- **That `compare_runs` and the clearance routes give a model enough for two runs:** read, not run.
- **That `usage` or `timeout_s` behave the same through LiteLLM** as against the stand-in: not
  checked.
- Line numbers are of main on 2026-12-08 and move.

## Discussion

- 2026-12-08: written from the operator's note ("Let's plan after all current work to expand with
  this ...") and the list of seven roles; "turn failures into tests" is left out by the operator.
  Built after the current navigator work, RFC-0038 through step 10.
