"""How a navigator is built, and shut down (RFC-0038 step 6b, S0b), pinned from outside before the class moved to navcore: the sockets it
opens and in what order, the gate lease taken first and given back, the failure that closes the robot, the first events a run writes (the
`calibration` row whole, the `body_watch` row) and what it hands a run log. The sockets, the state stream and the depth sensor are
stand-ins; the patched globals are those of the module that defines `go_to`. No simulator.
Run: cd robots/duck && uv run python tests/test_navigator_construction.py"""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

from duck_lab.nav.run import Navigator
from duck_lab.plugins.tof8x8 import Tof8x8

HOME = sys.modules[Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


LOG = []


class Rpc:
    n = 0

    def __init__(self, path, timeout=5.0, client=None):
        Rpc.n += 1
        self.id = Rpc.n
        LOG.append(("Rpc", self.id, Path(path).name, client))

    def call(self, method, params=None):
        LOG.append(("call", self.id, method))
        return {}

    def close(self):
        LOG.append(("Rpc.close", self.id))


class StateStream:
    latest = None

    def __init__(self, path, hz=20, on_state=None, client=None):
        LOG.append(("StateStream", Path(path).name, hz, client, on_state is not None))

    def close(self):
        LOG.append(("StateStream.close",))


class RunLog:
    """What the navigator asks of a run log."""

    def new_session(self):
        LOG.append(("runlog.new_session",))
        return 7

    def signals(self, sid, t, values):
        LOG.append(("runlog.signals", sid))

    def frame(self, sid, t, payload):
        LOG.append(("runlog.frame", sid))

    def row(self, sid, row):
        LOG.append(("runlog.row", sid, row.get("event")))


real = {k: getattr(HOME, k) for k in ("Rpc", "StateStream", "HEALTH_S", "WATCHDOG_S")}
HOME.Rpc, HOME.StateStream, HOME.HEALTH_S, HOME.WATCHDOG_S = Rpc, StateStream, 0, 3600       # no health thread; a watchdog that never looks
Tof8x8.open = lambda self, path: LOG.append(("range.open", Path(path).name))
Tof8x8.close = lambda self: LOG.append(("range.close",))
SOCKS = {"robot": "/nonexistent/robot.sock", "depth": "/nonexistent/tof.sock", "map": "/nonexistent/map.sock"}
tmp = Path(tempfile.mkdtemp(prefix="nav-construction-"))


def build(**kw):
    LOG.clear()
    Rpc.n = 0
    return Navigator(SOCKS, **kw)


nav = build(calibration="sim", log=tmp / "a.jsonl")
check("no client: the robot's socket, no lease; the map's socket; the state stream at 20 Hz with no client name; the depth sensor opened last",
      LOG == [("Rpc", 1, "robot.sock", None), ("Rpc", 2, "map.sock", None), ("StateStream", "robot.sock", 20, None, True),
              ("range.open", "tof.sock")], LOG)
check("... and nothing is sent to the robot while it is built", not [e for e in LOG if e[0] == "call"], LOG)
check("a watchdog thread is started for the profile's anomalies block, a health thread is not (HEALTH_S 0)",
      getattr(nav, "_watchdog_thread", None) is not None and getattr(nav, "_health_thread", None) is None)
first = [json.loads(line) for line in (tmp / "a.jsonl").read_text().splitlines()]
cal = first[0]


def shown(v):
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, dict):
        return {k: shown(x) for k, x in v.items() if k not in ("wall_ns", "t")}
    if isinstance(v, list):
        return [shown(x) for x in v]
    return v


cal_n = shown(cal)
profile_digest = hashlib.sha256(json.dumps(cal_n["profile"]["data"], sort_keys=True).encode()).hexdigest()[:16]
check("the first row is the `calibration` event, then `body_watch`; nothing else yet",
      [r.get("event") for r in first] == ["calibration", "body_watch"], [r.get("event") for r in first])
check("the calibration row: ticks version, the sensor's mount, the odometry scale (1.0 in the simulator), pivot vx, the impairment, the "
      "profile's id, variant and plugins, and no local controller entry for rules@1",
      {k: v for k, v in cal_n.items() if k != "profile"} == {
          "event": "calibration", "ticks_version": cal_n["ticks_version"], "tof": {"pitch_offset_deg": 2.5, "range_kind": "radial"},
          "odom_scale": 1.0, "odom_by_speed": cal_n["odom_by_speed"], "pivot_vx_mps": -0.06, "depth_impairment": cal_n["depth_impairment"]}
      and cal_n["profile"]["id"] == "duck" and cal_n["profile"]["variant"] == "sim"
      and cal_n["profile"]["plugins"] == {"locomotion": "duck-walk@1", "range_sensing": "tof8x8@1", "localisation": "mapd@1",
                                           "looking": "duck-head@1", "local_controller": "rules@1"}, cal_n)
