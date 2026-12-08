"""LEGO-V1 step 1: one scripted drive of the NXT Shooterbot through Mission Control, recorded the way an operator's run is.

    cd apps/mission-control && uv run --frozen python ../../docs/wip/lego-v1/record_nxt_run.py --kind nxt-mujoco-sim --scratch /tmp/lego-v1

Starts what tests/sim_nxt.py starts (simhost starts nxt-web --sim in the apartment, Mission Control runs in this process on a free
port) with a scratch installation file under --scratch (ROBOTICS_LAB_INSTALLATION: the operator's is never read) and a scratch
data folder, drives forward to the wall stop, turns left by time for 90 degrees at the commanded rate, and drives forward again, all
through Mission Control's API as a client does, then writes <scratch>/<kind>.json with the run's key, the engine its record names and
the truth at the end of each leg. shot_nxt_run.py then opens the run in the Observatory. Nothing on 8060 or 8070 is touched."""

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
KINDS = {"nxt-kinematic-sim": ("robots.nxt-registered", "nxt-1"), "nxt-mujoco-sim": ("robots.nxt-mujoco", "nxt-mj-1")}
TURN_RATE = 1.0                      # rad/s commanded; the turn lasts (pi/2) / TURN_RATE, so a robot that turns at what it is told ends 90 degrees round

ap = argparse.ArgumentParser()
ap.add_argument("--kind", choices=sorted(KINDS), required=True)
ap.add_argument("--scratch", required=True, help="a scratch folder; its data/ is the Observatory's data folder")
ARGS = ap.parse_args()

import simhost                                                  # noqa: E402  (after argparse: --help needs no environment)
from simhost import nxt as simnxt                               # noqa: E402
from mission_control.api import serve                           # noqa: E402
from mission_control.core import MissionControl                 # noqa: E402
from mission_control.robots import RobotConfig                  # noqa: E402
from runfile import keys, mcapio                                # noqa: E402

KIND = ARGS.kind
ROBOTS, RID = KINDS[KIND]
scratch = Path(ARGS.scratch)
scratch.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix=f"{KIND}-", dir=scratch))
data = scratch / "data"
(data / "runs").mkdir(parents=True, exist_ok=True)
(data / "scenes" / "apartment").mkdir(parents=True, exist_ok=True)         # the scene the Observatory draws the run in, a scratch copy of the repo's
(data / "scenes" / "apartment" / "scene.json").write_bytes(SCENE.read_bytes())
(work / "nxt-data").mkdir()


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


NXT_PORT, GATE_PORT = free_port(), free_port()
NXT = f"http://127.0.0.1:{NXT_PORT}"
os.environ["ROBOTICS_LAB_INSTALLATION"] = str(scratch / "installation.json")
(scratch / "installation.json").write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {
    "registration": str(REPO / "robots" / "nxt-shooterbot" / "registration.json"), "variant": "sim", "placement": "workstation",
    "connections": {"nxt-web": NXT, "nxt-gate": f"127.0.0.1:{GATE_PORT}"}}}}))
(work / "host.json").write_text(json.dumps({"host": 1, "kind": KIND, "robot": RID, "state": str(work / "sim-state"),
                                            "nxt_web": {"url": NXT, "project": str(REPO / "apps" / "nxt-web"), "gate": f"127.0.0.1:{GATE_PORT}"},
                                            "scene": str(SCENE), "start": list(START), "params": None, "takeover_names": None}))
os.environ["NXT_LAB_DATA"] = str(work / "nxt-data")
os.environ["OBSERVATORY_DATA"] = str(data)
HOST = simhost.load(work / "host.json")
mc = MissionControl([RobotConfig(json.loads((CONTROL / ROBOTS / f"{RID}.json").read_text()))], state_dir=work / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def robot():
    return call("GET", f"/robots/{RID}")["robot"]


def status():
    return robot()["status"] or {}


def truth():
    return [round(v, 4) for v in simnxt.read_truth(HOST)[1]]


def hold(session, vx, vyaw, seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        call("POST", f"/robots/{RID}/drive", {"session": session, "vx": vx, "vyaw": vyaw})
        time.sleep(max(0.0, min(0.2, end - time.monotonic())))      # the last step ends at the deadline, so a turn by time is as long as asked


legs = {}
try:
    simhost.reset(HOST)
    if not wait_for(lambda: robot()["online"] and robot()["lock"]["holder"] is None and "sensors" in status(), 30):
        raise SystemExit(f"Mission Control does not see the simulator: {robot()}")
    legs["start"] = truth()
    session = call("POST", f"/robots/{RID}/lock", {"client": "lego-v1-script"})["lock"]["session"]
    wait_for(lambda: (status().get("recording") or {}).get("ours") is True, 5)
    key = (status().get("recording") or {}).get("run")
    hold(session, 0.3, 0.0, 12.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
    wait_for(lambda: status().get("flags", {}).get("obstacle_stop"), 3)
    legs["wall_stop"] = truth()
    legs["wall_stop_range_m"] = (status().get("sensors") or {}).get("ultrasonic", {}).get("range_m")
    legs["obstacle_stop"] = bool(status().get("flags", {}).get("obstacle_stop"))
    turn_s = (math.pi / 2) / TURN_RATE
    t_turn = time.monotonic()
    hold(session, 0.0, TURN_RATE, turn_s)
    call("POST", f"/robots/{RID}/drive", {"session": session, "vx": 0.0, "vyaw": 0.0})      # a command lasts the deadman's 0.6 s: stop the turn at the time
    t_stopped = time.monotonic()
    time.sleep(0.5)                                              # the pose is read after the robot has settled
    legs["turned_left_for_s"] = round(turn_s, 2)
    legs["turn_commands_took_s"] = round(t_stopped - t_turn, 2)
    legs["after_turn"] = truth()
    legs["turned_rad"] = round(math.remainder(legs["after_turn"][2] - legs["wall_stop"][2], math.tau), 3)
    hold(session, 0.15, 0.0, 3.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
    time.sleep(0.5)
    legs["end"] = truth()
    call("DELETE", f"/robots/{RID}/lock", {"session": session})
    wait_for(lambda: not status().get("recording"), 5)
    run = mcapio.read(keys.run_dir(data, key))[0][2]
    out = {"kind": KIND, "robot": RID, "key": key, "engine_in_run": (run.get("simulator") or {}).get("engine"), "engine_of_kind": simnxt.ENGINES[KIND],
           "installation": str(scratch / "installation.json"), "data": str(data), "legs": legs}
    (scratch / f"{KIND}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
finally:
    srv.shutdown()
    srv.server_close()
    mc.close()
    simhost.down(HOST)
sys.exit(0)
