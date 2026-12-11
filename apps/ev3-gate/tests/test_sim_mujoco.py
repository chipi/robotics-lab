"""The EV3's gate on MuJoCo hardware (LEGO-V1 step 2, RFC-0037): ev3_sim.py (ev3_gate.py on a simulated brick) drives robots/ev3-base in the apartment, and the
gate's own rules (the 15 cm forward stop, the 0.6 s deadman) act on what the physics reads. The program runs as a subprocess on a free
loopback port and is driven over the socket, as Mission Control drives it. Nothing here touches a brick.

Needs the meshes `make robots-lego` builds and MuJoCo in nxt-web's venv (make nxt-sync): without them it prints SKIP and says why.
Run: make test-ev3, or apps/nxt-web/.venv/bin/python apps/ev3-gate/tests/test_sim_mujoco.py (ev3_gate.py and ev3_sim_mujoco.py are found
on PYTHONPATH first: tests/run_mutants.py)."""

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import urllib.error
import urllib.request

from ev3test import SIM_PROGRAM, Wire, check, finish

REPO = Path(__file__).resolve().parents[3]
XML = REPO / "robots" / "ev3-base" / "robot.xml"
SCENE = REPO / "scenes" / "apartment" / "scene.json"
START = (0.0, 2.0, math.pi / 2)             # facing north, down the corridor to the north wall

