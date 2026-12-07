"""The found lane (the replay's stage 4), in headless Chromium: under the Alarms lane, what the analysis found in the run (the `anomalies` route, RFC-0019 section
3.2), told apart from the alarms the run recorded: a hollow mark in the severity's colour with its glyph at the finding's start, a bar to its end, a button a
click or Enter seeks with, a tooltip with the detector and version; the Moment tab lists the findings in force at the playhead. With nothing found the lane says
how many detectors ran; without an answer it says why. On the map each finding is a hollow square where the robot believed it was and, in the world frame,
a ring where it was, taken back to the map frame through the epoch; dimmed until the playhead reaches it, a click on it seeks, the detectors' switches
draw them again. A live run's findings arrive when it ends. Phone width, no console errors.
Run: cd apps/observatory && uv run python tests/test_found_pages.py"""

import json
import math
import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, get, make_run, serve, tick
from observatory.shots import launch

check = Checks("FOUND PAGES")
SCENE = {"id": "room", "name": "A room", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
# a wall whose near face is y = 0.45: the clearance at (x, y) is 0.45 - y
LAYOUT = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True}]}
RGB = "(name) => { const e = document.createElement('i'); e.style.color = `var(--${name})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }"
HOOK = "window.miniview.found"


def walk(k):
    """The truth's y at tick k (t = 1.0 + 0.1 k): toward the wall, 0.086 m from it at ticks 12 and 13 (2.2 and 2.3 s: under the near miss line, 0.090 m,
    over the radius, 0.08 m), then away."""
    return 0.364 if k in (12, 13) else 0.05 + 0.02 * k if k < 12 else 0.30 - 0.02 * (k - 13)


def ticks(n=30):
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, walk(k), 0.0], truth=[0.1 * k, walk(k), 0.0], cmd=[0.3, 0.0], depth=[]) for k in range(n)]      # the belief is the truth: only the near miss


ALERT = {"event": "anomaly", "anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor", "detector": "proximity_alert", "version": 1,
         "summary": "proximity alert enter", "values": {"phase": "enter", "obstacle": "wall", "clearance_m": 0.12, "alert_m": 0.13, "truth_t": 101.9}, "margin": 0.01,
         "truth": [1.1, 0.33]}


def records(tk, *more, epoch=(0.0, 0.0, 0.0)):
    end = (tk[-1][0] + 0.05, "end", {"verdict": "timeout"})
    return sorted([(0.0, "epoch", {"map_to_world": list(epoch)}), *tk, *more, end], key=lambda r: r[0])


EPOCH = (0.5, 0.2, 0.3)


def to_map(x, y):
    """A world point in the map of a run whose epoch is EPOCH."""
    ox, oy, yaw = EPOCH
    c, s = math.cos(yaw), math.sin(yaw)
    return [c * (x - ox) + s * (y - oy), -s * (x - ox) + c * (y - oy)]


def apart_ticks(n=30, dy=-0.25):
    """ticks() with the belief a steady 25 cm short of the truth in y (under belief_vs_truth's lines: no change, p95 under 0.35 m): the near miss's
    two places apart, by more than the pins' size on the screen."""
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, walk(k) + dy, 0.0], truth=[0.1 * k, walk(k), 0.0], cmd=[0.3, 0.0], depth=[]) for k in range(n)]


EPOCH2 = (0.3, -0.1, 0.2)


def walk2(k):
    """walk(), with the near miss three ticks long and its closest approach at its last (tick 14, 2.4 s; clearance 0.088, 0.087, 0.084 m)."""
    return {12: 0.362, 13: 0.363, 14: 0.366}.get(k, 0.05 + 0.02 * k if k < 12 else 0.30 - 0.02 * (k - 14))


def map2(x, y):
    ox, oy, yaw = EPOCH2
    c, s = math.cos(yaw), math.sin(yaw)
    return [c * (x - ox) + s * (y - oy), -s * (x - ox) + c * (y - oy)]


def reanchored_ticks(n=30, at=2.35):
    """walk2 with the map re-anchored at 2.35 s (EPOCH2 from then): the belief is the truth in the world throughout, its map coordinates jump."""
    out = []
    for k in range(n):
        t, x, y = round(1.0 + 0.1 * k, 3), 0.1 * k, walk2(k)
        b = [x, y, 0.0] if t < at else [*map2(x, y), -EPOCH2[2]]
        out.append(tick(t, 0.1 * k, belief=b, truth=[x, y, 0.0], cmd=[0.3, 0.0], depth=[]))
    return out


def edge_ticks(n=30, at=2.3999):
    """walk2 with tick 14 at 2.3996 s and the map re-anchored at 2.3999 s, 0.3 ms after it: the near miss's places are from tick 14, under the
    first epoch (rounded to the millisecond, 2.4 s would be under the second)."""
    out = []
    for k in range(n):
        t, x, y = (2.3996 if k == 14 else round(1.0 + 0.1 * k, 3)), 0.1 * k, walk2(k)
        b = [x, y, 0.0] if t < at else [*map2(x, y), -EPOCH2[2]]
        out.append(tick(t, 0.1 * k, belief=b, truth=[x, y, 0.0], cmd=[0.3, 0.0], depth=[]))
    return out


