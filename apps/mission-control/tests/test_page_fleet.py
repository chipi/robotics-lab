"""The fleet map (RFC-0036 3.2), in headless Chromium: two fake robots at one site. The map draws every robot of the selected robot's site
whose pose is in the site's frame (the server's `site_frame`: "dock" or "placed"), and names under the map the ones it leaves off.

  1  the robot that set the dock is drawn; the other, in a frame of its own, is not, and the line under the map names it
  2  once a run of the other robot starts from a pose placed on the site, it is drawn too (its marker is on the canvas), and the line clears

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import shutil
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.goals import TERMINAL
from mission_control.robots import RobotConfig

tmp = Path(tempfile.mkdtemp(prefix="mc-page-fleet-"))
atexit.register(shutil.rmtree, tmp, True)

mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig(robot_file("fake-2"))], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
mc.sites.create("Flat", "apartment")
mc.assign_site("fake-1", "flat")
mc.assign_site("fake-2", "flat")


def run_to_end(rid, to=(0.5, 0.0), **body):
    run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": to[0], "y": to[1]}}, "robots": [rid], **body})
    deadline = time.monotonic() + 30
    while mc.get_run(run["id"])["state"] not in TERMINAL and time.monotonic() < deadline:
        time.sleep(0.05)
    return mc.get_run(run["id"])


first = run_to_end("fake-1")
check("setup: fake-1's run set the dock, fake-2 is in its own frame", mc.get_robot("fake-1")["site_frame"] == "dock" and mc.get_robot("fake-2")["site_frame"] == "own",
      (first["state"], mc.get_robot("fake-1")["site_frame"], mc.get_robot("fake-2")["site_frame"]))


def wait(page, js, timeout=8000):
    page.wait_for_function(js, timeout=timeout, polling=30)


def holds(page, js, timeout=4000):
    try:
        page.wait_for_function(js, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


DRAWN = "window.__mc.siteRobots().on.map((r) => r.id).sort().join(',')"
errors = []

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="dark")
    pg = ctx.new_page()
    pg.set_default_timeout(8000)
    pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    boot(pg, BASE + "/", "window.__mc && window.__mc.ready")
    wait(pg, "window.__mc.S.robot === 'fake-1' && window.__mc.S.site === 'flat'")

    check("1: the map draws the robot that set the dock and leaves the other off", holds(pg, f"{DRAWN} === 'fake-1'"), pg.evaluate(DRAWN))
    hint = pg.locator("#fleethint").inner_text()
    check("1: the line under the map names the robot left off and says how to bring it in", "fake-2" in hint and "placed" in hint and "fake-1" not in hint, hint)

    second = run_to_end("fake-2", to=(-1.5, 1.5), start_pose={"x": -1.0, "y": 1.0, "yaw": 0.0})      # well apart from fake-1, so its pixel is its own
    check("setup: fake-2's placed run ran", mc.get_robot("fake-2")["site_frame"] == "placed", (second["state"], mc.get_robot("fake-2")["site_frame"]))
    pg.evaluate("window.__mc.loadRobots()")
    check("2: placed on the site, the other robot is drawn too", holds(pg, f"{DRAWN} === 'fake-1,fake-2'"), pg.evaluate(DRAWN))
    check("2: and the line under the map is empty", holds(pg, "document.getElementById('fleethint').textContent === ''"), pg.locator("#fleethint").inner_text())
    px = pg.evaluate("""(() => {
        const r = window.__mc.S.robots.find((x) => x.id === 'fake-2'), p = r.status.pose, [cx, cy] = window.__mc.toScreen(p.x, p.y);
        const scale = window.__mc.toScreen(1, 0)[0] - window.__mc.toScreen(0, 0)[0], rad = Math.max(5, 0.11 * scale);
        const sx = cx - 0.5 * rad * Math.cos(p.yaw), sy = cy + 0.5 * rad * Math.sin(p.yaw);      // behind the centre: the heading line starts there
        const cv = document.getElementById('map'), dpr = window.devicePixelRatio || 1, d = cv.getContext('2d').getImageData(Math.round(sx * dpr), Math.round(sy * dpr), 1, 1).data;
        const bg = getComputedStyle(document.documentElement).getPropertyValue('--text-2').trim();
        const o = window.__mc.S.robots.find((x) => x.id === 'fake-1').status.pose;
        return { rgb: [d[0], d[1], d[2]], marker: bg, at: [p.x, p.y], other: [o.x, o.y] }; })()""")
    check("2: its marker is on the canvas at its pose (the pixel there is the others' marker colour, not the map's)",
          bool(px["marker"]) and pg.evaluate("""(([r, g, b]) => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--text-2').trim();
              c.fillRect(0, 0, 1, 1); const d = c.getImageData(0, 0, 1, 1).data; return Math.abs(d[0] - r) + Math.abs(d[1] - g) + Math.abs(d[2] - b) < 12; })""", px["rgb"]), px)
    ctx.close()
    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_fleet")
