"""`GET .../clearance`: the ground truth's clearance to the nearest obstacle at every tick, for a lane under the scrubber (ADR-0030), with the alert
ring and the radius it is read against and where each came from; `{"available": false, "why"}` where the run has no layout to read, no truth, or a
layout that is not the run's; 404 for a run that does not exist. The truth is read as `observatory clearance` reads it (the run's own challenge scene file when it
is the run's, or OBSERVATORY_LAYOUT). Run: cd apps/observatory && uv run python tests/test_clearance_route.py"""

import json
import os
import tempfile
from pathlib import Path

from helpers import Checks, catalog, get, make_run, run_record, serve, tick
from observatory import anomalies as A, clearance as C
from runfile import keys, mcapio, profilestore, scenefile

check = Checks("CLEARANCE_ROUTE")

WALL = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True}]}
HEAD = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
ALERT = {"anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor", "detector": "proximity_alert", "version": 1,
         "summary": "0.130 m from wall", "margin": 0.01, "truth": [0.6, 0.32], "values": {"phase": "enter", "obstacle": "wall", "clearance_m": 0.12, "alert_m": 0.135}}


def at(t, x, y, **kw):
    """A tick whose truth is (x, y): the wall's near face is y = 0.45, so the clearance there is 0.45 - y."""
    return tick(t, x, truth=[x, y, 0.0], **kw)


# the truth walks toward the wall and away: 0.45, 0.35, 0.25 (the tightest, 0.13), 0.30, 0.40
WALK = [at(1.0, 0.0, 0.0), at(1.1, 0.2, 0.10), at(1.2, 0.4, 0.32), at(1.3, 0.6, 0.15), at(1.4, 0.8, 0.05)]

# ---- the series itself: the same clearance the measure reads at its tightest point -------------------------------------------------------

def syn(ticks):
    recs = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})] + [(t, "tick", p) for t, _k, p in ticks]
    run = mcapio.new_run("duck/syn/run-1", {"name": "duck", "radius": 0.083, "height": 0.272}, "syn", "challenge", 1_700_000_000 * 10**9, "writer")
    return A.Run([(0.0, "run", run)] + recs)


TRUTH = A.Truth.from_layouts([WALL])
run = syn(WALK)
line, tp = C.series(run, TRUTH), C.measure(run, TRUTH)["tightest"]
low = min(range(len(line["t"])), key=lambda i: line["clearance_m"][i])
check("the series has one row per tick with a truth, columnar", len(line["t"]) == len(line["clearance_m"]) == len(line["obstacle"]) == 5
      and line["obstacles"] == ["wall"], line)
check("its smallest clearance is the measure's tightest point: the value, the time and the obstacle",
      line["clearance_m"][low] == tp["clearance_m"] and line["t"][low] == tp["t"] and line["obstacles"][line["obstacle"][low]] == tp["obstacle"], (line, tp))
check("... and the clearance is the wall's near face less the truth's y (0.45 - y)", line["clearance_m"] == [0.45, 0.35, 0.13, 0.3, 0.4], line["clearance_m"])
two = A.Truth.from_layouts([{"geoms": [
    {"name": "post_a", "type": "box", "pos": [1.0, 0.45, 0.25], "size": [0.05, 0.25, 0.25], "yaw": 0.0, "collides": True},
    {"name": "post_b", "type": "box", "pos": [1.0, -0.45, 0.25], "size": [0.05, 0.25, 0.25], "yaw": 0.0, "collides": True}]}])
both = C.series(syn([at(1.0, 1.0, 0.1), at(1.1, 1.0, -0.1)]), two)
check("with two obstacles, each row names the one it is nearest to, by its index in `obstacles`",
      [both["obstacles"][i] for i in both["obstacle"]] == ["post_a", "post_b"], both)
skip = C.series(syn([at(1.0, 0.0, 0.0), tick(1.1, 0.1, truth=None), at(1.2, 0.2, 0.1)]), TRUTH)
check("a tick with no truth has no row", skip["t"] == [1.0, 1.2], skip)
check("must fail: a run with no truth has empty columns and says why", C.series(syn([tick(1.0, 0.0, truth=None)]), TRUTH)
      == {"t": [], "clearance_m": [], "obstacle": [], "obstacles": ["wall"], "tick_s": None, "why": "no truth"})      # one tick: no step
