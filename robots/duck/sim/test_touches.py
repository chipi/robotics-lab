"""Our body-server patch (patches/body-server-touches.patch) on a world built here: the patch applied to a copy of Pollen's
body_server.py, the duck placed at the STAND keyframe facing +x with one wall ahead, a few physics steps, then the touches op.
A wall face at 0.06 m is inside the body (test_contacts.py: the jaw reaches 0.075 m); one at 0.10 m is clear of it.

    make test-touches        (MUJOCO_PYTHON: Pollen's venv, which has MuJoCo and mjlab_microduck)"""

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

RL = Path("/work/pollen/microduck_rl")
SERVER = RL / "src" / "mjlab_microduck" / "sim" / "body_server.py"
ROBOT = RL / "src" / "mjlab_microduck" / "robot" / "microduck"
PATCH = Path(__file__).parent / "patches" / "body-server-touches.patch"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if not SERVER.exists():
    print("TOUCHES SKIP: no Pollen checkout at", RL)
    sys.exit(0)

tmp = Path(tempfile.mkdtemp(prefix="test-touches-"))
copy = tmp / "src" / "mjlab_microduck" / "sim" / "body_server.py"
copy.parent.mkdir(parents=True)
subprocess.run(["git", "-C", str(RL), "show", "HEAD:src/mjlab_microduck/sim/body_server.py"], stdout=copy.open("w"), check=True)
applied = subprocess.run(["git", "apply", "--directory=", str(PATCH)], cwd=tmp, capture_output=True, text=True)
check("the patch applies to Pollen's body_server.py at the pinned commit", applied.returncode == 0, applied.stderr.strip())
spec = importlib.util.spec_from_file_location("body_server_touches", copy)
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)

source = (ROBOT / "scene_backlash.xml").read_text()
INCLUDE = '<include file="robot_groundcontact_backlash.xml" />'
FLOOR = '<geom name="floor" size="0 0 0.05" pos="0 0 0" type="plane" material="groundplane" />'
assert INCLUDE in source and FLOOR in source, "upstream scene_backlash.xml changed shape"


def touches_with_wall(face_x: float, steps: int = 4) -> tuple:
    d = Path(tempfile.mkdtemp(prefix="wall-", dir=tmp))
    (d / "assets").symlink_to(ROBOT / "assets")
    wall = f'<geom name="wall" type="box" size="0.02 0.5 0.25" pos="{face_x + 0.02} 0 0.25"/>'
    floor = '<geom name="floor" type="box" size="1 1 0.025" pos="0 0 -0.025"/>'
    text = source.replace(INCLUDE, f'<include file="{ROBOT / "robot_allcollisions_backlash.xml"}" />').replace(FLOOR, floor + wall)
    scene = d / "scene.xml"
    scene.write_text(text)
    world = bs.World(scene)
    body = bs.Body(world, 0)
    pose, trunk_z = bs.pose_table(scene, "STAND")
    body.place(pose, trunk_z, 0.0)
    world.step(steps)
    first = body.touches()
    second = body.touches()
    return first, second, body


near, again, near_body = touches_with_wall(0.06)
walls = [t for t in near["touches"] if t["other"] == "wall"]
check("a wall 0.06 m ahead, inside the body: the touches name it, with a part, a depth and the steps it lasted",
      bool(walls) and all(t["depth_m"] > 0 and t["steps"] >= 1 and t["part"] for t in walls), walls[:3])
check("... over the 4 steps taken (5 ms each): first_t and last_t within them",
      all(0 < t["first_t"] <= t["last_t"] <= 0.0201 for t in walls), [(t["first_t"], t["last_t"]) for t in walls[:3]])
check("... and taken once: the next call has none until the world steps again", again["touches"] == [], again["touches"][:3])
check("... counted in steps, not contact points (at most the 4 taken)", all(t["steps"] <= 4 for t in walls), [t["steps"] for t in walls])
check("... the part named as contacts.py names it: the duck's body", all(not t["part"].startswith("geom") for t in walls),
      sorted({t["part"] for t in walls}))
# v2 (ADR-0033): where. MuJoCo's contact point is midway between the two surfaces, so a point on the wall's face at x 0.06
# is within the touch's depth of it, and on the wall (|y| under its 0.5 m half width, z inside its 0.5 m height)
on_face = lambda p, t: abs(p[0] - 0.06) <= t["depth_m"] + 1e-3 and abs(p[1]) <= 0.5 and 0 <= p[2] <= 0.5  # noqa: E731
check("must fail: each wall touch has the point of its first step and of its deepest, on the wall's face",
      bool(walls) and all(on_face(t.get("first_pos") or [9, 9, 9], t) and on_face(t.get("deep_pos") or [9, 9, 9], t) for t in walls),
      [(t["depth_m"], t.get("first_pos"), t.get("deep_pos")) for t in walls[:3]])
check("... a one-step touch's deepest point is its first",
      all(t["deep_pos"] == t["first_pos"] for t in walls if t["steps"] == 1), [t for t in walls if t["steps"] == 1][:2])
