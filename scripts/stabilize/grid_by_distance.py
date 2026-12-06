"""Is mapd's grid off by a scale or by an offset? (map_scale.py's stretch about the map's origin cannot tell them apart: a wall drawn a
cell's fraction behind its face reads as a few % of scale near the origin.) For each run with scene.xml: every '#' cell of the last
map before the end (or the refusal), in the world by the record's epoch, and its signed distance to the nearest real box face
(positive: short of the face as seen from the map's origin, the side a scale below 1 would move it to; negative: past it), binned by the
cell's distance from the map's origin; the side is the one a 2 % move along the line from the origin brings nearer the face. An offset is the same
at every distance; a scale grows with it (s - 1 times the distance). `--memory`: the depth memory's points instead.
Usage: nice apps/observatory/.venv/bin/python scripts/stabilize/grid_by_distance.py [--memory] [PREFIX ...]"""
import collections
import json
import math
import statistics
import sys

sys.path.insert(0, "/work/robotics-lab/main/scripts/stabilize")
from common import DEFAULT_DATA, DEFAULT_RAW, discover, nearest_obstacle, obstacles  # noqa: E402
from runfile import mcapio  # noqa: E402

MEMORY = "--memory" in sys.argv[1:]
ARGS = [a for a in sys.argv[1:] if a != "--memory"]


def compose(a, p):
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * p[0] - s * p[1], a[1] + s * p[0] + c * p[1])


bins = collections.defaultdict(list)
seen = collections.defaultdict(list)       # the same, signed from the duck's path: the nearest believed pose is the side it saw from
runs = 0
for run in [r for prefix in (ARGS or [None]) for r in discover(DEFAULT_RAW, DEFAULT_DATA, prefix)]:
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
    recs = list(mcapio.read(run.record_dir))
    ep = next((p["map_to_world"] for t, k, p in recs if k == "epoch"), None)
    path = [tuple(p["belief"][:2]) for t, k, p in recs if k == "tick" and p.get("belief")][::5]
    if ep is None or not path:
        continue
    g = worlds[-1]["grid"]
    res, (ox, oy), gw = g["res_m"], g["origin"], g["width"]
    pts = [(ox + (i % gw + 0.5) * res, oy + (i // gw + 0.5) * res) for i, c in enumerate(g["cells"]) if c == "#"]
    if MEMORY:
        pts = [tuple(p[:2]) for p in worlds[-1].get("blocked") or []]
    runs += 1
    for x, y in pts:
        d = abs(nearest_obstacle(*compose(ep, (x, y)), obs)[0])
        out = abs(nearest_obstacle(*compose(ep, (x * 1.02, y * 1.02)), obs)[0])
        inn = abs(nearest_obstacle(*compose(ep, (x * 0.98, y * 0.98)), obs)[0])
        ax, ay = min(path, key=lambda o: math.dist(o, (x, y)))
        r = math.dist((ax, ay), (x, y)) or 1e-9
        away = abs(nearest_obstacle(*compose(ep, (x + 0.02 * (x - ax) / r, y + 0.02 * (y - ay) / r)), obs)[0])
        by_path = d if away < d else -d
        d = d if out < inn else -d
        if abs(d) <= 0.15:
            bins[min(int(math.hypot(x, y) / 0.5) * 0.5, 3.0)].append(d)
            seen[min(int(math.hypot(x, y) / 0.5) * 0.5, 3.0)].append(by_path)

print(f"{'memory points' if MEMORY else 'grid cells'}, {runs} runs | distance from the origin (m) | n | median distance, cm (+ short of the face from the origin, - past it)")
for b in sorted(bins):
    if len(bins[b]) >= 30:
        q = statistics.quantiles(bins[b], n=4)
        print(f"{b:.1f}-{b + 0.5:.1f} | {len(bins[b]):6} | {statistics.median(bins[b]) * 100:+.2f} (quartiles {q[0] * 100:+.1f}, {q[2] * 100:+.1f})")
print("the same, signed from the duck's path (+ short of the face as seen from the nearest believed pose, - past it)")
for b in sorted(seen):
    if len(seen[b]) >= 30:
        q = statistics.quantiles(seen[b], n=4)
        print(f"{b:.1f}-{b + 0.5:.1f} | {len(seen[b]):6} | {statistics.median(seen[b]) * 100:+.2f} (quartiles {q[0] * 100:+.1f}, {q[2] * 100:+.1f})")
