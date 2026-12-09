"""lab-nav-server's `goal.start` with `map_mode: scene` (RFC-0040 3.5, step S2; labrunner/navapi.py and scenemode.py), through the runner's
own call path with a stand-in robot, host and navigator process (nothing starts; the navigator's answers are recorded, as test_navapi_notruth
does). On a host with a truth: the navigator is handed a plain `map` and never `map_mode`, the run's official record and runner.json name
the mode (`map {mode: "scene", scene, scene_sha256, ...}`) and so does the answer; a goal with no map_mode is exactly as it was (no `map`
anywhere). A host with no truth (a real robot) and a goal that explores are refused with their own codes before the navigator is asked,
before a file is written and before the last goal is closed; a robot whose profile has no cell or height is refused naming the key; the
navigator's own refusal (no start pose) comes through unchanged and makes no run.
Run: cd libs/runner && uv run python tests/test_navapi_scene_map.py"""

import atexit
import json
import os
import shutil
import tempfile
import types
from pathlib import Path

from labrunner import navapi, robots
from runfile import gridfile, installation, registry, scenefile
from runfile.navcontract import CONTRACT

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="navapi-scenemap-"))
atexit.register(shutil.rmtree, tmp, True)
profile = {"profile_version": 3, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3},
           "localisation": {"source": "mapd", "grid_res_m": 0.05},
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
nocell = {**profile, "localisation": {"source": "mapd"}}
nocell_file = tmp / "nocell.json"
nocell_file.write_text(json.dumps(nocell))
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)
made = {"popen": [], "copy": [], "api": []}


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        self.cmd = cmd
        made["popen"].append(self)

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, t=None):
        pass


class Sampler:
    def __init__(self, host, on_sample):
        self.samples, self.error = 1, None

    def start(self):
        pass

    def stop(self):
        pass

    clock = lambda self: None                # noqa: E731
    rtf_low = lambda self, below=0.95: None  # noqa: E731


class Guard:
    checked = ["contact"]

    def __init__(self, guardrails, profile=None, scene=None):
        pass

    def check(self, pose, z):
        return None


class Camera:
    def __init__(self, host, sock):
        self.path = Path(sock)

    def start(self):
        return self

    def stop(self):
        pass


def copy(src, dst, key, truth, run=None):
    c = types.SimpleNamespace(truth=truth, run=run, finish=lambda: None, pump=lambda: None, stats=lambda: {}, ended=[])
    c.truth_ended = c.ended.append
    made["copy"].append(c)
    return c


def api(self, method, params=None):
    made["api"].append((method, params))
    if method == "hello":
        return {"name": "rover", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        if params.get("map") is not None and params.get("start_pose") is None:      # as NavServer.start answers it
            return {"error": {"code": "map_needs_start_pose", "message": "a prior map needs the robot placed on it"}}
        return {"run_key": f"rover/apartment/g{self.goals}", "profile": None}
    return {}


reals = {n: getattr(navapi, n) for n in ("CameraServer", "Sampler", "TruthGuard", "TruthCopy", "truth_connections")}
real_module = registry.module
real_get, real_popen, real_api, real_connect, real_start = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api,
                                                              navapi.NavRunner._connect, navapi.GoalWatch.start)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)
navapi.CameraServer, navapi.Sampler, navapi.TruthGuard, navapi.TruthCopy, navapi.truth_connections = Camera, Sampler, Guard, copy, lambda pid, address: 1
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()


def host(truth):
    socks = {"depth": tmp / "d.sock", "map": tmp / "m.sock", "camera": tmp / "c.sock", "gate": tmp / "g.sock"}
    return types.SimpleNamespace(source=tmp / "host.json", kind="pollen-duck-sim", truth_port=7000 if truth else None, microduck_rl=None, sockets=socks)


def runner(truth, name):
    for k in made:
        made[k].clear()
    return navapi.NavRunner(host(truth), tmp / "data", tmp / name)


def started():
    return [p for m, p in made["api"] if m == "goal.start"]


POINT = {"kind": "point", "params": {"x": 1.0, "y": 2.3}, "start_pose": {"x": 0.0, "y": 2.3, "yaw": 1.5708}, "conditions": {"guardrails": []}}
sha = scenefile.describe(scenefile.load("apartment").path)["checksum"]

