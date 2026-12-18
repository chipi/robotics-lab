"""A host kind that is neither the duck nor the NXT (RFC-0028 rule 4), made of fakes in this file, drives the runner's deepest path that
runs without a simulator: outpost_runner.challenge.one, with the real Remote, a stand-in navigator process, the real Sampler and Evaluator and
outpost_runner.contact, and the simulated camera. Whatever of the duck's or the NXT's the runner still assumes fails here first: a kind
that does not name a truth port, a Pollen checkout or a scenes folder, and whose source is not one of the two kinds' sources.
No simulator, no robot's package: a stand-in registration. Run: cd libs/runner && uv run python tests/test_third_kind.py"""

import atexit
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import types
from dataclasses import dataclass
from pathlib import Path

import outpost_host
from outpost_runner import camera, challenge, contact, robots
from outpost_runner.challenges import build
from runfile import installation
from outpost_host.contactsource import Source
from outpost_host.kinds import KINDS, Kind
from outpost_host.truth import Sampler

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


KIND = "fake-sim"
tmp = Path(tempfile.mkdtemp(prefix="third-kind-"))
atexit.register(shutil.rmtree, tmp, True)
tempfile.tempdir = str(tmp)                           # the payload's socket folder, removed with the rest

# ---- the robot: a stand-in registration, as test_remote_contract's --------------------------------------------------------------
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
STAND_IN = tmp / "stand_in.py"
STAND_IN.write_text('''
import argparse, json, os, socketserver, time
ap = argparse.ArgumentParser()
ap.add_argument("--bind")
a, _ = ap.parse_known_args()
class H(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            m = req["method"]
            if m == "hello":
                r = {"name": "stand-in", "version": "0", "contract": os.environ["CONTRACT"], "kinds": ["point"], "camera": False}
            elif m == "localise":
                r = {"pose": [0.0, 0.0, 0.0]}
            elif m == "goal.status":
                time.sleep(float(os.environ["GOAL_S"]))       # the goal takes a few truth samples (20 Hz)
                r = {"state": "reached", "reason": None, "result": {"time_s": 1.0}, "broken": None, "pose": [0, 0, 0]}
            elif m == "goal.start":
                r = {"run_key": "rover/x/y"}
            else:
                r = {"ok": True}
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": r}) + "\\n").encode()); self.wfile.flush()
            if m == "stop":
                os._exit(0)
socketserver.UnixStreamServer(a.bind, H).serve_forever()
''')
fake_robot = types.SimpleNamespace(NAME="rover", PAYLOAD=[sys.executable, str(STAND_IN)], NAVIGATOR_API=["/bin/false"], SIM=tmp / "sim", PROFILE=own)
robots.get = lambda name=None: fake_robot
(tmp / "installation.json").write_text(json.dumps({"installation": 1, "robots": {"rover": {"profile": str(own)}}}))
os.environ[installation.ENV] = str(tmp / "installation.json")
from runfile.navcontract import CONTRACT  # noqa: E402

os.environ["CONTRACT"], os.environ["GOAL_S"] = CONTRACT, "0.4"
robots._resolved.clear()


class Copy:
    """The official run's copy (runfile.truthcopy) is its own test's: here the run it would copy is not written."""
    rec, follower = None, types.SimpleNamespace(dir=tmp / "no-run")
    ended = []                          # where the runner said the truth ended, and when (before or after the payload was closed)

    def __init__(self, *a, **kw):
        pass

    def truth_ended(self, last_ns):
        Copy.ended.append((last_ns, calls["payload_closed"]))

    def pump(self):
        pass

    def stats(self):
        return {"ticks": 0}

    def run_time(self, sampler_t):
        return None


from outpost_runner import remote  # noqa: E402

remote.TruthCopy = Copy
_close = remote.Remote.close


def counted_close(self, *a, **kw):
    calls["payload_closed"] += 1
    return _close(self, *a, **kw)


remote.Remote.close = counted_close


# ---- the kind: every field a fake ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class FakeHost:
    """A host with nothing of the duck's or the NXT's: no truth port, no Pollen checkout, no scenes folder."""
    kind: str
    source: Path
    state: Path


