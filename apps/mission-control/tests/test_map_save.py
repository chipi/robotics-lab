"""Save a run's live map (RFC-0040 step S6): `POST /sites/{s}/maps/save {run, name?, parent?, default?}` over a real socket. The run's map is read
through the Observatory's API (ADR-0038 rule 4: `state`, then `frames` for the last tick), here a stand-in server that answers those two routes
in the shape the Observatory documents; the real one is the acceptance's (tests/sim_savemap.py). Each refusal, the anchor rule at its places, the
conversion's round trip and that nothing is kept when a call is refused.
Run: cd apps/mission-control && uv run python tests/test_map_save.py"""

import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common import Clock, check, finish, installation_file, make_mc, robot_file

from mission_control.api import serve
from runfile import gridfile

tmp = Path(tempfile.mkdtemp(prefix="map-save-"))

# --- a stand-in Observatory: the two routes the save reads, per run key ------------------------------------------
OBS: dict = {}       # run key -> {"state": (status, body), "frames": (status, body)}
ASKED: list = []     # (path, query) of every call, in order
GRID = {"res": 0.05, "origin": [-0.1, -0.05], "w": 4, "h": 3, "cells": "#...#.?..#.?"}
LATER = {"res": 0.05, "origin": [-0.1, -0.05], "w": 4, "h": 3, "cells": "#.#.#.?.#.#."}


def answer(world_index=2, t=12.5, grid=GRID, status="ended", **run):
    return {"": (200, {"id": "mc-1", "status": status, **run}), "state": (200, {"run": "mc-1", "t": t, "tick": 7, "world_index": world_index}),
            "frames": (200, {"t": [t], "i0": 7, "ticks": 8, "world_at": [world_index],
                             "worlds": {str(world_index): {"t": t, "grid": grid, "obstacles": [], "drops": []}} if world_index >= 0 else {}})}


