"""RFC-0040 step S6 on the real simulator: a duck explores a site, its run's map is saved through Mission Control's API, and a later goal is planned
on that map as a prior map, in the site frame.

    cd apps/mission-control && uv run python tests/sim_savemap.py [--keep]      # make sim-savemap

NOT in `make test-control`: it resets the simulator (robots/duck/sim/reset_sim.py, ~45 s each time), moves the duck for minutes and needs nobody
else using it (scripts/sim-lock). Everything it writes goes to a folder of its own in the system temp dir.

The processes: the gate (a thread here), lab-nav-server and the real navigator (a subprocess), an Observatory (`observatory serve` on a free port of its
own, over this test's run folder: Mission Control reads the run's map through its API, ADR-0038 rule 4), Mission Control (this process). The site frame is
the simulator's world: the duck's start pose is its true pose, read from the simulator's truth by this test as an operator who knows where they put the
robot would say it, so a start pose at the first run and one at the second, after a reset, are the same frame. The navigator never reads the truth."""

import argparse
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import atexit
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

from common import check, finish, installation_file

from outpost_runner.gate import Proxy
import outpost_host
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import gridfile
from runfile.profile import open_methods
from runfile.profilestore import Store

REPO = Path(__file__).resolve().parents[3]
REAL_DATA = Path("/work/robotics-lab/data")
NAV_PORT = 18061
OBS_PORT = 8791

ap = argparse.ArgumentParser()
ap.add_argument("--keep", action="store_true", help="keep the working folder to read after a failure")
ARGS = ap.parse_args()


