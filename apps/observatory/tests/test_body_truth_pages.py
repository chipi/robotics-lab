"""The solid body stands where the robot really is (the operator's rule: "draw the duck where the duck really is"), in headless Chromium: whenever a run
has a truth at the playhead, in the world frame, the solid body is at the truth's x, y and yaw (upright, at the robot's standing height, `stand_z`) and the
translucent belief ghost at the belief, even when the truth is only the plane pose [x, y, yaw] with no `truth_3d`; the proximity alert's ring (round the
truth) always surrounds the solid body, its centre being the body's floor position at every moment of an alert (enter, inside, just before the exit,
and an enter with no exit); a run with no truth at all has one body at the belief, no ghost and no ring; the map frame keeps the body at the belief
(the truth is not drawn there). Needs the system Chromium and Playwright.
Run: cd apps/observatory && uv run python tests/test_body_truth_pages.py"""

import atexit
import math
import os
import shutil
import struct
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, TMP, True)
os.environ["OBSERVATORY_ROBOTS"] = str(TMP / "robots")

from playwright.sync_api import sync_playwright  # noqa: E402

from helpers import Checks, boot, catalog, make_run, serve, tick  # noqa: E402
from observatory.shots import launch  # noqa: E402

check = Checks("BODY TRUTH PAGES")
STAND_Z = 0.05
_v = [(x, y, z) for x in (-0.06, 0.06) for y in (-0.06, 0.06) for z in (0.0, 0.1)]
_f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
arm = TMP / "robots" / "arm"
(arm / "meshes").mkdir(parents=True)
(arm / "robot.urdf").write_text('<robot name="arm"><link name="base"><visual><geometry><mesh filename="meshes/base.stl"/></geometry>'
                                '<material name="b"><color rgba="0.8 0.6 0.3 1"/></material></visual></link></robot>')
(arm / "robot.json").write_text('{"label": "Test arm", "stand_z": %s}' % STAND_Z)
(arm / "meshes" / "base.stl").write_bytes(bytes(80) + struct.pack("<I", len(_f)) + b"".join(
    struct.pack("<3f", 0, 0, 0) + b"".join(struct.pack("<3f", *_v[i]) for i in f) + struct.pack("<H", 0) for f in _f))

SCENE = {"id": "empty-floor", "name": "Empty floor", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
EPOCH = [0.5, -0.2, 0.3]
ALERT_A, ALERT_B = 0.37, 0.52


def alert(t, phase, alert_m, truth, obstacle="sofa"):
    values = {"phase": phase, "obstacle": obstacle, "clearance_m": 0.3, "alert_m": alert_m, "truth_t": round(100 + t, 3)}
    if phase == "exit":
        values["min_clearance_m"] = 0.21
    raw = {"event": "anomaly", "anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor" if phase == "enter" else "info",
           "detector": "proximity_alert", "version": 1, "summary": f"proximity alert {phase}", "values": values, "margin": 0.05, "truth": truth}
    return (t, "event", {"kind": "anomaly", "text": f"anomaly proximity_alert: {phase}", "notable": True, "t_src": t, "raw": raw})


# ticks 1.0 .. 3.9 s: tick k at t = 1 + 0.1 k, the truth at x = 0.1 k (a plane pose, no truth_3d), the belief (map frame) at the same x, a world-frame offset away
def ticks(truth):
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, 0.0, 0.0], truth=[0.1 * k, 0.0, 0.0] if truth else None, cmd=[0.3, 0.0], depth=[]) for k in range(30)]


# the same, with no truth before tick 5 and none at ticks 15 to 19: a simulator that stopped answering for a while
GAP = set(range(5)) | set(range(15, 20))


def gappy():
    return [tick(round(1.0 + 0.1 * k, 3), 0.1 * k, belief=[0.1 * k, 0.0, 0.0], truth=None if k in GAP else [0.1 * k, 0.0, 0.0], cmd=[0.3, 0.0], depth=[])
            for k in range(30)]


PROBLEMS = [alert(1.3, "enter", ALERT_A, [0.3, 0.0]), alert(1.9, "exit", ALERT_A, [0.9, 0.0]), alert(3.0, "enter", ALERT_B, [2.0, 0.0], "door")]
END = (3.95, "end", {"verdict": "timeout"})
# (the moment, the ring's radius there): an enter, inside, just before the exit; an enter, inside, and the last tick of an enter with no exit
MOMENTS = [(1.3, ALERT_A), (1.6, ALERT_A), (1.8, ALERT_A), (3.0, ALERT_B), (3.7, ALERT_B), (3.9, ALERT_B)]
A = "window.miniview.internals.adapter"
close = lambda a, b, tol=1e-3: a is not None and b is not None and len(a) == len(b) and all(abs(x - y) < tol for x, y in zip(a, b))  # noqa: E731


