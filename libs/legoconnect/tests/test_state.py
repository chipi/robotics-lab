"""The connector's state from a gate's robot.state, on numbers (RFC-0038 section 3.4): dead reckoning from the tachos (straight, a turn
on the spot, a square), the clock and epoch keys, the gate's own stops. No socket, no gate.
Run: make test-libs, or `uv run python tests/test_state.py` in libs/legoconnect."""

import math
import sys

from outpost_connect.settings import Settings
from outpost_connect.state import NoTachos, StateBuilder, range_frame

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


D, W = 0.04, 0.2                                    # sprocket diameter and effective track width, metres
S = Settings(0.3, 1.5, D, W)
DEG_PER_M = 360.0 / (math.pi * D)


class Gate:
    """A gate's robot.state: motor degrees by port (C left, B right), stepped by the distance each track travelled."""

    def __init__(self):
        self.c = self.b = 0.0
        self.stops = {"deadman_stop": False, "obstacle_stop": False}
        self.left = self.right = 0

    def move(self, dl_m, dr_m):
        self.c += dl_m * DEG_PER_M
        self.b += dr_m * DEG_PER_M

    def state(self):
        return {"connected": True, "tacho": {"A": 0, "B": int(round(self.b)), "C": int(round(self.c))}, "stops": dict(self.stops),
                "left": self.left, "right": self.right}


def drive(builder, gate, dl, dr, steps=50):
    """The tracks travel dl and dr metres, in `steps` samples; the builder's last state."""
    out = None
    for _ in range(steps):
        gate.move(dl / steps, dr / steps)
        out = builder.build(gate.state(), builder._t_ns + 10_000_000)
    return out


def pose(st):
    return st["odom"]["position"][0], st["odom"]["position"][1], st["odom"]["yaw"]


