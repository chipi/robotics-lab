"""The NXT's navigator, end to end in a simulator (RFC-0038 step 10): Mission Control's path to the core's navigator, the runner in front of it,
nxt-web and the LEGO connector under it, and a goal judged by the simulator's truth.

    cd apps/mission-control && uv run python tests/test_nxt_navigator_sim.py [--engine kinematic|mujoco] [--keep]

The processes, all started here on free loopback ports and stopped by pid at the end: nxt-web --sim in the apartment and `lego-connect` in front of
it (simhost, the host kind's `reset`), `lab-nav-server` (labrunner.navapi, the runner with the truth) and, under it, the navigator the NXT's
registration names (`python -m navcore.generic`, navcore's own environment). This process is Mission Control: a `MissionControl` built on the
registered NXT's robot file (the profile's `capabilities.navigator` gives it a navigator) and its `navigator`, the client `make_navigator` made,
starts every goal and polls it. Nothing of the duck is started or read: not its simulator, its lock, its gate or its fixtures.

One run per goal, each on a freshly reset simulator (nxt-web started at that goal's start pose):
  1. the scene mode: the NXT at (0, 2.3) and the goal at (1.0, 2.3) across the bedroom's wall; `map_mode: scene` (the runner converts the apartment
     for this robot's cell and height and hands the navigator a map of `source: scene`), the way through the door gap, and the stairs a drop-blind
     robot cannot see are in the map;
  2. a prior map: a floor plan the operator brought (`source: floor_plan`, a file of its own, no scene mode), the NXT at (-0.4, 2.3) and the goal
     at (1.0, 2.0) across the same wall: the navigator's plan is the file's (through the door gap) and the simulator's truth says the robot got there.
     (A floor plan with a wall that is not there made the MuJoCo run miss the truth's 0.25 m about one run in ten: the dead-reckoned heading of a
     skid-steer drifts with every turn of a longer detour. The profile's evaluator.reached_m is 0.35 for that reason; RFC-0038 step 10's Built note.)
Then the free box: a goal that names no map, on a host whose scene has stairs, for a robot that senses no drops, is refused by the runner
(`free_box_blind_hazard`) before anything moves, through Mission Control's client and on the runner's own API.
  3. Mission Control's HTTP API (acceptance gap N1): the same goal through `POST /goal-runs`, first with no map (a refused run with the runner's
     reason), then with `map_mode: scene` (a running goal run that Mission Control tracks to `reached`, judged by the truth as above).

"Reached" is the simulator's truth, not the navigator's belief: the runner's truth log (nxt-web's /api/sim/truth, sampled while the goal ran) ends
within the profile's evaluator.reached_m of the goal, and the runner's truth guard (labrunner.guard.TruthGuard, from the profile's evaluator block)
finds no contact and no drop approached along the whole track. The run is read back as the Observatory reads it (runfile.catalog): range frames,
no reject, the map record.
Needs apps/nxt-web (make nxt-sync), libs/legoconnect and libs/navcore (make libs-sync); the MuJoCo engine needs the built meshes (make robots-lego)."""

import argparse
import atexit
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, finish

import simhost
from labrunner import guard as truthguard
from labrunner import robots as lab_robots
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import gridfile, installation, keys, mcapio, scenefile, scenemap, validate
from runfile.catalog import Catalog
from runfile.navcontract import ENDS

REPO = Path(__file__).resolve().parents[3]
CONTROL = REPO / "apps" / "mission-control"
NXT_PROJECT = REPO / "apps" / "nxt-web"
SCENE_FILE = REPO / "scenes" / "apartment" / "scene.json"
REGISTRATION = REPO / "robots" / "nxt-shooterbot" / "registration.json"
MESHES = REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl"
ROBOT_FILES = {"kinematic": "robots.nxt-registered/nxt-1.json", "mujoco": "robots.nxt-mujoco/nxt-mj-1.json"}
KINDS = {"kinematic": "nxt-kinematic-sim", "mujoco": "nxt-mujoco-sim"}
# the odometry geometry the simulator's own tachos imply (nxt_lab.world.WorldParams.track_geometry, MjWorld.track_geometry): the connector is given it
# as a robot's calibration would give it; it is the sim's, not a measurement of the brick
GEOMETRY = {"kinematic": (0.03819718634205488, 0.4), "mujoco": (0.03819718634205488, 0.15986157215339955)}
SCENE_RUN = {"start": (0.0, 2.3, math.pi / 2), "goal": (1.0, 2.3)}
PRIOR_RUN = {"start": (-0.4, 2.3, math.pi / 2), "goal": (1.0, 2.0)}
GOAL_WITHIN_S = 150

