"""The robot's body on Mission Control's robot page (RFC-0024 step 2, RFC-0023 D4), live, in headless Chromium: the real server, the page
driven by what the robot does. A stand-in registration folder with a two-joint description and tiny generated meshes (no duck meshes
needed), the fake robot reporting joint angles in its state. The body mounts in the Body section from the description Mission Control
serves, is posed from the robot's live joints, and each joint is coloured by its worst live alarm naming it (joint_overload,
joint_tracking, motor_hot: major and critical the error colour, minor the warn colour, else its own colour). Also what Mission Control
serves for it: the description, the meshes, the shared library (/lib/), and that the overview does not load three.js.

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
from collections import defaultdict
import json
import math
import os
import shutil
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import DUCK_REGISTRATION, FAKE_FILE, check, finish, installation_file
from pageboot import boot

from observatory import kinematics
from observatory.shots import launch
from mission_control import alarms as alarms_mod, description
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="mc-body-page-"))
atexit.register(shutil.rmtree, tmp, True)
SHOTS = Path(os.environ.get("MC_SHOTS", Path.home() / ".cache" / "robotics-lab-tests"))
SHOTS.mkdir(parents=True, exist_ok=True)


def box_stl(sx, sy, sz) -> bytes:
    v = [(x, y, z) for x in (-sx / 2, sx / 2) for y in (-sy / 2, sy / 2) for z in (0.0, sz)]
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    out = bytearray(80) + struct.pack("<I", len(faces))
    for f in faces:
        out += struct.pack("<3f", 0, 0, 0) + b"".join(struct.pack("<3f", *v[i]) for i in f) + struct.pack("<H", 0)
    return bytes(out)


URDF = """<robot name="standin">
  <link name="trunk"><visual><geometry><mesh filename="meshes/trunk.stl"/></geometry><material name="a"><color rgba="0.6 0.6 0.65 1"/></material></visual></link>
  <link name="thigh"><visual><geometry><mesh filename="meshes/thigh.stl"/></geometry><material name="b"><color rgba="0.9 0.6 0.2 1"/></material></visual></link>
  <link name="shin"><visual><geometry><mesh filename="meshes/shin.stl"/></geometry><material name="c"><color rgba="0.2 0.6 0.9 1"/></material></visual></link>
  <joint name="left_hip_pitch" type="revolute"><parent link="trunk"/><child link="thigh"/>
    <origin xyz="0 0 0.1" rpy="0 0 0"/><axis xyz="0 1 0"/><limit lower="-1.5" upper="1.5"/></joint>
  <joint name="left_knee" type="revolute"><parent link="thigh"/><child link="shin"/>
    <origin xyz="0 0 0.15" rpy="0 0 0"/><axis xyz="0 1 0"/><limit lower="-1.5" upper="1.5"/></joint>
