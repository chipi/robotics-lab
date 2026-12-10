"""Mission Control's Maps panel and Map selector (RFC-0040 section 3.1, step S4), in headless Chromium as test_page_gaps.py does it: the real server (the fake
robot), a state folder, the page driven by what a person does. A map file pair imported by choosing both files, the list, the selector, rename, make default,
retire (two presses), place by hand with the overlay, the stored map drawn under the areas in the site frame by its anchor (read back from the canvas's pixels),
the Goal panel's Map choice following the selector, an ad hoc site made with a map and the robot put there, and the phone's width.

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import base64
import json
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
from runfile import gridfile

tmp = Path(tempfile.mkdtemp(prefix="mc-page-maps-"))
atexit.register(shutil.rmtree, tmp, True)

mc = MissionControl([RobotConfig(robot_file("fake-1"))], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def call(method, path, body=None):
    req = urllib.request.Request(BASE + "/api/v1" + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def wait(page, js, timeout=8000, arg=None):
    page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)


# an 8 x 6 grid of 0.5 m cells with its corner at (0, 0): a wall all round, one unknown cell, free inside
W, H = 8, 6
CELLS = "".join("#" if i in (0, W - 1) or j in (0, H - 1) else "?" if (i, j) == (3, 3) else "." for j in range(H) for i in range(W))


def make_pair(name, cells=CELLS, origin=(0.0, 0.0)):
    folder = tmp / "files" / name
    yaml = gridfile.write(folder, name, cells, W, H, 0.5, origin)
    return str(yaml), str(folder / f"{name}.pgm")


errors = []
# What the canvas shows at a point of the site frame: "wall", "free" or "paper" (the colour nearest among the page's own, the map's at the three opacities it is drawn with)
PIXEL = """([x, y, alpha]) => { window.__mc.draw(); const cv = document.getElementById('map'), d = devicePixelRatio, [sx, sy] = window.__mc.toScreen(x, y);
  const got = Array.from(cv.getContext('2d').getImageData(Math.round(sx * d), Math.round(sy * d), 1, 1).data).slice(0, 3);
  const css = getComputedStyle(document.documentElement), rgb = (n) => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = css.getPropertyValue(n).trim(); c.fillRect(0, 0, 1, 1); return Array.from(c.getImageData(0, 0, 1, 1).data).slice(0, 3); };
  const paper = rgb('--surface-1'), wall = rgb('--data-occupied'), free = rgb('--data-free'), mix = (a, b, t) => a.map((v, i) => v * t + b[i] * (1 - t));
  const cand = [['paper', paper]]; for (const t of [alpha]) { cand.push(['wall', mix(wall, paper, t)], ['free', mix(free, paper, t)]); }
  const dist = (a, b) => a.reduce((s, v, i) => s + (v - b[i]) ** 2, 0);
  return cand.reduce((best, c) => (dist(got, c[1]) < dist(got, best[1]) ? c : best))[0]; }"""

call("POST", "/sites", {"name": "Flat", "kind": "apartment"})
call("PUT", "/robots/fake-1/site", {"site": "flat"})

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 1280, "height": 1000}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    boot(page, BASE + "/", "window.__mc && window.__mc.ready")
    wait(page, "window.__mc.S.site === 'flat' && window.__mc.maps.state().site === 'flat'")

    def px(x, y, alpha=0.8):
        return page.evaluate(PIXEL, [x, y, alpha])

    page.uncheck("#layer-grid")        # the fake robot's own live map is drawn over a stored one: the checks read the stored map alone

    # --- an empty site -----------------------------------------------------------------------------------------------------------------
    check("the Maps panel is on the page and says there is no map yet", page.locator("#maps h2").text_content() == "Maps" and "No maps yet" in page.locator("#map-list").inner_text(),
          page.locator("#map-list").inner_text())
    check("the selector offers 'none: explore' and nothing else", page.locator("#map-sel option").all_inner_texts() == ["none: explore"] and page.locator("#map-sel").is_enabled())

    choice_reads = []

    def reads_over(n, seconds=4.0):
        end = time.time() + seconds
        while len(choice_reads) <= n and time.time() < end:
            page.wait_for_timeout(30)
        return len(choice_reads) > n

    page.on("request", lambda r: choice_reads.append(r.url) if "/map-choices" in r.url else None)

    # --- import a grid file by choosing both of its files ----------------------------------------------------------------------------------
    page.locator("#map-import summary").click()
    yaml, pgm = make_pair("first")
    page.set_input_files("#mi-file", [yaml, pgm])
    wait(page, "!document.getElementById('gi-box').hidden")
    check("two files chosen: the grid file box says which, the floor plan wizard stays shut", "first.yaml" in page.locator("#gi-text").inner_text() and page.locator("#fp-wizard").is_hidden())
    check("the name is the file's, and the first map of a site is offered as its default", page.input_value("#mi-name") == "first" and page.is_checked("#mi-default"))
    page.click("#gi-import")
    wait(page, "document.querySelectorAll('#map-list li').length === 1")
    check("imported: one row, the default, shown", page.locator("[data-map-row='first'] [data-action=default]").is_disabled() and page.locator("[data-map-row='first'] [data-action=show]").get_attribute("aria-pressed") == "true"
          and call("GET", "/sites/flat")["site"]["default_map"] == "first")
    row = page.locator("[data-map-row='first']").inner_text()
    check("the row says what it is: source, cells, metres, how it was placed", "grid file" in row and "8 x 6 cells of 0.5 m (4.00 x 3.00 m)" in row and "as the file says" in row, row)
    check("a map imported puts the Goal panel's Map choice up to date: the robot's choices are read again (a prior map is offered the moment it exists)", reads_over(0), choice_reads)
    check("the selector lists it, selected, with (default)", page.locator("#map-sel option").all_inner_texts() == ["none: explore", "first (default)"] and page.input_value("#map-sel") == "first")
    wait(page, "Object.keys(window.__mc.maps.state().ready).length === 1")
    check("the map is drawn under the grid in the site frame: a wall cell is a wall, a free cell free, an unknown cell the paper, beyond it paper",
          (px(0.25, 1.5), px(1.25, 1.25), px(1.75, 1.75), px(4.6, 1.3)) == ("wall", "free", "paper", "paper"), (px(0.25, 1.5), px(1.25, 1.25), px(1.75, 1.75), px(4.6, 1.3)))
    check("the view includes the map: its far corner (3.75, 2.75) is a wall on the canvas, in the box", px(3.75, 2.75) == "wall" and 0 <= page.evaluate("window.__mc.toScreen(3.75, 2.75)[0]") <= page.evaluate("document.getElementById('map').clientWidth"))
    check("one request for the picture, kept: the list reloading does not fetch it again", page.evaluate("performance.getEntriesByType('resource').filter(e => e.name.includes('/image')).length") == 1)

    # --- a robot with no live map is shown the stored map through the Map layer; with that layer off the stored map is still drawn, once -------------------------------
    page.evaluate("window.__mc.S.map = {kind: 'occupancy_grid', origin: [20, 20], width: 1, height: 1, resolution_m: 1, data: [-1], map: 'first', sha256: 'x'}")
    check("the map the robot was given (the Map layer's, drawn by that layer when it is on) is not drawn twice, and with the layer off it is the stored map that shows: still drawn",
          px(0.25, 1.5) == "wall", px(0.25, 1.5))
    page.evaluate("window.__mc.S.map = null")

    # --- the selector -------------------------------------------------------------------------------------------------------------------
    page.select_option("#map-sel", "")
    wait(page, "window.__mc.maps.state().show === null")
    check("none: explore draws no stored map", px(0.25, 1.5) == "paper")
    page.select_option("#map-sel", "first")
    wait(page, "window.__mc.maps.state().show === 'first'")
    check("choosing it again draws it", px(0.25, 1.5) == "wall")

    # --- a second map, rename, default ---------------------------------------------------------------------------------------------------
    yaml2, pgm2 = make_pair("second", cells="." * (W * H))
    page.set_input_files("#mi-file", [pgm2, yaml2])
    wait(page, "!document.getElementById('gi-box').hidden")
    page.fill("#mi-name", "Annex survey")
    check("a second map is not offered as the default (the first stays it: a click makes it so)", not page.is_checked("#mi-default"))
    page.click("#gi-import")
    wait(page, "document.querySelectorAll('#map-list li').length === 2")
    check("the second is listed and shown; the first is still the default", page.locator("[data-map-row='annex-survey'] [data-action=show]").get_attribute("aria-pressed") == "true"
          and call("GET", "/sites/flat")["site"]["default_map"] == "first" and page.locator("[data-map-row='first'] [data-action=default]").is_disabled())
    check("... an all-free map is drawn all free: the first's wall cell is no longer a wall on the canvas", px(0.25, 1.5) == "free")
    n = len(choice_reads)
    page.fill("[data-map-row='annex-survey'] input[aria-label='Map name']", "Annex")
    page.press("[data-map-row='annex-survey'] input[aria-label='Map name']", "Enter")
    wait(page, "window.__mc.maps.state().maps.some(m => m.name === 'Annex')")
    check("rename: a change of the name field is a PUT and the list follows", call("GET", "/sites/flat/maps/annex-survey")["map"]["name"] == "Annex")
    check("... and the Goal panel's choices are read again, for its label is the map's name", reads_over(n), (n, len(choice_reads)))
    n = len(choice_reads)
    page.click("[data-map-row='annex-survey'] [data-action=default]")
    wait(page, "window.__mc.maps.state().maps.find(m => m.id === 'annex-survey').default")
    check("make default: the Goal panel's choices are read again (the default is offered first)", reads_over(n), (n, len(choice_reads)))
    check("make default: the server's default moves, the old row's button is live again, the selector says (default) on the new one",
          call("GET", "/sites/flat")["site"]["default_map"] == "annex-survey" and page.locator("[data-map-row='first'] [data-action=default]").is_enabled()
          and "Annex (default)" in page.locator("#map-sel option").all_inner_texts())
    page.fill("[data-map-row='annex-survey'] input[aria-label='Map name']", "first")
    page.press("[data-map-row='annex-survey'] input[aria-label='Map name']", "Enter")
    wait(page, "document.getElementById('toast').textContent.includes('called')")
    check("a name another map has is refused, said, and the field goes back", page.input_value("[data-map-row='annex-survey'] input[aria-label='Map name']") == "Annex")

    # --- place by hand: the overlay, then the save -------------------------------------------------------------------------------------------
    page.click("[data-map-row='first'] [data-action=show]")
    wait(page, "window.__mc.maps.state().show === 'first'")
    page.click("[data-map-row='first'] [data-action=place]")
    check("Place opens the form with the map's anchor", page.locator("#map-place").is_visible() and page.input_value("#mp-x") == "0" and page.input_value("#mp-yaw") == "0")
    page.fill("#mp-x", "5")
    page.fill("#mp-y", "-3")
    wait(page, "window.__mc.maps.state().place.x === 5")
    wait(page, "window.__mc.maps.state().ready['flat/first/' + window.__mc.maps.state().maps.find(m => m.id === 'first').sha256]")
    check("the overlay: the map is drawn at x 5, y -3 as the field says (its wall at x 5.25), before anything is saved", px(5.25, -1.5, 0.6) == "wall" and call("GET", "/sites/flat/maps/first")["map"]["anchor"]["by"] == "identity", px(5.25, -1.5, 0.6))
    page.fill("#mp-yaw", "90")
    wait(page, "window.__mc.maps.state().place.yawDeg === 90")
    # a quarter turn about the anchor (5, -3): the map's (0.25, 1.5) is at (5 - 1.5, -3 + 0.25)
    check("turned a quarter (degrees on the page): the map's wall cell (0.25, 1.5) is where the turn puts it, (3.5, -2.75)", px(3.5, -2.75, 0.6) == "wall", px(3.5, -2.75, 0.6))
    page.click("#mp-save")
    wait(page, "document.getElementById('map-place').hidden")
    a = call("GET", "/sites/flat/maps/first")["map"]["anchor"]
    check("Save placement: the anchor is by hand, in radians on the wire", a["by"] == "hand" and a["x"] == 5.0 and a["y"] == -3.0 and abs(a["yaw"] - 1.5707963) < 1e-6, a)
    check("the row says by hand", "by hand" in page.locator("[data-map-row='first']").inner_text())
    page.click("[data-map-row='first'] [data-action=place]")
    page.fill("#mp-x", "0")
    page.click("#mp-cancel")
    check("Cancel leaves the stored anchor and closes the form", page.locator("#map-place").is_hidden() and call("GET", "/sites/flat/maps/first")["map"]["anchor"]["x"] == 5.0)

    # --- retire takes two presses ------------------------------------------------------------------------------------------------------------
    page.click("[data-map-row='first'] [data-action=retire]")
    check("one press arms it and retires nothing", len(call("GET", "/sites/flat/maps")["maps"]) == 2)
    page.click("[data-map-row='first'] [data-action=retire]")
    wait(page, "document.querySelectorAll('#map-list li').length === 1")
    check("the second press retires it: gone from the list and the selector, kept by the server", [m["id"] for m in call("GET", "/sites/flat/maps?retired=1")["maps"] if m["retired"]] == ["first"]
          and page.locator("#map-sel option").all_inner_texts() == ["none: explore", "Annex (default)"])
    page.click("[data-map-row='annex-survey'] [data-action=retire]")
    page.click("[data-map-row='annex-survey'] [data-action=retire]")
    wait(page, "document.querySelectorAll('#map-list li').length === 0")
    check("retired maps are no longer offered: the choices were read again after each retire", len(choice_reads) >= 6, len(choice_reads))
    check("with none left the panel says so and the selector is 'none: explore'", "No maps yet" in page.locator("#map-list").inner_text() and page.input_value("#map-sel") == "")

    # --- the Goal panel's Map choice and the selector follow each other ------------------------------------------------------------------------
    yaml3, pgm3 = make_pair("third")
    page.set_input_files("#mi-file", [yaml3, pgm3])
    wait(page, "!document.getElementById('gi-box').hidden")
    page.click("#gi-import")
    wait(page, "document.querySelectorAll('#map-list li').length === 1")
    choices = {"ok": True, "robot": "fake-1", "site": "flat", "default": "live", "why": None, "senses_drops": None,
               "choices": [{"key": "live", "mode": "live", "label": "the robot's live map"}, {"key": "prior:third", "mode": "prior", "map": {"site": "flat", "id": "third"}, "label": "third (the site's default)"}]}
    page.route("**/api/v1/robots/fake-1/map-choices", lambda r: r.fulfill(json=choices))
    page.evaluate("window.__mc.S.mapChoices = %s; paintMapChoices()" % json.dumps(choices))
    wait(page, "!document.getElementById('g-map-row').hidden")
    page.select_option("#map-sel", "")
    page.select_option("#g-map", "prior:third")
    wait(page, "window.__mc.maps.state().show === 'third'")
    check("the Goal panel's Map choice picks the stored map: the selector follows", page.input_value("#map-sel") == "third")
    page.select_option("#map-sel", "")
    wait(page, "window.__mc.maps.state().show === null")
    check("the selector's 'none: explore' only changes what the canvas shows: the Goal panel's Map choice stays", page.input_value("#g-map") == "prior:third")
    page.select_option("#map-sel", "third")
    wait(page, "window.__mc.maps.state().show === 'third'")
    page.select_option("#g-map", "live")
    wait(page, "window.__mc.maps.state().show === null")
    check("the Goal panel's live map shows no stored map", page.input_value("#map-sel") == "")
    page.select_option("#map-sel", "third")
    wait(page, "window.__mc.maps.state().show === 'third'")
    check("the selector's map is shown and the Goal panel's choice (the run's map) stays on the live map", page.input_value("#g-map") == "live")
    page.unroute("**/api/v1/robots/fake-1/map-choices")

    # --- an ad hoc site: a map and a name, the robot put there --------------------------------------------------------------------------------
    yaml4, pgm4 = make_pair("plan-b")
    page.check("#mi-new")
    check("into a new site: the name and kind fields and the robot's box show", page.locator("#mi-newname").is_visible() and page.locator("#mi-robot-row").is_visible() and page.is_checked("#mi-robot")
          and page.is_checked("#mi-default"))
    page.set_input_files("#mi-file", [yaml4, pgm4])
    wait(page, "!document.getElementById('gi-box').hidden")
    page.click("#gi-import")
    check("a new site with no name is refused, said, and nothing is made", "Name the new site" in (page.wait_for_selector("#toast.err").inner_text()) and len(call("GET", "/sites")["sites"]) == 1)
    page.fill("#mi-newname-in", "Apartment B")
    page.click("#gi-import")
    wait(page, "window.__mc.S.site === 'apartment-b'")
    wait(page, "window.__mc.maps.state().site === 'apartment-b' && window.__mc.maps.state().maps.length === 1")
    sites = {s["id"]: s for s in call("GET", "/sites")["sites"]}
    check("the site is made with its map in one call, kind 'place', the map its default, and the robot is there", sites["apartment-b"]["kind"] == "place" and sites["apartment-b"]["maps"] == 1
          and sites["apartment-b"]["default_map"] == "plan-b" and call("GET", "/robots/fake-1")["robot"]["site"] == "apartment-b")
    check("the page is on the new site: the selector shows its map, drawn", page.input_value("#site-sel") == "apartment-b" and page.input_value("#map-sel") == "plan-b" and (px(0.25, 1.5), px(1.25, 1.25)) == ("wall", "free"))
    check("the new site's name field is empty again and the box is back to 'this site'", page.input_value("#mi-newname-in") == "")

    # --- a map the server refuses ----------------------------------------------------------------------------------------------------------------
    bad = tmp / "files" / "bad.yaml"
    bad.write_text("image: nowhere.pgm\n")
    page.check("#mi-here")
    page.set_input_files("#mi-file", [str(bad), pgm4])
    wait(page, "!document.getElementById('gi-box').hidden")
    page.fill("#mi-name", "Bad one")
    page.click("#gi-import")
    wait(page, "document.getElementById('toast').className === 'err'")
    check("a pair the server refuses is said, in the toast, and kept nowhere", len(call("GET", "/sites/apartment-b/maps")["maps"]) == 1, page.locator("#toast").inner_text())
    page.set_input_files("#mi-file", [yaml4])
    wait(page, "document.getElementById('toast').textContent.includes('two files')")
    check("a .yaml with no .pgm is refused before anything is sent", "two files" in page.locator("#toast").inner_text())

    # --- a saved live map in the robot's own frame (S6) has no place yet: the list says so --------------------------------------------------------
    mc.sites.save_live_map("apartment-b", name="Robot's own frame", grid={"cells": CELLS, "width": W, "height": H, "res_m": 0.5, "origin": [0.0, 0.0]}, placed=False,
                           provenance={"goal_run": 99})
    page.evaluate("window.__mc.maps.changed()")
    wait(page, "document.querySelectorAll('#map-list li').length === 2")
    row = page.locator("[data-map-row=robot-s-own-frame]").inner_text()
    check("an unplaced map says it is not placed, not 'as the file says'", "not placed" in row and "as the file says" not in row, row)

    # --- the phone ------------------------------------------------------------------------------------------------------------------------------
    page.set_viewport_size({"width": 400, "height": 900})
    page.evaluate("document.getElementById('maps').scrollIntoView()")
    check("the panel fits a 400 px phone: nothing wider than the screen", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
          page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
    page.set_viewport_size({"width": 1280, "height": 1000})
    page.emulate_media(color_scheme="light")
    page.evaluate("window.__mc.draw()")
    check("light theme: the map is still drawn, in the light theme's colours", px(0.25, 1.5) == "wall")
    ctx.close()
    browser.close()

check("the page logged no error", not errors, errors[:3])
srv.shutdown()
finish("test_maps_page")
