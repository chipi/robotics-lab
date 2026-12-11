"""observatory.clearance and the `clearance` command on made-up runs whose numbers are known: the localization error split in the
truth's heading frame, the cross-track error's sign, the tightest point's split (truth = plan - following - localization), and
the truth a run reads from its own scene file (a challenge's, or a described scene's for a robot with no simulator of its own) only when the file is the one the run recorded.
Run: cd apps/observatory && uv run python tests/test_clearance.py"""

import argparse
import json
import math
import tempfile
from pathlib import Path

from helpers import T0_NS, Checks

from observatory import anomalies as A, cli, clearance as C
from runfile import mcapio, scenefile

check = Checks("CLEARANCE")


def make(ticks, plan, m2w=(0.0, 0.0, 0.0), extra=None, epochs=()):
    """A run: ticks (t, belief, truth), one plan at t=0 (map frame), the given map-to-world, and later epochs (t, map-to-world)."""
    recs = [(0.0, "epoch", {"map_to_world": list(m2w)}), (0.0, "plan", {"path": [list(p) for p in plan]})]
    recs += [(t, "epoch", {"map_to_world": list(m)}) for t, m in epochs]
    recs += [(t, "tick", {"belief": list(b), "truth": list(tr) if tr else None, "tilt": None, "cmd": [0.1, 0.0], "depth": None,
                          "t_src": t, "raw": {}}) for t, b, tr in ticks]
    run = mcapio.new_run("duck/syn/run-1", {"name": "duck", "radius": 0.083, "height": 0.272}, "syn", "challenge", T0_NS, "writer")
    run.update(extra or {})
    return A.Run([(0.0, "run", run)] + recs)


WALL = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True}]}
TRUTH = A.Truth.from_layouts([WALL])                         # the wall's near face is y = 0.45

# ---- the pieces ----------------------------------------------------------------------------------------------------------

lon, lat = C.localization_error((1.02, 0.05, 0.0), (1.0, 0.10, 0.0))
check("localization error, heading +x: 2 cm ahead, 5 cm to the right", abs(lon - 0.02) < 1e-12 and abs(lat + 0.05) < 1e-12, (lon, lat))
lon, lat = C.localization_error((1.0, 1.03, 0.0), (1.0, 1.0, math.pi / 2))
check("heading +y: an error along +y is ahead, not to the side", abs(lon - 0.03) < 1e-12 and abs(lat) < 1e-12, (lon, lat))
lon, lat = C.localization_error((0.97, 1.0, 0.0), (1.0, 1.0, math.pi / 2))
check("heading +y: an error along -x is to the left", abs(lon) < 1e-12 and abs(lat - 0.03) < 1e-12, (lon, lat))

d, at = C.cross_track((0.5, 0.05), [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)])
check("cross-track: left of the path is +, with the path's nearest point", abs(d - 0.05) < 1e-12 and at == (0.5, 0.0), (d, at))
d, _ = C.cross_track((0.5, -0.05), [(1.0, 0.0), (0.0, 0.0)])
check("cross-track: the same point is right of the reversed path", abs(d - 0.05) < 1e-12, d)
check("cross-track: a path under two points has none", C.cross_track((0.0, 0.0), [(0.0, 0.0)]) == (None, None))
d, at = C.cross_track((0.92, 0.03), [(1.0, 0.0), (2.0, 0.0)])
check("cross-track: behind the first waypoint, across the path, not to the waypoint (the review's case: 0.085 before)",
      abs(d - 0.03) < 1e-12 and abs(at[0] - 0.92) < 1e-12, (d, at))
d, _ = C.cross_track((2.5, -0.04), [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)])
check("cross-track: past the last waypoint, across the path", abs(d + 0.04) < 1e-12, d)
d, _ = C.cross_track((1.5, 0.5), [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)])
check("cross-track: inside a corner, the nearer segment", abs(abs(d) - 0.5) < 1e-12, d)

# ---- a run: the tightest point and its split --------------------------------------------------------------------------------

ticks = [(i * 0.1, (0.1 * i + 0.02, 0.05, 0.0) if i == 10 else (0.1 * i, 0.0, 0.0),
          (0.1 * i, 0.10, 0.0) if i == 10 else (0.1 * i, 0.0, 0.0)) for i in range(20)]
