"""Mission Control on the EV3 base in MuJoCo, end to end (LEGO-V1 step 2): the EV3's `sim_nxt`.

    cd apps/mission-control && uv run --frozen python tests/sim_ev3.py [--only start,drive,...]      # make sim-ev3

NOT in `make test-control`: it starts the EV3 gate on a simulated brick (apps/ev3-gate/ev3_sim.py) through simhost, the host kind `mujoco` (gate program ev3-gate), in
nxt-web's venv (MuJoCo), and drives for about a minute. It needs no brick, no Pollen and no Observatory (nothing records the EV3's runs yet:
docs/wip/lego-v1/record_ev3_run.py is the stand-in), and moves nothing real. Needs the meshes (make ldraw-fetch robots-lego). Everything it
writes goes to a folder of its own in the system temp dir: the test installation file, the host file, Mission Control's state.

The processes: the gate (a subprocess simhost starts and stops, so it is the robot's gate), Mission Control (this process, its HTTP API on a
free port). The driver is a client of Mission Control's API alone. Evaluated by the simulator's truth (the simulator's `/api/sim/truth`, on a
port of its own, through simhost's reader): the gate's own status says what the brick would have done, the truth says where the robot is."""

import argparse
import atexit
import json
import math
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, finish

import outpost_host
from outpost_host import mujoco as simev3
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

REPO = Path(__file__).resolve().parents[3]
CONTROL = REPO / "apps" / "mission-control"
SCENE = REPO / "scenes" / "apartment" / "scene.json"
START = (0.0, 2.0, math.pi / 2)           # facing north, down the corridor to the north wall
RID = "ev3-mj-1"
SCENARIOS = ("start", "drive", "wall", "deadman", "reset")

ap = argparse.ArgumentParser()
ap.add_argument("--only", help="comma separated: " + ", ".join(SCENARIOS))
ap.add_argument("--keep", action="store_true", help="keep the working folder (the gate's log, Mission Control's state) to read after a failure")
ARGS = ap.parse_args()
only = set(ARGS.only.split(",")) if ARGS.only else None
if only is not None and only - set(SCENARIOS):
    raise SystemExit(f"--only takes {', '.join(SCENARIOS)}; not {sorted(only - set(SCENARIOS))}")


def wanted(name):
    return only is None or name in only


