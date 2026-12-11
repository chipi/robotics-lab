"""The LEGO connector in front of nxt-web --sim (RFC-0038 section 3.4): nxt-web runs MuJoCo in the apartment on a free
loopback port, the connector in front of its gate socket, and this test speaks to the connector's Unix socket with the client the
duck's navigator is built on (runfile.jsonrpc's Client and Stream, as navcore.client wraps them: hello {client}, gate.acquire,
robot.move {vx, vyaw}, robot.subscribe). The truth is read from nxt-web's own /api/sim/truth, which the connector never sees.
It drives, turns, goes quiet (the gate's deadman), drives at the wall (the gate's 15 cm stop), closes the client (the lease) and
restarts nxt-web (a new epoch). Nothing touches a brick: --sim has none.
Needs nxt-web's venv (make nxt-sync); NXT_WEB names another binary.
Run: make test-lego-connector, or `uv run python tests/test_nxt_sim.py` in libs/legoconnect."""

import atexit
import json
import math
import os
import shutil
import socket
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
NXT_WEB = os.environ.get("NXT_WEB", str(REPO / "apps" / "nxt-web" / ".venv" / "bin" / "nxt-web"))
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"
PROFILE = REPO / "robots" / "nxt-shooterbot" / "profile.json"
WALL_Y = 2.94           # the apartment's north wall's inner face (wall_north: cy 3.0, hy 0.06)

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail else ""))
    if not cond:
        failures.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(cond, seconds=5.0, every=0.05):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


if not Path(NXT_WEB).is_file():
    print(f"FAIL nxt-web is not at {NXT_WEB}: make nxt-sync builds it")
    sys.exit(1)