def wait_for(cond, timeout, every=0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


tmp = Path(tempfile.mkdtemp(prefix="mc-sim-savemap-"))
if not ARGS.keep:
    atexit.register(shutil.rmtree, tmp, True)
print("working in", tmp, flush=True)
data = tmp / "data"
(data / "scenes" / "apartment").mkdir(parents=True)
shutil.copy(REAL_DATA / "scenes" / "apartment" / "scene.json", data / "scenes" / "apartment" / "scene.json")     # a read of the real folder, a copy
(data / "runs").mkdir()

HOST = outpost_host.load()
proxy = body = None
DUCK_READS = open_methods(REPO / "robots" / "duck" / "profile.json")
STORE = tmp / "inst-state" / "profiles"
Store(STORE).seed("duck", REPO / "robots" / "duck" / "profile.json")
os.environ["ROBOTICS_LAB_INSTALLATION"] = str(installation_file(tmp / "installation.json", {"duck": {"profile": str(STORE / "duck")}}, state=str(tmp / "inst-state")))


def fresh_sim():
    global proxy, body
    if proxy is not None:
        proxy.stop()
    print("resetting the simulator (robots/duck/sim/reset_sim.py) ...", flush=True)
    subprocess.run([str(REPO / "robots" / "duck" / ".venv" / "bin" / "python"), "sim/reset_sim.py"], cwd=REPO / "robots" / "duck", check=True, timeout=400)
    body = outpost_host.truth_reader(HOST)
    proxy = Proxy(tmp / "gate.sock", outpost_host.socket(HOST, "robot"), open_methods=DUCK_READS, log=tmp / "gate.jsonl", lease_s=20.0, takeover_names={"operator-laptop"})
    proxy.start()


fresh_sim()
navlog = open(tmp / "nav-server.log", "w")
nav_proc = subprocess.Popen([sys.executable, "-m", "outpost_runner.navapi", "--listen", f"127.0.0.1:{NAV_PORT}", "--robot-socket", str(tmp / "gate.sock"),
                             "--data", str(data), "--out", str(tmp / "nav"), "--scene", "apartment"], stdout=navlog, stderr=subprocess.STDOUT)
wait_for(lambda: "lab-nav-server" in (tmp / "nav-server.log").read_text(), 30, 0.2)
obslog = open(tmp / "observatory.log", "w")
obs_proc = subprocess.Popen([str(REPO / "apps" / "observatory" / ".venv" / "bin" / "observatory"), "--data", str(data), "serve", "--port", str(OBS_PORT)],
                            stdout=obslog, stderr=subprocess.STDOUT, env={**os.environ, "OBSERVATORY_INDEX": str(tmp / "observatory-index.sqlite")})
OBS = f"http://127.0.0.1:{OBS_PORT}"
wait_for(lambda: "observatory at" in (tmp / "observatory.log").read_text(), 60, 0.2)

FILE = {"id": "duck-sim", "label": "Simulated duck", "robot": "duck", "variant": "sim",
        "adapter": {"type": "duck-sim", "gate_socket": str(tmp / "gate.sock"), "navigator": f"127.0.0.1:{NAV_PORT}", "observatory": OBS}}
mc = MissionControl([RobotConfig(FILE)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def call(method, path, body_=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body_).encode() if body_ is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def obs(path):
    with urllib.request.urlopen(f"{OBS}/api/v1/{path}", timeout=60) as r:
        return json.loads(r.read())


def robot():
    return call("GET", "/robots/duck-sim")[1]["robot"]


def run_of(rid):
    return call("GET", f"/goal-runs/{rid}")[1]["run"]


def finished(rid, timeout):
    return wait_for(lambda: run_of(rid)["state"] not in ("queued", "running") and run_of(rid), timeout)


def start(goal, **extra):
    return call("POST", "/goal-runs", {"goal": goal, "robots": ["duck-sim"], **extra})[1]["run"]


def pose_said():
    x, y, yaw = body.pose()
    return {"x": round(x, 3), "y": round(y, 3), "yaw": round(yaw, 4)}


def safe_goal(g, start_xy, clear_m=0.35, lo=1.2, hi=3.0):
    """A point of the saved map the duck can be sent to, in the map's own frame (= the site's): a free cell with nothing occupied or unknown within a
    clearance, reachable from the cell nearest the start over such cells, between lo and hi metres from the start (the farthest one). The clearance is
    `clear_m`, or the widest below it that gives a goal (the dock is by a wall: a pocket at the wider ones)."""
    w, h, res = g.width, g.height, g.resolution_m
    free = [[g.cells[j * w + i] == "." for i in range(w)] for j in range(h)]
    si0, sj0 = int((start_xy[0] - g.origin[0]) / res), int((start_xy[1] - g.origin[1]) / res)
    said = []
    for r in range(max(1, round(clear_m / res)), 0, -1):
        safe = [[all(0 <= i + di < w and 0 <= j + dj < h and free[j + dj][i + di] for di in range(-r, r + 1) for dj in range(-r, r + 1)) for i in range(w)] for j in range(h)]
        cand = [(math.dist((i, j), (si0, sj0)), i, j) for j in range(max(0, sj0 - 10), min(h, sj0 + 11)) for i in range(max(0, si0 - 10), min(w, si0 + 11)) if safe[j][i]]
        if not cand:
            said.append(f"r={r}: no clear cell by the start")
            continue
        si, sj = min(cand)[1:]
        seen, queue, best = {(si, sj)}, deque([(si, sj)]), None
        while queue:
            i, j = queue.popleft()
            d = math.dist((g.origin[0] + (i + .5) * res, g.origin[1] + (j + .5) * res), start_xy)
            if lo <= d <= hi and (best is None or d > best[0]):
                best = (d, (g.origin[0] + (i + .5) * res, g.origin[1] + (j + .5) * res))
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (i + di, j + dj)
                if 0 <= n[0] < w and 0 <= n[1] < h and n not in seen and safe[n[1]][n[0]]:
                    seen.add(n)
                    queue.append(n)
        if best:
            return best[1], f"{best[0]:.2f} m from the start, clearance {r * res:.2f} m, {len(seen)} cells reachable"
        said.append(f"r={r}: {len(seen)} reachable, none {lo} to {hi} m away")
    return None, "; ".join(said)


def first_world(key):
    """The first map the run recorded, and its first plan, as the Observatory serves them: the frames of the run's first seconds, widened until a tick has a map."""
    t0 = obs(f"runs/{key}")["t0"]
    for span in (2.0, 6.0, 20.0, 60.0):
        f = obs(f"runs/{key}/frames?from={t0}&to={t0 + span}")
        worlds = sorted(f["worlds"].items(), key=lambda kv: int(kv[0]))
        if worlds:
            plans = sorted(f["plans"].items(), key=lambda kv: int(kv[0]))
            return worlds[0][1], (plans[0][1] if plans else None)
    return None, None


try:
    check("the duck is online through the gate", wait_for(lambda: robot()["online"], 60) is not None, robot()["status"])
    call("POST", "/sites", {"name": "Home", "kind": "apartment"})
    call("PUT", "/robots/duck-sim/site", {"site": "home"})

    # --- 1. the duck explores, placed on the site frame ---------------------------------------------------------------------------
    print("\n--- the duck explores the site", flush=True)
    sp0 = pose_said()
    print("   start pose said (the duck's true pose, the site frame = the world):", sp0, flush=True)
    run1 = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 2}}, start_pose=sp0)
    check("the exploring run starts with an Observatory run key and its start pose among its conditions",
          run1["state"] == "running" and (run1["run_key"] or "").startswith("duck/apartment/mc")
          and all(abs(run1["conditions"].get("start_pose", {}).get(k, 9) - sp0[k]) < 1e-6 for k in sp0), run1["conditions"])
    end1 = finished(run1["id"], 600)
    check("the exploration ends by its budget or with no frontier left, with cells explored", end1 and end1["state"] == "done" and end1["result"]["cells_explored"] > 100,
          end1 and (end1["state"], end1["reason"], end1["result"]))
    print("   run 1:", run1["run_key"], (end1 or {}).get("state"), (end1 or {}).get("result"), flush=True)

    # --- 2. save its map through the API ------------------------------------------------------------------------------------------
    print("\n--- save the run's map", flush=True)
    saved, answers = {}, []

    def try_save():
        global saved
        st, b = call("POST", "/sites/home/maps/save", {"run": run1["id"], "name": "First walk"})
        answers.append((st, b.get("error", {}).get("code")))
        if st == 201:
            saved = b["map"]
            return True
        return b["error"]["code"] != "run_not_final" and (print("   save answered", st, b, flush=True) or True)

    wait_for(try_save, 120, 2.0)
    check("POST /sites/home/maps/save: the run's map is a live map of the site, in the site frame, the anchor the identity by identity (the run was placed)",
          saved.get("source") == "live" and saved.get("frame") == "site" and saved.get("anchor") == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}
          and saved.get("provenance", {}).get("goal_run") == run1["id"] and saved["provenance"]["run_key"] == run1["run_key"], saved or answers[-3:])
    if not saved:
        raise SystemExit("no map saved: nothing more to check")
    print("   saved map:", {k: saved[k] for k in ("id", "sha256", "width", "height", "resolution_m", "origin", "anchor", "provenance")}, flush=True)
    check("the provenance names the robot's mapper and the Observatory map it was read from", saved["provenance"]["mapper"] == "mapd" and saved["provenance"]["from"]["world"] >= 0, saved["provenance"])
    stored = mc.sites.map_file("home", saved["id"], "yaml")[0]
    g = gridfile.read(stored, sha256=saved["sha256"])
    last_state = obs(f"runs/{run1['run_key']}/state")
    last = obs(f"runs/{run1['run_key']}/frames?from={last_state['t']}&to={last_state['t']}")["worlds"][str(last_state["world_index"])]["grid"]
    check("the stored pair is the Observatory's last map of the run, cell for cell (cells, size, cell and origin)",
          (g.cells, g.width, g.height, g.resolution_m, list(g.origin)) == (last["cells"], last["w"], last["h"], last["res"], last["origin"]), (g.width, g.height, last["w"], last["h"]))
    known = {c: g.cells.count(c) for c in "#.?"}
    print("   the map's cells:", known, flush=True)
    check("the map is a map of the explored flat: free and occupied cells in numbers", known["."] > 300 and known["#"] > 30, known)
    check("saving it again is refused, naming the map", call("POST", "/sites/home/maps/save", {"run": run1["id"], "name": "Again"})[1].get("error", {}).get("code") == "already_saved")
    check("it is not the default until the operator says so (Q6)", call("GET", "/sites/home")[1]["site"]["default_map"] is None)
    st, b = call("PUT", f"/sites/home/maps/{saved['id']}", {"default": True})
    check("the operator makes it the site's default", st == 200 and b["map"]["default"], (st, b))

    # --- 3. a later goal, planned on it ---------------------------------------------------------------------------------------------
    print("\n--- a later goal on the saved map", flush=True)
    fresh_sim()
    wait_for(lambda: robot()["online"], 60)
    sp1 = pose_said()
    goal_xy, why = safe_goal(g, (sp1["x"], sp1["y"]))
    print("   start pose said:", sp1, "goal:", goal_xy and tuple(round(v, 2) for v in goal_xy), why, flush=True)
    check("a goal can be chosen on the saved map: a free, clear cell reachable from where the duck stands", goal_xy is not None, why)
    if goal_xy is None:
        raise SystemExit("no goal to plan")
    before_log = len((tmp / "nav-server.log").read_text())
    run2 = start({"kind": "point", "params": {"x": round(goal_xy[0], 3), "y": round(goal_xy[1], 3)}}, start_pose=sp1, map_mode="prior")
    check("the run names the site's default map as a prior map: map_mode prior, the saved id among its conditions",
          run2["state"] == "running" and run2["conditions"].get("map_mode") == "prior" and run2["conditions"].get("map") == saved["id"], run2)
    end2 = finished(run2["id"], 240)
    wait_for(lambda: robot()["lock"]["holder"] is None, 20)
    truth = body.pose()
    dist = math.dist(truth[:2], goal_xy)
    print("   run 2:", run2["run_key"], (end2 or {}).get("state"), (end2 or {}).get("reason"), "truth", tuple(round(v, 2) for v in truth), f"{dist:.2f} m from the goal", flush=True)
    check("the goal on the prior map is reached: the run ends reached, and the simulator's truth is within 0.5 m of the goal in the site frame",
          end2 is not None and end2["state"] == "reached" and dist < 0.5, (end2 and (end2["state"], end2["reason"]), dist))
    print("   decisions:", [d["text"] for d in (end2 or {}).get("decisions", [])][:6], flush=True)

    # --- 4. recorded, and read in the Observatory --------------------------------------------------------------------------------------
    print("\n--- the Observatory's read of the second run", flush=True)
    key2 = run2["run_key"]
    rec = wait_for(lambda: obs(f"runs/{key2}") if obs(f"runs/{key2}").get("status") in ("ended", "stopped") else None, 90)
    check("the Observatory has the second run, ended, as the goal run's", rec is not None and (rec.get("goal_run") or {}).get("id") == run2["id"], rec and (rec["status"], rec.get("goal_run")))
    kinds = sorted({e["kind"] for e in obs(f"runs/{key2}/events")})
    print("   the Observatory's event kinds for the run (it does not list `map`: RFC-0040 S2 noted its reader drops the key):", kinds, flush=True)
    ticks = [json.loads(x) for x in (tmp / "nav" / key2.rsplit("/", 1)[-1] / "ticks.jsonl").read_text().splitlines() if x.strip()]
    told = [e for e in ticks if e.get("event") == "map"]
    print("   the navigator's own record (ticks.jsonl), its `map` event:", told, flush=True)
    check("the navigator recorded one `map` event: mode prior, source live, the saved pair's sha256, the identity anchor, the site frame",
          len(told) == 1 and told[0].get("mode") == "prior" and told[0].get("sha256") == saved["sha256"] and told[0].get("source") == "live"
          and told[0].get("anchor") == {"x": 0.0, "y": 0.0, "yaw": 0.0} and told[0].get("frame") == "site", told)
    world, plan = first_world(key2)
    prior_grid = (world or {}).get("grid") or {}
    check("the first map of the run, in the Observatory, is the saved map, cell for cell: the navigator planned on the file, in the site frame",
          prior_grid.get("cells") == g.cells and (prior_grid.get("w"), prior_grid.get("h")) == (g.width, g.height) and abs(prior_grid.get("res", 0) - g.resolution_m) < 1e-9
          and all(abs(a - b) < 1e-6 for a, b in zip(prior_grid.get("origin", (9e9, 9e9)), g.origin)),
          {k: prior_grid.get(k) for k in ("res", "w", "h", "origin")} | {"cells_equal": prior_grid.get("cells") == g.cells})
    first_xy = plan["path"][0] if plan and plan.get("path") else None
    check("the first plan starts at the start pose said and ends at the goal, in the site frame (the run's map frame)",
          first_xy is not None and math.dist(first_xy, (sp1["x"], sp1["y"])) < 0.3 and math.dist(plan["path"][-1], goal_xy) < 0.3,
          plan and (plan["path"][0], plan["path"][-1], sp1, goal_xy))
    print(f"   run 1 {run1['run_key']}  map {saved['id']} sha256 {saved['sha256']}  run 2 {key2}", flush=True)
    print("   nav server log since run 2 began:\n" + (tmp / "nav-server.log").read_text()[before_log:][-1200:], flush=True)

finally:
    srv.shutdown()
    srv.server_close()
    mc.close()
    proxy.stop()
    for p in (nav_proc, obs_proc):
        p.terminate()
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            p.kill()
    print("observatory log tail:\n" + (tmp / "observatory.log").read_text()[-800:], flush=True)

finish("sim_savemap")
