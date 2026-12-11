"""nxt-web's gate socket (RFC-0033 gap 4): JSON-RPC 2.0, one object per line, in the gate's protocol (RFC-0017), against nxt-web --fake.
It fronts the same lock, deadman and STOP as the HTTP API, so each check reads the other transport too. Nothing here touches a real
brick: nxt-web runs --fake in a scratch data folder on free loopback ports.
Run: make test-unit, or python apps/nxt-web/tests/test_gate_socket.py from the repo."""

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
import urllib.error
import urllib.request
from pathlib import Path

from robotgate import PROTOCOL, check_protocol

NXT_DIR = Path(__file__).resolve().parents[1]
NXT_WEB = os.environ.get("NXT_WEB", str(NXT_DIR / ".venv" / "bin" / "nxt-web"))

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Wire:
    """One connection to the gate socket: send a request line, read lines until the one with our id."""

    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.rfile = self.sock.makefile("r")
        self.n = 0

    def raw(self, line: str) -> dict:
        self.sock.sendall(line.encode() + b"\n")
        return json.loads(self.rfile.readline())

    def call(self, method: str, params=None, rid=None) -> dict:
        self.n += 1
        rid = rid if rid is not None else self.n
        reply = self.raw(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, **({"params": params} if params is not None else {})}))
        assert reply.get("id") == rid, (rid, reply)
        return reply

    def close(self) -> None:
        self.rfile.close()
        self.sock.close()


