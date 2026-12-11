"""The LEGO connector in front of the EV3 gate on MuJoCo (RFC-0038 step 11): ev3_sim.py (ev3_gate.py on a simulated brick) in the apartment on a free loopback port (nxt-web's
venv: MuJoCo and nxt_lab), the connector in front of it, and this test speaks to the connector's Unix socket as the navigator's client does. The truth is
the simulator's own HTTP port, `/api/sim/truth`, which the connector never sees. What it holds that test_nxt_sim.py cannot: the EV3 gate's `tacho` and `motors` (the ports are
B left and C right, the NXT's the other way round), the heading from the gyro, the joints, and that the connector's belief follows the truth.
Needs nxt-web's venv (make nxt-sync) and the built meshes (make ldraw-fetch robots-lego); without the meshes it says SKIP.
Run: make test-lego-connector, or `uv run python tests/test_ev3_sim.py` in libs/legoconnect."""

import atexit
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

from robotgate import LeaseLost, check_protocol, lease_lost
from runfile import jsonrpc

from outpost_connect import connector, settings

REPO = Path(__file__).resolve().parents[3]
NXT_PY = os.environ.get("NXT_PY", str(REPO / "apps" / "nxt-web" / ".venv" / "bin" / "python"))
GATE = REPO / "apps" / "ev3-gate" / "ev3_sim.py"
MODEL = REPO / "robots" / "ev3-base" / "robot.xml"
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"
PROFILE = REPO / "robots" / "ev3-base" / "profile.json"
START = (0.0, 2.3, 90.0)
WALL_Y = 2.94

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail else ""))
    if not cond:
        failures.append(name)


def wait(cond, seconds=5.0, every=0.05):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def wrap(a):
    return (a + math.pi) % math.tau - math.pi


