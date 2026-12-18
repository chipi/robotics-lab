"""Which profile a robot runs on this machine (phase 5 step 1, outpost_runner.robots.profile_source): none named, the robot's own (no
--profile); a version's file; the version store's folder, its current version; and, the must-fail case, a named profile that does
not exist refuses the robot before any navigator process starts (no silent fallback). No robot's package: a stand-in registration.
Run: cd libs/runner && uv run python tests/test_profile_source.py"""

import atexit
import json
import os
import shutil
import tempfile
import types
from pathlib import Path

from outpost_runner import remote, robots
from outpost_runner.robots import ProfileSourceError, profile_source
from runfile import installation, scenefile
from runfile.profilestore import Store, resolve

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="profile-source-"))
atexit.register(shutil.rmtree, tmp, True)


def inst(robots_):
    p = tmp / f"installation-{len(list(tmp.glob('installation-*')))}.json"
    p.write_text(json.dumps({"installation": 1, "robots": robots_}))
    return installation.load(p)


profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3},
           "localisation": {"source": "mapd"},       # a live map: its goals never plan on the free box, which the runner refuses in a scene with stairs
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))

reg = tmp / "registration.json"
reg.write_text(json.dumps({"registration": 1, "name": "rover", "profile": "own.json", "payload": ["rover-payload"],
                           "navigator_api": ["rover-nav"]}))


def source(i):
    try:
        return profile_source("rover", i)
    except LookupError as e:
        return e


check("must fail: no installation file and no robot registered: no robot, no profile (said, not None)", isinstance(source(None), LookupError), source(None))
check("must fail: the installation names no profile for a registered robot: the registration's own, which is handed on "
      "as --profile", source(inst({"rover": {"registration": str(reg)}})) == own, source(inst({"rover": {"registration": str(reg)}})))
named = tmp / "named.json"
named.write_text(own.read_text())
check("the installation names a profile and a registration: the named profile wins",
      source(inst({"rover": {"registration": str(reg), "profile": str(named)}})) == named)
check("a version's file named: that file", profile_source("rover", inst({"rover": {"profile": str(own)}})) == own)

store = Store(tmp / "state" / "profiles")
store.seed("rover", own)
v2 = json.loads(own.read_text())
v2["locomotion"]["cruise_mps"] = 0.25
store.save("rover", v2)
folder = tmp / "state" / "profiles" / "rover"
check("the version store's folder named: the folder, handed on as it is (each run reads its current version then)",
      profile_source("rover", inst({"rover": {"profile": str(folder)}})) == folder)
check("the folder's current version, as a run reads it: version 2", resolve(folder) == folder / "2.json")
store.use("rover", 1)
check("going back in the store changes what the next run reads, with no runner restarted", resolve(folder) == folder / "1.json")
check("a version's file named is read as it is", resolve(own) == own)


def refused(i, why):
    try:
        profile_source("rover", i)
    except ProfileSourceError as e:
        return why in str(e), str(e)
    return False, "not refused"


ok, why = refused(inst({"rover": {"profile": str(tmp / "missing.json")}}), "does not exist: refused")
check("must fail: a named file that does not exist is refused, never the robot's own instead", ok, why)
empty = tmp / "state" / "profiles" / "empty"
empty.mkdir()
ok, why = refused(inst({"rover": {"profile": str(empty)}}), "has no version yet")
check("a version store with no version yet is refused", ok, why)
(folder / "current").write_text("9\n")
ok, why = refused(inst({"rover": {"profile": str(folder)}}), "cannot say its current version")
check("a store whose current names a missing version is refused", ok, why)

# the runner refuses before any navigator process starts
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["/bin/false"], SIM=tmp, PROFILE=own)
real_get, real_popen = robots.get, remote.subprocess.Popen
started = []
robots.get = lambda name=None: fake
remote.subprocess.Popen = lambda *a, **kw: started.append(a) or (_ for _ in ()).throw(AssertionError("a process was started"))
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
(tmp / "installation-missing.json").write_text(json.dumps({"installation": 1, "robots": {"rover": {"profile": str(tmp / "nope.json")}}}))
host = types.SimpleNamespace(sockets={"robot": tmp / "r.sock", "depth": tmp / "d.sock", "map": tmp / "m.sock"}, truth_port=1, kind="pollen-duck-sim", microduck_rl=None)
try:
    try:
        remote.Remote(host, tmp / "run", "apartment", "r1", tmp / "data", "rover/apartment/r1", truth_log=None)
        said = "no error"
    except ProfileSourceError as e:
        said = str(e)
