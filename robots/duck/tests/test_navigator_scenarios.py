"""The navigator's goal leg end to end, pinned from outside (RFC-0038 step 6b, S0b): `go_to` on a navigator whose robot is a small kinematic
stand-in (`robot.move` integrates the odometry over a fake clock; mapd's `map.status` and `map.grid` answer from it), in thirteen scenarios
(a reach, a turn first, a detour through a doorway, a goal inside a drop's ring, no path, a start boxed in with recovery on, stuck, a stall,
a timeout, a cancel, a health stop, the speed cap, a new obstacle on the path, the --nav-fix set). Each pins the result, the ordered event
kinds with their decision rules (run-length coded), the commands the robot was sent (run-length coded) and a digest of every row the run
wrote (floats to 4 places; the clock's own `t`; no wall clock). Written against the class where it was (duck_lab.nav.run) and kept unchanged
when it moved to navcore: the module whose globals it patches is the one that defines `go_to`. No simulator.

Run: cd robots/duck && uv run python tests/test_navigator_scenarios.py          (add --regen to write tests/fixtures/navigator_scenarios.json)"""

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
from duck_lab.nav.side_drops import SuspectMemory
from duck_lab.plugins import mapd as mapd_plugin
from duck_lab.profile import load

HOME = sys.modules[Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
FIXTURE = Path(__file__).parent / "fixtures" / "navigator_scenarios.json"
REGEN = "--regen" in sys.argv
REAL = load(None)
BASE_NS = 1_000_000_000
RES, W, H = 0.05, 100, 100

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:400]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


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

    def __init__(self, clock, pose, speed=1.0, wobble=0.0, walls=(), period=4.7):
        self.clock, (self.x, self.y, self.yaw) = clock, pose
        self.speed, self.wobble, self.period, self.last, self.v = speed, wobble, period, clock.t, (0.0, 0.0, 0.0)
        self.commands, self.calls, self.nav, self.t_ns, self._thread = [], [], None, BASE_NS, None
        cells = ["."] * (W * H)
        for x0, x1, y0, y1 in walls:
            for cy in range(int(y0 / RES), int(y1 / RES)):
                for cx in range(int(x0 / RES), int(x1 / RES)):
                    cells[cy * W + cx] = "#"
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


def navigator(clock, sim, pose, blocked=(), drops=(), script=None, hook=None, fixes=(), recover=False, cap=None, nearest_mm=600):
    nav = Scenario.__new__(Scenario)
    nav.robot, nav.mapd, nav.state, sim.nav = sim, sim, sim, nav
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


def run(goal, pose, timeout, speed=1.0, wobble=0.0, walls=(), clearance=None, **kw):
    clock = Clock()
    HOME.time = clock
    mapd_plugin.time = clock
    sim = Sim(clock, pose, speed, wobble, walls)
    nav = navigator(clock, sim, pose, **kw)
    out = nav.go_to(goal, timeout, clearance_m=clearance)
    rows = [json.loads(line) for line in nav._log.getvalue().splitlines()]
    kinds = [(r["event"] + (":" + r["decision"]["rule"] if isinstance(r.get("decision"), dict) else "")) if "event" in r else "pose" for r in rows]
    return {"result": norm(out), "events": runs(kinds), "commands": runs(sim.commands), "rpc": runs(sim.calls),
            "digest": hashlib.sha256(json.dumps(norm(rows), sort_keys=True).encode()).hexdigest()[:16],
            "rows": len(rows), "end": [round(sim.x, 3), round(sim.y, 3), round(sim.yaw, 3)], "told": norm(nav.told),
            "clock_s": round(clock.t - 100.0, 3),
            "state": norm({"blocked": nav.blocked[-3:], "n_blocked": len(nav.blocked), "drops": len(nav.drops), "edges": len(nav.edges),
                           "floor": len(nav.floor_seen), "abort": nav.abort, "stop_end": nav.stop_end})}, nav


def stop_after(n, how):
    return lambda nav, k: how(nav) if k == n else None


DOOR = [(1.9, 2.05, 0.0, 2.3), (1.9, 2.05, 2.7, 5.0)]       # a wall at x 1.9 with a doorway 0.4 m wide at y 2.3 to 2.7
SCENARIOS = {
    "reach": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40),
    "turn_first": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, math.pi / 2), timeout=40),
    "doorway": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, walls=DOOR),
    "held_off": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, drops=[(3.2, 2.5)]),
    "no_path": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=20, walls=[(1.9, 2.05, 0.0, 5.0)]),
    "boxed_recovery": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, recover=True,
                           walls=[(0.8, 0.85, 2.3, 2.7), (1.15, 1.2, 2.3, 2.7), (0.8, 1.2, 2.3, 2.35), (0.8, 1.2, 2.65, 2.7)]),
    "stuck": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=30, speed=0.0),
    "stalled": dict(goal=(4.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, speed=0.02, wobble=0.12),
    "timeout": dict(goal=(4.5, 2.5), pose=(1.0, 2.5, 0.0), timeout=4),
    "cancel": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40,
                   hook=stop_after(15, lambda nav: nav.stop_goal("cancelled", "scripted cancel"))),
    "health_stop": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40,
                        hook=stop_after(15, lambda nav: nav.health_stop("battery_low", "scripted: 3 percent"))),
    "speed_cap": dict(goal=(2.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, cap=0.1),
    "watchdog_abort": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, hook=stop_after(15, lambda nav: setattr(nav, "abort", "scripted: a stream went quiet"))),
    "stuck_gap": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=30, speed=0.0, fixes=("stuck-gap",)),
    "clearance_top": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, clearance=REAL.footprint.inflate_m),
    "clearance_over": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, clearance=REAL.footprint.inflate_m + 0.01),
    "clearance_floor": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, clearance=REAL.footprint.radius_m),
    "new_obstacle": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, script=lambda n: frame(obstacle=n >= 25)),
    "fixes": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, fixes=("sweep-guard", "narrow", "detour", "stuck-gap"),
                  blocked=[(1.55, 2.58), (1.55, 2.61)]),
}

got = {}
for name, spec in SCENARIOS.items():
    spec = dict(spec)
    goal, pose, timeout = spec.pop("goal"), spec.pop("pose"), spec.pop("timeout")
    got[name], _ = run(goal, pose, timeout, **spec)
got = json.loads(json.dumps(got))        # as the fixture reads back: tuples are lists

if REGEN:
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    print(f"wrote {FIXTURE}")
    for name, g in got.items():
        print(f"  {name}: {g['result'].get('status')} in {g['clock_s']} s, {g['rows']} rows, {len(g['commands'])} command runs")
    sys.exit(0)

want = json.loads(FIXTURE.read_text())
check("the fixture holds exactly the scenarios run", sorted(want) == sorted(got), (sorted(want), sorted(got)))
for name in SCENARIOS:
    w, g = want.get(name, {}), got[name]
    for key in ("result", "events", "commands", "rpc", "end", "told", "clock_s", "rows", "state", "digest"):
        check(f"{name}: {key}", w.get(key) == g[key], f"want {json.dumps(w.get(key))[:300]} got {json.dumps(g[key])[:300]}")

by = {n: g["result"].get("status") for n, g in got.items()}
check("the scenarios end as they are meant to (the fixture pins the rest)",
      by["reach"] == "reached" and by["turn_first"] == "reached" and by["no_path"] == "refused" and by["stuck"] == "stalled"
      and by["timeout"] == "timeout" and by["cancel"] == "cancelled" and by["health_stop"] == "stopped_by_guardrail", by)

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
