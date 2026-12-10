"""The NXT's plugins against the connector in front of nxt-web --sim (RFC-0038 step 9; no navigator, no simulator of the duck, no brick).
nxt-web runs MuJoCo in the apartment on a free loopback port; `lego-connect` (libs/legoconnect's own environment, started as
a process: this package never imports it) serves the robot socket and the depth socket in front of its gate. diffdrive@1 sends a move over
the robot socket, dead_reckoning@1 follows the states' odometry, range1d@1 reads the depth socket's frames; the truth is nxt-web's own
/api/sim/truth, which the plugins never see. Needs nxt-web's venv (make nxt-sync) and the connector's (make libs-sync); NXT_WEB and
LEGO_CONNECT name other binaries. Run: make test-lego, or `uv run python tests/test_nxt_sim.py` in libs/navcore."""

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

from navcore.follow import FollowState
from runfile import jsonrpc

from navcore import plugins as capability_plugins
from support import REPO, ROBOTS, check, finish, profile

NXT_WEB = os.environ.get("NXT_WEB", str(REPO / "apps" / "nxt-web" / ".venv" / "bin" / "nxt-web"))
LEGO_CONNECT = os.environ.get("LEGO_CONNECT", str(REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect"))
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"
START = (0.0, 2.3, math.pi / 2)         # the robot's start in the apartment, facing north (the wall at y 2.94)

for binary in (NXT_WEB, LEGO_CONNECT):
    if not Path(binary).is_file():
        print(f"FAIL {binary} is not there: make nxt-sync and make libs-sync build it")
        sys.exit(1)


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


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


tmp = Path(tempfile.mkdtemp(prefix="lego-e2e-"))
atexit.register(shutil.rmtree, tmp, True)
(tmp / "config.json").write_text(json.dumps({"sample_hz": 20.0}))
HTTP_PORT, GATE_PORT = free_port(), free_port()          # never the lab's 8060 or 8070
env = dict(os.environ, NXT_LAB_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs"), MINIVIEW_DATA=str(tmp / "obs"))
procs = []


def start(cmd, **kw) -> subprocess.Popen:
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)
    procs.append(p)
    p.stdout.readline()
    return p


def truth() -> tuple:
    with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}/api/sim/truth", timeout=5) as r:
        return tuple(json.loads(r.read())["pose"])


# The MuJoCo model's own tachos' geometry: the same numbers libs/legoconnect/tests/test_nxt_sim.py gives its connector.
D = 0.3 / (100 * 9.0) * 360.0 / math.pi
W = 0.15986157215339955
prof = profile("nxt")
stream = rpc = plugins = None
try:
    start([NXT_WEB, "--sim", "--world", str(APARTMENT), "--start", "0", "2.3", "90", "--port", str(HTTP_PORT), "--gate-port", str(GATE_PORT),
           "--config", str(tmp / "config.json")], env=env)
    ROBOT, DEPTH = tmp / "robot.sock", tmp / "depth.sock"
    start([LEGO_CONNECT, "--gate", f"127.0.0.1:{GATE_PORT}", "--socket", str(ROBOT), "--depth-socket", str(DEPTH),
           "--profile", str(ROBOTS["nxt"]), "--odom-sprocket-diameter-m", str(D), "--odom-track-width-m", str(W)])

    plugins = capability_plugins.load(prof)
    lw, rs, loc = plugins["locomotion"], plugins["range_sensing"], plugins["localisation"]
    rpc = jsonrpc.Client(ROBOT, hello={"client": "navigator"})
    lw.bind(rpc)
    states, seen_frames = [], []

    def on_state(state):
        states.append(state)
        loc.on_odom(state["t_ns"], (state["odom"]["position"][0], state["odom"]["position"][1], state["odom"]["yaw"]))

    stream = jsonrpc.Stream(ROBOT, "robot.subscribe", {"hz": 20}, "robot.state", on_state, hello={"client": "navigator"})
    rs.on_frame = seen_frames.append
    rs.open(DEPTH)
    check("states arrive and feed dead_reckoning; frames arrive and feed range1d", wait(lambda: len(states) >= 5 and len(seen_frames) >= 5, 10),
          (len(states), len(seen_frames)))
    rpc.call("gate.acquire")
    check("placed at the start the pose is the placement",
          loc.place(START) is not None and loc.fix(lambda **kw: None) and all(abs(a - b) < 0.02 for a, b in zip(loc.pose(), START)), loc.pose())

    # ---- range1d at rest: the north wall's inner face is at y 2.94, the sensor 0.10 ahead of the centre ---------------------------------
    fv = rs.derive(seen_frames[-1], states[-1], 0.0, loc.pose())
    check("range1d at rest: 0.54 m to the wall on the sensor, block 0.64 m from the centre, the point on the wall (y 2.94), no drops",
          fv.ok and abs(rs.nearest_mm() - 540) < 30 and abs(fv.block - 0.64) < 0.03 and fv.drops == [] and abs(fv.points[0][1] - 2.94) < 0.04, (rs.nearest_mm(), fv.block, fv.points))
    check("... which the reflex does not stop for (block past reflex_ahead_m, the range past emergency_mm)",
          fv.block > rs.reflex_ahead_m and rs.nearest_mm() > rs.emergency_mm)

    def drive(vx, vyaw, seconds):
        """The plugin's command every 0.1 s, as the navigator's loop; then the newest state once the sampler has caught up."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            lw.command(vx, vyaw)
            time.sleep(0.1)
        time.sleep(0.35)
        loc.fix(lambda **kw: None)

    # ---- a move goes out and the pose comes back: forward ---------------------------------------------------------------------------------
    t0, p0 = truth(), loc.pose()
    drive(0.15, 0.0, 1.0)
    t1, p1 = truth(), loc.pose()
    check("diffdrive command forward: the truth went north and the belief went north by the same distance, within 3 cm",
          t1[1] - t0[1] > 0.1 and abs((p1[1] - p0[1]) - (t1[1] - t0[1])) < 0.03 and abs(p1[0] - p0[0]) < 0.03, (t0, t1, p0, p1))
    check("the belief and the truth agree on where the robot is (placed at the truth's start): within 3 cm", math.dist(p1[:2], t1[:2]) < 0.03, (p1, t1))
    check("the pose's heading stays north", abs(wrap(p1[2] - math.pi / 2)) < 0.05, p1)
    fv = rs.derive(seen_frames[-1], states[-1], 0.0, loc.pose())
    check("range1d after the move: the range shrank by the distance driven, about 0.15 m", abs((0.54 - rs.nearest_mm() / 1000) - (t1[1] - t0[1])) < 0.04, rs.nearest_mm())

    # ---- a turn: counter-clockwise positive, in the truth and in the belief ---------------------------------------------------------------------
    yaw0, h0 = truth()[2], loc.pose()[2]
    drive(0.0, 1.0, 1.0)
    turned, believed = wrap(truth()[2] - yaw0), wrap(loc.pose()[2] - h0)
    check("diffdrive command with a positive vyaw: the robot turned left (truth) and the belief's yaw rose with it",
          turned > 0.3 and believed > 0.3 and 0.9 < believed / turned < 1.4, (turned, believed))
    drive(0.0, -1.0, 1.0)
    back = wrap(truth()[2] - yaw0)
    check("a negative vyaw turns it back: the heading returns, in the truth and in the belief",
          abs(back) < 0.1 and abs(wrap(loc.pose()[2] - h0)) < 0.15, (back, loc.pose()[2] - h0))

    # ---- drive(): a heading error becomes the twist the robot then follows ----------------------------------------------------------------------
    st = FollowState()
    err = wrap(math.radians(60))
    tw = lw.drive(err, loc.pose()[2], time.monotonic(), st, False, True, False)
    check("diffdrive drive: 60 degrees off, to the left: a pivot, no forward speed, a positive turn", st.turning and tw.vx == 0.0 and tw.vyaw > 0, tw)
    yaw0, h0 = truth()[2], loc.pose()[2]
    drive(tw.vx, tw.vyaw, 1.0)
    check("... and sent as it is, it turns the robot left", wrap(truth()[2] - yaw0) > 0.3 and wrap(loc.pose()[2] - h0) > 0.3)

    # ---- the wall: the gate's 15 cm stop, seen by range1d --------------------------------------------------------------------------------------
    walk = lw.drive(math.radians(10), math.pi / 2, time.monotonic(), FollowState(), False, True, False)
    check("diffdrive drive: 10 degrees off, under pivot_done_deg: the walk at cruise_mps, turning by yaw_gain times the error",
          walk.vx == lw.cruise_mps and abs(walk.vyaw - lw.yaw_gain * math.radians(10)) < 1e-9, (walk, lw.cruise_mps, lw.yaw_gain))
    # On the spot: with the walk's forward speed the robot reached the gate's stop 0.2 m ahead before its heading was in, on a slow runner
    # (CI, 52be240: y 2.696 at this check, 0.137 rad off), so whether this passed depended on the machine's speed, not on drive().
    for _ in range(60):
        if abs(wrap(loc.pose()[2] - math.pi / 2)) < 0.1:
            break
        e = wrap(math.pi / 2 - loc.pose()[2])
        tw = lw.drive(e, loc.pose()[2], time.monotonic(), st, False, True, False)
        drive(0.0, tw.vyaw * 0.25, 0.2)       # a quarter of the turn rate: MuJoCo's tracks coast, and a full-rate step overshoots the 0.1 rad band
    check("steered on the spot with drive()'s turn back to face the wall, within 0.1 rad", abs(wrap(loc.pose()[2] - math.pi / 2)) < 0.1, loc.pose())
    stopped, reflex = False, False
    end = time.monotonic() + 15
    while time.monotonic() < end and not stopped:
        lw.command(0.3, 0.0)
        time.sleep(0.1)
        if seen_frames and rs.nearest_mm() is not None and rs.derive(seen_frames[-1], states[-1], 0.0, loc.pose()).block is not None:
            reflex = reflex or rs.derive(seen_frames[-1], states[-1], 0.0, loc.pose()).block < rs.reflex_ahead_m
        stopped = bool(states[-1]["safety"]["obstacle_stop"])
    check("driving at the wall: range1d's block fell under reflex_ahead_m before the brick's own 15 cm stop acted", reflex and stopped, (reflex, stopped))
    check("the range on the sensor at the stop is under the gate's 15 cm, as the stop says", rs.nearest_mm() is not None and rs.nearest_mm() < 150, rs.nearest_mm())
    check("the belief stopped with the robot, short of the wall (y under 2.94 less the body)", loc.pose()[1] < 2.94 - 0.1 and abs(loc.pose()[1] - truth()[1]) < 0.06,
          (loc.pose(), truth()))
    stop_pose = loc.pose()
    lw.stop()
    time.sleep(0.5)
    check("diffdrive stop: a zero move, and the robot stays", math.dist(truth()[:2], stop_pose[:2]) < 0.06)
finally:
    if plugins is not None:
        plugins["range_sensing"].close()
    for c in (rpc, stream):
        try:
            c.close()
        except (OSError, AttributeError):
            pass
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()

finish("LEGO NXT-SIM")