res = C.measure(make(ticks, [(0.0, 0.0), (3.0, 0.0)]), TRUTH)
tp = res["tightest"]
sp = tp["split"]
check("the tightest point is the tick where the truth was nearest the wall", tp["t"] == 1.0 and tp["obstacle"] == "wall"
      and abs(tp["clearance_m"] - 0.35) < 1e-9, tp)
check("there, the localization error (2 cm ahead, 5 cm right) and the cross-track error (5 cm left of the plan)",
      abs(tp["longitudinal_m"] - 0.02) < 1e-9 and abs(tp["lateral_m"] + 0.05) < 1e-9 and abs(tp["cross_track_m"] - 0.05) < 1e-9, tp)
check("the split: plan 0.45, belief 0.40, truth 0.35; following 0.05 and localization 0.05",
      [round(sp[k], 4) for k in ("plan_m", "belief_m", "truth_m", "following_m", "localization_m")] == [0.45, 0.40, 0.35, 0.05, 0.05], sp)
check("the normal error at the tightest point is the room the belief overstated toward the wall", abs(tp["normal_m"] - 0.05) < 1e-9, tp)
loss = C.measure(make(ticks, [(0.0, 0.0), (3.0, 0.0)]), TRUTH, near_m=0.40)["near"]
check("the plan loss near the wall: the plan's clearance less the truth's, following and localization together (0.45 - 0.35)",
      abs(loss["plan_loss_p95_m"] - 0.10) < 1e-9, loss)
check("near: every tick within 0.30 m of the wall is none here (the wall is 0.45 m off), and the tightest is 0.35",
      res["near"]["n"] == 0 and res["near"]["lateral_p95_m"] is None, res["near"])
res = C.measure(make(ticks, [(0.0, 0.0), (3.0, 0.0)]), TRUTH, near_m=0.40)
check("near 0.40: the one tick inside, its sizes as the percentiles", res["near"]["n"] == 1 and abs(res["near"]["lateral_p95_m"] - 0.05) < 1e-9
      and abs(res["near"]["cross_track_p95_m"] - 0.05) < 1e-9, res["near"])

shift = (0.5, -0.2, math.pi / 2)                             # map (u, v) -> world (0.5 - v, -0.2 + u)
to_map = lambda x, y: (y + 0.2, 0.5 - x)  # noqa: E731
moved = [(t, (*to_map(b[0], b[1]), b[2] - math.pi / 2), tr) for t, b, tr in ticks]
res2 = C.measure(make(moved, [to_map(0.0, 0.0), to_map(3.0, 0.0)], m2w=shift), TRUTH)
check("the belief and the plan are in the map frame: a turned and shifted map-to-world gives the same split",
      res2["tightest"]["split"] == res["tightest"]["split"] or all(abs(res2["tightest"]["split"][k] - sp[k]) < 1e-9 for k in sp),
      res2["tightest"]["split"])

res = C.measure(make([(0.0, (0.0, 0.0, 0.0), None)], [(0.0, 0.0), (1.0, 0.0)]), TRUTH)
check("must fail: a run with no truth has no tightest point, and says so", res["tightest"] is None and res["why"] == "no truth", res)
res = C.measure(make(ticks, [(0.0, 0.0), (1.0, 0.0)]), A.Truth.from_layouts([{"geoms": []}]))
check("must fail: a layout with no obstacle, said", res["tightest"] is None and "no obstacle" in res["why"], res)
res = C.measure(make(ticks, [(0.0, 0.0)]), TRUTH)
check("a plan under two points: no cross-track error and no plan clearance, the localization part still there",
      res["tightest"]["cross_track_m"] is None and res["tightest"]["split"]["plan_m"] is None
      and abs(res["tightest"]["split"]["localization_m"] - 0.05) < 1e-9, res["tightest"])

# ---- a run re-anchored before its tightest point (stage 5's open item: no run of the 719 had a second epoch) -------------------------
# The map moves 0.10 m along x at 0.45 s; a plan made after it. At the tightest tick (1.0 s) the belief and the plan, both in the map
# frame, are exactly the truth once taken through the epoch in force: every error is 0. Through the first epoch they would be 0.10 m short.
recs = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}), (0.45, "epoch", {"map_to_world": [0.1, 0.0, 0.0]}),
        (0.5, "plan", {"path": [[-0.1, 0.30], [2.9, 0.30]]})]
