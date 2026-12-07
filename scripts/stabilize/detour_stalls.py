"""The `detour` nav-fix (run.py Progress.update, `rerouted`; LEARNING-ARC-FINDINGS category B) against every recorded stall:
would its reset have fired before the stall? The fix: a new plan (not a kept one) longer than the best path so far by more than
PROGRESS_M restarts the count from its own length. A stall is put off when such a plan came within NO_PROGRESS_S before it, or the
path left at the stall is PROGRESS_M under that plan's length (the walk along the detour was progress). Put off is not passed: the
run would go on, and what it did then is not in the record. Runs made with the fix (`-fix-detour` in result.json's id) are counted
by their status.

    python3 scripts/stabilize/detour_stalls.py [ROOT]
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/work/microduck-nav-runs/r6")
PROGRESS_M, NO_PROGRESS_S = 0.10, 15.0
put_off, kept, with_fix = [], [], Counter()
for res in sorted(ROOT.rglob("result.json")):
    rel = res.parent.relative_to(ROOT)
    if rel.parts[0] in ("scratch", "data") or rel.parts[0].startswith("wt"):
        continue
    r = json.loads(res.read_text())
    if "-fix-detour" in res.read_text():
        with_fix[r.get("status")] += 1
        continue
    if r.get("status") != "stalled":
        continue
    rows = []
    with open(res.parent / "ticks.jsonl") as fh:
        for line in fh:
            if '"plan"' in line or '"stalled"' in line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    st = next((x for x in rows if x.get("event") == "stalled"), None)
    if not st or st.get("path_left_m") is None:
        continue
    best = st.get("best_left_m")
    plans = [(x["t"], sum(math.dist(a, b) for a, b in zip([x["pose"][:2]] + x["path"], x["path"])))
             for x in rows if x.get("event") == "plan" and x.get("path") and x["t"] <= st["t"]]
    resets = [(t, left) for t, left in plans if best is not None and left > best + PROGRESS_M]
    row = (str(rel), r.get("challenge"), st["path_left_m"], best, round(st["t"], 1))
    if resets:
        t_r, l_r = resets[-1]
        if (st["t"] - t_r) <= NO_PROGRESS_S or st["path_left_m"] < l_r - PROGRESS_M:
            put_off.append(row + (round(t_r, 1), round(l_r, 2), round(st["t"] - t_r, 1) == 0))
            continue
    kept.append(row)

n = len(put_off) + len(kept)
print(f"{n} recorded stalls without the fix: its reset puts off {len(put_off)}, not {len(kept)}")
print(f"  of those put off, {sum(x[-1] for x in put_off)} stalled on the very plan that would reset the count")
print("put off, by challenge:", dict(sorted(Counter(x[1] for x in put_off).items(), key=lambda kv: str(kv[0]))))
print("not put off, by challenge:", dict(sorted(Counter(x[1] for x in kept).items(), key=lambda kv: str(kv[0]))))
for x in kept:
    print("   not put off:", " | ".join(str(v) for v in x))
print("runs made with the fix, by status:", dict(with_fix))
