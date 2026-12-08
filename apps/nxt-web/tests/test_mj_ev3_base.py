"""The EV3 two-wheel base (robots/ev3-base, MOC-155950 by jbeisser, our placement) in MuJoCo, through nxt_lab.mj_world.MjWorld.
Run: make test-unit, or apps/nxt-web/.venv/bin/python apps/nxt-web/tests/test_mj_ev3_base.py from the repo.
EV3_BASE_DIR=<copy of robots/ev3-base> runs the same checks on a copy (the mutation runs); PYTHONPATH may point at a copy of nxt_lab.

Needs the meshes `make robots-lego` builds (not committed): without them it prints SKIP and says why. Every number below is the model's
assumption, not the brick's: the motor's no-load speed (17.8 rad/s = 170 rpm, from memory of LEGO's spec, not a source read), the 0.85 kg,
the 56 mm tyre (read off the PDF by eye), the friction. What the tests pin is that the model does what its own numbers say, and that those
numbers come from the LDraw placement and not from a constant typed twice. The EV3 itself runs behind apps/ev3-gate: this is the world
model only, not wired into nxt-web's CLI or Mission Control."""

import math
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

failures = []
REPO = Path(__file__).resolve().parents[3]
BASE = Path(os.environ.get("EV3_BASE_DIR", REPO / "robots" / "ev3-base"))


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


if not (BASE / "meshes" / "chassis_collision.stl").is_file():
    print(f"SKIP the EV3 base in MuJoCo: no meshes in {BASE}/meshes (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)

import mujoco

from nxt_lab.mj_world import MjWorld
from nxt_lab.world import Box, WorldParams

XML = BASE / "robot.xml"
LDU = 0.0004


def stl_points(path):
    data = Path(path).read_bytes()
    n = int(np.frombuffer(data, "<u4", 1, 80)[0])
    rec = np.frombuffer(data, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), n, 84)
    return rec["v"].reshape(-1, 3).astype(float)


def wall_world(distance_m, **params):
    """A single wall whose face is at x = distance_m, the robot at the origin facing it."""
    wall = Box("wall", distance_m + 0.05, 0.0, 0.0, 1.0, 0.05, 5.0)
    return MjWorld([wall], None, WorldParams(**params), (0.0, 0.0, 0.0), robot=XML)


def run(world, left, right, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        world.step(left, right, dt)


def pitch_deg(world):
    """ROS pitch of the chassis, degrees: positive lowers the nose."""
    w, x, y, z = world.data.xquat[1]
    return math.degrees(math.asin(max(-1.0, min(1.0, 2.0 * (w * y - z * x)))))


class Yaw:
    """The unwrapped yaw: a spin of 20 rad is many turns of atan2."""

    def __init__(self, world):
        self.world, self.last, self.total = world, world.pose()[2], 0.0

    def step(self, left, right, dt=0.02):
        self.world.step(left, right, dt)
        now = self.world.pose()[2]
        self.total += (now - self.last + math.pi) % (2 * math.pi) - math.pi
        self.last = now


# ---- the model and its URDF ---------------------------------------------------------------------------------------------
urdf = ET.parse(BASE / "robot.urdf").getroot()
u_links = sorted(l.get("name") for l in urdf.findall("link"))
u_joints = {j.get("name"): j for j in urdf.findall("joint")}
w = wall_world(50.0)
model = w.model
bodies = sorted(mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b) for b in range(1, model.nbody))
check("the MJCF has a body for every URDF link: chassis, left, right, caster", bodies == u_links == ["caster", "chassis", "left", "right"], (bodies, u_links))
hinges = sorted(mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j) for j in range(model.njnt) if model.jnt_type[j] == mujoco.mjtJoint.mjJNT_HINGE)
u_cont = sorted(n for n, j in u_joints.items() if j.get("type") == "continuous")
check("its hinges are the URDF's continuous joints (the two wheels); the caster is fixed in both", hinges == u_cont == ["left", "right"]
      and u_joints["caster"].get("type") == "fixed", (hinges, u_cont))