def close(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


b, g = StateBuilder(S), Gate()
first = b.build(g.state(), 1_000)
check("the first state is the origin", pose(first) == (0.0, 0.0, 0.0), pose(first))
check("it has the core's minimum: t_ns and odom (position [x, y, z], yaw)", first["t_ns"] > 0 and len(first["odom"]["position"]) == 3
      and isinstance(first["odom"]["yaw"], float), first)

st = drive(b, g, 1.0, 1.0)
check("straight 1 m: x 1, y 0, yaw 0", close(pose(st), (1.0, 0.0, 0.0), 0.005), pose(st))
st = drive(b, g, -0.5, -0.5)
check("backing 0.5 m: x 0.5", close(pose(st), (0.5, 0.0, 0.0), 0.005), pose(st))

b, g = StateBuilder(S), Gate()
b.build(g.state(), 1)
st = drive(b, g, -W * math.pi / 4, W * math.pi / 4)
check("a turn on the spot, right track forward: 90 degrees counter-clockwise, no travel", close(pose(st), (0.0, 0.0, math.pi / 2), 0.005), pose(st))
st = drive(b, g, W * math.pi / 2, -W * math.pi / 2)
check("and 180 degrees the other way: back to minus 90", close(pose(st), (0.0, 0.0, -math.pi / 2), 0.005), pose(st))

b, g = StateBuilder(S), Gate()
b.build(g.state(), 1)
for _ in range(4):
    drive(b, g, 1.0, 1.0)
    st = drive(b, g, -W * math.pi / 4, W * math.pi / 4)
check("a square, 1 m a side, four left turns: home, facing as it began", close(pose(st), (0.0, 0.0, 0.0), 0.02)
      and abs(wrap(pose(st)[2])) < 0.02, pose(st))
b, g = StateBuilder(S), Gate()
b.build(g.state(), 1)
drive(b, g, 1.0, 1.0)
drive(b, g, -W * math.pi / 4, W * math.pi / 4)
st = drive(b, g, 1.0, 1.0)
check("one leg east, a left turn, one leg north: (1, 1)", close(pose(st), (1.0, 1.0, math.pi / 2), 0.02), pose(st))
st = drive(b, g, 0.0, W * math.pi / 4, steps=200)
check("an arc on the right track alone: the yaw grows by the track difference over the width", abs(wrap(pose(st)[2] - 3 * math.pi / 4)) < 0.02, pose(st))

# inverted motors: the count runs the other way, the pose does not
inv = StateBuilder(Settings(0.3, 1.5, D, W, invert_left=True, invert_right=True))
g = Gate()
inv.build(g.state(), 1)
g.move(-1.0, -1.0)
st = inv.build(g.state(), 2)
check("inverted ports: a negative count is forward", close(pose(st), (1.0, 0.0, 0.0), 0.005), pose(st))

# the clock and epoch
b, g = StateBuilder(S), Gate()
ts = [b.build(g.state(), w)["t_ns"] for w in (100, 100, 90, 500)]
check("t_ns only goes forward, whatever the wall clock does", ts == [100, 101, 102, 500], ts)
check("wall_ns is the wall clock at receipt, epoch starts at 0", b.build(g.state(), 900)["wall_ns"] == 900 and b.build(g.state(), 901)["epoch"] == 0)
drive(b, g, 1.0, 1.0)
b.new_epoch()
st = b.build(Gate().state(), 1_000)
check("a new epoch counts up and the dead-reckoning frame starts again at the origin", st["epoch"] == 1 and pose(st) == (0.0, 0.0, 0.0), st)

# the gate's own stops
g = Gate()
g.left = g.right = 50
st = b.build(g.state(), 2_000)
check("no stop: flags false, nothing limits the move, the tracks' twist is applied", st["safety"] == {"obstacle_stop": False, "deadman_stop": False}
      and st["move"]["limited_by"] == [] and close(st["move"]["applied"], (0.15, 0.0, 0.0), 1e-9), st)
g.stops["obstacle_stop"] = True
st = b.build(g.state(), 3_000)
check("the gate's 15 cm forward stop is in the state, as a flag and in limited_by, and the robot is not moving",
      st["safety"]["obstacle_stop"] is True and st["safety"]["deadman_stop"] is False and st["move"]["limited_by"] == ["obstacle_stop"]
      and st["move"]["applied"] == [0.0, 0.0, 0.0], st)
g.stops.update(obstacle_stop=False, deadman_stop=True)
st = b.build(g.state(), 4_000)
check("the gate's deadman is reported the same way", st["safety"]["deadman_stop"] is True and st["move"]["limited_by"] == ["deadman_stop"], st)

for bad in ({"connected": True}, {"tacho": None}):
    try:
        b.build(bad, 5_000)
        check(f"a gate state with no tacho counts is refused, no odometry made up ({bad})", False)
    except NoTachos:
        check(f"a gate state with no tacho counts is refused, no odometry made up ({bad})", True)

fr = range_frame({"has_range": True, "range_m": 0.42}, 7, 3)
check("a range frame is {t_ns, range_m, seq} from the gate's range_m", fr == {"t_ns": 7, "range_m": 0.42, "seq": 3}, fr)
check("nothing in range is range_m None, not a missing frame", range_frame({"has_range": True, "range_m": None}, 7, 4)["range_m"] is None)
check("a gate with no ranger gives no frame at all", range_frame({"has_range": False, "range_m": None}, 7, 5) is None
      and range_frame({}, 7, 5) is None)
nxt = lambda v: {"sensors": {"3": {"kind": "color", "value": None}, "4": {"kind": "ultrasonic", "value": v}}}      # noqa: E731
check("the NXT gate's ultrasonic (cm under sensors) is metres in the frame", range_frame(nxt(54), 7, 6)["range_m"] == 0.54)
check("the NXT's 255 is nothing in range: range_m None", range_frame(nxt(255), 7, 7) == {"t_ns": 7, "range_m": None, "seq": 7})
check("an NXT sensor not read this sample (value null) gives no frame", range_frame(nxt(None), 7, 8) is None)

# the joints: the gate's measured angles (its `joints`, radians by joint name) as the list the profile's joints.names order gives
named = StateBuilder(Settings(0.3, 1.5, D, W, joints=("left", "right", "shooter")))
g = Gate()
gs = g.state()
st = named.build({**gs, "joints": {"left": 1.5, "right": -0.25, "shooter": 6.28}}, 1)
check("a profile that names joints gets the gate's angles as a list in that order", st.get("joints") == [1.5, -0.25, 6.28], st.get("joints"))
check("the idlers the gate does not report are not in it, nor made up", len(st["joints"]) == 3)
st = named.build({**gs, "joints": {"left": 1.5, "right": -0.25, "idler": 0.0}}, 2)
check("a named joint the gate did not report leaves the whole list out: a short list would put an angle on the wrong joint", "joints" not in st, st.get("joints"))
st = named.build({**gs, "joints": {"left": 1.5, "right": None, "shooter": 6.28}}, 3)
check("a joint the gate reports as null is not measured: no list", "joints" not in st, st.get("joints"))
check("a gate state with no joints gives no list", "joints" not in named.build(gs, 4))
check("a connector whose profile names no joints carries none, whatever the gate says",
      "joints" not in StateBuilder(S).build({**gs, "joints": {"left": 1.5, "right": 0.0, "shooter": 0.0}}, 1))

# the EV3's gate (RFC-0038 step 11): `tacho` by the ports its `motors` name (B left, C right: the reverse of the NXT's default), and a gyro
class Ev3Gate:
    """A gate's robot.state as ev3_gate.py sends it: the wheels' degrees by port, the ports, and the gyro (degrees, clockwise positive)."""

    def __init__(self, gyro=True):
        self.b = self.c = 0.0
        self.angle = 0.0
        self.gyro = gyro

    def move(self, dl_m, dr_m):
        self.b += dl_m * DEG_PER_M
        self.c += dr_m * DEG_PER_M

    def state(self):
        return {"connected": True, "motors": {"left": "B", "right": "C"}, "tacho": {"B": int(round(self.b)), "C": int(round(self.c))},
                "gyro": {"angle": self.angle, "rate": 0.0} if self.gyro else None, "stops": {"deadman_stop": False, "obstacle_stop": False},
                "left": 0, "right": 0}


def ev3_drive(builder, gate, dl, dr, turned_deg=0.0, steps=50):
    """The wheels travel dl and dr metres and the gyro reads `turned_deg` degrees clockwise, in `steps` samples."""
    out = None
    for _ in range(steps):
        gate.move(dl / steps, dr / steps)
        gate.angle += turned_deg / steps
        out = builder.build(gate.state(), builder._t_ns + 10_000_000)
    return out


b, g = StateBuilder(S), Ev3Gate()
b.build(g.state(), 1)
st = ev3_drive(b, g, 0.0, W * math.pi / 4)
check("the ports are the gate's `motors`, not the settings' (the NXT's C left, B right): the right wheel (C) alone forward turns left, counter-clockwise",
      pose(st)[2] > 0.5, pose(st))
b, g = StateBuilder(S), Ev3Gate()
b.build(g.state(), 1)
st = ev3_drive(b, g, 1.0, 1.0)
check("without a gyro in the settings the EV3's tachos give the pose as the NXT's do: straight 1 m", close(pose(st), (1.0, 0.0, 0.0), 0.005), pose(st))
st = ev3_drive(b, g, 0.0, 0.0, turned_deg=-90.0)
check("and the gate's gyro is ignored: a gyro turn with the wheels still is no turn", abs(pose(st)[2]) < 1e-9, pose(st))

SG = Settings(0.3, 1.5, D, W, gyro=True)
b, g = StateBuilder(SG), Ev3Gate()
b.build(g.state(), 1)
st = ev3_drive(b, g, 0.0, 0.0, turned_deg=-90.0)
check("with a gyro: it turned 90 degrees counter-clockwise (the gyro counts clockwise positive, so minus 90) with the wheels still: yaw +90, no travel",
      close(pose(st), (0.0, 0.0, math.pi / 2), 1e-6), pose(st))
st = ev3_drive(b, g, 1.0, 1.0)
check("then 1 m straight goes north, by the gyro's heading", close(pose(st), (0.0, 1.0, math.pi / 2), 0.005), pose(st))
st = ev3_drive(b, g, 1.0, 1.0, turned_deg=90.0)
check("an arc of 1 m that the gyro says turned 90 degrees clockwise: the heading is the gyro's, not the wheels' (their yaw is nil), the midpoint heading carries the travel",
      abs(wrap(pose(st)[2])) < 1e-6 and 0.6 < pose(st)[0] < 0.8 and 1.6 < pose(st)[1] < 1.8, pose(st))
b, g = StateBuilder(SG), Ev3Gate()
g.angle = 725.0
first = b.build(g.state(), 1)
check("the gyro's angle at the first sample is the origin, whatever it reads (a gate that started long before), and it is not wrapped", pose(first) == (0.0, 0.0, 0.0), pose(first))
st = ev3_drive(b, g, 0.0, 0.0, turned_deg=-360.0)
check("a full turn past 180 degrees accumulates: back to the same heading, not a jump", abs(wrap(pose(st)[2])) < 1e-6, pose(st))
b, g = StateBuilder(SG), Ev3Gate(gyro=False)
b.build(g.state(), 1)
st = ev3_drive(b, g, -W * math.pi / 4, W * math.pi / 4)
check("a gate that sends no gyro (null) falls back to the tachos' own yaw: 90 degrees counter-clockwise", close(pose(st), (0.0, 0.0, math.pi / 2), 0.005), pose(st))
b, g = StateBuilder(SG), Ev3Gate()
b.build(g.state(), 1)
ev3_drive(b, g, 0.0, 0.0, turned_deg=-30.0)
g.gyro = False
ev3_drive(b, g, 0.0, 0.0, steps=3)
g.gyro = True
g.angle = 500.0
st = b.build(g.state(), 10**9)
check("a gyro that comes back after a gap does not turn the robot by what it missed: the sample after the gap takes the tachos' yaw (none)", abs(pose(st)[2] - math.radians(30)) < 1e-6, pose(st))
for bad in (float("nan"), "x", True):
    b, g = StateBuilder(SG), Ev3Gate()
    b.build(g.state(), 1)
    gs = g.state()
    gs["gyro"] = {"angle": bad, "rate": 0.0}
    check(f"a gyro angle that is not a finite number ({bad!r}) is no reading: the tachos' yaw", pose(b.build(gs, 2)) == (0.0, 0.0, 0.0))

print("STATE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
