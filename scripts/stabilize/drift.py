"""How far the navigator's position estimate is from the truth over a run, from the records alone: every row of ticks.jsonl with a
`pose` (the belief, map frame) against the truth.jsonl row nearest in time, the map put in the world by the first such pair
(truth o belief^-1, as the record's epoch does), so a run starts at zero error. Per run: the error's median, 90th percentile
and largest, and the largest rise over any 20 s.

    python3 scripts/stabilize/drift.py RUN_GLOB_ROOT [...]     (each a folder holding <scene>/run-*/)
"""
import bisect
import json
import math
import statistics
import sys
from pathlib import Path

WINDOW_S = 20.0


def to_world(m2w, p):
    c, s = math.cos(m2w[2]), math.sin(m2w[2])
    return (m2w[0] + c * p[0] - s * p[1], m2w[1] + s * p[0] + c * p[1])


def m2w_of(truth, belief):
    th = truth[2] - belief[2]
    c, s = math.cos(th), math.sin(th)
    return (truth[0] - (c * belief[0] - s * belief[1]), truth[1] - (s * belief[0] + c * belief[1]), th)


print("run | status | rows | median cm | p90 cm | max cm (at t) | largest rise in 20 s, cm (from t to t)")
for root in sys.argv[1:]:
    for run in sorted(Path(root).glob("*/run-*")):
        res = json.loads((run / "result.json").read_text())
        truth = []
        with open(run / "truth.jsonl") as fh:
            for line in fh:
                r = json.loads(line)
                if r.get("pose") and r.get("t") is not None:
                    truth.append((r["t"], r["pose"]))
        tt = [t for t, _ in truth]
        err, m2w = [], None
        with open(run / "ticks.jsonl") as fh:
            for line in fh:
                if '"pose"' not in line:
                    continue
                r = json.loads(line)
                p, t = r.get("pose"), r.get("t")
                if not isinstance(p, list) or len(p) < 2 or t is None or not truth:
                    continue
                i = bisect.bisect_left(tt, t)
                j = min((k for k in (i - 1, i) if 0 <= k < len(tt)), key=lambda k: abs(tt[k] - t))
                if abs(tt[j] - t) > 0.1:
                    continue
                m2w = m2w or m2w_of(truth[j][1], p)
                err.append((t, math.dist(to_world(m2w, p), truth[j][1][:2])))
        if not err:
            print(f"{run} | {res.get('status')} | 0")
            continue
        err.sort()
        es = [e for _, e in err]
        tmax, emax = max(err, key=lambda x: x[1])
        rise = (0.0, None, None)
        lo = 0
        for hi in range(len(err)):
            while err[hi][0] - err[lo][0] > WINDOW_S:
                lo += 1
            k = min(range(lo, hi + 1), key=lambda k: err[k][1])
            if err[hi][1] - err[k][1] > rise[0]:
                rise = (err[hi][1] - err[k][1], err[k][0], err[hi][0])
        name = f"{run.parent.name}"
        print(f"{name} | {res.get('status')} | {len(es)} | {statistics.median(es) * 100:.1f} | "
              f"{sorted(es)[int(0.9 * (len(es) - 1))] * 100:.1f} | {emax * 100:.1f} ({tmax:.0f}) | "
              f"{rise[0] * 100:.1f} ({rise[1] or 0:.0f} to {rise[2] or 0:.0f})")
