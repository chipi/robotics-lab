"""The plugin-set contract (RFC-0038 step 1; no simulator): what the navigator core uses from each plugin of a robot's set, loaded
through the real loader (`plugins.load`, the profile's `plugins` block) and driven against stub robots. Run:
cd robots/duck && uv run python tests/test_plugin_sets.py

This is the executable list of the seam step 4 turns into Protocols. The first part is what `interfaces.py` declares; the leaks, what
`nav/run.py` and its neighbours read AROUND the Protocols today (RFC-0038 sections 2 and 8), each with where it is read (file:line at
493a086, in robots/duck/src/duck_lab):

  range_sensing   reflex_ahead_m, reflex_half_w_m, emergency_mm  nav/run.py:407 (used 1528-1542: the reflex stop)
                  set_impairment(profile, override)              nav/run.py:312
                  impairment.record()                            nav/run.py:377
                  below_counts(height_m, range_m)                nav/run.py:1101 (and plugins/duck_head.py:92)
                  obstacle_points(frame, state, within_m)        nav/run.py:1017, 1532
                  low_points(frame, state, within_m)             nav/run.py:1018
                  unseen_ahead(path, pose, seen, skip=)          nav/run.py:1512
                  the derived view: frame, state, ok, pose, rel, drops, points, block, payload()
                                                                 nav/run.py:842-850, 1065, 1100-1111, 1436-1442
  localisation    belief                                         nav/run.py:405
                  scale                                          nav/run.py:406, 432; nav/server.py:655; payload.py:81
                  by_speed                                       nav/run.py:376
                  seen                                           nav/run.py:529, 596
                  place(pose)                                    nav/server.py:222 (optional: a getattr, refused when absent)
  locomotion      pivot_drop_m, pivot_edge_m, pivot_obstacle_m   nav/run.py:409; nav/explore_run.py:76-160 (via nav.pivot_*)
                  tight_pivot_m, arc.clear_mm                    nav/run.py:410
                  tight_spots                                    nav/run.py:499
  local_controller lateral                                       nav/run.py:441 (a getattr with a default: only `learned` has it)
  looking         capable                                        nav/run.py:906 (declared)

Parametrised over plugin sets: add a robot's set to PLUGIN_SETS and it is held to the same list.
"""

import math
import sys

from duck_lab import plugins
from duck_lab.plugins.interfaces import Localisation, LocalController, Locomotion, Looking, RangeSensing
from duck_lab.profile import load

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


class StubRobot:
    """A robot RPC that records what it is sent and answers nothing."""

    def __init__(self, fail_look=False):
        self.calls, self.fail_look = [], fail_look

    def call(self, method, params=None):
        self.calls.append((method, params))
        if self.fail_look and method == "robot.look":
            raise RuntimeError("stub: cannot look")
        return {}


# One entry per robot: the plugin names it resolves to, and the profiles that carry them. A second robot's set joins here.
PLUGIN_SETS = {
    "duck": {"names": {"locomotion": "duck-walk@1", "range_sensing": "tof8x8@1", "localisation": "mapd@1", "looking": "duck-head@1",
                       "local_controller": "rules@1"},
             "profiles": {"sim": lambda: load("sim"), "real": lambda: load("real")}},
}

STATE = {"t_ns": 1, "odom": {"position": [0.0, 0.0, 0.116], "yaw": 0.0}, "imu": {"quat": [1.0, 0.0, 0.0, 0.0], "gyro": [0.0, 0.0, 0.0]},
         "frames": {"tof": {"pos": [0.08, 0.0, 0.11], "quat": [math.cos(0.1), 0.0, math.sin(0.1), 0.0]}}}
FRAME = {"rows": 8, "cols": 8, "distance_mm": [400 + 5 * i for i in range(64)], "status": [5] * 64}


def missing(obj, *names):
    return [n for n in names if not hasattr(obj, n)]


def not_numbers(obj, *names):
    return [n for n in names if isinstance(getattr(obj, n, None), bool) or not isinstance(getattr(obj, n, None), (int, float))]


def not_callable(obj, *names):
    return [n for n in names if not callable(getattr(obj, n, None))]


