"""SimRobot's server and its parameters (nxt_lab.world, nxt_lab.robot): WorldParams refuses what it does not know, the profile and the
world agree on the ultrasonic's cone, SimRobot is a FakeRobot as far as the web layer goes, and `nxt-web --sim` over HTTP, once, in real time
(MuJoCo, its one engine: needs the meshes `make ldraw-fetch robots-lego` builds, else it prints SKIP and says why; CI turns a SKIP into a
failure). The physics of SimRobot on the MuJoCo world is test_sim_mujoco.py's.
Run: make test-unit, or python apps/nxt-web/tests/test_sim.py from the repo."""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from nxt_lab.config import Config
from nxt_lab.robot import FakeRobot, SimRobot
from nxt_lab.world import WorldParams

failures = []
REPO = Path(__file__).resolve().parents[3]
NXT_DIR = Path(__file__).resolve().parents[1]
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


# ---- the same interface as FakeRobot -------------------------------------------------------------------------------
fake_api = {n for n in dir(FakeRobot) if not n.startswith("__")}
check("SimRobot has everything FakeRobot has", fake_api <= {n for n in dir(SimRobot)}, fake_api - set(dir(SimRobot)))
check("it is a fake as far as the web layer is concerned and names its link", SimRobot.fake and SimRobot.link == "sim")

# ---- parameters ----------------------------------------------------------------------------------------------------
profile_cone = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())["sensors"]["ultrasonic"]["fov_deg"]
check("the NXT's profile declares the cone this world reads across: range1d@1 asks the map about that cone (acceptance gap N7), so the two are one number",
      profile_cone == WorldParams().us_cone_deg, (profile_cone, WorldParams().us_cone_deg))
try:
    WorldParams.from_dict({"speed_m_s": 0.3, "warp": 9})
    check("an unknown parameter is refused", False)
except ValueError as exc:
    check("an unknown parameter is refused", "warp" in str(exc), exc)
try:
    WorldParams(us_cone_deg=200.0).validate()
    check("a cone of 200 degrees is refused", False)
except ValueError:
    check("a cone of 200 degrees is refused", True)
check("the speed is a parameter, not a constant in the code", WorldParams.from_dict({"speed_m_s": 0.6}).speed_m_s == 0.6)



if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP SimRobot's server on MuJoCo: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch robots-lego builds them)")
    sys.exit(1 if failures else 0)

# ---- the server: --sim over HTTP, once, in real time ----------------------------------------------------------------
def http(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


NXT_WEB = os.environ.get("NXT_WEB", str(NXT_DIR / ".venv" / "bin" / "nxt-web"))
tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, NXT_LAB_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs"), MINIVIEW_DATA=str(tmp / "obs"))
bad = subprocess.run([NXT_WEB, "--sim"], capture_output=True, text=True, env=env)
check("--sim without --world is refused", bad.returncode == 2 and "--world" in bad.stderr, bad.stderr[-120:])
bad = subprocess.run([NXT_WEB, "--sim", "--fake", "--world", str(APARTMENT)], capture_output=True, text=True, env=env)
check("--sim with --fake is refused", bad.returncode == 2, bad.stderr[-120:])

(tmp / "config.json").write_text(json.dumps(Config().to_dict()))
port = 9182
proc = subprocess.Popen([NXT_WEB, "--sim", "--world", str(APARTMENT), "--start", "0", "2", "90", "--port", str(port), "--gate-port", "0", "--config", str(tmp / "config.json")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
try:
    print("server:", proc.stdout.readline().strip())
    base = f"http://127.0.0.1:{port}"
    status = http(base, "/api/status")[1]
    check("status: connected, a fake, link sim, the deadman running",
          status["connected"] and status["fake"] and status["link"] == "sim" and status["deadman"]["running"], status)
    check("N2: status says what simulates it (the engine), and the brick is not named 'fake'",
          status.get("simulator") == {"engine": "mujoco"} and status["name"] != "fake", {k: status.get(k) for k in ("name", "simulator")})
    code, truth = http(base, "/api/sim/truth")
    check("GET /api/sim/truth: the model's pose and the wall clock, open without the lock (simhost's truth reader)",
          code == 200 and abs(truth["pose"][1] - 2.0) < 1e-3 and abs(truth["pose"][2] - math.pi / 2) < 1e-3
          and abs(truth["wall_ns"] - time.time_ns()) < 5e9, truth)
    session = http(base, "/api/lock", {"action": "acquire", "client": "sim-test"})[1]["session"]
    deadline = time.monotonic() + 8.0
    flag = None
    while time.monotonic() < deadline and not flag:
        http(base, "/api/drive", {"left": 100, "right": 100, "session": session})
        time.sleep(0.2)
        flag = (http(base, "/api/status")[1]["deadman"]["state"] or {}).get("obstacle_stop")
    status = http(base, "/api/status")[1]
    check("driving north at the wall over HTTP: the obstacle stop fires, from the world's distance", flag, status["deadman"]["state"])
    samples = http(base, "/api/live?since=0")[1]["samples"]
    check("the ultrasonic in the live samples is the world's, not the sine", samples and samples[-1]["sensors"]["4"]["value"] is not None
          and samples[-1]["sensors"]["4"]["value"] <= 15, samples[-1]["sensors"] if samples else None)
    # D5: what Mission Control reads from /api/status alone: the sampler's sensors by port, and why the brick stopped, held
    until = time.monotonic() + 3.0
    while time.monotonic() < until and not (http(base, "/api/status")[1]["stops"]["obstacle_stop"]):
        time.sleep(0.1)
    status = http(base, "/api/status")[1]
    check("status: the obstacle stop is held, and the ultrasonic is the world's distance, with its kind and age",
          status["stops"] == {"deadman_stop": False, "obstacle_stop": True} and status["sensors"]["4"]["kind"] == "ultrasonic"
          and status["sensors"]["4"]["value"] <= 15 and status["sensors"]["3"]["kind"] == "color" and status["sensors"]["3"]["value"] is None
          and 0 <= status["sensors_age_s"] < 2, (status["stops"], status["sensors"], status["sensors_age_s"]))
    # RFC-0038 section 3.4: the tracks' counts of the same sample, for the LEGO connector's dead reckoning (the world drove the tracks: they counted)
    check("status: the tacho counts by motor port, moving with the tracks", set(status["tacho"]) == {"A", "B", "C"}
          and status["tacho"]["B"] > 100 and status["tacho"]["C"] > 100, status["tacho"])
    http(base, "/api/stop", {"session": session})
    time.sleep(0.5)     # a sample in flight when STOP came may still note the old answer; the next one reads the brick's cleared flag
    check("STOP clears what was held", http(base, "/api/status")[1]["stops"] == {"deadman_stop": False, "obstacle_stop": False})
    fake =subprocess.Popen([NXT_WEB, "--fake", "--port", str(port + 1), "--gate-port", "0", "--config", str(tmp / "config.json")],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try:
        fake.stdout.readline()
        fstatus = http(f"http://127.0.0.1:{port + 1}", "/api/status")[1]
        check("N2: a plain --fake says no simulator, and its brick is the fake", "simulator" not in fstatus and fstatus["name"] == "fake", {k: fstatus.get(k) for k in ("name", "simulator")})
        check("outside --sim there is no truth: /api/sim/truth is a 404", http(f"http://127.0.0.1:{port + 1}", "/api/sim/truth")[0] == 404)
    finally:
        fake.terminate()
        fake.wait(timeout=5)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print("SIM", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
