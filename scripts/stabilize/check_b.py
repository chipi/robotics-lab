"""STABILIZE group B: touches and proximity alerts, checked against truth.jsonl, scene.xml and (for touches) MuJoCo.

    nice apps/observatory/.venv/bin/python scripts/stabilize/check_b.py [--raw-root R] [--data-root D] [--only PREFIX]
                                                                       [--repose-dir DIR] [--json out]

`--repose-dir` holds the files b1_repose.py wrote (it needs a venv with mujoco; this script does not). Exit 1 on any BROKEN.
Nothing from outpost_runner, the observatory or duck_lab is used (see common.py).
"""
import argparse
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (DEFAULT_DATA, DEFAULT_RAW, Result, SceneXmlError, discover, nearest_obstacle, obstacles, print_results, profile)

DIST_TOL_M = 0.0015      # distances in result.json and the record are rounded to 0.1 to 1 mm
REPOSE_MIN_M = 0.001     # a re-posed penetration smaller than this is inside the pose's own error (0.1 mm rounding, backlash hinges at 0)
T_TOL_S = 0.0025         # truth t is rounded to 1 ms
POSE_ROUND_M = 0.0001    # truth.jsonl's pose is rounded to 0.1 mm, so a distance read from it is off by up to that much
GAP_S = 0.5              # the evaluator's own debounce, read in evaluator.py/contact.py (ONSET_GAP_S): out this long ends an alert
LAG_TOL_S = 0.15         # an event on the record's clock may trail the true crossing by this much (one and a half navigator ticks)


def alert_of(run, prof):
    a = run.result.get("alert_m")
    return (a, "result") if a is not None else (prof["radius_m"], "profile footprint.radius_m (the run has no alert_m)")


def trace(run):
    """Per truth sample: (distance from the trunk centre to the nearest obstacle outline, that obstacle's name)."""
    if getattr(run, "_trace", None) is None:
        obs = obstacles(run.boxes)
        run._trace = [nearest_obstacle(x["x"], x["y"], obs) for x in run.truth]
    return run._trace


def episodes(run, alert, gap_s=0.0):
    """Stretches of consecutive truth samples with the distance under `alert`: dicts with the first sample inside (i0), the first
    sample outside after it (i1, or None at the end of the run), the closest distance, the number of samples inside (n) and the
    number of samples outside that the stretch spans (outside). With gap_s > 0, two stretches whose gap (from the first sample
    outside to the next inside) is shorter than gap_s are one episode."""
    tr = trace(run)
    ts = [x["t"] for x in run.truth]
    out, i = [], 0
    n = len(tr)
    while i < n:
        if tr[i][0] < alert:
            j = i
            while j < n and tr[j][0] < alert:
                j += 1
            seg = tr[i:j]
            k = min(range(len(seg)), key=lambda q: seg[q][0])
            cur = {"i0": i, "i1": j if j < n else None, "min_d": seg[k][0], "min_name": seg[k][1], "n": j - i, "outside": 0}
            prev = out[-1] if out else None
            if prev is not None and gap_s > 0 and ts[i] - ts[prev["i1"]] < gap_s:
                prev["outside"] += i - prev["i1"]
                prev["i1"] = cur["i1"]
                prev["n"] += cur["n"]
                if cur["min_d"] < prev["min_d"]:
                    prev["min_d"], prev["min_name"] = cur["min_d"], cur["min_name"]
            else:
                out.append(cur)
            i = j
        else:
            i += 1
    return out


def rec_time(run, sample) -> float:
    return (sample["wall"] - run.started_ns()) / 1e9


