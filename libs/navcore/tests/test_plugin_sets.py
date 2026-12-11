"""The plugin-set contract for the LEGO robots (RFC-0038 step 9; no robot, no simulator): the NXT's set and the EV3's each held to the same
list the duck's set is (robots/duck/tests/test_plugin_sets.py, step 1 and 4), against navcore's Protocols (`navcore.interfaces`), with no
duck_lab loaded. The set is the one the profile's `plugins` block names, loaded by the core's loader (step 7), the local controller `rules@1` in it. Run: make test-lego, or
`uv run python tests/test_plugin_sets.py` in libs/navcore.

Parametrised over robots and their profiles' variants: a robot's set joins SETS and is held to the same list."""

import sys

from navcore.grid import CostGrid, EmptyMap
from navcore.interfaces import NO_DROPS, LocalController, Localisation, Locomotion, Looking, MapSource, RangeSensing
from navcore.mapsource import free_box_of

from navcore import plugins
from support import StubRobot, check, finish, profile

SETS = {"nxt": ["sim", "real"], "ev3": ["sim", "real"]}
NAMES = {"locomotion": "diffdrive@1", "range_sensing": "range1d@1", "localisation": "dead_reckoning@1", "looking": "looking@none",
         "local_controller": "rules@1"}

# What each Protocol declares beyond its methods that the navigator reads (the duck's list): every one is a Protocol member and is on the plugin.
LEAKS = {
    "locomotion": (Locomotion, ("pivot_vx", "pivot_drop_m", "pivot_edge_m", "pivot_obstacle_m", "tight_pivot_m", "arc", "tight_spots", "step_over_m",
                                "stand_turn_rate")),
    "looking": (Looking, ("along_m", "continue_m", "survey_steps", "survey_step_deg", "overhead_clear_m", "standoff_m")),
    "range_sensing": (RangeSensing, ("reflex_ahead_m", "reflex_half_w_m", "emergency_mm", "impairment", "set_impairment", "below_counts",
                                     "obstacle_points", "low_points", "unseen_ahead", "layer_m", "drops")),
    "localisation": (Localisation, ("belief", "scale", "by_speed", "seen", "place", "source", "live_map", "grid", "landmarks", "closure_agree_m", "assoc_m",
                                  "unique_m")),
}

# The robots' values as the navigator reads them: each derived or stated in the profile (robots/<robot>/profile.json, with where from).
PINNED = {
    "nxt": {"pivot_vx": 0.0, "pivot_drop_m": 0.10, "pivot_edge_m": 0.10, "tight_pivot_m": 0.10, "arc_clear_mm": 250,
            "reflex_ahead_m": 0.35, "reflex_half_w_m": 0.10, "emergency_mm": 150, "scale": 1.0},
    "ev3": {"pivot_vx": 0.0, "pivot_drop_m": 0.11, "pivot_edge_m": 0.11, "tight_pivot_m": 0.11, "arc_clear_mm": 245,
            "reflex_ahead_m": 0.33, "reflex_half_w_m": 0.11, "emergency_mm": 150, "scale": 1.0},
}
STAND_TURN = {("nxt", "real"): 1.85, ("nxt", "sim"): 1.85, ("ev3", "real"): 4.2, ("ev3", "sim"): 4.2}      # locomotion.yaw_max_rad_s of each profile variant (one value for sim and real)
STATE = {"t_ns": 1, "odom": {"position": [0.0, 0.0, 0.0], "yaw": 0.0}}
FRAME = {"t_ns": 1, "range_m": 0.5, "seq": 1}


def missing(obj, *names):
    return [n for n in names if not hasattr(obj, n)]


def not_numbers(obj, *names):
    return [n for n in names if isinstance(getattr(obj, n, None), bool) or not isinstance(getattr(obj, n, None), (int, float))]


def not_callable(obj, *names):
    return [n for n in names if not callable(getattr(obj, n, None))]


