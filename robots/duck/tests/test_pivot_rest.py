"""The pivot and arc rules and the duck's rest, pinned from outside (RFC-0038 step 5c): where the duck may turn on the spot, take an
arc or pivot tight, the kick and the hold of a turn, and how a leg ends (explicit zeros every tick until the odometry is still).
Written against the code before it moved (the gates and the rest inline in duck_walk and Navigator.come_to_rest) and kept unchanged
when the decisions moved to navcore.pivot and navcore.rest and the rest's loop into the plugin. Thresholds at, under and over; the
tick loop's events and the commands it sends; the rest's commands, their times and its event. No simulator.
Run: cd robots/duck && uv run python tests/test_pivot_rest.py"""

import collections
import io
import json
import math
import sys
import threading
import time
import types

from navcore.client import LeaseLost
from navcore.follow import FollowState, Twist
from navcore.grid import CostGrid
from duck_lab.nav.run import Navigator
from navcore.side_drops import SuspectMemory
from duck_lab.plugins.duck_walk import DuckWalk
from duck_lab.profile import load
from navcore.navigator import TICK_S
from navcore.rest import Limits

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


REAL, SIM = load(None), load("sim")
NS = 1_000_000_000
below = lambda v: math.nextafter(v, -math.inf)      # noqa: E731
above = lambda v: math.nextafter(v, math.inf)       # noqa: E731

# ---- the numbers pinned below are the profile's -----------------------------------------------------------------------------------
w = DuckWalk(REAL)
OBST, DROP, EDGE, TIGHT, SPOT, GAP = w.pivot_obstacle_m, w.pivot_drop_m, w.pivot_edge_m, w.tight_pivot_m, w.tight_spot_m, w.tight_gap_s
check("the real duck's pivot numbers: obstacle 0.17, drop 0.3, edge 0.26, tight 0.15, spot 0.1, gap 0.5 s; arc 300 mm, 0.25 m ahead, "
      "0.45 m reach, 20 deg outer, 120 deg inner; drop lethal 0.35",
      (OBST, DROP, EDGE, TIGHT, SPOT, GAP) == (0.16999999999999998, 0.3, 0.26, 0.15, 0.1, 0.5)
      and (w.arc.clear_mm, w.arc.ahead_m, w.arc.reach_m, w.arc.outer_deg, w.arc.inner_deg) == (300, 0.25, 0.45, 20.0, 120.0)
      and w.drop_lethal_m == 0.35, (OBST, DROP, EDGE, TIGHT, SPOT, GAP, vars(w.arc) if hasattr(w.arc, "__dict__") else w.arc))

# ---- may it turn on the spot (can_pivot): room at the limit passes, a drop or an edge at its ring passes --------------------------
O = (0.0, 0.0)
check("room: exactly pivot_obstacle_m turns, a hair under does not", w.can_pivot(OBST, O, [], []) and not w.can_pivot(below(OBST), O, [], []))
check("room: a hair over turns", w.can_pivot(above(OBST), O, [], []))
check("a drop at exactly pivot_drop_m (0.3) allows the turn, a hair nearer forbids it",
      w.can_pivot(1.0, O, [(DROP, 0.0)], []) and not w.can_pivot(1.0, O, [(below(DROP), 0.0)], []))
check("an edge at exactly pivot_edge_m (0.26) allows the turn, a hair nearer forbids it",
      w.can_pivot(1.0, O, [], [(EDGE, 0.0)]) and not w.can_pivot(1.0, O, [], [(below(EDGE), 0.0)]))
check("a drop is held to its own ring, an edge to its own: an edge at 0.28 m is fine, a drop at 0.28 m is not",
      w.can_pivot(1.0, O, [], [(0.28, 0.0)]) and not w.can_pivot(1.0, O, [(0.28, 0.0)], []))
check("any one drop in the way forbids it, however many are far", not w.can_pivot(1.0, O, [(5.0, 0.0), (0.0, 0.29), (-4.0, 0.0)], []))
check("the distance is round the point, not along an axis: (0.2, 0.2) is 0.283 from the duck, under the drop ring",
      not w.can_pivot(1.0, O, [(0.2, 0.2)], []) and w.can_pivot(1.0, O, [], [(0.2, 0.2)]))
check("pivot_clear_of_drops is the drop and edge half alone, whatever the room",
      w.pivot_clear_of_drops(O, [(DROP, 0.0)], [(EDGE, 0.0)]) and not w.pivot_clear_of_drops(O, [(0.1, 0.0)], []))

