"""What the core's server and payload do for a robot that gives them nothing of its own (RFC-0038 step 6c): a NavServer with no map service
answers `map` with `no_map`, lists no calibration procedures, takes the odometry scale as 1, and says it has no run log or navigator rather
than naming a duck; a Payload with no sites folder refuses a site. The duck's subclasses override each of these; this pins the rest.
No simulator. Run: cd robots/duck && uv run python tests/test_server_defaults.py"""

import sys
import tempfile
import types
from pathlib import Path

from navcore import payload as core_payload
from navcore import server as core_server
from navcore.interfaces import NO_DROPS

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="server-defaults-"))
srv = core_server.NavServer({"robot": tmp / "gate.sock", "depth": tmp / "depth.sock"}, tmp / "data", tmp / "out")
try:
    srv.call("hello", {})
    said = "answered"
except NotImplementedError as exc:
    said = str(exc)
check("hello of a server that gives no range plugin says so, and does not make up what its robot senses (1.11)", "range plugin" in said, said)
srv.range_sensing = lambda: types.SimpleNamespace(drops=NO_DROPS)
hello = srv.call("hello", {})
check("hello names the core's server, with no camera", hello["name"] == "navigator-server" and hello["version"] == "0.2.0"
      and hello["camera"] is False and hello["senses"] == {"drops": False}, hello)
check("a robot that serves no map answers `map` with no_map", srv.call("map", {}) == {"error": {"code": "no_map", "message": "this robot serves no map"}},
      srv.call("map", {}))
check("calibration.list lists none", srv.call("calibration.list", {}) == {"procedures": []})
check("calibration.start of anything is unknown_procedure", (srv.call("calibration.start", {"procedure": "odometry_scale"}).get("error") or {}).get("code")
      == "unknown_procedure", srv.call("calibration.start", {"procedure": "odometry_scale"}))
check("calibration.status is idle", srv.call("calibration.status", {})["state"] == "idle")
pose = srv.call("site_pose", {"odom": {"x": 1.0, "y": 0.5, "yaw": 0.3}})
check("site_pose with no profile scale: odometry as it is (scale 1), in no frame", pose == {"x": 1.0, "y": 0.5, "yaw": 0.3, "frame": "site", "placed": False}, pose)
srv._gate_holder = lambda: None
started = srv.call("goal.start", {"kind": "point", "params": {"x": 1, "y": 0}})
check("a goal on a core server with no run log: start_failed, saying a robot's GoalRun gives it",
      started["error"]["code"] == "start_failed" and "gives its run log" in started["error"]["message"], started)
check("... and the server is not left busy", srv.run is None and srv.call("goal.status", {})["state"] == "idle")
check("the refusals the core makes itself are unchanged: an unknown kind",
      srv.call("goal.start", {"kind": "dance"})["error"]["code"] == "unknown_kind")

try:
    core_payload.Payload({"robot": tmp / "r"}, tmp / "pout", tmp / "pdata", "apartment", "n1")
    got = None
except NotImplementedError as e:
    got = str(e)
check("a core Payload with no run log says a robot's Payload gives it", got is not None and "gives its run log" in got, got)
pl = core_payload.Payload.__new__(core_payload.Payload)
pl.objects_on, pl.sites, pl.site = False, None, None
try:
    pl._objects({"site": "kitchen"})
    got = None
except ValueError as e:
    got = str(e)
check("an explore that names a site with no sites folder is refused with a message", got is not None and "without a sites folder" in got, got)
check("the payload takes point and explore, and names itself", core_payload.Payload.kinds == ("point", "explore") and core_payload.Payload.name == "navcore-payload")

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