worst = 0.0
for name, j in u_joints.items():
    body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, name)
    want = [float(v) for v in j.find("origin").get("xyz").split()]
    worst = max(worst, float(np.abs(model.body_pos[body] - want).max()))
    if j.get("type") == "continuous":
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
        axis = [float(v) for v in j.find("axis").get("xyz").split()]
        check(f"joint {name}: the axis is the URDF's, {axis}", np.allclose(model.jnt_axis[jid], axis, atol=1e-5), model.jnt_axis[jid])
check("every body sits where the URDF's joint origin puts it, within 1 micron", worst < 1e-6, worst)
check("the model's mass is the assumed 0.85 kg", abs(model.body_mass.sum() - 0.85) < 1e-6, model.body_mass.sum())

# ---- the numbers come from the LDraw placement -------------------------------------------------------------------------
tyre = stl_points(BASE / "meshes" / "left_c0.stl")
r_mesh = float(np.hypot(tyre[:, 0], tyre[:, 2]).max())
r_model = float(model.numeric("wheel_radius_m").data[0])
check("the wheel radius is the tyre mesh's, 28 mm (70 LDU) within 0.1 mm: the PDF's 56 mm, an estimate until the tyre is measured",
      abs(r_mesh - r_model) < 1e-6 and abs(r_mesh - 70 * LDU) < 1e-4, (r_mesh, r_model))
track = float(model.numeric("track_m").data[0])
check("the track between the wheel centres is 98.4 mm (2 x 123 LDU, the wheel's inner face on the motor hub)", abs(track - 246 * LDU) < 1e-5, track)
gl = [g for g in range(model.ngeom) if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_CYLINDER]
check("both collision cylinders are as round as the tyre and as wide as it (28 mm)",
      len(gl) == 2 and all(abs(model.geom_size[g][0] - r_mesh) < 1e-5 and abs(2 * model.geom_size[g][1] - 70 * LDU) < 1e-5 for g in gl),
      [model.geom_size[g] for g in gl])
caster = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "caster")
cg = [g for g in range(model.ngeom) if model.geom_bodyid[g] == caster and model.geom_contype[g]]
check("the caster is one frictionless sphere of 3.2 mm (the ball's 8 LDU): condim 1, priority above the floor's",
      len(cg) == 1 and model.geom_type[cg[0]] == mujoco.mjtGeom.mjGEOM_SPHERE and model.geom_condim[cg[0]] == 1
      and model.geom_priority[cg[0]] > 0 and abs(model.geom_size[cg[0]][0] - 8 * LDU) < 1e-6, [model.geom_size[g] for g in cg])
no_load = float(model.numeric("no_load_rad_s").data[0])
check("the motor's no-load speed is the model's own, 17.8 rad/s (170 rpm), an assumption", no_load == 17.8, no_load)

# ---- the sensors are where the LDraw puts them --------------------------------------------------------------------------
axle_x = float(model.body_pos[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "left")][0])
site = lambda n: model.site_pos[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, n)]
site_axis = lambda n: w.data.site_xmat[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, n)].reshape(3, 3)[:, 2]
mujoco.mj_forward(model, w.data)
us_ahead = float(site("ultrasonic")[0]) - axle_x
check("the ultrasonic's eyes are 76.6 mm ahead of the wheel axle (front frame at z = -102 LDU, the sensor's front face 89.5 LDU before its strip)",
      abs(us_ahead - (102 + 89.5) * LDU) < 5e-4, us_ahead)
check("the ultrasonic faces forward, along +x of the robot, within 2 degrees at rest", site_axis("ultrasonic")[0] > math.cos(math.radians(2)), site_axis("ultrasonic"))
gyro_back = axle_x - float(site("gyro")[0])
check("the gyro is behind the axle (about 8 cm: z = 210 LDU less the sensor's own offset) and well above it",
      0.06 < gyro_back < 0.10 and site("gyro")[2] > 0.0, (gyro_back, site("gyro")))
check("the gyro's axis is vertical: its site's z is up, within 2 degrees at rest", site_axis("gyro")[2] > math.cos(math.radians(2)), site_axis("gyro"))

# ---- it rests on its two wheels and the caster ---------------------------------------------------------------------------
w = wall_world(50.0)
z0, tilt = [], []
for _ in range(1000):                                       # 2 s of MuJoCo at 2 ms
    mujoco.mj_step(w.model, w.data)
    z0.append(w.data.qpos[2])
    tilt.append(pitch_deg(w))
