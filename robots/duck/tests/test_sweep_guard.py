"""--nav-fix sweep-guard (nav/sweep.py sweep_hit, nav/run.py Navigator._sweep_hit and the go_to tick): each walking or arcing tick, before the
command is sent, a disc of the walking reach (profile footprint.reach_m, 0.1175 m) is swept round the trunk along the commanded (vx, vyaw) for
0.5 s against the remembered obstacle points; the tick stops the duck when the sweep gets within the reach of a point AND closer than the trunk
is now (the motion closes on it). From baseline A's two touches that came from memory (tests/fixtures/sweep_ch24.json: the belief poses and
applied commands of the last 3.3 s before the first touch of ch24-s3 and ch24-s4, and the obstacle memory as each run recorded it in its own
`world` events, the latest at or before each tick; docs/wip/LEARNING-ARC-FINDINGS.md, "The three contacts came from memory"). No simulator.
Run: cd robots/duck && uv run python tests/test_sweep_guard.py"""

import bisect
import collections
import copy
import io
import json
import math
import sys
import threading
import time
import types
from pathlib import Path

from navcore.follow import Twist
from duck_lab.nav.run import Navigator
from navcore.side_drops import SuspectMemory
from navcore.sweep import sweep_hit
from duck_lab.profile import load
from navcore.goals import NAV_FIXES, nav_fixes
from navcore.navigator import SWEEP_HORIZON_S
from runfile.profile import Profile, validate_profile

REAL = load(None)
REACH = REAL.footprint.reach_m
FX = json.load(open(Path(__file__).parent / "fixtures" / "sweep_ch24.json"))["runs"]

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def hit(pose, vx, vyaw, pts, **kw):
    return sweep_hit(pose, vx, vyaw, pts, REACH, SWEEP_HORIZON_S, **kw)


# ---- the geometry, on made-up points ----------------------------------------------------------------------------------------------
check("the reach is the profile's: 0.1175 m, beyond the standing radius", REACH == 0.1175 and REACH > REAL.footprint.radius_m, REACH)
check("the horizon is half a second", SWEEP_HORIZON_S == 0.5)
h = hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.15, 0.0)])
check("walking at 0.2 m/s at a point 0.15 m ahead: flagged, the sweep ends 0.05 m from it (0.1 m walked)",
      h is not None and h["point"] == (0.15, 0.0) and abs(h["now_m"] - 0.15) < 1e-9 and abs(h["swept_m"] - 0.05) < 1e-6 and abs(h["at_s"] - 0.5) < 1e-9, h)
check("a point 0.30 m ahead: the 0.5 s walk ends 0.2 m from it, outside the reach: not flagged", hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.30, 0.0)]) is None)
check("a point 0.10 m ahead and the duck walking away from it (yaw turned round): the distance only grows, not flagged",
      hit((0.0, 0.0, math.pi), 0.2, 0.0, [(0.10, 0.0)]) is None)
check("a point 0.10 m abeam, walking on: the nearest approach is now, the walk takes the trunk away, not flagged", hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.0, 0.10)]) is None)
check("an arc to the left (vyaw 1) at a point 0.10 m ahead and 0.10 m to the left: the trunk closes on it, flagged",
      hit((0.0, 0.0, 0.0), 0.2, 1.0, [(0.10, 0.10)]) is not None)
check("... the same arc away from it (a point to the right): not flagged", hit((0.0, 0.0, 0.0), 0.2, 1.0, [(0.0, -0.10)]) is None)
for w in (1.2, -1.2, 0.0):
    check(f"a turn on the spot (vx 0, vyaw {w}) with a point 0.05 m from the trunk: the disc does not move, never flagged", hit((0.0, 0.0, 0.0), 0.0, w, [(0.05, 0.0)]) is None)
check("a point already inside the reach with the motion not closing (0.10 m abeam, a parallel walk) is left alone: the duck may be near a point",
      hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.0, 0.10), (0.0, -0.10)]) is None)