for i in range(20):
    tt = round(0.1 * i, 3)
    m2w_x = 0.1 if tt >= 0.45 else 0.0
    tr = (tt, 0.30, 0.0) if i == 10 else (tt, 0.0, 0.0)
    recs.append((tt, "tick", {"belief": [tr[0] - m2w_x, tr[1], 0.0], "truth": list(tr), "tilt": None, "cmd": [0.1, 0.0], "depth": None, "t_src": tt, "raw": {}}))
recs.sort(key=lambda r: (r[0], r[1] != "epoch"))
run2 = mcapio.new_run("duck/syn/run-2", {"name": "duck", "radius": 0.083, "height": 0.272}, "syn", "challenge", T0_NS, "writer")
two = C.measure(A.Run([(0.0, "run", run2)] + recs), TRUTH)["tightest"]
check("must fail: after a second epoch the tightest point's belief and plan go through the epoch in force: no error where there is none",
      two["t"] == 1.0 and abs(two["longitudinal_m"]) < 1e-9 and abs(two["lateral_m"]) < 1e-9 and abs(two["cross_track_m"]) < 1e-9
      and abs(two["split"]["plan_m"] - two["split"]["truth_m"]) < 1e-9 and abs(two["split"]["following_m"]) < 1e-9, two)

# ---- the series carries the run's tick step: the lane's holes are steps over 2.5 of it, however few ticks have a truth -----------------
sparse = [(round(0.1 * i, 3), (0.1 * i, 0.0, 0.0), (0.1 * i, 0.0, 0.0) if i in (0, 3, 6, 7, 10, 13) else None) for i in range(14)]
ser = C.series(make(sparse, [(0.0, 0.0), (3.0, 0.0)]), TRUTH)
check("must fail: the series has the run's median tick step (0.1 s over all 14 ticks), not its samples' (0.3 s over the 6 with a truth)",
      ser.get("tick_s") == 0.1 and ser["t"] == [0.0, 0.3, 0.6, 0.7, 1.0, 1.3], (ser.get("tick_s"), ser["t"]))

# ---- a doorway: belief and truth either side of the middle; a plan from an earlier epoch; pooling --------------------------------

POSTS = A.Truth.from_layouts([{"geoms": [
    {"name": "post_a", "type": "box", "pos": [1.0, 0.45, 0.25], "size": [0.05, 0.25, 0.25], "yaw": 0.0, "collides": True},
    {"name": "post_b", "type": "box", "pos": [1.0, -0.45, 0.25], "size": [0.05, 0.25, 0.25], "yaw": 0.0, "collides": True}]}])
door = [(i * 0.1, (0.6 + 0.04 * i, -0.03 if i == 10 else 0.0, 0.0), (0.6 + 0.04 * i, 0.03 if i == 10 else 0.0, 0.0)) for i in range(21)]
res = C.measure(make(door, [(0.0, 0.0), (2.0, 0.0)]), POSTS)
tp = res["tightest"]
check("a 0.40 m door, the truth 3 cm toward post A and the belief 3 cm toward B: the localization cost is 6 cm toward A, not zero",
      tp["obstacle"] == "post_a" and abs(tp["split"]["truth_m"] - 0.17) < 1e-9 and abs(tp["split"]["localization_m"] - 0.06) < 1e-9
      and abs(tp["split"]["plan_m"] - 0.20) < 1e-9 and abs(tp["split"]["following_m"] + 0.03) < 1e-9, tp["split"])

later = [(t, b, tr) for t, b, tr in ticks]
res = C.measure(make(later, [(0.0, 0.0), (3.0, 0.0)], epochs=[(0.5, (0.0, 0.0, 0.0))]), TRUTH)
check("must fail: a plan from before the epoch in force is not the plan in force (an earlier goal's map)",
      res["tightest"]["cross_track_m"] is None and res["tightest"]["split"]["plan_m"] is None, res["tightest"])

