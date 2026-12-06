"""STABILIZE group D: which imported runs hold the cases the replay page has to draw (docs/wip/STABILIZE.md, D): a touch in the
simulator, a proximity alert, a record tick without truth, an older record without alert events. Read the same way as A to C
(common.py: raw files and runfile.mcapio only).

    nice apps/observatory/.venv/bin/python scripts/stabilize/select_d.py [--only PREFIX]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import DEFAULT_DATA, DEFAULT_RAW, discover

ap = argparse.ArgumentParser()
ap.add_argument("--only")
a = ap.parse_args()
rows = []
for run in discover(DEFAULT_RAW, DEFAULT_DATA, a.only):
    if not (run.record_dir / "run.mcap").exists():
        continue
    rec = run.record or []
    ticks = [p for _, k, p in rec if k == "tick"]
    no_truth = sum(1 for p in ticks if p.get("truth") is None)
    touched = sum(1 for r in run.truth if r["touches"])
    alerts = len(run.alerts())
    rows.append((run.rel, run.result.get("run"), touched, alerts, no_truth, len(ticks), run.current_format()))
print("raw dir | record | truth rows touching | alert events | record ticks without truth / ticks | current format")
for r in rows:
    if r[2] or r[3] or r[4] or not r[6]:
        print(" | ".join(str(v) for v in r))
print(f"{len(rows)} imported runs; touching {sum(1 for r in rows if r[2])}, with alerts {sum(1 for r in rows if r[3])}, "
      f"with ticks without truth {sum(1 for r in rows if r[4])}, older format {sum(1 for r in rows if not r[6])}")
