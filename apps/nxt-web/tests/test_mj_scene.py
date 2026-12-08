"""MuJoCo for the NXT (RFC-0037 steps 1 and 1b): scene.json as static geoms, and robots/nxt-shooterbot/robot.xml, the Shooterbot's
MJCF that robots/ldraw/from_ldraw.py writes beside robot.urdf.
Run: make test-unit, or apps/nxt-web/.venv/bin/python apps/nxt-web/tests/test_mj_scene.py from the repo.

The robot half needs the meshes `make robots-lego` builds (they are not committed); without them it prints SKIP and says why."""

import json
import math
import os
import re
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np

from nxt_lab import mj_scene
from nxt_lab.world import Box, load_scene

failures = []
REPO = Path(__file__).resolve().parents[3]
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"
SHOOTERBOT = REPO / "robots" / "nxt-shooterbot"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def yaw_quat(yaw):
    return [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]


# ---- the dependency ------------------------------------------------------------------------------------------------
pinned = re.search(r"^MUJOCO_VERSION\s*\?=\s*(\S+)", (REPO / "Makefile").read_text(), re.M).group(1)
extra = re.search(r'mujoco\s*=\s*\["mujoco==([^"]+)"\]', (REPO / "apps" / "nxt-web" / "pyproject.toml").read_text()).group(1)
check("the extra's pin is the Makefile's MUJOCO_VERSION, and that is the installed MuJoCo", pinned == extra == mujoco.__version__, (pinned, extra, mujoco.__version__))

# ---- step 1: scene.json to MJCF ------------------------------------------------------------------------------------
scene = json.loads(APARTMENT.read_text())
boxes, bounds, meta = load_scene(APARTMENT)
model = mujoco.MjModel.from_xml_string(mj_scene.scene_mjcf(boxes, bounds))
check("the apartment's MJCF loads: its floor and every box are geoms", model.ngeom == len(scene["boxes"]) + 1 and model.nbody == 1, (model.ngeom, len(scene["boxes"])))
check("every geom is static (world body)", set(model.geom_bodyid) == {0})
floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
check("the floor is a plane at z = 0", model.geom_type[floor] == mujoco.mjtGeom.mjGEOM_PLANE and model.geom_pos[floor][2] == 0.0)
worst = 0.0
missing = []
for b in scene["boxes"]:
    gid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, b["name"])
    if gid < 0:
        missing.append(b["name"])
        continue
    want_pos = [b["cx"], b["cy"], (b["z0"] + b["z1"]) / 2]
    want_size = [b["hx"], b["hy"], (b["z1"] - b["z0"]) / 2]
    quat_ok = abs(abs(np.dot(model.geom_quat[gid], yaw_quat(b.get("yaw", 0.0)))) - 1.0) < 1e-9
    worst = max(worst, float(np.abs(model.geom_pos[gid] - want_pos).max()), float(np.abs(model.geom_size[gid] - want_size).max()))
    if model.geom_type[gid] != mujoco.mjtGeom.mjGEOM_BOX or not quat_ok:
        missing.append(b["name"] + " (shape or yaw)")
check("every box is there, a box geom at its pose and size", not missing and worst < 1e-9, (missing, worst))
tilted = [Box("tilt", 1.0, 2.0, 0.1, 0.5, 0.3, 0.05, yaw=0.7)]
m2 = mujoco.MjModel.from_xml_string(mj_scene.scene_mjcf(tilted, None))
g = mujoco.mj_name2id(m2, mujoco.mjtObj.mjOBJ_GEOM, "tilt")
check("a yawed box: pose, size and the yaw as a quaternion about z",
      np.allclose(m2.geom_pos[g], [1.0, 2.0, 0.3]) and np.allclose(m2.geom_size[g], [0.3, 0.05, 0.2]) and np.allclose(m2.geom_quat[g], yaw_quat(0.7)),
      (m2.geom_pos[g], m2.geom_size[g], m2.geom_quat[g]))
# a ray along +x at 0.3 m height hits the box on its yawed face: the scene is solid, not only present
d = mujoco.MjData(m2)
mujoco.mj_forward(m2, d)
hit = mujoco.mj_ray(m2, d, np.array([0.0, 2.0, 0.3]), np.array([1.0, 0.0, 0.0]), None, 1, -1, np.zeros(1, dtype=np.int32))
check("a ray hits the yawed box where the geometry says (face of a 0.3 x 0.05 box turned 0.7 rad)", 0.5 < hit < 1.0, hit)

