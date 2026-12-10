"""SimRobot on the MuJoCo world (RFC-0037 step 3, ADR-0039): the SimRobot tests the 2D world once had, on the physics world that is now the only one.
Run: make test-unit, or apps/nxt-web/.venv/bin/python apps/nxt-web/tests/test_sim_mujoco.py from the repo.

Same injected clock as test_sim.py, so a 10 s drive takes a fraction of a second of wall time; the one server test runs in real time.
Needs the meshes `make robots-lego` builds (not committed): without them it prints SKIP and says why. The numbers are the physics
model's assumptions, not the brick's."""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from runfile import keys, mcapio
from runfile.adapters import nxt as nxt_run

failures = []
REPO = Path(__file__).resolve().parents[3]
NXT_DIR = Path(__file__).resolve().parents[1]
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP SimRobot on MuJoCo: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)

from nxt_lab.config import Config
from nxt_lab.mj_world import MjWorld
from nxt_lab.robot import SimRobot
from nxt_lab import world as world_module
from nxt_lab.world import Box, WorldParams


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def run(self, robot, seconds, left=None, right=None, every=0.1):
        for _ in range(round(seconds / every)):
            if left is not None:
                robot.drive(left, right)
            self.t += every
            robot._advance()


def wall_world(distance_m, **params):
    wall = Box("wall", distance_m + 0.05, 0.0, 0.0, 1.0, 0.05, 5.0)
    return MjWorld([wall], None, WorldParams(**params), (0.0, 0.0, 0.0))


def sim(world, clock, **config):
    robot = SimRobot(Config(**config), world=world, clock=clock)
    robot.set_deadman(config.get("drive_mode", "deadman") == "deadman")
    return robot


# ---- drive into a wall and stop (direct mode: only the physics holds the robot) ---------------------------------------
clock = Clock()
world = wall_world(1.0)
robot = sim(world, clock, drive_mode="direct")
check("the link says which engine it is", robot.link == "sim" and "mujoco simulator" in robot.link_detail, robot.link_detail)
clock.run(robot, 10.0, 100, 100)
check("direct drive into a wall stops at its face, the hull's 9.2 cm off, in contact", abs(world.pose()[0] - (1.0 - 0.0915)) < 0.005 and world.contact, world.pose())
check("it did not penetrate, nor turn or slide", world.pose()[0] < 1.0 and abs(world.pose()[1]) < 0.01 and abs(world.pose()[2]) < 0.02, world.pose())
tachos = robot.read_tachos()
check("tachos kept counting against the wall: the wheels spin on, the belief is wrong, as on a real wall", tachos["C"] > 5000, tachos)
check("and they are the wheels' own angle: the world's tacho of the left track, not the commanded power", abs(tachos["C"] - world.tacho_deg("left")) <= 1, (tachos, world.tacho_deg("left")))
clock.run(robot, 1.0, -100, -100)
check("backing out of contact works", world.pose()[0] < 1.0 - 0.0915 - 0.2 and not world.contact, world.pose())

# ---- the ultrasonic through the robot --------------------------------------------------------------------------------
clock = Clock()
world = wall_world(1.0)
robot = sim(world, clock)
sensors = robot.read_sensors()
check("read_sensors gives the simulated distance on the ultrasonic's port: the wall's 90 cm from the sensor, within 1 cm", abs(sensors["4"]["value"] - 90) <= 1, sensors)
check("colour is not modelled: it reads empty", sensors["3"] == {"value": None, "label": None}, sensors)

# ---- the obstacle stop (deadman mode: robotd-lite's 15 cm rule on the real simulated distance) ----------------------
clock = Clock()
world = wall_world(1.0)
robot = sim(world, clock)
clock.run(robot, 10.0, 100, 100)
state = robot.deadman_query()
stop_x = 1.0 - 0.15 - world.params.us_forward_m
print(f"INFO the obstacle stop on MuJoCo: the robot rests at x = {world.pose()[0]:.4f} m (the sensor 0.15 m from the wall would be x = {stop_x:.4f}), dist {state['dist']} cm")
check("the obstacle stop fires at 15 cm from the wall, before any contact",
      state["obstacle_stop"] and not world.contact and stop_x - 0.015 < world.pose()[0] <= stop_x + 0.015, (state, world.pose()))