# ---- may it pivot anyway (tight_pivot_ok): the room, the rings, and one per spot -------------------------------------------------
w = DuckWalk(REAL)
check("tight: room exactly tight_pivot_m (0.15) is allowed, a hair under is not (and a refusal leaves no spot behind)",
      not w.tight_pivot_ok(below(TIGHT), O, [], [], 10.0) and w.tight_spots == [] and w.tight_pivot_ok(TIGHT, O, [], [], 10.0)
      and w.tight_spots == [[O, 10.0]], w.tight_spots)
fresh = lambda: DuckWalk(REAL)       # noqa: E731
check("tight: the rings are the usual ones: a drop at 0.3 allowed, a hair nearer refused; an edge at 0.26 allowed, a hair nearer refused",
      fresh().tight_pivot_ok(1.0, O, [(DROP, 0.0)], [], 1.0) and not fresh().tight_pivot_ok(1.0, O, [(below(DROP), 0.0)], [], 1.0)
      and fresh().tight_pivot_ok(1.0, O, [], [(EDGE, 0.0)], 1.0) and not fresh().tight_pivot_ok(1.0, O, [], [(below(EDGE), 0.0)], 1.0))
w = DuckWalk(REAL)
check("a first tight pivot at a spot: allowed, and the spot is kept with the tick", w.tight_pivot_ok(1.0, O, [], [], 10.0) and w.tight_spots == [[O, 10.0]])
check("... a tick within the gap (exactly tight_gap_s later) continues it, and moves the spot's time",
      w.tight_pivot_ok(1.0, O, [], [], 10.5) and w.tight_spots == [[O, 10.5]], w.tight_spots)
check("... a tick a hair past the gap is a new pivot at that spot: refused, the spot's time unchanged",
      not w.tight_pivot_ok(1.0, O, [], [], above(11.0)) and w.tight_spots == [[O, 10.5]] and not w.tight_pivot_ok(1.0, O, [], [], 12.0))
check("... a pose exactly tight_spot_m (0.1) from the spot is the same spot (<=): refused after the gap; a hair further is a new spot",
      not w.tight_pivot_ok(1.0, (SPOT, 0.0), [], [], 20.0) and w.tight_pivot_ok(1.0, (above(SPOT), 0.0), [], [], 20.0))
check("... and that new spot is added, the first is kept", len(w.tight_spots) == 2 and w.tight_spots[1][0] == (above(SPOT), 0.0), w.tight_spots)
w = DuckWalk(REAL)
w.tight_pivot_ok(1.0, O, [], [], 10.0)
check("a spot is matched against the first spot in the list within the ring, no later one",
      w.tight_pivot_ok(1.0, (0.5, 0.0), [], [], 11.0) and not w.tight_pivot_ok(1.0, (0.05, 0.0), [], [], 13.0) and len(w.tight_spots) == 2)
check("a tight pivot is refused by the room or the rings before the spot is looked at: no spot is added",
      not w.tight_pivot_ok(0.1, (3.0, 3.0), [], [], 1.0) and not w.tight_pivot_ok(1.0, (3.0, 3.0), [(3.0, 3.1)], [], 1.0) and len(w.tight_spots) == 2)

# ---- the arc a turn while walking sweeps (arc_clear) -------------------------------------------------------------------------------
res, org = 0.05, -1.0


def floor(walls=()):
    """A map of known floor, 2 m square round the origin, with wall cells (x0, y0, x1, y1) in metres."""
    n = 40
    cells = ["."] * (n * n)
    for x0, y0, x1, y1 in walls:
        for cy in range(round((y0 - org) / res), round((y1 - org) / res) + 1):
            for cx in range(round((x0 - org) / res), round((x1 - org) / res) + 1):
                cells[cy * n + cx] = "#"
    return CostGrid.from_map_grid({"res_m": res, "origin": [org, org], "width": n, "height": n, "cells": "".join(cells)},
                                  lethal_m=REAL.footprint.lethal_m, inflate_m=REAL.footprint.inflate_m)


open_floor, walled = floor(), floor([(0.2, -0.1, 0.3, 0.1)])
P0 = (0.0, 0.0, 0.0)
w = DuckWalk(REAL)
arc = lambda costs=open_floor, near=900, turn=1.0, drops=(), edges=(), sus=(), pose=P0, walker=w: \
    walker.arc_clear(costs, pose, turn, near, list(drops), list(edges), list(sus))      # noqa: E731
check("arc: the depth sensor's nearest return exactly arc.clear_mm (300) is clear, a mm under is not, none read is not",
      arc(near=300) and not arc(near=299) and not arc(near=None) and arc(near=301))
