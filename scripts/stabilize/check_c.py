"""STABILIZE group C: the run record against the logs it was made from (docs/wip/STABILIZE.md, C).

    nice apps/observatory/.venv/bin/python scripts/stabilize/check_c.py [--raw-root R] [--data-root D] [--only PREFIX] [--json out]

Each record tick is paired with the navigator's own tick in ticks.jsonl by content (its belief is that tick's pose; in order), so a
tick the record moved in time is still found and its move measured. Then:

C1  the real path in the record is the simulator's: each record tick's truth is a row of truth.jsonl, one of the two rows around the
    navigator's tick (its wall time); a record tick left without a truth only where truth.jsonl has no row within 0.1 s (C1u)
C2  the believed path is the navigator's, at its times: every tick of ticks.jsonl is in the record, none is added, and each at the
    navigator's own t (to the 1 ms both round to)
C3h a harness alert's place (its truth) is truth.jsonl's at its truth time. A contact event carries the touch point, not the trunk's
    place, and is B1's (check_b, verify_touch.py)
C3n a navigator event is in the record at the navigator's own t, with the pose it wrote (each matched to its ticks.jsonl row by kind,
    in order). Whether that pose lies on the navigator's own tick path is the navigator's matter, not the record's: reported as info

Read with runfile.mcapio and json only (see common.py). Exit 1 on any BROKEN.
"""
import argparse
import bisect
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import DEFAULT_DATA, DEFAULT_RAW, Result, discover, print_results

PLACE_TOL_M = 0.0015     # an event's place is rounded to 1 mm
T_TOL_S = 0.0025         # the record's t and the logs' are each rounded to 1 ms
NEAR_TRUTH_NS = 100_000_000


def nav_rows(run):
    """ticks.jsonl: (ticks: rows with a pose and no event, in file order), (events: rows with an event and a t)."""
    ticks, events = [], []
    with open(run.dir / "ticks.jsonl") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if "event" in r and "t" in r:
                events.append(r)
            elif "pose" in r and "t" in r:
                ticks.append(r)
    return ticks, events


def key(pose):
    return tuple(round(v, 4) for v in pose[:3])


def on_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    u = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - a[0] - u * dx, p[1] - a[1] - u * dy)


