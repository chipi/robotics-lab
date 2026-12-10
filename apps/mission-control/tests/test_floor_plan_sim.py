"""RFC-0040 step S4's acceptance: a floor plan of the simulated apartment imported BY HAND through the page, then a goal planned on it as a prior map in the
simulator, recorded, and read in the Observatory.

    cd apps/mission-control && uv run python tests/test_floor_plan_sim.py [--engine kinematic|mujoco] [--keep] [--shot FILE]
    scripts/sim-lock -- sh -c 'cd apps/mission-control && uv run --frozen python tests/test_floor_plan_sim.py --engine mujoco'     (MuJoCo: through the lock)

The stack is test_nxt_navigator_sim.py's: nxt-web --sim in the apartment, `lego-connect` in front of it, `lab-nav-server` (the runner with the truth) and the
navigator under it, all on free loopback ports and stopped by pid. Mission Control is this process, served on a port of 8891-8899, with a state folder. The
operator is a headless Chromium driven by drive_floor_plan_sim.py in the Observatory's environment (the page tests'): it makes a site, chooses the picture,
clicks the length, the origin and a point inside, says 8 m, places the map at the scene's corner by hand, makes it the default, picks it in the Goal panel's Map
choice, places the NXT at (-0.4, 2.3) facing north, sets the goal (1.0, 2.0) across the bedroom's wall and presses Run now.

What is checked, against the simulator's truth and the Observatory's own reader: the run Mission Control tracked ended `reached`, as expected, with
`conditions.map` the stored map; the runner's truth log ends within the profile's reached_m of the goal and its guard finds no contact; the first plan goes
through the door gap the floor plan has (a free grid goes straight at y 2.0 across the wall) and never enters the stairs the plan drew; the run's `map` event
says mode prior, source floor_plan and the sha256 of the stored pair; the Observatory's catalog loads it and its CLI lists it. The floor plan's own cells are
compared with what the scene converter makes (the walls are the same where the scene has walls). Needs `make nxt-sync libs-sync control-sync observatory-sync`;
the MuJoCo engine needs the built meshes (`make robots-lego`)."""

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

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CONTROL = REPO / "apps" / "mission-control"
OBSERVATORY = REPO / "apps" / "observatory"
NXT_PROJECT = REPO / "apps" / "nxt-web"
SCENE_FILE = REPO / "scenes" / "apartment" / "scene.json"
REGISTRATION = REPO / "robots" / "nxt-shooterbot" / "registration.json"
MESHES = REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl"
ROBOT_FILES = {"kinematic": "robots.nxt-registered/nxt-1.json", "mujoco": "robots.nxt-mujoco/nxt-mj-1.json"}
KINDS = {"kinematic": "nxt-kinematic-sim", "mujoco": "nxt-mujoco-sim"}
GEOMETRY = {"kinematic": (0.03819718634205488, 0.4), "mujoco": (0.03819718634205488, 0.15986157215339955)}     # the simulator's own, as test_nxt_navigator_sim has them
START, GOAL = (-0.4, 2.3, math.pi / 2), (1.0, 2.0)
GOAL_WITHIN_S = 150
MAP_ID = "floor-plan-of-the-apartment"

ap = argparse.ArgumentParser()
ap.add_argument("--engine", choices=sorted(KINDS))
ap.add_argument("--keep", action="store_true")
ap.add_argument("--shot", help="a screenshot of the page after the run (the stored map under the robot's goal)")
ARGS = ap.parse_args()

for exe in (NXT_PROJECT / ".venv" / "bin" / "nxt-web", REPO / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect", REPO / "libs" / "navcore" / ".venv" / "bin" / "python",
            OBSERVATORY / ".venv" / "bin" / "python"):
    if not exe.is_file():
        print(f"FAIL {exe} is not there: make nxt-sync libs-sync observatory-sync builds it")
        sys.exit(1)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def control_port() -> int:
    for port in range(8891, 8900):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit("no free port in 8891-8899")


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


NXT_PROFILE = lab_robots.read_profile(REPO / "robots" / "nxt-shooterbot" / "profile.json", "sim")
SCENE = scenefile.load("apartment")
SCENE_RAW = json.loads(SCENE_FILE.read_text())
REACHED_M = float(NXT_PROFILE.evaluator.reached_m)
tally: dict = {}