def world(x, y):
    """A map-frame point in the world frame through the run's epoch (a rotation, then the offset)."""
    c, s = math.cos(EPOCH[2]), math.sin(EPOCH[2])
    return [EPOCH[0] + c * x - s * y, EPOCH[1] + s * x + c * y]


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    head = [(0.0, "epoch", {"map_to_world": EPOCH})]
    make_run(data, "arm/empty-floor/truth2d", sorted([*head, *ticks(True), *PROBLEMS, END], key=lambda r: r[0]), started_at_ns=1_800_000_000 * 10**9)
    make_run(data, "arm/empty-floor/notruth", sorted([*head, *ticks(False), END], key=lambda r: r[0]), started_at_ns=1_700_000_000 * 10**9)
    make_run(data, "arm/empty-floor/gaps", sorted([*head, *gappy(), alert(2.4, "enter", ALERT_A, [1.4, 0.0]), alert(2.9, "exit", ALERT_A, [1.4, 0.0]), END],
                                           key=lambda r: r[0]), started_at_ns=1_600_000_000 * 10**9)
    httpd, base = serve(cat, follow=False)

    def ready(page, t=60000):
        page.wait_for_function("window.__ready === true", timeout=t)

    def call(page, js):
        page.evaluate("window.__ready = false")
        page.evaluate(js)
        ready(page)

    def open_page(b, run):
        page = b.new_context(viewport={"width": 1400, "height": 900}, color_scheme="dark").new_page()
        page.logs = []
        page.on("console", lambda m: page.logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text and "GL Driver Message" not in m.text else None)
        page.on("pageerror", lambda e: page.logs.append(f"pageerror: {e}"))
        boot(page, f"{base}/web/three/#scene=empty-floor&run=arm/empty-floor/{run}&view=3d", "window.miniview !== undefined", 30000)
        ready(page)
        page.wait_for_function("window.miniview.state().run !== null", timeout=30000)
        page.evaluate("window.miniview.whenLoaded()")
        page.wait_for_function(f"{A}.body() && {A}.body().drawn > 0", timeout=30000)
        return page

    def seen(page, t):
        """What is drawn at t: the solid body's root, the ghost, the ring, and the poses the layers hold."""
        call(page, f"window.miniview.setTime({t})")
        return page.evaluate(f"""() => {{ const a = {A}, b = a.bodies(), body = a.body(), pr = a.problems();
          return {{ body: body.pos, bodyShown: body.visible, quat: body.quat, ghost: b.ghost, ring: pr.alertRing, truth: b.truthPose, belief: b.beliefPose }}; }}""")

    with sync_playwright() as p:
        b = launch(p)
        page = open_page(b, "truth2d")
        check("the page opens with no errors", not page.logs, page.logs)

        for t, r in MOMENTS:
            k = round((t - 1.0) / 0.1)
            truth, belief = [0.1 * k, 0.0], world(0.1 * k, 0.0)
            s = seen(page, t)
            bx = s["body"][:2]
            check(f"t={t}: the solid body's floor position is the truth at the playhead (a plane truth, no truth_3d)", close(bx, truth), (bx, truth))
            check(f"t={t}: the body stands upright at its standing height ({STAND_Z})", abs(s["body"][2] - STAND_Z) < 1e-3
                  and abs(s["quat"][1]) < 1e-3 and abs(s["quat"][2]) < 1e-3, (s["body"], s["quat"]))
            check(f"t={t}: the belief ghost is shown at the belief's floor position", s["ghost"]["visible"] is True and close(s["ghost"]["pos"][:2], belief)
                  and close(s["ghost"]["pos"][:2], s["belief"][:2]), (s["ghost"], belief, s["belief"]))
            check(f"t={t}: the ghost is not in the body (the belief is away from the truth)", math.dist(s["ghost"]["pos"][:2], bx) > 0.05, (s["ghost"]["pos"], bx))
            check(f"t={t}: the alert ring is drawn, and its centre is the solid body's floor position (within 1 mm)", s["ring"]["visible"] is True
                  and close(s["ring"]["centre"], bx), (s["ring"], bx))
            check(f"t={t}: the body is inside the ring (distance < r = {r})", s["ring"]["visible"] is True and abs(s["ring"]["r"] - r) < 1e-3
                  and math.dist(s["ring"]["centre"], bx) < s["ring"]["r"], (s["ring"], bx))

        # the truth's yaw: the plane truth's heading turns the body, upright
        s = seen(page, 3.7)
        check("the body's heading is the truth's (0 rad here, not the belief's 0.3 from the epoch)",
              abs(2 * math.atan2(s["quat"][3], s["quat"][0])) < 1e-3, s["quat"])

        # the map frame is the belief's: the truth is not drawn there, the body is the belief itself, no ghost, no ring
        call(page, "window.miniview.setFrame('map')")
        s = seen(page, 3.7)
        check("the map frame: the body is at the belief (map coordinates), no ghost, no ring",
              close(s["body"][:2], [2.7, 0.0]) and s["ghost"]["visible"] is False and s["ring"]["visible"] is False, s)
        call(page, "window.miniview.setFrame('world')")
        check("no console error", not page.logs, page.logs)

        # ---- a run with no truth at all (a real robot): one body at the belief, no ghost, no ring -------------------------------
        nt = open_page(b, "notruth")
        for t in (1.6, 3.7):
            k = round((t - 1.0) / 0.1)
            s = seen(nt, t)
            belief = world(0.1 * k, 0.0)
            check(f"no truth at all, t={t}: one body at the belief (floor position and height), no ghost, no ring",
                  close(s["body"][:2], belief) and abs(s["body"][2] - STAND_Z) < 1e-3 and s["ghost"]["visible"] is False and s["ring"]["visible"] is False,
                  (s["body"], belief, s["ghost"]["visible"], s["ring"]))
        check("... and no console error", not nt.logs, nt.logs)

        # ---- a run whose truth is missing at the start and for a while in the middle: nothing real is drawn where it is not known ------------
        gp = open_page(b, "gaps")
        gp.evaluate("window.miniview.setOverlay('trail', true)")
        drawn = lambda: gp.evaluate(f"(() => {{ const b = {A}.bodies(); return [b.truthShown, b.errorLineShown, b.truthTrackMade, b.trail]; }})()")  # noqa: E731
        for t, known in ((1.2, False), (1.7, True), (2.6, False), (3.3, True)):
            k = round((t - 1.0) / 0.1)
            s = seen(gp, t)
            shown, line, _, _ = drawn()
            want = [0.1 * k, 0.0] if known else world(0.1 * k, 0.0)
            # STABILIZE-D, D4: the solid body is where the duck really was; at a tick of a run with a truth that has none, it is not drawn, and the
            # belief's see-through body stands alone (it stood the solid body at the belief before, a real position that was not known)
            pos = s["body"][:2] if known else ((s["ghost"] or {}).get("pos") or [None, None])[:2]
            check(f"must fail: truth {'known' if known else 'not known'} at t={t}: the truth's marker and the error line are {'drawn' if known else 'not drawn'}, "
                  f"{'the solid body stands at the truth' if known else 'no solid body, the see-through body at the belief'}",
                  shown is known and line is known and s["bodyShown"] is known and (s["ghost"] or {}).get("visible") is True and close(pos, want),
                  (shown, line, s["bodyShown"], s["body"], s["ghost"], want))
        s = seen(gp, 2.6)
        check("must fail: inside an alert at a tick with no truth (2.6 s), no ring is drawn round a truth that is not known", s["ring"]["visible"] is False, s["ring"])
        insp = gp.evaluate("document.querySelector('#inspBody [data-sec=\"it\"]')?.textContent || ''")
        check("must fail: the Moment tab says the truth is missing at this tick, not in the whole run (STABILIZE-D)",
              "none at this tick" in insp and "none in this run" not in insp, insp)
        s = seen(gp, 3.9)
        made = drawn()[2]
        # a rebuild of the run (a live run's on an event) and the hook read before the next draw: the new track's draw count is Infinity then;
        # the hook looped up to it and never returned (test_look_3d_pages hung on it in 5 of 6 runs, 2026-12-04)
        rebuilt = gp.evaluate(f"(() => {{ const I = window.miniview.internals; {A}.setRun(I.M.run, I.M.fr); return {A}.bodies().truthTrackMade; }})()")
        check("must fail: read straight after a rebuild, before a draw, the truth track's hook returns (it looped up to Infinity), its segments made",
              isinstance(rebuilt, list) and bool(rebuilt), rebuilt)
        call(gp, "window.miniview.setVisible('truth.track', false)")
        off = gp.evaluate(f"(() => {{ const I = window.miniview.internals; {A}.setRun(I.M.run, I.M.fr); return {A}.drawnNow(['truth.track']); }})()")
        call(gp, "window.miniview.setVisible('truth.track', true)")
        check("must fail: a layer switched off is off straight after a rebuild too (the new objects took the switches, not only at the next draw)",
              off == {"truth.track": False}, off)
        check("must fail: the truth's track has no segment that reaches a tick without a truth (ticks 0 to 5 and 14 to 20 are not joined)",
              bool(made) and not set(made) & (set(range(5)) | set(range(14, 20))), made)
        for t, first in ((2.4, 0.5), (3.3, 2.0)):
            seen(gp, t)
            tr = drawn()[3]
            check(f"must fail: the trail at t={t} starts at the first tick of the truth's stretch (x = {first}), not across the gap",
                  tr["visible"] and tr["first"] is not None and abs(tr["first"][0] - first) < 1e-4, tr)
        sel = lambda t: (seen(gp, t), call(gp, "window.miniview.select({kind: 'robot', index: 1})"), gp.evaluate("window.miniview.state().selection"))[2]  # noqa: E731
        known, unknown = sel(1.7), sel(2.6)
        call(gp, "window.miniview.select(null)")
        check("must fail: the truth robot can be selected where the truth is known (1.7 s), and is nothing where it is not (2.6 s)",
              (known or {}).get("stream") == "truth.pose" and unknown is None, (known, unknown))
        check("... and no console error", not gp.logs, gp.logs)
        b.close()
    httpd.shutdown()

check.done()
