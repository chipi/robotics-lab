"""The NXT's odometry on the MuJoCo world reads back what the robot did (RFC-0037, LEGO-V1 step 1): the wheel geometry a sim run's belief
uses (world.track_geometry(), what the recorder asks for) is the model's own, so the dead-reckoning pose from the tachos follows the
chassis' pose on a straight drive, a turn on the spot and a square. The 2D world's geometry (WorldParams.track_geometry: a 0.4 m track
width) is not the model's, which turns on its own 0.157 m: the belief then turned by a third of what the robot did.
Run: make test-unit, or apps/nxt-web/.venv/bin/python apps/nxt-web/tests/test_mj_odometry.py from the repo.

Needs the meshes `make robots-lego` builds: without them it prints SKIP. No server, no clock: the world's own steps."""

import math
import sys
from pathlib import Path

from runfile.adapters import nxt as nxt_run

failures = []
REPO = Path(__file__).resolve().parents[3]


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP NXT odometry on MuJoCo: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)

from nxt_lab.mj_world import MjWorld
from nxt_lab.world import World, WorldParams

DT = 0.02


class Drive:
    """A world and the odometry the recorder builds for it, stepped together: the belief and the truth, both relative to the start."""

    def __init__(self, world):
        self.world = world
        d, w = world.track_geometry()
        self.odom = nxt_run.Odometry(nxt_run.Geometry(d, w, "L", "R", False, False, "sim world"))
        self.start = world.pose()
        self.yaw = 0.0                      # the truth's yaw, unwrapped
        self._prev = self.start[2]
        self.tick()

    def tick(self):
        self.odom.step({"L": self.world.tacho_deg("left"), "R": self.world.tacho_deg("right")})

    def run(self, left, right, seconds, until=None):
        for _ in range(round(seconds / DT)):
            self.world.step(left, right, DT)
            now = self.world.pose()[2]
            self.yaw += math.remainder(now - self._prev, math.tau)
            self._prev = now
            self.tick()
            if until and until():
                break

    def settle(self, seconds=0.3):
        self.run(0, 0, seconds)

    def truth(self):
        """The chassis' pose in the start's frame (x ahead, y left, yaw unwrapped): where the belief's origin is."""
        x, y, _ = self.world.pose()
        dx, dy = x - self.start[0], y - self.start[1]
        c, s = math.cos(self.start[2]), math.sin(self.start[2])
        return (c * dx + s * dy, -s * dx + c * dy, self.yaw)

    def error(self):
        """(position error in m, heading error in degrees) of the belief against the truth."""
        t, b = self.truth(), self.odom.pose()
        return math.hypot(t[0] - b[0], t[1] - b[1]), math.degrees(abs(math.remainder(t[2] - b[2], math.tau)))


def fresh():
    return Drive(MjWorld([], None, WorldParams(), (0.0, 0.0, 0.0)))


# ---- what the engines give ---------------------------------------------------------------------------------------------
kin = World([], None, WorldParams(), (0.0, 0.0, 0.0))
check("the kinematic world's geometry is the WorldParams' own, unchanged (0.0382 m sprocket, 0.4 m track)",
      kin.track_geometry() == WorldParams().track_geometry() and abs(kin.track_geometry()[1] - 0.4) < 1e-9
      and abs(kin.track_geometry()[0] - 0.3 / 900 * 360 / math.pi) < 1e-9, kin.track_geometry())
mj = MjWorld([], None, WorldParams(), (0.0, 0.0, 0.0))
d, w = mj.track_geometry()
print(f"INFO MuJoCo geometry: sprocket {d:.5f} m, effective track width {w:.4f} m (the 2D world's: {kin.track_geometry()[1]} m)")
check("the MuJoCo world gives its own geometry, not the 2D world's: the effective track width is near the rows' spacing, well under 0.4 m",
      0.14 <= w <= 0.18 and abs(d - kin.track_geometry()[0]) < 1e-3, (d, w))
check("it is measured once and kept", mj.track_geometry() is mj.track_geometry())

# ---- straight ----------------------------------------------------------------------------------------------------------
for power, seconds in ((50, 6.7), (-50, 6.7), (100, 3.4)):
    r = fresh()
    r.run(power, power, seconds)
    r.settle()
    t = r.truth()
    pos, head = r.error()
    print(f"INFO straight {power} for {seconds} s: truth {t[0]:.3f} m, belief {r.odom.pose()[0]:.3f} m, error {pos * 100:.1f} cm, {head:.2f} deg")
    check(f"straight at {power}: about 1 m, and the belief is within 2 cm per metre of the truth (and the heading within 1 degree)",
          abs(abs(t[0]) - 1.0) < 0.1 and pos < 0.02 * abs(t[0]) and head < 1.0, (pos, head, t))

# ---- turn on the spot ---------------------------------------------------------------------------------------------------
for sign in (1, -1):
    for power in (30, 50, 100):
        r = fresh()
        r.run(-sign * power, sign * power, 10.0, until=lambda: abs(r.yaw) >= math.pi / 2)
        r.settle()
        pos, head = r.error()
        print(f"INFO turn {sign * 90} deg at {power}: truth {math.degrees(r.yaw):.1f} deg, belief {math.degrees(r.odom.pose()[2]):.1f} deg, "
              f"error {head:.2f} deg, {pos * 100:.1f} cm")
        # at full power the chassis slides on a few degrees after the wheels stop (6.6 measured) and the tachos do not see it
        limit = 3.0 if power < 100 else 8.0
        check(f"a 90 degree turn on the spot ({'left' if sign > 0 else 'right'}, power {power}): the belief's heading is within {limit:.0f} "
              "degrees, and it stays within 2 cm of where it started", head < limit and pos < 0.02, (pos, head))
r = fresh()
r.run(-50, 50, 10.0, until=lambda: abs(r.yaw) >= 4 * math.pi)
r.settle()
check("two full turns: within 5 degrees", r.error()[1] < 5.0, r.error())

# ---- a square -----------------------------------------------------------------------------------------------------------
r = fresh()
for _ in range(4):
    r.run(50, 50, 2.3)
    r.run(-40, 40, 5.0, until=lambda t=r.yaw: abs(r.yaw - t) >= math.pi / 2)
    r.settle()
pos, head = r.error()
print(f"INFO square: truth {tuple(round(v, 3) for v in r.truth())}, belief {tuple(round(v, 3) for v in r.odom.pose())}, error {pos * 100:.1f} cm, {head:.2f} deg")
check("a square of about 0.7 m sides: it ends round to the start, and the belief is within 5 cm and 4 degrees of the truth",
      pos < 0.05 and head < 4.0 and abs(r.yaw - 2 * math.pi) < 0.2, (pos, head, r.yaw))

# ---- the recorded case --------------------------------------------------------------------------------------------------
r = fresh()
r.run(-40, 40, 1.0)
t = r.yaw
print(f"INFO 40/-40 for 1 s: truth {t:.3f} rad, belief {r.odom.pose()[2]:.3f} rad")
check("40/-40 for 1 s (the run that showed belief_off_truth): the belief turned by what the truth did, within 0.05 rad",
      abs(r.odom.pose()[2] - t) < 0.05, (t, r.odom.pose()[2]))

print("MJ ODOMETRY", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