check("a point 0.10 m abeam and 1 cm ahead: the walk closes on it by 0.5 mm, under the millimetre the belief is not exact to: not flagged",
      hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.01, 0.10)]) is None)
check("... 2 cm ahead, closing by 2 mm: flagged", hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.02, 0.10)]) is not None)
check("no remembered points: nothing to flag", hit((0.0, 0.0, 0.0), 0.2, 0.0, []) is None)
two = hit((0.0, 0.0, 0.0), 0.2, 0.0, [(0.20, 0.0), (0.14, 0.02), (0.12, 0.09)])
check("of several flagged points the one the sweep gets nearest is named", two is not None and two["point"] == (0.14, 0.02), two)
check("a reverse walk toward a point behind is flagged too (the geometry knows no direction; the navigator walks only forward)",
      hit((0.0, 0.0, 0.0), -0.2, 0.0, [(-0.15, 0.0)]) is not None)
far = [(5.0 + i, 5.0) for i in range(3000)]
t0 = time.perf_counter()
for _ in range(20):
    hit((0.0, 0.0, 0.0), 0.2, 0.3, far)
check("3000 remembered points far away cost under 5 ms a tick", (time.perf_counter() - t0) / 20 < 0.005, (time.perf_counter() - t0) / 20)

# ---- the recorded runs: the latest memory the run itself recorded at or before each tick ------------------------------------------


def replay(run):
    worlds = run["worlds"]
    wt = [w["t"] for w in worlds]
    out = []
    for tk in run["ticks"]:
        i = bisect.bisect_right(wt, tk["t"]) - 1
        pts = [tuple(q) for q in worlds[max(i, 0)]["blocked"]]
        out.append((tk, pts, hit(tuple(tk["pose"]), tk["vx"], tk["vyaw"], pts)))
    return out


for name, minimum in (("ch24-s3", 2.0), ("ch24-s4", 2.0)):
    run = FX[name]
    rows = replay(run)
    flagged = [(tk["lead_s"], h) for tk, pts, h in rows if h is not None]
    first = flagged[0] if flagged else None
    check(f"{name}: the guard flags before the touch, at least {minimum} s ahead (the analysis: 2.1 s in ch24-s3, 2.5 s in ch24-s4)",
          first is not None and first[0] >= minimum, first and (first[0], first[1]["point"], round(first[1]["now_m"], 3), round(first[1]["swept_m"], 3)))
    early = [tk for tk, pts, h in rows if h is not None and tk["lead_s"] > 3.0]
    check(f"{name}: and not in the first 0.3 s of the window, 3.0 s ahead and more", not early, early[:1])
    check(f"{name}: every flag is a walking or arcing command (vx above 0.05)", all(tk["vx"] > 0.05 for tk, pts, h in rows if h is not None))
    print(f"     {name}: {len(flagged)} of {len(rows)} ticks flagged, the first {first[0] if first else None} s before the touch")

# a recorded pose a hand from a post, three ways: the post is the one the run's memory had (ch24-s3, the tick 0.2 s before the touch)
run = FX["ch24-s3"]
tk = min(run["ticks"], key=lambda t: abs(t["lead_s"] - 0.2))
mem = [tuple(q) for q in run["worlds"][-1]["blocked"]]
pose = tuple(tk["pose"])
near = min(mem, key=lambda q: math.dist(q, pose[:2]))
d0 = math.dist(near, pose[:2])
check("ch24-s3, 0.2 s before the touch: the trunk is already inside the reach of its nearest remembered point",
      d0 < REACH, round(d0, 3))
h = hit(pose, tk["vx"], tk["vyaw"], mem)
check("... the recorded command (an arc into the posts) is flagged: the sweep gets nearer than the trunk is, and inside the reach",
      h is not None and h["swept_m"] < REACH and h["swept_m"] < h["now_m"] - 0.001, h)