</robot>"""
reg = tmp / "duck-folder"
(reg / "meshes").mkdir(parents=True)
shutil.copy(DUCK_REGISTRATION, reg / "registration.json")
shutil.copy(DUCK_REGISTRATION.parent / "profile.json", reg / "profile.json")
(reg / "robot.urdf").write_text(URDF)
(reg / "robot.json").write_text('{"label": "Stand-in", "stand_z": 0.05, "display_meshes": "meshes_light"}')
(reg / "meshes_light").mkdir()
for name, dims in (("trunk", (0.12, 0.12, 0.1)), ("thigh", (0.03, 0.03, 0.15)), ("shin", (0.03, 0.03, 0.12))):
    (reg / "meshes" / f"{name}.stl").write_bytes(box_stl(*dims))
(reg / "meshes_light" / "trunk.stl").write_bytes(b"light".ljust(80, b" ") + box_stl(0.12, 0.12, 0.1)[80:])      # the display set's trunk: the same box, other bytes
(reg / "secret.txt").write_text("not a mesh")
(tmp / "outside.stl").write_bytes(box_stl(0.1, 0.1, 0.1))       # an .stl beside the robot's folder, not in it

os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", {"duck": {"variant": "sim", "registration": str(reg / "registration.json")}}))
mc = MissionControl([RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}}), RobotConfig(FAKE_FILE)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
duck = mc.robots["duck-1"].adapter.robot


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


# --- what Mission Control serves for the body -------------------------------------------------------------------------
st, hd, raw = get("/api/v1/robots/duck-1/description")
desc = json.loads(raw).get("description") if st == 200 else None
check("must fail: GET /robots/{id}/description: the robot's links and joints from its description, root first", st == 200 and desc is not None
      and desc["root"] == "trunk" and [j["name"] for j in desc["joints"]] == ["left_hip_pitch", "left_knee"] and [l["name"] for l in desc["links"]] == ["trunk", "thigh", "shin"], st)
check("must fail: each visual has a URL under the API, and none is missing", desc is not None and desc["meshes_missing"] == []
      and all(v["url"].startswith("robots/duck-1/meshes/") for l in desc["links"] for v in l["visuals"]), desc and desc["links"][0])
mesh_url = desc["links"][0]["visuals"][0]["url"] if desc else "robots/duck-1/meshes/trunk.stl"
st, hd, raw = get("/api/v1/" + mesh_url)
check("must fail: a mesh is served as a binary STL, as the Observatory serves it: the display set's file when robot.json names one", st == 200 and hd["Content-Type"] == "model/stl"
      and raw == (reg / "meshes_light" / "trunk.stl").read_bytes(), (st, hd.get("Content-Type")))
st, hd, raw = get("/api/v1/" + mesh_url + "?detail=full")
check("must fail: and the full file with ?detail=full; a mesh the display set lacks (thigh) is the full one", st == 200 and raw == (reg / "meshes" / "trunk.stl").read_bytes()
      and get("/api/v1/robots/duck-1/meshes/meshes%2Fthigh.stl")[2] == (reg / "meshes" / "thigh.stl").read_bytes(), st)
check("a mesh outside the description's folder, or not an .stl, is a 404", get("/api/v1/robots/duck-1/meshes/..%2Fsecret.txt")[0] == 404 and get("/api/v1/robots/duck-1/meshes/..%2F..%2Fprofile.json")[0] == 404
      and get("/api/v1/robots/duck-1/meshes/..%2Foutside.stl")[0] == 404 and get("/api/v1/robots/duck-1/meshes/nope.stl")[0] == 404 and get("/api/v1/robots/duck-1/meshes/%2Fetc%2Fpasswd")[0] == 404)
st, hd, raw = get("/api/v1/robots/fake-1/description")
check("must fail: a robot whose file holds the robot itself has no description: `description` is null, not an error", st == 200 and json.loads(raw) == {"ok": True, "description": None}, raw[:100])
check("an unknown robot is a 404, and a mesh of a robot with no description is too", get("/api/v1/robots/nope/description")[0] == 404 and get("/api/v1/robots/nope/meshes/x.stl")[0] == 404
      and get("/api/v1/robots/fake-1/meshes/trunk.stl")[0] == 404)
st, hd, raw = get("/lib/tokens.css")
check("must fail: the shared tokens are served at /lib/tokens.css", st == 200 and hd["Content-Type"].startswith("text/css") and b"--surface-0" in raw, st)
st, hd, raw = get("/lib/vendor/three.module.js")
check("must fail: the one three.js is served at /lib/vendor/three.module.js as JavaScript", st == 200 and "javascript" in hd["Content-Type"], (st, hd.get("Content-Type")))
check("must fail: the body component is served at /lib/body/body.js", get("/lib/body/body.js")[0] == 200 and get("/lib/body/robot.js")[0] == 200)
check("/lib/ does not read outside the library (a file that is there, a folder or two up)", get("/lib/../../apps/mission-control/src/mission_control/web/app.js")[0] == 404
      and get("/lib/%2e%2e/%2e%2e/apps/mission-control/src/mission_control/web/app.js")[0] == 404 and get("/web/app.js")[0] == 200 and get("/lib/")[0] == 404 and get("/lib/nope.js")[0] == 404)
duck.joints = {"left_hip_pitch": 0.5, "left_knee": -0.3}
for _ in range(100):
    st, hd, raw = get("/api/v1/robots/duck-1")
    joints = json.loads(raw)["robot"]["status"].get("joints") if st == 200 else None
    if joints:
        break
    time.sleep(0.1)
check("must fail: the robot's status carries its joint angles by name when it reports them", joints == {"left_hip_pitch": 0.5, "left_knee": -0.3}, joints)
check("and a robot that reports none has no joints key", "joints" not in json.loads(get("/api/v1/robots/fake-1")[2])["robot"]["status"])

# the reader is Mission Control's own (apps do not import each other): it must give what the Observatory's gives, on the real duck and the stand-in
REPO = Path(__file__).resolve().parents[3]
for folder_, label in ((REPO / "robots" / "duck", "the real duck"), (reg, "the stand-in")):
    ours = description.describe_folder(folder_, "x")
    theirs = kinematics.describe(kinematics.load(folder_ / "robot.urdf"))
    strip = lambda d: {**d, "links": [{**l, "visuals": [{k: v for k, v in vis.items() if k not in ("url",)} for vis in l["visuals"]]} for l in d["links"]]}  # noqa: E731
    same = (ours["root"], ours["joints"], strip(ours)["links"]) == (theirs["root"], theirs["joints"], theirs["links"])
    check(f"the description of {label} is the Observatory's, link for link and joint for joint", same,
          [k for k in ("root", "joints", "links") if ours[k] != theirs[k] and k != "links"])

errors, requests = [], []

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type in ("error", "warning") and "GL Driver Message" not in m.text and "Failed to load resource" not in m.text else None)
    page.on("response", lambda r: errors.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
    page.on("request", lambda r: requests.append(r.url))
    css_hex = lambda name: page.evaluate("""(n) => { const e = document.createElement('i'); e.style.color = `var(--${n})`; document.body.append(e);
        const c = getComputedStyle(e).color; e.remove(); return '#' + c.match(/\\d+/g).slice(0, 3).map((x) => (+x).toString(16).padStart(2, '0')).join(''); }""", name)

    def wait(js, timeout=8000, arg=None):
        try:
            page.wait_for_function(js, arg=arg, timeout=timeout)
        except Exception:
            check(f"waited for {js[:90]}", False, "timed out")

    body = lambda: page.evaluate("window.__mc.body ? window.__mc.body?.state() : {}") or {}
    quat = lambda b, n: ((b.get("links") or {}).get(n) or {}).get("quat") or [9, 9, 9, 9]
    J = lambda b: defaultdict(dict, (b or {}).get("joints") or {})
    try:
        boot(page, BASE + "/", "window.__mc && window.__mc.ready")
        check("must fail: the overview loads no three.js (the phone page stays light)", not any("/lib/vendor/" in u for u in requests), [u for u in requests if "/lib/" in u])
        boot(page, BASE + "/#robot/duck-1", "!document.getElementById('robot-page').hidden && document.querySelectorAll('#rp-joints-body tr[data-joint]').length === 2")
        page.wait_for_timeout(500)
        check("must fail: the robot page's Overview loads no three.js either: its Body card reads the joints from the shared rule only", not any("/lib/vendor/" in u or "bodyview" in u for u in requests)
              and "All 2 joints ok" in page.locator("#rp-body-sum").inner_text() and page.locator("#rp-body canvas").count() == 0, page.locator("#rp-body-sum").inner_text())
        boot(page, BASE + "/#robot/duck-1/body", "!document.getElementById('robot-page').hidden && !!window.__mc.body", timeout=20000)
        wait("window.__mc.body?.state()?.drawn === 3", 20000)
        check("must fail: the body mounts in the Body section: a canvas inside it, three parts drawn", page.locator("#rp-body canvas").count() == 1
              and page.evaluate("(document.querySelector('#rp-body canvas')?.getBoundingClientRect().height || 0) > 150") and body().get("drawn") == 3, body())
        check("it loaded three.js from the shared library only", any("/lib/vendor/three.module.js" in u for u in requests) and not any("/web/three" in u or "cdn" in u.lower() for u in requests))
        check("no sideways scrolling on the robot page with the body in it", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))

        wait("window.__mc.body?.state()?.pose && Math.abs(window.__mc.body?.state()?.pose.left_hip_pitch - 0.5) < 1e-4")
        b0 = body()
        check("must fail: posed from the robot's live joints: the thigh turned the hip's 0.5 rad about y, the shin 0.5 - 0.3 below it",
              abs(quat(b0, "thigh")[2] - math.sin(0.25)) < 1e-4 and abs(quat(b0, "shin")[2] - math.sin(0.1)) < 1e-4, b0.get("links"))
        duck.joints = {"left_hip_pitch": -0.4, "left_knee": 0.2}
        wait("Math.abs(window.__mc.body?.state()?.links?.thigh?.quat?.[2] - Math.sin(-0.2)) < 1e-4", 8000)
        check("must fail: and it follows the next state", abs(quat(body(), "thigh")[2] - math.sin(-0.2)) < 1e-4, body().get("links"))

        # --- the body is drawn when a pixel can differ, not once per state event (docs/wip/RENDER-PERF.md): counted in GL draw calls and state events, never in seconds ---
        page.evaluate("""() => {
          window.__draws = 0; window.__n = 0;
          for (const C of [WebGLRenderingContext, WebGL2RenderingContext]) for (const f of ['drawArrays', 'drawElements']) {
            const o = C.prototype[f]; C.prototype[f] = function (...a) { window.__draws++; return o.apply(this, a); };
          }
          new EventSource('api/v1/events').addEventListener('state', (e) => { if (JSON.parse(e.data).robot === 'duck-1') window.__n++; });
        }""")
        page.wait_for_function("window.__n >= 1")
        frames_of = lambda: page.evaluate("window.__draws")
        settle = lambda: page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))")

        def events(k):
            n0 = page.evaluate("window.__n")
            page.wait_for_function("(n) => window.__n >= n", arg=n0 + k, timeout=30000)
            settle()

        settle(); events(3)
        d0 = frames_of()
        events(8)
        check("must fail: eight state events with nothing changed draw nothing: the robot's state arrives, the picture is the same, no GL draw call is made",
              frames_of() == d0, frames_of() - d0)
        base_pose = dict(duck.joints)
        duck.joints = {**base_pose, "left_knee": round(base_pose["left_knee"] + 5e-5, 6)}
        events(4)
        check("a joint that moves by 5e-5 rad (a hundredth of a pixel) draws nothing", frames_of() == d0, frames_of() - d0)
        duck.joints = {**base_pose, "left_knee": round(base_pose["left_knee"] + 0.05, 6)}
        page.wait_for_function("(v) => Math.abs(window.__mc.body.state().pose.left_knee - v) < 1e-4", arg=base_pose["left_knee"] + 0.05)
        events(2)
        d1, f1 = frames_of(), body()["frames"]
        check("must fail: a joint that moves by 0.05 rad is drawn", d1 > d0, (d0, d1))
        events(6)
        check("and then the picture rests again: six more events at the new pose draw nothing, and the body's own frame counter stands still with the GL calls", frames_of() == d1 and body()["frames"] == f1,
              (frames_of() - d1, body()["frames"] - f1))
        page.hover("#rp-strip .tile[data-part=left_knee]")
        page.wait_for_function("window.__mc.body.state().style === 'ghost'")
        events(2)
        d2 = frames_of()
        check("hovering a part (the body goes ghost) is drawn", d2 > d1, (d1, d2))
        page.mouse.move(5, 5)
        page.wait_for_function("window.__mc.body.state().style === 'solid'")
        events(2)
        d3 = frames_of()
        check("and leaving it is drawn", d3 > d2, (d2, d3))
        page.evaluate("window.__mc.body.select('left_hip_pitch')")
        events(4)
        check("must fail: pinning another part changes the sheet, the tile and the label but not the body: no GL draw call",
              frames_of() == d3 and body()["selected"] == "left_hip_pitch", (frames_of() - d3, body()["selected"]))
        page.set_viewport_size({"width": 420, "height": 800})
        events(2)
        d4 = frames_of()
        check("a resize of the window is drawn", d4 > d3, (d3, d4))
        page.set_viewport_size({"width": 390, "height": 800})
        events(2)
        duck.joints = base_pose
        wait("Math.abs(window.__mc.body?.state()?.pose?.left_knee - 0.2) < 1e-4")
        events(2)

        own = {k: J(b0)[k].get("color") for k in ("left_hip_pitch", "left_knee")}
        err, warn = css_hex("status-error"), css_hex("status-warn")
        check("must fail: with no alarm every joint is ok and keeps its own colour", all(J(b0).get(k, {}).get("state") == "ok" for k in own) and len({err, warn, *own.values()}) == 4, (own, err, warn))

        def anomaly(robot, sev, name, joint, n=1):
            mc.bus.emit("anomaly", robot=robot, goal_run=1, watch=None, anomaly={"n": n, "t": 1.0, "anomaly": name, "source": "robot", "module": "body", "severity": sev,
                        "detector": "d", "summary": f"{name} for the test", "values": {"joint": joint}})

        anomaly("duck-1", "minor", "joint_tracking", "left_hip_pitch")
        wait("window.__mc.body?.state()?.joints?.left_hip_pitch?.state === 'warn'")
        b = body()
        check("must fail: a minor joint_tracking naming the hip turns it the warn colour; the knee is still ok",
              J(b)["left_hip_pitch"] == {"state": "warn", "color": warn} and J(b)["left_knee"] == {"state": "ok", "color": own["left_knee"]}, J(b))
        anomaly("duck-1", "major", "joint_overload", "left_knee", 2)
        wait("window.__mc.body?.state()?.joints?.left_knee?.state === 'error'")
        b = body()
        check("must fail: a major joint_overload naming the knee turns it the error colour; the hip keeps its warn",
              J(b)["left_knee"] == {"state": "error", "color": err} and J(b)["left_hip_pitch"].get("state") == "warn", J(b))
        listed = page.locator("#rp-body-joints li").all_inner_texts()
        check("must fail: never colour alone: the joints that are not ok are listed with their state and what said so",
              any("left_knee" in t and "error" in t and "joint_overload" in t for t in listed) and any("left_hip_pitch" in t and "warn" in t for t in listed), listed)
        page.screenshot(path=str(SHOTS / "mc-body-phone-dark.png"), full_page=True)
        page.locator("#rp-body").screenshot(path=str(SHOTS / "mc-body-section-phone-dark.png"))

        anomaly("fake-1", "critical", "joint_overload", "left_hip_pitch", 3)
        anomaly("duck-1", "critical", "pose_jump", None, 4)
        anomaly("duck-1", "info", "joint_overload", "left_hip_pitch", 5)
        page.wait_for_timeout(300)
        wait("window.__mc.S.alarms.length === 5")
        b = body()
        check("must fail: another robot's alarm, one that names no joint and an info one colour nothing", J(b)["left_hip_pitch"].get("state") == "warn" and J(b)["left_knee"].get("state") == "error", J(b))
        page.evaluate("() => { for (const x of window.__mc.S.alarms) x.at -= 61; window.__mc.renderRobotPage(); }")
        wait("window.__mc.body?.state()?.joints?.left_knee?.state === 'ok'")
        b = body()
        check("must fail: an alarm older than a minute no longer colours the joint (its own colour is back)",
              all(J(b)[k] == {"state": "ok", "color": own[k]} for k in own) and page.locator("#rp-body-joints li").count() == 0, J(b))

        # the same joint named by a fresh alarm, then the light theme and the desktop width
        anomaly("duck-1", "major", "motor_hot", "left_knee", 6)
        wait("window.__mc.body?.state()?.joints?.left_knee?.state === 'error'")
        page.emulate_media(color_scheme="light")
        wait("(arg) => window.__mc.body?.state()?.joints?.left_knee?.color === arg", 8000, css_hex("status-error"))
        check("must fail: in the light theme the error colour is the light token", css_hex("status-error") != err and J(body())["left_knee"].get("color") == css_hex("status-error"), (css_hex("status-error"), err))
        page.screenshot(path=str(SHOTS / "mc-body-phone-light.png"), full_page=True)
        page.emulate_media(color_scheme="dark")
        page.set_viewport_size({"width": 1500, "height": 900})
        wait("(arg) => window.__mc.body?.state()?.joints?.left_knee?.color === arg", 8000, css_hex("status-error"))
        page.wait_for_timeout(300)
        box = page.evaluate("(() => { const r = document.querySelector('#rp-body canvas')?.getBoundingClientRect(); return r ? [r.width, r.height] : [0, 0]; })()")
        check("desktop: the canvas fills its section and the page does not scroll sideways", box[0] > 300 and box[1] > 200 and page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), box)
        page.locator("#rp-body").screenshot(path=str(SHOTS / "mc-body-section-desktop-dark.png"))
        page.screenshot(path=str(SHOTS / "mc-body-desktop-dark.png"), full_page=True)

        # a robot with no description says so and loads nothing more
        page.set_viewport_size({"width": 390, "height": 800})
        page.evaluate("location.hash = '#robot/fake-1/body'")
        wait("document.getElementById('rp-title').textContent.includes('Fake robot')")
        wait("document.getElementById('rp-body').textContent.toLowerCase().includes('no 3d model')")
        check("must fail: a robot with no description: the Body section says there is no model, and has no canvas", page.locator("#rp-body canvas").count() == 0
              and "no 3d model" in page.locator("#rp-body").inner_text().lower(), page.locator("#rp-body").inner_text())
        page.evaluate("location.hash = '#robot/duck-1/body'")
        wait("window.__mc.body?.state()?.drawn === 3")
        check("and back on the duck the body is drawn again, once", page.locator("#rp-body canvas").count() == 1)

        # --- U22: the body view keeps working in whatever the layout does to the joints card beside it --------------------------------------
        page.set_viewport_size({"width": 1500, "height": 900})
        wait("window.__mc.body?.state()?.drawn === 3")
        page.click("#rp-layout")
        page.uncheck("#lay-show-joints")
        page.wait_for_timeout(300)
        solo = page.evaluate("(() => { const r = document.querySelector('#rp-body canvas')?.getBoundingClientRect(); return r ? [r.width, r.height] : [0, 0]; })()")
        check("must fail: with the joints card hidden the body view takes the whole row and still draws its three links", solo[0] > 900 and solo[1] > 200
              and page.evaluate("window.__mc.body.state().drawn") == 3 and page.locator("#rp-body canvas").count() == 1, solo)
        page.check("#lay-show-joints")
        page.evaluate("() => { const r = document.getElementById('lay-w-joints'); r.value = 560; r.dispatchEvent(new Event('input', {bubbles: true})); r.dispatchEvent(new Event('change', {bubbles: true})); }")
        page.wait_for_timeout(300)
        wide = page.evaluate("(() => { const r = document.querySelector('#rp-body canvas')?.getBoundingClientRect(); return r ? [r.width, r.height] : [0, 0]; })()")
        check("must fail: a joints column of 560 px narrows the body view, which redraws at its new size and keeps its toolbar", 300 < wide[0] < solo[0] and wide[1] > 200
              and page.locator("#rp-body-view .bodytools button").count() == 7, [wide, solo])
        page.click("#lay-reset")
        page.click("#lay-close")
        page.wait_for_timeout(200)
        check("and a reset puts the joints card and the 440 px column back", page.evaluate("!document.querySelector('[data-panel=joints]').hidden && getComputedStyle(document.querySelector('.bodygrid')).gridTemplateColumns.split(' ').length === 2"))

        # --- U21: the shared stage, the camera presets, Fit robot and x-ray -------------------------------------------------
        cam = lambda: page.evaluate("window.__mc.body.state().camera")
        settled = lambda: wait("window.__mc.body.state().camera.moving === false")
        unit = lambda c: (lambda off: [x / (math.hypot(*off) or 1) for x in off])([a - b for a, b in zip(c["position"], c["target"])])
        close = lambda a, b, tol=2e-3: all(abs(x - y) < tol for x, y in zip(a, b))
        page.set_viewport_size({"width": 1200, "height": 800})
        wait("window.__mc.body?.state()?.drawn === 3")
        stg = body().get("stage") or {}
        check("must fail: the body stands on the shared stage: floor in the scene, grid, contact shadow with some opacity", stg.get("floor") is True and stg.get("grid") is True
              and stg.get("shadow") is True and (stg.get("shadowOpacity") or 0) > 0, stg)
        check("must fail: theme lights (hemisphere and sun), NeutralToneMapping, and the camera draws the stage layer", sorted(stg.get("lights") or []) == ["DirectionalLight", "HemisphereLight"]
              and stg.get("neutral") is True and stg.get("cameraSeesStage") is True, stg)
        check("must fail: the stage's colours are the page's --scene tokens", bool((stg.get("tokens") or {}).get("floor")) and stg["tokens"]["floor"] == page.evaluate(
            "getComputedStyle(document.documentElement).getPropertyValue('--scene-floor').trim()"), stg.get("tokens"))
        check("must fail: the toolbar offers Front ¾, Top, Front, Side, Fit robot, X-ray and Labels", page.locator("#rp-body-view .bodytools button").all_inner_texts()
              == ["Front ¾", "Top", "Front", "Side", "Fit robot", "X-ray", "Labels"], page.locator("#rp-body-view .bodytools button").all_inner_texts())
        f3q = [7.5, -5.5, 5]
        f3q = [x / math.hypot(*f3q) for x in f3q]
        first = cam()
        check("must fail: the view opens on the robot's front (it faces +x): the camera on its +x side, a little to its right and above, Front ¾ pressed (D5)",
              close(unit(first), f3q) and unit(first)[0] > 0.6 and first["preset"] == "front3q"
              and page.locator("#rp-body-view [data-preset=front3q]").get_attribute("aria-pressed") == "true", first)
        for name, axis in (("top", [0, 0, 1]), ("front", [1, 0, 0]), ("side", [0, -1, 0]), ("front3q", f3q)):
            page.click(f"#rp-body-view [data-preset={name}]")
            settled()
            c = cam()
            check(f"must fail: the {name} preset puts the camera on its axis, z up, the robot in view", close(unit(c), axis) and close(c["up"], [0, 0, 1], 1e-3) and c["preset"] == name
                  and c["ndc"]["inside"] is True and page.locator(f"#rp-body-view [data-preset={name}]").get_attribute("aria-pressed") == "true", c)
        page.mouse.move(600, 450)
        for _ in range(6):
            page.mouse.wheel(0, -600)
        page.wait_for_timeout(200)
        zoomed = cam()
        check("must fail: zoomed in until the robot spills out of the view, the preset is let go", zoomed["ndc"]["inside"] is False and zoomed["preset"] is None, zoomed)
        page.click("#rp-body-view [data-act=fit]")
        settled()
        fit = cam()
        check("must fail: Fit robot frames the whole robot: every corner of its box in view, and it fills the pane", fit["ndc"]["inside"] is True and fit["ndc"]["height"] > 0.3, fit)

        check("must fail: x-ray is off at first, solid", body()["xray"] is False and body()["style"] == "solid")
        page.click("#rp-body-view [data-act=xray]")
        check("must fail: the x-ray toggle makes the body see-through, and says it is on", body()["xray"] is True and body()["style"] == "xray"
              and page.locator("#rp-body-view [data-act=xray]").get_attribute("aria-pressed") == "true", body().get("style"))
        page.click("#rp-body-view [data-act=xray]")
        check("must fail: a second press makes it solid again", body()["xray"] is False and body()["style"] == "solid")

        # --- D7: the part sheet, the strip of tiles and the glance (what a part is, from the description and the robot's own state) ------------------
        page.evaluate("() => { for (const x of window.__mc.S.alarms) x.at -= 61; window.__mc.renderRobotPage(); }")
        duck.joint_extra = {"joint_targets": {"left_hip_pitch": 0.45, "left_knee": -0.2}, "joint_velocities": {"left_hip_pitch": -0.32, "left_knee": 0.05}, "joint_currents_ma": {"left_hip_pitch": 12.5}}
        duck.joints = {"left_hip_pitch": 0.5, "left_knee": -0.3}
        wait("document.querySelectorAll('#rp-strip .tile').length === 2 && document.querySelector('#rp-partsheet .ps-angle')?.textContent === '+0.500'")
        st_ = body()
        sheet_ = lambda: page.locator("#rp-partsheet").inner_text()
        tone_ = lambda part: page.evaluate("(p) => document.querySelector(`#rp-strip .tile[data-part=${p}] .dot`).dataset.tone", part)
        dot_ = lambda part: page.evaluate("(p) => getComputedStyle(document.querySelector(`#rp-strip .tile[data-part=${p}] .dot`)).backgroundColor", part)
        rgb = lambda name: page.evaluate("(n) => { const e = document.createElement('i'); e.style.color = `var(--${n})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }", name)
        check("must fail: the strip has a tile for each moving joint, in the order of the chain, with its angle and, where the robot sends them, target and current",
              st_["parts"] == ["left_hip_pitch", "left_knee"] and page.locator("#rp-strip .tile").count() == 2
              and "+0.50 rad" in page.locator("#rp-strip .tile[data-part=left_hip_pitch]").inner_text() and "tgt +0.45" in page.locator("#rp-strip .tile[data-part=left_hip_pitch]").inner_text()
              and "12.5 sim force" in page.locator("#rp-strip .tile[data-part=left_hip_pitch]").inner_text(), page.locator("#rp-strip").inner_text())
        check("must fail: the simulated robot's current is the actuator force, not a servo's mA: the card says LIVE, sim stand-in (actuator force) and the tile and label never say mA",
              "sim stand-in (actuator force)" in page.locator("#rp-partsheet .ps-card", has_text="Current").inner_text() and "mA" not in page.locator("#rp-strip").inner_text()
              and "mA" not in page.locator("#rp-body-view .bl-cards").inner_text(), page.locator("#rp-partsheet .ps-card", has_text="Current").inner_text())
        page.locator("#rp-strip .tile[data-part=left_hip_pitch]").hover()
        page.wait_for_timeout(200)
        duck.status_extra = {"battery_v": 7.4, "motor_temp": {"hottest": "left_knee", "max_c": 41.0, "mean_c": 35.5}}
        wait("/hottest motor/.test(document.getElementById('rp-glance').textContent)")
        check("must fail: the glance names the hottest motor and says it is a whole-body value, and gives the battery in volts and percent",
              "hottest motor 41 \u00b0C (left_knee, whole-body value only)" in page.locator("#rp-glance").inner_text() and "7.4 V" in page.locator("#rp-glance").inner_text(), page.locator("#rp-glance").inner_text())
        check("must fail: the view has a legend: the three traffic lights and the pinned part's line",
              all(w in page.locator("#rp-body-view .bl-legend").inner_text() for w in ("OK", "CHECK / NO DATA", "FAULT", "SELECTED AND ITS LINK")), page.locator("#rp-body-view .bl-legend").inner_text())
        box_ = page.evaluate("(() => { const v = document.getElementById('rp-body-view').getBoundingClientRect(), t = document.querySelector('#rp-body-view .bodytools').getBoundingClientRect(), l = document.querySelector('#rp-body-view .bl-legend').getBoundingClientRect(); return [v.top + v.height / 2, t.top, l.top, t.left, l.right, l.bottom]; })()")
        check("must fail: the toolbar is at the bottom of the view with the legend, as the mockup has it (the legend left, the toolbar right, or one above the other when the view is narrow: never over each other)", box_[1] > box_[0] and box_[2] > box_[0] and (box_[3] >= box_[4] - 1 or box_[5] <= box_[1] + 1), box_)
        check("must fail: no tile clips its second line: the unit shows in full", page.evaluate("[...document.querySelectorAll('#rp-strip .tile-sub')].every((e) => e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1)"),
              page.eval_on_selector_all("#rp-strip .tile-sub", "(els) => els.map((e) => [e.textContent, e.scrollWidth, e.clientWidth, e.scrollHeight, e.clientHeight])"))
        check("must fail: the hover card says the same for its current row", "sim force" in page.locator("#rp-body-view .bl-tip").inner_text() and "mA" not in page.locator("#rp-body-view .bl-tip").inner_text(),
              page.locator("#rp-body-view .bl-tip").inner_text())
        check("must fail: while a part is hovered the body is ghosted (see-through, dimmed)", body()["style"] == "ghost", body().get("style"))
        page.mouse.move(5, 5)
        wait("window.__mc.body.state().style === 'solid'")
        check("must fail: and solid again when the pointer leaves it", body()["style"] == "solid", body().get("style"))
        check("must fail: the first part with an angle is pinned at first: the sheet names it, its link and joint, and says it is a revolute joint",
              st_["selected"] == "left_hip_pitch" and "Left hip pitch" in sheet_() and "link thigh" in sheet_() and "joint left_hip_pitch" in sheet_() and "revolute" in sheet_(), sheet_()[:300])
        check("must fail: the sheet shows the angle in rad and degrees, the target and the error from the robot's state",
              "+0.500" in sheet_() and "+28.6\u00b0" in sheet_() and "target +0.450" in sheet_() and "error \u22120.050" in sheet_(), sheet_()[:400])
        check("must fail: the sheet shows the URDF limits (-1.5 and 1.5 rad as degrees) with the angle and the target marked on the bar, and says where they come from",
              "\u221286\u00b0" in sheet_() and "+86\u00b0" in sheet_() and "limits from robot.urdf" in sheet_() and page.locator("#rp-partsheet .ps-amark").count() == 1 and page.locator("#rp-partsheet .ps-tmark").count() == 1, sheet_())
        check("must fail: velocity and current are LIVE where the robot sends them, and the temperature, which no robot sends, says NOT YET",
              "\u22120.32" in sheet_() and "12.5" in sheet_() and page.locator("#rp-partsheet .ps-card", has_text="Temperature").locator(".ps-src").get_attribute("data-src") == "none"
              and page.locator("#rp-partsheet .ps-card", has_text="Velocity").locator(".ps-src").get_attribute("data-src") == "live", sheet_())
        check("must fail: a part that sends every field has no NOT SENT YET box for the temperature alone (its Temperature card says it) and the sheet gives chain, hardware, meshes and the alarms of the last 60 s",
              "NOT SENT YET" not in sheet_() and "Temperature" in sheet_() and "NOT YET" in sheet_() and "trunk \u2192 thigh \u2192 shin" in sheet_() and "Chain" in sheet_() and "Hardware" in sheet_() and "thigh" in sheet_()
              and "Meshes" in sheet_() and "Alarms, 60 s" in sheet_() and "none (watching joint_overload" in sheet_(), sheet_())
        check("must fail: a part the robot sends no current for says so in its not-sent-yet list, and the sheet shows its own angle",
              (page.locator("#rp-strip .tile[data-part=left_knee]").click() or True) and "Left knee" in sheet_() and "current of left_knee" in sheet_() and "\u22120.300" in sheet_(), sheet_()[:400])
        check("must fail: clicking a tile pins that part: the sheet names it, the tile is pressed (only it), the model lights its link",
              body()["selected"] == "left_knee" and body()["lit"] == "shin" and page.locator("#rp-strip .tile[aria-pressed=true]").count() == 1
              and page.locator("#rp-strip .tile[data-part=left_knee]").get_attribute("aria-pressed") == "true", body())
        sel_, pal_ = rgb("status-alert"), lambda part: page.evaluate("(p) => getComputedStyle(document.querySelector(`#rp-strip .tile[data-part=${p}]`)).borderTopColor", part)
        check("must fail: orange (the alert token) marks only the selected tile", pal_("left_knee") == sel_ and pal_("left_hip_pitch") != sel_, (pal_("left_knee"), pal_("left_hip_pitch"), sel_))
        # the trace: the last 20 s of the angle and the target, kept in the page from the state stream
        page.locator("#rp-strip .tile[data-part=left_hip_pitch]").click()
        for k in range(6):
            duck.joints = {"left_hip_pitch": round(0.1 * (k + 1), 2), "left_knee": round(-0.1 * (k + 1), 2)}
            duck.joint_extra = {"joint_targets": {"left_hip_pitch": round(0.1 * (k + 1) + 0.05, 2), "left_knee": -0.2}}
            page.wait_for_timeout(700)
        wait("(document.querySelector('#rp-partsheet .tr-a')?.getAttribute('points') || '').split(' ').length >= 5")
        pts = lambda cls: [tuple(map(float, q.split(","))) for q in (page.locator(f"#rp-partsheet .{cls}").first.get_attribute("points") or "").split(" ") if q]
        ta, tg = pts("tr-a"), pts("tr-g")
        check("must fail: the sheet has a trace of the angle over the last 20 s: a polyline of the samples the page kept, oldest on the left, ending at now (the right edge)",
              len(ta) >= 5 and all(a[0] < b[0] for a, b in zip(ta, ta[1:])) and ta[-1][0] > 340 and "Last 20 s" in page.locator("#rp-partsheet .ps-trace").inner_text(), ta)
        check("must fail: the angle rose from 0.1 to 0.6 rad over the last samples, so the line climbs: its last point is the highest on the chart (smallest y) and well above the sample five before it",
              ta[-1][1] == min(y for _, y in ta) and ta[-1][1] < ta[-6][1] - 10, (ta[-6], ta[-1]))
        check("must fail: where the robot sends a target the trace has a second, dashed line for it, and the legend names it", len(tg) >= 5 and page.locator("#rp-partsheet .tr-lg").count() == 1
              and abs(tg[-1][1] - ta[-1][1]) > 0, (len(tg), ta[-1], tg[-1]))
        page.locator("#rp-strip .tile[data-part=left_knee]").click()
        wait("document.querySelector('#rp-partsheet .ps-name')?.textContent === 'Left knee'")
        tk = pts("tr-a")
        check("must fail: the trace follows the pinned part: the knee, which went from -0.1 to -0.6 rad, falls", len(tk) >= 5 and tk[-1][1] > tk[0][1] + 20, (tk[0], tk[-1]))
        duck.joint_extra = {}
        wait("/target not sent yet/.test(document.querySelector('#rp-partsheet .ps-big')?.textContent || '')")
        page.wait_for_timeout(2000)
        ta, tg = pts("tr-a"), pts("tr-g")
        check("must fail: when the robot stops sending a target the sheet says so, and the dashed line stops where the robot did (a second or more before the angle line's end), not carried on",
              "target not sent yet" in page.locator("#rp-partsheet .ps-big").inner_text() and len(tg) >= 5 and tg[-1][0] < ta[-1][0] - 20, (tg[-1], ta[-1]))
        duck.joint_extra = {"joint_targets": {"left_hip_pitch": 0.45, "left_knee": -0.2}, "joint_velocities": {"left_hip_pitch": -0.32, "left_knee": 0.05}, "joint_currents_ma": {"left_hip_pitch": 12.5}}
        duck.joints = {"left_hip_pitch": 0.5, "left_knee": -0.3}
        check("must fail: a joint's dot is a traffic light from the token colours: green with data and no alarm", tone_("left_hip_pitch") == "ok" and dot_("left_hip_pitch") == rgb("status-ok"), (tone_("left_hip_pitch"), dot_("left_hip_pitch")))
        anomaly("duck-1", "minor", "joint_tracking", "left_knee", 8)
        wait("document.querySelector('#rp-strip .tile[data-part=left_knee] .dot')?.dataset.tone === 'unsure'")
        check("must fail: a minor alarm on it turns its dot yellow (the unsure token) and the sheet lists the alarm", dot_("left_knee") == rgb("status-unsure") and "joint_tracking (minor" in sheet_(), (dot_("left_knee"), sheet_()[-300:]))
        anomaly("duck-1", "major", "joint_overload", "left_knee", 9)
        wait("document.querySelector('#rp-strip .tile[data-part=left_knee] .dot')?.dataset.tone === 'bad'")
        check("must fail: a major one turns it red (the error token), and the sheet's state says FAULT", dot_("left_knee") == rgb("status-error") and "FAULT" in sheet_(), (dot_("left_knee"), sheet_()[:200]))
        page.emulate_media(color_scheme="light")
        page.wait_for_timeout(200)
        check("must fail: in the light theme the dots are the light tokens", dot_("left_knee") == rgb("status-error") and dot_("left_hip_pitch") == rgb("status-ok") and rgb("status-ok") != "rgb(60, 200, 90)", (dot_("left_hip_pitch"), rgb("status-ok")))
        page.screenshot(path=str(SHOTS / "d7-body-phone-light.png"), full_page=True)
        page.emulate_media(color_scheme="dark")
        page.evaluate("() => { for (const x of window.__mc.S.alarms) x.at -= 61; window.__mc.renderRobotPage(); }")
        wait("document.querySelector('#rp-strip .tile[data-part=left_knee] .dot')?.dataset.tone === 'ok'")
        check("no sideways scrolling at phone width with the sheet and the strip", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        check("the old model inspector is gone: no Inspector button, no i key", page.locator("#rp-body-view [data-act=inspector]").count() == 0 and page.locator("#rp-body-view .bodyinsp").count() == 0)
        page.set_viewport_size({"width": 1500, "height": 900})
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "d7-body-desktop-dark.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 800})
        check("on a phone the toolbar and the strip sit under STOP and STOP ALL: nothing covers them", page.evaluate("""() => ['stop-robot', 'stop-all'].every((id) => { const b = document.getElementById(id), r = b.getBoundingClientRect();
            const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return e === b || b.contains(e); })"""))

        page.evaluate("location.hash = '#robot/duck-1'")
        wait("document.querySelectorAll('#rp-body canvas').length === 0")
        page.keyboard.press("i")
        check("with the Body tab left, the i key does nothing (the listener went with the view)", page.evaluate("window.__mc.body.state()") is None)
        page.evaluate("location.hash = '#robot/duck-1/body'")
        wait("window.__mc.body?.state()?.drawn === 3")

        # a page opened after the alarm: the server's last minute (shortened to 3 s here) seeds it, so the joint is coloured at once
        alarms_mod.WINDOW_S = 3
        page.wait_for_timeout(3500)
        mc.bus.emit("anomaly", robot="duck-1", goal_run=1, watch=None, anomaly={"n": 7, "t": 1.0, "anomaly": "joint_overload", "source": "robot", "module": "body",
                    "severity": "major", "detector": "d", "summary": "overload before the page opened", "values": {"joint": "left_hip_pitch"}})
        late = ctx.new_page()
        late.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        boot(late, BASE + "/#robot/duck-1/body", "window.__mc && window.__mc.ready && window.__mc.body?.state()?.drawn === 3", timeout=20000)
        lj = lambda: late.evaluate("window.__mc.body.state().joints") or {}
        late.wait_for_function("window.__mc.body.state().joints?.left_hip_pitch?.state === 'error'", timeout=8000)
        check("must fail: opened after a major joint_overload: the joint's row says error, and the mesh has the error colour, with no live event since the page opened",
              late.locator("#rp-joints-body tr[data-joint=left_hip_pitch]").get_attribute("data-state") == "error"
              and lj()["left_hip_pitch"] == {"state": "error", "color": err} and lj()["left_knee"]["state"] == "ok", lj())
        check("and the page's window is the server's (3 s), and the alarm is counted once (the worst overall and the worst of its joint are one)",
              late.evaluate("window.__mc.S.alarms.length") == 1, late.evaluate("window.__mc.S.alarms.length"))
        late.evaluate("window.__mc.loadRobots()")
        late.wait_for_timeout(500)
        check("a reload of the robot's view does not count it twice", late.evaluate("window.__mc.S.alarms.length") == 1)
        late.wait_for_function("window.__mc.body.state().joints?.left_hip_pitch?.state === 'ok'", timeout=12000)
        check("must fail: after the window the joint is ok again and its own colour is back", lj()["left_hip_pitch"]["color"] == own["left_hip_pitch"], lj())
        late.close()
        alarms_mod.WINDOW_S = 60
        check("no script error and no console error in the whole session", errors == [], errors)
    finally:
        browser.close()

srv.shutdown()
srv.server_close()
mc.close()
finish("test_body_page")