CHECKER = tmp / "checker.py"
CHECKER.write_text('''
import json, os, sys, time
rows = len(open(os.path.join(sys.argv[1], "truth.jsonl")).read().splitlines())      # read at its start, as the real one does
time.sleep(float(os.environ["CHECK_S"]))        # the real checker poses MuJoCo at every sample: about 1 s for a challenge run
print(json.dumps([{"samples": rows, "posed": 0, "joints": "recorded", "contacts": [], "gaps": {}, "pairs": []}]))
''')
os.environ["CHECK_S"] = "1.0"


class RecordingSampler(Sampler):
    """The samples the sampler took in the run, whether or not anything was watching."""
    seen = []

    def sample(self):
        s = super().sample()
        RecordingSampler.seen.append(s)
        return s


class RecordingEvaluator(challenge.Evaluator):
    """The sample times the evaluator was given."""
    checked = []

    def check(self, t, truth, z):
        RecordingEvaluator.checked.append(t)
        return super().check(t, truth, z)


challenge.Sampler, challenge.Evaluator = RecordingSampler, RecordingEvaluator
slow = {"contacts_s": 0.0}             # how long the kind takes to name its source (the real one builds nothing slow; a runner's setup can)

calls = {"world": [], "reset": [], "down": [], "truth_reads": 0, "truth_closed": 0, "contacts": [], "payload_closed": 0}
where = {"pose": (0.0, 0.0, 0.0), "truth": True, "touches": None, "checker": False}       # what the fake simulator's truth says now, and whether it has one
source_by = {"by": "circle"}            # the one name `by_source` knows that a physics-less source takes


class FakeReader:
    def read(self):
        calls["truth_reads"] += 1
        return where["pose"], 0.116, (1.0, 0.0, 0.0, 0.0), None

    def close(self):
        calls["truth_closed"] += 1


class FakeTouchReader(FakeReader):
    """A reader whose simulator reports its touches, as the duck's patched body server does: a foot on the floor, and `where["touches"]`."""

    def touches(self):
        return [{"part": "wheel", "other": where["touches"]["floor"], "first_t": 0.0, "last_t": 0.0, "depth_m": 0.001, "steps": 1},
                *([{"part": "bumper", "other": where["touches"]["hit"], "first_t": 0.0, "last_t": 0.0, "depth_m": 0.002, "steps": 3}]
                  if where["touches"]["hit"] else [])]


SOCKETS = {k: tmp / f"{k}.sock" for k in ("robot", "depth", "map", "camera")}     # the kind's: the host holds none


def fake_parse(d, path):
    return FakeHost(KIND, path, tmp / "state")


def fake_world(host, scene, out=None):
    path = Path(out or tmp / "worlds") / f"{scene.id}.world"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"world of {scene.id}: {len(scene.boxes)} boxes\n")
    calls["world"].append(path)
    return path


def fake_contacts(host, sampler, obstacles=(), floors=(), checker=None):
    calls["contacts"].append((sampler.period, sorted(obstacles), checker))
    time.sleep(slow["contacts_s"])
    if sampler.touching:
        return Source("simulator", 0.01, [sys.executable, str(CHECKER)] if where["checker"] else None, frozenset(floors))
    return Source(source_by["by"], sampler.period) if source_by["by"] else None


fake_kind = Kind(parse=fake_parse, world=fake_world, reset=lambda host, *scene: calls["reset"].append(scene),
                 down=lambda host, *scene: calls["down"].append(scene), has_truth=lambda host: where["truth"],
                 truth_address=lambda host: ("127.0.0.1", 9), truth=lambda host: FakeTouchReader() if where["touches"] else FakeReader(), contacts=fake_contacts,
                 checkout=lambda host: None, socket=lambda host, name: SOCKETS.get(name), simulates=lambda host: ("fake-range",))
