"""STABILIZE-AB leftover: B2r on the runs with no alert_m (the evaluator then used the footprint radius). Two known clock and window
effects of those runs (STABILIZE-AB B1 and B3): the evaluator saw only its first `truth_samples` rows (rows after the verdict were
logged by code before 207dbe9), and a truth.jsonl without `t` puts the derived clock about 0.251 s off the evaluator's."""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent))
from common import DEFAULT_DATA, DEFAULT_RAW, discover, nearest_obstacle, obstacles, profile  # noqa: E402

R = profile()["radius_m"]
n, bad, shifts, notes = 0, [], Counter(), Counter()
for run in discover(DEFAULT_RAW, DEFAULT_DATA):
    res = run.result
    if res.get("alert_m") is not None or "proximity" not in res or not (run.dir / "scene.xml").exists():
        continue
    n += 1
    obs = obstacles(run.boxes)
    rows = run.truth[: res.get("truth_samples") or len(run.truth)]
    inside = [(x, *nearest_obstacle(x["x"], x["y"], obs)) for x in rows]
    inside = [(x, d, nm) for x, d, nm in inside if d < R]
    pr, ps = res["proximity"], res.get("proximity_samples")
    probs = []
    if ps != len(inside):
        probs.append(f"proximity_samples {ps}, {len(inside)} rows of the evaluator's window inside {R}")
    if inside and pr:
        dt = round(pr["t"] - inside[0][0]["t"], 3)
        shifts[dt if abs(dt) > 0.0025 else 0.0] += 1
        if pr["obstacle"] != inside[0][2]:
            probs.append(f"obstacle {pr['obstacle']} against {inside[0][2]}")
        if abs(pr["clearance_m"] - inside[0][1]) > 0.002:
            probs.append(f"clearance {pr['clearance_m']} against {inside[0][1]:.4f}")
        if abs(dt) > 0.0025 and not (run.truth_has_t is False and abs(dt - 0.251) < 0.006):
            probs.append(f"t {pr['t']} against {inside[0][0]['t']} ({dt:+.3f} s)")
    elif bool(inside) != bool(pr):
        probs.append(f"proximity {pr} with {len(inside)} rows inside")
    notes["truth has t" if run.truth_has_t else "truth without t"] += 1
    if probs:
        bad.append((run.rel, probs))
print("runs with no alert_m, a proximity figure and scene.xml:", n, dict(notes))
print("proximity t less the first row inside (s) -> runs:", dict(shifts))
print("runs with a difference left:", len(bad))
for b in bad[:12]:
    print("   ", b)
print("B2R-OLD", "PASS" if not bad else f"FAIL {len(bad)}")
sys.exit(1 if bad else 0)
