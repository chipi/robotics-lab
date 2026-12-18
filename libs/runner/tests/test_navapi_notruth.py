"""outpost-runner referee on a host with and without the truth (phase 5, "Before step 6"): the host file's `truth_port: null` is the one signal.
With truth: the camera server, `--camera`, a sampler, a TruthLog, a TruthGuard and the truth_connections check per goal. Without: none
of them, the official copy made unpaired. A stand-in robot, host and navigator process: nothing starts.
Run: cd libs/runner && uv run python tests/test_navapi_notruth.py"""

import atexit
import json
import os
import shutil
import tempfile
import types
from pathlib import Path

import outpost_host
from outpost_runner import navapi, robots
from runfile import installation, registry
from runfile.navcontract import CONTRACT

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="navapi-notruth-"))
atexit.register(shutil.rmtree, tmp, True)
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3},
           "localisation": {"source": "mapd"},       # a map source: the navigator is given the map socket (RFC-0038 6d iii, step 9b)
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
bare = {k: v for k, v in profile.items() if k != "localisation"}       # a pose only (the NXT's): no localisation block
bare["plugins"] = {"locomotion": "wheels@1"}
bare_file = tmp / "bare.json"
bare_file.write_text(json.dumps(bare))
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)

made = {"camera": [], "popen": [], "sampler": [], "guard": [], "copy": [], "connections": [], "api": []}


class Camera:
    def __init__(self, host, sock):
        self.path = Path(sock)
        made["camera"].append(self)

    def start(self):
        return self

    def stop(self):
        pass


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
        made["sampler"].append(self)

    def start(self):
        pass

    def timing(self):
        return {}

    def stop(self):
        pass

    clock = lambda self: None                # noqa: E731 - no simulated time here: no clock, no rtf_low
    rtf_low = lambda self, below=0.95: None  # noqa: E731


class Guard:
    checked = ["contact"]

    def __init__(self, guardrails, profile=None, scene=None):
        made["guard"].append(guardrails)

    def check(self, pose, z):
        return None


def copy(src, dst, key, truth, run=None):
    c = types.SimpleNamespace(truth=truth, run=run, finish=lambda: None, pump=lambda: None, stats=lambda: {}, ended=[])
    c.truth_ended = c.ended.append
    made["copy"].append(c)
    return c


def connections(pid, address):
    made["connections"].append((pid, address))
    return 1


def api(self, method, params=None):
    made["api"].append((method, params))
    if method == "hello":
        return {"name": "rover", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        return {"run_key": f"rover/apartment/g{self.goals}", "profile": None}
    return {}


reals = {n: getattr(navapi, n) for n in ("CameraServer", "Sampler", "TruthGuard", "TruthCopy", "truth_connections")}
real_module = registry.module
real_get, real_popen, real_api, real_connect, real_start = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api,
                                                             navapi.NavRunner._connect, navapi.GoalWatch.start)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)     # git: the run's build reads the commit
navapi.CameraServer, navapi.Sampler, navapi.TruthGuard, navapi.TruthCopy, navapi.truth_connections = Camera, Sampler, Guard, copy, connections
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()


variants = []
real_read = robots.read_profile


def read_profile(path, variant="sim"):
    variants.append(variant)
    return real_read(path, variant)


def with_variant(value):
    """The installation, naming the robot's variant (or not)."""
    f = tmp / f"installation-{value}.json"
    f.write_text(json.dumps({"installation": 1, "robots": {"rover": {"variant": value} if value else {}}}))
    os.environ[installation.ENV] = str(f)


def host(truth, camera=True, without=()):
    socks = {"depth": tmp / "d.sock", "map": tmp / "m.sock", "camera": tmp / "c.sock", "gate": tmp / "g.sock"}
    for name in ("camera",) * (not camera) + tuple(without):
        del socks[name]
    return types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=7000 if truth else None, microduck_rl=None,
                                 sockets=socks)


def runner(truth, name, camera=True, on=None, **kw):
    for k in made:
        made[k].clear()
    try:
        r = navapi.NavRunner(on or host(truth, camera), tmp / "data", tmp / name, **kw)
    except Exception as e:      # noqa: BLE001 - said by the check, not a crash of the script
        return None, f"{type(e).__name__}: {e}"
    return r, None


