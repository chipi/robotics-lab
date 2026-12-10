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
                  come_to_rest(hold, latest, clock, tick_s, limits)   nav/run.py:come_to_rest (RFC-0038 step 5c)
  local_controller lateral                                       nav/run.py:441 (a getattr with a default: only `learned` has it)
  looking         capable                                        nav/run.py:906 (declared)

RFC-0038 step 4: the leaks above are declared Protocol members (interfaces.py), the duck's VALUES of each are pinned below as the
navigator reads them (through `Navigator.configure` and the plugins), and the staleness watchdog beats only for the streams the robot
has (`run.streams`).

Parametrised over plugin sets: add a robot's set to PLUGIN_SETS and it is held to the same list.
"""

import math
import sys
import threading
import time
import types

from duck_lab import plugins
from duck_lab.nav import run as nav_run
HOME = __import__("sys").modules[nav_run.Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
from duck_lab.nav.run import Navigator
from navcore.interfaces import Localisation, LocalController, Locomotion, Looking, RangeSensing
from duck_lab.profile import load
from navcore.interfaces import DropRules
from navcore.navigator import streams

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

# What each Protocol declares beyond its methods, which the navigator reads (RFC-0038 step 4); every one must be a Protocol member.
LEAKS = {
    "locomotion": (Locomotion, ("pivot_vx", "pivot_drop_m", "pivot_edge_m", "pivot_obstacle_m", "tight_pivot_m", "arc", "tight_spots", "step_over_m",
                                "stand_turn_rate")),
    "looking": (Looking, ("along_m", "continue_m", "survey_steps", "survey_step_deg", "overhead_clear_m", "standoff_m")),
    "range_sensing": (RangeSensing, ("reflex_ahead_m", "reflex_half_w_m", "emergency_mm", "impairment", "set_impairment", "below_counts",
                                     "obstacle_points", "low_points", "unseen_ahead", "layer_m", "drops")),
    "localisation": (Localisation, ("belief", "scale", "by_speed", "seen", "place", "source", "live_map", "grid", "landmarks", "closure_agree_m", "assoc_m", "unique_m")),
    "local_controller": (LocalController, ("lateral",)),
}

# The duck's values as the navigator reads them today (both profiles carry the same ones); a plugin change that moves one fails here.
DUCK_PINNED = {
    "pivot_drop_m": 0.3, "pivot_edge_m": 0.26, "pivot_obstacle_m": 0.16999999999999998, "tight_pivot_m": 0.15, "arc_clear_mm": 300,
    "reflex_ahead_m": 0.3, "reflex_half_w_m": 0.123, "emergency_mm": 150, "scale": 1.0,
}
DUCK_PIVOT_VX = {"sim": -0.06, "real": 0.0}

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
        bad = not_callable(lw, "can_pivot", "tight_pivot_ok", "arc_clear", "drive", "come_to_rest")
        check(f"{tag} locomotion: the pivot, arc and drive gates and come_to_rest are callable", not bad, bad)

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
        check(f"{tag} localisation: mapd draws a map (RFC-0038 step 6e): live_map is True and grid is the call the core's LiveMap plans on",
              loc.live_map is True and callable(loc.grid))

        # ---- RFC-0038 step 4: every leak is a Protocol member, and the duck's values are pinned -------------------------------------
        plug = {"locomotion": lw, "range_sensing": rs, "localisation": loc, "local_controller": ctl, "looking": lk}
        for iface, (proto, names) in LEAKS.items():
            absent = [n for n in names if n not in proto.__protocol_attrs__]
            check(f"{tag} {iface}: the navigator's reads are declared members of {proto.__name__}", not absent, absent)
            check(f"{tag} {iface}: each is on the duck's plugin", not missing(plug[iface], *names), missing(plug[iface], *names))
        pinned = {k: getattr(lw, k) for k in ("pivot_drop_m", "pivot_edge_m", "pivot_obstacle_m", "tight_pivot_m")}
        pinned.update(arc_clear_mm=lw.arc.clear_mm, reflex_ahead_m=rs.reflex_ahead_m, reflex_half_w_m=rs.reflex_half_w_m,
                      emergency_mm=rs.emergency_mm, scale=loc.scale)
        check(f"{tag} pinned: the plugins' numbers", pinned == DUCK_PINNED, pinned)
        check(f"{tag} pinned: pivot_vx, tight_spots, by_speed, seen", lw.pivot_vx == DUCK_PIVOT_VX[variant] and lw.tight_spots == []
              and loc.by_speed == [] and loc.seen is None, (lw.pivot_vx, lw.tight_spots, loc.by_speed, loc.seen))
        check(f"{tag} pinned: the localisation names its map service, mapd (the navigator binds a map socket for it)", loc.source == "mapd", loc.source)
        check(f"{tag} pinned: the head looks along an edge 0.4 m and goes on 1.0 m, surveys 4 turns of 90 deg, and gives the objects its 0.30 m and 0.25 m",
              (lk.along_m, lk.continue_m, lk.survey_steps, lk.survey_step_deg, lk.overhead_clear_m, lk.standoff_m) == (0.4, 1.0, 4, 90, 0.30, 0.25),
              (lk.along_m, lk.continue_m, lk.survey_steps, lk.survey_step_deg, lk.overhead_clear_m, lk.standoff_m))
        check(f"{tag} pinned: the walk steps over 1 cm, and a turn on the spot is the kick 1.2 rad/s for 1 s, then the hold 0.8",
              lw.step_over_m == 0.01 and [lw.stand_turn_rate(t) for t in (0.0, 0.99, 1.0, 5.0)] == [1.2, 1.2, 0.8, 0.8],
              [lw.stand_turn_rate(t) for t in (0.0, 0.99, 1.0, 5.0)])
        check(f"{tag} pinned: the localisation's closure tolerance, association numbers and landmark numbers (localisation.closure, error_budget, localisation.landmarks)",
              (loc.closure_agree_m, loc.assoc_m, loc.unique_m) == (0.2, 0.5, 1.5) and (loc.landmarks.match_m, loc.landmarks.min_n, loc.landmarks.gain) == (1.0, 4, 0.7),
              (loc.closure_agree_m, loc.assoc_m, loc.unique_m))
        check(f"{tag} pinned: the range sensor's layer and the drop rules (sensors.tof8x8 and error_budget)", rs.layer_m == 0.6 and rs.drops == DropRules(
            frames=3, cliff_stop_m=0.6, lethal_m=0.35, inflate_m=0.55, edge_lethal_m=0.32, edge_inflate_m=0.5, confirm_m=0.9, hold_off_m=0.2,
            hold_detour=1.25, glanced_m=0.4, absorb_m=0.15, beyond_m=(0.1, 0.2, 0.3, 0.4), corridor_m=0.25, suspect_frames=5, suspect_ratio=3.0,
            suspect_clear_m=0.10), rs.drops)
        check(f"{tag} pinned: the impairment record is the disabled one", rs.impairment.record() == {"enabled": False, "seed": 0}, rs.impairment.record())
        check(f"{tag} pinned: the local controller is rules@1 and has no lateral, or an off one", getattr(ctl, "lateral", False) is False and ctl.ident == "rules@1")
        fvp = rs.derive(FRAME, STATE, 5.0, (0.0, 0.0, 0.0))
        shape = (fvp.ok, round(fvp.block, 6), len(fvp.rel), len(fvp.points), len(fvp.drops), fvp.dt_ms, fvp.pose, fvp.frame is FRAME, fvp.state is STATE)
        want_block = {"sim": 0.471887, "real": 0.509473}[variant]
        check(f"{tag} pinned: the derived view of the test frame", shape == (True, want_block, 64, 64, 16, 5.0, (0.0, 0.0, 0.0), True, True), shape)
        answers = (len(rs.obstacle_points(FRAME, STATE, within_m=0.8)), len(rs.low_points(FRAME, STATE, within_m=0.8)),
                   rs.below_counts(-0.5, 0.5), rs.below_counts(0.05, 0.5), rs.below_counts(-0.06, 0.0), rs.below_counts(-0.06, 1.0),
                   rs.unseen_ahead([(0.5, 0.0), (1.0, 0.0)], (0.0, 0.0, 0.0), lambda p: False, skip=()))
        check(f"{tag} pinned: obstacle_points 32, low_points 8, below_counts and unseen_ahead answers",
              answers == (32, 8, True, False, True, False, (0.2, 0.0)), answers)
        nav = Navigator.__new__(Navigator)
        nav._init_capture()
        nav.configure(profile)
        read = {k: getattr(nav, k) for k in ("pivot_drop_m", "pivot_edge_m", "pivot_obstacle_m", "tight_pivot_m", "arc_clear_mm",
                                             "reflex_ahead_m", "reflex_half_w_m", "emergency_mm", "scale")}
        check(f"{tag} pinned: Navigator.configure reads the same numbers off the plugins", read == DUCK_PINNED, read)
        check(f"{tag} pinned: the duck's watchdog beats are state and depth, 3 s each",
              {k: b.limit_s for k, b in nav._beat.items()} == {"state": 3.0, "depth": 3.0}, nav._beat)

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

# ---- the staleness watchdog beats per stream the robot has (RFC-0038 section 8; run.py `streams`) ----------------------------------
# The streams are the sockets the navigator is given: nothing in the profile or the registration declares them (the profile holds a
# limit per stream, `anomalies.state_stale_s` / `depth_stale_s`, not which streams a robot has).
check("streams: sockets with a depth socket give state and depth", streams({"robot": "r", "depth": "d", "map": "m"}) == ("state", "depth"))
check("streams: sockets with no depth socket give state only", streams({"robot": "r", "map": "m"}) == ("state",))


def watched(profile, **kw):
    """Run the real `_watchdog` loop over a navigator configured with `kw`, every stream already past its limit; which streams it says."""
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.configure(profile, **kw)
    said, stopped = [], []
    nav.anomaly = lambda kind, why, **extra: said.append(extra["values"]["stream"])
    nav.health_stop = lambda kind, why: stopped.append(kind)
    nav.state, nav.range = types.SimpleNamespace(_thread=None), types.SimpleNamespace(_thread=None)
    nav._closing = threading.Event()
    for beat in nav._beat.values():
        beat.limit_s, beat.last = 0.0, time.monotonic() - 10.0
    real_period, HOME.WATCHDOG_S = HOME.WATCHDOG_S, 0.01
    thread = threading.Thread(target=nav._watchdog, daemon=True)
    try:
        thread.start()
        time.sleep(0.2)
        alive = thread.is_alive()
    finally:
        nav._closing.set()
        thread.join(2.0)
        HOME.WATCHDOG_S = real_period
    return nav, said, stopped, alive


for variant in ("sim", "real"):
    nav, said, stopped, alive = watched(load(variant))
    check(f"watchdog {variant}: the duck has both streams: both are beaten, both are said when silent",
          set(nav._beat) == {"state", "depth"} and said == ["state", "depth"] and stopped == ["stale_stream", "stale_stream"] and alive,
          (list(nav._beat), said))
try:
    nav, said, stopped, alive = watched(load("sim"), streams=("state",))
    check("watchdog stub robot with no depth socket: only the state stream has a beat", set(nav._beat) == {"state"}, list(nav._beat))
    check("watchdog stub robot with no depth socket: only the state stream is said when silent, and the thread keeps running",
          said == ["state"] and stopped == ["stale_stream"] and alive, (said, stopped, alive))
except Exception as exc:
    check("watchdog stub robot with no depth socket: only the state stream has a beat", False, repr(exc))

print("PLUGIN SETS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
