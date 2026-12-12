"""The EV3 adapter (RFC-0036 section 2.2): Mission Control against apps/ev3-gate/ev3_gate.py --fake, the real program on fake hardware,
reached over its gate socket and nothing else. Never a real brick. The shared contract is test_adapter_contract.py; this is what is the
EV3's: its robot file, its state (duty cycles, gyro, range), the brick's two stops showing as flags and alarms, the lease, STOP and the
takeover list as the brick's gate keeps them, a goal refused for lack of a navigator.
Run: make test-control"""

import atexit
import json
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

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.lego import LegoAdapter, LegoWatcher
from mission_control.robots import ConfigError, RobotConfig

ROOT = Path(__file__).resolve().parents[3]
GATE_FILE = ROOT / "apps" / "ev3-gate" / "ev3_gate.py"
FILE = json.loads((ROOT / "apps" / "mission-control" / "robots.ev3" / "ev3-1.json").read_text())
tmp = Path(tempfile.mkdtemp(prefix="mc-ev3-"))
atexit.register(shutil.rmtree, tmp, True)

brick = subprocess.Popen([sys.executable, str(GATE_FILE), "--fake", "--port", "0", "--takeover", "operator-laptop"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
PORT = int(brick.stdout.readline().split("listening on ")[1].split()[0].rsplit(":", 1)[1])
FILE["adapter"]["gate"] = f"127.0.0.1:{PORT}"
FILE["adapter"]["allow_real_runs"] = True       # a file that holds the EV3 itself is a real robot: a hand drive asks for the key (the gate is --fake)


def raw(method, url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def wait(cond, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def refused_as(block, says, file=None):
    try:
        LegoAdapter(RobotConfig({**(file or FILE), "adapter": block}))
    except ConfigError as exc:
        return says in str(exc)
    return False


# --- the robot file ----------------------------------------------------------------------------------------------------------------
check("a robot file with no gate is refused, saying the adapter has no default address", refused_as({"type": "lego", "gate_program": "ev3-gate", "full_speed_mps": 0.3, "full_turn_rps": 1.5}, '"gate": "host:port"'))
check("a gate that is not host:port is refused", refused_as({**FILE["adapter"], "gate": "http://brick"}, "host:port") and refused_as({**FILE["adapter"], "gate": "brick"}, "host:port"))
check("with no speeds and none in the factsheet it is refused", refused_as({"type": "lego", "gate_program": "ev3-gate", "gate": "b:1"}, "full_speed_mps and full_turn_rps"))
a = LegoAdapter(RobotConfig(FILE))
check("the adapter has the gate's address and turns speeds to tracks as the NXT's does", a.address_text == f"127.0.0.1:{PORT}" and a.tracks(0.3, 0.0) == (100, 100) and a.tracks(0.0, 1.5) == (-50, 50))

w = LegoWatcher("ev3-gate")
ok = {"battery_pct": 80, "flags": {"deadman_stop": False, "obstacle_stop": False}, "sensors": {"range": {"range_m": 0.1}}}
names = lambda out: [(x["anomaly"], x["severity"], x["module"]) for x in out]
check("a healthy EV3 raises nothing", w.update(ok, True, 1.0) == [])
out = w.update({**ok, "flags": {"deadman_stop": False, "obstacle_stop": True}}, True, 2.0)
check("an obstacle stop is one minor alarm of ev3-gate, with the range in cm", names(out) == [("obstacle_stop", "minor", "ev3-gate")] and "(10 cm)" in out[0]["summary"], out)
out = w.update({**ok, "flags": {"deadman_stop": True, "obstacle_stop": False}}, True, 3.0)
check("a deadman stop is major and says 0.6 s, the brick's", names(out) == [("deadman_stop", "major", "ev3-gate")] and "0.6 s" in out[0]["summary"], out)
check("going offline after being online is link_lost", names(w.update(None, False, 4.0)) == [("link_lost", "major", "ev3-gate")])
out = LegoAdapter(RobotConfig(FILE)).make_watcher().update({**ok, "battery_pct": 10}, True, 1.0)
check("a low battery is the rule's, in the EV3's module and words", names(LegoAdapter(RobotConfig(FILE)).make_watcher().update({**ok, "battery_pct": 10}, True, 1.0)) == [("low_battery", "major", "ev3-gate")], out)

# --- the navigator: only a robot whose profile declares one is given the core's (RFC-0038 step 11) ---------------------------------------
from mission_control.wire import NavigatorClient  # noqa: E402
from mission_control.errors import ApiError  # noqa: E402

NAV = {"goal_kinds": ["point"], "conditions": ["within_s"]}
declared = LegoAdapter(RobotConfig({**FILE, "adapter": {**FILE["adapter"], "navigator": "127.0.0.1:8691"}, "capabilities": {**FILE["capabilities"], "navigator": NAV}}))
nav = declared.make_navigator(None)
check("a robot whose capabilities declare a navigator is given the shared navigator client, at the robot file's `navigator` address", type(nav) is NavigatorClient and nav.address == ("127.0.0.1", 8691),
      (type(nav).__name__, getattr(nav, "address", None)))
try:
    LegoAdapter(RobotConfig(FILE)).make_navigator(None)
    check("one that declares none is refused with 501, as before", False)
except ApiError as exc:
    check("one that declares none is refused with 501, as before", exc.status == 501 and exc.code == "not_built", (exc.status, exc.code))

# --- Mission Control on the brick -----------------------------------------------------------------------------------------------
mc = MissionControl([RobotConfig(FILE)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
call = lambda method, path, body=None: raw(method, BASE + path, body)
robot = lambda: call("GET", "/robots/ev3-1")[1]["robot"]


def gate_state():
    """The brick's own account (a second connection to its gate), not Mission Control's view of it."""
    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        f = s.makefile("rw")
        f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "robot.state"}) + "\n")
        f.flush()
        return json.loads(f.readline())["result"]


def gate_who():
    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        f = s.makefile("rw")
        f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "gate.who"}) + "\n")
        f.flush()
        return json.loads(f.readline())["result"]


