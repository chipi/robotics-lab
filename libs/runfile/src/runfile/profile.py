"""A robot's profile (RFC-0020 §3, docs/wip/ROBOT-FILE-FORMAT-PROPOSAL.md): one JSON file per robot, `robots/<robot>/profile.json`, with
the robot file's `factsheet` and `control` (VDA 5050 3.0.0's names, ours beside them) and the blocks the navigator, the evaluator and the
views read: `footprint`, `locomotion`, `sensors`, `looking`, `localisation`, `error_budget`, `evaluator`, `anomalies`. A `variants` block holds what
differs between environments (`sim`, `real`): a variant is merged on the base and the result is validated again.

    profile = load_profile("robots/duck/profile.json", "sim")      # a Profile: profile.footprint.radius_m
    validate_profile(raw)                                          # every variant, or ProfileError naming the path and what is wrong

Rules the validator holds (RFC-0020 PHASE3-PREP §A2):
  - unknown fields are errors, at every level;
  - `plugins` names every interface the blocks need (`locomotion`, `range_sensing`, `localisation`, `looking`) as `name@version`;
  - a number that differs between variants sits in a block that carries `measured` and `why` (how it was measured, and what it fixed);
  - each of the error budget's terms is whole, in the base or a variant: value, stat, n, procedure, measured, why (RFC-0034 3.1);
    one not measured (value null) has no stat or n, a derived one (stat `derived: ...`) no n or procedure;
  - cruise <= the factsheet's maximum speed, slowest <= cruise, the turn limits <= the maximum angular speed,
    radius <= lethal <= inflate, the `max_speed` guardrail <= the maximum speed.

The factsheet and control parsers are Mission Control's (its robotfile.py re-exports them from here): the robot file and the profile share
them, and the run format's library is where the navigator, Mission Control and the Observatory can all read them."""

import copy
import hashlib
import json
import math
import re
from numbers import Real
from pathlib import Path

KINEMATICS = {"DIFFERENTIAL", "OMNIDIRECTIONAL", "THREE_WHEEL", "LEGGED"}   # LEGGED is ours: the duck
LOCALIZATION_TYPES = {"NATURAL", "REFLECTOR", "RFID", "DMC", "SPOT", "GRID"}
DRIVES = {"tracks", "wheels"}
ACTION_SCOPES = {"INSTANT", "NODE", "EDGE"}
BLOCKING_TYPES = {"NONE", "SOFT", "HARD"}
TYPE_FIELDS = {"seriesName", "seriesDescription", "mobileRobotKinematics", "localizationTypes", "navigationTypes"}
PHYSICAL_FIELDS = {"maximumSpeed", "maximumAngularSpeed", "maximumAcceleration", "maximumDeceleration", "width", "length"}
ACTION_FIELDS = {"actionType", "actionScopes", "blockingTypes", "pauseAllowed", "cancelAllowed", "irreversible"}   # irreversible: ours
CONTROL_FIELDS = {"deadman_s", "lease_s", "takeover", "open_methods"}
GATE_READS = ("robot.state", "robot.health")   # the lab's own reads, open on every gate; a robot's own are its open_methods
DEFAULT_DEADMAN_S = 0.5
DEFAULT_LEASE_S = 20.0


class FormatError(ValueError):
    pass


ProfileError = FormatError


def _number(v, where: str) -> float:
    if isinstance(v, bool) or not isinstance(v, Real) or v <= 0:
        raise FormatError(f"{where} must be a number above 0")
    return float(v)


def _strings(v, where: str, allowed: set | None = None) -> list:
    if not isinstance(v, list) or not all(isinstance(s, str) and s for s in v):
        raise FormatError(f"{where} must be a list of strings")
    if allowed is not None and set(v) - allowed:
        raise FormatError(f"{where}: {sorted(set(v) - allowed)} are not among {sorted(allowed)}")
    return v


def _block(raw, where: str, fields: set) -> dict:
    if not isinstance(raw, dict):
        raise FormatError(f"{where} must be an object")
    extra = set(raw) - fields
    if extra:
        raise FormatError(f"{where}: unknown fields {sorted(extra)} (the fields are {sorted(fields)})")
    return raw


def parse_factsheet(raw) -> dict:
    """The validated factsheet (an empty one when the file has none): the fields of the three blocks Mission Control reads."""
    if raw is None:
        return {}
    fs = _block(raw, "factsheet", {"typeSpecification", "physicalParameters", "protocolFeatures"})
    if "typeSpecification" in fs:
        ts = _block(fs["typeSpecification"], "factsheet.typeSpecification", TYPE_FIELDS)
        for k in ("seriesName", "seriesDescription"):
            if k in ts and not isinstance(ts[k], str):
                raise FormatError(f"factsheet.typeSpecification.{k} must be a string")
        if "mobileRobotKinematics" in ts and ts["mobileRobotKinematics"] not in KINEMATICS:
            raise FormatError(f"factsheet.typeSpecification.mobileRobotKinematics must be one of {sorted(KINEMATICS)} (LEGGED is ours, not VDA's)")
        if "localizationTypes" in ts:
            _strings(ts["localizationTypes"], "factsheet.typeSpecification.localizationTypes", LOCALIZATION_TYPES)
        if "navigationTypes" in ts:
            _strings(ts["navigationTypes"], "factsheet.typeSpecification.navigationTypes")
    if "physicalParameters" in fs:
        pp = _block(fs["physicalParameters"], "factsheet.physicalParameters", PHYSICAL_FIELDS)
        for k, v in pp.items():
            _number(v, f"factsheet.physicalParameters.{k}")
    if "protocolFeatures" in fs:
        pf = _block(fs["protocolFeatures"], "factsheet.protocolFeatures", {"mobileRobotActions"})
        actions = pf.get("mobileRobotActions", [])
        if not isinstance(actions, list):
            raise FormatError("factsheet.protocolFeatures.mobileRobotActions must be a list")
        seen = set()
        for i, a in enumerate(actions):
            where = f"factsheet.protocolFeatures.mobileRobotActions[{i}]"
            a = _block(a, where, ACTION_FIELDS)
            if not isinstance(a.get("actionType"), str) or not a["actionType"]:
                raise FormatError(f"{where}.actionType is a name")
            if a["actionType"] in seen:
                raise FormatError(f"{where}: the action {a['actionType']} is listed twice")
            seen.add(a["actionType"])
            if "actionScopes" in a:
                _strings(a["actionScopes"], f"{where}.actionScopes", ACTION_SCOPES)
            if "blockingTypes" in a:
                _strings(a["blockingTypes"], f"{where}.blockingTypes", BLOCKING_TYPES)
            for k in ("pauseAllowed", "cancelAllowed", "irreversible"):
                if k in a and not isinstance(a[k], bool):
                    raise FormatError(f"{where}.{k} must be true or false")
    return fs