far, _, _ = touches_with_wall(0.10, steps=40)
check("a wall 0.10 m ahead: no touch with the wall", not [t for t in far["touches"] if t["other"] == "wall"],
      [t for t in far["touches"] if t["other"] == "wall"][:3])
check("... the feet on the floor are reported as touches too (the client says which world geoms are obstacles)",
      any(t["other"] == "floor" for t in far["touches"]), sorted({t["other"] for t in far["touches"]}))
floor = [t for t in far["touches"] if t["other"] == "floor"]
check("must fail: a floor touch's points are on the floor's top (z 0, within the touch's depth)",
      bool(floor) and all(abs(t[k][2]) <= t["depth_m"] + 1e-3 for t in floor for k in ("first_pos", "deep_pos")),
      [(t["depth_m"], t["first_pos"], t["deep_pos"]) for t in floor[:3]])

# v3: the probe op, what the duck's contact odometry is checked against (the servo's angle, its play, the feet, the floor)
pr = bs.Body.probe(far_body := touches_with_wall(0.10, steps=40)[2])
m = far_body.world.model
servos = [n for n in bs.JOINT_NAMES if n in pr["joints"]]
check("the probe gives every servo joint the read op gives, by its own name", len(servos) == len(far_body.actuators), (len(servos), len(far_body.actuators)))
check("... and each servo's backlash joint (the play read leaves out), within its range (the limit is soft: 5 % give allowed)",
      all(abs(pr["joints"].get(f"passive_{n}_backlash", 9)) <= 1.05 * m.jnt_range[m.joint(f"passive_{n}_backlash").id][1] for n in servos),
      {n: pr["joints"].get(f"passive_{n}_backlash") for n in servos[:3]})
check("must fail: a servo's angle is the one read gives", all(abs(pr["joints"][bs.JOINT_NAMES[w]] - float(far_body.world.data.qpos[far_body.qpos_adr[k]])) < 1e-12
                                                            for k, w in enumerate(far_body.to_wire)))
check("... the trunk's pose (x y z, quat w x y z), standing on the floor", len(pr["trunk"]) == 7 and 0.05 < pr["trunk"][2] < 0.3, pr["trunk"])
check("must fail: both foot sites, near the floor", set(pr["feet"]) == {"left_foot", "right_foot"} and all(-0.01 < p[2] < 0.05 for p in pr["feet"].values()),
      pr["feet"])
check("must fail: the floor contacts at this step, on the floor's top, of the duck's own bodies",
      bool(pr["floor"]) and all(abs(c["pos"][2]) <= -c["dist"] + 1e-3 and c["part"] for c in pr["floor"]),
      pr["floor"][:3])
check("must fail: v4, each servo's target (what robotd last wrote) and its signed force, by name",
      set(pr.get("targets") or {}) == set(servos) == set(pr.get("forces") or {}) and any(v < 0 for v in pr["forces"].values()) and any(v > 0 for v in pr["forces"].values()),
      {k: (pr.get("targets", {}).get(k), pr.get("forces", {}).get(k)) for k in servos[:3]})

# which point: the physics above never makes a pair's deepest point differ from its first, so note_touches is fed steps by hand
# (geom 0 the world's, geom 1 the duck's): two points in the first step, a shallower step, then a deeper one
import numpy as np  # noqa: E402  (Pollen's venv has it; the patched module imports it)


def step(fake, t, points):
    fake.data.time = t
    fake.data.ncon = len(points)
    fake.data.contact = types.SimpleNamespace(geom1=np.array([0] * len(points)), geom2=np.array([1] * len(points)),
                                              dist=np.array([-d for d, _ in points]), pos=np.array([p for _, p in points]))
    bs.World.note_touches(fake)


fake = types.SimpleNamespace(world_geom=np.array([True, False]), touches={}, data=types.SimpleNamespace())
step(fake, 0.005, [(0.001, [1.0, 0.0, 0.1]), (0.003, [1.0, 0.2, 0.1])])
step(fake, 0.010, [(0.002, [1.0, 0.4, 0.1])])
step(fake, 0.015, [(0.004, [1.0, 0.6, 0.1])])
seen = fake.touches.get((1, 0))
check("must fail: the first step's point is its deepest, the deepest step's its own, the shallower step's neither",
      seen == [0.005, 0.015, 0.004, 3, [1.0, 0.2, 0.1], [1.0, 0.6, 0.1]], seen)
wall_geom = next(g for g in range(near_body.world.model.ngeom) if near_body.world.model.geom(g).name == "wall")
near_body.world.touches[(min(near_body.geoms), wall_geom)] = seen
said = near_body.touches()["touches"]
check("... and the touches op says them as first_pos and deep_pos", [(t["first_pos"], t["deep_pos"]) for t in said] == [([1.0, 0.2, 0.1], [1.0, 0.6, 0.1])],
      said)
shutil.rmtree(tmp, ignore_errors=True)

print("TOUCHES", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
