"""The row's proof for RFC-0040 step S1: a goal planned on a prior map before the robot moves, the NXT in a simulator. nxt-web runs the
simulated NXT in the apartment (the kinematic engine, and MuJoCo where its meshes are built and nxt-web's venv has it: else a SKIP line says
so), lego-connect serves the robot and depth sockets in front of its gate, and the navigator API (NavServer, the NXT's profile and the core's
LEGO plugin set, as test_prior_goal) is given `goal.start` with a start pose and a `map`: a wall only the file knows, across the way from the
robot's start (0, 2.3) to the goal (1.0, 2.3), with its gap at the south end. The navigator is placed at the start pose by the operator's word
(`place`), the first plan is made on the file, round the wall's south end (a free grid would go straight), and the simulator's own truth, sampled
every 20 ms from before the goal starts, shows the robot had not moved when that plan was written; then it drives (the truth moves). The truth is
nxt-web's own port: the navigator never sees it (ADR-0022), this test reads it as the runner would. It never touches the duck's simulator, its
lock or port 8060 or 8070: free loopback ports of its own.
Run: make test-lego, or `uv run python tests/test_prior_sim.py` in libs/navcore (needs nxt-web's and lego-connect's venvs: make nxt-sync libs-sync)."""

import atexit
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.request
from pathlib import Path

from navcore import plugins, runlog
from navcore.interfaces import RobotKit
from navcore.navigator import Navigator
from navcore.server import GoalRun, NavServer
from runfile import gridfile

from mapfiles import write_map
from support import REPO, ROBOTS, check, finish, profile

