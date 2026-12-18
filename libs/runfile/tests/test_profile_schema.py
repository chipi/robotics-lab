"""A profile's schema rules that phase 5 added (step 1, the architecture review of 2026-11-22): the checksum (its identity across
machines), the schema-version policy (older versions migrated, never refused; newer refused), the `joints` and `subsystems`
blocks, and the profile holding no machine's addresses. A small profile of its own, no robot's package.
Run: cd libs/runfile && uv run python tests/test_profile_schema.py"""

import copy
import hashlib
import json

from helpers import Checks
from runfile import profile as P
from runfile.profile import FormatError, canonical, checksum, validate_profile

check = Checks("PROFILE SCHEMA")

BASE = {
    "profile_version": 4, "id": "rover", "label": "A test rover", "kind": "rover",
    "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                  "physicalParameters": {"maximumSpeed": 0.5, "maximumAngularSpeed": 2.0}},
    "control": {"deadman_s": 0.5, "lease_s": 20.0, "takeover": []},
    "footprint": {"radius_m": 0.1, "height_m": 0.2},
    "locomotion": {"cruise_mps": 0.3},
    "plugins": {"locomotion": "wheels@1"},
    "joints": {"names": ["left_wheel", "right_wheel"]},
    "subsystems": [{"name": "base", "what": "the motor board", "check": {"kind": "socket", "socket": "robot"}},
                   {"name": "camera", "check": {"kind": "none"}}],
    "variants": {"sim": {}, "real": {}},
}


def refused(raw, why):
    try:
        validate_profile(raw)
    except FormatError as e:
        return why in str(e), str(e)
    return False, "accepted"


check("the small profile validates", validate_profile(copy.deepcopy(BASE)) is not None)

# body.drive: what a wheeled robot's drive is made of, for what its parts are called (the Body tab: "Left track", "Left wheel")
for drive in ("tracks", "wheels"):
    check(f"must fail: body.drive {drive} is accepted (additive, no version: ADR-0034 decision 3)", validate_profile({**copy.deepcopy(BASE), "body": {"description": "rover", "urdf": "robot.urdf", "drive": drive}}) is not None)
check("must fail: body.drive is tracks or wheels, not legs", refused({**copy.deepcopy(BASE), "body": {"description": "rover", "urdf": "robot.urdf", "drive": "legs"}}, "body.drive")[0])

# the checksum
a = checksum(copy.deepcopy(BASE))
reordered = json.loads(json.dumps(BASE, sort_keys=True))
check("the checksum is the canonical JSON's sha256, written sha256:<hex>", a.startswith("sha256:") and len(a) == 71, a)
check("key order and spacing do not change it", checksum(reordered) == a)
same_number = copy.deepcopy(BASE)
same_number["locomotion"]["cruise_mps"] = 0.30
check("0.30 and 0.3 are one number: one checksum", checksum(same_number) == a)
changed = copy.deepcopy(BASE)
changed["locomotion"]["cruise_mps"] = 0.31
check("any changed value changes it", checksum(changed) != a)
check("the canonical text has no spaces and sorted keys", ", " not in canonical(BASE) and canonical(BASE).startswith('{"control"'))
for name, edit in (("label", lambda p: p.__setitem__("label", "Another rover")),
                   ("measured", lambda p: p["locomotion"].update(cruise_mps=0.3, measured="2026-11-22, a tape", provenance={"cruise_mps": "assumed"})),
                   ("why", lambda p: p["locomotion"].update(why="the walk's own"))):
    noted = copy.deepcopy(BASE)
    edit(noted)
    check(f"a changed {name} changes it too (a note is part of the identity)", checksum(noted) != a)

# schema versions
newer = copy.deepcopy(BASE)
newer["profile_version"] = P.PROFILE_VERSION + 1
ok, why = refused(newer, f"reads version {P.PROFILE_VERSION} only")
check("a profile newer than the reader is refused, saying which it reads", ok, why)
for bad in (0, "1", True, None, 1.0):
    b = copy.deepcopy(BASE)
    b["profile_version"] = bad
    ok, why = refused(b, f"reads version {P.PROFILE_VERSION} only")
    check(f"profile_version {bad!r} is refused", ok, why)

older = copy.deepcopy(BASE)
older["profile_version"] = P.PROFILE_VERSION - 1
ok, why = refused(older, f"reads version {P.PROFILE_VERSION} only")
check("must fail: a profile in an older version is refused, not converted (one version is read; files are converted once)", ok, why)

