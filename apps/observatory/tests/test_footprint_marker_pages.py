"""The robot's footprint reads at the default zoom of the Top view (acceptance pass 2, item 6), in headless Chromium: the duck's 0.083 m ring is about 5 px
across the pane's pixels at the default zoom, a dot. It keeps its true radius (a ring of the run's footprint, two pixels wide), and a marker of the same
ring and the heading wedge is drawn at least MARKER_PX in radius on the screen, the true size once the view is zoomed so far in that the true ring is bigger.
Desktop and phone widths.
Run: cd apps/observatory && uv run python tests/test_footprint_marker_pages.py"""

import math
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, run_record, serve, tick
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("FOOTPRINT MARKER PAGES")
MARKER_PX = 14
RADIUS = 0.083
SCENE = {"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "bounds": [-4, 4, -3, 3], "boxes": [], "hazards": []}
POSE = [0.2159, 1.4085, 1.6602]
RECORDS = sorted([(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
                 + [tick(round(1.0 + 0.1 * k, 3), 0.0, belief=POSE, truth=POSE, cmd=[0.0, 0.0], depth=[]) for k in range(30)]
                 + [(3.95, "end", {"verdict": "reached"})], key=lambda r: r[0])
FOOT = "window.miniview.internals.adapter.footprint()"


def radii_px(page):
    """The true ring's radius and the marker's, in the pane's pixels, from the page's own projection."""
    f = page.evaluate(FOOT)
    c = page.evaluate(f"window.miniview.internals.adapter.project({f['at']})")
    e = lambda r: page.evaluate(f"window.miniview.internals.adapter.project([{f['at'][0] + r}, {f['at'][1]}, {f['at'][2]}])")[0] - c[0]      # noqa: E731
    return {"true_px": round(e(f["r"]), 2), "marker_px": round(e(f["markerR"]), 2), "r": f["r"]}


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    run_id = "duck/apartment/foot1"
    rec = mcapio.Recorder(keys.run_dir(data, run_id), {**run_record(run_id, started_at_ns=1_800_000_000 * 10**9), "robot": {"name": "duck", "radius": RADIUS, "height": 0.272}})
    for r in RECORDS:
        rec.add(*r)
    rec.close()
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        for tag, width, height in (("desktop", 1440, 900), ("phone", 390, 844)):
            page = b.new_context(viewport={"width": width, "height": height}, color_scheme="dark").new_page()
            logs = []
            page.on("pageerror", lambda e: logs.append(str(e)))
            boot(page, f"{base}/web/three/#scene=apartment&run={run_id}&view=top", "window.miniview !== undefined", 30000)
            page.wait_for_function("window.__ready === true", timeout=60000)
            page.wait_for_function("window.miniview.state().run?.endsWith('foot1')", timeout=30000)
            page.evaluate("window.miniview.setTime(2.1)")
            page.wait_for_timeout(1200)
            d = radii_px(page)
            check(f"{tag}: at the default zoom the true ring is small (a dot)", d["true_px"] < MARKER_PX * 0.6 and d["r"] == RADIUS, d)
            check(f"must fail: {tag}: the footprint is drawn at least {MARKER_PX} px in radius at the default zoom", d["marker_px"] >= MARKER_PX - 0.5, d)
            c = page.evaluate(f"window.miniview.internals.adapter.project({page.evaluate(FOOT)['at']})")
            cy, sy = math.cos(POSE[2]), math.sin(POSE[2])
            page.mouse.click(c[0] + 9 * cy - 3 * sy, c[1] - 9 * sy - 3 * cy)       # 9 px ahead and 3 px left of the robot: past its 6 px cylinder and off its heading line, inside the marker's wedge
            page.wait_for_timeout(500)
            sel = page.evaluate("window.miniview.state().selection")
            check(f"must fail: {tag}: the marker is not a click target: a click inside the wedge, off the robot's own drawing, selects nothing", sel is None, sel)
            box = page.locator("#stage").bounding_box() if page.locator("#stage").count() else page.locator("canvas").first.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            for _ in range(8):
                page.mouse.wheel(0, -600)
                page.wait_for_timeout(150)
            page.wait_for_timeout(800)
            z = radii_px(page)
            check(f"{tag}: zoomed in until the true ring is over {MARKER_PX} px", z["true_px"] > MARKER_PX, z)
            check(f"must fail: {tag}: the marker is then the true size, not bigger (the true radius stays right)", abs(z["marker_px"] - z["true_px"]) <= 0.5, z)
            check(f"{tag}: no page errors", not logs, logs)
        b.close()
    httpd.shutdown()

check.done()
