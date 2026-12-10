"""The NXT on Mission Control's robot page (phase 5 item 4d, unit D4), in headless Chromium: the registered NXT (robots/nxt-shooterbot) behind
a pointer robot file, the real server, nxt-web --fake as its connector (the installation's `connections.nxt-gate` names its gate socket; never a
real brick: --fake, a scratch data folder, a free loopback port). The sim variant runs against nxt-web --sim (D2: the MuJoCo world, the apartment's
north wall 2 m ahead of the start), the real variant against --fake. Parts, Body (the built Shooterbot description: every mesh loaded, none
failed), Modules and Settings open for it, in the sim variant and in the real one, and the page logs no error.

Unit D5 (the NXT's sensors and stops): an idle, online NXT has no error in its Readiness card and its battery reads ok from the server's rule (it was "Not fit": nxt-web's running program was a status flag); the
facts line reads the ultrasonic (and, for the variant that has it, the colour); in the sim the robot is driven at the wall through Mission
Control's API, and the page shows the obstacle stop as a status flag that makes the verdict not ready, as a minor alarm in the alarm list, the range
at 15 cm or less, and who holds it; STOP clears the flag.

The built meshes are not in git (`make robots-lego` writes them; it needs the LDraw library in ~/opt/ldraw). The folder is MC_ROBOT_FOLDER,
else robots/nxt-shooterbot in this checkout, else in the main checkout this one is a worktree of; with no built meshes it prints SKIP and
exits 0. The installation named is this test's own (this machine's is never read).

Runs in the viewer's environment (see test_page.py): make test-control-page"""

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
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def built_folder() -> Path | None:
    candidates = []
    if os.environ.get("MC_ROBOT_FOLDER"):
        candidates.append(Path(os.environ["MC_ROBOT_FOLDER"]))
    candidates.append(REPO / "robots" / "nxt-shooterbot")
    try:
        common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10).stdout.strip()
        if common:
            candidates.append((REPO / common).resolve().parent / "robots" / "nxt-shooterbot")
    except (OSError, subprocess.SubprocessError):
        pass
    for c in candidates:
        if (c / "registration.json").is_file() and (c / "robot.urdf").is_file() and any((c / "meshes").glob("*.stl")):
            return c
    return None


FOLDER = built_folder()
if FOLDER is None:
    print("SKIP test_nxt_page: no built NXT meshes (robots/nxt-shooterbot/meshes; `make robots-lego` builds them, or name a robot folder in MC_ROBOT_FOLDER)")
    sys.exit(0)

from playwright.sync_api import sync_playwright

from common import FAKE_FILE, check, finish
from pageboot import boot

from observatory.shots import launch
from mission_control import description
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import gridfile, installation

desc = description.describe_folder(FOLDER, "nxt-1")
if desc["meshes_missing"]:
    print(f"SKIP test_nxt_page: {FOLDER} has {len(desc['meshes_missing'])} of its meshes missing ({desc['meshes_missing'][:3]}...); run `make robots-lego`")
    sys.exit(0)

NXT_WEB = os.environ.get("NXT_WEB", str(REPO / "apps" / "nxt-web" / ".venv" / "bin" / "nxt-web"))
if not Path(NXT_WEB).exists():
    print(f"FAIL test_nxt_page: {NXT_WEB} is missing (make nxt-sync)")
    sys.exit(1)

