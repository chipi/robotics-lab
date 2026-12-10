"""A stand-in robot for driving the navigator's goal leg without a simulator (RFC-0038 step 6b/6c): a kinematic robot on a fake clock, a mapd that
answers from it, a navigator built with __new__ on them, and `run`, which drives one go_to and gives back what it did. Shared by
test_navigator_scenarios.py (the pinned scenarios) and the tests that pin one rule each. Not a test."""

import collections
import hashlib
import io
import json
import math
import sys
import threading
import types
from pathlib import Path

from duck_lab.nav.run import Navigator
from navcore.side_drops import SuspectMemory, cell_of
from duck_lab.plugins import mapd as mapd_plugin
from duck_lab.profile import load

HOME = sys.modules[Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
REAL = load(None)
BASE_NS = 1_000_000_000
RES, W, H = 0.05, 100, 100


class Clock:
    """monotonic, sleep and the wall clock of one run: time moves only when the navigator sleeps."""

    def __init__(self):
        self.t = 100.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def time_ns(self):
        return int(self.t * 1e9)

    def time(self):
        return self.t


class Sim:
    """robotd as far as the navigator sees it. `robot.move` moves the pose by the last command over the clock since then (`speed` times it;
    `wobble` adds a circle of that radius, `period` seconds a turn) and tells the localisation the odometry; `latest` is the state stream's newest state;
    `map.status` and `map.grid` are mapd's, from the same pose."""

    def __init__(self, clock, pose, speed=1.0, wobble=0.0, walls=(), period=4.7, known=None):
        self.clock, (self.x, self.y, self.yaw) = clock, pose
        self.speed, self.wobble, self.period, self.last, self.v = speed, wobble, period, clock.t, (0.0, 0.0, 0.0)
        self.commands, self.calls, self.nav, self.t_ns, self._thread = [], [], None, BASE_NS, None
        cells = ["."] * (W * H)
        for x0, x1, y0, y1 in walls:
            for cy in range(int(y0 / RES), int(y1 / RES)):
                for cx in range(int(x0 / RES), int(x1 / RES)):
                    cells[cy * W + cx] = "#"
        if known is not None:        # only this box (x0, x1, y0, y1) is mapped; the rest is unknown, which is where frontiers are
            x0, x1, y0, y1 = known
            for cy in range(H):
                for cx in range(W):
                    if not (x0 <= cx * RES < x1 and y0 <= cy * RES < y1):
                        cells[cy * W + cx] = "?"
        self.cells = "".join(cells)

    def _advance(self):
        dt, self.last = self.clock.t - self.last, self.clock.t
        vx, vy, w = self.v
        self.x += self.speed * (vx * math.cos(self.yaw) - vy * math.sin(self.yaw)) * dt
        self.y += self.speed * (vx * math.sin(self.yaw) + vy * math.cos(self.yaw)) * dt
        self.yaw = math.atan2(math.sin(self.yaw + w * dt), math.cos(self.yaw + w * dt))
        self.t_ns = BASE_NS + int(round((self.clock.t - 100.0) * 1e9))

    def _odom(self):
        a = 2 * math.pi * (self.clock.t - 100.0) / self.period
        return self.x + self.wobble * math.cos(a), self.y + self.wobble * math.sin(a), self.yaw

    def call(self, method, params=None):
        self.calls.append(method)
        if method == "robot.move":
            self._advance()
            self.v = (params["vx"], params.get("vy", 0.0), params["vyaw"])
            self.commands.append((round(params["vx"], 4), round(params["vyaw"], 4), round(params.get("vy", 0.0), 4)))
            self.nav.localisation.on_odom(self.t_ns, self._odom())
            self.nav.after_command(len(self.commands))
            return {}
        if method == "map.status":
            x, y, yaw = self._odom()
            return {"state": {"pose": {"x": x, "y": y, "yaw": yaw}, "t_ns": self.t_ns, "collecting": True}}
        if method == "map.grid":
            return {"res_m": RES, "origin": [0.0, 0.0], "width": W, "height": H, "cells": self.cells}
        return {}

    @property
    def latest(self):
        self._advance()
        x, y, yaw = self._odom()
        return {"t_ns": self.t_ns, "odom": {"position": [x, y, 0.0], "yaw": yaw}}


def frame(obstacle=False):
    """A depth frame as the navigator reads it; `points` is what the stand-in range sensor reports as obstacle returns."""
    return types.SimpleNamespace(ok=True, drops=[], block=None, points=[], pose=None, frame={"obstacle": obstacle}, state={})


class Scenario(Navigator):
    """The navigator with a scripted depth frame per command sent and a hook after each command."""
    hook = None
    script = None
    _sent = 0

    @property
    def _fv(self):
        return None if self.script is None else self.script(self._sent)

    @_fv.setter
    def _fv(self, value):
        pass

    def after_command(self, n):
        self._sent = n
        if self.hook:
            self.hook(self, n)


def navigator(clock, sim, pose, blocked=(), drops=(), script=None, hook=None, fixes=(), recover=False, cap=None, nearest_mm=600, tweak=None, suspected=()):
    nav = Scenario.__new__(Scenario)
    nav._init_capture()
    nav.robot, nav.mapd, nav.state, sim.nav, nav.client = sim, sim, sim, nav, None
    nav.configure(REAL)
    nav.localisation.bind(sim)
    nav._t0, nav._log = clock.monotonic(), io.StringIO()
    nav._states, nav.sense, nav._logging_failed = collections.deque(maxlen=40), {}, False
    nav._ranges = collections.deque(maxlen=32)
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], list(drops), [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.stop_end, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = nearest_mm
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.range.low_points = lambda *a, **k: []
    nav.range.obstacle_points = lambda f, s, within_m=0.8: [(0.6, 0.0)] if f.get("obstacle") else []
    nav.localisation.on_odom(BASE_NS, pose)
    nav.loc.on_fix(BASE_NS, pose)
    nav.speed_cap, nav.recover_refusals, nav.nav_fixes = cap, recover, frozenset(fixes)
    nav.script, nav.hook, nav.told = script, hook, []
    nav.on_self_stop = lambda name, detail: nav.told.append((name, detail))
    for p in blocked:
        nav._remember([p], (0.0, 0.0, 0.0))
    for xy in suspected:
        nav.suspects.suspected.add(cell_of(*xy))
    if tweak:
        tweak(nav)
    return nav


def norm(v):
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, str) and len(v) > 80:
        return f"<str {len(v)} {hashlib.sha256(v.encode()).hexdigest()[:8]}>"
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items() if k not in ("wall_ns", "odom_raw", "odom_raw_t_ns")}
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v]
    return v


