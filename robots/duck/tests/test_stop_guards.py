"""The cliff and reflex stops of the navigator's tick loop, pinned from outside (RFC-0038 step 5a): `go_to` on a navigator whose
depth frames are scripted, one frame per command sent; the stop or no stop, the event and its decision fields at each side of each
threshold. Written against the loop's inline code and kept unchanged when the decisions moved to navcore.guards. No simulator.
Run: cd robots/duck && uv run python tests/test_stop_guards.py"""

import collections
import io
import json
import sys
import threading
import time
import types

from duck_lab.nav import run as nav_run
from navcore.follow import Twist
from duck_lab.nav.run import Navigator
from navcore.side_drops import SuspectMemory
from duck_lab.profile import load

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


REAL = load(None)
NS = 1_000_000_000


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
    """The newest frame is the script's entry for the number of commands sent so far: one new frame per tick."""
    _sent = 0

    @property
    def _fv(self):
        return types.SimpleNamespace(**vars(self._script[min(self._sent, len(self._script) - 1)]))     # a new object: a new frame

    @_fv.setter
    def _fv(self, value):
        pass

    def move(self, tw, *a, **k):
        self._sent += 1
        super().move(tw, *a, **k)


def frame(drops=(), block=None):
    """A depth frame as the navigator reads it (FrameView's ok, drops, block, points, pose, frame, state); each call is a new object."""
    return types.SimpleNamespace(ok=True, drops=[tuple(d) for d in drops], block=block, points=[], pose=None, frame={}, state={})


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
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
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
    nav.look_along = lambda *a, **k: []
    nav.survey = lambda: setattr(nav, "abort", "scripted: stopped after the first stop")
    return nav


def stops(nav, kind):
    return [json.loads(line) for line in nav._log.getvalue().splitlines() if json.loads(line).get("event") == kind]


def run(script, **kw):
    nav = navigator(script, **kw)
    nav.go_to((4.0, 2.5), 2.0)
    return nav


CLIFF, AHEAD, EMERGENCY, FRAMES = REAL.error_budget.cliff_stop_m, REAL.sensors.tof8x8.reflex_ahead_m, REAL.sensors.tof8x8.emergency_mm, REAL.sensors.tof8x8.drop_frames
check("the numbers pinned below are the real profile's: cliff 0.6 m, reflex 0.3 m, emergency 150 mm, 3 frames",
      (CLIFF, AHEAD, EMERGENCY, FRAMES) == (0.6, 0.3, 150, 3), (CLIFF, AHEAD, EMERGENCY, FRAMES))

# ---- the cliff stop --------------------------------------------------------------------------------------------------------------
def drop(h):
    return [(0.4, 0.0, h)]


for h, fires in ((CLIFF - 0.001, True), (CLIFF, False), (CLIFF + 0.001, False), (0.1, True)):
    nav = run([frame(drop(h))])
    cs = stops(nav, "cliff_stop")
    check(f"cliff: a drop at {h:.3f} m seen every frame, walking: {'stop' if fires else 'no stop'} (limit {CLIFF}, strictly under)",
          bool(cs) == fires, len(cs))
    if fires:
        e = cs[0]
        check("cliff: the event is drop_m (rounded to mm), zones, the drops remembered, and the decision with its numbers",
              e["drop_m"] == round(h, 3) and e["zones"] == 1 and len(e["drops"]) == 1 + len(nav.beyond_m)
              and e["decision"] == {"rule": "cliff_stop", "reason": "a drop ahead seen in 3 frames in a row",
                                    "values": {"drop_m": round(h, 3), "stop_m": CLIFF, "zones": 1, "streak": 3, "frames_needed": 3, "vx": 0.3}},
              e)

nav = run([frame([(0.4, 0.1, 0.9), (0.5, 0.0, 0.45), (0.45, -0.1, 0.5)])])
e = (stops(nav, "cliff_stop") or [{}])[0]
check("cliff: of three drop points the nearest (0.45) is reported, zones is 3, every point is remembered with each beyond distance",
      e.get("drop_m") == 0.45 and e.get("zones") == 3 and len(e["drops"]) == 3 * (1 + len(nav.beyond_m)), e)

nav = run([frame(drop(0.3))], vx=0.0)
check("cliff: not walking (vx 0): no stop however near the drop", not stops(nav, "cliff_stop") and not stops(nav, "reflex_stop"))
nav = run([frame(drop(0.3))], vx=-0.1)
check("cliff: walking backwards (vx < 0): no stop", not stops(nav, "cliff_stop"))

clean, bad = frame(), None
for name, script, fires in (
        ("two frames with a drop, then clean: below the 3 frames, no stop", [frame(), frame(), frame(drop(0.3)), frame(drop(0.3))] + [frame()] * 40, False),
        ("a drop in two frames, a clean one, a drop in two: the streak restarts, no stop",
         [frame(), frame(drop(0.3)), frame(drop(0.3)), frame(), frame(drop(0.3)), frame(drop(0.3))] + [frame()] * 40, False),
        ("a drop in three frames in a row: the stop, on the third", [frame(), frame(drop(0.3)), frame(drop(0.3)), frame(drop(0.3))] + [frame(drop(0.3))] * 40, True)):
    nav = run(script)
    cs = stops(nav, "cliff_stop")
    check(f"cliff streak: {name}", bool(cs) == fires and (not fires or cs[0]["decision"]["values"]["streak"] == 3), cs[:1])