tmp = Path(tempfile.mkdtemp(prefix="mc-nxt-page-"))
atexit.register(shutil.rmtree, tmp, True)
SHOTS = Path(os.environ.get("MC_SHOTS", Path.home() / ".cache" / "robotics-lab-tests"))
SHOTS.mkdir(parents=True, exist_ok=True)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    GATE_PORT = s.getsockname()[1]
NXT_URL = f"http://127.0.0.1:{PORT}"
proc = subprocess.Popen([NXT_WEB, "--fake", "--host", "127.0.0.1", "--port", str(PORT), "--gate-port", str(GATE_PORT),
                         "--config", str(tmp / "config.json")],
                        env=dict(os.environ, NXT_LAB_DATA=str(tmp), MINIVIEW_DATA=str(tmp / "miniview")), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def stop_nxt_web():
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


atexit.register(stop_nxt_web)

# the sim variant's connector: nxt-web --sim in the apartment, facing its north wall from 2 m (the robot starts at (0, 2) heading north)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    SIM_PORT = s.getsockname()[1]
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    SIM_GATE_PORT = s.getsockname()[1]
SIM_URL = f"http://127.0.0.1:{SIM_PORT}"
(tmp / "sim").mkdir()
sim_proc = subprocess.Popen([NXT_WEB, "--sim", "--world", str(REPO / "scenes" / "apartment" / "scene.json"), "--start", "0", "2", "90", "--host", "127.0.0.1",
                             "--port", str(SIM_PORT), "--gate-port", str(SIM_GATE_PORT), "--config", str(tmp / "sim" / "config.json")],
                            env=dict(os.environ, NXT_LAB_DATA=str(tmp / "sim"), OBSERVATORY_DATA=str(tmp / "sim" / "obs"), MINIVIEW_DATA=str(tmp / "sim" / "obs")),
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def stop_sim():
    sim_proc.terminate()
    try:
        sim_proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        sim_proc.kill()


atexit.register(stop_sim)
URLS = {"sim": SIM_URL, "real": NXT_URL}
GATES = {"sim": f"127.0.0.1:{SIM_GATE_PORT}", "real": f"127.0.0.1:{GATE_PORT}"}

POINTER = json.loads((REPO / "apps" / "mission-control" / "robots.nxt-registered" / "nxt-1.json").read_text())
with_visuals = [l["name"] for l in desc["links"] if l["visuals"]]
n_visuals = sum(len(l["visuals"]) for l in desc["links"])
n_files = len({v["url"] for l in desc["links"] for v in l["visuals"]})
print(f"nxt: {len(desc['links'])} links, {len(with_visuals)} with visuals, {n_visuals} visuals, {n_files} mesh files, {len(desc['joints'])} joints; nxt-web --fake at {NXT_URL}, --sim at {SIM_URL}")

errors, failed, meshes_ok = [], [], []
PARTS = {"sim": ["nxt-web"], "real": ["nxt-web", "robotd-lite"]}
SENSORS = {"sim": ["ultrasonic"], "real": ["ultrasonic", "colour"]}

with sync_playwright() as p:
    browser = launch(p)
    try:
        for n, variant in enumerate(("sim", "real")):
            inst = tmp / f"installation-{variant}.json"
            inst.write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {
                "registration": str(FOLDER / "registration.json"), "variant": variant, "placement": "workstation", "connections": {"nxt-web": URLS[variant], "nxt-gate": GATES[variant]}}}}))
            os.environ[installation.ENV] = str(inst)
            mc = MissionControl([RobotConfig(POINTER), RobotConfig(FAKE_FILE)], state_dir=tmp / f"state-{variant}")
            srv = serve(mc, "127.0.0.1", 0)
            BASE = f"http://127.0.0.1:{srv.server_address[1]}"
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            mc.start()
            ctx = browser.new_context(viewport={"width": 390, "height": 800}, color_scheme="dark")
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
            page.on("console", lambda m: errors.append("console: " + m.text) if m.type in ("error", "warning") and "GL Driver Message" not in m.text and "Failed to load resource" not in m.text else None)
            page.on("requestfailed", lambda r: failed.append(f"failed: {r.url} {r.failure}"))
            page.on("response", lambda r: (failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else meshes_ok.append(r.url) if "/meshes/" in r.url and r.status == 200 else None))

            def wait(js, timeout=30000, arg=None):
                try:
                    page.wait_for_function(js, arg=arg, timeout=timeout)
                except Exception:
                    check(f"[{variant}] waited for {js[:90]}", False, "timed out")

            def tab(name):
                page.click(f"#tab-{name}")
                wait(f"!document.getElementById('rp-{name}').hidden")

            try:
                # --- the robot is on the page and the page names it ------------------------------------------------------------------
                boot(page, BASE + "/", "window.__mc && window.__mc.ready")
                check(f"[{variant}] the NXT has a card with a link to its page", page.locator("a[data-robot='nxt-1']").count() == 1)
                page.click("a[data-robot='nxt-1']")
                wait("!document.getElementById('robot-page').hidden")
                wait("document.querySelectorAll('#rp-parts [data-part]').length > 0")
                check(f"[{variant}] the page names the robot and its variant", "NXT Shooterbot" in page.locator("#rp-title").inner_text() and variant in page.locator("#rp-facts").inner_text(),
                      (page.locator("#rp-title").inner_text(), page.locator("#rp-facts").inner_text()))
                check(f"[{variant}] STOP names the NXT", page.locator("#stop-robot").inner_text() == "STOP nxt-1")

                # --- Parts: the profile's subsystems, which differ by variant ---------------------------------------------------------
                parts = page.eval_on_selector_all("#rp-parts [data-part]", "(els) => els.map((e) => e.dataset.part)")
                check(f"[{variant}] Parts lists the profile's subsystems for this variant", parts == PARTS[variant], parts)
                check(f"[{variant}] Parts has no 'no profile' or 'no parts' message", "No profile" not in page.locator("#rp-parts-body").inner_text() and "lists no parts" not in page.locator("#rp-parts-body").inner_text())

                # --- Body: the built Shooterbot description --------------------------------------------------------------------------
                tab("body")
                wait(f"window.__mc && window.__mc.body && window.__mc.body.state() && window.__mc.body.state().meshes === {n_visuals}")
                page.wait_for_timeout(500)
                b = page.evaluate("window.__mc.body.state()")
                check(f"[{variant}] every link with a visual is drawn, every visual is a mesh in the scene", b.get("drawn") == len(with_visuals) and b.get("meshes") == n_visuals, (b.get("drawn"), b.get("meshes"), n_visuals))
                size = b.get("size") or [0, 0, 0]
                check(f"[{variant}] the body is a small tracked robot's size in metres (about 0.18 x 0.18 x 0.10)", 0.1 < max(size) < 0.4 and min(size) > 0.02, size)
                check(f"[{variant}] the canvas is there with real size", page.evaluate("(document.querySelector('#rp-body canvas')?.getBoundingClientRect().height || 0) > 150"))
                check(f"[{variant}] no sideways scrolling with the real body", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                joints = page.eval_on_selector_all("#rp-joints-body [data-joint]", "(els) => els.map((e) => [e.dataset.joint, e.dataset.state, e.querySelectorAll('td')[1].textContent])")
                check(f"[{variant}] the joint table names the description's joints (tracks, idlers, shooter): the tracks' and the shooter's motors have an angle in radians, the idlers say \"no angle sent\"",
                      [j[0] for j in joints] == [j["name"] for j in desc["joints"]] and all(j[1] == "ok" for j in joints)
                      and all(re.fullmatch(r"-?\d+\.\d\d rad", j[2]) if j[0] in ("left", "right", "shooter") else j[2] == "no angle sent" for j in joints), joints)
                page.screenshot(path=str(SHOTS / f"d4-body-phone-dark-{variant}.png"), full_page=True)

                # --- D7 (N3, D2): the inspector on the NXT: the sensors the profile declares, the root, the five joints; what the NXT does not send says NOT YET -----
                page.set_viewport_size({"width": 1500, "height": 900})
                want = [f"sensor:{x}" for x in SENSORS[variant]] + ["root:chassis"] + [j["name"] for j in desc["joints"] if j["type"] != "fixed"]
                wait("document.querySelectorAll('#rp-strip .tile').length === %d" % len(want))
                wait("window.__mc.body.state().overlay.dots.length === %d" % len(want))
                page.wait_for_timeout(600)
                nb = lambda: page.evaluate("window.__mc.body.state()")
                sheet = lambda: page.locator("#rp-partsheet").inner_text()
                rgb = lambda name: page.evaluate("(n) => { const e = document.createElement('i'); e.style.color = `var(--${n})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }", name)
                dotc = lambda pid: page.evaluate("(n) => getComputedStyle(document.querySelector(`#rp-body-view .bl-dot[data-part='${n}'] i`)).backgroundColor", pid)
                check(f"[{variant}] the strip and the model have a tile and a dot for each part: the declared sensors, the chassis (the sensors hang from it) and the five joints", nb()["parts"] == want
                      and sorted(nb()["overlay"]["dots"]) == sorted(want), (nb()["parts"], want))
                check(f"[{variant}] a label with a leader line for each part (they all fit)", sorted(nb()["overlay"]["labels"]) == sorted(want), nb()["overlay"])
                for pid in want:
                    page.locator(f"#rp-strip .tile[data-part='{pid}']").click()
                    page.mouse.move(5, 5)
                    if pid in ("left", "right", "shooter"):
                        ok = ("continuous" in sheet() and "No limit" in sheet() and re.search(r"[+−]\d\.\d{3}\nrad", sheet()) is not None and "LIVE" in sheet() and "Target: " in sheet() and "no angle sent" not in sheet())
                    elif pid in ("left_idler", "right_idler"):
                        ok = ("NOT SENT YET" in sheet() and "no angle sent for " + pid in sheet() and "no motor, no encoder: follows the track" in sheet() and "—" in sheet())
                    elif pid.startswith("sensor:"):
                        ok = (("PROFILE" in sheet() and ("cm" in sheet() or "nothing in range" in sheet())) or (pid.endswith("colour") and "not declared" in sheet())) and "mounted on chassis" in sheet()
                    else:
                        ok = ("75 %" in sheet() and "the root of the body" in sheet())
                    check(f"[{variant}] clicking the tile of {pid} puts it on the sheet with what the NXT really sends and what it does not", ok and nb()["selected"] == pid, sheet()[:500])
                page.locator("#rp-strip .tile[data-part=root\\:chassis]").click()
                check(f"[{variant}] must fail: the root's sheet has the battery in volts and percent, the footprint from the profile with its PROFILE tag, and a NOT SENT YET block (the NXT sends no pose)",
                      "7.8 V \u00b7 75 %" in sheet() and "r 0.1 m" in sheet() and page.locator("#rp-partsheet .ps-card", has_text="Footprint").locator(".ps-src").get_attribute("data-src") == "profile"
                      and "NOT SENT YET" in sheet() and "sends no pose" in sheet(), sheet()[:600])
                page.locator("#rp-strip .tile[data-part=sensor\\:ultrasonic]").click()
                check(f"[{variant}] must fail: the ultrasonic's sheet says what uses it, from the profile: range1d@1", page.locator("#rp-partsheet .ps-card", has_text="Used by").inner_text().find("range1d@1") >= 0, sheet()[:500])
                if variant == "real":
                    page.locator("#rp-strip .tile[data-part=sensor\\:colour]").click()
                    check("[real] must fail: the colour sensor is used by nothing (no plugin of the profile reads it), though nxt-web reads its colour; it sends a reading, so no NOT SENT YET block",
                          "nothing" in page.locator("#rp-partsheet .ps-card", has_text="Used by").inner_text() and "NOT SENT YET" not in sheet(), sheet()[:500])
                page.locator("#rp-strip .tile[data-part=left]").click()
                check(f"[{variant}] must fail: the view has its legend", "SELECTED AND ITS LINK" in page.locator("#rp-body-view .bl-legend").inner_text())
                # --- a track that has turned 50 times (the encoder's count, 316 rad) reads wrapped, with its turns; the trace is the raw series -------------------------
                # the poke and the reads happen in one task of the page, so no state event can repaint the robot's own 0 between them (an interval poke, then reads from outside, lost that race 1 in 8)
                got = page.evaluate("""() => { const mc = window.__mc, r = mc.S.robots.find((x) => x.id === 'nxt-1'), q = (s) => document.querySelector(s);
                  r.status.joints.left = 316.498; r.status.joints.right = -316.498; mc.renderRobotPage();
                  return { val: q('#rp-strip .tile[data-part=left] .tile-val').innerText, sub: q('#rp-strip .tile[data-part=left] .tile-sub').innerText,
                           sheet: q('#rp-partsheet').innerText, row: q('#rp-joints-body tr[data-joint=left]').innerText }; }""")
                tile_val, tile_sub = got["val"], got["sub"]
                check(f"[{variant}] a track at 316.498 rad reads +2.34 rad on its tile, with its degrees and 50 turns, not +316.50 rad / +18134°", tile_val == "+2.34 rad"
                      and "+134°" in tile_sub and "50 turns" in tile_sub and "18134" not in tile_sub, (tile_val, tile_sub))
                check(f"[{variant}] the part sheet says it too, and so does the Motors table", "+2.339" in got["sheet"] and "50 turns" in got["sheet"] and "+316.498" not in got["sheet"]
                      and "2.34 rad · 50 turns" in got["row"], (got["sheet"][:300], got["row"]))
                page.evaluate("""() => { const mc = window.__mc; window.__far = setInterval(() => { const r = mc.S.robots.find((x) => x.id === 'nxt-1');
                  if (r && r.status && r.status.joints) { r.status.joints.left = 316.498; r.status.joints.right = -316.498; } mc.renderRobotPage(); }, 80); }""")
                page.wait_for_function("document.querySelector('#rp-strip .tile[data-part=left] .tile-val')?.textContent.includes('2.34')", timeout=8000)
                page.screenshot(path=str(SHOTS / f"n6-track-turns-{variant}.png"), full_page=True)
                page.evaluate("clearInterval(window.__far)")

                page.evaluate("window.scrollTo(0, 0)")
                cols = page.evaluate("""() => { const l = document.querySelector('.bodycol').getBoundingClientRect(), r = document.querySelector('.sidecard').getBoundingClientRect(); return [l.top, l.bottom, r.top, r.bottom]; }""")
                check(f"[{variant}] at 1500x900 the right column ends on the same line as the left one (within 2 px) and starts level with it, with the NXT's long sheets inside it", abs(cols[3] - cols[1]) <= 2 and abs(cols[2] - cols[0]) <= 2, cols)
                names = page.eval_on_selector_all("#rp-strip .tile .tile-name", "(els) => els.map((e) => e.textContent)")
                check(f"[{variant}] must fail: the parts are named by what they are on a tracked robot: Left track, Right track, Left idler, Right idler, Shooter",
                      {"Left track", "Right track", "Left idler", "Right idler", "Shooter"} <= set(names), names)
                check(f"[{variant}] must fail: the glance counts motors, idlers and sensors", page.locator("#rp-glance").inner_text().startswith(f"3 motors \u00b7 2 idlers \u00b7 {len(SENSORS[variant])} sensor"), page.locator("#rp-glance").inner_text())
                check(f"[{variant}] must fail: the right column's second tab and its table are Motors, the table's first column Motor", page.locator("#side-tab-joints").inner_text().startswith("Motors")
                      and page.locator("#rp-joints-body th").first.inner_text() == "Motor", page.locator("#side-tab-joints").inner_text())
                check(f"[{variant}] must fail: the Motors tab counts the motors and the idlers apart: 3, idlers 2", re.sub(r"\s+", " ", page.locator("#side-tab-joints").inner_text()).strip() == "Motors 3 \u00b7 idlers 2", page.locator("#side-tab-joints").inner_text())
                check(f"[{variant}] must fail: no tile title is clipped (the long ones wrap)", page.evaluate("[...document.querySelectorAll('#rp-strip .tile-name')].every((e) => e.scrollWidth <= e.clientWidth + 1)"),
                      page.eval_on_selector_all("#rp-strip .tile-name", "(els) => els.map((e) => [e.textContent, e.scrollWidth, e.clientWidth])"))
                page.locator("#rp-strip .tile[data-part=left]").click()
                page.mouse.move(5, 5)
                page.emulate_media(color_scheme="light")
                page.wait_for_timeout(300)
                check(f"[{variant}] must fail: the pinned tile's name and value are orange (the -on tone of the selection) in the light theme too, not the page's blue",
                      page.evaluate("(() => { const t = document.querySelector('#rp-strip .tile[data-part=left]'); const i = document.createElement('i'); i.style.color = 'var(--status-alert-on)'; document.body.append(i); const c = getComputedStyle(i).color; i.remove(); return [getComputedStyle(t.querySelector('.tile-name')).color, getComputedStyle(t.querySelector('.tile-val')).color].every((x) => x === c); })()"))
                page.emulate_media(color_scheme="dark")
                page.wait_for_timeout(300)
                check(f"[{variant}] must fail: Hardware names the motor and the port nxt-web has it on (C for the left track), from the profile and the state", "NXT motor, port C" in sheet(), sheet()[-400:])
                page.locator("#rp-strip .tile[data-part=left_idler]").hover()
                page.wait_for_timeout(200)
                check(f"[{variant}] must fail: pointing at an idler says IDLER on the card", page.locator("#rp-body-view .bl-tk").inner_text().startswith("IDLER"), page.locator("#rp-body-view .bl-tk").inner_text())
                page.mouse.move(5, 5)
                for pid in ("left", "right", "shooter"):
                    check(f"[{variant}] {pid}: a measured angle and no data for the rest: its dot is green", dotc(pid) == rgb("status-ok"), (pid, dotc(pid)))
                check(f"[{variant}] the idlers have no encoder: their dots are yellow (no data), not green", dotc("left_idler") == rgb("status-unsure") and dotc("right_idler") == rgb("status-unsure"), dotc("left_idler"))
                check(f"[{variant}] the ultrasonic reads and the chassis reports: green", dotc("sensor:ultrasonic") == rgb("status-ok") and dotc("root:chassis") == rgb("status-ok"), dotc("sensor:ultrasonic"))
                page.locator("#rp-body-view .bl-dot[data-part=left_idler]").click()
                check(f"[{variant}] clicking a dot on the model pins the idler: the sheet names it and its not-sent angle", nb()["selected"] == "left_idler" and "Left idler" in sheet(), sheet()[:200])
                page.mouse.move(5, 5)
                page.locator("#rp-body-view .bl-card[data-part=shooter]").click()
                check(f"[{variant}] clicking a label pins the shooter", nb()["selected"] == "shooter" and page.locator("#rp-partsheet .ps-name").inner_text() == "Shooter", nb()["selected"])
                page.mouse.move(5, 5)
                page.screenshot(path=str(SHOTS / f"d7-nxt-{variant}-desktop-dark.png"), full_page=True)
                page.emulate_media(color_scheme="light")
                page.wait_for_timeout(500)
                page.screenshot(path=str(SHOTS / f"d7-nxt-{variant}-desktop-light.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 800})
                page.wait_for_timeout(600)
                check(f"[{variant}] on a phone: no sideways scroll with the strip and the sheet", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                page.screenshot(path=str(SHOTS / f"d7-nxt-{variant}-phone-light.png"), full_page=True)
                page.emulate_media(color_scheme="dark")
                page.wait_for_timeout(400)
                page.screenshot(path=str(SHOTS / f"d7-nxt-{variant}-phone-dark.png"), full_page=True)

                # --- Modules: the five plugins, labels by capability (the sensors block needs range_sensing, E4), locomotion's two numbers --------------
                tab("modules")
                wait("document.querySelectorAll('#rp-modules-body [data-plugin]').length > 1")
                mods = page.eval_on_selector_all("#rp-modules-body [data-plugin]", "(els) => els.map((e) => [e.dataset.plugin, e.innerText])")
                check(f"[{variant}] Modules lists diffdrive@1 for locomotion, range1d@1 for range sensing, dead_reckoning@1 for localisation (the planner's cell), looking@none and rules@1 (the capability names, RFC-0038 D8)",
                      [m[0] for m in mods] == ["locomotion", "range_sensing", "localisation", "looking", "local_controller"] and "diffdrive@1" in mods[0][1]
                      and "range1d@1" in mods[1][1] and "dead_reckoning@1" in mods[2][1] and "looking@none" in mods[3][1] and "rules@1" in mods[4][1], mods)
                check(f"[{variant}] it shows the two speeds from the profile (the sim variant's turn rate is MuJoCo's)", all(s in mods[0][1] for s in ("cruise_mps", "0.3", "yaw_max_rad_s", "1.85" if variant == "sim" else "1.5")), mods[0][1])
                page.screenshot(path=str(SHOTS / f"d4-modules-phone-dark-{variant}.png"), full_page=True)

                # --- Settings: the profile and its blocks -------------------------------------------------------------------------------
                tab("settings")
                wait("!!document.querySelector('#st-blocks [data-block]')")
                blocks = page.eval_on_selector_all("#st-blocks [data-block]", "(els) => els.map((e) => e.dataset.block)")
                check(f"[{variant}] Settings lists the profile's blocks, including locomotion with the two numbers", "locomotion" in blocks and "footprint" in blocks, blocks)
                page.click("#st-blocks [data-block='locomotion']")
                wait("document.querySelector('#st-pane h2')?.textContent === 'locomotion'")
                pane = page.locator("#st-pane").inner_text()
                check(f"[{variant}] its pane shows cruise_mps and yaw_max_rad_s with their values", all(s in pane for s in ("cruise_mps", "0.3", "yaw_max_rad_s", "1.5")), pane[:300])
                check(f"[{variant}] no sideways scrolling in Settings", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                page.screenshot(path=str(SHOTS / f"d4-settings-phone-dark-{variant}.png"), full_page=True)

                # --- what the server says for the same robot ------------------------------------------------------------------------------
                api = lambda path: json.loads(page.evaluate("(p) => fetch('/api/v1' + p).then((r) => r.text())", path))
                wait("() => (window.__mc.S.robots.find((x) => x.id === 'nxt-1') || {}).online === true")
                r = api("/robots/nxt-1")["robot"]
                check(f"[{variant}] the robot's sensors are the variant's", [x["id"] for x in r["capabilities"]["sensors"]] == SENSORS[variant], r["capabilities"]["sensors"])
                prof = api("/robots/nxt-1/profile")["profile"]
                check(f"[{variant}] the profile view runs the variant and the registered file", prof["variant"] == variant and prof["running"]["path"].endswith("robots/nxt-shooterbot/profile.json"), (prof["variant"], prof["running"]["path"]))
                check(f"[{variant}] the address is the installation's connection: the robot is online through nxt-web at {URLS[variant]}, which the code names nowhere",
                      r["online"] is True and URLS[variant] != "http://127.0.0.1:8000", r["online"])

                # --- D5: an idle, online NXT is fit; the facts line reads its sensors --------------------------------------------------
                boot(page, BASE + "/#robot/nxt-1", "!!document.querySelector('#verdict[data-status]') && !!document.querySelector('#rp-facts [data-sensor]')")
                wait("document.querySelector('#readiness-checks [data-check=battery]')?.dataset.status === 'ok'")
                errs = page.locator("#readiness-checks li[data-status=error]").all_inner_texts()
                check(f"[{variant}] online and idle, the NXT has no error (no flag, no alarm), and its battery is ok from the server's rule: 75 %", errs == []
                      and page.locator("#verdict").get_attribute("data-status") != "error" and "75 %" in page.locator("#readiness-checks [data-check=battery]").inner_text(), (page.locator("#verdict").inner_text(), errs))
                sensors = page.eval_on_selector_all("#rp-facts [data-sensor]", "(els) => els.map((e) => [e.dataset.sensor, e.innerText])")
                check(f"[{variant}] the facts line names the declared sensors, the ultrasonic in cm", [x[0] for x in sensors] == SENSORS[variant] and " cm" in sensors[0][1], sensors)
                check(f"[{variant}] the battery is a percent, not a dash", "75%" in page.locator("#rp-facts").inner_text(), page.locator("#rp-facts").inner_text())
                if variant == "real":
                    check("[real] the colour sensor reads a colour name", sensors[1][1].split(" ", 1)[1].strip() not in ("", "-"), sensors)
                if variant == "sim":
                    # the wall: drive at it through Mission Control's API; the brick stops itself at 15 cm
                    def mcall(method, path, body=None):
                        req = urllib.request.Request(BASE + "/api/v1" + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                                     headers={"Content-Type": "application/json"})
                        with urllib.request.urlopen(req, timeout=10) as resp:
                            return json.loads(resp.read())
                    session = mcall("POST", "/robots/nxt-1/lock", {"client": "page-test"})["lock"]["session"]
                    wait("document.getElementById('rp-holder')?.textContent.startsWith('page-test')")
                    check("[sim] the holder line names who holds it", page.locator("#rp-holder").inner_text().startswith("page-test"), page.locator("#rp-holder").inner_text())
                    end, stopped = time.monotonic() + 20, False
                    while time.monotonic() < end and not stopped:
                        mcall("POST", "/robots/nxt-1/drive", {"session": session, "vx": 0.3, "vyaw": 0.0})
                        time.sleep(0.2)
                        stopped = ((mcall("GET", "/robots/nxt-1")["robot"]["status"] or {}).get("flags") or {}).get("obstacle_stop")
                    check("[sim] driving at the wall, the brick stops the tracks: the obstacle flag is in Mission Control's state", stopped)
                    wait("document.querySelector('#verdict')?.dataset.status === 'error'")
                    reasons = page.locator("#readiness-checks li[data-status=error]").all_inner_texts()
                    check("[sim] the facts line says the robot is stopped, not moving", "mode stopped" in page.locator("#rp-facts").inner_text().replace("\n", " "),
                          page.locator("#rp-facts").inner_text())
                    check("[sim] the page says not ready, and the flags check names the obstacle stop", "not ready" in page.locator("#verdict").inner_text().lower()
                          and any("obstacle_stop" in t for t in reasons), reasons)
                    wait("!!document.querySelector('#rp-alarms-body .alarmrows')")
                    alarm = page.locator("#rp-alarms-body").inner_text()
                    check("[sim] the alarm list shows the obstacle stop, minor, with the range", "obstacle_stop" in alarm and "minor" in alarm.lower() and "cm" in alarm, alarm)
                    wait("(() => { const b = document.querySelector('#rp-facts [data-sensor=ultrasonic] b'); return !!b && parseInt(b.textContent) <= 15; })()")
                    check("[sim] the facts line reads the ultrasonic at the wall, 15 cm or less", True, page.locator("#rp-facts [data-sensor=ultrasonic]").inner_text())
                    page.screenshot(path=str(SHOTS / "d5-obstacle-phone-dark.png"), full_page=True)
                    page.click("#stop-robot")
                    wait("document.querySelector('#verdict')?.dataset.status !== 'error'")
                    check("[sim] STOP clears the flag: no longer not ready, and the holder is nobody", "not ready" not in page.locator("#verdict").inner_text().lower()
                          and page.locator("#rp-holder").inner_text() == "nobody", (page.locator("#verdict").inner_text(), page.locator("#rp-holder").inner_text()))

                    # --- N1: the Goal panel names the map. The NXT has no live map, and no navigator answers here, so none says it senses drops ---------------
                    def goal_body(point):
                        page.fill("#g-x", str(point[0]))
                        page.fill("#g-y", str(point[1]))
                        if not page.is_checked("#g-place"):
                            page.check("#g-place")
                            page.fill("#g-px", "0")
                            page.fill("#g-py", "2.3")
                            page.fill("#g-pyaw", "90")
                        with page.expect_request(lambda r: r.url.endswith("/api/v1/goal-runs") and r.method == "POST") as sent:
                            page.click("#g-run")
                        return json.loads(sent.value.post_data), sent.value.response().json()

                    page.evaluate("location.hash = ''")       # back to the home page's Goal panel; not a reload, which would abort the event stream the check below counts
                    wait("!document.getElementById('goal-panel').hidden && !!document.getElementById('robot-nxt-1')")
                    page.click("#robot-nxt-1")
                    wait("window.__mc.S.robot === 'nxt-1' && !!window.__mc.S.mapChoices && window.__mc.S.mapChoices.choices.length > 0")
                    check("[sim] the NXT with no site and no stored map: the scene is its one choice, so the choice is hidden and the reason is on the panel in a line",
                          not page.locator("#g-map-row").is_visible() and page.locator("#g-map-why").is_visible()
                          and "does not sense drops" in page.locator("#g-map-why").inner_text() and "scene" in page.locator("#g-map-why").inner_text(), page.locator("#g-map-why").inner_text())
                    sent_body, reply = goal_body((1.0, 2.3))
                    check("[sim] Run now sends map_mode scene (without it the NXT's goal plans on the free box, which the runner refuses: N1)",
                          sent_body.get("map_mode") == "scene" and "map" not in sent_body and sent_body["start_pose"]["y"] == 2.3, sent_body)
                    wait("!!document.getElementById('run-map')")
                    check("[sim] the run on the page says what it planned on", "simulator's scene" in page.locator("#run-map").inner_text(), page.locator("#run-map").inner_text())
                    check("[sim] and the run's conditions record it", reply["run"]["conditions"].get("map_mode") == "scene", reply)

                    mcall("POST", "/sites", {"name": "Flat", "kind": "apartment"})
                    mcall("PUT", "/robots/nxt-1/site", {"site": "flat"})
                    pair = gridfile.write(tmp / "plan", "plan", "#...#.?..#.?", 4, 3, 0.05, (0.0, 0.0))
                    stored = mcall("POST", "/sites/flat/maps", {"name": "Floor plan", "yaml": pair.read_text(), "pgm": base64.b64encode((pair.parent / "plan.pgm").read_bytes()).decode()})["map"]
                    mcall("PUT", f"/sites/flat/maps/{stored['id']}", {"default": True})
                    page.evaluate("window.__mc.refreshRobot('nxt-1')")
                    wait("(window.__mc.S.robots.find((x) => x.id === 'nxt-1') || {}).site === 'flat'")
                    page.click("#robot-nxt-1")
                    wait("window.__mc.S.robot === 'nxt-1' && !!window.__mc.S.mapChoices && window.__mc.S.mapChoices.choices.length > 1")
                    options = page.eval_on_selector_all("#g-map option", "(els) => els.map((e) => [e.value, e.textContent])")
                    check("[sim] with a stored map the Map choice appears: the scene (preselected, the reason says why) and the site's map, no empty box",
                          page.locator("#g-map-row").is_visible() and [o[0] for o in options] == ["scene", f"prior:{stored['id']}"] and page.input_value("#g-map") == "scene"
                          and "scene" in page.locator("#g-map-why").inner_text() and "default" in options[1][1], (options, page.input_value("#g-map")))
                    page.select_option("#g-map", f"prior:{stored['id']}")
                    sent_body, reply = goal_body((1.0, 2.3))
                    check("[sim] choosing the stored map sends map_mode prior and the map {site, id}", sent_body.get("map_mode") == "prior"
                          and sent_body.get("map") == {"site": "flat", "id": stored["id"]}, sent_body)
                    check("[sim] and the run records the map's id and mode", reply["run"]["conditions"].get("map") == stored["id"]
                          and reply["run"]["conditions"].get("map_mode") == "prior", reply)
            finally:
                ctx.close()
                srv.shutdown()
                srv.server_close()
                mc.close()
        check("each mesh file is fetched and answered 200, none failed, in both variants", len(meshes_ok) >= 2 * n_files and failed == [], (len(meshes_ok), n_files, failed))
        check("no script error and no console error in the whole session", errors == [], errors)
    finally:
        browser.close()
finish("test_nxt_page")