class Obs(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        ASKED.append((u.path, parse_qs(u.query)))
        rest = u.path.removeprefix("/api/v1/runs/")
        key, what = next(((rest[:-len(w) - 1], w) for w in ("state", "frames") if rest.endswith("/" + w)), (rest, ""))
        entry = OBS.get(key)
        status, body = entry[what] if entry and what in entry else (404, {"error": f"no run {key}"})
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


obs = ThreadingHTTPServer(("127.0.0.1", 0), Obs)
threading.Thread(target=obs.serve_forever, daemon=True).start()
OBS_URL = f"http://127.0.0.1:{obs.server_address[1]}"
os.environ["ROBOTICS_LAB_INSTALLATION"] = str(installation_file(tmp / "installation.json", observatory=OBS_URL))

clock = Clock()
no_map = robot_file("fake-nomap")
del no_map["capabilities"]["map"]
mc = make_mc(clock, robot_file(), no_map, state_dir=tmp / "state")
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def code(resp):
    return resp[0], resp[1].get("error", {}).get("code")


def add_run(state="reached", site="flat", robot="fake-1", key="duck/apartment/mc-1", **conditions):
    rid = mc.store.execute("INSERT INTO goal_runs (goal, robot, site_id, target, state, guardrails, conditions, created_at, run_key)"
                           " VALUES ('{}', ?, ?, 'sim', ?, '[]', ?, 1.0, ?)", (robot, site, state, json.dumps(conditions), key))
    return rid


def maps(site="flat"):
    return call("GET", f"/sites/{site}/maps?retired=1")[1]["maps"]


def folders():
    d = tmp / "state" / "site-maps"
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


call("POST", "/sites", {"name": "Flat", "kind": "apartment"})
call("POST", "/sites", {"name": "Annex", "kind": "garage"})
OBS["duck/apartment/mc-1"] = answer()

# --- a placed run: the grid, in the site frame ----------------------------------------------------------------------
placed = add_run(start_pose={"x": 0.0, "y": 0.0, "yaw": 0.0}, map_mode="live")
st, b = call("POST", "/sites/flat/maps/save", {"run": placed})
m = b.get("map", {})
check("POST /sites/{s}/maps/save: 201 and the map, a live one in the site frame, named for the robot and the run",
      st == 201 and b["ok"] and m["source"] == "live" and m["frame"] == "site" and m["name"] == f"fake-1 run {placed}" and m["site"] == "flat", (st, b))
check("... the grid as the Observatory gave it (its `res`, `w`, `h`, `origin`), as the core's map: the cell, the size, the origin",
      (m["resolution_m"], m["width"], m["height"], m["origin"]) == (0.05, 4, 3, [-0.1, -0.05]), m)
check("... the run was placed with a start pose, so the grid is in the site frame already: the anchor is the identity, by identity",
      m["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}, m["anchor"])
check("... no parent, not the default", m["parent"] is None and m["default"] is False)
check("... the provenance: the goal run, its key, the robot, its start pose and the Observatory's map it was read from",
      m["provenance"] == {"goal_run": placed, "run_key": "duck/apartment/mc-1", "robot": "fake-1", "start_pose": {"x": 0.0, "y": 0.0, "yaw": 0.0},
                          "from": {"t": 12.5, "world": 2}, "observatory": OBS_URL, "mapper": None}, m["provenance"])
check("the Observatory was asked for the run (is it over?), its state, then the frames of its last tick, by the run's key, and nothing else",
      [(p, q) for p, q in ASKED] == [("/api/v1/runs/duck/apartment/mc-1", {}), ("/api/v1/runs/duck/apartment/mc-1/state", {}),
                                    ("/api/v1/runs/duck/apartment/mc-1/frames", {"from": ["12.5"], "to": ["12.5"]})], ASKED)
st, files = call("GET", "/sites/flat/maps/" + m["id"])
g = gridfile.read(tmp / "state" / "site-maps" / m["sha256"] / "map.yaml", sha256=m["sha256"])
check("the stored pair reads back as the grid the run had (cells, lowest row first), at its cell and origin",
      (g.cells, g.width, g.height, g.resolution_m, g.origin) == (GRID["cells"], 4, 3, 0.05, (-0.1, -0.05)) and files["map"] == m)
check("the site counts it; it is not the default (Q6)", call("GET", "/sites/flat")[1]["site"]["maps"] == 1 and call("GET", "/sites/flat")[1]["site"]["default_map"] is None)

# --- the run is read as it is at its end: the last tick's map --------------------------------------------------------
OBS["duck/apartment/mc-2"] = answer(world_index=5, t=40.0, grid=LATER)
second = add_run(key="duck/apartment/mc-2", start_pose={"x": 1.0, "y": 2.0, "yaw": 0.5})
st, b = call("POST", "/sites/flat/maps/save", {"run": second, "name": "Revisit", "parent": m["id"]})
check("a body with a name and a parent: the name is kept, the parent is that map, the run's own grid is the one read",
      st == 201 and b["map"]["name"] == "Revisit" and b["map"]["parent"] == m["id"] and b["map"]["provenance"]["from"] == {"t": 40.0, "world": 5}
      and b["map"]["sha256"] != m["sha256"], b)
check("... saved at the start pose the run had, still the identity: the grid is in the frame the start pose is given in", b["map"]["anchor"]["by"] == "identity")
st, b2 = call("POST", "/sites/flat/maps/save", {"run": add_run(key="duck/apartment/mc-2", start_pose={"x": 0.0, "y": 0.0, "yaw": 0.0}), "name": "Same grid"})
check("a second run whose last grid is the same is the same pair: one folder, two records", st == 201 and b2["map"]["sha256"] == b["map"]["sha256"] and folders().count(b["map"]["sha256"]) == 1, folders())
check("a retired parent is still a parent (the record is there)", call("DELETE", "/sites/flat/maps/" + m["id"])[0] == 200
      and call("POST", "/sites/flat/maps/save", {"run": add_run(key="duck/apartment/mc-2", start_pose={"x": 0, "y": 0, "yaw": 0}), "name": "Third", "parent": m["id"]})[0] == 201)

# --- no start pose: the robot's own frame; the anchor rule -------------------------------------------------------------
OBS["duck/apartment/mc-3"] = answer(grid={**GRID, "cells": "#.......#..."})
own = add_run(key="duck/apartment/mc-3")
before = (len(maps()), folders())
st, b = call("POST", "/sites/flat/maps/save", {"run": own, "name": "Own default", "default": True})
check("must fail: a run with no start pose saved as the default: 422 map_not_placed, and nothing is kept", code((st, b)) == (422, "map_not_placed") and before == (len(maps()), folders()), b)
st, b = call("POST", "/sites/flat/maps/save", {"run": own, "name": "Own frame"})
own_map = b.get("map", {})
check("a run with no start pose is saved: its anchor has no `by` (the grid is in the robot's own frame, the site's place for it is not known)",
      st == 201 and own_map["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": None} and own_map["provenance"]["start_pose"] is None, b)
st, b = call("PUT", f"/sites/flat/maps/{own_map['id']}", {"default": True})
check("must fail: PUT default on it: 422 map_not_placed", code((st, b)) == (422, "map_not_placed") and call("GET", "/sites/flat")[1]["site"]["default_map"] is None, b)
st, b = call("PUT", f"/sites/flat/maps/{own_map['id']}", {"anchor": {"x": 0.5, "y": 0.0, "yaw": 0.0}, "default": True})
check("placed by hand (the anchor, by hand) it becomes the default, in the same call", st == 200 and b["map"]["anchor"]["by"] == "hand" and b["map"]["default"], b)
st, b = call("POST", "/sites/flat/maps/save", {"run": add_run(key="duck/apartment/mc-2", start_pose={"x": 0, "y": 0, "yaw": 0}), "name": "Placed default", "default": True})
check("a placed run saved with default: true takes the default in the same call",
      st == 201 and b["map"]["default"] and call("GET", "/sites/flat")[1]["site"]["default_map"] == b["map"]["id"], b)

OBS["duck/apartment/mc-stopped"] = answer(status="stopped")
st, b = call("POST", "/sites/flat/maps/save", {"run": add_run(key="duck/apartment/mc-stopped", start_pose={"x": 0, "y": 0, "yaw": 0}), "name": "Stopped run"})
check("a run the Observatory reads as stopped (cancelled, repaired) is saved: its map is what the run had", st == 201 and b["map"]["name"] == "Stopped run", (st, b))

# --- refusals: each before anything is kept --------------------------------------------------------------------------------
OBS["duck/apartment/mc-empty"] = answer(world_index=-1)
OBS["duck/apartment/mc-unknown"] = answer(grid={**GRID, "cells": "?" * 12})
OBS["duck/apartment/mc-live"] = answer(status="live")
OBS["duck/apartment/mc-broken-run"] = answer(status="broken")
OBS["duck/apartment/mc-other"] = answer(goal_run={"id": 424242})
OBS["duck/apartment/mc-nostateworld"] = {"": (200, {"status": "ended"}), "state": (200, {"t": 1.0, "tick": None}), "frames": (200, {})}
OBS["duck/apartment/mc-noticks"] = {"": (200, {"status": "ended"}), "state": (409, {"error": "the run has no ticks yet"}), "frames": (200, {"t": [], "worlds": {}})}
OBS["duck/apartment/mc-broken"] = {"": (200, {"status": "ended"}), "state": (200, {"t": 1.0, "world_index": 0}), "frames": (200, {"worlds": {"0": {"grid": {"res": 0.05}}}})}
OBS["duck/apartment/mc-nograd"] = {"": (200, {"status": "ended"}), "state": (200, {"t": 1.0, "world_index": 0}), "frames": (200, {"t": [1.0], "worlds": {}})}
shared = add_run(key="duck/apartment/mc-1", state="reached", start_pose={"x": 0, "y": 0, "yaw": 0})
cases = [
    ("a run that is not there", {"run": 99999}, 404, "not_found"),
    ("no run", {}, 422, "bad_run"),
    ("a run that is not a whole number", {"run": "1"}, 422, "bad_run"),
    ("a run that is a boolean", {"run": True}, 422, "bad_run"),
    ("a field it does not take", {"run": shared, "site": "flat"}, 422, "invalid"),
    ("a parent that is not a string", {"run": shared, "parent": 3}, 422, "invalid"),
    ("a parent that is not a map of the site", {"run": shared, "parent": "nope"}, 404, "not_found"),
    ("a default that is not a boolean", {"run": shared, "default": "yes"}, 422, "invalid"),
    ("a name that is not text", {"run": shared, "name": 4}, 422, "invalid"),
    ("a run of another site", {"run": add_run(site="annex"), "name": "X"}, 422, "bad_run"),
    ("a run of no site", {"run": add_run(site=None), "name": "X"}, 422, "bad_run"),
    ("a run that is queued", {"run": add_run(state="queued"), "name": "X"}, 409, "run_not_finished"),
    ("a run that is running", {"run": add_run(state="running"), "name": "X"}, 409, "run_not_finished"),
    ("a run that never started: no Observatory run", {"run": add_run(state="refused", key=None), "name": "X"}, 409, "no_run_key"),
    ("a run that planned on a map it was given", {"run": add_run(map_mode="prior", map="first-walk", start_pose={"x": 0}), "name": "X"}, 422, "not_a_live_map"),
    ("a run on the simulator's scene as its map", {"run": add_run(map_mode="scene", start_pose={"x": 0}), "name": "X"}, 422, "not_a_live_map"),
    ("a run of a robot with no map of its own", {"run": add_run(robot="fake-nomap"), "name": "X"}, 422, "not_a_live_map"),
    ("a run the Observatory is still reading (live): not final yet", {"run": add_run(key="duck/apartment/mc-live"), "name": "X"}, 409, "run_not_final"),
    ("a run the Observatory reads as broken", {"run": add_run(key="duck/apartment/mc-broken-run"), "name": "X"}, 409, "run_broken"),
    ("a key that is another goal run's in the Observatory", {"run": add_run(key="duck/apartment/mc-other"), "name": "X"}, 502, "observatory_bad_answer"),
    ("a state with no map index (a run with signals and no ticks)", {"run": add_run(key="duck/apartment/mc-nostateworld"), "name": "X"}, 422, "no_live_map"),
    ("a run the Observatory has no record of", {"run": add_run(key="duck/apartment/mc-gone"), "name": "X"}, 409, "run_not_in_observatory"),
    ("a run with no map in force at its last tick", {"run": add_run(key="duck/apartment/mc-empty"), "name": "X"}, 422, "no_live_map"),
    ("a run with no ticks yet", {"run": add_run(key="duck/apartment/mc-noticks"), "name": "X"}, 422, "no_live_map"),
    ("a run whose frames do not hold the map the state names", {"run": add_run(key="duck/apartment/mc-nograd"), "name": "X"}, 502, "observatory_bad_answer"),
    ("a run whose map the Observatory gives broken", {"run": add_run(key="duck/apartment/mc-broken"), "name": "X"}, 502, "observatory_bad_answer"),
    ("a run whose map has no known cell", {"run": add_run(key="duck/apartment/mc-unknown"), "name": "X"}, 422, "no_live_map"),
    ("a name in use", {"run": add_run(key="duck/apartment/mc-1"), "name": "Revisit"}, 409, "name_taken"),
    ("a run saved already", {"run": second, "name": "Once more"}, 409, "already_saved"),
]
for why, body, status, want in cases:
    before = (len(maps()), len(maps("annex")), folders())
    st, b = call("POST", "/sites/flat/maps/save", body)
    check(f"must fail: a save with {why}: {status} {want}, and nothing is kept", (st, b.get("error", {}).get("code")) == (status, want) and before == (len(maps()), len(maps("annex")), folders()), (st, b))
check("an already saved answer names the map", call("POST", "/sites/flat/maps/save", {"run": second})[1]["error"]["map"] == "revisit")
check("a site that is not there: 404", code(call("POST", "/sites/nope/maps/save", {"run": second})) == (404, "not_found"))

# --- the Observatory: where it is, and when it does not answer ---------------------------------------------------------
fresh = add_run(key="duck/apartment/mc-1", start_pose={"x": 0, "y": 0, "yaw": 0})
obs.shutdown()
obs.server_close()
st, b = call("POST", "/sites/flat/maps/save", {"run": fresh, "name": "Unreachable"})
check("an Observatory that does not answer: 502 observatory_unreachable, naming where it was asked", code((st, b)) == (502, "observatory_unreachable") and OBS_URL in b["error"]["message"], b)
os.environ["ROBOTICS_LAB_INSTALLATION"] = str(installation_file(tmp / "none.json"))
st, b = call("POST", "/sites/flat/maps/save", {"run": fresh, "name": "Nowhere"})
check("no Observatory named by the robot or the installation: 409 no_observatory, naming where to say it", code((st, b)) == (409, "no_observatory") and "observatory" in b["error"]["message"], b)

# --- what was kept -----------------------------------------------------------------------------------------------------
check("every map in the list of the site that came from a run says which", all(x["provenance"].get("goal_run") for x in maps()), [x["provenance"] for x in maps()])
server.shutdown()
finish("test_map_save")
