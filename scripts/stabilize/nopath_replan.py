"""Item 3 (docs/wip/STABILIZE-AB.md, why the map had no path): at each 'no path on the map' refusal, rebuild the navigator's plan grid
from its last logged map (ticks.jsonl `world`: mapd's grid; the refused row's `blocked`, the depth memory) with its own CostGrid and
plan(), and say whether it refuses too ("as logged: none"), then with parts changed: no wall cells, no memory, the narrow fix's 0.10 m
ring, the grid stretched about the map's origin.
Usage: nice robots/duck/.venv/bin/python scripts/stabilize/nopath_replan.py [GLOB of result.json under the runs root]"""
import json
import math
import sys
from pathlib import Path

from duck_lab.nav.grid import LETHAL_COST, CostGrid, plan

FP = json.loads(Path("/work/robotics-lab/main/robots/duck/profile.json").read_text())["footprint"]
R6 = Path("/work/microduck-nav-runs/r6")


def build(grid, blocked, ring, pose, goal, walls=True, memory=True, s=1.0):
    g = dict(grid)
    g["res_m"], g["origin"] = g["res_m"] * s, [v * s for v in g["origin"]]
    if not walls:
        g["cells"] = g["cells"].replace("#", ".")
    cg = CostGrid.from_map_grid(g, explained_by=blocked if memory else [], lethal_m=ring, inflate_m=FP["inflate_m"])
    pts = blocked if memory else []
    return cg.covering([pose[:2], goal] + pts).with_points(pts)


def lethal_at(cg, xy):
    return cg.at(*cg.cell(*xy)) >= LETHAL_COST


for res in sorted(R6.glob(sys.argv[1] if len(sys.argv) > 1 else "**/result.json")):
    r = json.loads(res.read_text())
    if not (r.get("why") or "").startswith("no path"):
        continue
    rows = [json.loads(x) for x in open(res.parent / "ticks.jsonl")]
    ref = next(x for x in rows if x.get("event") == "refused")
    worlds = [x for x in rows if x.get("event") == "world" and isinstance(x.get("grid"), dict) and "cells" in x["grid"] and x["t"] <= ref["t"]]
    if not worlds:
        continue
    w = worlds[-1]
    moved = (w.get("frames") or {}).get("belief_from_mapd")
    pose, goal = ref["pose"], ref["goal"]
    blocked = [tuple(p[:2]) for p in (ref.get("blocked") or w.get("blocked") or [])]
    nref, nw = len(ref.get("blocked") or []), len(w.get("blocked") or [])
    out = {}
    for name, kw in (("as logged", {}), ("no wall cells", {"walls": False}), ("no memory", {"memory": False}),
                     ("ring 0.10", {"ring": FP["narrow_lethal_m"]}), ("grid x0.94", {"s": 0.94}), ("grid x0.97", {"s": 0.97}),
                     ("grid x1.02", {"s": 1.02}), ("grid x1.04", {"s": 1.04}), ("grid x1.06", {"s": 1.06}),
                     ):
        cg = build(w["grid"], blocked, kw.get("ring", FP["lethal_m"]), pose, goal, kw.get("walls", True), kw.get("memory", True), kw.get("s", 1.0))
        out[name] = "way" if plan(cg, tuple(pose[:2]), tuple(goal)) is not None else "none"
        if name == "as logged":
            ends = ("start lethal" if lethal_at(cg, pose[:2]) else "") + (" goal lethal" if lethal_at(cg, goal) else "")
    rel = str(res.parent.relative_to(R6))
    print(f"{r.get('notes', {}).get('gap_m')} | {' | '.join(f'{k}: {v}' for k, v in out.items())} | {ends.strip() or '-'}"
          f" | world {ref['t'] - w['t']:.1f} s before, {nref} refused-row pts, {nw} world pts, frame moved {moved} | {rel}")
