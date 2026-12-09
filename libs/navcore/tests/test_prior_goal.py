"""A goal with a prior map through the navigator API (RFC-0040 step S1; navcore.server.NavServer, `goal.start`'s `map`): on the NXT's profile
and the LEGO plugin set against a stub connector, a goal naming a grid file plans on it. A wall only the file knows, with a gap at its north
end, across the way from the start pose to the goal: the first plan goes round it, is made before the robot has been sent a single move, and the
run records `map {mode: prior, source, id, path, sha256, anchor, ...}` once, before that plan. The anchor places the file: the same wall
shifted by the anchor is gone round at its new place. A goal with no map plans on the free box as before. Refused before the robot is
leased (the stub sees no `gate.acquire`) and with a reason in the answer: a map with no start pose, a sha256 that is not the pair's (both
named), a key outside the YAML subset, a field that is not a map, an exploring kind. Stub kinematics, no simulator, no duck, no brick.
Run: make test-lego, or `uv run python tests/test_prior_goal.py` in libs/navcore."""

import json
import math
import shutil
import socketserver
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

from navcore import plugins, runlog
from navcore.interfaces import RobotKit
from navcore.navigator import Navigator
from navcore import server as navserver
from navcore.server import GoalRun, NavServer
from runfile import gridfile, jsonrpc, mcapio, validate

from mapfiles import write_map
from support import check, finish, profile

tmp = Path(tempfile.mkdtemp(prefix="prior-goal-"))
prof = profile("nxt")