# the streak counts frames, not ticks: the same frame object read on many ticks counts once
same = frame(drop(0.3))
nav = navigator([same])
nav.__class__ = Navigator          # a plain attribute: the very same frame object on every tick
nav._fv = same
nav.go_to((4.0, 2.5), 1.0)
check("cliff streak: one frame read on every tick counts once: no stop", not stops(nav, "cliff_stop") and nav._drop_streak == 1, nav._drop_streak)

# ---- the reflex stop -------------------------------------------------------------------------------------------------------------
for blk, fires in ((AHEAD - 0.001, True), (AHEAD, False), (AHEAD + 0.001, False), (None, False)):
    nav = run([frame(block=blk)])
    rs = stops(nav, "reflex_stop")
    check(f"reflex: block at {blk} m, nearest 600 mm, walking: {'stop' if fires else 'no stop'} (limit {AHEAD}, strictly under)", bool(rs) == fires, len(rs))
    if fires:
        e = rs[0]
        check("reflex: the event carries nearest_mm, block_m, the pose, and the decision 'an obstacle in the corridor' with its numbers",
              e["nearest_mm"] == 600 and e["block_m"] == blk and
              e["decision"] == {"rule": "reflex_stop", "reason": f"an obstacle in the corridor within {AHEAD} m",
                                "values": {"block_m": blk, "ahead_limit_m": AHEAD, "nearest_mm": 600, "emergency_mm": EMERGENCY,
                                           "corridor_half_m": nav.reflex_half_w_m}}, e)

for near, fires in ((EMERGENCY - 1, True), (EMERGENCY, False), (EMERGENCY + 1, False)):
    nav = run([frame()], nearest_mm=near)
    rs = stops(nav, "reflex_stop")
    check(f"reflex: a return at {near} mm, no block: {'stop' if fires else 'no stop'} (limit {EMERGENCY} mm, strictly under)", bool(rs) == fires, len(rs))
    if fires:
        check("reflex: the emergency reason names the return, block_m is None", rs[0]["decision"]["reason"] == f"a return within {EMERGENCY} mm"
              and rs[0]["decision"]["values"]["block_m"] is None and rs[0]["nearest_mm"] == near, rs[0])

nav = run([frame(block=0.2)], nearest_mm=100)
rs = stops(nav, "reflex_stop")
check("reflex: both a block and an emergency return: the reason is the corridor's (the block wins the wording)",
      rs and rs[0]["decision"]["reason"] == f"an obstacle in the corridor within {AHEAD} m", rs[:1])

for vx in (0.0, -0.1):
    nav = run([frame(block=0.1)], vx=vx, nearest_mm=100)
    check(f"reflex: not walking forward (vx {vx}): no stop", not stops(nav, "reflex_stop"))

nav = run([frame(block=0.2)])
check("reflex: the stop remembers a point straight ahead at the nearest return when the frame gave no points",
      len(nav.blocked) == 1 and abs(nav.blocked[0][0] - (1.0 + 0.6)) < 0.05, nav.blocked)

# the block is the one of the frame NEW at the last tick: a stale block stays until the next frame is derived
nav = run([frame(block=0.2), frame(), frame()])
check("reflex: a block read from the newest frame only: the first tick's frame stops it", len(stops(nav, "reflex_stop")) >= 1)

# ---- the cliff and the reflex together: the cliff is checked first ----------------------------------------------------------------
nav = run([frame(drop(0.3), block=0.1)])
check("order: a drop and a block together: the reflex fires on the first tick, before the drop's streak reaches 3",
      stops(nav, "reflex_stop") and not stops(nav, "cliff_stop"), (len(stops(nav, "reflex_stop")), len(stops(nav, "cliff_stop"))))
nav = run([frame(drop(0.3), block=0.5)])
check("order: no block, a drop, a return at 600: the cliff stop", bool(stops(nav, "cliff_stop")) and not stops(nav, "reflex_stop"))

# ---- the pivot and arc walk's drop check (_walk) -----------------------------------------------------------------------------------
for h, why in ((CLIFF - 0.001, "drop"), (CLIFF, "time"), (CLIFF + 0.001, "time")):
    nav = navigator([frame(drop(h))], nearest_mm=2000)
    nav.localisation.on_odom(NS, (1.0, 2.5, 0.0))
    out = nav._walk(0.0, 0.5, 0.1, 0.0, timeout_s=0.3)
    check(f"_walk: a drop at {h:.3f} m in the frame: stopped for {why!r} (limit {CLIFF}, strictly under)", out == why, out)
nav = navigator([types.SimpleNamespace(ok=True, drops=[], block=None, points=[], pose=None, frame={}, state={})], nearest_mm=2000)
check("_walk: no drops: not stopped for a drop", nav._walk(0.0, 0.5, 0.1, 0.0, timeout_s=0.3) == "time")
nav = navigator([types.SimpleNamespace(ok=False, drops=[(0.4, 0.0, 0.1)], block=None, points=[], pose=None, frame={}, state={})], nearest_mm=2000)
check("_walk: a frame that is not ok is not read", nav._walk(0.0, 0.5, 0.1, 0.0, timeout_s=0.3) == "time")

print()
print("STOP GUARDS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
