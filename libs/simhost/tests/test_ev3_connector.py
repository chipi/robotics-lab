"""The mujoco host kind (gate program ev3-gate) starts the LEGO connector in front of the EV3 gate (RFC-0038 step 11, as step 9b did for the NXT): `reset` leaves a live `robot` socket
that answers `hello` and a `robot.state` with the gate's tacho behind it, and a `depth` socket that streams `range.frame`; a second reset restarts both; `down`
stops the connector with the gate and leaves no socket. The truth stays on its own HTTP port. Real ev3_sim.py (ev3_gate.py on a simulated brick) and real lego-connect, on free
loopback ports, nothing of the duck's, no brick. MuJoCo needs the built meshes (make ldraw-fetch robots-lego), else this prints SKIP and says why.
Needs nxt-web's venv (make nxt-sync) and the connector's (make libs-sync). Run: make test-simhost-nxt, or `uv run python tests/test_ev3_connector.py` in libs/simhost."""

import atexit
import json
import math
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path

import outpost_host
from outpost_host import mujoco

REPO = Path(__file__).resolve().parents[3]
PROJECT = REPO / "apps" / "nxt-web"
CONNECT = REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect"
MESHES = REPO / "robots" / "ev3-base" / "meshes" / "chassis_collision.stl"

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


if not MESHES.is_file():
    print(f"SKIP mujoco (ev3-gate): no meshes in {MESHES.parent} (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)
for exe in (PROJECT / ".venv" / "bin" / "python", CONNECT):
    if not exe.is_file():
        print(f"FAIL {exe} is not there: make nxt-sync libs-sync builds it")
        sys.exit(1)
if not mujoco.has_mujoco(PROJECT):
    print("SKIP mujoco (ev3-gate): nxt-web's venv has no mujoco (make nxt-sync)")
    sys.exit(0)

tmp = Path(tempfile.mkdtemp(prefix="ec-"))         # short: a unix socket path is limited to ~100 bytes
atexit.register(shutil.rmtree, tmp, True)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rpc_lines(path, requests, want, seconds=10.0):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(1.0)
    s.connect(str(path))
    for i, (method, params) in enumerate(requests, 1):
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n").encode())
    messages, buf, end = [], b"", time.monotonic() + seconds
    try:
        while time.monotonic() < end and not want(messages):
            try:
                data = s.recv(65536)
            except socket.timeout:
                continue
            if not data:
                break
            buf += data
            *lines, buf = buf.split(b"\n")
            messages += [json.loads(line) for line in lines if line.strip()]
    finally:
        s.close()
    return messages


state, gate, truth_port = tmp / "st", free_port(), free_port()
RAW = {"host": 1, "kind": "mujoco", "robot": "ev3-t", "state": str(state), "gate_program": "ev3-gate", "gate": f"127.0.0.1:{gate}", "truth_port": truth_port, "project": str(PROJECT),
       "scene": str(REPO / "scenes" / "apartment" / "scene.json"), "start": [0, 2.3, math.pi / 2]}
plain = outpost_host.parse(RAW, tmp / "plain.json")
check("a host with no connector block has no robot or depth socket, as before, and no gate socket either",
      outpost_host.socket(plain, "robot") is None and outpost_host.socket(plain, "depth") is None and outpost_host.gate(plain) is None, outpost_host.socket(plain, "robot"))
try:
    outpost_host.parse({**RAW, "connector": {"sprocket_diameter_m": 0.056}}, tmp / "bad.json")
    check("a connector block with no track width is refused", False)
except outpost_host.HostError as exc:
    check("a connector block with no track width is refused", "track_width_m" in str(exc), exc)

h = outpost_host.parse({**RAW, "connector": {"sprocket_diameter_m": 0.056, "track_width_m": 0.114}}, tmp / "host.json")
check("the connector's profile defaults to the EV3 base's, not the NXT's", h.connector.profile == REPO / "robots" / "ev3-base" / "profile.json", h.connector.profile)
check("the host round-trips through as_json", outpost_host.parse(h.as_json(), h.source) == h)
robot, depth = outpost_host.socket(h, "robot"), outpost_host.socket(h, "depth")
check("the host names a robot and a depth socket, no map; outpost_host.gate, the socket a navigator takes the lease at, is the robot socket",
      robot is not None and depth is not None and outpost_host.socket(h, "map") is None and outpost_host.gate(h) == robot, (robot, depth))
second = (0, 0)
try:
    outpost_host.reset(h)
    hello = rpc_lines(robot, [("hello", {"client": "navigator"})], lambda m: len(m) >= 1)
    check("reset gives a live robot socket that answers hello as the connector", hello and hello[0]["result"]["name"] == "lego-connector", hello)
    st = rpc_lines(robot, [("robot.state", {})], lambda m: len(m) >= 1)
    check("robot.state is the connector's, from the EV3 gate's tacho: t_ns, odom and the two wheels' joints",
          st and "result" in st[0] and st[0]["result"]["t_ns"] > 0 and len(st[0]["result"]["joints"]) == 2, st)
    frames = rpc_lines(depth, [("hello", {"client": "navigator"}), ("range.stream", None)], lambda m: sum(1 for x in m if x.get("method") == "range.frame") >= 5)
    got = [x["params"] for x in frames if x.get("method") == "range.frame"]
    check("the depth socket answers range.stream and streams range.frame {t_ns, range_m, seq}",
          len(got) >= 5 and all(set(f) == {"t_ns", "range_m", "seq"} for f in got) and all(b["seq"] > a["seq"] for a, b in zip(got, got[1:])), frames[:3])
    check("the truth is on its own port, not the gate's or the connector's", outpost_host.truth_address(h) == ("127.0.0.1", truth_port) and mujoco._at_start(h), outpost_host.truth_address(h))
    first = (int((state / "ev3-gate.pid").read_text()), int((state / "lego-connect.pid").read_text()))
    outpost_host.reset(h)
    second = (int((state / "ev3-gate.pid").read_text()), int((state / "lego-connect.pid").read_text()))
    again = rpc_lines(robot, [("hello", {"client": "navigator"})], lambda m: len(m) >= 1)
    check("a second reset starts both again (new pids, the old ones gone) and the socket answers",
          first[0] != second[0] and first[1] != second[1] and not mujoco.command_of(first[0]) and not mujoco.command_of(first[1]) and again, (first, second))
finally:
    outpost_host.down(h)
pids = [state / "ev3-gate.pid", state / "lego-connect.pid"]
check("down stops the connector with the gate: no process, no pid file, no socket",
      not any(p.exists() for p in pids) and not robot.exists() and not depth.exists() and not mujoco.command_of(second[0]) and not mujoco.command_of(second[1]),
      [str(p) for p in pids if p.exists()])

print("test_ev3_connector", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
