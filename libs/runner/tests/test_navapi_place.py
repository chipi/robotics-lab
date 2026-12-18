"""outpost-runner referee's `runner.place` (ADR-0040 decision 3, amendment 2 change 3; outpost_runner/navapi.py, placement.py), through the runner's own call path
with a stand-in robot, host, navigator process and host service (nothing starts, as test_navapi_notruth does).

A placement is answered at once (`placing`); the navigator is stopped while the host service restarts the simulator, and its methods answer
{error: placing}; then the truth is read once (`truth_pose`) and the navigator started again (`placed`). A host that cannot place (the duck's) ends
`failed` with the service's code (`cannot_place`) and the navigator is never stopped; a host with no truth is `by_hand`; a referee with no host service
fails `no_host_service`; a goal running, a second placement and a bad pose are refused with an error and no placement. The navigator's own process is the
one whose connections to the truth are counted, before and after a placement.
Run: cd libs/runner && uv run python tests/test_navapi_place.py"""

import atexit
import json
import os
import shutil
import tempfile
import threading
import time
import types
from pathlib import Path

import outpost_host
from outpost_runner import navapi, robots
from outpost_runner.placement import Refused
from runfile import installation, registry, scenefile
from runfile.navcontract import CONTRACT

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.02)
    return cond()


tmp = Path(tempfile.mkdtemp(prefix="navapi-place-"))
atexit.register(shutil.rmtree, tmp, True)
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3},
           "localisation": {"source": "mapd", "grid_res_m": 0.05},
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)

made = {"popen": [], "api": [], "connections": [], "addresses": [], "host": [], "stopped": [], "status": []}


class Proc:
    returncode = None

    def __init__(self, cmd, **kw):
        self.cmd, self.env, self.pid, self.alive = cmd, kw.get("env"), 4242 + len(made["popen"]), True
        made["popen"].append(self)

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.alive = False
        made["stopped"].append(self.pid)

    def wait(self, t=None):
        pass


class Camera:
    def __init__(self, host, sock):
        self.path = Path(sock)

    def start(self):
        return self

    def stop(self):
        pass


class Sampler:
    def __init__(self, host, on_sample):
        self.samples, self.error = 1, None

    def start(self):
        pass

    def timing(self):
        return {}

    def stop(self):
        pass

    clock = lambda self: None                # noqa: E731
    rtf_low = lambda self, below=0.95: None  # noqa: E731


class Guard:
    checked = []

    def __init__(self, guardrails, profile=None, scene=None):
        pass

    def check(self, pose, z):
        return None


COPY_HOLD = {"enter": threading.Event(), "release": None}      # a test makes the copy's finish slow: it says it began, and waits to be released


def copy_finish(state=None):
    if COPY_HOLD["release"] is not None:
        COPY_HOLD["enter"].set()
        COPY_HOLD["release"].wait(10)


def copy(src, dst, key, truth, run=None):
    return types.SimpleNamespace(truth=truth, run=run, finish=copy_finish, pump=lambda: None, stats=lambda: {}, truth_ended=lambda ns: None)


REFEREE_PORT = 4321
HELD = {}       # port -> how many connections the navigator holds to it


def connections(pid, address):
    made["connections"].append(pid)
    made["addresses"].append(address)
    return HELD.get(address[1], 0)


