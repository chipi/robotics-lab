"""Mission Control's page, the gaps of the review of 2026-12-07 (RFC-0014 section 3.4; items 8A and 9A), in headless Chromium as test_page_review.py does it:
the real server (two fake robots), the page driven by what a person does, an answer held or rewritten by the browser's own route where the check is that a
late or odd one does not win. No fixed sleeps: a wait is for a condition; a check that something did NOT happen waits for a signal that the late answer landed.

  8A  every real run takes two presses: the library's Run and a plan proposal's Run as Run now does (a simulator robot stays one press)
  9A  an out-of-order answer does not overwrite the current site, run or robot (loadSite, loadRunDetail, loadRobots, refreshRobot); the alarm list is
      repainted in place, so a focused row keeps focus; the REAL badge, the STOP NOT SENT banner and an armed button fit a 400 px phone
  and a run whose cancel the navigator took (`cancel_requested_at` set, state still running) shows as "cancelling"

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

tmp = Path(tempfile.mkdtemp(prefix="mc-page-gaps-"))
atexit.register(shutil.rmtree, tmp, True)

mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig(robot_file("fake-2"))], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def call(method, path, body=None):
    req = urllib.request.Request(BASE + "/api/v1" + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def wait(page, js, timeout=8000, arg=None):
    page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)


def holds(page, js, timeout=4000, arg=None):
    """True when `js` becomes true within the time; False (not an exception) when it does not, so a missing fix is a FAIL line, not a crash."""
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


def until(pg, pred, timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        pg.wait_for_timeout(30)
    return pred()


ONLY = {x for x in os.environ.get("MC_ONLY", "").split(",") if x}      # MC_ONLY=late,alarm runs only those sections (a mutant's run)
want = lambda *tags: not ONLY or bool(ONLY & set(tags))   # noqa: E731

errors = []
JSON_ERR = lambda status, msg: {"status": status, "content_type": "application/json", "body": json.dumps({"ok": False, "error": {"code": "x", "message": msg}})}   # noqa: E731
POINT = {"kind": "point", "params": {"x": 0.3, "y": 0.1}, "must_not": [], "expect": "reach"}
FINAL = ("reached", "done", "refused", "timeout", "stalled", "cancelled", "failed")


def finished_run(x):
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": x, "y": 0.0}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    end = time.time() + 30
    while call("GET", f"/goal-runs/{rid}")["run"]["state"] not in FINAL and time.time() < end:
        time.sleep(0.1)
    return rid


# two finished runs, two sites each with an object of its own, two library goals (the rehearsal asked for and not)
OLDER, NEWER = finished_run(0.3), finished_run(-0.3)
SITE_A = call("POST", "/sites", {"name": "alpha", "kind": "room"})["site"]["id"]
SITE_B = call("POST", "/sites", {"name": "beta", "kind": "room"})["site"]["id"]
mc.sites.merge_run_objects(SITE_A, [{"id": "n1", "kind": "alphamug", "x": 0.5, "y": 0.5, "confidence": 0.9, "n": 2, "confirmed": True}], "fake-1", {})
mc.sites.merge_run_objects(SITE_B, [{"id": "n1", "kind": "betachair", "x": 0.5, "y": 0.5, "confidence": 0.9, "n": 2, "confirmed": True}], "fake-1", {})
G_NOSIM = call("POST", "/goals", {**POINT, "name": "no-rehearsal", "sim_first": False})["goal"]["id"]
G_SIM = call("POST", "/goals", {**POINT, "name": "rehearsed", "sim_first": True})["goal"]["id"]

REAL_IDS = ("fake-1",)


def real(route):
    """GET /robots and GET /robots/{id} with fake-1 a real robot: the page's `real` is the server's, and a fake adapter is never one."""
    r = route.fetch()
    j = r.json()
    if "robots" in j:
        for x in j["robots"]:
            x["real"] = x["id"] in REAL_IDS
    elif "robot" in j:
        j["robot"]["real"] = j["robot"]["id"] in REAL_IDS
    route.fulfill(response=r, json=j)


ROBOT_URL = re.compile(r".*/api/v1/robots(/[\w-]+)?$")

with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900, scheme="dark"):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        return pg

    def close(pg):
        # a `real` route may still be fetching from the server when the page goes; its fetch then raises in Playwright's
        # thread and the process exits non-zero with every check passed (CI, 493a086)
        pg.unroute_all(behavior="ignoreErrors")
        pg.context.close()

    def go(pg, hash_=""):
        boot(pg, BASE + "/" + hash_, "window.__mc && window.__mc.ready")

    def reqs(pg):
        seen = []
        pg.on("request", lambda r: seen.append((r.method, r.url.split("/api/v1", 1)[-1])) if "/api/v1" in r.url else None)
        return seen

    def runs_posted(seen):
        return [s for s in seen if s[0] == "POST" and re.fullmatch(r"/(goals/\d+/runs|goal-runs)", s[1])]

    # --- 8A: the library's Run and a plan proposal's Run are two presses on a real robot, as Run now is ------------------------------------------------------
    if want('8A'):
        pg = newpage()
        pg.route(ROBOT_URL, real)
        seen = reqs(pg)
        go(pg)
        wait(pg, "!!document.getElementById('robot-fake-1') && document.querySelectorAll('#goal-list [data-action=run]').length >= 2")
        btn = lambda g: f"#goal-list [data-goal='{g}'] [data-action=run]"   # noqa: E731
        pg.evaluate(f"document.querySelector(\"{btn(G_NOSIM)}\").click()")
        check("8A: library Run on a real robot, no rehearsal: the first press posts nothing and arms",
              holds(pg, f"document.querySelector(\"{btn(G_NOSIM)}\").hasAttribute('data-armed')") and not runs_posted(seen), runs_posted(seen))
        check("8A: the armed button says what a second press does", "REAL" in pg.locator(btn(G_NOSIM)).inner_text(), pg.locator(btn(G_NOSIM)).inner_text())
        pg.evaluate(f"document.querySelector(\"{btn(G_NOSIM)}\").click()")
        check("8A: the second press starts the run", until(pg, lambda: ("POST", f"/goals/{G_NOSIM}/runs") in seen), runs_posted(seen))
        wait(pg, "!!document.getElementById('run-state')")
        pg.evaluate(f"document.querySelector(\"{btn(G_SIM)}\").click()")
        check("8A: a library goal that the simulator rehearses first starts on one press, as Run now does", until(pg, lambda: ("POST", f"/goals/{G_SIM}/runs") in seen), runs_posted(seen))

        plan = {"goals": [{"read_back": "go to 0.3, 0.1 (no rehearsal)", "goal": {**POINT, "sim_first": False}},
                          {"read_back": "go to -0.3, 0.1 (rehearsed)", "goal": {**POINT, "params": {"x": -0.3, "y": 0.1}, "sim_first": True}}],
                "dropped": [], "source": "rules", "message": ""}
        pg.route("**/api/v1/plan", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "plan": plan})))
        pg.fill("#say", "go somewhere")
        pg.click("#say-go")
        wait(pg, "document.querySelectorAll('#plan-out [data-action=run-plan]').length === 2")
        before = len(runs_posted(seen))
        pg.evaluate("document.querySelectorAll('#plan-out [data-action=run-plan]')[0].click()")
        check("8A: a plan proposal's Run on a real robot, no rehearsal: the first press posts nothing and arms",
              holds(pg, "document.querySelectorAll('#plan-out [data-action=run-plan]')[0].hasAttribute('data-armed')") and len(runs_posted(seen)) == before, runs_posted(seen))
        pg.evaluate("document.querySelectorAll('#plan-out [data-action=run-plan]')[0].click()")
        check("8A: its second press starts the run", until(pg, lambda: len(runs_posted(seen)) == before + 1), runs_posted(seen))
        pg.evaluate("document.querySelectorAll('#plan-out [data-action=run-plan]')[1].click()")
        check("8A: a proposal the simulator rehearses first starts on one press", until(pg, lambda: len(runs_posted(seen)) == before + 2), runs_posted(seen))

        pg.evaluate("document.getElementById('robot-fake-2').click()")
        wait(pg, "window.__mc.S.robot === 'fake-2'")
        before = len(runs_posted(seen))
        pg.evaluate(f"document.querySelector(\"{btn(G_NOSIM)}\").click()")
        check("8A: on a simulator robot the library's Run is one press, rehearsal or not", until(pg, lambda: len(runs_posted(seen)) == before + 1)
              and not pg.evaluate(f"document.querySelector(\"{btn(G_NOSIM)}\").hasAttribute('data-armed')"), runs_posted(seen))
        close(pg)

    # --- 9A: late answers do not overwrite the current site, run or robot ---------------------------------------------------------------------------------
    if want('late'):
        pg = newpage()
        go(pg)
        wait(pg, "!!document.getElementById('robot-fake-1')")
        # A run an earlier section left going ends while this one holds a request: its goal-run event makes the page reload its robots 120 ms later, and
        # that GET, not the one this section asked for, takes the held slot below (seen as "refreshRobot: the older refresh's late answer ... [STALE]"). The
        # page's stream is closed, so no event reaches it, and its debounced reloads are let out before anything is held.
        pg.evaluate("window.__mc.S.es.close()")
        pg.wait_for_load_state("networkidle")
        kinds = lambda: pg.evaluate("window.__mc.S.objects.map((o) => o.kind)")   # noqa: E731

        # loadSite: the answer for the site left behind comes last
        held = []
        pg.route(f"**/api/v1/sites/{SITE_A}/objects", lambda r: held.append(r))
        pg.evaluate(f"window.__mc.S.site = '{SITE_A}'; void (window.__pa = window.__mc.loadSite())")
        until(pg, lambda: held)
        pg.evaluate(f"window.__mc.S.site = '{SITE_B}'")
        pg.evaluate("window.__mc.loadSite()")
        check("late: the current site's objects are shown", holds(pg, "window.__mc.S.objects.some((o) => o.kind === 'betachair')"), kinds())
        held[0].continue_()
        pg.evaluate("window.__pa")                      # the late loadSite has finished
        check("late: loadSite: a site's late answer does not overwrite the objects of the site now shown", kinds() == ["betachair"], kinds())
        pg.unroute(f"**/api/v1/sites/{SITE_A}/objects")
        pg.evaluate("window.__mc.S.site = null; window.__mc.loadSite()")

        # loadRunDetail: the answer for the run left behind comes last
        held = []
        pg.route(re.compile(rf".*/goal-runs/{OLDER}$"), lambda r: held.append(r))
        pg.evaluate(f"window.__mc.S.run = {OLDER}; void (window.__pr = window.__mc.loadRunDetail({OLDER}))")
        until(pg, lambda: held)
        pg.evaluate(f"window.__mc.S.run = {NEWER}")
        pg.evaluate(f"window.__mc.loadRunDetail({NEWER})")
        shown = lambda: pg.evaluate("document.querySelector('#run-detail h3')?.textContent || ''")   # noqa: E731
        check("late: the current run's detail is shown", holds(pg, f"(document.querySelector('#run-detail h3')?.textContent || '').startsWith('Run #{NEWER} ')"), shown())
        held[0].continue_()
        pg.evaluate("window.__pr")
        check("late: loadRunDetail: a run's late answer does not replace the detail of the run now shown", shown().startswith(f"Run #{NEWER} "), shown())
        pg.unroute(re.compile(rf".*/goal-runs/{OLDER}$"))

        # loadRobots: the older of two calls answers last, with an older state
        label = lambda rid: pg.evaluate("(id) => window.__mc.S.robots.find((r) => r.id === id)?.label", rid)   # noqa: E731

        def stale(route):
            resp = route.fetch()
            j = resp.json()
            j["robot"]["label"] = "STALE"
            route.fulfill(response=resp, json=j)

        held = []
        pg.route(re.compile(r".*/api/v1/robots/fake-1$"), lambda r: held.append(r) if not held else r.continue_())
        pg.evaluate("void (window.__p1 = window.__mc.loadRobots())")
        until(pg, lambda: held)
        pg.evaluate("window.__mc.loadRobots()")
        fresh_label = label("fake-1")
        check("late: the newer loadRobots has landed", fresh_label not in (None, "STALE"), fresh_label)
        stale(held[0])
        pg.evaluate("window.__p1")
        check("late: loadRobots: the older call's late answer does not overwrite the newer", label("fake-1") == fresh_label, label("fake-1"))
        pg.unroute(re.compile(r".*/api/v1/robots/fake-1$"))

        # refreshRobot: the older of two refreshes of one robot answers last
        held = []
        pg.route(re.compile(r".*/api/v1/robots/fake-1$"), lambda r: held.append(r) if not held else r.continue_())
        pg.evaluate("void (window.__p2 = window.__mc.refreshRobot('fake-1'))")
        until(pg, lambda: held)
        pg.evaluate("window.__mc.refreshRobot('fake-1')")
        check("late: the newer refreshRobot has landed", label("fake-1") not in (None, "STALE"), label("fake-1"))
        stale(held[0])
        pg.evaluate("window.__p2")
        check("late: refreshRobot: the older refresh's late answer does not overwrite the newer", label("fake-1") == fresh_label, label("fake-1"))
        pg.unroute(re.compile(r".*/api/v1/robots/fake-1$"))

        # refreshRobot: the robot left the list while the answer was out
        held = []
        pg.route(re.compile(r".*/api/v1/robots/fake-2$"), lambda r: held.append(r))
        pg.evaluate("void (window.__p3 = window.__mc.refreshRobot('fake-2'))")
        until(pg, lambda: held)
        pg.evaluate("window.__mc.S.robots = window.__mc.S.robots.filter((r) => r.id !== 'fake-2')")
        held[0].continue_()
        done = pg.evaluate("window.__p3.then(() => 'ok', (e) => 'rejected: ' + e.message)")
        check("late: refreshRobot: an answer for a robot no longer in the list is dropped, not an error, and does not bring it back",
              done == "ok" and pg.evaluate("window.__mc.S.robots.every((r) => r.id !== 'fake-2')"), done)
        close(pg)

    # --- 9A: the alarm list is repainted in place: a focused row keeps its focus across the 5 s repaint ------------------------------------------------------
    if want('alarm'):
        pg = newpage()
        go(pg)
        wait(pg, "!!document.getElementById('robot-fake-1') && document.getElementById('conn').textContent === 'live'")
        for n, sev in ((1, "major"), (2, "minor")):
            mc.bus.emit("anomaly", robot="fake-1", goal_run=NEWER, watch="http://127.0.0.1:8070/watch/fake/s/r#t=3.5",
                        anomaly={"n": n, "t": 3.5 + n, "anomaly": "joint_overload", "source": "robot", "module": "body", "severity": sev,
                                 "detector": "joint_current", "summary": f"left_knee at {120 + n} mA", "margin": 10, "values": {"joint": "left_knee"}})
        wait(pg, "window.__mc.S.alarms.length === 2")
        pg.click("#alarm")
        wait(pg, "document.querySelectorAll('#alarm-list button').length === 2")
        pg.evaluate("(() => { const b = document.querySelectorAll('#alarm-list button')[1]; b._mark = 1; b.focus(); b.querySelector('.faint').textContent = 'repaint me'; })()")
        check("alarm: the 5 s repaint redraws the row", holds(pg, "document.querySelectorAll('#alarm-list button')[1].querySelector('.faint').textContent !== 'repaint me'", timeout=8000))
        same = pg.evaluate("document.activeElement === document.querySelectorAll('#alarm-list button')[1] && document.activeElement._mark === 1")
        check("alarm: the focused row is the same element and still has the focus after it", same, pg.evaluate("document.activeElement.outerHTML.slice(0, 80)"))
        pg.keyboard.press("Enter")
        check("alarm: Enter on it selects that alarm (the handler follows the row, not the render it was built in)",
              holds(pg, "document.querySelectorAll('#alarm-list button')[1].getAttribute('aria-pressed') === 'true'")
              and "left_knee at 121 mA" in pg.locator("#alarm-insp").inner_text(), pg.locator("#alarm-insp").inner_text()[:80])
        close(pg)

    # --- a run whose cancel the navigator took is "cancelling", not running -------------------------------------------------------------------------------
    if want('cancel'):
        def cancelling(with_field):
            def route(r):
                resp = r.fetch()
                j = resp.json()
                for x in (j["runs"] if "runs" in j else [j["run"]]):
                    if x["id"] == NEWER:
                        x["state"] = "running"
                        if with_field:
                            x["cancel_requested_at"] = 1234.5
                r.fulfill(response=resp, json=j)
            return route

        for with_field in (True, False):
            pg = newpage()
            pg.route(re.compile(r".*/goal-runs(\?robot=fake-1|/\d+)$"), cancelling(with_field))
            go(pg)
            wait(pg, "!!document.getElementById('robot-fake-1')")
            wait(pg, f"!!document.querySelector(\"[data-run='{NEWER}']\")")
            pg.evaluate(f"document.querySelector(\"[data-run='{NEWER}']\").click()")
            holds(pg, "!!document.getElementById('run-state')")
            word = lambda: pg.evaluate("document.getElementById('run-state')?.textContent || ''")   # noqa: E731
            listed = lambda: pg.evaluate(f"document.querySelector(\"[data-run='{NEWER}']\")?.textContent || ''")   # noqa: E731
            exp = "cancelling" if with_field else "running"
            check(f"cancel: a running run {'with' if with_field else 'without'} cancel_requested_at shows as {exp} in its detail", holds(pg, f"document.getElementById('run-state')?.textContent === '{exp}'"), word())
            check(f"cancel: and in the run list ({exp})", exp in listed(), listed())
            close(pg)

    # --- 9A: a phone (400 px): the REAL badge, the STOP NOT SENT banner and an armed button are visible, not clipped, no sideways scroll --------------------------
    if want('phone'):
        pg = newpage(400, 800)
        pg.route(ROBOT_URL, real)
        go(pg)
        wait(pg, "!!document.getElementById('robot-fake-1') && document.querySelectorAll('#goal-list [data-action=run]').length >= 2")
        FIT = """(sel) => { const e = document.querySelector(sel); if (!e) return { found: false };
          e.scrollIntoView({ block: 'center' }); const b = e.getBoundingClientRect(), top = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
          return { found: true, w: b.width, h: b.height, left: b.left, right: b.right, top: b.top, bottom: b.bottom, vw: innerWidth, vh: innerHeight,
                   clipped: e.scrollWidth > e.clientWidth + 1, covered: !(top && (top === e || e.contains(top))), hscroll: document.documentElement.scrollWidth > innerWidth }; }"""

        def fits(what, sel):
            m = pg.evaluate(FIT, sel)
            ok = m["found"] and m["w"] > 0 and m["h"] > 0 and m["left"] >= 0 and m["right"] <= m["vw"] and not m["clipped"] and not m["covered"] and not m["hscroll"]
            check(f"phone: {what} is visible, whole, uncovered, and the page does not scroll sideways", ok, m)

        fits("the REAL badge on the robot's card", "#robot-fake-1 .real-badge")

        btn = f"#goal-list [data-goal='{G_NOSIM}'] [data-action=run]"
        pg.evaluate(f"document.querySelector(\"{btn}\").click()")
        holds(pg, f"document.querySelector(\"{btn}\").hasAttribute('data-armed')")
        fits("an armed (second-press) button", btn)
        pg.evaluate("document.activeElement && document.activeElement.blur()")

        pg.route("**/api/v1/robots/fake-1/stop", lambda r: r.fulfill(**JSON_ERR(500, "the gate said nothing-useful-" + "x" * 90)))
        pg.evaluate("document.getElementById('stop-robot').click()")
        wait(pg, "!document.getElementById('stop-fail').hidden")
        fits("the STOP NOT SENT banner", "#stop-fail")
        fits("its Dismiss button", "#stop-fail-x")
        check("phone: the banner says STOP NOT SENT and the reason", pg.locator("#stop-fail").inner_text().startswith("STOP NOT SENT: fake-1"), pg.locator("#stop-fail").inner_text()[:60])
        pg.evaluate("document.getElementById('stop-fail-x').click()")

        pg.evaluate("location.hash = '#robot/fake-1'")
        wait(pg, "!document.getElementById('robot-page').hidden")
        wait(pg, "!!document.querySelector('#rp-title .real-badge')")
        fits("the REAL badge beside the robot page's name", "#rp-title .real-badge")
        close(pg)

    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_gaps")
