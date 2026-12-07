"""How often the timeline's stream lanes leave a real gap unmarked, over every run of an installation's data (read only).

The lane (web/shell/lanes.js): a stream's sample times; `regular` when the median absolute deviation of its steps from their median is under half
the median (the mean's, before 928a6d7: `--rule mean` measures that one), a text signal never; then a step over 2.5 times the median is hatched as a gap (the 6 px floor depends on the zoom and is left out here). A real gap here: a step over
2.5 times the stream's 10th-percentile step (its own fastest regular step), so a stream with gaps on most steps still has a cadence to measure against.
The tick streams as the presence route builds them (server.presence): belief, truth, tilt, the depth kinds, the raw frames, sightings, signals.

    cd apps/observatory && nice .venv/bin/python ../../scripts/stabilize/lane_gaps.py /work/microduck-nav-runs/r6/scratch/data/runs [--rule mean]
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from observatory import anomalies
from runfile import mcapio


def stats(ts):
    if len(ts) < 3:
        return 0.0, False
    d = sorted(b - a for a, b in zip(ts, ts[1:]))
    med = d[len(d) >> 1]
    ad = sorted(abs(x - med) for x in d)
    dev = ad[len(ad) >> 1] if RULE == "median" else sum(ad) / len(ad)
    return med, med > 0 and dev < 0.5 * med


def streams(run):
    d = run.data
    f = d.frames
    ts = f["t"]
    kind = lambda k: [t for t, x in zip(ts, f["depth"]) if x and any(p[3] == k for p in x)]  # noqa: E731
    out = {"belief.pose": list(ts), "truth.pose": [t for t, x in zip(ts, f["truth"]) if x], "sensors.tilt": [t for t, x in zip(ts, f["tilt"]) if x],
           "sensors.depth.floor": kind("f"), "sensors.depth.obstacle": kind("o"), "sensors.depth.overhead": kind("v"),
           "sensors.raw": [x["t"] for x in getattr(d, "raw", ()) or ()], "semantic.sighting": [x["t"] for x in (getattr(d, "sem", {}) or {}).get("sightings", ())]}
    sig = getattr(d, "sig", None) or {"t": [], "v": {}}
    for name, col in sig["v"].items():
        out[f"signals.{name}"] = [t for t, x in zip(sig["t"], col) if x is not None]
    return out


root = Path(sys.argv[1])
RULE = "mean" if sys.argv[2:4] == ["--rule", "mean"] else "median"
per = defaultdict(lambda: {"runs": 0, "with_gaps": 0, "gaps": 0, "hatched": 0, "missed_runs": 0, "irregular_with_gaps": 0, "median_is_gap": 0, "examples": []})
n = bad = 0
for mcap in sorted(root.glob("*/*/run-*/run.mcap")):
    try:
        run = anomalies.Run(mcapio.read(mcap.parent, keep_raw=True))
    except Exception as e:  # noqa: BLE001
        bad += 1
        print("unreadable", mcap.parent, type(e).__name__, e, file=sys.stderr)
        continue
    n += 1
    for sid, ts in streams(run).items():
        ts = sorted(ts)
        if len(ts) < 3:
            continue
        p = per[sid]
        p["runs"] += 1
        steps = [b - a for a, b in zip(ts, ts[1:])]
        p10 = sorted(steps)[len(steps) // 10]
        if p10 <= 0:
            continue
        real = [i for i, s in enumerate(steps) if s > 2.5 * p10]
        med, regular = stats(ts)
        if RULE == "median" and sid.startswith("signals.") and (getattr(run.data, "sig_kinds", {}) or {}).get(sid[len("signals."):]) == "text":
            regular = False
        hatched = [i for i, s in enumerate(steps) if regular and med and s > 2.5 * med]
        if not real:
            continue
        p["with_gaps"] += 1
        p["gaps"] += len(real)
        p["hatched"] += len(set(real) & set(hatched))
        missed = len(set(real) - set(hatched))
        if missed:
            p["missed_runs"] += 1
            if not regular:
                p["irregular_with_gaps"] += 1
            elif med > p10 and len(real) * 2 >= len(steps):
                p["median_is_gap"] += 1
            if len(p["examples"]) < 3:
                p["examples"].append({"run": str(mcap.parent.relative_to(root)), "samples": len(ts), "real_gaps": len(real), "hatched": len(set(real) & set(hatched)),
                                      "regular": regular, "median_s": round(med, 4), "p10_s": round(p10, 4), "longest_gap_s": round(max(steps), 3)})
print(json.dumps({"runs": n, "unreadable": bad, "streams": {k: v for k, v in sorted(per.items())}}, indent=1))