def wait_for(cond, timeout, every=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def raw(method, url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


tmp = Path(tempfile.mkdtemp(prefix="mc-sim-ev3-"))
if not ARGS.keep:
    atexit.register(shutil.rmtree, tmp, True)
print("working in", tmp, flush=True)
GATE = f"127.0.0.1:{free_port()}"

# the test's own installation (the EV3 base registered by its file, in the sim variant) and host file: this machine's are never read
os.environ["OUTPOST_INSTALLATION"] = str(tmp / "installation.json")
(tmp / "installation.json").write_text(json.dumps({"installation": 1, "robots": {"ev3-base": {
    "registration": str(REPO / "robots" / "ev3-base" / "registration.json"), "variant": "sim", "placement": "workstation"}}}))
(tmp / "host.json").write_text(json.dumps({"host": 1, "kind": "mujoco", "robot": RID, "state": str(tmp / "sim-state"),
                                           "gate_program": "ev3-gate", "gate": GATE, "truth_port": free_port(), "project": str(REPO / "apps" / "nxt-web"), "scene": str(SCENE), "start": list(START)}))
HOST = outpost_host.load(tmp / "host.json")

file = json.loads((CONTROL / "robots.ev3-mujoco" / f"{RID}.json").read_text())
file["adapter"]["gate"] = GATE
cfg = RobotConfig(file)
mc = MissionControl([cfg], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def call(method, path, body=None):
    return raw(method, BASE + path, body)


def robot():
    return call("GET", f"/robots/{RID}")[1]["robot"]


def status():
    return robot()["status"] or {}


def truth():
    return simev3.read_truth(HOST)[1]


def gate_state():
    return simev3._call(GATE, "robot.state")


def alarms(name):
    return [e for e in mc.bus.since(0, 100000)[0] if e["kind"] == "anomaly" and e["anomaly"]["anomaly"] == name]


def fresh_sim():
    """The simulator back at the start pose through simhost (the gate restarted), and Mission Control reconnected to it: nobody holds the robot."""
    outpost_host.reset(HOST)
    if not wait_for(lambda: robot()["online"] and robot()["lock"]["holder"] is None and "sensors" in status(), 30):
        raise SystemExit(f"Mission Control does not see the restarted simulator: {robot()}")


LAST = [None]


def hold(session, vx, vyaw, seconds, until=None):
    """Drive as a client does: the command again every 200 ms (a command lasts the deadman's 0.6 s), for `seconds` or until `until()`."""
    end, code = time.monotonic() + seconds, 200
    while time.monotonic() < end and not (until and until()):
        code, body = call("POST", f"/robots/{RID}/drive", {"session": session, "vx": vx, "vyaw": vyaw})
        LAST[0] = body
        time.sleep(0.2)
    return code


def acquire(client):
    st, b = call("POST", f"/robots/{RID}/lock", {"client": client})
    return b["lock"]["session"] if st == 200 else None


def release(session):
    call("DELETE", f"/robots/{RID}/lock", {"session": session})


def stands_still(seconds=0.6):
    a = truth()
    time.sleep(seconds)
    return math.dist(a[:2], truth()[:2]) < 1e-3 and abs(a[2] - truth()[2]) < 1e-3


def north_wall_face(x, y):
    boxes = json.loads(SCENE.read_text())["boxes"]
    return min(b["cy"] - b["hy"] for b in boxes if abs(x - b["cx"]) <= b["hx"] and b["cy"] - b["hy"] > y)


try:
    fresh_sim()
    if wanted("start"):
        print("\n--- the simulator, started by simhost", flush=True)
        st = gate_state()
        check("simhost started the EV3 gate on the MuJoCo hardware: it answers connected and says it is simulated, not fake", st["connected"] is True and st["simulated"] is True
              and st["fake"] is False, {k: st.get(k) for k in ("connected", "simulated", "fake")})
        pose = truth()
        check("the truth reads the start pose (0, 2, facing north) within 3 mm (it rocks back onto its caster) and 1 mrad",
              abs(pose[0] - START[0]) < 3e-3 and abs(pose[1] - START[1]) < 3e-3 and abs(pose[2] - START[2]) < 1e-3, pose)
        r = robot()
        check("Mission Control has it online through its registration: the ev3-base, the sim variant, the range and the gyro declared, and a sim is not a real run",
              r["online"] and r["profile"]["robot"] == "ev3-base" and r["profile"]["variant"] == "sim"
              and sorted(s["id"] for s in r["capabilities"]["sensors"]) == ["gyro", "range"] and cfg.runs_real is False,
              (r["online"], (r.get("profile") or {}).get("robot"), (r.get("profile") or {}).get("variant")))
        check("free, and the facts line has a real range (the north wall about 0.85 m ahead) and a gyro at zero, the battery the fixed simulated value",
              bool(wait_for(lambda: 0.6 < ((status().get("sensors") or {}).get("range") or {}).get("range_m", 0) < 1.1, 5))
              and abs(status()["sensors"]["gyro"]["angle_deg"]) < 1e-6 and status()["battery_mv"] == 7400 and robot()["lock"]["holder"] is None, status().get("sensors"))

    # --- drive by hand: the lock, the drive, the truth ---------------------------------------------------------------------------
    if wanted("drive"):
        print("\n--- drive by hand through Mission Control's API", flush=True)
        fresh_sim()
        sess = acquire("sim-ev3")
        check("a client takes the lock through Mission Control, and the gate's lock names it", sess is not None and wait_for(lambda: robot()["lock"]["holder"] == "sim-ev3", 5)
              and simev3._call(GATE, "gate.who")["holder"] == "sim-ev3", robot()["lock"])
        a = truth()
        hold(sess, 0.25, 0.0, 1.0)
        check("Mission Control's state follows while it drives: moving, 0.25 m/s from the wheels", status().get("mode") == "moving"
              and abs(status()["velocity"]["vx"] - 0.25) < 0.03, (status().get("mode"), status().get("velocity")))
        hold(sess, 0.25, 0.0, 1.0)
        b = truth()
        went = b[1] - a[1]
        check("forward at about half speed for 2 s: the truth moved north 0.2 to 0.5 m (the first second is the spin-up) and not sideways, heading held",
              0.2 < went < 0.5 and abs(b[0] - a[0]) < 0.01 and abs(b[2] - a[2]) < 0.01, (a, b))
        hold(sess, 0.0, 1.0, 1.0)
        c = truth()
        turned = math.remainder(c[2] - b[2], math.tau)
        pos = status().get("positions") or {}
        check("a turn in place to the left for 1 s at 1 rad/s: the heading grew counter-clockwise by 0.5 to 1.5 rad (printed) and the robot stayed within 3 cm",
              0.5 < turned < 1.5 and math.dist(c[:2], b[:2]) < 0.03, (b, c, f"turned {turned:.2f} rad"))
        release(sess)
        check("releasing frees the robot, and it stands still (the gate stopped the wheels)", wait_for(lambda: robot()["lock"]["holder"] is None, 5) and wait_for(lambda: stands_still(0.3), 3),
              robot()["lock"])
        final = truth()
        mine = lambda: -math.degrees(math.remainder(final[2] - START[2], math.tau))        # noqa: E731  clockwise positive, from the start heading
        check("the wheels' positions are counted, and the gyro reads clockwise-positive: the left turn is negative on the gyro, within 5 degrees of the truth's",
              bool(wait_for(lambda: abs(status()["sensors"]["gyro"]["angle_deg"] - mine()) < 5.0, 5)) and mine() < 0 and (status().get("positions") or {}).get("left", 0) > 0,
              (status().get("positions"), status()["sensors"]["gyro"], mine()))

    # --- the wall: the 15 cm forward stop, the gate's own, on a real distance ----------------------------------------------------
    if wanted("wall"):
        print("\n--- hit a wall: the obstacle stop", flush=True)
        fresh_sim()
        sess = acquire("sim-ev3")
        face = north_wall_face(START[0], START[1])
        r0 = face - (truth()[1] + 0.086)            # the distance to the wall by the truth, before the drive
        hold(sess, 0.5, 0.0, 12.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
        hit = wait_for(lambda: status().get("flags", {}).get("obstacle_stop"), 3)
        time.sleep(0.4)
        stopped = truth()
        gap = face - (stopped[1] + 0.086)
        check("full speed at the north wall: Mission Control shows the obstacle stop, and the range on its facts line is 15 cm or under",
              bool(hit) and status()["sensors"]["range"]["range_m"] <= 0.15, (status().get("flags"), status().get("sensors")))
        check(f"by the truth against the scene file's wall (face at y={face:.2f}): the sensor stopped 0 to 15 cm from it, the robot did not touch it, and it came from about {r0:.2f} m away",
              0.0 < gap < 0.15 and stopped[1] < face - 0.1 and 0.7 < r0 < 1.0, (stopped, gap, r0))
        check("it raised one minor obstacle_stop alarm, which the robot's view carries", wait_for(lambda: len(alarms("obstacle_stop")) == 1, 5)
              and alarms("obstacle_stop")[0]["anomaly"]["severity"] == "minor" and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "obstacle_stop",
              (len(alarms("obstacle_stop")), robot()["alarms"]))
        hold(sess, 0.5, 0.0, 1.5)
        check("a held forward drive against the wall goes nowhere: the truth stays within 1 cm", math.dist(truth()[:2], stopped[:2]) < 0.01, (truth(), stopped))
        hold(sess, -0.25, 0.0, 1.5)
        check("backing away works, and the stop clears with the motion command", truth()[1] < stopped[1] - 0.1 and not status()["flags"]["obstacle_stop"],
              (stopped, truth(), status()["flags"]))
        release(sess)

    # --- the deadman: no command, no motion --------------------------------------------------------------------------------------
    if wanted("deadman"):
        print("\n--- the deadman", flush=True)
        fresh_sim()
        sess = acquire("sim-ev3")
        hold(sess, 0.25, 0.0, 1.0)
        check("with the client silent the deadman stop is held at the gate and shown on Mission Control's flags", wait_for(lambda: gate_state()["stops"]["deadman_stop"], 5)
              and wait_for(lambda: status()["flags"]["deadman_stop"], 5), (gate_state().get("stops"), status().get("flags")))
        check("the robot stands still (the truth, once the soft stop is over) and the wheels are idle", wait_for(lambda: stands_still(0.4), 3) and (gate_state()["left"], gate_state()["right"]) == (0, 0), (truth(), gate_state()))
        check("it is a major alarm on the stream and on the robot's view", wait_for(lambda: alarms("deadman_stop"), 5) and alarms("deadman_stop")[0]["anomaly"]["severity"] == "major"
              and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "deadman_stop", robot()["alarms"])
        before = truth()
        code = hold(sess, 0.25, 0.0, 1.0)
        check("the lease is still the client's, and the next command drives again: the truth moves", robot()["lock"]["holder"] == "sim-ev3"
              and code == 200 and truth()[1] > before[1] + 0.05, (before, truth(), code, {k: gate_state()[k] for k in ("left", "right", "stops", "mode", "range_m", "positions")}))
        release(sess)

    # --- reset: simhost puts it back at the start pose ---------------------------------------------------------------------------
    if wanted("reset"):
        print("\n--- reset", flush=True)
        fresh_sim()
        sess = acquire("sim-ev3")
        hold(sess, 0.25, 0.0, 1.5)
        hold(sess, 0.0, 1.0, 1.0)
        away = truth()
        check("it has driven away from the start (0.1 m or 0.3 rad)", math.dist(away[:2], START[:2]) > 0.1 or abs(math.remainder(away[2] - START[2], math.tau)) > 0.3, away)
        release(sess)
        fresh_sim()
        back = truth()
        check("a reset returns it to the start pose within 3 mm and 1 mrad, the wheels counted from zero and the gyro from zero, and Mission Control is back on it",
              abs(back[0] - START[0]) < 3e-3 and abs(back[1] - START[1]) < 3e-3 and abs(math.remainder(back[2] - START[2], math.tau)) < 1e-3
              and gate_state()["positions"] == {"left": 0, "right": 0} and abs(gate_state()["gyro"]["angle"]) < 1e-6 and robot()["online"], (back, gate_state()))
finally:
    srv.shutdown()
    srv.server_close()
    mc.close()
    outpost_host.down(HOST)
    log = tmp / "sim-state" / "ev3-gate.log"
    print("gate log tail:\n" + (log.read_text()[-600:] if log.exists() else "(none)"), flush=True)

finish("sim_ev3")
