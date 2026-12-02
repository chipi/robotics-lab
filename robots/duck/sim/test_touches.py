"""Our body-server patch (patches/body-server-touches.patch) on a world built here: the patch applied to a copy of Pollen's
body_server.py, the duck placed at the STAND keyframe facing +x with one wall ahead, a few physics steps, then the touches op.
A wall face at 0.06 m is inside the body (test_contacts.py: the jaw reaches 0.075 m); one at 0.10 m is clear of it.

    make test-touches        (MUJOCO_PYTHON: Pollen's venv, which has MuJoCo and mjlab_microduck)"""

import importlib.util
import shutil
import subprocess
import sys
import tempfile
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
    return first, second


near, again = touches_with_wall(0.06)
walls = [t for t in near["touches"] if t["other"] == "wall"]
check("a wall 0.06 m ahead, inside the body: the touches name it, with a part, a depth and the steps it lasted",
      bool(walls) and all(t["depth_m"] > 0 and t["steps"] >= 1 and t["part"] for t in walls), walls[:3])
check("... over the 4 steps taken (5 ms each): first_t and last_t within them",
      all(0 < t["first_t"] <= t["last_t"] <= 0.0201 for t in walls), [(t["first_t"], t["last_t"]) for t in walls[:3]])
check("... and taken once: the next call has none until the world steps again", again["touches"] == [], again["touches"][:3])
check("... counted in steps, not contact points (at most the 4 taken)", all(t["steps"] <= 4 for t in walls), [t["steps"] for t in walls])
check("... the part named as contacts.py names it: the duck's body", all(not t["part"].startswith("geom") for t in walls),
      sorted({t["part"] for t in walls}))
far, _ = touches_with_wall(0.10, steps=40)
check("a wall 0.10 m ahead: no touch with the wall", not [t for t in far["touches"] if t["other"] == "wall"],
      [t for t in far["touches"] if t["other"] == "wall"][:3])
check("... the feet on the floor are reported as touches too (the client says which world geoms are obstacles)",
      any(t["other"] == "floor" for t in far["touches"]), sorted({t["other"] for t in far["touches"]}))
shutil.rmtree(tmp, ignore_errors=True)

print("TOUCHES", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