ap = argparse.ArgumentParser()
ap.add_argument("--engine", choices=sorted(KINDS), help="one engine (default: kinematic, and mujoco where the meshes are built)")
ap.add_argument("--keep", action="store_true", help="keep the working folders to read after a failure")
ARGS = ap.parse_args()

for exe in (NXT_PROJECT / ".venv" / "bin" / "nxt-web", REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect", REPO / "libs" / "navcore" / ".venv" / "bin" / "python"):
    if not exe.is_file():
        print(f"FAIL {exe} is not there: make nxt-sync libs-sync builds it")
        sys.exit(1)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(cond, seconds, every=0.1):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def rpc(address: str, method: str, params=None, timeout=30.0):
    host, _, port = address.rpartition(":")
    with socket.create_connection((host, int(port)), timeout=timeout) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n").encode())
        reply = json.loads(s.makefile("r").readline())
    return reply.get("result", reply.get("error"))


def jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []


def floor_plan(folder: Path, scene) -> tuple:
    """The operator's floor plan of the apartment: its grid for this robot (the scene converter's cell and band), written as a map file of its own."""
    g = scenemap.to_grid(scene, 0.05, 0.12)
    yaml = gridfile.write(folder, "floor-plan", g["cells"], g["width"], g["height"], g["res_m"], tuple(g["origin"]))
    return yaml, gridfile.read(yaml)


NXT_PROFILE = lab_robots.read_profile(REPO / "robots" / "nxt-shooterbot" / "profile.json", "sim")
SCENE = scenefile.load("apartment")
REACHED_M = float(NXT_PROFILE.evaluator.reached_m)
tally: dict = {}


def prove(engine: str) -> None:
    kind = KINDS[engine]
    tmp = Path(tempfile.mkdtemp(prefix="ns-"))           # short: a unix socket path is limited to ~100 bytes
    if not ARGS.keep:
        atexit.register(shutil.rmtree, tmp, True)
    else:
        print(f"{engine}: working in {tmp}", flush=True)
    obs = tmp / "obs"
    (tmp / "nxt-data").mkdir()
    web, gate, nav_port = free_port(), free_port(), free_port()
    nav_address = f"127.0.0.1:{nav_port}"
    installed = tmp / "installation.json"
    installed.write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {
        "registration": str(REGISTRATION), "variant": "sim", "placement": "workstation", "navigator": nav_address,
        "connections": {"nxt-gate": f"127.0.0.1:{gate}", "nxt-web": f"http://127.0.0.1:{web}"}}}}))
    os.environ[installation.ENV] = str(installed)
    os.environ.update(NXT_LAB_DATA=str(tmp / "nxt-data"), OBSERVATORY_DATA=str(obs), MINIVIEW_DATA=str(obs))
    diameter, width = GEOMETRY[engine]

    def host_for(start: tuple):
        file = tmp / f"host-{round(start[0] * 10)}-{round(start[1] * 10)}.json"
        file.write_text(json.dumps({"host": 1, "kind": kind, "robot": "nxt-t", "state": str(tmp / "sim-state"),
                                    "nxt_web": {"url": f"http://127.0.0.1:{web}", "project": str(NXT_PROJECT), "gate": f"127.0.0.1:{gate}"},
                                    "scene": str(SCENE_FILE), "start": list(start), "params": None,
                                    "connector": {"sprocket_diameter_m": diameter, "track_width_m": width}}))
        return file, simhost.load(file)

    def truth() -> tuple:
        with urllib.request.urlopen(f"http://127.0.0.1:{web}/api/sim/truth", timeout=5) as r:
            return tuple(json.loads(r.read())["pose"])

    runner = None
    try:
        file_a, host_a = host_for(SCENE_RUN["start"])
        simhost.reset(host_a)
        env = dict(os.environ, ROBOTICS_LAB_HOST=str(file_a), ROBOTICS_LAB_INSTALLATION=str(installed))
        log = open(tmp / "runner.log", "w")
        runner = subprocess.Popen([sys.executable, "-m", "labrunner.navapi", "--robot", "nxt-shooterbot", "--listen", nav_address, "--data", str(obs),
                                   "--out", str(tmp / "nav"), "--scene", "apartment"], env=env, stdout=log, stderr=subprocess.STDOUT)
        up = None
        end = time.monotonic() + 90
        while time.monotonic() < end and runner.poll() is None and up is None:
            try:
                up = rpc(nav_address, "hello", timeout=3)
            except (OSError, ValueError):
                time.sleep(0.3)
        check(f"{engine}: lab-nav-server is up for the NXT (the registration names its navigator: no 501, no exit), and its navigator's hello says contract 1.11, "
              f"the core's server, and a robot that senses no drops",
              up and up["contract"] == "1.11" and up["name"] == "navcore-nav-server" and up["senses"] == {"drops": False}, (up, runner.poll(), (tmp / "runner.log").read_text()[-600:]))

        mc = MissionControl([RobotConfig(json.loads((CONTROL / ROBOT_FILES[engine]).read_text()))])
        rt = next(iter(mc.robots.values()))
        nav = rt.navigator
        check(f"{engine}: Mission Control made a navigator for the registered NXT (make_navigator, not a 501): the duck's client, at the installation's address",
              nav is not None and type(nav).__name__ == "DuckNavigatorClient" and nav.address == ("127.0.0.1", nav_port), (type(nav).__name__, nav and nav.address))

        def drive(spec: dict, label: str) -> dict:
            """Start `spec` through Mission Control's client and poll it to its end; what the goal ended as, its run key, and the truth's track."""
            started = nav.goal_start(spec)
            if not started.get("run_key"):
                return {"started": started, "status": nav.goal_status()}
            end = time.monotonic() + GOAL_WITHIN_S + 60
            while time.monotonic() < end and nav.goal_status().get("state") not in ENDS:
                nav.step()
                time.sleep(0.2)
            status = nav.goal_status()
            name = started["run_key"].split("/")[-1]
            wait_for(lambda: (tmp / "nav" / name / "runner.json").is_file(), 30)
            return {"started": started, "status": status, "name": name, "key": started["run_key"], "dir": tmp / "nav" / name}

        def judge(run: dict, goal: tuple, label: str) -> dict:
            """What the simulator's truth says of the run: the runner's truth log, its end against the goal, and the runner's truth guard over the whole track."""
            samples = jsonl(run["dir"] / "truth.jsonl")
            poses = [s["pose"] for s in samples]
            end_pose = poses[-1] if poses else None
            final = truth()
            g = truthguard.TruthGuard([{"name": "contact"}, {"name": "drop_clearance", "m": float(NXT_PROFILE.evaluator.drop_margin_m)}], profile=NXT_PROFILE,
                                      scene=SCENE)
            broken = next(((s["pose"], b) for s in samples if (b := g.check(tuple(s["pose"]), s.get("z") or 0.0))), None)
            runner_json = json.loads((run["dir"] / "runner.json").read_text())
            check(f"{engine}: {label}: the navigator ended the goal `reached`", run["status"].get("state") == "reached", run["status"])
            check(f"{engine}: {label}: by the simulator's truth: the runner sampled nxt-web's truth {len(samples)} times and the last sample is within {REACHED_M} m "
                  f"(the profile's evaluator.reached_m) of the goal {goal}; nxt-web's truth now says the same",
                  len(samples) >= 20 and end_pose is not None and math.dist(end_pose[:2], goal) <= REACHED_M and math.dist(final[:2], goal) <= REACHED_M,
                  (len(samples), end_pose, final))
            check(f"{engine}: {label}: the runner's truth guard (contact by the footprint, a drop within {NXT_PROFILE.evaluator.drop_margin_m} m) finds nothing along the whole "
                  f"track", broken is None, broken)
            check(f"{engine}: {label}: the run's own record is the runner's: its truth samples were taken and copied (truth_samples {runner_json['truth_samples']}), "
                  f"and the clock rule has nothing to say on a host with no simulated time (no_verdict {runner_json['no_verdict']})",
                  runner_json["truth_samples"] == len(samples) and runner_json["no_verdict"] is None and runner_json["evaluator_truth"]["available"] is True, runner_json["truth_samples"])
            return {"samples": samples, "runner": runner_json}

        def observatory(run: dict, mode: str, source: str, label: str) -> None:
            """The official run, read as the Observatory reads it: no reject, range frames, the NXT's name, and the map record the navigator wrote."""
            cat = Catalog(obs, index=tmp / f"index-{run['name']}.sqlite")
            loaded = cat.get(run["key"])
            d = keys.run_dir(obs, run["key"])
            recs = mcapio.read(d, keep_raw=True)
            bad, last = [], 0.0
            for t, kind_, p in recs:
                err = validate.check(t, kind_, p, last)
                if err:
                    bad.append((kind_, err))
                last = max(last, t)
            maps = [p["raw"] for _, k, p in recs if k == "event" and p.get("kind") == "map"]
            ranges = [p for _, k, p in recs if k == "range_frame"]
            check(f"{engine}: {label}: the Observatory's catalog loads the run: robot nxt-shooterbot, ended, no reject, {len(ranges)} range frames kept as a sensors.range stream, "
                  f"none of depth", loaded is not None and loaded.data.run["robot"]["name"] == "nxt-shooterbot" and loaded.data.run["status"] == "ended"
                  and loaded.data.run["rejects"] == 0 and len(loaded.data.ranges) == len(ranges) >= 20
                  and next((s["count"] for s in loaded.data.run["streams"] if s["id"] == "sensors.range"), None) == len(ranges)
                  and not any(k == "depth_frame" for _, k, _ in recs), loaded and (loaded.data.run["rejects"], loaded.data.run["first_error"]))
            check(f"{engine}: {label}: runfile's validator takes every record of it", not bad, bad[:2])
            check(f"{engine}: {label}: its map record, once, says mode {mode}, source {source}", len(maps) == 1 and maps[0]["mode"] == mode and maps[0]["source"] == source, maps)
            check(f"{engine}: {label}: it carries its goal run and the robot's own signals (no IMU, no body: move_limited_by declared)",
                  recs[0][2]["goal_run"]["robot"] == "nxt-shooterbot" and "move_limited_by" in [s["name"] for s in recs[0][2]["signals"]], recs[0][2]["goal_run"])
            seen = {}
            for _, k, p in recs:
                if k == "signals":
                    for name, value in (p.get("values") or {}).items():
                        seen.setdefault(name, []).append(value)
            check(f"{engine}: {label}: the run has the joints the NXT measures, in radians: the tracks' and the shooter's motors, which moved (the tracks) or held (the shooter); no idler",
                  {"joint_left", "joint_right", "joint_shooter"} <= set(seen) and not any("idler" in n for n in seen)
                  and max(seen["joint_left"]) - min(seen["joint_left"]) > 1.0 and max(seen["joint_right"]) - min(seen["joint_right"]) > 1.0
                  and {"joint_left", "joint_right", "joint_shooter"} <= {s_["name"] for s_ in recs[0][2]["signals"]},
                  {n: (min(v), max(v)) for n, v in seen.items() if n.startswith("joint_")})
            return recs

        # ---- 1. the scene mode ----------------------------------------------------------------------------------------------------------------
        t0 = wait_for(lambda: truth(), 30)
        check(f"{engine}: the simulator stands at the scene run's start (0, 2.3) facing north", t0 and math.dist(t0[:2], SCENE_RUN["start"][:2]) < 0.05, t0)
        spec = {"kind": "point", "params": {"x": SCENE_RUN["goal"][0], "y": SCENE_RUN["goal"][1]}, "budget": {"minutes": 3},
                "conditions": {"done_when": {"within_s": GOAL_WITHIN_S}, "guardrails": []}, "goal_run": {"id": 10, "name": "scene map"},
                "start_pose": dict(zip(("x", "y", "yaw"), SCENE_RUN["start"])), "map_mode": "scene"}
        run = drive(spec, "scene")
        check(f"{engine}: scene mode: the goal started (a run key, the robot placed at the start pose), through Mission Control's client",
              run["started"].get("run_key") and run["started"]["run_key"].startswith("nxt-shooterbot/apartment/"), (run["started"], run["status"]))
        if run.get("dir"):
            ev = judge(run, SCENE_RUN["goal"], "scene mode")
            rows = jsonl(run["dir"] / "ticks.jsonl")
            plan = next((r for r in rows if r.get("event") == "plan"), None)
            through = plan and [p for p in plan["path"] if abs(p[0] - 0.5) < 0.08]
            check(f"{engine}: scene mode: the first plan goes through the door gap (at the wall, x 0.5, its y is between 1.5 and 2.1); a free grid goes straight at 2.3",
                  plan and through and all(1.5 < p[1] < 2.1 for p in through), plan and (plan["pose"], through[:3]))
            stairs = SCENE.drops[0]
            inside = [p for p in (s["pose"] for s in ev["samples"]) if stairs["x0"] <= p[0] <= stairs["x1"] and stairs["y0"] <= p[1] <= stairs["y1"]]
            check(f"{engine}: scene mode: the truth's track never enters the stairs (a drop the NXT cannot sense: the scene's map kept it out)", not inside, inside[:2])
            recs = observatory(run, "scene", "scene", "scene mode")
            official = recs[0][2].get("map") or {}
            check(f"{engine}: scene mode: the runner's own record names the mode and the scene: map {{mode: scene, scene: apartment, ...}} in the official run",
                  official.get("mode") == "scene" and official.get("scene") == "apartment" and official.get("resolution_m") == 0.05 and official.get("band_m") == 0.12, official)
            tally.setdefault(engine, []).append("scene")
        before_goals = rpc(nav_address, "runner.status")["goals"]

        # ---- the free box: refused before anything moves ----------------------------------------------------------------------------------------
        t1 = truth()
        free = {k: v for k, v in spec.items() if k != "map_mode"}
        asked = rpc(nav_address, "goal.start", {**free, "goal_run": {"id": 11, "name": "free box"}})
        check(f"{engine}: the free box: a goal that names no map, for the NXT on the apartment (stairs, which it cannot sense), is refused by the runner as "
              f"free_box_blind_hazard, naming the robot, the scene, the stairs and what to give", isinstance(asked, dict) and asked.get("error", {}).get("code") == "free_box_blind_hazard"
              and "nxt-shooterbot" in asked["error"]["message"] and "apartment" in asked["error"]["message"] and "stairs" in asked["error"]["message"]
              and "map_mode: scene" in asked["error"]["message"], asked)
        refused = nav.goal_start({**free, "goal_run": {"id": 12, "name": "free box (MC)"}})
        status = nav.goal_status()
        check(f"{engine}: ... and Mission Control's client says so as a refused goal, with the runner's reason, and no run",
              refused == {"run_key": None} and status["state"] == "refused" and "free box" in status["reason"] and "nxt-shooterbot" in status["reason"], (refused, status))
        time.sleep(1.0)
        t2 = truth()
        check(f"{engine}: ... nothing started and nothing moved: the runner counts the same goals ({before_goals}), the robot is where it was (truth within 2 cm)",
              rpc(nav_address, "runner.status")["goals"] == before_goals and math.dist(t1[:2], t2[:2]) < 0.02, (rpc(nav_address, "runner.status")["goals"], t1, t2))

        # ---- 2. a prior map ---------------------------------------------------------------------------------------------------------------------
        file_b, host_b = host_for(PRIOR_RUN["start"])
        simhost.reset(host_b)
        t0 = wait_for(lambda: truth(), 30)
        check(f"{engine}: the simulator stands at the prior-map run's start (-0.4, 2.3) facing north (a new nxt-web at that pose)",
              t0 and math.dist(t0[:2], PRIOR_RUN["start"][:2]) < 0.05, t0)
        yaml, pair = floor_plan(tmp / "floor-plan", SCENE)
        spec = {"kind": "point", "params": {"x": PRIOR_RUN["goal"][0], "y": PRIOR_RUN["goal"][1]}, "budget": {"minutes": 3},
                "conditions": {"done_when": {"within_s": GOAL_WITHIN_S}, "guardrails": []}, "goal_run": {"id": 20, "name": "prior map"},
                "start_pose": dict(zip(("x", "y", "yaw"), PRIOR_RUN["start"])),
                "map": {"path": str(yaml), "sha256": pair.sha256, "source": "floor_plan", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}}
        run = drive(spec, "prior")
        check(f"{engine}: prior map: the goal started through Mission Control's client, a floor plan named as its map", run["started"].get("run_key"), (run["started"], run["status"]))
        if run.get("dir"):
            ev = judge(run, PRIOR_RUN["goal"], "prior map")
            rows = jsonl(run["dir"] / "ticks.jsonl")
            plan = next((r for r in rows if r.get("event") == "plan"), None)
            through = plan and [p for p in plan["path"] if abs(p[0] - 0.5) < 0.08]
            check(f"{engine}: prior map: the first plan goes through the door gap the floor plan has (at the wall, x 0.5, its y is between 1.5 and 2.1): the plan is the file's, "
                  f"not a free grid's, which goes straight at y 2.3", plan and through and all(1.5 < p[1] < 2.1 for p in through), plan and (plan["pose"], through[:3]))
            observatory(run, "prior", "floor_plan", "prior map")
            tally.setdefault(engine, []).append("prior")

        # ---- 3. through Mission Control's HTTP API (acceptance gap N1): the goal as the page sends it, naming the scene ---------------------------
        simhost.reset(host_a)
        t0 = wait_for(lambda: truth(), 30)
        check(f"{engine}: the simulator stands at the scene run's start again (a new nxt-web at (0, 2.3))", t0 and math.dist(t0[:2], SCENE_RUN["start"][:2]) < 0.05, t0)
        mc.start()
        srv = serve(mc, "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"

        def api(method: str, path: str, body=None):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())

        check(f"{engine}: Mission Control sees the NXT online (through its connector)", wait_for(lambda: rt.online(), 40), rt.status)
        goal = {"kind": "point", "params": {"x": SCENE_RUN["goal"][0], "y": SCENE_RUN["goal"][1]}, "done_when": {"within_s": GOAL_WITHIN_S}}
        start = {"x": SCENE_RUN["start"][0], "y": SCENE_RUN["start"][1], "yaw": SCENE_RUN["start"][2]}
        st, b = api("POST", "/goal-runs", {"goal": goal, "robots": [rt.cfg.id], "start_pose": start})
        check(f"{engine}: the free box through the API: a goal that names no map is a refused run, with the runner's whole reason (the stairs, no drops sensed, what to name)",
              st == 201 and b["run"]["state"] == "refused" and "free box" in b["run"]["reason"] and "stairs" in b["run"]["reason"] and "map_mode: scene" in b["run"]["reason"], (st, b))
        st, b = api("POST", "/goal-runs", {"goal": goal, "robots": [rt.cfg.id], "start_pose": start, "map_mode": "scene"})
        posted = b.get("run", {})
        check(f"{engine}: POST /goal-runs with map_mode scene is taken: a running goal run, its conditions say map_mode scene", st == 201 and posted.get("state") == "running"
              and posted["conditions"].get("map_mode") == "scene", (st, b))
        if posted.get("id"):
            ended = wait_for(lambda: (r := api("GET", f"/goal-runs/{posted['id']}")[1]["run"])["state"] in ENDS and r, GOAL_WITHIN_S + 60)
            check(f"{engine}: the goal run Mission Control tracked ended `reached`, as_expected, with a run key the runner wrote", ended and ended["state"] == "reached"
                  and ended["as_expected"] is True and (ended["run_key"] or "").startswith("nxt-shooterbot/apartment/"), ended)
            if ended and ended["run_key"]:
                name = ended["run_key"].split("/")[-1]
                wait_for(lambda: (tmp / "nav" / name / "runner.json").is_file(), 30)
                via_api = {"status": {"state": ended["state"]}, "key": ended["run_key"], "name": name, "dir": tmp / "nav" / name}
                judge(via_api, SCENE_RUN["goal"], "scene mode through Mission Control's API")
                observatory(via_api, "scene", "scene", "scene mode through Mission Control's API")
                tally.setdefault(engine, []).append("scene via the API")
    finally:
        if locals().get("srv") is not None:
            srv.shutdown()
            srv.server_close()
        if locals().get("mc") is not None:
            mc.close()
        if runner is not None and runner.poll() is None:
            runner.terminate()
            try:
                runner.wait(timeout=15)
            except subprocess.TimeoutExpired:
                runner.kill()
        for h in (locals().get("host_b"), locals().get("host_a")):
            if h is not None:
                try:
                    simhost.down(h)
                except Exception as exc:        # noqa: BLE001 - said; the next engine starts its own
                    print(f"simhost.down: {exc}")


engines = [ARGS.engine] if ARGS.engine else ["kinematic"]
if not ARGS.engine:
    if not MESHES.is_file():
        print(f"SKIP mujoco: no meshes in {MESHES.parent} (make ldraw-fetch robots-lego builds them): only the kinematic engine was run")
    elif not list((NXT_PROJECT / ".venv").glob("lib/python*/site-packages/mujoco")):
        print("SKIP mujoco: nxt-web's venv has no mujoco (make nxt-sync): only the kinematic engine was run")
    else:
        engines.append("mujoco")
for e in engines:
    prove(e)
print(f"runs that reached their goal by the truth: {tally}")
finish("NXT NAVIGATOR IN A SIMULATOR")