try:
    # --- a host with a truth: the navigator gets a map, the record names the mode ---------------------------------------------------
    r = runner(True, "truth")
    reply = r.call("goal.start", {**POINT, "map_mode": "scene"})
    sent = started()[-1]
    check("a point goal on a host with a truth is taken: a run key", "run_key" in reply, reply)
    check("the navigator is handed a plain `map` (path, sha256, source, anchor) and never `map_mode`",
          "map_mode" not in sent and set(sent["map"]) == {"path", "sha256", "source", "anchor"} and sent["map"]["source"] == "grid_file", sent)
    g = gridfile.read(sent["map"]["path"], sent["map"]["sha256"])
    check("the file is the evaluator's scene converted for this robot (cell 0.05, height 0.2), under the runner's own folder",
          (g.width, g.height, g.resolution_m) == (160, 120, 0.05) and Path(sent["map"]["path"]).is_relative_to(tmp / "truth" / "scene-maps"), sent["map"]["path"])
    rec = r.goal.map_record
    check("the goal's record names the mode and the scene: map {mode: scene, scene, scene_sha256, ...}",
          rec["mode"] == "scene" and rec["scene"] == "apartment" and rec["scene_sha256"] == sha and rec["map_sha256"] == sent["map"]["sha256"]
          and rec["band_m"] == 0.2, rec)
    check("the official run's record carries it as `map`, beside the evaluator's scene", made["copy"][-1].run.get("map") == rec
          and made["copy"][-1].run["evaluator_scene"]["checksum"] == rec["scene_sha256"], made["copy"][-1].run.keys())
    check("the answer carries it too, for Mission Control", reply.get("map") == rec, reply)
    r.goal.finish()
    summary = json.loads((r.goal.dir / "runner.json").read_text())
    check("runner.json names the mode", summary.get("map") == rec, summary.get("map"))
    check("the navigator was not asked anything but hello and goal.start", [m for m, _ in made["api"]] == ["hello", "goal.start"], made["api"])

    # --- a goal with no map_mode is as it was: no `map` anywhere -----------------------------------------------------------------------
    r.goal = None
    reply = r.call("goal.start", POINT)
    check("a goal with no map_mode is sent as it came, no map", started()[-1] == POINT and "map" not in reply, started()[-1])
    check("its official record has no `map`, and neither has its runner.json (a run with no map mode is as before)",
          "map" not in made["copy"][-1].run and r.goal.map_record is None and "map" not in r.goal.summary())

    # --- condition 2: a goal that explores is refused, before the navigator, a file or the last goal's end ---------------------------
    closed = []                                   # a refused goal.start must not close the goal that is running
    r.goal.finish = lambda: closed.append(1)
    for kind in ("explore", "inventory", "go_to_object"):
        before_goal, before_calls, before_files = r.goal, len(made["api"]), sorted((tmp / "truth").rglob("*.yaml"))
        reply = r.call("goal.start", {**POINT, "kind": kind, "map_mode": "scene"})
        check(f"condition 2: a {kind} goal with map_mode scene is refused: scene_map_explores, and nothing happens",
              reply.get("error", {}).get("code") == "scene_map_explores" and len(made["api"]) == before_calls and r.goal is before_goal
              and sorted((tmp / "truth").rglob("*.yaml")) == before_files and closed == [], (reply, closed))
    del r.goal.finish

    # --- the profile has no cell: refused naming the key, the navigator never asked ----------------------------------------------------
    fake.PROFILE = nocell_file
    calls = len(made["api"])
    reply = r.call("goal.start", {**POINT, "map_mode": "scene"})
    check("a robot whose profile has no localisation.grid_res_m is refused naming the key",
          reply.get("error", {}).get("code") == "bad_map_mode" and "localisation.grid_res_m" in reply["error"]["message"] and len(made["api"]) == calls, reply)
    fake.PROFILE = own
    r.goal = None

    # --- the navigator's own refusal comes through unchanged, and makes no run ---------------------------------------------------------
    no_pose = {k: v for k, v in POINT.items() if k != "start_pose"}
    reply = r.call("goal.start", {**no_pose, "map_mode": "scene"})
    check("a scene map and no start pose: the navigator's map_needs_start_pose comes through, no run is made",
          reply.get("error", {}).get("code") == "map_needs_start_pose" and r.goal is None, reply)
    reply = r.call("goal.start", {**POINT, "map_mode": "prior"})
    check("a map_mode that is not scene is refused before the navigator is asked", reply.get("error", {}).get("code") == "bad_map_mode"
          and started()[-1].get("map_mode") is None, reply)
    r.close()

    # --- condition 1: a host with no truth is a real robot's: refused ------------------------------------------------------------------
    r = runner(False, "notruth")
    calls = len(made["api"])
    reply = r.call("goal.start", {**POINT, "map_mode": "scene"})
    check("condition 1: a host with no truth refuses map_mode scene: scene_map_needs_truth, the navigator is never asked, no file is written",
          reply.get("error", {}).get("code") == "scene_map_needs_truth" and len(made["api"]) == calls and r.goal is None
          and not (tmp / "notruth" / "scene-maps").exists(), reply)
    reply = r.call("goal.start", POINT)
    check("... and the same goal with no map_mode runs there as before", "run_key" in reply and "map" not in started()[-1], reply)
    r.close()
finally:
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module = real_start, real_module
    for n, v in reals.items():
        setattr(navapi, n, v)
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

print()
print("NAVAPI SCENE MAP", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
