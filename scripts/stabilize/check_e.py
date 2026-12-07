"""STABILIZE group E: what the replay page and the `anomalies` command count, against the runs themselves (docs/wip/STABILIZE-E.md).

    nice apps/observatory/.venv/bin/python scripts/stabilize/check_e.py [--raw-root R] [--data-root D] [--only PREFIX] [--json out]

The surface side is the Observatory's own code, run as the page and the command run it: the stored record (runfile.store.build,
what the events route answers), the page's problem spans (web/shell/problems.js, under node), the tightest-point route
(server.tightest_point) and `observatory anomalies` (anomalies.analyse). The other side is computed here from truth.jsonl and scene.xml
(common.py, check_b.py), never from the Observatory. Exit 1 on any BROKEN.

E2  the page's alerts (problemSpans, kind alert): one per true stretch inside alert_m, stretches closer than 0.5 s one (B4's reading)
E3  the page's contacts: a run lists one exactly when truth.jsonl has a touch; per part and obstacle, a contact listed exactly when the
    simulator's list has that pair
E4  the page's Problems count is its alerts and its contacts (the count shown is problemSpans' length)
E5  the clearance minimum the page shows (the tightest route): the distance from its truth point to scene.xml's nearest obstacle is its
    clearance_m; and it is the closest the run's truth.jsonl came, less what sampling at the record's ticks leaves out (reported)
E6  `observatory anomalies`: its proximity_alert count is the record's alerts (one per enter), not their enter and exit records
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
    out = subprocess.run(["node", str(js), str(src)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def touch_pairs(run) -> set:
    return {(t["part"], t["other"]) for x in run.truth for t in x["touches"]}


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
    runs = [r for r in discover(Path(a.raw_root), data, a.only)]
    e2 = Result("E2", f"the page's alert spans: one per true stretch inside alert_m (stretches closer than {GAP_S:g} s one)")
    e3 = Result("E3", "the page's contacts: listed exactly when truth.jsonl has a touch, and per part and obstacle the simulator's pairs")
    e4 = Result("E4", "the page's Problems count is its alerts and its contacts")
    e5 = Result("E5", "the page's clearance minimum: scene.xml's distance at its truth point, and the run's closest truth.jsonl distance")
    e6 = Result("E6", "`observatory anomalies` counts one proximity_alert per alert (the record's enters)")
    stored, keep, gaps = {}, {}, []
    for r in runs:
        if not (r.record_dir / "run.mcap").exists():
            for res in (e2, e3, e4, e5, e6):
                res.skip("not imported")
            continue
        recs = mcapio.read(r.record_dir, keep_raw=True)
        built = store.build(recs).run
        built["key"] = r.result["run"]
        stored[r.rel] = built["events"]
        keep[r.rel] = (r, built, recs)
    with tempfile.TemporaryDirectory() as td:
        spans = page_spans(stored, Path(td))
    for rel, (r, built, recs) in keep.items():
        sp = spans[rel]
        alerts = [s for s in sp if s["kind"] == "alert"]
        contacts = [s for s in sp if s["kind"] == "contact"]
        # E4: what the page shows as the count is len(problemSpans); it must be no more than alerts and contacts
        e4.applicable += 1
        if len(sp) != len(alerts) + len(contacts):
            e4.bad(r, f"{len(sp)} problems but {len(alerts)} alerts and {len(contacts)} contacts")
        if not r.has_xml:
            for res in (e2, e3, e5, e6):
                res.skip("no scene.xml")
            continue
        try:
            alert, _ = alert_of(r, prof)
            eps = episodes(r, alert, GAP_S)
            tr = trace(r)
        except SceneXmlError:
            for res in (e2, e3, e5, e6):
                res.skip("scene.xml has a geom this check does not handle")
            continue
        # E3: contacts. A record from before the 2026-12-03 importer names a touch only in its evaluated text (no contact list): counted apart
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
        # E2 and E6: only records written since the importer put the alerts in (2026-12-03); before it there are none to count
        if r.current_format():
            e2.applicable += 1
            if len(alerts) != len(eps):
                e2.bad(r, f"{len(eps)} true stretches inside {alert} m but the page shows {len(alerts)} alerts")
            e6.applicable += 1
            arun = anomalies.Run(recs)
            got = [x for x in anomalies.analyse(arun, None, ["proximity_alert"])["anomalies"] if x["anomaly"] == "proximity_alert"]
            enters = [v for _, v in r.alerts() if v.get("phase") == "enter"]
            if len(got) != len(enters):
                e6.bad(r, f"the record has {len(enters)} alerts (enters; {len(eps)} true stretches) but `anomalies` lists {len(got)}")
        else:
            e2.skip("record from before the 2026-12-03 importer (no alert events)")
            e6.skip("record from before the 2026-12-03 importer (no alert events)")
        # E5
        tp = server.tightest_point(data, {**built, "scene": built.get("scene") or r.result["scene"]}, r.record_dir)
        if not tp.get("available"):
            e5.skip(f"the route: {tp.get('why')}")
            continue
        e5.applicable += 1
        t = tp["tightest"]
        own_at, name = nearest_obstacle(t["truth"][0], t["truth"][1], obstacles(r.boxes))
        if abs(own_at - t["clearance_m"]) > DIST_TOL_M:
            e5.bad(r, f"[at] the page says {t['clearance_m']} m to {t['obstacle']} at {t['truth'][:2]}; scene.xml {own_at:.4f} m to {name}")
        own_min = min(d for d, _ in tr) if tr else None
        if own_min is not None:
            gaps.append(t["clearance_m"] - own_min)
            if t["clearance_m"] - own_min > 0.005:
                e5.info.setdefault("over 5 mm: run, the page's minimum, truth.jsonl's, its truth t", []).append(
                    (r.rel, t["clearance_m"], round(own_min, 4), r.truth[min(range(len(tr)), key=lambda k: tr[k][0])]["t"]))
            if t["clearance_m"] < own_min - DIST_TOL_M:
                e5.bad(r, f"[below] the page's minimum {t['clearance_m']} is under the closest truth.jsonl distance {own_min:.4f}")
    if gaps:
        g = sorted(gaps)
        e5.info["page minimum less truth.jsonl minimum, m (median, p95, max)"] = (round(g[len(g) // 2], 4), round(g[int(len(g) * 0.95)], 4),
                                                                                   round(g[-1], 4))
        e5.info["runs whose page minimum is over 5 mm above truth.jsonl's"] = sum(x > 0.005 for x in g)
    results = [e2, e3, e4, e5, e6]
    print_results(results, a.json)
    return 1 if any(x.status() == "BROKEN" for x in results) else 0


if __name__ == "__main__":
    sys.exit(main())