finally:
    robots.get, remote.subprocess.Popen = real_get, real_popen
    os.environ.pop(installation.ENV, None)
check("must fail: a course's runner with a missing named profile refuses, and starts no navigator", "does not exist" in said
      and started == [] and not (tmp / "run").exists(), (said, started))

# --- the evaluator reads the version the navigator runs (the operator's decision e) ----------------------------------------
from runfile.profile import checksum  # noqa: E402

(folder / "current").write_text("2\n")
inst_file = tmp / "installation-store.json"
inst_file.write_text(json.dumps({"installation": 1, "robots": {"rover": {"profile": str(folder)}}}))
os.environ[installation.ENV] = str(inst_file)
robots.get = lambda name=None: fake
from outpost_runner import navapi  # noqa: E402 - its course modules read the robot (the stand-in) when imported
from outpost_runner.guard import TruthGuard  # noqa: E402
robots._resolved.clear()
sum1, sum2 = checksum(json.loads((folder / "1.json").read_text())), checksum(json.loads((folder / "2.json").read_text()))
try:
    evaluated = robots.profile("sim")
    check("the evaluator's profile is the installation's current version, not the robot's own file",
          robots.profile_file() == folder / "2.json" and evaluated.locomotion.cruise_mps == 0.25, robots.profile_file())
    check("it says which: path, checksum, version, and the schema version the checksum was taken in",
          evaluated.meta == {"path": str(folder / "2.json"), "checksum": sum2, "version": 2, "profile_version": 4}, evaluated.meta)
    store.use("rover", 1)
    check("resolved once in a course's process: a version chosen after it started does not part the evaluator from its navigator",
          robots.profile_file() == folder / "2.json" and robots.given_profile() == folder / "2.json")

    # a course's runner hands its navigator the evaluator's file, never the folder (which the navigator would read again)
    seen = {}

    class Started(Exception):
        pass

    def popen(cmd, *a, **kw):
        if cmd[0] == "git":       # the run's build reads the commit through this module's Popen
            return real_popen(cmd, *a, **kw)
        seen["cmd"], seen["env"] = cmd, kw.get("env")
        raise Started()

    def copy(*a, run=None, **kw):
        seen["run"] = run
        return types.SimpleNamespace()

    os.environ["OUTPOST_HOST_TOKEN"] = "the-service-token"          # the runner has the host service's token (it sends it with place); its navigator must not
    remote.subprocess.Popen, real_copy = popen, remote.TruthCopy
    remote.TruthCopy = copy
    (tmp / "run2").mkdir()
    tempfile.tempdir = str(tmp)                          # the payload's socket folder, removed with the rest
    try:
        remote.Remote(host, tmp / "run2", "apartment", "r2", tmp / "data", "rover/apartment/r2",
                      truth_log=types.SimpleNamespace(nearest=None), run={"kind": "go-to"})
    except Started:
        pass
    finally:
        remote.subprocess.Popen, remote.TruthCopy = real_popen, real_copy
        tempfile.tempdir = None
        os.environ.pop("OUTPOST_HOST_TOKEN", None)
    cmd = seen.get("cmd") or []
    handed = cmd[cmd.index("--profile") + 1] if "--profile" in cmd else None
    check("must fail: the navigator is handed the file the evaluator evaluates by, not the store's folder (version 2, though 1 is "
          "current now)", handed == str(folder / "2.json"), handed)
    env = seen.get("env") or {}
    check("must fail: the navigator's process does not inherit the installation file (the operator's decision i) nor the host service's token "
          "(it could up, down and place), while the runner has them", installation.ENV in os.environ and installation.ENV not in env
          and "OUTPOST_HOST_TOKEN" not in env and "PATH" in env, sorted(k for k in env if k.startswith("OUTPOST")))
    apartment = scenefile.describe(scenefile.REPOSITORY / "apartment" / "scene.json")
    check("the official run records the evaluator's profile and the scene file it evaluates in beside the runner's own fields",
          {k: v for k, v in (seen.get("run") or {}).items() if k != "build"} == {"kind": "go-to", "evaluator_profile": evaluated.meta, "evaluator_scene": apartment,
                                       "evaluator_truth": {"available": True, "reason": None, "unenforced": []}}
          and seen["run"]["build"]["id"].startswith("brain@"), seen.get("run"))

    # outpost-runner referee runs many goals: it reads the profile again at each goal.start
    goals, calls = [], []

    class Watch:
        def __init__(self, runner, key, guardrails, evaluator, theirs):
            goals.append((key, evaluator.meta, theirs))

        def start(self):
            return self

        def finish(self):
            pass

    real_watch, navapi.GoalWatch = navapi.GoalWatch, Watch
    runner = navapi.NavRunner.__new__(navapi.NavRunner)
    runner.goal, runner.goals, runner.route, runner.robot_name = None, 0, {"checks": 0, "max": None}, "rover"
    runner.variant, runner.has_truth = "sim", True
    answer = {"checksum": sum1, "version": 1}

    def api(method, params=None):
        calls.append(method)
        return {"run_key": f"rover/apartment/g{len(goals)}", "profile": dict(answer)} if method == "goal.start" else {}

    runner.api = api
    runner._merge = lambda route: None
    try:
        runner.call("goal.start", {"kind": "point", "goal": [0, 0]})
        check("a goal is evaluated by the version current at its goal.start (version 1, chosen after the server started)",
              goals[-1][1]["version"] == 1 and goals[-1][1]["checksum"] == sum1 and goals[-1][2] == answer, goals[-1])
        store.use("rover", 2)
        runner.goal = None
        answer.update(checksum=sum2, version=2)
        runner.call("goal.start", {"kind": "point", "goal": [0, 0]})
        check("the next goal after a version is chosen: the evaluator reads it again (version 2)", goals[-1][1]["version"] == 2,
              goals[-1])
        runner.goal = None
        answer.update(checksum=sum1, version=1)          # the navigator read another version than the runner did
        calls.clear()
        try:
            runner.call("goal.start", {"kind": "point", "goal": [0, 0]})
            said = "no error"
        except RuntimeError as e:
            said = str(e)
        check("must fail: a navigator on another version than the evaluator read is cancelled and said, never evaluated by other numbers",
              "the profile changed while the goal started" in said and calls == ["goal.start", "goal.cancel"], (said, calls))
    finally:
        navapi.GoalWatch = real_watch
