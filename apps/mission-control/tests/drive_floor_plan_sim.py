"""The page half of test_floor_plan_sim.py (RFC-0040 step S4's acceptance): the operator at Mission Control, in headless Chromium. Imports the simulated
apartment's floor plan by hand (the file, the four marks, the length), places it at the scene's corner, makes it the site's default, then sets a goal
across a wall from a placed start with the Map choice on that stored map, presses Run now and waits for the run to end. Prints one JSON line.

    uv run python drive_floor_plan_sim.py BASE ROBOT PLAN.png OUT.json [SHOT.png]      (in the Observatory's environment, as the page tests run)"""

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from floorplan_fixture import apartment
from pageboot import boot

from observatory.shots import launch

base, robot, plan_file, out = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
shot = sys.argv[5] if len(sys.argv) > 5 else None
START, GOAL = (-0.4, 2.3, 90), (1.0, 2.0)
data, meta = apartment()
plan_file.write_bytes(data)
errors, result = [], {}

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(30000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    boot(page, base + "/", "window.__mc && window.__mc.ready")
    page.click(f"#robot-{robot}")
    page.wait_for_function(f"window.__mc.S.robot === '{robot}'")
    page.locator("summary", has_text="New site").click()
    page.fill("#site-name", "The apartment")
    page.click("#site-create")
    page.wait_for_function("document.querySelectorAll('#site-sel option').length === 2")
    page.select_option("#site-sel", "the-apartment")
    page.wait_for_function("window.__mc.S.site === 'the-apartment' && window.__mc.maps.state().site === 'the-apartment'")

    page.locator("#map-import summary").click()
    page.set_input_files("#mi-file", str(plan_file))
    page.wait_for_function("!document.getElementById('fp-wizard').hidden && document.getElementById('fp-canvas').clientWidth > 100")

    def mark(u, v):
        page.locator("#fp-canvas").scroll_into_view_if_needed()
        box = page.locator("#fp-canvas").bounding_box()
        f = box["width"] / meta["width"]
        page.mouse.click(box["x"] + u * f, box["y"] + v * f)

    mark(*meta["scale"]["from"])
    mark(*meta["scale"]["to"])
    mark(*meta["origin"])
    page.click("[data-step=inside]")
    mark(*meta["inside"])
    page.fill("#fp-length", "8")
    page.fill("#mi-name", "Floor plan of the apartment")
    page.click("#fp-preview")
    page.wait_for_function("document.getElementById('fp-result').textContent.includes('cells')")
    result["preview"] = page.locator("#fp-result").inner_text()
    page.click("#fp-import")
    page.wait_for_function("document.querySelectorAll('#map-list li').length === 1")
    page.click("[data-map-row='floor-plan-of-the-apartment'] [data-action=place]")
    page.fill("#mp-x", "-4")
    page.fill("#mp-y", "-3")
    page.click("#mp-save")
    page.wait_for_function("document.getElementById('map-place').hidden && window.__mc.maps.state().maps[0].anchor.by === 'hand'")
    result["map"] = page.evaluate("(() => { const m = window.__mc.maps.state().maps[0]; return {id: m.id, sha256: m.sha256, anchor: m.anchor, default: m.default}; })()")

    page.wait_for_function("window.__mc.S.mapChoices && window.__mc.S.mapChoices.choices.some(c => c.key === 'prior:floor-plan-of-the-apartment')")
    page.select_option("#g-map", "prior:floor-plan-of-the-apartment")
    page.check("#g-place")
    page.fill("#g-px", str(START[0]))
    page.fill("#g-py", str(START[1]))
    page.fill("#g-pyaw", str(START[2]))
    page.select_option("#g-kind", "point")
    page.fill("#g-x", str(GOAL[0]))
    page.fill("#g-y", str(GOAL[1]))
    result["map_choice"] = page.input_value("#g-map")
    result["map_why"] = page.locator("#g-map-why").inner_text() if page.locator("#g-map-why").is_visible() else None
    page.click("#g-run")
    page.wait_for_selector("#run-list .run")
    end = time.time() + 240
    state = ""
    while time.time() < end:
        state = (page.locator("#run-state").inner_text() if page.locator("#run-state").count() else "").strip()
        if any(w in state for w in ("reached", "stalled", "timeout", "failed", "cancelled", "refused", "interrupted", "stopped")):
            break
        page.wait_for_timeout(500)
    result["state"] = state
    result["run_map_line"] = page.locator("#run-map").inner_text() if page.locator("#run-map").count() else None
    if shot:
        page.uncheck("#layer-grid")
        page.evaluate("document.getElementById('mapcard').scrollIntoView()")
        page.wait_for_timeout(500)
        page.screenshot(path=shot)
    ctx.close()
    browser.close()

result["errors"] = errors
out.write_text(json.dumps(result))
print(json.dumps(result))
