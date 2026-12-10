"""diffdrive@1 on numbers (RFC-0038 step 9; no robot, no socket): the twist for a heading error and its sign, the pivot hysteresis, the
pivot and arc gates, the rest, and the numbers each robot's profile gives it. Run: make test-lego, or `uv run python tests/test_diffdrive.py`
in libs/navcore."""

import copy
import math

from navcore.follow import FollowState, Twist
from navcore.rest import Limits
from runfile.profile import Profile

from navcore.plugins.diffdrive import DiffDrive
from support import StubRobot, check, finish, profile

NXT, EV3 = profile("nxt"), profile("ev3")
LIMITS = Limits(window_s=0.5, still_m=0.003, still_rad=0.01, max_s=3.0)

# the NXT profile here is the sim variant's (support.profile): its turn rate is the MuJoCo model's 1.85, the real brick's base is 1.5
for tag, prof, cruise, slowest, yaw_max, radius in (("nxt", NXT, 0.3, 0.1, 1.85, 0.10), ("ev3", EV3, 0.497, 0.17, 4.2, 0.11)):
    d = DiffDrive(prof)
    check(f"{tag}: name, version and ident", (d.name, d.version, d.ident) == ("diffdrive", 1, "diffdrive@1"))
    check(f"{tag}: the speeds and turn rate are the profile's", (d.cruise_mps, d.slowest_mps, d.yaw_max_rad_s) == (cruise, slowest, yaw_max),
          (d.cruise_mps, d.slowest_mps, d.yaw_max_rad_s))
    check(f"{tag}: pivot numbers: no creep, the circle the turn sweeps, room = the radius {radius} + the margin 0.05",
          d.pivot_vx == 0.0 and d.pivot_drop_m == d.pivot_edge_m == d.tight_pivot_m == radius
          and math.isclose(d.pivot_obstacle_m, radius + 0.05) and d.arc.clear_mm > 0 and d.tight_spots == [],
          (d.pivot_vx, d.pivot_drop_m, d.pivot_edge_m, d.tight_pivot_m, d.pivot_obstacle_m, d.arc))

    # ---- command and stop: {vx, vyaw} as they are, vy dropped --------------------------------------------------------------------
    robot = StubRobot()
    d.bind(robot)
    d.command(0.1, 0.2, vy=0.5)
    d.stop()
    check(f"{tag}: command sends robot.move {{vx, vyaw}} unconverted, vy dropped; stop sends zeros",
          robot.calls == [("robot.move", {"vx": 0.1, "vyaw": 0.2}), ("robot.move", {"vx": 0.0, "vyaw": 0.0})], robot.calls)

    # ---- drive: the sign of the turn is the sign of the error (counter-clockwise positive) -----------------------------------------
    st = FollowState()
    tw = d.drive(0.0, 0.0, 0.0, st, False, True, False)
    check(f"{tag}: on course: cruise straight on", tw == Twist(cruise, 0.0) and not st.turning, tw)
    tw = d.drive(math.radians(10), 0.0, 0.0, st, False, True, False)
    check(f"{tag}: a small error to the left walks and turns left, in proportion (yaw_gain)",
          tw.vx == cruise and tw.vyaw > 0 and math.isclose(tw.vyaw, d.yaw_gain * math.radians(10)) and not st.turning, tw)
    tw = d.drive(-math.radians(10), 0.0, 0.0, FollowState(), False, True, False)
    check(f"{tag}: to the right turns right: vyaw negative", tw.vyaw < 0 and tw.vx == cruise, tw)
    tw = d.drive(math.radians(20), 0.0, 0.0, FollowState(), False, True, False)
    check(f"{tag}: the walk's turn is capped at the robot's turn rate", abs(tw.vyaw) <= yaw_max, tw)

    st = FollowState()
    first, done = round(math.degrees(d.pivot_first_rad), 6), round(math.degrees(d.pivot_done_rad), 6)
    check(f"{tag}: the pivot band is the profile's: pivot_first_deg {first:g} over pivot_done_deg {done:g}", first > done > 0 and (first, done) == ((30.0, 15.0) if tag == "nxt" else (60.0, 30.0)), (first, done))
    tw = d.drive(math.radians(first + 15), 0.0, 5.0, st, False, True, False)
    check(f"{tag}: past pivot_first_deg ({first:g}): a turn on the spot to the left at the full turn rate, no creep",
          st.turning and tw == Twist(0.0, yaw_max) and st.turn_started == 5.0, (tw, st))
    tw = d.drive(math.radians(done + 5), 0.0, 5.1, st, False, True, False)
    check(f"{tag}: it keeps turning until within pivot_done_deg ({done:g})", st.turning and tw.vx == 0.0 and tw.vyaw == yaw_max, (tw, st))
    tw = d.drive(math.radians(done - 1), 0.0, 5.2, st, False, True, False)
    check(f"{tag}: ... and then walks again", not st.turning and tw.vx == cruise and tw.vyaw > 0, (tw, st))
    st = FollowState()
    tw = d.drive(-math.radians(90), 0.0, 0.0, st, False, True, False)
    check(f"{tag}: a pivot to the right is negative vyaw", tw == Twist(0.0, -yaw_max), tw)
    st = FollowState()
    tw = d.drive(math.radians(90), 0.0, 0.0, st, False, False, False)
    check(f"{tag}: turning with no room to pivot: the slowest walk with the full turn (an arc)", tw == Twist(slowest, yaw_max), tw)
    hard = 1.2 * (yaw_max / 2) / d.yaw_gain         # a heading error whose proportional turn is past half the turn rate, and still under the pivot
    tw = d.drive(hard, 0.0, 0.0, FollowState(), True, True, False)
    check(f"{tag}: near an obstacle in a hard turn: the slowest speed; in a gentle one the cruise",
          tw.vx == slowest and d.drive(math.radians(2), 0.0, 0.0, FollowState(), True, True, False).vx == cruise, tw)

    # ---- the pivot and arc gates -------------------------------------------------------------------------------------------------
    need = d.pivot_obstacle_m
    check(f"{tag}: can_pivot: room at the obstacle number turns, a hair under does not (strict at the number)",
          d.can_pivot(need, (0, 0), [], []) and not d.can_pivot(need - 1e-6, (0, 0), [], []))
    check(f"{tag}: can_pivot: a remembered drop inside pivot_drop_m refuses it",
          not d.can_pivot(1.0, (0, 0), [(radius - 0.01, 0.0)], []) and d.can_pivot(1.0, (0, 0), [(radius + 0.01, 0.0)], []))
    ok1 = d.tight_pivot_ok(radius, (0, 0), [], [], 1.0)
    ok2 = d.tight_pivot_ok(radius, (0, 0), [], [], 1.2)
    ok3 = d.tight_pivot_ok(radius, (0, 0), [], [], 3.0)
    check(f"{tag}: tight_pivot_ok: allowed at tight_m, goes on within the gap, refused a second time at the same spot later",
          ok1 and ok2 and not ok3 and len(d.tight_spots) == 1, (ok1, ok2, ok3, d.tight_spots))
    check(f"{tag}: tight_pivot_ok: not under tight_m", not d.tight_pivot_ok(radius - 0.01, (5, 5), [], [], 1.0))
    c = d.arc.clear_mm
    check(f"{tag}: arc_clear: at arc.clear_mm and beyond; not nearer; nothing in range is clear",
          d.arc_clear(None, (0, 0, 0), 1.0, c, [], [], []) and not d.arc_clear(None, (0, 0, 0), 1.0, c - 1, [], [], [])
          and d.arc_clear(None, (0, 0, 0), -1.0, None, [], [], []))

    # ---- come_to_rest: zeros until the odometry is still ---------------------------------------------------------------------------
    class Clock:
        def __init__(self):
            self.t = 0.0

        def monotonic(self):
            return self.t

        def sleep(self, s):
            self.t += s

    clock, holds, n = Clock(), [], [0]

    def latest():
        n[0] += 1
        x = 0.5 if clock.t >= 0.5 else clock.t       # it moves until 0.5 s, then stands
        return {"t_ns": n[0], "odom": {"position": [x, 0.0, 0.0], "yaw": 0.0}}

    out = d.come_to_rest(lambda: holds.append(clock.t), latest, clock, 0.1, LIMITS)
    check(f"{tag}: come_to_rest holds a zero every tick, then reports still once the odometry has been still a window",
          out["still"] is True and len(holds) >= 10 and 1.0 <= out["held_s"] < 3.0 and out["odom_moved_m"] > 0.4, (out, len(holds)))
    clock = Clock()
    out = d.come_to_rest(lambda: None, lambda: {"t_ns": 1}, clock, 0.1, LIMITS)
    check(f"{tag}: come_to_rest with no odometry answers {{'still': None}} at once, nothing sent", out == {"still": None} and clock.t == 0.0, out)
    clock, n[0] = Clock(), 0
    out = d.come_to_rest(lambda: None, lambda: {"t_ns": 1 + int(clock.t * 1000), "odom": {"position": [clock.t, 0.0, 0.0], "yaw": 0.0}},
                         clock, 0.1, LIMITS)
    check(f"{tag}: a robot that never stands is let go at max_s with still false", out["still"] is False and 2.9 <= out["held_s"] <= 3.2, out)

# ---- the numbers are the profile's, and a profile that lacks one is refused by name --------------------------------------------
fast = copy.deepcopy(NXT.data)
fast["locomotion"]["cruise_mps"] = 0.25
fast["locomotion"]["pivot"]["tight_m"] = 0.07
d = DiffDrive(Profile(fast))
check("a number changed in the profile is the number the plugin has", d.cruise_mps == 0.25 and d.tight_pivot_m == 0.07, (d.cruise_mps, d.tight_pivot_m))
bare = copy.deepcopy(NXT.data)
del bare["locomotion"]["pivot"]["tight_spot_m"]
try:
    DiffDrive(Profile(bare))
    check("a profile with no locomotion.pivot.tight_spot_m is refused", False)
except LookupError as exc:
    check("a profile with no locomotion.pivot.tight_spot_m is refused, naming the path and the robot",
          "locomotion.pivot.tight_spot_m" in str(exc) and "nxt-shooterbot" in str(exc), exc)

finish("DIFFDRIVE")
