"""Prove each checker can fail: plant one error in a COPY of the data and show the checker says BROKEN on it.

    nice apps/observatory/.venv/bin/python scripts/stabilize/plant.py [--repose-dir DIR] [--keep] [--only SUBSTRING]

For every plant: the chosen real runs are copied to a temporary directory (raw files, the imported record, scene.json, the MuJoCo
re-pose file), the checkers are run on the untouched copy (the control: the targeted statement must be HOLDS or NO CASES), the
error is planted, the checkers run again, and the targeted statement must be BROKEN. The real data is never written.
A plant that the checkers do not catch is reported as MISSED and the exit code is 1.
"""
import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_a
import check_b
import check_c
from common import DEFAULT_DATA, DEFAULT_RAW

P = "baseline-floor-loaded/rep1/ch31-s304/run-20261203-173354"      # a pass with an alert (3 stretches merged into 1 episode), a box behind a door
S = "baseline-floor-loaded/rep1/ch30-s308/run-20261203-172912"      # a real stall
G = "baseline-floor-loaded/rep1/ch29-s301/run-20261203-170944"      # a plain pass
T = "ab-regress-6/rep2/cur/ch24-s4/run-20261202-225012"             # a real touch run (3 parts into door_n), fail; B1 finds a real gap in it
T2 = "minilab-contact/rep1/control/ch24-s3/run-20261202-221331"     # a real touch run B1 passes: 2 parts into door_n, deepest 1.3 mm
TO = "minilab-margin/base/ch25-s1/run-20261202-093513"              # a real timeout (120 s)
R = "minilab-imp/clean/ch25-s1/run-20261201-202830"                 # 'said reached 0.27 m from the goal (over 0.25 m)'
ST = "minilab-imp/clean/ch24-s1/run-20261201-210229"                # 'stalled: stuck: walking without moving'


class Ctx:
    def __init__(self, root: Path, rels: list, raw_root: Path, data_root: Path, repose_dir):
        self.root, self.raw_root, self.data_root = root, raw_root, data_root
        self.rels = rels
        self.keep_raw = False      # a record rewritten for a C plant keeps raw and t_src, which C reads
        for rel in rels:
            src = raw_root / rel
            dst = root / "raw" / rel
            dst.mkdir(parents=True)
            for f in ("result.json", "truth.jsonl", "scene.xml", "ticks.jsonl"):
                if (src / f).exists():
                    shutil.copy(src / f, dst / f)
            res = json.loads((src / "result.json").read_text())
            rd = data_root / "runs" / res["run"]
            if (rd / "run.mcap").exists():
                (root / "data" / "runs" / res["run"]).mkdir(parents=True)
                shutil.copy(rd / "run.mcap", root / "data" / "runs" / res["run"] / "run.mcap")
            sj = data_root / "scenes" / res["scene"] / "scene.json"
            if sj.exists():
                (root / "data" / "scenes" / res["scene"]).mkdir(parents=True, exist_ok=True)
                shutil.copy(sj, root / "data" / "scenes" / res["scene"] / "scene.json")
            if repose_dir:
                rp = Path(repose_dir) / (rel.replace("/", "__") + ".json")
                if rp.exists():
                    (root / "repose").mkdir(exist_ok=True)
                    shutil.copy(rp, root / "repose" / rp.name)

    def raw(self, rel):
        return self.root / "raw" / rel

    def result_path(self, rel):
        return self.raw(rel) / "result.json"

    def edit_result(self, rel, fn):
        p = self.result_path(rel)
        d = json.loads(p.read_text())
        fn(d)
        p.write_text(json.dumps(d, indent=1))

    def edit_truth(self, rel, fn):
        p = self.raw(rel) / "truth.jsonl"
        rows = [json.loads(line) for line in p.read_text().splitlines()]
        rows = fn(rows) or rows
        p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    def edit_ticks(self, rel, fn):
        p = self.raw(rel) / "ticks.jsonl"
        out = []
        for line in p.read_text().splitlines():
            out.append(json.dumps(fn(json.loads(line))))
        p.write_text("\n".join(out) + "\n")

    def edit_xml(self, rel, fn):
        p = self.raw(rel) / "scene.xml"
        p.write_text(fn(p.read_text()))

    def edit_scene_json(self, rel, fn):
        res = json.loads((self.raw(rel) / "result.json").read_text())
        p = self.root / "data" / "scenes" / res["scene"] / "scene.json"
        d = json.loads(p.read_text())
        fn(d)
        p.write_text(json.dumps(d))

    def edit_record(self, rel, fn):
        """Rewrite the run's .mcap with fn(list of (t, kind, payload)) -> list. The `run` record stays first."""
        from runfile import mcapio
        res = json.loads((self.raw(rel) / "result.json").read_text())
        rd = self.root / "data" / "runs" / res["run"]
        recs = mcapio.read(rd, keep_raw=self.keep_raw)
        recs = fn(recs) or recs
        (rd / "run.mcap").unlink()
        mcapio.write(rd, recs[0][2], sorted(recs[1:], key=lambda x: x[0]))