def check_b3(runs, prof, sid="B3", window=False) -> Result:
    """window=True restricts the true minimum to the first result.json truth_samples samples (the part of the log the evaluator was given);
    the saved truth.jsonl is often 12 to 40 samples longer."""
    res = Result(sid, "result.json min_clearance_m (and `nearest`) is the true closest trunk-centre distance to an obstacle outline over "
                      + ("the first `truth_samples` samples of truth.jsonl (the window the evaluator had)" if window else "all of truth.jsonl"))
    worst = 0.0
    tail_closer = 0
    for r in runs:
        if not r.has_xml or r.result.get("min_clearance_m") is None:
            res.skip("no scene.xml or no min_clearance_m")
            continue
        try:
            tr = trace(r)
        except SceneXmlError as e:
            res.skip("scene.xml has a geom this check does not handle")
            continue
        res.applicable += 1
        n = r.result.get("truth_samples")
        if window and n is not None and n < len(tr):
            tail_closer += 1 if min(tr[n:])[0] < min(tr[:n])[0] - DIST_TOL_M else 0
            tr = tr[:n]
        d, name = min(tr)
        mc = r.result["min_clearance_m"]
        worst = max(worst, abs(d - mc))
        if abs(d - mc) > DIST_TOL_M:
            res.bad(r, f"min_clearance_m {mc} but the true closest distance is {d:.4f} m (to {name})")
        if r.result.get("nearest") != name:
            # a tie between two outlines is not a disagreement: the named one must be as close as the closest, at that sample
            k = min(range(len(tr)), key=lambda q: tr[q][0])
            named = [b for b in obstacles(r.boxes) if b["name"] == r.result.get("nearest")]
            dn = nearest_obstacle(r.truth[k]["x"], r.truth[k]["y"], named)[0] if named else math.inf
            if dn - d > DIST_TOL_M:
                res.bad(r, f"nearest is {r.result.get('nearest')} ({dn:.4f} m there) but the closest outline is {name} ({d:.4f} m)")
    res.info["largest_difference_m"] = round(worst, 5)
    res.info["runs_examined"] = len(runs)
    if window:
        res.info["runs where the samples after the window are closer than anything inside it (by more than 1.5 mm)"] = tail_closer
    return res


def check_b2_result(runs, prof) -> Result:
    res = Result("B2r", "result.json proximity {t, obstacle, clearance_m} and proximity_samples are the true first alert entry and the number of "
                        "samples inside the alert distance")
    srcs = {}
    for r in runs:
        if not r.has_xml or "proximity" not in r.result:
            res.skip("no scene.xml or no proximity figure")
            continue
        if r.result.get("alert_m") is None:
            res.skip("run has no alert_m: it predates the alert distance (the evaluator then used the footprint radius, with its own timing)")
            continue
        try:
            alert, src = alert_of(r, prof)
            eps = episodes(r, alert)
        except SceneXmlError:
            res.skip("scene.xml has a geom this check does not handle")
            continue
        srcs[src] = srcs.get(src, 0) + 1
        res.applicable += 1
        if abs(alert - prof["alert_m"]) > 1e-9:
            res.bad(r, f"the run's alert_m is {alert} but the profile's footprint.alert_m is {prof['alert_m']}")
        inside = sum(e["n"] for e in eps)
        # truth.jsonl rounds the pose to 0.1 mm: a sample that close to alert_m may sit on either side of it for the evaluator, which read it unrounded
        edge = sum(1 for d, _ in trace(r) if abs(d - alert) <= POSE_ROUND_M)
        pr = r.result["proximity"]
        n = r.result.get("proximity_samples")
        if n is None or not inside - edge <= n <= inside + edge:
            res.bad(r, f"proximity_samples {n} but {inside} truth samples are inside {alert} m, {edge} of them or beside them within the file's "
                       f"0.1 mm rounding (alert from {src})")
        elif n != inside:
            res.info["proximity_samples off by samples within the file's 0.1 mm rounding of alert_m"] = res.info.get(
                "proximity_samples off by samples within the file's 0.1 mm rounding of alert_m", 0) + 1
        if not eps:
            if pr is not None:
                res.bad(r, f"proximity {pr} but the true trunk never came within {alert} m")
            continue
        if pr is None:
            res.bad(r, f"no proximity but the true trunk was inside {alert} m in {len(eps)} stretches (closest {min(e['min_d'] for e in eps):.4f})")
            continue
        s = r.truth[eps[0]["i0"]]
        d, name = trace(r)[eps[0]["i0"]]
        if abs(pr["t"] - s["t"]) > T_TOL_S:
            res.bad(r, f"proximity t {pr['t']} but the first sample inside is at truth t {s['t']}")
        if pr["obstacle"] != name:
            res.bad(r, f"proximity obstacle {pr['obstacle']} but the nearest at the first sample inside is {name}")
        if abs(pr["clearance_m"] - d) > DIST_TOL_M:
            res.bad(r, f"proximity clearance {pr['clearance_m']} but the true distance at that sample is {d:.4f}")
    res.info["alert distance source"] = srcs
    return res


def _parse_values(v):
    return v.get("phase"), v


