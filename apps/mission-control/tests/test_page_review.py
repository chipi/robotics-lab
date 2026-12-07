"""Mission Control's page, the bugs a review found (items 1 to 25), each with the check that fails without its fix. In headless Chromium, as
test_page.py does it: the real server (three fake robots, one a duck with a profile and a writable store), the page driven by what a person
does, a request held, failed or counted by the browser's own route where the bug needs a slow or broken network. No fixed sleeps: a wait is for a
condition; a check that something did NOT happen waits for a signal that the late event has landed.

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

from common import FAKE_FILE, check, finish, installation_file, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation
from runfile.profilestore import Store

tmp = Path(tempfile.mkdtemp(prefix="mc-page-review-"))
atexit.register(shutil.rmtree, tmp, True)
REPO_FILE = Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json"
STATE = tmp / "inst-state"
Store(STATE / "profiles").seed("duck", REPO_FILE)
inst = tmp / "installation.json"
installation_file(inst, {"duck": {"variant": "sim", "profile": str(STATE / "profiles" / "duck")}}, state=str(STATE))
os.environ[installation.ENV] = str(inst)


class Bare:
    """The fake with no facts and no actions: the page offers it neither the Facts card nor the Actions tab."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        if name in ("facts", "actions"):
            raise AttributeError(name)
        return getattr(self._inner, name)


mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig(robot_file("fake-2")),
                     RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}})], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
mc.robots["fake-2"].adapter = Bare(mc.robots["fake-2"].adapter)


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
    """True when the Python-side `pred()` (a count of requests the test saw) holds within the time; the page's events are dispatched while it polls."""
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        pg.wait_for_timeout(30)
    return pred()


ONLY = {x for x in os.environ.get("MC_ONLY", "").split(",") if x}      # MC_ONLY=7,19 runs only the sections that cover those items (a mutant's run)
want = lambda *tags: not ONLY or bool(ONLY & set(tags))   # noqa: E731


errors = []
JSON_ERR = lambda status, msg: {"status": status, "content_type": "application/json", "body": json.dumps({"ok": False, "error": {"code": "x", "message": msg}})}   # noqa: E731
HTML_502 = {"status": 502, "content_type": "text/html", "body": "<html><body>Bad gateway</body></html>"}
POINT = {"kind": "point", "params": {"x": 0.3, "y": 0.1}, "must_not": [], "expect": "reach", "sim_first": True}