def http(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait(cond, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def tracks(base):
    st = http(base, "/api/status")[1]
    return st["left"], st["right"]


tmp = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, tmp, True)
(tmp / "takeover.txt").write_text("operator\n")
HTTP_PORT, GATE_PORT = free_port(), free_port()
base = f"http://127.0.0.1:{HTTP_PORT}"
proc = subprocess.Popen([NXT_WEB, "--fake", "--port", str(HTTP_PORT), "--gate-port", str(GATE_PORT), "--config", str(tmp / "config.json"),
                         "--takeover-names", str(tmp / "takeover.txt")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        env=dict(os.environ, NXT_LAB_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "miniview")))
print("server:", proc.stdout.readline().strip())
wires = []


def wire() -> Wire:
    w = Wire(GATE_PORT)
    wires.append(w)
    return w


try:
    a = wire()
    hello = a.call("hello", {"client": "tester"})
    r = hello.get("result", {})
    check("hello answers {name, version, protocol} with the gate's protocol", r.get("name") == "nxt-web" and isinstance(r.get("version"), str)
          and r.get("protocol") == PROTOCOL, hello)
    check("and robotgate.check_protocol accepts it", check_protocol(r) == PROTOCOL)

    # the gate's refusals and the lab's one error table (runfile.jsonrpc)
    e = a.call("robot.move", {"left": 30, "right": 30}).get("error", {})
    check("a move with no lease is refused -32000, data.gate no_lease, with the protocol", e.get("code") == -32000
          and e.get("data", {}).get("gate") == "no_lease" and e["data"].get("protocol") == PROTOCOL, e)
    check("and nothing moved", tracks(base) == (0, 0))
    u = a.call("robot.nonesuch", rid=77)
    check("an unknown method is -32601 with the request's id echoed", u["id"] == 77 and u["error"]["code"] == -32601, u)
    bad = a.raw("{not json")
    check("a line that is not JSON is -32700 with id null, and the connection stays", bad["id"] is None and bad["error"]["code"] == -32700
          and a.call("gate.who").get("result", {}).get("holder") is None, bad)
    noname = a.raw(json.dumps({"id": 5, "params": {}}))
    check("a request with no method is -32600, the id echoed", noname["error"]["code"] == -32600 and noname["id"] == 5, noname)
    listed = a.raw(json.dumps({"jsonrpc": "2.0", "id": 6, "method": "robot.state", "params": [1, 2]}))
    check("params that are not an object are -32600 (invalid request), not -32603, the id echoed",
          listed["id"] == 6 and listed["error"]["code"] == -32600 and "params" in listed["error"]["message"], listed)
    who = a.call("gate.who")["result"]
    check("gate.who is open and carries the protocol", who["holder"] is None and who["protocol"] == PROTOCOL and "lease_id" in who, who)

    # one lock behind both transports
    got = a.call("gate.acquire")["result"]
    check("gate.acquire gives the lease: lease_id, expires_in_s, protocol", got["lease_id"] >= 1 and got["expires_in_s"] > 0
          and got["protocol"] == PROTOCOL, got)
    check("the HTTP API sees the holder: the same lock", http(base, "/api/lock")[1]["holder"] == "tester")
    b = wire()
    b.call("hello", {"client": "intruder"})
    e = b.call("gate.acquire").get("error", {})
    check("a second connection is refused: held, naming the holder", e.get("code") == -32000 and e["data"]["gate"] == "held"
          and e["data"]["holder"] == "tester", e)
    e = b.call("robot.move", {"left": 10, "right": 10}).get("error", {})
    check("and its move is refused as held", e.get("data", {}).get("gate") == "held", e)
    st, r = http(base, "/api/drive", {"left": 10, "right": 10})
    check("so is an HTTP drive with no session", st == 409 and r["lock"] == "held", r)
    mv = a.call("robot.move", {"left": 40, "right": 40})
    check("the holder's move reaches the tracks", mv.get("result", {}).get("ok") is True and tracks(base) == (40, 40), (mv, tracks(base)))
    check("robot.state is what /api/status gives: connected, the tracks, the fake brick", (lambda s: s["connected"] is True and s["fake"] is True
          and (s["left"], s["right"]) == (40, 40) and s["battery_mv"] == 7800)(a.call("robot.state")["result"]))
    moved = wait(lambda: (a.call("robot.state")["result"].get("tacho") or {}).get("C", 0) >= 20)
    s = a.call("robot.state")["result"]
    rad = lambda port: s["tacho"][port] * math.pi / 180      # noqa: E731
    check("robot.state reports the joints it measures, by the URDF's names, in radians: the tracks' and the shooter's motors by their ports (C left, B right, A shooter), not the idlers",
          moved and set(s.get("joints") or {}) == {"left", "right", "shooter"} and abs(s["joints"]["left"] - rad("C")) < 1e-3
          and abs(s["joints"]["right"] - rad("B")) < 1e-3 and s["joints"]["shooter"] == 0.0 and s["joints"]["left"] > 0, s.get("joints"))
    check("/api/status gives the same", set(http(base, "/api/status")[1].get("joints") or {}) == {"left", "right", "shooter"})
    check("must fail: the state names the port each of those motors is on (Setup's, C left, B right, A shooter), for the page to say which motor a part is",
          s.get("motors") == {"left": "C", "right": "B", "shooter": "A"} and http(base, "/api/status")[1].get("motors") == s.get("motors"), s.get("motors"))
    health = a.call("robot.health")["result"]
    check("robot.health says the brick answers, with its battery and link", health["ok"] is True and health["battery_mv"] == 7800
          and health["link"] == "fake", health)
    check("gate.keepalive renews", a.call("gate.keepalive")["result"]["lease_id"] == got["lease_id"])
    e = b.call("gate.keepalive").get("error", {})
    check("a keepalive from a connection with no lease is refused", e.get("data", {}).get("gate") == "held", e)
    e = b.call("gate.release").get("error", {})
    check("a connection that does not hold it cannot release it", e.get("data", {}).get("gate") == "not_holder", e)
    e = b.call("gate.takeover").get("error", {})
    check("takeover by a name not on nxt-web's list is refused", e.get("data", {}).get("gate") == "not_allowed", e)

    # recording and diagnostics: open methods, no lease
    started = b.call("robot.record.start")["result"]
    check("robot.record.start starts nxt-web's recorder (no lease needed), and says if one already ran", started["ok"] is True
          and started["already"] is False and http(base, "/api/status")[1]["recording"] is not None, started)
    check("a second start says `already`", b.call("robot.record.start")["result"]["already"] is True)
    stopped = b.call("robot.record.stop")["result"]
    check("robot.record.stop ends it", stopped["ok"] is True and http(base, "/api/status")[1]["recording"] is None, stopped)
    diag = b.call("robot.diagnostics")["result"]
    check("robot.diagnostics is what /api/diagnostics gives: the firmware of the fake brick", diag["firmware"] == "simulated", diag)

    # STOP: from anyone, no lease, ends the lease and stops the tracks
    stop = b.call("robot.stop")["result"]
    check("STOP from a connection with no lease is taken and confirmed", stop == {"ok": True, "confirmed": True, "errors": []}
          and tracks(base) == (0, 0), stop)
    check("it ended the lease at the shared lock", http(base, "/api/lock")[1]["holder"] is None)
    e = a.call("robot.move", {"left": 40, "right": 40}).get("error", {})
    check("the holder's next move is refused: lease_ended, the reason said", e.get("data", {}).get("gate") == "lease_ended"
          and e["data"]["reason"] == "stopped_by intruder", e)
    check("and nothing moved", tracks(base) == (0, 0))

    # HTTP holds, the socket is refused; a takeover by a listed name
    st, h = http(base, "/api/lock", {"action": "acquire", "client": "page"})
    e = b.call("robot.move", {"left": 20, "right": 20}).get("error", {})
    check("a lease taken over HTTP refuses a socket move: one lock", st == 200 and e.get("data", {}).get("gate") == "held"
          and e["data"]["holder"] == "page", (st, e))
    check("gate.who on the socket names the HTTP holder", a.call("gate.who")["result"]["holder"] == "page")
    c = wire()
    c.call("hello", {"client": "operator"})
    t = c.call("gate.takeover")
    check("takeover by a listed name takes it from the page", t.get("result", {}).get("lease_id", 0) > h["lease_id"]
          and http(base, "/api/lock")[1]["holder"] == "operator", t)
    st, r = http(base, "/api/drive", {"left": 10, "right": 10, "session": h["session"]})
    check("the page's session is then refused, taken over", st == 409 and r["lock"] == "lease_ended" and r["reason"] == "taken_over_by operator", r)

    # release, and the connection closing
    check("gate.release frees it", c.call("gate.release")["result"]["ok"] is True and http(base, "/api/lock")[1]["holder"] is None)
    d = wire()
    d.call("hello", {"client": "dropper"})
    d.call("gate.acquire")
    d.call("robot.move", {"left": 30, "right": 30})
    check("a connection that holds the lease and drives", tracks(base) == (30, 30) and http(base, "/api/lock")[1]["holder"] == "dropper")
    d.close()
    check("when it closes the lease ends and the tracks stop (RFC-0017 3.4)", wait(lambda: http(base, "/api/lock")[1]["holder"] is None
          and tracks(base) == (0, 0)), (http(base, "/api/lock")[1], tracks(base)))
    check("the other connections still answer", a.call("gate.who")["result"]["holder"] is None)

    # a connection that never said hello is still a client of the gate
    n = wire()
    check("without hello a connection may still acquire: named as an unnamed client", n.call("gate.acquire").get("result", {}).get("lease_id")
          and http(base, "/api/lock")[1]["holder"] == "unnamed client")
    n.call("gate.release")

    # a gate port in use stops a second nxt-web at start, before it touches the brick
    second = subprocess.run([NXT_WEB, "--fake", "--port", str(free_port()), "--gate-port", str(GATE_PORT), "--config", str(tmp / "config2.json")],
                            capture_output=True, text=True, timeout=30, env=dict(os.environ, NXT_LAB_DATA=str(tmp)))
    check("a gate port already in use stops nxt-web at start, saying which option", second.returncode == 2
          and "gate socket cannot listen" in second.stderr and "--gate-port" in second.stderr, (second.returncode, second.stderr[-200:]))
finally:
    for w in wires:
        try:
            w.close()
        except OSError:
            pass
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()

print(f"\n{'FAIL' if failures else 'PASS'} test_gate_socket: {len(failures)} failed")
sys.exit(1 if failures else 0)
