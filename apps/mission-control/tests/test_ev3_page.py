"""The EV3 on Mission Control's robot page, in headless Chromium: the registered EV3 base (robots/ev3-base) behind a pointer robot file, the real server,
and the EV3's gate program (apps/ev3-gate/ev3_gate.py) in this process over a loopback socket, on a stand-in for its MuJoCo hardware (no physics, no
brick, no simulator). Each of the page's tabs is opened and the page logs no console error and gets no 4xx or 5xx (the NXT's page test leaves
"Failed to load resource" out; this one does not): the Calibration tab used to ask for a calibration a robot with no navigator does not have (404
no_calibration, logged by the browser); since RFC-0038 step 11 the EV3 has a navigator, and the tab shows its odometry scale. The Facts say the robot is the MuJoCo simulation, and the readiness card knows the link the gate reports.

The built meshes are not in git (`make robots-lego` writes them). The folder is MC_ROBOT_FOLDER, else robots/ev3-base in this checkout, else in the main
checkout this one is a worktree of; with none it prints SKIP and exits 0.

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import atexit
import json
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
    candidates.append(REPO / "robots" / "ev3-base")
    try:
        common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10).stdout.strip()
        if common:
            candidates.append((REPO / common).resolve().parent / "robots" / "ev3-base")
    except (OSError, subprocess.SubprocessError):
        pass
    for c in candidates:
        if (c / "registration.json").is_file() and (c / "robot.urdf").is_file() and any((c / "meshes").glob("*.stl")):
            return c
    return None


FOLDER = built_folder()
if FOLDER is None:
    print("SKIP test_ev3_page: no built EV3 meshes (robots/ev3-base/meshes; `make robots-lego` builds them, or name a robot folder in MC_ROBOT_FOLDER)")
    sys.exit(0)

from playwright.sync_api import sync_playwright

from common import check, finish
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

sys.path.insert(0, str(REPO / "apps" / "ev3-gate"))
import ev3_gate  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="mc-ev3-page-"))
atexit.register(shutil.rmtree, tmp, True)
SHOTS = Path(os.environ.get("MC_SHOTS", Path.home() / ".cache" / "robotics-lab-tests"))
SHOTS.mkdir(parents=True, exist_ok=True)


class MujocoStandIn(ev3_gate.FakeHardware):
    """What ev3_sim_mujoco.MujocoHardware says of itself to the gate."""

    fake = False
    simulated = True
    engine = "mujoco"


gate = ev3_gate.Gate(MujocoStandIn())
gate_server = ev3_gate.Server("127.0.0.1", 0, gate)
stop_gate = threading.Event()
threading.Thread(target=gate_server.serve_forever, daemon=True).start()
threading.Thread(target=ev3_gate.watchdog, args=(gate, stop_gate), daemon=True).start()
atexit.register(lambda: (stop_gate.set(), gate_server.shutdown()))

POINTER = json.loads((REPO / "apps" / "mission-control" / "robots.ev3-mujoco" / "ev3-mj-1.json").read_text())
POINTER["adapter"]["gate"] = f"127.0.0.1:{gate_server.server_address[1]}"
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"ev3-base": {"registration": str(FOLDER / "registration.json"), "variant": "sim"}}}))
os.environ[installation.ENV] = str(inst)
mc = MissionControl([RobotConfig(POINTER)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()

errors, failed = [], []

with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") and "GL Driver Message" not in m.text else None)
    page.on("requestfailed", lambda r: failed.append(f"failed: {r.url} {r.failure}"))
    page.on("response", lambda r: failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else None)

    def wait(js, timeout=30000):
        try:
            page.wait_for_function(js, timeout=timeout)
        except Exception:
            check(f"waited for {js[:90]}", False, "timed out")

    boot(page, BASE + "/#robot/ev3-mj-1", "window.__mc && window.__mc.ready")
    wait("!document.getElementById('robot-page').hidden && !!document.querySelector('#readiness-checks [data-check=link]')")
    wait("window.__mc.S.robots.find((r) => r.id === 'ev3-mj-1').online === true")

    link = page.locator("#readiness-checks [data-check=link]")
    check("the readiness card knows the link the EV3's gate reports (local): ok, not unknown", link.get_attribute("data-status") == "ok" and "does not know" not in link.inner_text(), link.inner_text())

    wait("!!document.querySelector('#rp-facts') && document.querySelector('#rp-robotfacts-body') && document.querySelector('#rp-robotfacts-body').innerText.includes('Interface')")
    facts = page.locator("#rp-robotfacts-body").inner_text().replace("\n", " ")
    check("the Facts say the EV3 is simulated, by MuJoCo, and not 'on the brick' or 'fake false'", "simulated true" in facts and "engine mujoco" in facts
          and "on the brick" not in facts and "fake false" not in facts, facts)
    page.screenshot(path=str(SHOTS / "ev3-overview-desktop-dark.png"), full_page=True)

    for name in ("body", "modules", "settings", "calibration", "actions"):
        if page.locator(f"#tab-{name}").count() == 0 or not page.locator(f"#tab-{name}").is_visible():
            continue
        page.click(f"#tab-{name}")
        wait(f"!document.getElementById('rp-{name}').hidden")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(SHOTS / f"ev3-{name}-desktop-dark.png"), full_page=True)

    page.click("#tab-calibration")
    wait("!document.getElementById('rp-calibration').hidden")
    page.wait_for_timeout(800)
    body = page.locator("#rp-calibration-body").inner_text()
    check("the Calibration tab shows the navigator's odometry scale (the EV3 has the NXT's navigator since RFC-0038 step 11), neither Loading nor the 404",
          "odometry" in body.lower() and "Loading" not in body and "does not calibrate" not in body and "has no navigator" not in body, body)
    check("the robot view says it reads calibration, so the page asked and was answered",
          page.evaluate("window.__mc.S.robots.find((r) => r.id === 'ev3-mj-1').reads.calibration") is True)

    browser.close()

check("no console error or warning, no script error, in the whole session", not errors, errors[:6])
check("no request failed and no response was 4xx or 5xx", not failed, failed[:6])
finish("test_ev3_page")