check("must fail: a layout with no obstacle has empty columns and says why", C.series(run, A.Truth.from_layouts([{"geoms": []}]))["why"] == "no obstacle in the layout")

# ---- the route ---------------------------------------------------------------------------------------------------------------------

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    path = data / "scenes" / "ch-syn" / "scene.json"
    path.parent.mkdir(parents=True)
    scene = {"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(WALL)}
    path.write_text(json.dumps(scene))

    def made(key, records, **extra):
        rec = mcapio.Recorder(keys.run_dir(data, key), {**run_record(key), **extra})
        for r in records:
            rec.add(*r)
        return rec.close()

    evaluated = {"evaluator_scene": scenefile.describe(path)}
    alert = (1.4, "event", {"kind": "anomaly", "text": "anomaly proximity_alert (minor): 0.130 m from wall", "notable": True, "t_src": 1.4, "raw": ALERT})
    made("duck/ch-syn/alerted", HEAD + WALK + [alert, (1.5, "end", {"verdict": "reached"})], **evaluated)
    made("duck/ch-syn/clear", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], **evaluated)
    made("duck/ch-syn/untruthed", HEAD + [tick(1.0, 0.0, truth=None), (1.5, "end", {"verdict": "reached"})], **evaluated)
    made("duck/ch-syn/unrecorded", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})])
    made("duck/empty-floor/noscene", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], evaluator_scene={"id": "empty-floor", "path": "x", "checksum": "sha256:0"})
    made("duck/ch-syn/ticks-later", HEAD + [(1.5, "end", {"verdict": "reached"})], **evaluated)
    by = Path(tmp) / "evaluated-by.json"
    own = json.loads((Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json").read_text())
    by.write_text(json.dumps({**own, "footprint": {**own["footprint"], "alert_m": 0.21}}))
    made("duck/ch-syn/evaluated-by", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], **evaluated, evaluator_profile=profilestore.describe(by))
    made("duck/ch-syn/evaluated-stale", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], **evaluated,
         evaluator_profile={**profilestore.describe(by), "checksum": "sha256:0"})
    broken = Path(tmp) / "broken.json"
    broken.write_text(json.dumps({**own, "guardrails": ["max_speed"]}))   # an object, but not a valid profile
    made("duck/ch-syn/evaluated-broken", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], **evaluated,
         evaluator_profile={**profilestore.describe(by), "path": str(broken)})
    made("duck/ch-syn/evaluated-gone", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], **evaluated,
         evaluator_profile={**profilestore.describe(by), "path": str(Path(tmp) / "gone.json")})
    made("duck/ch-syn/evaluated-dir", HEAD + WALK + [(1.5, "end", {"verdict": "reached"})], **evaluated,
         evaluator_profile={**profilestore.describe(by), "path": tmp})
    cat = catalog(data)
    httpd, base = serve(cat, follow=False)
    api = lambda p, **kw: get(base, "/api/v1" + p, **kw)  # noqa: E731

    code, r, _ = api("/runs/duck/ch-syn/alerted/clearance")
    check("a challenge run with its own scene file answers: available, the columns and the layout it read", code == 200 and r["available"] is True
          and r["t"] == [1.0, 1.1, 1.2, 1.3, 1.4] and r["clearance_m"] == [0.45, 0.35, 0.13, 0.3, 0.4] and r["obstacles"] == ["wall"]
          and r["obstacle"] == [0] * 5 and r["source"]["layout"] == [str(path)], r)
    check("the alert ring is the one its proximity_alert events name (0.135 here), said so; the radius is the run record's", r["alert_m"] == 0.135
          and r["radius_m"] == 0.08 and "proximity_alert events" in r["source"]["alert_m"] and "robot.radius" in r["source"]["radius_m"], r)
    code, r2, _ = api("/runs/duck/ch-syn/clear/clearance")
    check("a run with no alert event reads the robot's profile file for the ring (0.13 today) and says it is the file as it is now",
          code == 200 and r2["alert_m"] == 0.13 and "profile.json, as it is now" in r2["source"]["alert_m"], r2)
    code, rj, _ = api("/runs/duck/ch-syn/evaluated-by/clearance")
    check("a run with no alert event but an evaluator_profile whose file still has its checksum reads the ring from that profile, said so",
          code == 200 and rj["alert_m"] == 0.21 and "evaluator_profile" in rj["source"]["alert_m"] and str(by) in rj["source"]["alert_m"], rj)
    code, rs, _ = api("/runs/duck/ch-syn/evaluated-stale/clearance")
    check("must fail: an evaluator_profile whose file changed since the run is not read: the file as it is now, said so",
          code == 200 and rs["alert_m"] == 0.13 and "as it is now" in rs["source"]["alert_m"], rs)
    for name in ("evaluated-broken", "evaluated-gone", "evaluated-dir"):
        code, rb, _ = api(f"/runs/duck/ch-syn/{name}/clearance")
        check(f"must fail: an evaluator_profile path that is not a valid profile file ({name}) is not read: 200, the file as it is now",
              code == 200 and rb["alert_m"] == 0.13 and "as it is now" in rb["source"]["alert_m"], (code, rb))
    code, r3, _ = api("/runs/duck/ch-syn/untruthed/clearance")
    check("must fail: a run with no truth is not available, and says so", code == 200 and r3 == {"available": False, "why": "no truth"}, r3)
    code, r4, _ = api("/runs/duck/ch-syn/unrecorded/clearance")
    check("must fail: a run that recorded no scene checksum is not matched to the file: not available, with the reason",
          code == 200 and r4["available"] is False and "not known to be the run's" in r4["why"], r4)
    code, r5, _ = api("/runs/duck/empty-floor/noscene/clearance")
    check("must fail: a scene with no file in the data folder: not available, with the path it looked for",
          code == 200 and r5["available"] is False and "no scene file" in r5["why"] and "empty-floor" in r5["why"], r5)
    path.write_text(json.dumps({**scene, "boxes": []}))
    code, r6, _ = api("/runs/duck/ch-syn/alerted/clearance")
    check("must fail: a scene file changed since the run is not its layout: not available", code == 200 and r6["available"] is False
          and "changed since the run" in r6["why"], r6)
    path.write_text(json.dumps(scene))
    code, r7, _ = api("/runs/duck/ch-syn/ticks-later/clearance")
    check("a run with no ticks yet is not available, said", code == 200 and r7 == {"available": False, "why": "the run has no ticks yet"}, r7)
    check("must fail: a run that does not exist is a 404", api("/runs/duck/ch-syn/nope/clearance")[0] == 404)
    check("must fail: a part that is not a key part is a 400", api("/runs/duck/ch-syn/NOPE!/clearance")[0] == 400)
    check("must fail: a path under it is a 404", api("/runs/duck/ch-syn/alerted/clearance/more")[0] == 404)
    lay = Path(tmp) / "layout.json"
    lay.write_text(json.dumps({"geoms": [{**WALL["geoms"][0], "name": "other_wall"}]}))
    os.environ["OBSERVATORY_LAYOUT"] = str(lay)
    try:
        code, r8, _ = api("/runs/duck/empty-floor/noscene/clearance")
        check("OBSERVATORY_LAYOUT is the truth when set, as for `observatory clearance`: that run is available, with its layout named",
              code == 200 and r8["available"] is True and r8["obstacles"] == ["other_wall"] and r8["source"]["layout"] == [str(lay)], r8)
        os.environ["OBSERVATORY_LAYOUT"] = str(Path(tmp) / "missing.json")
        code, r9, _ = api("/runs/duck/ch-syn/alerted/clearance")
        check("must fail: a layout that cannot be read is not available, and says which", code == 200 and r9["available"] is False
              and "the layout:" in r9["why"] and "missing.json" in r9["why"], r9)
        bad = Path(tmp) / "bad.json"
        bad.write_text(json.dumps({"geoms": [{k: v for k, v in WALL["geoms"][0].items() if k != "size"}]}))
        os.environ["OBSERVATORY_LAYOUT"] = str(bad)
        code, r10, _ = api("/runs/duck/ch-syn/alerted/clearance")
        check("must fail: a layout whose geom has no position or size is not available, and says so (not a 500)",
              code == 200 and r10["available"] is False and "the layout:" in r10["why"], (code, r10))
    finally:
        os.environ.pop("OBSERVATORY_LAYOUT")
    httpd.shutdown()

check.done()
