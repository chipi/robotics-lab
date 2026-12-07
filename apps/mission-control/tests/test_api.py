"""The HTTP API (RFC-0014 §3.2, apps/mission-control/CONTRACT.md) over a real socket, as curl would use it: the robots, their
lock, drive and STOP, goals and runs, sites, areas and objects, and the server-sent event stream. The
core runs on a fake clock that the test ticks; the last section runs the real thing, with threads and
the real clock, and sets a point goal over HTTP, watches it reach and STOPs it.
Run: cd apps/mission-control && uv run python tests/test_api.py"""

import json
import math
import threading
import time
import urllib.error
import urllib.request

from common import Clock, check, finish, make_mc, robot_file, run_for

from mission_control.api import downsample_map, serve
from mission_control.core import MissionControl
from mission_control.events import EventBus
from mission_control.goals import TERMINAL
from mission_control.robots import RobotConfig

clock = Clock()
blind = robot_file("blind", factsheet={"physicalParameters": {"maximumSpeed": 0.3, "maximumAngularSpeed": 1.0}}, capabilities={"guardrails": ["contact"]})
mc = make_mc(clock, robot_file(), blind)
run_for(mc, clock, 0.2)
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def ticks(seconds, until=None):
    return run_for(mc, clock, seconds, until=until)


def wait_run(run_id, seconds=200):
    ticks(seconds, until=lambda: call("GET", f"/goal-runs/{run_id}")[1]["run"]["state"] in TERMINAL)
    return call("GET", f"/goal-runs/{run_id}")[1]["run"]


# --- errors, routes ---------------------------------------------------------------------------------
st, b = call("GET", "/health")
check("health", st == 200 and b == {"ok": True, "service": "mission-control", "robots": 2}, b)
st, b = call("GET", "/nowhere")
check("an unknown path is {ok: false, error: {code, message}} with a 404", st == 404 and b["ok"] is False and b["error"]["code"] == "no_route")
st, b = call("DELETE", "/robots")
check("a known path with the wrong method is a 405 listing the methods", st == 405 and "GET" in b["error"]["message"], b)
req = urllib.request.Request(BASE + "/goals", data=b"{not json", method="POST")
try:
    urllib.request.urlopen(req, timeout=5)
    check("a body that is not JSON is a 400", False)
except urllib.error.HTTPError as exc:
    check("a body that is not JSON is a 400", exc.code == 400 and json.loads(exc.read())["error"]["code"] == "bad_json")
st, b = call("GET", "/robots/nope")
check("an unknown robot is a 404 with its id", st == 404 and b["error"]["code"] == "not_found" and b["error"]["id"] == "nope", b)

# --- a bad Content-Length is a 400, a stalled client is dropped, a stream is not; a token never reaches the log (review 4.a, 6.a) -----
import contextlib  # noqa: E402
import io  # noqa: E402
import socket  # noqa: E402

PORT = server.server_address[1]


def bare(request: bytes, wait_s: float = 3.0):
    """What the server answers (status line) to these bytes, or the word closed / open when it answers nothing."""
    with socket.create_connection(("127.0.0.1", PORT), timeout=wait_s) as s:
        s.sendall(request)
        try:
            data = s.recv(4096)
        except TimeoutError:
            return "open"
        return data.split(b"\r\n")[0].decode() if data else "closed"


for bad in (b"abc", b"-5", b"1e3"):
    got = bare(b"POST /api/v1/goals HTTP/1.1\r\nHost: x\r\nContent-Length: " + bad + b"\r\n\r\n")
    check(f"Content-Length {bad!r} is a 400, not a 500", "400" in got, got)

from mission_control import api  # noqa: E402

check("the handler has a request timeout, as the Observatory's does (30 s)", api.Handler.timeout == 30.0, api.Handler.timeout)
api.Handler.timeout = 0.5                      # per connection: a test cannot wait 30 s
try:
    got = bare(b"POST /api/v1/goals HTTP/1.1\r\nHost: x\r\nContent-Length: 50\r\n\r\n{\"a\"", wait_s=4.0)
    check("a client that sends half a body and stops is dropped, not waited for", got != "open", got)
    with socket.create_connection(("127.0.0.1", PORT), timeout=2.0) as s:
        s.sendall(b"GET /api/v1/events HTTP/1.1\r\nHost: x\r\n\r\n")
        head = b""
        while b": connected" not in head:
            head += s.recv(4096)
        try:
            more = s.recv(4096)                # silent for longer than the request timeout: the stream is alive, not cut
        except TimeoutError:
            more = None
    check("the event stream outlives the request timeout (its keepalive comes every 15 s)", b"200" in head and more is None, (head[:60], more))
finally:
    api.Handler.timeout = 30.0

real_brief = mc.robot_brief


def boom(rt):
    raise RuntimeError("boom")


mc.robot_brief = boom
err = io.StringIO()
with contextlib.redirect_stderr(err):
    st, b = call("GET", "/robots?token=s3cr3t-value&x=1")
mc.robot_brief = real_brief
check("an unexpected error is a 500 and is logged", st == 500 and "RuntimeError" in err.getvalue(), (st, err.getvalue()))
check("the logged path does not carry the token's value, and keeps the rest", "s3cr3t-value" not in err.getvalue() and "token=" in err.getvalue() and "x=1" in err.getvalue(), err.getvalue())

# --- robots -------------------------------------------------------------------------------------------
st, b = call("GET", "/robots")
check("GET /robots: id, label, kind, online, lock, last-seen age", st == 200 and [r["id"] for r in b["robots"]] == ["fake-1", "blind"]
      and b["robots"][0]["online"] and b["robots"][0]["lock"]["holder"] is None and "last_seen_age_s" in b["robots"][0], b)
st, b = call("GET", "/robots/fake-1")
check("GET /robots/{id}: capabilities and status with the frame named", b["robot"]["capabilities"]["navigator"]["goal_kinds"]
      and b["robot"]["status"]["pose"]["frame"] == "site" and b["robot"]["rates"]["state_hz"] == 2.0)
check("a robot that raised no alarm carries an empty `alarms` with the window", b["robot"]["alarms"] == {"window_s": 60, "worst": None, "joints": {}}, b["robot"]["alarms"])


def alarm(robot, sev, name, joint=None, n=1):
    a = {"n": n, "t": 1.0, "anomaly": name, "source": "robot", "module": "body", "severity": sev, "detector": "d", "summary": name}
    if joint:
        a["values"] = {"joint": joint}
    return mc.bus.emit("anomaly", robot=robot, goal_run=1, watch=None, anomaly=a)