finally:
    robots.get = real_get
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

check("evaluator_truth of a host with no truth says so, naming the host, with the unenforced listed",
      remote.evaluator_truth(types.SimpleNamespace(kind="pollen-duck-sim", truth_port=None, source=Path("host-source")), ["fall"])
      == {"available": False, "reason": "the host reads no truth (host-source)", "unenforced": ["fall"]}
      and remote.evaluator_truth(host) == {"available": True, "reason": None, "unenforced": []})

# a registration with a profile and an installation without one: the navigator is handed the registration's profile, the evaluator reads it
reg_inst = tmp / "installation-registered.json"
reg_inst.write_text(json.dumps({"installation": 1, "robots": {"rover": {"registration": str(reg)}}}))
os.environ[installation.ENV] = str(reg_inst)
robots.get = lambda name=None: fake
robots._resolved.clear()
seen = {}


def popen_reg(cmd, *a, **kw):
    if cmd[0] == "git":
        return real_popen(cmd, *a, **kw)
    seen["cmd"] = cmd
    raise Started()


real_popen, remote.subprocess.Popen, real_copy, remote.TruthCopy = remote.subprocess.Popen, popen_reg, remote.TruthCopy, copy
(tmp / "run3").mkdir()
tempfile.tempdir = str(tmp)
try:
    try:
        remote.Remote(host, tmp / "run3", "apartment", "r3", tmp / "data", "rover/apartment/r3", truth_log=types.SimpleNamespace(nearest=None))
    except Started:
        pass
finally:
    remote.subprocess.Popen, remote.TruthCopy = real_popen, real_copy
    tempfile.tempdir = None
    robots.get = real_get
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)
cmd = seen.get("cmd") or []
check("must fail: a course's navigator is handed the registration's profile when the installation names none",
      "--profile" in cmd and cmd[cmd.index("--profile") + 1] == str(own), cmd)

