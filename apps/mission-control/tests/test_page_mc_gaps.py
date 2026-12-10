"""Mission Control's page, the gaps of the acceptance pass of 2026-12-09 that are the page's own, in headless Chromium (the real server, two fake robots,
an answer rewritten by the browser's own route where the check is how the page says what the server sent):

  D1     the home map draws the robot, and during a goal the goal point and the plan, with no site chosen (as the acceptance pass saw it with the duck)
  N6     a robot with no live map and no pose of its own (the NXT in the simulator): its card says why it has no pose, shows the navigator's belief while a goal
         runs, and the map shows the scene it was offered
  N7(b)  a goal run that ended `refused` after it had moved is said "stopped after N s: no path on the map", not "refused", N the navigator's result.time_s (the Observatory's run page says it too); one that never started stays refused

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

from common import check, finish, installation_file, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

ROOT = Path(__file__).resolve().parents[3]

SHOTS = Path(os.environ.get("MC_SHOTS", tempfile.mkdtemp(prefix="mc-shots-")))
SHOTS.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="mc-page-mc-gaps-"))
atexit.register(shutil.rmtree, tmp, True)

os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", state=str(tmp / "inst-state"), robots={
    "nxt-shooterbot": {"registration": str(ROOT / "robots" / "nxt-shooterbot" / "registration.json"), "variant": "sim"}}))
mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig(robot_file("fake-2")), RobotConfig({"id": "nxt-sim", "robot": "nxt-shooterbot", "adapter": {"type": "fake"}})],
                    state_dir=tmp / "state")
SCENE = {"kind": "occupancy_grid", "resolution_m": 1.0, "origin": [-1.0, -1.0], "width": 2, "height": 2, "data": [100, 0, 0, 0], "frame": "site", "version": 0,
         "scene": "apartment", "scene_sha256": "sha256:x", "band_m": 0.12}
nxt = mc.robot("nxt-sim")
nxt.navigator.scene_map = lambda: dict(SCENE)                    # what the runner's scene.map would answer
_handle = nxt.gate.handle


def _no_pose(conn, method, *a, **k):
    """The NXT reports no pose of its own (its tracks' dead reckoning is the navigator's): Mission Control's own reads see none; the fake navigator's connection still does."""
    out = _handle(conn, method, *a, **k)
    return {key: v for key, v in out.items() if key != "pose"} if method == "robot.state" and conn == nxt._conn else out


nxt.gate.handle = _no_pose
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
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


errors = []
POINT = {"kind": "point", "params": {"x": 0.3, "y": 0.1}, "must_not": [], "expect": "reach"}
FINAL = ("reached", "done", "refused", "timeout", "stalled", "cancelled", "failed")


def finished_run(x):
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": x, "y": 0.0}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    end = time.time() + 30
    while call("GET", f"/goal-runs/{rid}")["run"]["state"] not in FINAL and time.time() < end:
        time.sleep(0.1)
    return rid


RUN = finished_run(0.3)


def rewrite_run(rid, **over):
    """The run `rid` as the server would give it had it ended another way: GET /goal-runs and GET /goal-runs/{id} carry the same fields."""
    def edit(r):
        return {**r, **{k: v for k, v in over.items() if k != "progress"}, **({"progress": {**(r.get("progress") or {}), **over["progress"]} if over["progress"] else None} if "progress" in over else {})}

    def handler(route):
        resp = route.fetch()
        j = resp.json()
        if "run" in j and j["run"].get("id") == rid:
            j["run"] = edit(j["run"])
        if "runs" in j:
            j["runs"] = [edit(r) if r.get("id") == rid else r for r in j["runs"]]
        route.fulfill(response=resp, json=j)
    return handler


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
        pg.unroute_all(behavior="ignoreErrors")
        pg.context.close()

    def go(pg, hash_=""):
        boot(pg, BASE + "/" + hash_, "window.__mc && window.__mc.ready")

    PROBE = """(spec) => {
      window.__mc.draw();
      const cv = document.getElementById('map'), ctx = cv.getContext('2d'), dpr = window.devicePixelRatio || 1, css = getComputedStyle(document.documentElement);
      const rgb = (v) => { const c = document.createElement('canvas'); c.width = c.height = 1; const g = c.getContext('2d'); g.fillStyle = css.getPropertyValue(v).trim(); g.fillRect(0, 0, 1, 1); return [...g.getImageData(0, 0, 1, 1).data]; };
      const near = (x, y, want) => { const [sx, sy] = window.__mc.toScreen(x, y);
        for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 2; dy++) { const d = ctx.getImageData(Math.round(sx * dpr) + dx, Math.round(sy * dpr) + dy, 1, 1).data;
          if (Math.abs(d[0] - want[0]) < 12 && Math.abs(d[1] - want[1]) < 12 && Math.abs(d[2] - want[2]) < 12) return true; }
        return false; };
      return spec.map(([x, y, v]) => near(x, y, rgb(v)));
    }"""

    # --- N6: the NXT in the simulator on the home page ---------------------------------------------------------------------------------
    pg = newpage()
    go(pg, "")
    wait(pg, "!!document.getElementById('robot-nxt-sim')")
    pg.evaluate("document.getElementById('robot-nxt-sim').click()")
    wait(pg, "window.__mc.S.robot === 'nxt-sim'")
    card = lambda: pg.locator("#robot-nxt-sim").inner_text().replace("\n", " ")        # noqa: E731
    holds(pg, "document.getElementById('robot-nxt-sim').innerText.includes('pose')")
    check("N6: a robot that reports no pose says why on its card, not a dash", "no localisation" in card(), card())
    check("N6: the map says which map it shows", holds(pg, "((document.getElementById('mapnote') || {}).innerText || '').includes(\"the simulator's scene\")", 4000),
          pg.evaluate("(document.getElementById('mapnote') || {}).innerText"))
    got = pg.evaluate(PROBE, [[-0.5, -0.5, "--data-occupied"], [0.5, 0.5, "--data-free"]])
    check("N6: with no live map the map draws the scene it was offered (the occupied cell, then a free one)", got == [True, True], got)
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": 3.0, "y": 0.0}, "sim_first": True}, "robots": ["nxt-sim"]})["run"]["id"]
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'running' && r.progress && r.progress.pose)", 15000)
    check("N6: while a goal runs the card shows the navigator's belief of the pose",
          holds(pg, "/pose -?\\d+\\.\\d\\d, -?\\d+\\.\\d\\d/.test(document.getElementById('robot-nxt-sim').innerText)", 6000), card())
    call("POST", f"/goal-runs/{rid}/cancel")
    close(pg)

    # --- D1: the home map during a goal --------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg, "")
    wait(pg, "!!window.__mc.S.robots.find((r) => r.id === 'fake-1' && r.status && r.status.pose) && window.__mc.S.robot === 'fake-1'")
    check("D1: the robot has no site", pg.evaluate("window.__mc.S.site") is None)
    pose = pg.evaluate("window.__mc.S.robots.find((r) => r.id === 'fake-1').status.pose")
    check("D1: the robot's pose is drawn on the map with no site chosen", pg.evaluate(PROBE, [[pose["x"], pose["y"], "--data-truth"]]) == [True], pose)
    goal = [pose["x"] + 3.0, pose["y"]]
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": goal[0], "y": goal[1]}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'running' && r.progress && r.progress.pose)", 15000)
    holds(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.progress && r.progress.plan)", 5000)       # a navigator that reports none never gets here: the check below fails
    run = pg.evaluate(f"window.__mc.S.runs.find((r) => r.id === {rid})")
    along = [[pose["x"] + 1.0 + 0.1 * i, pose["y"], "--data-plan"] for i in range(15)]       # the plan is dashed: some point of the stretch between is on a dash
    got = pg.evaluate(PROBE, [[goal[0], goal[1], "--data-plan"], *along])
    check("D1: during the goal the map draws the goal point", got[0] is True, got[0])
    check("D1: during the goal the map draws the plan the navigator reports (progress.plan)", any(got[1:]) and len((run["progress"] or {}).get("plan") or []) >= 2,
          (got[1:], (run["progress"] or {}).get("plan")))
    call("POST", f"/goal-runs/{rid}/cancel")
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'cancelled')", 15000)
    after = pg.evaluate(PROBE, [[goal[0], goal[1], "--data-plan"]])
    check("D1: the goal point is gone when the run has ended", after == [False], after)
    close(pg)

    # --- R1: the robot's own goal run holds it: busy, not a warning --------------------------------------------------------------------
    pg = newpage()
    go(pg, "#robot/fake-1")
    wait(pg, "!!document.querySelector('#readiness-checks [data-check=free]')")
    check("R1: a free robot reads ready", pg.locator("#verdict").get_attribute("data-status") == "ok" and pg.locator("#readiness-checks [data-check=free]").get_attribute("data-status") == "ok",
          pg.locator("#verdict").inner_text())
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": 3.0, "y": 0.0}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'running')", 15000)
    pg.evaluate("window.__mc.refreshRobot('fake-1')")
    holds(pg, "document.querySelector('#readiness-checks [data-check=free]')?.dataset.status === 'neutral'", 6000)
    free = pg.locator("#readiness-checks [data-check=free]")
    check("R1: its own goal run holding it is busy, not a warning", free.get_attribute("data-status") == "neutral" and f"goal run #{rid}" in free.inner_text()
          and "busy" in free.inner_text(), free.inner_text())
    check("R1: the header says busy, not check first", pg.locator("#verdict").inner_text().split()[-1] == "busy" and pg.locator("#readiness-overall").inner_text().split()[-1] == "busy"
          and pg.locator("#verdict").get_attribute("data-status") == "neutral", (pg.locator("#verdict").inner_text(), pg.locator("#verdict").get_attribute("data-status")))
    pg.screenshot(path=str(SHOTS / "r1-busy-desktop-dark.png"))
    call("POST", f"/goal-runs/{rid}/cancel")
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'cancelled')", 15000)
    call("POST", "/robots/fake-2/lock", {"client": "someone-else"})
    pg.evaluate("location.hash = '#robot/fake-2'")
    wait(pg, "window.__mc.S.robot === 'fake-2'")
    pg.evaluate("window.__mc.refreshRobot('fake-2')")
    holds(pg, "document.querySelector('#readiness-checks [data-check=free]')?.dataset.status === 'warn'", 6000)
    check("R1: a lease held by someone else still warns, and the header says check first", pg.locator("#readiness-checks [data-check=free]").get_attribute("data-status") == "warn"
          and "someone-else" in pg.locator("#readiness-checks [data-check=free]").inner_text() and pg.locator("#verdict").inner_text().split("\n", 1)[-1] == "check first",
          (pg.locator("#readiness-checks [data-check=free]").inner_text(), pg.locator("#verdict").inner_text()))
    close(pg)

    # --- R2: the link the EV3 reports ("local": its gate runs on the robot itself) is a link the card knows ---------------------------------
    pg = newpage()
    go(pg, "#robot/fake-2")
    wait(pg, "!!document.querySelector('#readiness-checks [data-check=link]')")
    pg.evaluate("""() => { const mc = window.__mc, r = mc.S.robots.find((x) => x.id === 'fake-2'); r.status = {...r.status, link: 'local'}; mc.renderRobotPage(); }""")
    link = pg.locator("#readiness-checks [data-check=link]")
    check("R2: link 'local' reads ok and says what it is, not unknown", link.get_attribute("data-status") == "ok" and "local" in link.inner_text()
          and "does not know" not in link.inner_text(), link.inner_text())
    pg.evaluate("""() => { const mc = window.__mc, r = mc.S.robots.find((x) => x.id === 'fake-2'); r.status = {...r.status, link: 'carrier-pigeon'}; mc.renderRobotPage(); }""")
    check("R2: a link the card does not know is still unknown", link.get_attribute("data-status") == "unknown", link.inner_text())
    close(pg)

    # --- N7(b): refused after it moved --------------------------------------------------------------------------------------------------
    for label, over, words, reason_text in (
        ("moved 22 s", {"state": "refused", "reason": "no path on the map", "result": {"status": "refused", "time_s": 22.0}, "progress": {"elapsed_s": 24.0}},
         "stopped", "stopped after 22 s: no path on the map"),
        ("no time_s but a progress time", {"state": "refused", "reason": "no path on the map", "result": {"status": "refused"}, "progress": {"elapsed_s": 22.0}},
         "refused", "no path on the map"),
        ("never moved", {"state": "refused", "reason": "no path on the map", "progress": {"elapsed_s": 0.0}}, "refused", "no path on the map"),
        ("no progress at all", {"state": "refused", "reason": "start boxed in", "progress": None}, "refused", "start boxed in"),
    ):
        pg = newpage()
        pg.route(re.compile(rf".*/api/v1/goal-runs(/{RUN})?(\?.*)?$"), rewrite_run(RUN, **over))
        go(pg, "")
        wait(pg, f"!!document.querySelector('#run-list [data-run=\"{RUN}\"]')")
        pg.evaluate(f"document.querySelector('#run-list [data-run=\"{RUN}\"]').click()")
        wait(pg, "!!document.getElementById('run-state')")
        listed = pg.locator(f"#run-list [data-run='{RUN}']").inner_text()
        badge = pg.locator("#run-state").inner_text()
        reason = pg.locator("#run-reason").inner_text() if holds(pg, "!!document.getElementById('run-reason')", 1500) else ""
        check(f"N7b [{label}]: the run's badge says {words!r}", badge.strip() == words, badge)
        check(f"N7b [{label}]: the run list says it too", words in listed and ("refused" in listed) == (words == "refused"), listed)
        check(f"N7b [{label}]: the reason line is {reason_text!r}", reason == reason_text, reason)
        close(pg)

    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_mc_gaps")
