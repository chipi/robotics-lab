"""The navigator's and the runner's own events in the timeline lanes (the replay's stage 7), in headless Chromium: each kind the status table calls a
problem (libs/web/status.js, read from what robots/duck and the runner emit) is drawn in the lanes of the streams it concerns, in its status; a contact
where it begins; the runner's events in the truth's lanes; the kinds that are not a problem (a plan kept, a pace, a cancel) are left out.
Run: cd apps/observatory && uv run python tests/test_event_lanes_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, make_run, scene, serve, tick
from observatory.shots import launch

check = Checks("EVENT LANES PAGES")

# kind -> the status the lanes draw it in; each at its own time
WANT = {"guardrail": "error", "truth_guard": "error", "stopped_by_guardrail": "alert", "stuck": "alert", "sweep_guard": "alert",
        "stalled": "warn", "recovery": "warn", "replan_new_obstacle": "warn", "held_off": "warn", "narrowed": "warn", "frames_parted": "warn",
        "cleared": "warn", "leave_drop": "warn", "camera_failed": "warn"}
QUIET = ["plan_kept", "pace", "cancelled", "glance", "calibration"]      # not a problem: not in the lanes
HARNESS = {"invariant": "error"}


def event(t, kind, **extra):
    return (t, "event", {"kind": kind, "text": f"{kind} at {t}", "notable": True, "t_src": t, "raw": {}, **extra})


N = 120
records = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
records += [tick(round(0.1 * k, 3), 0.02 * k, belief=[0.02 * k, 0.0, 0.0], truth=[0.02 * k + 0.01, 0.0, 0.0]) for k in range(N)]
at = {}
for j, kind in enumerate([*WANT, *QUIET, *HARNESS]):
    at[kind] = round(0.5 + 0.5 * j, 3)
    records.append(event(at[kind], kind))
contact = {"part": "foot_l", "obstacle": "box", "by": "simulator", "truth_t": 11.0}
records += [(11.0, "event", {"kind": "contact", "text": "contact enter: foot_l into box", "notable": True, "t_src": None, "raw": {**contact, "phase": "enter", "t": 11.0}}),
            (11.6, "event", {"kind": "contact", "text": "contact exit: foot_l off box", "notable": True, "t_src": None, "raw": {**contact, "phase": "exit", "t": 11.1, "duration_s": 0.1}}),
            (12.0, "end", {"verdict": "ended"})]
records.sort(key=lambda r: r[0])

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(scene("empty-floor"))
    make_run(data, "duck/empty-floor/events", records)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
        logs = []
        pg.on("console", lambda m: logs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(str(e)))
        boot(pg, f"{base}/web/three/#scene=empty-floor&run=duck/empty-floor/events", "window.miniview !== undefined", 30000)
        pg.wait_for_function("window.miniview.state().run !== null && window.miniview.internals.lanes().length > 0", timeout=60000)
        marks = pg.evaluate("window.miniview.internals.lanes()")
        drawn = {}
        for s in marks:
            for e in s["events"]:
                drawn.setdefault((e["kind"], e["t"], e["status"]), set()).add(s["id"])
        got = {k: st for (k, t, st) in drawn}
        check("must fail: each of the navigator's problem kinds is drawn in the lanes, in its status",
              all(got.get(k) == st for k, st in WANT.items()), {k: (got.get(k), st) for k, st in WANT.items() if got.get(k) != st})
        check("the kinds that are not a problem are left out of the lanes (the control)", not any(k in got for k in QUIET), [k for k in QUIET if k in got])
        inv = [ids for (k, _, _), ids in drawn.items() if k == "invariant"]
        check("must fail: a broken invariant is an error, in the truth's lanes as well as the belief's (the runner's event, read as a harness anomaly)",
              got.get("invariant") == "error" and inv and any(i in ("sec.world",) for i in inv[0]), (got.get("invariant"), inv))
        con = [(t, st) for (k, t, st) in drawn if k == "contact"]
        check("must fail: a contact is drawn where it begins (an error) and not again at its exit", con == [(11.0, "error")], con)
        colour = pg.evaluate("Object.fromEntries([...document.querySelectorAll('#mlane .mk')].map((m) => [m.dataset.kind, m.style.color]))")
        check("must fail: on the events lane each problem kind is in its status's colour, as the lanes draw it (a plan kept is not)",
              all(colour.get(k) == f"var(--status-{st})" for k, st in WANT.items()) and not colour.get("plan_kept", "").startswith("var(--status-"),
              {k: colour.get(k) for k in [*WANT, "plan_kept"]})
        check("... no console error", not logs, logs[:3])
        pg.context.close()
        b.close()
    httpd.shutdown()

check.done()