def goal(r, guardrails):
    r.goal = None
    r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": guardrails}})
    return r.goal


try:
    # --- with truth: what it was, unchanged ----------------------------------------------------------------------------------
    r, err = runner(True, "truth")
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("with truth: starts, serves the camera, and hands the navigator --camera", r is not None and len(made["camera"]) == 1
          and "--camera" in cmd and cmd[cmd.index("--camera") + 1] == str(tmp / "c.sock"), err or cmd)
    check("with truth: the navigator is given the robot's depth and map sockets", "--depth" in cmd and "--map" in cmd, cmd)
    g = goal(r, [{"name": "contact"}]) if r else None
    check("with truth: a goal has a sampler, a TruthLog, a TruthGuard, and its official copy is paired by the log",
          g is not None and g.sampler is not None and g.truth_log is not None and g.guard is not None
          and made["copy"][-1].truth == g.truth_log.nearest, [made["sampler"], made["guard"]])
    if g is not None:
        g._sample(types.SimpleNamespace(wall_ns=1, pose=(0, 0, 0), z=0.3, quat=(1, 0, 0, 0), sim_time=None))
    check("with truth: nothing is not enforced, the truth guard has the goal's guardrails", g is not None and getattr(g, "not_enforced", None) == [], g and getattr(g, "not_enforced", None))
    check("must fail: with truth the official run records evaluator_truth available, nothing unenforced",
          g is not None and made["copy"][-1].run.get("evaluator_truth") == {"available": True, "reason": None, "unenforced": []},
          made["copy"][-1].run)
    check("a goal run's official record carries the build identity, and its summary (runner.json) too",
          g is not None and made["copy"][-1].run.get("build", {}).get("id", "").startswith("brain@") and g.summary()["build"] == g.build, made["copy"][-1].run)
    check("must fail: with truth the navigator is given the registration's profile (the installation names none)",
          "--profile" in cmd and cmd[cmd.index("--profile") + 1] == str(own), cmd)
    check("with truth: the navigator's connections to the truth are looked at", made["connections"] == [(4242, ("127.0.0.1", 7000))], made["connections"])
    if r:
        r.close()
    check("with truth: the copy is told where the truth ended, its last sample", g is not None and g.copy.ended == [1], g and g.copy.ended)

    # --- a truth and no camera socket (a kind that simulates none): no camera, as without a truth -----------------------------------
    r, err = runner(True, "nocamera", camera=False)
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("a host with a truth and no camera socket starts, serves no camera and hands the navigator no --camera",
          r is not None and made["camera"] == [] and "--camera" not in cmd and "--depth" in cmd, err or cmd)
    if r:
        r.close()

    # --- without truth ---------------------------------------------------------------------------------------------------------
    r, err = runner(False, "notruth")
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("must fail: a host with truth_port null starts (no ValueError)", r is not None, err)
    check("must fail: without truth no camera server is made and the navigator is given no --camera",
          r is not None and made["camera"] == [] and "--camera" not in cmd and "--depth" in cmd, cmd)
    g = goal(r, [{"name": "contact"}, {"name": "stuck"}]) if r else None
    check("must fail: without truth a goal has no sampler, no TruthLog, no TruthGuard", g is not None and g.sampler is None
          and g.truth_log is None and g.guard is None and made["sampler"] == [] and made["guard"] == [],
          (made["sampler"], made["guard"]))
    check("must fail: without truth the official copy is made, and pairs no tick",
          g is not None and made["copy"] and made["copy"][-1].truth(10 ** 9, 10 ** 8) is None, made["copy"])
    check("must fail: without truth the navigator is given the registration's profile too",
          "--profile" in cmd and cmd[cmd.index("--profile") + 1] == str(own), cmd)
    check("without truth there is no truth_connections check", made["connections"] == [], made["connections"])
    if g is not None:
        g.finish()
        s = json.loads((g.dir / "runner.json").read_text())
        check("without truth a goal finishes and its runner.json has no truth checked or sampled",
              s["truth_checked"] == [] and s["truth_samples"] == 0, s)
        check("must fail: without truth runner.json says truth is not available, and why",
              (s.get("evaluator_truth") or {}).get("available") is False and "reads no truth" in ((s.get("evaluator_truth") or {}).get("reason") or ""),
              s.get("evaluator_truth"))
        check("without truth the copy is told nothing of a truth ending: every tick stays unpaired", g.copy.ended == [], g.copy.ended)
        check("must fail: the goal's record lists the truth guardrails it asked for and no one enforced, and only those",
              s.get("not_enforced") == ["contact"], s.get("not_enforced"))
    g = goal(r, [{"name": "fall"}, {"name": "no_go_area", "area": "a", "outline": []}, {"name": "fall"}, {"name": "drop_clearance", "m": 0.3},
                 {"name": "contact"}, {"name": "speed_cap"}]) if r else None
    check("must fail: every truth guardrail is listed once, in the order asked (fall, no_go_area, drop_clearance, contact)",
          g is not None and getattr(g, "not_enforced", None) == ["fall", "no_go_area", "drop_clearance", "contact"], g and getattr(g, "not_enforced", None))
    sent = [p for m, p in made["api"] if m == "goal.start"][-1]
    check("must fail: without truth goal.start tells the navigator which truth guardrails no one checks (contract 1.2)",
          sent.get("not_enforced") == ["fall", "no_go_area", "drop_clearance", "contact"], sent)
    check("must fail: without truth the official run records evaluator_truth: not available, the unenforced listed",
          made["copy"][-1].run.get("evaluator_truth") == {"available": False, "reason": f"the host reads no truth ({tmp / 'host-source'})",
                                                      "unenforced": ["fall", "no_go_area", "drop_clearance", "contact"]},
          made["copy"][-1].run)
    goal(r, [{"name": "stuck"}])
    sent = [p for m, p in made["api"] if m == "goal.start"][-1]
    check("and says nothing when every guardrail is the navigator's own (a 1.1 navigator sees the goal it always saw)",
          "not_enforced" not in sent and sent.get("conditions") == {"guardrails": [{"name": "stuck"}]}, sent)
    g = goal(r, []) if r else None
    check("a goal with no truth guardrail has nothing not enforced", g is not None and getattr(g, "not_enforced", None) == [], g and getattr(g, "not_enforced", None))
    if r:
        r.close()

    # --- the map socket: given when the robot's profile names a map source (localisation.source), required then, else not asked ---------
    r, err = runner(True, "map-declared")
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("a profile that names a localisation source: the navigator is given --map, and it is the host's map socket",
          r is not None and "--map" in cmd and cmd[cmd.index("--map") + 1] == str(tmp / "m.sock"), err or cmd)
    if r:
        r.close()
    r, err = runner(True, "map-declared-none", on=host(True, without=("map",)))
    check("must fail: a profile that names a localisation source on a host with no map socket is refused naming the socket, as the duck's was",
          r is None and "no 'map' socket" in (err or "") and made["popen"] == [], err)
    robots.get().PROFILE = bare_file
    robots._resolved.clear()
    try:
        r, err = runner(True, "map-bare", on=host(True, without=("map",)))
        cmd = made["popen"][0].cmd if made["popen"] else []
        check("a profile with no localisation source on a host with no map socket starts, and the navigator is given no --map",
              r is not None and "--map" not in cmd and "--depth" in cmd and cmd[cmd.index("--depth") + 1] == str(tmp / "d.sock"), err or cmd)
        if r:
            r.close()
        r, err = runner(True, "map-bare-has", on=host(True))
        cmd = made["popen"][0].cmd if made["popen"] else []
        check("a profile with no localisation source on a host that has a map socket is given none: the profile decides, not the host",
              r is not None and "--map" not in cmd, err or cmd)
        if r:
            r.close()
        r, err = runner(True, "map-bare-nodepth", on=host(True, without=("map", "depth")))
        check("must fail: the depth socket stays required without a map: a host with none is refused naming it",
              r is None and "no 'depth' socket" in (err or "") and made["popen"] == [], err)
        # the LEGO host kind (nxt-web as its gate program), with the connector's two sockets and no map socket (step 9b): a real MujocoHost, the robot socket given as its gate's
        from outpost_host import mujoco as simhost_nxt
        simhost_nxt.has_mujoco = lambda project: True          # the parse asks nxt-web's venv; this test patches subprocess.Popen and has no venv
        nxt_host = outpost_host.parse({"host": 1, "kind": "mujoco", "robot": "nxt-1", "state": str(tmp / "nxt-state"), "gate_program": "nxt-web",
                                  "gate": "127.0.0.1:2", "truth_port": 1, "project": str(tmp / "a" / "b"), "scene": str(tmp / "scene.json"),
                                  "start": [0, 0, 0], "connector": {"sprocket_diameter_m": 0.04, "track_width_m": 0.4}}, tmp / "nxt.json")
        r, err = runner(True, "map-nxt", on=nxt_host, robot_socket=outpost_host.socket(nxt_host, "robot"))
        cmd = made["popen"][0].cmd if made["popen"] else []
        check("an NXT host with its connector's sockets: the navigator server starts with --robot and --depth from them and no --map, no camera",
              r is not None and cmd[cmd.index("--robot") + 1] == str(nxt_host.state / "nxt-1.sock") and cmd[cmd.index("--depth") + 1] == str(nxt_host.state / "nxt-1-tof.sock")
              and "--map" not in cmd and "--camera" not in cmd and made["camera"] == [], err or cmd)
        if r:
            r.close()
        # --no-truth (the entry's `referee: {truth: false}`): a duck host run as a real robot's, and refused for a kind that has no truth to leave out
        duck_host = outpost_host.parse({"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a", "pollen": {"microduck": str(tmp), "microduck_rl": str(tmp)},
                                        "state": str(tmp / "duck-state"), "truth_port": 7801, "cargo_bin": str(tmp)}, tmp / "duck.json")
        r, err = runner(True, "blind", on=duck_host, no_truth=True)
        check("--no-truth: the same duck host is run blind: no truth, no sampler, no camera; the host given is unchanged",
              r is not None and not r.has_truth and not outpost_host.has_truth(r.host) and outpost_host.has_truth(duck_host) and made["camera"] == [], err)
        g = goal(r, [{"name": "contact"}]) if r else None
        check("--no-truth: a goal has no sampler and no truth guard, as on a real robot", g is not None and g.sampler is None and g.guard is None, err)
        if g is not None:
            g._count_route()
        check("--no-truth: the navigator's connections to the truth address the host had are still counted (ADR-0022: it is a persistent connection)",
              g is not None and made["connections"] == [(4242, ("127.0.0.1", 7801))] and g.route["checks"] == 1, (made["connections"], g and g.route))
        if r:
            r.close()
        r, err = runner(True, "blind-nxt", on=nxt_host, robot_socket=outpost_host.socket(nxt_host, "robot"), no_truth=True)
        check("--no-truth on the LEGO host kind is refused, saying why", r is None and "--no-truth is for a host whose truth is optional" in (err or ""), err)
        # the rule's inputs are what the real profiles have: the duck's names mapd, the NXT's and the EV3's name no localisation source
        repo = Path(__file__).resolve().parents[3]
        for robot, sim, real in (("duck", True, True), ("nxt-shooterbot", False, False), ("ev3-base", False, False)):
            robots.get().PROFILE = repo / "robots" / robot / "profile.json"
            robots._resolved.clear()
            got = (robots.declares_map("sim"), robots.declares_map("real"))
            check(f"the real {robot} profile: the navigator is given a map socket {'in sim and real' if sim else 'in neither'}", got == (sim, real), got)
    finally:
        robots.get().PROFILE = own
        robots._resolved.clear()

    # --- the variant: the installation's, else sim with truth and the base (real) profile without -----------------------------------
    robots.read_profile, navapi.robots.read_profile = read_profile, read_profile
    for truth, installed, want in ((True, None, "sim"), (False, None, "real"), (True, "real", "real"), (False, "sim", "sim")):
        with_variant(installed)
        variants.clear()
        r, err = runner(truth, f"variant-{truth}-{installed}")
        cmd = made["popen"][0].cmd if made["popen"] else []
        handed = cmd[cmd.index("--variant") + 1] if "--variant" in cmd else None
        if r:
            goal(r, [])
            r.close()
        what = ("with" if truth else "without") + " truth, " + (f"the installation names {installed}" if installed else "none named")
        check(f"must fail: {what}: the navigator is given --variant {want}", handed == want, handed or err)
        check(f"must fail: {what}: the evaluator reads variant {want}", variants == [want], variants)
finally:
    robots.read_profile = real_read
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module = real_start, real_module
    for n, v in reals.items():
        setattr(navapi, n, v)
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

print()
print("NAVAPI NO TRUTH", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