one = C.measure(make(ticks, [(0.0, 0.0), (3.0, 0.0)]), TRUTH, near_m=0.40, keep=True)
two = C.measure(make(door, [(0.0, 0.0), (2.0, 0.0)]), POSTS, keep=True)
pool = C.pooled([one, two, {"run": "x", "tightest": None}])
check("pooled: every near tick of every run, the runs without samples left out", pool["runs"] == 2
      and pool["ticks"] == len(one["samples"]["lateral"]) + len(two["samples"]["lateral"]) and pool["normal_p95_m"] is not None, pool)
check("measure without keep carries no samples", "samples" not in C.measure(make(ticks, [(0.0, 0.0), (3.0, 0.0)]), TRUTH))
stale = C.measure(make(later, [(0.0, 0.0), (3.0, 0.0)], epochs=[(0.5, (0.0, 0.0, 0.0))]), TRUTH, near_m=0.40, keep=True)
check("must fail: each error says how many near ticks it is over (no plan in force: no cross-track, no plan loss)",
      stale["near"].get("cross_track_n") == 0 and stale["near"].get("plan_loss_n") == 0
      and stale["near"].get("normal_n") == stale["near"]["n"] > 0, stale["near"])
far = C.measure(make(ticks, [(0.0, 0.0), (3.0, 0.0)]), TRUTH, near_m=0.01, keep=True)
check("must fail: a run with no tick near an obstacle is not one of the pooled runs",
      far["near"]["n"] == 0 and C.pooled([one, far])["runs"] == 1, (far["near"], C.pooled([one, far])))
pool = C.pooled([one, stale])
check("must fail: pooled, each error's count of ticks, the ticks without a plan in force left out of the cross-track and plan loss",
      pool.get("normal_n") == pool["ticks"] and pool.get("cross_track_n") == len(one["samples"]["cross_track"]) < pool["ticks"]
      and pool.get("plan_loss_n") == len(one["samples"]["plan_loss"]), pool)

# ---- the truth a run reads: --layout, else its own challenge scene file, only when it is the run's ----------------------------

