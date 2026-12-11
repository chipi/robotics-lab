"""The NXT host kinds start the LEGO connector in front of nxt-web (RFC-0038 step 9b): `reset` leaves a live `robot` socket that answers
`hello` and `robot.state`, and a `depth` socket that streams `range.frame`, both through `outpost_host.socket`; a second reset restarts both;
`down` stops the connector with nxt-web and leaves no socket. The truth stays nxt-web's own port (ADR-0022): nothing here reads it
through the connector. Real nxt-web (--sim) and real lego-connect, on free loopback ports, nothing of the duck's, no brick.
The NXT's one kind runs nxt-web on MuJoCo, where the meshes are built
(make ldraw-fetch robots-lego), else it prints SKIP and says why (CI turns a SKIP into a failure). Needs nxt-web's venv (make nxt-sync) and the connector's
(make libs-sync). Run: make test-simhost-nxt, or `uv run python tests/test_nxt_connector.py` in libs/simhost."""

import atexit
import json
import math
import os
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path

import outpost_host
from outpost_host import nxt

REPO = Path(__file__).resolve().parents[3]
PROJECT = REPO / "apps" / "nxt-web"
CONNECT = REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect"
MESHES = REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl"
D = 0.3 / (100 * 9.0) * 360.0 / math.pi          # the sprocket the tachos imply; the odometry is not what this test judges

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


for exe in (PROJECT / ".venv" / "bin" / "nxt-web", CONNECT):
    if not exe.is_file():
        print(f"FAIL {exe} is not there: make nxt-sync libs-sync builds it")
        sys.exit(1)

tmp = Path(tempfile.mkdtemp(prefix="nc-"))         # short: a unix socket path is limited to ~100 bytes
atexit.register(shutil.rmtree, tmp, True)
(tmp / "data").mkdir()
os.environ.update(NXT_LAB_DATA=str(tmp / "data"), OBSERVATORY_DATA=str(tmp / "obs"), MINIVIEW_DATA=str(tmp / "obs"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rpc_lines(path, requests, want, seconds=10.0):
    """Send each request on a Unix socket, read lines until `want(messages)` or the time is up: the messages read."""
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


def run(kind: str) -> None:
    state = tmp / kind[:6]
    web, gate = free_port(), free_port()
    h = outpost_host.parse({"host": 1, "kind": kind, "robot": "nxt-t", "state": str(state),
                       "nxt_web": {"url": f"http://127.0.0.1:{web}", "project": str(PROJECT), "gate": f"127.0.0.1:{gate}"},
                       "scene": str(REPO / "scenes" / "apartment" / "scene.json"), "start": [0, 2.3, math.pi / 2],
                       "connector": {"sprocket_diameter_m": D, "track_width_m": 0.1599}}, tmp / f"{kind}.json")
    robot, depth = outpost_host.socket(h, "robot"), outpost_host.socket(h, "depth")
    check(f"{kind}: the host names a robot and a depth socket, no map and no gate socket (the NXT has no map; nxt-web's gate is TCP)",
          robot is not None and depth is not None and outpost_host.socket(h, "map") is None and outpost_host.socket(h, "gate") is None, (robot, depth))
    check(f"{kind}: outpost_host.gate, the socket a navigator takes the lease at, is the robot socket (the connector relays gate.* on it), and the plain `socket` still has no gate",
          outpost_host.gate(h) == robot and outpost_host.socket(h, "gate") is None, (outpost_host.gate(h), robot))
    second = (0, 0)
    try:
        outpost_host.reset(h)
        hello = rpc_lines(robot, [("hello", {"client": "navigator"})], lambda m: len(m) >= 1)
        check(f"{kind}: reset gives a live robot socket that answers hello as the connector",
              hello and hello[0]["result"]["name"] == "lego-connector" and hello[0]["result"]["protocol"] >= 1, hello)
        st = rpc_lines(robot, [("robot.state", {})], lambda m: len(m) >= 1)
        check(f"{kind}: robot.state is the connector's: t_ns and odom, the gate behind it",
              st and "result" in st[0] and st[0]["result"]["t_ns"] > 0 and len(st[0]["result"]["odom"]["position"]) == 3, st)
        frames = rpc_lines(depth, [("hello", {"client": "navigator"}), ("range.stream", None)],
                           lambda m: sum(1 for x in m if x.get("method") == "range.frame") >= 5)
        got = [x["params"] for x in frames if x.get("method") == "range.frame"]
        check(f"{kind}: the depth socket answers range.stream and streams range.frame {{t_ns, range_m, seq}}",
              len(got) >= 5 and all(set(f) == {"t_ns", "range_m", "seq"} for f in got) and all(b["seq"] > a["seq"] for a, b in zip(got, got[1:])), frames[:3])
        check(f"{kind}: the truth is nxt-web's own port, not the connector's",
              outpost_host.truth_address(h) == ("127.0.0.1", web) and nxt._at_start(h), outpost_host.truth_address(h))
        first = (int((state / "nxt-web.pid").read_text()), int((state / "lego-connect.pid").read_text()))
        outpost_host.reset(h)
        second = (int((state / "nxt-web.pid").read_text()), int((state / "lego-connect.pid").read_text()))
        again = rpc_lines(robot, [("hello", {"client": "navigator"})], lambda m: len(m) >= 1)
        check(f"{kind}: a second reset starts both again (new pids, the old ones gone) and the socket answers",
              first[0] != second[0] and first[1] != second[1] and not nxt.command_of(first[0]) and not nxt.command_of(first[1]) and again, (first, second))
    finally:
        outpost_host.down(h)
    pids = [state / "nxt-web.pid", state / "lego-connect.pid"]
    check(f"{kind}: down stops the connector with nxt-web: no process, no pid file, no socket",
          not any(p.exists() for p in pids) and not robot.exists() and not depth.exists()
          and not nxt.command_of(second[0]) and not nxt.command_of(second[1]), [str(p) for p in pids if p.exists()])


if not MESHES.is_file():
    print(f"SKIP nxt-mujoco-sim: no meshes in {MESHES.parent} (make ldraw-fetch robots-lego builds them)")
elif not nxt.has_mujoco(PROJECT):
    print("SKIP nxt-mujoco-sim: nxt-web's venv has no mujoco (make nxt-sync)")
else:
    run("nxt-mujoco-sim")

print("test_nxt_connector", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