KINDS[KIND] = fake_kind
try:
    host = outpost_host.parse({"host": 1, "kind": KIND}, tmp / "host-source")
    check("the kind's own parse reads its host description (no duck key, no nxt key)", isinstance(host, FakeHost) and host.kind == KIND, host)
    check("the kind answers has_truth and truth_address from the table", outpost_host.has_truth(host) is True and outpost_host.truth_address(host) == ("127.0.0.1", 9))
    check("a kind with no checkout names none: the run's build says unknown", outpost_host.checkout(host) is None)

    # ---- challenge.one: a challenge run on the fake kind ---------------------------------------------------------------------------
    seed = 1
    scene = build("1", seed)
    where["pose"] = (scene.goal[0], scene.goal[1], 0.0)        # the fake simulator's robot stands on the goal
    data, out = tmp / "data", tmp / "out"
    os.environ["GOAL_S"] = "2.2"        # past the 40th truth sample: the runner counts the payload's connections to the truth's address
    slow["contacts_s"] = 0.3            # the runner's setup after the sampler's first sample (the source, the evaluator, the navigator) takes this long
    class StandIn:
        """The host service's session, for a kind that is no service's: the course asks it to restart the simulator in the scene, and it does so by the kind's own reset."""
        def restart(self, scene=None, start=None):
            outpost_host.reset(host, str(outpost_host.world(host, build("1", seed))))
            return host

    row = challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
    slow["contacts_s"] = 0.0
    os.environ["GOAL_S"] = "0.1"
    run_out = next((out / scene.id).iterdir())
    result = json.loads((run_out / "result.json").read_text())
    log = [json.loads(x) for x in (run_out / "truth.jsonl").read_text().splitlines()]
    check("the truth log starts with the sampler's first sample, whatever the runner's setup takes after it",
          log and log[0]["wall_ns"] == RecordingSampler.seen[0].wall_ns, (log[0]["wall_ns"] - RecordingSampler.seen[0].wall_ns) / 1e9 if log else None)
    check("... and every sample the sampler took is in the log, in order",
          [r["wall_ns"] for r in log] == [x.wall_ns for x in RecordingSampler.seen], (len(log), len(RecordingSampler.seen)))
    check("the evaluator was given the first sample too: its first time is the sampler's start", RecordingEvaluator.checked
          and RecordingEvaluator.checked[0] < 0.1, RecordingEvaluator.checked[:3])
    check("every row carries the sample's run-relative t, the sampler's clock (the evaluator's and the contact's): the first is at the start",
          all(r.get("t") == x.t for r, x in zip(log, RecordingSampler.seen)) and log[0].get("t", 1) < 0.1, [r.get("t") for r in log[:3]])
    check("the service's restart (here its stand-in) asked the kind for the world and the reset, and the runner for the same world again for its own copy",
          calls["world"][0] == tmp / "worlds" / f"{scene.id}.world" and len(calls["world"]) == 2 and calls["reset"] == [(str(calls["world"][0]),)], calls)
    check("the world as simulated is the kind's file, copied into the run", (run_out / "scene.xml").read_text() == f"world of {scene.id}: {len(scene.boxes)} boxes\n")
    check("the sampler read the truth through the kind's reader and closed it", calls["truth_reads"] > 1 and calls["truth_closed"] >= 1, calls)
    check("the truth log is the fake's: its poses and its height", (run_out / "truth.jsonl").exists()
          and json.loads((run_out / "truth.jsonl").read_text().splitlines()[0])["z"] == 0.116)
    check("the evaluator reads the fake's pose at the goal: the run passes", row["pass"] is True and result["pass"] is True, row)
    check("the kind's contact source is asked once with the sampler, the scene's obstacles, and the robot's checker script",
          len(calls["contacts"]) == 1 and calls["contacts"][0][1] == sorted(b.name for b in scene.boxes)
          and calls["contacts"][0][2] == fake_robot.SIM / "contacts.py", calls["contacts"])
    check("the result records the source the kind gave, and its time resolution (the sampler's period)",
          result["contact"] == {"by": "circle", "step_s": calls["contacts"][0][0]}, result.get("contact"))
    check("the run's build names no simulator checkout for a kind that has none", row["build"]["sim"] == "unknown", row["build"])
    route = row["payload_truth_connections"]
    check("the payload's connections to the truth are counted at the kind's address (where the kernel says), and it holds none",
          route["max"] in (None, 0) and (route["checks"] >= 1 or not Path("/proc/net/tcp").exists()), route)

    # ---- a kind with no contact source: no verdict, said without naming a duck --------------------------------------------------
    source_by["by"] = None
    row = challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
    check("a kind with no contact source gives no verdict, and the reason says the kind gave none, not that the host is a duck",
          row["pass"] is None and row["contact"]["by"] == "none" and "a duck host" not in row["no_verdict"] and "this host's kind gave no contact source" in row["no_verdict"], row.get("no_verdict"))

    # ---- a source name the runner does not evaluate ---------------------------------------------------------------------------------
    source_by["by"] = "fake"
    try:
        challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
        said = None
    except ValueError as e:
        said = str(e)
    check("a source named by a kind that the evaluator has no reading of is refused by name, not evaluated as another", said is not None
          and "'fake'" in said, said)
    source_by["by"] = "circle"

    # ---- a kind whose simulator reports touches: evaluated by them, the source named as the kind says it, a touch of an obstacle fails the run
    where["touches"] = {"floor": scene.floors[0].name, "hit": None}
    row = challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
    check("a kind with touches and a foot on its floor: evaluated by the simulator's source, at the step the kind says, and the run passes",
          row["pass"] is True and row["contact"]["by"] == "simulator" and row["contact"]["step_s"] == 0.01 and row["contact"]["checked"] is True, row.get("contact"))
    where["touches"]["hit"] = scene.boxes[0].name
    row = challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
    check("must fail: the same kind's touch into a scene obstacle fails the run, naming the obstacle and the part", row["pass"] is False
          and row["failed"] and row["failed"][0].startswith("contact at") and f"bumper into {scene.boxes[0].name}" in row["failed"][0], row.get("failed"))
    # ---- the log ends at the verdict: the checker (about 1 s on the duck) reads a log that is no longer written
    where["touches"], where["checker"] = {"floor": scene.floors[0].name, "hit": None}, True
    RecordingSampler.seen.clear()
    RecordingEvaluator.checked.clear()
    calls["payload_closed"] = 0
    time.sleep(1.1)                     # a run's folder is named by the second: this run is not the last one's, whose log it would append to
    row = challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
    run_out = max((out / scene.id).iterdir())
    log = [json.loads(x) for x in (run_out / "truth.jsonl").read_text().splitlines()]
    check("the run with a slow checker is evaluated by the simulator's touches and the checker's reading is recorded beside them",
          row["pass"] is True and row["contact"]["by"] == "simulator" and row["contact"]["repose"]["checked"] is True, row.get("contact"))
    check("the truth log ends at the verdict: it has the rows the evaluator counted, none logged while the checker ran",
          len(log) == row["truth_samples"] and len(RecordingEvaluator.checked) == row["truth_samples"], (len(log), row["truth_samples"], len(RecordingEvaluator.checked)))
    check("... and the checker read the whole log, not a log still being written", row["contact"]["repose"]["samples"] == row["truth_samples"],
          (row["contact"]["repose"]["samples"], row["truth_samples"]))
    check("the copy is told the truth ended at the log's last sample, before the navigator is closed (its last tick is after the truth)",
          Copy.ended and Copy.ended[-1] == (log[-1]["wall_ns"], 0), (Copy.ended[-1:], log[-1]["wall_ns"]))
    where["checker"] = False
    where["touches"] = {"floor": "no-such-floor", "hit": None}
    row = challenge.one(StandIn(), "1", seed, data, out, payload=fake_robot.PAYLOAD)
    check("a kind's touches that never touch a floor: no verdict (the op answered nothing), by the simulator's source",
          row["pass"] is None and row["contact"]["by"] == "simulator" and row["contact"]["checked"] is False, row.get("contact"))
    where["touches"] = None

    # ---- outpost-runner explore on the fake kind: its truth log and its guard get every sample from the sampler's t=0, as a challenge's do
    import outpost_host.truth
    from outpost_runner import explore_run

    class SlowRemote(remote.Remote):
        def __init__(self, *a, **kw):
            time.sleep(0.3)             # the runner's setup after the sampler's first sample (the real Remote's takes a few tenths)
            super().__init__(*a, **kw)

    from outpost_runner import hostsession
    saved = remote.Remote, outpost_host.truth.Sampler, sys.argv, hostsession.Session
    remote.Remote, outpost_host.truth.Sampler = SlowRemote, RecordingSampler

    class StandInSession:
        """The courses ask the host service for their host; this kind is no service's, so the session answers with the kind's own host."""
        def __init__(self, *a, **kw):
            pass

        def up(self, scene=None):
            return host
    hostsession.Session = StandInSession
    RecordingSampler.seen.clear()
    calls["payload_closed"] = 0
    explore_out = tmp / "explore-out"
    sys.argv = ["outpost-runner explore", "--minutes", "0.1", "--out", str(explore_out), "--data", str(tmp / "explore-data"), "--no-objects",
                "--payload", f"{sys.executable} {STAND_IN}"]
    try:
        explore_run.main()
    finally:
        remote.Remote, outpost_host.truth.Sampler, sys.argv, hostsession.Session = saved
    elog = [json.loads(x) for x in (explore_out / "truth.jsonl").read_text().splitlines()]
    check("outpost-runner explore: the truth log starts with the sampler's first sample, whatever the runner's setup takes after it",
          elog and elog[0]["wall_ns"] == RecordingSampler.seen[0].wall_ns, (elog[0]["wall_ns"] - RecordingSampler.seen[0].wall_ns) / 1e9 if elog else None)
    check("outpost-runner explore: ... and every sample the sampler took is in the log, in order, and the log ends with the run (no verdict, no checker after it)",
          [r["wall_ns"] for r in elog] == [x.wall_ns for x in RecordingSampler.seen], (len(elog), len(RecordingSampler.seen)))
    check("outpost-runner explore: the copy is told the truth ended at the log's last sample, before the navigator is closed",
          Copy.ended and Copy.ended[-1] == (elog[-1]["wall_ns"], 0), (Copy.ended[-1:], elog[-1]["wall_ns"]))

    # ---- a host of the kind with no truth (a real robot's host file, said by the kind): nothing reads one
    where["truth"] = False
    refusals = {}
    for what, fn in (("sampler", lambda: Sampler(host)), ("camera", lambda: camera.CameraServer(host, outpost_host.socket(host, "camera"))),
                     ("reader", lambda: outpost_host.truth_reader(host))):
        try:
            fn()
            refusals[what] = None
        except ValueError as e:
            refusals[what] = str(e)
    check("must fail: a host with no truth has no sampler, no camera and no reader: each refuses, saying so", all(r and "no truth" in r for r in refusals.values()), refusals)
    said = remote.evaluator_truth(host)
    check("the run records the host read no truth, and why, without naming a duck's host-file key (truth_port)",
          said["available"] is False and "truth_port" not in said["reason"] and str(host.source) in said["reason"], said)
    check("the profile variant follows the kind's has_truth: a host with none is the real robot's", robots.variant(host) == "real")
    where["truth"] = True

    # ---- the simulated camera, on the kind's reader ------------------------------------------------------------------------------
    class Eye:
        cfg = {"hfov_deg": 60.0, "range_m": 3.0, "period_s": 0.2}

        def __init__(self):
            self.saw = []

        def detect(self, pose):
            self.saw.append(pose)
            return []

    eye, where["pose"], before = Eye(), (1.5, -0.5, 0.25), calls["truth_reads"]
    server = camera.CameraServer(host, outpost_host.socket(host, "camera"), camera=eye).start()
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(outpost_host.socket(host, "camera")))
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "camera.detect"}\n')
            reply = json.loads(s.makefile().readline())
    finally:
        server.stop()
    check("the camera looks at the pose the kind's reader gave, and answers with no pose", eye.saw == [(1.5, -0.5, 0.25)]
          and set(reply["result"]) == {"wall_ns", "detections"} and calls["truth_reads"] > before, (eye.saw, reply))
finally:
    del KINDS[KIND]

check("the fake kind is removed from the table after the test", list(KINDS) == ["pollen-duck-sim", "mujoco"], list(KINDS))
print("test_third_kind", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