check("... and the profile it ran on, whole (the digest of its data)", len(profile_digest) == 16 and "data" in cal_n["profile"])
check("a navigator closes: one zero move to the robot, then the state stream and the depth sensor are closed",
      (LOG.clear(), nav.close())[1] is None and LOG == [("call", 1, "robot.move"), ("StateStream.close",), ("range.close",)], LOG)
check("... and the watchdog's clock is stopped (the navigator's closing event is set)", nav._closing.is_set())

nav = build(calibration="sim", client="lab-go")
check("a client name: the robot's socket is told it, the lease is taken before anything else (gate.acquire is the first call on the robot), "
      "the state stream carries the name, the map's socket does not",
      LOG[0] == ("Rpc", 1, "robot.sock", "lab-go") and LOG[1] == ("call", 1, "gate.acquire") and ("Rpc", 2, "map.sock", None) in LOG
      and ("StateStream", "robot.sock", 20, "lab-go", True) in LOG, LOG[:6])
LOG.clear()
nav.close()
check("... and close() sends the zero move, then releases the lease, then closes the streams",
      LOG == [("call", 1, "robot.move"), ("call", 1, "gate.release"), ("StateStream.close",), ("range.close",)], LOG)

LOG.clear()
Rpc.n = 0
try:
    Navigator(SOCKS, calibration="sim", client="lab-go", profile_path=tmp / "no-such-profile.json")
    failed = None
except Exception as e:      # noqa: BLE001
    failed = type(e).__name__
check("a profile that cannot be read, after the lease was taken: the error reaches the caller, and the robot's connection is closed; "
      "no state stream, no depth sensor, no map socket was opened",
      failed == "FileNotFoundError" and LOG == [("Rpc", 1, "robot.sock", "lab-go"), ("call", 1, "gate.acquire"), ("Rpc.close", 1)], (failed, LOG))

LOG.clear()
Rpc.n = 0
try:
    Navigator({k: v for k, v in SOCKS.items() if k != "map"}, calibration="sim", client="lab-go")
    failed = None
except ValueError as e:
    failed = str(e)
check("the duck's localisation names mapd: a navigator given no map socket is refused, naming it, and the robot's connection is closed",
      failed is not None and "mapd" in failed and "`map` socket" in failed
      and LOG == [("Rpc", 1, "robot.sock", "lab-go"), ("call", 1, "gate.acquire"), ("Rpc.close", 1)], (failed, LOG))

LOG.clear()
Rpc.n = 0
rl = RunLog()
nav = Navigator(SOCKS, calibration="sim", runlog=rl)
rows = [e for e in LOG if e[0].startswith("runlog")]
check("given a run log: a session is opened first, and the calibration and body_watch rows are handed to it under that session",
      rows[:3] == [("runlog.new_session",), ("runlog.row", 7, "calibration"), ("runlog.row", 7, "body_watch")], rows)
nav.close()

from duck_lab import joints as duck_joints, plugins  # noqa: E402
from duck_lab.nav import recovery as duck_recovery  # noqa: E402
from duck_lab.nav.kit import DUCK_KIT  # noqa: E402
from duck_lab.profile import load  # noqa: E402

check("the duck's kit: its joints, its recovery module (the numbers read at each call), its plugin loader and controller (through the loader's "
      "module at each call) and the sensor's mount as the calibration event records it",
      DUCK_KIT.joints is duck_joints.JOINTS and DUCK_KIT.recovery is duck_recovery
      and sorted(DUCK_KIT.load_plugins(load("sim"))) == ["local_controller", "localisation", "locomotion", "looking", "range_sensing"]
      and DUCK_KIT.local_controller(load("sim"), None, 0.1).ident == plugins.RULES == "rules@1"
      and DUCK_KIT.calibration(load("sim")) == {"tof": {"pitch_offset_deg": 2.5, "range_kind": "radial"}})

core = Navigator.__mro__[1]       # the class the duck's navigator builds on (its loop), whichever module it lives in


class Mine(core):
    kit = DUCK_KIT


LOG.clear()
Rpc.n = 0
mine = Mine(SOCKS, lambda: (LOG.append(("profile_source",)), load("sim"))[1], client="lab-go")
check("the loop asks its profile source after the lease is taken and before the map socket and the streams are opened",
      [e[0] if e[0] != "call" else e[2] for e in LOG] == ["Rpc", "gate.acquire", "profile_source", "Rpc", "StateStream", "range.open"], LOG)
mine.close()

check("the globals patched above are those of the module the navigator's code runs in (the patch acted: its stand-in Rpc was the one built)",
      HOME.Rpc is Rpc and Navigator.go_to.__module__ == HOME.__name__)
for k, v in real.items():
    setattr(HOME, k, v)
print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