e1 = alarm("fake-1", "minor", "joint_tracking", "hip", 1)
ticks(1.0)
e2 = alarm("fake-1", "major", "joint_overload", "hip", 2)
e3 = alarm("fake-1", "critical", "pose_jump", None, 3)
e4 = alarm("fake-1", "minor", "motor_hot", "knee", 4)
alarm("blind", "major", "joint_overload", "hip", 5)
al = call("GET", "/robots/fake-1")[1]["robot"]["alarms"]
check("the robot's view lists the alarms of the last minute: the worst overall with its time", al["worst"]["anomaly"]["n"] == 3 and al["worst"]["at"] == e3["t"]
      and al["worst"]["goal_run"] == 1 and "watch" in al["worst"], al["worst"])
check("and the worst per joint (a major beats an earlier minor; one that names no joint is in none), another robot's alarm not among them",
      sorted(al["joints"]) == ["hip", "knee"] and al["joints"]["hip"]["anomaly"]["n"] == 2 and al["joints"]["hip"]["at"] == e2["t"]
      and al["joints"]["knee"]["anomaly"]["severity"] == "minor", al["joints"])
check("the same through GET /robots, which carries no alarms (the brief)", "alarms" not in call("GET", "/robots")[1]["robots"][0])
ticks(59.5)
al = call("GET", "/robots/fake-1")[1]["robot"]["alarms"]
check("an alarm older than the window is dropped: the minor one from 60.5 s ago is gone, the others stay", e1["t"] < clock() - 60 < e2["t"] and al["joints"]["hip"]["anomaly"]["n"] == 2
      and al["worst"]["anomaly"]["n"] == 3, (al, clock()))
ticks(1.0)
check("and when all are older, the view is empty again", call("GET", "/robots/fake-1")[1]["robot"]["alarms"] == {"window_s": 60, "worst": None, "joints": {}})
st, b = call("GET", "/robots/fake-1/map")
check("GET /robots/{id}/map: a robot that has one", st == 200 and b["map"]["kind"] == "occupancy_grid" and b["map"]["frame"] == "site")
st, b = call("GET", "/robots/blind/map")
check("a robot with no map answers 404 no_map", st == 404 and b["error"]["code"] == "no_map")
full_map = call("GET", "/robots/fake-1/map")[1]["map"]
check("max_cells larger than the grid changes nothing: no `downsampled`", call("GET", "/robots/fake-1/map?max_cells=100000")[1]["map"] == full_map and "downsampled" not in full_map)
st, b = call("GET", "/robots/fake-1/map?max_cells=50")
cm = b["map"]
check("max_cells under the grid's cells: a coarser grid by an integer factor, resolution, width, height and `downsampled` adjusted",
      st == 200 and cm.get("downsampled") == 2 and cm["resolution_m"] == full_map["resolution_m"] * 2 and (cm["width"], cm["height"]) == (8, 6)
      and len(cm["data"]) == 48 and cm["origin"] == full_map["origin"] and cm["frame"] == "site" and cm["kind"] == "occupancy_grid", (cm["width"], cm["height"], cm.get("downsampled")))
check("... the coarse cell is the max over its block: any occupied beats free beats unknown",
      all(cm["data"][j * 8 + i] == max((full_map["data"][(2 * j + dj) * 16 + 2 * i + di] for dj in (0, 1) for di in (0, 1)), default=-1)
          for j in range(6) for i in range(8)))
check("... and the page's own call (no max_cells) is still the full grid", call("GET", "/robots/fake-1/map")[1]["map"] == full_map)
check("a max_cells that is not a whole number above 0 is 422 invalid", all(call("GET", f"/robots/fake-1/map?max_cells={v}")[0] == 422 for v in ("0", "-5", "abc", "2.5")))
grid = {"kind": "occupancy_grid", "resolution_m": 0.5, "origin": [1.0, 2.0], "width": 5, "height": 3, "frame": "site", "version": 7,
        "data": [-1, -1, 0, 0, 100,
                 -1, -1, 0, 0, -1,
                 0, -1, -1, -1, -1]}
coarse = downsample_map(grid, 6)
check("downsample_map: 5x3 under 6 cells is k=2, a 3x2 grid, edge blocks of the cells that exist",
      coarse.get("downsampled") == 2 and (coarse["width"], coarse["height"], coarse["resolution_m"]) == (3, 2, 1.0)
      and coarse["data"] == [-1, 0, 100, 0, -1, -1] and coarse["origin"] == [1.0, 2.0] and coarse["version"] == 7, coarse)
check("... the input is not changed, and a grid within the budget is returned as it is", grid["width"] == 5 and downsample_map(grid, 15) is grid)
ragged = [(w, h, m, downsample_map({**grid, "width": w, "height": h, "data": [0] * (w * h)}, m)) for w, h, m in ((7, 7, 10), (9, 2, 5), (100, 1, 3), (3, 3, 1))]
check("... the budget is met even when the first factor leaves a ragged edge over it", all(g["width"] * g["height"] <= m and g["width"] == math.ceil(w / g["downsampled"]) for w, h, m, g in ragged), [(g["width"], g["height"]) for *_, g in ragged])
st, b = call("GET", "/robots/fake-1/sighting")
check("GET /robots/{id}/sighting: a robot with a recogniser", st == 200 and "hfov_deg" in b["sighting"])
check("a robot with none answers 404 no_recogniser", call("GET", "/robots/blind/sighting")[1]["error"]["code"] == "no_recogniser")