def check_b2_record(runs, prof, gap_s=0.5, sid="B2", clock=False) -> Result:
    res = Result(sid, "the record's alert enter/exit events (proximity_alert anomalies) happen when the true trunk centre crosses "
                       "alert_m from the nearest box outline: the stated truth time, obstacle and distance, and the record's own time "
                       f"(stretches closer than {gap_s:g} s merged)")
    lags = {"enter": [], "exit": []}
    for r in runs:
        if not r.has_xml or r.record is None:
            res.skip("no scene.xml or no record")
            continue
        al = r.alerts()
        try:
            alert, src = alert_of(r, prof)
            eps = episodes(r, alert, gap_s)
        except SceneXmlError:
            res.skip("scene.xml has a geom this check does not handle")
            continue
        if not al:
            continue    # absence is B4's
        res.applicable += 1
        enters = [(t, v) for t, v in al if v.get("phase") == "enter"]
        exits = [(t, v) for t, v in al if v.get("phase") == "exit"]
        if len(enters) != len(eps):
            res.bad(r, f"{len(enters)} enter events for {len(eps)} true stretches inside {alert} m")
        for q, (t, v) in enumerate(enters[:len(eps)]):
            e = eps[q]
            s = r.truth[e["i0"]]
            d, name = trace(r)[e["i0"]]
            if abs(v.get("truth_t", -9) - s["t"]) > T_TOL_S:
                res.bad(r, f"enter #{q}: truth_t {v.get('truth_t')} but the true trunk first came inside {alert} m at truth t {s['t']}")
            if v.get("obstacle") != name:
                res.bad(r, f"enter #{q}: obstacle {v.get('obstacle')} but the nearest outline at that sample is {name}")
            if abs(v.get("clearance_m", 9) - d) > DIST_TOL_M:
                res.bad(r, f"enter #{q}: clearance {v.get('clearance_m')} but the true distance at that sample is {d:.4f}")
            if abs(v.get("alert_m", alert) - alert) > 1e-9:
                res.bad(r, f"enter #{q}: alert_m {v.get('alert_m')} but the run's is {alert}")
            lag = t - rec_time(r, s)
            lags["enter"].append((round(lag, 3), r.rel))
            if clock and abs(lag) > LAG_TOL_S:
                res.bad(r, f"enter #{q}: the event is at record t {t} but the true crossing (sample wall clock) is at record t {rec_time(r, s):.3f}: {lag:+.3f} s")
        closed = [e for e in eps if e["i1"] is not None]
        if len(exits) != len(closed):
            res.bad(r, f"{len(exits)} exit events for {len(closed)} true stretches that ended inside the run")
        for q, (t, v) in enumerate(exits[:len(closed)]):
            e = closed[q]
            s = r.truth[e["i1"]]
            d, name = trace(r)[e["i1"]]
            if abs(v.get("truth_t", -9) - s["t"]) > T_TOL_S:
                res.bad(r, f"exit #{q}: truth_t {v.get('truth_t')} but the true trunk first got outside {alert} m at truth t {s['t']}")
            if abs(v.get("clearance_m", 9) - d) > DIST_TOL_M:
                res.bad(r, f"exit #{q}: clearance {v.get('clearance_m')} but the true distance at that sample is {d:.4f}")
            if abs(v.get("min_clearance_m", 9) - e["min_d"]) > DIST_TOL_M:
                res.bad(r, f"exit #{q}: min_clearance {v.get('min_clearance_m')} but the true closest of that stretch is {e['min_d']:.4f}")
            if v.get("obstacle") != e["min_name"] and v.get("obstacle") != name:
                res.bad(r, f"exit #{q}: obstacle {v.get('obstacle')} is neither the closest ({e['min_name']}) nor the nearest at exit ({name})")
            lag = t - rec_time(r, s)
            lags["exit"].append((round(lag, 3), r.rel))
            if clock and abs(lag) > LAG_TOL_S:
                res.bad(r, f"exit #{q}: the event is at record t {t} but the true crossing (sample wall clock) is at record t {rec_time(r, s):.3f}: {lag:+.3f} s")
    res.info["event_time_minus_true_crossing_s (record clock)"] = lags
    if clock:
        # this variant reports only the event's own time on the record's clock; the stated truth fields are the plain variant's
        res.violations = [v for v in res.violations if "record t" in v]
    return res