check("arc: open floor, no hazards, either way: clear", arc(turn=1.0) and arc(turn=-1.0) and arc(turn=0.0))
check("arc: a wall's lethal cell 0.25 m ahead refuses the arc, either way", not arc(walled) and not arc(walled, turn=-1.0))
check("arc: ... unless a drop within drop_lethal_m (0.35) of that spot explains the cell: at exactly 0.35 the drop owns it, a hair further it does not",
      arc(walled, turn=-1.0, drops=[(0.25, 0.35)]) and not arc(walled, turn=-1.0, drops=[(0.25, above(0.35))]))
check("arc: ... any one hazard within it explains the cell: one near and one far hazard together still clear it",
      arc(walled, turn=-1.0, drops=[(0.25, 0.35), (0.25, 0.9)]))
check("arc: the same for an edge and for a suspected drop", arc(walled, turn=-1.0, edges=[(0.25, 0.35)]) and arc(walled, turn=-1.0, sus=[(0.25, 0.35)])
      and not arc(walled, turn=-1.0, edges=[(0.25, 0.4)]) and not arc(walled, turn=-1.0, sus=[(0.25, 0.4)]))
check("arc: the spot ahead off the map is not looked up", arc(open_floor, pose=(5.0, 5.0, 0.0)))
check("arc: the spot ahead follows the pose's heading: the wall is ahead only to a duck facing +x",
      not arc(walled, pose=(0.0, 0.0, 0.0)) and arc(walled, pose=(0.0, 0.0, math.pi / 2)))
check("arc: a hazard exactly arc.reach_m (0.45) from the duck is out of reach, a hair nearer on the arc is not",
      arc(drops=[(0.45, 0.0)]) and not arc(drops=[(below(0.45), 0.0)]))
check("arc: edges and suspects count as drops in the sweep", not arc(edges=[(0.3, 0.0)]) and not arc(sus=[(0.3, 0.0)]) and not arc(drops=[(0.3, 0.0)]))
check("arc: a hazard dead ahead refuses a left turn and a right turn", not arc(drops=[(0.3, 0.0)], turn=1.0) and not arc(drops=[(0.3, 0.0)], turn=-1.0))
check("arc: a drop at 60 deg on the left (the inner side of a left turn) refuses it, and is the outer side of a right turn, beyond 20 deg: clear",
      not arc(drops=[(0.2, 0.2 * math.tan(math.radians(60)))], turn=1.0) and arc(drops=[(0.2, 0.2 * math.tan(math.radians(60)))], turn=-1.0))
check("arc: a drop at 15 deg on the left is within a right turn's outer 20 deg: refused; at 25 deg: clear",
      not arc(drops=[(0.3, 0.3 * math.tan(math.radians(15)))], turn=-1.0) and arc(drops=[(0.3, 0.3 * math.tan(math.radians(25)))], turn=-1.0))
check("arc: a drop at 115 deg on the left refuses a left turn (inner 120); at 125 deg it does not",
      not arc(drops=[(0.3 * math.cos(math.radians(115)), 0.3 * math.sin(math.radians(115)))])
      and arc(drops=[(0.3 * math.cos(math.radians(125)), 0.3 * math.sin(math.radians(125)))]))
check("arc: a drop behind is clear", arc(drops=[(-0.3, 0.0)]))
check("arc: the bearing is relative to the heading: a drop at +x is behind a duck facing -x",
      arc(drops=[(0.3, 0.0)], pose=(0.0, 0.0, math.pi)) and not arc(drops=[(-0.3, 0.0)], pose=(0.0, 0.0, math.pi)))
check("arc: a turn of exactly 0 is a left turn (turn >= 0): a drop 90 deg to the left refuses it, 90 deg to the right does not",
      not arc(drops=[(0.0, 0.3)], turn=0.0) and arc(drops=[(0.0, -0.3)], turn=0.0))
exact = DuckWalk(REAL)
exact.arc = types.SimpleNamespace(clear_mm=300, ahead_m=0.25, reach_m=0.45, outer_deg=90.0, inner_deg=90.0)
exact.arc = types.SimpleNamespace(clear_mm=300, ahead_m=0.25, reach_m=0.45, outer_deg=90.0, inner_deg=89.0)
check("arc: inner_deg 89: a drop at exactly 90 deg on the left is past it (clear); outer_deg 90: one at exactly 90 deg on the right is on it (refused)",
      arc(drops=[(0.0, 0.3)], turn=1.0, walker=exact) and not arc(drops=[(0.0, -0.3)], turn=1.0, walker=exact))
