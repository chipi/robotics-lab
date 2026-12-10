"""The core's own navigator API for a robot with no package (RFC-0038 step 10; navcore/generic.py), on the NXT's and the EV3's profiles: what it
reads from the profile and nothing else. Its hello (contract 1.12, no drops sensed), the profile it hands its goals (the file's checksum, the one a
runner's evaluator takes of the same file; read again at each use), the run its goals write (the robot is the profile's id, the signals are the
navigator's four, the profile's joints and `move_limited_by`, the sensor's frames are range frames, the writer names this server), the odometry scale, and what it refuses
(no profile; an impairment on a variant that is not the simulator's). The goal runs through it, on nxt-web and through Mission Control, are
apps/mission-control/tests/test_nxt_navigator_sim.py. No robot package, no simulator here.
Run: make test-lego, or `uv run python tests/test_generic.py` in libs/navcore."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from navcore import generic
from runfile import mcapio
from runfile.profilestore import describe

from support import ROBOTS, check, finish

tmp = Path(tempfile.mkdtemp(prefix="generic-"))
links = {"robot": tmp / "robot.sock", "depth": tmp / "depth.sock"}

for robot in ("nxt", "ev3"):
    file = ROBOTS[robot]
    srv = generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "sim", file)
    hello = srv.call("hello", {})
    check(f"{robot}: hello is the core's server's, contract 1.12, and its robot's plugin set senses no drops",
          hello["name"] == "navcore-nav-server" and hello["contract"] == "1.12" and hello["senses"] == {"drops": False} and hello["camera"] is False, hello)
    p = srv.profile()
    check(f"{robot}: the profile it hands its goals has the checksum, version and source a runner's evaluator takes of the same file",
          p.meta["checksum"] == describe(file)["checksum"] and p.meta["source"] == "given" and p.get("id") == json.loads(file.read_text())["id"], p.meta)
    check(f"{robot}: its variant is the profile's: the simulator's (the NXT's has no colour sensor there)" if robot == "nxt" else f"{robot}: its variant is read",
          generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "real", file).profile().get("sensors.colour") is not None
          if robot == "nxt" else True)
    check(f"{robot}: the odometry scale is 1 (no localisation.odometry.scale in its profile)", srv.base_scale() == 1.0, srv.base_scale())

nxt = ROBOTS["nxt"]
srv = generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "sim", nxt)
srv.profile = lambda: generic.load("sim", nxt)
run = generic.GoalRun(srv, {"kind": "point", "params": {"x": 1.0, "y": 0.0}, "goal_run": {"id": 4, "name": "g"}})
rl = run.new_runlog("mc4-test", tmp / "out" / "mc4-test", {"id": 4, "name": "g", "kind": "point"})
final = rl.finish()
recs = mcapio.read(final.parent, keep_raw=True) if final else []
head = recs[0][2] if recs else {}
check("a goal's run is filed under the profile's id, the scene the server was given, and the goal's name", rl.key == "nxt-shooterbot/apartment/mc4-test", rl.key)
check("... its robot record is the profile's footprint, the goal run says the robot, and the writer is this server",
      head.get("robot") == {"name": "nxt-shooterbot", "radius": 0.1, "height": 0.12} and head["goal_run"]["robot"] == "nxt-shooterbot"
      and head["writer"] == {"program": "navcore-nav-server", "version": "0.1.0"}, head.get("robot"))
check("... it declares the navigator's four signals, the joints its profile names in radians (the NXT's two tracks and its shooter: the motors it measures, not its idlers) "
      "and `move_limited_by`: no IMU, no body",
      [s["name"] for s in head["signals"]] == ["nearest_mm", "block_m", "room_m", "turning", "joint_left", "joint_right", "joint_shooter", "move_limited_by"]
      and [s["unit"] for s in head["signals"] if s["name"].startswith("joint_")] == ["rad"] * 3, [s["name"] for s in head["signals"]])
check("... and its sensor's frames are range frames", rl.frame_kind == "range_frame", rl.frame_kind)
check("the navigator it builds reads those joints from a state's `joints` list, in that order", generic.kit(generic.load("sim", nxt)).joints == ("left", "right", "shooter"),
      generic.kit(generic.load("sim", nxt)).joints)
ev3_srv = generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "sim", ROBOTS["ev3"])
ev3_srv.profile = lambda: generic.load("sim", ROBOTS["ev3"])
ev3_rl = generic.GoalRun(ev3_srv, {"kind": "point", "params": {"x": 1.0, "y": 0.0}, "goal_run": {"id": 5, "name": "g"}}).new_runlog(
    "mc5-test", tmp / "out" / "mc5-test", {"id": 5, "name": "g", "kind": "point"})
ev3_names = [s["name"] for s in mcapio.read(ev3_rl.finish().parent, keep_raw=True)[0][2]["signals"]]
check("the EV3's run declares the joints its profile names (the two wheels, in radians: the connector carries them from the gate's `joints`; the caster is fixed and has none)",
      ev3_names == ["nearest_mm", "block_m", "room_m", "turning", "joint_left", "joint_right", "move_limited_by"]
      and generic.kit(generic.load("sim", ROBOTS["ev3"])).joints == ("left", "right"), ev3_names)

try:
    generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "sim", None)
    said = "built"
except ValueError as exc:
    said = str(exc)
check("must fail: no profile is refused (the core knows no robot's own)", "profile" in said, said)
try:
    generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "real", nxt, depth_impairment=3)
    said = "built"
except ValueError as exc:
    said = str(exc)
check("must fail: an impairment on the real variant is refused", "simulator" in said, said)
check("an impairment on the simulator's variant is the navigator's setting", generic.NavServer(links, tmp / "data", tmp / "out", "apartment", "t", "sim", nxt,
                                                                                               depth_impairment=3).depth_impairment == {"enabled": True, "seed": 3})
sys.argv = ["navcore.generic"]
try:
    generic.main()
    said = "ran"
except SystemExit as exc:
    said = f"exit {exc.code}"
check("the command refuses a start with no sockets or profile (usage, exit 2)", said == "exit 2", said)

shutil.rmtree(tmp, True)
finish("GENERIC NAVIGATOR API")