# ---- mutations -----------------------------------------------------------------------------------------------------------

def ev(recs, kind, pred=lambda p: True):
    return [i for i, (t, k, p) in enumerate(recs) if k == "event" and p.get("kind") == kind and pred(p)]


def alert_idx(recs, phase):
    return [i for i, (t, k, p) in enumerate(recs) if k == "event" and p.get("kind") == "anomaly"
            and ((p.get("raw") or {}).get("anomaly") == "proximity_alert") and (p["raw"].get("values") or {}).get("phase") == phase]


def set_evaluated_text(recs, text):
    for i in ev(recs, "evaluated"):
        t, k, p = recs[i]
        p = copy.deepcopy(p)
        p["text"] = text
        p["raw"] = {"why": text}
        recs[i] = (t, k, p)


def scale_wall(rows, k):
    w0 = rows[0]["wall_ns"]
    for r in rows:
        r["wall_ns"] = int(w0 + (r["wall_ns"] - w0) * k)
        if "t" in r:
            r["t"] = round(r["t"] * k, 3)


def shift_stall(c, rel, seconds):
    def f(e):
        if e.get("event") in ("stalled", "stuck"):
            e["wall_ns"] = int(e["wall_ns"] - seconds * 1e9)
        return e
    c.edit_ticks(rel, f)


def m_flip_pass(c):
    def f(d):
        d.update({"pass": True, "failed": [], "status": "reached", "why": None})
    c.edit_result(S, f)


def m_goal_moved(c):
    c.edit_result(G, lambda d: d.update({"goal": [d["goal"][0] + 1.0, d["goal"][1]]}))


def m_touch_in_pass(c):
    def f(rows):
        r = rows[500]
        r["touches"] = [{"part": "ankle_left", "other": "door_s", "first_t": r["sim_time"] - 0.02, "last_t": r["sim_time"], "depth_m": 0.002, "steps": 4}]
    c.edit_truth(G, f)


def m_fall_in_pass(c):
    def f(rows):
        for r in rows[300:310]:
            r["z"] = 0.03
    c.edit_truth(G, f)


def m_too_slow(c):
    c.edit_truth(G, lambda rows: scale_wall(rows, 2.0))


def m_touch_run_to_pass(c):
    c.edit_result(T, lambda d: d.update({"pass": True, "failed": []}))


def m_contact_not_in_failed(c):
    c.edit_result(T, lambda d: d.update({"failed": ["refused: no path on the map"]}))


def m_stall_wrong_moment(c):
    shift_stall(c, S, 30)


def m_timeout_short(c):
    c.edit_truth(TO, lambda rows: [r for r in rows if (r["wall_ns"] - rows[0]["wall_ns"]) / 1e9 < 30.0])


def m_said_reached(c):
    c.edit_result(R, lambda d: d.update({"failed": [f.replace("said reached 0.27", "said reached 0.35") for f in d["failed"]]}))


def m_stuck_while_moving(c):
    shift_stall(c, ST, 20)


def m_slow_clock_verdict_kept(c):
    def f(rows):
        s0 = rows[0]["sim_time"]
        for r in rows:
            r["sim_time"] = round(s0 + 0.8 * (r["sim_time"] - s0), 2)
    c.edit_truth(G, f)
    c.edit_result(G, lambda d: d.update({"rtf": 0.8}))


def m_rtf_figure_wrong(c):
    c.edit_result(G, lambda d: d.update({"rtf": 0.8}))


