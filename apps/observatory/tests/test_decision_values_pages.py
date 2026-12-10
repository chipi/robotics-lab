"""A decision's values in the page (the Decided tab, the Moment tab's last event), in headless Chromium: a value that is a dict (the area_type
decision's votes) or a list reads as words, the dict by count, the most first, and no value shows as [object Object].
Run: cd apps/observatory && uv run python tests/test_decision_values_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, run_record, serve, tick
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("DECISION VALUES PAGES")
SCENE = {"id": "empty-floor", "name": "Empty floor", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
VALUES = {"votes": {"corridor": 1, "kitchen": 3}, "seen": ["lamp", "sofa"], "where": {"frame": "map", "name": "door"}, "none": None, "n": 4, "flag": True}
EVENT = (1.4, "event", {"kind": "area_type", "text": "area_type living", "notable": True, "t_src": None,
                        "decision": {"rule": "area_type", "reason": "the objects near look like: living", "values": VALUES}})
RECORDS = sorted([(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})] + [tick(round(1.0 + 0.1 * k, 3), 0.05 * k, depth=[]) for k in range(30)]
                 + [EVENT, (3.95, "end", {"verdict": "timeout"})], key=lambda r: r[0])

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    rec = mcapio.Recorder(keys.run_dir(data, "duck/empty-floor/votes1"), run_record("duck/empty-floor/votes1", started_at_ns=1_800_000_000 * 10**9))
    for r in RECORDS:
        rec.add(*r)
    rec.close()
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        page = b.new_context(viewport={"width": 1600, "height": 1000}, color_scheme="dark").new_page()
        logs = []
        page.on("pageerror", lambda e: logs.append(str(e)))
        boot(page, f"{base}/web/three/#scene=empty-floor&run=duck/empty-floor/votes1&view=top", "window.miniview !== undefined", 30000)
        page.wait_for_function("window.__ready === true", timeout=60000)
        page.wait_for_function("window.miniview.state().run?.endsWith('votes1')", timeout=30000)
        page.click("#tabDecided")
        dv = page.evaluate("document.querySelector('#inspBody .dec .dv')?.textContent ?? ''")
        check("must fail: the Decided tab's votes read by count, most first, not [object Object]", "votes kitchen 3 · corridor 1" in dv, dv)
        check("must fail: a list reads as its items, a dict of words as its pairs in order", "seen lamp, sofa" in dv and "where frame map · name door" in dv, dv)
        check("a number, a none and a flag read as before", "n 4" in dv and "none none" in dv and "flag true" in dv, dv)
        check("must fail: no [object Object] in the Decided tab", "[object" not in page.evaluate("document.querySelector('#inspBody').textContent"))
        page.evaluate("window.miniview.setTime(1.5)")
        page.click("#tabMoment")
        page.wait_for_selector("#inspBody .decision")
        mv = page.evaluate("document.querySelector('#inspBody .decision').textContent")
        check("must fail: the Moment tab's last event reads the same, by count", "kitchen 3 · corridor 1" in mv and "[object" not in mv, mv)
        check("no page errors", not logs, logs)
        b.close()
    httpd.shutdown()

check.done()
