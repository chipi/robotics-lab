"""The drop and low-band memory of the navigator, pinned from outside (RFC-0038 step 5b): the low-band cells that join the memory
after LOW_FRAMES frames (_remember_low, forget_blocked_near, move_memory), where a cliff stop puts the drops it saw and the edge it
hands to look_along, SuspectMemory's and edge_from_glance's thresholds, and glance_at's records with a scripted looking plugin.
Written against the code in run.py and kept unchanged when the memory moved to navcore. No simulator.
Run: cd robots/duck && uv run python tests/test_drop_memory.py"""

import collections
import io
import json
import math
import sys
import threading
import time
import types

from duck_lab.nav import run as nav_run
from navcore.follow import Twist
from duck_lab.nav.run import Navigator
from navcore.side_drops import (CONTINUES_M, RIM_GAP_M, UNSEEN_RIM_MIN, SuspectMemory, cell_of, continues, edge_from_glance)
from duck_lab.profile import load
from navcore.memory import LOW_CELL_M, LOW_FRAMES

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


REAL = load(None)
NS = 1_000_000_000
SD = REAL.sensors.tof8x8.side_drops
check("the numbers pinned below: 3 low frames, 5 cm low cells, 5 suspect frames, ratio 3, clear 0.10 m",
      (LOW_FRAMES, LOW_CELL_M, SD.suspect_frames, SD.suspect_ratio, SD.clear_m) == (3, 0.05, 5, 3.0, 0.10),
      (LOW_FRAMES, LOW_CELL_M, SD.suspect_frames, SD.suspect_ratio, SD.clear_m))


def bare():
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.blocked, nav._seen, nav._low = [], set(), {}
    return nav


def rounded(pts, n=6):
    return [tuple(round(v, n) for v in p) for p in pts]


# ---- _remember_low: a cell is remembered once LOW_FRAMES different frames saw it -----------------------------------------------------
POSE0 = (0.0, 0.0, 0.0)
nav = bare()
box = [(0.5, 0.0)]
got = [nav._remember_low(box, POSE0, k) for k in range(1, LOW_FRAMES + 3)]
check("low: a cell seen in 1 and in LOW_FRAMES-1 different frames is not remembered",
      got[0] == [] and got[LOW_FRAMES - 2] == [] and nav.blocked[:0] == [], got)
check("low: the LOW_FRAMES-th different frame remembers it, as the point in map metres",
      rounded(got[LOW_FRAMES - 1]) == [(0.5, 0.0)] and rounded(nav.blocked) == [(0.5, 0.0)], got[LOW_FRAMES - 1])
check("low: a later frame of the same cell returns the point again to _remember, which has it: nothing new",
      got[LOW_FRAMES] == [] and len(nav.blocked) == 1, got[LOW_FRAMES:])
check("low: the cells' memory is the set of frames that saw each, keyed by the 5 cm cell",
      nav._low == {(10, 0): set(range(1, LOW_FRAMES + 3))}, nav._low)

nav = bare()
for _ in range(LOW_FRAMES * 3):
    nav._remember_low(box, POSE0, 7)
check("low: the same frame key read again and again counts once", nav.blocked == [] and nav._low == {(10, 0): {7}}, nav._low)

nav = bare()
for k in (1, 2):
    nav._remember_low([(0.5, 0.0), (1.0, 0.0)], POSE0, k)
nav._remember_low([(0.5, 0.0)], POSE0, 3)
check("low: two cells, one seen in 3 frames and one in 2: only the first is remembered",
      rounded(nav.blocked) == [(0.5, 0.0)] and sorted(nav._low) == [(10, 0), (20, 0)], nav.blocked)

# two points of one frame in one cell count that frame once; the cell edge is round(x / 0.05) (half to even)
nav = bare()
for k in range(1, LOW_FRAMES):
    nav._remember_low([(0.51, 0.0), (0.52, 0.01)], POSE0, k)
