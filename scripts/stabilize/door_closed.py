"""Challenge 24 (RFC-0035 section 11): what closes the door on the map? For each run and each map it logged (world rows; the refused
row's own map since 03ceca7), the planner's grid as the navigator builds it (CostGrid.from_map_grid with the depth memory over it,
the goal's 0.12 m ring), and whether any cell within DOOR_R of the doorway's centre is below lethal (the door open) or none is
(closed). Three ways: as the planner had it, without the memory's points, and without the grid's wall cells. Printed when the
answer changes, with the time and the duck's distance to the doorway.
Usage: nice robots/duck/.venv/bin/python scripts/stabilize/door_closed.py GLOB (result.json files under the runs root)"""
import json
import math
import sys
from pathlib import Path

from duck_lab.nav.grid import LETHAL_COST, CostGrid

R6 = Path("/work/microduck-nav-runs/r6")
FP = json.loads(Path("/work/robotics-lab/main/robots/duck/profile.json").read_text())["footprint"]
DOOR_R = 0.06       # the centre of a 0.27 to 0.32 m gap: a centre that may pass lies within a few cm of it


def open_at(grid, blocked, centre, walls=True, memory=True):
    g = dict(grid)
    if not walls:
        g["cells"] = g["cells"].replace("#", ".")
    pts = blocked if memory else []
    cg = CostGrid.from_map_grid(g, explained_by=pts, lethal_m=FP["lethal_m"], inflate_m=FP["inflate_m"])
    cg = cg.covering([centre] + pts).with_points(pts)
    cx, cy = centre
    steps = [i * 0.01 for i in range(-int(DOOR_R * 100), int(DOOR_R * 100) + 1)]
    return any(cg.at(*cg.cell(cx + u, cy + v)) < LETHAL_COST for u in steps for v in steps if math.hypot(u, v) <= DOOR_R)


for res in sorted(R6.glob(sys.argv[1])):
    r = json.loads(res.read_text())
    n = r["notes"]
    centre = (n["door_x_m"], n["door_y_m"])
    rows = [json.loads(x) for x in open(res.parent / "ticks.jsonl")]
    poses = [(x["t"], x["pose"]) for x in rows if x.get("event") in ("plan", "plan_kept", "replan_new_obstacle") and x.get("pose")]
    print(f"{res.parent.relative_to(R6)} | gap {n['gap_m']} | {r['status']}")
    last = None
    for w in rows:
        if w.get("event") not in ("world", "refused") or not isinstance(w.get("grid"), dict) or "cells" not in w["grid"]:
            continue
        blocked = [tuple(p[:2]) for p in w.get("blocked") or []] + [tuple(p[:2]) for p in w.get("objects") or []]
        state = tuple(open_at(w["grid"], blocked, centre, **kw) for kw in ({}, {"memory": False}, {"walls": False}))
        if state != last:
            pose = min(poses, key=lambda p: abs(p[0] - w["t"]))[1] if poses else None
            far = f"{math.dist(pose[:2], centre):.2f} m from the door" if pose else ""
            print(f"  t {w['t']:5.1f} {w['event']:7} | as had: {'open' if state[0] else 'CLOSED'} | grid only: "
                  f"{'open' if state[1] else 'CLOSED'} | memory only: {'open' if state[2] else 'CLOSED'} | {far}")
            last = state
