"""LEGO-V1 step 2: one scripted drive of the EV3 base in MuJoCo through Mission Control, recorded as a format 2 run for the Observatory.

    cd apps/mission-control && uv run --frozen python ../../docs/wip/lego-v1/record_ev3_run.py --scratch /tmp/lego-v1

WHY THIS SCRIPT RECORDS. Nothing records the EV3's runs today: nxt-web's recorder writes the NXT's (it is the NXT's sampler, over nxt-web's
own brick link), Mission Control's EV3 adapter says `recording: None` ("the gate serves none"), and the EV3 gate does not serve the NXT
gate's robot.record.* methods. So this script is the recorder, the smallest honest one: a sampler thread reads the gate's own read-only
`robot.state` and `sim.truth` every 100 ms (no lease, no command) and writes each sample with the same runfile pieces nxt-web's recorder
uses (runfile.adapters.nxt: the run record, the odometry from two wheels' degrees, `write_sample`), under the key `ev3/<scene>/<run>`. The
robot is named `ev3` in the record (the NXT's `run_record` hardcodes `nxt`, so the record's robot is replaced after it is made). It is a
stand-in for a recorder in the gate or in Mission Control, which is a decision for the operator (RFC-0038 says goal runs come from the
navigator split), not built here.

What it starts: simhost starts the EV3 gate with --sim-mujoco in the apartment (a scratch host file), Mission Control runs in this process on
a free port with a scratch installation file (ROBOTICS_LAB_INSTALLATION: the operator's is never read). The drive is a client of Mission
Control's API: forward to the wall stop, a 90 degree turn left by time at the commanded rate, forward again. Writes <scratch>/ev3-mujoco-sim.json
(the run's key, the legs' truth) for shot_nxt_run.py --kind ev3-mujoco-sim. Nothing on 8060 or 8070 is touched."""

import argparse
import json
import math
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CONTROL = REPO / "apps" / "mission-control"
SCENE = REPO / "scenes" / "apartment" / "scene.json"
START = (0.0, 2.0, math.pi / 2)
KIND, RID = "ev3-mujoco-sim", "ev3-mj-1"
TURN_RATE = 1.0                      # rad/s asked; the turn lasts (pi/2) / TURN_RATE
SAMPLE_S = 0.1

ap = argparse.ArgumentParser()
ap.add_argument("--scratch", required=True, help="a scratch folder; its data/ is the Observatory's data folder")
ARGS = ap.parse_args()

import simhost                                                  # noqa: E402  (after argparse: --help needs no environment)
from simhost import ev3 as simev3                               # noqa: E402
from mission_control.api import serve                           # noqa: E402
from mission_control.core import MissionControl                 # noqa: E402
from mission_control.robots import RobotConfig                  # noqa: E402
from runfile import keys                                        # noqa: E402
from runfile.adapters import nxt as run_format                  # noqa: E402
from runfile.mcapio import Recorder                             # noqa: E402

scratch = Path(ARGS.scratch)
scratch.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="ev3-mujoco-sim-", dir=scratch))
data = scratch / "data"
(data / "runs").mkdir(parents=True, exist_ok=True)
(data / "scenes" / "apartment").mkdir(parents=True, exist_ok=True)         # the scene the Observatory draws the run in, a scratch copy of the repo's
(data / "scenes" / "apartment" / "scene.json").write_bytes(SCENE.read_bytes())


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def wait_for(cond, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.1)
    return None


GATE = f"127.0.0.1:{free_port()}"
os.environ["ROBOTICS_LAB_INSTALLATION"] = str(scratch / "installation.json")
(scratch / "installation.json").write_text(json.dumps({"installation": 1, "robots": {"ev3-base": {
    "registration": str(REPO / "robots" / "ev3-base" / "registration.json"), "variant": "sim", "placement": "workstation"}}}))
(work / "host.json").write_text(json.dumps({"host": 1, "kind": KIND, "robot": RID, "state": str(work / "sim-state"),
                                            "ev3_gate": {"gate": GATE, "project": str(REPO / "apps" / "nxt-web")}, "scene": str(SCENE), "start": list(START)}))
HOST = simhost.load(work / "host.json")
file = json.loads((CONTROL / "robots.ev3-mujoco" / f"{RID}.json").read_text())
file["adapter"]["gate"] = GATE