# the gate's socket has one source (the second review's finding 5): the installation's, where Mission Control reads it, else the host's
robots.get = lambda name=None: fake
try:
    sim_host = types.SimpleNamespace(kind="pollen-duck-sim", sockets={"gate": tmp / "host-gate.sock"})
    os.environ[installation.ENV] = str(tmp / "installation-none.json")
    check("no installation: the gate is the host's", robots.gate_socket(sim_host) == tmp / "host-gate.sock")
    (tmp / "installation-gate.json").write_text(json.dumps({"installation": 1, "robots": {"rover": {"gate": str(tmp / "inst-gate.sock")}}}))
    os.environ[installation.ENV] = str(tmp / "installation-gate.json")
    check("must fail: the installation names the gate: outpost-gate and outpost-runner referee use it, not the host's (one path with "
          "Mission Control's)", robots.gate_socket(sim_host) == tmp / "inst-gate.sock", robots.gate_socket(sim_host))
    (tmp / "installation-nogate.json").write_text(json.dumps({"installation": 1, "robots": {"rover": {"navigator": "127.0.0.1:9"}}}))
    os.environ[installation.ENV] = str(tmp / "installation-nogate.json")
    check("the robot in the installation with no gate named: the host's", robots.gate_socket(sim_host) == tmp / "host-gate.sock")

    # a NXT host has no `gate` socket: its robot socket is the gate (RFC-0038 step 10); the duck's kind with none named is still refused
    import outpost_host
    (tmp / ".venv" / "bin").mkdir(parents=True, exist_ok=True)          # nxt-web's interpreter: the NXT kind's parse asks it whether MuJoCo imports
    (tmp / ".venv" / "bin" / "python").write_text("#!/bin/sh\nexit 0\n")
    (tmp / ".venv" / "bin" / "python").chmod(0o755)
    nxt_host = outpost_host.parse({"host": 1, "kind": "mujoco", "robot": "nxt-shooterbot", "state": str(tmp / "nxt-state"),
                              "gate_program": "nxt-web", "gate": "127.0.0.1:10", "truth_port": 9, "project": str(tmp), "scene": str(tmp / "scene.json"),
                              "start": [0, 0, 0], "connector": {"sprocket_diameter_m": 0.038, "track_width_m": 0.4}}, tmp / "nxt-host-source")
    robot_sock = outpost_host.socket(nxt_host, "robot")
    check("must fail: an NXT host has no gate socket of its own: the connector's robot socket is the gate (no HostError)",
          robot_sock is not None and outpost_host.socket(nxt_host, "gate") is None and robots.gate_socket(nxt_host) == robot_sock, (robot_sock, robots.gate_socket(nxt_host)))
    os.environ[installation.ENV] = str(tmp / "installation-gate.json")
    check("and the installation's gate still wins over the NXT default", robots.gate_socket(nxt_host) == tmp / "inst-gate.sock")
    check("the duck's kind is not a LEGO kind: no `gate_is_robot`, so a duck host with a robot socket and no gate is never given robotd's; the LEGO kind's is (RFC-0038 steps 9 and 11: its "
          "host may carry the connector, which relays gate.* on its robot socket)",
          outpost_host.KINDS["pollen-duck-sim"].gate_is_robot is False and outpost_host.KINDS["mujoco"].gate_is_robot is True)
finally:
    robots.get = real_get
    os.environ.pop(installation.ENV, None)

# the truth guard evaluates with the goal's profile: its footprint and fall height
big = types.SimpleNamespace(footprint=types.SimpleNamespace(radius_m=0.5), evaluator=types.SimpleNamespace(fall_z_m=0.3))
wall = [{"name": "wall", "type": "box", "pos": [1.0, 0.0, 0.0], "size": [0.1, 1.0, 0.5], "yaw": 0.0}]
rails = [{"name": "contact"}, {"name": "fall"}]
check("the truth guard's contact is the evaluated profile's footprint (0.5 m: 0.4 m from a wall is contact)",
      (TruthGuard(rails, (wall, []), profile=big).check((0.5, 0.0, 0.0), 1.0) or ("",))[0] == "contact")
check("and its fall height (0.3 m: a trunk at 0.2 m fell)", (TruthGuard(rails, ([], []), profile=big).check((0, 0, 0), 0.2) or ("",))[0] == "fall")

print()
print("PROFILE SOURCE", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