def api(self, method, params=None):
    made["api"].append((method, params))
    if method == "hello":
        return {"name": "rover", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        return {"run_key": f"rover/apartment/g{self.goals}", "profile": None}
    if method == "goal.status" and NAVIGATOR_SAYS[0] is not None:
        return {"state": NAVIGATOR_SAYS[0]}
    return {}


NAVIGATOR_SAYS = [None]       # the state the navigator's goal.status answers (None: an empty answer)


class HostService:
    """The host service as the referee sees it: `place` answers or refuses at once, `wait` holds until released (the simulator restarting)."""
    refuse = None
    final = {"state": "up"}
    release = None
    timeout = False         # `wait` runs out: the service is still placing
    busy_polls = 0          # `status` says a place is still in flight this many times

    def __init__(self, url):
        self.url = url

    def place(self, robot, start, scene=None):
        made["host"].append((robot, start, scene))
        if HostService.refuse:
            raise Refused(*HostService.refuse)
        return {"ok": True, "state": "placing"}

    def status(self, robot):
        made["status"].append(robot)
        if HostService.busy_polls > 0:
            HostService.busy_polls -= 1
            return {"state": "placing", "op": "place"}
        return {"state": "up"}

    def follow(self, robot, stall_s, done, poll=0.3):
        while not done(self.status(robot)):
            if HostService.timeout:
                raise Refused("place_timeout", f"the host service reported no progress on {robot} for {stall_s:g} s")

    progress = {"step": 2, "phase": "restarting", "try": 1, "of": 12}      # what the service says it is doing while `wait` holds

    def wait(self, robot, timeout, on_status=None):
        if on_status is not None:
            on_status({"state": "placing", "op": "place", "progress": dict(HostService.progress)})
        if HostService.timeout:
            raise Refused("place_timeout", f"the host service was still placing {robot} after {timeout:g} s")
        if HostService.release is not None:
            HostService.release.wait(10)
        return HostService.final


class Reader:
    truth = [-0.4, 2.3, 1.57079]

    def read(self):
        return tuple(Reader.truth), 0.0, (1, 0, 0, 0), None

    def close(self):
        pass


real_get, real_popen, real_api, real_connect, real_start = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api,
                                                             navapi.NavRunner._connect, navapi.GoalWatch.start)
real_module, real_reader = registry.module, outpost_host.truth_reader
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)
navapi.CameraServer, navapi.Sampler, navapi.TruthGuard, navapi.TruthCopy, navapi.truth_connections = Camera, Sampler, Guard, copy, connections
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self
navapi.HostService = HostService
outpost_host.truth_reader = lambda host: Reader()
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()


def host(truth=True):
    socks = {"depth": tmp / "d.sock", "map": tmp / "m.sock", "camera": tmp / "c.sock", "gate": tmp / "g.sock"}
    return types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=7000 if truth else None, microduck_rl=None, sockets=socks)


def runner(name, truth=True, service="http://127.0.0.1:1"):      # a fake HostService answers it; port 1 is dead, never the operator's 8050
    for k in made:
        made[k].clear()
    HostService.refuse, HostService.final, HostService.release, HostService.timeout, HostService.busy_polls = None, {"state": "up"}, None, False, 0
    return navapi.NavRunner(host(truth), tmp / "data", tmp / name, host_service=service)


START = {"x": -0.4, "y": 2.3, "yaw": 1.5708}


def status(r):
    return r.call("runner.status", {})