# the new blocks
for mutate, why, name in (
        (lambda p: p.__setitem__("subsystems", {"name": "x"}), "must be a list", "subsystems not a list"),
        (lambda p: p["subsystems"].append({"name": "base", "check": {"kind": "none"}}), "listed twice", "a part listed twice"),
        (lambda p: p["subsystems"][0].__setitem__("check", {"kind": "ping"}), "kind is one of", "an unknown check"),
        (lambda p: p["subsystems"][0].__setitem__("check", {"kind": "socket"}), "must name one of the machine's sockets", "a socket check with no socket"),
        (lambda p: p["subsystems"][0].__setitem__("host", "x"), "unknown fields", "an unknown field in a part"),
        (lambda p: p["joints"].__setitem__("names", "left_wheel"), "joints.names", "joint names not a list"),
        (lambda p: p.__setitem__("adapter", {"type": "x", "observatory": "http://127.0.0.1:8070"}), "unknown fields", "a machine's adapter in the profile")):
    p = copy.deepcopy(BASE)
    mutate(p)
    ok, why_ = refused(p, why)
    check(f"refused: {name}", ok, why_)

# the rules Mission Control's robot file had alone, now the profile's too (one set: a valid profile is a robot Mission Control runs)
CAPS = {"guardrails": ["max_speed"], "description": "a rover"}
for name, extra, why in (
        ("a state rate above the robot's limit", {"rates": {"state_hz": 20.0, "max_state_hz": 10.0}}, "above the robot's limit"),
        ("a rate that is not above 0", {"rates": {"map_hz": 0}}, "rates.map_hz must be a number above 0"),
        ("a capability key that is not one", {"capabilities": {**CAPS, "teleport": True}}, "capabilities keys are"),
        ("a guardrail of its own it cannot check", {"capabilities": {**CAPS, "guardrails": []},
                                                    "guardrails": [{"name": "max_speed", "mps": 0.2}]}, "not in capabilities.guardrails"),
        ("guardrails as names, not objects", {"guardrails": ["max_speed"]}, "guardrails is a list of objects"),
        ("a guardrail with no name", {"guardrails": [{"mps": 0.2}]}, "guardrails is a list of objects"),
        ("guardrails an object, not a list", {"guardrails": {"name": "max_speed", "mps": 0.2}}, "guardrails is a list of objects"),
        ("capabilities.guardrails not a list", {"capabilities": {**CAPS, "guardrails": "max_speed"}}, "capabilities.guardrails is a list")):
    ok, why_ = refused({**copy.deepcopy(BASE), **extra}, why)
    check(f"refused: {name}", ok, why_)
check("rates and capabilities within the rules validate", validate_profile({**copy.deepcopy(BASE), "capabilities": CAPS,
                                                                            "guardrails": [{"name": "max_speed", "mps": 0.2}],
                                                                            "rates": {"state_hz": 5.0}}) is not None)

# --- the sensors block describes every robot (phase 5 E4): an id per sensor, a kind, a source; the duck's two named blocks unchanged ---
TOF = {"fov_deg": 45.0, "rows": 8, "cols": 8, "range_m": 3.0, "mount": {"pitch_offset_deg": 0.0, "range_kind": "perpendicular"}}
NXT = {"ultrasonic": {"kind": "range", "port": "4", "source": "nxt-web", "range_m": 2.55}, "colour": {"kind": "colour", "port": "3", "source": "nxt-web"}}
# A TurtleBot3 Burger as ROBOTIS ships it (see docs/wip/SENSORS-VS-ROS.md for each number's source): the LDS-01 as turtlebot3_gazebo's
# model.sdf and hls_lfcd_lds_driver publish it (range 0.12 to 3.5 m, 360 rays of 1 degree from 0 to 359, 5 Hz); mounts are the
# URDF's base_link joints (rpy 0); the IMU noise is the Gazebo model's stddev (the real driver publishes no covariance); the
# OpenCR's IMU and the joint-state-driven odometry both run at 20 Hz (turtlebot3_node's 50 ms timer); odom -> base_footprint.
TURTLE = {"lidar": {"kind": "scan2d", "source": "ros:/scan", "frame": "base_scan", "rate_hz": 5.0, "range_min_m": 0.12, "range_m": 3.5,
                    "fov_deg": 360.0, "samples": 360, "angle_min_deg": 0.0, "angle_max_deg": 359.0, "angle_increment_deg": 1.0,
                    "mount": {"x_m": -0.032, "y_m": 0.0, "z_m": 0.172, "yaw_deg": 0.0}, "noise": {"range_m": 0.01}},
          "imu": {"kind": "imu", "source": "ros:/imu", "frame": "imu_link", "rate_hz": 20.0, "orientation": True,
                  "mount": {"x_m": -0.032, "y_m": 0.0, "z_m": 0.068}, "noise": {"gyro_rad_s": 2e-4, "accel_mps2": 1.7e-2}},
          "odom": {"kind": "odometry", "source": "ros:/odom", "frame": "odom", "child_frame": "base_footprint", "rate_hz": 20.0}}