check("it read the real distance", 14 <= state["dist"] <= 15, state)
check("the server's own command is untouched, as on the brick", (robot.left, robot.right) == (100, 100))
clock.run(robot, 1.0, -40, -40)
check("backing away from the obstacle is allowed", world.pose()[0] < stop_x - 0.1, world.pose())
check("and the flag clears with the new command", not robot.deadman_query()["obstacle_stop"])

# ---- STOP and the deadman still hold ----------------------------------------------------------------------------------
clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock)
clock.run(robot, 1.0, 100, 100)
robot.stop()
clock.run(robot, 1.0)
x_stopped = world.pose()[0]
clock.run(robot, 2.0)
check("STOP holds: after a second's braking the robot does not move", abs(world.pose()[0] - x_stopped) < 1e-3 and (robot.left, robot.right) == (0, 0), world.pose())

clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock)
robot.drive(100, 100)
clock.run(robot, 3.0)
state = robot.deadman_query()
check("the deadman stops the tracks 0.5 s after the last command", state["deadman_stop"] and (state["left"], state["right"]) == (0, 0), state)
check("and the robot travelled only those 0.5 s", abs(world.pose()[0] - 0.5 * 0.3) < 0.03, world.pose())
robot.drive(100, 100)
clock.run(robot, 0.2)
check("a new command moves it again", world.pose()[0] > 0.15 + 0.03, world.pose())

# ---- inverted tracks ---------------------------------------------------------------------------------------------------
clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock, invert_left=True, invert_right=True)
clock.run(robot, 1.0, 100, 100)
check("inverted ports: forward is forward", abs(world.pose()[0] - 0.3) < 0.04, world.pose())
check("and the tachos run backwards", robot.read_tachos()["C"] < -800 and robot.read_tachos()["B"] < -800, robot.read_tachos())

# ---- reset -------------------------------------------------------------------------------------------------------------
robot.reset_world()
check("reset_world: start pose exactly, tachos zero, motors stopped",
      world.pose() == (0.0, 0.0, 0.0) and robot.read_tachos()["C"] == 0 and (robot.left, robot.right) == (0, 0), (world.pose(), robot.read_tachos()))
robot.reset_world((0.5, 0.25, 1.0))
check("reset_world with a pose puts it exactly there", world.pose() == (0.5, 0.25, 1.0), world.pose())

# ---- truth is not odometry ---------------------------------------------------------------------------------------------
clock = Clock()
world = wall_world(50.0)
cfg = Config(drive_mode="direct", odom_sprocket_diameter_m=0.3 / 900 * 360 / math.pi, odom_track_width_m=2 * 0.3 / 1.5)
robot = sim(world, clock, drive_mode="direct", odom_sprocket_diameter_m=cfg.odom_sprocket_diameter_m, odom_track_width_m=cfg.odom_track_width_m)
odom = nxt_run.Odometry(nxt_run.geometry_from(cfg.to_dict(), "test"))
odom.step(robot.read_tachos())
for _ in range(10):
    clock.run(robot, 0.1, 40, -40)
    odom.step(robot.read_tachos())
t_ns, pose = robot.truth()
belief_yaw = -0.4 * 1.5 * 1.0
print(f"INFO 40/-40 for 1 s: truth yaw {pose[2]:.3f} rad, odometry (the 2D world's 0.4 m track width) {odom.pose()[2]:.3f} rad, "
      f"the commanded turn on that width {belief_yaw:.3f}")
check("truth() is (wall_ns, (x, y, yaw)) and is the model's pose", isinstance(t_ns, int) and pose == world.pose(), (t_ns, pose))
check("odometry from the wheels' tachos and truth differ: the robot's real track is narrower than the width the 2D world implies",
      abs(odom.pose()[2] - belief_yaw) < 0.05 and abs(pose[2] - odom.pose()[2]) > 0.3, (pose, odom.pose()))