# lock, drive, STOP
st, b = call("POST", "/robots/fake-1/lock", {"client": "curl"})
sess = b["lock"]["session"]
check("POST lock: a session and a lease", st == 200 and len(sess) == 16 and b["lock"]["lease_id"] == 1, b)
st, b = call("POST", "/robots/fake-1/lock", {"client": "other"})
check("a second client: 409 held, who and since in the error", st == 409 and b["error"]["code"] == "held" and b["error"]["holder"] == "curl" and "since" in b["error"], b)
st, b = call("GET", "/robots/fake-1")
check("the robot's lock field says who holds it", b["robot"]["lock"]["holder"] == "curl")
st, b = call("POST", "/robots/fake-1/drive", {"vx": 0.3, "vyaw": 0.0, "session": sess})
check("drive with the session", st == 200 and b["drive"]["ok"])
ticks(0.6)
check("and the robot moved", call("GET", "/robots/fake-1")[1]["robot"]["status"]["pose"]["x"] > 0.02)
st, b = call("POST", "/robots/fake-1/drive", {"vx": 0.0, "vyaw": 0.5, "session": sess})
check("a robot with no profile has no stand-turn floor: a slow turn on the spot is driven (E5)", st == 200 and b["drive"]["ok"], b)
st, b = call("POST", "/robots/fake-1/drive", {"vx": 0.3})
check("drive with no session is refused: no lease, no motion", st == 409 and b["error"]["code"] == "no_lease")
st, b = call("POST", "/robots/fake-1/drive", {"vx": "fast", "session": sess})
check("a drive that is not a number is a 422", st == 422)
check("renew", call("POST", "/robots/fake-1/lock/renew", {"session": sess})[0] == 200)
st, b = call("POST", "/robots/fake-1/lock/takeover", {"client": "curl2"})
check("takeover needs a name on the robot's list: 403", st == 403 and b["error"]["code"] == "not_allowed")
st, b = call("POST", "/robots/fake-1/stop", {"client": "page"}, {"X-Client": "ignored"})
check("POST stop: accepted with no lock, confirmed", st == 200 and b["stop"] == {"robot": "fake-1", "confirmed": True, "online": True}, b)
st, b = call("POST", "/robots/fake-1/drive", {"vx": 0.3, "session": sess})
check("a STOP latches: the holder's next drive is 409 lease_ended, naming the stopper", st == 409 and b["error"]["code"] == "lease_ended"
      and "stopped_by page" in b["error"]["message"], b)
st, b = call("POST", "/robots/fake-1/lock/takeover", {"client": "operator-laptop"})
check("takeover from a listed name", st == 200 and b["lock"]["session"])
check("DELETE lock releases it", call("DELETE", "/robots/fake-1/lock", {"session": b["lock"]["session"]})[0] == 200
      and call("GET", "/robots/fake-1")[1]["robot"]["lock"]["holder"] is None)
st, b = call("POST", "/stop", None, {"X-Client": "big-red-button"})
check("POST /stop: every robot, each reported", st == 200 and [r["robot"] for r in b["stop"]["robots"]] == ["fake-1", "blind"]
      and b["stop"]["all_confirmed"] is True, b)
mc.robots["blind"].adapter.robot.set_offline(True)
ticks(3.0)
st, b = call("GET", "/robots")
check("an offline robot says so", [r["online"] for r in b["robots"]] == [True, False])
st, b = call("POST", "/robots/blind/drive", {"vx": 0.1, "session": "x"})
check("a drive to an offline robot is a 503, never queued", st == 503 and b["error"]["code"] == "robot_offline")
st, b = call("POST", "/stop")
check("STOP-all still goes: the offline robot's STOP is accepted but not confirmed", st == 200 and b["stop"]["all_confirmed"] is False
      and {r["robot"]: r["confirmed"] for r in b["stop"]["robots"]} == {"fake-1": True, "blind": False}, b)
mc.robots["blind"].adapter.robot.set_offline(False)
ticks(1.0)

# --- RFC-0032 phase 1: facts, actions and who drives, read only ---------------------------------------
st, b = call("GET", "/robots/fake-1/facts")
check("GET /robots/{id}/facts: what the robot is and runs, with when it was read",
      st == 200 and b["facts"]["identity"]["model"] == "fake" and b["facts"]["software"][0]["running"] == "1.0.0" and b["facts"]["interface"] == {"model_api": 1}
      and b["facts"]["read_at"] > 0, b)
at0 = b["facts"]["read_at"]
ticks(10.0)
check("without refresh it is the older reading", call("GET", "/robots/fake-1/facts")[1]["facts"]["read_at"] == at0)
check("refresh=1 reads again, with no lease and no session", call("GET", "/robots/fake-1/facts?refresh=1")[1]["facts"]["read_at"] > at0)
st, b = call("GET", "/robots/fake-1/actions")
check("GET /robots/{id}/actions: the catalogue, each action in one shape (VDA's names, ours beside them)",
      st == 200 and b["robot"] == "fake-1" and b["error"] is None and [a["actionType"] for a in b["actions"]] == ["wave"]
      and {"actionType", "kind", "blockingTypes", "irreversible", "duration_s", "params", "source"} <= set(b["actions"][0])
      and b["actions"][0]["kind"] == "motion" and b["actions"][0]["irreversible"] is False and b["actions"][0]["source"] == "robot", b)
check("there is no route that runs one: POST /robots/{id}/actions/wave is a 404 and nothing moved",
      call("POST", "/robots/fake-1/actions/wave", {})[0] == 404 and call("POST", "/robots/fake-1/actions", {})[0] in (404, 405))
mc.robots["fake-1"].adapter.robot.calls.clear()
call("GET", "/robots/fake-1/facts?refresh=1")
call("GET", "/robots/fake-1/actions?refresh=1")
check("reading takes no lease and sends the robot nothing", not mc.robots["fake-1"].adapter.robot.calls and call("GET", "/robots/fake-1")[1]["robot"]["lock"]["holder"] is None)


