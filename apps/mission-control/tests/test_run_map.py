"""A run names its map (RFC-0040 section 3.1, acceptance gap N1): `map_mode` (`live`, `scene`, `prior`) and, for `prior`, a stored map of the run's
site by id or the site's default, in the body of a run (`POST /goal-runs`, `POST /goals/{id}/runs`). What the navigator is handed (`map_mode: "scene"`;
`map {path, sha256, source, anchor}` from the stored files), what the run records (`conditions.map_mode`, `conditions.map`), the refusals before a run
exists, the one retire's refusal now reached through a real run (`map_in_use`), and what the Goal panel's Map choice offers (`GET
/robots/{id}/map-choices`). Robots on the fake adapter, a navigator seam that records every goal.start spec, a real socket for the API; the client's
own contract check (a navigator below 1.10 takes no map) and its `senses` against a stub navigator server on a free loopback port.
Run: cd apps/mission-control && uv run python tests/test_run_map.py"""

import atexit
import base64
import json
import shutil
import socketserver
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from common import FAKE_FILE, Clock, check, finish, finish_run, installation_file, run_for

import os

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.duck import DuckNavigatorClient
from mission_control.robots import RobotConfig
from runfile import gridfile, installation

ROOT = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="mc-run-map-"))
atexit.register(shutil.rmtree, tmp, True)
inst = installation_file(tmp / "installation.json", state=str(tmp / "inst-state"),
                         robots={"nxt-shooterbot": {"registration": str(ROOT / "robots" / "nxt-shooterbot" / "registration.json"), "variant": "sim"}})
os.environ[installation.ENV] = str(inst)
clock = Clock()
mc = MissionControl([RobotConfig({"id": "duck-sim", "robot": "duck", "adapter": {"type": "fake"}}),
                     RobotConfig({"id": "duck-real", "robot": "duck", "adapter": {"type": "fake", "allow_real_runs": True}}),
                     RobotConfig({"id": "nxt-sim", "robot": "nxt-shooterbot", "adapter": {"type": "fake"}}), RobotConfig(FAKE_FILE)],
                    state_dir=tmp / "state", clock=clock, wall=clock)
mc.robot("duck-sim").cfg.variant = "sim"
srv = serve(mc, "127.0.0.1", 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
run_for(mc, clock, 0.5)

SEEN: dict = {}          # robot id -> every spec its navigator was handed by goal.start (the client's seam)
for rid in ("duck-sim", "duck-real", "nxt-sim", "fake-1"):
    nav = mc.robot(rid).navigator
    SEEN[rid] = []

    def spy(spec, _orig=nav.goal_start, _seen=SEEN[rid]):
        _seen.append(spec)
        return _orig(spec)
    nav.goal_start = spy


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            status, out = r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        status, out = exc.code, json.loads(exc.read())
    if path.endswith("/map-choices"):          # a check reads the keys whatever came, so a missing route fails its checks and not the file
        out = {"choices": [], "default": "?", "why": "", "senses_drops": "?", **out}
    return status, out


def code(resp):
    return resp[0], resp[1].get("error", {}).get("code")


def upload(tag, cells="#...#.?..#.?", w=4, h=3, **extra) -> dict:
    yaml = gridfile.write(tmp / "src" / tag, "flat", cells, w, h, 0.05, (0.0, 0.0))
    return {"name": tag, "yaml": yaml.read_text(), "pgm": base64.b64encode((yaml.parent / "flat.pgm").read_bytes()).decode(), **extra}


def import_map(site, tag, **extra) -> dict:
    st, b = call("POST", f"/sites/{site}/maps", upload(tag, **extra))
    assert st == 201, (st, b)
    return b["map"]


def runs_count() -> int:
    return len(call("GET", "/goal-runs?limit=500")[1]["runs"])


def end(run):
    return finish_run(mc, clock, run["id"]) if run["state"] in ("queued", "running") else run


POINT = {"kind": "point", "params": {"x": -3.0, "y": 0.5}}
SP = {"x": -2.0, "y": 0.5, "yaw": 0.0}
call("POST", "/sites", {"name": "Flat", "kind": "apartment"})
call("POST", "/sites", {"name": "Annex", "kind": "garage"})
for rid in ("duck-sim", "duck-real", "nxt-sim", "fake-1"):
    call("PUT", f"/robots/{rid}/site", {"site": "flat"})

# --- the scene: the simulator's, named by the run ---------------------------------------------------------------------------------------
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "scene"})
run = b.get("run", {})
check("an ad hoc goal with map_mode scene: 201, and the navigator's goal.start is handed map_mode scene (and no map file: the runner converts the scene)",
      st == 201 and SEEN["nxt-sim"] and SEEN["nxt-sim"][-1].get("map_mode") == "scene" and "map" not in SEEN["nxt-sim"][-1], (st, SEEN["nxt-sim"]))
