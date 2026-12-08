"""A range frame in format 2 (RFC-0038 step 9c, ADR-0007 item 9): a 1-D range sensor's frame (the NXT's ultrasonic) is one JSON message on its own channel;
a run of the robot nxt written by the navigator (the shape navcore's test_core_nxt.py writes and reads: the NXT's four signals, ticks, range frames, a
segment that ends reached) is read by the Observatory's catalog and service: the run is listed under the robot nxt, its summary has a sensors.range stream
of every frame, a followed run takes a frame appended after it was opened, and the depth endpoints say there is no depth frame. No fixed sleeps.
Run: cd apps/observatory && uv run python tests/test_range_frames.py"""

import tempfile
from pathlib import Path

from mcap.reader import make_reader

from helpers import Checks, catalog, get, make_run, run_record, serve, tick
from runfile import keys, wire
from runfile.mcapio import Follower, Recorder

check = Checks("RANGE-FRAMES")
KEY = "nxt/unmapped/goal1"
SIGNALS = [{"name": "nearest_mm", "kind": "number", "unit": "mm"}, {"name": "block_m", "kind": "number", "unit": "m"},
           {"name": "room_m", "kind": "number", "unit": "m"}, {"name": "turning", "kind": "number"}]


def frame(t, seq, range_m=2.0, **kw):
    p = {"range_m": range_m, "frame_t_ns": 5_000_000_000 + seq * 70_000_000, "seq": seq, "state_t_ns": 5_000_000_000 + seq * 70_000_000 - 1_000_000,
         "pair_dt_ms": -1.0, "t_src": t, "pose": [0.1 * seq, 0.0, 0.0],
         "derived": {"points": [[0.1 * seq + 2.1, 0.0, 0.08, "o"]], "drop_points": [], "block_m": 2.1}}
    p.update(kw)
    return (t, "range_frame", {k: v for k, v in p.items() if v is not None or k == "range_m"})      # a frame that was not paired has no pairing, pose or derived


RECORDS = [tick(0.1, 0.0, truth=None, depth=None), frame(0.12, 1), (0.15, "signals", {"values": {"nearest_mm": 2000.0, "block_m": 2.1}}),
           frame(0.2, 2, range_m=None, derived=None, state_t_ns=None, pair_dt_ms=None, pose=None), tick(0.3, 0.1, truth=None, depth=None), frame(0.32, 3, range_m=0.35),
           (0.4, "segment", {"index": 0, "t_start": 0.1, "t_end": 0.4, "goal": [0.6, 0.0], "outcome": "reached", "origin_src": 0.0}), (0.4, "end", {"verdict": "ended"})]

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp)
    final = make_run(data, KEY, RECORDS, signals=SIGNALS, kind="goal-run")

    # ---- the file: one JSON message on its own channel ------------------------------------------------------------
    with open(final, "rb") as fh:
        r = make_reader(fh)
        summ = r.get_summary()
        topics = {ch.topic: (summ.schemas[ch.schema_id].name, ch.message_encoding, summ.schemas[ch.schema_id].encoding) for ch in summ.channels.values()}
        msgs = [ch.topic for _, ch, _ in r.iter_messages()]
    check("/miniview/range_frame is a miniview.range_frame JSON message, once per frame, and no depth channel is in the file",
          topics.get("/miniview/range_frame") == ("miniview.range_frame", "json", "jsonschema") and msgs.count("/miniview/range_frame") == 3
          and not [t for t in topics if t.startswith("/depth")], (topics, msgs))

    # ---- the reader ----------------------------------------------------------------------------------------------
    full = [x for x in Follower(final.parent, keep_raw=True).poll() if x[1] == "range_frame"]
    view = [x for x in Follower(final.parent).poll() if x[1] == "range_frame"]
    check("the frames read back whole (keep_raw), a nothing-in-range one with range_m None, and the viewer's reading drops the derived points and the source time",
          [x[2]["seq"] for x in full] == [1, 2, 3] and full[1][2]["range_m"] is None and full[0][2]["derived"]["points"] == [[2.2, 0.0, 0.08, "o"]]
          and full[2][2]["range_m"] == 0.35 and not any({"derived", "t_src"} & set(x[2]) for x in view), (full, view))

    # ---- the catalog and the service ------------------------------------------------------------------------------
    cat = catalog(data)
    httpd, base = serve(cat, follow=False)
    try:
        code, runs, _ = get(base, "/api/v1/runs?robot=nxt")
        listed = runs if isinstance(runs, list) else runs.get("runs", [])
        check("the run is listed under the robot nxt", code == 200 and any(x.get("key") == KEY for x in listed), (code, str(runs)[:300]))
        code, summary, _ = get(base, f"/api/v1/runs/{KEY}")
        sr = next((s for s in summary.get("streams", []) if s["id"] == "sensors.range"), None) if code == 200 else None
        check("its summary has a sensors.range stream of the three frames, no reject, the robot nxt and the four signals as streams",
              code == 200 and sr and sr["count"] == 3 and not sr["missing"] and summary["rejects"] == 0 and summary["robot"]["name"] == "nxt"
              and sum(s["id"].startswith("signals.") for s in summary["streams"]) == 4, (code, sr, summary.get("rejects")))
        check("the run's segment and verdict are the navigator's: one segment that reached, ended", [s.get("outcome") for s in summary["segments"]] == ["reached"]
              and summary["verdict"] == "ended", (summary["segments"], summary["verdict"]))
        code, body, _ = get(base, f"/api/v1/runs/{KEY}/sensor?t=0.2")
        check("the depth frame endpoint says the run has none (a range viewer is not built)", code == 404 and "no raw depth frames" in body["error"], (code, body))
        code, pres, _ = get(base, f"/api/v1/runs/{KEY}/presence")
        check("the presence answer is not broken by range frames", code == 200 and "sensors.raw" in pres["streams"], (code, str(pres)[:200]))
    finally:
        httpd.shutdown()

    # ---- a followed run takes a frame appended after it was opened -----------------------------------------------
    live_key = keys.make_key("nxt", "unmapped", "live1")
    rec = Recorder(keys.run_dir(data, live_key), run_record(live_key, signals=SIGNALS, kind="goal-run"))
    rec.add(*tick(0.1, 0.0, truth=None, depth=None))
    rec.add(*frame(0.12, 1))
    cat2 = catalog(data)
    ld = cat2.get(live_key)
    first = len(ld.data.ranges)
    rec.add(*frame(0.2, 2))
    ld.poll()
    check("a run being written: the frame appended after the catalog opened it is taken, and the live log has it as a `range_frame` record",
          first == 1 and len(ld.data.ranges) == 2 and [k for _, _, k, _ in ld.data.since(0)].count("range_frame") == 2, (first, len(ld.data.ranges)))
    rec.close()

check.done()
