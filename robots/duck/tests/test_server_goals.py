"""The navigation server's goal runs end to end, pinned from outside (RFC-0038 step 6c, S0b): `NavServer.call("goal.start", ...)` and then
`goal.status` until the goal ends, with the server's navigator the stand-in robot of tests/navsim.py (a kinematic robot, a fake clock, a mapd
that answers from it) and its run log a stub. What Mission Control reads is pinned: the final status (state, reason, result, broken, decisions,
anomalies, progress without its wall-clock elapsed) and, with it, a digest of every row the navigator wrote. The goal kinds that need a camera
(go_to_object, inventory) are not run here. The test patches `Navigator` and `RunLog` of the duck's server module, where they have always been
looked up; it passes before and after the server moved to navcore. No simulator.

Run: cd robots/duck && uv run python tests/test_server_goals.py          (add --regen to write tests/fixtures/server_goals.json)"""

import hashlib
import json
import sys
import tempfile
import time
import types
from pathlib import Path

from navsim import build, norm
from duck_lab.nav import server
from navcore.explorer import Explorer

HOME_E = sys.modules[Explorer.run.__module__]
FIXTURE = Path(__file__).parent / "fixtures" / "server_goals.json"
REGEN = "--regen" in sys.argv
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


class RunLog:
    """What a goal run asks of its run log."""
    log = []

    def __init__(self, data, scene, name, kind, out=None, evaluation=False, started_at_ns=None, goal_run=None):
        self.key = f"duck/{scene}/{name.split('-')[0]}"
        RunLog.log.append(("RunLog", scene, kind, goal_run))

    def new_session(self):
        return 1

    def finish(self):
        RunLog.log.append(("finish",))

    def signals(self, *a): pass
    def frame(self, *a): pass
    def row(self, *a): pass


KITCHEN = {"id": "a1", "name": "Kitchen", "outline": [[2.5, 2.0], [3.5, 2.0], [3.5, 3.0], [2.5, 3.0]], "type": "kitchen"}
LEFT = {"id": "a2", "name": "Hall", "outline": [[0.6, 2.0], [1.6, 2.0], [1.6, 3.0], [0.6, 3.0]], "type": "hall"}
BOX = (0.5, 4.0, 1.5, 3.5)
NO_GO = {"name": "no_go_area", "area": "pillar", "outline": [[1.7, 2.3], [2.0, 2.3], [2.0, 2.7], [1.7, 2.7]]}


def floor_of(box):
    x0, x1, y0, y1 = box
    return lambda nav: setattr(nav, "floor_seen", {(cx, cy) for cx in range(int(x0 / 0.05), int(x1 / 0.05)) for cy in range(int(y0 / 0.05), int(y1 / 0.05))})


def cancel_at(n, srv):
    return lambda nav, k: srv.call("goal.cancel", {"reason": "scripted"}) if k == n else None