check("... the run records the mode among its conditions, no map id", run.get("conditions", {}).get("map_mode") == "scene" and "map" not in run.get("conditions", {}), run.get("conditions"))
end(run)
n = len(SEEN["nxt-sim"])
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP})
check("a goal that names no map hands the navigator neither key (today's goal.start, byte for byte the old spec)",
      st == 201 and len(SEEN["nxt-sim"]) == n + 1 and "map_mode" not in SEEN["nxt-sim"][-1] and "map" not in SEEN["nxt-sim"][-1]
      and "map_mode" not in b["run"]["conditions"] and "map" not in b["run"]["conditions"], (st, SEEN["nxt-sim"][-1]))
end(b["run"])
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "live"})
check("map_mode live: nothing is handed over (the robot's own map), and the run says so", st == 201 and "map_mode" not in SEEN["nxt-sim"][-1]
      and b["run"]["conditions"].get("map_mode") == "live", (st, b))
end(b["run"])
st, g = call("POST", "/goals", {**POINT, "name": "across"})
gid = g["goal"]["id"]
st, b = call("POST", f"/goals/{gid}/runs", {"robots": ["nxt-sim"], "start_pose": SP, "map_mode": "scene"})
check("a library goal's run takes map_mode too", st == 201 and SEEN["nxt-sim"][-1].get("map_mode") == "scene" and b["run"]["conditions"].get("map_mode") == "scene", (st, b))
end(b["run"])
st, b = call("POST", "/goals", {**POINT, "name": "mapped", "map_mode": "scene"})
check("the saved goal carries none (RFC-0040 3.1: the map belongs to the run, as the start pose does): map_mode in a goal's own body is a 422 bad_goal",
      code((st, b)) == (422, "bad_goal"), (st, b))

st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "map_mode": "scene"})
check("scene with no start pose: a refused run whose reason says the robot must be placed on the map (the navigator is not asked)",
      st == 201 and b["run"]["state"] == "refused" and "placed" in b["run"]["reason"] and len(SEEN["nxt-sim"]) == n + 3, (st, b["run"]["reason"], len(SEEN["nxt-sim"])))
st, b = call("POST", "/goal-runs", {"goal": {"kind": "explore", "params": {"site": True}}, "robots": ["duck-sim"], "start_pose": SP, "map_mode": "scene"})
check("scene with an explore goal: refused as a run, the reason says it needs a map that grows (RFC-0040 3.3)",
      st == 201 and b["run"]["state"] == "refused" and "grows" in b["run"]["reason"], (st, b["run"]["state"], b["run"]["reason"]))
before = runs_count()
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["duck-real"], "target": "real", "map_mode": "scene", "start_pose": SP})
check("scene on a real target: 422 scene_needs_sim, and no run is made", code((st, b)) == (422, "scene_needs_sim") and runs_count() == before, (st, b))

# --- a prior map: a stored map of the site, by id or the default ------------------------------------------------------------------------
first = import_map("flat", "First walk")
second = import_map("flat", "Floor plan", anchor={"x": 1.0, "y": 2.0, "yaw": 0.5})
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"site": "flat", "id": second["id"]}})
spec = SEEN["nxt-sim"][-1]
yaml_path = Path(spec.get("map", {}).get("path", "/nowhere"))
check("a prior map by id: the navigator's goal.start has map {path, sha256, source, anchor} and no map_mode (the runner's key, not the navigator's)",
      st == 201 and set(spec.get("map", {})) == {"path", "sha256", "source", "anchor"} and "map_mode" not in spec, (st, spec))