exact.arc = types.SimpleNamespace(clear_mm=300, ahead_m=0.25, reach_m=0.45, outer_deg=89.0, inner_deg=90.0)
check("arc: outer_deg 89: a drop at exactly 90 deg on the right is past it (clear); inner_deg 90: one at exactly 90 deg on the left is on it (refused)",
      arc(drops=[(0.0, -0.3)], turn=1.0, walker=exact) and not arc(drops=[(0.0, 0.3)], turn=1.0, walker=exact))

# ---- the kick and the hold of a turn on the spot (drive) --------------------------------------------------------------------------
loco = REAL.locomotion
FIRST, DONE = math.radians(loco.pivot_first_deg), math.radians(loco.pivot_done_deg)
KICK_S, KICK, HOLD, RESTEP = loco.kick_s, loco.kick_rad_s, loco.hold_rad_s, loco.restep_rad
check("the drive numbers: turn first past 45 deg, done within 15, kick 1.2 rad/s for 1 s, hold 0.8, restep 0.05 rad",
      (loco.pivot_first_deg, loco.pivot_done_deg, KICK_S, KICK, HOLD, RESTEP) == (45, 15, 1.0, 1.2, 0.8, 0.05))
w = DuckWalk(REAL)
drive = lambda err, now=10.0, st=None, yaw=0.0, pivot_ok=True, near=False, close=False, walker=None: \
    (walker or w).drive(err, yaw, now, st or FollowState(), near, pivot_ok, close)       # noqa: E731
st = FollowState()
tw = drive(FIRST, st=st)
check("heading error exactly pivot_first_deg does not start a turn (strict >): it walks, steering by the gain", not st.turning and tw.vx == 0.3, (st, tw))
st = FollowState()
tw = drive(above(FIRST), st=st)
check("a hair past it starts a turn on the spot: the kick, standing still, in the error's sign",
      st.turning and st.turn_started == 10.0 and st.check_t == 10.0 and tw == Twist(0.0, KICK), (st, tw))
st = FollowState()
check("a turn to the right kicks right", drive(-math.radians(90), st=st) == Twist(0.0, -KICK))
st = FollowState(turning=True, turn_started=9.0)
tw = drive(DONE, now=10.0, st=st)
check("a turn ends when the error is within pivot_done_deg (<=, exactly it ends), and walks again",
      not st.turning and st.turn_started is None and tw.vx == 0.3, (st, tw))
st = FollowState(turning=True, turn_started=10.0)
tw = drive(above(DONE), now=10.0, st=st)
check("a hair over pivot_done_deg the turn goes on", st.turning and tw == Twist(0.0, KICK), (st, tw))
st = FollowState(turning=True, turn_started=10.0 - KICK_S + 0.001, check_t=9.5)
check("kick: until kick_s has passed since the turn started: a hair short is still the kick, standing still",
      drive(1.0, now=10.0, st=st) == Twist(0.0, KICK))
st = FollowState(turning=True, turn_started=10.0 - KICK_S, check_t=9.5)
check("... at exactly kick_s it is the hold: hold_rad_s (0.8), the real duck's pivot_vx (0.0); the simulator's creep back (-0.06) in the sim",
      drive(1.0, now=10.0, st=st) == Twist(0.0, HOLD) and drive(1.0, now=10.0, st=FollowState(turning=True, turn_started=9.0, check_t=9.5),
                                                              walker=DuckWalk(SIM)) == Twist(-0.06, HOLD))
st = FollowState(turning=True, turn_started=5.0, check_t=9.0, check_yaw=0.0)
tw = drive(1.0, now=10.0, st=st, yaw=below(RESTEP))
check("restep: a turn that gained under restep_rad (0.05) in the last second, a second after the check, kicks again: the turn restarts, the check moves",
      st.turn_started == 10.0 and st.check_t == 10.0 and st.check_yaw == below(RESTEP) and tw == Twist(0.0, KICK), (st, tw))
st = FollowState(turning=True, turn_started=5.0, check_t=9.0, check_yaw=0.0)
tw = drive(1.0, now=10.0, st=st, yaw=RESTEP)
check("... a gain of exactly restep_rad is progress (the turn is not restarted): the hold goes on, the check moves",
      st.turn_started == 5.0 and st.check_t == 10.0 and tw == Twist(0.0, HOLD), (st, tw))
st = FollowState(turning=True, turn_started=5.0, check_t=9.5, check_yaw=0.0)
tw = drive(1.0, now=10.0, st=st, yaw=0.0)
check("... the check is made once a second: half a second after the last none is made, even with no gain",
      st.turn_started == 5.0 and st.check_t == 9.5 and tw == Twist(0.0, HOLD), (st, tw))
