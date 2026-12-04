"""`GET .../anomalies`: what the analysis found in a run (RFC-0019 section 3.2, the replay's stage 4): the default track's detectors over the run as
`observatory anomalies` runs them, against the truth the clearance route reads; only the analysis' own records (what the robot and the harness tagged
are the run's events, drawn from them); computed on request and kept until the run's files, the layout's files or a detector's version change.
Run: cd apps/observatory && uv run python tests/test_found_route.py"""

import json
import tempfile
from pathlib import Path

from helpers import Checks, catalog, get, run_record, serve, tick
from observatory import anomalies as A, server
from runfile import keys, mcapio, scenefile

check = Checks("FOUND_ROUTE")

WALL = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True}]}
HEAD = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
ALERT = {"anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor", "detector": "proximity_alert", "version": 1,
         "summary": "0.086 m from wall", "margin": 0.04, "truth": [0.4, 0.364], "values": {"phase": "enter", "obstacle": "wall", "clearance_m": 0.086, "alert_m": 0.13}}


def at(t, x, y, **kw):
    """A tick whose truth is (x, y): the wall's near face is y = 0.45, so the clearance there is 0.45 - y."""
    return tick(t, x, truth=[x, y, 0.0], **kw)


# the truth passes the wall at 0.086 m at 1.2 s: under the near miss line (0.090 m), over the radius (0.08 m): a near miss, no contact
WALK = [at(1.0, 0.0, 0.0), at(1.1, 0.2, 0.10), at(1.2, 0.4, 0.364), at(1.3, 0.6, 0.15), at(1.4, 0.8, 0.05)]
END = (1.5, "end", {"verdict": "reached"})

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    path = data / "scenes" / "ch-syn" / "scene.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(WALL)}))
    evaluated = {"evaluator_scene": scenefile.describe(path)}

    def made(key, records, close=True, **extra):
        rec = mcapio.Recorder(keys.run_dir(data, key), {**run_record(key), **extra})
        for r in records:
            rec.add(*r)
        return rec.close() if close else rec

    alert = (1.2, "event", {"kind": "anomaly", "text": "anomaly proximity_alert (minor): 0.086 m from wall", "notable": True, "t_src": 1.2, "raw": ALERT})
    made("duck/ch-syn/near", HEAD + WALK[:3] + [alert] + WALK[3:] + [END], **evaluated)
    made("duck/ch-syn/unrecorded", HEAD + WALK + [END])
    live = made("duck/ch-syn/live", HEAD + WALK[:2], close=False, **evaluated)

    cat = catalog(data)
    httpd, base = serve(cat, follow=True)
    api = lambda path_: get(base, f"/api/v1/runs/{path_}")[1]       # noqa: E731

    # ---- the answer: what the command finds, the analysis' records only ------------------------------------------------------------
    near = api("duck/ch-syn/near/anomalies")
    ref = A.analyse(A.Run(mcapio.read(keys.run_dir(data, "duck/ch-syn/near"), keep_raw=True)), A.Truth.from_layouts([WALL]))
    check("the route answers for a run with its scene file, read against it", near.get("available") is True and near.get("layouts") == [str(path)]
          and near.get("why_no_layout") is None, near)
    check("must fail: it found the near miss: 0.086 m from the wall at 1.2 s, minor (no contact), by near_miss version 1, with the truth's place",
          [(a["anomaly"], a["t"], a["severity"], a["detector"], a["version"], a["values"]["clearance_m"], a["values"]["obstacle"], a["where"].get("truth"))
           for a in near.get("found", [])] == [("near_miss", 1.2, "minor", "near_miss", 1, 0.086, "wall", [0.4, 0.364])], near.get("found"))
    check("must fail: the found records are the command's own (`observatory anomalies`, the same detectors on the same file and layout), field for field",
          near.get("found") == [a for a in ref["anomalies"] if a["source"] == "analysis"] and near.get("ran") == ref["ran"]
          and near.get("not_applied") == ref["not_applied"] and near.get("failed") == ref["failed"] == {}, (near.get("found"), ref))
    check("must fail: by default the default track is chosen; the experimental ones are not run, and say so",
          near.get("chosen") == [d.id for d in A.DETECTORS.values() if d.default]
          and near.get("not_run") == {d.id: "experimental: off unless switched on" for d in A.DETECTORS.values() if not d.default}, (near.get("chosen"), near.get("not_run")))
    check("must fail: the harness' proximity_alert, an event of the run, is not in it (the page draws it from the event, as recorded)",
          any(a["source"] == "harness" for a in ref["anomalies"]) and all(a["source"] == "analysis" for a in near.get("found", [])), near.get("found"))
    check("each detector is listed with its version, its rule and whether it is on the default track",
          near.get("detectors", {}).get("near_miss") == {"version": 1, "rule": A.DETECTORS["near_miss"].rule, "default": True, "note": ""}
          and near.get("detectors", {}).get("missed_obstacle", {}).get("note") == A.DETECTORS["missed_obstacle"].note
          and set(near.get("detectors", {})) == set(A.DETECTORS), near.get("detectors"))

    # ---- the viewer's choice: on and off, against the default track ------------------------------------------------------------------
    off = api("duck/ch-syn/near/anomalies?off=near_miss")
    check("must fail: `off=near_miss` leaves it out: not run, said `switched off`, and its near miss is not found",
          "near_miss" not in off.get("chosen", []) and "near_miss" not in off.get("ran", []) and off.get("not_run", {}).get("near_miss") == "switched off"
          and off.get("found") == [], off)
    on = api("duck/ch-syn/near/anomalies?on=missed_obstacle,wrong_refusal")
    check("must fail: `on=` adds experimental ones: chosen and tried (here not applied, each with its reason), no longer in not_run",
          {"missed_obstacle", "wrong_refusal"} <= set(on.get("chosen", [])) and "missed_obstacle" in on.get("not_applied", {})
          and "missed_obstacle" not in on.get("not_run", {}) and [a["anomaly"] for a in on.get("found", [])] == ["near_miss"], on)
    none = api("duck/ch-syn/near/anomalies?off=" + ",".join(d.id for d in A.DETECTORS.values() if d.default))
    check("must fail: every detector off: nothing chosen, nothing run, nothing found, still an answer", none.get("available") is True and none.get("chosen") == []
          and none.get("ran") == [] and none.get("found") == [], none)
    bad = get(base, "/api/v1/runs/duck/ch-syn/near/anomalies?on=fix_jump_held")
    check("must fail: a name that is not a detector (here a kind the robot tags) is a 400 that lists the detectors", bad[0] == 400 and "near_miss" in str(bad[1]), bad[:2])
    again_default = api("duck/ch-syn/near/anomalies")
    check("... and back to the default track, the near miss again", [a["anomaly"] for a in again_default.get("found", [])] == ["near_miss"], again_default.get("found"))

    # ---- a detector that raises: failed, the others still ran --------------------------------------------------------------------------
    dith = A.DETECTORS["dithering"].fn
    A.DETECTORS["dithering"].fn = lambda *a: [][0]
    A.DETECTORS["dithering"].version = 9                                    # a new version, so the kept answer is not reused
    try:
        crashed = api("duck/ch-syn/near/anomalies")
    finally:
        A.DETECTORS["dithering"].fn, A.DETECTORS["dithering"].version = dith, 1
    check("must fail: a detector that raises is `failed` with its error; the answer is still there, with the near miss",
          crashed.get("available") is True and crashed.get("failed") == {"dithering": "IndexError: list index out of range"}
          and [a["anomaly"] for a in crashed.get("found", [])] == ["near_miss"], crashed)

    # ---- kept, and read again when the run, the layout or a detector changes ------------------------------------------------------
    api("duck/ch-syn/near/anomalies")                                   # the default answer is the kept one before the counting starts
    calls = []
    analyse = A.analyse
    A.analyse = lambda *a, **k: calls.append(1) or analyse(*a, **k)
    again = api("duck/ch-syn/near/anomalies")
    check("must fail: asked again with nothing changed, it is the kept answer (the detectors did not run)", calls == [] and again == near, (calls, again == near))
    A.DETECTORS["near_miss"].version = 2
    try:
        bumped = api("duck/ch-syn/near/anomalies")
    finally:
        A.DETECTORS["near_miss"].version = 1
    check("must fail: a new version of a detector reads it again (the record says version 2)", calls == [1]
          and [a["version"] for a in bumped.get("found", [])] == [2], (calls, bumped.get("found")))
    moved = {"geoms": [{**WALL["geoms"][0], "pos": [0.0, 0.7, 0.25]}]}           # the wall 0.2 m further: the walk is 0.286 m from it
    path.write_text(json.dumps({"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(moved)}))
    rewritten = api("duck/ch-syn/near/anomalies")
    check("must fail: a rewritten scene file is read again (here it is no longer the run's, so the layout tools say so and nothing is found)",
          calls == [1, 1] and rewritten.get("found") == [] and rewritten.get("why_no_layout"), (calls, rewritten))
    path.write_text(json.dumps({"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(WALL)}))
    restored = api("duck/ch-syn/near/anomalies")
    check("must fail: and put back as the run had it, it is read again: the near miss is found again (an answer without a layout is not kept past its file)",
          calls == [1, 1, 1] and [a["anomaly"] for a in restored.get("found", [])] == ["near_miss"] and restored.get("why_no_layout") is None, (calls, restored.get("found")))
    path.unlink()
    gone = api("duck/ch-syn/near/anomalies")
    path.write_text(json.dumps({"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(moved)}))
    other = api("duck/ch-syn/near/anomalies")
    check("must fail: a run whose own scene file is gone, then back with other boxes, is read again both times and says the true reason each time",
          calls == [1, 1, 1, 1, 1] and "no scene file" in (gone.get("why_no_layout") or "") and "has changed since the run" in (other.get("why_no_layout") or ""),
          (calls, gone.get("why_no_layout"), other.get("why_no_layout")))
    n0 = len(calls)
    api("duck/ch-syn/near/anomalies?off=near_miss")
    back = api("duck/ch-syn/near/anomalies")
    check("must fail: a switch turned off and back: the default's answer is still kept (one per run and choice), only the new choice was read",
          len(calls) == n0 + 1 and back == other, (len(calls) - n0, back == other))
    keep, server.FOUND_KEEP = server.FOUND_KEEP, 2
    try:
        n0 = len(calls)
        for q in ("off=dithering", "off=odometry_scale", "off=belief_vs_truth"):        # three new answers, two kept
            api(f"duck/ch-syn/near/anomalies?{q}")
        api("duck/ch-syn/near/anomalies?off=belief_vs_truth")                   # the newest: kept
        kept_n = len(calls)
        api("duck/ch-syn/near/anomalies?off=dithering")                         # the oldest: gone, read again
        check("must fail: the kept answers are bounded (here 2): the newest is answered from them, the oldest is read again",
              kept_n == n0 + 3 and len(calls) == n0 + 4 and len(server._found) == 2, (kept_n - n0, len(calls) - n0, len(server._found)))
    finally:
        server.FOUND_KEEP = keep
    A.analyse = analyse
    path.write_text("[]")                                                       # a scene file that is not an object
    odd = get(base, "/api/v1/runs/duck/ch-syn/near/anomalies")
    check("must fail: a scene file that is not an object is an answer that says why, not a 500", odd[0] == 200 and odd[1].get("available") is False
          and "layout" in odd[1].get("why", ""), odd[:2])
    path.write_text(json.dumps({"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(WALL)}))

    # ---- a run with no layout: the detectors that need it say why, the rest run ---------------------------------------------------
    un = api("duck/ch-syn/unrecorded/anomalies")
    check("must fail: a run with no scene file of its own: the layout's detectors are not applied, with the reason; the rest ran; nothing found",
          un.get("available") is True and un.get("found") == [] and "near_miss" in un.get("not_applied", {}) and "near_miss" not in un.get("ran", [])
          and "dithering" in un.get("ran", []) and bool(un.get("why_no_layout")), un)
    nm_why = un.get("not_applied", {}).get("near_miss", "")
    check("must fail: its reason says why this run has none (the page has no --layout to pass, so the command's flag is not named)",
          "--layout" not in nm_why and nm_why.startswith("needs the simulator's layout, and this run has none: ") and un["why_no_layout"] in nm_why, nm_why)

    # ---- a live run: read as recorded so far, and again when it has grown -----------------------------------------------------------
    l0 = api("duck/ch-syn/live/anomalies")
    for r in WALK[2:]:
        live.add(*r)
    live.flush()
    l1 = api("duck/ch-syn/live/anomalies")
    check("must fail: a live run is read as recorded so far: nothing in its first two ticks, the near miss once it has passed the wall",
          l0.get("available") is True and l0.get("found") == [] and [a["anomaly"] for a in l1.get("found", [])] == ["near_miss"], (l0.get("found"), l1.get("found")))
    live.close()

    # ---- what is not a run --------------------------------------------------------------------------------------------------------
    status = get(base, "/api/v1/runs/duck/ch-syn/nope/anomalies")[0]
    check("a run that does not exist is a 404", status == 404, status)
    runs_kept = [k[0] for k in server._found]
    check("must fail: one kept answer per run and choice, however often the run changed (a live run asked as it grows is one answer, not one per ask)",
          runs_kept.count("duck/ch-syn/live") == 1 and {"duck/ch-syn/live", "duck/ch-syn/unrecorded"} <= set(runs_kept), [str(k)[:60] for k in server._found])
    httpd.shutdown()

check.done()
