"""Mission Control's page: the site's objects and naming one (RFC-0014 section 3.5.2, 2A), in headless Chromium as test_page_review.py does it: the real
server (two fake robots), objects merged into a site by the server's own call, the page driven by what a person does, a request held by the
browser's route where the check is that an answer, not a refetch, put the name on the page. No fixed sleeps.

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import json
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

tmp = Path(tempfile.mkdtemp(prefix="mc-page-objects-"))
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
    """True when `js` becomes true within the time; False (not an exception) when it does not, so a missing feature is a FAIL line, not a crash."""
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


errors = []

# a site with a Kitchen, two objects in the site's frame (the mug inside it), the robot there
SITE = call("POST", "/sites", {"name": "lab", "kind": "room"})["site"]["id"]
call("POST", f"/sites/{SITE}/areas", {"name": "Kitchen", "outline": [[0, 0], [2, 0], [2, 2], [0, 2]]})
call("PUT", "/robots/fake-1/site", {"site": SITE})
mc.sites.merge_run_objects(SITE, [{"id": "n1", "kind": "mug", "x": 0.5, "y": 0.5, "confidence": 0.9, "n": 3, "confirmed": True},
                                  {"id": "n2", "kind": "chair", "x": 5.0, "y": 5.0, "confidence": 0.6, "n": 1}], "fake-1", {})
OBJS = {o["kind"]: o["id"] for o in call("GET", f"/sites/{SITE}/objects")["objects"]}
MUG, CHAIR = OBJS["mug"], OBJS["chair"]
row = lambda oid: f"#object-list [data-object='{oid}']"   # noqa: E731

with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        return pg

    def go(pg):
        boot(pg, BASE + "/", "window.__mc && window.__mc.ready")

    def reqs(pg):
        seen = []
        pg.on("request", lambda r: seen.append((r.method, r.url.split("/api/v1", 1)[-1], r.post_data)) if "/api/v1" in r.url else None)
        return seen

    # --- the site's objects are listed: id, kind, label if any, confidence, area ------------------------------------------------------------
    pg = newpage()
    go(pg)
    holds(pg, f"!!document.querySelector(\"{row(MUG)}\")")
    mug = pg.locator(row(MUG)).inner_text() if pg.locator(row(MUG)).count() else ""
    chair = pg.locator(row(CHAIR)).inner_text() if pg.locator(row(CHAIR)).count() else ""
    check("objects: each object is listed with its id, kind, confidence and the area that holds it", all(s in mug for s in (MUG, "mug", "0.90", "Kitchen")), mug)
    check("objects: one outside every area says no area, and a confidence of its own", "chair" in chair and "0.60" in chair and "Kitchen" not in chair, chair)

    # --- naming: the answer puts the name on the page at once (the refetch is held), and the post is the contract's ----------------------------
    seen = reqs(pg)
    held = []
    pg.route(f"**/api/v1/sites/{SITE}/objects", lambda r: held.append(r) if r.request.method == "GET" else r.continue_())
    pg.fill(f"{row(MUG)} input", "my mug")
    pg.click(f"{row(MUG)} [data-action=name]")
    check("naming: the press posts {label} to the object's label route", until(pg, lambda: any(
        s[0] == "POST" and s[1] == f"/sites/{SITE}/objects/{MUG}/label" and json.loads(s[2]) == {"label": "my mug"} for s in seen)), [s[:2] for s in seen])
    until(pg, lambda: held)       # the object-named event's refetch is out and held: what shows now came from the answer
    check("naming: the name is on the page at once, from the answer (the objects refetch is still held)",
          bool(held) and holds(pg, "([sel, n]) => document.querySelector(sel + ' .olabel')?.textContent === n", arg=[row(MUG), "my mug"]),
          pg.locator(row(MUG)).inner_text())
    pg.unroute(f"**/api/v1/sites/{SITE}/objects")
    check("naming: and the page's own state has it", pg.evaluate("window.__mc.S.objects.find((o) => o.kind === 'mug').label") == "my mug")

    # --- the object-named event: someone else names one ----------------------------------------------------------------------------------
    call("POST", f"/sites/{SITE}/objects/{CHAIR}/label", {"label": "the blue chair"})
    check("event: an object named elsewhere shows its name here (object-named)", holds(pg, "([sel, n]) => document.querySelector(sel + ' .olabel')?.textContent === n",
          arg=[row(CHAIR), "the blue chair"]), pg.locator(row(CHAIR)).inner_text())

    # --- a name another object has: the error is said, the old name stays ----------------------------------------------------------------
    pg.fill(f"{row(MUG)} input", "The Blue Chair")
    pg.click(f"{row(MUG)} [data-action=name]")
    check("error: a name taken says so", holds(pg, "document.getElementById('toast').textContent.includes('already called') && !document.getElementById('toast').hidden"),
          pg.locator("#toast").inner_text())
    check("error: and the object keeps the name it had", call("GET", f"/sites/{SITE}/objects")["objects"][0]["label"] == "my mug"
          and pg.locator(f"{row(MUG)} .olabel").inner_text() == "my mug")

    # --- where a goal can use the name: the goal form --------------------------------------------------------------------------------------
    pg.click(f"{row(MUG)} [data-action=use]")
    check("goal: Use in a goal sets 'go to object' by label with the name", pg.evaluate("[document.getElementById('g-kind').value, document.getElementById('g-objby').value, document.getElementById('g-obj').value]")
          == ["go_to_object", "label", "my mug"], pg.evaluate("[document.getElementById('g-kind').value, document.getElementById('g-objby').value, document.getElementById('g-obj').value]"))
    labels = pg.evaluate("[...document.querySelectorAll('#g-obj-list option')].map((o) => o.value).sort()")
    check("goal: the label field suggests the site's names", labels == ["my mug", "the blue chair"], labels)
    pg.select_option("#g-objby", "kind")
    check("goal: by kind it suggests the kinds", pg.evaluate("[...document.querySelectorAll('#g-obj-list option')].map((o) => o.value).sort()") == ["chair", "mug"])
    pg.select_option("#g-objby", "label")
    pg.fill("#g-obj", "my mug")
    pg.click("#g-run")
    check("goal: Run now posts the go_to_object goal by that label", until(pg, lambda: any(
        s[0] == "POST" and s[1] == "/goal-runs" and json.loads(s[2])["goal"]["params"] == {"label": "my mug"} for s in seen)), [s[:2] for s in seen if s[0] == "POST"])

    # --- clearing --------------------------------------------------------------------------------------------------------------------------
    pg.fill(f"{row(MUG)} input", "")
    pg.click(f"{row(MUG)} [data-action=name]")
    check("clear: an empty name posts {label: null}", until(pg, lambda: any(
        s[0] == "POST" and s[1].endswith(f"/{MUG}/label") and json.loads(s[2]) == {"label": None} for s in seen)))
    check("clear: and the label is gone from the row", holds(pg, "(sel) => !document.querySelector(sel + ' .olabel')", arg=row(MUG)))
    pg.context.close()

    # --- a phone: the list and its controls are on screen, the page does not scroll sideways ------------------------------------------------
    pg = newpage(400, 800)
    go(pg)
    holds(pg, f"!!document.querySelector(\"{row(MUG)}\")")
    pg.locator("#object-list").scroll_into_view_if_needed()
    box = pg.evaluate("""(sel) => { const r = (s) => { const e = document.querySelector(sel + ' ' + s); if (!e) return null; const b = e.getBoundingClientRect(); return [b.left, b.right, b.width]; };
      return { input: r('input'), btn: r('[data-action=name]'), w: window.innerWidth, sw: document.documentElement.scrollWidth }; }""", row(MUG))
    check("phone: the name field and its button are inside the 400 px screen", bool(box["input"]) and bool(box["btn"]) and box["input"][0] >= 0 and box["input"][1] <= 400
          and box["btn"][0] >= 0 and box["btn"][1] <= 400 and box["input"][2] > 80, box)
    check("phone: no horizontal page scroll", box["sw"] <= box["w"], box)
    pg.context.close()
    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_objects")
