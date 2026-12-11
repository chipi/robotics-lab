"""STABILIZE group A: a run's verdict, checked against truth.jsonl, the goal, the profile's numbers and scene files.

    nice apps/observatory/.venv/bin/python scripts/stabilize/check_a.py [--raw-root R] [--data-root D] [--only PREFIX] [--json out]

Exit 1 when any statement is BROKEN. Nothing from outpost_runner, the observatory or duck_lab is used (see common.py).
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (PathField, DEFAULT_DATA, DEFAULT_RAW, Result, SceneXmlError, TIME_ALLOWED, angle_diff_mod, clock_rtf, discover, dist_to_goal,
                    obstacles, print_results, profile, room_boxes)

PATH_TOL_M = 0.05        # the path grid's own error: 2 cm cells, 16 neighbours, the hop to a free cell


def touches_in(run):
    return [r for r in run.truth if r["touches"]]


def check_a1(runs, prof) -> Result:
    res = Result("A1", "pass:true means: ended within reached_m of the goal, no touch, no fall, in the time allowed")
    n_pass = 0
    for r in runs:
        res_ = r.result
        tr = r.truth
        if not tr:
            res.skip("no truth rows")
            continue
        if res_["pass"] is not True:
            continue
        n_pass += 1
        res.applicable += 1
        d_end = dist_to_goal(r, tr[-1])
        if d_end > prof["reached_m"]:
            res.bad(r, f"pass:true but the true trunk ended {d_end:.3f} m from the goal (reached_m {prof['reached_m']})")
        tt = touches_in(r)
        if tt:
            res.bad(r, f"pass:true but the simulator listed touches in {len(tt)} truth samples (first t {tt[0]['t']})")
        if (res_.get("contact") or {}).get("by") is None:
            res.info["pass_true_runs_whose_touches_cannot_be_checked (2026-12-01 runs, no simulator touch list in truth.jsonl)"] = (
                res.info.get("pass_true_runs_whose_touches_cannot_be_checked (2026-12-01 runs, no simulator touch list in truth.jsonl)", 0) + 1)
        zmin = min(x["z"] for x in tr)
        if zmin < prof["fall_z_m"]:
            res.bad(r, f"pass:true but the true trunk height fell to {zmin:.3f} m (fall_z_m {prof['fall_z_m']})")
        lim = TIME_ALLOWED.get(r.challenge)
        if lim is None:
            res.skip("no time limit known for this challenge")
        else:
            span = tr[-1]["t"] - tr[0]["t"]
            sim_span = tr[-1]["sim"] - tr[0]["sim"] if tr[0]["sim"] is not None else None
            if span > lim or (sim_span is not None and sim_span > lim):
                res.bad(r, f"pass:true but it took {span:.1f} s wall / {sim_span} s sim, over the {lim:g} s allowed")
        if res_["failed"] or res_["status"] != "reached":
            res.bad(r, f"pass:true with status {res_['status']} and failed {res_['failed']}")
    # the other direction, for information: failures whose own four conditions all hold
    odd = 0
    for r in runs:
        if r.result["pass"] is False and r.truth:
            tr = r.truth
            lim = TIME_ALLOWED.get(r.challenge)
            ok = (dist_to_goal(r, tr[-1]) <= prof["reached_m"] and not touches_in(r) and min(x["z"] for x in tr) >= prof["fall_z_m"]
                  and (lim is None or tr[-1]["t"] - tr[0]["t"] <= lim))
            if ok:
                odd += 1
    res.info["pass_true_runs"] = n_pass
    res.info["pass_false_runs_that_meet_all_four_conditions"] = odd
    return res


def check_a1b(runs, prof) -> Result:
    res = Result("A1b", "result.json error_m is the true distance to the goal at some truth sample of the run's last 2 s (the duck "
                        "keeps drifting after the navigator stops, so the figure is taken at the stop, not at the last sample)")
    worst = 0.0
    for r in runs:
        if not r.truth or r.result.get("error_m") is None:
            continue
        tr = r.truth
        tail = [dist_to_goal(r, x) for x in tr if x["wall"] >= tr[-1]["wall"] - 2.0e9]
        res.applicable += 1
        em = r.result["error_m"]
        off = min(abs(v - em) for v in tail)
        worst = max(worst, off)
        if off > 0.003:
            res.bad(r, f"error_m {em} is not the true distance at any sample of the last 2 s (they span {min(tail):.4f} to {max(tail):.4f})")
    res.info["largest_distance_from_error_m_to_the_nearest_tail_value_m"] = round(worst, 4)
    return res


def check_a2(runs, prof) -> Result:
    res = Result("A2", "any touch in truth.jsonl (the simulator's own list) makes pass false")
    n_touch = 0
    for r in runs:
        tt = touches_in(r)
        if not tt:
            continue
        n_touch += 1
        res.applicable += 1
        if r.result["pass"] is not False:
            res.bad(r, f"touches in {len(tt)} samples (first at truth t {tt[0]['t']}: {tt[0]['touches'][0]['part']} into "
                       f"{tt[0]['touches'][0]['other']}) but pass is {r.result['pass']!r}")
        if not any(f.startswith("contact") for f in r.result["failed"]):
            res.bad(r, f"touches but `failed` names no contact: {r.result['failed']}")
    res.info["runs_with_touches"] = n_touch
    res.info["runs_examined"] = len(runs)
    return res


def check_a3(runs, prof) -> Result:
    res = Result("A3", "a fall (true trunk height under evaluator.fall_z_m) makes pass false")
    zs = []
    for r in runs:
        if not r.truth:
            continue
        zmin = min(x["z"] for x in r.truth)
        zs.append(zmin)
        if zmin < prof["fall_z_m"]:
            res.applicable += 1
            if r.result["pass"] is not False:
                res.bad(r, f"true trunk height fell to {zmin:.3f} m (under {prof['fall_z_m']}) but pass is {r.result['pass']!r}")
            if not any("fall" in f for f in r.result["failed"]):
                res.bad(r, f"fell to {zmin:.3f} m but `failed` names no fall: {r.result['failed']}")
    res.info["lowest_trunk_z_over_all_runs_m"] = round(min(zs), 4) if zs else None
    res.info["runs_examined"] = len(zs)
    return res


_PF = {}


def _path_field(r, prof):
    k = r.rel
    if k not in _PF:
        _PF.clear()
        _PF[k] = PathField(r.boxes, r.result["goal"], prof["radius_m"])
    return _PF[k]


def _stall_checks(res, runs, prof):
    for r in runs:
        st = r.result
        if st["status"] != "stalled" or not r.truth:
            continue
        tr = r.truth
        evs = [e for e in r.ticks if e.get("event") in ("stalled", "stuck")]
        if not evs:
            res.skip("stalled run with no stalled/stuck event in ticks.jsonl")
            continue
        e = evs[-1]
        tw = e["wall_ns"]
        if e["event"] == "stalled":
            vals = (e.get("decision") or {}).get("values") or {}
            win_s, need = float(vals.get("no_progress_s", 15.0)), float(vals.get("progress_m", 0.1))
            wall_lo = tw - win_s * 1e9
            before = [x for x in tr if x["wall"] <= wall_lo]
            inwin = [x for x in tr if wall_lo < x["wall"] <= tw]
            res.applicable += 1
            if not inwin:
                res.bad(r, f"no truth samples in the {win_s:g} s before the stall")
                continue
            eu = lambda xs: min(dist_to_goal(r, x) for x in xs)
            gain_eu = (eu(before) if before else dist_to_goal(r, tr[0])) - eu(inwin)
            res.info.setdefault("straight_line_gain_m", []).append(round(gain_eu, 3))
            if r.has_xml:
                try:
                    pf = _path_field(r, prof)
                except SceneXmlError:
                    pf = None
            else:
                pf = None
            if pf is None:
                res.skip("stalled run without a scene.xml: only the straight-line distance can be measured")
                if gain_eu >= need:
                    res.info.setdefault("straight_line_gain_over_limit_no_scene", []).append(r.rel)
                continue
            pl = lambda xs: min(pf.left(x["x"], x["y"]) for x in xs)
            gain = (pl(before) if before else pf.left(tr[0]["x"], tr[0]["y"])) - pl(inwin)
            res.info.setdefault("path_gain_m", []).append(round(gain, 3))
            if gain >= need + PATH_TOL_M:
                res.bad(r, f"'stalled: {win_s:g} s without getting closer' but the true shortest way to the goal got {gain:.3f} m "
                           f"shorter in the window (limit {need} m); straight-line gain {gain_eu:.3f} m; the navigator's own figures: "
                           f"path_left {vals.get('path_left_m')} m, best_left {vals.get('best_left_m')} m")
            elif gain >= need:
                res.info.setdefault("path_gain_within_the_grid's_5_cm_tolerance_of_the_limit (not counted)", []).append((r.rel, round(gain, 3)))
            elif gain_eu >= need:
                res.info.setdefault("straight_line_gain_over_limit_but_path_gain_under", []).append((r.rel, round(gain_eu, 3), round(gain, 3)))
        else:
            vals = (e.get("decision") or {}).get("values") or {}
            win_s, mmax = float(vals.get("window_s", prof["stuck"]["window_s"])), float(vals.get("moved_max_m", prof["stuck"]["moved_max_m"]))
            seg = [x for x in tr if tw - win_s * 1e9 <= x["wall"] <= tw]
            res.applicable += 1
            if len(seg) < 2:
                res.bad(r, "no truth samples in the stuck window")
                continue
            disp = math.hypot(seg[-1]["x"] - seg[0]["x"], seg[-1]["y"] - seg[0]["y"])
            path = sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(seg, seg[1:]))
            res.info.setdefault("stuck_true_displacement_m", []).append(round(disp, 3))
            if disp > 2 * mmax:
                res.bad(r, f"'stuck: walking without moving' but the true trunk moved {disp:.3f} m (path {path:.3f} m) in the "
                           f"last {win_s:g} s; the stuck rule's own limit is {mmax} m")


def _timeout_checks(res, runs, prof):
    for r in runs:
        st = r.result
        if st["status"] != "timeout" or not r.truth:
            continue
        tr = r.truth
        res.applicable += 1
        lim = TIME_ALLOWED.get(r.challenge)
        why = st.get("why") or ""
        quoted = None
        try:
            quoted = float(why.split("limit of ")[1].split(" s")[0])
        except (IndexError, ValueError):
            pass
        span = tr[-1]["t"] - tr[0]["t"]
        if lim is not None and quoted is not None and abs(quoted - lim) > 1e-6:
            res.info.setdefault("timeout_limit_differs_from_challenge_table", []).append((r.rel, quoted, lim))
        use = quoted if quoted is not None else lim
        if use is None:
            res.skip("timeout with no limit known")
            continue
        if span < use - 3.0:
            res.bad(r, f"'timeout: limit {use:g} s' but the run's truth covers only {span:.1f} s")
        if dist_to_goal(r, tr[-1]) <= prof["reached_m"]:
            res.bad(r, f"'timeout' but the true trunk ended {dist_to_goal(r, tr[-1]):.3f} m from the goal, inside reached_m")
        res.info.setdefault("timeout_true_span_s", []).append((r.rel.split("/")[-2], round(span, 1)))


def _reached_claims(res, runs, prof):
    """A run that says it reached and is failed for being too far ('said reached 0.27 m from the goal (over 0.25 m)'): the number
    in the text is the true final distance."""
    for r in runs:
        if not r.truth:
            continue
        for f in r.result["failed"]:
            if f.startswith("said reached ") or "said reached" in f:
                try:
                    x = float(f.split("said reached ")[1].split(" m")[0])
                except (IndexError, ValueError):
                    continue
                res.applicable += 1
                d = dist_to_goal(r, r.truth[-1])
                if abs(d - x) > 0.0055:
                    res.bad(r, f"failed text says {x} m from the goal, the true final distance is {d:.3f} m")
                if d <= prof["reached_m"]:
                    res.bad(r, f"failed text says over {prof['reached_m']} m, the true final distance is {d:.3f} m")


def check_a4(runs, prof) -> Result:
    res = Result("A4", "the failure reason is what happened: stalled = true distance really not closer for 15 s; stuck = true "
                       "trunk really not moving; timeout = really out of time; 'said reached X m' = the true final distance")
    _stall_checks(res, runs, prof)
    _timeout_checks(res, runs, prof)
    _reached_claims(res, runs, prof)
    other = {}
    for r in runs:
        s = r.result["status"]
        if s not in ("reached", "stalled", "timeout"):
            other[s] = other.get(s, 0) + 1
    res.info["statuses_not_checked_here"] = other
    return res


def check_a5(runs, prof) -> Result:
    res = Result("A5", "a run whose simulator clock ran under 0.95 of real time has no verdict (pass null)")
    rtfs = []
    for r in runs:
        if not r.truth or len(r.truth) < 2:
            continue
        mine = clock_rtf(r.truth)
        rep = r.result.get("rtf")
        if mine is None:
            res.skip("truth log has no sim_time: the run's own rtf figure cannot be re-measured")
            if rep is not None and rep < 0.95:
                res.applicable += 1
                if r.result["pass"] is not None:
                    res.bad(r, f"result rtf {rep} under 0.95 but pass is {r.result['pass']!r}")
            continue
        rtfs.append(mine)
        slow = mine < 0.95 or (rep is not None and rep < 0.95)
        if rep is not None and abs(mine - rep) > 0.02:
            res.applicable += 1
            res.bad(r, f"result rtf {rep} but the truth log's sim clock over wall clock is {mine:.3f}")
        if slow:
            res.applicable += 1
            if r.result["pass"] is not None:
                res.bad(r, f"simulator clock {mine:.3f} (result says {rep}) under 0.95 but pass is {r.result['pass']!r}")
    # windowed, for information: the lowest rtf over any 5 s of wall time
    low = []
    for r in runs:
        tr = r.truth
        if len(tr) < 2 or tr[0]["sim"] is None:
            continue
        i = 0
        worst = None
        for j in range(len(tr)):
            while (tr[j]["wall"] - tr[i]["wall"]) / 1e9 > 5.0:
                i += 1
            w = (tr[j]["wall"] - tr[i]["wall"]) / 1e9
            if w >= 4.0:
                v = (tr[j]["sim"] - tr[i]["sim"]) / w
                worst = v if worst is None else min(worst, v)
        if worst is not None:
            low.append((worst, r.rel))
    res.info["runs_examined"] = len(rtfs)
    res.info["whole_run_rtf_min_max"] = (round(min(rtfs), 3), round(max(rtfs), 3)) if rtfs else None
    res.info["runs_with_whole_run_rtf_under_0.95"] = sum(1 for v in rtfs if v < 0.95)
    low.sort()
    res.info["lowest_5s_window_rtf (3 lowest)"] = [(round(v, 3), n) for v, n in low[:3]]
    res.info["runs_with_a_5s_window_under_0.95 (not a violation: the statement is about the run's clock)"] = sum(1 for v, _ in low if v < 0.95)
    return res


def check_a6(runs, prof) -> Result:
    res = Result("A6", "the room recorded (scene.json boxes) is the room simulated (scene.xml box geoms): position, half sizes, yaw")
    worst = {"pos": 0.0, "half": 0.0, "z": 0.0, "yaw_deg": 0.0}
    for r in runs:
        if not r.has_xml:
            res.skip("no scene.xml")
            continue
        sj = r.scene_json
        if sj is None:
            res.skip("no scene.json in the imported data")
            continue
        try:
            xml = room_boxes(r.boxes)
        except SceneXmlError as e:
            res.skip(f"scene.xml has a geom this check does not handle ({e})")
            continue
        res.applicable += 1
        rec = {b["name"]: b for b in sj["boxes"]}
        names_x = {b["name"] for b in xml}
        if names_x != set(rec):
            res.bad(r, f"box names differ: only in scene.xml {sorted(names_x - set(rec))}, only in scene.json {sorted(set(rec) - names_x)}")
        for b in xml:
            o = rec.get(b["name"])
            if o is None:
                continue
            pos = math.hypot(b["cx"] - o["cx"], b["cy"] - o["cy"])
            # half sizes may be swapped with a quarter-turn yaw; compare as sets of (hx, hy) after aligning yaw mod 90 degrees
            sq = abs(b["hx"] - b["hy"]) < 1e-3
            same = angle_diff_mod(b["yaw"], o["yaw"], math.pi) < math.radians(1)
            if same:
                dh = max(abs(b["hx"] - o["hx"]), abs(b["hy"] - o["hy"]))
                dyaw = math.degrees(angle_diff_mod(b["yaw"], o["yaw"], math.pi))
            else:
                dh = max(abs(b["hx"] - o["hy"]), abs(b["hy"] - o["hx"]))
                dyaw = math.degrees(angle_diff_mod(b["yaw"], o["yaw"] + math.pi / 2, math.pi))
            if sq:
                dyaw = min(dyaw, math.degrees(angle_diff_mod(b["yaw"], o["yaw"], math.pi / 2)))
            dz = max(abs(b["z0"] - o["z0"]), abs(b["z1"] - o["z1"]))
            worst["pos"], worst["half"], worst["z"], worst["yaw_deg"] = (max(worst["pos"], pos), max(worst["half"], dh),
                                                                         max(worst["z"], dz), max(worst["yaw_deg"], dyaw))
            if pos > 0.001:
                res.bad(r, f"box {b['name']}: centre differs by {pos * 1000:.1f} mm")
            if dh > 0.001:
                res.bad(r, f"box {b['name']}: half sizes differ by {dh * 1000:.1f} mm")
            if dz > 0.001:
                res.bad(r, f"box {b['name']}: z range differs by {dz * 1000:.1f} mm")
            if dyaw > 0.1:
                res.bad(r, f"box {b['name']}: yaw differs by {dyaw:.3f} deg")
        # the bounds the record states against the simulated geometry (information, not a violation: how `bounds` is drawn is not
        # in the statement)
    res.info["largest_difference_over_all_boxes"] = {k: round(v, 6) for k, v in worst.items()}
    return res


def run_all(raw_root, data_root, only=None, quiet=False):
    prof = profile()
    runs = discover(raw_root, data_root, only)
    return [f(runs, prof) for f in (check_a1, check_a1b, check_a2, check_a3, check_a4, check_a5, check_a6)], runs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default=str(DEFAULT_RAW))
    ap.add_argument("--data-root", default=str(DEFAULT_DATA))
    ap.add_argument("--only", default=None, help="only raw runs whose path (relative to the raw root) starts with this")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    results, runs = run_all(Path(a.raw_root), Path(a.data_root), a.only)
    print(f"group A over {len(runs)} runs under {a.raw_root}" + (f" (only {a.only})" if a.only else ""))
    print_results(results, a.json)
    return 1 if any(r.violations for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
