"""The duck's numbers in the navigator's loop, pinned from outside (RFC-0038 step 5d): the rest's four limits, the frames a drop must be
seen in, the range the depth memory takes, as the navigator ends up using each: the Limits its leg's rest hands the locomotion plugin,
the frames_needed of the cliff stop's decision and the streak that fires it, the within_m the memory asks the depth plugin for.
Written against the module constants in run.py (REST_*, DROP_FRAMES, LAYER_M) and kept unchanged when they became the profile's
(locomotion.rest, sensors.tof8x8.drop_frames and layer_m). Both profile variants. No simulator.
Run: cd robots/duck && uv run python tests/test_constants.py"""

import collections
import io
import json
import math
import sys
import threading
import time
import types

from navcore.follow import Twist
from duck_lab.nav.run import Navigator
from navcore.side_drops import SuspectMemory
from duck_lab.profile import load
from navcore import rest

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


NS = 1_000_000_000
PROFILES = {"real": load(None), "sim": load("sim")}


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
        return types.SimpleNamespace(**vars(self._script[min(self._sent, len(self._script) - 1)]))

    @_fv.setter
    def _fv(self, value):
        pass

    def move(self, tw, *a, **k):
        self._sent += 1
        super().move(tw, *a, **k)


def frame(drops=()):
    return types.SimpleNamespace(ok=True, drops=[tuple(d) for d in drops], block=None, points=[], pose=None, frame={}, state={})


def navigator(profile, script, vx=0.3, pose=(1.0, 2.5, 0.0)):
    nav = Scripted.__new__(Scripted)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(), Rpc({"res_m": 0.05, "origin": [0.0, 0.0], "width": 100, "height": 100, "cells": "." * 10000})
    nav.configure(profile)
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
    nav._nearest_mm = 600
    nav.range._nearest_mm = 600
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.within = []
    nav.range.obstacle_points = lambda *a, **k: nav.within.append(k.get("within_m")) or []
    nav.range.low_points = lambda *a, **k: nav.within.append(k.get("within_m")) or []
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    nav.speed_cap = None
    nav.controller = Push(vx)
    nav.look_along = lambda *a, **k: []
    nav.survey = lambda: setattr(nav, "abort", "scripted: stopped after the first stop")
    return nav


def cliffs(nav):
    return [e for e in (json.loads(line) for line in nav._log.getvalue().splitlines()) if e.get("event") == "cliff_stop"]


def drop():
    return frame([(0.4, 0.0, 0.3)])


class Spy:
    """A locomotion plugin that records what the navigator hands it for the leg's rest."""
    def __init__(self):
        self.args = None

    def come_to_rest(self, hold, latest, clock, tick_s, limits):
        self.args = (clock, tick_s, limits)
        return {"still": None}


for variant, profile in PROFILES.items():
    tag = variant

    # ---- the rest's limits, as the leg's rest hands them to the locomotion plugin ----------------------------------------------------
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.configure(profile)
    nav.locomotion = spy = Spy()
    nav.record = lambda **e: None
    nav.state = types.SimpleNamespace(latest=None)
    nav.come_to_rest()
    clock, tick_s, limits = spy.args
    check(f"{tag} rest: the plugin gets Limits(0.2 s, 0.002 m, radians(1), 2.0 s) and the 0.1 s tick, the module time as clock",
          limits == rest.Limits(0.2, 0.002, 0.017453292519943295, 2.0) and tick_s == 0.1 and clock is time, (limits, tick_s))
    check(f"{tag} rest: the turn limit is math.radians(1.0) to the last bit, every limit a float",
          limits.still_rad == math.radians(1.0) and all(isinstance(v, float) for v in limits), limits)

    # ---- the frames a drop must be seen in: two do not stop, three do; the decision names 3 ------------------------------------------
    nav = navigator(profile, [frame(), frame(), drop(), drop()] + [frame()] * 40)
    nav.go_to((4.0, 2.5), 2.0)
    check(f"{tag} drop frames: a drop in two frames in a row is no cliff stop", not cliffs(nav), cliffs(nav)[:1])
    nav = navigator(profile, [frame(), drop(), drop(), drop()] + [drop()] * 40)
    nav.go_to((4.0, 2.5), 2.0)
    cs = cliffs(nav)
    values = cs[0]["decision"]["values"] if cs else {}
    check(f"{tag} drop frames: a drop in three frames in a row stops the duck, on the third, the decision's frames_needed 3",
          bool(cs) and values.get("streak") == 3 and values.get("frames_needed") == 3 and "3 frames in a row" in cs[0]["decision"]["reason"],
          cs[:1])

    # ---- the depth memory's range: every ask of the depth plugin is for what is within 0.6 m -----------------------------------------
    nav = navigator(profile, [frame(), frame()])
    nav.within.clear()
    nav._remember_frame(frame(), (0.0, 0.0, 0.0))
    check(f"{tag} layer: the obstacle and the low points are both asked within 0.6 m", nav.within == [0.6, 0.6], nav.within)

print("CONSTANTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