# ---- the server: --sim over HTTP (MuJoCo is its default), once, in real time -----------------------------------------------------
def http(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


NXT_WEB = os.environ.get("NXT_WEB", str(NXT_DIR / ".venv" / "bin" / "nxt-web"))
tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, NXT_LAB_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs"), MINIVIEW_DATA=str(tmp / "obs"))
for name in ("turn_rad_s", "turn_slip", "track_geometry"):
    try:
        WorldParams.from_dict({name: 1.0})
        said = ""
    except ValueError as exc:
        said = str(exc)
    check(f"WorldParams refuses {name}, naming it as removed with the kinematic engine (ADR-0039)", name in said and "removed" in said and "kinematic" in said, said)
check("the kinematic world is gone: nxt_lab.world has WorldParams, Box, load_scene and no World", not hasattr(world_module, "World") and not hasattr(world_module, "ray_box_distance")
      and not hasattr(WorldParams(), "turn_slip"))
bad = subprocess.run([NXT_WEB, "--engine", "mujoco", "--fake"], capture_output=True, text=True, env=env)
check("--engine is not an option any more (MuJoCo is the only engine)", bad.returncode == 2 and "unrecognized arguments: --engine" in bad.stderr, bad.stderr[-160:])
(tmp / "params.json").write_text(json.dumps({"turn_slip": 0.9}))
try:
    bad = subprocess.run([NXT_WEB, "--sim", "--world", str(APARTMENT), "--sim-params", str(tmp / "params.json"), "--port", "9184", "--gate-port", "0"],
                         capture_output=True, text=True, env=env, timeout=30)
    check("--sim-params naming turn_slip is refused with the reason, before the world is built",
          bad.returncode == 2 and "turn_slip" in bad.stderr and "removed" in bad.stderr and "kinematic" in bad.stderr, bad.stderr[-200:])
except subprocess.TimeoutExpired:
    check("--sim-params naming turn_slip is refused with the reason, before the world is built", False, "nxt-web started instead of refusing")

(tmp / "config.json").write_text(json.dumps(Config().to_dict()))
port = 9181
proc = subprocess.Popen([NXT_WEB, "--sim", "--world", str(APARTMENT), "--start", "0", "2", "90", "--port", str(port),
                         "--gate-port", "0", "--config", str(tmp / "config.json")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
try:
    print("server:", proc.stdout.readline().strip())
    base = f"http://127.0.0.1:{port}"
    status = http(base, "/api/status")[1]
    check("status: connected, link sim, the engine in the link's detail",
          status["connected"] and status["link"] == "sim" and "mujoco simulator" in status["link_detail"], status["link_detail"])
    check("N2: status says the engine is mujoco, and the brick is not named 'fake'",
          status.get("simulator") == {"engine": "mujoco"} and status["name"] != "fake", {k: status.get(k) for k in ("name", "simulator")})
    code, truth = http(base, "/api/sim/truth")
    check("GET /api/sim/truth: the chassis' pose at the start given",
          code == 200 and abs(truth["pose"][1] - 2.0) < 1e-3 and abs(truth["pose"][2] - math.pi / 2) < 1e-3, truth)
    rec = http(base, "/api/record/start", {})[1]["recording"][:-4]
    session = http(base, "/api/lock", {"action": "acquire", "client": "sim-test"})[1]["session"]
    deadline = time.monotonic() + 12.0
    flag = None
    while time.monotonic() < deadline and not flag:
        http(base, "/api/drive", {"left": 100, "right": 100, "session": session})
        time.sleep(0.2)
        flag = (http(base, "/api/status")[1]["deadman"]["state"] or {}).get("obstacle_stop")
    status = http(base, "/api/status")[1]
    check("driving north at the wall over HTTP: the obstacle stop fires, from the physics world's distance", flag, status["deadman"]["state"])
    pose = http(base, "/api/sim/truth")[1]["pose"]
    check("and the truth is 15 cm + 10 cm short of the north wall's face at y = 2.94 (within 2 cm)", abs(pose[1] - (2.94 - 0.25)) < 0.02, pose)
    samples = http(base, "/api/live?since=0")[1]["samples"]
    check("the live samples carry the world's ultrasonic", samples and samples[-1]["sensors"]["4"]["value"] is not None
          and samples[-1]["sensors"]["4"]["value"] <= 15, samples[-1]["sensors"] if samples else None)
    http(base, "/api/stop", {"session": session})
    http(base, "/api/record/stop", {})
    run = mcapio.read(keys.run_dir(tmp / "obs", f"nxt/apartment/{rec}"), keep_raw=True)[0][2]
    check("the run it recorded says which engine made it: simulator.engine is mujoco", run.get("simulator") == {"engine": "mujoco"}, run.get("simulator"))
    check("and its belief's wheel geometry is the model's (an effective track width near the rows' 0.14 m), not the 2D world's 0.4 m",
          run["odometry"]["source"] == "sim world" and 0.14 <= run["odometry"]["track_width_m"] <= 0.18, run.get("odometry"))
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("SIM MUJOCO", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