class Bare:
    """An adapter of a robot that has neither facts nor actions."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        if name in ("facts", "actions"):
            raise AttributeError(name)
        return getattr(self._inner, name)


mc.robots["blind"].adapter = Bare(mc.robots["blind"].adapter)
st, b = call("GET", "/robots/blind/facts")
st2, b2 = call("GET", "/robots/blind/actions")
check("a robot that has neither: 404 no_facts and no_actions, each with the reason", st == 404 and b["error"]["code"] == "no_facts" and "reads none" in b["error"]["message"]
      and st2 == 404 and b2["error"]["code"] == "no_actions" and "names none" in b2["error"]["message"], (b, b2))
check("an unknown robot is the usual 404", call("GET", "/robots/nope/facts")[1]["error"]["code"] == "not_found" and call("GET", "/robots/nope/actions")[0] == 404)
mc.robots["fake-1"].adapter.facts = lambda: (_ for _ in ()).throw(ConnectionError("robotd does not answer"))
st, b = call("GET", "/robots/fake-1/facts?refresh=1")
check("a failed read is a 503 facts_unavailable naming why and when the older facts were read", st == 503 and b["error"]["code"] == "facts_unavailable"
      and "robotd does not answer" in b["error"]["message"] and b["error"]["read_at"] is not None, b)
del mc.robots["fake-1"].adapter.facts
mc.robots["fake-1"].adapter.robot.control = {"source": "pad", "autonomous": True}
ticks(1.0)
d = call("GET", "/robots/fake-1")[1]["robot"]["driven_by"]
check("driven_by is in the robot's view: the source, not ours, autonomy on, and the gate's notice",
      d["source"] == "pad" and d["ours"] is False and d["autonomous"] is True and d["notice"]["signal"] == "autonomous", d)
check("... and in the list, for the robot's card", [r["driven_by"] for r in call("GET", "/robots")[1]["robots"] if r["id"] == "fake-1"][0]["ours"] is False)
mc.robots["fake-1"].adapter.robot.control = None
ticks(1.0)

# --- goals and runs ---------------------------------------------------------------------------------
st, b = call("POST", "/goals", {"name": "to the door", "folder": "tests", "kind": "point", "params": {"x": 1.0, "y": 0.0}})
gid = b["goal"]["id"]
check("POST /goals: 201 and the goal with its defaults", st == 201 and b["goal"]["done_when"] == {"within_m": 0.25, "within_s": 60.0} and b["goal"]["folder"] == "tests", b)
check("a goal of an unknown kind is a 422 unknown_kind", call("POST", "/goals", {"name": "x", "kind": "fetch"})[1]["error"]["code"] == "unknown_kind")
check("GET /goals?folder=", [g["id"] for g in call("GET", "/goals?folder=tests")[1]["goals"]] == [gid] and call("GET", "/goals?folder=nothing")[1]["goals"] == [])
st, b = call("GET", f"/goals/{gid}")
got = b["goal"]
st, b = call("PUT", f"/goals/{gid}", {**got, "must_not": ["contact"]})
check("a goal as GET returns it can go back in a PUT", st == 200 and b["goal"]["must_not"] == [{"name": "contact"}], b)
check("a goal id that is not a number is a 404", call("GET", "/goals/abc")[0] == 404)
st, b = call("POST", f"/goals/{gid}/runs", {"robots": ["fake-1"]})
rid = b["run"]["id"]
check("POST /goals/{id}/runs: 201, a running goal run linked to the goal", st == 201 and b["run"]["state"] == "running" and b["run"]["goal_id"] == gid)
check("a second run on the busy robot is 409 robot_busy", call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 0, "y": 0}}, "robots": ["fake-1"]})[1]["error"]["code"] == "robot_busy")
check("a running goal cannot be retired: 409", call("DELETE", f"/goals/{gid}")[0] == 409)
run = wait_run(rid)
check("GET /goal-runs/{id}: reached, with the merged guardrails and decisions", run["state"] == "reached" and run["as_expected"] is True
      and run["guardrails"] == [{"name": "contact", "from": ["goal"]}] and run["decisions"], run["state"])
st, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 9.0, "y": 0.0}, "expect": "refuse"}, "robots": ["fake-1"]})
check("POST /goal-runs, a goal not in the library: refused, as expected, and saves nothing",
      st == 201 and b["run"]["state"] == "refused" and b["run"]["as_expected"] is True and len(call("GET", "/goals")[1]["goals"]) == 1)
adhoc = b["run"]["id"]
st, b = call("POST", f"/goal-runs/{adhoc}/save", {"name": "off the map", "folder": "tests"})
check("POST /goal-runs/{id}/save puts its goal in the library", st == 201 and b["goal"]["name"] == "off the map" and len(call("GET", "/goals")[1]["goals"]) == 2)
check("GET /goal-runs lists, filtered", [r["id"] for r in call("GET", "/goal-runs?robot=fake-1")[1]["runs"]] == [adhoc, rid]
      and [r["id"] for r in call("GET", "/goal-runs?state=reached")[1]["runs"]] == [rid]
      and [r["id"] for r in call("GET", f"/goal-runs?goal={gid}")[1]["runs"]] == [rid])
st, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 3.5, "y": -2.0}}, "robots": ["fake-1"]})
long_run = b["run"]["id"]
ticks(1.0)
st, b = call("POST", f"/goal-runs/{long_run}/cancel")
check("POST /goal-runs/{id}/cancel: cancelled, robot stopped", st == 200 and b["run"]["state"] == "cancelled")
check("cancelling an ended run is 409", call("POST", f"/goal-runs/{long_run}/cancel")[0] == 409)
all_ids = [r["id"] for r in call("GET", "/goal-runs")[1]["runs"]]
st, b = call("GET", "/goal-runs")
check("GET /goal-runs says whether more exist: not here, three runs under the default 100", st == 200 and len(all_ids) == 3 and b["more"] is False, b.get("more"))
st, b = call("GET", "/goal-runs?limit=2")
check("limit=2: the newest two, and more: true", [r["id"] for r in b["runs"]] == all_ids[:2] and b["more"] is True)
st, b = call("GET", f"/goal-runs?limit=2&before={all_ids[1]}")
check("before=<id>: only runs with a lower id, and more: false when that is the end", [r["id"] for r in b["runs"]] == all_ids[2:] and b["more"] is False)
check("limit=3 on three runs is not `more`", call("GET", "/goal-runs?limit=3")[1]["more"] is False and call("GET", f"/goal-runs?limit=1&before={all_ids[0]}")[1]["more"] is True)
check("before composes with the filters", [r["id"] for r in call("GET", f"/goal-runs?robot=fake-1&before={all_ids[0]}")[1]["runs"]] == all_ids[1:])
check("limit must be 1 to 500 and before a run id: 422 invalid otherwise", all(call("GET", f"/goal-runs?{q}")[0] == 422 for q in ("limit=0", "limit=501", "limit=x", "limit=1.5", "before=x")))
check("limit=500 is allowed", call("GET", "/goal-runs?limit=500")[0] == 200)
n_dec = len(run["decisions"])
st, b = call("GET", f"/goal-runs/{rid}?decisions_since=1")
check("GET /goal-runs/{id}?decisions_since=k: only the decisions after the k-th, and decisions_n counts them all",
      st == 200 and b["run"]["decisions"] == run["decisions"][1:] and b["run"]["decisions_n"] == n_dec and n_dec > 1, (n_dec, len(b["run"]["decisions"])))
st, b = call("GET", f"/goal-runs/{rid}?decisions_since={n_dec}")
check("... decisions_since=decisions_n: none, which is how a poll learns nothing is new", b["run"]["decisions"] == [] and b["run"]["decisions_n"] == n_dec)
check("... decisions_since=0 is all of them with the count: the first call of a poller", call("GET", f"/goal-runs/{rid}?decisions_since=0")[1]["run"]["decisions"] == run["decisions"])
check("... without decisions_since: all of them and no decisions_n, the answer as it was", "decisions_n" not in run and run["decisions"] and call("GET", f"/goal-runs/{rid}")[1]["run"]["decisions"] == run["decisions"])
check("... a decisions_since that is not a whole number from 0 is 422", all(call("GET", f"/goal-runs/{rid}?decisions_since={v}")[0] == 422 for v in ("x", "-1", "1.5")))
check("a team that does not exist is a 404; share: split is 501 not_built (RFC-0014 step 10)",
      call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 0, "y": 0}}, "team": "all"})[0] == 404
      and call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 0, "y": 0}}, "robots": ["fake-1", "blind"], "share": "split"})[1]["error"]["code"] == "not_built")
st, b = call("POST", "/plan", {"text": "make me a sandwich"})
check("POST /plan with nothing to propose and no LLM configured: 200, no goals, saying why (the phrase matcher is always there)", st == 200 and b["plan"]["goals"] == [] and "no LLM planner" in b["plan"]["message"], b)

# --- sites, areas, objects --------------------------------------------------------------------------
st, b = call("POST", "/sites", {"name": "Home", "kind": "apartment"})
check("POST /sites: 201, the site frame named", st == 201 and b["site"]["id"] == "home" and b["site"]["frame"] == "site")
check("POST a second site of any kind", call("POST", "/sites", {"name": "Garden", "kind": "garden"})[0] == 201 and len(call("GET", "/sites")[1]["sites"]) == 2)
check("PUT a site's name", call("PUT", "/sites/garden", {"name": "Back garden"})[1]["site"]["name"] == "Back garden")
check("DELETE retires it", call("DELETE", "/sites/garden")[0] == 200 and [s["id"] for s in call("GET", "/sites")[1]["sites"]] == ["home"])
check("a retired site is a 404", call("GET", "/sites/garden")[0] == 404)
check("PUT /robots/{id}/site", call("PUT", "/robots/fake-1/site", {"site": "home"})[1]["robot"]["site"] == "home")
st, b = call("POST", "/sites/home/areas", {"name": "Kitchen", "type": "kitchen", "outline": [[2.0, 0.5], [3.9, 0.5], [3.9, 2.9], [2.0, 2.9]]})
check("POST areas: the operator draws one", st == 201 and b["area"]["id"] == "kitchen" and b["area"]["frame"] == "site")
st, b = call("POST", "/sites/home/areas", {"name": "Bad", "outline": [[0, 0], [1, 1]]})
check("a bad outline is a 422 bad_outline", st == 422 and b["error"]["code"] == "bad_outline")
check("an area called 'At' does not shadow the point query", call("POST", "/sites/home/areas", {"name": "At", "outline": [[-1, -1], [-2, -1], [-2, -2]]})[1]["area"]["id"] == "at-2")
call("DELETE", "/sites/home/areas/at-2")
st, b = call("GET", "/sites/home/areas/at?x=3&y=1")
check("GET areas/at: which area holds a point of the site frame", st == 200 and b["area"]["id"] == "kitchen" and b["frame"] == "site")
st, b = call("GET", "/sites/home/areas/at?x=-3&y=-1")
check("none defined where there is none", b["area"] is None and b["message"] == "none defined")
check("x and y are needed", call("GET", "/sites/home/areas/at?x=3")[0] == 422)
check("PUT an area: rename and retype", call("PUT", "/sites/home/areas/kitchen", {"name": "Kitchen", "type": "galley"})[1]["area"]["type"] == "galley")
check("GET an area", call("GET", "/sites/home/areas/kitchen")[1]["area"]["name"] == "Kitchen")
st, b = call("POST", "/sites/home/areas/kitchen/split", {"line": [[3.0, 0.0], [3.0, 4.0]], "name": "Pantry"})
check("POST split: the area keeps the left, the new area the right", st == 200 and [a["id"] for a in b["areas"]] == ["kitchen", "pantry"], b)
st, b = call("POST", "/sites/home/areas/kitchen/merge", {"other": "pantry", "name": "Kitchen"})
check("POST merge folds one into the other", st == 200 and b["area"]["id"] == "kitchen" and call("GET", "/sites/home/areas/pantry")[0] == 404)
check("PUT guardrails: a no-go area by name, stored by id", call("PUT", "/sites/home/guardrails", {"guardrails": [{"name": "no_go_area", "area": "Kitchen"}]})[1]["guardrails"]
      == [{"name": "no_go_area", "area": "kitchen"}] and call("GET", "/sites/home/guardrails")[1]["guardrails"][0]["area"] == "kitchen")
check("an area in a guardrail cannot be deleted: 409", call("DELETE", "/sites/home/areas/kitchen")[1]["error"]["code"] == "area_in_use")
call("PUT", "/sites/home/guardrails", {"guardrails": []})

st, b = call("POST", "/goal-runs", {"goal": {"kind": "inventory", "params": {"areas": []}}, "robots": ["fake-1"]})
inv_run = wait_run(b["run"]["id"], 400)
check("an inventory goal over HTTP: done, the objects of the site by area", inv_run["state"] == "done" and [o["kind"] for o in inv_run["result"]["areas"][0]["objects"]] == ["fridge"], inv_run["result"])
st, b = call("GET", "/sites/home/objects")
fridge = next(o for o in b["objects"] if o["kind"] == "fridge")
check("GET /sites/{s}/objects: stable id, kind, area, parts, confidence, frame", fridge["id"] == "obj-1" and fridge["area"] == "kitchen"
      and fridge["parts"] and "confidence" in fridge and b["frame"] == "site", fridge)
st, b = call("POST", f"/sites/home/objects/{fridge['id']}/label", {"label": "the cold box"})
check("POST label names an object", st == 200 and b["object"]["label"] == "the cold box")
check("a second object cannot take the label: 409", call("POST", "/sites/home/objects/obj-2/label", {"label": "THE COLD BOX"})[0] == 409)
st, b = call("GET", "/sites/home/inventory")
check("GET inventory: confirmed objects by area, sightings and confidence", st == 200 and b["inventory"]["areas"][0]["objects"][0]["label"] == "the cold box"
      and len(b["inventory"]["none_defined"]) == 3, b)
check("the named object is an event", any(e["kind"] == "object-named" and e["label"] == "the cold box" for e in mc.bus.since(0, 100000)[0]))
check("no area was created by the run: still one", len(call("GET", "/sites/home/areas")[1]["areas"]) == 1)

# export and import
st, b = call("POST", "/sites/home/export")
bundle = b["bundle"]
check("POST /sites/{s}/export: the site, its areas and its labelled objects as one document", st == 200 and bundle["format"] == "mission-control-site"
      and [a["name"] for a in bundle["areas"]] == ["Kitchen"] and [o["label"] for o in bundle["objects"]] == ["the cold box"], bundle)
call("POST", "/sites", {"name": "Copy", "kind": "flat"})
st, b = call("POST", "/sites/copy/import", {"bundle": bundle})
check("POST /sites/{s}/import: the report says what was made", st == 200 and b["imported"]["areas"]["created"] == ["kitchen"]
      and b["imported"]["objects"]["created"] == ["obj-1"], b)
check("and the copy has them", call("GET", "/sites/copy/objects")[1]["objects"][0]["label"] == "the cold box"
      and call("GET", "/sites/copy/areas/at?x=3&y=1")[1]["area"]["id"] == "kitchen")
check("the bundle itself is accepted as the body too", call("POST", "/sites/copy/import", bundle)[1]["imported"]["areas"]["updated"] == ["kitchen"])
st, b = call("POST", "/sites/copy/import", {"bundle": {"format": "other"}})
check("a file that is not a site file is a 422 bad_bundle", st == 422 and b["error"]["code"] == "bad_bundle")
check("export of a site that is not there is a 404", call("POST", "/sites/nope/export")[0] == 404)

# the page is served by the same server
req = urllib.request.urlopen(BASE.replace("/api/v1", "/"), timeout=5)
html = req.read().decode()
check("GET / is the page", req.status == 200 and req.headers["Content-Type"].startswith("text/html") and "Mission Control" in html and "stop-all" in html)
req = urllib.request.urlopen(BASE.replace("/api/v1", "/web/app.js"), timeout=5)
check("and its script, as JavaScript", req.headers["Content-Type"].startswith("text/javascript") and b"EventSource" in req.read())
check("and its style", urllib.request.urlopen(BASE.replace("/api/v1", "/web/style.css"), timeout=5).headers["Content-Type"].startswith("text/css"))
for bad_path in ("/web/../core.py", "/web/nothing.js", "/web/%2e%2e%2fcore.py", "/web/.hidden"):
    try:
        urllib.request.urlopen(BASE.replace("/api/v1", bad_path), timeout=5)
        check(f"no file outside web/: {bad_path}", False)
    except urllib.error.HTTPError as exc:
        check(f"no file outside web/: {bad_path}", exc.code == 404)


# --- the event stream -------------------------------------------------------------------------------
def read_sse(url, want, out, ready, timeout=15.0):
    """Collect `want` events (kind, data) from an event stream."""
    resp = urllib.request.urlopen(url, timeout=timeout)
    first = resp.readline()
    ready.set()
    event = {}
    for raw in resp:
        line = raw.decode().rstrip("\n")
        if line.startswith(":"):
            continue
        if line == "":
            if event:
                out.append(event)
                event = {}
            if len(out) >= want:
                break
            continue
        key, _, value = line.partition(": ")
        event[key] = value
    resp.close()
    return first


out_all, ready_all = [], threading.Event()
t_all = threading.Thread(target=read_sse, args=(BASE + "/events?since=0", 5, out_all, ready_all))
t_all.start()
t_all.join(10)
check("the stream replays from `since` with a sequence number as the id, the kind as the event",
      len(out_all) == 5 and out_all[0]["id"] == "1" and [int(e["id"]) for e in out_all] == sorted(int(e["id"]) for e in out_all)
      and all(json.loads(e["data"])["seq"] == int(e["id"]) and json.loads(e["data"])["kind"] == e["event"] for e in out_all), out_all[:2])

# live: several clients at once, each with its own filter, while a STOP is sent and a goal runs
streams = {}
for name, query in (("all", ""), ("fake", "&robots=fake-1"), ("slow", "&state_hz=0.5&robots=fake-1"), ("blind", "&robots=blind"), ("run", "&goal_run=999")):
    out, ready = [], threading.Event()
    streams[name] = (out, ready)
now_seq = mc.bus.seq
threads = []
for name, query in (("all", ""), ("fake", "&robots=fake-1"), ("slow", "&state_hz=0.5&robots=fake-1"), ("blind", "&robots=blind"), ("run", "&goal_run=999")):
    out, ready = streams[name]
    t = threading.Thread(target=read_sse, args=(BASE + f"/events?since={now_seq}{query}", 10_000, out, ready, 20.0), daemon=True)
    t.start()
    threads.append(t)
check("five clients connect at once", all(r.wait(5) for _, r in streams.values()))
st, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}}, "robots": ["fake-1"]})
live_run = b["run"]["id"]
ticks(8.0, until=lambda: call("GET", f"/goal-runs/{live_run}")[1]["run"]["state"] in TERMINAL)
t0 = time.monotonic()
st, b = call("POST", "/stop", None, {"X-Client": "page"})
check("a STOP goes through while five streams are open", st == 200 and time.monotonic() - t0 < 2.0, time.monotonic() - t0)
time.sleep(0.5)
kinds = lambda name: [json.loads(e["data"]) for e in streams[name][0]]
check("a client with no filter sees every robot", {e.get("robot") for e in kinds("all")} >= {"fake-1", "blind"})
check("robots=fake-1 sees only that robot", kinds("fake") and all(e["robot"] == "fake-1" for e in kinds("fake")))
check("robots=blind sees only the other", kinds("blind") and all(e["robot"] == "blind" for e in kinds("blind")))
n_fast = sum(1 for e in kinds("fake") if e["kind"] == "state")
n_slow = sum(1 for e in kinds("slow") if e["kind"] == "state")
check("state_hz=0.5 lowers this subscription's state rate below the robot's own 2 Hz", n_fast >= 8 and 1 <= n_slow <= n_fast // 3, (n_fast, n_slow))
check("the goal run's decisions and outcome arrive as events", {"goal-run", "decision", "stop"} <= {e["kind"] for e in kinds("fake")}, {e["kind"] for e in kinds("fake")})
check("goal_run= filters to one run: nothing for run 999", kinds("run") == [])
seqs = [e["seq"] for e in kinds("all")]
check("the sequence is growing", seqs == sorted(seqs) and len(set(seqs)) == len(seqs))
check("a STOP is an event with who sent it", any(e["kind"] == "stop" and e["client"] == "page" for e in kinds("fake")))
st, b = call("GET", "/events?since=abc")
check("a bad subscription is a 422", st == 422)

# --- GET /events/recent: the ring as JSON, for a client that cannot hold a stream ------------------------------------------------------
st, b = call("GET", "/events/recent?since=0&limit=1000")
ring = b["events"]
check("GET /events/recent?since=0: JSON {events, seq, gap}, the ring in order, seq the bus's own", st == 200 and b["ok"] and len(ring) > 5
      and [e["seq"] for e in ring] == sorted({e["seq"] for e in ring}) and b["seq"] == mc.bus.seq and b["gap"] is False, (st, b.get("seq"), b.get("gap")))
st, b = call("GET", "/events/recent?limit=3")
check("without since: the newest `limit`, oldest first", [e["seq"] for e in b["events"]] == [e["seq"] for e in ring][-3:])
mid = ring[len(ring) // 2]["seq"]
check("since=<seq>: only what came after it", [e["seq"] for e in call("GET", f"/events/recent?since={mid}&limit=1000")[1]["events"]] == [e["seq"] for e in ring if e["seq"] > mid])
st, b = call("GET", "/events/recent?since=0&kinds=stop,goal-run&limit=1000")
check("kinds=a,b: those kinds only", b["events"] and {e["kind"] for e in b["events"]} <= {"stop", "goal-run"} and {"stop", "goal-run"} <= {e["kind"] for e in b["events"]}, {e["kind"] for e in b["events"]})
check("the limit counts what passes the filter (a rare kind is not crowded out by state events)", len(call("GET", "/events/recent?since=0&kinds=stop&limit=1")[1]["events"]) == 1)
st, b = call("GET", "/events/recent?since=0&robot=fake-1&limit=1000")
check("robot=<id>: that robot's events only", b["events"] and {e["robot"] for e in b["events"]} == {"fake-1"})
check("since at the head: nothing new, no gap", call("GET", f"/events/recent?since={mc.bus.seq}")[1] == {"ok": True, "events": [], "seq": mc.bus.seq, "gap": False})
st, b = call("GET", f"/events/recent?since={mc.bus.seq + 1000}&limit=2")
check("since ahead of the bus (a restart): gap true, the ring from its start, as the stream does", b["gap"] is True and [e["seq"] for e in b["events"]] == [e["seq"] for e in ring][:2])
check("a bad since or limit is 422 invalid", all(call("GET", f"/events/recent?{q}")[0] == 422 for q in ("since=x", "since=-1", "limit=0", "limit=1001", "limit=x")))
check("the stream is a different route and still a stream: /events/recent is not it", call("DELETE", "/events/recent")[0] == 405)
small = EventBus(size=5)
for i in range(10):
    small.emit("k", robot="r", i=i)
check("EventBus.recent: gap is true when the ring dropped what follows `since`, false when it holds all of it",
      small.recent(since=2)[1] is True and small.recent(since=5)[1] is False and [e["seq"] for e in small.recent(since=5)[0]] == [6, 7, 8, 9, 10] and small.recent()[1] is True)

# --- review findings: STOP takes any body; a bad number or text is a 4xx; a stream resumed across a restart says so --------------------


def raw(request: bytes):
    """(status, parsed JSON body) of what the server answers to these bytes."""
    with socket.create_connection(("127.0.0.1", PORT), timeout=5.0) as s:
        s.sendall(request)
        data = b""
        while chunk := s.recv(65536):
            data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    return int(head.split(b" ")[1]), json.loads(body)


def post_raw(path, body: bytes, length=None, extra=""):
    n = len(body) if length is None else length
    return raw(f"POST /api/v1{path} HTTP/1.1\r\nHost: x\r\nContent-Length: {n}\r\n{extra}\r\n".encode() + body)


def last_stop():
    return [e for e in mc.bus.since(0, 100_000)[0] if e["kind"] == "stop"][-1]


for label, body, length in (("a body that is not JSON", b"{nope", None), ("a JSON array", b"[1]", None), ("a body of bytes that are not UTF-8", b"\xff\xfe", None),
                            ("a Content-Length that is not a number", b"", "abc"), ("a body over the limit", b"", 5_000_000), ("NaN", b'{"client": NaN}', None)):
    for path in ("/robots/fake-1/stop", "/stop"):
        st, b = post_raw(path, body, length, "X-Client: panic-button\r\n")
        check(f"STOP {path} with {label} is accepted", st == 200 and b["ok"], (st, b))
        check(f"... and the stop is the X-Client's", last_stop()["client"] == "panic-button", last_stop())
st, b = post_raw("/robots/fake-1/stop", b'{"client": "page"}')
check("a STOP with a good body still takes the client from it", st == 200 and last_stop()["client"] == "page", (st, last_stop()))

for label, body in (("a null vx", b'{"vx": null}'), ("a null vyaw", b'{"vx": 0.1, "vyaw": null}'), ("a vx of 1e999 (Infinity once parsed)", b'{"vx": 1e999}'),
                    ("a vyaw of -1e999", b'{"vx": 0.1, "vyaw": -1e999}')):
    st, b = post_raw("/robots/fake-1/drive", body)
    check(f"drive with {label} is a 422 invalid", st == 422 and b["error"]["code"] == "invalid", (st, b))
st, b = post_raw("/robots/fake-1/drive", b'{"vx": NaN}')
check("drive with a NaN vx is a 400 bad_json, never a speed", st == 400 and b["error"]["code"] == "bad_json", (st, b))
st, b = post_raw("/goals", b'{"name": Infinity}')
check("NaN or Infinity anywhere in a body is a 400 bad_json (they are not JSON)", st == 400 and b["error"]["code"] == "bad_json", (st, b))
st, b = post_raw("/goals", b"\xff\xfe")
check("a body that is not UTF-8 is a 400 bad_json, not a 500", st == 400 and b["error"]["code"] == "bad_json", (st, b))
st, b = post_raw("/goals", b"[" * 100_000)
check("a body nested past the parser's depth is a 400 bad_json, not a 500", st == 400 and b["error"]["code"] == "bad_json", (st, b))

for bad in (["x"], {"a": 1}, 5):
    st, b = call("PUT", "/robots/fake-1/site", {"site": bad})
    check(f"assigning the site {bad!r} is a 422 invalid", st == 422 and b["error"]["code"] == "invalid", (st, b))
    st, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 1, "y": 0}}, "robots": ["fake-1"], "site": bad})
    check(f"running at the site {bad!r} is a 422 invalid", st == 422 and b["error"]["code"] == "invalid", (st, b))
    st, b = call("POST", "/plan", {"text": "go to the door", "site": bad})
    check(f"planning for the site {bad!r} is a 422 invalid", st == 422 and b["error"]["code"] == "invalid", (st, b))

since_ring = mc.bus.since(0, 100_000)
check("the bus, asked after a seq it never reached (a restart), reports a gap and replays from the start of its ring",
      mc.bus.since(mc.bus.seq + 50)[1] is True and [e["seq"] for e in mc.bus.since(mc.bus.seq + 50, 3)[0]] == [e["seq"] for e in since_ring[0]][:3], mc.bus.since(mc.bus.seq + 50)[1])
out_gap, ready_gap = [], threading.Event()
t_gap = threading.Thread(target=read_sse, args=(BASE + f"/events?since={mc.bus.seq + 1000}", 3, out_gap, ready_gap, 10.0), daemon=True)
t_gap.start()
t_gap.join(10)
check("a stream resumed with a Last-Event-ID above the bus's seq opens with `event: gap`, then replays the ring",
      len(out_gap) == 3 and out_gap[0].get("event") == "gap" and out_gap[1].get("id") == str(since_ring[0][0]["seq"]), out_gap)


st, b = call("POST", "/goals", {"name": "site-check", "folder": "tests", "kind": "point", "params": {"x": 1.0, "y": 0.0}})
for bad in (["x"], {"a": 1}, 5):
    st2, b2 = call("POST", f"/goals/{b['goal']['id']}/runs", {"robots": ["fake-1"], "site": bad})
    check(f"running a saved goal at the site {bad!r} is a 422 invalid", st2 == 422 and b2["error"]["code"] == "invalid", (st2, b2))

fresh = make_mc(Clock(), robot_file("z"))                    # a restarted Mission Control: its bus has emitted nothing
fresh_server = serve(fresh, "127.0.0.1", 0)
threading.Thread(target=fresh_server.serve_forever, daemon=True).start()
out_fresh, ready_fresh = [], threading.Event()
t_fresh = threading.Thread(target=read_sse, args=(f"http://127.0.0.1:{fresh_server.server_address[1]}/api/v1/events?since=700", 2, out_fresh, ready_fresh, 10.0), daemon=True)
t_fresh.start()
ready_fresh.wait(5)
fresh.bus.emit("probe")
t_fresh.join(10)
check("a stream resumed with an id ahead of a restarted bus says gap once, then carries what the bus emits next",
      [e.get("event") for e in out_fresh] == ["gap", "probe"] and out_fresh[1].get("id") == "1", out_fresh)
fresh_server.shutdown()
fresh_server.server_close()
fresh.close()

# --- STOP is never raised to the caller; the session table is one thread at a time ----------------------------------------
from mission_control import robots as robots_mod  # noqa: E402
from robotgate import GateError  # noqa: E402

rt1 = mc.robot("fake-1")
real_handle = rt1.gate.handle
for label, exc in (("a GateError", GateError("not_allowed", "the gate refuses")), ("a RuntimeError", RuntimeError("the gate broke"))):
    def refusing(cid, method, params=None, _exc=exc):
        if method == "robot.stop":
            raise _exc
        return real_handle(cid, method, params)

    rt1.gate.handle = refusing
    try:
        st, b = call("POST", "/robots/fake-1/stop", {"client": "page"})
    finally:
        rt1.gate.handle = real_handle
    check(f"a STOP whose gate raises {label} is accepted, unconfirmed, and says why", st == 200 and b["stop"]["confirmed"] is False
          and type(exc).__name__ in (rt1.link.last_error or ""), (st, b, rt1.link.last_error))
    check("... and the stop event is still emitted", last_stop()["robot"] == "fake-1" and last_stop()["confirmed"] is False, last_stop())


class WatchedSessions(robots_mod.OrderedDict):
    """The session table, with a hook where `_prune` looks for a session to drop."""
    hook = staticmethod(lambda: None)

    def items(self):
        self.hook()
        return super().items()


rt1.sessions = WatchedSessions()
old_max, robots_mod.MAX_SESSIONS = robots_mod.MAX_SESSIONS, 0
seen = {}


def another_thread_acquires():
    def go():
        rt1.acquire("operator-laptop", takeover=True)
        seen["second_done"] = time.monotonic()
    WatchedSessions.hook = staticmethod(lambda: None)       # the second thread's own prune is not watched
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(0.5)
    seen["during_prune"] = th.is_alive()              # held out while the first one prunes: the table is one thread at a time
    seen["thread"] = th


try:
    WatchedSessions.hook = staticmethod(another_thread_acquires)
    rt1.acquire("first")
    seen["thread"].join(5)
finally:
    WatchedSessions.hook = staticmethod(lambda: None)
    robots_mod.MAX_SESSIONS = old_max
check("a second thread's acquire waits while another prunes the session table (no 'mutated during iteration')", seen.get("during_prune") is True, seen)
check("... and then goes through", "second_done" in seen, seen)

server.shutdown()
server.server_close()
for t in threads:
    t.join(3)
check("shutting the server ends the streams", not any(t.is_alive() for t in threads))

# --- the real thing: threads, the real clock, curl-shaped calls --------------------------------------
live = MissionControl([RobotConfig(robot_file("real-fake", rates={"state_hz": 10.0, "map_hz": 1.0, "max_state_hz": 10.0}))], clock=time.monotonic, wall=time.time)
srv = serve(live, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()
live.start()
time.sleep(0.5)
st, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 0.8, "y": 0.4}}, "robots": ["real-fake"]})
rid = b["run"]["id"]
deadline = time.monotonic() + 20
state = "running"
while time.monotonic() < deadline and state not in TERMINAL:
    time.sleep(0.2)
    state = call("GET", f"/goal-runs/{rid}")[1]["run"]["state"]
check("over HTTP with the real clock and a thread per robot: the point goal reaches", state == "reached", state)
st, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": -3.5, "y": -2.5}}, "robots": ["real-fake"]})
rid = b["run"]["id"]
time.sleep(1.0)
t0 = time.monotonic()
st, b = call("POST", "/robots/real-fake/stop")
run = call("GET", f"/goal-runs/{rid}")[1]["run"]
check("STOP over HTTP while it drives: confirmed, and the run is cancelled at once", b["stop"]["confirmed"] is True and run["state"] == "cancelled"
      and time.monotonic() - t0 < 1.0, (run["state"], run["reason"]))
x0 = call("GET", "/robots/real-fake")[1]["robot"]["status"]["pose"]
time.sleep(1.0)
x1 = call("GET", "/robots/real-fake")[1]["robot"]["status"]["pose"]
check("and the robot stays where it stopped", abs(x1["x"] - x0["x"]) < 0.02 and abs(x1["y"] - x0["y"]) < 0.02, (x0, x1))
srv.shutdown()
srv.server_close()
live.close()

finish("test_api")
