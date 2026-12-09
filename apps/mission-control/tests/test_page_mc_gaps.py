"""Mission Control's page, the gaps of the acceptance pass of 2026-12-09 that are the page's own, in headless Chromium (the real server, two fake robots,
an answer rewritten by the browser's own route where the check is how the page says what the server sent):

  N7(b)  a goal run that ended `refused` after it had moved is said "stopped after N s: no path on the map", not "refused"; one that never started stays refused

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import json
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

tmp = Path(tempfile.mkdtemp(prefix="mc-page-mc-gaps-"))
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

    # --- N7(b): refused after it moved --------------------------------------------------------------------------------------------------
    for label, over, words, reason_text in (
        ("moved 22 s", {"state": "refused", "reason": "no path on the map", "progress": {"elapsed_s": 22.0}}, "stopped", "stopped after 22 s: no path on the map"),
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
