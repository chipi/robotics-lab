"""The EV3 base's navigator, end to end in MuJoCo (RFC-0038 step 11, as test_nxt_navigator_sim.py is for the NXT): the runner in front of the core's navigator, the
EV3 gate on a simulated brick (ev3_sim.py) and the LEGO connector under it (simhost, the host kind mujoco, gate program ev3-gate, with a connector block), and a goal judged by the simulator's truth.

    cd apps/mission-control && uv run python tests/test_ev3_navigator_sim.py [--keep]

The processes, all started here on free loopback ports and stopped by pid at the end: ev3_sim.py in the apartment and `lego-connect` in front of
it (simhost's `reset`), `lab-nav-server` (outpost_runner.navapi) and, under it, the navigator the EV3's registration names (`python -m navcore.generic`). This process
is the client of the navigator API (the duck's `DuckNavigatorClient`, which Mission Control's adapters make for it). Nothing of the duck is started or read.

One run per goal, each on a freshly reset simulator: the scene mode (the robot at (0, 2.3), the goal at (1.0, 2.3) across the bedroom's wall: through the door gap),
and a prior map (a floor plan as a file of its own). The free box is refused (the apartment has stairs the EV3 cannot sense). "Reached" is the simulator's truth, not
the navigator's belief: the runner's truth log (the simulator's `/api/sim/truth`, on a port of its own) ends within the profile's evaluator.reached_m of the goal, the runner's truth guard finds no
contact and no drop approached, and, at the end, the heading the connector took from the gyro is the truth's within 0.1 rad. Each run is read back as the
Observatory reads it (runfile.catalog): range frames, the wheels' joints, no reject, the map record.
Needs apps/nxt-web (make nxt-sync), libs/legoconnect and libs/navcore (make libs-sync) and the built meshes (make ldraw-fetch robots-lego); without them it says SKIP."""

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
import time
import urllib.request
from pathlib import Path

from common import check, finish

import outpost_host
from outpost_runner import guard as truthguard
from outpost_runner import robots as lab_robots
from mission_control.duck import DuckNavigatorClient
from runfile import gridfile, installation, keys, mcapio, scenefile, scenemap, validate
from runfile.catalog import Catalog
from runfile.navcontract import ENDS

REPO = Path(__file__).resolve().parents[3]
NXT_PROJECT = REPO / "apps" / "nxt-web"
SCENE_FILE = REPO / "scenes" / "apartment" / "scene.json"
REGISTRATION = REPO / "robots" / "ev3-base" / "registration.json"
MESHES = REPO / "robots" / "ev3-base" / "meshes" / "chassis_collision.stl"
# the wheels' geometry the model's own tachos imply (the truth port's /api/sim/geometry, measured on the model: a turn on the spot), given to the connector as a robot's
# calibration would give it; it is the simulation's, not a measurement of a brick
GEOMETRY = (0.056002, 0.11389471044356042)
SCENE_RUN = {"start": (0.0, 2.3, math.pi / 2), "goal": (1.0, 2.3)}
PRIOR_RUN = {"start": (-0.4, 2.3, math.pi / 2), "goal": (1.0, 2.0)}
GOAL_WITHIN_S = 150
HEADING_TOL_RAD = 0.1
MAX_TURN_FLIPS = 15

ap = argparse.ArgumentParser()
ap.add_argument("--keep", action="store_true", help="keep the working folders to read after a failure")
ARGS = ap.parse_args()

