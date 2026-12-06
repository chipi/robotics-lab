"""Is mapd's grid metred right? For each run with scene.xml and a logged map: every '#' cell of its last map before the end (or the
refusal), put into the world (the record's epoch) after scaling the map about its origin (the first stop) by s, and its distance to the
nearest real box face. The s with the smallest median distance says how far the map's metres are off; s = 1 is the map as the navigator had it.
`--memory`: the same for the depth memory's points (the world row's `blocked`, in the same frame) instead of the grid's cells.
Usage: nice apps/observatory/.venv/bin/python scripts/stabilize/map_scale.py [--memory] [PREFIX]"""
import json
import math
import statistics
import sys

sys.path.insert(0, "/work/robotics-lab/main/scripts/stabilize")
from common import DEFAULT_DATA, DEFAULT_RAW, discover, nearest_obstacle, obstacles  # noqa: E402
from runfile import mcapio  # noqa: E402

MEMORY = "--memory" in sys.argv[1:]
ARGS = [a for a in sys.argv[1:] if a != "--memory"]
ONLY = ARGS[0] if ARGS else None
SCALES = [round(0.90 + 0.005 * i, 3) for i in range(41)]


def compose(a, p):
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * p[0] - s * p[1], a[1] + s * p[0] + c * p[1])


best_all = []
for run in discover(DEFAULT_RAW, DEFAULT_DATA, ONLY):
    if not (run.dir / "scene.xml").exists() or not (run.record_dir / "run.mcap").exists():
        continue
    rows = [json.loads(x) for x in open(run.dir / "ticks.jsonl")]
    ref = next((r for r in rows if r.get("event") == "refused"), None)
    worlds = [r for r in rows if r.get("event") == "world" and isinstance(r.get("grid"), dict) and "cells" in r["grid"]
              and (ref is None or r["t"] <= ref["t"])]
    if not worlds:
        continue
    try:
        obs = obstacles(run.boxes)
    except Exception:
        continue
    ep = next((p["map_to_world"] for t, k, p in mcapio.read(run.record_dir) if k == "epoch"), None)
    if ep is None:
        continue
    g = worlds[-1]["grid"]
    res, (ox, oy), gw = g["res_m"], g["origin"], g["width"]
    cells = [(ox + (i % gw + 0.5) * res, oy + (i // gw + 0.5) * res) for i, c in enumerate(g["cells"]) if c == "#"]
    if MEMORY:
        cells = [tuple(p[:2]) for p in worlds[-1].get("blocked") or []]
    if len(cells) < 20:
        continue
    med = {}
    for s in SCALES:
        med[s] = statistics.median(abs(nearest_obstacle(*compose(ep, (x * s, y * s)), obs)[0]) for x, y in cells)
    best = min(med, key=med.get)
    best_all.append(best)
    print(f"{run.result.get('challenge'):>3} {'REFUSED ' if ref else ''}{len(cells)} cells: median off {med[1.0] * 100:.1f} cm as had,"
          f" {med[best] * 100:.1f} cm at s {best} | rtf {(run.result.get('clock') or {}).get('rtf')} | {run.rel}")
if best_all:
    print(f"RUNS {len(best_all)}; best s: median {statistics.median(best_all)}, range {min(best_all)} .. {max(best_all)}")
