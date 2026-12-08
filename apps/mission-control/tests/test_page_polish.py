"""Mission Control's page, what the screenshots of 2026-12-07 showed, each with the check that fails without its fix. In headless Chromium, as
test_page_gaps.py does it: the real server (a fake robot and a duck behind the fake adapter), the page driven by what a person does.

  1  no status glyph takes the colour-emoji presentation (the info glyph was U+2139, which Chromium draws as an emoji)
  2  the Observatory is named "Observatory" in the top bar, not by its old name
  3  a battery is a whole percent everywhere the page prints one (the fake at 98.7 % showed "98.7%")
  4  the Parts table never breaks a part's name mid-word (at 1440 and 390 px)
  5  the robot picker's text fits at 390 px; the area draft's two fields have visible labels; History and compare, with no versions, says so
  6  an alarm of no run (the battery rule's) shows no "s into the run" and no "(?)" detector; raised again, it is a second row

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, installation_file, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="mc-page-polish-"))
atexit.register(shutil.rmtree, tmp, True)
# the duck with no version store: its robot file runs, so History and compare has no versions
os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", {"duck": {"variant": "sim"}}, state=str(tmp / "inst-state")))

mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}})],
                    state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
for rid in ("fake-1", "duck-1"):
    mc.robots[rid].adapter.robot._moved_m = 2.6        # battery 100 - 0.5 * 2.6 = 98.7 %


def wait(page, js, timeout=8000, arg=None):
    page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)


def holds(page, js, timeout=4000, arg=None):
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


errors = []

with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        return pg

    def go(pg, hash_=""):
        boot(pg, BASE + "/" + hash_, "window.__mc && window.__mc.ready")

    # --- 1: no glyph is an emoji ------------------------------------------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg)
    wait(pg, "!!document.getElementById('robot-fake-1')")
    emoji = pg.evaluate("""import('/lib/status.js').then((m) => m.STATUS.filter((s) => {
        const g = m.glyph(s); return /\\p{Extended_Pictographic}/u.test(g) && !g.endsWith('\\uFE0E'); }))""")
    check("1: no status glyph is drawn as a colour emoji (an emoji-capable code point needs the text selector U+FE0E after it)", emoji == [], emoji)
    pg.context.close()

    # --- 2: the Observatory's name ----------------------------------------------------------------------------------------------------------------------------
    # the link itself shows only behind the Observatory's origin (test_one_origin_page.py reads it there); the name is the shared brand's
    pg = newpage()
    go(pg)
    name = pg.evaluate("import('/lib/brand.js').then((m) => m.APPS.observatory.name)")
    check("2: the shared brand names the Observatory Observatory", name == "Observatory", name)
    check("2: no word on the page is the old name", not re.search(r"miniview", pg.evaluate("document.body.innerText"), re.I), pg.evaluate("document.body.innerText")[:200])
    pg.context.close()

    # --- 3: the battery is a whole percent ------------------------------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg)
    wait(pg, "document.querySelector('#robot-duck-1')?.getAttribute('data-online') === 'true'")
    card = pg.locator("#robot-duck-1 .kv").inner_text()
    check("3: the overview card prints the battery as a whole percent", "battery 99%" in card.replace("\n", " ") and "98.7" not in card, card)
    pg.goto(BASE + "/#robot/duck-1")
    wait(pg, "!document.getElementById('robot-page').hidden && /battery/.test((document.querySelector('#rp-facts') || {}).textContent || '')")      # filled, not only present: CI read it empty
    facts = pg.locator("#rp-facts").inner_text()
    check("3: the robot page's facts line prints it as a whole percent", "battery 99%" in facts.replace("\n", " ") and "98.7" not in facts, facts)
    wait(pg, "!!document.querySelector('#readiness-checks [data-check=battery]')")
    rd = pg.locator("#readiness-checks [data-check=battery]").inner_text()
    check("3: the readiness check prints it as a whole percent", "99" in rd and "98.7" not in rd, rd)

    # --- 4: the Parts table keeps a name whole ---------------------------------------------------------------------------------------------------------------
    for w in (1440, 390):
        pg2 = newpage(w, 900)
        go(pg2, "#robot/duck-1")
        wait(pg2, "document.querySelectorAll('#rp-parts [data-part]').length > 0")
        broken = pg2.evaluate("""[...document.querySelectorAll('#rp-parts td.k')].filter((td) => {
            const r = document.createRange(); r.selectNodeContents(td); return r.getClientRects().length > 1; }).map((td) => td.textContent)""")
        names = pg2.evaluate("[...document.querySelectorAll('#rp-parts td.k')].map((td) => td.textContent)")
        check(f"4: at {w} px every part name sits on one line (names: {names})", bool(names) and not broken, broken)
        pg2.context.close()
    pg.context.close()

    # --- 5a: the picker's text fits at 390 px ---------------------------------------------------------------------------------------------------------------
    pg = newpage(390, 844)
    go(pg, "#robot/duck-1")
    wait(pg, "!document.getElementById('robot-page').hidden && document.querySelectorAll('#rp-picker option').length > 1")
    # the bar's connection badge is wider while it says "connecting" (60 px of room for the picker against 103 px once live): the
    # check is of the settled bar, so it waits for live, else it measures whichever moment the stream opened in (CI, b44fda6)
    wait(pg, "document.getElementById('conn').textContent.trim() === 'live'")
    fit = pg.evaluate("""(() => { const s = document.getElementById('rp-picker'), cs = getComputedStyle(s), c = document.createElement('canvas').getContext('2d');
        c.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        const t = s.selectedOptions[0].textContent, room = s.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 24;
        return { t, text: c.measureText(t).width, room }; })()""")
    check("5: the robot picker's selected text fits its box at 390 px", fit["text"] <= fit["room"], fit)
    unsettled = pg.evaluate("""(() => { const s = document.getElementById('rp-picker'), cs = getComputedStyle(s), c = document.createElement('canvas').getContext('2d');
        const conn = document.getElementById('conn'), was = conn.textContent; conn.textContent = 'reconnecting';
        c.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        const t = s.selectedOptions[0].textContent, room = s.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 24;
        const out = { t, text: c.measureText(t).width, room, badge: document.getElementById('connbox').getBoundingClientRect().width,
                      said: document.getElementById('connbox').textContent.includes('reconnecting') };
        conn.textContent = was; return out; })()""")
    check("5: with the badge reconnecting, it shows its glyph only at 390 px, its word still read out, and the picker's text still fits",
          unsettled["text"] <= unsettled["room"] and unsettled["badge"] < 48 and unsettled["said"], unsettled)
    texts = pg.evaluate("""(() => { const S = window.__mc.S, was = S.robots[1].label; S.robots[1].label = S.robots[0].label; window.__mc.renderRobotPage();
        const t = [...document.querySelectorAll('#rp-picker option')].map((o) => o.textContent); S.robots[1].label = was; window.__mc.renderRobotPage(); return t; })()""")
    check("5: when two robots share a label, the picker tells them apart by id", len(texts) == 2 and texts[0] != texts[1] and all("(" in t for t in texts), texts)
    pg.context.close()

    # --- 5b: the area draft's fields have labels that stay visible ------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg)
    wait(pg, "!!document.getElementById('robot-fake-1')")
    pg.evaluate("document.getElementById('area-draft').hidden = false")
    lab = pg.evaluate("""['area-name', 'area-type'].map((id) => { const l = document.querySelector(`label[for=${id}]`) || document.getElementById(id).closest('label');
        return l && l.getBoundingClientRect().width > 0 ? l.textContent.trim().replace(/\\s+/g, ' ').slice(0, 30) : null; })""")
    check("5: the area draft's name and type fields each have a visible label", all(lab) and lab[0] != lab[1], lab)
    pg.context.close()

    # --- 5c: History and compare with no versions says so ----------------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg, "#robot/duck-1/settings")
    wait(pg, "!!document.querySelector('#st-blocks [data-block]')")
    pg.click("#st-history-open")
    pg.locator("#st-history").wait_for()
    cmp_ = pg.evaluate("""({ a: [...document.querySelectorAll('#st-diff-a option')].map((o) => o.textContent), b: [...document.querySelectorAll('#st-diff-b option')].map((o) => o.textContent),
        dis: document.getElementById('st-diff-a').disabled && document.getElementById('st-diff-b').disabled, out: document.getElementById('st-diff-out').textContent })""")
    check("5: with no versions the Compare selects say so and are disabled, and the area under them says why",
          cmp_["dis"] and len(cmp_["a"]) == 1 and "no versions" in cmp_["a"][0] and len(cmp_["b"]) == 1 and "no versions" in cmp_["b"][0] and "two versions" in cmp_["out"], cmp_)
    pg.context.close()

    # --- 6: an alarm of no run (the battery rule's) -----------------------------------------------------------------------------------------------------------
    # as battery.py raises it: no run, so no `t` (the run's clock) and no detector; raised again 30 s later while low, a second row
    pg = newpage()
    go(pg)
    wait(pg, "document.getElementById('conn').textContent === 'live'")
    low = {"anomaly": "low_battery", "severity": "major", "source": "robot", "module": "fake", "summary": "the battery is at 15 %", "values": {"battery_pct": 15}}
    mc.bus.emit("anomaly", robot="fake-1", goal_run=None, watch=None, anomaly=low)
    wait(pg, "!document.getElementById('alarm').hidden")
    pg.click("#alarm")
    wait(pg, "!!document.querySelector('#alarm-insp h3')")
    insp = pg.locator("#alarm-insp").inner_text()
    check("6: an alarm of no run says no time into a run, and no '(?)' for a detector it does not have", "into the run" not in insp and "(?)" not in insp and "robot: fake" in insp, insp)
    mc.bus.emit("anomaly", robot="fake-1", goal_run=None, watch=None, anomaly=low)
    check("6: raised again, it is a second row (the event's own time tells the two apart)",
          holds(pg, "[...document.querySelectorAll('#alarm-list button .what')].filter((e) => e.textContent.includes('low_battery')).length === 2"),
          pg.evaluate("[...document.querySelectorAll('#alarm-list button .what')].map((e) => e.textContent)"))
    pg.context.close()
    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_polish")
