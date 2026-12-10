"""The duck's resolved numbers, as the navigator holds and uses them (RFC-0038 step 6d, S1), pinned from outside before the core stopped
reading the duck's profile blocks itself: every number `configure` takes from the profile, in the simulator's variant and the real
duck's, with the places the core uses them that no other test reaches directly (the suspect memory, the survey's turns, the closure's
tolerance, the objects' limits and landmark numbers, the streams the watchdog beats for). Each value is a literal: a number in the profile
that changes, or a number read from the wrong place, fails here. It passed on the unchanged code first and must pass after.
No simulator.
Run: cd robots/duck && uv run python tests/test_resolved_numbers.py"""

import json
import math
import sys
import threading
import types

from duck_lab.nav.run import Navigator
from duck_lab.plugins.tof8x8 import Tof8x8
from duck_lab.profile import load
from navcore.explorer import Explorer
from navcore.server import GoalRun
from navcore.universal import MissingUniversalKey
from runfile.profile import Profile
from worldmodel.objects import load_kinds

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


def configured(variant, streams=None):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.configure(load(variant)) if streams is None else nav.configure(load(variant), None, streams)
    return nav


# what configure resolves: the drop and edge rings, the glance and hold-off numbers, the looking numbers, the sensor's memory, the gates
RESOLVED = {"cliff_stop_m": 0.6, "corridor_m": 0.25, "drop_lethal_m": 0.35, "drop_inflate_m": 0.55, "edge_lethal_m": 0.32, "edge_inflate_m": 0.5,
            "confirm_m": 0.9, "hold_off_m": 0.2, "hold_detour": 1.25, "glanced_m": 0.4, "absorb_m": 0.15, "beyond_m": (0.1, 0.2, 0.3, 0.4),
            "look_along_m": 0.4, "continue_m": 1.0, "drop_frames": 3, "layer_m": 0.6, "reflex_ahead_m": 0.3, "reflex_half_w_m": 0.123,
            "emergency_mm": 150, "pivot_drop_m": 0.3, "pivot_edge_m": 0.26, "tight_pivot_m": 0.15, "arc_clear_mm": 300, "scale": 1.0}
REST = (0.2, 0.002, math.radians(1.0), 2.0)
LIMITS = (0.01, 0.3, 0.25, 0.5, 1.5)
LANDMARKS = {"match_m": 1.0, "range_m": 1.2, "anchor_range_m": 1.2, "anchor_n": 4, "anchor_spread_m": 0.12, "window_s": 6.0, "min_n": 4,
             "spread_m": 0.12, "deadband_m": 0.15, "gain": 0.7, "max_step_m": 0.3}

for variant in ("sim", None):
    tag = variant or "real"
    nav = configured(variant)
    wrong = {k: getattr(nav, k) for k, v in RESOLVED.items() if getattr(nav, k) != v}
    check(f"{tag}: every number configure resolves is the duck's", not wrong, wrong)
    check(f"{tag}: the pivot's obstacle room is the footprint's radius and the margin", abs(nav.pivot_obstacle_m - 0.17) < 1e-12, nav.pivot_obstacle_m)
    r = nav.rest_limits
    check(f"{tag}: the rest's limits", (r.window_s, r.still_m, r.still_rad, r.max_s) == REST, r)
    lim = nav.limits
    check(f"{tag}: the objects' limits (the gait's step, the head's clearance and stand-off, the association's)",
          (lim.walk_over_m, lim.overhead_m, lim.stand_m, lim.assoc_m, lim.unique_m) == LIMITS, lim)
    s = nav.pace_cfg
    check(f"{tag}: the pace", (s.caution_mps, s.look_m, s.unknown_reach_m) == (0.2, 0.7, 0.4), s)
    lo = nav.loco
    check(f"{tag}: the stall and the follower's numbers", (lo.stuck.window_s, lo.stuck.moved_max_m, lo.slow_clearance_m, lo.lookahead_m,
                                                            lo.lookahead_near_m, lo.goal_tol_m, lo.slowest_mps, lo.yaw_max_rad_s)
          == (3.0, 0.05, 0.25, 0.3, 0.15, 0.15, 0.2, 1.0))
    fp = nav.fp
    check(f"{tag}: the footprint's", (fp.radius_m, fp.lethal_m, fp.inflate_m, fp.reach_m, fp.narrow_lethal_m) == (0.083, 0.12, 0.28, 0.1175, 0.1))
    f = nav.loc.fix
    check(f"{tag}: the belief's fix gate is localisation.fix", (f.jump_m, f.jump_rad, f.parted_m, f.parted_rad, f.move_m, f.move_rad)
          == (0.3, 0.35, 0.25, 0.1, 0.05, 0.02), f)
    check(f"{tag}: the watchdog beats for the state and the depth stream, each at its profile limit",
          sorted(nav._beat) == ["depth", "state"] and nav.anomalies is not None and nav._body is not None and nav._stops is not None)

    # the closure's tolerance and the relocaliser's numbers
    asked = []
    nav.frames_on = True
    nav.loc = types.SimpleNamespace(closure_frame=lambda: (0.0, 0.0, 0.0))
    nav._closure_window = []
    nav.reloc = types.SimpleNamespace(probe=lambda *a: [], agreement=lambda window, agree_m: asked.append(agree_m))
    nav._probe_closure([], (0.0, 0.0, 0.0), 0.0)
    check(f"{tag}: a held closure is checked against localisation.closure.agree_m", asked == [0.2], asked)

    # objects: the limits the map is given and the numbers the relocaliser is
    nav = configured(variant)
    nav._closing, nav._t0, nav.record = threading.Event(), 0.0, lambda **row: None
    nav.enable_objects(types.SimpleNamespace(cfg={"period_s": 1e6, "hfov_deg": 60.0, "range_m": 3.0}), load_kinds())
    nav._closing.set()
    lim = nav.semantic.limits
    check(f"{tag}: enable_objects gives the semantic map the duck's limits", (lim.walk_over_m, lim.overhead_m, lim.stand_m, lim.assoc_m, lim.unique_m)
          == LIMITS, lim)
    got = {k: getattr(nav.reloc.numbers, k) for k in LANDMARKS}
    check(f"{tag}: ... and the relocaliser localisation.landmarks", got == LANDMARKS, got)

    # the survey: four quarter turns, a survey before each and one after
    nav = configured(variant)
    ex = Explorer.__new__(Explorer)
    ex.nav, turns, looks = nav, [], []
    nav.survey = lambda: looks.append(1)
    ex.turn = lambda angle: turns.append(round(angle, 9)) or True
    ex.survey()
    check(f"{tag}: the explorer's survey is looking.survey_steps turns of looking.survey_step_deg", turns == [round(math.radians(90), 9)] * 4
          and len(looks) == 5, (turns, len(looks)))

