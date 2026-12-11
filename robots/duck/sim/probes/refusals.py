"""Where do goal legs end "no room to turn", and what would have freed them? Desk only, from recorded challenge runs
(docs/wip/LEARNING-ARC-FINDINGS.md, the sideways track's S4 input).

    uv run python robots/duck/sim/probes/refusals.py <runs root> [<runs root> ...]

For each run whose result says "no room to turn": the seed's scene rebuilt (challenges.build, as the run met it), the refusal's
tick paired with the truth sample nearest it by wall clock, and from the truth: the trunk centre's distance to the nearest
obstacle surface and its bearing from the heading (+ left), and the same distance after a sidestep of 5 and 10 cm to either
side and a creep of 10 cm ahead. Beside it, what the navigator had: the map's room, the depth sensor's nearest, the tight
pivots before the refusal (count, the last one's age and distance; the profile allows one per spot, locomotion.pivot.tight_spot_m).
A room is "turnable" at or over locomotion.pivot.tight_m.
"""
import json
import math
import sys
from pathlib import Path

from outpost_runner import robots
from outpost_runner.challenges import build
from outpost_runner.evaluator import Evaluator

robots.select("duck")
TIGHT_M = 0.15


def closest(p, g):
    dx, dy = p[0] - g["pos"][0], p[1] - g["pos"][1]
    if g["type"] == "box":
        c, s = math.cos(-g["yaw"]), math.sin(-g["yaw"])
        lx, ly = c * dx - s * dy, s * dx + c * dy
        qx, qy = max(-g["size"][0], min(lx, g["size"][0])), max(-g["size"][1], min(ly, g["size"][1]))
        c, s = math.cos(g["yaw"]), math.sin(g["yaw"])
        q = (g["pos"][0] + c * qx - s * qy, g["pos"][1] + s * qx + c * qy)
    else:
        d = math.hypot(dx, dy) or 1e-9
        q = (g["pos"][0] + dx / d * g["size"][0], g["pos"][1] + dy / d * g["size"][0])
    return math.dist(p, q), q


def room(p, obs):
    return min((closest(p, g)[0], g["name"]) for g in obs)


def truth_at(path, wall_ns):
    best = None
    for line in path.open():
        r = json.loads(line)
        if best is None or abs(r["wall_ns"] - wall_ns) < abs(best["wall_ns"] - wall_ns):
            best = r
    w, x, y, z = best["quat"]
    return best["pose"][0], best["pose"][1], math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)), (best["wall_ns"] - wall_ns) / 1e6


rows = []
for root in sys.argv[1:]:
    for res in sorted(Path(root).rglob("result.json")):
        r = json.loads(res.read_text())
        if not (r.get("why") or "").startswith("no room to turn"):
            continue
        ticks = [json.loads(line) for line in (res.parent / "ticks.jsonl").open()]
        ref = [t for t in ticks if t.get("event") == "refused"][-1]
        tight = [t for t in ticks if t.get("event") == "tight_pivot"]
        scene = build(r["challenge"], r["seed"])
        obs = Evaluator(scene).obs
        x, y, yaw, dt_ms = truth_at(res.parent / "truth.jsonl", ref["wall_ns"])
        d0, name = room((x, y), obs)
        _, q = closest((x, y), [g for g in obs if g["name"] == name][0])
        bearing = math.degrees(math.atan2(math.sin(math.atan2(q[1] - y, q[0] - x) - yaw), math.cos(math.atan2(q[1] - y, q[0] - x) - yaw)))
        lx, ly = -math.sin(yaw), math.cos(yaw)
        side = {f"{s:+.2f}": room((x + s * lx, y + s * ly), obs)[0] for s in (0.05, -0.05, 0.10, -0.10)}
        creep = room((x + 0.10 * math.cos(yaw), y + 0.10 * math.sin(yaw)), obs)[0]
        last = tight[-1] if tight else None
        rows.append({
            "run": str(res.parent.relative_to(root)), "root": root, "t": ref["t"],
            "map_room": ref["room_m"], "sensor_mm": ref["nearest_mm"], "truth_room": round(d0, 3), "nearest": name,
            "bearing_deg": round(bearing), "side": {k: round(v, 3) for k, v in side.items()}, "creep": round(creep, 3),
            "tight_n": len(tight), "tight_age_s": round(ref["t"] - last["t"], 1) if last else None,
            "tight_dist_m": round(math.dist(last["pose"][:2], ref["pose"][:2]), 3) if last else None,
            "truth_dt_ms": round(dt_ms),
        })

for row in rows:
    s = row["side"]
    best = max(s, key=s.get)
    print(f"{row['root'].split('/')[-3] if 'r5b' in row['root'] else 'rules'} {row['run'].split('/run-')[0]:<16} t {row['t']:6.1f}  "
          f"map {row['map_room']:.3f} truth {row['truth_room']:.3f} ({row['nearest']}, {row['bearing_deg']:+4d} deg)  sensor {row['sensor_mm']} mm  "
          f"side L5 {s['+0.05']:.3f} R5 {s['-0.05']:.3f} L10 {s['+0.10']:.3f} R10 {s['-0.10']:.3f} (best {best})  creep {row['creep']:.3f}  "
          f"tight {row['tight_n']} last {row['tight_age_s']} s {row['tight_dist_m']} m  dt {row['truth_dt_ms']} ms")

n = len(rows)
print(f"\nrefusals: {n}")
print(f"truth room >= {TIGHT_M}: {sum(r['truth_room'] >= TIGHT_M for r in rows)}; map room >= {TIGHT_M}: {sum(r['map_room'] >= TIGHT_M for r in rows)}")
print(f"a tight pivot within 0.10 m before it: {sum(1 for r in rows if r['tight_dist_m'] is not None and r['tight_dist_m'] <= 0.10)}")
for k in ("+0.05", "-0.05", "+0.10", "-0.10"):
    print(f"sidestep {k} m gives truth room >= {TIGHT_M}: {sum(r['side'][k] >= TIGHT_M for r in rows)}")
print(f"best side, 10 cm, >= {TIGHT_M}: {sum(max(r['side']['+0.10'], r['side']['-0.10']) >= TIGHT_M for r in rows)}; "
      f"5 cm: {sum(max(r['side']['+0.05'], r['side']['-0.05']) >= TIGHT_M for r in rows)}; creep 10 cm: {sum(r['creep'] >= TIGHT_M for r in rows)}")
print(f"truth room grows with the best 10 cm sidestep: {sum(max(r['side']['+0.10'], r['side']['-0.10']) > r['truth_room'] for r in rows)}")