tmp = Path(tempfile.mkdtemp(prefix="lc-"))
atexit.register(shutil.rmtree, tmp, True)
(tmp / "config.json").write_text(json.dumps({"sample_hz": 20.0}))      # the gate's sampler: the tachos are as fresh as it reads them
HTTP_PORT, GATE_PORT = free_port(), free_port()
env = dict(os.environ, NXT_LAB_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs"), MINIVIEW_DATA=str(tmp / "obs"))
procs = []


def start_nxt_web() -> subprocess.Popen:
    p = subprocess.Popen([NXT_WEB, "--sim", "--world", str(APARTMENT), "--start", "0", "2.3", "90", "--port", str(HTTP_PORT),
                          "--gate-port", str(GATE_PORT), "--config", str(tmp / "config.json")],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    procs.append(p)
    p.stdout.readline()
    return p


def stop_nxt_web(p) -> None:
    p.terminate()
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()


def truth() -> tuple:
    with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}/api/sim/truth", timeout=5) as r:
        return tuple(json.loads(r.read())["pose"])


# The MuJoCo model's own tachos' geometry (MjWorld.track_geometry): the sprocket reads 0.3 m/s over 9 deg/s per percent, and the track width is the one
# MjWorld measures from the model (0.1599 m, as test_nxt_navigator_sim has it); the speeds are the profile's.
D = 0.3 / (100 * 9.0) * 360.0 / math.pi
W = 0.15986157215339955
robot = settings.load(None, PROFILE, sprocket_diameter_m=D, track_width_m=W)
SOCK = tmp / "robot.sock"

nxt = start_nxt_web()
server = hub = None
clients = []
try:
    server, hub = connector.serve(SOCK, ("127.0.0.1", GATE_PORT), robot)
    ranged = connector.serve_range(tmp / "depth.sock", hub)
    frames = []
    rstream = jsonrpc.Stream(tmp / "depth.sock", "range.stream", None, "range.frame", frames.append, hello={"client": "navigator"})
    check("the depth socket serves range.stream: frames arrive", wait(lambda: len(frames) >= 10, 10), len(frames))
    f0 = frames[0]
    check("a frame is {t_ns, range_m, seq}; the robot faces the north wall from 0.54 m (the sensor 0.10 ahead of the centre, the wall at 2.94)",
          set(f0) == {"t_ns", "range_m", "seq"} and f0["t_ns"] > 0 and abs(f0["range_m"] - 0.54) < 0.03, f0)
    check("seq and t_ns rise from frame to frame", all(b["seq"] > a["seq"] and b["t_ns"] > a["t_ns"] for a, b in zip(frames, frames[1:])), frames[:3])

    def rpc(name="navigator") -> jsonrpc.Client:
        c = jsonrpc.Client(SOCK, hello={"client": name}, check_hello=check_protocol, errors=lease_lost)
        clients.append(c)
        return c

    states = []
    stream = jsonrpc.Stream(SOCK, "robot.subscribe", {"hz": 20}, "robot.state", states.append, hello={"client": "navigator"})
    check("the connector serves robot.subscribe: states arrive", wait(lambda: len(states) >= 10, 10), len(states))
    first = states[0]
    check("a state has t_ns and odom, as the core reads them (position and yaw), the clock and epoch keys, the gate's stops",
          first["t_ns"] > 0 and len(first["odom"]["position"]) == 3 and isinstance(first["odom"]["yaw"], float)
          and first["epoch"] == 0 and first["wall_ns"] > 0 and set(first["safety"]) == {"obstacle_stop", "deadman_stop"}, first)
    ts = [s["t_ns"] for s in states]
    check("t_ns increases from state to state", all(b > a for a, b in zip(ts, ts[1:])), ts[:5])
    check("at rest the odometry is the origin and no stop is flagged", first["odom"]["position"][:2] == [0.0, 0.0] and not any(first["safety"].values()), first)

    a = rpc()
    check("hello is answered as a gate would: name and protocol", check_protocol(a.call("hello", {"client": "navigator"})) == 1)
    check("robot.state is a read: no lease needed", a.call("robot.state")["odom"]["position"][:2] == [0.0, 0.0])
    try:
        a.call("robot.move", {"vx": 0.1, "vy": 0.0, "vyaw": 0.0})
        check("a move with no lease is refused as LeaseLost (no_lease), the gate's own", False)
    except LeaseLost as exc:
        check("a move with no lease is refused as LeaseLost (no_lease), the gate's own", exc.code == "no_lease", exc.code)
    check("and the robot did not move (it rests on the floor to a millimetre)", abs(truth()[1] - 2.3) < 1e-3)
    try:
        a.call("robot.dance")
        check("an unknown method is -32601", False)
    except jsonrpc.RpcError as exc:
        check("an unknown method is -32601", exc.code == jsonrpc.METHOD_NOT_FOUND, exc.code)

    lease = a.call("gate.acquire")
    check("gate.acquire gives the navigator the gate's lease, in its own name",
          lease["lease_id"] >= 1 and a.call("gate.who")["holder"] == "navigator", lease)
    other = rpc("intruder")
    try:
        other.call("gate.acquire")
        check("a second client is refused: the robot is held", False)
    except LeaseLost as exc:
        check("a second client is refused: the robot is held", exc.code == "held" and exc.holder == "navigator", (exc.code, exc.holder))
    other.close()

    def drive(vx, vyaw, seconds):
        """robot.move every 0.1 s, as the navigator's 10 Hz loop; then the newest state once the sampler has caught up."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            a.call("robot.move", {"vx": vx, "vy": 0.0, "vyaw": vyaw})
            time.sleep(0.1)

    def settled():
        time.sleep(0.35)
        return stream.latest

    # a turn: counter-clockwise positive, the robot's yaw and the odometry's agree in sign
    t0 = truth()
    # two thirds of a full turn, the track powers the odometry check was set on: at the lower powers
    # of 1.0 rad/s on a 1.85 full turn the model's tracks scrub more and the odometry reads 9 to 11 % short
    drive(0.0, json.loads(PROFILE.read_text())["locomotion"]["yaw_max_rad_s"] * 2 / 3, 1.0)
    s = settled()
    t1 = truth()
    turned = (t1[2] - t0[2] + math.pi) % math.tau - math.pi
    check("robot.move with a positive vyaw turns the robot left (truth) and the odometry's yaw rises",
          turned > 0.5 and s["odom"]["yaw"] > 0.5, (turned, s["odom"]))
    j = s.get("joints") or []
    check("the state carries the measured joints, in the profile's order (left, right, shooter), in radians: the left track backwards, the right forward, the shooter at rest, "
          "and the sprockets' turn says the yaw the odometry has", len(j) == 3 and j[0] < -1.0 and j[1] > 1.0 and j[2] == 0.0
          and abs((j[1] - j[0]) * D / 2 / W - s["odom"]["yaw"]) < 0.02, (j, s["odom"]["yaw"]))
    check("on the model's own track width the odometry's turn is the truth's, within 10 percent",
          0.9 < s["odom"]["yaw"] / turned < 1.1, (s["odom"]["yaw"], turned))
    check("a turn on the spot does not move the odometry's position", math.hypot(*s["odom"]["position"][:2]) < 0.03, s["odom"])
    drive(0.0, -json.loads(PROFILE.read_text())["locomotion"]["yaw_max_rad_s"] * 2 / 3, 1.0)
    s = settled()
    back = (truth()[2] - t0[2] + math.pi) % math.tau - math.pi
    check("a negative vyaw turns it back: the heading and the odometry's yaw return", abs(back) < 0.1 and abs(s["odom"]["yaw"]) < 0.15, (back, s["odom"]))

    # forward: odom x grows with the robot's travel (the odometry frame starts at the first pose, facing +x; the robot faces north)
    t0 = truth()
    drive(0.15, 0.0, 1.0)
    s = settled()
    travelled = truth()[1] - t0[1]
    x = s["odom"]["position"][0]
    check("robot.move forward: odom x grows", x > 0.1, s["odom"])
    check("and it is the distance the robot travelled, within 3 cm", abs(x - travelled) < 0.03, (x, travelled))
    check("applied is the tracks' twist", abs(s["move"]["applied"][0] - 0.15) < 0.01, s["move"])

    # the gate's deadman: nothing sent, the gate stops the tracks itself
    flagged = wait(lambda: stream.latest["safety"]["deadman_stop"] and stream.latest, 4)
    check("with the navigator quiet the gate's deadman stops the robot and says so in the state", flagged and flagged["move"]["limited_by"] == ["deadman_stop"], stream.latest)
    y1 = truth()[1]
    time.sleep(0.5)
    check("the robot stands still", abs(truth()[1] - y1) < 0.002, (y1, truth()[1]))
    x1 = stream.latest["odom"]["position"][0]
    time.sleep(0.4)
    check("and the odometry does not move", abs(stream.latest["odom"]["position"][0] - x1) < 0.002, (x1, stream.latest["odom"]["position"][0]))

    # the gate's 15 cm forward stop, driving north at the wall at full speed
    hit = None
    end = time.monotonic() + 10
    while time.monotonic() < end and not hit:
        a.call("robot.move", {"vx": 0.3, "vy": 0.0, "vyaw": 0.0})
        time.sleep(0.1)
        hit = stream.latest if stream.latest["safety"]["obstacle_stop"] else None
    check("driving at a wall the gate's own 15 cm stop is in the state (safety.obstacle_stop, move.limited_by)",
          hit is not None and hit["move"]["limited_by"] == ["obstacle_stop"] and hit["move"]["applied"] == [0.0, 0.0, 0.0], hit)
    y = truth()[1]
    check("the robot stopped short of the wall, not on it (the sensor 15 cm off: the centre near 2.69)", 2.55 < y < WALL_Y - 0.10, y)
    check("the odometry reports the same advance", abs(stream.latest["odom"]["position"][0] - (y - 2.3)) < 0.05, (stream.latest["odom"], y))
    check("states went on arriving all along", len(states) > 100, len(states))
    check("the depth frames' range shrank as the robot drove at the wall, to the gate's stop (under 0.15 m on the sensor)",
          frames[-1]["range_m"] is not None and frames[-1]["range_m"] < 0.15 and min(f["range_m"] for f in frames if f["range_m"] is not None) < 0.15
          and frames[-1]["range_m"] < f0["range_m"] - 0.3, (f0, frames[-1]))
    check("a frame and the state it was taken with share t_ns", any(f["t_ns"] == s["t_ns"] for f in frames[-60:] for s in states[-200:]), (frames[-1], states[-1]))

    # the lease is the client's connection: closing it frees the robot, with a stop. A plain socket: a runfile Client keeps a file
    # object on its socket, which keeps the connection open after close()
    a.call("gate.release")
    raw = socket.socket(socket.AF_UNIX)
    raw.connect(str(SOCK))
    raw.sendall(b'{"jsonrpc":"2.0","id":1,"method":"hello","params":{"client":"closer"}}\n{"jsonrpc":"2.0","id":2,"method":"gate.acquire"}\n')
    probe = rpc("probe")
    check("a second client takes the lease once the first released it", wait(lambda: probe.call("gate.who")["holder"] == "closer", 3))
    raw.close()
    check("closing that client's connection ends its lease at the gate", wait(lambda: probe.call("gate.who")["holder"] is None, 3))

    # a command-line connector: the same, started the way it is run
    cli_sock = tmp / "cli.sock"
    cli = subprocess.Popen([sys.executable, "-m", "outpost_connect.cli", "--gate", f"127.0.0.1:{GATE_PORT}", "--socket", str(cli_sock),
                            "--profile", str(PROFILE), "--odom-sprocket-diameter-m", str(D), "--odom-track-width-m", str(W)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    procs.append(cli)
    cli.stdout.readline()
    def state_or_none(c):
        try:
            return c.call("robot.state").get("odom")
        except jsonrpc.RpcError:
            return None        # the first state is not in yet

    c = jsonrpc.Client(cli_sock, hello={"client": "cli-probe"}, check_hello=check_protocol)
    check("lego-connect: the same socket protocol from the command line", wait(lambda: state_or_none(c), 5) is not None)
    c.close()
    cli.terminate()
    cli.wait(timeout=5)
    cli_bare = subprocess.run([sys.executable, "-m", "outpost_connect.cli", "--gate", f"127.0.0.1:{GATE_PORT}", "--socket", str(tmp / "x.sock")],
                              capture_output=True, text=True)
    check("lego-connect with no wheel geometry refuses to start, naming what is missing", cli_bare.returncode == 2
          and "sprocket_diameter_m" in cli_bare.stderr, cli_bare.stderr[-200:])

    # a gate that restarts: its tachos start again, so the dead-reckoning frame does too, under a new epoch
    before = stream.latest
    stop_nxt_web(nxt)
    nxt = start_nxt_web()
    renewed = wait(lambda: stream.latest["epoch"] == 1 and stream.latest, 15)
    check("the gate restarted: the states carry a new epoch and the odometry starts at the origin again",
          renewed and renewed["odom"]["position"][:2] == [0.0, 0.0] and before["epoch"] == 0, (before["epoch"], renewed))
    check("t_ns still increased across the restart", renewed and renewed["t_ns"] > before["t_ns"])
    check("the stream stayed up and carries on", wait(lambda: stream.latest["t_ns"] > renewed["t_ns"], 3) is not None)
    check("the stream's thread did not fail", stream.error is None, stream.error)
finally:
    for c in clients:
        try:
            c.close()
        except OSError:
            pass
    try:
        stream.close()
    except NameError:
        pass
    try:
        rstream.close()
        ranged.shutdown()
        ranged.server_close()
    except NameError:
        pass
    if server is not None:
        server.shutdown()
        server.server_close()
    if hub is not None:
        hub.close()
    for p in procs:
        if p.poll() is None:
            stop_nxt_web(p)

print("NXT-SIM", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