def run_all(raw_root, data_root, only=None):
    from runfile import mcapio
    c1 = Result("C1", "record truth = a truth.jsonl row, one of the two around the navigator's tick")
    c1u = Result("C1u", "a record tick has no truth only where truth.jsonl has no row within 0.1 s of the tick")
    c2 = Result("C2", "every navigator tick is in the record, none added, each at the navigator's own t")
    c3h = Result("C3h", "a harness alert's place = truth.jsonl at its truth time")
    c3n = Result("C3n", "a navigator event is in the record at the navigator's t, with the pose it wrote")
    moves, truth_dt, off_path, nev = [], [], [], {}
    for run in discover(raw_root, data_root, only):
        d = run.record_dir
        if not (d / "run.mcap").exists():
            for r in (c1, c1u, c2, c3h, c3n):
                r.skip("not imported")
            continue
        rec = mcapio.read(d, keep_raw=True)
        ticks, nav_events = nav_rows(run)
        truth = run.truth
        has_t = run.truth_has_t
        if not has_t:
            for r in (c1, c1u, c3h):
                r.skip("truth.jsonl without t")
        twall = [x["wall"] for x in truth]
        tt = [x["t"] for x in truth]
        # ---- pair: each record tick to the next unused navigator tick with its pose ----
        rt = [(t, p) for t, k, p in rec if k == "tick"]
        pairs, q, added = [], 0, []
        for t, p in rt:
            b = key(p["belief"])
            j = q
            while j < len(ticks) and key(ticks[j]["pose"]) != b:
                j += 1
            if j == len(ticks):
                added.append(round(t, 3))
                continue
            pairs.append((t, p, ticks[j]))
            q = j + 1
        paired = {id(n) for _, _, n in pairs}
        missing = [round(n["t"], 3) for n in ticks if id(n) not in paired]
        moved = [(round(n["t"], 3), round(t - n["t"], 3)) for t, _, n in pairs if abs(t - n["t"]) > T_TOL_S]
        moves += [m for _, m in moved]
        c2.applicable += 1
        if missing or added or moved:
            c2.bad(run, f"{len(moved)} ticks at another time than the navigator's (navigator t, record t less it: {moved[:4]}), "
                        f"{len(missing)} missing (first {missing[:3]}), {len(added)} added (first {added[:3]})")
        # ---- C1: each paired tick's truth ----
        if has_t and truth:
            c1.applicable += 1
            c1u.applicable += 1
            pos = {}
            for i, x in enumerate(truth):
                pos.setdefault((round(x["x"], 4), round(x["y"], 4)), []).append(i)
            bad, unp = [], []
            for t, p, n in pairs:
                w = n["wall_ns"]
                k = bisect.bisect_right(twall, w)
                around = {j for j in (k - 1, k) if 0 <= j < len(truth)}
                if p.get("truth") is None:
                    near = min((abs(twall[j] - w) for j in around), default=None)
                    if near is not None and near < NEAR_TRUTH_NS:
                        unp.append((round(n["t"], 3), round(near / 1e6, 1)))
                    continue
                tr = p["truth"]
                cand = pos.get((round(tr[0], 4), round(tr[1], 4)), [])
                if not cand:
                    bad.append((round(n["t"], 3), "not a row of truth.jsonl", tr))
                    continue
                j = min(cand, key=lambda r: abs(twall[r] - w))
                truth_dt.append((w - twall[j]) / 1e6)
                if j not in around:
                    bad.append((round(n["t"], 3), f"row {j} at {(w - twall[j]) / 1e6:+.1f} ms, not one of the rows around the tick ({sorted(around)})"))
            if bad:
                c1.bad(run, f"{len(bad)} ticks: first {bad[:3]}")
            if unp:
                c1u.bad(run, f"{len(unp)} ticks without a truth while truth.jsonl has a row within 0.1 s: first {unp[:4]} (navigator t, ms to that row)")
        # ---- C3h: the harness's places ----
        evs = [(t, p) for t, k, p in rec if k == "event"]
        for t, p in evs:
            raw, kind = p.get("raw") or {}, p.get("kind")
            place = at = None
            if kind == "anomaly" and raw.get("source") == "harness" and raw.get("truth"):
                place, at = raw["truth"], (raw.get("values") or {}).get("truth_t")
            if place is None:
                continue
            if not has_t or at is None:
                c3h.skip("no truth time on the event or the log")
                continue
            c3h.applicable += 1
            nev[kind] = nev.get(kind, 0) + 1
            j = bisect.bisect_left(tt, at - T_TOL_S)
            rows = [truth[r] for r in range(max(0, j - 1), min(len(truth), j + 3)) if abs(truth[r]["t"] - at) <= T_TOL_S]
            if not any(math.hypot(r["x"] - place[0], r["y"] - place[1]) <= PLACE_TOL_M for r in rows):
                c3h.bad(run, f"{kind} at truth t {at}: place {place}, truth.jsonl there {[(r['t'], r['x'], r['y']) for r in rows]}")
        # ---- C3n: the navigator's events, matched to their rows by kind in order ----
        q, wrong, unmatched = 0, [], 0
        pose_t = [n["t"] for n in ticks]
        for t, p in evs:
            kind = p.get("kind")
            if kind in ("evaluated", "invariant", "contact", "goal", "truth_guard"):
                continue
            name = (p.get("raw") or {}).get("anomaly") if kind == "anomaly" else None      # an anomaly matches its own name
            fits = lambda r: r["event"] == kind and (name is None or r.get("anomaly") == name)   # noqa: E731
            j = q
            while j < len(nav_events) and not fits(nav_events[j]) and j - q < 50:
                j += 1
            if j >= len(nav_events) or not fits(nav_events[j]):
                if not (kind == "anomaly" and (p.get("raw") or {}).get("source") == "harness"):      # the runner's own alerts are not the navigator's
                    unmatched += 1
                continue
            row, q = nav_events[j], j + 1
            c3n.applicable += 1
            nev[f"nav:{kind}"] = nev.get(f"nav:{kind}", 0) + 1
            rp = (p.get("raw") or {}).get("pose")
            if abs(t - row["t"]) > T_TOL_S or (isinstance(rp, list) and rp != row.get("pose")):
                wrong.append((kind, round(row["t"], 3), round(t, 3), rp == row.get("pose")))
            bp = row.get("pose") if isinstance(row.get("pose"), list) else None
            if bp and len(bp) >= 2 and len(ticks) > 1:
                dur = row.get("time_s") if isinstance(row.get("time_s"), (int, float)) else 0.0
                k0, k1 = bisect.bisect_right(pose_t, row["t"] - dur), bisect.bisect_right(pose_t, row["t"])
                w = [ticks[r]["pose"] for r in range(max(0, k0 - 2), min(len(ticks), k1 + 2))]
                off_path.append(min((on_segment(bp, u, v) for u, v in zip(w, w[1:])), default=math.inf))
        if wrong:
            c3n.bad(run, f"{len(wrong)} events at another time or pose than the navigator wrote (kind, navigator t, record t, same pose): {wrong[:4]}")
        if unmatched:
            c3n.skip("an event with no row of its kind in ticks.jsonl nearby")
    if moves:
        b = {"2.5-20 ms": 0, "20-100 ms": 0, "100-500 ms": 0, "> 500 ms": 0}
        for m in moves:
            b["2.5-20 ms" if m <= 0.02 else "20-100 ms" if m <= 0.1 else "100-500 ms" if m <= 0.5 else "> 500 ms"] += 1
        c2.info["ticks moved, by how far"] = b
        c2.info["moved earlier"] = sum(m < 0 for m in moves)
        c2.info["largest move, s"] = max(moves)
    if truth_dt:
        s = sorted(truth_dt)
        c1.info["navigator tick wall time less its truth row's, ms"] = {"n": len(s), "min": round(s[0], 1), "median": round(s[len(s) // 2], 1), "max": round(s[-1], 1)}
    if off_path:
        s = sorted(off_path)
        c3n.info["the navigator's own event pose to its tick path, m (not the record's)"] = {
            "n": len(s), "median": round(s[len(s) // 2], 4), "over 0.01": sum(x > 0.01 for x in s), "max": round(s[-1], 3)}
    c3h.info["events checked"] = {k: v for k, v in nev.items() if not k.startswith("nav:")}
    c3n.info["events checked"] = sum(v for k, v in nev.items() if k.startswith("nav:"))
    return [c1, c1u, c2, c3h, c3n]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", type=Path, default=DEFAULT_RAW)
    ap.add_argument("--data-root", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--only")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    res = run_all(a.raw_root, a.data_root, a.only)
    print_results(res, a.json)
    return 1 if any(r.status() == "BROKEN" for r in res) else 0


if __name__ == "__main__":
    sys.exit(main())