check("it does not explode over 2 s at rest: the height stays within 5 mm of the rest height and the pose is finite",
      np.isfinite(w.data.qpos).all() and max(abs(np.array(z0) - z0[-1])) < 0.005, (min(z0), max(z0)))
check("it comes to rest: under 1 mm/s and 0.05 rad/s at the end", np.abs(w.data.qvel[:3]).max() < 1e-3 and np.abs(w.data.qvel[3:6]).max() < 0.05,
      (np.abs(w.data.qvel[:3]).max(), np.abs(w.data.qvel[3:6]).max()))
floor = mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
touching = set()
for c in w.data.contact[:w.data.ncon]:
    if floor in (c.geom1, c.geom2):
        touching.add(int(w.model.geom_bodyid[c.geom2 if c.geom1 == floor else c.geom1]))
names = sorted(mujoco.mj_id2name(w.model, mujoco.mjtObj.mjOBJ_BODY, b) for b in touching)
check("what touches the floor is the two wheels and the caster, and nothing else (the chassis hull is clear of it)", names == ["caster", "left", "right"], names)
print(f"INFO settled pitch {tilt[-1]:.2f} deg (negative: nose up, resting on the caster; the ball's lowest point is 4 LDU = 1.6 mm above the wheels' in the LDraw, "
      f"and the centre of mass is {1000 * (w.data.subtree_com[1][0] - w.data.qpos[0] - axle_x):.1f} mm from the axle), rest height {z0[-1] * 1000:.2f} mm")
check("the settled pitch is a degree or so, nose up (-0.5 to -2.5): the 1.6 mm the ball hangs short of the floor over the 80 mm to the axle",
      -2.5 < tilt[-1] < -0.5, tilt[-1])

# ---- straight: full power ----------------------------------------------------------------------------------------------
want = no_load * r_mesh
w = wall_world(50.0)
run(w, 100, 100, 1.0)
x1 = w.pose()[0]
run(w, 100, 100, 1.0)
speed = w.pose()[0] - x1
check(f"full power: {speed:.4f} m/s over the second second, the wheel's {want:.4f} (17.8 rad/s x the tyre's radius) within 3 % (the contact's slip and the "
      "motor's droop; the first second is the spin-up)", abs(speed - want) < 0.03 * want, speed)
check("and it goes straight: under 1 cm sideways and 0.01 rad of heading in 2 s", abs(w.pose()[1]) < 0.01 and abs(w.pose()[2]) < 0.01, w.pose())
w = wall_world(50.0)
run(w, -100, -100, 2.0)
check("reverse is reverse", w.pose()[0] < -0.5 * want, w.pose())
w = wall_world(50.0)
run(w, 50, 50, 2.0)
check("half power: about half the speed (the distance over 2 s is within 0.05 of the full-power distance halved, less spin-up)",
      abs(w.pose()[0] - want) < 0.05, w.pose())
w = wall_world(50.0)
run(w, 100, 100, 1.0)
check("the tacho counts the wheel's own degrees: 1 s at full power reads 17.8 rad = 1020 deg within 5 % (spin-up inside)", abs(w.tacho_deg("left") - math.degrees(no_load)) < 0.05 * math.degrees(no_load),
      w.tacho_deg("left"))
w = wall_world(50.0)
run(w, 100, 100, 2.0)
check("with nothing in the way, no contact is reported", not w.contact)

# ---- a turn on the spot -------------------------------------------------------------------------------------------------
ideal = 2 * want / track
w = wall_world(50.0)
yaw = Yaw(w)
for _ in range(50):                                          # 1 s of spin-up, not counted
    yaw.step(-100, 100)
t1 = yaw.total
for _ in range(50):
    yaw.step(-100, 100)
rate = yaw.total - t1
frac = rate / ideal
print(f"INFO turn on the spot at -100/+100: {rate:.2f} rad/s over the second second, the ideal 2v/track is {ideal:.2f}: fraction {frac:.3f}; "
      f"drift of the centre {math.hypot(*w.pose()[:2]) * 100:.1f} cm in 2 s")
check("-100 / +100 turns it counter-clockwise at 0.6 to 1.02 of 2v/track (the scrub of two 28 mm tyres and the slip lose some; no-slip is the ceiling)",
      0.6 < frac < 1.02, frac)