check("low: two points of one frame in one cell: one frame, not two (LOW_FRAMES-1 frames: nothing)", nav.blocked == [], nav.blocked)
new = nav._remember_low([(0.51, 0.0), (0.52, 0.01)], POSE0, LOW_FRAMES)
check("low: ... at LOW_FRAMES frames both are kept by the cell; _remember keeps one of the two (same 3 cm layer cell)",
      rounded(new) == [(0.51, 0.0)] and nav._low == {(10, 0): set(range(1, LOW_FRAMES + 1))}, (new, nav._low))

nav = bare()
for k in range(1, LOW_FRAMES + 1):
    nav._remember_low([(0.074, 0.0)], POSE0, k)
    nav._remember_low([(0.076, 0.0)], POSE0, k + 100)
check("low: 0.074 m and 0.076 m are different cells (round(1.48) = 1, round(1.52) = 2), each counts its own frames",
      sorted(nav._low) == [(1, 0), (2, 0)] and nav._low[(1, 0)] == set(range(1, LOW_FRAMES + 1)) and len(nav._low[(2, 0)]) == LOW_FRAMES, nav._low)

nav = bare()
pose = (1.0, 2.0, math.pi / 2)
for k in range(1, LOW_FRAMES + 1):
    new = nav._remember_low([(0.5, 0.0)], pose, k)
check("low: the point is placed with the pose: (0.5, 0) at (1, 2, 90 deg) is (1.0, 2.5)",
      rounded(new, 6) == [(1.0, 2.5)] and list(nav._low) == [(20, 50)], (new, nav._low))

nav = bare()
for k in range(1, LOW_FRAMES + 1):
    new = nav._remember_low([(0.5, 0.0), (0.0, 0.5)], POSE0, k)
check("low: the kept points reach _remember in the order given, relative to the sensor",
      rounded(new) == [(0.5, 0.0), (0.0, 0.5)] and rounded(nav.blocked) == [(0.5, 0.0), (0.0, 0.5)], new)

nav = bare()
nav._remember_low([], POSE0, 1)
check("low: no points, nothing", nav.blocked == [] and nav._low == {})

# ---- forget_blocked_near: the low cells within the radius go (>= radius stay) --------------------------------------------------------
for radius, kept in ((0.999, True), (1.0, True), (1.001, False)):
    nav = bare()
    nav._low = {(20, 0): {1, 2}, (0, 20): {3}}          # 1.0 m east and 1.0 m north of the origin
    gone = nav.forget_blocked_near((0.0, 0.0, 0.0), radius)
    check(f"forget: low cells exactly 1.0 m away with radius {radius}: {'kept' if kept else 'forgotten'} (strictly inside goes)",
          (len(nav._low) == 2) == kept and gone == 0, nav._low)
nav = bare()
nav.blocked = [(0.5, 0.0), (2.0, 0.0)]
nav._seen = {(17, 0), (67, 0)}
nav._low = {(10, 0): {1}, (40, 0): {2}}
gone = nav.forget_blocked_near((0.0, 0.0, 0.0), 1.0)
check("forget: obstacle points and low cells within the radius go together; the count is the points'",
      gone == 1 and nav.blocked == [(2.0, 0.0)] and nav._low == {(40, 0): {2}} and nav._seen == {(round(2.0 / 0.03), 0)}, (gone, nav.blocked, nav._low))


# ---- move_memory: the low cells move with their frames, cells that land together pool their frames -----------------------------------
class Mem:
    move_memory = Navigator.move_memory

    def __init__(self, low):
        self.blocked, self._seen, self._low = [], set(), low
        self.drops, self.edges, self.glanced, self.step_looked = [], [], [], []
        self.locomotion = types.SimpleNamespace(tight_spots=[])
        self.floor_seen = set()
        self.suspects = SuspectMemory(5, 3.0, 0.1)
        self._returns, self._moves, self.on_move, self.semantic, self.rows = None, [], None, None, []
        self.localisation = types.SimpleNamespace(pose=lambda: None)

    def record(self, **row):
        self.rows.append(row)