if not (XML.parent / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the EV3 gate on MuJoCo: no meshes in {}/meshes (make ldraw-fetch robots-lego builds them)".format(XML.parent))
    sys.exit(0)
try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the EV3 gate on MuJoCo: this interpreter has no mujoco (nxt-web's venv does: make nxt-sync)")
    sys.exit(0)

import ev3_gate  # noqa: E402
import ev3_sim_mujoco  # noqa: E402


class SimBrick:
    def __init__(self):
        self.proc = subprocess.Popen([sys.executable, SIM_PROGRAM, "--model", str(XML), "--world", str(SCENE), "--start",
                                      str(START[0]), str(START[1]), str(math.degrees(START[2])), "--port", "0", "--truth-port", "0"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        lines = [self.proc.stdout.readline(), self.proc.stdout.readline()]       # the truth's line, then the gate's
        ports = {}
        for line in lines:
            for what in ("truth on ", "listening on "):
                if what in line:
                    ports[what] = int(line.split(what)[1].split()[0].rsplit(":", 1)[1])
        if len(ports) != 2:
            raise RuntimeError("the program did not start: {!r}".format("".join(lines) + self.proc.stdout.read()))
        self.truth_port, self.port = ports["truth on "], ports["listening on "]

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc.stdout.close()


def get(path):
    with urllib.request.urlopen("http://127.0.0.1:{}{}".format(brick.truth_port, path), timeout=60) as r:
        return json.loads(r.read())


def truth(wire):
    return get("/api/sim/truth")["pose"]


def drive(wire, left, right, seconds, until=None):
    """A move every 50 ms (the deadman is 0.6 s) for `seconds`, or until `until()`."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        wire.call("robot.move", {"left": left, "right": right})
        time.sleep(0.05)


def wait_until(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def north_wall_face(x, y):
    boxes = json.loads(SCENE.read_text())["boxes"]
    return min(b["cy"] - b["hy"] for b in boxes if abs(x - b["cx"]) <= b["hx"] and b["cy"] - b["hy"] > y)


brick = SimBrick()
try:
    w = Wire(brick.port, "sim-test")
    st = w.call("robot.state")
    check("it says it is simulated and not the brick: simulated true, fake false, the battery a fixed value", st["simulated"] is True and st["fake"] is False
          and st["battery_mv"] == ev3_sim_mujoco.BATTERY_MV, {k: st.get(k) for k in ("simulated", "fake", "battery_mv")})
    check("the gate serves the NXT gate's methods on it: connected, a range sensor, a gyro, positions at 0", st["connected"] is True and st["has_range"] is True
          and st["gyro"] is not None and st["positions"] == {"left": 0, "right": 0}, st)
    t0 = get("/api/sim/truth")
    check("the truth is read-only and open (no lease), on its own HTTP port: the start pose, within 1 mm and 1 mrad",
          abs(t0["pose"][0] - START[0]) < 1e-3 and abs(t0["pose"][1] - START[1]) < 1e-3 and abs(t0["pose"][2] - START[2]) < 1e-3 and "wall_ns" in t0, t0)
    refused = w.send("sim.truth")
    check("the gate's port has no simulator method: sim.truth and sim.geometry are method-not-found there (ADR-0040 decision 8)",
          refused.get("error", {}).get("code") == -32601 and w.send("sim.geometry").get("error", {}).get("code") == -32601, refused)
    try:
        get("/api/nothing")
        missing = None
    except urllib.error.HTTPError as exc:
        missing = exc.code
    check("the truth port answers only its two paths: another is a 404", missing == 404, missing)
    face = north_wall_face(START[0], START[1])
    r0 = w.call("robot.state")["range_m"]
    check("the range sensor sees the north wall: its reading is the wall's face less the sensor's place (about 9 cm ahead of the centre), within 3 cm",
          r0 is not None and abs(r0 - (face - START[1] - 0.086)) < 0.03, (r0, face))

    # --- the 15 cm forward stop, by the gate's own rule, on a physical wall ---------------------------------------------------------------
    w.call("gate.acquire")
    drive(w, 100, 100, 6.0, until=lambda: w.call("robot.state")["stops"]["obstacle_stop"])
    time.sleep(0.4)
    st = w.call("robot.state")
    stopped = truth(w)
    check("full power at the wall: the gate's own stop fired (obstacle_stop, the duty cycles zero), not the deadman",
          st["stops"] == {"deadman_stop": False, "obstacle_stop": True} and st["left"] == 0 and st["right"] == 0, st["stops"])
    check("the sensor read under 15 cm when it stopped", st["range_m"] is not None and st["range_m"] < 0.15, st["range_m"])
    gap = face - (stopped[1] + 0.086)
    check("by the truth: the sensor is between 0 and 15 cm from the wall's face, the robot did not touch it, and it went straight (under 2 cm sideways)",
          0.0 < gap < 0.15 and abs(stopped[0] - START[0]) < 0.02, (stopped, gap))
    check("it stays where it stopped: held forward drives go nowhere (within 1 cm over 1 s)",
          (drive(w, 100, 100, 1.0), math.dist(truth(w)[:2], stopped[:2]) < 0.01)[1], (truth(w), stopped))
    st = w.call("robot.state")
    went = stopped[1] - START[1]
    metres = [st["positions"][s] / 360.0 * math.pi * 2 * 0.028001 for s in ("left", "right")]
    check("the positions count: both wheels' degrees, converted at the model's 28 mm radius, give the distance driven within 15 % (the contact's slip)",
          all(abs(m - went) < 0.15 * went for m in metres) and st["positions"]["left"] > 0, (st["positions"], metres, went))
    check("the state's joints are those positions in radians, by the URDF's joint names",
          all(abs(st["joints"][s] - math.radians(st["positions"][s])) < 1e-4 for s in ("left", "right")) and st["joints"]["left"] > 0, st["joints"])
    drive(w, -40, -40, 1.0)
    back = truth(w)
    check("reversing is allowed under 15 cm, and the stop clears with it", back[1] < stopped[1] - 0.05 and w.call("robot.state")["stops"]["obstacle_stop"] is False,
          (stopped, back))
    drive(w, -40, -40, 0.6)
    moving = w.call("robot.state")
    check("reversing, the measured speeds are negative degrees per second (the wheels at 40 percent: 300 to 450 a second) and joint_velocities are those in radians",
          all(-450 < moving["speeds"][s] < -300 for s in ("left", "right"))
          and all(abs(moving["joint_velocities"][s] - math.radians(moving["speeds"][s])) < 1e-4 for s in ("left", "right")), (moving["speeds"], moving["joint_velocities"]))
    check("the powers are the commanded duty cycles by joint name, and the ports are B and C", moving["powers"] == {"left": -40, "right": -40} and moving["motors"] == {"left": "B", "right": "C"}
          and moving["tacho"] == {"B": moving["positions"]["left"], "C": moving["positions"]["right"]}, {k: moving[k] for k in ("powers", "motors", "tacho")})
    w.call("robot.stop")
    time.sleep(1.0)
    rest = w.call("robot.state")
    check("at rest the measured speeds are under 20 degrees per second", all(abs(rest["speeds"][s]) < 20 for s in ("left", "right")), rest["speeds"])

    # --- the gyro: the sign and the accumulation ------------------------------------------------------------------------------------------
    w.call("gate.acquire")
    a = truth(w)
    drive(w, -60, 60, 1.6)                  # left back, right forward: counter-clockwise seen from above
    w.call("robot.move", {"left": 0, "right": 0})
    time.sleep(0.5)
    b = truth(w)
    ccw_deg = math.degrees(math.remainder(b[2] - a[2], math.tau))
    gyro = w.call("robot.state")["gyro"]
    check("a counter-clockwise turn reads NEGATIVE on the gyro (clockwise positive, ev3dev's believed convention, not verified on a brick)",
          ccw_deg > 0 and gyro["angle"] < 0, (ccw_deg, gyro))
    check("the gyro's angle is minus the chassis yaw turned, within 3 degrees (modulo a full turn), and it has accumulated past 180 degrees: {:.0f} deg".format(gyro["angle"]),
          abs(math.remainder(gyro["angle"] + ccw_deg, 360.0)) < 3.0 and abs(gyro["angle"]) > 180.0, (gyro, ccw_deg))
    check("at rest the rate is about zero (under 3 deg/s)", abs(gyro["rate"]) < 3.0, gyro)
    drive(w, 60, -60, 0.4)
    st = w.call("robot.state")
    check("clockwise turning reads a positive rate while it turns", st["gyro"]["rate"] > 30.0, st["gyro"])
    w.call("robot.stop")

    # --- the deadman: no move, no motion ---------------------------------------------------------------------------------------------------
    w.call("gate.acquire")
    w.call("robot.move", {"left": 40, "right": 40})
    t_move = time.monotonic()
    went_on = wait_until(lambda: w.call("robot.state")["stops"]["deadman_stop"], 3.0)
    took = time.monotonic() - t_move
    check("the deadman fires after the last move: 0.6 s, within 0.15 s", went_on and 0.55 <= took <= 0.75, "{:.3f} s".format(took))
    time.sleep(0.5)
    c = truth(w)
    time.sleep(0.5)
    d = truth(w)
    check("and the robot is standing still after it (the truth does not move over 0.5 s)", math.dist(c[:2], d[:2]) < 1e-3 and abs(c[2] - d[2]) < 1e-3, (c, d))
    w.call("robot.stop")
    w.close()
finally:
    brick.stop()

# --- the hardware on its own: reset, and an unreadable sensor ---------------------------------------------------------------------------------
hw = ev3_sim_mujoco.MujocoHardware(XML, SCENE, START)
hw.set_duty(60, 60)
time.sleep(0.5)
moved = hw.sim_truth()["pose"]
reading = hw.read()
check("the hardware moves on its own clock (real time): after 0.5 s at 60 the truth has left the start", math.dist(moved[:2], START[:2]) > 0.05, moved)
check("and its positions are in degrees, whole numbers, and positive going forward", all(isinstance(p, int) and p > 0 for p in reading["positions"]), reading["positions"])
hw.set_duty(-60, 60)
time.sleep(0.4)
turned = hw.read()["gyro"]["angle"]
check("a turn before the reset left the gyro away from zero, so the reset has something to undo", abs(turned) > 10.0, turned)
hw.reset(START)
back = hw.sim_truth()["pose"]
read = hw.read()
check("reset puts it back at the start pose with the wheels at zero, the gyro at zero, the motors told zero",
      math.dist(back[:2], START[:2]) < 2e-3 and abs(back[2] - START[2]) < 1e-3 and read["positions"] == [0, 0] and read["gyro"]["angle"] == 0.0 and hw.duty == [0, 0], (back, read))
gate = ev3_gate.Gate(hw)
hw.read = lambda: (_ for _ in ()).throw(IOError("the ray fan is gone"))
gate.tick()
conn = ev3_gate.Conn()
gate.call(conn, "hello", {"client": "t"})
gate.call(conn, "gate.acquire", {})
gate.call(conn, "robot.move", {"left": 50, "right": 50})
check("a forward move with the range sensor unreadable is braked", gate.stops["obstacle_stop"] is True and gate.duty == [0, 0], (gate.stops, gate.duty))


# --- the gate's two range rules apart, on a virtual clock (the gate's and the world's are one) ---------------------------------------------
class Clock:
    now = 1000.0

    def __call__(self):
        return self.now

    def run(self, gate, seconds, every=0.02):
        for _ in range(round(seconds / every)):
            self.now += every
            gate.tick()


def virtual_gate(y):
    clock = Clock()
    hw = ev3_sim_mujoco.MujocoHardware(XML, SCENE, (0.0, y, math.pi / 2), clock=clock)
    gate = ev3_gate.Gate(hw, clock=clock)
    conn = ev3_gate.Conn()
    gate.call(conn, "hello", {"client": "t"})
    gate.call(conn, "gate.acquire", {})
    return clock, hw, gate, conn


clock, hw, gate, conn = virtual_gate(2.8)               # the sensor 5 cm from the wall's face
gate.call(conn, "robot.move", {"left": 100, "right": 100})
check("a forward move close to the wall is refused by the move itself: the stop is set, the motors never told, the robot has not moved",
      gate.stops["obstacle_stop"] is True and hw.duty == [0, 0] and abs(hw.sim_truth()["pose"][1] - 2.8) < 1e-3, (gate.stops, hw.duty, hw.sim_truth()))
gate.call(conn, "robot.move", {"left": -30, "right": -30})
check("reversing from it is allowed", hw.duty == [-30, -30] and gate.stops["obstacle_stop"] is False, (hw.duty, gate.stops))

clock, hw, gate, conn = virtual_gate(2.5)               # 35 cm to go: about 0.45 s at full power, less than the deadman's 0.6 s
gate.call(conn, "robot.move", {"left": 100, "right": 100})
clock.run(gate, 0.55)
after = hw.sim_truth()["pose"]
check("the watchdog stops a robot that drove at the wall on ONE move, before the deadman: obstacle_stop alone, the robot 0 to 15 cm from the wall, not touching",
      gate.stops == {"deadman_stop": False, "obstacle_stop": True} and 0.0 < 2.94 - (after[1] + 0.086) < 0.15 and not hw.world.contact, (gate.stops, after))

# --- the stop does not tip it: a brake from full power, level ----------------------------------------------------------------------------
clock = Clock()
bare = ev3_sim_mujoco.MujocoHardware(XML, None, (0.0, 0.0, 0.0), clock=clock)
bare.set_duty(100, 100)
worst = 0.0


def pitch_deg(world):
    w_, x_, y_, z_ = world.data.xquat[1]
    return math.degrees(math.asin(max(-1.0, min(1.0, 2.0 * (w_ * y_ - z_ * x_)))))


for i in range(100):
    clock.now += 0.02
    bare.read()
    worst = max(worst, pitch_deg(bare.world))
x_brake = bare.sim_truth()["pose"][0]
bare.brake()
for i in range(100):
    clock.now += 0.02
    bare.read()
    worst = max(worst, pitch_deg(bare.world))
stop_m = bare.sim_truth()["pose"][0] - x_brake
check("a brake from full power stops it level (nose-down under 5 degrees at any time, level at rest) in 0.04 to 0.2 m: {:.1f} deg, {:.3f} m".format(worst, stop_m),
      worst < 5.0 and pitch_deg(bare.world) < 0.5 and 0.04 < stop_m < 0.2 and bare.read()["positions"][0] > 0, (worst, pitch_deg(bare.world), stop_m))
finish("test_sim_mujoco")
