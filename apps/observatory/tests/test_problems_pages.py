"""Contacts and alerts on the map at their time, and a problems lane (the replay's stage 2), in headless Chromium: a contact marker (a cross, the error
colour) at its contact point `pos`, else at its `truth` position; the proximity alert's ring round the robot's truth position at the playhead, from the
distance the run recorded (`values.alert_m`, not the profile's), only from its enter to its exit (an enter with no exit lasts to the run's end); anomaly
pins and contact markers dimmed while the playhead is before them; and one lane on the timeline with a bar per contact and per alert (a click seeks to
its start), each with its status glyph and word. The map frame has none of the map's: contacts and the ring are in the world frame, as the truth is.
Run: cd apps/observatory && uv run python tests/test_problems_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, make_run, serve, tick
from observatory.shots import launch

check = Checks("PROBLEMS PAGES")
SCENE = {"id": "empty-floor", "name": "Empty floor", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
EPOCH = [0.5, -0.2, 0.3]
ALERT_A, ALERT_B = 0.37, 0.52              # what the run recorded; the duck's profile says 0.13 now, so a ring drawn from the profile is not either


def contact(t, phase, part, obstacle, about=None, **kw):
    raw = {"phase": phase, "t": t if about is None else about, "truth_t": round(100 + t, 3), "part": part, "obstacle": obstacle, "by": "simulator", **kw}
    return (t, "event", {"kind": "contact", "text": f"contact {phase} {part} {obstacle}", "notable": True, "t_src": None, "raw": raw})


def alert(t, phase, alert_m, truth, obstacle="sofa", about=None):
    values = {"phase": phase, "obstacle": obstacle, "clearance_m": 0.3, "alert_m": alert_m, "truth_t": round(100 + t, 3)}
    if about is not None:               # the run time the record is about, when it was written later (the runner's exit, said 0.5 s after it)
        values["t"] = about
    if phase == "exit":
        values["min_clearance_m"] = 0.21
    raw = {"event": "anomaly", "anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor" if phase == "enter" else "info",
           "detector": "proximity_alert", "version": 1, "summary": f"proximity alert {phase}", "values": values, "margin": 0.05, "truth": truth}
    return (t, "event", {"kind": "anomaly", "text": f"anomaly proximity_alert: {phase}", "notable": True, "t_src": t, "raw": raw})


def jump(t, belief, truth):
    raw = {"event": "anomaly", "anomaly": "pose_jump", "source": "robot", "module": "mapd", "severity": "major", "detector": "pose_jump_rule", "version": 1,
           "summary": "pose_jump: made up for the test", "values": {"jump_m": 0.9}, "margin": 0.1, "where": {"frame": "map", "belief": belief}, "truth": truth}
    return (t, "event", {"kind": "anomaly", "text": "anomaly pose_jump (major)", "notable": True, "t_src": t, "raw": raw})


# ticks 1.0 .. 3.9 s, the truth walking along +x (world frame): tick k at t = 1 + 0.1 k is at x = 0.1 k
TICKS = [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, 0.0, 0.0], truth=[0.1 * k, 0.0, 0.0], cmd=[0.3, 0.0], depth=[]) for k in range(30)]
PROBLEMS = [
    alert(1.3, "enter", ALERT_A, [0.3, 0.0]), contact(1.5, "enter", "foot_l", "sofa", truth=[0.5, 0.0], pos=[0.55, 0.6, 0.04], depth_m=0.003),
    contact(1.8, "exit", "foot_l", "sofa", truth=[0.8, 0.0], deepest_m=0.004, duration_s=0.3), alert(1.9, "exit", ALERT_A, [0.9, 0.0]),
    jump(2.2, [0.5, 0.0], [1.2, 0.0]),
    contact(2.4, "enter", "head", "door", truth=[1.4, 0.0], depth_m=0.01), contact(2.6, "exit", "head", "door", truth=[1.6, 0.0]),
    alert(3.0, "enter", ALERT_B, [2.0, 0.0], "door"),
    contact(3.6, "enter", "foot_r", "wall", truth=[2.6, 0.0], pos=[2.65, -0.6, 0.05]),     # no exit: lasts to the run's end
]
END = (3.95, "end", {"verdict": "timeout"})


def records(*events):
    return sorted([(0.0, "epoch", {"map_to_world": EPOCH}), *TICKS, *events, END], key=lambda r: r[0])


CONTACT_AT = {1.5: ([0.55, 0.6], "pos"), 2.4: ([1.4, 0.0], "truth"), 3.6: ([2.65, -0.6], "pos")}
close = lambda a, b, tol=1e-3: a is not None and b is not None and all(abs(x - y) < tol for x, y in zip(a, b))  # noqa: E731
RGB = "(name) => { const e = document.createElement('i'); e.style.color = `var(--${name})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }"
HOOK = "window.miniview.internals.adapter"

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    make_run(data, "duck/empty-floor/prob1", records(*PROBLEMS), started_at_ns=1_800_000_000 * 10**9)
    make_run(data, "duck/empty-floor/clean1", records(), started_at_ns=1_700_000_000 * 10**9)
    # two parts on one box at once: each episode ends at its own exit (the recorder keeps one per part and obstacle)
    make_run(data, "duck/empty-floor/both1", records(contact(1.2, "enter", "foot_l", "box", truth=[0.2, 0.0]), contact(1.3, "enter", "foot_r", "box", truth=[0.3, 0.0]),
                                              contact(1.5, "exit", "foot_r", "box"), contact(1.8, "exit", "foot_l", "box")), started_at_ns=1_600_000_000 * 10**9)
    # evaluated by the MuJoCo checker: no contact events, the contacts in the evaluated event's list (one with a point, one without)
    EVALUATED = {"why": "contact", "pass": False, "failed": ["contact"], "no_verdict": None, "contacts_checked": True, "contacts_by": "mujoco",
              "contacts": [{"t": 2.0, "part": "head", "obstacle": "door", "depth_m": 0.01, "pos": [1.0, 0.3, 0.1]}, {"t": 2.5, "part": "foot_l", "obstacle": "sofa", "depth_m": 0.002}]}
    make_run(data, "duck/empty-floor/mjc1", records((3.9, "event", {"kind": "evaluated", "text": "evaluated contact", "notable": True, "t_src": None, "raw": EVALUATED})),
             started_at_ns=1_500_000_000 * 10**9)
    # exits written late, as the runner writes them (0.5 s after the sample they name): each record says the moment it is about
    make_run(data, "duck/empty-floor/late1", records(alert(1.2, "enter", ALERT_A, [0.2, 0.0], about=1.2), alert(2.1, "exit", ALERT_A, [1.1, 0.0], about=1.6),
                                              contact(2.5, "enter", "foot_l", "box", truth=[1.5, 0.0], about=2.4), contact(3.2, "exit", "foot_l", "box", about=2.8)),
             started_at_ns=1_400_000_000 * 10**9)
    # a 0.1 s alert in a 60 s run: its bar is a pixel or two of timeline (STABILIZE-D, D8: a 14 px minimum drew such alerts 0.4 to 0.7 s long)
    LONG = [tick(round(1.0 + 0.1 * k, 3), 0.005 * k, belief=[0.005 * k, 0.0, 0.0], truth=[0.005 * k, 0.0, 0.0], cmd=[0.05, 0.0], depth=[]) for k in range(600)]
    make_run(data, "duck/empty-floor/short1", sorted([(0.0, "epoch", {"map_to_world": EPOCH}), *LONG, alert(30.0, "enter", ALERT_A, [0.145, 0.0]),
                                                     alert(30.1, "exit", ALERT_A, [0.15, 0.0]), (60.95, "end", {"verdict": "timeout"})], key=lambda r: r[0]),
             started_at_ns=1_300_000_000 * 10**9)
    # a record from before the contact and alert events (2026-12-02): its evaluated event has only the text (STABILIZE-D, D4: the page said nothing of its touches)
    OLD_WHY = "contact at 2.000 s: head into door, 1.0 mm deep (the simulator, in 4 samples of 50 ms)"
    # a contact recorded with neither its point nor the trunk's truth position (a body server without either): placed at the truth track at its time
    make_run(data, "duck/empty-floor/bare1", records(contact(2.0, "enter", "foot_l", "box"), contact(2.3, "exit", "foot_l", "box")),
             started_at_ns=1_450_000_000 * 10**9)
    make_run(data, "duck/empty-floor/old1", records((3.9, "event", {"kind": "evaluated", "text": f"judged {OLD_WHY}", "notable": True, "t_src": None,
                                                                    "raw": {"why": OLD_WHY}})), started_at_ns=1_200_000_000 * 10**9)
    httpd, base = serve(cat, follow=False)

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
        """What a hook says, or None when the page has no such hook (a feature missing is a failed check, not a crash)."""
        try:
            return page.evaluate(js)
        except Exception as e:
            return {"error": str(e)[:120]}

    def try_click(page, sel):
        try:
            page.click(sel, timeout=3000)
        except Exception:
            pass

    def open_page(b, run, width=1600, height=1000):
        page = b.new_context(viewport={"width": width, "height": height}, color_scheme="dark").new_page()
        page.logs = []
        page.on("console", lambda m: page.logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text and "GL Driver Message" not in m.text else None)
        page.on("pageerror", lambda e: page.logs.append(f"pageerror: {e}"))
        boot(page, f"{base}/web/three/#scene=empty-floor&run=duck/empty-floor/{run}&view=top", "window.miniview !== undefined", 30000)
        ready(page)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        page.evaluate("window.miniview.whenLoaded()")
        return page

    problems = lambda page: probe(page, f"{HOOK}.problems()")        # noqa: E731
    ring = lambda page: (problems(page) or {}).get("alertRing") or {}        # noqa: E731
    cts = lambda page: (problems(page) or {}).get("contacts") or []        # noqa: E731
    t1 = None

    with sync_playwright() as p:
        b = launch(p)
        page = open_page(b, "prob1")
        err, warn = (page.evaluate(f"({RGB})('{n}')") for n in ("status-error", "status-warn"))
        contact_c, ring_c = (page.evaluate(f"({RGB})('{n}')") for n in ("data-contact", "data-ring"))     # the map's marks are data, never a status's colour (ADR-0021)
        t1 = page.evaluate("window.miniview.internals.shell().M.run.t1")
        check("the page opens with no errors", not page.logs, page.logs)
        counts = page.evaluate("[document.getElementById('alarmsN').textContent, document.getElementById('problemsN').textContent]")
        check("must fail: the Alarms count is the alarms, an alert counted once though it records its enter and its exit (STABILIZE-E, E1c): "
              "two alerts and a jump are 3; the Problems count is the 3 contacts and 2 alerts", counts == ["3", "5"], counts)

        # ---- contacts on the map ---------------------------------------------------------------------------------------
        pr = problems(page)
        cs = (pr or {}).get("contacts") or []
        check("must fail: one marker per contact's enter (its exit has none), in the world frame, shown", isinstance(pr, dict) and pr.get("visible") is True
              and [round(c["t"], 3) for c in cs] == sorted(CONTACT_AT), pr)
        check("must fail: a contact with a contact point is marked at `pos`; one without is marked at its `truth` position",
              len(cs) == 3 and all(close(c["at"], CONTACT_AT[round(c["t"], 3)][0]) and c["from"] == CONTACT_AT[round(c["t"], 3)][1] for c in cs), cs)
        check("... each says its part and obstacle", [(c["part"], c["obstacle"]) for c in cs] == [("foot_l", "sofa"), ("head", "door"), ("foot_r", "wall")], cs)
        check("must fail: the markers are in the contact colour (not a status's or a severity's)", all(c.get("hex") and page.evaluate(
            "(h) => { const e = document.createElement('i'); e.style.color = h; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }", c["hex"]) == contact_c
            for c in cs) and bool(cs), (cs, contact_c))

        lg = page.evaluate("[...document.querySelectorAll('#legend span')].map((e) => [e.textContent, e.querySelector('i').className])")
        check("must fail: the legend keys the contact cross and the alert ring, each with its shape", ["Contact", "x"] in lg and ["Alert distance", "ring"] in lg, lg)

        # ---- a click on a marker seeks (it is dimmed, the playhead being before it) ---------------------------------------------------
        at(page, 0)
        px = probe(page, f"{HOOK}.project({[0.55, 0.6, 0.05]})")
        if isinstance(px, list):
            page.mouse.click(px[0], px[1])
        until(page, "Math.abs(window.miniview.state().t - 1.5) < 0.06")
        check("must fail: a click on a contact marker seeks to its time, dimmed or not", abs(page.evaluate("window.miniview.state().t") - 1.5) < 0.06, page.evaluate("window.miniview.state().t"))
        # the inventory's open item: a click on a pin also selects it, as a click on a robot or a cell does; the Selection tab says what it is
        sel = probe(page, "(() => { const s = window.miniview.state().selection, el = document.getElementById('inspBody'); return { s, tab: window.miniview.state().panels?.tab ?? null, text: el ? el.textContent : '' }; })()") or {}
        s = sel.get("s") or {}
        check("must fail: the click selects the contact: the selection is the pin, at its time and place, and the Selection tab names its part and obstacle",
              s.get("kind") == "pin" and s.get("pin") == "contact" and abs((s.get("t") or 0) - 1.5) < 1e-6 and close(s.get("position"), [0.55, 0.6])
              and "foot_l" in sel.get("text", "") and "sofa" in sel.get("text", ""), sel)

        at(page, 2.0)
        xy = probe(page, f"{HOOK}.project({[0.55, 0.6, 0.05]})")
        got = probe(page, f"{HOOK}.pixelAt({xy[0]}, {xy[1]})") if isinstance(xy, list) else None
        want = [int(v) for v in contact_c[contact_c.index("(") + 1:-1].replace(",", " ").split()[:3]]
        check("must fail: the first contact's cross is drawn in the contact colour, at full strength once the playhead is past it",
              isinstance(got, list) and all(abs(g - w) < 45 for g, w in zip(got, want)), (got, want))

        # ---- the alert's ring ------------------------------------------------------------------------------------------
        at(page, 1.5)
        r = ring(page)
        check("must fail: inside the first alert's span the ring is shown, of the radius the run recorded (not the profile's 0.13), round the truth at the playhead",
              r.get("visible") is True and abs((r.get("r") or 0) - ALERT_A) < 1e-6 and close(r.get("centre"), [0.5, 0.0]) and close([r.get("from"), r.get("to")], [1.3, 1.9]), r)
        rim = [0.5 + ALERT_A, 0.0, 0.03]
        xy = probe(page, f"{HOOK}.project({rim})")
        got = probe(page, f"{HOOK}.pixelAt({xy[0]}, {xy[1]})")
        want = [int(v) for v in ring_c[ring_c.index("(") + 1:-1].replace(",", " ").split()[:3]]
        check("must fail: the ring is drawn, in the ring colour (not the warn status's), at the recorded distance from the truth", all(abs(a - w) < 45 for a, w in zip(got, want)), (got, want))
        at(page, 1.0)
        got0 = probe(page, f"{HOOK}.pixelAt({xy[0]}, {xy[1]})")
        check("must fail: before the span there is no ring (nothing drawn where it was)", ring(page).get("visible") is False and ring(page).get("r") is None
              and any(abs(a - w) > 45 for a, w in zip(got0, want)), (ring(page), got0))
        for t, why in ((1.9, "at the exit (the trunk is out)"), (2.2, "between the spans"), (2.9, "just before the second")):
            at(page, t)
            check(f"must fail: {why}, t={t}, no ring", ring(page).get("visible") is False, ring(page))
        at(page, 1.3)
        check("the ring is there at the enter itself", ring(page).get("visible") is True, ring(page))
        at(page, 3.5)
        r = ring(page)
        check("must fail: the second alert's ring has its own recorded distance, round the truth there",
              r.get("visible") is True and abs((r.get("r") or 0) - ALERT_B) < 1e-6 and close(r.get("centre"), [2.5, 0.0]) and r.get("from") == 3.0, r)
        at(page, t1)
        r = ring(page)
        check("must fail: an enter with no exit lasts to the run's end: the ring is there at the last tick, its span ends at the run's end",
              r.get("visible") is True and abs(r.get("to") - t1) < 1e-6, (r, t1))

        # ---- the pins follow the playhead --------------------------------------------------------------------------------------
        at(page, 2.0)
        pins = probe(page, f"{HOOK}.anomalies()")
        by = {round(q["t"], 3): q.get("past") for q in (pins or {}).get("pins", [])}
        check("must fail: an anomaly pin at or before the playhead is at full strength, one after it dimmed (past says which)",
              by == {1.3: True, 1.9: True, 2.2: False, 3.0: False}, pins)
        check("must fail: a contact marker likewise", {round(c["t"], 3): c.get("past") for c in cts(page)} == {1.5: True, 2.4: False, 3.6: False}, problems(page))
        at(page, 2.4)
        check("a pin whose time is the playhead's is not dimmed (at or before)", {round(c["t"], 3): c.get("past") for c in cts(page)}.get(2.4) is True, problems(page))
        at(page, 2.2)
        by = {round(q["t"], 3): q.get("past") for q in probe(page, f"{HOOK}.anomalies()")["pins"]}
        check("... nor an anomaly's", by[2.2] is True and by[3.0] is False, by)
        # the line from the jump's believed place to its true one dims with its pins (stage 2's open item); read from the drawn objects: the line is
        # about 30 px long under its two pins and beside the path, so no pixel of it stands alone
        at(page, 2.0)
        before = (probe(page, f"{HOOK}.lines()") or {}).get("events")
        at(page, 2.3)
        after = (probe(page, f"{HOOK}.lines()") or {}).get("events")
        check("must fail: the line from an anomaly's belief to its truth is drawn dimmed until the playhead reaches it, at full strength after, as its pins",
              before == [{"t": 2.2, "full": False, "dimmed": True}] and after == [{"t": 2.2, "full": True, "dimmed": False}], (before, after))

        # the dimming is drawn, not only said: the marker's centre is further from the floor's colour when past
        LOOK = """([x, y]) => { const bg = window.miniview.internals.adapter.pixelAt(x + 40, y), d = [];
          for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 2; dy++) { const c = window.miniview.internals.adapter.pixelAt(x + dx, y + dy); d.push(Math.abs(c[0] - bg[0]) + Math.abs(c[1] - bg[1]) + Math.abs(c[2] - bg[2])); }
          return Math.max(...d); }"""
        px = probe(page, f"{HOOK}.project({[0.55, 0.6, 0.05]})")
        at(page, 1.0)
        dim = probe(page, f"({LOOK})({px})")
        at(page, 1.6)
        full = probe(page, f"({LOOK})({px})")
        check("must fail: the marker the playhead has not reached is drawn fainter than the one it has", isinstance(dim, (int, float)) and isinstance(full, (int, float))
              and full > 60 and dim < 0.75 * full, (dim, full))

        # ---- the map frame has none of it --------------------------------------------------------------------------------------
        at(page, 1.5)
        call(page, "window.miniview.setFrame('map')")
        pr = problems(page)
        check("must fail: in the map frame there are no contact markers and no ring (they are in the world frame, as the truth is)",
              isinstance(pr, dict) and pr.get("contacts") == [] and ring(page).get("visible") is False, pr)
        call(page, "window.miniview.setFrame('world')")
        call(page, "window.miniview.setVisible('anomalies', false)")
        check("the anomalies layer's switch hides the markers and the ring too", (problems(page) or {}).get("visible") is False and ring(page).get("visible") is False, problems(page))
        call(page, "window.miniview.setVisible('anomalies', true)")

        # ---- the problems lane ---------------------------------------------------------------------------------------------------
        BARS = """[...document.querySelectorAll('#plane .pb')].map((m) => { const r = m.getBoundingClientRect();
          return { cls: m.className, from: +m.dataset.from, label: m.getAttribute('aria-label'), glyph: m.querySelector('.g')?.textContent, left: r.left, right: r.right, color: getComputedStyle(m).color }; })"""
        bars = probe(page, BARS)
        check("must fail: the lane and its label are shown, one bar per contact and per alert", isinstance(bars, list) and len(bars) == 5
              and probe(page, "!document.getElementById('plane').hidden && !document.getElementById('plabel').hidden") is True
              and "5" in page.evaluate("document.getElementById('plabel').textContent"), bars)
        kinds = [(b_["cls"].split()[1], round(b_["from"], 3)) for b_ in bars] if isinstance(bars, list) and len(bars) == 5 else None
        check("must fail: contacts and alerts apart, each bar starting at its enter", kinds == [("alert", 1.3), ("contact", 1.5), ("contact", 2.4), ("alert", 3.0), ("contact", 3.6)], kinds)
        check("must fail: a status is not colour alone: a contact bar is the error colour with its glyph and the word `error`, an alert bar the warn colour with its glyph and `warning`",
              isinstance(bars, list) and len(bars) == 5
              and all(b_["color"] == (err if "contact" in b_["cls"] else warn) and b_["glyph"] == ("✕" if "contact" in b_["cls"] else "▲")
                      and ("error" if "contact" in b_["cls"] else "warning") in b_["label"] for b_ in bars), bars)
        check("... a label says the part, the obstacle and the span", isinstance(bars, list) and len(bars) == 5 and "foot_l" in bars[1]["label"] and "sofa" in bars[1]["label"]
              and "1.50" in bars[1]["label"] and "1.80" in bars[1]["label"], bars and bars[1]["label"])
        wid = [b_["right"] - b_["left"] for b_ in bars] if isinstance(bars, list) and len(bars) == 5 else None
        check("must fail: a bar is as long as its span (the 0.3 s contact against the 0.2 s one)", wid is not None and 1.3 < wid[1] / wid[2] < 1.7, wid)
        at(page, t1)
        end_x = page.evaluate("document.getElementById('ph').getBoundingClientRect().left")
        bars = probe(page, BARS)
        check("must fail: the open alert's and the open contact's bars reach the playhead at the run's end", isinstance(bars, list) and len(bars) == 5
              and abs(bars[3]["right"] - end_x) < 3 and abs(bars[4]["right"] - end_x) < 3, (bars and [bars[3]["right"], bars[4]["right"]], end_x))
        at(page, 0)
        try_click(page, "#plane .pb.contact >> nth=1")
        until(page, "Math.abs(window.miniview.state().t - 2.4) < 0.06")
        check("must fail: a click on a problems bar seeks to the span's start", abs(page.evaluate("window.miniview.state().t") - 2.4) < 0.06, page.evaluate("window.miniview.state().t"))
        try_click(page, "#plane .pb.alert >> nth=0")
        until(page, "Math.abs(window.miniview.state().t - 1.3) < 0.06")
        check("... an alert's too", abs(page.evaluate("window.miniview.state().t") - 1.3) < 0.06, page.evaluate("window.miniview.state().t"))
        at(page, 0)
        page.focus("#plane .pb.contact >> nth=1")
        page.keyboard.press("Enter")
        until(page, "Math.abs(window.miniview.state().t - 2.4) < 0.06")
        check("must fail: a problems bar is reached by the keyboard (a button in the tab order) and Enter seeks to its start",
              page.evaluate("document.activeElement?.classList.contains('pb')") is True
              and page.evaluate("document.activeElement.getAttribute('role')") == "button"
              and abs(page.evaluate("window.miniview.state().t") - 2.4) < 0.06, page.evaluate("window.miniview.state().t"))
        check("the alarms lane still has the anomalies, one mark each", page.evaluate("document.querySelectorAll('#alane .mk.al').length") == 4
              and page.evaluate("document.querySelectorAll('#mlane .mk').length") >= 9)
        check("no console error", not page.logs, page.logs)

        # ---- phone width -----------------------------------------------------------------------------------------------------------------
        ph = open_page(b, "prob1", width=390, height=844)
        sw = ph.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth, innerWidth]")
        box = probe(ph, "(() => { const r = document.querySelector('#plane .pb').getBoundingClientRect(); return [r.left, r.right, r.width, document.getElementById('plane').getBoundingClientRect().top]; })()")
        check("must fail: at 390 px there is no sideways scroll and the problems lane's bars are on the screen", max(sw[:2]) <= sw[2]
              and isinstance(box, list) and 0 <= box[0] and box[1] <= 390 and box[2] > 0, (sw, box))
        check("... and no console error", not ph.logs, ph.logs)

        # ---- Space on a bar seeks too (a button's keys) ------------------------------------------------------------------------------------
        page.bring_to_front()               # a tab behind the phone page gets no animation frames: a play there would not move the playhead
        at(page, 1.0)
        page.focus("#plane .pb.contact >> nth=1")
        page.keyboard.press(" ")
        page.wait_for_timeout(700)          # Space is also the page's play key: a playhead that runs past 2.4 is a play, not a seek
        sp = page.evaluate("[window.miniview.state().t, document.getElementById('playBtn').title]")
        check("must fail: Space on a problems bar seeks to its start, as Enter does (and does not start playing)",
              abs(sp[0] - 2.4) < 0.06 and sp[1].startswith("Play"), sp)

        # ---- two contacts open at once -----------------------------------------------------------------------------------------------------
        lanes = lambda pg: pg.evaluate("[...document.querySelectorAll('#plane .pb')].map((m) => m.getAttribute('aria-label'))")        # noqa: E731
        both = open_page(b, "both1")
        lb = lanes(both)
        check("must fail: two parts on one box at once (the later one off first): each bar ends at its own part's exit", any("foot_l on box, from 1.20 s to 1.80 s" in x for x in lb)
              and any("foot_r on box, from 1.30 s to 1.50 s" in x for x in lb) and len(lb) == 2 and not both.logs, (lb, both.logs))

        # ---- a run evaluated by the MuJoCo checker: its listed contacts --------------------------------------------------------------------
        bare = open_page(b, "bare1")
        at(bare, 3.0)
        cb = cts(bare)
        check("must fail: a contact with neither a point nor a truth position gets its cross at the truth track at its time, said to come from it",
              len(cb) == 1 and close(cb[0]["at"], [1.0, 0.0]) and cb[0]["from"] == "track" and not bare.logs, (cb, bare.logs))

        mj = open_page(b, "mjc1")
        at(mj, 3.0)
        lm, cm = lanes(mj), cts(mj)
        check("must fail: a checker-evaluated run shows each listed contact: a bar each, and a cross at its point, else at the truth at its time",
              len(lm) == 2 and all("contact" in x for x in lm) and len(cm) == 2
              and close(cm[0]["at"], [1.0, 0.3]) and close(cm[1]["at"], [1.5, 0.0]) and not mj.logs, (lm, cm, mj.logs))

        # ---- exits written late: the bar and the ring end at the moment the record is about, not at the record's own time ------------------
        late = open_page(b, "late1")
        at(late, 1.8)
        ll = lanes(late)
        check("must fail: an exit written late ends its bar at the moment it is about (alert 1.60 s, contact 2.40 s to 2.80 s), not at its record's time",
              any("from 1.20 s to 1.60 s" in x for x in ll) and any("foot_l on box, from 2.40 s to 2.80 s" in x for x in ll) and len(ll) == 2, ll)
        check("must fail: ... and the ring is gone at 1.8 s, after the exit's moment and before its record's time", ring(late).get("visible") is False
              and not late.logs, (ring(late), late.logs))
        pins = [round(x["t"], 3) for x in ((late.evaluate(f"{HOOK}.anomalies()") or {}).get("pins") or [])]
        check("must fail: ... and the map's marks are at those moments: the alert's pins at 1.2 and 1.6 s, the contact's cross at 2.4 s",
              sorted(pins) == [1.2, 1.6] and [round(c["t"], 3) for c in cts(late)] == [2.4], (pins, cts(late)))
        al = late.evaluate("[...document.querySelectorAll('#alane .mk.al')].map((m) => m.getAttribute('aria-label'))")
        check("must fail: ... and the alarms lane's marks too: the alert's enter at 1.20 s and its exit at 1.60 s, not at 2.10 s",
              len(al) == 2 and any("at 1.20 s" in x for x in al) and any("at 1.60 s" in x for x in al) and not any("at 2.10 s" in x for x in al), al)
        xs = late.evaluate("(() => { const b = document.querySelector('#plane .pb.alert'), m = document.querySelector(\"#alane .mk.al[aria-label*='at 1.60 s']\");"
                           " return b && m ? [parseFloat(b.style.left) + parseFloat(b.style.width), parseFloat(m.style.left)] : null; })()")
        check("must fail: ... drawn where the alert's bar ends (1.60 s), not at its record's time", bool(xs) and abs(xs[0] - xs[1]) < 0.01, xs)
        late.click("#alane .mk.al[aria-label*='at 1.60 s']")
        until(late, "Math.abs(window.miniview.state().t - 1.6) < 0.06")
        check("must fail: ... and a click on the exit's mark seeks to 1.60 s", abs(late.evaluate("window.miniview.state().t") - 1.6) < 0.06,
              late.evaluate("window.miniview.state().t"))

        # ---- a short alert in a long run: the bar is as long as the alert, the click target stays large --------------------------------
        sh = open_page(b, "short1")
        PH = "(() => { const r = document.getElementById('ph').getBoundingClientRect(); return r.left + r.width / 2; })()"
        at(sh, 30.0)
        x0 = sh.evaluate(PH)
        at(sh, 30.1)
        x1 = sh.evaluate(PH)
        bar = probe(sh, "(() => { const r = document.querySelector('#plane .pb.alert').getBoundingClientRect(); return [r.left, r.right]; })()")
        check("must fail: a 0.1 s alert's bar starts and ends where the playhead stands at its enter and exit (within 2 px), however short",
              isinstance(bar, list) and abs(bar[0] - x0) < 2 and abs(bar[1] - x1) < 2 + 3, (bar, x0, x1))
        at(sh, 10.0)
        try_click(sh, "#plane .pb.alert")
        until(sh, "Math.abs(window.miniview.state().t - 30.0) < 0.06")
        check("... and a click on it still seeks to its start", abs(sh.evaluate("window.miniview.state().t") - 30.0) < 0.06 and not sh.logs,
              (sh.evaluate("window.miniview.state().t"), sh.logs))

        # ---- a record from before contact and alert events: the lane says they are not in it, and what the verdict said -------------------
        old = open_page(b, "old1")
        at(old, 2.0)
        note = probe(old, "(() => { const p = document.getElementById('plane'); return p.hidden ? null : p.textContent; })()")
        check("must fail: a record from before contact and alert events shows the problems lane with a note that they are not recorded, and the verdict's words",
              isinstance(note, str) and "not recorded" in note and "head into door" in note and not old.logs, (note, old.logs))

        # ---- a run with none --------------------------------------------------------------------------------------------------------------
        clean = open_page(b, "clean1")
        at(clean, 2.0)
        pr = problems(clean)
        check("must fail: a run with no problem has no problems lane (it and its label hidden), no marker and no ring", isinstance(pr, dict)
              and probe(clean, "document.getElementById('plane').hidden && document.getElementById('plabel').hidden && document.getElementById('plane').children.length === 0") is True
              and pr.get("contacts") == [] and ring(clean).get("visible") is False and not clean.logs, (pr, clean.logs))
        b.close()
    httpd.shutdown()

check.done()
