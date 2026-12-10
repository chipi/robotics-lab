"""Mission Control's floor plan import on the page (RFC-0040 section 3.2.2, step S4), in headless Chromium: a picture chosen, the four marks clicked on the
canvas (a length, the origin, +x skipped, a point inside), the preview drawn over the picture, a gap in a wall refused until it is accepted, the import, the map
drawn on the site's map in the site frame once it is placed by hand, and an ad hoc site made with a floor plan. The server is Mission Control as its own process
in its own environment (`uv run mission-control serve`): Pillow, the floor plan's reader, is Mission Control's and not the Observatory's, where the page tests run.

Runs in the viewer's environment (see test_page.py), after control-sync: make test-control-page"""

import atexit
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file
from floorplan_fixture import apartment, room
from pageboot import boot

from observatory.shots import launch
from runfile import gridfile

HERE = Path(__file__).resolve().parent
CONTROL = HERE.parent
tmp = Path(tempfile.mkdtemp(prefix="mc-page-fp-"))
atexit.register(shutil.rmtree, tmp, True)
(tmp / "robots").mkdir()
(tmp / "robots" / "fake-1.json").write_text(json.dumps(robot_file("fake-1")))


def free_port() -> int:
    for port in range(8891, 8900):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit("no free port in 8891-8899")