def runs(items):
    out = []
    for x in items:
        if out and out[-1][0] == x:
            out[-1][1] += 1
        else:
            out.append([x, 1])
    return [[x, n] for x, n in out]


def build(pose, speed=1.0, wobble=0.0, walls=(), known=None, clock_in=(), **kw):
    """(clock, sim, nav): a navigator on a stand-in robot, the navigator's own module and mapd's clock the fake one (and `clock_in`'s modules')."""
    clock = Clock()
    HOME.time = clock
    mapd_plugin.time = clock
    for m in clock_in:
        m.time = clock
    sim = Sim(clock, pose, speed, wobble, walls, known=known)
    return clock, sim, navigator(clock, sim, pose, **kw)


def summary(clock, sim, nav, out) -> dict:
    """What a run did, as the scenario fixtures pin it."""
    rows = [json.loads(line) for line in nav._log.getvalue().splitlines()]
    kinds = [(r["event"] + (":" + r["decision"]["rule"] if isinstance(r.get("decision"), dict) else "")) if "event" in r else "pose" for r in rows]
    return {"result": norm(out), "events": runs(kinds), "commands": runs(sim.commands), "rpc": runs(sim.calls),
            "digest": hashlib.sha256(json.dumps(norm(rows), sort_keys=True).encode()).hexdigest()[:16],
            "rows": len(rows), "end": [round(sim.x, 3), round(sim.y, 3), round(sim.yaw, 3)], "told": norm(nav.told),
            "clock_s": round(clock.t - 100.0, 3),
            "state": norm({"blocked": nav.blocked[-3:], "n_blocked": len(nav.blocked), "drops": len(nav.drops), "edges": len(nav.edges),
                           "floor": len(nav.floor_seen), "abort": nav.abort, "stop_end": nav.stop_end})}


def run(goal, pose, timeout, speed=1.0, wobble=0.0, walls=(), clearance=None, **kw):
    clock, sim, nav = build(pose, speed, wobble, walls, **kw)
    out = nav.go_to(goal, timeout, clearance_m=clearance)
    return summary(clock, sim, nav, out), nav
