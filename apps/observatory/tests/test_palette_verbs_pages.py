"""The palette's run verbs (2026-12-07, after the replay's stages), in headless Chromium: the next and previous problem (the problems lane's spans), finding
(the analysis) and the tightest point (the playhead goes there), the inspector's tabs, the moment as JSON, clearing the selection, the scene's next newer and
older run and the next older one the evaluator failed or gave no verdict, the evaluator's verdict in each `Open run` title, the keyboard shortcuts, the
detectors and the video export. Each is listed only where it applies, and does what it says. No page errors.
Run: cd apps/observatory && uv run python tests/test_palette_verbs_pages.py"""

import json
import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, get, make_run, serve, tick
from observatory.shots import launch

check = Checks("PALETTE VERBS PAGES")
SCENE = {"id": "room", "name": "A room", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
# a wall whose near face is y = 0.45: the walk below comes to 0.06 m of it at 2.4 s
LAYOUT = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True}]}
IDS = "[...document.querySelectorAll('.pal-row')].map((r) => r.dataset.verb)"
TITLES = "Object.fromEntries([...document.querySelectorAll('.pal-row')].map((r) => [r.dataset.verb, r.querySelector('.pal-title').textContent]))"
OPEN = "!!document.querySelector('.pal') && !document.querySelector('.pal').hidden"
MSG = "(() => { const m = document.getElementById('verbmsg'); return m && !m.hidden ? m.textContent : null; })()"


def walk(k):
    return 0.05 + 0.34 * k / 14 if k <= 14 else 0.39 - 0.3 * (k - 14) / 15


def ticks(n=30):
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.0, walk(k), 0.0], truth=[0.0, walk(k), 0.0]) for k in range(n)]


def alert(t, phase):
    values = {"phase": phase, "obstacle": "wall", "clearance_m": 0.19, "alert_m": 0.2, "truth_t": round(100 + t, 3)}
    return (t, "event", {"kind": "anomaly", "text": f"anomaly proximity_alert: {phase}", "notable": True, "t_src": t,
                         "raw": {"anomaly": "proximity_alert", "source": "harness", "severity": "minor", "detector": "proximity_alert", "values": values, "truth": [0.0, 0.3]}})


def contact(t, phase):
    return (t, "event", {"kind": "contact", "text": f"contact {phase}", "notable": True, "t_src": None,
                         "raw": {"phase": phase, "t": t, "part": "foot_l", "obstacle": "wall", "by": "simulator", "truth": [0.0, 0.4]}})


def evaluated(t, outcome):
    raw = {"why": outcome, "pass": {"pass": True, "fail": False, "nv": None}[outcome], "failed": ["contact"] if outcome == "fail" else [],
           "no_verdict": "rtf_low" if outcome == "nv" else None}
    return (t, "event", {"kind": "evaluated", "text": f"evaluated {outcome}", "notable": True, "t_src": None, "raw": raw})