def parse_control(raw) -> dict:
    """{deadman_s, lease_s, takeover, open_methods}: the lock is ours (RFC-0017), VDA has no control lock. `open_methods`: the
    robot's own read methods its gate passes without a lease (RFC-0033 gap 5), besides the lab's GATE_READS and the STOP."""
    ctl = _block({} if raw is None else raw, "control", CONTROL_FIELDS)
    deadman = _number(ctl.get("deadman_s", DEFAULT_DEADMAN_S), "control.deadman_s")
    lease = ctl.get("lease_s", DEFAULT_LEASE_S)
    if isinstance(lease, bool) or not isinstance(lease, Real) or not 10.0 <= lease <= 30.0:
        raise FormatError("control.lease_s is 10 to 30 s (RFC-0017 §3.3)")
    takeover = ctl.get("takeover", [])
    if not isinstance(takeover, list) or not all(isinstance(n, str) for n in takeover):
        raise FormatError("control.takeover is a list of client names")
    reads = ctl.get("open_methods", [])
    if not isinstance(reads, list) or not all(isinstance(n, str) and n for n in reads):
        raise FormatError("control.open_methods is a list of method names")
    shut = [n for n in reads if n.startswith("gate.") or n in ("robot.move", "robot.stop")]
    if shut:
        raise FormatError(f"control.open_methods names {', '.join(shut)}: the lease's own methods, the STOP (always open) and a "
                          "move (never open) are the gate's, not a robot's reads")
    return {"deadman_s": deadman, "lease_s": float(lease), "takeover": list(takeover), "open_methods": list(reads)}


def open_methods(path) -> list:
    """The robot's own read methods from a profile file's control block (RFC-0033 gap 5): what its gate passes without a lease."""
    return parse_control(json.loads(Path(path).read_text()).get("control"))["open_methods"]


def check_max_speed(guardrails: list, factsheet: dict) -> None:
    """A max_speed guardrail is the limit applied; `maximumSpeed` is what the robot can do: the limit may not be above the ability."""
    if not isinstance(guardrails, list) or not all(isinstance(g, dict) and isinstance(g.get("name"), str) for g in guardrails):
        raise FormatError("guardrails is a list of objects, each with a name")
    ability = (factsheet.get("physicalParameters") or {}).get("maximumSpeed")
    if ability is None:
        return
    for g in guardrails:
        if g["name"] == "max_speed" and g["mps"] > ability:
            raise FormatError(f"the max_speed guardrail {g['mps']:g} m/s is above factsheet.physicalParameters.maximumSpeed {ability:g} m/s")


CAPABILITY_KEYS = {"sensors", "recognisers", "localisation", "map", "navigator", "guardrails", "skills", "description"}
DEFAULT_RATES = {"state_hz": 2.0, "map_hz": 1.0, "max_state_hz": 10.0}   # RFC-0014 §3.2.2


def check_capabilities(caps, guardrails: list) -> None:
    """What the robot can do (RFC-0014 §3.3.1): its keys, and every guardrail of its own among the guardrails it can check."""
    if not isinstance(caps, dict) or set(caps) - CAPABILITY_KEYS:
        raise FormatError(f"capabilities keys are {sorted(CAPABILITY_KEYS)}")
    if not isinstance(caps.get("guardrails", []), list):
        raise FormatError("capabilities.guardrails is a list of names")
    can = set(caps.get("guardrails", []))
    for g in guardrails:
        name = g.get("name") if isinstance(g, dict) else None
        if name not in can:
            raise FormatError(f"guardrail {name} is not in capabilities.guardrails")


def check_rates(rates) -> dict:
    """The rates a client reads the robot at, with the defaults: each above 0, the state rate within the robot's limit."""
    merged = {**DEFAULT_RATES, **(rates or {})}
    for k in DEFAULT_RATES:
        if isinstance(merged[k], bool) or not isinstance(merged[k], (int, float)) or merged[k] <= 0:
            raise FormatError(f"rates.{k} must be a number above 0")
    if merged["state_hz"] > merged["max_state_hz"]:
        raise FormatError(f"state_hz {merged['state_hz']} is above the robot's limit {merged['max_state_hz']}")
    return merged


# ---- the profile -------------------------------------------------------------------------------------------------------------