st = FollowState(turning=True, turn_started=5.0, check_t=9.0, check_yaw=0.0)
drive(1.0, now=10.0 - 1e-9, st=st, yaw=0.0)
check("... a hair short of a second after it: no check either", st.check_t == 9.0 and st.turn_started == 5.0)
st = FollowState(turning=True, turn_started=10.0 - KICK_S + 0.5, check_t=9.0, check_yaw=0.0)
drive(1.0, now=10.0, st=st, yaw=0.0)
check("... no restart while the first kick is still on (the turn started less than kick_s ago)", st.turn_started == 10.0 - KICK_S + 0.5)
st = FollowState(turning=True, turn_started=10.0 - KICK_S, check_t=9.0, check_yaw=0.0)
drive(1.0, now=10.0, st=st, yaw=0.0)
check("... a restart once the kick is over and the turn has not moved: exactly kick_s after it started counts", st.turn_started == 10.0)
st = FollowState(turning=True, turn_started=5.0, check_t=9.0, check_yaw=math.pi - 0.01)
drive(1.0, now=10.0, st=st, yaw=-math.pi + 0.01)
check("... the gain is the wrapped difference: 0.02 rad across +-pi is a small gain (restart), not 6.26", st.turn_started == 10.0, st)
tw = drive(math.radians(120), pivot_ok=False, st=FollowState())
check("no room to pivot: an arc at the slowest walk (0.2 m/s) at the fastest turn (1.0 rad/s), in the error's sign",
      tw == Twist(0.2, 1.0) and drive(-math.radians(120), pivot_ok=False, st=FollowState()) == Twist(0.2, -1.0), tw)
tw = drive(math.radians(30), st=FollowState())
check("walking, 30 deg off: steered by the gain (1.5), under the 1.0 rad/s cap, at the cruise 0.3 m/s",
      tw == Twist(0.3, max(-1.0, min(1.0, 1.5 * math.radians(30)))), tw)
check("walking: the turn rate is capped at yaw_max_rad_s", drive(math.radians(44), st=FollowState()).vyaw == 1.0)
check("walking: a hard turn (>= slow_yaw_rad_s 0.4) near an obstacle or close is at the slowest walk; under it is not; neither near nor close is not",
      drive(0.4 / 1.5, near=True).vx == 0.2 and drive(0.4 / 1.5, close=True).vx == 0.2 and drive(0.39 / 1.5, near=True).vx == 0.3
      and drive(0.4 / 1.5).vx == 0.3)
db = DuckWalk(REAL)
db.deadband = 0.1
st = FollowState()
a = drive(0.09, st=st, walker=db)
b = drive(0.1, st=st, walker=db)
c = drive(0.06, st=st, walker=db)
d = drive(0.05, st=st, walker=db)
e = drive(0.06, st=st, walker=db)
check("deadband: no turn inside the band, a correction from the band's edge (>=), held until the error is half the band (<=), then none again",
      (a.vyaw, b.vyaw, c.vyaw, d.vyaw, e.vyaw) == (0.0, 1.5 * 0.1, 1.5 * 0.06, 0.0, 0.0) and not st.steering, (a, b, c, d, e))
st = FollowState()
check("deadband: not in a squeeze only: close, the band is off and the walk steers by the gain", drive(0.04, st=st, walker=db, close=True).vyaw == 1.5 * 0.04
      and not st.steering)

# ---- the tick loop: what a leg sends and records at the pivot gates ----------------------------------------------------------------


class Rpc:
    def __init__(self, grid=None):
        self.calls, self.grid, self.status = [], grid, {"state": {}}

    def call(self, method, params=None):
        self.calls.append((method, params))
        if method == "map.grid":
            return dict(self.grid)
        if method == "map.status":
            return self.status
        return {}


