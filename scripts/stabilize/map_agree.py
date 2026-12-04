"""Do mapd's grid and the depth memory agree, and at what scale of the grid? For each run's last map with memory points (the world row's
`blocked`): the share of memory points with a '#' cell within half a cell of them (grid.py's explained_by test, from the points'
side), with the grid as the navigator had it and stretched about the map's origin by s.
Usage: nice robots/duck/.venv/bin/python scripts/stabilize/map_agree.py [GLOB under the runs root]"""
import json
import statistics
import sys
from pathlib import Path

from duck_lab.nav.grid import _near_square

R6 = Path("/work/microduck-nav-runs/r6")
SCALES = (0.98, 1.0, 1.02, 1.04, 1.06, 1.08)
share = {s: [] for s in SCALES}
best = []
for tk in sorted(R6.glob(sys.argv[1] if len(sys.argv) > 1 else "**/ticks.jsonl")):
    w = None
    for line in open(tk):
        if '"event": "world"' in line:
            x = json.loads(line)
            if isinstance(x.get("grid"), dict) and "cells" in x["grid"] and len(x.get("blocked") or []) >= 20:
                w = x
    if w is None:
        continue
    g, pts = w["grid"], [p[:2] for p in w["blocked"]]
    row = {}
    for s in SCALES:
        res, (ox, oy), gw = g["res_m"] * s, (g["origin"][0] * s, g["origin"][1] * s), g["width"]
        walls = {(i % gw, i // gw) for i, c in enumerate(g["cells"]) if c == "#"}
        hit = 0
        for px, py in pts:
            cx, cy = int((px - ox) // res), int((py - oy) // res)
            if any((cx + dx, cy + dy) in walls and _near_square(px, py, ox + (cx + dx) * res, oy + (cy + dy) * res, res, res / 2)
                   for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                hit += 1
        row[s] = hit / len(pts)
        share[s].append(row[s])
    best.append(max(row, key=row.get))
print(f"runs {len(best)}")
for s in SCALES:
    print(f"grid x{s}: memory points on a wall cell, median share {statistics.median(share[s]):.2f}")
print(f"best s per run: median {statistics.median(best)}; counts {dict((s, best.count(s)) for s in SCALES)}")