m = Mem({(20, 0): {1, 2}, (20, 1): {3}, (0, 20): {4}})
m.move_memory((0.0, 0.0, math.pi / 2))
check("move: a quarter turn re-places each low cell, keeping its frames: (1, 0) m to (0, 1), (1, 0.05) to (-0.05, 1), (0, 1) to (-1, 0)",
      m._low == {(0, 20): {1, 2}, (-1, 20): {3}, (-20, 0): {4}}, m._low)
m = Mem({(20, 0): {1, 2}, (20, 1): {3}})
m.move_memory((0.0, 0.0, 0.0))
check("move: the null move leaves the cells as they were", m._low == {(20, 0): {1, 2}, (20, 1): {3}}, m._low)
m = Mem({(20, 0): {1, 2}, (20, 1): {3}})
m.move_memory((0.03, 0.0, 0.0))
check("move: a 3 cm shift: 1.00 + 0.03 is cell 21 (20.6), 1.00 + 0.03 at y 0.05 is cell (21, 1)",
      m._low == {(21, 0): {1, 2}, (21, 1): {3}}, m._low)
m = Mem({(20, 0): {1, 2}, (21, 0): {3}})
m.move_memory((-0.03, 0.0, 0.0))
check("move: two cells landing in one pool their frames (1.00-0.03 and 1.05-0.03 are 0.97 and 1.02: cells 19 and 20)",
      m._low == {(19, 0): {1, 2}, (20, 0): {3}}, m._low)
m = Mem({(20, 0): {1, 2}, (21, 0): {3}})
m.move_memory((-0.025, 0.0, 0.0))
check("move: 1.00-0.025 and 1.05-0.025 are 0.975 and 1.025: round(19.5) = 20 and round(20.5) = 20 (half to even): one cell, frames pooled",
      m._low == {(20, 0): {1, 2, 3}}, m._low)


# ---- a cliff stop's drops: where they are placed, the edge handed to look_along ------------------------------------------------------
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


class Push:
    name, version, ident, lateral = "push", 1, "push@1", False

    def __init__(self, vx):
        self.out = Twist(vx, 0.0)

    def bind(self, profile): pass
    def reset(self): pass
    def describe(self): return {"name": "push", "ident": self.ident}
    def command(self, requested, ranges, body, applied): return self.out


class Scripted(Navigator):
    _sent = 0

    @property
    def _fv(self):
        return types.SimpleNamespace(**vars(self._script[min(self._sent, len(self._script) - 1)]))

    @_fv.setter
    def _fv(self, value):
        pass

    def move(self, tw, *a, **k):
        self._sent += 1
        super().move(tw, *a, **k)


def frame(drops=(), block=None, pose=None):
    return types.SimpleNamespace(ok=True, drops=[tuple(d) for d in drops], block=block, points=[], pose=pose, frame={}, state={})


