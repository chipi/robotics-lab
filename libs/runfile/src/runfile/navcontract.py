"""The navigator contract's names (libs/runner/CONTRACT.md): its version, its methods, a goal's states. The duck's payload and
its navigator API answer by them; the runner and Mission Control check what a navigator answers against them."""

CONTRACT = "1.12"    # 1.1 (2026-11-23): the navigator API's goal.status adds `anomalies` (phase 5 item 3 step 3);
#                      1.2 (2026-11-23): goal.start takes `not_enforced`, the guardrails its runner could not check;
#                      1.3 (2026-11-23): the navigator API's calibration.* methods (phase 5 item 4a unit A3);
#                      1.4 (2026-11-23): a not_enforced contact, fall or drop_clearance is checked by the navigator API's robot (B3)
#                      1.5 (2026-11-23): goal.start takes `start_pose`, where the operator says the robot stands on the map (B7)
#                      1.6 (2026-11-23): the navigator API's goal.anomaly, a harness anomaly its runner tells it (rtf_low; B8)
#                      1.7 (2026-11-24): the robot_guard anomaly: the navigator's own sensors broke a guardrail (critical when it stops the goal, minor when only recorded; E2)
#                      1.8 (2026-11-26): the navigator API owns the odometry-to-site conversion: `site_pose`, and `map` with units "site" (review 2.b)
#                      1.9 (2026-12-02): a point goal takes `conditions.clearance_m`, its own lethal ring in place of the profile's
#                      1.10 (2026-12-09): goal.start takes `map {path, sha256, source, anchor}`, a prior map to plan on (RFC-0040 S1)
#                      1.11 (2026-12-09): hello adds `senses {drops}`, what the robot's plugin set senses; a map's `source` may be `scene` (RFC-0038 step 10)
#                      1.12 (2026-12-09): the navigator API's goal.status `progress` may carry `plan`, the path the goal is following (site frame, at most 200 points)

# A goal's states: `idle` before the first goal, `running`, then one end. Each end's meaning is in CONTRACT.md.
ENDS = ("reached", "done", "refused", "not_found", "timeout", "stalled", "stopped_by_guardrail", "cancelled", "interrupted",
        "failed")
STATES = ("idle", "running") + ENDS
SUCCESS = ("reached", "done")
# the ends a stop asked from outside gives (goal.break, goal.cancel); a navigator's stop event is named by them
STOPS = ("stopped_by_guardrail", "cancelled")

# The goal kinds a navigator may take (`hello` names the ones it does) and the guardrails a goal may name: one list each for the
# runner, the navigators and Mission Control (missions keeps its own copies, standard library only; a test holds them equal).
GOAL_KINDS = ("point", "go_to_object", "go_to_area", "explore", "inventory")
# the versions of the navigator's other seams (RFC-0033 §3.4, gap 3): a reader takes its major and refuses another
CAMERA_CONTRACT = 1       # the camera socket's methods: hello, camera.info, camera.detect
TICKS_VERSION = 1         # ticks.jsonl: its first line, the calibration event, carries it
# what a goal's `map` may say it is (RFC-0040 section 3.1): a floor plan or a scan converted, an exported grid, a saved live map, and (1.11) the
# simulator's scene as its runner converted it (`map_mode: scene`, RFC-0040 3.5): the navigator records such a map as mode `scene`
MAP_SOURCES = ("floor_plan", "scan", "grid_file", "live", "scene")
# the kinds that need a map that grows while the robot moves (RFC-0040 section 3.3): refused on a prior map in v1
LIVE_MAP_KINDS = ("explore", "inventory", "go_to_object")
GUARDRAILS = ("contact", "fall", "stuck", "time_limit", "max_speed", "drop_clearance", "no_go_area")
# the ones evaluated by the truth, the runner's evaluator (no_go_area: the robot inside it)
TRUTH_GUARDRAILS = ("contact", "fall", "drop_clearance", "no_go_area")

GOAL_METHODS = ("hello", "goal.start", "goal.status", "goal.cancel", "goal.break")
# what each kind of navigator answers besides the goal methods, and nothing else
PAYLOAD_METHODS = GOAL_METHODS + ("localise", "stop")
CALIBRATION_METHODS = ("calibration.list", "calibration.start", "calibration.status", "calibration.cancel")
# the anomalies its runner may tell the navigator to record (the runner measures what the navigator cannot see): the clock's
HARNESS_ANOMALIES = ("rtf_low",)
API_METHODS = GOAL_METHODS + ("goal.anomaly", "map", "state", "objects", "inventory", "site_pose") + CALIBRATION_METHODS

# A calibration's states: `idle` before the first, `running`, then one end (the goal's ends a procedure can have).
CALIBRATION_ENDS = ("done", "refused", "cancelled", "interrupted", "failed")
CALIBRATION_STATES = ("idle", "running") + CALIBRATION_ENDS


class ContractError(ValueError):
    """A navigator answered outside the contract: another major version, or a state the contract does not have."""


def major(version: str) -> int:
    return int(str(version).split(".", 1)[0])


def check_hello(hello: dict) -> dict:
    """`hello`'s answer, when its contract is one this side knows (the same major version), else ContractError naming both."""
    theirs = hello.get("contract")
    if theirs is None:
        raise ContractError(f"the navigator {hello.get('name')!r} names no contract version; this side speaks {CONTRACT}")
    if major(theirs) != major(CONTRACT):
        raise ContractError(f"the navigator {hello.get('name')!r} speaks contract {theirs}; this side speaks {CONTRACT}")
    return hello


def stop_before(why) -> str:
    """What a stop a run recorded as `aborted` (before contract 1.0) is named now, by its recorded reason: a cancel's reason
    says "cancelled ..." (Mission Control's, the runner's); every other was a guardrail's (the truth guard, an invariant, a
    goal's guardrail: the 9 in the Observatory's index on 2026-11-22 are all of these)."""
    return "cancelled" if str(why or "").strip().lower().startswith("cancel") else "stopped_by_guardrail"


def check_state(state) -> str:
    if state not in STATES:
        raise ContractError(f"the navigator answered state {state!r}, which contract {CONTRACT} does not have")
    return state


def check_calibration_state(state) -> str:
    if state not in CALIBRATION_STATES:
        raise ContractError(f"the navigator answered a calibration state {state!r}, which contract {CONTRACT} does not have")
    return state


def speaks(hello: dict, version: str) -> bool:
    """Does the navigator that answered `hello` speak at least `version` (the same major, a minor not below it)? A minor adds methods:
    a client asks for one only of a navigator that speaks the minor it came in."""
    theirs, wanted = (tuple(int(n) for n in str(v).split(".")) for v in (hello.get("contract") or "0.0", version))
    return theirs[0] == wanted[0] and theirs[1:] >= wanted[1:]