with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900, scheme="dark", init=None):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        if init:
            pg.add_init_script(init)
        return pg

    def go(pg, hash_="", ready="window.__mc && window.__mc.ready"):
        boot(pg, BASE + "/" + hash_, ready)

    def reqs(pg):
        seen = []
        pg.on("request", lambda r: seen.append((r.method, r.url.split("/api/v1", 1)[-1])) if "/api/v1" in r.url else None)
        return seen

    # two finished runs on fake-1, the older one is the one an alarm will name
    older = call("POST", "/goal-runs", {"goal": POINT, "robots": ["fake-1"]})["run"]["id"]
    for rid in [older]:
        end = time.time() + 30
        while call("GET", f"/goal-runs/{rid}")["run"]["state"] not in ("reached", "done", "refused", "timeout", "stalled", "cancelled", "failed") and time.time() < end:
            time.sleep(0.1)
    newer = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": -0.3, "y": 0.0}}, "robots": ["fake-1"]})["run"]["id"]
    end = time.time() + 30
    while call("GET", f"/goal-runs/{newer}")["run"]["state"] not in ("reached", "done", "refused", "timeout", "stalled", "cancelled", "failed") and time.time() < end:
        time.sleep(0.1)

    # --- 1: the stream resyncs on `gap`, and a closed one is reopened on a backoff ----------------------------------------------------------
    if want('1'):
        pg = newpage()
        n = [0]

        def gap_route(route):
            n[0] += 1
            if n[0] == 1:
                route.fulfill(status=200, content_type="text/event-stream", body='retry: 600000\nevent: gap\ndata: {"after": 9}\n\n')
            else:
                route.continue_()

        pg.route("**/api/v1/events*", gap_route)
        seen = reqs(pg)
        go(pg)
        wait(pg, "document.getElementById('conn').textContent !== 'connecting'")
        goals = lambda: len([x for x in seen if x == ("GET", "/goals")])   # noqa: E731
        check("item 1: a `gap` event reloads everything (a second GET /goals)", until(pg, lambda: goals() >= 2), goals())
        pg.context.close()

        pg = newpage()
        n = [0]

        def closed_route(route):
            n[0] += 1
            if n[0] == 1:
                route.fulfill(**JSON_ERR(401, "a token is needed"))
            else:
                route.continue_()

        pg.route("**/api/v1/events*", closed_route)
        go(pg)
        wait(pg, "document.getElementById('conn').textContent !== 'connecting'")
        check("item 1: a stream refused with 401 shows as not live", pg.locator("#conn").inner_text() != "live", pg.locator("#conn").inner_text())
        check("item 1: and is opened again on a backoff (a new EventSource), the chip live", holds(pg, "document.getElementById('conn').textContent === 'live'", 12000) and n[0] >= 2, n[0])
        pg.context.close()

    # --- 3 and 14 (non-JSON body): a failed first load still connects the stream, and retries ----------------------------------------------
    if want('3', '14'):
        pg = newpage()
        first = [True]

        def robots_route(route):
            if first[0]:
                first[0] = False
                route.fulfill(**HTML_502)
            else:
                route.continue_()

        pg.route("**/api/v1/robots", robots_route)
        pg.goto(BASE + "/")
        check("item 3: the first load failed, and the event stream is connected anyway", holds(pg, "document.getElementById('conn').textContent === 'live'"), pg.locator("#conn").inner_text())
        check("item 3: the load is retried: the robot appears without a reload", holds(pg, "!!document.getElementById('robot-fake-1')", 15000))
        pg.context.close()
        pg = newpage()
        pg.route("**/api/v1/robots", lambda r: r.fulfill(**HTML_502))
        pg.goto(BASE + "/")
        wait(pg, "!document.getElementById('toast').hidden")
        toast = pg.locator("#toast").inner_text()
        check("item 14: a reply that is not JSON says what came (HTTP 502), not 'Unexpected token <'", "Unexpected token" not in toast and "502" in toast, toast)
        pg.context.close()

    # --- 2: no robot loaded: the per-robot STOP is STOP ALL, and says so --------------------------------------------------------------------
    if want('2'):
        pg = newpage()
        pg.route("**/api/v1/robots", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "robots": []})))
        seen = reqs(pg)
        go(pg)
        label = pg.locator("#stop-robot").inner_text()
        pg.evaluate("document.getElementById('stop-robot').click()")
        check("item 2: with no robot loaded the per-robot STOP names STOP ALL", "STOP ALL" in label, label)
        check("item 2: and pressing it posts the stop of every robot", until(pg, lambda: ("POST", "/stop") in seen), seen[-3:])
        pg.context.close()

    # --- 14: a STOP that failed is a message that stays, and STOP has a pending state -------------------------------------------------------
    if want('14'):
        pg = newpage()
        go(pg)
        wait(pg, "document.getElementById('stop-robot').textContent === 'STOP fake-1'")
        held = []
        pg.route("**/api/v1/robots/fake-1/stop", lambda r: held.append(r))
        pg.evaluate("document.getElementById('stop-robot').click()")
        check("item 14: while the STOP is in flight the button says so (aria-busy)", holds(pg, "document.getElementById('stop-robot').getAttribute('aria-busy') === 'true'"))
        held[0].fulfill(**HTML_502)
        check("item 14: a STOP that failed shows 'STOP NOT SENT: <reason>' in a persistent alert", holds(pg, "!!document.getElementById('stop-fail') && !document.getElementById('stop-fail').hidden")
              and pg.locator("#stop-fail").inner_text().startswith("STOP NOT SENT:") and "Unexpected token" not in pg.locator("#stop-fail").inner_text(), pg.locator("#stop-fail").inner_text() if pg.locator("#stop-fail").count() else "no #stop-fail")
        wait(pg, "document.getElementById('toast').hidden", 12000)
        check("item 14: it is still there after the toast went", pg.locator("#stop-fail").is_visible() if pg.locator("#stop-fail").count() else False)
        check("item 14: and the pending state is gone", pg.evaluate("document.getElementById('stop-robot').getAttribute('aria-busy') !== 'true'"))
        if pg.locator("#stop-fail button").count():
            pg.click("#stop-fail button")
        check("item 14: Dismiss hides it", pg.locator("#stop-fail").count() > 0 and pg.locator("#stop-fail").is_hidden())
        pg.context.close()

    # --- 4, 11, 16, 5: a robot switch --------------------------------------------------------------------------------------------------
    if want('4', '11', '16', '5'):
        pg = newpage()
        go(pg)
        wait(pg, "document.getElementById('stop-robot').textContent === 'STOP fake-1'")
        call("POST", "/sites", {"name": "lab", "kind": "room"})
        pg.evaluate("window.__mc.loadAll()")
        wait(pg, "document.querySelectorAll('#site-sel option').length > 1")
        pg.select_option("#site-sel", index=1)
        wait(pg, "!!window.__mc.S.site")
        # item 16: what was set for one robot is not the next one's
        tap = lambda fx, fy: pg.locator("#map").click(position=dict(zip("xy", pg.evaluate("([x, y]) => window.__mc.toScreen(x, y)", [fx, fy]))))   # noqa: E731
        tap(0.5, 0.5)
        wait(pg, "window.__mc.S.target !== null")
        pg.check("#g-place")
        pg.fill("#g-px", "0.5")
        pg.fill("#g-py", "0.5")
        pg.fill("#g-pyaw", "90")
        pg.evaluate("document.getElementById('area-draw').click()")
        wait(pg, "window.__mc.S.mode === 'draw'")
        for fx, fy in ((0.2, 0.2), (0.9, 0.2), (0.9, 0.9)):
            tap(fx, fy)
        wait(pg, "window.__mc.S.draft.length === 3")
        pg.route("**/api/v1/plan", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "plan": {
            "goals": [{"read_back": "go to 1, 1", "goal": POINT}], "dropped": [], "source": "rules", "message": ""}})))
        pg.fill("#say", "go to 1 1")
        pg.click("#say-go")
        wait(pg, "document.querySelectorAll('#plan-out [data-plan]').length === 1")
        # item 11 and 4 first: fake-2's map is held, so selectRobot awaits
        mapheld = []
        pg.route("**/api/v1/robots/fake-2/map", lambda r: mapheld.append(r))
        pg.evaluate("document.getElementById('robot-fake-2').click()")
        wait(pg, "window.__mc.S.robot === 'fake-2'")
        check("item 4: the label follows the robot at once, while selectRobot still awaits", pg.locator("#stop-robot").inner_text() == "STOP fake-2", pg.locator("#stop-robot").inner_text())
        mapheld[0].continue_()
        pg.unroute("**/api/v1/robots/fake-2/map")
        wait(pg, "document.querySelector('#robot-fake-2').getAttribute('aria-pressed') === 'true'")
        check("item 16: the drawn corners are gone with the robot", pg.evaluate("window.__mc.S.draft.length === 0 && window.__mc.S.mode === 'point'"), pg.evaluate("[window.__mc.S.draft.length, window.__mc.S.mode]"))
        check("item 16: the tapped target and its x, y are gone", pg.evaluate("window.__mc.S.target === null && document.getElementById('g-x').value === '' && document.getElementById('g-y').value === ''"))
        check("item 16: the placed start pose is off and empty", pg.evaluate("!document.getElementById('g-place').checked && document.getElementById('g-px').value === '' && document.getElementById('g-py').value === '' && document.getElementById('g-place-fields').hidden"))
        check("item 5: a plan proposal made for the other robot is gone, so its Run cannot start a goal on this one", pg.locator("#plan-out [data-plan]").count() == 0)
        planned = []
        pg.route("**/api/v1/plan", lambda r: planned.append(r))
        pg.fill("#say", "again")
        pg.click("#say-go")
        until(pg, lambda: len(planned) == 1)
        pg.evaluate("document.getElementById('robot-fake-1').click()")
        wait(pg, "window.__mc.S.robot === 'fake-1'")
        planned[0].fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "plan": {
            "goals": [{"read_back": "go to 1, 1", "goal": POINT}], "dropped": [], "source": "rules", "message": ""}}))
        check("item 5: a plan that comes back after the switch to another robot is not shown", not holds(pg, "document.querySelectorAll('#plan-out [data-plan]').length > 0", 1500))
        pg.unroute("**/api/v1/plan")
        # item 11: a late reply of a robot left behind (its runs, its map) does not overwrite the robot now shown
        pg.evaluate("document.getElementById('robot-fake-1').click()")
        wait(pg, "window.__mc.S.robot === 'fake-1' && window.__mc.S.runs.length > 0")
        late = []
        pg.route(re.compile(r".*/goal-runs\?robot=fake-1$"), lambda r: late.append(r))
        settle = lambda: pg.evaluate("new Promise((ok) => setTimeout(ok, 100))")      # the page has read what the browser just got   # noqa: E731
        with pg.expect_response(lambda r: "goal-runs?robot=fake-2" in r.url):
            pg.evaluate("document.getElementById('robot-fake-2').click()")
        settle()
        pg.evaluate("document.getElementById('robot-fake-1').click()")
        until(pg, lambda: len(late) == 1)
        with pg.expect_response(lambda r: "goal-runs?robot=fake-2" in r.url):
            pg.evaluate("document.getElementById('robot-fake-2').click()")
        settle()
        wait(pg, "window.__mc.S.robot === 'fake-2' && document.getElementById('run-list').textContent.includes('No goal runs')")
        with pg.expect_response(lambda r: "goal-runs?robot=fake-1" in r.url):
            late[0].continue_()
        landed = holds(pg, "window.__mc.S.runs.length > 0", 1500)     # a negative check: it waits for the bug to show
        check("item 11: fake-1's runs, arriving after the switch to fake-2, do not replace fake-2's", not landed and pg.evaluate("window.__mc.S.runs.length === 0"),
              pg.evaluate("window.__mc.S.runs.length"))
        maps = []
        pg.route(re.compile(r".*/robots/fake-1/map$"), lambda r: maps.append(r))
        pg.evaluate("document.getElementById('robot-fake-1').click()")
        until(pg, lambda: len(maps) == 1)
        pg.evaluate("document.getElementById('robot-fake-2').click()")
        wait(pg, "window.__mc.S.robot === 'fake-2' && window.__mc.S.map && window.__mc.S.map.kind === 'occupancy_grid'")
        resp = maps[0].fetch()
        body = resp.json()
        body["map"]["kind"] = "fake-1s-late-map"
        maps[0].fulfill(response=resp, json=body)
        pg.evaluate("new Promise((ok) => setTimeout(ok, 150))")
        check("item 11: fake-1's map, arriving after the switch to fake-2, is not fake-2's map", pg.evaluate("window.__mc.S.map === null || window.__mc.S.map.kind === 'occupancy_grid'"), pg.evaluate("window.__mc.S.map && window.__mc.S.map.kind"))
        pg.context.close()

    # --- 16 (a drawn area belongs to the site it was drawn in) -------------------------------------------------------------------------
    if want("16"):
        site_a = call("POST", "/sites", {"name": "draw-a", "kind": "room"})["site"]["id"]
        site_b = call("POST", "/sites", {"name": "draw-b", "kind": "room"})["site"]["id"]
        pg = newpage()
        seen = reqs(pg)
        go(pg)
        pg.select_option("#site-sel", site_a)
        wait(pg, f"window.__mc.S.site === '{site_a}'")
        corners = lambda: (pg.evaluate("document.getElementById('area-draw').click()"), [pg.locator("#map").click(position=dict(zip("xy", pg.evaluate("([x, y]) => window.__mc.toScreen(x, y)", c)))) for c in ([0.2, 0.2], [0.9, 0.2], [0.9, 0.9])])   # noqa: E731
        corners()
        wait(pg, "window.__mc.S.draft.length === 3")
        pg.select_option("#site-sel", site_b)
        wait(pg, f"window.__mc.S.site === '{site_b}'")
        check("item 16: the corners drawn in one site are gone when the robot goes to another", pg.evaluate("window.__mc.S.draft.length === 0 && window.__mc.S.mode === 'point'"), pg.evaluate("[window.__mc.S.draft.length, window.__mc.S.mode]"))
        corners()
        wait(pg, "window.__mc.S.draft.length === 3")
        pg.evaluate(f"window.__mc.S.site = '{site_a}'")          # a site change that did not go through the select
        pg.fill("#area-name", "wrong place")
        pg.evaluate("document.getElementById('area-save').click()")
        wait(pg, "!document.getElementById('toast').hidden")
        check("item 16: and a save of corners drawn in another site posts nothing", not [x for x in seen if x[0] == "POST" and x[1].endswith("/areas")], [x for x in seen if x[0] == "POST"])
        pg.context.close()

    # --- 6, 7, 19, 25: the alarm inspector and the run detail ---------------------------------------------------------------------------
    if want('6', '7', '19', '25'):
        pg = newpage()
        go(pg)
        wait(pg, "window.__mc.S.run !== null && !!document.getElementById('run-state')")
        check("item 6 setup: the page shows the newer run", pg.evaluate("window.__mc.S.run") == newer, pg.evaluate("window.__mc.S.run"))
        # item 7: a refresh of the same run keeps what was typed and the scroll
        pg.evaluate("document.getElementById('run-detail').scrollIntoView()")
        pg.click("#save-name")
        pg.keyboard.type("my goal")
        pg.evaluate("(() => { const d = document.getElementById('decisions'); d.style.height = '24px'; d.scrollTop = 0; window.__dec = d; })()")
        pg.evaluate("window.__mc.loadRunDetail(window.__mc.S.run)")
        check("item 7: a refresh of the run keeps the Name being typed and its focus", pg.evaluate("document.getElementById('save-name').value === 'my goal' && document.activeElement === document.getElementById('save-name')"),
              pg.evaluate("[document.getElementById('save-name').value, document.activeElement.id]"))
        check("item 7: and the decisions box (its scroll) is the same one", pg.evaluate("document.getElementById('decisions') === window.__dec && window.__dec.scrollTop === 0"))
        mc.bus.emit("anomaly", robot="fake-1", goal_run=older, watch="http://127.0.0.1:8070/watch/fake/s/r#t=3.5",
                    anomaly={"n": 1, "t": 3.5, "anomaly": "joint_overload", "source": "robot", "module": "body", "severity": "major", "detector": "joint_current",
                             "summary": "left_knee at 130 mA", "margin": 10, "values": {"joint": "left_knee", "ma": 130}})
        wait(pg, "!document.getElementById('alarm').hidden")
        pg.click("#alarm")
        wait(pg, "!!document.querySelector('#alarm-insp h3')")
        check("item 19: a margin with no unit says no unit (not 'm')", "10 past its limit" in pg.locator("#alarm-insp").inner_text() and "10 m past" not in pg.locator("#alarm-insp").inner_text(),
              pg.locator("#alarm-insp").inner_text())
        pg.locator("#alarm-insp button", has_text="Show the run").click()
        check("item 6: 'Show the run' shows that run's detail, not an empty box", holds(pg, f"document.getElementById('run-detail').dataset.run === '{older}' && !!document.getElementById('run-state')"),
              pg.evaluate("document.getElementById('run-detail').textContent.length"))
        pg.context.close()
        # 25: a browser clock an hour ahead of the server's
        pg = newpage(init="const _now = Date.now; Date.now = () => _now.call(Date) + 3600000;")
        go(pg)
        wait(pg, "document.getElementById('conn').textContent === 'live'")
        mc.bus.emit("anomaly", robot="fake-1", goal_run=newer, anomaly={"n": 7, "t": 1.0, "anomaly": "stuck", "source": "robot", "module": "nav", "severity": "major", "detector": "d", "summary": "s"})
        wait(pg, "!document.getElementById('alarm').hidden")
        check("item 25: an alarm just raised is 'last minute' even when the browser's clock is an hour off (the server's time on the event)", holds(pg, "/^\\d+ alarms?, major$/.test(document.getElementById('alarm').textContent)"),
              pg.locator("#alarm").inner_text())
        pg.context.close()

    # --- 8: the goal fields keep what was typed through an `objects` event ---------------------------------------------------------------
    if want('8'):
        pg = newpage()
        go(pg)
        pg.select_option("#g-kind", "go_to_object")
        pg.select_option("#g-objby", "label")
        pg.fill("#g-obj", "fridge")
        pg.evaluate("document.querySelector('#site-sel option').dataset.mark = '1'; document.getElementById('g-obj').dataset.mark = '1'")
        pg.evaluate("window.__mc.loadSite()")
        check("item 8: an objects event keeps the kind chosen and the text typed", pg.evaluate("document.getElementById('g-obj').value === 'fridge' && document.getElementById('g-objby').value === 'label'"),
              pg.evaluate("[document.getElementById('g-obj').value, document.getElementById('g-objby').value]"))
        check("item 8: and does not rebuild the site select (an open one would close)", pg.evaluate("document.querySelector('#site-sel option').dataset.mark === '1'"))
        check("item 8: nor the goal fields when nothing about them changed (the caret stays)", pg.evaluate("document.getElementById('g-obj').dataset.mark === '1'"))
        site = pg.evaluate("window.__mc.S.site") or call("GET", "/sites")["sites"][0]["id"]
        pg.select_option("#site-sel", site)
        wait(pg, "!!window.__mc.S.site")
        call("POST", f"/sites/{site}/areas", {"name": "kitchen", "outline": [[0, 0], [1, 0], [1, 1]]})
        pg.evaluate("window.__mc.loadSite()")
        wait(pg, "[...document.querySelectorAll('#g-objarea option')].some((o) => o.textContent === 'kitchen')")
        check("item 8: and when the areas did change, the fields are rebuilt with what was typed and chosen put back", pg.evaluate("document.getElementById('g-obj').value === 'fridge' && document.getElementById('g-objby').value === 'label'"),
              pg.evaluate("[document.getElementById('g-obj').value, document.getElementById('g-objby').value]"))
        pg.select_option("#g-kind", "point")
        pg.fill("#g-x", "1.5")
        pg.evaluate("window.__mc.loadSite()")
        check("item 8: a point goal's x survives too", pg.input_value("#g-x") == "1.5")
        pg.context.close()

    # --- 10: focus and selection survive the repaints a state event causes -----------------------------------------------------------------
    if want('10'):
        pg = newpage()
        go(pg)
        wait(pg, "!!document.querySelector('[data-slot=nav] a')")
        pg.evaluate("(() => { const b = document.getElementById('robot-fake-1'); b.focus(); window.__f = b; const n = b.querySelector('.name'); const r = document.createRange(); r.selectNodeContents(n);"
                    " getSelection().removeAllRanges(); getSelection().addRange(r); window.__sel = getSelection().toString(); window.__n0 = window.__mc.S.robots[0].state_at; })()")
        wait(pg, "window.__mc.S.robots[0].state_at > window.__n0")
        pg.evaluate("new Promise((ok) => setTimeout(ok, 800))")     # a negative check: a few state events (2 Hz) and their 150 ms repaints go by
        check("item 10: the card keeps focus through state repaints (same node)", pg.evaluate("document.activeElement === window.__f && document.getElementById('robot-fake-1') === window.__f"), pg.evaluate("document.activeElement.tagName + '#' + document.activeElement.id"))
        check("item 10: and the selected text of the card stays selected", pg.evaluate("getSelection().toString() === window.__sel && window.__sel.length > 0"), pg.evaluate("getSelection().toString()"))
        pg.evaluate("location.hash = '#robot/fake-1'")
        wait(pg, "!document.getElementById('robot-page').hidden")
        pg.evaluate("(() => { const a = document.querySelector('[data-slot=nav] a'); a.focus(); window.__a = a; window.__mc.renderRobotPage(); })()")
        check("item 10: the top bar's links are not rebuilt by a repaint of the robot page", pg.evaluate("document.activeElement === window.__a && document.querySelector('[data-slot=nav] a') === window.__a"))
        wait(pg, "!!document.querySelector('#rp-facts [data-sensor], #rp-facts span')")
        pg.evaluate("(() => { const s = [...document.querySelectorAll('#rp-facts > span')].find((e) => e.textContent.startsWith('held by')); window.__held = s; const r = document.createRange(); r.selectNodeContents(s);"
                    " getSelection().removeAllRanges(); getSelection().addRange(r); window.__hs = getSelection().toString(); window.__n1 = window.__mc.S.robots[0].state_at; })()")
        wait(pg, "window.__mc.S.robots[0].state_at > window.__n1")
        pg.evaluate("window.__mc.renderRobotPage()")
        check("item 10: the facts line keeps an unchanged value (and a selection in it) through a repaint", pg.evaluate("document.querySelector('#rp-facts').contains(window.__held) && getSelection().toString() === window.__hs"),
              pg.evaluate("getSelection().toString()"))
        pg.context.close()

    # --- 9: the readiness card is not older than the robot's view, which is read again every 5 s on the robot's page -------------------------------------
    if want('9'):
        pg = newpage()
        low = [False]

        def battery_route(route):
            r = route.fetch()
            j = r.json()
            if low[0] and "robot" in j:
                j["robot"]["battery"] = {"pct": 12, "low": True, "low_pct": 20, "clear_pct": 25}
            route.fulfill(response=r, json=j)

        pg.route(re.compile(r".*/api/v1/robots/fake-1$"), battery_route)
        go(pg, "#robot/fake-1", "window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden")
        wait(pg, "document.querySelector('#readiness-checks [data-check=battery]')?.dataset.status === 'ok'")
        low[0] = True          # the server's rule says low from now on, and no event of any kind tells the page
        check("item 9: the Battery check turns to the server's new verdict without a reload or an event", holds(pg, "document.querySelector('#readiness-checks [data-check=battery]')?.dataset.status === 'error'", 12000))
        got = pg.evaluate("""async () => {
            const m = await import('/web/readiness.js');
            const base = { online: false, lock: {}, status: { link: 'fake', flags: {} }, last_seen_age_s: 2, state_at: Date.now() - 62000, alarms: {}, guardrails: [], profile: null };
            return m.checks(base, []).find((c) => c.id === 'online').val; }""")
        check("item 9: 'has not answered for N s' counts from the last state, not from the last GET", re.search(r"for (6\d) s", got) is not None, got)
        pg.context.close()

    # --- 12: the body view disposes what a later finish would leak, and mounts in no hidden pane ------------------------------------------------
    if want('12'):
        pg = newpage()
        go(pg)
        got = pg.evaluate("""async () => {
            const m = await import('/web/bodyview.js');
            const desc = { links: [{ name: 'base', visuals: [] }], joints: [], meshes_missing: [] };
            const mk = () => { const d = document.createElement('div'); d.style.cssText = 'width:200px;height:200px'; document.body.append(d); return d; };
            const a = mk(), b = mk();
            await Promise.all([m.mount(a, 'a', desc, 'api/v1/'), m.mount(b, 'b', desc, 'api/v1/')]);
            m.unmount();
            const left = a.querySelectorAll('canvas').length + b.querySelectorAll('canvas').length;      // a view nobody holds any more still has its canvas, observers and key listener
            const hidden = mk(); hidden.hidden = true;
            await m.mount(hidden, 'c', desc, 'api/v1/');
            const inHidden = { view: m.state() !== null, canvases: hidden.querySelectorAll('canvas').length };
            m.unmount();
            return { left, inHidden }; }""")
        check("item 12: of two mounts that overlap, the one that lost leaves no canvas, observer or listener behind", got["left"] == 0, got["left"])
        check("item 12: a mount into a hidden pane mounts nothing", got["inHidden"] == {"view": False, "canvases": 0}, got["inHidden"])
        pg.context.close()

    # --- 13: the units: `per m` before `m` ---------------------------------------------------------------------------------------------------
    if want('13'):
        pg = newpage()
        go(pg)
        check("item 13: a name ending _per_m has the unit 'per m'", pg.evaluate("stUnit('turn_gain_per_m')") == "per m", pg.evaluate("stUnit('turn_gain_per_m')"))
        check("item 13: and _m is still m", pg.evaluate("stUnit('reach_m')") == "m")
        pg.context.close()

    # --- 15: a hidden tab holds no stream, and a visible one resyncs -------------------------------------------------------------------------
    if want('15'):
        pg = newpage()
        seen = reqs(pg)
        go(pg)
        wait(pg, "document.getElementById('conn').textContent === 'live'")
        pg.evaluate("Object.defineProperty(document, 'visibilityState', { get: () => 'hidden', configurable: true }); document.dispatchEvent(new Event('visibilitychange'));")
        check("item 15: a hidden tab closes its EventSource", holds(pg, "!window.__mc.S.es || window.__mc.S.es.readyState === 2") and pg.locator("#conn").inner_text() != "live", pg.evaluate("window.__mc.S.es && window.__mc.S.es.readyState"))
        before = len([s for s in seen if s == ("GET", "/goals")])
        pg.evaluate("Object.defineProperty(document, 'visibilityState', { get: () => 'visible', configurable: true }); document.dispatchEvent(new Event('visibilitychange'));")
        check("item 15: shown again it reopens, is live, and resyncs (loads everything again)", holds(pg, "document.getElementById('conn').textContent === 'live'")
              and until(pg, lambda: len([s for s in seen if s == ("GET", "/goals")]) > before), (before, len([s for s in seen if s == ("GET", "/goals")])))
        pg.context.close()

    # --- 21, 23: the layout breakpoint, and the empty-tab note beside Facts --------------------------------------------------------------------
    if want('21', '23'):
        pg = newpage(1100, 900)
        go(pg, "#robot/fake-1/body", "window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden")
        wait(pg, "!document.getElementById('rp-body').hidden")
        cols = lambda: pg.evaluate("getComputedStyle(document.querySelector('.bodygrid')).gridTemplateColumns.split(' ').length")
        check("item 21: at 1100 px the Body tab has its two columns (desktop from 1100)", cols() == 2, cols())
        pg.set_viewport_size({"width": 1099, "height": 900})
        check("item 21: at 1099 px it has one (mobile up to 1099)", holds(pg, "getComputedStyle(document.querySelector('.bodygrid')).gridTemplateColumns.split(' ').length === 1"))
        pg.evaluate("location.hash = '#robot/fake-1'")
        wait(pg, "!document.getElementById('rp-overview').hidden && !document.getElementById('rp-robotfacts').hidden")
        pg.click("#rp-layout")
        for pid in ("readiness", "alarms", "parts", "body"):
            pg.uncheck(f"#lay-show-{pid}")
        check("item 23: every layout panel hidden but the Facts card showing: the page does not say 'every panel is hidden'", pg.locator("#rp-robotfacts").is_visible() and pg.locator("#rp-layout-empty").is_hidden(),
              (pg.locator("#rp-robotfacts").is_visible(), pg.locator("#rp-layout-empty").is_visible()))
        pg.reload()           # the layout (all hidden) is applied before the robot's facts are read: the Facts card then shows, and the note must go
        wait(pg, "window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden && !document.getElementById('rp-robotfacts').hidden")
        check("item 23: facts that arrive after the saved layout was applied take the note away", pg.locator("#rp-layout-empty").is_hidden())
        pg.evaluate("location.hash = '#robot/fake-2'")          # no facts, no Facts card: with every panel hidden the tab is empty, and says so
        wait(pg, "!document.getElementById('rp-overview').hidden && document.getElementById('rp-robotfacts').hidden")
        check("item 23: the robot with no Facts card, every panel hidden: the note shows", pg.locator("#rp-layout-empty").is_visible())
        pg.context.close()

    # --- 22: the palette: no Actions verb without the tab, and STOP leads only for its own words ---------------------------------------------------
    if want('22'):
        pg = newpage()
        go(pg)
        wait(pg, "!!window.__mc.KIT.lazy")
        pg.keyboard.press("Control+k")
        wait(pg, "!!document.querySelector('.pal') && !document.querySelector('.pal').hidden && document.querySelectorAll('.pal-row').length > 0")

        def verbs(q):
            pg.fill(".pal-input", q)
            pg.wait_for_function("([q]) => document.querySelector('.pal-input').value === q", arg=[q])
            return pg.evaluate("[...document.querySelectorAll('.pal-row')].map((r) => r.dataset.verb)")

        v = verbs("actions")
        check("item 22: the Actions tab is offered for the robot that has actions", "nav.tab.fake-1.actions" in v, v)
        check("item 22: and not for the robot that has none", "nav.tab.fake-2.actions" not in v, v)
        check("item 22: typing 'robot' puts no STOP first", not (verbs("robot") or ["none"])[0].startswith("stop."), verbs("robot")[:3])
        check("item 22: 'robot' is not a word of STOP ALL: it lists no STOP verb at all", not [x for x in verbs("robot") if x.startswith("stop.")], verbs("robot")[:3])
        check("item 22: typing 'al' puts no STOP first", not (verbs("al") or ["none"])[0].startswith("stop."), verbs("al")[:3])
        check("item 22: typing 'stop' puts STOP first", (verbs("stop") or ["none"])[0].startswith("stop."), verbs("stop")[:3])
        check("item 22: typing 'stop all' puts STOP ALL first", (verbs("stop all") or ["none"])[0] == "stop.all", verbs("stop all")[:3])
        check("item 22: typing the robot's id puts its STOP first", (verbs("fake-1") or ["none"])[0] == "stop.robot", verbs("fake-1")[:3])
        pg.context.close()

    # --- 24: the theme is applied in the head ------------------------------------------------------------------------------------------------------
    if want('24'):
        pg = newpage(scheme="dark", init="try { localStorage.setItem('rl.theme', 'light'); } catch (e) {}")
        pg.route("**/web/app.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=""))
        pg.route("**/web/settings.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=""))
        pg.goto(BASE + "/")
        check("item 24: the saved theme is on the document before the page's script has run (no flash)", pg.evaluate("document.documentElement.dataset.theme") == "light", pg.evaluate("document.documentElement.dataset.theme"))
        pg.context.close()

    # --- 17, 18, 20: the profile pages ---------------------------------------------------------------------------------------------------------------
    if want('17', '18', '20'):
        pg = newpage()
        seen = reqs(pg)
        go(pg, "#robot/duck-1", "window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden")
        wait(pg, "document.querySelectorAll('#rp-parts [data-part]').length === 3")
        pg.click("#tab-settings")
        wait(pg, "!!document.querySelector('#st-blocks [data-block]')")
        pg.click("#st-blocks [data-block='locomotion']")
        wait(pg, "document.querySelector('#st-pane h2')?.textContent === 'locomotion'")
        pg.click("#st-edit-open")
        pg.locator("#st-edit").wait_for()
        pg.click("#st-edit-layer [data-layer=base]")
        pg.fill("#st-form input[data-path='locomotion.cruise_mps']", "0.25")
        pg.evaluate("(() => { const b = document.getElementById('st-save'); b.click(); b.click(); })()")
        wait(pg, "!document.querySelector('#drawer-root .scrim:not([hidden])')")
        saves = [s for s in seen if s[0] == "POST" and s[1] == "/robots/duck-1/profile"]
        check("item 17: pressing Save twice posts one save", len(saves) == 1, len(saves))
        pg.context.close()

        pg = newpage()
        seen = reqs(pg)
        n = [0]

        def desc_route(route):
            n[0] += 1
            route.fulfill(**JSON_ERR(500, "the description failed")) if n[0] == 1 else route.continue_()

        pg.route("**/api/v1/robots/duck-1/description", desc_route)
        go(pg, "#robot/duck-1/body", "window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden")
        wait(pg, "document.getElementById('rp-body-note').textContent.includes('could not be loaded')")
        pg.evaluate("location.hash = '#robot/duck-1'")
        wait(pg, "!document.getElementById('rp-overview').hidden")
        pg.evaluate("location.hash = '#robot/duck-1/body'")
        check("item 18: a description that failed is asked for again the next time the Body tab is opened", until(pg, lambda: n[0] >= 2), n[0])
        pg.context.close()

        # 20: REAL robots
        def real(route):
            r = route.fetch()
            j = r.json()
            if "robots" in j:
                for x in j["robots"]:
                    x["real"] = x["id"] in ("fake-1", "duck-1")
            elif "robot" in j:
                j["robot"]["real"] = j["robot"]["id"] in ("fake-1", "duck-1")
            route.fulfill(response=r, json=j)

        pg = newpage()
        pg.route(re.compile(r".*/api/v1/robots(/[\w-]+)?$"), real)
        seen = reqs(pg)
        go(pg)
        wait(pg, "!!document.getElementById('robot-duck-1')")
        check("item 20: a real robot's card says REAL, a simulated one's does not", pg.locator("#robot-fake-1 .real-badge, [data-card='fake-1'] .real-badge").count() == 1
              and pg.locator("[data-card='fake-2'] .real-badge, #robot-fake-2 .real-badge").count() == 0, pg.locator(".real-badge").count())
        pg.fill("#g-x", "0.4")
        pg.fill("#g-y", "0.0")
        pg.uncheck("#g-simfirst")
        pg.evaluate("document.getElementById('g-run').click()")
        check("item 20: Run now on a real robot, Simulator first off: the first press posts nothing and arms", pg.locator("#g-run").get_attribute("data-armed") is not None
              and not [s for s in seen if s == ("POST", "/goal-runs")], [s for s in seen if s[0] == "POST"])
        pg.evaluate("document.getElementById('g-run').click()")
        check("item 20: the second press runs it", until(pg, lambda: ("POST", "/goal-runs") in seen))
        wait(pg, "!!document.getElementById('run-state')")
        pg.check("#g-simfirst")
        n_before = len([s for s in seen if s == ("POST", "/goal-runs")])
        pg.evaluate("document.getElementById('g-run').click()")
        check("item 20: with Simulator first ticked one press runs it", until(pg, lambda: len([s for s in seen if s == ("POST", "/goal-runs")]) == n_before + 1))
        pg.evaluate("location.hash = '#robot/fake-1'")
        wait(pg, "!document.getElementById('robot-page').hidden")
        check("item 20: the robot's page says REAL beside its name", holds(pg, "!!document.querySelector('#rp-title .real-badge')"))
        pg.evaluate("location.hash = '#robot/duck-1/calibration'")
        wait(pg, "!!document.querySelector('#cal-open-odometry_scale')")
        pg.click("#cal-open-odometry_scale")
        pg.locator("#cal-drawer").wait_for()
        check("item 20: Calibration Start is gated on a fresh state, like Run", pg.evaluate("document.getElementById('cal-start').hasAttribute('data-needs-fresh')"))
        pg.evaluate("document.getElementById('cal-start').click()")
        check("item 20: Calibration Start on a real robot: the first press posts nothing and arms", pg.locator("#cal-start").get_attribute("data-armed") is not None
              and not [s for s in seen if s == ("POST", "/robots/duck-1/calibration")], [s for s in seen if s[0] == "POST"])
        pg.evaluate("document.getElementById('cal-start').click()")
        check("item 20: the second press starts it", until(pg, lambda: ("POST", "/robots/duck-1/calibration") in seen))
        pg.context.close()

    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_review")
