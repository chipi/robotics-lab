"""Item 4 (docs/wip/STABILIZE-AB.md, contact events in the current format): are a run's per-touch `contact` events the simulator's touches? Rebuilt from truth.jsonl alone (rows' `t` and `touches`), grouped
by (part, obstacle) with a new episode after 0.5 s without a touch (ADR-0033), and compared with the record's `contact` events: the same
episodes, enter at the first touch's sample, exit's truth_t at the last, `t` = truth_t + the record's clock offset, and the evaluated event's list.
Usage: nice apps/observatory/.venv/bin/python scripts/stabilize/verify_touch.py RAW_RUN_DIR DATA_RUN_DIR"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/work/robotics-lab/main/libs/runfile/src")
from runfile import mcapio  # noqa: E402

GAP = 0.5
raw, rec_dir = Path(sys.argv[1]), Path(sys.argv[2])
rows = [json.loads(x) for x in (raw / "truth.jsonl").read_text().splitlines()]
floors = {"floor"}
eps, open_ = [], {}
for r in rows:
    for x in r.get("touches") or []:
        k = (x["part"], x["other"])
        if x["other"].startswith("floor"):
            continue
        e = open_.get(k)
        if e is None or r["t"] - e["last"] > GAP:
            e = open_[k] = {"part": k[0], "obstacle": k[1], "first": r["t"], "last": r["t"], "deepest": x["depth_m"]}
            eps.append(e)
        e["last"], e["deepest"] = r["t"], max(e["deepest"], x["depth_m"])
recs = list(mcapio.read(rec_dir, keep_raw=True))
ev = [(t, p["raw"]) for t, k, p in recs if k == "event" and p.get("kind") == "contact"]
judged = [p["raw"] for t, k, p in recs if k == "event" and p.get("kind") in ("judged", "evaluated")]
enters = [r for _, r in ev if r["phase"] == "enter"]
exits = [r for _, r in ev if r["phase"] == "exit"]
offs = sorted({round(r["t"] - r["truth_t"], 3) for _, r in ev if r.get("t") is not None})
print(f"truth.jsonl: {len(rows)} rows, {sum(bool(r.get('touches')) for r in rows)} with touches, {len(eps)} episodes off the floor")
for e in eps:
    print(f"  episode {e['part']} / {e['obstacle']}: {e['first']:.3f} .. {e['last']:.3f} s, deepest {e['deepest'] * 1000:.2f} mm")
print(f"record: {len(enters)} enters, {len(exits)} exits; offset t - truth_t: {offs}")
for (st, r) in ev:
    print(f"  stamp {st:.3f}  {r['phase']:5}  {r['part']} / {r['obstacle']}  truth_t {r['truth_t']}  t {r.get('t')}  depth {r.get('depth_m')}  deepest {r.get('deepest_m')}")
bad = []
want = sorted((e["part"], e["obstacle"], round(e["first"], 3)) for e in eps)
got = sorted((r["part"], r["obstacle"], round(r["truth_t"], 3)) for r in enters)
if want != got:
    bad.append(f"enters differ: truth {want} record {got}")
for e in eps:
    x = [r for r in exits if (r["part"], r["obstacle"]) == (e["part"], e["obstacle"]) and r["truth_t"] >= e["first"] - 1e-6]
    if not x:
        bad.append(f"no exit for {e['part']}/{e['obstacle']} from {e['first']}")
    elif abs(x[0]["truth_t"] - e["last"]) > 0.051:
        bad.append(f"exit {e['part']}/{e['obstacle']} truth_t {x[0]['truth_t']} against the last touch {e['last']:.3f}")
    if x and abs(x[0].get("deepest_m", 0) - e["deepest"]) > 1e-4:
        bad.append(f"deepest {e['part']}/{e['obstacle']} {x[0].get('deepest_m')} against {e['deepest']}")
if len(offs) > 1 and offs[-1] - offs[0] > 0.002:
    bad.append(f"the record's offset is not one number: {offs}")
if judged:
    jc = judged[-1].get("contacts") or []
    print(f"evaluated: by {judged[-1].get('contacts_by')}, {len(jc)} listed: {[(c['part'], c['obstacle'], c.get('truth_t')) for c in jc]}")
print("VERIFY-TOUCH", "FAIL: " + "; ".join(bad) if bad else ("PASS" if eps else "NO TOUCH"))
sys.exit(1 if bad else 0)