nav = configured("sim", ("state",))
check("a navigator with no depth socket watches the state stream only", sorted(nav._beat) == ["state"], sorted(nav._beat))

# a universal key the profile lacks is refused by configure, naming it (RFC-0038 D14)
for path in ("footprint.lethal_m", "locomotion.stuck.window_s", "locomotion.rest.max_s", "localisation.grid_res_m"):
    data = json.loads(json.dumps(load("sim").data))
    *parents, leaf = path.split(".")
    node = data
    for p in parents:
        node = node[p]
    del node[leaf]
    try:
        Navigator.__new__(Navigator).configure(Profile(data, "sim"))
        said = None
    except MissingUniversalKey as exc:
        said = str(exc)
    check(f"configure refuses a profile with no {path}, naming it and the robot", said is not None and path in said and "duck" in said, said)

# the goal's coverage is counted on mapd's grid, asked at 0.05 m
asked = []
mapd = types.SimpleNamespace(call=lambda method, params=None: asked.append((method, params)) or {"cells": "..?#?."})
done = GoalRun._coverage(types.SimpleNamespace(nav=types.SimpleNamespace(mapd=mapd, semantic=None)), None, "budget")
check("the coverage is the known cells of mapd's grid at 0.05 m", done == {"cells_explored": 4, "objects_found": 0, "ended_by": "budget"}
      and asked == [("map.grid", {"res_m": 0.05})], (done, asked))

# the suspect memory is built with the navigator, so a whole one is built, its sockets and streams stood in for
HOME = sys.modules[Navigator.go_to.__module__]


class Rpc:
    def __init__(self, path, timeout=5.0, client=None):
        pass

    def call(self, method, params=None):
        return {}

    def close(self):
        pass


class StateStream:
    latest = None

    def __init__(self, path, hz=20, on_state=None, client=None):
        pass

    def close(self):
        pass


real = {k: getattr(HOME, k) for k in ("Rpc", "StateStream", "HEALTH_S", "WATCHDOG_S")}
HOME.Rpc, HOME.StateStream, HOME.HEALTH_S, HOME.WATCHDOG_S = Rpc, StateStream, 0, 3600
Tof8x8.open = lambda self, path: None
Tof8x8.close = lambda self: None
try:
    for variant in ("sim", None):
        nav = Navigator({"robot": "/x/robot.sock", "depth": "/x/tof.sock", "map": "/x/map.sock"}, calibration=variant)
        s = nav.suspects
        check(f"{variant or 'real'}: the suspect memory is sensors.tof8x8.side_drops", (s.frames, s.ratio, s.clear_m) == (5, 3.0, 0.10),
              (s.frames, s.ratio, s.clear_m))
        nav.close()
finally:
    for k, v in real.items():
        setattr(HOME, k, v)

print("test_resolved_numbers", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
