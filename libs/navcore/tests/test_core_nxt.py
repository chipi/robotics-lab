"""The core on the LEGO robots' profiles (RFC-0038 step 6d, the row's proof): navcore's Navigator, configured on the NXT's and the EV3's profile
with the LEGO plugin set, against a stub connector that serves only the robot socket and the depth socket. No map socket is given to it, none
exists, and the navigator builds with no `mapd`; the watchdog and health threads never start, the profile having no `anomalies` and no `health`
block; the calibration row carries no `tof` and no `sensor` key; a goal 0.6 m ahead is driven to and reached on the stub's kinematics. A profile
that lacks a universal key is refused, naming it. The stub's states are its own odometry, its depth frames "nothing in range" (`stub.range_m`
sets a reading); no simulator, no brick, no duck (this package imports none). A goal run of the NXT is written by the navigator through navcore's
RunWriter (step 9c) and read back by runfile's reader, validator and catalog, the Observatory's: the robot is nxt, the range frames are in it,
no depth frame. Run: make test-lego, or `uv run python tests/test_core_nxt.py` in libs/navcore."""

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
from navcore.follow import Twist
from navcore.interfaces import RULES, RobotKit
from navcore.navigator import Navigator
from navcore.universal import MissingUniversalKey
from runfile import jsonrpc, mcapio, validate
from runfile.profile import Profile

from support import check, finish, profile

tmp = Path(tempfile.mkdtemp(prefix="lego-core-"))


