"""The NXT registered like the duck (phase 5 item 4d, unit D4): its registration and stand-in profile (robots/nxt-shooterbot), a robot file
that points at them, the variants sim and real, the two speeds and nxt-web's address read from the profile and the installation instead of
the robot file, and the old robot file (robots.nxt/nxt-1.json, which holds the robot itself) still loading as it did. No nxt-web runs here
and no brick is touched; the page is test_nxt_page.py.
Run: make test-mission-control"""

import atexit
import copy
import json
import os
import shutil
import tempfile
from pathlib import Path

from common import NXT_POINTER, check, finish

from mission_control import description
from mission_control.errors import ApiError
from mission_control.robots import ConfigError, RobotConfig, load_robot_files
from mission_control.lego import LegoAdapter
from runfile import installation
from runfile.profile import validate_profile

ROOT = Path(__file__).resolve().parents[3]
CONTROL = ROOT / "apps" / "mission-control"
FOLDER = ROOT / "robots" / "nxt-shooterbot"
tmp = Path(tempfile.mkdtemp(prefix="mc-nxt-registered-"))
atexit.register(shutil.rmtree, tmp, True)
GATE = "127.0.0.1:18766"


def install(name="installation.json", registration=FOLDER / "registration.json", **robot):
    p = tmp / name
    p.write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {"registration": str(registration), **robot}}}))
    os.environ[installation.ENV] = str(p)
    return p


POINTER = copy.deepcopy(NXT_POINTER)

# --- the profile: valid in both variants, the numbers where the adapter file had them ----------------------------------------------
raw = validate_profile(json.loads((FOLDER / "profile.json").read_text()))
check("the stand-in profile validates, with a sim and a real variant", sorted(raw["variants"]) == ["real", "sim"])
check("the two numbers are the profile's: 0.3 m/s forward and 1.85 rad/s turning, said to be assumed",
      raw["locomotion"]["cruise_mps"] == 0.3 and raw["locomotion"]["yaw_max_rad_s"] == 1.85 and raw["locomotion"]["measured"].startswith("assumed"))
check("its sensors are the profile's sensors block (E4), none left in capabilities, each with its source connection",
      "sensors" not in raw["capabilities"] and sorted(raw["sensors"]) == ["colour", "ultrasonic"] and raw["sensors"]["ultrasonic"]["kind"] == "range"
      and raw["sensors"]["ultrasonic"]["source"] == "nxt-web" and raw["variants"]["sim"]["sensors"]["colour"] is None, raw.get("sensors"))
check("its plugins are the capabilities' names (RFC-0038 D8, step 7): diffdrive@1, range1d@1 for the sensors block, dead_reckoning@1 for the localisation block "
      "(the planner's cell, RFC-0038 D14), looking@none and rules@1",
      raw["plugins"] == {"locomotion": "diffdrive@1", "range_sensing": "range1d@1", "localisation": "dead_reckoning@1", "looking": "looking@none",
                         "local_controller": "rules@1"}, raw["plugins"])

# --- a robot file that points at it ------------------------------------------------------------------------------------------------
install(variant="sim", placement="workstation", connections={"nxt-gate": GATE})
sim = RobotConfig(POINTER)
real_ids = lambda cfg: [s["id"] for s in cfg.capabilities["sensors"]]
check("the pointer file's robot is the profile's: kind, label, the fire action, control", sim.kind == "nxt-shooterbot" and sim.label == "NXT Shooterbot"
      and sim.factsheet["protocolFeatures"]["mobileRobotActions"][0]["actionType"] == "fire" and sim.control["deadman_s"] == 0.5, (sim.kind, sim.label))
check("must fail: the robot's body for the page: the drive (tracks), the joints the robot measures (its motors), the footprint with its own note, and what uses each sensor",
      sim.body["drive"] == "tracks" and sim.body["joints"] == ["left", "right", "shooter"] and sim.body["footprint"]["radius_m"] == 0.10 and sim.body["footprint"]["measured"].startswith("not measured")
      and sim.body["used_by"] == {"ultrasonic": ["range1d@1"]}, sim.body)
check("in the sim variant only the ultrasonic is declared: the colour sensor is not simulated", real_ids(sim) == ["ultrasonic"] and sim.variant == "sim", real_ids(sim))
check("the range entry: its port, its source connection, its range and its cone (30 degrees, assumed: the sim's own, which nxt-web's test_sim pins; "
      "range1d@1's map rule reads it, the N7 fix), then its mount and its reflex (RFC-0038 step 9, range1d@1)",
      {k: v for k, v in sim.capabilities["sensors"][0].items() if k not in ("measured", "why", "latency_measured", "provenance")} == {"id": "ultrasonic", "kind": "range", "port": "4", "source": "nxt-web", "range_m": 2.55,
                                         "fov_deg": 30, "latency_ms": 0, "mount":{"x_m": 0.1, "y_m": 0.0, "z_m": 0.08}, "emergency_mm": 150, "reflex_ahead_m": 0.35,
                                         "reflex_margin_m": 0.0}, sim.capabilities["sensors"])
