"""Odometry and mapd against the true trunk, from runs already made (no simulator). Per run with a timed truth.jsonl:
- odometry: robotd's raw odometry (ticks' `odom_raw`, before any scale) against the truth, as path length summed over 1 s steps while
  walking, truth / odometry (sim.json's odom_scale is this ratio, 0.911 at 0.3 m/s);
- mapd: at each stop (no command for 1.5 s), the believed pose, which a fix puts on mapd's pose times odom_scale, against the truth, as
  distance from the run's start; mapd's own metres are the belief's divided by odom_scale. truth / mapd near 1 means mapd's metres are
  true; near the odometry's ratio means mapd kept the odometry's error.
Usage: nice apps/observatory/.venv/bin/python scripts/stabilize/odom_vs_mapd.py [PREFIX]"""
import bisect
import json
import math
import statistics
import sys

from common import DEFAULT_DATA, DEFAULT_RAW, discover

STEP_NS = 1_000_000_000
STILL_S = 1.5
FAR_M = 1.0


def truth_at(tw, rows, wall):
    k = min(bisect.bisect_left(tw, wall), len(tw) - 1)
    if k and abs(tw[k - 1] - wall) < abs(tw[k] - wall):
        k -= 1
    return (rows[k]["x"], rows[k]["y"]) if abs(tw[k] - wall) < 60_000_000 else None


odo_all, mapd_all, bo_all = [], [], []
for run in discover(DEFAULT_RAW, DEFAULT_DATA, sys.argv[1] if len(sys.argv) > 1 else None):
    if not run.truth or "wall" not in run.truth[0]:
        continue
    cal = None
    ticks = []
    for line in open(run.dir / "ticks.jsonl"):
        r = json.loads(line)
        if r.get("event") == "calibration":
            cal = r.get("odom_scale")
        elif "event" not in r and r.get("odom_raw") and r.get("pose"):
            ticks.append(r)
    if not cal or len(ticks) < 50:
        continue
    tw = [x["wall"] for x in run.truth]
    odo = tru = 0.0
    last = None
    for r in ticks:
        if last is None or r["wall_ns"] - last["wall_ns"] >= STEP_NS:
            if last is not None and (r["requested"]["vx"] or last["requested"]["vx"]):
                a, b = truth_at(tw, run.truth, last["wall_ns"]), truth_at(tw, run.truth, r["wall_ns"])
                if a and b:
                    odo += math.dist(r["odom_raw"][:2], last["odom_raw"][:2])
                    tru += math.dist(a, b)
            last = r
    t0 = truth_at(tw, run.truth, ticks[0]["wall_ns"])
    b0 = ticks[0]["pose"][:2]
    ratios, bo = [], []
    o0 = ticks[0]["odom_raw"][:2]
    still_since = None
    for r in ticks:
        moving = r["requested"]["vx"] or r["requested"]["vyaw"]
        still_since = None if moving else (still_since if still_since is not None else r["t"])
        if still_since is not None and r["t"] - still_since >= STILL_S:
            tp = truth_at(tw, run.truth, r["wall_ns"])
            if tp and t0 and math.dist(tp, t0) >= FAR_M:
                ratios.append(math.dist(tp, t0) / (math.dist(r["pose"][:2], b0) / cal))
                bo.append(math.dist(r["pose"][:2], b0) / math.dist(r["odom_raw"][:2], o0))
                still_since = math.inf      # one sample per stop
    if tru < 1.0 or not ratios:
        continue
    o, m = tru / odo, statistics.median(ratios)
    odo_all.append(o)
    bo_all.append(statistics.median(bo))
    mapd_all.append(m)
    print(f"truth/odometry {o:.3f} over {tru:.1f} m | truth/mapd {m:.3f} at {len(ratios)} stops past {FAR_M} m | {run.rel}")
print(f"RUNS {len(odo_all)}: truth/odometry median {statistics.median(odo_all):.3f} (quartiles {statistics.quantiles(odo_all, n=4)[0]:.3f},"
      f" {statistics.quantiles(odo_all, n=4)[2]:.3f}); truth/mapd median {statistics.median(mapd_all):.3f} (quartiles"
      f" {statistics.quantiles(mapd_all, n=4)[0]:.3f}, {statistics.quantiles(mapd_all, n=4)[2]:.3f}); belief/odometry at stops median"
      f" {statistics.median(bo_all):.4f} (range {min(bo_all):.4f} .. {max(bo_all):.4f})")