# The Waffle Pi's camera (the Burger has none): turtlebot3_gazebo's model 640x480 R8G8B8 at 30 Hz, horizontal fov 1.085595 rad
CAMERA = {"kind": "image", "source": "ros:/camera/image_raw", "frame": "camera_rgb_optical_frame", "rate_hz": 30.0, "width_px": 640,
          "height_px": 480, "hfov_deg": 62.2, "encoding": "rgb8"}


def with_sensors(sensors, plugin="range@1", variants=None):
    p = copy.deepcopy(BASE)
    p.update(sensors=copy.deepcopy(sensors), plugins={**p["plugins"], "range_sensing": plugin})
    if variants is not None:
        p["variants"] = variants
    return p


check("the duck's shape is unchanged: tof8x8 by its own name, no kind, validates", validate_profile(with_sensors({"tof8x8": TOF})) is not None)
check("looking@none is a plugin name (a robot that cannot look, RFC-0038 step 7), with no version",
      validate_profile({**BASE, "plugins": {**BASE["plugins"], "looking": "looking@none"}}) is not None)
check("must fail: @none is looking's alone: another plugin with no version is refused",
      refused({**BASE, "plugins": {**BASE["plugins"], "locomotion": "wheels@none"}}, "plugins.locomotion")[0])
check("must fail: the NXT's two sensors (a range, a colour) are a sensors block, each with its id, kind, port and source",
      validate_profile(with_sensors(NXT, "range1d@1"))["sensors"]["ultrasonic"]["range_m"] == 2.55)
check("must fail: a TurtleBot3 Burger's lidar, IMU and odometry fit with no rename: ids of the robot's own, kinds the schema names",
      sorted(validate_profile(with_sensors(TURTLE, "scan2d@1"))["sensors"]) == ["imu", "lidar", "odom"])
check("must fail: a scan carries ROS's angle_min, angle_max, angle_increment and range_min, so a 0..359 degree scan is not a 360 fov",
      validate_profile(with_sensors(TURTLE, "scan2d@1"))["sensors"]["lidar"]["angle_max_deg"] == 359.0)
check("must fail: odometry names its child frame (odom -> base_footprint), the IMU says it gives an orientation",
      validate_profile(with_sensors(TURTLE, "scan2d@1"))["sensors"]["odom"]["child_frame"] == "base_footprint")
check("must fail: a camera (the Waffle Pi's) names its optical frame and its encoding",
      validate_profile(with_sensors({"camera": CAMERA}, "scan2d@1"))["sensors"]["camera"]["encoding"] == "rgb8")
check("must fail: a range and a depth image have a minimum range as ROS's Range and depth cameras do",
      validate_profile(with_sensors({"sonar": {"kind": "range", "range_min_m": 0.02, "range_m": 2.55},
                                     "depth": {"kind": "depth_image", "range_min_m": 0.3, "range_m": 5.0}}))["sensors"]["depth"]["range_min_m"] == 0.3)
check("a range sensor carries its reflex (RFC-0038 step 9): reflex_ahead_m, reflex_margin_m (0 allowed), emergency_mm",
      validate_profile(with_sensors({"us": {"kind": "range", "reflex_ahead_m": 0.35, "reflex_margin_m": 0.0, "emergency_mm": 150}}))["sensors"]["us"]["emergency_mm"] == 150)
check("must fail: a range sensor's reflex_ahead_m and emergency_mm are above 0, its margin is not negative",
      all(refused(with_sensors({"us": {"kind": "range", k: v}}), k)[0] for k, v in (("reflex_ahead_m", 0), ("emergency_mm", -1), ("reflex_margin_m", -0.1))))
