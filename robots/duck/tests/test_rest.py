"""A leg ends when the duck has stopped, not when it is told to (Navigator.come_to_rest; operator, 2026-12-03). No simulator: a stand-in
odometry that slides on after the zero command, on a stand-in clock. Run: cd robots/duck && uv run python tests/test_rest.py"""

import math
import sys

from navcore.follow import Twist
from duck_lab.nav.run import Navigator
from duck_lab.plugins.duck_walk import DuckWalk
from duck_lab.profile import load
from navcore import rest
from navcore.client import LeaseLost

failures = []
_r = load(None).locomotion.rest
REST_MAX_S = _r.max_s
rest_limits = rest.Limits(_r.window_s, _r.still_m, math.radians(_r.still_deg), _r.max_s)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        failures.append(name)


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


clock = Clock()
HOME = __import__("sys").modules[Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
HOME.time = clock


class Odometry:
    """The duck's odometry after the zero command: `slide` metres more, spread evenly over `stops_s` seconds, then still."""

    def __init__(self, slide, stops_s, yaw=0.0):
        self.slide, self.stops_s, self.yaw = slide, stops_s, yaw

    @property
    def latest(self):
        f = min(1.0, clock.t / self.stops_s) if self.stops_s else 1.0
        return {"t_ns": int(clock.t * 1e9), "odom": {"position": [1.0 + self.slide * f, 2.0, 0.0], "yaw": self.yaw * f}}


def nav_with(state, lease_lost_after=None):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.state, nav.commands, nav.rows = state, [], []
    nav.record = lambda **e: nav.rows.append(e)
    nav.locomotion = DuckWalk(load(None))      # the rest is the locomotion plugin's now (RFC-0038 step 5c)
    nav.rest_limits = rest_limits

    def move(tw):
        if lease_lost_after is not None and len(nav.commands) >= lease_lost_after:
            raise LeaseLost("the lease ended", "lease_ended", "expired")
        nav.commands.append(tw)
    nav.move = move
    return nav


def rest(state, **kw):
    clock.t = 0.0
    nav = nav_with(state, **kw)
    return nav, nav.come_to_rest()


nav, out = rest(Odometry(0.02, 0.6))
check("a duck that slides 20 mm over 0.6 s is held until it is still, then the leg ends",
      out["still"] is True and 0.6 <= out["held_s"] <= 0.6 + 0.2 + 0.11 and abs(out["odom_moved_m"] - 0.02) < 1e-3, out)
check("... every command while it held is an explicit zero", nav.commands and all(c == Twist() for c in nav.commands), nav.commands)
check("... and the `rest` event says so", nav.rows == [{"event": "rest", **out}], nav.rows)

nav, out = rest(Odometry(0.0, 0.0))
check("a duck already standing still ends the leg after one window", out["still"] is True and out["held_s"] <= 0.31, out)

nav, out = rest(Odometry(0.0, 0.6, yaw=0.3))
check("a duck still turning in place is held until the turn stops", out["still"] is True and out["held_s"] >= 0.6, out)

nav, out = rest(Odometry(0.5, 10.0))
check(f"a duck that never stops ends the leg at REST_MAX_S ({REST_MAX_S} s), not still",
      out["still"] is False and REST_MAX_S <= out["held_s"] <= REST_MAX_S + 0.11, out)


class NoOdometry:
    latest = {"t_ns": 1}


nav, out = rest(NoOdometry())
check("a robot with no odometry to read is not held (nothing tells when it stopped)", out == {"still": None} and nav.commands == [], out)

nav, out = rest(Odometry(0.02, 0.6), lease_lost_after=2)
check("a lease lost while holding ends the rest (the gate has the robot)", out["still"] is False and len(nav.commands) == 2, out)

nav = nav_with(Odometry(0.02, 0.6))
nav.abort, nav.sense, nav.recover_refusals = None, {}, False
nav.fp, nav.calls = type("Fp", (), {"lethal_m": 0.2})(), []
HOME.goal_ring = lambda fp, clearance_m=None: 0.2
nav._go_to = lambda goal, timeout_s: nav.calls.append(clock.t) or {"status": "reached"}
clock.t = 0.0
out = nav.go_to((1.0, 0.0), 60.0)
check("go_to returns only after the rest: the leg's end is the duck stopped",
      out == {"status": "reached"} and [r["event"] for r in nav.rows][-1] == "rest" and clock.t >= 0.6, (out, nav.rows, clock.t))

print("REST " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