h = hit(pose, 0.0, tk["vyaw"], mem)
check("... the same pose pivoting (vx 0, the recorded vyaw): not flagged, the disc stays where it is", h is None, h)
bearing = math.atan2(near[1] - pose[1], near[0] - pose[0])
check("... walking straight at that point: flagged", hit((pose[0], pose[1], bearing), 0.2, 0.0, [near]) is not None)
check("... walking straight away from it, already inside the reach: not flagged (a duck near a point may move away)",
      hit((pose[0], pose[1], bearing + math.pi), 0.2, 0.0, [near]) is None)
check("... and leaving it in an arc: not flagged", hit((pose[0], pose[1], bearing + math.pi), 0.2, 0.8, [near]) is None)

# ---- the navigator: the fix is named, off by default, the gate on walking ------------------------------------------------------------
check("sweep-guard is a named navigator fix, parsed with another", "sweep-guard" in NAV_FIXES and nav_fixes("stand-memory,sweep-guard") == frozenset({"stand-memory", "sweep-guard"}), NAV_FIXES)
check("the default is no fix", Navigator.nav_fixes == frozenset())


# ---- a navigator from the duck's real plugins, its sockets replaced (as test_anomaly and test_local_controller do) ------------------
class Rpc:
    def __init__(self, grid=None, on_move=None):
        self.calls, self.grid, self.status, self.on_move = [], grid, {"state": {}}, on_move

    def call(self, method, params=None):
        self.calls.append((method, params))
        if method == "robot.move" and self.on_move:
            self.on_move(params)
        if method == "map.grid":
            return dict(self.grid)
        if method == "map.status":
            return self.status
        return {}


NS = 1_000_000_000


def make_grid(width, height, res=0.05):
    return {"res_m": res, "origin": [0.0, 0.0], "width": width, "height": height, "cells": "." * (width * height)}


