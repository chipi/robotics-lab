"""contacts.py on a world built here: Pollen's robot standing (the STAND keyframe) at the origin facing +x, one wall in front.
The duck reaches 0.075 m forward of its trunk standing (robots/duck/sim/measure_duck.py), so a wall face at 0.10 m leaves
about 25 mm and one at 0.06 m is inside the body. The pose is recorded as the truth does: the 15 joints in the wire's order.

    make test-contacts       (MUJOCO_PYTHON: Pollen's venv, which has MuJoCo; the repo's venvs have none)"""

import json
import sys
import tempfile
from pathlib import Path

import mujoco

sys.path.insert(0, str(Path(__file__).parent))
import contacts  # noqa: E402

ROBOT = Path("/work/pollen/microduck_rl/src/mjlab_microduck/robot/microduck")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if not (ROBOT / "scene_backlash.xml").exists():
    print("CONTACTS SKIP: no Pollen checkout at", ROBOT)
    sys.exit(0)

source = (ROBOT / "scene_backlash.xml").read_text()
INCLUDE = '<include file="robot_groundcontact_backlash.xml" />'
FLOOR = '<geom name="floor" size="0 0 0.05" pos="0 0 0" type="plane" material="groundplane" />'
assert INCLUDE in source and FLOOR in source, "upstream scene_backlash.xml changed shape"
stand = mujoco.MjModel.from_xml_path(str(ROBOT / "scene_backlash.xml"))
key = stand.key_qpos[mujoco.mj_name2id(stand, mujoco.mjtObj.mjOBJ_KEY, "STAND")]
names = json.loads(contacts.PROFILE.read_text())["joints"]["names"]
wire = [float(key[stand.jnt_qposadr[j]]) if (j := mujoco.mj_name2id(stand, mujoco.mjtObj.mjOBJ_JOINT, n)) >= 0 else 0.0 for n in names]


def run_with_wall(face_x: float, joints: bool) -> dict:
    d = Path(tempfile.mkdtemp(prefix="test-contacts-"))
    wall = f'<geom name="wall" type="box" size="0.02 0.5 0.25" pos="{face_x + 0.02} 0 0.25"/>'
    floor = '<geom name="floor" type="box" size="1 1 0.025" pos="0 0 -0.025"/>'
    text = source.replace(INCLUDE, f'<include file="{ROBOT / "robot_allcollisions_backlash.xml"}" />').replace(FLOOR, floor + wall)
    (d / "scene.xml").write_text(text)
    row = {"wall_ns": 1, "pose": [0.0, 0.0, 0.0], "z": float(key[2]), "quat": [float(v) for v in key[3:7]]}
    if joints:
        row["joints"] = wire
    (d / "truth.jsonl").write_text(json.dumps(row) + "\n")
    return contacts.check(d, None if joints else "STAND", None)


far = run_with_wall(0.10, joints=True)
gap = far["gaps"].get("wall", {}).get("gap_m")
check("a wall 0.10 m ahead: no contact", far["contacts"] == [], far["contacts"])
check("... and a gap of about 25 mm (15 to 35)", gap is not None and 0.015 <= gap <= 0.035, gap)
check("... the floor is not an obstacle", "floor" not in far["gaps"], sorted(far["gaps"]))
near = run_with_wall(0.06, joints=True)
check("a wall 0.06 m ahead, inside the body: a contact, named, with a depth", bool(near["contacts"]) and near["contacts"][0]["obstacle"] == "wall"
      and near["contacts"][0]["depth_m"] > 0, near["contacts"][:2])
check("... and a negative gap", near["gaps"]["wall"]["gap_m"] < 0, near["gaps"])
by_key = run_with_wall(0.10, joints=False)
check("the recorded joints in the wire's order pose the body as the keyframe does (the same gap)",
      abs(by_key["gaps"]["wall"]["gap_m"] - gap) < 1e-3, (by_key["gaps"]["wall"]["gap_m"], gap))
check("... and a run posed by a keyframe says so", "keyframe STAND" in by_key["joints"], by_key["joints"])

print("CONTACTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
