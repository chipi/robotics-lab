"""The frame placing (navcore.capture) at the goal leg's level, and the duck's record of a frame that was not placed. No simulator.

go_to is driven on navsim's stand-in robot with real queues: `_placed` and `_last_placed` hold frames placed at their capture time, `_fv` is the newest frame
and still waits for its state (placed "waiting", no pose, no points), as it usually does at a tick:
  depth         the tick record's depth is a placed frame's returns, though the drop guard marks the waiting `_fv` seen;
  the reflex    stops on the waiting frame's `_block` and remembers the geometry of the newest placed frame;
  the drain     frames placed since the last tick are taken whatever the newest frame is (not ok here) and their points make `replan_new_obstacle`.
And the duck's FrameView: a frame not placed keeps `block_m` and `drop_points` in its record, with no pose.
Run: cd robots/duck && uv run python tests/test_capture_goto.py"""

import json
import math
import types

import navsim
from duck_lab.plugins.tof8x8 import Tof8x8
from duck_lab.profile import load as load_profile
from navcore.navigator import Navigator
from runfile import validate

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


class Real(Navigator):
    """The navigator with its own `_fv` (navsim's Scenario scripts it) and a hook after each command."""
    hook = None

    def after_command(self, n):
        if self.hook:
            self.hook(self, n)


def stub(ok=True, placed="waiting", pose=None, block=None, points=None, obstacle=False, drops=()):
    return types.SimpleNamespace(ok=ok, drops=list(drops), block=block, points=points, pose=pose, frame={"obstacle": obstacle, "t_ns": 1}, state={}, placed=placed, capture=None)


def drive(setup, nearest_mm=600, goal=(2.0, 1.0)):
    clock, sim, nav = navsim.build((1.0, 1.0, 0.0), nearest_mm=nearest_mm)
    nav.__class__ = Real
    setup(nav)
    nav.go_to(goal, 3.0)
    return nav, [json.loads(line) for line in nav._log.getvalue().splitlines()]


# ---- depth ----------------------------------------------------------------------------------------------------------------------
P = stub(placed=True, pose=(1.0, 1.0, 0.0), points=[[1.2, 1.0, 0.1, "o"]])


def with_depth(nav):
    nav._placed.append(P)
    nav._last_placed = P
    nav._fv = stub()


nav, rows = drive(with_depth)
check("go_to: the tick record's depth is the placed frame's returns, though the waiting newest frame was marked seen by the drop guard (it has no points)",
      any(r.get("depth") == P.points for r in rows) and nav._drop_frame is nav._fv, [r.get("depth") for r in rows if "depth" in r][:2])

# ---- the reflex ----------------------------------------------------------------------------------------------------------------
Q = stub(placed=True, pose=(1.0, 1.0, 0.0), points=[], obstacle=True)


def with_reflex(nav):
    nav._last_placed = Q                         # placed earlier and taken: only the view has it
    nav._fv = stub(block=0.2)                    # the newest waits: its block is the stop, its geometry is not there


nav, rows = drive(with_reflex, nearest_mm=250)
stops = [r for r in rows if r.get("event") == "reflex_stop"]
check("go_to's reflex with a waiting newest frame: it stops on the waiting frame's block (0.2 m) and remembers the newest placed frame's geometry (the point 0.6 m ahead of its pose), not a guess straight ahead",
      stops and stops[0]["block_m"] == 0.2 and any(abs(p[0] - 1.6) < 0.01 and abs(p[1] - 1.0) < 0.01 for p in nav.blocked), (len(stops), nav.blocked[:3]))

# ---- the drain -----------------------------------------------------------------------------------------------------------------
R = stub(placed=True, pose=(1.1, 1.0, 0.0), obstacle=True)


def with_drain(nav):
    nav._fv = stub(ok=False, placed=True)

    def hook(n_, n):
        if n == 2:
            n_._placed.append(R)                 # placed between ticks, the plan is kept: only the drain after the guard takes it

    nav.hook = hook


nav, rows = drive(with_drain)
check("go_to drains the placed frames whatever the newest frame is (it is not ok here): the frame is taken off the queue and its point 0.6 m ahead on the path makes a replan_new_obstacle",
      not nav._placed and any(r.get("event") == "replan_new_obstacle" for r in rows), ([r.get("event") for r in rows if r.get("event")][:6], len(nav._placed)))

# ---- the duck's FrameView: a frame not placed keeps its pose-free fields -----------------------------------------------------------
P_ = load_profile("sim")
SENSOR = Tof8x8(P_, mount=P_.sensors.tof8x8.mount.data)


def robot_state(t_ns):
    p = math.radians(25.0) / 2
    return {"t_ns": t_ns, "odom": {"position": [0.0, 0.0, 0.118], "yaw": 0.0}, "imu": {"quat": [1.0, 0.0, 0.0, 0.0], "gyro": [0.0, 0.5, 0.0]},
            "frames": {"tof": {"pos": [0.08, 0.0, 0.11], "quat": [math.cos(p), 0.0, math.sin(p), 0.0]}}}


st = robot_state(1_000_000_000)
height, q = SENSOR.sensor_pose(st)
dist = []
for beam in SENSOR.beams:
    from duck_lab.plugins.tof8x8 import rotate
    d = rotate(q, beam)
    if d[2] >= -0.01:
        dist.append(2000)
        continue
    t = -height / d[2]
    if t * math.hypot(d[0], d[1]) > 0.45:
        t = -(height + 0.3) / d[2]
    dist.append(int(t * beam[0] * 1000))
for i in (27, 28, 35, 36):
    dist[i] = 300                                # something 0.3 m ahead
fr = {"seq": 1, "t_ns": 1_000_000_000, "rows": 8, "cols": 8, "distance_mm": dist, "status": [5] * 64}
fv = SENSOR.derive(fr, st, 0.0, None)
fv.placed = False
fv.capture = {"ns": 1_000_000_000, "latency_ms": 0.0, "placed": False, "why": "pushed out", "states": []}
pl = fv.payload()
check("the duck's frame not placed: ok, with a blocking distance and drops of its own", fv.ok and fv.block is not None and fv.drops, (fv.ok, fv.block, len(fv.drops)))
d = pl.get("derived", {})
check("... its record keeps `block_m`", d.get("block_m") == fv.block, d.get("block_m"))
check("... and `drop_points`, with no points in map metres and no pose", len(d.get("drop_points", [])) == len(fv.drops) > 0 and d.get("points") == [] and "pose" not in pl, (d.get("drop_points"), pl.get("pose")))
check("... and the record validates", validate.check(1.0, "depth_frame", pl, 0.0) is None, validate.check(1.0, "depth_frame", pl, 0.0))

print("CAPTURE AT THE GOAL LEG " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
raise SystemExit(1 if failures else 0)