def turned_ticks(n=30):
    """ticks() with the belief in the map of EPOCH: the same place in the world, so still only the near miss."""
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[*to_map(0.1 * k, walk(k)), -EPOCH[2]], truth=[0.1 * k, walk(k), 0.0], cmd=[0.3, 0.0], depth=[]) for k in range(n)]


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    lay = Path(tmp) / "layout.json"
    lay.write_text(json.dumps(LAYOUT))
    os.environ["OBSERVATORY_LAYOUT"] = str(lay)
    cat = catalog(data)
    cat.put_scene(SCENE)
    alert = (2.0, "event", {"kind": "anomaly", "text": "anomaly proximity_alert: enter", "notable": True, "t_src": 2.0, "raw": ALERT})
    make_run(data, "duck/room/near1", records(ticks(), alert))
    make_run(data, "duck/room/turned1", records(turned_ticks(), epoch=EPOCH))
    make_run(data, "duck/room/apart1", records(apart_ticks()))
    make_run(data, "duck/room/edge1", records(edge_ticks(), (2.3999, "epoch", {"map_to_world": list(EPOCH2)})))
    make_run(data, "duck/room/reanchored1", records(reanchored_ticks(), (2.35, "epoch", {"map_to_world": list(EPOCH2)})))
    make_run(data, "duck/room/clean1", records([tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, 0.0, 0.0], truth=[0.1 * k, 0.0, 0.0], cmd=[0.3, 0.0], depth=[])
                                                for k in range(20)]))
    # a live run, written before the server starts (so the catalog has it), its first five ticks only: the rest and its end come below
    tk = ticks()
    rec = make_run(data, "duck/room/live1", [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}), *tk[:5]], close=False)
    httpd, base = serve(cat, follow=True)
    api = lambda p: get(base, "/api/v1" + p)[1]        # noqa: E731
    near1 = api("/runs/duck/room/near1/anomalies")
    turned1 = api("/runs/duck/room/turned1/anomalies")
    apart1 = api("/runs/duck/room/apart1/anomalies")
    edge1 = api("/runs/duck/room/edge1/anomalies")
    reanchored1 = api("/runs/duck/room/reanchored1/anomalies")

    def ready(page, t=60000):
        page.wait_for_function("window.__ready === true", timeout=t)

    def until(page, js, t=4000):
        try:
            page.wait_for_function(js, timeout=t)
        except Exception:
            pass

    def call(page, js):
        page.evaluate("window.__ready = false")
        r = page.evaluate(js)
        ready(page)
        return r

    def probe(page, js):
        try:
            return page.evaluate(js)
        except Exception as e:
            return {"error": str(e)[:120]}

    def open_page(b, run, width=1600, height=1000):
        page = b.new_context(viewport={"width": width, "height": height}, color_scheme="dark").new_page()
        page.logs = []
        page.on("console", lambda m: page.logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text and "GL Driver Message" not in m.text else None)
        page.on("pageerror", lambda e: page.logs.append(f"pageerror: {e}"))
        boot(page, f"{base}/web/three/#scene=room&run=duck/room/{run}&view=top", "window.miniview !== undefined", 30000)
        ready(page)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        page.evaluate("window.miniview.whenLoaded()")
        until(page, f"!!{HOOK} && {HOOK}().visible === true && {HOOK}().available !== null")
        return page

    fd = lambda page: probe(page, f"{HOOK}()") or {}        # noqa: E731
    phx = lambda page: page.evaluate("(() => { const r = document.getElementById('ph').getBoundingClientRect(); return r.left + r.width / 2; })()")        # noqa: E731
    near = lambda a, b, tol=1.5: a is not None and b is not None and abs(a - b) <= tol        # noqa: E731
    PINS = "window.miniview.internals.adapter.found()"
    pins = lambda page: probe(page, PINS) or {}        # noqa: E731
    close = lambda a, b, tol=2e-3: a is not None and b is not None and all(abs(x - y) <= tol for x, y in zip(a, b))        # noqa: E731
    rgb = lambda c: [int(v) for v in c[c.index("(") + 1:-1].replace(",", " ").split()[:3]]        # noqa: E731
    like = lambda got, want: isinstance(got, list) and all(abs(g - w) < 45 for g, w in zip(got, want))        # noqa: E731

    with sync_playwright() as p:
        b = launch(p)
        page = open_page(b, "near1")
        warn = page.evaluate(f"({RGB})('status-warn')")
        surface = page.evaluate(f"({RGB})('surface-2')")
        f = fd(page)
        check("the route found the near miss, 2.2 to 2.3 s, minor (the control)", [(a["anomaly"], a["t"], a["t_end"], a["severity"]) for a in near1.get("found", [])]
              == [("near_miss", 2.2, 2.3, "minor")], near1.get("found"))
        check("the page opens with no errors", not page.logs, page.logs)
        check("must fail: the found lane is shown under the Alarms lane, labelled `Found 1`",
              f.get("visible") is True and f.get("available") is True and f.get("label") == "Found 1"
              and probe(page, "(() => { const a = document.getElementById('alane').getBoundingClientRect(), f = document.getElementById('flane').getBoundingClientRect(), p = document.getElementById('plane').getBoundingClientRect(); return a.bottom <= f.top + 0.5 && (document.getElementById('plane').hidden || f.bottom <= p.top + 0.5); })()") is True, f)
        mk = (f.get("marks") or [{}])[0]
        check("must fail: one mark, the near miss, at 2.2 s: where the ruler puts 2.2 s", len(f.get("marks") or []) == 1 and mk.get("anomaly") == "near_miss" and mk.get("t") == 2.2
              and near(mk.get("rect", {}).get("x"), (call(page, "window.miniview.setTime(2.2)"), phx(page))[1]), (mk, phx(page)))
        check("must fail: told apart from a recorded alarm: hollow (the surface inside, not the colour), in the warn colour of a minor one, with its glyph and words",
              "fd" in mk.get("cls", "") and " al " not in f" {mk.get('cls', '')} " and mk.get("color") == warn and mk.get("fill") == surface
              and "minor anomaly found by the analysis" in (mk.get("aria") or "") and "near_miss at 2.20 s" in (mk.get("aria") or ""), (mk, warn, surface))
        alarms = probe(page, "[...document.querySelectorAll('#alane .mk.al')].length")
        check("must fail: the harness' proximity alert stays in the Alarms lane, as recorded, and is not in the found lane", alarms == 1
              and all(m["anomaly"] != "proximity_alert" for m in f.get("marks") or []), (alarms, f.get("marks")))
        sp = (f.get("spans") or [{}])[0]
        x22, x23 = mk.get("rect", {}).get("x"), (call(page, "window.miniview.setTime(2.3)"), phx(page))[1]
        check("must fail: a bar from its start to its end (2.2 to 2.3 s)", len(f.get("spans") or []) == 1 and near(sp.get("left"), x22) and near(sp.get("right"), x23), (sp, x22, x23))
        check("must fail: the mark is a button in the tab order", mk.get("role") == "button" and mk.get("tabindex") == "0", mk)
        call(page, "window.miniview.setTime(1.0)")
        page.click("#flane .mk.fd", timeout=3000)
        until(page, "Math.abs(window.miniview.state().t - 2.2) < 1e-3")
        check("must fail: a click on it seeks to its start", abs(page.evaluate("window.miniview.state().t") - 2.2) < 1e-3, page.evaluate("window.miniview.state().t"))
        call(page, "window.miniview.setTime(1.0)")
        page.focus("#flane .mk.fd", timeout=3000)
        page.keyboard.press("Enter")
        until(page, "Math.abs(window.miniview.state().t - 2.2) < 1e-3")
        check("must fail: Enter on the focused mark seeks too", abs(page.evaluate("window.miniview.state().t") - 2.2) < 1e-3, page.evaluate("window.miniview.state().t"))
        page.hover("#flane .mk.fd", timeout=3000)
        tip = probe(page, "document.querySelector('.tip:not([hidden]), #tip:not([hidden])')?.textContent || ''")
        check("must fail: its tooltip says what, when, how bad and which detector found it", all(w in (tip or "") for w in ("2.20–2.30 s", "near_miss", "0.086 m from wall", "found by near_miss version 1")), tip)
        call(page, "window.miniview.setTime(2.3)")
        mo = dict(fd(page).get("moment") or [])
        check("must fail: at 2.3 s the Moment tab lists it: the anomaly, its severity, the detector and version, from and to", mo.get("Anomaly") == "near_miss" and mo.get("Severity", "").strip().endswith("minor")
              and mo.get("Found by") == "near_miss version 1" and mo.get("From") == "2.20" and mo.get("To") == "2.30", mo)
        call(page, "window.miniview.setTime(2.5)")
        check("must fail: after its end it is not listed", fd(page).get("moment") == [], fd(page).get("moment"))

        # ---- on the map: a hollow square at the belief, a ring at the truth -------------------------------------------------------------
        nm = near1["found"][0]
        pw = pins(page)
        pin = (pw.get("pins") or [{}])[0]
        check("must fail: in the world frame the near miss is pinned where the analysis says: the belief and the truth, at 2.2 s, shown",
              pw.get("visible") is True and len(pw.get("pins") or []) == 1 and pin.get("anomaly") == "near_miss" and pin.get("t") == 2.2
              and close(pin.get("belief"), nm["where"]["belief"]) and close(pin.get("truth"), nm["where"]["truth"]), (pw, nm["where"]))
        check("must fail: they are not the recorded alarms' pins (those stay the harness' alert)", all(q.get("source") != "analysis" for q in probe(page, "window.miniview.internals.adapter.anomalies()")["pins"]))
        call(page, "window.miniview.setTime(1.0)")
        before = pins(page).get("pins") or [{}]
        call(page, "window.miniview.setTime(2.5)")
        after = pins(page).get("pins") or [{}]
        check("must fail: dimmed before the playhead reaches it, at full strength after", before[0].get("past") is False and after[0].get("past") is True, (before, after))
        call(page, "window.miniview.setFrame('map')")
        pm = pins(page)
        check("must fail: in the map frame the square stays and the ring goes (the truth is not drawn there)",
              len(pm.get("pins") or []) == 1 and close(pm["pins"][0].get("belief"), nm["where"]["belief"]) and pm["pins"][0].get("truth") is None, pm)
        warn_c = rgb(warn)
        xy = probe(page, f"window.miniview.internals.adapter.project({[*nm['where']['belief'], 0.05]})")
        edge = [probe(page, f"window.miniview.internals.adapter.pixelAt({xy[0] + d}, {xy[1]})") for d in (-9, -8, -7, 7, 8, 9)]      # the 22 px square's sides: 6.2 to 9.6 px from its centre (stroke 4 to 14 of 64) if isinstance(xy, list) else []
        mid = probe(page, f"window.miniview.internals.adapter.pixelAt({xy[0]}, {xy[1]})") if isinstance(xy, list) else None
        check("must fail: drawn hollow: the warn colour on its sides, not in its middle (a recorded alarm's pin is a filled dot)",
              sum(like(e, warn_c) for e in edge) >= 2 and not like(mid, warn_c), (edge, mid, warn_c))
        call(page, "window.miniview.setFrame('world')")
        call(page, "window.miniview.setTime(1.0)")
        xy = probe(page, f"window.miniview.internals.adapter.project({[*nm['where']['belief'], 0.05]})")
        if isinstance(xy, list):
            page.mouse.click(xy[0] + 5, xy[1])
        until(page, "Math.abs(window.miniview.state().t - 2.2) < 0.06")
        check("must fail: a click on the square seeks to the finding", abs(page.evaluate("window.miniview.state().t") - 2.2) < 0.06, (xy, page.evaluate("window.miniview.state().t")))
        sel = probe(page, "(() => { const s = window.miniview.state().selection, el = document.getElementById('inspBody'); return { s, tab: window.miniview.state().panels?.tab ?? null, text: el ? el.textContent : '' }; })()") or {}
        s = sel.get("s") or {}
        # near1's finding is drawn on the run's tightest point (belief = truth = the closest approach): the click selects the tightest point, the one mark
        # with no other on the map; the finding is in the Moment tab at that moment. A finding apart from it is selected by its click (apart1, below)
        check("must fail: where the finding sits on the tightest point, the click selects the tightest point, at the finding's time",
              s.get("kind") == "pin" and s.get("pin") == "tightest" and abs((s.get("t") or 0) - 2.2) < 1e-6, sel)
        rows = probe(page, "(() => ({ loose: document.querySelectorAll('#inspBody > .kv').length, "
                           "inside: [...document.querySelectorAll('#inspBody .sec .ibody .kv')].map((r) => r.textContent) }))()") or {}
        check("must fail: the pin's own rows (clearance, obstacle) are in its Selection section, which folds them, not loose below it",
              rows.get("loose") == 0 and any(r.startswith("Clearance") for r in rows.get("inside", [])), rows)
        lg = probe(page, "[...document.querySelectorAll('#legend span')].map((e) => [e.textContent, e.querySelector('i').className])")
        page.click("#tabMoment")           # the click left the inspector on the Selection tab, as a click on a robot or a cell does
        call(page, "window.miniview.setTime(2.1)")
        prob = probe(page, "[...document.querySelectorAll('#inspBody .kv.problem')].map((r) => r.textContent)")
        check("must fail: inside the alert (entered at 2.0 s, no exit yet) the Moment section says so: the distance, the obstacle, from when",
              isinstance(prob, list) and len(prob) == 1 and "Alert" in prob[0] and "inside 0.130 m, wall" in prob[0] and "2.00 to the end" in prob[0], prob)
        check("must fail: the legend keys the square", ["Found by the analysis", "sq"] in (lg or []), lg)
        check("... and no console error", not page.logs, page.logs)

        # ---- a run whose map is turned against the world: the square goes back through the epoch --------------------------------------
        tn = turned1.get("found") or [{}]
        check("the turned run's near miss is the same, in the world (the control)", [(a["anomaly"], a["t"]) for a in tn] == [("near_miss", 2.2)]
              and close(tn[0]["where"]["belief"], nm["where"]["belief"]), tn)
        tp = open_page(b, "turned1")
        until(tp, f"({PINS} || {{ pins: [] }}).pins.length === 1", 10000)
        tw = (pins(tp).get("pins") or [{}])[0]
        call(tp, "window.miniview.setFrame('map')")
        tm = (pins(tp).get("pins") or [{}])[0]
        check("must fail: in the world frame its square is at the world belief; in the map frame at the belief the robot recorded (the map's own)",
              close(tw.get("belief"), tn[0]["where"]["belief"]) and close(tm.get("belief"), to_map(*tn[0]["where"]["belief"]))
              and not close(tm.get("belief"), tw.get("belief"), 0.05), (tw, tm, to_map(*tn[0]["where"]["belief"])))
        check("... and no console error", not tp.logs, tp.logs)
        tp.close()

        # ---- a run whose belief is 5 cm off the truth: the line between the square and the ring; dimmed before the playhead -----------------
        ap = apart1.get("found") or [{}]
        check("the apart run finds only the near miss, its belief 25 cm short of its truth (the control)", [(a["anomaly"], a["t"]) for a in ap] == [("near_miss", 2.2)]
              and close(ap[0]["where"]["belief"], [ap[0]["where"]["truth"][0], ap[0]["where"]["truth"][1] - 0.25], 2e-3), ap)
        aq = open_page(b, "apart1")
        until(aq, f"({PINS} || {{ pins: [] }}).pins.length === 1", 10000)
        call(aq, "window.miniview.setTime(3.8)")
        check("must fail: on a run that recorded no anomaly of its own the found pins are still shown (the layer is theirs too)", pins(aq).get("visible") is True, pins(aq))
        bw, tw2 = ap[0]["where"]["belief"], ap[0]["where"]["truth"]
        px = lambda pg, x, y: probe(pg, f"window.miniview.internals.adapter.pixelAt({x}, {y})")        # noqa: E731
        b_xy = probe(aq, f"window.miniview.internals.adapter.project({[*bw, 0.05]})")
        t_xy = probe(aq, f"window.miniview.internals.adapter.project({[*tw2, 0.05]})")
        mid = [(b_xy[0] + t_xy[0]) / 2, (b_xy[1] + t_xy[1]) / 2] if isinstance(b_xy, list) and isinstance(t_xy, list) else None
        line = [px(aq, mid[0] + d, mid[1]) for d in (-1, 0, 1)] if mid else []
        off = px(aq, mid[0] + 12, mid[1]) if mid else None
        # a 1 px line is blended with the ground at its edges: a pixel of it is nearer the warn colour than the ground
        toward = lambda c: isinstance(c, list) and isinstance(off, list) and sum(abs(a - w) for a, w in zip(c, warn_c)) < sum(abs(a - g) for a, g in zip(c, off))        # noqa: E731
        check("must fail: in the world frame a line in the warn colour joins the square (the belief) to the ring (the truth): at their midpoint, not beside it",
              any(toward(c) for c in line) and not like(off, warn_c) and abs(b_xy[1] - t_xy[1]) > 25, (line, off, b_xy, t_xy))
        edge_now = [px(aq, b_xy[0] + d, b_xy[1]) for d in (-9, -8, 8, 9)] if isinstance(b_xy, list) else []
        call(aq, "window.miniview.setTime(1.0)")
        edge_later = [px(aq, b_xy[0] + d, b_xy[1]) for d in (-9, -8, 8, 9)] if isinstance(b_xy, list) else []
        ground = px(aq, b_xy[0] + 40, b_xy[1] + 40) if isinstance(b_xy, list) else None
        faint = [e for e in edge_later if isinstance(e, list) and not like(e, warn_c) and sum(abs(a - g) for a, g in zip(e, ground or [0, 0, 0])) > 30]
        check("must fail: before the playhead reaches it the square is dimmed: its sides neither the full warn colour nor the ground, as they are once it is past",
              sum(like(e, warn_c) for e in edge_now) >= 2 and len(faint) >= 2, (edge_now, edge_later, ground))
        # the line between them dims with them (stage 2's open item: the lines were drawn once, at full strength, whatever the playhead)
        line_later = [px(aq, mid[0] + d, mid[1]) for d in (-1, 0, 1)] if mid else []
        to_warn = lambda cs: min((sum(abs(a - w) for a, w in zip(c, warn_c)) for c in cs if isinstance(c, list)), default=None)  # noqa: E731
        check("must fail: before the playhead reaches it the line is dimmed too: its nearest pixel to the warn colour is farther from it than once it is past",
              to_warn(line) is not None and to_warn(line_later) is not None and to_warn(line_later) > to_warn(line) + 30, (line, line_later))
        check("must fail: ... and still drawn, not gone: a pixel of it stands off the ground", any(
            isinstance(c, list) and isinstance(off, list) and sum(abs(a - g) for a, g in zip(c, off)) > 20 for c in line_later), (line_later, off))
        if isinstance(b_xy, list):
            aq.mouse.click(b_xy[0] + 4, b_xy[1])
        until(aq, "(window.miniview.state().selection || {}).pin === 'found'", 5000)
        sel = probe(aq, "(() => ({ s: window.miniview.state().selection, text: document.getElementById('inspBody').textContent }))()") or {}
        s = sel.get("s") or {}
        check("must fail: a click on a finding's square apart from the tightest point selects the finding: the Selection tab names what was found",
              s.get("kind") == "pin" and s.get("pin") == "found" and abs((s.get("t") or 0) - 2.2) < 1e-6 and "near_miss" in sel.get("text", ""), sel)
        aq.click("#tabMoment")
        ROW = "document.querySelector('#tree .row[data-id=\"anomalies\"]')"
        row = probe(aq, f"(() => {{ const r = {ROW}; return r && {{ missing: r.classList.contains('missing'), eye: !r.querySelector('.eye').disabled, meta: r.querySelector('.meta').textContent }}; }})()")
        check("must fail: the outliner's anomalies row is not `missing` while found pins are drawn: its switch works and it says what it holds (1 found)",
              isinstance(row, dict) and row.get("missing") is False and row.get("eye") is True and row.get("meta") == "1 found", row)
        aq.click("#tree .row[data-id='anomalies'] .eye", timeout=3000)
        hid = pins(aq).get("visible")
        aq.click("#tree .row[data-id='anomalies'] .eye", timeout=3000)
        check("must fail: and its switch hides the found pins and shows them again", hid is False and pins(aq).get("visible") is True, (hid, pins(aq).get("visible")))
        check("... and no console error", not aq.logs, aq.logs)
        aq.close()

        # ---- the map re-anchored between a finding's start and the tick its places are from: the square goes back through the later epoch ----
        ra = reanchored1.get("found") or [{}]
        check("the re-anchored run's near miss starts at 2.2 s, its places from 2.4 s, after the epoch that starts at 2.35 s (the control)",
              [(a["anomaly"], a["t"], a["where"].get("t")) for a in ra] == [("near_miss", 2.2, 2.4)] and close(ra[0]["where"]["belief"], [1.4, 0.366]), ra)
        rp = open_page(b, "reanchored1")
        until(rp, f"({PINS} || {{ pins: [] }}).pins.length === 1", 10000)
        call(rp, "window.miniview.setFrame('map')")
        rm = (pins(rp).get("pins") or [{}])[0]
        call(rp, "window.miniview.setTime(2.4)")
        rec_b = probe(rp, "window.miniview.state().belief_map")
        check("must fail: in the map frame the square is where the robot's map had it at 2.4 s (the epoch then, not the one at the finding's start)",
              close(rm.get("belief"), map2(1.4, 0.366)) and isinstance(rec_b, list) and close(rm.get("belief"), rec_b[:2], 2e-3), (rm, map2(1.4, 0.366), rec_b))
        check("... and no console error", not rp.logs, rp.logs)
        rp.close()
        eg = edge1.get("found") or [{}]
        check("the edge run's near miss has its places from 2.3996 s, exactly (not rounded to 2.4, which is after the epoch at 2.3999 s) (the control)",
              [(a["anomaly"], a["where"].get("t")) for a in eg] == [("near_miss", 2.3996)], eg)
        ep = open_page(b, "edge1")
        until(ep, f"({PINS} || {{ pins: [] }}).pins.length === 1", 10000)
        call(ep, "window.miniview.setFrame('map')")
        em = (pins(ep).get("pins") or [{}])[0]
        check("must fail: an epoch 0.3 ms after the places' tick: the map frame's square is the belief recorded at that tick, under the epoch before",
              close(em.get("belief"), [1.4, 0.366]), (em, map2(1.4, 0.366)))
        check("... and no console error", not ep.logs, ep.logs)
        ep.close()

        # ---- the detectors: a switch each, this browser's choice ----------------------------------------------------------------------
        EXP = sorted(d for d, v in near1["detectors"].items() if not v["default"])
        DEF = [d for d, v in near1["detectors"].items() if v["default"]]
        ROWS = """[...document.querySelectorAll('.pop .det')].map((l) => ({ id: l.querySelector('input').dataset.det, on: l.querySelector('input').checked,
                   exp: !!l.querySelector('.exp'), n: l.querySelector('.n')?.textContent, title: l.title }))"""
        check("must fail: a Detectors button in the timeline's bar says how many run: 6, the default track", probe(page, "document.getElementById('detN').textContent") == str(len(DEF)),
              probe(page, "document.getElementById('detN').textContent"))
        geo = probe(page, """(() => { const r = (id) => document.getElementById(id).getBoundingClientRect(), d = r('detBtn'), l = r('flabel'), m = r('mlane');
          return { inLabel: document.getElementById('detBtn').parentElement.id, det: [d.left, d.top, d.right, d.bottom], label: [l.left, l.top, l.right, l.bottom],
                   bar: Math.max(...[...document.querySelectorAll('.tlopts > *')].map((e) => e.getBoundingClientRect().right)), lanes: m.left }; })()""") or {}
        check("must fail: on a wide screen the Detectors button is in the Found lane's label, inside it, and the bar's buttons stay in their column (left of the lanes)",
              geo.get("inLabel") == "flabel" and geo["det"][0] >= geo["label"][0] and geo["det"][2] <= geo["label"][2] + 0.5 and geo["det"][1] >= geo["label"][1] - 0.5
              and geo["det"][3] <= geo["label"][3] + 0.5 and geo["bar"] <= geo["lanes"], geo)
        page.click("#detBtn", timeout=3000)
        rows = probe(page, ROWS) or []
        check("must fail: its popover has a switch per detector (9): the default track on, the experimental ones off and tagged `experimental`",
              [r["id"] for r in rows] == list(near1["detectors"]) and all(r["on"] == (r["id"] in DEF) for r in rows)
              and sorted(r["id"] for r in rows if r["exp"]) == EXP and len(EXP) == 3, rows)
        nm = next((r for r in rows if r["id"] == "near_miss"), {})
        mo_row = next((r for r in rows if r["id"] == "missed_obstacle"), {})
        check("must fail: each row says what it found in this run (near_miss: 1) and its rule; an experimental one's tooltip says why it is off",
              nm.get("n") == "1" and near1["detectors"]["near_miss"]["rule"] in nm.get("title", "")
              and "Experimental, off unless switched on" in mo_row.get("title", "") and "not quiet" in mo_row.get("title", ""), (nm, mo_row))
        page.keyboard.press("Escape")
        GPU = ("(() => { const I = window.miniview.internals, a = I.adapter; a.setRun(I.M.run, I.M.fr); a.draw(true); "
               "return a.gpu(); })()")
        g1 = page.evaluate(GPU)
        g4 = [page.evaluate(GPU) for _ in range(3)][-1]
        check("must fail: the run built again three times holds no more on the GPU than built once (the dropped run's geometries and textures are freed)",
              g1.get("geometries", 0) > 0 and g4 == g1, (g1, g4))
        page.click("#detBtn", timeout=3000)
        page.uncheck(".pop [data-det='near_miss']", timeout=3000)
        until(page, f"{HOOK}().label === 'Found 0'", 10000)
        f_off = fd(page)
        check("must fail: near_miss switched off: the analysis is asked again without it, the lane has no mark and says one detector fewer ran, the button says 5 chosen",
              f_off.get("label") == "Found 0" and f_off.get("marks") == [] and f_off.get("text", "").startswith(f"Nothing found by {len(near1['ran']) - 1} detectors")
              and probe(page, "document.getElementById('detN').textContent") == "5", f_off)
        check("must fail: and its pin leaves the map", pins(page).get("pins") == [], pins(page))
        check("must fail: the choice is kept in this browser as a switch against the default (`rl.detectors`: near_miss false)",
              probe(page, "localStorage.getItem('rl.detectors')") == '{"near_miss":false}', probe(page, "localStorage.getItem('rl.detectors')"))
        open_rows = probe(page, ROWS) or []
        nm_open = next((r for r in open_rows if r["id"] == "near_miss"), {})
        check("must fail: the popover, still open, took the new answer: near_miss off with no count (it said 1), the focus still on its switch",
              nm_open.get("on") is False and nm_open.get("n") == "" and probe(page, "document.activeElement?.dataset?.det") == "near_miss", (nm_open, probe(page, "document.activeElement?.dataset?.det")))
        page.keyboard.press("Escape")
        page.reload()
        ready(page)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        until(page, f"{HOOK}().available !== null && {HOOK}().visible === true", 10000)
        check("must fail: and after a reload it still holds: near_miss off, nothing found", fd(page).get("label") == "Found 0"
              and probe(page, "document.getElementById('detN').textContent") == "5", fd(page))
        page.click("#detBtn", timeout=3000)
        page.check(".pop [data-det='missed_obstacle']", timeout=3000)
        until(page, "document.getElementById('detN').textContent === '6'", 10000)
        page.keyboard.press("Escape")
        page.click("#detBtn", timeout=3000)
        rows2 = probe(page, ROWS) or []
        mo2 = next((r for r in rows2 if r["id"] == "missed_obstacle"), {})
        check("must fail: an experimental one switched on is asked for and tried: here `not applied` (the run has no map snapshots), with the reason in its tooltip",
              mo2.get("on") is True and mo2.get("n") == "not applied" and "map snapshots" in mo2.get("title", "")
              and probe(page, "JSON.parse(localStorage.getItem('rl.detectors'))") == {"near_miss": False, "missed_obstacle": True}, (mo2, probe(page, "localStorage.getItem('rl.detectors')")))
        page.click(".pop [data-det-reset]", timeout=3000)
        until(page, f"{HOOK}().label === 'Found 1'", 10000)
        until(page, f"({PINS} || {{ pins: [] }}).pins.length === 1", 10000)
        check("must fail: and its pin is back on the map", len(pins(page).get("pins") or []) == 1, pins(page))
        check("must fail: `Back to the defaults` forgets the switches: the default track again, the near miss found again",
              fd(page).get("label") == "Found 1" and probe(page, "localStorage.getItem('rl.detectors')") is None
              and probe(page, "document.getElementById('detN').textContent") == str(len(DEF)), (fd(page).get("label"), probe(page, "localStorage.getItem('rl.detectors')")))
        page.evaluate("localStorage.setItem('rl.detectors', JSON.stringify({ gone_detector: true, near_miss: false }))")
        page.reload()
        ready(page)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        until(page, f"{HOOK}().available === true && {HOOK}().label === 'Found 0'", 10000)
        check("must fail: a stored switch for a detector the server does not have (refused, 400): dropped, the rest kept and asked with: near_miss off",
              fd(page).get("available") is True and fd(page).get("label") == "Found 0" and probe(page, "localStorage.getItem('rl.detectors')") == '{"near_miss":false}',
              (fd(page).get("text"), probe(page, "localStorage.getItem('rl.detectors')")))
        refused = [x for x in page.logs if "status of 400" in x]
        page.logs[:] = [x for x in page.logs if "status of 400" not in x]
        check("... the one refused ask is the browser's 400 line, nothing else", len(refused) == 1, refused)
        page.click("#detBtn", timeout=3000)
        page.click(".pop [data-det-reset]", timeout=3000)
        until(page, f"{HOOK}().label === 'Found 1'", 10000)
        page.click("#detBtn", timeout=3000)
        page.set_viewport_size({"width": 900, "height": 1000})
        until(page, "!document.querySelector('.pop')", 3000)
        moved = probe(page, "[!!document.querySelector('.pop'), document.getElementById('detBtn').parentElement.className]")
        page.set_viewport_size({"width": 1600, "height": 1000})
        until(page, "document.getElementById('detBtn').parentElement.id === 'flabel'", 3000)
        check("must fail: the window narrowed past 960 px with the popover open: the button moved to the bar and the popover closed (it hung where the button was)",
              moved == [False, "tlopts"] and probe(page, "document.getElementById('detBtn').parentElement.id") == "flabel", moved)
        check("... and no console error", not page.logs, page.logs)

        # ---- nothing found, and no answer --------------------------------------------------------------------------------------------
        cl = open_page(b, "clean1")
        fc = fd(cl)
        check("must fail: a run where nothing was found: the lane says so, with how many detectors ran, `Found 0`, no mark",
              fc.get("visible") is True and fc.get("label") == "Found 0" and fc.get("marks") == [] and fc.get("text", "").startswith(f"Nothing found by {len(near1['ran'])} detectors"), fc)
        os.environ["OBSERVATORY_LAYOUT"] = str(lay) + ".moved"         # a layout that cannot be read: the route answers that it is not available, and why
        br = open_page(b, "clean1")
        fb = fd(br)
        check("must fail: no answer: the lane says it is not available, and why", fb.get("visible") is True and fb.get("available") is False and "Not available" in fb.get("text", "")
              and "layout" in fb.get("text", ""), fb)
        br.click("#detBtn", timeout=3000)
        pop = probe(br, "(() => { const p = document.querySelector('.pop'); return p && { why: p.querySelector('.det-why')?.textContent, reset: !!p.querySelector('[data-det-reset]') }; })()")
        check("must fail: with no answer the Detectors popover still opens: why, and `Back to the defaults` (a stored switch can always be undone)",
              isinstance(pop, dict) and pop.get("reset") is True and "layout" in (pop.get("why") or ""), pop)
        br.keyboard.press("Escape")
        os.environ["OBSERVATORY_LAYOUT"] = str(lay)
        check("... and no console error", not cl.logs and not br.logs, (cl.logs, br.logs))

        # ---- a live run: its findings when it ends ----------------------------------------------------------------------------------------
        lv = open_page(b, "live1")
        f0 = fd(lv)
        lv.evaluate("(() => { const a = window.miniview.internals.adapter, sr = a.setRun.bind(a); window.__setRuns = 0; a.setRun = (...x) => { window.__setRuns++; return sr(...x); }; })()")
        AP = "window.miniview.internals.adapter.anomalies()"
        gl = []
        for k, t_ in enumerate((1.41, 1.42, 1.43)):
            raw = {"event": "anomaly", "anomaly": "stuck", "source": "monitor", "severity": "major", "summary": "stuck", "where": {"belief": [0.1, 0.2]}, "truth": [0.1, 0.25]}
            rec.add(t_, "event", {"kind": "anomaly", "text": "anomaly stuck (major)", "notable": True, "t_src": t_, "raw": raw})
            rec.flush()
            until(lv, f"({AP} || {{ pins: [] }}).pins.length === {k + 1}", 10000)
            gl.append(lv.evaluate("(() => { const a = window.miniview.internals.adapter; a.draw(true); return a.gpu().geometries; })()"))
        check("must fail: a live run records its own anomalies: each pin is drawn without building the run again (setRun not called)",
              lv.evaluate("window.__setRuns") == 0 and len(lv.evaluate(f"{AP}.pins")) == 3, (lv.evaluate("window.__setRuns"), lv.evaluate(f"{AP}.pins")))
        check("must fail: and the pins drawn again hold no more on the GPU (the ones they replace are freed)", gl[1] == gl[2], gl)
        for r in tk[5:]:
            rec.add(*r)
        rec.add(tk[-1][0] + 0.05, "end", {"verdict": "timeout"})
        rec.close()
        until(lv, f"{HOOK}().marks.length === 1", 20000)
        f1 = fd(lv)
        check("must fail: a live run: nothing in its first ticks, the near miss once it has ended (no reload)", f0.get("marks") == [] and [m["anomaly"] for m in f1.get("marks") or []] == ["near_miss"],
              (f0.get("text"), f1.get("marks")))
        check("... and no console error", not lv.logs, lv.logs)

        # ---- phone width ----------------------------------------------------------------------------------------------------------------
        ph = open_page(b, "near1", width=390, height=844)
        sw = ph.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth, innerWidth]")
        fp = fd(ph)
        r = probe(ph, "(() => { const q = document.getElementById('flane').getBoundingClientRect(); return { l: q.left, r: q.right, h: q.height }; })()") or {}
        check("must fail: at 390 px there is no sideways scroll, the found lane is on the screen with its mark", max(sw[:2]) <= sw[2] and fp.get("visible") is True and r.get("h", 0) > 0
              and r.get("r", 1e9) <= 390.5 and len(fp.get("marks") or []) == 1 and 0 <= fp["marks"][0]["rect"]["x"] <= 390, (sw, r, fp.get("marks")))
        db = probe(ph, "(() => { const q = document.getElementById('detBtn').getBoundingClientRect(); return { l: q.left, r: q.right, w: q.width }; })()") or {}
        check("must fail: and the Detectors button is on the screen there too (the lanes' labels are not)", db.get("w", 0) > 0 and db.get("l", -1) >= 0 and db.get("r", 1e9) <= 390.5, db)
        check("... and no console error", not ph.logs, ph.logs)
        b.close()
    httpd.shutdown()

check.done()