for label, spec in PLUGIN_SETS.items():
    for variant, make_profile in spec["profiles"].items():
        tag = f"{label}/{variant}"
        profile = make_profile()
        loaded = plugins.load(profile)
        ctl = plugins.local_controller(profile)
        loaded["local_controller"] = ctl
        got = {i: f"{p.name}@{p.version}" for i, p in loaded.items()}
        check(f"{tag}: the loader resolves the set's names", got == spec["names"], got)
        lw, rs, loc, lk = loaded["locomotion"], loaded["range_sensing"], loaded["localisation"], loaded["looking"]
        check(f"{tag}: each is held to its Protocol",
              isinstance(lw, Locomotion) and isinstance(rs, RangeSensing) and isinstance(loc, Localisation) and isinstance(lk, Looking)
              and isinstance(ctl, LocalController))

        # ---- locomotion: the Protocol's commands against a stub robot, and the numbers the core reads around it ----------------------
        robot = StubRobot()
        lw.bind(robot)
        lw.command(0.1, 0.2)
        lw.stop()
        check(f"{tag} locomotion: command and stop reach the robot as robot.move",
              [m for m, _ in robot.calls] == ["robot.move", "robot.move"] and robot.calls[-1][1]["vx"] == 0.0 and robot.calls[0][1]["vyaw"] == 0.2,
              robot.calls)
        bad = not_numbers(lw, "pivot_vx", "pivot_drop_m", "pivot_edge_m", "pivot_obstacle_m", "tight_pivot_m")
        check(f"{tag} locomotion: pivot_vx and the pivot gates (run.py:377, 409-410) are numbers", not bad, bad)
        check(f"{tag} locomotion: arc.clear_mm (run.py:410) is a number", not not_numbers(getattr(lw, "arc", None) or object(), "clear_mm"))
        check(f"{tag} locomotion: tight_spots (run.py:499) is a list the core iterates", isinstance(getattr(lw, "tight_spots", None), list))
        bad = not_callable(lw, "can_pivot", "tight_pivot_ok", "arc_clear", "drive")
        check(f"{tag} locomotion: the pivot, arc and drive gates are callable", not bad, bad)

        # ---- range sensing -----------------------------------------------------------------------------------------------------------
        bad = not_numbers(rs, "reflex_ahead_m", "reflex_half_w_m", "emergency_mm")
        check(f"{tag} range: the reflex numbers (run.py:407) are numbers", not bad, bad)
        bad = not_callable(rs, "below_counts", "obstacle_points", "low_points", "unseen_ahead", "set_impairment")
        check(f"{tag} range: below_counts, obstacle_points, low_points, unseen_ahead, set_impairment are callable "
              "(run.py:312, 1017-1018, 1101, 1512)", not bad, bad)
        check(f"{tag} range: impairment.record() (run.py:377) is a dict", isinstance(rs.impairment.record(), dict))
        before = rs.impairment
        rs.set_impairment(profile, None)
        check(f"{tag} range: set_impairment (run.py:312) replaces the impairment the core records",
              rs.impairment is not before and isinstance(rs.impairment.record(), dict))
        check(f"{tag} range: on_frame starts unset and is assignable; nearest_mm is None before a frame",
              rs.on_frame is None and rs.nearest_mm() is None)
        rs.on_frame = len
        check(f"{tag} range: on_frame is assignable (run.py:354)", rs.on_frame is len)
        fv = rs.derive(FRAME, STATE, 5.0, (0.0, 0.0, 0.0))
        bad = missing(fv, "frame", "state", "ok", "pose", "rel", "drops", "points", "block", "payload")
        check(f"{tag} range: the derived view carries what the core reads (run.py:842-1111)", not bad and fv.ok and callable(fv.payload), bad)
        check(f"{tag} range: obstacle_points and low_points take the frame and state and give lists",
              isinstance(rs.obstacle_points(FRAME, STATE, within_m=0.8), list) and isinstance(rs.low_points(FRAME, STATE, within_m=0.8), list))
        check(f"{tag} range: below_counts answers a bool", isinstance(rs.below_counts(0.05, 0.5), bool))
        spot = rs.unseen_ahead([(0.5, 0.0), (1.0, 0.0)], (0.0, 0.0, 0.0), lambda p: True, skip=())
        check(f"{tag} range: unseen_ahead(path, pose, seen_fn, skip=) answers None when all is seen", spot is None, spot)

        # ---- localisation ------------------------------------------------------------------------------------------------------------
        bad = missing(loc.belief, "delta", "last_fix")
        check(f"{tag} localisation: belief (run.py:405) is the shared Localizer: it has delta and last_fix", not bad, bad)
        check(f"{tag} localisation: scale (run.py:406) is a number", not not_numbers(loc, "scale"))
        check(f"{tag} localisation: by_speed (run.py:376) is a list of (speed, scale)",
              isinstance(loc.by_speed, list) and all(len(p) == 2 for p in loc.by_speed))
        check(f"{tag} localisation: seen (run.py:529, 596) exists, None before the source says anything", hasattr(loc, "seen") and loc.seen is None)
        check(f"{tag} localisation: place (server.py:222) is callable, or absent for a source that cannot be placed",
              not hasattr(loc, "place") or callable(loc.place))
        bad = not_callable(loc, "bind", "pose", "fix", "grid", "needs_stationary", "settle", "on_odom", "commanded", "to_map", "frame_delta", "nudge")
        check(f"{tag} localisation: the Protocol's calls are there", not bad, bad)

        # ---- looking: a stub robot that refuses the look gets a failed look, not a raise ---------------------------------------------
        check(f"{tag} looking: capable is a bool (run.py:906)", isinstance(lk.capable, bool))
        if lk.capable:
            lk.bind(StubRobot(fail_look=True))
            out = lk.look_at((1.0, 0.0), (0.0, 0.0, 0.0), lambda: None, lambda: fv, tick_s=0.0)
            check(f"{tag} looking: a robot that refuses robot.look answers {{'failed': why}}", set(out) == {"failed"}, out)
            check(f"{tag} looking: settled() is a bool, restore is callable", isinstance(lk.settled(), bool) and callable(lk.restore))

        # ---- local controller ----------------------------------------------------------------------------------------------------------
        check(f"{tag} controller: ident, describe, reset, command (run.py:378, 1218, 1281)",
              isinstance(ctl.ident, str) and isinstance(ctl.describe(), dict) and ctl.reset() is None and callable(ctl.command))
        check(f"{tag} controller: lateral is read with a default (run.py:441): absent or a bool", isinstance(getattr(ctl, "lateral", False), bool))
        req = object()
        check(f"{tag} controller: rules@1 hands the follower's command back unchanged", ctl.ident != "rules@1" or ctl.command(req, [], None, None) is req)

print("PLUGIN SETS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
