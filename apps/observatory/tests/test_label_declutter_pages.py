"""The scene's labels do not cover each other (acceptance pass 2, item 6), in headless Chromium: the duck apartment as one run left it (five confirmed
objects, four of them within two metres of each other along the north wall, a cabinet by the shelf, the camera's detection of the shelf on the shelf's own
label), in the Top and Chase views at the desktop's width and the phone's. The boxes of the labels drawn (the sprites' own state and the camera, not the
pass that places them) never intersect, and most labels are still drawn.
Run: cd apps/observatory && uv run python tests/test_label_declutter_pages.py"""

import math
import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, make_run, serve, tick
from observatory.shots import launch

check = Checks("LABEL DECLUTTER PAGES")
SHOTS = Path(os.environ["LABEL_SHOTS"]) if os.environ.get("LABEL_SHOTS") else None
EPOCH = [-0.02851, 0.02134, -0.0378]
SCENE = {"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "bounds": [-4, 4, -3, 3], "boxes": [], "hazards": []}
POSE = [0.2159, 1.4085, 1.6602]


def obj(kind, x, y, r, z1, confirmed=True):
    return {"id": kind + "_1", "kind": kind, "x": x, "y": y, "n": 5, "confirmed": confirmed, "landmark": 0.6, "permanence": "fixed", "confidence": 0.56,
            "parts": [[x, y, r, r, 0.0, 0.0, z1]]}


OBJECTS = [obj("shelf", 0.983, 0.847, 0.41, 0.84), obj("red_cylinder", -1.485, 2.55, 0.13, 0.7), obj("coat_rack", -0.838, 2.687, 0.06, 1.0),
           obj("dresser", 1.002, 2.876, 0.32, 0.48), obj("pink_ellipsoid", 1.217, 2.686, 0.26, 0.48), obj("cabinet", 1.3, 0.95, 0.2, 0.6)]
DX, DY = 0.983 - POSE[0], 0.847 - POSE[1]
REL = [math.cos(-POSE[2]) * DX - math.sin(-POSE[2]) * DY, math.sin(-POSE[2]) * DX + math.cos(-POSE[2]) * DY]
SEEN = {"kind": "shelf", "x": REL[0], "y": REL[1], "radius": 0.4, "z0": 0.0, "z1": 0.84, "range_m": 1.0, "confidence": 0.67, "source": "sim_camera"}
RECORDS = sorted([(0.0, "epoch", {"map_to_world": EPOCH})]
                 + [tick(round(1.0 + 0.1 * k, 3), 0.0, belief=POSE, truth=POSE, cmd=[0.0, 0.0], depth=[]) for k in range(30)]
                 + [(1.5, "objects", {"objects": OBJECTS, "changes": [["new", o["id"]] for o in OBJECTS]}),
                    (2.0, "sighting", {"pose": POSE, "hfov_deg": 60.0, "range_m": 3.0, "seen": [SEEN]}),
                    (3.95, "end", {"verdict": "reached"})], key=lambda r: r[0])
BOXES = "window.miniview.internals.adapter.labelBoxes()"


def clashes(boxes):
    return [(a["text"], b["text"]) for i, a in enumerate(boxes) for b in boxes[i + 1:]
            if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]]


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    make_run(data, "duck/apartment/labels1", RECORDS, started_at_ns=1_800_000_000 * 10**9)
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        for tag, width, height in (("desktop", 1440, 900), ("phone", 390, 844)):
            page = b.new_context(viewport={"width": width, "height": height}, color_scheme="dark").new_page()
            logs = []
            page.on("pageerror", lambda e: logs.append(str(e)))
            boot(page, f"{base}/web/three/#scene=apartment&run=duck/apartment/labels1&view=top", "window.miniview !== undefined", 30000)
            page.wait_for_function("window.__ready === true", timeout=60000)
            page.wait_for_function("window.miniview.state().run?.endsWith('labels1')", timeout=30000)
            page.evaluate("window.miniview.setTime(2.1)")
            for view in ("top", "chase"):
                page.evaluate(f"window.miniview.setView('{view}')")
                page.wait_for_timeout(1200)
                boxes = page.evaluate(BOXES)
                if SHOTS:
                    SHOTS.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(SHOTS / f"{tag}-{view}.png"))
                texts = sorted(x["text"] for x in boxes)
                check(f"{tag} {view}: the labels are in the scene (the objects and the detection)", len(boxes) >= 4, texts)
                check(f"must fail: {tag} {view}: no two labels drawn overlap", not clashes(boxes), clashes(boxes))
            check(f"{tag}: no page errors", not logs, logs)
        b.close()
    httpd.shutdown()

check.done()
