"""An A/B's outcome per side, from its result.json files (no simulator): runs, passes, 'no path on the map' refusals, touches, the
statuses, runs under the real-time floor; then per scene each side's passes over its runs, and the scenes where the sides differ.
OUT is an A/B's output (OUT/rep<k>/<side>/<scene>/run-*/result.json, as ab_regress.sh writes it).
Usage: python3 scripts/stabilize/ab_summary.py OUT"""
import collections
import json
import statistics
import sys
from pathlib import Path

RTF_LOW = 0.95
out = Path(sys.argv[1])
runs = collections.defaultdict(list)
for f in sorted(out.glob("rep*/*/*/run-*/result.json")):
    side = f.parents[2].name
    r = json.loads(f.read_text())
    runs[side].append(r)

sides = sorted(runs)
for side in sides:
    rs = runs[side]
    passed = sum(r.get("pass") is True for r in rs)
    nopath = sum((r.get("why") or "").startswith("no path") for r in rs)
    touched = sum(((r.get("contact") or {}).get("contact_samples") or 0) > 0 for r in rs)
    slow = sum((r.get("rtf") or 0) < RTF_LOW for r in rs)
    statuses = collections.Counter(r.get("status") for r in rs)
    errs = [r["error_m"] for r in rs if r.get("pass") is not True and r.get("error_m") is not None]
    err = f" | failed runs' error_m median {statistics.median(errs):.2f}" if errs else ""
    print(f"{side}: {len(rs)} runs, {passed} passed ({passed / len(rs):.0%}), {nopath} 'no path', {touched} touched, {slow} under rtf {RTF_LOW}"
          f" | {dict(statuses)}{err}")
    for ch in sorted({r["challenge"] for r in rs}):
        c = [r for r in rs if r["challenge"] == ch]
        print(f"  ch{ch}: {sum(r.get('pass') is True for r in c)} of {len(c)} passed, "
              f"{sum((r.get('why') or '').startswith('no path') for r in c)} 'no path'")

print("\nscene: " + "  ".join(sides))
differ = []
for scene in sorted({r["scene"] for s in sides for r in runs[s]}, key=lambda x: (x.split("-")[0], int(x.split("-s")[1]))):
    cells = []
    for side in sides:
        c = [r for r in runs[side] if r["scene"] == scene]
        cells.append((sum(r.get("pass") is True for r in c), len(c)))
    if len({p for p, _ in cells}) > 1:
        differ.append(scene)
    print(f"{scene}: " + "  ".join(f"{p}/{n}" for p, n in cells))
print(f"\nscenes where the sides' passes differ: {len(differ)} {differ}")
