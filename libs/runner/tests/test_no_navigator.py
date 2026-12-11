"""A robot registered with no navigator (the NXT: no `payload`, no `navigator_api`) is refused by the runner's commands in one clear line,
naming the robot, before anything starts: lab-nav-server and lab-go used to die on `list(None)` (or, on the NXT's host file, on the
duck's `sockets`). The real registration of robots/nxt-shooterbot, a test installation and host file; nothing starts.
Run: cd libs/runner && uv run python tests/test_no_navigator.py"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

import outpost_host
from outpost_runner import remote, robots
from outpost_runner.navapi import NavRunner
from runfile import installation, scenefile, truthcopy

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="no-navigator-"))
atexit.register(shutil.rmtree, tmp, True)
REAL_REGISTRATION = REPO / "robots" / "nxt-shooterbot" / "registration.json"
# a robot registered with no navigator: the NXT's profile under a registration of its own, since the NXT's real one names a navigator now (step 10)
bare = tmp / "bare" / "registration.json"
bare.parent.mkdir()
bare.write_text(json.dumps({"registration": 1, "name": "nxt-shooterbot", "profile": str(REPO / "robots" / "nxt-shooterbot" / "profile.json")}))
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {"registration": str(bare)}}}))
(tmp / ".venv" / "bin").mkdir(parents=True)          # nxt-web's interpreter: the NXT kind's parse asks it whether MuJoCo imports
(tmp / ".venv" / "bin" / "python").write_text("#!/bin/sh\nexit 0\n")
(tmp / ".venv" / "bin" / "python").chmod(0o755)
host_file = tmp / "host.json"
host_file.write_text(json.dumps({"host": 1, "kind": "mujoco", "robot": "nxt-1", "state": str(tmp / "state"),
                                 "gate_program": "nxt-web", "gate": "127.0.0.1:2", "truth_port": 1, "project": str(tmp), "scene": str(REPO / "scenes" / "apartment" / "scene.json"),
                                 "start": [0, 2, 1.5707963], "params": None}))
os.environ[installation.ENV] = str(inst)
robots.select("nxt-shooterbot")
host = outpost_host.load(host_file)
# a duck-style host (sockets, no truth), as the runner's own tests stand one in: on it the runner got as far as `list(None)`
duckish = types.SimpleNamespace(kind="pollen-duck-sim", truth_port=None, microduck_rl=None, source=host_file, sockets={k: tmp / f"{k}.sock" for k in ("robot", "depth", "map", "gate", "camera")})


def refused(fn):
    try:
        fn()
    except SystemExit as e:
        return str(e.code)
    return None


WHY = "robot 'nxt-shooterbot' has no navigator API"
for kind in ("NAVIGATOR_API", "PAYLOAD"):
    said = refused(lambda: robots.navigator_command(kind))
    check(f"{kind}: the registry's answer is a refusal that names the robot and says it has no navigator API, not a None", said is not None and WHY in said, said)

said = refused(lambda: NavRunner(duckish, tmp / "data", tmp / "out"))
check("lab-nav-server's runner refuses before it starts anything (no camera, no process, no output folder)", said is not None and WHY in said
      and not (tmp / "out").exists(), said)
said = refused(lambda: remote.Remote(duckish, tmp / "run", "apartment", "go-1", tmp / "data", "nxt-shooterbot/apartment/go-1", truthcopy.TruthLog(tmp / "t.jsonl")))
check("the payload's remote refuses the same way, not on list(None)", said is not None and WHY in said, said)

env = dict(os.environ, ROBOTICS_LAB_HOST=str(host_file))
for cmd in ([sys.executable, "-m", "outpost_runner.navapi", "--robot", "nxt-shooterbot", "--data", str(tmp / "d1"), "--out", str(tmp / "o1")],
            [sys.executable, "-m", "outpost_runner.go", "1", "1", "--robot", "nxt-shooterbot", "--miniview-data", str(tmp / "d2"), "--out", str(tmp / "o2")]):
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
    check(f"{cmd[2].rsplit('.', 1)[1]} on the command line: exit 1, one line naming the robot, no traceback",
          p.returncode == 1 and WHY in p.stderr and "Traceback" not in p.stderr, (p.returncode, p.stderr[-300:]))

# the payload's last act, a zero move, on a host that has no robot socket (the NXT's robot is not a Unix socket): nothing to send, nothing raised
try:
    remote.Remote._zero_move(types.SimpleNamespace(host=host))
    zeroed = None
except Exception as e:      # noqa: BLE001 - said by the check
    zeroed = f"{type(e).__name__}: {e}"
check("a host of a kind with no robot socket: the zero move does nothing, and raises nothing", zeroed is None, zeroed)

# the nxt kind's world for a real lab scene (RFC-0028 step 2): the scene's own file, nothing written, nothing started
apartment = scenefile.load("apartment")
check("the nxt host's world for the apartment (a runfile Scene) is its own scene.json, and nothing is written for it",
      outpost_host.world(host, apartment, tmp / "world-out") == REPO / "scenes" / "apartment" / "scene.json" and not (tmp / "world-out").exists()
      and not (tmp / "state").exists(), outpost_host.world(host, apartment))

# --- the NXT's real registration (RFC-0038 step 10): a navigator API, the core's, and still no payload (it takes no course) -------------------------
real_inst = tmp / "real-installation.json"
real_inst.write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {"registration": str(REAL_REGISTRATION)}}}))
os.environ[installation.ENV] = str(real_inst)
cmd = robots.navigator_command("NAVIGATOR_API")
check("the NXT's registration names the core's navigator API: navcore's own python, `-m navcore.generic`",
      cmd[1:] == ["-m", "navcore.generic"] and Path(cmd[0]) == (REPO / "robots" / "nxt-shooterbot" / "../../libs/navcore/.venv/bin/python"), cmd)
said = refused(lambda: robots.navigator_command("PAYLOAD"))
check("... and names no payload: a course for it is refused naming the robot", said is not None and "robot 'nxt-shooterbot' has no navigator API" in said
      and "payload" in said, said)

print("test_no_navigator", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
