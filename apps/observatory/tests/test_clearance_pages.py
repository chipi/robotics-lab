"""The clearance lane (the replay's stage 3), in headless Chromium: under the problems lane, the ground truth's clearance to the nearest obstacle over time as a
line (the `clearance` route, read against the run's layout), a line at the distance the run alerted at and one at the robot's radius, each with its word and value and
its source in a tooltip, the run's minimum marked with its value, obstacle and time (a button: a click or Enter seeks there), the line broken where the truth has a
hole; the Moment tab's nearest obstacle at the playhead; a run with no layout shows the lane with the route's reason. Phone width, no console errors.
Run: cd apps/observatory && uv run python tests/test_clearance_pages.py"""

import json
import os
import re
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, get, make_run, run_record, serve, tick
from observatory.shots import launch
from runfile import keys, mcapio, scenefile

check = Checks("CLEARANCE PAGES")
SCENE = {"id": "room", "name": "A room", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
EPOCH = [0.0, 0.0, 0.0]
# a wall whose near face is y = 0.45 and a crate whose near face is y = -0.5 (both reach x = 0): the clearance at (0, y) is min(0.45 - y, y + 0.5)
LAYOUT = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True},
                    {"name": "crate", "type": "box", "pos": [0.0, -0.6, 0.25], "size": [0.1, 0.1, 0.25], "yaw": 0.0, "collides": True}]}
ALERT_M = 0.2                   # what the run recorded; the duck's profile says 0.13 now, so a line drawn from the profile is not this
RADIUS_M = 0.08                 # the run record's robot.radius (helpers.run_record)
HOLEY = {0, 3, 6, 7, 10, 13}     # the ticks with truth on holey1: every other step a hole and more
NO_TRUTH = {0, 8, 9}            # ticks 1.0, 1.8 and 1.9 s have no truth: the first sample is at 1.1 s, then a hole in the line, and no row in the Moment tab at those ticks


def walk_y(k):
    """The truth's y at tick k: toward the wall (0.06 m from it at k = 14, t = 2.4 s), then back and across to the crate (0.10 m from it at k = 29)."""
    return 0.05 + 0.34 * k / 14 if k <= 14 else 0.39 - 0.79 * (k - 14) / 15


def ticks_of(y_of, x=0.0, n=30, skip=()):
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, 0.0, 0.0], truth=None if k in skip else [x, y_of(k), 0.0], cmd=[0.3, 0.0], depth=[]) for k in range(n)]


def alert(t, phase, alert_m=ALERT_M, obstacle="wall"):
    values = {"phase": phase, "obstacle": obstacle, "clearance_m": 0.19, "alert_m": alert_m, "truth_t": round(100 + t, 3)}
    raw = {"event": "anomaly", "anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor" if phase == "enter" else "info",
           "detector": "proximity_alert", "version": 1, "summary": f"proximity alert {phase}", "values": values, "margin": 0.01, "truth": [0.0, 0.3]}
    return (t, "event", {"kind": "anomaly", "text": f"anomaly proximity_alert: {phase}", "notable": True, "t_src": t, "raw": raw})


def records(ticks, *events):
    return sorted([(0.0, "epoch", {"map_to_world": EPOCH}), *ticks, *events, (ticks[-1][0] + 0.05, "end", {"verdict": "timeout"})], key=lambda r: r[0])