check("must fail: the reflex belongs to a range sensor (a colour sensor has none)", refused(with_sensors({"c": {"kind": "colour", "emergency_mm": 150}}), "unknown fields")[0])
check("must fail: an angle of a scan is a number (a negative start angle is fine), an increment is above 0",
      refused(with_sensors({"lidar": {"kind": "scan2d", "angle_increment_deg": -1.0}}), "angle_increment_deg")[0]
      and validate_profile(with_sensors({"lidar": {"kind": "scan2d", "angle_min_deg": -180.0, "angle_max_deg": 179.0}})) is not None)
check("must fail: odometry's child frame belongs to odometry only (an IMU has no child frame)",
      refused(with_sensors({"imu": {"kind": "imu", "child_frame": "x"}}), "unknown fields")[0])
check("one block holds the duck's named sensor beside declared ones", validate_profile(with_sensors({"tof8x8": TOF, **NXT})) is not None)
check("must fail: a kind the schema does not know is refused, naming it", refused(with_sensors({"x": {"kind": "sonar9"}}), "sonar9")[0])
check("must fail: a field the kind does not have is refused (a scan has no `rows`)", refused(with_sensors({"lidar": {"kind": "scan2d", "rows": 8}}), "unknown fields")[0])
check("must fail: a sensor with no kind whose id is not a kind is refused", refused(with_sensors({"lidar": {"source": "ros:/scan"}}), "kind")[0])
check("must fail: a number of a sensor must be a number above 0", refused(with_sensors({"lidar": {"kind": "scan2d", "range_m": -1}}), "range_m")[0])
check("must fail: the block still needs a range_sensing plugin", refused({**with_sensors(NXT), "plugins": {"locomotion": "wheels@1"}}, "range_sensing")[0])
check("must fail: a sensor's mount is checked", refused(with_sensors({"lidar": {"kind": "scan2d", "mount": {"x_m": "left"}}}), "mount")[0])
noisy = {"sim": {"sensors": {"lidar": {"noise": {"range_m": 0.0}}}}, "real": {}}
check("must fail: a noise that differs between variants needs measured and why in the sensor's block",
      refused(with_sensors(TURTLE, "scan2d@1", noisy), "measured")[0])
LIDAR_KINDS = {k: "assumed" for k in ("rate_hz", "range_min_m", "range_m", "fov_deg", "samples", "angle_min_deg", "angle_max_deg",
                                      "angle_increment_deg", "mount.x_m", "mount.z_m", "mount.yaw_deg", "noise")}    # `y_m` 0.0 is a number too
LIDAR_KINDS["mount.y_m"] = "assumed"
noisy["sim"]["sensors"]["lidar"].update(measured="spike 2026-11", why="the Gazebo plugin's own noise is off", provenance=LIDAR_KINDS)
check("... and with them it validates, and the merged sim lidar has the variant's noise",
      P.merge_variant(validate_profile(with_sensors(TURTLE, "scan2d@1", noisy)), "sim")["sensors"]["lidar"]["noise"] == {"range_m": 0.0})
gone = {"sim": {"sensors": {"colour": None}}, "real": {}}
v = validate_profile(with_sensors(NXT, "range1d@1", gone))
check("must fail: a variant says a sensor does not exist there with null: the sim has no colour sensor, the real one has both",
      sorted(P.merge_variant(v, "sim")["sensors"]) == ["ultrasonic"] and sorted(P.merge_variant(v, "real")["sensors"]) == ["colour", "ultrasonic"])
check("must fail: null is for a variant only: the base cannot say a sensor is null", refused(with_sensors({"colour": None}), "colour")[0])
check("the sensors read by attribute as ever: profile.sensors.tof8x8.fov_deg, and a declared one by its id",
      P.Profile(P.merge_variant(validate_profile(with_sensors({"tof8x8": TOF, **NXT})), "real")).sensors.ultrasonic.port == "4")


def with_control(**kw):
    raw = copy.deepcopy(BASE)
    raw["control"].update(kw)
    return raw


# the gate's open methods: the robot's own reads (RFC-0033 gap 5)
check("control.open_methods absent: the robot has no reads of its own", P.parse_control(BASE["control"])["open_methods"] == [])
check("control.open_methods lists the robot's own reads",
      P.parse_control(with_control(open_methods=["tof.frame"])["control"])["open_methods"] == ["tof.frame"])