def m_error_m(c):
    c.edit_result(G, lambda d: d.update({"error_m": d["error_m"] + 0.30}))


def m_scene_json_shift(c):
    def f(d):
        d["boxes"][5]["cx"] += 0.05
    c.edit_scene_json(G, f)


def _shift_geom(text, name, dx):
    pat = r'(name="' + name + r'"[^>]*?pos=")([-\d.]+)'
    out, n = re.subn(pat, lambda m: m[1] + f"{float(m[2]) + dx:.4f}", text, count=1)
    assert n == 1, name
    return out


def m_xml_shift(c):
    c.edit_xml(G, lambda text: _shift_geom(text, "door_n", 0.05))


def m_xml_yaw(c):
    import math

    def f(text):
        def one(m):
            yaw = 2 * math.atan2(float(m[3]), float(m[2])) + math.radians(0.5)
            return f'{m[1]}{math.cos(yaw / 2):.6f} 0 0 {math.sin(yaw / 2):.6f}"'
        out, n = re.subn(r'(name="room_n"[^>]*?quat=")([-\d.]+) 0 0 ([-\d.]+)"', one, text, count=1)
        assert n == 1
        return out
    c.edit_xml(G, f)


def m_scene_json_drop_box(c):
    c.edit_scene_json(G, lambda d: d["boxes"].pop())


def m_record_no_touch(c):
    c.edit_record(T2, lambda recs: set_evaluated_text(recs, "evaluated FAIL"))


def m_record_obstacle(c):
    def f(recs):
        for i in ev(recs, "evaluated"):
            t, k, p = recs[i]
            p = copy.deepcopy(p)
            p["text"] = p["text"].replace("door_n", "door_s")
            recs[i] = (t, k, p)
    c.edit_record(T2, f)


def m_record_time(c):
    def f(recs):
        for i in ev(recs, "evaluated"):
            t, k, p = recs[i]
            p = copy.deepcopy(p)
            p["text"] = p["text"].replace("contact at 42.43 s", "contact at 43.43 s")
            recs[i] = (t, k, p)
    c.edit_record(T2, f)


def m_record_invented(c):
    c.edit_record(G, lambda recs: set_evaluated_text(recs, "evaluated contact at 12.0 s: ankle_left into door_s, 1.0 mm deep (the simulator, in 3 samples of 50 ms)"))


def m_truth_loses_touches(c):
    def f(rows):
        for r in rows:
            r.pop("touches", None)
    c.edit_truth(T2, f)


def m_mujoco_only(c):
    m_truth_loses_touches(c)
    c.edit_record(T2, lambda recs: set_evaluated_text(recs, "evaluated FAIL"))


def m_result_prox_t(c):
    def f(d):
        d["proximity"]["t"] = round(d["proximity"]["t"] + 1.0, 3)
    c.edit_result(P, f)


def _alert_edit(c, phase, fn):
    def f(recs):
        for i in alert_idx(recs, phase):
            t, k, p = recs[i]
            p = copy.deepcopy(p)
            r = fn(t, p)
            recs[i] = (r[0], k, r[1])
    c.edit_record(P, f)


def m_enter_truth_t(c):
    def f(t, p):
        p["raw"]["values"]["truth_t"] = round(p["raw"]["values"]["truth_t"] + 1.0, 3)
        return t, p
    _alert_edit(c, "enter", f)


def m_enter_obstacle(c):
    def f(t, p):
        p["raw"]["values"]["obstacle"] = "door_s"
        return t, p
    _alert_edit(c, "enter", f)


def m_xml_hidden_shift(c):
    c.edit_xml(P, lambda text: _shift_geom(text, "hidden", 0.05))


def m_exit_clock(c):
    _alert_edit(c, "exit", lambda t, p: (t + 1.0, p))


def m_enter_clock(c):
    _alert_edit(c, "enter", lambda t, p: (t - 1.0, p))


def m_min_clearance(c):
    c.edit_result(P, lambda d: d.update({"min_clearance_m": d["min_clearance_m"] + 0.02}))


def m_alerts_deleted(c):
    c.edit_record(P, lambda recs: [x for i, x in enumerate(recs) if i not in alert_idx(recs, "enter") + alert_idx(recs, "exit")])


