"""STABILIZE group E: what the replay page and the `anomalies` command count, against the runs themselves (docs/wip/STABILIZE-E.md).

    nice apps/observatory/.venv/bin/python scripts/stabilize/check_e.py [--raw-root R] [--data-root D] [--only PREFIX] [--json out]

The surface side is the Observatory's own code, run as the page and the command run it: the stored record (runfile.store.build,
what the events route answers), the page's problem spans (web/shell/problems.js, under node), the tightest-point route
(server.tightest_point) and `observatory anomalies` (anomalies.analyse). The other side is computed here from truth.jsonl and scene.xml
(common.py, check_b.py) or, for E4 and E6, from the record's own events read here, never from the Observatory's code. Exit 1 on any
BROKEN. A run whose files cannot be read is skipped with its error, not the end of the check.

E2  the page's alerts (problemSpans, kind alert): one per true stretch inside alert_m, stretches closer than 0.5 s one (B4's reading)
E3  the page's contacts: a run lists one exactly when truth.jsonl has a touch; per part and obstacle, a contact listed exactly when the
    simulator's list has that pair
E4  the page's Problems count (problemSpans' length) is the record's own: one per alert enter, one per contact episode (an enter, or
    an exit with no enter before it of its part and obstacle: the run file began inside it), or with no contact events the evaluated
    event's listed contacts
E5  the clearance minimum the page shows (the tightest route): the distance from its truth point to scene.xml's nearest obstacle is its
    clearance_m; and never under the closest truth.jsonl distance (how far over it, reported, with each run over 5 mm)
E6  `observatory anomalies`: one proximity_alert per alert: the record's enters, and an exit with no enter before it (kept as its own)
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from check_b import DIST_TOL_M, GAP_S, alert_of, episodes, trace  # noqa: E402
from common import (DEFAULT_DATA, DEFAULT_RAW, Result, SceneXmlError, discover, nearest_obstacle, obstacles,  # noqa: E402
                    print_results, profile)

ROOT = Path(__file__).resolve().parents[2]
RUNNER_HOLDS_EARLY_NS = 1796418709 * 10**9      # 229bd42, 2026-12-04 21:11:49 UTC: before it the runner dropped what it said before the run was open
PROBLEMS_JS = ROOT / "apps" / "observatory" / "web" / "shell" / "problems.js"
NODE = """import { problemSpans } from %s;
import { readFileSync } from 'node:fs';
const out = {};
for (const line of readFileSync(process.argv[2], 'utf8').split('\\n')) {
  if (!line) continue;
  const { rel, events } = JSON.parse(line);
  out[rel] = problemSpans(events).map((s) => ({ kind: s.kind, from: s.from, to: s.to, part: s.part, obstacle: s.obstacle }));
}
console.log(JSON.stringify(out));
"""


def page_spans(stored: dict, tmp: Path) -> dict:
    """rel -> the page's problem spans, from problems.js itself over each run's events as the events route answers them."""
    src = tmp / "events.jsonl"
    with open(src, "w") as fh:
        for rel, events in stored.items():
            fh.write(json.dumps({"rel": rel, "events": events}) + "\n")
    js = tmp / "spans.mjs"
    js.write_text(NODE % json.dumps(PROBLEMS_JS.as_uri()))
    out = subprocess.run(["node", str(js), str(src)], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"check_e: problems.js under node failed ({out.returncode}): {out.stderr.strip()[-400:]}")
    return json.loads(out.stdout)


def touch_pairs(run) -> set:
    return {(t["part"], t["other"]) for x in run.truth for t in x["touches"]}


def alert_phases(events: list) -> list:
    return [((e.get("anomaly") or {}).get("values") or {}).get("phase") for e in events
            if e.get("kind") == "anomaly" and (e.get("anomaly") or {}).get("anomaly") == "proximity_alert"]


def own_alerts(events: list) -> int:
    """One per alert as the record states it: an enter, or an exit while none is open (the file began inside the ring)."""
    n, open_ = 0, False
    for p in alert_phases(events):
        if p == "enter":
            n, open_ = n + 1, True
        elif p == "exit":
            n, open_ = (n, False) if open_ else (n + 1, False)
    return n


def own_contacts(events: list) -> int:
    """One per contact episode as the record states it: an enter, or an exit of a part and obstacle with no enter open; with no contact
    events, the evaluated event's listed contacts that carry a time."""
    cs = [e.get("contact") or {} for e in events if e.get("kind") == "contact"]
    if not cs:
        ev = next((e for e in events if e.get("kind") == "evaluated" and isinstance((e.get("evaluated") or {}).get("contacts"), list)), None)
        return sum(1 for c in (ev or {}).get("evaluated", {}).get("contacts", []) if isinstance(c.get("t"), (int, float)))
    n, open_ = 0, {}
    for c in cs:
        key = (c.get("part"), c.get("obstacle"))
        if c.get("phase") == "enter":
            n += 1
            open_[key] = open_.get(key, 0) + 1
        elif c.get("phase") == "exit":
            if open_.get(key):
                open_[key] -= 1
            else:
                n += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default=str(DEFAULT_RAW))
    ap.add_argument("--data-root", default=str(DEFAULT_DATA))
    ap.add_argument("--only", default=None)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    from observatory import anomalies, server
    from runfile import mcapio, store

    prof = profile()
    data = Path(a.data_root)
    runs = discover(Path(a.raw_root), data, a.only)
    e2 = Result("E2", f"the page's alert spans: one per true stretch inside alert_m (stretches closer than {GAP_S:g} s one)")
    e3 = Result("E3", "the page's contacts: listed exactly when truth.jsonl has a touch, and per part and obstacle the simulator's pairs")
    e4 = Result("E4", "the page's Problems count is the record's alerts and contact episodes, one each")
    e5 = Result("E5", "the page's clearance minimum: scene.xml's distance at its truth point, and never under the closest truth.jsonl distance")
    e6 = Result("E6", "`observatory anomalies` counts one proximity_alert per alert (an enter, or an exit with none open)")
    every = (e2, e3, e4, e5, e6)
    stored, keep, gaps, over = {}, {}, [], []
    for r in runs:
        if not (r.record_dir / "run.mcap").exists():
            for res in every:
                res.skip("not imported")
            continue
        try:
            recs = mcapio.read(r.record_dir, keep_raw=True)
            built = store.build(recs).run
            arun = anomalies.Run(recs)
        except Exception as e:  # noqa: BLE001 - one unreadable run is that run's result, not the check's end
            for res in every:
                res.skip(f"unreadable: {type(e).__name__}")
            print("unreadable", r.rel, type(e).__name__, e, file=sys.stderr)
            continue
        built["key"] = r.result.get("run")
        events = built["events"]
        # E6, here: it needs the records, which are not kept (the raw depth frames of 877 runs do not fit at once)
        if r.current_format():
            e6.applicable += 1
            got = [x for x in anomalies.analyse(arun, None, ["proximity_alert"])["anomalies"] if x["anomaly"] == "proximity_alert"]
            want = own_alerts(events)
            if len(got) != want:
                e6.bad(r, f"the record has {want} alerts but `anomalies` lists {len(got)}")
        else:
            e6.skip("record from before the 2026-12-03 importer (no alert events)")
        del recs, arun
        # E5, here too: the route reads the run's own files
        if not r.has_xml:
            e5.skip("no scene.xml")
        else:
            try:
                tr = trace(r)
                tp = server.tightest_point(data, {**built, "scene": built.get("scene") or r.result["scene"]}, r.record_dir)
            except SceneXmlError:
                tr, tp = None, None
                e5.skip("scene.xml has a geom this check does not handle")
            if tp is not None and not tp.get("available"):
                e5.skip(f"the route: {tp.get('why')}")
            elif tp is not None:
                e5.applicable += 1
                t = tp["tightest"]
                own_at, name = nearest_obstacle(t["truth"][0], t["truth"][1], obstacles(r.boxes))
                if abs(own_at - t["clearance_m"]) > DIST_TOL_M:
                    e5.bad(r, f"[at] the page says {t['clearance_m']} m to {t['obstacle']} at {t['truth'][:2]}; scene.xml {own_at:.4f} m to {name}")
                if tr:
                    k = min(range(len(tr)), key=lambda i: tr[i][0])
                    own_min = tr[k][0]
                    gaps.append(t["clearance_m"] - own_min)
                    if t["clearance_m"] < own_min - DIST_TOL_M:
                        e5.bad(r, f"[below] the page's minimum {t['clearance_m']} is under the closest truth.jsonl distance {own_min:.4f}")
                    if t["clearance_m"] - own_min > 0.005:
                        over.append((r.rel, t["clearance_m"], round(own_min, 4), f"row {k} of {len(tr)}", f"truth_samples {r.result.get('truth_samples')}"))
        stored[r.rel] = events
        keep[r.rel] = r
    with tempfile.TemporaryDirectory() as td:
        spans = page_spans(stored, Path(td))
    for rel, r in keep.items():
        sp, events = spans[rel], stored[rel]
        alerts = [s for s in sp if s["kind"] == "alert"]
        contacts = [s for s in sp if s["kind"] == "contact"]
        e4.applicable += 1
        want = own_alerts(events) + own_contacts(events)
        if len(sp) != want:
            e4.bad(r, f"the page counts {len(sp)} problems ({len(alerts)} alerts, {len(contacts)} contacts) but the record states {want} "
                      f"({own_alerts(events)} alerts, {own_contacts(events)} contacts)")
        # E3: truth.jsonl only. A record from before the 2026-12-03 importer names a touch only in its evaluated text (no contact list)
        truth_pairs = touch_pairs(r)
        page_pairs = {(s["part"], s["obstacle"]) for s in contacts}
        if not r.current_format():
            e3.skip("record from before the 2026-12-03 importer (no contact list)")
            if truth_pairs and not contacts:
                e3.info["older records with a simulator touch the page cannot list"] = e3.info.get("older records with a simulator touch the page cannot list", 0) + 1
        else:
            e3.applicable += 1
            if bool(truth_pairs) != bool(contacts):
                e3.bad(r, f"truth.jsonl touches {sorted(truth_pairs)} but the page lists {len(contacts)} contacts {sorted(page_pairs)}")
            elif truth_pairs and page_pairs != truth_pairs:
                e3.bad(r, f"[pairs] truth.jsonl {sorted(truth_pairs)}, the page {sorted(page_pairs)}")
        # E2: the true stretches need scene.xml
        if not r.current_format():
            e2.skip("record from before the 2026-12-03 importer (no alert events)")
        elif not r.has_xml:
            e2.skip("no scene.xml")
        else:
            try:
                alert, _ = alert_of(r, prof)
                eps = episodes(r, alert, GAP_S)
            except SceneXmlError:
                e2.skip("scene.xml has a geom this check does not handle")
                continue
            e2.applicable += 1
            started = r.started_ns()
            if eps and eps[0]["i0"] == 0 and not alerts and started is not None and started < RUNNER_HOLDS_EARLY_NS and len(eps) == 1:
                # inside the ring from the first sample: the runner dropped what it said before the payload's run was open, until 229bd42
                e2.info.setdefault("inside from the first sample, recorded before 229bd42 (the enter was dropped then)", []).append(r.rel)
            elif len(alerts) != len(eps):
                e2.bad(r, f"{len(eps)} true stretches inside {alert} m but the page shows {len(alerts)} alerts")
    if gaps:
        g = sorted(gaps)
        e5.info["page minimum less truth.jsonl minimum, m (median, p95, max)"] = (round(g[len(g) // 2], 4), round(g[int(len(g) * 0.95)], 4),
                                                                                   round(g[-1], 4))
        e5.info["over 5 mm: run, the page's minimum, truth.jsonl's, its closest row, the evaluator's window"] = over
    results = list(every)
    print_results(results, a.json)
    return 1 if any(x.status() == "BROKEN" for x in results) else 0


if __name__ == "__main__":
    sys.exit(main())