check("... the sha256 is the stored pair's, the source the record's, the anchor the record's as x, y, yaw (no `by`)",
      spec.get("map", {}).get("sha256") == second["sha256"] and spec.get("map", {}).get("source") == "grid_file"
      and spec.get("map", {}).get("anchor") == {"x": 1.0, "y": 2.0, "yaw": 0.5}, spec.get("map"))
check("... the path is the stored YAML, in the state folder's site-maps, read-only, and it reads as that sha256",
      yaml_path == tmp / "state" / "site-maps" / second["sha256"] / "map.yaml" and yaml_path.is_file() and not os.access(yaml_path, os.W_OK)
      and gridfile.read(yaml_path, sha256=second["sha256"]).sha256 == second["sha256"], str(yaml_path))
cond = b["run"]["conditions"]
check("... the run's conditions record the mode and the map's id (the key S3's retire reads)", cond.get("map_mode") == "prior" and cond.get("map") == second["id"], cond)
run = b["run"]
st, b = call("DELETE", f"/sites/flat/maps/{second['id']}")
check("a map a running goal run names cannot be retired: 409 map_in_use, naming the run (S3's refusal, reached through a real run)",
      code((st, b)) == (409, "map_in_use") and b["error"]["runs"] == [run["id"]], (st, b))
st, b = call("DELETE", f"/sites/flat/maps/{first['id']}")
check("... and a map no run names retires", st == 200, (st, b))
end(run)
st, b = call("DELETE", f"/sites/flat/maps/{second['id']}")
check("... the same retire after the run ended succeeds", st == 200, (st, b))
before = runs_count()
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": second["id"]}})
check("a retired map is refused: 409 map_retired, no run", code((st, b)) == (409, "map_retired") and runs_count() == before, (st, b))

third = import_map("flat", "Third")
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior"})
check("prior with no map named and the site with no default: 422 no_default_map", code((st, b)) == (422, "no_default_map"), (st, b))
call("PUT", f"/sites/flat/maps/{third['id']}", {"default": True})
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior"})
check("... with the site's default map set, the same call takes it", st == 201 and SEEN["nxt-sim"][-1].get("map", {}).get("sha256") == third["sha256"]
      and b["run"]["conditions"].get("map") == third["id"], (st, SEEN["nxt-sim"][-1]))
end(b["run"])
st, b = call("POST", f"/goals/{gid}/runs", {"robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": third["id"]}})
check("a library goal's run takes a prior map too", st == 201 and SEEN["nxt-sim"][-1].get("map", {}).get("sha256") == third["sha256"], (st, b))
end(b["run"])
# a saved live map from a run that was not placed has no place in the site frame (RFC-0040 3.4, step S6): not planned on until it is placed by hand
own = mc.sites.save_live_map("flat", name="Own frame", grid={"res_m": 0.05, "origin": [0.0, 0.0], "width": 4, "height": 3, "cells": "#...#.?..#.?"},
                             placed=False, provenance={"goal_run": 0})
before = runs_count()
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": own["id"]}})
check("a map whose frame is not the site's (saved from a run with no start pose) is refused as a prior map: 422 map_not_placed, no run",
      code((st, b)) == (422, "map_not_placed") and runs_count() == before, (st, b))