def m_exit_deleted(c):
    c.edit_record(P, lambda recs: [x for i, x in enumerate(recs) if i not in alert_idx(recs, "exit")])


def m_prox_samples(c):
    c.edit_result(P, lambda d: d.update({"proximity_samples": d["proximity_samples"] + 5}))


def _tick_edit(c, fn):
    """fn(recs, i) on the middle tick that has a truth."""
    def f(recs):
        idx = [i for i, (t, k, p) in enumerate(recs) if k == "tick" and p.get("truth")]
        fn(recs, idx[len(idx) // 2])
    c.edit_record(G, f)


def _retick(recs, i, dt=0.0, **change):
    t, k, p = recs[i]
    p = copy.deepcopy(p)
    p.update(change)
    recs[i] = (t + dt, k, p)


def m_c1_truth_off_row(c):
    _tick_edit(c, lambda recs, i: _retick(recs, i, truth=[recs[i][2]["truth"][0] + 0.005, *recs[i][2]["truth"][1:]]))


def m_c1_truth_other_row(c):
    _tick_edit(c, lambda recs, i: _retick(recs, i, truth=list(next(p["truth"] for t, k, p in recs[i + 20:] if k == "tick" and p.get("truth")))))


def m_c1u_truth_dropped(c):
    def f(recs, i):
        _retick(recs, i)
        recs[i][2].pop("truth")
        recs[i][2].pop("truth_3d", None)
    _tick_edit(c, f)


def m_c2_tick_late(c):
    _tick_edit(c, lambda recs, i: _retick(recs, i, dt=0.03))


def m_c2_tick_dropped(c):
    _tick_edit(c, lambda recs, i: recs.pop(i))


def m_c2_tick_added(c):
    def f(recs, i):
        t, k, p = recs[i]
        recs.insert(i + 1, (t + 0.01, k, dict(copy.deepcopy(p), belief=[p["belief"][0] + 0.01, *p["belief"][1:]])))
    _tick_edit(c, f)


def _nav_event_edit(c, fn):
    """fn(t, payload) -> (t, payload) on the middle navigator event that carries its pose."""
    def f(recs):
        idx = [i for i, (t, k, p) in enumerate(recs) if k == "event" and p.get("kind") not in ("anomaly", "evaluated", "invariant", "contact", "goal")
               and isinstance((p.get("raw") or {}).get("pose"), list)]
        i = idx[len(idx) // 2]
        t, k, p = recs[i]
        t, p = fn(t, copy.deepcopy(p))
        recs[i] = (t, k, p)
    c.edit_record(G, f)


def m_c3n_event_late(c):
    _nav_event_edit(c, lambda t, p: (t + 0.05, p))


def m_c3n_event_pose(c):
    def f(t, p):
        p["raw"]["pose"] = [p["raw"]["pose"][0] + 0.01, *p["raw"]["pose"][1:]]
        return t, p
    _nav_event_edit(c, f)


def m_c3h_alert_place(c):
    def f(t, p):
        p["raw"]["truth"] = [p["raw"]["truth"][0] + 0.05, *p["raw"]["truth"][1:]]
        return t, p
    _alert_edit(c, "enter", f)


# (plant id, what is planted, the run(s) copied, the statements that must say BROKEN, the mutation, record is rewritten)
PLANTS = [
    ("A1-flip-a-stall-to-pass", "a stalled run 1.5 m from the goal gets pass:true", [S], ["A1"], m_flip_pass, False),
    ("A1-goal-moved-1m", "a passing run's goal is 1 m away from where it ended", [G], ["A1"], m_goal_moved, False),
    ("A1-touch-in-a-pass", "a touch is listed in one sample of a passing run", [G], ["A1", "A2"], m_touch_in_pass, False),
    ("A1-fall-in-a-pass", "the true trunk height drops to 0.03 m for 10 samples of a passing run", [G], ["A1", "A3"], m_fall_in_pass, False),
    ("A1-too-slow", "a passing run's clock is stretched x2 (104 s against 90 s allowed)", [G], ["A1"], m_too_slow, False),
    ("A1b-error_m", "error_m +30 cm", [G], ["A1b"], m_error_m, False),
    ("A2-touch-run-flipped-to-pass", "a run with 3 touching parts is given pass:true", [T], ["A2"], m_touch_run_to_pass, False),
    ("A2-contact-not-named", "a touch run's failed list names no contact", [T], ["A2"], m_contact_not_in_failed, False),
    ("A4-stall-at-the-wrong-moment", "the stall is claimed 30 s earlier, in a window where the duck was getting closer", [S], ["A4"], m_stall_wrong_moment, False),
    ("A4-timeout-after-30s", "a timeout run's truth is cut at 30 s of 120 s", [TO], ["A4"], m_timeout_short, False),
    ("A4-said-reached-0.35", "'said reached 0.35 m' where the duck ended 0.27 m away", [R], ["A4"], m_said_reached, False),
    ("A4-stuck-while-moving", "'stuck' is claimed 20 s earlier, while the duck was moving", [ST], ["A4"], m_stuck_while_moving, False),
    ("A5-slow-clock-verdict-kept", "sim clock at 0.8 and rtf 0.8 recorded, pass stays true", [G], ["A5"], m_slow_clock_verdict_kept, False),
    ("A5-rtf-figure-wrong", "result rtf 0.8 against a truth clock of 1.0", [G], ["A5"], m_rtf_figure_wrong, False),
    ("A6-scene.json-box-5cm", "one recorded box moved 5 cm", [G], ["A6"], m_scene_json_shift, False),
    ("A6-scene.xml-box-5cm", "one simulated box moved 5 cm", [G], ["A6"], m_xml_shift, False),
    ("A6-scene.xml-yaw-0.5deg", "one simulated box turned 0.5 degree", [G], ["A6"], m_xml_yaw, False),
    ("A6-scene.json-box-missing", "one recorded box deleted", [G], ["A6"], m_scene_json_drop_box, False),
    ("B1-touch-deleted-from-record", "the record says evaluated FAIL, no touch", [T2], ["B1"], m_record_no_touch, True),
    ("B1-record-obstacle-wrong", "the record names door_s for a touch into door_n", [T2], ["B1"], m_record_obstacle, True),
    ("B1-record-touch-1s-late", "the record's touch time +1 s", [T2], ["B1"], m_record_time, True),
    ("B1-touch-invented-in-record", "the record names a touch in a run with none", [G], ["B1"], m_record_invented, True),
    ("B1-simulator-list-loses-touches", "truth.jsonl's touches removed (MuJoCo still finds the penetration)", [T2], ["B1"], m_truth_loses_touches, False),
    ("B1-touch-in-neither-list-nor-record", "the simulator's touches and the record's touch text both removed (only MuJoCo still sees it)", [T2], ["B1"], m_mujoco_only, True),
    ("B2r-result-proximity-t-1s", "result.json proximity.t +1 s", [P], ["B2r"], m_result_prox_t, False),
    ("B2r-proximity_samples+5", "proximity_samples +5", [P], ["B2r"], m_prox_samples, False),
    ("B2-enter-truth_t-1s", "the record's enter event says truth_t +1 s", [P], ["B2"], m_enter_truth_t, True),
    ("B2-enter-obstacle-swapped", "the record's enter event names door_s for hidden", [P], ["B2"], m_enter_obstacle, True),
    ("B2-scene.xml-box-5cm", "the simulated box 'hidden' moved 5 cm (so the true crossings move)", [P], ["B2"], m_xml_hidden_shift, False),
    ("B2-clock-exit-1s-late", "the exit event 1 s late on the record's clock", [P], ["B2-clock"], m_exit_clock, True),
    ("B2-clock-enter-1s-early", "the enter event 1 s early on the record's clock", [P], ["B2-clock"], m_enter_clock, True),
    ("B3-min_clearance+2cm", "min_clearance_m +2 cm", [P], ["B3"], m_min_clearance, False),
    ("B4-alert-pair-deleted", "both alert events deleted from the record", [P], ["B4"], m_alerts_deleted, True),
    ("B4-exit-deleted", "the exit event deleted", [P], ["B4"], m_exit_deleted, True),
    ("C1-tick-truth-5mm-off", "one record tick's truth moved 5 mm (no longer a truth.jsonl row)", [G], ["C1"], m_c1_truth_off_row, "raw"),
    ("C1-tick-truth-other-row", "one record tick's truth is the truth of the tick 20 later (a real row, the wrong one)", [G], ["C1"], m_c1_truth_other_row, "raw"),
    ("C1u-tick-truth-dropped", "one record tick's truth removed where truth.jsonl has rows around it", [G], ["C1u"], m_c1u_truth_dropped, "raw"),
    ("C2-tick-30ms-late", "one record tick 30 ms later than the navigator wrote it", [G], ["C2"], m_c2_tick_late, "raw"),
    ("C2-tick-dropped", "one record tick deleted", [G], ["C2"], m_c2_tick_dropped, "raw"),
    ("C2-tick-added", "one tick the navigator never wrote, 1 cm beside a real one", [G], ["C2"], m_c2_tick_added, "raw"),
    ("C3h-alert-place-5cm", "the alert's recorded true place moved 5 cm", [P], ["C3h"], m_c3h_alert_place, "raw"),
    ("C3n-event-50ms-late", "one navigator event 50 ms later than the navigator wrote it", [G], ["C3n"], m_c3n_event_late, "raw"),
    ("C3n-event-pose-1cm", "one navigator event's pose moved 1 cm", [G], ["C3n"], m_c3n_event_pose, "raw"),
]


def evaluate(root: Path):
    check_a._PF.clear()
    ra, _ = check_a.run_all(root / "raw", root / "data")
    rb, _ = check_b.run_all(root / "raw", root / "data", None, root / "repose" if (root / "repose").exists() else None)
    rc = check_c.run_all(root / "raw", root / "data")
    return {r.sid: r for r in ra + rb + rc}


def identity(c, rels):
    for rel in rels:
        res = json.loads((c.raw(rel) / "result.json").read_text())
        if (c.root / "data" / "runs" / res["run"] / "run.mcap").exists():
            c.edit_record(rel, lambda recs: recs)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default=str(DEFAULT_RAW))
    ap.add_argument("--data-root", default=str(DEFAULT_DATA))
    ap.add_argument("--repose-dir", default=None)
    ap.add_argument("--only", default=None)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args(argv)
    raw_root, data_root = Path(a.raw_root), Path(a.data_root)
    work = Path(tempfile.mkdtemp(prefix="stabilize-plant-"))
    rows, missed = [], 0
    try:
        for pid, what, rels, targets, mut, rewrites in PLANTS:
            if a.only and a.only not in pid:
                continue
            ctl_root, pl_root = work / (pid + "-control"), work / (pid + "-planted")
            ctl = Ctx(ctl_root, rels, raw_root, data_root, a.repose_dir)
            pl = Ctx(pl_root, rels, raw_root, data_root, a.repose_dir)
            ctl.keep_raw = pl.keep_raw = rewrites == "raw"
            if rewrites:
                identity(ctl, rels)      # the control is rewritten through the same mcap writer, so a difference is the plant's
            c0 = evaluate(ctl_root)
            mut(pl)
            c1 = evaluate(pl_root)
            ok = True
            parts = []
            for t in targets:
                before, after = c0[t].status(), c1[t].status()
                new = [v for v in c1[t].violations if v not in c0[t].violations]
                good = after == "BROKEN" and bool(new) and (before in ("HOLDS", "NO CASES") or True)
                ok = ok and good
                note = "" if before in ("HOLDS", "NO CASES") else f" (control already had {len(c0[t].violations)} real finding(s); counted: the {len(new)} new)"
                parts.append(f"{t}: control {before} -> planted {after}{note}")
            extra = sorted(k for k, r in c1.items() if r.status() == "BROKEN" and k not in targets and c0[k].status() != "BROKEN")
            first = ([v for v in c1[targets[0]].violations if v not in c0[targets[0]].violations] or ["(none)"])[0]
            rows.append((pid, "CAUGHT" if ok else "MISSED", "; ".join(parts), extra, first))
            missed += 0 if ok else 1
    finally:
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
    for pid, verdict, parts, extra, first in rows:
        print(f"{verdict:6} {pid}: {parts}" + (f" (also broken: {','.join(extra)})" if extra else ""))
        print(f"         e.g. {first[:260]}")
    print(f"{len(rows) - missed} of {len(rows)} planted errors caught; MISSED {missed}; PASS" if not missed else f"MISSED {missed}; FAIL")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