NXT_WEB = os.environ.get("NXT_WEB", str(REPO / "apps" / "nxt-web" / ".venv" / "bin" / "nxt-web"))
LEGO_CONNECT = os.environ.get("LEGO_CONNECT", str(REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect"))
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"
MESHES = REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl"
START = (0.0, 2.3, math.pi / 2)                 # the robot's start in the apartment, facing north, in the site frame (the apartment's)
D = 0.3 / (100 * 9.0) * 360.0 / math.pi         # the kinematic world's tachos' geometry, as test_nxt_sim gives its connector

for binary in (NXT_WEB, LEGO_CONNECT):
    if not Path(binary).is_file():
        print(f"FAIL {binary} is not there: make nxt-sync and make libs-sync build it")
        sys.exit(1)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(cond, seconds=20.0, every=0.05):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def wall_map(folder: Path) -> Path:
    """4 m x 4 m at 0.05, origin (-2, 0): a wall across x 0.45 to 0.60 from y 1.5 up to the map's north edge (4.0, beyond which is no ground to
    plan on) and nothing else: the only way round is its south end, below y 1.5. (A wall that stopped short of the edge left a north way round
    that costs about as much, and the first plan took either: 2 runs of 5.)"""
    rows = ["." * 49 + "###" + "." * 28 if r < 50 else "." * 80 for r in range(80)]
    return write_map(folder, rows, 0.05, (-2.0, 0.0))


KIT = RobotKit(load_plugins=lambda p: plugins.load(p), local_controller=lambda p, s, t: plugins.local_controller(p, s, t),
               joints=(), recovery=types.SimpleNamespace(CREEP_M=0.1, MAX_ATTEMPTS=0, pose_refusal=lambda out: False))


class Core(Navigator):
    kit = KIT


def prove(engine: str) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="pm-"))
    atexit.register(shutil.rmtree, tmp, True)
    (tmp / "config.json").write_text(json.dumps({"sample_hz": 20.0}))
    http, gate = free_port(), free_port()
    env = dict(os.environ, NXT_LAB_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs"), MINIVIEW_DATA=str(tmp / "obs"))
    procs, run = [], None
    robot_sock, depth_sock = tmp / "robot.sock", tmp / "depth.sock"
    prof = profile("nxt")
    data = tmp / "data"
    samples = []                       # (wall_ns, x, y, yaw) of nxt-web's truth, from before the goal
    stop_sampling = threading.Event()

    def truth() -> tuple:
        with urllib.request.urlopen(f"http://127.0.0.1:{http}/api/sim/truth", timeout=5) as r:
            return tuple(json.loads(r.read())["pose"])

    def sampler() -> None:
        while not stop_sampling.is_set():
            try:
                t = truth()
                samples.append((time.time_ns(), *t[:3]))
            except OSError:
                pass
            time.sleep(0.02)

    class Goal(GoalRun):
        def new_runlog(self, name, out, goal_run):
            return runlog.RunLog(data, runlog.robot_record("nxt", prof), "apartment", name, "goal-run",
                                 runlog.declared_signals(imu=False, body_state=False), {"program": "navcore-test", "version": "0"},
                                 goal_run={**goal_run, "robot": "nxt"}, frame_kind=runlog.RANGE_FRAME)

        def new_navigator(self, out):
            return Core({"robot": robot_sock, "depth": depth_sock}, lambda: prof, log=out / "ticks.jsonl", runlog=self.runlog,
                        client=self.server.client)

    class Server(NavServer):
        name = "nxt-sim-test-server"

        def new_run(self, spec):
            return Goal(self, spec)

    try:
        cmd = [NXT_WEB, "--sim", "--world", str(APARTMENT), "--start", "0", "2.3", "90", "--port", str(http), "--gate-port", str(gate),
               "--config", str(tmp / "config.json"), "--engine", engine]
        for c in (cmd, [LEGO_CONNECT, "--gate", f"127.0.0.1:{gate}", "--socket", str(robot_sock), "--depth-socket", str(depth_sock),
                       "--profile", str(ROBOTS["nxt"]), "--odom-sprocket-diameter-m", str(D), "--odom-track-width-m", "0.4"]):
            p = subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
            procs.append(p)
            p.stdout.readline()
        check(f"{engine}: nxt-web and lego-connect are up on free ports, the robot socket and the depth socket exist",
              wait_for(lambda: robot_sock.exists() and depth_sock.exists(), 20) and all(p.poll() is None for p in procs), [p.poll() for p in procs])
        t0 = wait_for(lambda: truth(), 30)
        check(f"{engine}: the simulator's truth reads the start (0, 2.3) facing north",
              t0 and math.dist(t0[:2], START[:2]) < 0.05 and abs(t0[2] - START[2]) < 0.1, t0)

        wall = wall_map(tmp / "wall")
        sha = gridfile.read(wall).sha256
        spec = {"kind": "point", "params": {"x": 1.0, "y": 2.3}, "goal_run": {"id": 1, "name": "prior map"},
                "start_pose": {"x": START[0], "y": START[1], "yaw": START[2]},
                "map": {"path": str(wall), "sha256": sha, "source": "grid_file", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}}
        srv = Server({"robot": robot_sock, "depth": depth_sock}, data, tmp / "out", scene="apartment", client="prior-sim-test")
        threading.Thread(target=sampler, daemon=True).start()
        time.sleep(0.5)                               # the truth at rest, before the goal
        answer = srv.call("goal.start", spec)
        check(f"{engine}: goal.start with a start pose and a map is taken: a run key, and the robot placed at the start pose",
              "run_key" in answer and answer.get("placed", {}).get("pose", {}).get("y") == 2.3, answer)
        run = srv.run
        plan = wait_for(lambda: next((r for r in map(json.loads, (run.out / "ticks.jsonl").read_text().splitlines()) if r.get("event") == "plan"), None), 30)
        check(f"{engine}: the first plan is made, from the placed pose (0, 2.3), and it goes round the wall's south end: its lowest y is under 1.5 (a free grid is straight, y 2.3)",
              plan and math.dist(plan["pose"][:2], START[:2]) < 0.05 and min(p[1] for p in plan["path"]) < 1.5 and plan["path"][-1][0] > 0.9,
              plan and (plan["pose"], min(p[1] for p in plan["path"])) or (srv.call("goal.status", {})["state"], srv.call("goal.status", {})["reason"],
                                                                           [d["text"] for d in srv.call("goal.status", {})["decisions"]][-3:]))
        moved_at = next((t for t, x, y, yaw in samples if math.dist((x, y), t0[:2]) > 0.005 or abs(yaw - t0[2]) > 0.02), None)
        n_before = sum(1 for s in samples if plan and s[0] < plan["wall_ns"])
        check(f"{engine}: the robot had not moved when that plan was written: the simulator's truth, sampled {n_before} times before it, is at its start to 5 mm and 0.02 rad",
              plan and n_before >= 10 and (moved_at is None or moved_at > plan["wall_ns"]),
              (n_before, plan and moved_at and (moved_at - plan["wall_ns"]) / 1e6))
        rows = [json.loads(line) for line in (run.out / "ticks.jsonl").read_text().splitlines()]
        maps = [r for r in rows if r.get("event") == "map"]
        check(f"{engine}: the run recorded its map once, before that plan: prior, the file's sha256 and path, the anchor and the extent",
              len(maps) == 1 and maps[0]["mode"] == "prior" and maps[0]["sha256"] == sha and maps[0]["path"] == str(wall) and maps[0]["source"] == "grid_file"
              and maps[0]["extent"] == [-2.0, 2.0, 0.0, 4.0] and rows.index(maps[0]) < rows.index(plan), maps)
        moves = wait_for(lambda: next((s for s in samples if math.dist((s[1], s[2]), t0[:2]) > 0.03 or abs(s[3] - t0[2]) > 0.3), None), 20)
        check(f"{engine}: and then the robot drives: the truth leaves the start by 3 cm or 0.3 rad", moves is not None, samples[-1] if samples else None)
        srv.call("goal.cancel", {})
        wait_for(lambda: srv.call("goal.status", {})["state"] in ("cancelled", "reached", "failed", "stalled", "stopped_by_guardrail", "timeout"), 20)
        check(f"{engine}: the goal is cancelled and the lease given back", srv.call("goal.status", {})["state"] == "cancelled", srv.call("goal.status", {})["state"])
    finally:
        stop_sampling.set()
        if run is not None and run.state not in ("cancelled", "reached", "failed", "stalled", "stopped_by_guardrail", "timeout"):
            run.cancel("test over")
            time.sleep(1.0)
        for p in reversed(procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()


prove("kinematic")
if not MESHES.is_file():
    print(f"SKIP mujoco: no meshes in {MESHES.parent} (make ldraw-fetch robots-lego builds them): only the kinematic engine was run")
elif not list((REPO / "apps" / "nxt-web" / ".venv").glob("lib/python*/site-packages/mujoco")):
    print("SKIP mujoco: nxt-web's venv has no mujoco (make nxt-sync): only the kinematic engine was run")
else:
    prove("mujoco")

finish("PRIOR MAP ON THE NXT IN A SIMULATOR")