for robot, variants in SETS.items():
    for variant in variants:
        tag = f"{robot}/{variant}"
        prof = profile(robot, variant)
        loaded = plugins.load(prof)
        got = {i: p.ident for i, p in loaded.items()}
        check(f"{tag}: the set's idents", got == NAMES, got)
        lw, rs, loc, lk = loaded["locomotion"], loaded["range_sensing"], loaded["localisation"], loaded["looking"]
        check(f"{tag}: each is held to its Protocol (isinstance, navcore.interfaces)",
              isinstance(lw, Locomotion) and isinstance(rs, RangeSensing) and isinstance(loc, Localisation) and isinstance(lk, Looking)
              and isinstance(loaded["local_controller"], LocalController), [type(p).__name__ for p in loaded.values()])
        check(f"{tag}: each has name, version and ident, and the ident is name@version (looking@none excepted)",
              all(isinstance(p.name, str) and isinstance(p.version, int) and (p.ident == f"{p.name}@{p.version}" or p.ident == "looking@none")
                  for p in loaded.values()))

        # ---- locomotion ----------------------------------------------------------------------------------------------------------
        robot_rpc = StubRobot()
        lw.bind(robot_rpc)
        lw.command(0.1, 0.2)
        lw.stop()
        check(f"{tag} locomotion: command and stop reach the robot as robot.move",
              [m for m, _ in robot_rpc.calls] == ["robot.move", "robot.move"] and robot_rpc.calls[-1][1]["vx"] == 0.0
              and robot_rpc.calls[0][1]["vyaw"] == 0.2, robot_rpc.calls)
        bad = not_numbers(lw, "pivot_vx", "pivot_drop_m", "pivot_edge_m", "pivot_obstacle_m", "tight_pivot_m")
        check(f"{tag} locomotion: pivot_vx and the pivot gates are numbers", not bad, bad)
        check(f"{tag} locomotion: arc.clear_mm is a number", not not_numbers(lw.arc, "clear_mm"))
        check(f"{tag} locomotion: tight_spots is a list", isinstance(lw.tight_spots, list))
        bad = not_callable(lw, "can_pivot", "tight_pivot_ok", "arc_clear", "drive", "come_to_rest")
        check(f"{tag} locomotion: the pivot, arc and drive gates and come_to_rest are callable", not bad, bad)

        # ---- range sensing --------------------------------------------------------------------------------------------------------
        bad = not_numbers(rs, "reflex_ahead_m", "reflex_half_w_m", "emergency_mm")
        check(f"{tag} range: the reflex numbers are numbers", not bad, bad)
        bad = not_callable(rs, "below_counts", "obstacle_points", "low_points", "unseen_ahead", "set_impairment", "open", "close", "derive", "nearest_mm")
        check(f"{tag} range: the Protocol's calls are there", not bad, bad)
        check(f"{tag} range: impairment.record() is a dict", isinstance(rs.impairment.record(), dict))
        check(f"{tag} range: on_frame starts unset and is assignable; nearest_mm is None before a frame", rs.on_frame is None and rs.nearest_mm() is None)
        rs.on_frame = len
        check(f"{tag} range: on_frame is assignable", rs.on_frame is len)
        fv = rs.derive(FRAME, STATE, 5.0, (0.0, 0.0, 0.0))
        bad = missing(fv, "frame", "state", "dt_ms", "ok", "pose", "rel", "drops", "points", "block", "payload")
        check(f"{tag} range: the derived view carries what the core reads", not bad and fv.ok and callable(fv.payload) and isinstance(fv.payload(), dict), bad)
        check(f"{tag} range: obstacle_points and low_points take the frame and state and give lists",
              isinstance(rs.obstacle_points(FRAME, STATE, within_m=0.8), list) and isinstance(rs.low_points(FRAME, STATE, within_m=0.8), list))
        check(f"{tag} range: below_counts answers a bool", isinstance(rs.below_counts(0.05, 0.5), bool))
        check(f"{tag} range: unseen_ahead answers None when all is seen", rs.unseen_ahead([(0.5, 0.0), (1.0, 0.0)], (0.0, 0.0, 0.0), lambda p: True, skip=()) is None)
        check(f"{tag} range: the hazards the core acts on: no drops, no low points, no below-floor return", fv.drops == [] and rs.low_points(FRAME, STATE) == []
              and rs.below_counts(-1.0, 1.0) is False)

        # ---- localisation -----------------------------------------------------------------------------------------------------------
        bad = missing(loc.belief, "delta", "last_fix", "on_odom", "pose", "to_map", "nudge")
        check(f"{tag} localisation: belief is the shared Localizer", not bad, bad)
        check(f"{tag} localisation: scale is a number, by_speed a list, seen exists and is None, place is callable",
              not not_numbers(loc, "scale") and isinstance(loc.by_speed, list) and loc.seen is None and callable(loc.place))
        bad = not_callable(loc, "bind", "pose", "fix", "needs_stationary", "settle", "on_odom", "commanded", "to_map", "frame_delta", "nudge")
        check(f"{tag} localisation: the Protocol's calls are there", not bad, bad)
        check(f"{tag} localisation: it draws no map (RFC-0038 D9, step 6e): live_map is False and grid is None, not a method",
              loc.live_map is False and loc.grid is None, (loc.live_map, loc.grid))
        # what the navigator plans on instead: the core's free box from the profile's number, a grid the planner can build on
        try:
            box = free_box_of(prof, lambda: (1.0, 2.0, 0.0))
            g = box.grid()
            CostGrid.from_map_grid(g, lethal_m=0.12, inflate_m=0.25)
            built = True
        except EmptyMap:
            built = False
        check(f"{tag} map source: the profile's free_box_m gives a MapSource whose grid is a map.grid dict the planner can build on, never EmptyMap",
              built and isinstance(box, MapSource) and box.live is False and {"res_m", "origin", "width", "height", "cells"} <= set(g)
              and g["width"] > 0 and g["height"] > 0 and len(g["cells"]) == g["width"] * g["height"] and set(g["cells"]) == {"."}
              and g["origin"] == [1.0 - prof.localisation.free_box_m / 2, 2.0 - prof.localisation.free_box_m / 2], (g["origin"], g["width"]))

        # ---- looking ----------------------------------------------------------------------------------------------------------------
        check(f"{tag} looking: capable is False, and a look is refused as {{'failed': why}}, not raised",
              lk.capable is False and set(lk.look_at((1.0, 0.0), (0.0, 0.0, 0.0), lambda: None, lambda: fv, tick_s=0.0)) == {"failed"})
        check(f"{tag} looking: settled() is a bool, restore is callable", isinstance(lk.settled(), bool) and callable(lk.restore))

        # ---- every leak is a Protocol member, and the robot's values are pinned -------------------------------------------------------
        plug = {"locomotion": lw, "range_sensing": rs, "localisation": loc, "looking": lk}
        for iface, (proto, names) in LEAKS.items():
            absent = [n for n in names if n not in proto.__protocol_attrs__]
            check(f"{tag} {iface}: the navigator's reads are declared members of {proto.__name__}", not absent, absent)
            check(f"{tag} {iface}: each is on the LEGO plugin", not missing(plug[iface], *names), missing(plug[iface], *names))
        pinned = {k: getattr(lw, k) for k in ("pivot_vx", "pivot_drop_m", "pivot_edge_m", "tight_pivot_m")}
        pinned.update(arc_clear_mm=lw.arc.clear_mm, reflex_ahead_m=rs.reflex_ahead_m, reflex_half_w_m=rs.reflex_half_w_m,
                      emergency_mm=rs.emergency_mm, scale=loc.scale)
        check(f"{tag} pinned: the plugins' numbers (the profile's)", pinned == PINNED[robot], pinned)
        check(f"{tag} pinned: the localisation names no map service (the navigator binds no map socket for it)", loc.source is None, loc.source)
        check(f"{tag} pinned: the localisation has no landmark numbers, closure tolerance or association numbers (no camera: no objects)",
              (loc.landmarks, loc.closure_agree_m, loc.assoc_m, loc.unique_m) == (None, None, None, None))
        check(f"{tag} pinned: it turns on the spot at its profile's yaw_max_rad_s from the first moment, has no objects' step limit, looks along nothing, "
              f"surveys no turns and has no head footprint keys",
              [lw.stand_turn_rate(t) for t in (0.0, 5.0)] == [STAND_TURN[(robot, variant)]] * 2 and lw.step_over_m is None
              and (lk.along_m, lk.continue_m, lk.survey_steps, lk.survey_step_deg, lk.overhead_clear_m, lk.standoff_m) == (0.0, 0.0, 0, 0.0, None, None),
              ([lw.stand_turn_rate(t) for t in (0.0, 5.0)], lw.step_over_m))
        check(f"{tag} pinned: the ultrasonic reports no drop (NO_DROPS) and its obstacle memory reaches its own 0.8 m", rs.drops is NO_DROPS and rs.layer_m == 0.8,
              (rs.drops, rs.layer_m))

check("no duck_lab, and no runner, host library or gate, was loaded by importing the plugins and running the set",
      not [m for m in sys.modules if m.split(".")[0] in ("duck_lab", "outpost_runner", "outpost_host", "robotgate", "outpost_connect", "nxt_lab")],
      [m for m in sys.modules if m.split(".")[0] in ("duck_lab", "outpost_runner", "outpost_host", "robotgate", "outpost_connect", "nxt_lab")])
finish("LEGO PLUGIN SETS")
