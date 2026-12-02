"""The fallback ring (nav/run.py plan_narrowing, --nav-fix narrow): the planner's own ring first, a smaller one only when the
own has no way. The recorded ch24-s7 refusal (tests/fixtures/door_ch24_s7.json): the memory's points 2-6 cm inside the doorway
closed it at lethal 0.12 (docs/wip/LEARNING-ARC-PLAN.md, the ch24-s7 door; smaller margins pass the doors, touch in clutter)."""

import json
import sys
from pathlib import Path

from duck_lab.nav.grid import CostGrid
from duck_lab.nav.run import NARROW_LETHAL_M, plan_narrowing

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


f = json.load(open(Path(__file__).parent / "fixtures" / "door_ch24_s7.json"))
pts = [tuple(b) for b in f["blocked"]]
pose, goal = f["pose"][:2], f["goal"]


def door_at(lethal_m):
    """The grid as the navigator builds it: mapd's cells with the memory's exact points over them, covering pose and goal."""
    g = CostGrid.from_map_grid(f["grid"], explained_by=pts, lethal_m=lethal_m, inflate_m=0.28)
    return g.covering([pose, goal] + pts).with_points(pts)


path, grid, ring = plan_narrowing(door_at, pose, goal, (0.12,))
check("the door at today's ring alone: no way, as the run refused", path is None and ring == 0.12, ring)
path, grid, ring = plan_narrowing(door_at, pose, goal, (0.12, NARROW_LETHAL_M))
check("the door with the fallback ring: a way, at the fallback", path is not None and ring == NARROW_LETHAL_M, ring)
check("the grid returned is the one the way was planned on", grid.lethal_m == ring, grid.lethal_m)


def open_at(lethal_m):
    """One box's points 0.3 m beside a 1.5 m walk: room at either ring."""
    box = [(0.75 + 0.02 * i, 0.3) for i in range(-5, 6)]
    g = CostGrid.from_map_grid({"res_m": 0.05, "origin": [-0.5, -0.5], "width": 50, "height": 30, "cells": "." * 1500},
                               lethal_m=lethal_m, inflate_m=0.28)
    return g.with_points(box)


path, grid, ring = plan_narrowing(open_at, (0.0, 0.0), (1.5, 0.0), (0.12, NARROW_LETHAL_M))
check("room at today's ring: today's ring is kept, the fallback not used", path is not None and ring == 0.12, ring)
check("the fallback ring is smaller than today's and larger than the footprint 0.083", 0.083 < NARROW_LETHAL_M < 0.12)

print("NARROW", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
