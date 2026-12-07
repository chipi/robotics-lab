"""The found pins on real runs (docs/wip/TEST-FIXTURES.md), in headless Chromium: two simulator runs, trimmed (tests/fixtures/realruns, cut by
make_realrun_fixtures.py), neither of which recorded an anomaly of its own. Each finding with a place is drawn: in the world frame its square and ring
are the route's `where`; in the map frame its square is the belief the robot recorded at the tick the places are from (`where.t`). A third run, the first
real recorded touch, has a contact begun before the run file (its exit and no enter): the lane, the Moment and the map show it. No console errors.
Run: cd apps/observatory && uv run python tests/test_realrun_pages.py"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, get, serve
from observatory.shots import launch

# the clearance checked against geometry with no Observatory code in it (STABILIZE's own point-to-box, its overhead rule)
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "stabilize"))
import common as independent  # noqa: E402

check = Checks("REALRUN PAGES")
DIST_TOL_M = 0.0015            # the route rounds to 0.1 mm; the scene file's boxes are to 0.1 mm
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "realruns" / "data"
RUNS = ["duck/ch24-s2/run-20261202-150710", "duck/ch3-s2/run-20261202-162935"]
TOUCH = "duck/ch31-s304-probe-4d212a/run-20261204-172459"
PINS = "window.miniview.internals.adapter.found()"
# the route gives the places to the millimetre (5e-4 m per component at most); turned back through the epoch's rotation that is at most
# sqrt(2) * 5e-4 per component of the map frame's belief
ROUNDED = 7.1e-4
# the belief the run recorded (map frame) at the tick whose time is t
AT_TICK = "(t) => { const fr = window.miniview.internals.M.fr, k = fr.t.findIndex((x) => Math.abs(x - t) < 1e-6); return k < 0 ? null : fr.belief[k] && [fr.belief[k][0], fr.belief[k][1]]; }"


def close(a, b, tol):
    return a is not None and b is not None and len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    shutil.copytree(FIXTURES, data)
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    got = {key: get(base, f"/api/v1/runs/{key}/anomalies")[1] for key in RUNS}
    ch24 = [(a["anomaly"], a["t"], a["where"].get("belief")) for a in got[RUNS[0]].get("found", [])]
    check("ch24-s2's analysis (the control): the odometry over the run, and a near miss to door_n at 44.338 s placed at (0.985, 0.939)",
          ch24 == [("odometry_scale", 0.142, None), ("near_miss", 44.338, [0.985, 0.939])], ch24)
    with sync_playwright() as p:
        b = launch(p)
        for key in RUNS:
            name = key.split("/")[1]
            placed = sorted((a for a in got[key].get("found", []) if a["where"].get("belief") or a["where"].get("truth")), key=lambda a: a["t"])
            check(f"{name}: the analysis answered, with at least one finding that has a place (the control)", got[key].get("available") is True and placed,
                  [(a["anomaly"], a["t"]) for a in got[key].get("found", [])])
            pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
            logs = []
            pg.on("console", lambda m: logs.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: logs.append(str(e)))
            boot(pg, f"{base}/web/three/#scene={name}&run={key}&view=top", "window.miniview !== undefined", 30000)
            pg.wait_for_function("window.miniview.state().run !== null", timeout=60000)
            try:
                pg.wait_for_function(f"({PINS} || {{ pins: [] }}).pins.length === {len(placed)}", timeout=30000)
            except Exception:
                pass
            recorded = pg.evaluate("(window.miniview.internals.M.run.streams.find((s) => s.id === 'anomalies') || {}).missing")
            check(f"{name}: the run recorded no anomaly of its own (the control: the case the synthetic runs missed)", recorded is True, recorded)
            w = pg.evaluate(PINS) or {}
            check(f"must fail: {name}: every finding with a place is pinned, and the pins are shown", len(w.get("pins") or []) == len(placed) and w.get("visible") is True,
                  (len(w.get("pins") or []), len(placed), w.get("visible")))
            pw = sorted(w.get("pins") or [], key=lambda q: q["t"])
            check(f"must fail: {name}: in the world frame each square is the route's belief and each ring its truth",
                  all(q["anomaly"] == a["anomaly"] and close(q["belief"], a["where"].get("belief"), 1e-6) and close(q["truth"], a["where"].get("truth"), 1e-6)
                      for a, q in zip(placed, pw)), [(q["anomaly"], q["belief"], q["truth"], a["where"]) for a, q in zip(placed, pw)])
            pg.evaluate("window.miniview.setFrame('map')")
            pg.wait_for_timeout(300)
            pm = sorted((pg.evaluate(PINS) or {}).get("pins") or [], key=lambda q: q["t"])
            rows = [(q["anomaly"], q["belief"], pg.evaluate(AT_TICK, a["where"].get("t")), q["truth"]) for a, q in zip(placed, pm)]
            check(f"must fail: {name}: in the map frame each square is the belief the robot recorded at the places' tick (`where.t`), and there is no ring",
                  len(pm) == len(placed) and all(close(bq, rec, ROUNDED) and tr is None for _, bq, rec, tr in rows), rows)
            pg.evaluate("window.miniview.setFrame('world')")
            pg.evaluate(f"window.miniview.setTime({placed[0]['t'] + 0.5})")
            pg.wait_for_timeout(400)
            over = pg.evaluate("[...document.querySelectorAll('#inspBody .kv')].filter((r) => { const v = r.querySelector('.v').getBoundingClientRect(), b = r.getBoundingClientRect();"
                               " return v.height > 0 && (v.bottom > b.bottom + 1 || v.top < b.top - 1); }).map((r) => r.textContent.slice(0, 60))")
            check(f"must fail: {name}: no value in the Moment tab runs over its row (a long one wraps inside it)", over == [], over)
            order = pg.evaluate("[...document.querySelectorAll('#inspBody .sec')].map((s) => s.dataset.sec)")
            check(f"must fail: {name}: the Moment tab has the belief, the truth and the error (the nearest obstacle) before the signals",
                  'ig' in order and all(k in order and order.index(k) < order.index('ig') for k in ('ib', 'it', 'ie')), order)
            row = pg.evaluate("document.querySelector('#tree .row[data-id=\"anomalies\"] .meta')?.textContent")
            n_all = len(got[key].get("found", []))
            check(f"must fail: {name}: the outliner counts what the found lane counts ({n_all} found)", row == f"{n_all} found"
                  and pg.evaluate("document.getElementById('flname')?.textContent.trim()") == f"Found {n_all}", row)
            tp = get(base, f"/api/v1/runs/{key}/tightest")[1]["tightest"]
            pg.wait_for_selector("#inspBody .tp-go", timeout=30000)
            pg.evaluate("window.miniview.setTime(0)")
            pg.wait_for_timeout(300)
            pg.click("#inspBody .tp-go")
            pg.wait_for_timeout(300)
            now = pg.evaluate("window.miniview.state().t")
            check(f"must fail: {name}: the Tightest point's button goes to it ({tp['t']} s)", abs(now - tp["t"]) < 1e-9, now)
            rows = dict(pg.evaluate("[...document.querySelectorAll('#inspBody [data-sec=\"ix\"] .kv')].map((r) => [r.querySelector('.k').textContent, r.querySelector('.v').textContent])"))
            s = tp["split"]
            want = {"Obstacle": tp["obstacle"], "Plan's clearance": f"{s['plan_m']:.3f}", "Lost to following": f"{s['following_m']:.3f}",
                    "Lost to localization": f"{s['localization_m']:.3f}", "Truth's clearance": f"{s['truth_m']:.3f}"}
            check(f"must fail: {name}: the section gives the route's split (plan, following, localization, truth)",
                  all(rows.get(k, "").replace("−", "-") == v for k, v in want.items()), (rows, want))
            check(f"... {name}: no console error", not logs, logs[:3])
            pg.context.close()
        # the first real recorded touch (item 6): the duck started beside ch31's hidden box, its jaw on it from before the run file began, so the run
        # has the contact's exit and no enter; the lane, the Moment and the map must still show it, from the exit's time less its duration
        name = TOUCH.split("/")[1]
        ev = get(base, f"/api/v1/runs/{TOUCH}/events?kinds=contact")[1]
        ex = [e["contact"] for e in ev if e["contact"]["phase"] == "exit"]
        check(f"{name}: the run recorded one contact exit, jaw_soft off hidden after 10.145 s, and no enter (the control)",
              len(ev) == 1 and len(ex) == 1 and ex[0]["part"] == "jaw_soft" and ex[0]["obstacle"] == "hidden" and ex[0]["duration_s"] == 10.145, ev)
        pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
        logs = []
        pg.on("console", lambda m: logs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(str(e)))
        boot(pg, f"{base}/web/three/#scene={name}&run={TOUCH}&view=top", "window.miniview !== undefined", 30000)
        pg.wait_for_function("window.miniview.state().run !== null", timeout=60000)
        pg.evaluate("window.miniview.setTime(3.6)")
        pg.wait_for_timeout(400)
        bars = pg.evaluate("[...document.querySelectorAll('#plane .pb.contact')].map((b) => +b.dataset.from)")
        begun = ex[0]["t"] - ex[0]["duration_s"]
        check(f"must fail: {name}: the problems lane has the touch, from the exit's moment less its duration ({begun:.3f} s)",
              len(bars) == 1 and abs(bars[0] - begun) < 1e-9, bars)
        touch = pg.evaluate("[...document.querySelectorAll('#inspBody .kv.problem')].map((r) => r.textContent)")
        check(f"must fail: {name}: the Moment at 3.6 s says the touch in force", any("jaw_soft" in r and "hidden" in r for r in touch), touch)
        marks = (pg.evaluate("window.miniview.internals.adapter.problems()") or {}).get("contacts") or []
        check(f"must fail: {name}: the map has the touch's X where it was deepest (deep_pos)",
              len(marks) == 1 and marks[0]["from"] == "pos" and close(marks[0]["at"], ex[0]["deep_pos"][:2], 1e-9), marks)
        pg.wait_for_selector("#inspBody [data-sec='ix'] .kv", timeout=30000)
        plan = pg.evaluate("[...document.querySelectorAll('#inspBody [data-sec=\"ix\"] .kv.na')].map((r) => r.textContent)")
        check(f"must fail: {name}: no plan in force at its tightest point: said so, for the plan's clearance and the cross-track error (not a 0)",
              sum("no plan in force there" in r for r in plan) == 2, plan)
        check(f"... {name}: no console error", not logs, logs[:3])
        pg.context.close()

        # ---- the clearance lane on real runs (stage 3's open item: this was a script, not a gate) ------------------------------------------------
        for key in RUNS:
            name = key.split("/")[1]
            boxes = json.loads((FIXTURES / "scenes" / name / "scene.json").read_text())["boxes"]
            obs = [{"name": x["name"], "cx": x["cx"], "cy": x["cy"], "hx": x["hx"], "hy": x["hy"], "yaw": x["yaw"]} for x in boxes if x["z0"] < independent.OVERHEAD_M]
            route = get(base, f"/api/v1/runs/{key}/clearance")[1]
            pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
            logs = []
            pg.on("pageerror", lambda e: logs.append(str(e)))
            boot(pg, f"{base}/web/three/#scene={name}&run={key}&view=top", "window.miniview !== undefined", 30000)
            pg.wait_for_function("window.miniview.state().run !== null && window.miniview.clearance().min !== null", timeout=60000)
            truth = pg.evaluate("(() => { const fr = window.miniview.internals.M.fr; return fr.t.map((t, k) => fr.truth[k] ? [Math.round(t * 1000) / 1000, fr.truth[k][0], fr.truth[k][1]] : null).filter(Boolean); })()")
            at = {tt: (x, y) for tt, x, y in truth}
            bad, n = [], 0
            for tt, c, k in zip(route.get("t", []), route.get("clearance_m", []), route.get("obstacle", [])):
                if tt not in at:
                    bad.append((tt, "no truth on the page"))
                    continue
                d, nm = independent.nearest_obstacle(*at[tt], independent.obstacles([{**o, "floor": False, "z0": 0.0} for o in obs]))
                n += 1
                second = sorted(independent.point_to_box(*at[tt], o["cx"], o["cy"], o["hx"], o["hy"], o["yaw"]) for o in obs)[1]
                if abs(c - d) > DIST_TOL_M or (route["obstacles"][k] != nm and second - d > DIST_TOL_M):
                    bad.append((tt, c, route["obstacles"][k], round(d, 4), nm))
            check(f"must fail: {name}: every sample of the clearance route is the truth's distance to the nearest box of its scene, by independent geometry, "
                  f"within {DIST_TOL_M * 1000} mm and the same obstacle (where no other is as near)",
                  route.get("available") is not False and n == len(truth) > 100 and not bad, (n, len(truth), bad[:5]))
            k = min(range(len(route["t"])), key=lambda j: route["clearance_m"][j])
            mn = pg.evaluate("window.miniview.clearance().min")
            check(f"must fail: {name}: the lane's minimum is the route's: {route['clearance_m'][k]:.3f} m to {route['obstacles'][route['obstacle'][k]]} at {route['t'][k]:.2f} s",
                  mn["t"] == route["t"][k] and mn["value"] == route["clearance_m"][k] and mn["obstacle"] == route["obstacles"][route["obstacle"][k]], (mn, k))
            check(f"... {name}: no console error", not logs, logs[:3])
            pg.context.close()
        b.close()
    httpd.shutdown()

check.done()