check("... and the Goal panel's choice does not offer it", "prior:own-frame" not in [c["key"] for c in call("GET", "/robots/nxt-sim/map-choices")[1]["choices"]])
call("PUT", f"/sites/flat/maps/{own['id']}", {"anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}})
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": own["id"]}})
check("... placed by hand it is planned on, with the anchor the hand gave", st == 201 and SEEN["nxt-sim"][-1].get("map", {}).get("sha256") == own["sha256"]
      and SEEN["nxt-sim"][-1]["map"]["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0}, (st, b))
end(b["run"])
check("... and the Goal panel's choice offers it from then on", "prior:own-frame" in [c["key"] for c in call("GET", "/robots/nxt-sim/map-choices")[1]["choices"]])
call("DELETE", f"/sites/flat/maps/{own['id']}")
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": "no-such-map"}})
check("an unknown map: 404 not_found, no run", code((st, b)) == (404, "not_found") and b["error"]["what"] == "map", (st, b))
annex_map = import_map("annex", "Annex plan")
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"site": "annex", "id": annex_map["id"]}})
check("a map of another site than the run's: 422 bad_map", code((st, b)) == (422, "bad_map"), (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": annex_map["id"]}})
check("... even named by id alone (the site is the run's)", code((st, b)) == (404, "not_found"), (st, b))
call("PUT", "/robots/nxt-sim/site", {"site": None})
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": third["id"]}})
check("prior for a run with no site: 422 map_needs_site", code((st, b)) == (422, "map_needs_site"), (st, b))
call("PUT", "/robots/nxt-sim/site", {"site": "flat"})
st, b = call("POST", "/goal-runs", {"goal": {"kind": "explore", "params": {"site": True}}, "robots": ["duck-sim"], "start_pose": SP, "map_mode": "prior", "map": {"id": third["id"]}})
check("prior with an explore goal: refused as a run (no prior plus live in v1)", st == 201 and b["run"]["state"] == "refused" and "grows" in b["run"]["reason"], (st, b["run"]["reason"]))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "map_mode": "prior", "map": {"id": third["id"]}})
check("prior with no start pose: refused as a run, saying the robot must be placed on it", st == 201 and b["run"]["state"] == "refused" and "placed" in b["run"]["reason"], (st, b["run"]["reason"]))

# --- what is malformed ------------------------------------------------------------------------------------------------------------------
before = runs_count()
for label, body in (("an unknown map_mode", {"map_mode": "sat"}), ("a map with no map_mode", {"map": {"id": third["id"]}}),
                    ("a map with map_mode scene", {"map_mode": "scene", "map": {"id": third["id"]}}),
                    ("a map with map_mode live", {"map_mode": "live", "map": {"id": third["id"]}}),
                    ("a map that is not an object", {"map_mode": "prior", "map": third["id"]}),
                    ("a map with another key", {"map_mode": "prior", "map": {"id": third["id"], "path": "/etc/passwd"}}),
                    ("a map id that is not text", {"map_mode": "prior", "map": {"id": 3}})):
    st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim"], "start_pose": SP, **body})
    check(f"{label}: 422 bad_map_mode, no run", code((st, b)) == (422, "bad_map_mode") and runs_count() == before, (st, b))
st, b = call("POST", "/goal-runs", {"goal": POINT, "robots": ["nxt-sim", "duck-sim"], "map_mode": "scene"})
check("a map is one robot's: with several robots it is a 422 bad_map_mode", code((st, b)) == (422, "bad_map_mode"), (st, b))

# --- what the Goal panel's Map choice offers --------------------------------------------------------------------------------------------
st, b = call("GET", "/robots/fake-1/map-choices")
check("the fake robot (a live map, a navigator that takes no map): one choice, live, so the page hides it",
      st == 200 and [c["key"] for c in b["choices"]] == ["live"] and b["default"] == "live" and b["why"] is None, (st, b))
st, b = call("GET", "/robots/duck-sim/map-choices")
check("a simulated robot with a live map: live (first, the default), the scene, then the site's maps with the default first",
      [c["key"] for c in b["choices"]] == ["live", "scene", f"prior:{third['id']}"] and b["default"] == "live" and b["why"] is None, b)
check("... a stored map's choice carries what the run's body names: {site, id}", (b["choices"][2:] or [{}])[0].get("map") == {"site": "flat", "id": third["id"]} and "default" in (b["choices"][2:] or [{}])[0].get("label", ""), b["choices"][2:])
st, b = call("GET", "/robots/duck-real/map-choices")
check("a real robot with a live map: live and the site's maps, no scene", [c["key"] for c in b["choices"]] == ["live", f"prior:{third['id']}"], b)
second_default = import_map("flat", "Fourth")
call("PUT", f"/sites/flat/maps/{second_default['id']}", {"default": True})
st, b = call("GET", "/robots/duck-sim/map-choices")
check("the site's default map is first among the stored ones", [c["key"] for c in b["choices"]][2:] == [f"prior:{second_default['id']}", f"prior:{third['id']}"], b)
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("a simulated robot with no live map whose navigator does not say it senses drops: no empty box; the scene first and the default, and the reason in one line",
      [c["key"] for c in b["choices"]][:2] == ["scene", f"prior:{second_default['id']}"] and b["default"] == "scene" and b["senses_drops"] is None
      and "does not sense drops" in b["why"] and "scene" in b["why"] and "\n" not in b["why"], b)
mc.robot("nxt-sim").navigator.senses = lambda: False
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("... one that says it senses none: the same", b["default"] == "scene" and b["senses_drops"] is False and "live" not in [c["key"] for c in b["choices"]], b)
mc.robot("nxt-sim").navigator.senses = lambda: True
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("one that senses drops and has no live map may plan on an empty box: live is offered, the default, no reason needed",
      [c["key"] for c in b["choices"]][:1] == ["live"] and b["default"] == "live" and b["why"] is None and b["senses_drops"] is True, b)
mc.robot("nxt-sim").navigator.senses = lambda: False
call("PUT", "/robots/nxt-sim/site", {"site": "annex"})
call("DELETE", f"/sites/annex/maps/{annex_map['id']}")
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("a site with no map: the scene alone, so one choice (hidden by the page), still with its reason", [c["key"] for c in b["choices"]] == ["scene"] and b["default"] == "scene" and b["why"], b)
call("PUT", "/robots/nxt-sim/site", {"site": None})
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("no site and a simulator: the same", [c["key"] for c in b["choices"]] == ["scene"], b)
mc.robot("nxt-sim").cfg.variant = "real"
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("a real robot with no live map, no drops sensed and no stored map to plan on: nothing is offered, and the reason says to import a map",
      b["choices"] == [] and b["default"] is None and "import a map" in b["why"], b)
call("PUT", "/robots/nxt-sim/site", {"site": "flat"})
st, b = call("GET", "/robots/nxt-sim/map-choices")
check("... with a site that has maps it takes the site's default, and says so", b["default"] == f"prior:{second_default['id']}" and "stored map" in b["why"], b)
mc.robot("nxt-sim").cfg.variant = "sim"
st, b = call("GET", "/robots/nope/map-choices")
check("an unknown robot: 404", st == 404, (st, b))

# --- the map a robot with no live map has to show (acceptance gap N6): `GET /robots/{id}/given-map` ---------------------------------------------------
SCENE = {"kind": "occupancy_grid", "resolution_m": 0.5, "origin": [-4.0, -3.0], "width": 2, "height": 2, "data": [100, 0, 0, 0], "frame": "site", "version": 0,
         "scene": "apartment", "scene_sha256": "sha256:x", "band_m": 0.12}
mc.robot("nxt-sim").navigator.scene_map = lambda: dict(SCENE)
call("PUT", "/robots/nxt-sim/site", {"site": "flat"})
shifted = import_map("flat", "Shifted", anchor={"x": 1.0, "y": 2.0, "yaw": 0.0})
turned = import_map("flat", "Turned", anchor={"x": 0.0, "y": 0.0, "yaw": 0.5})
st, b = call("GET", "/robots/nxt-sim/given-map")
m = b.get("map") or {}
check("given-map of a robot with no live map and the simulator's scene the default choice: the scene's grid, which choice it is, no live map named",
      st == 200 and m.get("data") == SCENE["data"] and m.get("origin") == SCENE["origin"] and m.get("choice", {}).get("key") == "scene" and m["choice"]["mode"] == "scene", (st, b))
st, b = call("GET", f"/robots/nxt-sim/given-map?choice=prior:{second_default['id']}")
m = b.get("map") or {}
check("... a stored map of its site by choice: its cells (# occupied, . free, ? unknown) as 100, 0, -1, lowest row first, in its own cell size",
      st == 200 and m.get("data") == [100, 0, 0, 0, 100, 0, -1, 0, 0, 100, 0, -1] and (m["width"], m["height"], m["resolution_m"]) == (4, 3, 0.05)
      and m["choice"]["key"] == f"prior:{second_default['id']}", (st, b))
st, b = call("GET", f"/robots/nxt-sim/given-map?choice=prior:{shifted['id']}")
check("... a stored map anchored by a shift is drawn shifted: its origin plus the anchor", st == 200 and b["map"]["origin"] == [1.0, 2.0], (st, b))
st, b = call("GET", f"/robots/nxt-sim/given-map?choice=prior:{turned['id']}")
check("... one anchored with a turn is refused, saying why (the page draws a grid unturned)", code((st, b)) == (422, "bad_map") and "turn" in b["error"]["message"], (st, b))
st, b = call("GET", "/robots/nxt-sim/given-map?choice=nope")
check("a choice the robot is not offered: 404 no_map", code((st, b)) == (404, "no_map"), (st, b))
st, b = call("GET", "/robots/fake-1/given-map")
check("a robot with a live map has its own, at /map: 404 no_map here", code((st, b)) == (404, "no_map"), (st, b))
mc.robot("nxt-sim").navigator.scene_map = lambda: (_ for _ in ()).throw(ConnectionError("the navigator does not answer"))
st, b = call("GET", "/robots/nxt-sim/given-map")
check("the navigator not answering for the scene: 200 with no map and the reason (not an error: the page says why)",
      st == 200 and b["map"] is None and "did not answer" in b["why"], (st, b))
call("PUT", "/robots/nxt-sim/site", {"site": None})
mc.robot("nxt-sim").cfg.variant = "real"
st, b = call("GET", "/robots/nxt-sim/given-map")
check("a real robot with no live map, no site and so no stored map and no scene: 200 with no map and the reason", st == 200 and b["map"] is None and "no scene and no stored map" in b["why"], (st, b))
mc.robot("nxt-sim").cfg.variant = "sim"
call("PUT", "/robots/nxt-sim/site", {"site": None})

# --- the client: a navigator below 1.10 takes no map; `senses` is hello's, kept ------------------------------------------------------------
CALLS: list = []


class Stub(socketserver.StreamRequestHandler):
    contract, senses = "1.9", None

    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            CALLS.append(req["method"])
            result = {"name": "stub", "version": "0", "contract": type(self).contract, "kinds": ["point"], "camera": False,
                      **({"senses": type(self).senses} if type(self).senses else {})} if req["method"] == "hello" else {"run_key": "k"}
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}) + "\n").encode())


