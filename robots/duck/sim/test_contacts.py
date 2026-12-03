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
import contacts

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


def run_with_wall(face_x: float, joints: bool, obstacles: set | None = None) -> dict:
    d = Path(tempfile.mkdtemp(prefix="test-contacts-"))
    wall = f'<geom name="wall" type="box" size="0.02 0.5 0.25" pos="{face_x + 0.02} 0 0.25"/>'
    floor = '<geom name="floor" type="box" size="1 1 0.025" pos="0 0 -0.025"/>'
    floor += '<geom name="raised" type="box" size="0.2 0.2 0.025" pos="-0.35 0 0.025"/>'   # a slab 5 cm up, its edge 0.15 m behind the trunk
    text = source.replace(INCLUDE, f'<include file="{ROBOT / "robot_allcollisions_backlash.xml"}" />').replace(FLOOR, floor + wall)
    (d / "scene.xml").write_text(text)
    row = {"wall_ns": 1, "pose": [0.0, 0.0, 0.0], "z": float(key[2]), "quat": [float(v) for v in key[3:7]]}
    if joints:
        row["joints"] = wire
    (d / "truth.jsonl").write_text(json.dumps(row) + "\n")
    return contacts.check(d, None if joints else "STAND", None, obstacles)


far = run_with_wall(0.10, joints=True)
gap = far["gaps"].get("wall", {}).get("gap_m")
check("a wall 0.10 m ahead: no contact", far["contacts"] == [], far["contacts"])
check("... and a gap of about 25 mm (15 to 35)", gap is not None and 0.015 <= gap <= 0.035, gap)
check("... the floor is not an obstacle", "floor" not in far["gaps"], sorted(far["gaps"]))
near = run_with_wall(0.06, joints=True)
check("a wall 0.06 m ahead, inside the body: a contact, named, with a depth", bool(near["contacts"]) and near["contacts"][0]["obstacle"] == "wall"
      and near["contacts"][0]["depth_m"] > 0, near["contacts"][:2])
check("... and a negative gap", near["gaps"]["wall"]["gap_m"] < 0, near["gaps"])
check("must fail: each contact has its point on the wall's face (x 0.06 within its depth; ADR-0033)",
      all(abs(c["pos"][0] - 0.06) <= c["depth_m"] + 1e-3 and abs(c["pos"][1]) <= 0.5 and 0 <= c["pos"][2] <= 0.5 for c in near["contacts"]),
      [(c["depth_m"], c.get("pos")) for c in near["contacts"][:3]])
by_key = run_with_wall(0.10, joints=False)
check("the recorded joints in the wire's order pose the body as the keyframe does (the same gap)",
      abs(by_key["gaps"]["wall"]["gap_m"] - gap) < 1e-3, (by_key["gaps"]["wall"]["gap_m"], gap))
check("... and a run posed by a keyframe says so", "keyframe STAND" in by_key["joints"], by_key["joints"])
check("without the scene's names a raised floor slab is taken for an obstacle (the heuristic's limit)", "raised" in far["gaps"],
      sorted(far["gaps"]))
named = run_with_wall(0.10, joints=True, obstacles={"wall"})
check("with the scene's names (--obstacles) it is not", sorted(named["gaps"]) == ["wall"], sorted(named["gaps"]))
try:
    run_with_wall(0.10, joints=True, obstacles={"wall", "sofa"})
    check("an obstacle name the scene file lacks is refused", False)
except SystemExit as e:
    check("an obstacle name the scene file lacks is refused", "sofa" in str(e), e)
p = far["pairs"][0] if far["pairs"] else {}
check("each posed sample gives the trunk's distance beside the body's gap: the trunk 0.10 m from the wall, the body about 25 mm",
      len(far["pairs"]) == 1 and abs(p["trunk_m"] - 0.10) < 0.002 and abs(p["body_m"] - gap) < 1e-3, far["pairs"])

print("CONTACTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