LONG = "the_long_named_obstacle_that_does_not_fit_on_one_line_of_the_moment_tab_at_all"      # no space to break at: it wraps inside its row or it spills
plain = lambda why: re.sub(r"\S*/scenes/([^/\s]+)/scene\.json", r'"\1"', why)        # noqa: E731  the reason as the page says it: a scene file by its scene, not its path
RGB = "(name) => { const e = document.createElement('i'); e.style.color = `var(--${name})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }"
HOOK = "window.miniview.clearance"

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    lay = Path(tmp) / "layout.json"
    lay.write_text(json.dumps(LAYOUT))
    os.environ["OBSERVATORY_LAYOUT"] = str(lay)           # the truth the route reads, as for `observatory clearance`; unset below for the run with none
    cat = catalog(data)
    cat.put_scene(SCENE)
    make_run(data, "duck/room/walk1", records(ticks_of(walk_y, skip=NO_TRUTH), alert(2.2, "enter"), alert(2.7, "exit")), started_at_ns=1_800_000_000 * 10**9)
    # truth on 6 of 14 ticks: steps 0.3, 0.3, 0.1, 0.3, 0.3 s, so the median step is itself a hole
    make_run(data, "duck/room/holey1", records(ticks_of(walk_y, n=14, skip=set(range(14)) - HOLEY)), started_at_ns=1_750_000_000 * 10**9)
    # a run far from both obstacles (x = 1.8, past the crate): its clearance reaches 1.45 m, above the lane's scale (4 times the alert distance)
    # a note before its first tick: the run starts before it, so the playhead can be where no tick is yet
    make_run(data, "duck/room/far1", records(ticks_of(lambda k: -1.0 + 0.14 * k, x=1.8, n=10), (0.5, "event", {"kind": "status", "text": "set up", "notable": True, "t_src": 0.5, "raw": {}}), alert(1.5, "enter"), alert(1.8, "exit")),
             started_at_ns=1_700_000_000 * 10**9)
    # an NXT's run in a scene the repository describes (N11): the runner recorded the scene file's checksum, and the scene's boxes (the NXT's simulator
    # reads them) are its truth; the table's underside, 0.14 m, is over the NXT's 0.12 m
    table = {"name": "table", "cx": 0.0, "cy": 0.0, "z0": 0.14, "z1": 0.22, "hx": 0.3, "hy": 0.3, "yaw": 0.0}
    home = cat.put_scene({**SCENE, "id": "home", "kind": "home", "boxes": [*scenefile.boxes_from_layout(LAYOUT), table]})
    NXT = "nxt-shooterbot/home/nxt1"
    nrec = mcapio.Recorder(keys.run_dir(data, NXT), {**run_record(NXT, started_at_ns=1_600_000_000 * 10**9), "robot": {"name": "nxt-shooterbot", "radius": 0.10, "height": 0.12},
                                                   "evaluator_scene": scenefile.describe(home)})
    for r_ in records(ticks_of(walk_y)):
        nrec.add(*r_)
    nrec.close()
    cat.scan()
    httpd, base = serve(cat, follow=False)
    api = lambda p: get(base, "/api/v1" + p)[1]        # noqa: E731
    line, far = api("/runs/duck/room/walk1/clearance"), api("/runs/duck/room/far1/clearance")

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

    def at(page, t):
        call(page, f"window.miniview.setTime({t})")

    def probe(page, js):
        """What a hook says, or an {error} when the page has no such hook (a feature missing is a failed check, not a crash)."""
        try:
            return page.evaluate(js)
        except Exception as e:
            return {"error": str(e)[:120]}

    def open_page(b, run, width=1600, height=1000, scene="room", robot="duck"):
        page = b.new_context(viewport={"width": width, "height": height}, color_scheme="dark").new_page()
        page.logs = []
        page.on("console", lambda m: page.logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text and "GL Driver Message" not in m.text else None)
        page.on("pageerror", lambda e: page.logs.append(f"pageerror: {e}"))
        boot(page, f"{base}/web/three/#scene={scene}&run={robot}/{scene}/{run}&view=top", "window.miniview !== undefined", 30000)
        ready(page)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        page.evaluate("window.miniview.whenLoaded()")
        until(page, f"!!{HOOK} && {HOOK}().visible === true")      # the lane is there once the route has answered
        return page

    clr = lambda page: probe(page, f"{HOOK}()")        # noqa: E731
    phx = lambda page: page.evaluate("(() => { const r = document.getElementById('ph').getBoundingClientRect(); return r.left + r.width / 2; })()")        # noqa: E731
    near = lambda a, b, tol=1.5: a is not None and b is not None and abs(a - b) <= tol        # noqa: E731
    close = lambda a, b, tol=1e-3: a is not None and b is not None and len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))        # noqa: E731
    overlap = lambda a, b: bool(a) and bool(b) and a["left"] < b["right"] and b["left"] < a["right"] and a["top"] < b["bottom"] and b["top"] < a["bottom"]        # noqa: E731

    def moment(page):
        return (clr(page) or {}).get("moment") or {}

    with sync_playwright() as p:
        b = launch(p)
        page = open_page(b, "walk1")
        err, warn = (page.evaluate(f"({RGB})('{n}')") for n in ("status-error", "status-warn"))
        t1 = page.evaluate("window.miniview.internals.shell().M.run.t1")
        check("the page opens with no errors", not page.logs, page.logs)
        check("the route answers for the fixture: 27 samples, the alert and radius it was read against",
              line["available"] is True and len(line["t"]) == 27 and line["alert_m"] == ALERT_M and line["radius_m"] == RADIUS_M, line)

        # ---- the lane and its line ------------------------------------------------------------------------------------------------------
        c = clr(page)
        check("must fail: the clearance lane and its label are shown, available, under the problems lane", isinstance(c, dict) and c.get("visible") is True
              and c.get("available") is True and probe(page, "!document.getElementById('clabel').hidden && document.getElementById('clabel').textContent.includes('Clearance')") is True
              and probe(page, "document.getElementById('plane').getBoundingClientRect().bottom <= document.getElementById('clane').getBoundingClientRect().top + 1") is True, c)
        segs = (c or {}).get("segments") or []
        pts = [q for s in segs for q in s]
        check("must fail: the line has one point per sample the route sent (27)", len(pts) == len(line["t"]), (len(pts), len(line["t"])))
        check("must fail: the hole in the truth (no tick at 1.8 and 1.9 s) breaks the line in two, the break between 1.7 s and 2.0 s",
              len(segs) == 2 and len(segs[0]) == 7 and len(segs[1]) == 20, [len(s) for s in segs])
        xs = []
        for k in (0, 6, 7, 13, 26):
            at(page, line["t"][k])
            xs.append((near(pts[k]["x"], phx(page)) if len(pts) == len(line["t"]) else False, line["t"][k]))
        check("must fail: each point is at its sample's time (the playhead's x at that time)", len(pts) == len(line["t"]) and all(ok for ok, _ in xs), xs)
        vs = line["clearance_m"]
        lo, hi = vs.index(min(vs)), vs.index(max(vs))
        if len(pts) == len(vs) and vs[hi] > vs[lo]:
            slope = (pts[hi]["y"] - pts[lo]["y"]) / (vs[hi] - vs[lo])
            ypx = lambda v: pts[lo]["y"] + slope * (v - vs[lo])        # noqa: E731
            off = max(abs(q["y"] - ypx(v)) for q, v in zip(pts, vs))
        else:
            ypx, off, slope = None, None, 0
        check("must fail: the points are on one linear scale of the clearance, a larger clearance higher up", off is not None and off < 0.6 and slope < 0, (off, slope))

        # ---- the alert and radius lines ---------------------------------------------------------------------------------------------------
        refs = (c or {}).get("refs") or {}
        al, ra = refs.get("alert") or {}, refs.get("radius") or {}
        check("must fail: a line at the alert distance the run recorded (0.2 m, not the profile's 0.13), labelled with its word and value, on the lane's scale",
              al.get("value") == ALERT_M and "alert" in (al.get("label") or "") and "0.200" in (al.get("label") or "") and ypx is not None and near(al.get("y"), ypx(ALERT_M)), al)
        check("must fail: a line at the robot's radius (0.08 m), labelled with its word and value, on the same scale",
              ra.get("value") == RADIUS_M and "radius" in (ra.get("label") or "") and "0.080" in (ra.get("label") or "") and ypx is not None and near(ra.get("y"), ypx(RADIUS_M)), ra)
        check("must fail: the alert line is the warn colour and the radius line the error colour, and told apart without colour (the words, a dashed alert)",
              al.get("stroke") == warn and ra.get("stroke") == err and bool(al.get("dashed")) and not ra.get("dashed"), (al, ra, warn, err))
        check("must fail: each line's tooltip says where its value came from (the route's source)", "proximity_alert events" in (al.get("title") or "")
              and "robot.radius" in (ra.get("title") or ""), (al.get("title"), ra.get("title")))
        check("the two lines' labels do not cover each other (alert at the left edge, radius at the right)", bool(al.get("rect")) and bool(ra.get("rect"))
              and al["rect"]["right"] < ra["rect"]["left"], (al.get("rect"), ra.get("rect")))

        # ---- the minimum ------------------------------------------------------------------------------------------------------------------
        mn = (c or {}).get("min") or {}
        check("must fail: the minimum is marked at its sample: 0.06 m from the wall at 2.40 s, labelled with its value alone at any width, `min 0.060 m` "
              "(the whole label covered the line at the minimum: stage 3's open item)",
              mn.get("t") == 2.4 and mn.get("value") == 0.06 and mn.get("obstacle") == "wall" and mn.get("label") == "min 0.060 m", mn)
        at(page, 2.4)
        check("must fail: the marker is where the line is at that time and value (x of the playhead, y on the scale)",
              near(mn.get("x"), phx(page)) and ypx is not None and near(mn.get("y"), ypx(0.06)), (mn.get("x"), phx(page), mn.get("y")))
        check("must fail: the minimum is a button in the tab order, its name the whole label (obstacle and time too)", mn.get("role") == "button" and mn.get("tabindex") == "0"
              and mn.get("aria") == "min 0.060 m, wall, at 2.40 s", mn)
        at(page, 0)
        try:
            page.click("#clane .cmin", timeout=3000)
        except Exception:
            pass
        until(page, "Math.abs(window.miniview.state().t - 2.4) < 0.06")
        check("must fail: a click on the minimum seeks the playhead to its time", abs(page.evaluate("window.miniview.state().t") - 2.4) < 0.06, page.evaluate("window.miniview.state().t"))
        at(page, 0)
        try:
            page.focus("#clane .cmin", timeout=3000)
            page.keyboard.press("Enter")
        except Exception:
            pass
        until(page, "Math.abs(window.miniview.state().t - 2.4) < 0.06")
        check("must fail: Enter on the focused minimum seeks there too", page.evaluate("document.activeElement?.classList.contains('cmin')") is True
              and abs(page.evaluate("window.miniview.state().t") - 2.4) < 0.06, page.evaluate("window.miniview.state().t"))

        # ---- the Moment tab's nearest obstacle ----------------------------------------------------------------------------------------------
        by_t = dict(zip(line["t"], zip(vs, [line["obstacles"][i] for i in line["obstacle"]])))
        at(page, 0)
        check("must fail: before the first sample (the run starts at 1.0 s, a tick with no truth) the Moment tab says `no truth at this tick`", moment(page).get("nearest") == "no truth at this tick" and moment(page).get("clearance") is None, moment(page))
        at(page, 1.1)
        check("must fail: at the first sample: the clearance and the obstacle's name", moment(page).get("nearest") == "wall" and near(moment(page).get("clearance"), round(by_t[1.1][0], 3), 1e-6), (moment(page), by_t[1.1]))
        at(page, 1.25)
        check("must fail: between two ticks it is the tick at or before the playhead's (1.2 s)", moment(page).get("nearest") == "wall" and near(moment(page).get("clearance"), round(by_t[1.2][0], 3), 1e-6), (moment(page), by_t[1.2]))
        at(page, 1.8)
        check("must fail: on a tick with no truth, `no truth at this tick`", moment(page).get("nearest") == "no truth at this tick", moment(page))
        at(page, 1.95)
        check("must fail: between that tick and the next, not the sample before the hole (1.7 s is not this tick's)", moment(page).get("nearest") == "no truth at this tick", moment(page))
        at(page, 2.4)
        check("must fail: at the minimum, 0.060 m from the wall", moment(page).get("nearest") == "wall" and near(moment(page).get("clearance"), 0.06, 1e-6), moment(page))
        at(page, 3.9)
        check("must fail: after the turn the nearest is the crate, 0.100 m", moment(page).get("nearest") == "crate" and near(moment(page).get("clearance"), 0.1, 1e-6), moment(page))
        check("the Moment tab no longer says `not in the data yet`", "not in the data yet" not in page.evaluate("document.getElementById('inspBody').textContent"))

        # ---- the lane beside the others -----------------------------------------------------------------------------------------------------
        check("the problems lane (the alert's one bar) and the alarms lane are still there", page.evaluate("document.querySelectorAll('#plane .pb').length") == 1
              and page.evaluate("document.querySelectorAll('#alane .mk.al').length") == 2)
        check("no console error", not page.logs, page.logs)

        # ---- the tightest point on the map (stage 5's open item: it had a button in the Moment tab, no mark of its own) -----------------------
        tp = open_page(b, "walk1")
        TPH = "window.miniview.internals.adapter.tightest()"
        until(tp, f"!!({TPH} || {{}}).pin", 15000)
        mark = probe(tp, TPH) or {}
        pin = mark.get("pin") or {}
        check("must fail: the map has the tightest point: at the truth there (0, 0.39), 2.40 s, 0.06 m from the wall, shown",
              pin.get("t") == 2.4 and close(pin.get("truth"), [0.0, 0.39]) and pin.get("clearance_m") == 0.06 and pin.get("obstacle") == "wall"
              and mark.get("visible") is True, mark)
        lg = probe(tp, "[...document.querySelectorAll('#legend span')].map((e) => [e.textContent, e.querySelector('i').className])") or []
        check("must fail: the legend keys it with its own shape", ["Tightest point", "tg"] in lg, lg)
        call(tp, "window.miniview.setTime(1.0)")
        PROJECT = f"window.miniview.internals.adapter.project({[0.0, 0.39, 0.05]})"
        xy = probe(tp, PROJECT)
        for _ in range(40):                    # the pane is laid out after the page is ready: the click goes where the point is once the view stops moving, not where it was at the first read
            tp.wait_for_timeout(250)
            again = probe(tp, PROJECT)
            if again == xy:
                break
            xy = again
        if isinstance(xy, list):
            tp.mouse.click(xy[0], xy[1])
        until(tp, "Math.abs(window.miniview.state().t - 2.4) < 0.06", 5000)
        sel = probe(tp, "(() => ({ s: window.miniview.state().selection, text: document.getElementById('inspBody').textContent }))()") or {}
        s = sel.get("s") or {}
        check("must fail: a click on it goes to its moment and selects it: the Selection tab names the obstacle and the clearance",
              abs(probe(tp, "window.miniview.state().t") - 2.4) < 0.06 and s.get("kind") == "pin" and s.get("pin") == "tightest"
              and "wall" in sel.get("text", "") and "0.060" in sel.get("text", ""), (xy, sel))
        call(tp, "window.miniview.setVisible('anomalies', false)")
        check("the anomalies layer's switch hides it with the other pins", (probe(tp, TPH) or {}).get("visible") is False, probe(tp, TPH))
        call(tp, "window.miniview.setVisible('anomalies', true)")
        call(tp, "window.miniview.setFrame('map')")
        check("in the map frame it is not drawn, as the truth is not", not (probe(tp, TPH) or {}).get("pin"), probe(tp, TPH))
        check("... and no console error", not tp.logs, tp.logs)

        # ---- holes where most steps are holes -----------------------------------------------------------------------------------------------------
        hp = open_page(b, "holey1")
        until(hp, f"!!{HOOK} && {HOOK}().visible === true && ({HOOK}().segments || []).length > 0", 15000)
        # a piece of one sample is drawn as that point twice (a dot with round caps); the piece of two has two distinct points
        segs = [len({(round(q["x"], 2), round(q["y"], 2)) for q in s}) for s in (clr(hp) or {}).get("segments") or []]
        check("must fail: where most steps are holes the line still breaks at each: 6 samples, 5 pieces (1, 1, 2, 1, 1 distinct points), not one line across them",
              segs == [1, 1, 2, 1, 1], segs)
        check("... and no console error", not hp.logs, hp.logs)

        # ---- a long obstacle name stays in its own row ------------------------------------------------------------------------------------------
        lay2 = Path(tmp) / "layout-long.json"
        lay2.write_text(json.dumps({"geoms": [{**LAYOUT["geoms"][0], "name": LONG}, LAYOUT["geoms"][1]]}))
        os.environ["OBSERVATORY_LAYOUT"] = str(lay2)
        lp = open_page(b, "far1")
        at(lp, 1.9)
        GEO = """(() => { const rows = [...document.querySelectorAll('#inspBody .kv')], i = rows.findIndex((e) => e.querySelector('.k').textContent === 'Nearest obstacle'), q = (e) => e.getBoundingClientRect();
          if (i < 0) return null;
          const r = q(rows[i]), n = q(rows[i + 1]), v = q(rows[i].querySelector('.v')), k = q(rows[i].querySelector('.k')), sec = rows[i].closest('.sec'), next = sec.nextElementSibling;
          return { text: rows[i].querySelector('.v').textContent, row: [r.top, r.bottom, r.left, r.right], below: n.top, v: [v.left, v.right], k: [k.left, k.right], body: sec.querySelector('.ibody').scrollHeight - sec.querySelector('.ibody').clientHeight,
                   sec: q(sec).bottom, next: q(next).top, panel: q(document.getElementById('inspBody')).right }; })()"""
        g = probe(lp, GEO) or {}
        check("must fail: a long obstacle name wraps inside its own row: the row is taller than one line, the next row and the next section start below it, the name does not leave the row or the panel",
              g.get("text") == LONG and g["row"][1] - g["row"][0] > 22 and g["row"][1] <= g["below"] + 0.5 and g["sec"] <= g["next"] + 0.5 and g["body"] <= 1
              and g["row"][2] - 0.5 <= g["v"][0] and g["v"][1] <= g["row"][3] + 0.5 and g["row"][3] <= g["panel"] + 0.5, g)
        check("... the key beside it is still whole and does not run under the value", g.get("k") and g["k"][1] <= g["v"][0] + 0.5 and g["k"][1] - g["k"][0] > 40, g)
        check("... and no console error", not lp.logs, lp.logs)

        # ---- a name with markup characters: shown and copied as written (stage 3's open item: the copy escaped it twice) ---------------------
        ODD = "box & <crate>"
        lay3 = Path(tmp) / "layout-odd.json"
        lay3.write_text(json.dumps({"geoms": [{**LAYOUT["geoms"][0], "name": ODD}, LAYOUT["geoms"][1]]}))
        os.environ["OBSERVATORY_LAYOUT"] = str(lay3)
        op = open_page(b, "far1")
        at(op, 1.9)
        odd = probe(op, """(() => { const r = [...document.querySelectorAll('#inspBody .kv')].find((e) => e.querySelector('.k').textContent === 'Nearest obstacle');
          return r ? [r.querySelector('.v').textContent, r.querySelector('.cp').dataset.copy] : null; })()""")
        check("must fail: an obstacle name with & and < is shown and copied as written, not escaped twice",
              odd is not None and odd[0] == ODD and odd[1].strip() == f"Nearest obstacle: {ODD}", odd)
        os.environ["OBSERVATORY_LAYOUT"] = str(lay)

        # ---- above the scale -----------------------------------------------------------------------------------------------------------------
        fp = open_page(b, "far1")
        fc = clr(fp)
        fv = far["clearance_m"]
        fpts = [q for s in (fc or {}).get("segments") or [] for q in s]
        scale = (fc or {}).get("scale") or {}
        check("must fail: a clearance far above the alert (1.45 m against 0.2 m) is held at the top of a scale of 4 times the alert, 0.8 m, and the lane's tooltip says so",
              len(fpts) == len(fv) == 10 and abs((scale.get("top") or 0) - 0.8) < 1e-9 and scale.get("cut") is True and "above it is drawn dotted" in (fc.get("title") or "")
              and fpts[0]["y"] == fpts[1]["y"] == min(q["y"] for q in fpts) and fpts[-1]["y"] > fpts[0]["y"], (fc and fc.get("scale"), fc and fc.get("title"), [q["y"] for q in fpts]))
        fo = [ov for s_, ov in zip((fc or {}).get("segments") or [], (fc or {}).get("over") or []) for _ in s_]
        check("must fail: the samples above the scale are drawn dotted (`over`), the rest solid, and the lane says the scale's top: `0.80 m, above it dotted`",
              len(fo) == 10 and fo == [v > 0.8 for v in fv] and any(fo) and not all(fo) and (fc or {}).get("topLabel") == "0.80 m, above it dotted", (fo, fv, (fc or {}).get("topLabel")))
        fj = (fc or {}).get("joins") or []
        check("must fail: the step from the last sample above the scale to the first under it is drawn (dotted), from the one piece's end to the next one's start",
              len(fj) == 1 and len(fj[0]) == 2 and fj[0][0] == ((fc or {}).get("segments") or [[None]])[0][-1] and fj[0][1] == ((fc or {}).get("segments") or [[], [None]])[1][0], (fj, (fc or {}).get("segments")))
        check("must fail: the line has round caps, so a piece of one sample (drawn as a doubled point) is a dot and not nothing", (fc or {}).get("cap") == "round", (fc or {}).get("cap"))
        ft0 = fp.evaluate("window.miniview.internals.shell().M.run.t0")
        at(fp, ft0)
        fm = moment(fp)
        check("must fail: with the playhead before the first tick, the Moment tab's tick is the first, and its row is that tick's sample, not `no truth at this tick`",
              ft0 < far["t"][0] - 0.01 and fm.get("nearest") == far["obstacles"][far["obstacle"][0]] and fm.get("clearance") == round(far["clearance_m"][0], 3), (ft0, fm, far["t"][:2], far["clearance_m"][:2]))
        check("the near end of that run is below it: a value under the scale is not cut", len(fpts) == 10 and fv[-1] < 0.8 and fpts[-1]["y"] > fpts[5]["y"] > fpts[0]["y"], [q["y"] for q in fpts])

        # ---- phone width -----------------------------------------------------------------------------------------------------------------------
        ph = open_page(b, "walk1", width=390, height=844)
        sw = ph.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth, innerWidth]")
        pc = clr(ph) or {}
        lane = probe(ph, "(() => { const r = document.getElementById('clane').getBoundingClientRect(); return { l: r.left, r: r.right, h: r.height }; })()")
        inside = lambda r, lane: bool(r) and lane.get("l", 1e9) - 0.5 <= r["left"] and r["right"] <= lane.get("r", -1e9) + 0.5        # noqa: E731
        check("must fail: at 390 px there is no sideways scroll, and the lane, its line, both labels and the minimum's label are on the screen",
              max(sw[:2]) <= sw[2] and pc.get("visible") is True and lane.get("r", 1e9) <= 390.5 and len(pc.get("segments") or []) == 2
              and all(0 <= q["x"] <= 390 for s in pc.get("segments") or [] for q in s)
              and inside((pc.get("refs", {}).get("alert") or {}).get("rect"), lane) and inside((pc.get("refs", {}).get("radius") or {}).get("rect"), lane)
              and inside((pc.get("min") or {}).get("labelRect"), lane), (sw, lane, pc.get("min")))
        check("must fail: there the whole label fits on neither side, so the minimum's label is its value alone, `min 0.060 m`, beside its marker on its row, whole (not squeezed to its padding), covering neither reference line's label; the whole label stays its tooltip",
              (pc.get("min") or {}).get("label") == "min 0.060 m" and (pc.get("min") or {}).get("labelWhole") is True
              and near((((pc.get("min") or {}).get("labelRect") or {}).get("top", -99) + ((pc.get("min") or {}).get("labelRect") or {}).get("bottom", -99)) / 2, (pc.get("min") or {}).get("y"))
              and probe(ph, "document.querySelector('#clane .cmin').title") == "min 0.060 m, wall, at 2.40 s"
              and not any(overlap((pc.get("min") or {}).get("labelRect"), (pc.get("refs", {}).get(w) or {}).get("rect")) for w in ("alert", "radius")), (pc.get("min"), pc.get("refs")))
        nm = probe(ph, "(() => { const n = document.querySelector('#clane .cl-name'), r = n.getBoundingClientRect(), L = document.getElementById('clane').getBoundingClientRect();"
                       " return { bg: getComputedStyle(n).backgroundColor, dl: r.left - L.left, top: r.top - L.top, shown: r.width > 0 }; })()") or {}
        check("must fail: narrow, the lane's name sits at its left, at its top, backed (the line does not run through it; 900 px, 2026-12-04)",
              nm.get("shown") is True and 0 <= nm.get("dl", -1) <= 12 and nm.get("top", 99) <= 3 and nm.get("bg") not in (None, "rgba(0, 0, 0, 0)", "transparent"), nm)
        ph.set_viewport_size({"width": 1600, "height": 844})
        until(ph, f"{HOOK}().min && {HOOK}().min.labelRect.left >= {HOOK}().min.x", 3000)
        wide = (clr(ph) or {}).get("min") or {}
        check("must fail: made wide, the lane places it again: right of its marker, whole, on its row (nothing left over from the narrow placement)",
              wide.get("label") == "min 0.060 m" and wide.get("labelWhole") is True and (wide.get("labelRect") or {}).get("left", -1) >= wide.get("x", 1e9)
              and near(((wide.get("labelRect") or {}).get("top", -99) + (wide.get("labelRect") or {}).get("bottom", -99)) / 2, wide.get("y")), wide)
        ph.set_viewport_size({"width": 390, "height": 844})
        until(ph, f"{HOOK}().min && Math.abs({HOOK}().min.labelRect.left - {((pc.get('min') or {}).get('labelRect') or {}).get('left', -1)}) < 1", 3000)       # the label is placed again on the resize, after a frame
        pc2 = clr(ph) or {}
        check("must fail: and narrow again, back where it was, whole",
              (pc2.get("min") or {}).get("labelWhole") is True and near(((pc2.get("min") or {}).get("labelRect") or {}).get("left"), ((pc.get("min") or {}).get("labelRect") or {}).get("left")), pc2.get("min"))
        # the lane alone changes width (a side column grows): the label is placed again without the lane being drawn again
        ph.set_viewport_size({"width": 1600, "height": 844})
        until(ph, f"{HOOK}().min && {HOOK}().min.labelRect.left >= {HOOK}().min.x", 3000)
        drawn = ph.evaluate("(() => { const b = document.querySelector('#clane .cmin b'); b.dataset.mark = '1'; document.getElementById('clane').style.width = '320px'; return true; })()")
        until(ph, f"{HOOK}().min && {HOOK}().min.label === 'min 0.060 m'", 3000)
        ph.evaluate("document.getElementById('clane').style.width = ''")
        until(ph, f"{HOOK}().min && {HOOK}().min.labelRect.left >= {HOOK}().min.x", 3000)
        back = (clr(ph) or {}).get("min") or {}
        check("must fail: when the lane alone narrows and widens again (not drawn again), its label is placed again: right of its marker, whole",
              drawn is True and ph.evaluate("document.querySelector('#clane .cmin b').dataset.mark") == "1" and back.get("label") == "min 0.060 m"
              and back.get("labelWhole") is True and (back.get("labelRect") or {}).get("left", -1) >= back.get("x", 1e9), back)
        check("... and no console error", not ph.logs, ph.logs)

        # ---- a live run: the line follows its ticks (asked again when they have grown, on the presence rows' beat) and once more at its end ------------------------------
        data2 = Path(tmp) / "data2"
        cat2 = catalog(data2)
        cat2.put_scene(SCENE)
        every = ticks_of(walk_y, n=30)
        rec = make_run(data2, "duck/room/live1", [(0.0, "epoch", {"map_to_world": EPOCH}), *every[:10]], close=False)
        httpd2, base2 = serve(cat2, follow=True)
        lp2 = b.new_context(viewport={"width": 1600, "height": 1000}, color_scheme="dark").new_page()
        lp2.logs = []
        lp2.on("console", lambda m: lp2.logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text and "GL Driver Message" not in m.text else None)
        lp2.on("pageerror", lambda e: lp2.logs.append(f"pageerror: {e}"))
        boot(lp2, f"{base2}/web/three/#scene=room&run=duck/room/live1&view=top", "window.miniview !== undefined", 30000)
        ready(lp2)
        until(lp2, f"!!{HOOK} && {HOOK}().visible === true", 15000)
        npts = lambda pg_: sum(len(s) for s in (clr(pg_) or {}).get("segments") or [])        # noqa: E731
        n0 = npts(lp2)
        # the run's minimum and its tightest point while it runs (stage 5's open item): at 1.9 s on the first ten ticks, the walk still nearing the wall
        TP = "(() => { const b = document.querySelector('#inspBody .tp-go'); return b ? +b.dataset.seek : null; })()"
        until(lp2, f"{TP} !== null && {HOOK}().min !== null", 30000)
        min0, tp0 = (clr(lp2).get("min") or {}).get("t"), probe(lp2, TP)
        for r_ in every[10:20]:
            rec.add(*r_)
            if r_[0] == 2.2:
                rec.add(*alert(2.2, "enter"))
        until(lp2, f"({HOOK}().segments || []).reduce((n, s) => n + s.length, 0) >= 20", 15000)
        check("must fail: a live run's line grows with its ticks: 10 samples when it opened, 20 after ten more ticks (no page reload)", n0 == 10 and npts(lp2) == 20, (n0, npts(lp2)))
        until(lp2, f"Math.abs({HOOK}().min.t - 2.4) < 1e-6", 15000)
        # an alert entered while the run is live (stage 2's open item, tested only on a reopened run before): its bar runs to the run's end as it grows
        BAR = """(() => { const l = document.getElementById('plane'), b = l.querySelector('.pb.alert'); if (!b) return null;
          return { aria: b.getAttribute('aria-label'), right: b.getBoundingClientRect().right, lane: l.getBoundingClientRect().right }; })()"""
        until(lp2, f"{BAR} !== null", 15000)
        open1 = probe(lp2, BAR)
        # the run goes on a tick at a time, as a live one does: the tightest point is asked again on the found anomalies' beat (every 10 s while the
        # ticks grow), so each tick waits for it a little; ticks 3.0 to 3.5 s move away from the wall, the tightest point stays at 2.4 s
        for r_ in every[20:26]:
            rec.add(*r_)
            until(lp2, f"Math.abs({TP} - 2.4) < 1e-6", 2500)
        until(lp2, f"({HOOK}().segments || []).reduce((n, s) => n + s.length, 0) >= 26 && ({BAR}).right > {open1['right'] + 5}", 15000)
        open2 = probe(lp2, BAR)
        check("must fail: a live run's minimum and its tightest point move to the closer tick as it arrives: 1.9 s, then 2.4 s (0.06 m from the wall)",
              min0 == 1.9 and tp0 == 1.9 and clr(lp2)["min"]["t"] == 2.4 and probe(lp2, TP) == 2.4, (min0, tp0, clr(lp2).get("min"), probe(lp2, TP)))
        check("must fail: an alert with no exit yet in a live run lasts to the run's end: it says so, and its bar grows as the run does",
              open1["aria"].endswith("to the end of the run") and open2["aria"].endswith("to the end of the run") and open2["right"] > open1["right"] + 5, (open1, open2))
        for r_ in every[26:]:
            rec.add(*r_)
            if r_[0] == 3.7:
                rec.add(*alert(3.7, "exit"))
        rec.add(4.05, "end", {"verdict": "timeout"})
        rec.close()
        until(lp2, f"({HOOK}().segments || []).reduce((n, s) => n + s.length, 0) >= 30", 15000)
        check("must fail: and once more when the run has ended: all 30 samples", npts(lp2) == 30 and lp2.evaluate("window.miniview.state().status") != "live", (npts(lp2), lp2.evaluate("window.miniview.state().status")))
        until(lp2, f"({BAR}).aria.includes('to 3.70 s')", 15000)
        shut = probe(lp2, BAR)
        check("must fail: when its exit arrives the bar closes there: it says so and ends short of the lane's end",
              "to 3.70 s" in shut["aria"] and shut["right"] < shut["lane"] - 5, shut)
        check("... and no console error", not lp2.logs, lp2.logs)
        httpd2.shutdown()

        # ---- a run with no layout to read -----------------------------------------------------------------------------------------------------
        os.environ.pop("OBSERVATORY_LAYOUT")
        none = api("/runs/duck/room/walk1/clearance")
        np_ = open_page(b, "walk1")
        nc = clr(np_) or {}
        check("the route says why for a run with no layout (the control)", none.get("available") is False and bool(none.get("why")), none)
        lane_text = probe(np_, "document.getElementById('clane').textContent")
        check("must fail: the lane is shown, not hidden, with the route's reason (a scene file named by its scene, not its path), and has no line, no reference lines and no minimum",
              nc.get("visible") is True and nc.get("available") is False and nc.get("why") == plain(none["why"]) and "/tmp" not in nc["why"] and nc.get("segments") == []
              and nc.get("refs") == {} and nc.get("min") is None and plain(none["why"]) in lane_text and "/tmp" not in lane_text, (nc, none))
        at(np_, 2.4)
        mo = moment(np_)
        check("must fail: the Moment tab's nearest obstacle says `not available` (short), with the reason in its tooltip, again without the path; the tab shows no path at all",
              mo.get("nearest") == "not available" and mo.get("title") == plain(none["why"]) and mo.get("clearance") is None
              and "/tmp" not in np_.evaluate("document.getElementById('inspBody').textContent"), (mo, none))
        g = probe(np_, GEO) or {}
        check("... and that row is one line, above the next section", g.get("text") == "not available" and g["row"][1] - g["row"][0] <= 24 and g["sec"] <= g["next"] + 0.5, g)
        check("... and no console error", not np_.logs, np_.logs)
        check("must fail: the reason is one sentence about the scene file, not the garbled `is a 'room' scene, not one the runner built`",
              "scene, not one the runner built" not in none["why"] and "is a '" not in none["why"] and nc.get("why") in lane_text, none["why"])

        # ---- an NXT's run in a scene the repository describes: clearance, nearest obstacle and tightest point are the scene's boxes' (N11) ----
        nline = api(f"/runs/{NXT}/clearance")
        check("must fail: the route answers for the NXT's run from the scene's boxes, as the runner evaluated it: the wall and the crate, not the table the NXT passes under",
              nline.get("available") is True and nline.get("obstacles") == ["wall", "crate"] and len(nline["t"]) == 30 and nline.get("radius_m") == 0.10, nline)
        ntp = api(f"/runs/{NXT}/tightest")
        check("... and the tightest point is where the truth came nearest the wall (0.06 m, 2.4 s)",
              ntp.get("available") is True and ntp["tightest"]["obstacle"] == "wall" and abs(ntp["tightest"]["t"] - 2.4) < 1e-6 and abs(ntp["tightest"]["clearance_m"] - 0.06) < 5e-3, ntp)
        xp = open_page(b, "nxt1", scene="home", robot="nxt-shooterbot")
        xc = clr(xp) or {}
        check("must fail: the page shows the NXT's clearance lane, available, with a line", xc.get("visible") is True and xc.get("available") is True
              and sum(len(s) for s in xc.get("segments") or []) == 30, xc)
        at(xp, 2.4)
        xm = moment(xp)
        check("... and the Moment tab has a nearest obstacle at the playhead (the wall, 0.06 m), not `not available`",
              xm.get("nearest") == "wall" and near(xm.get("clearance"), 0.06, 5e-3) and "not available" not in xp.evaluate("document.getElementById('inspBody').textContent"), xm)
        check("... and no console error", not xp.logs, xp.logs)
        b.close()
    httpd.shutdown()

check.done()