def gate_set(**params):
    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        f = s.makefile("rw")
        f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "fake.set", "params": params}) + "\n")
        f.flush()
        f.readline()
    time.sleep(0.12)        # past the brick's sensor refresh


duty = lambda: gate_state()["fake_hardware"]["duty"]

try:
    check("the EV3 is online through its gate, free", wait(lambda: robot()["online"]) and robot()["lock"]["holder"] is None, robot())
    r = robot()
    st = r["status"]
    check("its status is the brick's: idle tracks, the battery in percent (7400 mV of the assumed 6.0-8.4 V), the link, no pose",
          wait(lambda: (robot()["status"] or {}).get("mode") == "idle") and st["tracks"] == {"left": 0, "right": 0} and st["battery_mv"] == 7400
          and st["battery_pct"] == 58 and st["link"] == "local" and st["fake"] is True and "pose" not in st, st)
    check("the state carries the wheels' motor angles in radians by the URDF's joint names (`status.joints`, CONTRACT): zero is an angle",
          wait(lambda: robot()["status"].get("joints") == {"left": 0.0, "right": 0.0}), robot()["status"].get("joints"))
    gate_set(positions={"left": 360, "right": -180})
    check("and they follow the brick's wheel positions: 360 degrees is 2 pi, -180 is -pi; the idler-less base has nothing else to report",
          wait(lambda: robot()["status"].get("joints") == {"left": 6.28319, "right": -3.14159}), robot()["status"].get("joints"))
    check("and the ports those motors are on, as the brick has them (`status.joint_ports`, CONTRACT): B left, C right, the gate's own configuration",
          wait(lambda: robot()["status"].get("joint_ports") == {"left": "B", "right": "C"}), robot()["status"].get("joint_ports"))
    check("the wheels' measured speeds are `status.joint_velocities` in rad/s by joint name, as the duck's are; zero is a speed, and a brick that sends none sends none",
          wait(lambda: robot()["status"].get("joint_velocities") == {"left": 0.0, "right": 0.0}), robot()["status"].get("joint_velocities"))
    gate_set(speeds={"left": 180, "right": -90})
    check("... and they follow the tacho's speed: 180 degrees a second is pi rad/s, -90 is -pi/2",
          wait(lambda: robot()["status"].get("joint_velocities") == {"left": 3.14159, "right": -1.5708}), robot()["status"].get("joint_velocities"))
    gate_set(speeds={"left": 0, "right": 0})
    check("no `joint_targets` for the EV3: a wheel has no commanded angle, and a duty cycle is a power, not an angle", "joint_targets" not in robot()["status"], robot()["status"])
    gate_set(positions={"left": 0, "right": 0})
    check("the lock says the gate protocol it speaks", robot()["lock"].get("protocol") == 1, robot()["lock"])
    check("no recording: the brick has none, and none is said to have failed", st["recording"] is None and st["recording_error"] is None, st)
    check("the range sensor reads nothing in range (None), the gyro its angle and rate, under the ids the robot file gives",
          st["sensors"] == {"range": {"range_m": None}, "gyro": {"angle_deg": 0.0, "rate_dps": 0.0}}, st["sensors"])
    check("no stop flag", st["flags"] == {"deadman_stop": False, "obstacle_stop": False}, st["flags"])
    fx = call("GET", "/robots/ev3-1/facts")[1].get("facts", {})
    check("facts: an EV3 whose software is the gate program, over the gate", fx["identity"]["model"] == "EV3" and fx["software"][0]["name"] == "ev3-gate"
          and fx["interface"]["via"] == "ev3-gate" and fx["battery"] == {"mv": 7400, "pct": 58} and fx["absent"] == [], fx)

    st_, b = call("POST", "/robots/ev3-1/lock", {"client": "page"})
    sess = b["lock"]["session"]
    check("acquire takes the brick's lock, and Mission Control shows who holds it", st_ == 200 and wait(lambda: robot()["lock"]["holder"] == "page"), (st_, b))
    st_, b2 = call("POST", "/robots/ev3-1/lock", {"client": "phone"})
    check("a second client is refused, naming the holder", st_ == 409 and b2["error"]["code"] == "held" and b2["error"]["holder"] == "page", b2)

    st_, b = call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 0.15, "vyaw": 0.0})
    check("drive: a half-speed forward is both duty cycles at 50, on the brick's motors", st_ == 200 and duty() == [50, 50], (st_, b, duty()))
    check("the state follows: moving, velocity from the tracks", wait(lambda: robot()["status"]["mode"] == "moving" and abs(robot()["status"]["velocity"]["vx"] - 0.15) < 0.01), robot()["status"])
    call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 0.0, "vyaw": 1.5})
    check("a full counter-clockwise turn is the right track 50 ahead and the left 50 back", duty() == [-50, 50], duty())
    call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 9.0, "vyaw": 0.0})
    check("more than the robot's limit is clamped to a full command", duty() == [100, 100], duty())

    # the brick stops itself when the drives stop: Mission Control sees the flag and raises the alarm
    alarms = lambda name: [e for e in mc.bus.since(0, 100000)[0] if e["kind"] == "anomaly" and e["anomaly"]["anomaly"] == name]
    check("with no drive for a moment the brick's deadman stops the motors", wait(lambda: duty() == [0, 0], 3), duty())
    check("Mission Control shows it as a status flag, and as a major alarm on the robot's view",
          wait(lambda: robot()["status"]["flags"]["deadman_stop"], 5) and wait(lambda: alarms("deadman_stop")) and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "deadman_stop", robot()["alarms"])
    check("the state reads stopped, not moving, whatever was last asked", robot()["status"]["mode"] == "stopped" and robot()["status"]["velocity"] == {"vx": 0.0, "vyaw": 0.0}, robot()["status"])

    gate_set(range_cm=9)
    check("the range is in the state, in metres", wait(lambda: (robot()["status"]["sensors"].get("range") or {}).get("range_m") == 0.09), robot()["status"]["sensors"])
    call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 0.15, "vyaw": 0.0})
    check("a drive forward under 15 cm is stopped by the brick, and Mission Control says so",
          duty() == [0, 0] and wait(lambda: robot()["status"]["flags"]["obstacle_stop"]) and wait(lambda: alarms("obstacle_stop")), (duty(), robot()["status"]["flags"]))
    call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": -0.15, "vyaw": 0.0})
    check("a drive backward under 15 cm goes", duty() == [-50, -50], duty())
    check("the commanded duty is `status.joint_powers`, percent by joint name, named for what it is (a power, never `joint_targets`)",
          wait(lambda: robot()["status"].get("joint_powers") == {"left": -50, "right": -50}) and "joint_targets" not in robot()["status"], robot()["status"].get("joint_powers"))
    gate_set(range_cm=None)

    st_, b = call("POST", "/robots/ev3-1/lock/renew", {"session": sess})
    check("renew", st_ == 200 and b["lock"]["expires_in_s"] > 0, b)
    st_, b = call("POST", "/robots/ev3-1/drive", {"session": "made-up", "vx": 0.1})
    check("a session that is not Mission Control's is refused", st_ == 409 and b["error"]["code"] == "no_lease", b)

    # STOP: anyone, no lease
    call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 0.15, "vyaw": 0.0})
    st_, b = call("POST", "/robots/ev3-1/stop", {"client": "bystander"})
    check("STOP from anyone is confirmed and the brick's motors are told to stop", st_ == 200 and b["stop"]["confirmed"] is True and duty() == [0, 0], (b, duty()))
    st_, b = call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 0.1})
    check("the holder's next drive is refused with the reason", st_ == 409 and b["error"]["code"] == "lease_ended" and "stopped_by" in b["error"]["reason"], b)
    check("and the lock shows free", wait(lambda: robot()["lock"]["holder"] is None))

    # the takeover list is the brick's (--takeover), not the robot file's
    call("POST", "/robots/ev3-1/lock", {"client": "phone"})
    st_, b = call("POST", "/robots/ev3-1/lock/takeover", {"client": "script"})
    check("takeover by a name that is not on the brick's list is refused", st_ == 403 and b["error"]["code"] == "not_allowed", b)
    st_, b = call("POST", "/robots/ev3-1/lock/takeover", {"client": "operator-laptop"})
    check("by one that is: the laptop holds it", st_ == 200 and wait(lambda: robot()["lock"]["holder"] == "operator-laptop"), b)
    call("DELETE", "/robots/ev3-1/lock", {"session": b["lock"]["session"]})
    check("release frees it", wait(lambda: robot()["lock"]["holder"] is None))

    # a goal: refused for lack of a navigator, as the NXT's is
    st_, b = call("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}}, "robots": ["ev3-1"]})
    check("a goal is refused for lack of a navigator, as a run", st_ == 201 and b["run"]["state"] == "refused" and "no navigator" in b["run"]["reason"], b)
    check("the map and the sighting are refused (the EV3 has no map, no camera)", call("GET", "/robots/ev3-1/map")[0] == 404 and call("GET", "/robots/ev3-1/sighting")[0] == 404)

    # the client's connection to the brick closing (Mission Control gone, the network down): the brick stops by itself, well before its deadman
    st_, b = call("POST", "/robots/ev3-1/lock", {"client": "page"})
    sess = b["lock"]["session"]
    call("POST", "/robots/ev3-1/drive", {"session": sess, "vx": 0.15, "vyaw": 0.0})
    check("driving", duty() == [50, 50], duty())
    runtime = mc.robots["ev3-1"]
    runtime.gate.close(runtime.sessions[sess].cid)
    check("the connection closing stops the motors at the brick, not at its deadman (within 0.3 s), and frees the lease",
          wait(lambda: duty() == [0, 0], 0.3) and gate_who()["holder"] is None, (duty(), gate_who()))
finally:
    if brick.poll() is None:
        brick.terminate()
        try:
            brick.wait(timeout=10)
        except subprocess.TimeoutExpired:
            brick.kill()
    brick.stdout.close()
finish("test_ev3_adapter")