def check_b4(runs, prof, gap_s=0.5, sid="B4") -> Result:
    res = Result(sid, "no alert is missing: every true stretch inside alert_m has an enter and (if it ended) an exit in the record; "
                       f"no enter/exit without a stretch (stretches closer than {gap_s:g} s merged)")
    old = 0
    for r in runs:
        if not r.has_xml or r.record is None:
            res.skip("no scene.xml or no record")
            continue
        try:
            alert, src = alert_of(r, prof)
            eps = episodes(r, alert, gap_s)
        except SceneXmlError:
            res.skip("scene.xml has a geom this check does not handle")
            continue
        al = r.alerts()
        if not r.current_format():
            if eps and not al:
                old += 1
            continue
        res.applicable += 1
        enters = [v for _, v in al if v.get("phase") == "enter"]
        exits = [v for _, v in al if v.get("phase") == "exit"]
        closed = [e for e in eps if e["i1"] is not None]
        if len(enters) != len(eps):
            res.bad(r, f"{len(eps)} true stretches inside {alert} m (closest {min([e['min_d'] for e in eps] or [0]):.4f}) but {len(enters)} enter events")
        if len(exits) != len(closed):
            res.bad(r, f"{len(closed)} true stretches that ended but {len(exits)} exit events")
    res.info["older_records_(before_the_2026-12-03_importer)_with_a_true_stretch_and_no_alert_events"] = old
    return res


# ---- B1: touches --------------------------------------------------------------------------------------------------------

CONTACT_RE = re.compile(r"contact at ([\d.]+) s: (\w+) into (\w+), ([\d.]+) mm deep(?:; deepest (\w+) into (\w+), ([\d.]+) mm at ([\d.]+) s)?"
                        r" \(the simulator, in (\d+) samples of")


def sim_touches(run):
    """The simulator's list from truth.jsonl, on the truth clock: per truth sample the touches it listed; first, deepest."""
    tr = run.truth
    hit = [(x, x["touches"]) for x in tr if x["touches"]]
    first = deepest = None
    for x, ts in hit:
        for t in ts:
            # first_t / last_t are simulator seconds; the sample's own sim and truth clocks give the offset
            off = x["t"] - x["sim"]
            tt = t["first_t"] + off
            if first is None or tt < first[0] - 1e-9:
                first = (tt, t["part"], t["other"], t["depth_m"])
            if deepest is None or t["depth_m"] > deepest[3]:
                deepest = (t["last_t"] + off, t["part"], t["other"], t["depth_m"])
    pairs = sorted({(t["part"], t["other"]) for _, ts in hit for t in ts})
    return {"samples": len(hit), "first": first, "deepest": deepest, "pairs": pairs}