stub = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Stub)
stub.daemon_threads = True
threading.Thread(target=stub.serve_forever, daemon=True).start()
client = DuckNavigatorClient(f"127.0.0.1:{stub.server_address[1]}")
out = client.goal_start({"kind": "point", "params": {"x": 1, "y": 0}, "map_mode": "scene", "start_pose": SP})
check("must fail: a navigator below 1.10 would ignore the map and plan on none: the run is refused, saying so, and goal.start is not sent",
      client.goal_status()["state"] == "refused" and "takes no map (1.10)" in client.goal_status()["reason"] and "goal.start" not in CALLS, (client.goal_status(), CALLS))
Stub.contract = "1.11"
Stub.senses = {"drops": False}
CALLS.clear()
client.goal_start({"kind": "point", "params": {"x": 1, "y": 0}, "map_mode": "scene", "start_pose": SP})
check("a 1.11 navigator is handed it", "goal.start" in CALLS, CALLS)
check("senses() is hello's senses.drops (false for a robot whose sensor reports none) ...", client.senses() is False, client.senses())
Stub.senses = {"drops": True}
check("... and kept: a restart does not change what a plugin set senses (no second hello)", client.senses() is False and CALLS.count("hello") == 2, CALLS)
fresh = DuckNavigatorClient(f"127.0.0.1:{stub.server_address[1]}")
check("a fresh client reads true", fresh.senses() is True, fresh.senses())
Stub.senses = None
check("a navigator that says nothing about it (below 1.11): None, not false", DuckNavigatorClient(f"127.0.0.1:{stub.server_address[1]}").senses() is None)
stub.shutdown()
stub.server_close()
check("a navigator that does not answer: None, and it is asked again next time", client._senses is False and DuckNavigatorClient("127.0.0.1:1").senses() is None)

srv.shutdown()
finish("test_run_map")