if not (MODEL.parent / "meshes" / "chassis_collision.stl").is_file():
    print(f"SKIP the connector on the EV3 gate on MuJoCo: no meshes in {MODEL.parent}/meshes (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)
if not Path(NXT_PY).is_file():
    print(f"FAIL nxt-web's python is not at {NXT_PY}: make nxt-sync builds it")
    sys.exit(1)

tmp = Path(tempfile.mkdtemp(prefix="lc3-"))
atexit.register(shutil.rmtree, tmp, True)
gate = subprocess.Popen([NXT_PY, str(GATE), "--model", str(MODEL), "--world", str(APARTMENT), "--start", *map(str, START), "--port", "0", "--truth-port", "0"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
lines = [gate.stdout.readline(), gate.stdout.readline()]            # the truth's line, then the gate's
if not ("truth on " in lines[0] and "listening on " in lines[1]):
    print("FAIL the EV3 gate did not start:", "".join(lines) + gate.stdout.read())
    sys.exit(1)
TRUTH_PORT = int(lines[0].split("truth on ")[1].split()[0].rsplit(":", 1)[1])
PORT = int(lines[1].split("listening on ")[1].split()[0].rsplit(":", 1)[1])


def truth_get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{TRUTH_PORT}{path}", timeout=60) as r:
        return json.loads(r.read())


def truth():
    return tuple(truth_get("/api/sim/truth")["pose"])


server = hub = stream = None
clients = []
try:
    geo = truth_get("/api/sim/geometry")
    robot = settings.load(None, PROFILE, sprocket_diameter_m=geo["sprocket_diameter_m"], track_width_m=geo["track_width_m"])
    check("the EV3 profile turns the gyro path on and names the two wheels as its joints", robot.gyro is True and robot.joints == ("left", "right"), robot)
    SOCK = tmp / "robot.sock"
    server, hub = connector.serve(SOCK, ("127.0.0.1", PORT), robot)
    states = []
    stream = jsonrpc.Stream(SOCK, "robot.subscribe", {"hz": 20}, "robot.state", states.append, hello={"client": "navigator"})
    check("the connector serves states from the EV3 gate (its tacho, not the NXT's `sensors`)", wait(lambda: len(states) >= 10, 20), len(states))
    first = states[0]
    check("a state has the core's minimum and the wheels' joints, in the profile's order", first["t_ns"] > 0 and first["odom"]["position"][:2] == [0.0, 0.0]
          and len(first["joints"]) == 2 and first["epoch"] == 0, first)

    a = jsonrpc.Client(SOCK, hello={"client": "navigator"}, check_hello=check_protocol, errors=lease_lost)
    clients.append(a)
    a.call("gate.acquire")

    def drive(vx, vyaw, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            a.call("robot.move", {"vx": vx, "vy": 0.0, "vyaw": vyaw})
            time.sleep(0.1)

    def settled():
        time.sleep(1.2)
        return stream.latest

    t0 = truth()
    drive(0.0, 1.0, 1.5)
    s = settled()
    turned = wrap(truth()[2] - t0[2])
    check("a positive vyaw turns the robot left by the truth, and the belief's yaw is the gyro's: the truth's turn within 0.03 rad",
          turned > 0.5 and abs(s["odom"]["yaw"] - turned) < 0.03, (turned, s["odom"]["yaw"]))
    check("a turn on the spot does not move the belief's position", math.hypot(*s["odom"]["position"][:2]) < 0.03, s["odom"])
    check("the joints: the left wheel back, the right forward", s["joints"][0] < -1.0 and s["joints"][1] > 1.0, s["joints"])
    before, tb = s["odom"]["position"][:2], truth()
    drive(0.15, 0.0, 1.5)
    live = stream.latest
    s = settled()
    ta = truth()
    went = math.hypot(ta[0] - tb[0], ta[1] - tb[1])
    moved = math.hypot(s["odom"]["position"][0] - before[0], s["odom"]["position"][1] - before[1])
    check("driving forward 0.15 m/s: the belief's travel is the truth's, within 3 cm", went > 0.1 and abs(moved - went) < 0.03, (moved, went))
    check("and the belief's heading still follows the truth's after the drive", abs(wrap(s["odom"]["yaw"] - wrap(ta[2] - t0[2]))) < 0.03, (s["odom"]["yaw"], ta, t0))
    check("applied is the wheels' twist while they are driven", abs(live["move"]["applied"][0] - 0.15) < 0.01, live["move"])

    flagged = wait(lambda: stream.latest["safety"]["deadman_stop"] and stream.latest, 4)
    check("with the navigator quiet the gate's 0.6 s deadman stops it and the state says so", flagged and flagged["move"]["limited_by"] == ["deadman_stop"], stream.latest)

    for _ in range(40):
        yaw = wrap(truth()[2] - math.pi / 2)
        if abs(yaw) < 0.1:
            break
        drive(0.0, 1.0 if yaw < 0 else -1.0, 0.3)
    hit = None
    end = time.monotonic() + 15
    while time.monotonic() < end and not hit:
        a.call("robot.move", {"vx": 0.3, "vy": 0.0, "vyaw": 0.0})
        time.sleep(0.1)
        hit = stream.latest if stream.latest["safety"]["obstacle_stop"] else None
    check("driving north at the wall the gate's own 15 cm stop is in the state", hit is not None and hit["move"]["limited_by"] == ["obstacle_stop"], hit)
    check("the robot stopped short of the wall (the sensor 15 cm off)", truth()[1] < WALL_Y - 0.10, truth())

    a.call("gate.release")
    check("the lease is the gate's: released, nobody holds it", a.call("gate.who")["holder"] is None)
    try:
        a.call("robot.move", {"vx": 0.1, "vy": 0.0, "vyaw": 0.0})
        check("a move with no lease is refused as no_lease", False)
    except LeaseLost as exc:
        check("a move with no lease is refused as no_lease", exc.code in ("no_lease", "lease_ended"), exc.code)
    check("the stream's thread did not fail", stream.error is None, stream.error)
finally:
    for c in clients:
        try:
            c.close()
        except OSError:
            pass
    if stream is not None:
        stream.close()
    if server is not None:
        server.shutdown()
        server.server_close()
    if hub is not None:
        hub.close()
    if gate.poll() is None:
        gate.terminate()
        try:
            gate.wait(timeout=5)
        except subprocess.TimeoutExpired:
            gate.kill()
    gate.stdout.close()

print("EV3-SIM", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