def check_b1(runs, prof, repose=None) -> Result:
    res = Result("B1", "every touch the simulator listed (truth.jsonl) is in the record at the right time, part and obstacle; and MuJoCo "
                       "finds no touch the simulator did not list")
    n_with = 0
    submm = listed_deep = confirmed_total = 0
    for r in runs:
        if r.record is None:
            res.skip("no imported record")
            continue
        st = sim_touches(r)
        j = r.evaluated()
        raw = (j[1].get("raw") if j else None) or {}
        text = (j[1].get("text") if j else "") or ""
        contact_events = [p for _, p in r.record_events("contact")]
        res.applicable += 1
        if st["samples"] == 0:
            n_with += 0
            # nothing listed: the record must name no touch
            if CONTACT_RE.search(text) or raw.get("contacts") or contact_events:
                res.bad(r, f"[invented] the simulator listed no touch but the record has one: {text[:120]!r} {raw.get('contacts')}")
        else:
            n_with += 1
            m = CONTACT_RE.search(text)
            if not m and not raw.get("contacts") and not contact_events:
                res.bad(r, f"[absent] the simulator listed touches in {st['samples']} samples (first {st['first']}) but the record names none")
            elif m:
                t0, part, obst, depth_mm = float(m[1]), m[2], m[3], float(m[4])
                f = st["first"]
                timed = r.truth_has_t
                if (timed and abs(t0 - f[0]) > 0.03) or part != f[1] or obst != f[2] or abs(depth_mm / 1000 - f[3]) > 0.0006:
                    res.bad(r, f"[first] first touch: record says {t0} s {part} into {obst} {depth_mm} mm; the simulator's list says "
                               f"{f[0]:.3f} s {f[1]} into {f[2]} {f[3] * 1000:.2f} mm")
                if m[5]:
                    dp = st["deepest"]
                    if m[5] != dp[1] or m[6] != dp[2] or abs(float(m[7]) / 1000 - dp[3]) > 0.0006 or (timed and abs(float(m[8]) - dp[0]) > 0.03):
                        res.bad(r, f"[deepest] deepest touch: record says {m[5]} into {m[6]} {m[7]} mm at {m[8]} s; the simulator's list says "
                                   f"{dp[1]} into {dp[2]} {dp[3] * 1000:.2f} mm at {dp[0]:.3f} s")
                elif st["deepest"] and (st["deepest"][1], st["deepest"][2]) != (f[1], f[2]) and st["deepest"][3] > f[3] + 0.0006:
                    res.bad(r, "[deepest] a deeper touch by another part exists in the simulator's list and the record names only the first")
                if int(m[9]) != st["samples"]:
                    res.bad(r, f"[count] record says {m[9]} samples with a touch; truth.jsonl has {st['samples']}")
                named = {(part, obst)} | ({(m[5], m[6])} if m[5] else set())
                missing = [p for p in st["pairs"] if p not in named]
                if missing:
                    res.bad(r, f"[pairs] the simulator listed {len(st['pairs'])} part/obstacle pairs {st['pairs']}; the record names only {sorted(named)}: "
                               f"missing {missing}")
        # MuJoCo: a penetration at a posed sample that the simulator's list does not have
        if repose is not None:
            rp = repose.get(r.rel)
            if rp is None or "error" in rp:
                res.skip("no MuJoCo re-pose for this run" if rp is None else "MuJoCo re-pose failed for this run")
                continue
            by_wall = {x["wall"]: k for k, x in enumerate(r.truth)}
            for k, x in enumerate(r.truth):
                if any(t["depth_m"] >= REPOSE_MIN_M for t in x["touches"]):
                    listed_deep += 1
                    near = [p for p in rp["penetrating"] if abs(p["wall"] - x["wall"]) <= 0.06e9]
                    if any(q[2] >= 0.0003 for p in near for q in p["pairs"]):
                        confirmed_total += 1
            for pen in rp["penetrating"]:
                k = by_wall.get(pen["wall"])
                biggest = max(p[2] for p in pen["pairs"])
                if k is None:
                    res.bad(r, f"re-pose sample at wall {pen['wall']} is not in truth.jsonl")
                    continue
                if biggest < REPOSE_MIN_M:
                    submm += 1
                    continue
                around = r.truth[max(0, k - 1):k + 2]
                if not any(y["touches"] for y in around):
                    res.bad(r, f"[mujoco] MuJoCo finds {pen['pairs'][0][0]} {biggest * 1000:.2f} mm into {pen['pairs'][0][1]} at truth t "
                               f"{r.truth[k]['t']} and the simulator's list has no touch in that sample or the one either side")
    res.info["runs_with_a_simulator_touch"] = n_with
    if repose is not None:
        res.info["mujoco penetrations under 1 mm not counted (the re-pose lacks the backlash hinges and rounds poses to 0.1 mm)"] = submm
        res.info["simulator-listed touches of 1 mm or more (samples) / of those MuJoCo also finds within a sample (0.3 mm or more)"] = f"{listed_deep} / {confirmed_total}"
    res.info["contact_events_in_any_record"] = sum(len(r.record_events("contact")) for r in runs if r.record)
    return res


def load_repose(d):
    import json
    out = {}
    if d:
        for p in Path(d).glob("*.json"):
            j = json.loads(p.read_text())
            out[j["rel"]] = j
    return out


def run_all(raw_root, data_root, only=None, repose_dir=None):
    prof = profile()
    runs = discover(raw_root, data_root, only)
    repose = load_repose(repose_dir) if repose_dir else None
    return [check_b1(runs, prof, repose), check_b2_result(runs, prof), check_b2_record(runs, prof, GAP_S, "B2"), check_b3(runs, prof),
            check_b3(runs, prof, "B3-window", True), check_b4(runs, prof, GAP_S, "B4"), check_b2_record(runs, prof, GAP_S, "B2-clock", clock=True),
            check_b2_record(runs, prof, 0.0, "B2-literal"), check_b4(runs, prof, 0.0, "B4-literal")], runs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default=str(DEFAULT_RAW))
    ap.add_argument("--data-root", default=str(DEFAULT_DATA))
    ap.add_argument("--only", default=None)
    ap.add_argument("--repose-dir", default=None)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    results, runs = run_all(Path(a.raw_root), Path(a.data_root), a.only, a.repose_dir)
    print(f"group B over {len(runs)} runs under {a.raw_root}" + (f" (only {a.only})" if a.only else ""))
    print_results(results, a.json)
    return 1 if any(r.violations for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