PROFILE_VERSION = 4
ENVIRONMENTS = ("sim", "real")
INTERFACES = ("locomotion", "range_sensing", "localisation", "looking", "local_controller")
# the blocks that need an interface's plugin: a profile with the block names the plugin
NEEDS = {"locomotion": "locomotion", "sensors": "range_sensing", "localisation": "localisation", "looking": "looking"}
# `looking@none` is the one name with no version: a robot that cannot look (RFC-0038 section 3.3); loosening the pattern keeps every file read before
PLUGIN = re.compile(r"^([a-z][a-z0-9_-]*@[1-9][0-9]*|looking@none)$")
# a learned plugin is named by its model (ADR-0028 decision 2): learned@<the first 8 of its sha256>, the full sha256 in `models`
LEARNED = re.compile(r"^learned@[0-9a-f]{8}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
META = ("measured", "why")
# where each number of a block with `measured` came from (RFC-0044 section 4.1, profile_version 4); `provenance` is a block key beside META
# but not a note: it is a map of kinds, and a variant merges it key by key
PROVENANCE = "provenance"
KINDS = ("real-measured", "sim-measured", "datasheet", "derived", "chosen", "assumed")
# the options of a learned local controller (RFC-0044 section 4.4): booleans, `chosen` by definition, so they carry no provenance
MODEL_OPTIONS = ("lateral", "floor", "pivot")

# The sensors block (phase 5 E4) is a table of sensors by id, whatever the robot: {"<id>": {"kind": ..., ...}}. A sensor's kind says its
# fields; an entry with no `kind` is of the kind its id names, which is how the duck's two named sensors (the navigator reads
# `sensors.tof8x8` and `sensors.camera`) stay as they were. A declared sensor says where it comes from (`source`: the installation's
# connection, or a topic), its `frame`, `mount` (extrinsics), `rate_hz`, `range_m`, `fov_deg` and `noise`, so the NXT's ultrasonic and
# a TurtleBot's lidar, IMU, odometry and cameras (RFC-0025 section 3.9) fit under ids of the robot's own. A variant gives a sensor
# `null` for "not in this environment" (the NXT sim has no colour sensor). Adding a kind or a field is additive: no new profile version.
SENSOR_ID = {"kind": "str", "source": "str", "frame": "str", "latency_ms": "nonneg", "latency_measured": "str"}
SENSOR_COMMON = {**SENSOR_ID, "port": "str", "rate_hz": "pos", "range_m": "pos", "fov_deg": "pos", "noise": "num_map",
                 "mount": {"x_m": "num", "y_m": "num", "z_m": "num", "roll_deg": "num", "pitch_deg": "num", "yaw_deg": "num"}}
SENSOR_IMAGE = {"width_px": "int", "height_px": "int", "hfov_deg": "pos", "encoding": "str"}
SENSOR_KINDS = {
    # the duck's: the 8x8 depth grid and the camera stand-in, with the navigator's numbers
    "tof8x8": {**SENSOR_ID, "fov_deg": "pos", "rows": "int", "cols": "int", "valid_status": "ints", "no_target_status": "int", "range_m": "pos",
               "look_m": "pos", "extra_m": "pos", "min_zones": "int", "floor_margin_m": "pos", "floor_margin_per_m": "nonneg",
               "low_margin_m": "pos", "low_margin_per_m": "nonneg", "emergency_mm": "pos", "reflex_ahead_m": "pos",
               "reflex_margin_m": "nonneg", "drop_frames": "int", "layer_m": "pos",
               "mount": {"pitch_offset_deg": "num", "range_kind": "str"},
               "floor_view": {"from_m": "pos", "to_m": "pos", "half_width_m": "pos"},
               "side_drops": {"below_slope": "nonneg", "suspect_frames": "int", "suspect_ratio": "pos", "clear_m": "pos"},
               # the simulator's depth impairments (duck.plugins.depth_impair): only a simulator variant has the block
               "impairment": {"enabled": "bool", "seed": "nonneg", "min_range_m": "pos", "bias_m": "nonneg", "scale": "nonneg",
                              "zone_bias_m": "nonneg", "invalid_zone_p": "nonneg", "frame_dropout_p": "nonneg",
                              "latency_frames_max": "nonneg", "invalid_status": "int"}},
    "camera": {**SENSOR_ID, "hfov_deg": "pos", "range_m": "pos", "p_detect": "pos", "range_noise": "nonneg", "bearing_noise_deg": "nonneg",
               "period_s": "pos"},
    # declared: one distance (an ultrasonic), a colour, a 2D scan, an IMU, odometry, an image, a depth image. The fields follow ROS's
    # messages (Range, LaserScan, Imu, Odometry, Image; docs/wip/SENSORS-VS-ROS.md): angles in degrees where ROS has radians, `noise`
    # a standard deviation in the message's units (ROS's covariance is its square), `frame` the message's frame_id, `mount` the
    # sensor's frame in the body's base_link (REP-103: x forward, y left, z up, roll/pitch/yaw about fixed axes).
    # a range sensor's reflex, as the duck's tof8x8 has (RFC-0038 step 9, `range1d@1`): the corridor is footprint.radius_m + reflex_margin_m
    "range": {**SENSOR_COMMON, "range_min_m": "pos", "reflex_ahead_m": "pos", "reflex_margin_m": "nonneg", "emergency_mm": "pos"}, "colour": SENSOR_COMMON, "gyro": SENSOR_COMMON, "imu": {**SENSOR_COMMON, "orientation": "bool"},
    "odometry": {**SENSOR_COMMON, "child_frame": "str"},
    "scan2d": {**SENSOR_COMMON, "samples": "int", "range_min_m": "pos", "angle_min_deg": "num", "angle_max_deg": "num",
               "angle_increment_deg": "pos"},
    "image": {**SENSOR_COMMON, **SENSOR_IMAGE}, "depth_image": {**SENSOR_COMMON, **SENSOR_IMAGE, "range_min_m": "pos"},
}


class Sensors(dict):
    """The sensors block's schema: any id, each checked by its kind's fields (`entry`)."""

    def entry(self, key: str, value, where: str = "sensors") -> dict:
        kind = value.get("kind", key) if isinstance(value, dict) else key
        if kind not in SENSOR_KINDS:
            raise FormatError(f"{where}.{key}: {kind!r} is not a sensor kind (the kinds are {sorted(SENSOR_KINDS)}); an id that is not a "
                              f"kind needs `kind`")
        return SENSOR_KINDS[kind]


# The error budget's measured terms (RFC-0034 section 3.1, profile_version 2): one record per term, the same shape for every term, so a
# reader needs no per-term code. `value` null is not measured; `stat` the statistic and what `n` counts, or `derived:` and its formula;
# `procedure` the one that measures it. Every term, in the base or a variant, is whole (all six fields, null or not), so a variant's
# term replaces the base's and never leaves the base's `stat` or `n` under its own `value`.
TERM = {"value": "opt_num", "stat": "opt_str", "n": "opt_int", "procedure": "opt_str"}
TERM_NAMES = ("min_passage_width_m", "plan_loss_m", "normal_error_m", "cross_track_m", "map_discretization_m", "rotation_drift_m")


class Terms(dict):
    """The terms block's schema: each known term a TERM record with its own `measured` and `why`; the block has none of its own."""


def _check_terms(raw, schema: Terms, where: str) -> None:
    if not isinstance(raw, dict):
        raise FormatError(f"{where} must be an object")
    own = [k for k in META if k in raw]
    if own:
        raise FormatError(f"{where}: the block has no {' or '.join(own)} of its own: each term carries its own")
    extra = set(raw) - set(schema)
    if extra:
        raise FormatError(f"{where}: unknown fields {sorted(extra)} (the fields are {sorted(schema)})")
    for k, t in raw.items():
        if not isinstance(t, dict):
            raise FormatError(f"{where}.{k} must be an object {{{', '.join((*TERM, *META))}}}, not {t!r}")
        missing = [f for f in (*TERM, *META) if f not in t]
        if missing:
            raise FormatError(f"{where}.{k}: a term is whole, {', '.join(missing)} missing (all of {', '.join((*TERM, *META))}, "
                              f"null or not; measured and why never null)")
        _check(t, schema[k], f"{where}.{k}")
        if t["value"] is None and (t["n"] is not None or t["stat"] is not None):
            raise FormatError(f"{where}.{k}: not measured (value null), so no stat and no n")
        if isinstance(t["stat"], str) and t["stat"].startswith("derived:") and (t["n"] is not None or t["procedure"] is not None):
            raise FormatError(f"{where}.{k}: derived (stat 'derived: ...'), so no n and no procedure")


# A field's kind: "pos" (a number above 0), "opt_pos" (a number above 0, or null: not checked, and said so), "num" (any number),
# "nonneg", "int" (an integer above 0), "str", "bool", "strs", "ints",
# "pos_map" (an object of numbers above 0: a leaf, as a table of values), "num_map", or a nested dict. Every dict may also carry
# `measured` and `why`.
SCHEMA = {
    # `drive` (additive, ADR-0034 decision 3): what a wheeled robot rolls on, for what the Body tab calls its parts ("Left track" or "Left wheel")
    "body": {"description": "str", "urdf": "str", "drive": "str"},
    "footprint": {"shape": "str", "radius_m": "pos", "height_m": "pos", "overhead_clear_m": "pos", "lethal_m": "pos", "narrow_lethal_m": "pos", "inflate_m": "pos",
                  "standoff_m": "pos", "goal_clearance_m": "pos", "alert_m": "pos", "reach_m": "pos"},
    "locomotion": {
        "cruise_mps": "pos", "slowest_mps": "pos", "yaw_max_rad_s": "pos", "yaw_gain": "pos", "kick_rad_s": "pos", "kick_s": "pos",
        "hold_rad_s": "pos", "restep_rad": "pos", "pivot_first_deg": "pos", "pivot_done_deg": "pos", "slow_yaw_rad_s": "pos",
        "slow_clearance_m": "pos", "lookahead_m": "pos", "lookahead_near_m": "pos", "goal_tol_m": "pos", "step_over_m": "pos",
        "steer": {"deadband_rad": "pos"},
        "pace": {"caution_mps": "pos", "look_m": "pos", "unknown_reach_m": "pos"},
        "pivot": {"vx_mps": "num", "drop_clear_m": "pos", "edge_clear_m": "pos", "obstacle_margin_m": "pos", "tight_m": "pos",
                  "tight_spot_m": "pos", "tight_gap_s": "pos"},
        "arc": {"clear_mm": "pos", "ahead_m": "pos", "reach_m": "pos", "outer_deg": "pos", "inner_deg": "pos"},
        "stuck": {"window_s": "pos", "moved_max_m": "pos"},
        "rest": {"window_s": "pos", "still_m": "pos", "still_deg": "pos", "max_s": "pos"},
        "stand_turn": {"min_rad_s": "pos"},
    },
    "sensors": Sensors(),
    "looking": {"head_joints": "strs", "walk_command": "num_map", "floor_z_m": "num", "settle_frames": "int", "yaw_tol_deg": "pos",
                "max_s": "pos", "collect_s": "pos", "back_s": "pos", "along_m": "pos", "continue_m": "pos", "survey_steps": "int",
                "survey_step_deg": "pos"},
    "localisation": {
        "source": "str", "maps_only_at_stops": "bool", "grid_res_m": "pos", "free_box_m": "pos",
        "odometry": {"scale": "pos", "at_speed_mps": "pos", "by_speed": "pos_map", "straight_rad_s": "pos"},
        "fix": {"jump_m": "pos", "jump_rad": "pos", "record_m": "pos", "loop_credit_s": "pos", "hold_n": "int", "hold_agree_m": "pos",
                "hold_agree_rad": "pos", "offset_max_m": "pos", "offset_half_s": "pos", "move_m": "pos", "move_rad": "pos",
                "parted_m": "pos", "parted_rad": "pos"},
        "landmarks": {"match_m": "pos", "range_m": "pos", "anchor_range_m": "pos", "anchor_n": "int", "anchor_spread_m": "pos",
                      "window_s": "pos", "min_n": "int", "spread_m": "pos", "deadband_m": "pos", "gain": "pos", "max_step_m": "pos"},
        "closure": {"agree_m": "pos"},
    },
    "error_budget": {"cliff_stop_m": "pos", "corridor_m": "pos", "drop_lethal_m": "pos", "drop_inflate_m": "pos", "edge_lethal_m": "pos",
                     "edge_inflate_m": "pos", "confirm_m": "pos", "glanced_m": "pos", "absorb_m": "pos", "hold_off_m": "pos",
                     "hold_detour": "pos", "beyond_m": "nums", "assoc_m": "pos", "unique_m": "pos",
                     # the operational design domain's floor and the measured terms it is compared with (ADR-0030 decision 2,
                     # RFC-0034 section 3.1): per environment, each term with its own record
                     "terms": Terms({name: TERM for name in TERM_NAMES})},
    "evaluator": {"fall_z_m": "pos", "drop_margin_m": "pos", "reached_m": "pos", "bounds_margin_m": "pos"},
    "anomalies": {"head_walk_pose": "num_map", "head_off_walk_rad": "pos", "head_off_walk_s": "pos", "state_stale_s": "pos",
                  "depth_stale_s": "pos", "room_disagrees_window_s": "pos", "room_disagrees_look_deg": "pos",
                  "room_disagrees_near_m": "pos", "room_disagrees_see_m": "pos", "room_disagrees_agree_m": "pos",
                  "room_disagrees_floor_slack_m": "pos", "unexplained_clear_m": "pos",
                  "refusal_burst_n": "int", "refusal_burst_moved_m": "pos", "same_place_moved_m": "pos", "same_place_gap_s": "pos"},
    "capabilities": "any",
    "guardrails": "any",
    "rates": {"state_hz": "pos", "map_hz": "pos", "max_state_hz": "pos"},
    # the robot's joints by name, in its own controller's order, and the body's limits its anomalies are raised at (phase 5 item 3
    # step 3): a joint's current and its tracking error held past a limit, the hottest servo, the control loop's rate
    "joints": {"names": "strs", "limits": {"current_ma": "pos", "current_s": "pos", "tracking_rad": "opt_pos", "tracking_s": "pos",
                                          "hot_c": "pos", "loop_min_hz": "pos", "loop_slow_s": "pos"}},
    # what the navigator stops a goal on beyond the body's limits (phase 5 B2): a battery under a percent for a time
    "health": {"battery_min_pct": "pos", "battery_low_s": "pos"},
    # where a brick's battery reads 0 % and 100 %, in millivolts, for a robot that reports volts and no percent (the LEGO bricks; Mission Control's
    # lego adapter turns the reading into a percent by it): both or neither, the empty below the full (checked in _check_numbers)
    "battery": {"empty_mv": "pos", "full_mv": "pos"},
    # the robot-side replacement for the truth guardrails (phase 5 B3): the trunk's tilt that is a fall, and how long it is held
    "robot_guards": {"fall_tilt_deg": "pos", "fall_s": "pos"},
    # the robot's parts that run beside the navigator, each with how its state is checked (checked in _check_subsystems)
    "subsystems": "any",
}
TOP = {"profile_version", "id", "label", "kind", "factsheet", "control", "plugins", "models", "variants", *SCHEMA}
REQUIRED = ("profile_version", "id", "label", "kind", "factsheet", "footprint", "locomotion", "plugins", "control")


def _is_number(v) -> bool:
    return isinstance(v, Real) and not isinstance(v, bool)


def _leaf(v, kind: str, where: str) -> None:
    if kind == "str":
        ok = isinstance(v, str) and bool(v)
    elif kind == "bool":
        ok = isinstance(v, bool)
    elif kind == "int":
        ok = isinstance(v, int) and not isinstance(v, bool) and v > 0
    elif kind == "pos":
        ok = _is_number(v) and v > 0
    elif kind == "opt_pos":
        ok = v is None or (_is_number(v) and v > 0)
    elif kind == "opt_num":
        ok = v is None or _is_number(v)
    elif kind == "opt_int":
        ok = v is None or (isinstance(v, int) and not isinstance(v, bool) and v > 0)
    elif kind == "opt_str":
        ok = v is None or (isinstance(v, str) and bool(v))
    elif kind == "nonneg":
        ok = _is_number(v) and v >= 0
    elif kind == "num":
        ok = _is_number(v)
    elif kind == "strs":
        ok = isinstance(v, list) and bool(v) and all(isinstance(s, str) and s for s in v)
    elif kind == "ints":
        ok = isinstance(v, list) and bool(v) and all(isinstance(s, int) and not isinstance(s, bool) for s in v)
    elif kind == "nums":
        ok = isinstance(v, list) and bool(v) and all(_is_number(s) and s > 0 for s in v)
    elif kind in ("pos_map", "num_map"):
        ok = isinstance(v, dict) and bool(v) and all(isinstance(k, str) and _is_number(x) and (kind == "num_map" or x > 0)
                                                     for k, x in v.items())
    else:
        raise AssertionError(f"{where}: kind {kind!r}")
    if not ok:
        want = {"str": "a non-empty string", "bool": "true or false", "int": "a whole number above 0", "pos": "a number above 0",
                "opt_pos": "a number above 0 or null", "opt_int": "a whole number above 0 or null",
                "opt_num": "a number or null",
                "opt_str": "a non-empty string or null",
                "nonneg": "a number, 0 or more", "num": "a number", "strs": "a list of strings", "ints": "a list of whole numbers",
                "nums": "a list of numbers above 0", "pos_map": "an object of numbers above 0",
                "num_map": "an object of numbers"}[kind]
        raise FormatError(f"{where} must be {want}, not {v!r}")


def _check(raw, schema, where: str) -> None:
    if schema == "any":
        return
    if isinstance(schema, Terms):
        _check_terms(raw, schema, where)
        return
    if not isinstance(raw, dict):
        raise FormatError(f"{where} must be an object")
    extra = set() if isinstance(schema, Sensors) else set(raw) - set(schema) - set(META) - {PROVENANCE}
    if extra:
        raise FormatError(f"{where}: unknown fields {sorted(extra)} (the fields are {sorted(schema)})")
    for k in META:
        if k in raw and not (isinstance(raw[k], str) and raw[k]):
            raise FormatError(f"{where}.{k} must be a non-empty string")
    for k, v in raw.items():
        if k in META or k == PROVENANCE:
            continue
        kind = schema.entry(k, v, where) if isinstance(schema, Sensors) else schema[k]
        if isinstance(kind, dict):
            _check(v, kind, f"{where}.{k}")
        else:
            _leaf(v, kind, f"{where}.{k}")
    _check_provenance(raw, schema, where)


def counted(raw: dict, schema, prefix: str = "") -> list:
    """The keys of a block's `provenance` (RFC-0044 section 4.1): each number the block holds, a list or a table of numbers as one entry
    under its key, a nested object with no `measured` under dotted keys (one with its own `measured` carries its own); a boolean, a text
    and an error-budget term's `n` are not counted."""
    if schema is TERM:
        return ["value"] if _is_number(raw.get("value")) else []
    out = []
    for k, v in raw.items():
        if k in META or k == PROVENANCE or isinstance(schema, Sensors):
            continue
        kind = schema.get(k) if isinstance(schema, dict) else None
        if isinstance(v, dict) and isinstance(kind, dict):
            if "measured" not in v:
                out += counted(v, kind, f"{prefix}{k}.")
        elif kind in ("pos_map", "num_map"):
            out.append(f"{prefix}{k}")
        elif _is_number(v) or (isinstance(v, list) and any(_is_number(x) for x in v)):
            out.append(f"{prefix}{k}")
    return out


def _check_provenance(raw: dict, schema, where: str) -> None:
    prov = raw.get(PROVENANCE)
    if isinstance(schema, (Sensors, Terms)) or schema == "any":
        if prov is not None:
            raise FormatError(f"{where}.provenance: not here (a sensor or a term carries its own)")
        return
    if prov is None:
        if "measured" in raw:
            missing = counted(raw, schema)
            if missing:
                raise FormatError(f"{where}.provenance.{missing[0]}: no kind (every number of a block with `measured` names where it came "
                                  f"from, one of {list(KINDS)}; missing {missing})")
        return
    if "measured" not in raw:
        raise FormatError(f"{where}.provenance: a block with no `measured` has none (its parent's covers it, under dotted keys)")
    if not isinstance(prov, dict):
        raise FormatError(f"{where}.provenance must be an object of number: kind")
    want = counted(raw, schema)
    stray = [k for k in prov if k not in want]
    if stray:
        raise FormatError(f"{where}.provenance.{stray[0]} is not a number of the block (the numbers are {want})")
    for k, kind in prov.items():
        if kind not in KINDS:
            raise FormatError(f"{where}.provenance.{k} is {kind!r}, not one of {list(KINDS)}")
    missing = [k for k in want if k not in prov]
    if missing:
        raise FormatError(f"{where}.provenance.{missing[0]}: no kind (every number of a block with `measured` names where it came from, "
                          f"one of {list(KINDS)}; missing {missing})")


def _numeric(v) -> bool:
    return _is_number(v) or (isinstance(v, list) and any(_is_number(x) for x in v)) or (
        isinstance(v, dict) and any(_is_number(x) for x in v.values()))


def _merge(base, over, schema, where: str, report: list, moved: list | None = None) -> dict:
    """base with `over` laid on it, key by key; every number the variant changes (or adds) is reported with its block's path, for
    the `measured` and `why` rule, and (`moved`) by its dotted path, for the rule that it names its kind in the variant's `provenance`."""
    out = copy.deepcopy(base)
    changed = False
    for k, v in over.items():
        if isinstance(schema, Sensors):
            sub = schema.entry(k, {**(out.get(k) or {}), **v}) if isinstance(v, dict) else None
        else:
            sub = schema.get(k) if isinstance(schema, dict) else None
        if k in META:
            out[k] = v
        elif k == PROVENANCE and isinstance(v, dict) and not isinstance(schema, Terms):
            out[k] = {**(out.get(k) if isinstance(out.get(k), dict) else {}), **v}      # key by key: the others keep the base's kinds
        elif isinstance(schema, Terms):
            out[k] = copy.deepcopy(v)                  # a term is whole: the variant's replaces the base's
        elif isinstance(sub, dict):
            out[k] = _merge(out.get(k, {}), v, sub, f"{where}.{k}", report, moved) if isinstance(v, dict) else v
        else:
            if _numeric(v) and out.get(k) != v:
                changed = True
                if moved is not None:
                    moved.append(f"{where}.{k}")
            out[k] = v
    if changed and not all(isinstance(over.get(m), str) and over.get(m) for m in META):
        report.append(where)
    return out


def merge_variant(raw: dict, variant: str) -> dict:
    """The profile as it is in one environment: the base with variants[variant] laid on it. Not validated here."""
    over = (raw.get("variants") or {}).get(variant)
    if over is None:
        raise FormatError(f"variants.{variant}: no such variant (the profile has {sorted(raw.get('variants') or {})})")
    base = {k: v for k, v in raw.items() if k != "variants"}
    unmeasured, moved = [], []
    out = base
    for k, v in over.items():
        sub = SCHEMA.get(k)
        if isinstance(sub, dict) and isinstance(v, dict):
            out = {**out, k: _merge(out.get(k, {}), v, sub, f"variants.{variant}.{k}", unmeasured, moved)}
        else:
            out = {**out, k: v}
        if k == "sensors" and isinstance(out[k], dict):
            out[k] = {i: e for i, e in out[k].items() if e is not None}      # null: the sensor is not in this environment
    if unmeasured:
        raise FormatError(f"{unmeasured[0]}: a number that differs between variants needs `measured` and `why` in its block "
                          f"(how it was measured, and what it fixed)")
    _check_moved(out, over, moved, f"variants.{variant}")
    return out


def _check_moved(merged: dict, over: dict, moved: list, where: str) -> None:
    """A number a variant changes or adds names its kind in the variant's own `provenance` (RFC-0044 section 4.1), in the block that
    holds it: the nearest enclosing block with `measured`, the number under its dotted key there. A block with none needs no kind."""
    for path in moved:
        parts = path[len(where) + 1:].split(".")
        nodes, node, owner = [], merged, None
        for i, part in enumerate(parts[:-1]):
            node = node.get(part) if isinstance(node, dict) else None
            if not isinstance(node, dict):
                break
            if "measured" in node:
                owner = i
        if owner is None:
            continue
        mine = over
        for part in parts[:owner + 1]:
            mine = mine.get(part) if isinstance(mine, dict) else None
        key = ".".join(parts[owner + 1:])
        if not (isinstance(mine, dict) and isinstance(mine.get(PROVENANCE), dict) and key in mine[PROVENANCE]):
            raise FormatError(f"{path}: a number a variant changes names its kind in the variant's own provenance "
                              f"({where}.{'.'.join(parts[:owner + 1])}.provenance.{key})")


def _check_odometry(odo: dict, where: str) -> None:
    """The odometry scale by speed (K8): the table's speeds are numbers (m/s, as strings: JSON keys), and `scale`, the one the map
    and mapd's pose are metred by, is the table's value at `at_speed_mps` (within 1 %): a table that disagrees with the scale
    it sits beside would put the belief and the map in different metres."""
    table = odo.get("by_speed")
    if table is None:
        return
    speeds = {}
    for k, v in table.items():
        try:
            speeds[float(k)] = v
        except ValueError:
            raise FormatError(f"{where}.by_speed: the speed {k!r} is not a number (m/s)") from None
        if float(k) <= 0:
            raise FormatError(f"{where}.by_speed: the speed {k!r} must be above 0 m/s")
    at = odo.get("at_speed_mps")
    if at is None:
        raise FormatError(f"{where}.at_speed_mps is required with by_speed (the speed `scale` was measured at)")
    if at not in speeds:
        raise FormatError(f"{where}.at_speed_mps {at:g} is not a speed of by_speed ({sorted(speeds)})")
    if "scale" in odo and abs(odo["scale"] - speeds[at]) > 0.01 * speeds[at]:
        raise FormatError(f"{where}.scale {odo['scale']:g} is not by_speed's {speeds[at]:g} at {at:g} m/s (within 1 %)")


def _check_numbers(p: dict, where: str) -> None:
    fs = parse_factsheet(p["factsheet"])
    pp = fs.get("physicalParameters") or {}
    loco = p["locomotion"]
    top, ang = pp.get("maximumSpeed"), pp.get("maximumAngularSpeed")
    cruise, slowest = loco.get("cruise_mps"), loco.get("slowest_mps")
    if top is not None and cruise is not None and cruise > top:
        raise FormatError(f"{where}.locomotion.cruise_mps {cruise:g} is above factsheet.physicalParameters.maximumSpeed {top:g}")
    if cruise is not None and slowest is not None and slowest > cruise:
        raise FormatError(f"{where}.locomotion.slowest_mps {slowest:g} is above locomotion.cruise_mps {cruise:g}")
    caution = (loco.get("pace") or {}).get("caution_mps")
    if caution is not None:
        if slowest is not None and caution < slowest:
            raise FormatError(f"{where}.locomotion.pace.caution_mps {caution:g} is below locomotion.slowest_mps {slowest:g}: the robot "
                              f"cannot walk that slowly")
        if cruise is not None and caution > cruise:
            raise FormatError(f"{where}.locomotion.pace.caution_mps {caution:g} is above locomotion.cruise_mps {cruise:g}")
    if ang is not None:
        for k in ("yaw_max_rad_s", "kick_rad_s", "hold_rad_s"):
            if k in loco and loco[k] > ang:
                raise FormatError(f"{where}.locomotion.{k} {loco[k]:g} is above factsheet.physicalParameters.maximumAngularSpeed {ang:g}")
    floor, kick = (loco.get("stand_turn") or {}).get("min_rad_s"), loco.get("kick_rad_s")
    if floor is not None and kick is not None and kick < floor:
        raise FormatError(f"{where}.locomotion.kick_rad_s {kick:g} is below locomotion.stand_turn.min_rad_s {floor:g}: a turn on the spot "
                          f"would not start from a stand")
    fp = p["footprint"]
    if "lethal_m" in fp and "radius_m" in fp and fp["radius_m"] > fp["lethal_m"]:
        raise FormatError(f"{where}.footprint.radius_m {fp['radius_m']:g} is above footprint.lethal_m {fp['lethal_m']:g}")
    if "inflate_m" in fp and "lethal_m" in fp and fp["lethal_m"] > fp["inflate_m"]:
        raise FormatError(f"{where}.footprint.lethal_m {fp['lethal_m']:g} is above footprint.inflate_m {fp['inflate_m']:g}")
    if "narrow_lethal_m" in fp and not fp.get("radius_m", 0) < fp["narrow_lethal_m"] <= fp.get("lethal_m", math.inf):
        raise FormatError(f"{where}.footprint.narrow_lethal_m {fp['narrow_lethal_m']:g} is not above footprint.radius_m and at most "
                          f"footprint.lethal_m")
    if "alert_m" in fp and fp["alert_m"] < fp.get("radius_m", 0):
        raise FormatError(f"{where}.footprint.alert_m {fp['alert_m']:g} is below footprint.radius_m {fp['radius_m']:g}: the evaluator's proximity "
                          f"alert (ADR-0029) is the ring beyond the circle that is the contact's and the navigator's")
    if "reach_m" in fp and not fp["reach_m"] > fp.get("radius_m", 0):
        raise FormatError(f"{where}.footprint.reach_m {fp['reach_m']:g} is not above footprint.radius_m {fp.get('radius_m', 0):g}: the walking "
                          f"reach (the navigator's sweep guard's disc) is beyond the standing circle")
    bat = p.get("battery")
    if bat is not None:
        if set(bat) - set(META) - {PROVENANCE} != {"empty_mv", "full_mv"}:
            raise FormatError(f"{where}.battery must name both empty_mv and full_mv, or the block be left out")
        if not bat["empty_mv"] < bat["full_mv"]:
            raise FormatError(f"{where}.battery.empty_mv {bat['empty_mv']:g} is not below battery.full_mv {bat['full_mv']:g}")
    _check_odometry((p.get("localisation") or {}).get("odometry") or {}, f"{where}.localisation.odometry")
    try:
        check_max_speed(p.get("guardrails") or [], fs)
    except FormatError as exc:
        raise FormatError(f"{where}.guardrails: {exc}") from None
    try:
        if "capabilities" in p:
            check_capabilities(p["capabilities"], p.get("guardrails") or [])
        if "rates" in p:
            check_rates(p["rates"])
    except FormatError as exc:
        raise FormatError(f"{where}: {exc}") from None


# Schema versions (the operator, 2026-12-03): one version is read, this reader's. When the shape changes, the version goes up and
# the existing files are converted once, in the same change; a reader never converts, and refuses any other version. Adding an
# optional block needs no new version; renaming or removing a field, or changing what a field holds, does.
SUBSYSTEM_CHECKS = ("socket", "none")      # socket: the named socket of this machine (the host or installation file) answers


def _check_version(raw) -> None:
    if not isinstance(raw, dict) or "profile_version" not in raw:
        raise FormatError("profile: profile_version is required")
    v = raw["profile_version"]
    if not (isinstance(v, int) and not isinstance(v, bool)) or v != PROFILE_VERSION:
        raise FormatError(f"profile.profile_version is {v!r}; this reader reads version {PROFILE_VERSION} only (a file in another "
                          f"version is converted once, by the change that made the new one)")


def _min_passage_width(p: dict) -> float:
    """The duck's floor (ADR-0030, RFC-0034 section 3.1): twice the walking reach plus the plan loss, to the nearest 0.01 m."""
    return round(2 * (p["footprint"]["reach_m"] + p["error_budget"]["terms"]["plan_loss_m"]["value"]), 2)


# A `derived` value is a function of the merged profile, kept here (RFC-0044 section 4.1), and checked equal to it: dotted path of the
# value (the number's key in its block's provenance at the end) -> its function. `slowest_mps` and `pivot_done_deg` are `chosen`: the
# NXT's slowest is a third of its cruise, but the EV3's 0.17 is not 0.497 / 3.
DERIVED = {"error_budget.terms.min_passage_width_m.value": _min_passage_width}


def _derived_paths(node, prefix: str = ""):
    """The dotted path of every number whose kind is `derived`, in a (merged) profile."""
    if not isinstance(node, dict):
        return
    for k, v in (node.get(PROVENANCE) or {}).items() if isinstance(node.get(PROVENANCE), dict) else ():
        if v == "derived":
            yield f"{prefix}{k}"
    for k, v in node.items():
        if k != PROVENANCE:
            yield from _derived_paths(v, f"{prefix}{k}.")


def _check_derived(p: dict, where: str) -> None:
    for path in _derived_paths(p):
        fn = DERIVED.get(path)
        if fn is None:
            raise FormatError(f"{where}.{path}: kind `derived` has no function in runfile.profile.DERIVED (a derived value is a function of "
                              f"the profile, kept in code; the others are `chosen` or `assumed`)")
        node = p
        for part in path.split("."):
            node = node[part]
        try:
            want = fn(p)
        except (KeyError, TypeError):
            raise FormatError(f"{where}.{path}: kind `derived`, but the numbers its function reads are not in the profile") from None
        if abs(node - want) > 1e-9:
            raise FormatError(f"{where}.{path} is {node:g}, kind `derived`, but its function of the profile is {want:g}")


def _check_subsystems(subs, where: str) -> None:
    if not isinstance(subs, list):
        raise FormatError(f"{where} must be a list of the robot's parts")
    names = set()
    for i, s in enumerate(subs):
        w = f"{where}[{i}]"
        if not isinstance(s, dict):
            raise FormatError(f"{w} must be an object")
        extra = set(s) - {"name", "what", "check", "logs", "conflicts", *META}
        if extra:
            raise FormatError(f"{w}: unknown fields {sorted(extra)} (the fields are name, what, check, logs, conflicts)")
        if not (isinstance(s.get("name"), str) and s["name"]):
            raise FormatError(f"{w}.name must be a non-empty string")
        if s["name"] in names:
            raise FormatError(f"{w}.name {s['name']!r} is listed twice")
        names.add(s["name"])
        check = s.get("check")
        if not (isinstance(check, dict) and check.get("kind") in SUBSYSTEM_CHECKS):
            raise FormatError(f"{w}.check must be an object whose kind is one of {list(SUBSYSTEM_CHECKS)}")
        if check["kind"] == "socket" and not (isinstance(check.get("socket"), str) and check["socket"]):
            raise FormatError(f"{w}.check.socket must name one of the machine's sockets (robot, depth, map, gate, camera)")
        for k in ("what", "logs"):
            if k in s and not (isinstance(s[k], str) and s[k]):
                raise FormatError(f"{w}.{k} must be a non-empty string")
        if "conflicts" in s and not (isinstance(s["conflicts"], list) and all(isinstance(c, str) and c for c in s["conflicts"])):
            raise FormatError(f"{w}.conflicts must be a list of other parts' names")


def _check_one(p: dict, where: str) -> None:
    extra = set(p) - TOP
    if extra:
        raise FormatError(f"{where}: unknown fields {sorted(extra)} (the fields are {sorted(TOP)})")
    for k in REQUIRED:
        if k not in p:
            raise FormatError(f"{where}: {k} is required")
    if p["profile_version"] != PROFILE_VERSION:
        raise FormatError(f"{where}.profile_version is {p['profile_version']!r}; this reader knows version {PROFILE_VERSION}")
    if "subsystems" in p:
        _check_subsystems(p["subsystems"], f"{where}.subsystems")
    for k in ("id", "label", "kind"):
        if not (isinstance(p[k], str) and p[k]):
            raise FormatError(f"{where}.{k} must be a non-empty string")
    parse_factsheet(p["factsheet"])
    if not isinstance(p["control"], dict):
        raise FormatError(f"{where}.control must be an object")
    parse_control(p["control"])
    for k, schema in SCHEMA.items():
        if k in p:
            _check(p[k], schema, f"{where}.{k}")
    plugins = p["plugins"]
    if not isinstance(plugins, dict):
        raise FormatError(f"{where}.plugins must be an object of interface: name@version")
    extra = set(plugins) - set(INTERFACES)
    if extra:
        raise FormatError(f"{where}.plugins: unknown interfaces {sorted(extra)} (the interfaces are {list(INTERFACES)})")
    for k, v in plugins.items():
        if k == "local_controller" and isinstance(v, str) and LEARNED.match(v):
            continue
        if not (isinstance(v, str) and PLUGIN.match(v)):
            raise FormatError(f"{where}.plugins.{k} must be name@version (for example duck-walk@1), not {v!r}")
    _check_models(plugins, p.get("models"), where)
    for block, interface in NEEDS.items():
        if block in p and interface not in plugins:
            raise FormatError(f"{where}.plugins: the {block} block needs a {interface} plugin")
    drive = (p.get("body") or {}).get("drive")
    if drive is not None and drive not in DRIVES:
        raise FormatError(f"{where}.body.drive must be one of {sorted(DRIVES)}, not {drive!r}")
    _check_numbers(p, where)
    _check_derived(p, where)


def _check_models(plugins: dict, models, where: str) -> None:
    """`models` holds the full sha256 of each learned plugin the profile names, so loading can refuse another file (ADR-0028 decision 2,
    RFC-0033 open question 1): {"local_controller": {"sha256": "<64 hex>"}}, its first 8 the plugin's name after `learned@`."""
    if models is None:
        models = {}
    if not isinstance(models, dict) or set(models) - set(INTERFACES):
        raise FormatError(f"{where}.models must be an object of interface: {{sha256}}, not {models!r}")
    for k, entry in models.items():
        if not isinstance(entry, dict) or not {"sha256"} <= set(entry) <= {"sha256", "options"} or not (
                isinstance(entry["sha256"], str) and SHA256.match(entry["sha256"])):
            raise FormatError(f"{where}.models.{k} must be {{\"sha256\": <64 lowercase hex>, \"options\": optional}}, not {entry!r}")
        options = entry.get("options")
        if "options" in entry and not (isinstance(options, dict) and set(options) <= set(MODEL_OPTIONS)
                                       and all(isinstance(o, bool) for o in options.values())):
            raise FormatError(f"{where}.models.{k}.options must be an object of booleans named among {list(MODEL_OPTIONS)}, not {options!r}")
        named = plugins.get(k)
        if not (isinstance(named, str) and LEARNED.match(named) and named[len("learned@"):] == entry["sha256"][:8]):
            raise FormatError(f"{where}.models.{k}: sha256 {entry['sha256'][:8]}... belongs to plugins.{k} learned@{entry['sha256'][:8]}, "
                              f"which names {named!r}")
    for k, named in plugins.items():
        if isinstance(named, str) and LEARNED.match(named) and k not in models:
            raise FormatError(f"{where}.plugins.{k} {named} needs its model's full sha256 in models.{k}.sha256")


def validate_profile(raw) -> dict:
    """The profile, validated: the base, then every variant merged on it and validated again. Returns it. ProfileError names the
    path and what is wrong."""
    if not isinstance(raw, dict):
        raise FormatError("the profile must be an object")
    _check_version(raw)
    variants = raw.get("variants", {})
    if not isinstance(variants, dict) or set(variants) - set(ENVIRONMENTS):
        raise FormatError(f"variants: must be an object with {list(ENVIRONMENTS)} as its keys, not {variants!r}")
    for k, v in variants.items():
        if not isinstance(v, dict):
            raise FormatError(f"variants.{k} must be an object")
        for sub in v:
            if sub not in SCHEMA and sub not in ("factsheet", "control", "plugins", "models"):
                raise FormatError(f"variants.{k}: {sub} is not a block a variant may change")
    _check_one({k: v for k, v in raw.items() if k != "variants"}, "profile")
    for name in variants:
        merged = merge_variant(raw, name)
        _check_one(merged, f"variants.{name} merged")
        named = merged["plugins"].get("local_controller")
        if name == "real" and isinstance(named, str) and LEARNED.match(named):
            raise FormatError(f"variants.real merged: plugins.local_controller {named}: a learned controller is the simulator's until the "
                              f"real-robot safety review (ADR-0028 decision 6)")
    return raw


class Profile:
    """A validated profile in one environment, read by attribute: `profile.footprint.radius_m`. A block is a Profile, a leaf its value
    (a table of numbers, `by_speed`, stays a plain dict). `data` is the merged dict."""

    def __init__(self, data: dict, variant: str | None = None):
        self.data, self.variant = data, variant

    def __getattr__(self, name: str):
        d = self.__dict__.get("data")
        if d is None or name not in d:
            raise AttributeError(name)
        v = d[name]
        return Profile(v, self.variant) if isinstance(v, dict) and name not in ("by_speed", "walk_command", "head_walk_pose") else v

    def get(self, path: str, default=None):
        """A value by its dotted path, for example "locomotion.cruise_mps"."""
        v = self.data
        for part in path.split("."):
            if not isinstance(v, dict) or part not in v:
                return default
            v = v[part]
        return v


def numbers(data: dict, prefix: str = ""):
    """(dotted path, value) of every number in a profile dict, lists and tables of numbers by index or key, `measured`/`why` skipped."""
    for k, v in data.items():
        path = f"{prefix}{k}"
        if k in META or k in ("variants",):
            continue
        if isinstance(v, dict):
            yield from numbers(v, f"{path}.")
        elif isinstance(v, list):
            for i, x in enumerate(v):
                if _is_number(x):
                    yield f"{path}[{i}]", x
        elif _is_number(v):
            yield path, v


def canonical(raw: dict) -> str:
    """The profile as one canonical JSON text (validated, then as stored; keys sorted, no spaces): what the checksum hashes."""
    validate_profile(raw)
    return json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def checksum(raw: dict) -> str:
    """A profile's identity across machines (phase 5 step 1): sha256 of its canonical JSON. 0.30 and 0.3 are one number, so one
    checksum; key order and spacing do not count; any changed value does, `label`, `measured` and `why` included."""
    return "sha256:" + hashlib.sha256(canonical(raw).encode()).hexdigest()


def load_profile(path, variant: str) -> Profile:
    """The profile file at path, validated, in the named environment (`sim` or `real`)."""
    raw = validate_profile(json.loads(Path(path).read_text()))
    return Profile(merge_variant(raw, variant), variant)