check("it declares a navigator (RFC-0038 step 10): the point kind, checked by within_s, with the guardrails the core's navigator enforces for it",
      sim.capabilities.get("navigator") == {"goal_kinds": ["point"], "conditions": ["within_s"]}
      and sim.capabilities["guardrails"] == ["stuck", "time_limit", "max_speed"], (sim.capabilities.get("navigator"), sim.capabilities.get("guardrails")))

install("real.json", variant="real", placement="workstation", connections={"nxt-gate": GATE})
real = RobotConfig(POINTER)
check("must fail: the real variant's colour sensor is used by no plugin (the profile names none), so it has no entry in used_by", "colour" not in real.body["used_by"], real.body)
check("in the real variant the colour sensor is declared too", real_ids(real) == ["ultrasonic", "colour"] and real.variant == "real", real_ids(real))
install("novariant.json")
check("with no variant named the pointer file's robot runs as real (the nxt-web adapter has no host to ask)", RobotConfig(POINTER).variant == "real")

# --- the adapter: speeds from the profile, address from the installation -----------------------------------------------------------
install(variant="sim", placement="workstation", connections={"nxt-gate": GATE})
a = LegoAdapter(RobotConfig(POINTER))
check("in the sim variant the adapter takes 0.3 m/s and 1.85 rad/s from the profile; the robot file names neither", (a.max_vx, a.max_vyaw) == (0.3, 1.85) and "full_speed_mps" not in POINTER["adapter"] and "full_turn_rps" not in POINTER["adapter"], (a.max_vx, a.max_vyaw))
check("full forward and a full turn make the track percents the old file's numbers did, with the turn at 1.85 rad/s", a.tracks(0.3, 0.0) == (100, 100) and a.tracks(0.0, 1.85) == (-50, 50), (a.tracks(0.3, 0.0), a.tracks(0.0, 1.85)))
install("real2.json", variant="real", placement="workstation", connections={"nxt-gate": GATE})
real_a = LegoAdapter(RobotConfig(POINTER))
check("a real-brick registration gets the same profile values as the simulator, 0.3 m/s and 1.85 rad/s", (real_a.max_vx, real_a.max_vyaw) == (0.3, 1.85) and real_a.tracks(0.0, 1.85) == (-50, 50), (real_a.max_vx, real_a.max_vyaw))
install(variant="sim", placement="workstation", connections={"nxt-gate": GATE})
check("nxt-web's gate socket is the installation's connection, not a localhost in the code", a.address_text == GATE, a.address_text)
nav = a.make_navigator(None)
check("make_navigator is the duck's client to outpost-runner referee (RFC-0038 step 10, no longer a 501): at its own default address when nothing names one",
      type(nav).__name__ == "NavigatorClient" and nav.address == ("127.0.0.1", 8061) and a.nav_address == "127.0.0.1:8061", (type(nav).__name__, nav.address))
install("navigator.json", variant="sim", connections={"nxt-gate": GATE}, navigator="127.0.0.1:18061")
a2 = LegoAdapter(RobotConfig(POINTER))
check("the installation's robots.<robot>.navigator is outpost-runner referee's address", a2.nav_address == "127.0.0.1:18061"
      and a2.make_navigator(None).address == ("127.0.0.1", 18061), a2.nav_address)
install("navigator-block.json", variant="sim", connections={"nxt-gate": GATE}, navigator="127.0.0.1:18061")
blk = LegoAdapter(RobotConfig({**POINTER, "adapter": {**POINTER["adapter"], "navigator": "127.0.0.1:19999"}}))
check("an adapter block that names a navigator wins over the installation's", blk.nav_address == "127.0.0.1:19999", blk.nav_address)
install(variant="sim", placement="workstation", connections={"nxt-gate": GATE})
install("noconn.json", variant="sim")
try:
    LegoAdapter(RobotConfig(POINTER))
    said = "loaded"
except ConfigError as exc:
    said = str(exc)
check("must fail: with the installation naming no connection and the file no gate there is no default address, and the error says where to name one",
      "no default address" in said and "connections.nxt-gate or ev3-gate" in said, said)
install("ev3conn.json", variant="sim", connections={"ev3-gate": GATE})
check("a registered robot takes its gate from the installation's connection whichever gate program it names: the EV3's `ev3-gate` as the NXT's `nxt-gate`",
      LegoAdapter(RobotConfig(POINTER)).address_text == GATE, LegoAdapter(RobotConfig(POINTER)).address_text)
install("httponly.json", variant="sim", connections={"nxt-web": "http://127.0.0.1:8000"})
try:
    LegoAdapter(RobotConfig(POINTER))
    said = "loaded"
except ConfigError as exc:
    said = str(exc)
check("must fail: an installation that names only nxt-web's HTTP address is refused, saying to add connections.nxt-gate",
      "connections.nxt-gate" in said and "RFC-0033" in said, said)