scene = {"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(WALL)}
with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp)
    (data / "scenes" / "ch-syn").mkdir(parents=True)
    path = data / "scenes" / "ch-syn" / "scene.json"
    path.write_text(json.dumps(scene))
    args = argparse.Namespace(data=str(data), layout=None)
    rec = {"id": "ch-syn", "path": str(path), "checksum": scenefile.checksum(scene)}

    paths, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "ch-syn", "evaluator_scene": rec}))
    check("a challenge run reads its own scene file as the truth, when the checksum is the run's", paths == [str(path)] and why is None
          and A.Truth.from_layouts(layouts).clearance(0.0, 0.0)[1] == "wall", (paths, why))
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "ch-syn", "evaluator_scene": {**rec, "checksum": "sha256:0"}}))
    check("must fail: a scene file changed since the run is not used, and said", not layouts and "changed" in why, why)
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "ch-syn"}))
    check("must fail: a run that recorded no checksum is not matched to the file", not layouts and "not known" in why, why)
    path.write_text(json.dumps({**scene, "kind": "room"}))
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "ch-syn", "evaluator_scene": rec}))
    check("must fail: a scene file that is not the run's is not used, whatever its kind", not layouts and "changed" in why, why)

    # a scene the repository describes (the apartment): the runner evaluates a robot with no simulator files of its own (the NXT) against its
    # boxes, what its simulator ran (outpost_runner.guard.load_layout), so a run that recorded the file's checksum reads them, less what passes over it
    table = {"name": "table", "cx": 0.0, "cy": -0.5, "z0": 0.14, "z1": 0.22, "hx": 0.3, "hy": 0.3, "yaw": 0.0}
    home = {"id": "home", "kind": "home", "boxes": [*scenefile.boxes_from_layout(WALL), table]}
    (data / "scenes" / "home").mkdir()
    hpath = data / "scenes" / "home" / "scene.json"
    hpath.write_text(json.dumps(home))
    hrec = {"id": "home", "path": str(hpath), "checksum": scenefile.checksum(home)}
    nxt = {"name": "nxt-shooterbot", "radius": 0.10, "height": 0.12}
    paths, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec, "robot": nxt}))
    check("a run in a described scene reads the scene's boxes, as the runner evaluated it, when the checksum is the run's",
          paths == [str(hpath)] and why is None and A.Truth.from_layouts(layouts).clearance(0.0, 0.0)[1] == "wall", (paths, why))
    check("what is higher than the robot (the table's underside 0.14 m over the NXT's 0.12 m) is left out of the truth, a lower one is not",
          [g["name"] for g in layouts[0]["geoms"]] == ["wall"]
          and [g["name"] for g in cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec, "robot": {**nxt, "height": 0.2}}))[1][0]["geoms"]] == ["wall", "table"])
    paths, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec, "robot": {**nxt, "name": "nxt"}}))
    check("the NXT importer's own name (`nxt`, no robots/nxt folder) still reads the scene's boxes: its simulator reads them, a positive reason",
          paths == [str(hpath)] and why is None and len(layouts[0]["geoms"]) == 1, (paths, why))
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec, "robot": {**nxt, "name": "duck-sim"}}))
    check("must fail: a robot not registered here (`duck-sim`) is unknown, not 'no simulator of its own': no layout claim, and the why says so",
          not layouts and why == "the robot 'duck-sim' is not registered here, so the scene's boxes are not known to be what its simulator ran: name the simulator's layout", why)
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec}))
    check("must fail: the duck has a simulator of its own, whose layout holds more than the scene's boxes: its run in a described scene is not read from them (unchanged)",
          not layouts and why == f"{hpath} describes the scene, not what duck's own simulator ran: name the simulator's layout", why)
    # the duck's run records the layout its simulator ran (the runner's `evaluator_layout`): read whole from the data folder's copy, a free ball too
    sim = Path(__file__).resolve().parents[3] / "robots" / "duck" / "sim" / "apartment_layout.json"
    lrec = scenefile.describe_layout(sim)
    scenefile.provide_layout(lrec, data)
    duck_run = make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec, "evaluator_layout": lrec})
    paths, layouts, why = cli._truth_layouts(args, duck_run)
    near_ball = A.Truth.from_layouts(layouts).clearance(-2.9, 0.0) if layouts else None
    check("a duck run in a described scene reads the layout it recorded, with no layout named: its free ball is an obstacle the scene's boxes lack",
          why is None and len(paths) == 1 and paths[0].startswith(str(data / "layouts")) and near_ball and near_ball[1] == "ball_0_geom", (paths, why, near_ball))
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": hrec, "evaluator_layout": {**lrec, "checksum": "sha256:" + "0" * 64}}))
    check("must fail: a recorded layout whose copy is missing is not guessed: the duck's run falls back to naming the simulator's layout, and says its copy is missing",
          not layouts and why == f"the run's recorded layout copy is missing or does not match its checksum; {hpath} describes the scene, not what duck's own simulator ran: name the simulator's layout", why)
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "evaluator_scene": {**hrec, "checksum": "sha256:0"}, "robot": nxt}))
    check("must fail: a described scene that changed since the run is not used, and said", not layouts and "changed" in why, why)
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "home", "robot": nxt}))
    check("must fail: a run in a described scene that recorded no checksum is not matched to the file", not layouts and "not known" in why, why)
    nobox = {"id": "bare", "kind": "bare"}
    (data / "scenes" / "bare").mkdir()
    (data / "scenes" / "bare" / "scene.json").write_text(json.dumps(nobox))
    bpath = data / "scenes" / "bare" / "scene.json"
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "bare", "evaluator_scene": {"id": "bare", "path": str(bpath), "checksum": scenefile.checksum(nobox)}}))
    check("must fail: a scene file with no boxes has no layout to read, and says so in one sentence naming the file",
          not layouts and why == f"{bpath} has no boxes: name the simulator's layout", why)
    _, layouts, why = cli._truth_layouts(args, make(ticks, [], extra={"scene": "../ch-syn", "evaluator_scene": rec}))
    check("must fail: a scene id that leaves the scenes folder", not layouts and why, why)
    lay = data / "layout.json"
    lay.write_text(json.dumps(WALL))
    paths, layouts, why = cli._truth_layouts(argparse.Namespace(data=str(data), layout=[str(lay)]), make(ticks, [], extra={"scene": "x"}))
    check("--layout wins over the scene file", paths == [str(lay)] and len(layouts) == 1 and why is None, paths)

check.done()