try:
    # --- placed -------------------------------------------------------------------------------------------------------------------------
    r = runner("placed")
    check("a runner that has not placed says so: placement is null", status(r)["placement"] is None, status(r))
    pid0 = r.proc.pid
    HostService.release = threading.Event()
    t0 = time.monotonic()
    answer = r.call("runner.place", {"start_pose": START})
    check("runner.place answers at once with the placement `placing`, its pose the start asked", answer["state"] == "placing" and answer["pose"] == START
          and time.monotonic() - t0 < 1.0, answer)
    check("runner.status carries the placement: placing, no truth_pose yet", status(r)["placement"]["state"] == "placing"
          and status(r)["placement"]["truth_pose"] is None, status(r))
    check("the host service was asked to place the robot by name at [x, y, yaw]", wait_for(lambda: made["host"]) and made["host"] == [("rover", [-0.4, 2.3, 1.5708], None)], made["host"])
    check("the navigator process was stopped while the simulator restarts", wait_for(lambda: made["stopped"] == [pid0]), made["stopped"])
    mid = [r.call(m, {}) for m in ("hello", "goal.status", "goal.start", "map", "state", "scene.map", "calibration.list")]
    check("while it places every navigator-API method answers {error: placing}, not 'the navigator API died'",
          all(m.get("error", {}).get("code") == "placing" for m in mid), mid)
    check("a second runner.place while one is in progress is refused `placing`, and the host was asked once",
          r.call("runner.place", {"start_pose": START}).get("error", {}).get("code") == "placing" and len(made["host"]) == 1, made["host"])
    check("runner.status answers while placing (it is the runner's own)", status(r)["placement"]["state"] == "placing")
    check("while it places, the placement carries the host service's progress step: Mission Control gives a placement up when that stands still, not for taking long",
          wait_for(lambda: status(r)["placement"].get("progress") == HostService.progress), status(r)["placement"])
    HostService.release.set()
    done = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("the placement ends placed, with the truth read once as truth_pose [x, y, yaw]", done and done["state"] == "placed"
          and done["truth_pose"] == [-0.4, 2.3, 1.5708] and done["pose"] == START and done["reason"] is None, done)
    check("... and a placed placement has no progress", "progress" not in done, done)
    check("the navigator was started again (a new process), its hello checked", len(made["popen"]) == 2 and made["popen"][1].pid != pid0
          and r.proc is made["popen"][1] and [m for m, _ in made["api"]].count("hello") == 2, [p.pid for p in made["popen"]])
    check("runner.status names the new navigator process", status(r)["navigator_pid"] == made["popen"][1].pid, status(r))
    check("the new navigator is given the same sockets and arguments as the first", made["popen"][0].cmd == made["popen"][1].cmd, made["popen"][1].cmd)
    check("after the placement the navigator-API methods are passed through again", r.call("goal.status", {}) == {}, r.call("goal.status", {}))
    reply = r.call("goal.start", {"kind": "point", "goal": [1, 2], "start_pose": START, "conditions": {"guardrails": [{"name": "contact"}]}})
    check("a goal starts on the restarted navigator and its start pose is passed on unchanged", reply.get("run_key") and
          [p for m, p in made["api"] if m == "goal.start"][-1]["start_pose"] == START, reply)
    g = r.goal
    if g is not None:
        g._sample(types.SimpleNamespace(wall_ns=1, pose=(0, 0, 0), z=0.0, quat=(1, 0, 0, 0), sim_time=None))
    check("truth_connections still counts the navigator's process only, the new one (the referee's own truth read is not counted)",
          made["connections"] == [made["popen"][1].pid], made["connections"])
    # runner.truth is open on loopback: a navigator that asked the referee's own port for the truth is the same route as one on the truth port, and is counted
    r.listen_port = REFEREE_PORT
    made["addresses"].clear()
    if g is not None:
        g._sample(types.SimpleNamespace(wall_ns=1, pose=(0, 0, 0), z=0.0, quat=(1, 0, 0, 0), sim_time=None))
        g._sample(types.SimpleNamespace(wall_ns=1, pose=(0, 0, 0), z=0.0, quat=(1, 0, 0, 0), sim_time=None))
        check("the navigator's connections to the referee's own port are counted with its connections to the truth", REFEREE_PORT in [a[1] for a in made["addresses"]]
              and {a[1] for a in made["addresses"]} >= {REFEREE_PORT, 7000}, made["addresses"])
        HELD[REFEREE_PORT] = 1
        g._sample(types.SimpleNamespace(wall_ns=1, pose=(0, 0, 0), z=0.0, quat=(1, 0, 0, 0), sim_time=None))
        check("... and one held there shows in runner.status's truth_connections max", g.route["max"] == 1, g.route)
        HELD.clear()
    r.listen_port = None
    check("while a goal runs, runner.status says last_goal is running (what the host service reads to refuse a place)",
          status(r)["last_goal"]["state"] == "running", status(r)["last_goal"])
    refused = r.call("runner.place", {"start_pose": START})
    check("a goal running: runner.place is refused goal_running with no placement and no restart", refused.get("error", {}).get("code") == "goal_running"
          and len(made["host"]) == 1 and status(r)["placement"]["state"] == "placed", refused)
    if g is not None:
        g._done.set()
    r.close()

    # --- the goal's end, as the host service reads it (stage 5 of test-core-path failed once: /down refused 409 goal_running after Mission Control had seen the run end) ---
    # A forced interleaving: the navigator has ended the goal and Mission Control's poll (through the referee) reads it, while the goal's own watch, which finds the end by
    # polling every WATCH_S, has not run (its thread is not started here). What Mission Control saw, the host service must already be told.
    r = runner("end-race")
    r.call("goal.start", {"kind": "point", "goal": [1, 2], "conditions": {"guardrails": []}})
    g = r.goal
    check("a goal that runs is `running` to the host service", status(r)["last_goal"]["state"] == "running" and not g._done.is_set(), status(r)["last_goal"])
    NAVIGATOR_SAYS[0] = "reached"
    seen = r.call("goal.status", {})
    after = status(r)["last_goal"]
    check("when Mission Control reads the goal ended, the referee's last_goal already says so: not `running`, with the end state", seen == {"state": "reached"} and after["state"] == "reached"
          and g._done.is_set(), (seen, after))
    check("... so what the host service asks (last_goal.state == running, outpost_host.service.referee_goal_running) is no, and a down or a place that follows at once is not refused",
          (status(r)["last_goal"] or {}).get("state") != "running")
    r.close()
    # the watch is finishing the goal (its copy is slow) when Mission Control reads the end: the answer waits for the finish, so what is answered is ended, copy and all
    r = runner("end-race-3")
    r.call("goal.start", {"kind": "point", "goal": [1, 2], "conditions": {"guardrails": []}})
    g = r.goal
    COPY_HOLD["enter"].clear()
    COPY_HOLD["release"] = threading.Event()
    g.state = "reached"
    watch = threading.Thread(target=g.finish, daemon=True)
    watch.start()
    COPY_HOLD["enter"].wait(5)
    NAVIGATOR_SAYS[0] = "reached"
    answered = []
    reader = threading.Thread(target=lambda: answered.append(r.call("goal.status", {})), daemon=True)
    reader.start()
    reader.join(0.5)
    check("while the watch is still finishing, the reader of the end is not answered yet (the copy is not complete)", reader.is_alive() and answered == [], answered)
    COPY_HOLD["release"].set()
    reader.join(5)
    watch.join(5)
    check("... and is answered once it is complete, with the goal ended", answered == [{"state": "reached"}] and not watch.is_alive(), answered)
    COPY_HOLD["release"] = None
    NAVIGATOR_SAYS[0] = None
    r.close()
    r = runner("end-race-2")
    r.call("goal.start", {"kind": "point", "goal": [1, 2], "conditions": {"guardrails": []}})
    NAVIGATOR_SAYS[0] = "running"
    r2 = r.call("goal.status", {})
    check("a goal.status that says `running` ends nothing", r2 == {"state": "running"} and not r.goal._done.is_set() and status(r)["last_goal"]["state"] == "running", r2)
    NAVIGATOR_SAYS[0] = None
    r.goal._done.set()
    r.close()

    # --- a host that cannot place (the duck's) -------------------------------------------------------------------------------------------
    r = runner("cannot")
    HostService.refuse = ("cannot_place", "Pollen's simulator cannot place the duck: it starts at its dock")
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("a host that cannot place: the placement is failed, code cannot_place, the reason says it first", st and st["state"] == "failed"
          and st["code"] == "cannot_place" and st["reason"].startswith("cannot_place: ") and st["truth_pose"] is None, st)
    check("... and the navigator was never stopped (a refusal restarts nothing), and answers as before", made["stopped"] == [] and len(made["popen"]) == 1
          and r.call("goal.status", {}) == {}, made["stopped"])
    again = r.call("runner.place", {"start_pose": START})
    check("... a refusal is not an error of the call: the next placement is accepted", again.get("state") == "placing", again)
    wait_for(lambda: status(r)["placement"]["state"] != "placing")
    r.close()

    # --- the host service failed the restart; no host service; unreadable truth -----------------------------------------------------------
    r = runner("failed")
    HostService.final = {"state": "failed", "reason": "RuntimeError: nxt-web did not stand at the start pose"}
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("the host service ends the robot `failed`: the placement fails with its reason, and the call after it is not stuck in `placing`",
          st and st["state"] == "failed" and "nxt-web did not stand" in st["reason"] and r.placing is False, st)
    check("... and the navigator is started again, not left stopped for the next call to find dead", len(made["popen"]) == 2 and r.proc is made["popen"][1]
          and "the navigator was started again" in st["reason"] and r.call("goal.status", {}) == {}, (len(made["popen"]), st["reason"]))
    r.close()
    r = runner("nohost", service=None)
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("a referee with no host service fails the placement `no_host_service`, nothing stopped",
          st and st["state"] == "failed" and st["code"] == "no_host_service" and made["stopped"] == [] and made["host"] == [], st)
    r.close()
    r = runner("unreachable")
    HostService.refuse = ("unreachable", "the host service at http://127.0.0.1:1 did not answer")
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("a host service that does not answer: failed `unreachable`", st and st["state"] == "failed" and st["code"] == "unreachable", st)
    r.close()
    r = runner("notruth-read")
    outpost_host.truth_reader = lambda host: (_ for _ in ()).throw(OSError("connection refused"))
    navapi.TRUTH_S = 0.4
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("a truth that cannot be read after the restart fails the placement, naming it", st and st["state"] == "failed" and "truth cannot be read" in st["reason"], st)
    check("... and the navigator, stopped for the restart, is started again: any failure after the stop restarts it", len(made["popen"]) == 2
          and "the navigator was started again" in st["reason"], (len(made["popen"]), st["reason"]))
    outpost_host.truth_reader = lambda host: Reader()
    r.close()

    # --- the host service is slower than the referee waits ---------------------------------------------------------------------------------
    r = runner("timeout")
    check("the referee gives a placement up only when the host service has reported no step for longer than its longest step (one restart of the simulator), "
          "not after one bound for the whole (the duck's six tries)", navapi.PLACE_STALL_S > outpost_host.RESTART_S and navapi.PLACE_STALL_S < outpost_host.PLACE_WORST_S,
          (navapi.PLACE_STALL_S, outpost_host.RESTART_S, outpost_host.PLACE_WORST_S))
    pid0 = r.proc.pid
    HostService.timeout = True
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    check("a place that times out fails `place_timeout`, and the navigator is started again, not left stopped",
          st and st["state"] == "failed" and st["code"] == "place_timeout" and len(made["popen"]) == 2 and made["popen"][1].pid != pid0 and r.placing is False, (st, len(made["popen"])))
    HostService.timeout, HostService.busy_polls = False, 2
    made["host"].clear()
    again = r.call("runner.place", {"start_pose": START})
    wait_for(lambda: status(r)["placement"]["state"] != "placing")
    check("the next runner.place waits for a place still in flight at the service instead of asking it into a 409 busy, and then places",
          again.get("state") == "placing" and len(made["host"]) == 1 and status(r)["placement"]["state"] == "placed" and HostService.busy_polls == 0, (again, made["host"]))
    r.close()

    # --- the navigator is told the pose the robot measured at (amendment 3): every kind stands a little off the pose asked ---------------------------
    r = runner("measured")
    Reader.truth = [-0.397, 2.304, 1.56]
    r.call("runner.place", {"start_pose": START})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    r.call("goal.start", {"kind": "point", "goal": [1, 2], "start_pose": START, "conditions": {"guardrails": [{"name": "contact"}]}})
    told = [p for m, p in made["api"] if m == "goal.start"][-1]["start_pose"]
    check("a goal at the placed pose is given to the navigator with the truth the referee read once the placement settled",
          st["state"] == "placed" and told == {"x": -0.397, "y": 2.304, "yaw": 1.56}, (st, told))
    r.goal._done.set()
    r.call("goal.start", {"kind": "point", "goal": [1, 2], "start_pose": {"x": 5.0, "y": 5.0, "yaw": 0.0}, "conditions": {"guardrails": [{"name": "contact"}]}})
    other = [p for m, p in made["api"] if m == "goal.start"][-1]["start_pose"]
    check("a goal whose start_pose is not the placed one is passed on as it is", other == {"x": 5.0, "y": 5.0, "yaw": 0.0}, other)
    Reader.truth = [-0.4, 2.3, 1.57079]
    r.close()

    # --- the truth port's token is the referee's: the navigator never holds it (ADR-0022) --------------------------------------------------------
    os.environ["OUTPOST_TRUTH_TOKEN"] = "tok-referee-only"
    try:
        r = runner("token")
        r.call("runner.place", {"start_pose": START})
        wait_for(lambda: status(r)["placement"]["state"] != "placing")
        check("the navigator's process, first start and after a placement, has no truth token in its environment or its arguments",
              len(made["popen"]) == 2 and all("OUTPOST_TRUTH_TOKEN" not in (p.env or {}) and "tok-referee-only" not in " ".join(p.cmd) for p in made["popen"])
              and all("PATH" in (p.env or {}) for p in made["popen"]), [(sorted(k for k in (p.env or {}) if "TOKEN" in k), p.cmd) for p in made["popen"]])
        r.close()
    finally:
        os.environ.pop("OUTPOST_TRUTH_TOKEN", None)

    # --- a host with no truth: by hand ---------------------------------------------------------------------------------------------------
    r = runner("byhand", truth=False)
    answer = r.call("runner.place", {"start_pose": START})
    check("a host with no truth answers by_hand at once, with the pose the operator says, no truth_pose", answer["state"] == "by_hand"
          and answer["pose"] == START and answer["truth_pose"] is None, answer)
    check("... the host service was not asked and the navigator was not touched", made["host"] == [] and made["stopped"] == [] and len(made["popen"]) == 1
          and status(r)["placement"]["state"] == "by_hand", made)
    r.close()

    # --- a goal with no start pose does not place; bad calls ----------------------------------------------------------------------------
    r = runner("nostart")
    r.call("goal.start", {"kind": "point", "goal": [1, 2], "conditions": {"guardrails": []}})
    check("a goal with no start_pose does not place: no placement, no host call, the navigator not restarted",
          status(r)["placement"] is None and made["host"] == [] and made["stopped"] == [], made["host"])
    bad = [r.call("runner.place", {}), r.call("runner.place", {"start_pose": {"x": 1, "y": 2}}), r.call("runner.place", {"start_pose": {"x": "a", "y": 2, "yaw": 0}}),
           r.call("runner.place", {"start_pose": {"x": float("nan"), "y": 2, "yaw": 0}}), r.call("runner.place", {"start_pose": START, "scene": 5})]
    check("a place with no start_pose and no scene, a partial or non-numeric pose, or a scene that is neither JSON nor a path: bad_place, nothing asked",
          all(b.get("error", {}).get("code") == "bad_place" for b in bad) and made["host"] == [] and status(r)["placement"] is None, bad)
    r.goal._done.set()
    missing = r.call("runner.place", {"start_pose": START, "scene": str(tmp / "no" / "scene.json")})
    check("a scene file that cannot be read is refused bad_scene before anything is stopped", missing.get("error", {}).get("code") == "bad_scene"
          and made["host"] == [] and made["stopped"] == [], missing)
    r.close()

    # --- the truth, asked of the referee (the host service does not give its token to anyone: the referee holds it) ---------------------------------------------
    r = runner("truth-read")
    Reader.truth = [-0.4, 2.3, 1.57079]
    t = r.call("runner.truth", {})
    check("runner.truth gives the simulator's truth now, [x, y, yaw], read by the referee", t == {"pose": [-0.4, 2.3, 1.5708]}, t)
    r.placing = True
    t = r.call("runner.truth", {})
    check("... also while the simulator is being restarted it answers the placement's own `placing`, not a stale pose", t.get("error", {}).get("code") == "placing", t)
    r.placing = False
    r.close()
    r = runner("truth-none", truth=False)
    t = r.call("runner.truth", {})
    check("a host with no truth (a real robot, or --no-truth) has none to give: no_truth", t.get("error", {}).get("code") == "no_truth", t)
    r.close()

    # --- a scene sent with the placement: the runner's scene becomes it, and the host service gets it by content -----------------------------
    r = runner("scene")
    scene = json.loads((Path(__file__).resolve().parents[3] / "scenes" / "apartment" / "scene.json").read_text())
    scene = {**scene, "id": "annex"}
    r.call("runner.place", {"start_pose": START, "scene": scene})
    st = wait_for(lambda: status(r)["placement"]["state"] != "placing" and status(r)["placement"])
    cmd = made["popen"][-1].cmd if made["popen"] else []
    sid = scenefile.content_id(scene)
    check("a scene by content is passed to the host service as it is, and once placed the runner's scene and the navigator's --scene are its checksum's id",
          st and st["state"] == "placed" and made["host"][0][2] == scene and sid.startswith("scene-") and r.scene.id == sid and r.evaluator_scene["id"] == sid
          and r.evaluator_scene["checksum"] == scenefile.checksum(r.scene.raw) and cmd[cmd.index("--scene") + 1] == sid, (st, cmd))
    check("... the same content is the same id, and it is not the id the sender gave", scenefile.content_id({**scene}) == sid and sid != "annex")
    r.close()
finally:
    robots.get, registry.module, outpost_host.truth_reader = real_get, real_module, real_reader
    navapi.subprocess.Popen = real_popen

print(f"{len(failures)} failed" if failures else "all passed")
raise SystemExit(1 if failures else 0)
