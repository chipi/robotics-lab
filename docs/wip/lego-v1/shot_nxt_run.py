"""LEGO-V1 step 1: open a recorded NXT run in the Observatory's page and screenshot it.

    cd apps/observatory && uv run --frozen python ../../docs/wip/lego-v1/shot_nxt_run.py --scratch /tmp/lego-v1 --kind nxt-mujoco-sim --out ../../docs/wip/lego-v1/nxt-mujoco-run.png

Reads <scratch>/<kind>.json (written by record_nxt_run.py), starts the Observatory on a free port against <scratch>/data and the scratch
installation (never 8070, never the operator's installation file), loads the run's page in headless Chromium (software GL, as the page
tests do), at the end of the run, in the top view of the world frame, and stops the Observatory again. Prints the page's own state (the run
key, its status and tick count) next to the screenshot's path, so the picture is not the only evidence."""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OBSERVATORY = REPO / "apps" / "observatory" / ".venv" / "bin" / "observatory"
CHROME = "/home/marko/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome"

ap = argparse.ArgumentParser()
ap.add_argument("--scratch", required=True)
ap.add_argument("--kind", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--view", default="top")
ARGS = ap.parse_args()
scratch = Path(ARGS.scratch)
rec = json.loads((scratch / f"{ARGS.kind}.json").read_text())
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
assert port != 8070
env = dict(os.environ, ROBOTICS_LAB_INSTALLATION=rec["installation"], OBSERVATORY_INDEX=str(scratch / "index.json"))
log = open(scratch / "observatory.log", "w")
obs = subprocess.Popen([str(OBSERVATORY), "--data", rec["data"], "serve", "--host", "127.0.0.1", "--port", str(port)], stdout=log, stderr=subprocess.STDOUT,
                       start_new_session=True, env=env)
base = f"http://127.0.0.1:{port}"
try:
    for _ in range(300):
        try:
            urllib.request.urlopen(f"{base}/api/v1/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit("the Observatory did not come up: " + (scratch / "observatory.log").read_text()[-400:])
    from playwright.sync_api import sync_playwright

    key = rec["key"]
    with urllib.request.urlopen(f"{base}/api/v1/runs/{key}", timeout=10) as r:
        run = json.loads(r.read())
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{base}/web/three/#scene={run['scene']}&run={key}&view={ARGS.view}&frame=world")
        page.wait_for_function("window.miniview !== undefined", timeout=30000)
        page.wait_for_function("window.__ready === true", timeout=30000)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        page.evaluate("window.miniview.whenLoaded()")
        page.evaluate(f"window.miniview.setTime({run['t1']})")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(800)
        state = page.evaluate("(() => { const s = window.miniview.state(); return {run: s.run && (s.run.key || s.run.id || s.run), time: s.time, view: s.view}; })()")
        Path(ARGS.out).parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=ARGS.out)
        browser.close()
    print(json.dumps({"kind": ARGS.kind, "key": key, "status": run.get("status"), "simulator": run.get("simulator"), "t1": run["t1"],
                      "page_state": state, "screenshot": str(Path(ARGS.out).resolve()), "observatory_port": port}, indent=2))
finally:
    if obs.poll() is None:
        obs.send_signal(signal.SIGTERM)
        try:
            obs.wait(timeout=15)
        except subprocess.TimeoutExpired:
            obs.kill()
sys.exit(0)