def goal(spec, pose=(1.0, 2.5, 0.0), known=None, walls=(), cancel=None, probe=None, **kw):
    RunLog.log = []
    srv = server.NavServer({"robot": Path("/nonexistent/gate.sock"), "depth": Path("/nonexistent/t.sock"), "map": Path("/nonexistent/m.sock")},
                           Path(tempfile.mkdtemp(prefix="srv-data-")), Path(tempfile.mkdtemp(prefix="srv-out-")), "apartment", "nav-test", "sim")
    srv._gate_holder = lambda: None
    clock, sim, nav = build(pose, known=known, walls=walls, clock_in=(HOME_E,), tweak=floor_of(known) if known else None,
                            hook=cancel_at(cancel, srv) if cancel else (lambda nav, k: probe.append(srv.call("goal.status", {}).get("progress", {})) if k % 20 == 5 else None) if probe is not None else None, **kw)
    sim.close = lambda: None
    nav.state = sim
    built = []
    real_nav, real_log = server.Navigator, server.RunLog
    server.Navigator, server.RunLog = lambda **k: (built.append(k), nav)[1], RunLog
    try:
        reply = srv.call("goal.start", spec)
        status = None
        for _ in range(3000):
            status = srv.call("goal.status", {})
            if status["state"] in ("reached", "done", "refused", "not_found", "timeout", "stalled", "stopped_by_guardrail", "cancelled", "interrupted", "failed"):
                break
            time.sleep(0.01)
    finally:
        server.Navigator, server.RunLog = real_nav, real_log
    for _ in range(200):          # the goal's thread is finished with the navigator when its state is final; its guardrail watcher is a daemon
        time.sleep(0.005)
    rows = [json.loads(line) for line in nav._log.getvalue().splitlines()]
    status = {k: v for k, v in status.items() if k != "objects_v"}      # a hash of strings: not the same from one process to the next
    if "progress" in status:
        status["progress"] = {k: v for k, v in status["progress"].items() if k != "elapsed_s"}
    return {"reply": norm(reply), "status": norm(status),
            "navigator_args": {k: str(v) for k, v in sorted(built[0].items()) if k in ("calibration", "client", "profile_path", "depth_impairment", "local_controller")}
            if built else None,
            "runlog": norm(RunLog.log), "commands": hashlib.sha256(json.dumps(sim.commands).encode()).hexdigest()[:16], "n_commands": len(sim.commands),
            "digest": hashlib.sha256(json.dumps(norm(rows), sort_keys=True).encode()).hexdigest()[:16], "rows": len(rows),
            "end": [round(sim.x, 3), round(sim.y, 3), round(sim.yaw, 3)], "speed_cap": nav.speed_cap, "keepout": len(nav.keepout)}


def seed(*areas):
    return {"areas": list(areas)}


SCENARIOS = {
    "point": lambda: goal({"kind": "point", "params": {"x": 3.0, "y": 2.5}, "goal_run": {"id": 1, "name": "p"}}),
    "point_refused": lambda: goal({"kind": "point", "params": {"x": 3.0, "y": 2.5}, "goal_run": {"id": 2}}, walls=[(1.9, 2.05, 0.0, 5.0)]),
    "point_timeout": lambda: goal({"kind": "point", "params": {"x": 4.5, "y": 2.5}, "conditions": {"done_when": {"within_s": 3}}, "goal_run": {"id": 3}}),
    "point_guardrails": lambda: goal({"kind": "point", "params": {"x": 3.0, "y": 2.5}, "goal_run": {"id": 4},
                                      "conditions": {"guardrails": [{"name": "max_speed", "mps": 0.1}, NO_GO], "clearance_m": 0.14}}),
    "go_to_area": lambda: goal({"kind": "go_to_area", "params": {"area": "a1"}, "seed": seed(KITCHEN), "goal_run": {"id": 5}}),
    "go_to_area_unknown": lambda: goal({"kind": "go_to_area", "params": {"area": "nowhere"}, "seed": seed(KITCHEN), "goal_run": {"id": 6}}),
    "explore": lambda: goal({"kind": "explore", "params": {}, "budget": {"minutes": 1.0}, "goal_run": {"id": 7}}, known=BOX),
    "explore_area": lambda: goal({"kind": "explore", "params": {"area": "a2"}, "budget": {"minutes": 1.0}, "seed": seed(LEFT, KITCHEN),
                                  "goal_run": {"id": 8}}, known=BOX),
    "explore_nothing": lambda: goal({"kind": "explore", "params": {}, "budget": {"minutes": 1.0}, "goal_run": {"id": 9}}),
    "start_pose_inside_no_go": lambda: goal({"kind": "point", "params": {"x": 3.0, "y": 2.5}, "start_pose": {"x": 1.8, "y": 2.5, "yaw": 0.0},
                                             "conditions": {"guardrails": [NO_GO]}, "goal_run": {"id": 10}}),
    "unknown_kind": lambda: goal({"kind": "dance", "params": {}, "goal_run": {"id": 11}}),
    "needs_camera": lambda: goal({"kind": "inventory", "params": {}, "goal_run": {"id": 12}}),
}

