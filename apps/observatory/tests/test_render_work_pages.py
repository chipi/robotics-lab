"""The Look page does work when something changed, not for the sake of a clock (docs/wip/RENDER-PERF.md), on a real recorded NXT run
(fixtures/nxt, imported by the command line), in headless Chromium. Counted, not timed:
  - paused, the page makes no GL draw call over twenty animation frames, and moving the playhead draws;
  - while the run plays, the inspector (which follows the playhead) is rebuilt at most about every 125 ms, not once per frame of playback: the
    rebuilds are counted from the inspector's own DOM (a MutationObserver on #inspBody), the bound is the time the window really took, so a slow
    host passes it and a page that rebuilds on every frame does not;
  - stopped, the work playback skipped is done once, at the playhead where it stopped.
Run: cd apps/observatory && uv run python tests/test_render_work_pages.py"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, serve
from observatory.shots import launch

check = Checks("RENDER WORK PAGES")
CSV = Path(__file__).resolve().parent / "fixtures" / "nxt" / "runs" / "run-20261114-145402.csv"
KEY = "nxt/unmapped/run-20261114-145402"

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    env = {"OBSERVATORY_INDEX": str(Path(tmp) / "cli.sqlite"), "PATH": "/usr/bin:/bin", "HOME": tmp}
    r = subprocess.run([sys.executable, "-m", "observatory.cli", "--data", str(data), "import", "--robot", "nxt", "--tz", "Europe/Zurich",
                        "--sprocket-diameter", "0.043", "--track-width", "0.12", str(CSV)], capture_output=True, text=True, env=env)
    check("the NXT recording imports", r.returncode == 0, r.stdout + r.stderr)
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
        logs = []
        pg.on("pageerror", lambda e: logs.append(str(e)))
        pg.add_init_script("""
          window.__draws = 0; window.__insp = 0;
          for (const C of [WebGLRenderingContext, WebGL2RenderingContext]) for (const f of ['drawArrays', 'drawElements']) {
            const o = C.prototype[f]; C.prototype[f] = function (...a) { window.__draws++; return o.apply(this, a); };
          }
          addEventListener('DOMContentLoaded', () => new MutationObserver((m) => { window.__insp += m.length; }).observe(document.getElementById('inspBody'), { childList: true }));
        """)
        boot(pg, f"{base}/web/three/#scene=unmapped&run={KEY}&view=3d", "window.miniview !== undefined", 30000)
        pg.wait_for_function("window.miniview.state().run !== null", timeout=60000)
        pg.wait_for_function("window.miniview.state().tick !== undefined && window.__draws > 0", timeout=30000)
        settle = lambda n=3: pg.evaluate("(n) => new Promise((res) => { const f = (k) => (k ? requestAnimationFrame(() => f(k - 1)) : res()); f(n); })", n)
        settle(5)
        d0 = pg.evaluate("window.__draws")
        settle(20)
        check("paused, twenty animation frames make no GL draw call", pg.evaluate("window.__draws") == d0, pg.evaluate("window.__draws") - d0)
        f0 = pg.evaluate("window.miniview.internals.adapter.frames()")
        settle(20)
        check("and the page's own frame counter stands still", pg.evaluate("window.miniview.internals.adapter.frames()") == f0, pg.evaluate("window.miniview.internals.adapter.frames()") - f0)
        t1 = pg.evaluate("window.miniview.state().t_range[1]")
        pg.evaluate("(t) => window.miniview.setTime(t)", t1 * 0.5)
        settle(5)
        check("moving the playhead draws, and the frame counter counts it once", pg.evaluate("window.__draws") > d0 and pg.evaluate("window.miniview.internals.adapter.frames()") == f0 + 1,
              (d0, pg.evaluate("window.__draws"), f0, pg.evaluate("window.miniview.internals.adapter.frames()")))

        pg.evaluate("window.miniview.setTime(window.miniview.state().t_range[0])")
        settle(5)
        pg.evaluate("window.miniview.internals.M.play.loop = true")
        i0, w0, k0 = pg.evaluate("window.__insp"), pg.evaluate("performance.now()"), pg.evaluate("window.miniview.internals.work()")
        pg.click("#playBtn")
        pg.wait_for_function("(a) => window.miniview.internals.M.play.on && performance.now() - a > 4000", arg=w0, timeout=60000)
        i1, w1, k1 = pg.evaluate("window.__insp"), pg.evaluate("performance.now()"), pg.evaluate("window.miniview.internals.work()")
        pg.click("#playBtn")
        settle(5)
        k2 = pg.evaluate("window.miniview.internals.work()")
        ms = w1 - w0
        check("while it plays, the inspector is rebuilt at most about every 125 ms (counted from its DOM, against the time the window took), not once per frame",
              i1 - i0 <= ms / 125 + 3, (i1 - i0, round(ms), round(ms / 125 + 3, 1)))
        check("and the inspector was rebuilt while it played (the control: the bound is not met by never updating)", i1 - i0 >= 3, i1 - i0)
        check("the playhead's own work is counted: more playhead updates than rounds of the heavy work while it played, and the heavy work at most every 125 ms",
              k1["syncs"] - k0["syncs"] > k1["heavy"] - k0["heavy"] and k1["heavy"] - k0["heavy"] <= ms / 125 + 3, (k0, k1, round(ms)))
        check("stopped, the work playback skipped is done once at the playhead where it stopped", k2["heavy"] > k1["heavy"], (k1, k2))
        check("no script error", logs == [], logs[:3])
        b.close()
    httpd.shutdown()

check.done()
