"""The duck's real body on Mission Control's robot page (phase 5 unit A5), in headless Chromium: the real server over the duck's built
description (robots/duck/robot.urdf and its meshes/, which `make robots` writes). Every link that has a visual is drawn, every mesh the
description names is loaded once and none fails, the page logs no error; then an alarm naming a real joint turns that joint's meshes the
error colour and the not-ok list names it. Pictures at phone and desktop width, dark and light.

The built meshes are not in git. The folder is MC_ROBOT_FOLDER, else robots/duck in this checkout, else in the main checkout this one is a
worktree of; the installation named is this test's own (this machine's is never read). With no built meshes it prints SKIP and exits 0.

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import json
import re
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def built_folder() -> Path | None:
    candidates = []
    if os.environ.get("MC_ROBOT_FOLDER"):
        candidates.append(Path(os.environ["MC_ROBOT_FOLDER"]))
    candidates.append(REPO / "robots" / "duck")
    try:
        common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10).stdout.strip()
        if common:
            candidates.append((REPO / common).resolve().parent / "robots" / "duck")
    except (OSError, subprocess.SubprocessError):
        pass
    for c in candidates:
        if (c / "registration.json").is_file() and (c / "robot.urdf").is_file() and any((c / "meshes").glob("*.stl")):
            return c
    return None


FOLDER = built_folder()
if FOLDER is None:
    print("SKIP test_body_duck_page: no built duck meshes (robots/duck/meshes; `make robots` builds them, or name a robot folder in MC_ROBOT_FOLDER)")
    sys.exit(0)

from playwright.sync_api import sync_playwright

from common import check, finish, FAKE_FILE
from pageboot import boot

from observatory.shots import launch
from mission_control import description
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

desc = description.describe_folder(FOLDER, "duck-1")
if desc["meshes_missing"]:
    print(f"SKIP test_body_duck_page: {FOLDER} has {len(desc['meshes_missing'])} of its meshes missing ({desc['meshes_missing'][:3]}...); run `make robots`")
    sys.exit(0)

tmp = Path(tempfile.mkdtemp(prefix="mc-body-duck-"))
atexit.register(shutil.rmtree, tmp, True)
SHOTS = Path(os.environ.get("MC_SHOTS", Path.home() / ".cache" / "robotics-lab-tests"))
SHOTS.mkdir(parents=True, exist_ok=True)

inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"duck": {"variant": "sim", "registration": str(FOLDER / "registration.json")}}}))
os.environ[installation.ENV] = str(inst)
mc = MissionControl([RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}}), RobotConfig(FAKE_FILE)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()

with_visuals = [l["name"] for l in desc["links"] if l["visuals"]]
n_visuals = sum(len(l["visuals"]) for l in desc["links"])
n_files = len({v["url"] for l in desc["links"] for v in l["visuals"]})
moving = [j for j in desc["joints"] if j["type"] != "fixed"]
target = next(j for j in moving if any(l["name"] == j["child"] and l["visuals"] for l in desc["links"]))
other = next(j for j in moving if j is not target and j["child"] in with_visuals)
print(f"duck: {len(desc['links'])} links, {len(with_visuals)} with visuals, {n_visuals} visuals, {n_files} mesh files, {len(moving)} moving joints; alarm on {target['name']}")

errors, requests, failed, meshes_ok = [], [], [], []

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type in ("error", "warning") and "GL Driver Message" not in m.text and "Failed to load resource" not in m.text else None)
    page.on("requestfailed", lambda r: failed.append(f"failed: {r.url} {r.failure}"))
    page.on("response", lambda r: (failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else meshes_ok.append(r.url) if "/meshes/" in r.url and r.status == 200 else None))
    page.on("request", lambda r: requests.append(r.url))
    css_hex = lambda name: page.evaluate("""(n) => { const e = document.createElement('i'); e.style.color = `var(--${n})`; document.body.append(e);
        const c = getComputedStyle(e).color; e.remove(); return '#' + c.match(/\\d+/g).slice(0, 3).map((x) => (+x).toString(16).padStart(2, '0')).join(''); }""", name)

    def wait(js, timeout=30000, arg=None):
        try:
            page.wait_for_function(js, arg=arg, timeout=timeout)
        except Exception:
            check(f"waited for {js[:90]}", False, "timed out")

    body = lambda: page.evaluate("window.__mc.body ? window.__mc.body.state() : {}") or {}
    try:
        boot(page, BASE + "/#robot/duck-1/body", f"window.__mc && window.__mc.body && window.__mc.body.state() && window.__mc.body.state().meshes === {n_visuals}")
        page.wait_for_timeout(500)
        b = body()
        check("every link with a visual is drawn", b.get("drawn") == len(with_visuals), (b.get("drawn"), len(with_visuals)))
        check("every visual of the description is a mesh in the scene", b.get("meshes") == n_visuals, (b.get("meshes"), n_visuals))
        check("each mesh file is fetched once and answered 200, none failed", len(meshes_ok) == n_files and len(set(meshes_ok)) == n_files and failed == [], (len(meshes_ok), n_files, failed))
        size = b.get("size") or [0, 0, 0]
        check("the body is a duck's size in metres, not millimetres or a speck (a hand to a metre in each direction)", all(0.02 < s < 1.0 for s in size) and max(size) > 0.1, size)
        check("the canvas is there with real size", page.evaluate("(document.querySelector('#rp-body canvas')?.getBoundingClientRect().height || 0) > 150"))
        check("no sideways scrolling on the robot page with the real body", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))

        err, warn = css_hex("status-error"), css_hex("status-warn")
        own = {j["name"]: (b["joints"].get(j["name"]) or {}).get("color") for j in moving if j["child"] in with_visuals}
        check("with no alarm every moving joint is ok and keeps its mesh colour (not the error or warn colour)",
              all((b["joints"].get(k) or {}).get("state") == "ok" for k in own) and err not in own.values() and warn not in own.values(), own)
        page.screenshot(path=str(SHOTS / "a5-body-phone-dark-ok.png"), full_page=True)

        mc.bus.emit("anomaly", robot="duck-1", goal_run=1, watch=None, anomaly={"n": 1, "t": 1.0, "anomaly": "joint_overload", "source": "robot", "module": "body",
                    "severity": "major", "detector": "d", "summary": "overload for the test", "values": {"joint": target["name"]}})
        wait("(j) => window.__mc.body.state().joints[j] && window.__mc.body.state().joints[j].state === 'error'", arg=target["name"])
        b = body()
        check("an alarm naming a real joint turns it the error colour, the other joints stay as they were",
              b["joints"][target["name"]] == {"state": "error", "color": err} and b["joints"][other["name"]] == {"state": "ok", "color": own[other["name"]]}, b["joints"][target["name"]])
        check("and the page names it in words: the joint, its state, the alarm", any(target["name"] in t and "error" in t and "joint_overload" in t for t in page.locator("#rp-body-joints li").all_inner_texts()),
              page.locator("#rp-body-joints li").all_inner_texts())
        page.screenshot(path=str(SHOTS / "a5-body-phone-dark.png"), full_page=True)
        page.locator("#rp-body").screenshot(path=str(SHOTS / "a5-body-section-phone-dark.png"))

        page.emulate_media(color_scheme="light")
        wait("(arg) => window.__mc.body.state().joints[arg[0]].color === arg[1]", arg=[target["name"], css_hex("status-error")])
        page.wait_for_timeout(300)
        check("in the light theme the joint takes the light error colour", css_hex("status-error") != err, (css_hex("status-error"), err))
        page.screenshot(path=str(SHOTS / "a5-body-phone-light.png"), full_page=True)
        page.screenshot(path=str(SHOTS / "a5-body-section-phone-light.png"), clip=page.locator("#rp-body").bounding_box())

        page.set_viewport_size({"width": 1500, "height": 900})
        page.wait_for_timeout(500)
        page.screenshot(path=str(SHOTS / "a5-body-desktop-light.png"), full_page=True)
        page.emulate_media(color_scheme="dark")
        wait("(arg) => window.__mc.body.state().joints[arg[0]].color === arg[1]", arg=[target["name"], err])
        page.wait_for_timeout(500)
        page.screenshot(path=str(SHOTS / "a5-body-desktop-dark.png"), full_page=True)
        box = page.evaluate("(() => { const r = document.querySelector('#rp-body canvas').getBoundingClientRect(); return [r.width, r.height]; })()")
        check("desktop: the canvas fills its section and the page does not scroll sideways", box[0] > 300 and box[1] > 200 and page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), box)
        # --- D7: the inspector on the real duck: dots, labels and leader lines on the model, the strip and the part sheet, by label, dot and tile ----------------
        page.evaluate("() => { for (const x of window.__mc.S.alarms) x.at -= 61; window.__mc.renderRobotPage(); }")
        fake = mc.robots["duck-1"].adapter.robot
        names = [j["name"] for j in moving]
        angles = {n: round(0.12 * ((i % 5) - 2), 3) for i, n in enumerate(names)}
        angles["mouth"] = 0.0
        fake.joints = angles
        fake.joint_extra = {"joint_targets": {n: round(a + 0.04, 3) for n, a in angles.items()}, "joint_velocities": {n: round(0.1 * (i % 3 - 1), 2) for i, n in enumerate(names)},
                            "joint_currents_ma": {n: round(3.0 + i, 1) for i, n in enumerate(names)}}
        page.set_viewport_size({"width": 1500, "height": 900})
        wait("document.querySelectorAll('#rp-strip .tile').length === %d && /target [+\\u2212]0\\.\\d+/.test(document.querySelector('#rp-partsheet .ps-target')?.textContent || '')" % len(names))
        page.wait_for_timeout(500)
        for k in range(10):
            fake.joints = {**angles, names[0]: round(angles[names[0]] + 0.1 * math.sin(k / 2), 3)}
            fake.joint_extra["joint_targets"] = {**fake.joint_extra["joint_targets"], names[0]: round(angles[names[0]] + 0.1 * math.sin((k + 1) / 2), 3)}
            page.wait_for_timeout(500)
        check("the sheet of the first part has its trace of the last seconds: the angle and the target lines, from the page's own history of the state stream", page.locator("#rp-partsheet .tr-a").count() == 1
              and page.locator("#rp-partsheet .tr-g").count() == 1 and len(page.locator("#rp-partsheet .tr-a").get_attribute("points").split(" ")) >= 6, page.locator("#rp-partsheet .ps-trace").inner_text())
        fake.joints = angles
        fake.joint_extra["joint_targets"] = {n: round(a + 0.04, 3) for n, a in angles.items()}
        page.wait_for_timeout(800)
        insp = lambda: body()["overlay"]
        rgb = lambda name: page.evaluate("(n) => { const e = document.createElement('i'); e.style.color = `var(--${n})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }", name)
        sheet = lambda: page.locator("#rp-partsheet").inner_text()
        check("the strip has a tile for each of the duck's 14 joints and the sheet pins the first with an angle", page.locator("#rp-strip .tile").count() == len(names) == 14 and body()["selected"] == names[0] or body()["selected"] in names, body()["selected"])
        check("the glance line counts the joints and names the reported joint the model has no link for (the profile's 15th, mouth)", "14 joints" in page.locator("#rp-glance").inner_text()
              and "mouth reported, not in the model" in page.locator("#rp-glance").inner_text(), page.locator("#rp-glance").inner_text())
        flags = page.eval_on_selector_all("#rp-body-view .bl-card:not([hidden]) .bl-flag", "(els) => els.map((e) => e.textContent)")
        check("must fail: a label's flag is its state word and its current where the robot sends it (the target stays on the sheet), as in the mockup: ok, then the force of the simulated duck",
              flags and all(re.fullmatch(r"ok \u00b7 \d+\.\d sim force", f) for f in flags), flags[:3])
        page.evaluate("window.getSelection().selectAllChildren(document.querySelector('#rp-partsheet .ps-ident'))")
        picked = page.evaluate("window.getSelection().toString()")
        page.wait_for_timeout(2600)
        check("must fail: the sheet is not rebuilt while nothing on it changes, so a selection in it survives the state stream (2 s of it here)",
              picked != "" and page.evaluate("window.getSelection().toString()") == picked, (picked, page.evaluate("window.getSelection().toString()")))
        page.mouse.click(5, 5)
        check("every part has a dot on the model", sorted(insp()["dots"]) == sorted(names), insp()["dots"])
        labelled = insp()["labels"]
        check("labels with leader lines for the parts that fit the gutters (at least ten of the 14 at this size), each with a line", len(labelled) >= 10 and page.locator("#rp-body-view .bl-card:not([hidden])").count() == len(labelled)
              and page.locator("#rp-body-view .bl-line:not([visibility=hidden])").count() == len(labelled), (len(labelled), insp()))
        page.screenshot(path=str(SHOTS / "d7-duck-desktop-dark-open.png"), full_page=True)
        page.locator("#rp-body-view").screenshot(path=str(SHOTS / "d7-duck-view-dark-open.png"))
        boxes = page.eval_on_selector_all("#rp-body-view .bl-card:not([hidden])", "(els) => els.map((e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })")
        view = page.evaluate("(() => { const r = document.getElementById('rp-body-view').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
        overlap = [(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:] if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]]
        check("no two labels overlap, and every label is inside the view", overlap == [] and all(b[0] >= view[0] and b[2] <= view[2] and b[1] >= view[1] and b[3] <= view[3] for b in boxes), (overlap, view))
        foot = page.evaluate("(() => { const r = document.querySelector('#rp-body-view .bodyfoot').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
        check("must fail: no label runs into the legend or the toolbar at the foot of the view", all(b[3] <= foot[1] + 1 for b in boxes), (foot, [b for b in boxes if b[3] > foot[1] + 1][:2]))
        part_of = {j["name"]: j for j in moving}
        deg = lambda r: ("\u2212" if r < 0 else "+") + f"{abs(r) * 180 / 3.141592653589793:.0f}\u00b0"
        for how, sel_for in (("its tile", lambda n: f"#rp-strip .tile[data-part={n}]"), ("its dot", lambda n: f"#rp-body-view .bl-dot[data-part={n}]"), ("its label", lambda n: f"#rp-body-view .bl-card[data-part={n}]")):
            targets, done = (names if how != "its label" else labelled), 0
            for n in targets:
                if how == "its label" and n not in insp()["labels"]:
                    continue
                page.locator(sel_for(n)).click()
                done += 1
                page.mouse.move(5, 5)
                j = part_of[n]
                want = n.replace("_", " ").capitalize()
                ok = (body()["selected"] == n and page.locator("#rp-partsheet .ps-name").inner_text() == want and f"joint {n}" in sheet() and f"link {j['child']}" in sheet()
                      and deg(j["lower"]) in sheet() and deg(j["upper"]) in sheet() and f"{angles[n]:+.3f}".replace("-", "\u2212") in sheet() and "limits from robot.urdf" in sheet()
                      and "LIVE" in sheet() and "NOT SENT YET" not in sheet() and "Temperature" in sheet() and page.locator("#rp-partsheet .ps-amark").count() == 1)
                if not ok:
                    check(f"clicking {how} of {n} puts that part on the sheet, with its name, link, limits, angle and sources", False, (body()["selected"], sheet()[:300]))
                    break
            else:
                check(f"clicking {how} of each of {done} parts puts that part on the sheet: its name, link, joint, URDF limits, angle and the Temperature card (no NOT SENT YET box where the robot sends everything else)", done >= 10)
        fake_names = names[3]
        page.locator(f"#rp-strip .tile[data-part={fake_names}]").click()
        page.mouse.move(5, 5)
        check("the pinned part always has its label on the model", fake_names in insp()["labels"], insp()["labels"])
        orange = rgb("status-alert")
        on_dots = page.eval_on_selector_all("#rp-body-view .bl-dot.on", "(els) => els.map((e) => e.dataset.part)")
        on_lines = page.eval_on_selector_all("#rp-body-view .bl-line.on", "(els) => els.length")
        line_colour = page.evaluate("(p) => { const l = document.querySelector('#rp-body-view .bl-line.on'); return l ? getComputedStyle(l).stroke : null; }", fake_names)
        check("orange marks only the pinned part: one dot ringed, at most one leader line in orange (the alert token), one tile pressed", on_dots == [fake_names] and on_lines <= 1
              and (on_lines == 0 or line_colour == orange) and page.locator("#rp-strip .tile[aria-pressed=true]").count() == 1, (on_dots, on_lines, line_colour, orange))
        tones = page.eval_on_selector_all("#rp-body-view .bl-dot i", "(els) => els.map((e) => getComputedStyle(e).backgroundColor)")
        check("a dot is a traffic light from the status tokens: every joint reports its angle with no alarm, so all are green", set(tones) == {rgb("status-ok")}, (set(tones), rgb("status-ok")))
        # hover: the card with angle, target and current, and the part lit on the model
        page.hover(f"#rp-body-view .bl-dot[data-part={names[5]}]")
        page.wait_for_timeout(200)
        tip = page.locator("#rp-body-view .bl-tip")
        check("hovering a dot lights its link on the model and shows the small card with angle, target and current", body()["hover"] == names[5] and body()["lit"] == part_of[names[5]]["child"]
              and tip.is_visible() and all(w in tip.inner_text() for w in ("angle", "target", "current", "Click to pin")), (body()["hover"], body()["lit"], tip.inner_text()))
        check("the body is ghosted (see-through, dimmed) while the dot is hovered", body()["style"] == "ghost", body().get("style"))
        page.locator("#rp-body-view").screenshot(path=str(SHOTS / "d7-duck-view-hover-ghost.png"))
        page.mouse.move(5, 5)
        # the model answers the pointer too: a point on the body that is no dot and no label lights the part under it, and a click there pins it
        found = None
        for gy in range(60, 560, 14):
            for gx in range(60, 700, 14):
                if page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.tagName === 'CANVAS'", [view[0] + gx, view[1] + gy]):
                    page.mouse.move(view[0] + gx, view[1] + gy)
                    if body()["hover"] is not None:
                        found = (gx, gy, body()["hover"])
                        break
            if found:
                break
        check("pointing at the model itself (no dot, no label) lights the part under the pointer", found is not None and body()["lit"] == part_of[found[2]]["child"], found)
        if found:
            page.mouse.click(view[0] + found[0], view[1] + found[1])
            check("and a click there pins that part", body()["selected"] == found[2], (body()["selected"], found))
        page.mouse.move(5, 5)
        page.click("#rp-body-view [data-act=labels]")
        check("the Labels toggle hides the labels and their lines and keeps the dots", insp()["labels"] == [] and page.locator("#rp-body-view .bl-card:not([hidden])").count() == 0
              and len(insp()["dots"]) == len(names) and page.locator("#rp-body-view [data-act=labels]").get_attribute("aria-pressed") == "false", insp())
        page.click("#rp-body-view [data-act=labels]")
        check("and shows them again", len(insp()["labels"]) >= 10)
        # the right column: tabs, and as tall as the left column
        page.evaluate("window.scrollTo(0, 0)")
        cols = page.evaluate("""() => { const l = document.querySelector('.bodycol').getBoundingClientRect(), r = document.querySelector('.sidecard').getBoundingClientRect(); return [l.top, l.bottom, r.top, r.bottom]; }""")
        check("at 1500x900 the right column ends on the same line as the left one (within 2 px) and starts level with it", abs(cols[3] - cols[1]) <= 2 and abs(cols[2] - cols[0]) <= 2, cols)
        check("the Part sheet tab is selected at first and the joints table is hidden", page.locator("#side-tab-sheet").get_attribute("aria-selected") == "true" and page.locator("#side-joints").is_hidden()
              and page.locator("#rp-partsheet").is_visible() and page.locator("#side-tab-joints").get_attribute("role") == "tab" and page.locator(".sidetabs").get_attribute("role") == "tablist")
        page.click("#side-tab-joints")
        check("the Joints tab shows the table, with the joint count in its label, and hides the sheet", page.locator("#rp-joints-body tr[data-joint]").first.is_visible() and page.locator("#rp-partsheet").is_hidden()
              and "15" in page.locator("#side-tab-joints").inner_text(), page.locator("#side-tab-joints").inner_text())
        cols = page.evaluate("""() => { const l = document.querySelector('.bodycol').getBoundingClientRect(), r = document.querySelector('.sidecard').getBoundingClientRect(); return [l.bottom, r.bottom]; }""")
        check("with the table shown the column still ends where the left one does (it does not grow)", abs(cols[0] - cols[1]) <= 2, cols)
        page.locator("#side-tab-joints").focus()
        page.keyboard.press("ArrowLeft")
        check("the arrow keys move between the two tabs", page.locator("#side-tab-sheet").get_attribute("aria-selected") == "true" and page.evaluate("document.activeElement.id") == "side-tab-sheet")
        page.click("#side-tab-joints")
        page.locator(f"#rp-joints-body tr[data-joint={names[6]}]").click()
        check("clicking a joint row pins that part and shows its sheet", body()["selected"] == names[6] and page.locator("#rp-partsheet").is_visible() and page.locator("#rp-partsheet .ps-name").inner_text() == names[6].replace("_", " ").capitalize(), body()["selected"])
        page.click("#side-tab-joints")
        page.locator("#rp-joints-body tr[data-joint=mouth]").click()
        check("a joint with no part on the model (mouth) leaves the table showing", page.locator("#rp-joints-body tr[data-joint=mouth]").is_visible() and page.locator("#rp-partsheet").is_hidden())
        page.click("#side-tab-sheet")
        mc.bus.emit("anomaly", robot="duck-1", goal_run=1, watch=None, anomaly={"n": 20, "t": 1.0, "anomaly": "joint_tracking", "source": "robot", "module": "body", "severity": "minor",
                    "detector": "d", "summary": "for the test", "values": {"joint": names[2]}})
        mc.bus.emit("anomaly", robot="duck-1", goal_run=1, watch=None, anomaly={"n": 21, "t": 1.0, "anomaly": "joint_overload", "source": "robot", "module": "body", "severity": "major",
                    "detector": "d", "summary": "for the test", "values": {"joint": names[4]}})
        wait("(n) => document.querySelector(`#rp-body-view .bl-dot[data-part=${n}]`)?.dataset.tone === 'bad'", arg=names[4])
        dotc = lambda n: page.evaluate("(n) => getComputedStyle(document.querySelector(`#rp-body-view .bl-dot[data-part=${n}] i`)).backgroundColor", n)
        check("a minor alarm turns its dot yellow (unsure token), a major one red (error token), the rest stay green", dotc(names[2]) == rgb("status-unsure") and dotc(names[4]) == rgb("status-error") and dotc(names[0]) == rgb("status-ok"),
              (dotc(names[2]), dotc(names[4])))
        page.locator(f"#rp-strip .tile[data-part={names[4]}]").click()
        check("the sheet of the failing joint says FAULT and lists the alarm", "FAULT" in sheet() and "joint_overload (major" in sheet(), sheet()[:200])
        page.mouse.move(5, 5)
        page.screenshot(path=str(SHOTS / "d7-duck-desktop-dark.png"), full_page=True)
        page.emulate_media(color_scheme="light")
        page.wait_for_timeout(500)
        page.screenshot(path=str(SHOTS / "d7-duck-desktop-light.png"), full_page=True)
        tone = {"ok": "status-ok", "bad": "status-error", "unsure": "status-unsure"}[page.locator("#rp-partsheet .ps-state").get_attribute("data-tone")]
        check("must fail: in the light theme the state badge's text is the -on tone (4.5:1 on the card), its outline the solid tone",
              page.evaluate("(() => { const e = document.querySelector('#rp-partsheet .ps-state'); return [getComputedStyle(e).color, getComputedStyle(e).borderTopColor]; })()")
              == [rgb(tone + "-on"), rgb(tone)], tone)
        check("must fail: in the light theme the pinned label's name and value are the selection's -on tone, not blue",
              page.evaluate("(() => { const i = document.createElement('i'); i.style.color = 'var(--status-alert-on)'; document.body.append(i); const c = getComputedStyle(i).color; i.remove(); const k = document.querySelector('#rp-body-view .bl-card.on'); return k ? [getComputedStyle(k.querySelector('.bl-name')).color, getComputedStyle(k.querySelector('.bl-val')).color, c] : null; })()") is not None
              and len(set(page.evaluate("(() => { const i = document.createElement('i'); i.style.color = 'var(--status-alert-on)'; document.body.append(i); const c = getComputedStyle(i).color; i.remove(); const k = document.querySelector('#rp-body-view .bl-card.on'); return [getComputedStyle(k.querySelector('.bl-name')).color, getComputedStyle(k.querySelector('.bl-val')).color, c]; })()"))) == 1)
        check("in the light theme a dot is the light token", dotc(names[4]) == rgb("status-error") and dotc(names[0]) == rgb("status-ok") and rgb("status-ok") != "rgb(60, 200, 90)", dotc(names[0]))
        page.set_viewport_size({"width": 390, "height": 800})
        page.wait_for_timeout(600)
        page.screenshot(path=str(SHOTS / "d7-duck-phone-light.png"), full_page=True)
        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / "d7-duck-phone-dark.png"), full_page=True)
        check("on a phone the right column has its natural height: no inner scroll trap", page.evaluate("(() => { const c = document.querySelector('.sidecard'), e = document.getElementById('side-sheet'); return getComputedStyle(e).overflowY !== 'auto' && c.getBoundingClientRect().height > 300; })()"))
        check("on a phone: no sideways scroll, labels off by default (no room), the dots and the strip stay, the sheet is below",
              page.evaluate("document.documentElement.scrollWidth <= window.innerWidth") and insp()["labels"] == [] and len(insp()["dots"]) == len(names)
              and page.locator("#rp-strip .tile").count() == len(names), insp())
        page.locator(f"#rp-body-view .bl-dot[data-part={names[1]}]").click()
        check("on a phone a tap on a dot pins the part too", body()["selected"] == names[1] and page.locator("#rp-partsheet .ps-name").inner_text() == names[1].replace("_", " ").capitalize(), body()["selected"])
        check("no failed request in the whole session", failed == [], failed)
        check("no script error and no console error in the whole session", errors == [], errors)
    finally:
        browser.close()

srv.shutdown()
srv.server_close()
mc.close()
finish("test_body_duck_page")