check("must fail: a move cannot be an open method", *refused(with_control(open_methods=["robot.move"]), "robot.move"))
check("must fail: the lease's own methods are the gate's, not a read", *refused(with_control(open_methods=["gate.acquire"]), "gate.acquire"))
check("must fail: open_methods is a list of names", *refused(with_control(open_methods="tof.frame"), "list of method names"))
duck = P.open_methods(P.Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json")
check("the duck's profile names Pollen's reads, which its gate passes without a lease",
      {"robot.subscribe", "tof.frame", "robot.modelApi", "pad.status"} <= set(duck), duck)


def with_footprint(**kw):
    raw = copy.deepcopy(BASE)
    raw["footprint"].update(kw)
    return raw


# the proximity alert's own distance (ADR-0029): footprint.alert_m, beside radius_m, which stays the contact's and the navigator's
check("footprint.alert_m is optional: the small profile has none and validates", "alert_m" not in BASE["footprint"] and validate_profile(copy.deepcopy(BASE)))
check("footprint.alert_m above radius_m validates and reads by attribute",
      P.Profile(validate_profile(with_footprint(alert_m=0.13))).footprint.alert_m == 0.13)
check("footprint.alert_m equal to radius_m is fine (the alert is the circle)", validate_profile(with_footprint(alert_m=0.1)) is not None)
check("must fail: footprint.alert_m below radius_m is refused (the alert would be inside the contact's circle)",
      *refused(with_footprint(alert_m=0.09), "alert_m 0.09 is below footprint.radius_m 0.1"))
check("must fail: footprint.alert_m is a number above 0", *refused(with_footprint(alert_m="far"), "profile.footprint.alert_m"))
check("must fail: footprint.alert_m is not 0", *refused(with_footprint(alert_m=0), "profile.footprint.alert_m"))

# the walking reach (the navigator's --nav-fix sweep-guard): footprint.reach_m, a number above radius_m, the standing circle
check("footprint.reach_m is optional: the small profile has none and validates", "reach_m" not in BASE["footprint"] and validate_profile(copy.deepcopy(BASE)))
check("footprint.reach_m above radius_m validates and reads by attribute",
      P.Profile(validate_profile(with_footprint(reach_m=0.1175))).footprint.reach_m == 0.1175)
check("must fail: footprint.reach_m equal to radius_m is refused (the reach is beyond the standing circle)",
      *refused(with_footprint(reach_m=0.1), "reach_m 0.1 is not above footprint.radius_m 0.1"))
check("must fail: footprint.reach_m below radius_m is refused", *refused(with_footprint(reach_m=0.09), "reach_m 0.09 is not above footprint.radius_m 0.1"))
check("must fail: footprint.reach_m is a number above 0", *refused(with_footprint(reach_m="far"), "profile.footprint.reach_m"))
check("must fail: footprint.reach_m is not 0", *refused(with_footprint(reach_m=0), "profile.footprint.reach_m"))

# the battery's span (a LEGO brick reports millivolts): both limits or neither, the empty below the full
BAT = {"empty_mv": 6000, "full_mv": 8400, "measured": "assumed", "why": "the percent's span", "provenance": {"empty_mv": "assumed", "full_mv": "assumed"}}
with_battery = lambda **over: {**copy.deepcopy(BASE), "battery": {**BAT, **over}}      # noqa: E731
check("a battery block validates and reads by attribute", P.Profile(validate_profile(with_battery())).battery.full_mv == 8400)
check("the battery block is optional: the small profile has none", "battery" not in BASE and validate_profile(copy.deepcopy(BASE)))
check("must fail: a battery whose empty is not below its full is refused", *refused(with_battery(empty_mv=8400), "empty_mv 8400 is not below battery.full_mv 8400"))
check("must fail: a battery limit is a number above 0", *refused(with_battery(empty_mv=0), "profile.battery.empty_mv"))
check("must fail: a battery block with only one limit is refused",
      *refused({**copy.deepcopy(BASE), "battery": {"empty_mv": 6000}}, "must name both empty_mv and full_mv"))
check("must fail: an unknown battery field is refused", *refused(with_battery(half_mv=7000), "unknown fields ['half_mv']"))
check("the battery's limits change the checksum", checksum(with_battery()) != checksum(with_battery(empty_mv=6100)))

# --- RFC-0044 step 2: `provenance`, the per-number map of where a value came from (profile_version 4) ----------------------------------
# A block with `measured` names each number's kind; a nested object with no `measured` is covered by its parent under dotted keys, one with
# its own carries its own; a list or a table is one entry; an error-budget term names `value` only.
V = P.PROFILE_VERSION
check("the reader is at profile_version 4 (provenance, RFC-0044 step 2)", V == 4, V)
KINDS = ("real-measured", "sim-measured", "datasheet", "derived", "chosen", "assumed")
check("the kinds are the RFC's six", tuple(getattr(P, "KINDS", ())) == KINDS)


def prov(extra=None, **blocks):
    """BASE at version 4 with the locomotion block carrying `measured`, and its provenance."""
    p = copy.deepcopy(BASE)
    p["profile_version"] = 4
    p["locomotion"] = {"cruise_mps": 0.3, "slowest_mps": 0.1, "yaw_gain": 2.0, "measured": "assumed", "why": "a test",
                       "provenance": {"cruise_mps": "assumed", "slowest_mps": "chosen", "yaw_gain": "chosen"}}
    p.update(copy.deepcopy(blocks))
    if extra:
        extra(p)
    return p


check("a block with `measured` and a kind for every number validates", validate_profile(prov()) is not None)

# missing entry: refused, naming the path
ok, why = refused(prov(extra=lambda p: p["locomotion"]["provenance"].pop("slowest_mps")), "profile.locomotion.provenance.slowest_mps")
check("missing entry: a number with no entry is refused, naming its path", ok, why)
ok, why = refused(prov(extra=lambda p: p["locomotion"].pop("provenance")), "profile.locomotion.provenance.cruise_mps")
check("missing entry: a block with `measured` and no provenance is refused, naming its path", ok, why)

# unknown kind
ok, why = refused(prov(extra=lambda p: p["locomotion"]["provenance"].__setitem__("cruise_mps", "guess")), "guess")
check("unknown kind: \"cruise_mps\": \"guess\" is refused", ok and "cruise_mps" in why, why)
check("unknown kind: a kind that is not a string is refused",
      refused(prov(extra=lambda p: p["locomotion"]["provenance"].__setitem__("cruise_mps", 3)), "cruise_mps")[0])
check("provenance must be an object", refused(prov(extra=lambda p: p["locomotion"].__setitem__("provenance", ["assumed"])), "provenance")[0])
for kind in KINDS:
    if kind == "derived":
        continue
    got = validate_profile(prov(extra=lambda p, k=kind: p["locomotion"]["provenance"].__setitem__("yaw_gain", k)))
    check(f"every kind but derived is accepted: {kind}", got is not None)

# stray key
ok, why = refused(prov(extra=lambda p: p["locomotion"]["provenance"].__setitem__("speed_limit", "assumed")), "speed_limit")
check("stray key: a provenance key that is not a number of the block is refused", ok, why)
ok, why = refused(prov(extra=lambda p: p["locomotion"]["provenance"].__setitem__("measured", "assumed")), "measured")
check("stray key: `measured` (a text, not a number) is refused", ok, why)
ok, why = refused(prov(extra=lambda p: p["footprint"].__setitem__("provenance", {"radius_m": "assumed"})), "provenance")
check("stray block: provenance in a block with no `measured` is refused (its parent's, or its own `measured`, covers it)", ok, why)

# counted numbers
ODO = {"scale": 1.0, "at_speed_mps": 0.3, "by_speed": {"0.3": 1.0, "0.5": 1.1}, "straight_rad_s": 0.4}
LOC = {"source": "mapd", "maps_only_at_stops": True, "grid_res_m": 0.05, "odometry": copy.deepcopy(ODO)}


def with_loc(odo_prov, loc_prov=None, own=True):
    loc = copy.deepcopy(LOC)
    if own:
        loc["odometry"].update(measured="a tape", why="the scale", provenance=odo_prov)
    if loc_prov is not None:
        loc.update(measured="a note", why="a test", provenance=loc_prov)
    p = prov(localisation=loc)
    p["plugins"] = {"locomotion": "wheels@1", "localisation": "mapd@1"}
    return p


FULL = {"scale": "assumed", "at_speed_mps": "chosen", "by_speed": "assumed", "straight_rad_s": "assumed"}
check("counted numbers: a table (by_speed) is one entry, under its key", validate_profile(with_loc(FULL)) is not None)
check("counted numbers: a table's own keys are not entries", refused(with_loc({**FULL, "by_speed.0.3": "assumed"}), "by_speed.0.3")[0])
check("counted numbers: the table's entry is needed", refused(with_loc({k: v for k, v in FULL.items() if k != "by_speed"}), "by_speed")[0])
check("counted numbers: a string and a boolean are not counted (source, maps_only_at_stops)",
      refused(with_loc(FULL, loc_prov={"grid_res_m": "chosen", "source": "assumed"}), "source")[0]
      and refused(with_loc(FULL, loc_prov={"grid_res_m": "chosen", "maps_only_at_stops": "chosen"}), "maps_only_at_stops")[0]
      and validate_profile(with_loc(FULL, loc_prov={"grid_res_m": "chosen"})) is not None)
DOTTED = {"grid_res_m": "chosen", "odometry.scale": "assumed", "odometry.at_speed_mps": "chosen", "odometry.by_speed": "assumed",
          "odometry.straight_rad_s": "assumed"}
check("counted numbers: a nested object with no `measured` is covered by its parent, under dotted keys",
      validate_profile(with_loc({}, loc_prov=DOTTED, own=False)) is not None
      and refused(with_loc({}, loc_prov={"grid_res_m": "chosen", "odometry.scale": "assumed"}, own=False), "odometry.at_speed_mps")[0])
check("counted numbers: a nested object with its own `measured` carries its own; the parent names none of it",
      refused(with_loc(FULL, loc_prov={"grid_res_m": "chosen", "odometry.scale": "assumed"}), "odometry.scale")[0])

TERM = {"value": 0.113, "stat": "p95 over runs", "n": 192, "procedure": "clearance", "measured": "2026-12-03", "why": "a door's margin"}


def with_terms(term_prov):
    p = prov()
    t = {**copy.deepcopy(TERM), **({"provenance": term_prov} if term_prov is not None else {})}
    p["variants"]["sim"] = {"error_budget": {"terms": {"plan_loss_m": t}}}
    return p


check("counted numbers: an error-budget term names `value` only; its `n` has no entry", validate_profile(with_terms({"value": "assumed"})) is not None)
check("counted numbers: a term's `n` as an entry is refused (a sample count, not a value)", refused(with_terms({"value": "assumed", "n": "chosen"}), "n")[0])
check("counted numbers: a term with a value needs its entry", refused(with_terms(None), "provenance")[0])
TOF = {"fov_deg": 45.0, "rows": 8, "cols": 8, "range_m": 3.0}
IMP = {"enabled": True, "seed": 0, "min_range_m": 0.12, "invalid_status": 13, "latency_frames_max": 1, "measured": "priors", "why": "a test"}
SEEDED = {"seed": "chosen", "min_range_m": "assumed", "invalid_status": "chosen", "latency_frames_max": "chosen"}


def with_impairment(pv):
    p = prov(sensors={"tof8x8": {**TOF, "impairment": {**IMP, "provenance": pv}}})
    p["plugins"] = {**p["plugins"], "range_sensing": "tof8x8@1"}
    return p


check("counted numbers: a seed, a status code and a count are `chosen`; a boolean is not counted",
      validate_profile(with_impairment(SEEDED)) is not None and refused(with_impairment({**SEEDED, "enabled": "chosen"}), "enabled")[0])


# variant merge
def with_variant(extra_loco, sim_prov=None):
    p = prov()
    over = {"cruise_mps": 0.25, "measured": "a drive test", "why": "the sim's own walk", **extra_loco}
    if sim_prov is not None:
        over["provenance"] = sim_prov
    p["variants"]["sim"] = {"locomotion": over}
    return p


ok, why = refused(with_variant({}), "variants.sim.locomotion")
check("variant merge: a variant that changes cruise_mps without its kind in its own provenance is refused", ok and "cruise_mps" in why, why)
sim_ok = with_variant({}, {"cruise_mps": "sim-measured"})
merged = P.merge_variant(validate_profile(sim_ok), "sim")["locomotion"]
check("variant merge: with its kind it validates; the variant's other numbers keep the base's kinds",
      merged["provenance"] == {"cruise_mps": "sim-measured", "slowest_mps": "chosen", "yaw_gain": "chosen"} and merged["cruise_mps"] == 0.25, merged)
check("variant merge: the real variant, untouched, keeps the base's kinds",
      P.merge_variant(validate_profile(sim_ok), "real")["locomotion"]["provenance"]["cruise_mps"] == "assumed")
check("variant merge: a number a variant adds needs its kind too (the merged block is whole)",
      refused(with_variant({"kick_rad_s": 1.0}, {"cruise_mps": "sim-measured"}), "kick_rad_s")[0])
check("variant merge: a variant's provenance may name a kind for a number it does not change",
      validate_profile(with_variant({}, {"cruise_mps": "sim-measured", "slowest_mps": "assumed"})) is not None)
check("variant merge: a variant's provenance naming a number the block does not have is refused",
      refused(with_variant({}, {"cruise_mps": "sim-measured", "ghost": "assumed"}), "ghost")[0])
both = with_terms({"value": "assumed"})
both["error_budget"] = {"terms": {"plan_loss_m": {**copy.deepcopy(TERM), "value": 0.2, "provenance": {"value": "chosen"}}}}
bm = P.merge_variant(validate_profile(both), "sim")["error_budget"]["terms"]["plan_loss_m"]
check("variant merge: a variant's error-budget term replaces the base's whole, its provenance with it",
      bm["value"] == 0.113 and bm["provenance"] == {"value": "assumed"} and bm["n"] == 192, bm)
check("variant merge: the base's own term, in the real variant, keeps the base's provenance",
      P.merge_variant(validate_profile(both), "real")["error_budget"]["terms"]["plan_loss_m"]["provenance"] == {"value": "chosen"})


# derived
def with_reach(reach, plan_loss, value, kind="derived"):
    p = prov(footprint={"radius_m": 0.1, "height_m": 0.2, "reach_m": reach})
    terms = {"plan_loss_m": {**copy.deepcopy(TERM), "value": plan_loss, "provenance": {"value": "assumed"}},
             "min_passage_width_m": {"value": value, "stat": "derived: 2 x (reach + plan loss)", "n": None, "procedure": None,
                                     "measured": "kept by the operator", "why": "the floor", "provenance": {"value": kind}}}
    p["variants"]["sim"] = {"error_budget": {"terms": terms}}
    return p


check("derived: min_passage_width_m equal to 2 x (reach + plan loss), to 0.01 m, validates (the duck's 0.1175 and 0.113 give 0.46)",
      validate_profile(with_reach(0.1175, 0.113, 0.46)) is not None)
ok, why = refused(with_reach(0.1175, 0.113, 0.5), "min_passage_width_m")
check("derived: min_passage_width_m not equal to its function of the merged profile is refused", ok and "derived" in why, why)
check("derived: the same value kept as `assumed` is not checked (only a value that says derived is)",
      validate_profile(with_reach(0.1175, 0.113, 0.5, "assumed")) is not None)
check("derived: a `derived` value with no function in DERIVED is refused",
      refused(prov(extra=lambda p: p["locomotion"]["provenance"].__setitem__("yaw_gain", "derived")), "derived")[0])
check("derived: DERIVED holds the duck's one entry", list(getattr(P, "DERIVED", {})) == ["error_budget.terms.min_passage_width_m.value"],
      list(getattr(P, "DERIVED", {})))

# version 3
v3 = prov()
v3["profile_version"] = 3
ok, why = refused(v3, "reads version 4 only")
check("version 3: a stored version 3 file is refused with the message naming version 4, not upgraded", ok, why)

# options
HEX = "ab" * 32


def with_options(options):
    p = prov()
    p["variants"] = {"sim": {"plugins": {**p["plugins"], "local_controller": f"learned@{HEX[:8]}"},      # a learned plugin is the simulator's
                             "models": {"local_controller": {"sha256": HEX, **({"options": options} if options is not None else {})}}}}
    return p


check("options: models.local_controller.options of known booleans validates",
      validate_profile(with_options({"lateral": False, "floor": False, "pivot": True})) is not None)
check("options: a model with no options validates as before", validate_profile(with_options(None)) is not None)
ok, why = refused(with_options({"lateral": False, "wobble": True}), "wobble")
check("options: an unknown option is refused", ok, why)
ok, why = refused(with_options({"lateral": "yes"}), "lateral")
check("options: a non-boolean option is refused", ok, why)
check("options: options carry no provenance (booleans, chosen by definition)", refused(with_options({"lateral": False, "provenance": {}}), "provenance")[0])
check("options: a model with another key is still refused", refused({**with_options(None), "variants": {"sim": {**with_options(None)["variants"]["sim"], "models": {"local_controller": {"sha256": HEX, "path": "x"}}}}}, "models")[0])

check.done()
