"""STABILIZE-AB leftover: the refused runs' reasons against the room (scene.xml) and the truth.
no room to turn (X m to an obstacle): X is the navigator's map distance from its believed pose; compared with the true distance from the
true trunk centre, and from the believed pose, to the nearest box outline.
no path on the map: whether the true room has a free way from the true pose to the goal for the footprint (0.083 m) and for wider discs."""
import bisect
import json
import math
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent))
from common import DEFAULT_DATA, DEFAULT_RAW, PathField, discover, nearest_obstacle, obstacles, profile  # noqa: E402

prof = profile()
turn, nopath, skipped = [], [], Counter()
for run in discover(DEFAULT_RAW, DEFAULT_DATA):
    if run.result.get("status") != "refused":
        continue
    if not (run.dir / "scene.xml").exists() or not run.boxes:
        skipped["no scene.xml"] += 1
        continue
    row = None
    for line in open(run.dir / "ticks.jsonl"):
        r = json.loads(line)
        if r.get("event") == "refused":
            row = r
    if row is None or "wall_ns" not in row:
        skipped["no refused row with a wall time"] += 1
        continue
    tr = run.truth
    tw = [x["wall"] for x in tr]
    k = min(range(max(0, bisect.bisect_left(tw, row["wall_ns"]) - 1), min(len(tr), bisect.bisect_left(tw, row["wall_ns"]) + 1)),
            key=lambda j: abs(tw[j] - row["wall_ns"]))
    tx, ty = tr[k]["x"], tr[k]["y"]
    obs = obstacles(run.boxes)
    why = run.result.get("why") or ""
    if why.startswith("no room to turn"):
        stated = row.get("room_m")
        true_d, name = nearest_obstacle(tx, ty, obs)
        # the believed pose is in the map frame; the record's epoch puts it in the world
        turn.append((run.rel, stated, round(true_d, 3), name, round(abs(tw[k] - row["wall_ns"]) / 1e6, 1)))
    elif why.startswith("no path"):
        ways = {}
        for rad in (prof["radius_m"], 0.10, 0.12):
            pf = PathField(run.boxes, run.result["goal"], rad)
            ways[rad] = round(pf.left(tx, ty), 2)
        nopath.append((run.rel, ways))
    else:
        skipped[f"other reason: {why[:40]}"] += 1

print("skipped", dict(skipped))
print(f"no room to turn: {len(turn)} runs (run, stated room_m, true distance from the true trunk centre, nearest box, ms truth row to the row)")
diffs = sorted(round(s - t, 3) for _, s, t, _, _ in turn if isinstance(s, (int, float)))
print("  stated less true, m: n", len(diffs), "min", diffs[:3], "median", diffs[len(diffs) // 2] if diffs else None, "max", diffs[-3:])
print("  true distance under the footprint 0.083:", sum(t < 0.083 for _, _, t, _, _ in turn), "; stated over true + 0.05:",
      sum(1 for _, s, t, _, _ in turn if isinstance(s, (int, float)) and s > t + 0.05))
for x in sorted(turn, key=lambda x: -(x[1] - x[2]) if isinstance(x[1], (int, float)) else 0)[:5]:
    print("   ", x)
print(f"no path on the map: {len(nopath)} runs; a true way from the true pose for a disc of radius (m) -> path length (inf = none)")
c = Counter(tuple(math.isinf(v) for v in w.values()) for _, w in nopath)
print("  (none at 0.083, none at 0.10, none at 0.12):", dict(c))
for x in nopath[:6]:
    print("   ", x)