class Stub:
    """A connector's robot and depth sockets: a kinematic point (the last move held for 0.6 s), range frames of nothing in range. It keeps the
    wall-clock time of every move that is not a zero, to say whether the robot was sent anywhere before a plan was made."""

    def __init__(self):
        self.robot_path, self.depth_path = tmp / "robot.sock", tmp / "depth.sock"
        self.calls, self.moves, self.lock, self.stop = [], [], threading.Lock(), threading.Event()
        self.x = self.y = self.yaw = 0.0
        self.cmd, self.cmd_at, self.last, self.seq = (0.0, 0.0), 0.0, time.monotonic(), 0
        self.state_delay_s = 0.0          # how long a new state subscription waits before its first state: a connector that is slow to see the robot
        stub = self

        class Robot(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    if stub.stop.is_set():
                        return
                    method, rid, params = jsonrpc.read_request(line)
                    stub.calls.append(method)
                    if method == "robot.subscribe":
                        self.wfile.write((json.dumps(jsonrpc.result(rid, {})) + "\n").encode())
                        self.wfile.flush()
                        end = time.monotonic() + stub.state_delay_s
                        while time.monotonic() < end and not stub.stop.is_set():
                            time.sleep(0.02)
                        while not stub.stop.is_set():
                            try:
                                self.wfile.write((json.dumps({"jsonrpc": "2.0", "method": "robot.state", "params": stub.state()}) + "\n").encode())
                                self.wfile.flush()
                            except OSError:
                                return
                            time.sleep(0.05)
                        return
                    self.wfile.write((json.dumps(jsonrpc.answer(line, stub.call)) + "\n").encode())
                    self.wfile.flush()

        class Depth(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    method, rid, params = jsonrpc.read_request(line)
                    if method == "range.stream":
                        self.wfile.write((json.dumps(jsonrpc.result(rid, {})) + "\n").encode())
                        while not stub.stop.is_set():
                            stub.seq += 1
                            note = {"jsonrpc": "2.0", "method": "range.frame", "params": {"t_ns": time.monotonic_ns(), "range_m": None, "seq": stub.seq}}
                            try:
                                self.wfile.write((json.dumps(note) + "\n").encode())
                                self.wfile.flush()
                            except OSError:
                                return
                            time.sleep(0.07)
                        return
                    self.wfile.write((json.dumps(jsonrpc.result(rid, {"name": "stub", "protocol": 1})) + "\n").encode())
                    self.wfile.flush()

        socketserver.ThreadingUnixStreamServer.daemon_threads = True
        self.servers = [socketserver.ThreadingUnixStreamServer(str(self.robot_path), Robot), socketserver.ThreadingUnixStreamServer(str(self.depth_path), Depth)]
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()

    def advance(self) -> None:
        now = time.monotonic()
        vx, vyaw = self.cmd if now - self.cmd_at < 0.6 else (0.0, 0.0)
        dt, self.last = now - self.last, now
        self.yaw += vyaw * dt
        self.x += vx * math.cos(self.yaw) * dt
        self.y += vx * math.sin(self.yaw) * dt

    def state(self) -> dict:
        with self.lock:
            self.advance()
            return {"t_ns": time.monotonic_ns(), "wall_ns": time.time_ns(), "epoch": 1, "odom": {"position": [self.x, self.y, 0.0], "yaw": self.yaw},
                    "safety": {"obstacle_stop": False, "deadman_stop": False}}

    def call(self, method: str, params: dict):
        if method == "hello":
            return {"name": "stub-connector", "version": "0", "protocol": 1}
        if method in ("gate.acquire", "gate.release"):
            return {}
        if method == "robot.move":
            with self.lock:
                self.advance()
                self.cmd, self.cmd_at = (float(params["vx"]), float(params["vyaw"])), time.monotonic()
                if self.cmd != (0.0, 0.0):
                    self.moves.append(time.time_ns())
            return {}
        if method == "robot.state":
            return self.state()
        raise jsonrpc.UnknownMethod(method)

    def close(self) -> None:
        self.stop.set()
        for s in self.servers:
            s.shutdown()
            s.server_close()


KIT = RobotKit(load_plugins=lambda p: plugins.load(p), local_controller=lambda p, s, t: plugins.local_controller(p, s, t),
               joints=(), recovery=types.SimpleNamespace(CREEP_M=0.1, MAX_ATTEMPTS=0, pose_refusal=lambda out: False))


class Core(Navigator):
    kit = KIT


stub = Stub()
data = tmp / "data"


class Goal(GoalRun):
    def new_runlog(self, name, out, goal_run):
        return runlog.RunLog(data, runlog.robot_record("nxt", prof), "unmapped", name, "goal-run", runlog.declared_signals(imu=False, body_state=False),
                             {"program": "navcore-test", "version": "0"}, goal_run={**goal_run, "robot": "nxt"}, frame_kind=runlog.RANGE_FRAME)

    def new_navigator(self, out):
        return Core({"robot": stub.robot_path, "depth": stub.depth_path}, lambda: prof, log=out / "ticks.jsonl", runlog=self.runlog,
                    client=self.server.client)


class Server(NavServer):
    name = "nxt-test-server"

    def new_run(self, spec):
        return Goal(self, spec)

    def range_sensing(self):
        return KIT.load_plugins(prof)["range_sensing"]


srv = Server({"robot": stub.robot_path, "depth": stub.depth_path}, data, tmp / "out", client="prior-goal-test")


def wall_map(folder: Path) -> Path:
    """3 m square, 0.05 cells, origin (-1.5, -1.5): a wall across x 0.45 to 0.60 from y -1.5 up to 1.0, a gap above it."""
    rows = ["." * 60 if r < 10 else "." * 39 + "###" + "." * 18 for r in range(60)]
    return write_map(folder, rows, 0.05, (-1.5, -1.5))


_ids = iter(range(100, 200))


def goal(kind="point", at=(1.0, 0.0), start=(0.0, 0.0, 0.0), map=None, **more) -> dict:
    """The goal's own id, so two goals started in one second do not name one run."""
    spec = {"kind": kind, "params": {"x": at[0], "y": at[1]}, "goal_run": {"id": next(_ids), "name": "prior"}, **more}
    if start is not None:
        spec["start_pose"] = {"x": start[0], "y": start[1], "yaw": start[2]}
    if map is not None:
        spec["map"] = map
    return spec


def wait_for(cond, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.05)
    return None


def ticks(path) -> list:
    """The log's complete lines: the navigator is writing it while this reads, and a loaded machine shows a line half written (a JSONDecodeError
    in the gate twice running); the last line is only a row once it ends with its newline."""
    text = path.read_text()
    return [json.loads(line) for line in text[:text.rfind("\n") + 1].splitlines()]


def run_goal(spec: dict) -> tuple:
    """Start `spec` through the API, wait for its first plan, cancel; (the answer, the log's rows, the wall-clock of the first move or None)."""
    stub.moves.clear()
    answer = srv.call("goal.start", spec)
    assert "run_key" in answer, answer
    run = srv.run
    seen = wait_for(lambda: [r for r in ticks(run.out / "ticks.jsonl") if r.get("event") == "plan"])
    first_move = min(stub.moves) if stub.moves else None
    srv.call("goal.cancel", {})
    wait_for(lambda: srv.call("goal.status", {})["state"] in ("cancelled", "reached", "failed", "stalled", "stopped_by_guardrail", "timeout"))
    rows = ticks(run.out / "ticks.jsonl")
    return answer, rows, first_move, bool(seen), run


def refused(spec: dict) -> dict:
    stub.calls.clear()
    return srv.call("goal.start", spec)["error"]


try:
    wall = wall_map(tmp / "wall")
    sha = gridfile.read(wall).sha256
    MAP = {"path": str(wall), "sha256": sha, "source": "grid_file", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}

    # ---- planned on the prior map before the robot moves ----------------------------------------------------------------------------------
    answer, rows, first_move, seen, first_run = run_goal(goal(map=MAP))
    plans = [r for r in rows if r.get("event") == "plan"]
    maps = [r for r in rows if r.get("event") == "map"]
    check("a goal with a map starts: the answer has the run key and where the robot was placed", seen and "run_key" in answer and answer["placed"]["pose"]["x"] == 0.0, answer)
    check("the first plan goes round the wall only the file knows (the free box would have gone straight): past y 1.0 on the way to (1, 0)",
          plans and max(p[1] for p in plans[0]["path"]) > 1.0 and plans[0]["path"][-1][0] > 0.9, plans and max(p[1] for p in plans[0]["path"]))
    check("... made from the placed start pose, before the robot was sent a move that was not a zero",
          plans and math.dist(plans[0]["pose"][:2], (0.0, 0.0)) < 0.03 and (first_move is None or first_move > plans[0]["wall_ns"]),
          (plans[0]["pose"] if plans else None, first_move, plans[0]["wall_ns"] if plans else None))
    check("the run records its map once, before that plan: prior, the file's path and sha256, its source, the anchor, the extent in the site frame",
          len(maps) == 1 and maps[0]["mode"] == "prior" and maps[0]["path"] == str(wall) and maps[0]["sha256"] == sha and maps[0]["source"] == "grid_file"
          and maps[0]["anchor"] == MAP["anchor"] and maps[0]["extent"] == [-1.5, 1.5, -1.5, 1.5] and maps[0]["frame"] == "site"
          and rows.index(maps[0]) < rows.index(plans[0]), maps)
    recs = mcapio.read(first_run.runlog.dir, keep_raw=True)
    in_run = [p for _, kind, p in recs if kind == "event" and p.get("kind") == "map"]
    bad, last_t = [], 0.0
    for t, kind, p in recs:
        err = validate.check(t, kind, p, last_t)
        if err:
            bad.append((kind, err))
        last_t = max(last_t, t)
    check("the Observatory run holds the map record too, as an event: its raw is the prior's mode, sha256, anchor and path, and the validator takes every record",
          len(in_run) == 1 and in_run[0]["raw"]["mode"] == "prior" and in_run[0]["raw"]["sha256"] == sha and in_run[0]["raw"]["anchor"] == MAP["anchor"]
          and in_run[0]["raw"]["path"] == str(wall) and not bad, (in_run, bad[:2]))

    # ---- the anchor places the file: the wall is at x 2.45 to 2.60 and the gap at y 4.0 ---------------------------------------------------------
    moved = {**MAP, "anchor": {"x": 2.0, "y": 3.0, "yaw": 0.0}}
    answer, rows, first_move, seen, _ = run_goal(goal(at=(3.0, 3.0), start=(2.0, 3.0, 0.0), map=moved))
    plans = [r for r in rows if r.get("event") == "plan"]
    maps = [r for r in rows if r.get("event") == "map"]
    check("with the anchor (2, 3) the same file is a wall at x 2.45 to 2.60: the plan from (2, 3) to (3, 3) goes round it, past y 4.0",
          seen and plans and max(p[1] for p in plans[0]["path"]) > 4.0 and plans[0]["path"][-1][0] > 2.9, plans and max(p[1] for p in plans[0]["path"]))
    check("... and the record has the anchor and the extent shifted by it", len(maps) == 1 and maps[0]["anchor"] == moved["anchor"]
          and maps[0]["extent"] == [0.5, 3.5, 1.5, 4.5], maps)

    # ---- a map whose source is `scene` (contract 1.11, the runner's scene mode) is recorded as the scene, not as a prior map -------------------
    scene_map = {**MAP, "source": "scene"}
    answer, rows, first_move, seen, scene_run = run_goal(goal(map=scene_map))
    maps = [r for r in rows if r.get("event") == "map"]
    check("a map with source scene is taken and recorded as mode scene, source scene (the file's own fields are those of any map)",
          seen and "run_key" in answer and len(maps) == 1 and maps[0]["mode"] == "scene" and maps[0]["source"] == "scene" and maps[0]["sha256"] == sha
          and maps[0]["path"] == str(wall), maps)
    in_run = [p for _, kind, p in mcapio.read(scene_run.runlog.dir, keep_raw=True) if kind == "event" and p.get("kind") == "map"]
    check("... and the Observatory run's map event says scene too", len(in_run) == 1 and in_run[0]["raw"]["mode"] == "scene" and in_run[0]["raw"]["source"] == "scene", in_run)
    hello = srv.call("hello", {})
    check("hello (contract 1.11) says what the NXT's plugin set senses: no drops (its ultrasonic reports none)",
          hello["contract"] == "1.11" and hello["senses"] == {"drops": False}, hello)

    # ---- a goal with no map is as before: the free box, straight ahead ---------------------------------------------------------------------
    answer, rows, first_move, seen, _ = run_goal(goal())
    plans = [r for r in rows if r.get("event") == "plan"]
    maps = [r for r in rows if r.get("event") == "map"]
    check("a goal with no map plans on the free box, as before: recorded as free_box, the path straight (no detour north)",
          seen and len(maps) == 1 and maps[0]["mode"] == "free_box" and plans and max(abs(p[1]) for p in plans[0]["path"]) < 0.3, maps)

    # ---- a connector that is slow to give its first state (seen on MuJoCo, 3 runs in 9): the placement is the word about where the robot is
    # now, which wants its odometry now, so a goal with a map waits for the first state before it places and plans ----------------------------
    stub.state_delay_s = 1.0
    answer, rows, first_move, seen, _ = run_goal(goal(map=MAP))
    plans = [r for r in rows if r.get("event") == "plan"]
    check("a robot whose first state comes a second after the goal starts is still placed and planned for on the map: the plan round the wall, not a refusal",
          seen and plans and max(p[1] for p in plans[0]["path"]) > 1.0 and math.dist(plans[0]["pose"][:2], (0.0, 0.0)) < 0.03,
          (seen, plans and max(p[1] for p in plans[0]["path"]), [r for r in rows if r.get("status") == "refused"][:1]))
    stub.state_delay_s = 30.0
    navserver.STATE_WAIT_S = 0.5
    stub.calls.clear()
    err = srv.call("goal.start", goal(map=MAP)).get("error", {})
    check("a robot that gives no state at all: the goal does not start, saying so, and the lease is given back",
          err.get("code") == "start_failed" and "state" in err.get("message", "") and "gate.release" in stub.calls, (err, stub.calls))
    stub.state_delay_s = 0.0

    # ---- refused before the robot is leased, with a reason --------------------------------------------------------------------------------
    last = srv.run
    err = refused(goal(start=None, map=MAP))
    check("a prior map with no start pose is refused, saying the robot must be placed on the map", err["code"] == "map_needs_start_pose"
          and "start_pose" in err["message"] and "placed" in err["message"], err)
    check("... before the robot is leased or anything moves: the stub was asked nothing a lease or a move is", "gate.acquire" not in stub.calls and "robot.move" not in stub.calls, stub.calls)
    check("... and no goal run was made: the server's run is still the last goal's", srv.run is last)
    err = refused(goal(map={**MAP, "sha256": "a" * 64}))
    check("a sha256 that is not the pair's is refused, naming both", err["code"] == "bad_map" and sha in err["message"] and "a" * 64 in err["message"], err)
    check("... before the lease", "gate.acquire" not in stub.calls, stub.calls)
    bad = write_map(tmp / "bad", ["#."], 0.05, yaml_extra="colour: red\n")
    err = refused(goal(map={**MAP, "path": str(bad)}))
    check("a file with a key outside the YAML subset is refused, naming the key", err["code"] == "bad_map" and "colour" in err["message"], err)
    err = refused(goal(map={**MAP, "path": str(tmp / "nowhere.yaml")}))
    check("a path with no file is refused, naming it", err["code"] == "bad_map" and "nowhere.yaml" in err["message"], err)
    for label, m in (("a path that is not a string", {**MAP, "path": 3}), ("no sha256", {k: v for k, v in MAP.items() if k != "sha256"}),
                     ("a sha256 in capitals", {**MAP, "sha256": sha.upper()}), ("an unknown source", {**MAP, "source": "napkin"}),
                     ("no anchor", {k: v for k, v in MAP.items() if k != "anchor"}), ("an anchor with a string in it", {**MAP, "anchor": {"x": "1", "y": 0, "yaw": 0}}),
                     ("a list", [MAP])):
        err = refused(goal(map=m))
        check(f"a map with {label} is refused as a bad map", err["code"] == "bad_map", err)
    srv.links["camera"] = tmp / "camera.sock"          # only so that the kinds that look for objects reach the map's refusal: no camera is opened
    for kind in ("explore", "inventory", "go_to_object"):
        err = refused({**goal(kind=kind, map=MAP), "params": {"find": "cup"} if kind == "go_to_object" else {}})
        check(f"a goal of kind {kind} with a prior map is refused: it needs a map that grows", err["code"] == "bad_map" and kind in err["message"], err)
    del srv.links["camera"]
    check("none of those refusals touched the robot: no lease, no move", "gate.acquire" not in stub.calls and "robot.move" not in stub.calls, stub.calls)
finally:
    time.sleep(0.2)
    stub.close()
    shutil.rmtree(tmp, ignore_errors=True)

finish("PRIOR MAP GOAL")