class Sampler(threading.Thread):
    """The recorder: the gate's state and truth every SAMPLE_S, written as one sample of the run."""

    def __init__(self, key, geometry):
        super().__init__(daemon=True)
        self.key, self.stop_flag, self.lock = key, threading.Event(), threading.Lock()
        scene = json.loads(SCENE.read_text())["id"]
        columns = {"power_left": "number", "power_right": "number", "tacho_left": "number", "tacho_right": "number", "s4_ultrasonic": "number",
                   "s2_gyro_angle": "number", "s2_gyro_rate": "number"}
        geo = run_format.Geometry(geometry["sprocket_diameter_m"], geometry["track_width_m"], "left", "right", False, False, "sim world: MjWorld.track_geometry")
        evaluator_scene = {"id": scene, "path": str(SCENE), "checksum": "", "sha256": run_format.sha256_of(SCENE)}
        run = run_format.run_record(key, time.time_ns(), "writer", columns, geo, writer={"program": "record_ev3_run.py", "version": "0.1.0"}, scene=scene,
                                    evaluator_scene=evaluator_scene, simulator={"engine": simev3.ENGINE})
        run["robot"] = dict(run_format.FOOTPRINT, name="ev3")          # run_record names every robot `nxt`
        self.writer = Recorder(keys.run_dir(data, key), run)
        self.odom = run_format.Odometry(geo)
        self.first, self.t0, self.stops = True, time.monotonic(), {"deadman_stop": False, "obstacle_stop": False}

    def event(self, kind, **detail):
        with self.lock:
            self.writer.add(*run_format.event_record(dict(kind=kind, **detail), max(round(time.monotonic() - self.t0, 3), self.writer.last_t)))

    def run(self):
        while not self.stop_flag.is_set():
            started = time.monotonic()
            try:
                st = simev3._call(GATE, "robot.state")
                truth = simev3._call(GATE, "sim.truth")
                if st.get("positions") and st.get("gyro"):
                    self.sample(st, truth)
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(max(0.0, SAMPLE_S - (time.monotonic() - started)))

    def sample(self, st, truth):
        t = max(round(time.monotonic() - self.t0, 3), self.writer.last_t)
        pos = st["positions"]
        values = {"power_left": st["left"], "power_right": st["right"], "tacho_left": pos["left"], "tacho_right": pos["right"],
                  "s4_ultrasonic": None if st["range_m"] is None else round(st["range_m"] * 100), "s2_gyro_angle": st["gyro"]["angle"],
                  "s2_gyro_rate": st["gyro"]["rate"]}
        with self.lock:
            run_format.write_sample(self.writer, t, values, self.odom, {"left": pos["left"], "right": pos["right"]}, (truth["wall_ns"], truth["pose"]), epoch=self.first)
        self.first = False
        for name, now in st["stops"].items():
            if now and not self.stops[name]:
                self.event(name, range_m=st["range_m"])
        self.stops = dict(st["stops"])

    def finish(self):
        self.stop_flag.set()
        self.join(5)
        self.writer.add(self.writer.last_t, "end", {"verdict": "recorded"})
        self.writer.close()


def robot():
    return call("GET", f"/robots/{RID}")["robot"]


def status():
    return robot()["status"] or {}


def truth():
    return [round(v, 4) for v in simev3.read_truth(HOST)[1]]


def hold(session, vx, vyaw, seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        call("POST", f"/robots/{RID}/drive", {"session": session, "vx": vx, "vyaw": vyaw})
        time.sleep(max(0.0, min(0.2, end - time.monotonic())))      # the last step ends at the deadline, so a turn by time is as long as asked


mc = srv = None
legs = {}
try:
    simhost.reset(HOST)
    geometry = simev3._call(GATE, "sim.geometry", timeout=120)         # measured by a turn on the spot in a copy of the world, before anything drives
    mc = MissionControl([RobotConfig(file)], state_dir=work / "state")
    srv = serve(mc, "127.0.0.1", 0)
    BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    mc.start()
    if not wait_for(lambda: robot()["online"] and robot()["lock"]["holder"] is None and "sensors" in status(), 30):
        raise SystemExit(f"Mission Control does not see the simulator: {robot()}")
    key = keys.make_key("ev3", json.loads(SCENE.read_text())["id"], time.strftime("run-%Y%m%d-%H%M%S"))
    sampler = Sampler(key, geometry)
    sampler.start()
    legs["start"] = truth()
    session = call("POST", f"/robots/{RID}/lock", {"client": "lego-v1-script"})["lock"]["session"]
    sampler.event("leg", name="forward to the wall stop")
    hold(session, 0.45, 0.0, 12.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
    wait_for(lambda: status().get("flags", {}).get("obstacle_stop"), 3)
    time.sleep(0.6)                                              # the gate's soft stop takes up to 0.4 s
    legs["wall_stop"] = truth()
    legs["wall_stop_range_m"] = (status().get("sensors") or {}).get("range", {}).get("range_m")
    legs["obstacle_stop"] = bool(status().get("flags", {}).get("obstacle_stop"))
    turn_s = (math.pi / 2) / TURN_RATE
    sampler.event("leg", name="turn left by time", seconds=round(turn_s, 2), rate_rad_s=TURN_RATE)
    t_turn = time.monotonic()
    hold(session, 0.0, TURN_RATE, turn_s)
    call("POST", f"/robots/{RID}/drive", {"session": session, "vx": 0.0, "vyaw": 0.0})      # a command lasts the deadman's 0.6 s: end the turn at the time
    legs["turn_commands_took_s"] = round(time.monotonic() - t_turn, 2)
    time.sleep(0.8)                                              # the pose is read after the robot has settled
    legs["turned_left_for_s"] = round(turn_s, 2)
    legs["after_turn"] = truth()
    legs["turned_rad"] = round(math.remainder(legs["after_turn"][2] - legs["wall_stop"][2], math.tau), 3)
    legs["gyro_after_turn_deg"] = (status().get("sensors") or {}).get("gyro", {}).get("angle_deg")
    sampler.event("leg", name="forward again")
    hold(session, 0.3, 0.0, 3.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
    time.sleep(0.8)
    legs["end"] = truth()
    call("DELETE", f"/robots/{RID}/lock", {"session": session})
    time.sleep(0.5)
    sampler.finish()
    out = {"kind": KIND, "robot": RID, "key": key, "engine_of_kind": simev3.ENGINE, "installation": str(scratch / "installation.json"), "data": str(data),
           "track_geometry": geometry, "legs": legs}
    (scratch / f"{KIND}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
finally:
    if srv is not None:
        srv.shutdown()
        srv.server_close()
    if mc is not None:
        mc.close()
    simhost.down(HOST)
sys.exit(0)