class Stub:
    """A connector's two sockets: the robot's (hello, gate.acquire/release, robot.move, robot.subscribe) and the depth sensor's (range.stream).
    The robot is a kinematic point: the last move, held for 0.6 s (a deadman), integrated into the odometry the states carry."""

    def __init__(self, name: str):
        self.dir = tmp / name
        self.dir.mkdir()
        self.robot_path, self.depth_path, self.map_path = self.dir / "robot.sock", self.dir / "depth.sock", self.dir / "map.sock"
        self.map_connections = 0       # a connector has no map socket; this one exists only to see whether a navigator opens one it was handed
        self.calls, self.lock, self.stop = [], threading.Lock(), threading.Event()
        self.x = self.y = self.yaw = 0.0
        self.cmd, self.cmd_at, self.last = (0.0, 0.0), 0.0, time.monotonic()
        self.seq = 0
        self.range_m = None             # what the depth socket's frames read: nothing in range, until a test sets a distance
        stub = self

        class Robot(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    if stub.stop.is_set():
                        return
                    method, rid, params = jsonrpc.read_request(line)
                    stub.calls.append(("robot", method))
                    if method == "robot.subscribe":
                        self.wfile.write((json.dumps(jsonrpc.result(rid, {})) + "\n").encode())
                        self.wfile.flush()
                        while not stub.stop.is_set():
                            note = {"jsonrpc": "2.0", "method": "robot.state", "params": stub.state()}
                            try:
                                self.wfile.write((json.dumps(note) + "\n").encode())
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
                    stub.calls.append(("depth", method))
                    if method == "range.stream":
                        self.wfile.write((json.dumps(jsonrpc.result(rid, {})) + "\n").encode())
                        while not stub.stop.is_set():
                            stub.seq += 1
                            note = {"jsonrpc": "2.0", "method": "range.frame", "params": {"t_ns": time.monotonic_ns(), "range_m": stub.range_m, "seq": stub.seq}}
                            try:
                                self.wfile.write((json.dumps(note) + "\n").encode())
                                self.wfile.flush()
                            except OSError:
                                return
                            time.sleep(0.07)
                        return
                    self.wfile.write((json.dumps(jsonrpc.result(rid, {"name": "stub", "protocol": 1})) + "\n").encode())
                    self.wfile.flush()

        class Map(socketserver.StreamRequestHandler):
            def handle(self):
                stub.map_connections += 1

        socketserver.ThreadingUnixStreamServer.daemon_threads = True
        self.servers = [socketserver.ThreadingUnixStreamServer(str(self.robot_path), Robot),
                        socketserver.ThreadingUnixStreamServer(str(self.depth_path), Depth),
                        socketserver.ThreadingUnixStreamServer(str(self.map_path), Map)]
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
                    "move": {"applied": [0.0, 0.0, 0.0], "limited_by": []},      # as outpost_connect.state sends it, every state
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
            return {}
        if method == "robot.state":
            return self.state()
        if method == "robot.health":       # what the connector passes on from nxt-web: its own shape, not robotd's (no `healthy`, no `motors`)
            return {"ok": True, "error": None, "battery_mv": 7800, "link": "usb", "link_detail": None}
        raise jsonrpc.UnknownMethod(method)

    def close(self) -> None:
        self.stop.set()
        for s in self.servers:
            s.shutdown()
            s.server_close()


class Core(Navigator):
    """The navigator a LEGO robot builds on: the plugin set its profile names, through the core's loader (step 7), no calibration keys of its own."""
    kit = RobotKit(load_plugins=lambda p: plugins.load(p), local_controller=lambda p, s, t: plugins.local_controller(p, s, t),
                   joints=(), recovery=types.SimpleNamespace(CREEP_M=0.1, MAX_ATTEMPTS=0, pose_refusal=lambda out: False))


for robot, speed in (("nxt", 0.3), ("ev3", 0.497)):
    for variant in ("sim", "real"):
        tag = f"{robot}/{variant}"
        prof = profile(robot, variant)
        stub = Stub(f"{robot}-{variant}")
        log = tmp / f"{robot}-{variant}.jsonl"
        sockets = {"robot": stub.robot_path, "depth": stub.depth_path}          # no `map`: the stub has none to give
        try:
            nav = Core(sockets, lambda: prof, log=log, client="lego-core-test")
        except Exception as exc:                                              # noqa: BLE001 - said, with the rest of the checks skipped
            check(f"{tag}: the core builds on the profile against the stub connector", False, f"{type(exc).__name__}: {exc}")
            stub.close()
            continue
        try:
            check(f"{tag}: the core builds on the profile against the stub connector, given no map socket", True)
            check(f"{tag}: no map connection: the localisation names no map service, the navigator has no mapd and binds none",
                  nav.localisation.source is None and nav.mapd is None and nav.localisation.rpc is None, (nav.localisation.source, nav.mapd))
            check(f"{tag}: the watchdog and health threads never started (the profile has no anomalies and no health block, and no run log is written)",
                  prof.get("anomalies") is None and prof.get("health") is None and nav.anomalies is None and nav._beat is None
                  and getattr(nav, "_watchdog_thread", None) is None and getattr(nav, "_health_thread", None) is None and nav._body is None and nav._stops is None,
                  (nav._beat, getattr(nav, "_watchdog_thread", None), getattr(nav, "_health_thread", None)))
            first = json.loads(log.read_text().splitlines()[0])
            check(f"{tag}: the plugin set is the profile's, resolved by the core: the five capability names, rules@1 the local controller",
                  {i: p.ident for i, p in nav.plugins.items()} == {"locomotion": "diffdrive@1", "range_sensing": "range1d@1", "localisation": "dead_reckoning@1",
                                                                  "looking": "looking@none", "local_controller": RULES}
                  and nav.controller.ident == RULES, {i: p.ident for i, p in nav.plugins.items()})
            check(f"{tag}: the calibration row has no tof and no sensor key: the kit gave none",
                  first["event"] == "calibration" and "tof" not in first and "sensor" not in first and first["profile"]["id"] == prof.id
                  and first["odom_scale"] == 1.0 and first["profile"]["plugins"]["localisation"] == "dead_reckoning@1", sorted(first))

            p = prof
            check(f"{tag}: the universal numbers are the profile's: rings, stuck, slow clearance, pace, rest, cell",
                  (nav.fp.lethal_m, nav.fp.inflate_m) == (p.footprint.lethal_m, p.footprint.inflate_m)
                  and (nav.loco.stuck.window_s, nav.loco.stuck.moved_max_m, nav.loco.slow_clearance_m) == (3.0, 0.05, p.locomotion.slow_clearance_m)
                  and nav.pace_cfg.caution_mps == p.locomotion.pace.caution_mps == p.locomotion.slowest_mps
                  and (nav.rest_limits.window_s, nav.rest_limits.still_m, nav.rest_limits.max_s) == (0.2, 0.002, 2.0)
                  and p.localisation.grid_res_m == 0.05)
            check(f"{tag}: the localisation draws no map, so the planner's map source is the core's free box, in the profile's cell and side",
                  nav.localisation.live_map is False and nav.localisation.grid is None and nav.map_source.ident == "free_box@1"
                  and nav.map_source.live is False and nav.map_source.res_m == p.localisation.grid_res_m
                  and nav.map_source.side_m == p.localisation.free_box_m == 8.0, (nav.map_source.ident, nav.map_source.side_m))
            check(f"{tag}: what a robot with no drop, no head and no camera gives the core: no drop numbers, no looking, no objects",
                  (nav.cliff_stop_m, nav.drop_frames, nav.drop_lethal_m, nav.look_along_m, nav.continue_m) == (0.0, 0, 0.0, 0.0, 0.0)
                  and nav.layer_m == 0.8 and nav.limits is None and nav.suspects.suspected == set() and nav.looking.survey_steps == 0)
            try:
                nav.enable_objects(types.SimpleNamespace(cfg={"period_s": 1e6}), {})
                refused = None
            except ValueError as exc:
                refused = str(exc)
            check(f"{tag}: objects are refused for it, saying why", refused is not None and "no camera" in refused, refused)

            # a goal 0.6 m ahead, on the stub's kinematics: the core plans on dead_reckoning's free grid, follows, stops and comes to rest
            deadline = time.monotonic() + 5
            while nav.state.latest is None and time.monotonic() < deadline:
                time.sleep(0.05)
            # placed at (1.5, -0.5), nowhere near the scene's centre: the box is the square round that, not the scene's (-4, 4, -3, 3)
            nav.localisation.place((1.5, -0.5, 0.0))
            out = nav.go_to((2.1, -0.5), 30.0)
            with stub.lock:
                stub.advance()
                at = (stub.x, stub.y)
            maps = [r for r in map(json.loads, log.read_text().splitlines()) if r.get("event") == "map"]
            check(f"{tag}: the run records its map once, as free_box with the extent round the start pose, which is not the scene's bounds",
                  len(maps) == 1 and maps[0]["mode"] == "free_box" and maps[0]["source"] == "free_box@1"
                  and maps[0]["extent"] == [-2.5, 5.5, -4.5, 3.5] and maps[0]["extent"] != [-4.0, 4.0, -3.0, 3.0], maps)
            check(f"{tag}: no scene file was read: runfile.scenefile was never imported", "runfile.scenefile" not in sys.modules)
            check(f"{tag}: a goal 0.6 m ahead is reached (the core's follower, the LEGO plugins, the stub's kinematics)",
                  out.get("status") == "reached" and math.dist(at, (0.6, 0.0)) < 0.25, (out, at))
            sent = [m for who, m in stub.calls if who == "robot"]
            check(f"{tag}: the stub was asked hello, the lease, moves and a state stream, and nothing a LEGO connector does not serve (no robot.health)",
                  {"hello", "gate.acquire", "robot.move", "robot.subscribe"} <= set(sent) and "robot.health" not in sent and not [w for w, _ in stub.calls if w == "map"],
                  sorted(set(sent)))
        finally:
            nav.close()
            stub.close()
            time.sleep(0.1)
        check(f"{tag}: closing sent the lease back", ("robot", "gate.release") in stub.calls)

# a prior map (a MapSource a run gives; the file's reader is RFC-0040 S1) is planned on before the robot moves: a wall across the way with a gap at
# its north end, known to the stub source and to no sensor. The first plan goes round it from the start pose; the free box would have gone straight.
class PriorStub:
    ident, live = "prior_map@1", False
    res, org, size = 0.05, -1.5, 60

    def __init__(self):
        self.asked = 0

    def describe(self):
        return {"mode": "prior", "source": "stub", "extent": [-1.5, 1.5, -1.5, 1.5]}

    def grid(self, frames_on=True, fault=None, fault_grid=False, t0=0.0):
        self.asked += 1
        cells = ["."] * (self.size * self.size)
        for cy in range(0, 50):                    # y from -1.5 to 1.0
            for cx in range(39, 42):               # x from 0.45 to 0.60
                cells[cy * self.size + cx] = "#"
        return {"res_m": self.res, "origin": [self.org, self.org], "width": self.size, "height": self.size, "cells": "".join(cells)}


stub = Stub("prior")
log = tmp / "prior.jsonl"
nav = Core({"robot": stub.robot_path, "depth": stub.depth_path}, lambda: profile("nxt"), log=log, client="lego-core-test")
prior = PriorStub()
nav.map_source = prior
try:
    deadline = time.monotonic() + 5
    while nav.state.latest is None and time.monotonic() < deadline:
        time.sleep(0.05)
    nav.go_to((1.0, 0.0), 3.0)
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    first = next((r for r in rows if r.get("event") == "plan"), None)
    told = [r for r in rows if r.get("event") == "map"]
    check("a prior map planned on before the robot moves: the first plan is made from the start pose, round the wall only the source knew",
          first is not None and prior.asked >= 1 and math.dist(first["pose"][:2], (0.0, 0.0)) < 0.03 and max(p[1] for p in first["path"]) > 1.0,
          (first and first["pose"], first and max(p[1] for p in first["path"])))
    check("... and the run records that map as the source describes it, once, not as a free box",
          len(told) == 1 and told[0]["mode"] == "prior" and told[0]["source"] == "stub", told)
finally:
    nav.close()
    stub.close()
    time.sleep(0.1)

# a goal run of the NXT written by the navigator (RFC-0038 step 9c): the core, given navcore's RunWriter with the NXT's robot record, its signals and
# its sensor's frame kind, drives to a goal 0.6 m ahead with the ultrasonic reading 2.0 m; the run is a file the run format's reader, its validator and the
# catalog the Observatory serves from read without a reject
data = tmp / "observatory"
prof = profile("nxt")
rl = runlog.RunLog(data, runlog.robot_record("nxt", prof), "unmapped", "goal1", "goal-run", runlog.declared_signals(imu=False, body_state=False),
                   {"program": "navcore-test", "version": "0"}, goal_run={"id": 9, "name": "0.6 m ahead", "kind": "point", "robot": "nxt"},
                   frame_kind=runlog.RANGE_FRAME)
stub = Stub("goal-run")
stub.range_m = 2.0
nav = Core({"robot": stub.robot_path, "depth": stub.depth_path}, lambda: prof, log=tmp / "goal-run.jsonl", runlog=rl, client="lego-core-test")
try:
    deadline = time.monotonic() + 5
    while nav.state.latest is None and time.monotonic() < deadline:
        time.sleep(0.05)
    out = nav.go_to((0.6, 0.0), 30.0)
finally:
    nav.close()
    stub.close()
    time.sleep(0.1)
final = rl.finish()
recs = mcapio.read(final.parent, keep_raw=True) if final else []
kinds = [r[1] for r in recs]
ranges = [r for r in recs if r[1] == "range_frame"]
check("a goal run of the NXT: the navigator reached the goal and the run is closed, in the data folder under nxt", out.get("status") == "reached"
      and final is not None and rl.error is None and final.parent == data / "runs" / "nxt" / "unmapped" / "goal1", (out, final, rl.error))
check("... and the navigator never asked robot.health of the connector (a robot with no joint limits has no body whose health robotd reports, and the "
      "answer passed on from nxt-web is not robotd's: read as one it records the robot unhealthy): no health thread, no robot_health event, no health signal",
      all(m != "robot.health" for _, m in stub.calls) and not any(r[1] == "event" and r[2].get("kind") == "robot_health" for r in recs)
      and not any(r[1] == "signals" and any(k.startswith("health_") for k in (r[2].get("values") or r[2])) for r in recs),
      ([m for _, m in stub.calls if m == "robot.health"], [r[2] for r in recs if r[1] == "event" and r[2].get("kind") == "robot_health"][:1]))
check("... the run record names the robot nxt, the goal run, the NXT's signals (no IMU, no body) and the writer; format 2",
      recs and recs[0][2]["robot"] == {"name": "nxt", "radius": prof.footprint.radius_m, "height": prof.footprint.height_m} and recs[0][2]["goal_run"]["id"] == 9 and recs[0][2]["format"] == 2
      and [s["name"] for s in recs[0][2]["signals"]] == ["nearest_mm", "block_m", "room_m", "turning", "move_limited_by"], recs and recs[0][2])
check("... the ultrasonic's frames are range frames: many, in order of seq, with the reading and the time the connector gave, none a depth frame",
      len(ranges) >= 10 and [r[2]["seq"] for r in ranges] == sorted({r[2]["seq"] for r in ranges}) and all(r[2]["range_m"] == 2.0 for r in ranges)
      and all(r[2]["frame_t_ns"] > 0 for r in ranges) and "depth_frame" not in kinds, (len(ranges), ranges[:1]))
placed = [r[2] for r in ranges if "pose" in r[2] and "state_t_ns" in r[2]]      # a frame that comes before the first state has neither
check("... the frames paired with a state are placed at the pose, their derived return 2.1 m ahead of it (the 2.0 reading and the sensor's 0.1 m mount)",
      placed and all(math.dist(p["derived"]["points"][0][:2], (p["pose"][0] + 2.1 * math.cos(p["pose"][2]), p["pose"][1] + 2.1 * math.sin(p["pose"][2]))) < 0.01
                     for p in placed), placed[:1])
check("... the run holds the navigator's rows as ticks, its signals, the reached event and a goal segment that ends reached, then the verdict (ended, as the duck's goal runs)",
      kinds.count("tick") > 5 and kinds.count("signals") > 5 and any(r[1] == "event" and r[2]["kind"] == "reached" for r in recs)
      and any(r[1] == "segment" and r[2].get("outcome") == "reached" for r in recs) and recs[-1][1] == "end" and recs[-1][2]["verdict"] == "ended", kinds[-5:])
last_t, bad = 0.0, []
for t, kind, p in recs:
    err = validate.check(t, kind, p, last_t)
    if err:
        bad.append((kind, t, err))
    last_t = max(last_t, t)
check("... runfile's validator accepts every record of it", not bad, bad[:3])
from runfile.catalog import Catalog      # here, not at the top: the catalog imports runfile.scenefile, which the checks above say the navigator never did

cat = Catalog(data, index=tmp / "index.sqlite")
loaded = cat.get("nxt/unmapped/goal1")
check("... the catalog the Observatory serves from loads it with no reject, as a run of the robot nxt with a sensors.range stream of every range frame, ended",
      loaded is not None and loaded.data.run["rejects"] == 0 and loaded.data.run["robot"]["name"] == "nxt" and loaded.data.run["status"] == "ended"
      and next((s["count"] for s in loaded.data.run["streams"] if s["id"] == "sensors.range"), None) == len(ranges) == len(loaded.data.ranges),
      loaded and (loaded.data.run["rejects"], loaded.data.run["first_error"]))
check("... and the catalog lists it among the runs, under the robot nxt", any(r.get("key") == "nxt/unmapped/goal1" or r.get("id") == "goal1" for r in cat.list_runs(robot="nxt")),
      cat.list_runs(robot="nxt")[:2])

# a map socket handed to a navigator whose localisation names no map service is not opened: the declaration, not the socket, decides
stub = Stub("handed-a-map")
nav = Core({"robot": stub.robot_path, "depth": stub.depth_path, "map": stub.map_path}, lambda: profile("nxt"), client="lego-core-test")
time.sleep(0.2)
check("a map socket given to a navigator whose localisation names no map service is never connected to, and the navigator has no mapd",
      nav.mapd is None and stub.map_connections == 0, (nav.mapd, stub.map_connections))
nav.close()
stub.close()

# a profile that lacks a universal key: refused when the navigator is built, naming the key, the robot's connection closed
for path in ("footprint.lethal_m", "locomotion.pace.caution_mps", "locomotion.rest.max_s", "localisation.grid_res_m"):
    stub = Stub("refused-" + path.replace(".", "-"))
    data = json.loads(json.dumps(profile("nxt").data))
    *parents, leaf = path.split(".")
    node = data
    for part in parents:
        node = node[part]
    del node[leaf]
    try:
        Core({"robot": stub.robot_path, "depth": stub.depth_path}, lambda: Profile(data, "sim"), client="lego-core-test")
        said = None
    except MissingUniversalKey as exc:
        said = str(exc)
    time.sleep(0.1)
    check(f"a profile with no {path} is refused when the navigator is built, naming it and the robot", said is not None and path in said and "nxt-shooterbot" in said, said)
    check(f"... it had taken the lease and closed the robot's connection before it opened a state or a depth stream",
          ("robot", "gate.acquire") in stub.calls and ("robot", "robot.subscribe") not in stub.calls and ("depth", "range.stream") not in stub.calls, stub.calls)
    stub.close()

# a robot whose range sensor reads a depth socket and is given none: refused by name when the navigator is built (not a KeyError at range.open)
stub = Stub("no-depth")
try:
    Core({"robot": stub.robot_path}, lambda: profile("nxt"), client="lego-core-test")
    said = None
except ValueError as exc:
    said = str(exc)
time.sleep(0.1)
check("a navigator given no depth socket is refused, naming the range sensor, and its robot connection is closed again",
      said is not None and "range1d@1" in said and "depth socket" in said and ("robot", "robot.subscribe") not in stub.calls and ("depth", "range.stream") not in stub.calls, (said, stub.calls))
stub.close()

shutil.rmtree(tmp, ignore_errors=True)
finish("CORE ON LEGO PROFILES")