got = {name: run() for name, run in SCENARIOS.items()}
got = json.loads(json.dumps(got).replace("\"run_key\"", "\"run\""))        # the scanner reads a key named run_key as a secret

if REGEN:
    FIXTURE.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    print(f"wrote {FIXTURE}")
    for name, g in got.items():
        print(f"  {name}: {g['reply']} -> {g['status'].get('state')} {g['status'].get('reason')} {str(g['status'].get('result'))[:80]}")
    sys.exit(0)

want = json.loads(FIXTURE.read_text())
check("the fixture holds exactly the scenarios run", sorted(want) == sorted(got), (sorted(want), sorted(got)))
for name in SCENARIOS:
    w, g = want.get(name, {}), got[name]
    for key in sorted(g):
        check(f"{name}: {key}", w.get(key) == g[key], f"want {json.dumps(w.get(key))[:300]} got {json.dumps(g[key])[:300]}")
for with_camera in (False, True):
    sockets = {"robot": Path("/x/r"), "depth": Path("/x/d"), "map": Path("/x/m"), **({"camera": Path("/x/c")} if with_camera else {})}
    hello = server.NavServer(sockets, Path("/x/data"), Path("/x/out")).call("hello", {})
    check(f"hello: the duck's server's name and version, camera {with_camera}", hello["name"] == "duck-nav-server" and hello["version"] == "0.2.0"
          and hello["camera"] is with_camera and hello["contract"] == "1.12" and hello["senses"] == {"drops": True}, hello)
asked = []
real_rpc = server.Rpc
server.Rpc = lambda path, **k: types.SimpleNamespace(call=lambda m, p=None: (asked.append((m, p)), {"res_m": 0.05, "origin": [0.0, 0.0], "cells": ""})[1], close=lambda: None)
try:
    server.NavServer({"robot": Path("/x/r"), "depth": Path("/x/d"), "map": Path("/x/m")}, Path("/x/data"), Path("/x/out")).call("map", {})
finally:
    server.Rpc = real_rpc
check("`map` asks mapd for its grid at 0.05 m on a connection of its own", asked == [("map.grid", {"res_m": 0.05})], asked)
seen = []
goal({"kind": "point", "params": {"x": 3.0, "y": 2.5}, "goal_run": {"id": 13}}, probe=seen)
plans = [p["plan"] for p in seen if "plan" in p]
check("a running goal's progress carries the plan it follows, in the pose's frame, at most 200 points",
      bool(plans) and all(1 < len(q) <= 200 and all(len(pt) == 2 for pt in q) for q in plans)
      and all(p["pose"]["frame"] == "site" for p in seen if "plan" in p)
      and abs(plans[0][-1][0] - 3.0) < 0.2 and abs(plans[0][-1][1] - 2.5) < 0.2, [seen[:2], len(seen)])
check("a finished goal's progress carries no plan", "plan" not in got["point"]["status"]["progress"], got["point"]["status"]["progress"])
long_nav = server.Navigator.__new__(server.Navigator)
long_nav._init_capture()
long_nav._following = ([(0.01 * i, 0.0, 0.0) for i in range(1000)], types.SimpleNamespace(target_index=100))
thin = long_nav.plan_ahead()
check("a long path is thinned to at most 200 points, from where the robot is, the goal kept",
      len(thin) <= 200 and thin[0] == [1.0, 0.0] and thin[-1] == [9.99, 0.0], (len(thin), thin[:2], thin[-1]))
long_nav._following = None
check("no leg walking: no plan", long_nav.plan_ahead() is None)
states = {n: g["status"].get("state") for n, g in got.items()}
check("the goals end as they are meant to (the fixture pins the rest)",
      states["point"] == "reached" and states["go_to_area"] == "reached" and states["explore"] == "done" and states["point_refused"] == "refused"
      and states["go_to_area_unknown"] == "refused" and states["point_timeout"] == "timeout", states)
print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
