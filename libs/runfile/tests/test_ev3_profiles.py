"""The EV3 robots' profiles (RFC-0038 step 11): ev3-base, ev3-track3r and ev3-spike3r read against the schema in every variant they have, the joints they name
are motorised continuous joints of their own URDF (the idlers and the caster are not named), body.drive is the build's, every sensor names the gate that reads
it, and what each declares it can enforce is what runs: the base's navigator (its registration runs navcore.generic) and its three goal guardrails, and no
guardrail claimed for a robot nothing navigates. No robot is built or run here.
Run: cd libs/runfile && uv run python tests/test_ev3_profiles.py"""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from helpers import Checks
from runfile.profile import load_profile, validate_profile

check = Checks("EV3 PROFILES")
ROBOTS = Path(__file__).resolve().parents[3] / "robots"


def urdf_joints(robot: str) -> dict:
    return {j.get("name"): j.get("type") for j in ET.parse(ROBOTS / robot / "robot.urdf").getroot().findall("joint")}


EXPECT = {
    "ev3-base": {"drive": "wheels", "kinematics": "DIFFERENTIAL", "joints": ["left", "right"], "undriven": {"caster"}},
    "ev3-track3r": {"drive": "tracks", "kinematics": "DIFFERENTIAL", "joints": ["left_wheel", "right_wheel", "rotor"], "undriven": {"left_idler", "right_idler"}},
    "ev3-spike3r": {"drive": None, "kinematics": "LEGGED", "joints": ["left_crank", "right_crank", "claws", "tail_hub"], "undriven": set()},
}
for robot, want in EXPECT.items():
    path = ROBOTS / robot / "profile.json"
    raw = json.loads(path.read_text())
    validate_profile(raw)
    check(f"{robot}: valid, and every variant it has loads", all(load_profile(path, v) for v in raw["variants"]), list(raw["variants"]))
    check(f"{robot}: its id is its folder's and its kind is its id", raw["id"] == robot and raw["kind"] == robot, (raw["id"], raw["kind"]))
    check(f"{robot}: the factsheet says {want['kinematics']}", raw["factsheet"]["typeSpecification"]["mobileRobotKinematics"] == want["kinematics"])
    check(f"{robot}: body.drive is {want['drive']!r} and body.urdf is the robot's", raw["body"].get("drive") == want["drive"] and raw["body"]["urdf"] == "robot.urdf")
    joints = urdf_joints(robot)
    names = raw["joints"]["names"]
    check(f"{robot}: joints.names {want['joints']}", names == want["joints"], names)
    check(f"{robot}: every name is a continuous joint of its URDF, and none of the undriven ones ({sorted(want['undriven'])}) is named",
          all(joints.get(n) == "continuous" for n in names) and not set(names) & want["undriven"] and want["undriven"] <= set(joints), (names, joints))
    check(f"{robot}: its control is the gate's own (deadman 0.6 s, lease 20 s)", raw["control"]["deadman_s"] == 0.6 and raw["control"]["lease_s"] == 20.0)
    check(f"{robot}: every sensor reads from the EV3 gate and has a port", all(s.get("source") == "ev3-gate" and s.get("port") for s in raw["sensors"].values()), raw["sensors"])
    check(f"{robot}: the 15 cm stop is declared on its range sensor", any(s.get("kind") == "range" and s.get("emergency_mm") == 150 for s in raw["sensors"].values()))
    text = json.dumps(raw["capabilities"]["description"])
    check(f"{robot}: its description says what the gate enforces: lease, 0.6 s deadman, 15 cm stop, STOP always accepted",
          all(w in text for w in ("lease", "0.6 s", "15 cm", "STOP")), text[:80])

base = json.loads((ROBOTS / "ev3-base" / "profile.json").read_text())
for variant in ("sim", "real"):
    caps = load_profile(ROBOTS / "ev3-base" / "profile.json", variant).get("capabilities")
    check(f"ev3-base ({variant}): it declares the navigator's three goal guardrails and a point-goal navigator",
          caps["guardrails"] == ["stuck", "time_limit", "max_speed"] and caps["navigator"] == {"goal_kinds": ["point"], "conditions": ["within_s"]}, caps)
registration = json.loads((ROBOTS / "ev3-base" / "registration.json").read_text())
check("ev3-base: its registration runs the core's navigator, as the NXT's does",
      registration["navigator_api"] == json.loads((ROBOTS / "nxt-shooterbot" / "registration.json").read_text())["navigator_api"], registration)
check("ev3-base: it names an evaluator for the runner's truth guard", {"reached_m", "fall_z_m"} <= set(base["evaluator"]))
for robot in ("ev3-track3r", "ev3-spike3r"):
    raw = json.loads((ROBOTS / robot / "profile.json").read_text())
    check(f"{robot}: no navigator and no goal guardrail is claimed: nothing runs it", raw["capabilities"]["guardrails"] == [] and "navigator" not in raw["capabilities"]
          and not (ROBOTS / robot / "registration.json").exists())
check.done()