def prove(engine: str) -> None:
    kind = KINDS[engine]
    tmp = Path(tempfile.mkdtemp(prefix="fs-"))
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
    host_file = tmp / "host.json"
    host_file.write_text(json.dumps({"host": 1, "kind": kind, "robot": "nxt-t", "state": str(tmp / "sim-state"),
                                     "nxt_web": {"url": f"http://127.0.0.1:{web}", "project": str(NXT_PROJECT), "gate": f"127.0.0.1:{gate}"},
                                     "scene": str(SCENE_FILE), "start": list(START), "params": None,
                                     "connector": {"sprocket_diameter_m": diameter, "track_width_m": width}}))
    host = simhost.load(host_file)

    def truth() -> tuple:
        with urllib.request.urlopen(f"http://127.0.0.1:{web}/api/sim/truth", timeout=5) as r:
            return tuple(json.loads(r.read())["pose"])

    runner = srv = mc = None
    try:
        simhost.reset(host)
        env = dict(os.environ, ROBOTICS_LAB_HOST=str(host_file), ROBOTICS_LAB_INSTALLATION=str(installed))
        runner = subprocess.Popen([sys.executable, "-m", "labrunner.navapi", "--robot", "nxt-shooterbot", "--listen", nav_address, "--data", str(obs), "--out", str(tmp / "nav"),
                                   "--scene", "apartment"], env=env, stdout=open(tmp / "runner.log", "w"), stderr=subprocess.STDOUT)
        up = None
        end = time.monotonic() + 90
        while time.monotonic() < end and runner.poll() is None and up is None:
            try:
                up = rpc(nav_address, "hello", timeout=3)
            except (OSError, ValueError):
                time.sleep(0.3)
        check(f"{engine}: the runner's navigator for the NXT is up", up and up["name"] == "navcore-nav-server", (up, (tmp / "runner.log").read_text()[-400:]))
        t0 = wait_for(lambda: truth(), 30)
        check(f"{engine}: the simulator stands at the start (-0.4, 2.3) facing north", t0 and math.dist(t0[:2], START[:2]) < 0.05, t0)

        mc = MissionControl([RobotConfig(json.loads((CONTROL / ROBOT_FILES[engine]).read_text()))], state_dir=tmp / "mc-state")
        rt = next(iter(mc.robots.values()))
        mc.start()
        port = control_port()
        srv = serve(mc, "127.0.0.1", port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        check(f"{engine}: Mission Control (port {port}) sees the NXT online", wait_for(lambda: rt.online(), 40), rt.status)

        # ---- the operator, in the page ----------------------------------------------------------------------------------------------------
        plan_file, out = tmp / "apartment-plan.png", tmp / "page.json"
        drive = [ "uv", "run", "--frozen", "python", str(HERE / "drive_floor_plan_sim.py"), base, rt.cfg.id, str(plan_file), str(out)] + ([ARGS.shot] if ARGS.shot else [])
        dev = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
        dev[installation.ENV] = str(installed)
        dev["PYTHONPATH"] = os.pathsep.join(str(REPO / p) for p in ("apps/mission-control/src", "libs/gate/src", "libs/missions/src"))
        t = time.monotonic()
        done = subprocess.run(drive, cwd=OBSERVATORY, env=dev, capture_output=True, text=True, timeout=GOAL_WITHIN_S + 400)
        print(f"{engine}: the page took {time.monotonic() - t:.0f} s", flush=True)
        if done.returncode != 0:
            print("the page driver's stderr:\n" + done.stderr[-3000:], flush=True)
        page = json.loads(out.read_text()) if out.is_file() else {}
        check(f"{engine}: the page drove the whole import and the run ({done.returncode})", done.returncode == 0 and page.get("state"), (done.stdout[-600:], done.stderr[-1500:]))
        print(f"{engine}: the page said: preview '{page.get('preview')}'; map choice {page.get('map_choice')!r}; state {page.get('state')!r}", flush=True)
        check(f"{engine}: the page logged no error", page.get("errors") == [], page.get("errors"))

        # ---- the stored map and the run, as the server has them ---------------------------------------------------------------------------
        def api(path):
            with urllib.request.urlopen(base + "/api/v1" + path, timeout=20) as r:
                return json.loads(r.read())

        m = api(f"/sites/the-apartment/maps/{MAP_ID}")["map"]
        yaml_path = tmp / "mc-state" / "site-maps" / m["sha256"] / "map.yaml"
        pair = gridfile.read(yaml_path, sha256=m["sha256"])
        print(f"{engine}: the imported map {m['id']} sha256 {m['sha256']} ({m['width']} x {m['height']} at {m['resolution_m']} m, anchor {m['anchor']}, source {m['source']})", flush=True)
        check(f"{engine}: the stored map is a floor plan, placed by hand at the scene's corner, the site's default",
              m["source"] == "floor_plan" and m["anchor"] == {"x": -4.0, "y": -3.0, "yaw": 0.0, "by": "hand"} and m["default"] is True and m["original"]["name"] == "apartment-plan.png", m)
        scene_grid = scenemap.to_grid(SCENE, 0.05, 0.12)

        def scene_cell(x, y):
            i, j = int((x - scene_grid["origin"][0]) / 0.05 + 1e-9), int((y - scene_grid["origin"][1]) / 0.05 + 1e-9)
            return scene_grid["cells"][j * scene_grid["width"] + i]

        def plan_cell(x, y):
            i, j = int((x - m["anchor"]["x"] - pair.origin[0]) / pair.resolution_m + 1e-9), int((y - m["anchor"]["y"] - pair.origin[1]) / pair.resolution_m + 1e-9)
            return pair.cells[j * pair.width + i]

        def in_wall(x, y):
            return any(b["z1"] >= 1.5 and abs(x - b["cx"]) <= b["hx"] and abs(y - b["cy"]) <= b["hy"] for b in SCENE_RAW["boxes"])

        def near_stairs(x, y, m=0.06):
            st = SCENE.drops[0]
            return st["x0"] - m <= x <= st["x1"] + m and st["y0"] - m <= y <= st["y1"] + m

        walls = [(x / 40.0, y / 40.0) for x in range(-155, 156, 2) for y in range(-115, 116, 2) if in_wall(x / 40.0, y / 40.0)]
        wall_hit = sum(1 for x, y in walls if plan_cell(x, y) == "#") / len(walls)
        stray = [(x, y) for x in [i / 10.0 for i in range(-39, 40)] for y in [j / 10.0 for j in range(-29, 30)]
                 if plan_cell(x, y) == "#" and scene_cell(x, y) == "." and not near_stairs(x, y)]
        check(f"{engine}: the imported plan has the scene's walls: {wall_hit:.1%} of {len(walls)} sampled points inside a wall box are occupied cells of the plan; and no occupied cell of the plan "
              f"stands where the scene's own map for the NXT is free ({len(stray)} found)", wall_hit > 0.97 and not stray, (wall_hit, stray[:3]))
        runs = api("/goal-runs?robot=" + rt.cfg.id)["runs"]
        run = runs[0] if runs else {}
        print(f"{engine}: goal run {run.get('id')} state {run.get('state')} run_key {run.get('run_key')} conditions {run.get('conditions')}", flush=True)
        check(f"{engine}: Mission Control's goal run ended `reached`, as expected, planned on the stored map (conditions.map_mode prior, map {MAP_ID}), with the robot placed at the start",
              run.get("state") == "reached" and run.get("as_expected") is True and run["conditions"].get("map_mode") == "prior" and run["conditions"].get("map") == MAP_ID
              and (run.get("run_key") or "").startswith("nxt-shooterbot/apartment/"), run)
        name = (run.get("run_key") or "/").split("/")[-1]
        rdir = tmp / "nav" / name
        wait_for(lambda: (rdir / "runner.json").is_file(), 30)
        samples_t = jsonl(rdir / "truth.jsonl")
        poses = [s["pose"] for s in samples_t]
        final = truth()
        check(f"{engine}: by the simulator's truth: {len(samples_t)} samples, the last within {REACHED_M} m of the goal {GOAL}; nxt-web's truth now says the same",
              len(samples_t) >= 20 and math.dist(poses[-1][:2], GOAL) <= REACHED_M and math.dist(final[:2], GOAL) <= REACHED_M, (len(samples_t), poses[-1:] , final))
        g = truthguard.TruthGuard([{"name": "contact"}, {"name": "drop_clearance", "m": float(NXT_PROFILE.evaluator.drop_margin_m)}], profile=NXT_PROFILE, scene=SCENE)
        broken = next(((s["pose"], b) for s in samples_t if (b := g.check(tuple(s["pose"]), s.get("z") or 0.0))), None)
        check(f"{engine}: the runner's truth guard finds no contact and no drop approached along the whole track", broken is None, broken)
        rows = jsonl(rdir / "ticks.jsonl")
        plan = next((r for r in rows if r.get("event") == "plan"), None)
        through = plan and [p for p in plan["path"] if abs(p[0] - 0.5) < 0.08]
        check(f"{engine}: the first plan, from the placed start, goes through the door gap the floor plan has (at the wall x 0.5, y between 1.5 and 2.2): a free grid goes straight across at y 2.0",
              plan and through and all(1.5 < p[1] < 2.2 for p in through), plan and (plan["pose"], through[:3]))
        stairs = SCENE.drops[0]
        check(f"{engine}: the truth's track never enters the stairs (the plan drew them: a drop-blind robot, kept out by the map)",
              not [p for p in poses if stairs["x0"] <= p[0] <= stairs["x1"] and stairs["y0"] <= p[1] <= stairs["y1"]])

        # ---- the Observatory --------------------------------------------------------------------------------------------------------------
        cat = Catalog(obs, index=tmp / "index.sqlite")
        loaded = cat.get(run["run_key"])
        recs = mcapio.read(keys.run_dir(obs, run["run_key"]), keep_raw=True)
        bad, last = [], 0.0
        for t_, kind_, p_ in recs:
            err = validate.check(t_, kind_, p_, last)
            if err:
                bad.append((kind_, err))
            last = max(last, t_)
        maps = [p_["raw"] for _, k, p_ in recs if k == "event" and p_.get("kind") == "map"]
        print(f"{engine}: the run's map event: {json.dumps({k: maps[0].get(k) for k in ('mode', 'source', 'sha256', 'frame', 'anchor')}) if maps else None}", flush=True)
        check(f"{engine}: the Observatory's catalog loads the run (robot nxt-shooterbot, ended, no reject) and runfile's validator takes every record",
              loaded is not None and loaded.data.run["robot"]["name"] == "nxt-shooterbot" and loaded.data.run["status"] == "ended" and loaded.data.run["rejects"] == 0 and not bad,
              loaded and (loaded.data.run["rejects"], loaded.data.run["first_error"], bad[:2]))
        check(f"{engine}: its map record, once: mode prior, source floor_plan, the stored pair's sha256, in the site frame, the anchor the operator placed",
              len(maps) == 1 and maps[0]["mode"] == "prior" and maps[0]["source"] == "floor_plan" and maps[0]["sha256"] == m["sha256"] and maps[0].get("frame") == "site"
              and (maps[0].get("anchor") or {}).get("x") == -4.0 and (maps[0].get("anchor") or {}).get("y") == -3.0, maps)
        dev.update(OBSERVATORY_DATA=str(obs), MINIVIEW_DATA=str(obs), OBSERVATORY_INDEX=str(tmp / "cli-index.sqlite"), MINIVIEW_INDEX=str(tmp / "cli-index.sqlite"))     # the scratch folder's own index, never the operator's
        subprocess.run(["uv", "run", "--frozen", "observatory", "--data", str(obs), "index"], cwd=OBSERVATORY, env=dev, capture_output=True, text=True, timeout=120)
        cli = subprocess.run(["uv", "run", "--frozen", "observatory", "--data", str(obs), "runs", "apartment", "--json"], cwd=OBSERVATORY, env=dev, capture_output=True, text=True, timeout=120)
        listed = json.loads(cli.stdout) if cli.returncode == 0 and cli.stdout.strip().startswith(("[", "{")) else None
        text = json.dumps(listed)
        check(f"{engine}: the Observatory's own CLI lists the run under the apartment: robot nxt-shooterbot, the run's name {name}", listed is not None and "nxt-shooterbot" in text and name in text, (cli.returncode, cli.stderr[-300:], text[:300]))
        tally[engine] = {"map": m["id"], "sha256": m["sha256"], "run_key": run["run_key"], "goal_run": run["id"], "state": run["state"]}
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        if mc is not None:
            mc.close()
        if runner is not None and runner.poll() is None:
            runner.terminate()
            try:
                runner.wait(timeout=15)
            except subprocess.TimeoutExpired:
                runner.kill()
        try:
            simhost.down(host)
        except Exception as exc:        # noqa: BLE001 - said
            print(f"simhost.down: {exc}")


engines = [ARGS.engine] if ARGS.engine else ["kinematic"]
for e in engines:
    if e == "mujoco" and not MESHES.is_file():
        print(f"SKIP mujoco: no meshes in {MESHES.parent} (make robots-lego)")
        continue
    prove(e)
print(f"acceptance: {json.dumps(tally)}")
finish("FLOOR PLAN IMPORTED BY HAND AND PLANNED ON IN THE SIMULATOR")