def records(*events, n=30):
    tk = ticks(n)
    return sorted([(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}), *tk, *events, (tk[-1][0] + 0.05, "end", {"verdict": "ended"})], key=lambda r: r[0])


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    data = Path(tmp) / "data"
    lay = Path(tmp) / "layout.json"
    lay.write_text(json.dumps(LAYOUT))
    os.environ["OBSERVATORY_LAYOUT"] = str(lay)
    cat = catalog(data)
    cat.put_scene(SCENE)
    cat.put_scene({**SCENE, "id": "hall99", "name": "A hall"})      # a scene whose name holds what a time outside the run reads as
    # newest first in the index: r4 (pass), r3 (the one looked at: an alert and a contact), r2 (no verdict), r1 (fail)
    make_run(data, "duck/room/r1", records(evaluated(3.9, "fail")), started_at_ns=1_700_000_000 * 10**9)
    make_run(data, "duck/room/r2", records(evaluated(3.9, "nv")), started_at_ns=1_710_000_000 * 10**9)
    make_run(data, "duck/room/r3", records(alert(1.6, "enter"), alert(2.0, "exit"), contact(2.6, "enter"), contact(2.8, "exit"), evaluated(3.9, "fail")),
             started_at_ns=1_720_000_000 * 10**9)
    make_run(data, "duck/room/r4", records(evaluated(3.9, "pass")), started_at_ns=1_730_000_000 * 10**9)
    make_run(data, "duck/hall99/empty", [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}), (0.5, "end", {"verdict": "ended"})],
             started_at_ns=1_690_000_000 * 10**9)      # another scene: a run that ended before any tick
    cat.scan()
    httpd, base = serve(cat, follow=False)
    found = get(base, "/api/v1/runs/duck/room/r3/anomalies")[1]
    tight = get(base, "/api/v1/runs/duck/room/r3/tightest")[1]["tightest"]
    b = launch(p)
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark", permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    pg.set_default_timeout(15000)
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    def ready():
        pg.wait_for_function("window.__ready === true")

    def open_pal():
        pg.evaluate("document.activeElement && document.activeElement.blur()")
        pg.keyboard.press("Control+k")
        pg.wait_for_function(OPEN)

    def listing():
        open_pal()
        out = pg.evaluate(TITLES)
        pg.keyboard.press("Escape")
        return out

    def run_verb(vid):
        open_pal()
        pg.click(f'.pal-row[data-verb="{vid}"]')
        pg.wait_for_function(f"!({OPEN})")

    def at(t):
        pg.evaluate("window.__ready = false")
        pg.evaluate(f"window.miniview.setTime({t})")
        ready()

    boot(pg, f"{base}/web/three/#scene=room&run=duck/room/r3&view=top", "window.miniview !== undefined", 30000)
    ready()
    # the analysis and the tightest point arrive after the run opens
    pg.wait_for_function("!!document.querySelector('#inspBody .tp-go')", timeout=30000)
    pg.wait_for_function("window.miniview.found && window.miniview.found().available !== null", timeout=30000)
    at(1.0)
    v = listing()

    # ---- the run's problems, findings and tightest point ---------------------------------------------------------------------------------
    check("must fail: a run with problems lists the next and previous problem", "problem.next" in v and "problem.prev" in v, sorted(v))
    run_verb("problem.next")
    pg.wait_for_function("Math.abs(window.miniview.state().t - 1.6) < 1e-6")
    run_verb("problem.next")
    pg.wait_for_function("Math.abs(window.miniview.state().t - 2.6) < 1e-6")
    check("must fail: `Next problem` goes to the alert (1.6 s), then the contact (2.6 s)", abs(pg.evaluate("window.miniview.state().t") - 2.6) < 1e-6)
    run_verb("problem.prev")
    pg.wait_for_function("Math.abs(window.miniview.state().t - 1.6) < 1e-6")
    check("must fail: `Previous problem` goes back to the alert", abs(pg.evaluate("window.miniview.state().t") - 1.6) < 1e-6)
    run_verb("problem.prev")
    pg.wait_for_function(f"({MSG} || '').includes('no problem before')")
    check("... and says so where there is none before, the playhead kept", abs(pg.evaluate("window.miniview.state().t") - 1.6) < 1e-6, pg.evaluate(MSG))

    ft = sorted({a["t"] for a in found.get("found", [])})
    v = listing()
    check("must fail: the next and previous finding are listed exactly when the analysis found something", ("found.next" in v) == bool(ft), (ft, sorted(v)))
    if ft:
        at(1.0)
        run_verb("found.next")
        pg.wait_for_function(f"Math.abs(window.miniview.state().t - {ft[0]}) < 1e-6")
        check("must fail: `Next finding` goes to the first finding", abs(pg.evaluate("window.miniview.state().t") - ft[0]) < 1e-6, (ft, pg.evaluate("window.miniview.state().t")))
    title = v.get("tightest.go", "")
    check("must fail: `Go to the tightest point` is listed with its clearance, obstacle and time", f"{tight['clearance_m']:.3f} m to wall at {tight['t']:.2f} s" in title, title)
    at(1.0)
    run_verb("tightest.go")
    pg.wait_for_function(f"Math.abs(window.miniview.state().t - {tight['t']}) < 1e-6")
    check("must fail: it goes there", abs(pg.evaluate("window.miniview.state().t") - tight["t"]) < 1e-6)

    # ---- a time typed into the palette ---------------------------------------------------------------------------------------------------
    CASES = ["2.5", "2.5s", "2.5 s", "t 2.5", "T=2.5", "0:02.5", "1:02", "ch30", "2.5.1", "1:75", "", "1:5", "1:05"]
    got = pg.evaluate(f"import('/web/shell/verbs.js').then((m) => {json.dumps(CASES)}.map(m.typedTime))")
    check("must fail: a typed time reads seconds, `s`, `t`, `t=` and minutes:seconds (two digits of seconds), and nothing else",
          got == [2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 62, None, None, None, None, None, 65], list(zip(CASES, got)))
    check("must fail: with nothing typed `Go to a time` is not listed", "time.go" not in listing())
    at(1.0)
    open_pal()
    pg.keyboard.type("2.5")
    first = pg.evaluate("(() => { const r = document.querySelector('.pal-row'); return r && [r.dataset.verb, r.querySelector('.pal-title').textContent]; })()")
    check("must fail: typing `2.5` lists `Go to 2.50 s` first", first == ["time.go", "Go to 2.50 s"], first)
    pg.keyboard.press("Enter")
    pg.wait_for_function("Math.abs(window.miniview.state().t - 2.5) < 1e-6")
    check("must fail: Enter goes there", abs(pg.evaluate("window.miniview.state().t") - 2.5) < 1e-6, pg.evaluate("window.miniview.state().t"))
    t0, t1 = pg.evaluate("window.miniview.state().t_range")
    open_pal()
    pg.keyboard.type("99")      # the span read before the palette opened (t0, t1 below)
    rows = pg.evaluate("[...document.querySelectorAll('.pal-row')].map((r) => [r.dataset.verb, r.querySelector('.pal-title').textContent])")
    check("must fail: a time outside the run comes after what the words match (`Open scene: hall99`), and says so, with the run's span",
          len(rows) >= 2 and "hall99" in rows[0][0] and ["time.go", f"99.00 s is not in this run ({t0:.2f} to {t1:.2f} s)"] in rows[1:], (rows[:4], t0, t1))
    pg.keyboard.press("Escape")
    open_pal()
    pg.keyboard.type("199")     # nothing else matches: the time's row is the only one
    pg.keyboard.press("Enter")
    pg.wait_for_function(f"({MSG} || '').includes('not in this run')")      # at once: the palette had ignored an Enter while the last verb still ran
    check("... and Enter leaves the playhead where it was, with the message", abs(pg.evaluate("window.miniview.state().t") - 2.5) < 1e-6, pg.evaluate(MSG))

    # ---- the inspector ------------------------------------------------------------------------------------------------------------------
    v = listing()
    check("must fail: the inspector's other tabs are listed, not the one shown", "insp.sel" in v and "insp.decided" in v and "insp.moment" not in v, sorted(k for k in v if k.startswith("insp.")))
    run_verb("insp.decided")
    check("must fail: `Inspector: Decided` shows that tab", pg.evaluate("window.miniview.state().tab") == "decided", pg.evaluate("window.miniview.state().tab"))
    run_verb("moment.json")
    pg.wait_for_function(f"({MSG} || '').includes('copied as JSON')")
    clip = json.loads(pg.evaluate("navigator.clipboard.readText()"))
    check("must fail: `Copy this moment as JSON` copies the Moment tab's JSON at the playhead, and shows that tab",
          abs(clip.get("t") - pg.evaluate("window.miniview.state().t")) < 1e-6 and "belief" in clip and pg.evaluate("window.miniview.state().tab") == "moment", (clip, pg.evaluate("window.miniview.state().tab")))
    # a run with no ticks and no signals yet: its Moment has no JSON, and the verb says so instead of copying the last run's
    pg.evaluate("navigator.clipboard.writeText('unchanged')")
    pg.evaluate("window.miniview.load('hall99', 'duck/hall99/empty')")
    pg.wait_for_function("window.miniview.state().run === 'duck/hall99/empty'")
    pg.wait_for_function("(document.getElementById('inspBody')?.textContent || '').includes('no ticks yet') || window.miniview.state().tab !== 'moment'")
    run_verb("moment.json")
    pg.wait_for_function(f"!!({MSG})")
    msg, clip2 = pg.evaluate(MSG), pg.evaluate("navigator.clipboard.readText()")
    check("must fail: on a run with no ticks yet `Copy this moment as JSON` says there is none, and copies nothing (not the last run's moment)",
          "no moment" in (msg or "").lower() and clip2 == "unchanged", (msg, clip2))
    pg.evaluate("window.miniview.load('room', 'duck/room/r3')")
    pg.wait_for_function("window.miniview.state().run === 'duck/room/r3'")
    ready()
    check("with nothing selected, `Clear the selection` is not listed", "sel.clear" not in listing())
    pg.evaluate("window.miniview.select({kind: 'robot', index: 1})")
    check("must fail: with a selection it is, and clears it", "sel.clear" in listing())
    run_verb("sel.clear")
    check("... it clears it", pg.evaluate("window.miniview.state().selection") is None, pg.evaluate("window.miniview.state().selection"))

    # ---- the scene's other runs -------------------------------------------------------------------------------------------------------
    v = listing()
    check("must fail: the next newer and older runs of the scene are named with the evaluator's verdict",
          v.get("run.newer", "").endswith("r4 (PASS)") and v.get("run.older", "").endswith("r2 (NO VERDICT)"), (v.get("run.newer"), v.get("run.older")))
    check("must fail: the next older failed run and the next older run with no verdict: r1 and r2, not r3 itself",
          v.get("run.next.fail", "").endswith(": r1") and v.get("run.next.noverdict", "").endswith(": r2"), (v.get("run.next.fail"), v.get("run.next.noverdict")))
    check("must fail: each `Open run` title has the evaluator's verdict", v.get("run.open.duck/room/r1", "").endswith("(FAIL)") and v.get("run.open.duck/room/r4", "").endswith("(PASS)"),
          (v.get("run.open.duck/room/r1"), v.get("run.open.duck/room/r4")))
    open_pal()
    pg.keyboard.type("room fail")      # the palette matches the letters in order: the scene, then the verdict, as the title reads
    shown = pg.evaluate(IDS)
    pg.keyboard.press("Escape")
    check("must fail: typing `room fail` finds the scene's failed runs", "run.open.duck/room/r1" in shown and "run.open.duck/room/r4" not in shown, shown[:8])
    run_verb("run.next.fail")
    pg.wait_for_function("window.miniview.state().run === 'duck/room/r1'")
    ready()
    check("must fail: `Open the next failed run` opens it", pg.evaluate("window.miniview.state().run") == "duck/room/r1", pg.evaluate("window.miniview.state().run"))
    v = listing()
    check("the oldest run has no older one, nor a next failed one", "run.older" not in v and "run.next.fail" not in v and v.get("run.newer", "").endswith("r2 (NO VERDICT)"),
          sorted(k for k in v if k.startswith("run.") and not k.startswith("run.open")))

    # ---- the keys, the detectors, the export -------------------------------------------------------------------------------------------
    run_verb("help.keys")
    check("must fail: `Show the keyboard shortcuts` shows them", pg.evaluate("!!document.querySelector('.help')"))
    pg.keyboard.press("Escape")
    pg.evaluate("document.querySelector('.help') && document.querySelector('.help').remove()")
    pg.evaluate(f"window.miniview.load('room', 'duck/room/r3')")
    ready()
    pg.wait_for_function("window.miniview.found && window.miniview.found().available !== null", timeout=30000)
    v = listing()
    check("must fail: the detectors' two verbs are listed once the analysis has answered", "det.open" in v and "det.reset" in v, sorted(k for k in v if k.startswith("det.")))
    run_verb("det.open")
    check("must fail: `Detectors: choose` opens their popover", pg.evaluate("[...document.querySelectorAll('h6')].some((h) => h.textContent === 'Detectors' && h.offsetParent !== null)"))
    pg.evaluate("window.miniview.internals.msgClear && window.miniview.internals.msgClear()")
    run_verb("det.reset")       # with the popover still open: pressing its button again would close it, and the reset row with it
    pg.wait_for_timeout(300)
    check("`Detectors: back to the defaults` works after `choose` (opening the palette closes their popover)",
          "not on the page" not in (pg.evaluate(MSG) or ""), pg.evaluate(MSG))
    pg.keyboard.press("Escape")
    dis = pg.evaluate("document.getElementById('exportBtn').disabled")
    check("`Export this run as a video` is listed exactly when its button is enabled", ("export.video" in listing()) == (not dis), dis)
    check("no page error", not errs, errs)
    b.close()
    httpd.shutdown()
check.done()