install(variant="sim", connections={"nxt-gate": GATE})
named = LegoAdapter(RobotConfig({**POINTER, "adapter": {**POINTER["adapter"], "gate": "127.0.0.1:9999"}}))
check("an adapter block that names a gate still wins over the installation's; the speeds stay the profile's", (named.address_text, named.max_vx, named.max_vyaw) == ("127.0.0.1:9999", 0.3, 1.85), (named.address_text, named.max_vx))
try:
    LegoAdapter(RobotConfig({**POINTER, "adapter": {**POINTER["adapter"], "gate": "127.0.0.1:9999", "full_speed_mps": 0.25}}))
    said = "loaded"
except ConfigError as exc:
    said = str(exc)
check("must fail: an adapter block that names a speed would override the profile (RFC-0044, rule 1): refused", "override the profile" in said, said)

# one registered NXT robot file, on MuJoCo (ADR-0039): robots.nxt-mujoco, with its own id, is gone, and its turn rate is this file's    # boundaries: allow-removed
install(variant="sim", placement="workstation", connections={"nxt-gate": GATE})
mj = RobotConfig(POINTER)
check("the one file is the registered shooterbot in the sim variant, with MuJoCo's turn rate, and no robots.nxt-mujoco folder or nxt-mj-1 file is left",  # boundaries: allow-removed
      mj.id == "nxt-1" and mj.kind == "nxt-shooterbot" and mj.variant == "sim" and LegoAdapter(mj).max_vyaw == 1.85
      and not (CONTROL / "robots.nxt-mujoco").exists(), (mj.id, mj.variant))  # boundaries: allow-removed
check("the sim variant's description names MuJoCo and says the numbers are assumptions",
      "MuJoCo" in mj.capabilities["description"] and "assumptions" in mj.capabilities["description"] and "kinematic" not in mj.capabilities["description"], mj.capabilities["description"])

# a profile of another number: the adapter reads the profile, not a constant of its own
other = tmp / "nxt-other"
other.mkdir()
prof = json.loads((FOLDER / "profile.json").read_text())
prof["locomotion"]["cruise_mps"], prof["locomotion"]["yaw_max_rad_s"] = 0.2, 2.0
prof["battery"]["empty_mv"], prof["battery"]["full_mv"] = 7000, 9000
(other / "profile.json").write_text(json.dumps(prof))
(other / "registration.json").write_text(json.dumps({"registration": 1, "name": "nxt-shooterbot", "profile": "profile.json"}))
install("other.json", registration=other / "registration.json", variant="sim", connections={"nxt-gate": GATE})
b = LegoAdapter(RobotConfig(POINTER))
check("a profile with other numbers drives the adapter's", (b.max_vx, b.max_vyaw) == (0.2, 2.0), (b.max_vx, b.max_vyaw))
check("the battery's percent is the profile's span: 8000 mV is 50 % of 7000 to 9000, 0 at 7000, 100 past 9000, none unread",
      b.battery_pct(8000) == 50 and b.battery_pct(7000) == 0 and b.battery_pct(9500) == 100 and b.battery_pct(None) is None, (b.battery_pct(8000), b.empty_mv, b.full_mv))
registered = LegoAdapter(sim)
check("the registered robot's span is its profile's 6000 to 8400 mV (7200 mV is 50 %)",
      (registered.empty_mv, registered.full_mv) == (float(raw["battery"]["empty_mv"]), float(raw["battery"]["full_mv"])) == (6000.0, 8400.0)
      and registered.battery_pct(7200) == 50, (registered.empty_mv, registered.full_mv))

# --- the registration's own words --------------------------------------------------------------------------------------------------
reg = json.loads((FOLDER / "registration.json").read_text())
check("the registration names where the NXT's software can run: the workstation", reg["placements"] == ["workstation"])
install("miss.json", registration=tmp / "nowhere.json")
try:
    RobotConfig(POINTER)
    said = "loaded"
except ConfigError as exc:
    said = str(exc)
check("must fail: a pointer file with its registration file missing is refused naming the file", "nowhere.json" in said, said)

# --- the description ---------------------------------------------------------------------------------------------------------------
install(variant="sim")
d = description.describe("nxt-shooterbot", "nxt-1")
check("the registration finds the NXT's description (its robot.urdf is beside it): the chassis as root, the tracks and the shooter",
      d is not None and d["root"] == "chassis" and {j["name"] for j in d["joints"]} >= {"left", "right", "shooter"}, d and (d["root"], [j["name"] for j in d["joints"]]))
check("each visual's mesh is under the API as robots/nxt-1/meshes/<file>", all(v["url"].startswith("robots/nxt-1/meshes/") for l in d["links"] for v in l["visuals"]))
built = not d["meshes_missing"]
print(("built meshes: all " + str(sum(len(l["visuals"]) for l in d["links"])) + " visuals have their STL") if built
      else f"meshes not built ({len(d['meshes_missing'])} missing; `make build-robot ROBOT=lego` writes them): the page test skips")
check("a mesh outside the folder is never served", description.mesh_file("nxt-shooterbot", "../registration.json") is None
      and description.mesh_file("nxt-shooterbot", "../../duck/profile.json") is None)
finish("test_nxt_registered")
