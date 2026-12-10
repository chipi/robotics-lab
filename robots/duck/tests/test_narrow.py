"""A goal's lethal ring (nav/run.py goal_ring, goal_rings, plan_narrowing): a goal's own clearance (a mission's
conditions.clearance_m) in place of the profile's footprint.lethal_m, and with --nav-fix narrow the profile's
footprint.narrow_lethal_m only when the goal's ring has no way. The recorded ch24-s7 refusal (tests/fixtures/door_ch24_s7.json):
the memory's points 2-6 cm inside the doorway closed it at lethal 0.12 (docs/wip/LEARNING-ARC-FINDINGS.md, the ch24-s7 door; smaller
margins pass the doors, come close in clutter)."""

import json
import sys
from pathlib import Path

from navcore.grid import CostGrid
from duck_lab.nav.run import Navigator
from duck_lab.plugins.duck_walk import DuckWalk
from duck_lab.profile import load
from navcore.goals import goal_ring, goal_rings, plan_narrowing

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


fp = load().footprint
NARROW = fp.narrow_lethal_m
f = json.load(open(Path(__file__).parent / "fixtures" / "door_ch24_s7.json"))
pts = [tuple(b) for b in f["blocked"]]
pose, goal = f["pose"][:2], f["goal"]


def door_at(lethal_m):
    """The grid as the navigator builds it: mapd's cells with the memory's exact points over them, covering pose and goal."""
    g = CostGrid.from_map_grid(f["grid"], explained_by=pts, lethal_m=lethal_m, inflate_m=fp.inflate_m)
    return g.covering([pose, goal] + pts).with_points(pts)


path, grid, ring = plan_narrowing(door_at, pose, goal, goal_rings(fp, None, False))
check("the door at the profile's ring alone: no way, as the run refused", path is None and ring == fp.lethal_m, ring)
path, grid, ring = plan_narrowing(door_at, pose, goal, goal_rings(fp, None, True))
check("the door with the narrow fix: a way, at the profile's narrow ring", path is not None and ring == NARROW, ring)
check("the grid returned is the one the way was planned on", grid.lethal_m == ring, grid.lethal_m)
path, grid, ring = plan_narrowing(door_at, pose, goal, goal_rings(fp, 0.10, False))
check("the door with a goal's clearance 0.10: a way at the goal's ring, no fix needed", path is not None and ring == 0.10, ring)


def open_at(lethal_m):
    """One box's points 0.3 m beside a 1.5 m walk: room at either ring."""
    box = [(0.75 + 0.02 * i, 0.3) for i in range(-5, 6)]
    g = CostGrid.from_map_grid({"res_m": 0.05, "origin": [-0.5, -0.5], "width": 50, "height": 30, "cells": "." * 1500},
                               lethal_m=lethal_m, inflate_m=fp.inflate_m)
    return g.with_points(box)


path, grid, ring = plan_narrowing(open_at, (0.0, 0.0), (1.5, 0.0), goal_rings(fp, None, True))
check("room at the profile's ring: it is kept, the fallback not used", path is not None and ring == fp.lethal_m, ring)

check("the profile's narrow ring is above the footprint and below the lethal ring", fp.radius_m < NARROW < fp.lethal_m, NARROW)
check("no clearance of the goal's: the profile's ring", goal_ring(fp) == fp.lethal_m)
check("a goal's clearance is the goal's ring", goal_ring(fp, 0.10) == 0.10)
check("a goal's clearance: the narrow fallback is not tried", goal_rings(fp, 0.14, True) == (0.14,), goal_rings(fp, 0.14, True))
check("the narrow fix off: one ring", goal_rings(fp, None, False) == (fp.lethal_m,))
for bad in (fp.radius_m, 0.05, fp.inflate_m + 0.01):
    try:
        goal_ring(fp, bad)
        check(f"a clearance of {bad} is refused", False)
    except ValueError as e:
        check(f"a clearance of {bad} is refused (at or below the footprint, or above inflate_m)", True, e)

nav = Navigator.__new__(Navigator)       # go_to's own part only: the leg itself (_go_to) says which ring it planned with
nav._init_capture()
nav.fp, nav.recover_refusals, nav.abort, nav.sense, events = fp, False, False, {}, []
nav.locomotion = DuckWalk(load())      # go_to ends with the plugin's rest (RFC-0038 step 5c); no state stream: nothing to hold
nav.rest_limits = None      # not read: no state stream to hold
nav.record = lambda **e: events.append(e)
nav._go_to = lambda goal, timeout_s: {"status": "reached", "ring": nav.ring_m}
out = nav.go_to((1.0, 0.0), 10.0, clearance_m=0.10)
check("go_to with a clearance: the leg plans at it", out.get("ring") == 0.10, out)
check("after the goal: the profile's ring again", nav.ring_m == fp.lethal_m, nav.ring_m)
check("the goal records its ring and where it came from", events[-1].get("event") == "clearance" and events[-1].get("ring_m") == 0.10
      and events[-1].get("source") == "goal", events[-1])
out = nav.go_to((1.0, 0.0), 10.0)
check("go_to without one: the profile's ring", out.get("ring") == fp.lethal_m and events[-1].get("source") == "profile", out)
out = nav.go_to((1.0, 0.0), 10.0, clearance_m=0.05)
check("go_to with a clearance under the footprint: refused, the leg not walked", out.get("status") == "refused" and "ring" not in out,
      out)

print("NARROW", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