w = wall_world(50.0)
yaw = Yaw(w)
for _ in range(50):
    yaw.step(100, -100)
check("+100 / -100 turns it clockwise", yaw.total < -3.0, yaw.total)

# ---- the ultrasonic reads a wall ----------------------------------------------------------------------------------------
for metres in (0.4, 1.0, 2.0):
    w = wall_world(metres)
    mujoco.mj_forward(w.model, w.data)
    sensor_x = float(w.data.site_xpos[mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_SITE, "ultrasonic")][0])
    reading = w.range_cm()
    check(f"the ultrasonic reads a wall {metres} m from the origin: {100 * (metres - sensor_x):.1f} cm by the geometry, within 1 cm", abs(reading - 100 * (metres - sensor_x)) <= 1, reading)
check("with no wall in range it reads 255", wall_world(5.0).range_cm() == 255)
behind = MjWorld([Box("behind", -0.5, 0.0, 0.0, 1.0, 0.05, 5.0)], None, WorldParams(), (0.0, 0.0, 0.0), robot=XML)
check("a wall behind the robot is no echo (a sensor facing backwards would read it)", behind.range_cm() == 255, behind.range_cm())
w = wall_world(1.0)
run(w, 100, 100, 0.5)
mujoco.mj_forward(w.model, w.data)
sx = float(w.data.site_xpos[mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_SITE, "ultrasonic")][0])
check("the reading follows the robot", abs(w.range_cm() - 100 * (1.0 - sx)) <= 1, (w.range_cm(), sx))

# ---- reset is exact -----------------------------------------------------------------------------------------------------
w = wall_world(50.0)
run(w, 100, 60, 1.5)
w.reset((1.0, 2.0, 0.5))
check("reset(start): exactly there", w.pose() == (1.0, 2.0, 0.5), w.pose())
check("with no velocity at all, wheels at zero and the motors told zero",
      not np.any(w.data.qvel) and not np.any(w.data.ctrl) and w.tacho_deg("left") == 0.0 and w.tacho_deg("right") == 0.0 and w.data.time == 0.0,
      (np.abs(w.data.qvel).max(), w.data.time))
w.step(0, 0, 0.5)
check("and it stays there at rest, half a second on (under 2 mm of x and y: it is placed level and rocks back 1 degree onto the caster; 1 mrad of yaw)",
      np.hypot(w.pose()[0] - 1.0, w.pose()[1] - 2.0) < 2e-3 and abs(w.pose()[2] - 0.5) < 1e-3, w.pose())
w = wall_world(50.0)
run(w, 100, 100, 1.0)
a = w.pose()
w.reset((0.0, 0.0, 0.0))
run(w, 100, 100, 1.0)
check("the same drive from the same reset is the same path (deterministic)", w.pose() == a, (a, w.pose()))

# ---- the committed robot.xml is what the generator writes ----------------------------------------------------------------
import json

check("robot.json's stand_z is the model's", abs(json.loads((BASE / "robot.json").read_text())["stand_z"] - float(model.numeric("stand_z_m").data[0])) < 1e-4)
library = Path(os.environ.get("LDRAW_DIR", Path.home() / "opt" / "ldraw" / "ldraw"))
if "EV3_BASE_DIR" in os.environ:
    print("SKIP robot.xml against its generator: this is a copy under test")
elif not (library / "LDConfig.ldr").is_file():
    print(f"SKIP robot.xml against its generator: no LDraw library in {library} (make ldraw-fetch unpacks it)")
else:
    import tempfile

    sys.path.insert(0, str(REPO / "robots" / "ldraw"))
    import from_ldraw

    with tempfile.TemporaryDirectory() as tmp:
        from_ldraw.build(BASE, from_ldraw.Library(library), out=Path(tmp))
        check("robot.xml is what robots/ldraw/from_ldraw.py writes from kinematics.json and base.ldr (regenerate with make robots-lego)",
              (Path(tmp) / "robot.xml").read_text() == XML.read_text())
        check("and robot.urdf too", (Path(tmp) / "robot.urdf").read_text() == (BASE / "robot.urdf").read_text())

print("MJ EV3 BASE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