# ---- step 1b: the Shooterbot's MJCF ----------------------------------------------------------------------------------
robot_xml = SHOOTERBOT / "robot.xml"
kin = json.loads((SHOOTERBOT / "kinematics.json").read_text())
check("robot.xml is committed beside robot.urdf", robot_xml.is_file())
if not (SHOOTERBOT / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the Shooterbot's MJCF: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch robots-lego builds them)")
else:
    robot = mujoco.MjModel.from_xml_path(str(robot_xml))
    urdf = ET.parse(SHOOTERBOT / "robot.urdf").getroot()
    urdf_links = [l.get("name") for l in urdf.findall("link")]
    bodies = {mujoco.mj_id2name(robot, mujoco.mjtObj.mjOBJ_BODY, i): i for i in range(robot.nbody)}
    check("every URDF link is a body", set(urdf_links) <= set(bodies), set(urdf_links) - set(bodies))
    worst = 0.0
    wrong = []
    for j in urdf.findall("joint"):
        jid = mujoco.mj_name2id(robot, mujoco.mjtObj.mjOBJ_JOINT, j.get("name"))
        child = bodies.get(j.find("child").get("link"))
        parent = bodies.get(j.find("parent").get("link"))
        origin = [float(v) for v in j.find("origin").get("xyz").split()]
        axis = [float(v) for v in j.find("axis").get("xyz").split()]
        if jid < 0 or robot.jnt_type[jid] != mujoco.mjtJoint.mjJNT_HINGE or robot.jnt_bodyid[jid] != child or robot.body_parentid[child] != parent:
            wrong.append(j.get("name"))
            continue
        worst = max(worst, float(np.abs(robot.body_pos[child] - origin).max()), float(np.abs(robot.jnt_axis[jid] - axis).max()))
    check("every URDF joint is a hinge between the same parent and child, at the same offset and axis", not wrong and worst < 1e-6, (wrong, worst))
    mass = float(robot.body_mass.sum())
    check("the total mass is the stated one (kinematics.json mass_kg, an assumption)", abs(mass - kin["mjcf"]["mass_kg"]) < 1e-6 and kin["mjcf"]["mass_basis"].startswith("ASSUMED"), mass)
    check("the model carries it too (numeric mass_kg)", abs(robot.numeric("mass_kg").data[0] - mass) < 1e-6)
    drive = {mujoco.mj_id2name(robot, mujoco.mjtObj.mjOBJ_JOINT, robot.actuator_trnid[a][0]) for a in range(robot.nu)}
    check("the URDF's drive joints are velocity-driven, and so are the road wheels between them",
          {"left", "right", "left_idler", "right_idler"} <= drive and {"left_w1", "right_w2"} <= drive and "shooter" not in drive, drive)
    radius = robot.numeric("wheel_radius_m").data[0]
    check("the wheel radius is the sprocket's height above the floor, 22 mm", abs(radius - 0.022) < 1e-6, radius)

    def read_stl(path):
        data = Path(path).read_bytes()
        n = struct.unpack_from("<I", data, 80)[0]
        return np.frombuffer(data, dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=n, offset=84)["v"].reshape(-1, 3)

    for link in ("chassis", "shooter"):
        hull = read_stl(SHOOTERBOT / "meshes" / f"{link}_collision.stl")
        vis = np.vstack([read_stl(p) for p in sorted((SHOOTERBOT / "meshes").glob(f"{link}_c*.stl"))])
        check(f"{link}: the collision mesh sits inside its visual meshes' bounds",
              (hull.min(0) >= vis.min(0) - 1e-6).all() and (hull.max(0) <= vis.max(0) + 1e-6).all(), (hull.min(0), vis.min(0)))
    chassis_hull = read_stl(SHOOTERBOT / "meshes" / "chassis_collision.stl")
    check("the track links are not in the chassis hull: it stays off the floor (z of the floor is -0.052 in the chassis frame)", chassis_hull[:, 2].min() > -0.052 + 0.005, chassis_hull[:, 2].min())

    # it rests on the floor: falls a few mm, settles, does not explode
    spec = mujoco.MjSpec.from_file(str(robot_xml))
    spec.worldbody.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[2, 2, 0.1])
    world = spec.compile()
    data = mujoco.MjData(world)
    z0 = data.qpos[2]
    zs, finite = [], True
    for _ in range(round(2.0 / world.opt.timestep)):
        mujoco.mj_step(world, data)
        zs.append(data.qpos[2])
        finite = finite and bool(np.isfinite(data.qpos).all())
    quat = data.qpos[3:7]
    tilt = 2 * math.asin(min(1.0, math.hypot(quat[1], quat[2])))
    check("it falls a few mm onto the floor and rests there, 2 s", finite and 0.002 < z0 - min(zs) < 0.008 and abs(data.qpos[2] - robot.numeric("stand_z_m").data[0]) < 0.003,
          (z0, min(zs), data.qpos[2]))
    check("settled: no velocity left, no tilt, no sideways drift", np.abs(data.qvel).max() < 1e-3 and tilt < 0.01 and np.abs(data.qpos[:2]).max() < 0.002,
          (np.abs(data.qvel).max(), tilt, data.qpos[:2]))
    floor_id = [i for i in range(world.ngeom) if world.geom_type[i] == mujoco.mjtGeom.mjGEOM_PLANE][0]
    pairs = {(int(c.geom1), int(c.geom2)) for c in data.contact[:data.ncon]}
    check("the only contacts are with the floor: the robot does not collide with itself", pairs and all(floor_id in p for p in pairs), pairs)
    wheels_down = {world.geom_bodyid[a if b == floor_id else b] for a, b in pairs}
    # the centre of mass sits ahead of the wheel rows' (the hull reaches 5 cm in front of them), so the two rear idlers touch by less than a
    # tenth of a millimetre and may carry nothing: six wheels bear it, and the chassis hull is off the floor
    check("at least six of the eight wheels carry it", len(wheels_down) >= 6, len(wheels_down))

# ---- the committed robot.xml is what the generator writes ------------------------------------------------------------------
library = Path(os.environ.get("LDRAW_DIR", Path.home() / "opt" / "ldraw" / "ldraw"))
if not (library / "LDConfig.ldr").is_file():
    print(f"SKIP robot.xml against its generator: no LDraw library in {library} (make ldraw-fetch unpacks it)")
else:
    sys.path.insert(0, str(REPO / "robots" / "ldraw"))
    import from_ldraw
    with tempfile.TemporaryDirectory() as tmp:
        from_ldraw.build(SHOOTERBOT, from_ldraw.Library(library), out=Path(tmp))
        check("robot.xml is what robots/ldraw/from_ldraw.py writes from kinematics.json (regenerate with make robots-lego)",
              (Path(tmp) / "robot.xml").read_text() == robot_xml.read_text())
        check("and robot.urdf too: the MJCF output changed nothing of the URDF", (Path(tmp) / "robot.urdf").read_text() == (SHOOTERBOT / "robot.urdf").read_text())

print("MJ SCENE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