if not MESHES.is_file():
    print(f"SKIP the EV3 navigator in MuJoCo: no meshes in {MESHES.parent} (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)
for exe in (NXT_PROJECT / ".venv" / "bin" / "python", REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect", REPO / "libs" / "navcore" / ".venv" / "bin" / "python"):
    if not exe.is_file():
        print(f"FAIL {exe} is not there: make nxt-sync libs-sync builds it")
        sys.exit(1)
if not list((NXT_PROJECT / ".venv").glob("lib/python*/site-packages/mujoco")):
    print("SKIP the EV3 navigator in MuJoCo: nxt-web's venv has no mujoco (make nxt-sync)")
    sys.exit(0)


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
    """The complete lines of a file the navigator may still be writing."""
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


PROFILE = lab_robots.read_profile(REPO / "robots" / "ev3-base" / "profile.json", "sim")
SCENE = scenefile.load("apartment")
REACHED_M = float(PROFILE.evaluator.reached_m)
tmp = Path(tempfile.mkdtemp(prefix="en-"))           # short: a unix socket path is limited to ~100 bytes
if not ARGS.keep:
    atexit.register(shutil.rmtree, tmp, True)
else:
    print(f"working in {tmp}", flush=True)
obs = tmp / "obs"
gate, truth_port, nav_port = free_port(), free_port(), free_port()
nav_address = f"127.0.0.1:{nav_port}"
installed = tmp / "installation.json"
installed.write_text(json.dumps({"installation": 1, "robots": {"ev3-base": {
    "registration": str(REGISTRATION), "variant": "sim", "placement": "workstation", "navigator": nav_address,
    "connections": {"ev3-gate": f"127.0.0.1:{gate}"}}}}))
os.environ[installation.ENV] = str(installed)
os.environ.update(OBSERVATORY_DATA=str(obs))
tally: list = []


def host_for(start: tuple):
    file = tmp / f"host-{round(start[0] * 10)}-{round(start[1] * 10)}.json"
    file.write_text(json.dumps({"host": 1, "kind": "mujoco", "robot": "ev3-t", "state": str(tmp / "sim-state"),
                                "gate_program": "ev3-gate", "gate": f"127.0.0.1:{gate}", "truth_port": truth_port, "project": str(NXT_PROJECT), "scene": str(SCENE_FILE), "start": list(start),
                                "connector": {"sprocket_diameter_m": GEOMETRY[0], "track_width_m": GEOMETRY[1]}}))
    return file, outpost_host.load(file)


def truth() -> tuple:
    with urllib.request.urlopen(f"http://127.0.0.1:{truth_port}/api/sim/truth", timeout=10) as r:
        return tuple(json.loads(r.read())["pose"])


def floor_plan(folder: Path) -> tuple:
    g = scenemap.to_grid(SCENE, 0.05, 0.12)
    yaml = gridfile.write(folder, "floor-plan", g["cells"], g["width"], g["height"], g["res_m"], tuple(g["origin"]))
    return yaml, gridfile.read(yaml)


runner = None
host_a = host_b = None
try:
    file_a, host_a = host_for(SCENE_RUN["start"])
    outpost_host.reset(host_a)
    env = dict(os.environ, ROBOTICS_LAB_HOST=str(file_a), OUTPOST_INSTALLATION=str(installed))
    runner = subprocess.Popen([sys.executable, "-m", "outpost_runner.navapi", "--robot", "ev3-base", "--listen", nav_address, "--data", str(obs),
                               "--out", str(tmp / "nav"), "--scene", "apartment"], env=env, stdout=open(tmp / "runner.log", "w"), stderr=subprocess.STDOUT)
    up = None
    end = time.monotonic() + 90
    while time.monotonic() < end and runner.poll() is None and up is None:
        try:
            up = rpc(nav_address, "hello", timeout=3)
        except (OSError, ValueError):
            time.sleep(0.3)
    check("lab-nav-server is up for the EV3 (its registration names a navigator: no 501, no exit): the core's server, contract 1.12, a robot that senses no drops",
          up and up["contract"] == "1.12" and up["name"] == "navcore-nav-server" and up["senses"] == {"drops": False}, (up, runner.poll(), (tmp / "runner.log").read_text()[-600:]))
    nav = DuckNavigatorClient(nav_address)

    def drive(spec: dict) -> dict:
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
        samples = jsonl(run["dir"] / "truth.jsonl")
        poses = [s["pose"] for s in samples]
        end_pose = poses[-1] if poses else None
        final = truth()
        g = truthguard.TruthGuard([{"name": "contact"}, {"name": "drop_clearance", "m": float(PROFILE.evaluator.drop_margin_m)}], profile=PROFILE, scene=SCENE)
        broken = next(((s["pose"], b) for s in samples if (b := g.check(tuple(s["pose"]), s.get("z") or 0.0))), None)
        runner_json = json.loads((run["dir"] / "runner.json").read_text())
        check(f"{label}: the navigator ended the goal `reached`", run["status"].get("state") == "reached", run["status"])
        check(f"{label}: by the simulator's truth: {len(samples)} samples, the last within {REACHED_M} m (the profile's evaluator.reached_m) of the goal {goal}, "
              f"and the gate's truth now says the same ({math.dist(final[:2], goal):.2f} m)",
              len(samples) >= 20 and end_pose is not None and math.dist(end_pose[:2], goal) <= REACHED_M and math.dist(final[:2], goal) <= REACHED_M,
              (len(samples), end_pose, final))
        check(f"{label}: the runner's truth guard (contact by the footprint, a drop within {PROFILE.evaluator.drop_margin_m} m) finds nothing along the whole track",
              broken is None, broken)
        check(f"{label}: the run's own record is the runner's: truth samples taken and copied, the clock rule has nothing to say",
              runner_json["truth_samples"] == len(samples) and runner_json["no_verdict"] is None and runner_json["evaluator_truth"]["available"] is True,
              (runner_json["truth_samples"], runner_json["no_verdict"]))
        turns = [r["vyaw"] for r in jsonl(run["dir"] / "ticks.jsonl") if "vyaw" in r and "t" in r and abs(r["vyaw"]) > 1.0]
        flips = sum(1 for x, y in zip(turns, turns[1:]) if (x > 0) != (y > 0))
        check(f"{label}: it does not turn left and right by turns: the turn rate changed sign {flips} times (at most {MAX_TURN_FLIPS}; the first profile, at 4.2 rad/s with "
              f"a 15 degree pivot band and a loop gain of 8, did it 24 to 58 times and missed its goal in two runs of four)", flips <= MAX_TURN_FLIPS, flips)
        return {"samples": samples, "runner": runner_json}

    def observatory(run: dict, mode: str, source: str, label: str, samples: list) -> list:
        cat = Catalog(obs, index=tmp / f"index-{run['name']}.sqlite")
        loaded = cat.get(run["key"])
        recs = mcapio.read(keys.run_dir(obs, run["key"]), keep_raw=True)
        bad, last = [], 0.0
        for t, kind_, p in recs:
            err = validate.check(t, kind_, p, last)
            if err:
                bad.append((kind_, err))
            last = max(last, t)
        maps = [p["raw"] for _, k, p in recs if k == "event" and p.get("kind") == "map"]
        ranges = [p for _, k, p in recs if k == "range_frame"]
        check(f"{label}: the Observatory's catalog loads the run: robot ev3-base, ended, no reject, {len(ranges)} range frames as a sensors.range stream, none of depth",
              loaded is not None and loaded.data.run["robot"]["name"] == "ev3-base" and loaded.data.run["status"] == "ended" and loaded.data.run["rejects"] == 0
              and len(loaded.data.ranges) == len(ranges) >= 20 and next((s["count"] for s in loaded.data.run["streams"] if s["id"] == "sensors.range"), None) == len(ranges)
              and not any(k == "depth_frame" for _, k, _ in recs), loaded and (loaded.data.run["rejects"], loaded.data.run["first_error"]))
        check(f"{label}: runfile's validator takes every record of it", not bad, bad[:2])
        check(f"{label}: its map record, once, says mode {mode}, source {source}", len(maps) == 1 and maps[0]["mode"] == mode and maps[0]["source"] == source, maps)
        seen = {}
        for _, k, p in recs:
            if k == "signals":
                for name, value in (p.get("values") or {}).items():
                    seen.setdefault(name, []).append(value)
        check(f"{label}: the run has the wheels' joints the EV3 measures, in radians, and both moved; no idler, no caster",
              {"joint_left", "joint_right"} <= set(seen) and not any(n in seen for n in ("joint_caster", "joint_shooter"))
              and max(seen["joint_left"]) - min(seen["joint_left"]) > 1.0 and max(seen["joint_right"]) - min(seen["joint_right"]) > 1.0
              and {"joint_left", "joint_right"} <= {s_["name"] for s_ in recs[0][2]["signals"]}, {n: (min(v), max(v)) for n, v in seen.items() if n.startswith("joint_")})
        ticks = [p for _, k, p in recs if k == "tick" and p.get("truth") and p.get("belief")]
        offsets = [wrap((p["belief"][2] - p["truth"][2]) - (ticks[0]["belief"][2] - ticks[0]["truth"][2])) for p in ticks]
        check(f"{label}: at rest at the end the belief's heading is the truth's, from the gyro (their offset from the first tick's under {HEADING_TOL_RAD} rad: {abs(offsets[-1]):.3f}; "
              f"in a turn the pair is skewed by the sample times, so only the end is judged)", len(offsets) >= 20 and abs(offsets[-1]) < HEADING_TOL_RAD, offsets[-3:])
        return recs

    t0 = wait_for(lambda: truth(), 30)
    check("the simulator stands at the scene run's start (0, 2.3) facing north", t0 and math.dist(t0[:2], SCENE_RUN["start"][:2]) < 0.05, t0)
    spec = {"kind": "point", "params": {"x": SCENE_RUN["goal"][0], "y": SCENE_RUN["goal"][1]}, "budget": {"minutes": 3},
            "conditions": {"done_when": {"within_s": GOAL_WITHIN_S}, "guardrails": []}, "goal_run": {"id": 10, "name": "scene map"},
            "start_pose": dict(zip(("x", "y", "yaw"), SCENE_RUN["start"])), "map_mode": "scene"}
    run = drive(spec)
    check("scene mode: the goal started (a run key under ev3-base/apartment, the robot placed at the start pose)",
          run["started"].get("run_key") and run["started"]["run_key"].startswith("ev3-base/apartment/"), (run["started"], run["status"]))
    if run.get("dir"):
        ev = judge(run, SCENE_RUN["goal"], "scene mode")
        rows = jsonl(run["dir"] / "ticks.jsonl")
        plan = next((r for r in rows if r.get("event") == "plan"), None)
        through = plan and [p for p in plan["path"] if abs(p[0] - 0.5) < 0.08]
        check("scene mode: the first plan goes through the door gap (at the wall, x 0.5, its y is between 1.5 and 2.1); a free grid goes straight at 2.3",
              plan and through and all(1.5 < p[1] < 2.1 for p in through), plan and (plan["pose"], through[:3]))
        stairs = SCENE.drops[0]
        inside = [p for p in (s["pose"] for s in ev["samples"]) if stairs["x0"] <= p[0] <= stairs["x1"] and stairs["y0"] <= p[1] <= stairs["y1"]]
        check("scene mode: the truth's track never enters the stairs (a drop the EV3 cannot sense: the scene's map kept it out)", not inside, inside[:2])
        recs = observatory(run, "scene", "scene", "scene mode", ev["samples"])
        official = recs[0][2].get("map") or {}
        check("scene mode: the runner's own record names the mode and the scene", official.get("mode") == "scene" and official.get("scene") == "apartment", official)
        tally.append(("scene", run["started"]["run_key"]))
    before_goals = rpc(nav_address, "runner.status")["goals"]

    t1 = truth()
    free = {k: v for k, v in spec.items() if k != "map_mode"}
    asked = rpc(nav_address, "goal.start", {**free, "goal_run": {"id": 11, "name": "free box"}})
    check("the free box: a goal that names no map, for the EV3 on the apartment (stairs it cannot sense), is refused as free_box_blind_hazard, naming the robot and the stairs",
          isinstance(asked, dict) and asked.get("error", {}).get("code") == "free_box_blind_hazard" and "ev3-base" in asked["error"]["message"]
          and "stairs" in asked["error"]["message"] and "map_mode: scene" in asked["error"]["message"], asked)
    time.sleep(1.0)
    check(f"... nothing started and nothing moved: the runner counts the same goals ({before_goals}), the robot is where it was (within 2 cm)",
          rpc(nav_address, "runner.status")["goals"] == before_goals and math.dist(t1[:2], truth()[:2]) < 0.02, (rpc(nav_address, "runner.status")["goals"], t1, truth()))

    file_b, host_b = host_for(PRIOR_RUN["start"])
    outpost_host.reset(host_b)
    t0 = wait_for(lambda: truth(), 30)
    check("the simulator stands at the prior-map run's start (-0.4, 2.3) facing north (a new gate at that pose)", t0 and math.dist(t0[:2], PRIOR_RUN["start"][:2]) < 0.05, t0)
    yaml, pair = floor_plan(tmp / "floor-plan")
    spec = {"kind": "point", "params": {"x": PRIOR_RUN["goal"][0], "y": PRIOR_RUN["goal"][1]}, "budget": {"minutes": 3},
            "conditions": {"done_when": {"within_s": GOAL_WITHIN_S}, "guardrails": []}, "goal_run": {"id": 20, "name": "prior map"},
            "start_pose": dict(zip(("x", "y", "yaw"), PRIOR_RUN["start"])),
            "map": {"path": str(yaml), "sha256": pair.sha256, "source": "floor_plan", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}}
    run = drive(spec)
    check("prior map: the goal started, a floor plan named as its map", run["started"].get("run_key"), (run["started"], run["status"]))
    if run.get("dir"):
        ev = judge(run, PRIOR_RUN["goal"], "prior map")
        rows = jsonl(run["dir"] / "ticks.jsonl")
        plan = next((r for r in rows if r.get("event") == "plan"), None)
        through = plan and [p for p in plan["path"] if abs(p[0] - 0.5) < 0.08]
        check("prior map: the first plan goes through the door gap the floor plan has: the plan is the file's, not a free grid's", plan and through and all(1.5 < p[1] < 2.1 for p in through),
              plan and (plan["pose"], through[:3]))
        observatory(run, "prior", "floor_plan", "prior map", ev["samples"])
        tally.append(("prior", run["started"]["run_key"]))
    held = rpc(nav_address, "runner.status")["truth_connections"]
    check("the navigator never connected to the truth (ADR-0022, ADR-0040 decision 8): the referee counted its connections to the truth port after every goal step "
          f"and the most it saw was 0 ({held})", held["checks"] > 0 and held["max"] == 0, held)
finally:
    if runner is not None and runner.poll() is None:
        runner.terminate()
        try:
            runner.wait(timeout=15)
        except subprocess.TimeoutExpired:
            runner.kill()
    for h in (host_b, host_a):
        if h is not None:
            try:
                outpost_host.down(h)
            except Exception as exc:        # noqa: BLE001 - said, the run is over
                print(f"outpost_host.down: {exc}")

print(f"runs that reached their goal by the truth: {tally}")
finish("EV3 NAVIGATOR IN MUJOCO")