def navigator(fixes=(), pose=(1.0, 2.5, 0.0), cap=None, on_move=None, profile=REAL):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(on_move=on_move), Rpc(make_grid(100, 100))
    nav.configure(profile)
    nav.localisation.bind(nav.mapd)
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], [], [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = 600
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    nav.speed_cap = cap
    nav.nav_fixes = frozenset(fixes)
    return nav


def rows(nav):
    return [json.loads(line) for line in nav._log.getvalue().splitlines()]


def sent(nav):
    return [p for m, p in nav.robot.calls if m == "robot.move"]


AHEAD = (1.17, 2.5)      # 0.17 m ahead of the pose below, in the way of a straight walk

nav = navigator(("sweep-guard",))
nav.blocked.append(AHEAD)
check("sweep-guard on, a walk at 0.2 m/s at a remembered point 0.17 m ahead: the navigator says so", nav._sweep_hit(Twist(0.2, 0.0), (1.0, 2.5, 0.0)) is not None)
off_nav = navigator(())
off_nav.blocked.append(AHEAD)
check("... the same with the fix off: nothing", off_nav._sweep_hit(Twist(0.2, 0.0), (1.0, 2.5, 0.0)) is None)
check("... a pivot as the walker is sent it in the simulator (vx -0.06): not walking, never flagged", nav._sweep_hit(Twist(-0.06, 1.2), (1.0, 2.5, 0.0)) is None)
check("... a standing command: never flagged", nav._sweep_hit(Twist(), (1.0, 2.5, 0.0)) is None)
capped = navigator(("sweep-guard",), cap=0.04)
capped.blocked.append(AHEAD)
check("... the speed cap is part of the command: capped under walking pace (0.05), the duck is not walking", capped._sweep_hit(Twist(0.3, 0.0), (1.0, 2.5, 0.0)) is None)
objs = navigator(("sweep-guard",))
check("... points the planner takes from objects (handed in, not the depth memory) count too", objs._sweep_hit(Twist(0.2, 0.0), (1.0, 2.5, 0.0), [AHEAD]) is not None)

# ---- through go_to: the leg plans and walks; a point lands in the memory ahead without a replan (a belief that moved, a late
# sighting); the next tick, before the command is sent, the guard stops the duck, says why, looks again (survey) and plans again ---------------------------
def run_leg(fixes):
    planted, box = [], []

    def on_move(params):
        if params and params.get("vx", 0) > 0.05 and not planted:
            planted.append(True)
            box[0].blocked.append(AHEAD)

    nav = navigator(fixes, on_move=on_move)
    box.append(nav)
    surveys = []
    nav.survey = lambda: surveys.append(len(sent(nav))) or True
    nav.go_to((4.0, 2.5), 1.2)
    return nav, surveys


off, off_surveys = run_leg(())
on, on_surveys = run_leg(("sweep-guard",))
off_ev = [r.get("event") for r in rows(off)]
on_rows = rows(on)
on_ev = [r.get("event") for r in on_rows]
check("off: the walk goes on past the planted point, no guard event, no look", "sweep_guard" not in off_ev and not off_surveys and any(c["vx"] > 0.05 for c in sent(off)[2:]),
      (collections.Counter(off_ev), [c["vx"] for c in sent(off)][:6]))
g = [r for r in on_rows if r.get("event") == "sweep_guard"]
check("on: a sweep_guard event is recorded", len(g) >= 1, collections.Counter(on_ev))
if g:
    e = g[0]
    first_walk = next(i for i, c in enumerate(sent(on)) if c["vx"] > 0.05)
    check("on: it names the point, the distances, the command, the reach and the horizon",
          e["point"] == list(AHEAD) and abs(e["now_m"] - 0.17) < 0.01 and e["swept_m"] < REACH and e["swept_m"] < e["now_m"]
          and e["vx"] > 0.05 and "vyaw" in e and e["reach_m"] == REACH and e["horizon_s"] == SWEEP_HORIZON_S and e["decision"]["rule"] == "sweep_guard", e)
    check("on: the command sent at that tick is a stop (zero), the one before it the walk that planted the point",
          sent(on)[first_walk + 1]["vx"] == 0.0 and sent(on)[first_walk + 1]["vyaw"] == 0.0, [(c["vx"], c["vyaw"]) for c in sent(on)][first_walk:first_walk + 3])
    check("on: as the reflex stop does, the duck looks again (survey) and the leg is planned again",
          len(on_surveys) == len(g) and on_ev.count("plan") >= 2 and on_ev.index("plan") < on_ev.index("sweep_guard")
          < len(on_ev) - 1 - on_ev[::-1].index("plan"), (on_surveys, collections.Counter(on_ev)))
    check("on: ... a full plan, not the followed path kept (that walked the same line and was stopped again: 429 times in 1.2 s)",
          len(g) <= 3 and on_ev.count("plan_kept") == 0, (len(g), collections.Counter(on_ev)))
    check("on: after the stop the duck turns to the new path: no straight walk at the planted point in the next commands",
          all(not (c["vx"] > 0.05 and abs(c["vyaw"]) < 1e-9) for c in sent(on)[first_walk + 2:first_walk + 4]), [(c["vx"], c["vyaw"]) for c in sent(on)][first_walk:first_walk + 6])

# ---- a profile with no reach: the fix refuses the leg rather than run with no disc ---------------------------------------------------
raw = copy.deepcopy(REAL.data)
del raw["footprint"]["reach_m"]
noreach = navigator(("sweep-guard",), profile=Profile(validate_profile(raw)))
out = noreach.go_to((4.0, 2.5), 0.5)
check("a profile without footprint.reach_m: --nav-fix sweep-guard refuses the goal, saying why (the fix is not silently off)",
      out.get("status") == "refused" and "reach_m" in out.get("why", ""), out)
plain = navigator((), profile=Profile(validate_profile(raw)))
check("... and with the fix off the same profile walks the goal as before", plain.go_to((4.0, 2.5), 0.5).get("status") != "refused")

print("SWEEP-GUARD", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