PORT = free_port()
BASE = f"http://127.0.0.1:{PORT}"
env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "UV_PROJECT_ENVIRONMENT")}
(tmp / "installation.json").write_text(json.dumps({"installation": 1, "robots": {}}))
env["ROBOTICS_LAB_INSTALLATION"] = str(tmp / "installation.json")      # a scratch installation: never this machine's, which would name its telemetry
server = subprocess.Popen(["uv", "run", "--frozen", "mission-control", "serve", "--robots", str(tmp / "robots"), "--state", str(tmp / "state"), "--port", str(PORT)],
                          cwd=CONTROL, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
atexit.register(lambda: (server.terminate(), server.wait(timeout=10)))
end = time.time() + 60
while time.time() < end:
    try:
        urllib.request.urlopen(BASE + "/api/v1/health", timeout=1).read()
        break
    except Exception:
        if server.poll() is not None:
            print(server.stdout.read())
            raise SystemExit("mission-control did not start")
        time.sleep(0.2)


def call(method, path, body=None):
    req = urllib.request.Request(BASE + "/api/v1" + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def wait(page, js, timeout=15000, arg=None):
    page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)


def stored(site, mid):
    m = call("GET", f"/sites/{site}/maps/{mid}")["map"]
    yaml = urllib.request.urlopen(f"{BASE}/api/v1/sites/{site}/maps/{mid}/files/yaml").read()
    pgm = urllib.request.urlopen(f"{BASE}/api/v1/sites/{site}/maps/{mid}/files/pgm").read()
    return m, gridfile.parse(yaml, pgm)


def cell(g, x, y):
    i, j = int((x - g.origin[0]) / g.resolution_m + 1e-9), int((y - g.origin[1]) / g.resolution_m + 1e-9)
    return g.cells[j * g.width + i]


errors = []
canvas, meta = room()
(tmp / "room.png").write_bytes(canvas.png())
(tmp / "clear.png").write_bytes(canvas.rgba_png())
leaky_c, leaky_meta = room()
leaky_c.rect(346, 100, 350, 140, 255)
(tmp / "leaky.png").write_bytes(leaky_c.png())
adata, am = apartment()
(tmp / "apartment.png").write_bytes(adata)
call("POST", "/sites", {"name": "Flat", "kind": "apartment"})
call("PUT", "/robots/fake-1/site", {"site": "flat"})

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 1280, "height": 1000}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    boot(page, BASE + "/", "window.__mc && window.__mc.ready")
    wait(page, "window.__mc.S.site === 'flat' && window.__mc.maps.state().site === 'flat'")
    page.uncheck("#layer-grid")

    def click_at(u, v, natural_w):
        """A click on the picture's own pixel (u, v): the canvas shows it at clientWidth / naturalWidth."""
        page.locator("#fp-canvas").scroll_into_view_if_needed()
        box = page.locator("#fp-canvas").bounding_box()
        f = box["width"] / natural_w
        page.mouse.click(box["x"] + u * f, box["y"] + v * f)

    def marks(pts, natural_w):
        for u, v in pts:
            click_at(u, v, natural_w)

    def kind(x, y):
        return page.evaluate("""([x, y]) => { window.__mc.draw(); const cv = document.getElementById('map'), d = devicePixelRatio, [sx, sy] = window.__mc.toScreen(x, y);
          const got = Array.from(cv.getContext('2d').getImageData(Math.round(sx * d), Math.round(sy * d), 1, 1).data).slice(0, 3);
          const css = getComputedStyle(document.documentElement), rgb = (n) => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = css.getPropertyValue(n).trim(); c.fillRect(0, 0, 1, 1); return Array.from(c.getImageData(0, 0, 1, 1).data).slice(0, 3); };
          const paper = rgb('--surface-1'), wall = rgb('--data-occupied'), free = rgb('--data-free'), mix = (a, b, t) => a.map((v, i) => v * t + b[i] * (1 - t));
          const cand = [['paper', paper], ['wall', mix(wall, paper, 0.8)], ['free', mix(free, paper, 0.8)]], dist = (a, b) => a.reduce((s, v, i) => s + (v - b[i]) ** 2, 0);
          return cand.reduce((best, c) => (dist(got, c[1]) < dist(got, best[1]) ? c : best))[0]; }""", [x, y])

    # --- the wizard on a room --------------------------------------------------------------------------------------------------------------------
    page.locator("#map-import summary").click()
    page.set_input_files("#mi-file", str(tmp / "room.png"))
    wait(page, "!document.getElementById('fp-wizard').hidden")
    check("a picture chosen opens the floor plan wizard, not the grid file box; the name is the file's", page.locator("#gi-box").is_hidden() and page.input_value("#mi-name") == "room")
    check("Preview and Import wait for the marks", page.locator("#fp-preview").is_disabled() and page.locator("#fp-import").is_disabled())
    check("the first step asks for the two ends of a length", "two ends of a length" in page.locator("#fp-prompt").inner_text() and page.locator("[data-step=scale]").get_attribute("aria-pressed") == "true")
    wait(page, "document.getElementById('fp-canvas').clientWidth > 100 && document.getElementById('fp-canvas').height > 50")
    marks([meta["scale"]["from"], meta["scale"]["to"]], 400)
    check("two clicks mark the length and move to the origin", page.locator("[data-step=origin]").get_attribute("aria-pressed") == "true" and "(set)" in page.locator("[data-step=scale]").inner_text())
    marks([meta["origin"]], 400)
    check("the origin click moves to +x, which is optional", "Optional" in page.locator("#fp-prompt").inner_text())
    page.click("[data-step=inside]")
    marks([meta["inside"]], 400)
    check("with the length still to say in metres, Preview is off", page.locator("#fp-preview").is_disabled())
    page.fill("#fp-length", "3")
    check("length, origin and inside marked: Preview and Import are on", page.locator("#fp-preview").is_enabled() and page.locator("#fp-import").is_enabled())
    before = page.evaluate("Array.from(document.getElementById('fp-canvas').getContext('2d').getImageData(Math.round(120 * document.getElementById('fp-canvas').width / 400), Math.round(120 * document.getElementById('fp-canvas').width / 400), 1, 1).data)")
    page.click("#fp-preview")
    wait(page, "document.getElementById('fp-result').textContent.includes('cells')")
    res = page.locator("#fp-result").inner_text()
    check("Preview says the map's size (a click lands on a whole screen pixel, so the marks are within a pixel of the exact ones: 80 to 82 cells), free area, and that the fill stays in",
          re.search(r"\b(8[0-2]) x (6[0-2]) cells of 0\.05 m", res) is not None and "m2 free" in res and "1 cm to a pixel" in res and page.locator("#fp-noleak").count() == 1, res)
    after = page.evaluate("Array.from(document.getElementById('fp-canvas').getContext('2d').getImageData(Math.round(120 * document.getElementById('fp-canvas').width / 400), Math.round(120 * document.getElementById('fp-canvas').width / 400), 1, 1).data)")
    check("the free space is drawn over the picture: the pixel mid-room changed from white", before != after and before[:3] == [255, 255, 255], (before, after))
    check("nothing is stored by a preview", call("GET", "/sites/flat/maps")["maps"] == [])
    page.fill("#mi-name", "Room plan")
    page.click("#fp-import")
    wait(page, "document.querySelectorAll('#map-list li').length === 1")
    m, g = stored("flat", "room-plan")
    check("Import stores it: floor plan, 80 x 60 cells (to a click's pixel) at 5 cm, the origin the picture's corner, its original picture and the marks as provenance",
          m["source"] == "floor_plan" and 80 <= m["width"] <= 82 and 60 <= m["height"] <= 62 and abs(m["origin"][0] + 0.5) < 0.11 and m["original"]["name"] == "room.png" and all(abs(a - b) < 1 for a, b in zip(m["provenance"]["origin"], meta["origin"]))
          and m["provenance"]["scale"]["length_m"] == 3.0 and all(abs(a - b) < 1 for a, b in zip(m["provenance"]["scale"]["from"], meta["scale"]["from"])), m)
    check("... a mid-room cell free, the wall occupied, outside unknown, as marked", (cell(g, 1.5, 1.0), cell(g, 1.5, 0.02), cell(g, -0.3, 1.0)) == (".", "#", "?"))
    check("the first map of the site is its default, shown on the map, the wizard closed", m["default"] and kind(1.5, 1.0) == "free" and kind(1.5, 0.02) == "wall" and page.locator("#fp-wizard").is_hidden())

    # --- a gap in the wall --------------------------------------------------------------------------------------------------------------------------
    page.set_input_files("#mi-file", str(tmp / "leaky.png"))
    wait(page, "!document.getElementById('fp-wizard').hidden")
    wait(page, "document.getElementById('fp-canvas').clientWidth > 100")
    marks([leaky_meta["scale"]["from"], leaky_meta["scale"]["to"], leaky_meta["origin"]], 400)
    page.click("[data-step=inside]")
    marks([leaky_meta["inside"]], 400)
    page.fill("#fp-length", "3")
    page.fill("#mi-name", "Leaky")
    page.click("#fp-preview")
    wait(page, "document.getElementById('fp-leak')")
    check("a gap in the outer wall: the preview says the free space reaches the edge, and offers 'import anyway'", "reaches the edge" in page.locator("#fp-leak").inner_text() and page.locator("#fp-leak-row").is_visible())
    page.click("#fp-import")
    wait(page, "document.getElementById('toast').className === 'err'")
    check("Import without it is refused, in the toast, and nothing is stored", "gap" in page.locator("#toast").inner_text() and len(call("GET", "/sites/flat/maps")["maps"]) == 1, page.locator("#toast").inner_text())
    page.check("#fp-leak-ok")
    page.click("#fp-import")
    wait(page, "document.querySelectorAll('#map-list li').length === 2")
    check("ticked, it is imported, and the record says it leaked", call("GET", "/sites/flat/maps/leaky")["map"]["provenance"]["leaks"] is True and not call("GET", "/sites/flat/maps/leaky")["map"]["default"])

    # --- the simulated apartment, by hand: the acceptance's import ------------------------------------------------------------------------------
    page.set_input_files("#mi-file", str(tmp / "apartment.png"))
    wait(page, "!document.getElementById('fp-wizard').hidden")
    wait(page, "document.getElementById('fp-canvas').clientWidth > 100")
    marks([am["scale"]["from"], am["scale"]["to"], am["origin"]], am["width"])
    page.click("[data-step=inside]")
    marks([am["inside"]], am["width"])
    page.fill("#fp-length", "8")
    page.fill("#mi-name", "Apartment plan")
    page.click("#fp-preview")
    wait(page, "document.getElementById('fp-result').textContent.includes('cells')")
    res = page.locator("#fp-result").inner_text()
    check("the apartment's plan: 184 x 144 cells (the 160 x 120 of the flat and the paper's margin), no leak", re.search(r"\b18[3-6] x 14[3-6] cells", res) is not None and page.locator("#fp-noleak").count() == 1, res)
    page.click("#fp-import")
    wait(page, "document.querySelectorAll('#map-list li').length === 3")
    m, g = stored("flat", "apartment-plan")
    check("imported: the origin is the outer wall's south-west corner, so the map's frame is the scene's moved by (4, 3): a wall at its place, a corridor cell free, the stairs blocked",
          (cell(g, 0.0 + 4.0, -3.0 + 3.0), cell(g, -0.25 + 4.0, -2.0 + 3.0), cell(g, -0.2 + 4.0, -1.0 + 3.0), cell(g, 2.25 + 4.0, 1.0 + 3.0)) == ("#", ".", "#", "#"))
    page.click("[data-map-row='apartment-plan'] [data-action=place]")
    page.fill("#mp-x", "-4")
    page.fill("#mp-y", "-3")
    page.click("#mp-save")
    wait(page, "document.getElementById('map-place').hidden")
    a = call("GET", "/sites/flat/maps/apartment-plan")["map"]["anchor"]
    check("placed by hand at the scene's corner: the map's frame is now the site's, which is the scene's", a == {"x": -4.0, "y": -3.0, "yaw": 0.0, "by": "hand"}, a)
    page.click("[data-map-row='apartment-plan'] [data-action=show]") if page.locator("[data-map-row='apartment-plan'] [data-action=show]").get_attribute("aria-pressed") != "true" else None
    wait(page, "window.__mc.maps.state().show === 'apartment-plan'")
    wait(page, "Object.keys(window.__mc.maps.state().ready).length >= 3")
    check("on the page's map, in the scene's frame: the kitchen's wall at (-3.5, 0.5) is a wall, the corridor at (-0.25, -2) free, the stairs at (-0.2, -1) a wall",
          (kind(-3.5, 0.5), kind(-0.25, -2.0), kind(-0.2, -1.0)) == ("wall", "free", "wall"), (kind(-3.5, 0.5), kind(-0.25, -2.0), kind(-0.2, -1.0)))
    page.screenshot(path=str(tmp / "apartment-map.png"))

    # --- an ad hoc site with a floor plan, the robot put there --------------------------------------------------------------------------------------
    page.check("#mi-new")
    page.set_input_files("#mi-file", str(tmp / "room.png"))
    wait(page, "!document.getElementById('fp-wizard').hidden")
    wait(page, "document.getElementById('fp-canvas').clientWidth > 100")
    marks([meta["scale"]["from"], meta["scale"]["to"], meta["origin"]], 400)
    page.click("[data-step=inside]")
    marks([meta["inside"]], 400)
    page.fill("#fp-length", "3")
    page.fill("#mi-newname-in", "Rented room")
    page.fill("#mi-name", "Landlord's plan")
    page.click("#fp-import")
    wait(page, "window.__mc.S.site === 'rented-room'")
    wait(page, "window.__mc.maps.state().site === 'rented-room' && window.__mc.maps.state().maps.length === 1")
    sites = {s["id"]: s for s in call("GET", "/sites")["sites"]}
    check("an ad hoc site: a name and a picture; made with the map as its default, kind 'place', the robot put there",
          sites["rented-room"]["kind"] == "place" and sites["rented-room"]["default_map"] == "landlord-s-plan" and call("GET", "/robots/fake-1")["robot"]["site"] == "rented-room", sites["rented-room"])
    check("the page is on it and draws it", page.input_value("#site-sel") == "rented-room" and kind(1.5, 1.0) == "free")
    page.set_viewport_size({"width": 400, "height": 900})
    page.evaluate("document.getElementById('map-import').scrollIntoView()")
    check("the panel fits a phone at 400 px", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.evaluate("[document.documentElement.scrollWidth, innerWidth]"))
    page.set_viewport_size({"width": 1280, "height": 1000})
    page.set_input_files("#mi-file", str(tmp / "clear.png"))
    wait(page, "document.getElementById('fp-canvas').clientWidth > 100 && document.getElementById('fp-canvas').height > 50")
    wait(page, "document.getElementById('mi-name').value === 'clear'")
    paper = page.evaluate("""() => { const c = document.getElementById('fp-canvas'), d = c.getContext('2d').getImageData(Math.round(c.width * 0.2), Math.round(c.height * 0.25), 1, 1).data; return [d[0], d[1], d[2]]; }""")
    check("dark theme: a plan with a transparent background is shown on white paper, as the server flattens it", min(paper) >= 250, paper)
    ctx.close()
    browser.close()

check("the page logged no error", not errors, errors[:3])
shots = os.environ.get("MC_SHOTS")
if shots:
    shutil.copy(tmp / "apartment-map.png", shots)
finish("test_floor_plan_page")