def navigator(nearest_mm=600, pose=(1.0, 2.5, 0.0)):
    """A Navigator in the real duck's variant, its sockets replaced; the pose (1.0, 2.5) facing +x on a 5 m square of floor."""
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(), Rpc({"res_m": 0.05, "origin": [0.0, 0.0], "width": 100, "height": 100, "cells": "." * 10000})
    nav.configure(REAL)
    nav.localisation.bind(nav.mapd)
    nav.locomotion.bind(nav.robot)
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], [], [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = nearest_mm
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    return nav


def leg(ahead=None, drops=(), edges=(), nearest_mm=600, secs=0.5, one_row=False):
    """A leg to a goal behind the duck (so it must turn first), the obstacle points `ahead` in metres in front of it (two rows of them
    0.14 m apart, the second making the floor 0.25 m ahead lethal) or one row; drops and edges remembered. -> (navigator, outcome)."""
    nav = navigator(nearest_mm=nearest_mm)
    if ahead is not None:
        rows = (ahead,) if one_row else (ahead, ahead + 0.14)
        nav._remember([(x, y / 100) for x in rows for y in range(-30, 31, 3)], (1.0, 2.5, 0.0))
    nav.drops, nav.edges = list(drops), list(edges)
    return nav, nav.go_to((0.5, 2.5), secs)


def events(nav, kind):
    return [r for r in (json.loads(line) for line in nav._log.getvalue().splitlines()) if r.get("event") == kind]


def sent(nav):
    return [(p["vx"], p["vyaw"]) for m, p in nav.robot.calls if m == "robot.move"]


nav, out = leg(0.14)
ref = events(nav, "refused")
check("0.14 m of room (under the tight 0.15): refused, nothing walked but the stop; the refusal's row and decision",
      out == {"status": "refused", "why": "no room to turn (0.14 m to an obstacle, inf m to a drop)", "time_s": 0.0} and sent(nav) == [(0.0, 0.0)] and len(ref) == 1
      and ref[0]["why"] == "no room to turn" and ref[0]["room_m"] == 0.14 and ref[0]["nearest_drop_m"] == math.inf and ref[0]["nearest_mm"] == 600
      and ref[0]["drops"] == [] and ref[0]["pose"] == [1.0, 2.5, 0.0] and len(ref[0]["blocked"]) == 42 and ref[0]["path"][-1] == [0.53, 2.53]
      and ref[0]["decision"] == {"rule": "refused", "reason": "no room to turn",
                                 "values": {"room_m": 0.14, "min_room_m": 0.15, "nearest_drop_m": math.inf, "drop_clear_m": 0.3,
                                            "edge_clear_m": 0.26, "nearest_mm": 600, "arc_clear_mm": 300, "time_s": 0.0}}, (out, sent(nav), ref[:1]))
check("... and no tight pivot was logged", events(nav, "tight_pivot") == [])

nav, out = leg(0.16)
tp = events(nav, "tight_pivot")
check("0.16 m of room (over the tight 0.15, under the usual 0.17), no clear floor for an arc: it pivots anyway, once logged, with the kick, standing still",
      out["status"] == "timeout" and len(tp) == 1 and sent(nav)[:3] == [(0.0, 1.2)] * 3 and nav.locomotion.tight_spots[0][0] == (1.0, 2.5)
      and tp[0]["room_m"] == 0.16 and tp[0]["nearest_mm"] == 600 and tp[0]["pose"] == [1.0, 2.5, 0.0]
      and tp[0]["decision"] == {"rule": "tight_pivot", "reason": "no clear floor for an arc; pivoting while the room lasts",
                                "values": {"room_m": 0.16, "min_room_m": 0.15, "nearest_drop_m": math.inf, "drop_clear_m": 0.3,
                                           "edge_clear_m": 0.26, "nearest_mm": 600, "arc_clear_mm": 300}}, (out, sent(nav)[:3], tp))
check("... one spot, kept across the ticks of that pivot (the gap is under 0.5 s)", len(nav.locomotion.tight_spots) == 1 and len(sent(nav)) > 3, nav.locomotion.tight_spots)
check("... and the pivot is not refused at the end of the leg", events(nav, "refused") == [])

nav, out = leg(0.18)
check("0.18 m of room (over 0.17): the usual turn on the spot, no tight pivot, no refusal, no spot kept",
      out["status"] == "timeout" and sent(nav)[:2] == [(0.0, 1.2)] * 2 and events(nav, "tight_pivot") == [] and events(nav, "refused") == []
      and nav.locomotion.tight_spots == [], (out, sent(nav)[:2]))

nav, out = leg(0.15, nearest_mm=299, one_row=True)
check("one row 0.15 m ahead (room under the usual, the floor 0.25 m ahead free), the sensor reading 299 mm: no arc, the room is the tight one's: refused",
      out["status"] == "refused" and sent(nav) == [(0.0, 0.0)], (out, sent(nav)))
nav, out = leg(0.15, nearest_mm=300, one_row=True)
check("... the sensor reading exactly 300 mm: the arc is clear: it walks the arc at the slowest speed, 1.0 rad/s, no tight pivot",
      out["status"] == "timeout" and sent(nav)[:2] == [(0.2, 1.0)] * 2 and events(nav, "tight_pivot") == [], (out, sent(nav)[:2]))

nav, out = leg(drops=[(1.0, 2.79)])
check("open floor, a drop 0.29 m to the left (under pivot_drop_m): no turn on the spot, no arc either way it goes: refused, the drop's distance in the why and the row",
      out["status"] == "refused" and out["why"] == "no room to turn (0.25 m to an obstacle, 0.29 m to a drop)" and sent(nav) == [(0.0, 0.0)]
      and events(nav, "refused")[0]["nearest_drop_m"] == 0.29 and events(nav, "refused")[0]["drops"] == [[1.0, 2.79]], (out, sent(nav)))
nav, out = leg(drops=[(1.0, 2.81)])
check("... 0.31 m (over): it turns on the spot, away from the drop (to the right, -1.2)",
      out["status"] == "timeout" and sent(nav)[:2] == [(0.0, -1.2)] * 2 and events(nav, "refused") == [], (out, sent(nav)[:2]))
nav, out = leg(edges=[(1.0, 2.75)])
check("an edge 0.25 m to the left (under pivot_edge_m): no pivot, but the arc away from it is clear: it walks the arc (0.2 m/s, -1.0 rad/s)",
      out["status"] == "timeout" and sent(nav)[:2] == [(0.2, -1.0)] * 2 and events(nav, "refused") == [], (out, sent(nav)[:2]))
nav, out = leg(edges=[(1.0, 2.77)])
check("... 0.27 m (over): it turns on the spot", out["status"] == "timeout" and sent(nav)[:2] == [(0.0, -1.2)] * 2, (out, sent(nav)[:2]))
nav = navigator(nearest_mm=900)
nav.drops, nav.edges = [], [(0.3, -0.3), (0.4, -0.3), (0.5, -0.3)]
check("the navigator's _arc_clear asks the plugin with the sensor's nearest return and the drops, edges and suspects it remembers",
      nav._arc_clear(open_floor, (0.0, 0.0, 0.0), +1.0) is True and nav._arc_clear(open_floor, (0.0, 0.0, 0.0), -1.0) is False)
nav.range._nearest_mm = 299
check("... a nearest return of 299 mm: not clear", nav._arc_clear(open_floor, (0.0, 0.0, 0.0), +1.0) is False)
nav.range._nearest_mm = 900
nav.suspects.points = lambda: [(0.3, 0.0)]
check("... a suspected point dead ahead: not clear", nav._arc_clear(open_floor, (0.0, 0.0, 0.0), +1.0) is False)

# ---- the rest: how a leg ends ------------------------------------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.t, self.log = 0.0, []

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.log.append(("sleep", self.t, s))
        self.t += s


clock = Clock()
HOME = __import__("sys").modules[Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
HOME.time = clock
TICK = TICK_S


class Odometry:
    """The duck's odometry as `at(call_index, clock)` says: a state per read (t_ns of the read, position, yaw)."""

    def __init__(self, at, t_ns=lambda i, t: int(t * 1e9)):
        self.at, self.t_ns, self.reads = at, t_ns, 0

    @property
    def latest(self):
        i, self.reads = self.reads, self.reads + 1
        x, yaw = self.at(i, clock.t)
        clock.log.append(("read", clock.t))
        return {"t_ns": self.t_ns(i, clock.t), "odom": {"position": [x, 2.0, 0.0], "yaw": yaw}}


def rest_nav(state, lease_lost_after=None):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.state, nav.commands, nav.rows = state, [], []
    nav.record = lambda **e: nav.rows.append(e)
    nav.locomotion = DuckWalk(REAL)
    nav.rest_limits = rest_limits

    def move(tw):
        if lease_lost_after is not None and len(nav.commands) >= lease_lost_after:
            raise LeaseLost("the lease ended", "lease_ended", "expired")
        clock.log.append(("move", clock.t))
        nav.commands.append(tw)
    nav.move = move
    return nav


def rest(state, **kw):
    clock.t, clock.log = 0.0, []
    nav = rest_nav(state, **kw)
    return nav, nav.come_to_rest()


_r = REAL.locomotion.rest
REST_WINDOW_S, REST_STILL_M, REST_STILL_RAD, REST_MAX_S = _r.window_s, _r.still_m, math.radians(_r.still_deg), _r.max_s
rest_limits = Limits(REST_WINDOW_S, REST_STILL_M, REST_STILL_RAD, REST_MAX_S)
check("the rest's numbers: a window of 0.2 s, still under 2 mm and 1 deg over it, at most 2 s; a tick is 0.1 s",
      (REST_WINDOW_S, REST_STILL_M, REST_STILL_RAD, REST_MAX_S, TICK) == (0.2, 0.002, math.radians(1.0), 2.0, 0.1))

nav, out = rest(Odometry(lambda i, t: (1.0, 0.0)))
order = [e[0] for e in clock.log]
check("a duck already standing: the state is read once to see it has odometry, then each tick is a zero command, a read of the odometry, "
      "and (if not still) a sleep of one tick; it ends on the third tick",
      order == ["read", "move", "read", "sleep", "move", "read", "sleep", "move", "read"] and [e[1] for e in clock.log if e[0] == "move"] == [0.0, 0.1, 0.1 + 0.1],
      (order, clock.log))
check("... the commands are three explicit zeros, the event is held_s (as the clock read), still, odom_moved_m 0.0, recorded once as `rest`",
      nav.commands == [Twist()] * 3 and out == {"held_s": 0.2, "still": True, "odom_moved_m": 0.0} and nav.rows == [{"event": "rest", **out}], (out, nav.rows))

nav, out = rest(Odometry(lambda i, t: (1.0 + 0.5 * t, 0.0)))
check("a duck that never stops: zeros every tick up to REST_MAX_S, still False, the odometry's drift from the first read to the last in odom_moved_m",
      out["still"] is False and out["held_s"] == 2.0 and len(nav.commands) == 20 and all(c == Twist() for c in nav.commands)
      and abs(out["odom_moved_m"] - 0.5 * 1.9) < 1e-3 and nav.rows == [{"event": "rest", **out}], (out, len(nav.commands)))
check("... the sleeps are one tick each", [e[2] for e in clock.log if e[0] == "sleep"] == [TICK] * 20)

nav, out = rest(Odometry(lambda i, t: (1.0, 0.0), t_ns=lambda i, t: 1))
check("a state whose t_ns does not advance is one reading, not many: never two to compare, so never still",
      out["still"] is False and out["held_s"] == 2.0 and out["odom_moved_m"] == 0.0, out)

nav, out = rest(Odometry(lambda i, t: (0.0 if t < 0.1 else REST_STILL_M, 0.0)))
check("a step of exactly REST_STILL_M at 0.1 s is not still while the read before it is in the window (strict <): still once it has left it, at 0.3 s",
      out["still"] is True and out["held_s"] == 0.3 and out["odom_moved_m"] == REST_STILL_M, out)
nav, out = rest(Odometry(lambda i, t: (0.0 if t < 0.1 else below(REST_STILL_M), 0.0)))
check("... a step a hair under REST_STILL_M is still at the first look (0.2 s)", out["still"] is True and out["held_s"] == 0.2, out)

nav, out = rest(Odometry(lambda i, t: (1.0, 0.0 if t < 0.1 else math.radians(1.01))))
check("a step of 1.01 deg at 0.1 s is not still until the read before it has left the window (0.3 s)", out["still"] is True and out["held_s"] == 0.3, out)
nav, out = rest(Odometry(lambda i, t: (1.0, 0.0 if t < 0.1 else math.radians(0.99))))
check("a step of 0.99 deg is still at the first look (0.2 s)", out["still"] is True and out["held_s"] == 0.2, out)
nav, out = rest(Odometry(lambda i, t: (1.0, math.pi - 0.002 if t < 0.1 else -math.pi + 0.002)))
check("the turn is the wrapped difference of yaw: 0.004 rad (0.23 deg) across the +-pi seam is still at the first look", out["still"] is True and out["held_s"] == 0.2, out)

nav, out = rest(Odometry(lambda i, t: (1.0, 0.0)), lease_lost_after=2)
check("a lease lost on the third command ends the rest where it is: two zeros sent, the event still recorded with what it had, still False",
      len(nav.commands) == 2 and out["still"] is False and out["held_s"] == 0.2 and nav.rows == [{"event": "rest", **out}], (out, nav.rows))


class NoOdometry:
    latest = {"t_ns": 1}


nav, out = rest(NoOdometry())
check("no odometry in the state: nothing is sent, nothing recorded, still None", out == {"still": None} and nav.commands == [] and nav.rows == [], (out, nav.rows))
nav = rest_nav(types.SimpleNamespace(latest=None))
check("no state at all: the same", nav.come_to_rest() == {"still": None} and nav.commands == [] and nav.rows == [])
nav = rest_nav(None)
nav.state = None
check("no state stream: the same", nav.come_to_rest() == {"still": None} and nav.commands == [])

nav, out = rest(Odometry(lambda i, t: (1.0 + (0.02 if t > 0 else 0.0), 0.0)))
check("the first read is the one the move is measured from: 20 mm after it is a 20 mm odom_moved_m", out["odom_moved_m"] == 0.02, out)

print("PIVOT-REST " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