def navigator(script, vx=0.3, nearest_mm=600, pose=(1.0, 2.5, 0.0)):
    nav = Scripted.__new__(Scripted)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(), Rpc({"res_m": 0.05, "origin": [0.0, 0.0], "width": 100, "height": 100, "cells": "." * 10000})
    nav.configure(REAL)
    nav.localisation.bind(nav.mapd)
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._script, nav.sense, nav._logging_failed = collections.deque(maxlen=40), script, {}, False
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], [], [], []
    nav.suspects = SuspectMemory(SD.suspect_frames, SD.suspect_ratio, SD.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = nearest_mm
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.range.obstacle_points = lambda *a, **k: []
    nav.range.low_points = lambda *a, **k: []
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    nav.speed_cap = None
    nav.controller = Push(vx)
    nav.along = []
    nav.look_along = lambda *a, **k: nav.along.append(a) or []
    nav.survey = lambda: setattr(nav, "abort", "scripted: stopped after the first stop")
    return nav


def run(script, **kw):
    nav = navigator(script, **kw)
    nav.go_to((4.0, 2.5), 2.0)
    return nav


def stops(nav, kind):
    return [json.loads(line) for line in nav._log.getvalue().splitlines() if json.loads(line).get("event") == kind]


BEYOND = (0.0,) + tuple(REAL.error_budget.beyond_m)
check("the beyond distances pinned: 0, 0.1, 0.2, 0.3, 0.4 m", BEYOND == (0.0, 0.1, 0.2, 0.3, 0.4), BEYOND)


def placed(at, pts):
    c, s = math.cos(at[2]), math.sin(at[2])
    out = []
    for ax, ay, h in pts:
        for extra in BEYOND:
            k = (h + extra) / h if h > 0 else 1.0
            out.append((at[0] + k * (c * ax - s * ay), at[1] + k * (s * ax + c * ay)))
    return out


pts = [(0.4, 0.1, 0.5), (0.45, -0.1, 0.3)]
nav = run([frame(pts)])
check("drops: with no frame pose, the tick's pose places each point, with each beyond distance, in the order given",
      rounded(nav.drops, 9) == rounded(placed((1.0, 2.5, 0.0), pts), 9) and len(nav.drops) == 2 * len(BEYOND), nav.drops[:3])
check("drops: ... the first point's nearest copy is the point itself (extra 0 -> k 1): (1.4, 2.6)", rounded(nav.drops[:1]) == [(1.4, 2.6)], nav.drops[:1])
check("drops: ... and each beyond copy lies on the ray from the pose, (h + extra) / h times as far",
      rounded(nav.drops[1:2]) == [(round(1.0 + 0.4 * 0.6 / 0.5, 6), round(2.5 + 0.1 * 0.6 / 0.5, 6))], nav.drops[1:2])
check("drops: the look_along call got the edge (the points placed once, no beyond copies), the frame's heading, and the tick's pose",
      len(nav.along) == 1 and rounded(nav.along[0][0]) == [(1.4, 2.6), (1.45, 2.4)] and nav.along[0][1] == 0.0
      and tuple(round(v, 3) for v in nav.along[0][2][:2]) == (1.0, 2.5), nav.along)
ev = stops(nav, "cliff_stop")[0]
check("drops: the cliff_stop event lists the drops as remembered, rounded to 2 places, after they were added",
      ev["drops"] == [[round(v, 2) for v in d] for d in nav.drops], ev["drops"][:2])

fp = (1.2, 2.4, 0.5)
nav = run([frame(pts, pose=fp)])
check("drops: a frame with its own pose places the drops with it, not the tick's",
      rounded(nav.drops, 9) == rounded(placed(fp, pts), 9), nav.drops[:2])
check("drops: ... the edge and the heading handed to look_along are placed with the frame's pose too, the pose argument is the tick's",
      rounded(nav.along[0][0], 9) == rounded([(fp[0] + math.cos(0.5) * a - math.sin(0.5) * b, fp[1] + math.sin(0.5) * a + math.cos(0.5) * b)
                                              for a, b, _ in pts], 9) and nav.along[0][1] == 0.5 and tuple(round(v, 3) for v in nav.along[0][2][:2]) == (1.0, 2.5),
      nav.along)

nav = run([frame([(0.4, 0.0, 0.0)])])
check("drops: a point at h = 0 is not scaled (k is 1.0 for every beyond distance): five copies of the point",
      rounded(nav.drops) == [(1.4, 2.5)] * len(BEYOND), nav.drops)
nav = run([frame([(0.4, 0.0, 0.0), (0.3, 0.1, 0.4)])])
check("drops: ... mixed with a normal point, in order, each by its own k",
      rounded(nav.drops, 9) == rounded(placed((1.0, 2.5, 0.0), [(0.4, 0.0, 0.0), (0.3, 0.1, 0.4)]), 9), nav.drops)

nav = run([frame(pts)])
nav2 = navigator([frame(pts)])
nav2.drops = [(9.0, 9.0)]
nav2.go_to((4.0, 2.5), 2.0)
check("drops: the new ones are appended after what was remembered", nav2.drops[0] == (9.0, 9.0) and len(nav2.drops) == 1 + 2 * len(BEYOND), nav2.drops[:2])


# ---- SuspectMemory: the thresholds, exactly (the moved module) ---------------------------------------------------------------------
check("the module's own numbers: a gap of 0.15 m ends the floor's run, 5 below returns are a drop, a look continues within 0.15 m",
      (RIM_GAP_M, UNSEEN_RIM_MIN, CONTINUES_M) == (0.15, 5, 0.15), (RIM_GAP_M, UNSEEN_RIM_MIN, CONTINUES_M))


def mem():
    return SuspectMemory(SD.suspect_frames, SD.suspect_ratio, SD.clear_m)


for n, fires in ((SD.suspect_frames - 1, False), (SD.suspect_frames, True), (SD.suspect_frames + 1, True)):
    m = mem()
    for _ in range(n):
        m.add_frame([(1.0, 0.5, "below")])
    check(f"suspect: a cell with {n} below frames is {'suspected' if fires else 'not suspected'} (needs {SD.suspect_frames})",
          bool(m.suspected) == fires, m.suspected)
# ratio: below >= ratio * floor, inclusive: 6 below with 2 floor is exactly 3x; 5 below with 2 floor is 2.5x
for below, floor, fires in ((6, 2, True), (5, 2, False), (9, 3, True), (8, 3, False), (5, 0, True)):
    m = mem()
    for _ in range(floor):
        m.add_frame([(1.0, 0.5, "floor")])
    for _ in range(below):
        m.add_frame([(1.0, 0.5, "below")])
    check(f"suspect: {below} below and {floor} floor frames (ratio {SD.suspect_ratio}, at the ratio counts): "
          f"{'suspected' if fires else 'not'}", bool(m.suspected) == fires, (dict(m.below), dict(m.floor)))
m = mem()
got = [m.add_frame([(1.0, 0.5, "below")]) for _ in range(SD.suspect_frames + 2)]
check("suspect: the newly suspected cell is reported once, on the SUSPECT_FRAMES-th frame",
      [len(g) for g in got] == [0] * (SD.suspect_frames - 1) + [1, 0, 0] and got[SD.suspect_frames - 1] == [(20, 10)], got)
check("cell_of: round(x / 0.05): 0.024 is cell 0, 0.026 is cell 1, -0.026 is cell -1", (cell_of(0.024, 0.0), cell_of(0.026, 0.0), cell_of(-0.026, 0.0)) == ((0, 0), (1, 0), (-1, 0)))

# clear: within_m inclusive
# 0.125 is exact in binary, so "at the limit" is at it
for d, gone in ((0.099, 1), (0.101, 0)):
    m = mem()
    m.suspected = {(20, 10)}
    n = m.clear([(1.0 + d, 0.5)])
    check(f"clear: floor {d} m from a suspected cell, clear_m 0.10: {'cleared' if gone else 'stays'}",
          n == gone and bool(m.suspected) == (not gone) and bool(m.cleared) == bool(gone), (n, m.suspected))
m = mem()
m.suspected = {(20, 10)}
for d, gone in ((0.124, 1), (0.125, 1), (0.126, 0)):
    m = mem()
    m.suspected = {(20, 10)}
    check(f"clear: within_m 0.125 given (overrides clear_m, inclusive), floor {d} m away: {'cleared' if gone else 'stays'}",
          m.clear([(1.0 + d, 0.5)], 0.125) == gone and bool(m.cleared) == bool(gone))
for d, got in ((0.124, 1), (0.125, 1), (0.126, 0)):
    m = mem()
    m.suspected = {(20, 10)}
    pts_ = m.confirm_near([(1.0 + d, 0.5)], 0.125)
    check(f"confirm_near: an edge point {d} m from a suspected cell, within 0.125 (inclusive): {'confirmed' if got else 'stays'}",
          len(pts_) == got and m.confirmed == ({(20, 10)} if got else set()), pts_)
m = mem()
m.suspected = {(20, 10), (30, 10)}
check("near: within_m inclusive, as points, in cell order", m.near((0.0, 0.5), 1.0) == [(1.0, 0.5)] and m.near((0.0, 0.5), 1.5) == [(1.0, 0.5), (1.5, 0.5)])
m.move((0.0, 1.0, 0.0))
check("move: the suspected cells move by the frame change", sorted(m.suspected) == [(20, 30), (30, 30)], m.suspected)

# continues: rim within CONTINUES_M of the target, inclusive
check("continues: a rim point at CONTINUES_M (0.15) from the target continues, 0.151 does not",
      continues([(1.0 + CONTINUES_M, 0.0)], (1.0, 0.0)) and not continues([(1.0 + CONTINUES_M + 0.001, 0.0)], (1.0, 0.0)), CONTINUES_M)

check("continues: a rim point exactly CONTINUES_M from the target (at the origin) continues",
      continues([(CONTINUES_M, 0.0)], (0.0, 0.0)) and not continues([(CONTINUES_M + 0.001, 0.0)], (0.0, 0.0)), CONTINUES_M)


# edge_from_glance: a run of floor ends at a gap wider than RIM_GAP_M; UNSEEN_RIM_MIN below returns with no floor before them are a drop
def line(rs, kind, y=0.0, bearing=0.0):
    return [(r * math.cos(bearing), r * math.sin(bearing) + y, kind) for r in rs]


floor_run = line([0.30, 0.40, 0.50], "floor")
# at RIM_GAP_M exactly the float sum decides (0.65 - 0.5 > 0.15), so only each side of it is pinned
for gap, rim_r in ((RIM_GAP_M - 0.001, 0.50 + RIM_GAP_M - 0.001), (RIM_GAP_M + 0.001, 0.50)):
    pts_ = floor_run + line([0.50 + gap], "floor") + line([1.2], "below")
    rim, below, floor = edge_from_glance([pts_], (0.0, 0.0), 0.0)
    check(f"glance: a gap of {gap:.3f} m after the floor's run (limit {RIM_GAP_M}, wider ends the run): the rim is at {rim_r:.3f}",
          len(rim) == 1 and abs(rim[0][0] - rim_r) < 1e-9 and len(below) == 1, rim)
rim, below, floor = edge_from_glance([line([0.15, 0.30], "floor") + line([1.2], "below")], (0.0, 0.0), 0.0)
check("glance: a gap of exactly RIM_GAP_M (0.30 - 0.15) does not end the floor's run (wider does): the rim is at 0.30",
      len(rim) == 1 and abs(rim[0][0] - 0.30) < 1e-9, rim)
for n, drop in ((UNSEEN_RIM_MIN - 1, False), (UNSEEN_RIM_MIN, True), (UNSEEN_RIM_MIN + 1, True)):
    pts_ = line([0.5 + 0.01 * i for i in range(n)], "below")
    rim, below, floor = edge_from_glance([pts_], (0.0, 0.0), 0.0)
    check(f"glance: {n} below-floor returns with no floor before them: {'a drop at the nearest' if drop else 'not a drop'} (needs {UNSEEN_RIM_MIN})",
          (len(rim) == 1 and abs(rim[0][0] - 0.5) < 1e-9 and len(below) == n - 1) if drop else (rim == [] and below == []), (rim, len(below)))
rim, below, floor = edge_from_glance([line([0.4], "below") + line([0.2, 0.5], "floor")], (0.0, 0.0), 0.0)
check("glance: floor beyond the nearest below return is not before it: only the floor nearer than it makes the rim",
      len(rim) == 1 and abs(rim[0][0] - 0.2) < 1e-9 and len(floor) == 2, (rim, floor))


# ---- glance_at: the records, what joins the memory, with a scripted looking plugin ---------------------------------------------------
class Look:
    def __init__(self, answer, capable=True):
        self.answer, self.capable, self.asked, self.restored = answer, capable, [], 0

    def look_at(self, target, pose, hold, view, tick_s=0.1):
        self.asked.append((target, pose, tick_s))
        return self.answer

    def restore(self, hold, view, tick_s=0.1):
        self.restored += 1


def glancer(look):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.looking, nav.rows = look, []
    nav.record = lambda **row: nav.rows.append(row)
    nav._hold = lambda: None
    nav._fv = None
    nav.glanced, nav.floor_seen, nav.edges = [], set(), []
    nav.suspects = SuspectMemory(5, 3.0, 0.10)
    return nav


nav = glancer(Look({}, capable=False))
out = nav.glance_at((1.0, 0.0), (0.0, 0.0, 0.0))
check("glance: a robot that cannot look: status unseen, one record, nothing asked, nothing glanced",
      out == {"status": "unseen"} and nav.looking.asked == [] and nav.glanced == [] and len(nav.rows) == 1
      and nav.rows[0]["decision"]["reason"] == "this robot cannot look: the spot stays unseen" and nav.rows[0]["decision"]["values"] == {"target": [1.0, 0.0]}, nav.rows)
nav = glancer(Look({"failed": "no lease"}))
out = nav.glance_at((1.0, 0.0), (0.0, 0.0, 0.0))
check("glance: robot.look failed: status failed, the target is glanced at all the same, the head is not restored, no edge",
      out == {"status": "failed"} and nav.glanced == [(1.0, 0.0)] and nav.looking.restored == 0 and nav.rows[0]["decision"]["reason"] == "robot.look failed: no lease"
      and nav.looking.asked[0][2] == 0.1, nav.rows)

nav = glancer(Look({"t0": time.monotonic(), "frames": [], "bearing": 0.0, "rel": 0.0, "dist": 1.0}))
out = nav.glance_at((1.0, 0.0), (0.0, 0.0, 0.0))
check("glance: no frames (the head never settled): unseen, not floor; the head is given back",
      out["status"] == "unseen" and out["frames"] == 0 and out["edge_m"] is None and nav.looking.restored == 1 and nav.floor_seen == set(), out)

nav = glancer(Look({"t0": time.monotonic(), "frames": [line([0.3, 0.6, 0.9], "floor", y=0.5)], "bearing": 0.0, "rel": 0.0, "dist": 1.0}))
nav.suspects.suspected = {(18, 10)}              # (0.9, 0.5): the floor's last point lies on it
out = nav.glance_at((1.0, 0.5), (0.0, 0.0, 0.0))
row = nav.rows[0]
check("glance: floor and no rim: status floor, the suspected cell the floor covers is cleared, its floor joins floor_seen, no edge",
      out["status"] == "floor" and out["cleared"] == 1 and nav.suspects.suspected == set() and nav.edges == []
      and nav.floor_seen == {(6, 10), (12, 10), (18, 10)} and out["rim"] == 0 and out["below"] == 0, (out, nav.floor_seen))
check("glance: the record: target and pose rounded, the status fields, rim_points, the decision with bearing, distance and the same fields",
      row["event"] == "glance" and row["target"] == [1.0, 0.5] and row["status"] == "floor" and row["rim_points"] == []
      and row["decision"]["reason"] == "a suspected drop near the way: looked at it with the head and saw floor"
      and row["decision"]["values"]["bearing_deg"] == 0 and row["decision"]["values"]["distance_m"] == 1.0 and row["decision"]["values"]["frames"] == 1, row)

below_ = line([0.8 + 0.02 * i for i in range(10)], "below")
frames = [line([0.3, 0.4, 0.5, 0.6, 0.7], "floor") + below_]
nav = glancer(Look({"t0": time.monotonic(), "frames": frames, "bearing": 0.0, "rel": 0.0, "dist": 1.0}))
out = nav.glance_at((1.0, 0.0), (0.0, 0.0, 0.0))
check("glance: floor then below returns: status drop; the edge cells are the rim and the below points on 5 cm cells, sorted, appended to edges",
      out["status"] == "drop" and out["rim"] == 1 and out["below"] == 10 and nav.edges == sorted(nav.edges)
      and all(abs(x / 0.05 - round(x / 0.05)) < 1e-9 for x, _ in nav.edges) and out["edge_m"] == 0.7
      and len(nav.edges) == len({(round(x / 0.05), round(y / 0.05)) for x, y, _ in [(0.7, 0.0, 0)] + below_}), (out, nav.edges))
check("glance: ... the answer carries the rim points for look_along", out["rim_points"] == [(0.7, 0.0)], out["rim_points"])

print()
print("DROP MEMORY", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
