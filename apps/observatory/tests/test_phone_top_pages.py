"""The phone's viewport (acceptance pass 2, item 6), in headless Chromium: the header's title reads whole in every view ("World · Top", not "World · Top ..."),
and the Top map has the width the pane can give it: the scene's 8 m span covers at least 90 % of the pane's width, below the header, with the grid's numbers
inside the pane. At the desktop's width the same map is under the header and inside the pane.
Run: cd apps/observatory && uv run python tests/test_phone_top_pages.py"""

import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, make_run, serve, tick
from observatory.shots import launch

check = Checks("PHONE TOP PAGES")
SHOTS = Path(os.environ["PHONE_SHOTS"]) if os.environ.get("PHONE_SHOTS") else None
SCENE = {"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "bounds": [-4, 4, -3, 3], "boxes": [], "hazards": []}
POSE = [0.2159, 1.4085, 1.6602]
RECORDS = sorted([(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
                 + [tick(round(1.0 + 0.1 * k, 3), 0.0, belief=POSE, truth=POSE, cmd=[0.0, 0.0], depth=[]) for k in range(30)]
                 + [(3.95, "end", {"verdict": "reached"})], key=lambda r: r[0])
TITLE = "(() => { const e = document.getElementById('vt'); return { text: e.textContent, cut: e.scrollWidth > e.clientWidth + 1, room: e.clientWidth, need: e.scrollWidth }; })()"
PANE = "(() => { const r = document.querySelector('.slot').getBoundingClientRect(), h = document.querySelector('.vhead').getBoundingClientRect(); return { left: r.left, right: r.right, bottom: r.bottom, head: h.bottom }; })()"
P = "(p) => window.miniview.internals.adapter.project(p)"

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    make_run(data, "duck/apartment/phone1", RECORDS, started_at_ns=1_800_000_000 * 10**9)
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        for tag, width, height in (("phone", 390, 844), ("desktop", 1440, 900)):
            page = b.new_context(viewport={"width": width, "height": height}, color_scheme="dark").new_page()
            logs = []
            page.on("pageerror", lambda e: logs.append(str(e)))
            boot(page, f"{base}/web/three/#scene=apartment&run=duck/apartment/phone1&view=top", "window.miniview !== undefined", 30000)
            page.wait_for_function("window.__ready === true", timeout=60000)
            page.wait_for_function("window.miniview.state().run?.endsWith('phone1')", timeout=30000)
            page.evaluate("window.miniview.setTime(2.1)")
            page.wait_for_timeout(1200)
            if SHOTS:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(SHOTS / f"{tag}-top.png"))
            pane = page.evaluate(PANE)
            lo, hi = page.evaluate(P, [-4, -3, 0]), page.evaluate(P, [4, 3, 0])
            lbl_l, lbl_b = page.evaluate(P, [-4.3, 0, 0]), page.evaluate(P, [0, -3.3, 0])
            span = (hi[0] - lo[0]) / (pane["right"] - pane["left"])
            if tag == "phone":
                check("must fail: the scene's 8 m span covers at least 90 % of the pane's width", span >= 0.9, {"span": round(span, 3), "pane": pane})
            check(f"{tag}: the scene's top edge is under the header, its bottom edge inside the pane", hi[1] >= pane["head"] - 0.5 and lo[1] <= pane["bottom"] + 0.5, {"hi": hi, "lo": lo, "pane": pane})
            check(f"{tag}: the grid's numbers are inside the pane", lbl_l[0] >= pane["left"] and lbl_b[1] <= pane["bottom"] - 4, {"left_label": lbl_l, "bottom_label": lbl_b, "pane": pane})
            for view in ("top", "three", "3d", "eye", "chase"):
                page.evaluate(f"window.miniview.setView('{view}')")
                page.wait_for_timeout(300)
                t = page.evaluate(TITLE)
                if tag == "phone":
                    check(f"must fail: the header's title reads whole in the {view} view", not t["cut"], t)
                check(f"{tag}: the title names the view ({view})", view.replace("three", "top").lower() in t["text"].lower(), t)
            check(f"{tag}: no page errors", not logs, logs)
        b.close()
    httpd.shutdown()

check.done()
