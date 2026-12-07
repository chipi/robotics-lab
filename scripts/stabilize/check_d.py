"""STABILIZE group D: the replay page against the simulator's own logs (docs/wip/STABILIZE.md, D).

    nice apps/observatory/.venv/bin/python scripts/stabilize/check_d.py [--every N] [--only SUBSTR] [--json out]

Each selected run's record and scene are copied to a scratch data directory and served by the Observatory as it is; the page is
opened in headless Chromium and the playhead set just after a navigator tick (a quarter of the way to the next). What the page
drew there (the solid and see-through duck, the alert ring, the touch marks, the panel's numbers, the room, the problems lane's
bars against the playhead) is compared with values computed here from truth.jsonl, ticks.jsonl, scene.xml and result.json, never
with the page's own code. The record's tick at the playhead is taken to be the navigator's tick when the panel's believed pose
(map frame) is that tick's pose; a sample where it is not (C2: the record moved the tick) is counted, not judged.

D1  the solid duck is at a truth.jsonl row, one of the two around the navigator's tick (its wall time); the see-through duck is
    the navigator's pose put in the world by one rigid transform for the whole run (fitted here; its residual is the check)
D2  the alert ring is shown exactly while the record's alert is on (enter to exit at the truth times they state; within 0.05 s of
    one is an edge, not judged), centred on the solid duck, radius alert_m. Whether the record missed an alert the truth had is
    B4's matter: counted as info
D3  a mark per touch episode in truth.jsonl, at the episode's first point, past from the episode's first time on
D4  no tick without truth draws a solid duck (reported: what the page draws there); a record without alert events says so
D5  the panel's truth and belief are the drawn solid and see-through duck, its distance theirs
D6  the drawn colours: truth green, belief blue, the see-through duck in the belief colour; the legend lists the drawn problem layers
D7  the drawn boxes are scene.xml's boxes the duck can meet; the truth path's centre is never inside one
D8  each problems-lane bar starts and ends where the playhead stands at its episode's start and end: an alert's from the record's
    enter and exit, a touch's from truth.jsonl
With --view 3d, eye or chase the page opens in that view and the same checks run (the objects are the scene's, the camera is the
view's), with the view's own:
V3d    the solid duck, where drawn, projects inside the window (the 3D view opens on the whole scene)
Vchase the chase camera stands 0.9 m behind the drawn duck at 0.55 m, looking at a point 0.35 m ahead of it at 0.08 m, by the
       truth's heading (truth.jsonl), and the solid duck projects inside the window
Veye   the eye camera stands within 0.15 m of the duck; its distance to the truth's trunk and to the belief is reported (the page
       places it from the recorded frame's pose, the belief, when the run has raw frames: RFC-0013)
Exit 1 on any BROKEN.
"""
import argparse
import bisect
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, "/work/robotics-lab/main/apps/observatory/tests")
from common import DEFAULT_DATA, DEFAULT_RAW, Result, Run, nearest_obstacle, obstacles, point_to_box, print_results

SELECTED = [                                                  # select_d.py, 2026-12-06: the runs holding D's cases
    "touch-early/ch31-s304-probe-4d212a/run-20261204-220915",  # a touch, an alert, current format
    "item6-touch/ch31-s304-probe-4d212a/run-20261204-172459",  # a touch, no alert event
    "baseline-a/rep1/v2/ch24-s3/run-20261202-153317",          # touches, older format (no alert events)
    "baseline-a/rep1/v1/ch3-s2/run-20261202-162935",           # touches, older format
    "diag-refuse/rep2/diag/ch24-s7/run-20261202-233708",       # touches, older format
    "ab-regress-6/rep2/base/ch25-s2/run-20261202-230009",      # touches, older format
    "item6-touch/ch25-s2/run-20261204-170846",                 # 5 alert events
    "ab-a1/rep1/base/ch24-s3/run-20261206-113805",             # 4 alert events
    "floor-a1/ch30-s302/run-20261206-202723",                  # alerts, A1
    "baseline-floor-loaded/rep1/ch31-s304/run-20261203-173354",
    "ab-a1/rep1/cur/ch28-s8/run-20261206-120735",
    "item7-slow/ch1-s4/run-20261203-222821",                   # 19 ticks without truth
    "c1u-hold/ch1-s4/run-20261204-220057",                     # 14 ticks without truth
    "ab-a1/rep3/cur/ch24-s6/run-20261206-125659",              # 3 ticks without truth
    "floor-a1/ch29-s301/run-20261206-201645",                  # plain
    "floor-a1/ch30-s305/run-20261206-203141",                  # stalled
]
POS_TOL_M = 0.0015      # the record and the panel round to 1 mm or finer
FIT_TOL_M = 0.002
NEAR_TRUTH_NS = 100_000_000
EDGE_M = 0.005

JS_READ = """((view) => { const a = window.miniview.internals.adapter, s = window.miniview.state(), b = a.body();
  return {state: {t: s.t, tick_t: s.tick_t, belief: s.belief, belief_map: s.belief_map, truth: s.truth, distance: s.distance},
          body: b, ghost: a.bodies().ghost, problems: a.problems(), pane: a.pane(view),
          px: b && b.pos ? a.project(b.pos) : null, win: [innerWidth, innerHeight]}; })"""


def nav_ticks(run):
    out = []
    with open(run.dir / "ticks.jsonl") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if "event" not in r and "pose" in r and "t" in r and "wall_ns" in r:
                out.append(r)
    return out


def truth_rows(run):
    rows = []
    with open(run.dir / "truth.jsonl") as fh:
        for line in fh:
            r = json.loads(line)
            rows.append(r)
    return rows


def fit_rigid(pairs):
    """2D rigid transform world = R(th) map + T, least squares, and its largest residual."""
    n = len(pairs)
    mx = sum(p[0] for p, _ in pairs) / n
    my = sum(p[1] for p, _ in pairs) / n
    wx = sum(q[0] for _, q in pairs) / n
    wy = sum(q[1] for _, q in pairs) / n
    sd = sc = 0.0
    for p, q in pairs:
        ax, ay, bx, by = p[0] - mx, p[1] - my, q[0] - wx, q[1] - wy
        sd += ax * bx + ay * by
        sc += ax * by - ay * bx
    th = math.atan2(sc, sd)
    c, s = math.cos(th), math.sin(th)
    tx, ty = wx - (c * mx - s * my), wy - (s * mx + c * my)
    res = max(math.hypot(c * p[0] - s * p[1] + tx - q[0], s * p[0] + c * p[1] + ty - q[1]) for p, q in pairs)
    return (th, tx, ty), res


def hue(hexstr):
    h = hexstr.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == mn:
        return None
    if mx == r:
        return (60 * ((g - b) / (mx - mn))) % 360
    if mx == g:
        return 60 * ((b - r) / (mx - mn)) + 120
    return 60 * ((r - g) / (mx - mn)) + 240


def stage(runs, tmp):
    """Copy each run's record and scene into a data directory of its own; the Observatory serves that copy."""
    data = tmp / "data"
    for run in runs:
        key = run.result["run"]
        src = DEFAULT_DATA / "runs" / key
        shutil.copytree(src, data / "runs" / key)
        sc = DEFAULT_DATA / "scenes" / run.result["scene"]
        if not (data / "scenes" / run.result["scene"]).exists():
            shutil.copytree(sc, data / "scenes" / run.result["scene"])
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=int, default=2, help="every Nth navigator tick")
    ap.add_argument("--only")
    ap.add_argument("--json")
    ap.add_argument("--view", default="top", choices=["top", "3d", "eye", "chase"])
    a = ap.parse_args()
    from helpers import boot, catalog, serve
    from playwright.sync_api import sync_playwright
    from observatory.shots import launch

    res = {k: Result(k, w) for k, w in (
        ("D1", "solid duck at a truth row around the navigator's tick; see-through duck = navigator pose by one rigid transform"),
        ("D2", "alert ring shown exactly inside alert_m (edges not judged), on the solid duck, radius alert_m"),
        ("D3", "a mark per touch episode at its first point, past from its first time"),
        ("D4t", "no tick without truth draws a solid duck"),
        ("D4a", "a record without alert events says it has none"),
        ("D5", "panel truth/belief/distance = the drawn ducks"),
        ("D6", "truth green, belief blue, see-through duck in the belief colour, legend lists the drawn problem layers"),
        ("D7", "drawn boxes = scene.xml's boxes the duck can meet; the truth centre never inside one"),
        ("D8", "problems-lane bars start and end at the playhead of the episode's own times"),
        ("V3d", "3d view: the solid duck projects inside the window"),
        ("Vchase", "chase view: the camera 0.9 m behind the drawn duck at 0.55 m, aimed 0.35 m ahead by the truth's heading; the duck on screen"),
        ("Veye", "eye view: the camera within 0.15 m of the duck (its distance to the truth and to the belief reported)"),
    )}
    info = []
    runs = [Run(DEFAULT_RAW / r, DEFAULT_RAW, DEFAULT_DATA) for r in SELECTED if not a.only or a.only in r]
    with tempfile.TemporaryDirectory(dir="/tmp/claude-1000") as td:
        data = stage(runs, Path(td))
        cat = catalog(data)
        cat.scan()
        httpd, base = serve(cat, follow=False)
        with sync_playwright() as p:
            browser = launch(p)
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            for run in runs:
                check_run(run, page, base, boot, res, info, a.every, a.view)
            browser.close()
        httpd.shutdown()
    for line in info:
        print(line)
    print_results(list(res.values()), a.json)
    sys.exit(1 if any(r.status() == "BROKEN" for r in res.values()) else 0)


def set_time(page, t):
    page.evaluate("window.__ready = false")
    page.evaluate(f"window.miniview.setTime({t})")
    page.wait_for_function("window.__ready === true", timeout=20000)


def check_run(run, page, base, boot, res, info, every, view="top"):
    key, scene = run.result["run"], run.result["scene"]
    boot(page, f"{base}/web/three/#scene={scene}&run={key}&view={view}", reload=True, timeout=60000)
    page.wait_for_function("window.miniview.state().run !== null", timeout=60000)
    page.evaluate("window.miniview.whenLoaded()")
    ticks, truth = nav_ticks(run), truth_rows(run)
    walls = [r["wall_ns"] for r in truth]
    obs = obstacles(run.boxes)
    alert_m = run.result.get("alert_m")
    # the clocks: the navigator's t against its wall time; the simulator's sim_time against the truth rows' wall time
    off = sorted(r["wall_ns"] / 1e9 - r["t"] for r in ticks)[len(ticks) // 2]
    nav_t_of_wall = lambda w: w / 1e9 - off  # noqa: E731
    sims = [(r["sim_time"], r["wall_ns"]) for r in truth if r.get("sim_time") is not None]

    def wall_of_sim(s):
        i = bisect.bisect_left([x[0] for x in sims], s)
        i = min(max(i, 1), len(sims) - 1)
        (s0, w0), (s1, w1) = sims[i - 1], sims[i]
        return w0 + (w1 - w0) * ((s - s0) / (s1 - s0) if s1 != s0 else 0.0)

    # touch episodes from truth.jsonl: (part, other, first_t) -> first point, nav-time start and end
    # an episode is a part and an obstacle touching in consecutive truth rows (each row's touch covers the steps since the last row, so
    # its first_t moves on row by row); it starts at its first row's first_t and point
    episodes, open_ = {}, {}
    for r in truth:
        now = {(tc["part"], tc["other"]): tc for tc in r.get("touches") or []}
        for k in [k for k in open_ if k not in now]:
            del open_[k]
        for k, tc in now.items():
            if k not in open_:
                # the first truth logs (2026-12-02) carry no touch point: such a mark is matched by part and time, its place not judged
                open_[k] = (k[0], k[1], tc["first_t"])
                episodes[open_[k]] = {"pos": tc["first_pos"][:2] if tc.get("first_pos") else None, "last_t": tc["last_t"]}
            episodes[open_[k]]["last_t"] = max(episodes[open_[k]]["last_t"], tc["last_t"])
    if sims:
        for (part, other, first_t), e in episodes.items():
            # a touch begun before the first truth row (a probe that starts against a box) has no time here to judge it by
            if first_t < sims[0][0]:
                res["D3"].skip("touch begun before the truth log")
                continue
            e["from"], e["to"] = nav_t_of_wall(wall_of_sim(first_t)), nav_t_of_wall(wall_of_sim(e["last_t"]))
    # the record's alerts (enter and exit, at the truth time each states): what D2's ring and D8's bars are drawn from
    rec_alerts, cur = [], None
    for t, v in run.alerts():
        at = v.get("t", t)
        if v.get("phase") == "enter" and cur is None:
            cur = at
        elif v.get("phase") == "exit" and cur is not None:
            rec_alerts.append((cur, at))
            cur = None
    if cur is not None:
        rec_alerts.append((cur, None))
    geo_miss = 0
    # alert stretches from the truth rows
    spans = []
    if alert_m is not None:
        cur = None
        for r in truth:
            d = nearest_obstacle(r["pose"][0], r["pose"][1], obs)[0]
            if d < alert_m and cur is None:
                cur = nav_t_of_wall(r["wall_ns"])
            elif d >= alert_m and cur is not None:
                spans.append((cur, nav_t_of_wall(r["wall_ns"])))
                cur = None
        if cur is not None:
            spans.append((cur, None))

    ghost_pairs, unpaired, n, no_truth, c1u, eye_d = [], 0, 0, 0, 0, []
    first = {"ring": False}
    contacts_seen = None
    for j in range(0, len(ticks) - 1, every):
        nt, nxt = ticks[j], ticks[j + 1]
        tp = nt["t"] + 0.25 * (nxt["t"] - nt["t"])
        set_time(page, tp)
        if view == "eye":
            # the eye waits for the raw frame at the playhead (the camera stays where it was while it is asked for): a draw after it comes
            page.wait_for_timeout(300)
            set_time(page, tp)
        s = page.evaluate(f"{JS_READ}({json.dumps(view)})")
        st, body, ghost, prob = s["state"], s["body"], s["ghost"], s["problems"]
        if st["belief_map"] is None or math.hypot(st["belief_map"][0] - nt["pose"][0], st["belief_map"][1] - nt["pose"][1]) > POS_TOL_M:
            unpaired += 1
            continue
        n += 1
        i = bisect.bisect_left(walls, nt["wall_ns"])
        around = [truth[k] for k in (i - 1, i) if 0 <= k < len(truth) and abs(truth[k]["wall_ns"] - nt["wall_ns"]) <= NEAR_TRUTH_NS]
        bp = body["pos"][:2] if body and body.get("pos") else None
        if not around:
            no_truth += 1
            # D4t: the record has no truth here; a solid duck drawn now stands somewhere the simulator did not say
            if body and body.get("visible"):
                res["D4t"].bad(run, f"t {tp:.3f}: no truth row within 0.1 s, a solid duck drawn at {[round(v, 3) for v in bp]} "
                               f"(the belief {[round(v, 3) for v in st['belief']]}), see-through duck {'shown' if ghost and ghost.get('visible') else 'hidden'}")
            continue
        # the record has no truth at this tick though truth.jsonl has a row near it (C1u, the copy before the hold): the page cannot know it,
        # and draws no solid duck (D4t); counted, not D1's
        if st["truth"] is None:
            c1u += 1
            if body and body.get("visible"):
                res["D4t"].bad(run, f"t {tp:.3f}: the record has no truth here, a solid duck drawn at {[round(v, 3) for v in bp]}")
            continue
        # D1 solid
        dist = [math.hypot(bp[0] - r["pose"][0], bp[1] - r["pose"][1]) for r in around] if bp else [math.inf]
        k = min(range(len(dist)), key=dist.__getitem__)
        if not body.get("visible") or dist[k] > POS_TOL_M:
            res["D1"].bad(run, f"t {tp:.3f}: solid duck {bp} visible {body.get('visible')}, truth rows around {[r['pose'][:2] for r in around]}, "
                          f"the panel's truth {st['truth']} and belief {st['belief'][:2]}")
            continue
        tr = around[k]["pose"]
        # the view's own
        pane, px, win = s.get("pane"), s.get("px"), s.get("win")
        onscreen = bool(px) and 0 <= px[0] <= win[0] and 0 <= px[1] <= win[1]
        if view == "3d":
            if not onscreen:
                res["V3d"].bad(run, f"t {tp:.3f}: the solid duck at {bp} projects to {px}, outside the {win} window")
        elif view == "chase":
            # the record's truth is one of the two rows around the tick (C1); 0.9 m behind, their headings' difference moves the camera
            # by millimetres, so either row's heading is accepted. A placed camera's controls target is not set by place(): not read
            got_pos = (pane or {}).get("position")
            wants = [[r["pose"][0] - 0.9 * math.cos(r["pose"][2]), r["pose"][1] - 0.9 * math.sin(r["pose"][2]), 0.55] for r in around]
            miss = min(math.dist(got_pos, w) for w in wants) if got_pos else math.inf
            if miss > 0.003 or not onscreen:
                res["Vchase"].bad(run, f"t {tp:.3f}: chase camera at {got_pos}, {miss * 1000:.1f} mm from 0.9 m behind the truth rows around "
                                  f"{[r['pose'] for r in around]}, duck on screen {onscreen}")
        elif view == "eye":
            ep = (pane or {}).get("position")
            if ep and st.get("belief"):
                eye_d.append((ep[:2], tr[:3], st["belief"][:3]))
                dt, db = math.hypot(ep[0] - tr[0], ep[1] - tr[1]), math.hypot(ep[0] - st["belief"][0], ep[1] - st["belief"][1])
                if dt > 0.15 and db > 0.15:
                    res["Veye"].bad(run, f"t {tp:.3f}: the eye camera at {ep} is {dt:.3f} m from the truth and {db:.3f} m from the belief")
        # D1 see-through: pairs for the run's rigid fit
        if ghost and ghost.get("visible"):
            ghost_pairs.append((nt["pose"][:2], ghost["pos"][:2], tp))
        else:
            res["D1"].bad(run, f"t {tp:.3f}: truth here, but the see-through duck is hidden")
        # D5 panel
        if st["truth"] is None or math.hypot(st["truth"][0] - bp[0], st["truth"][1] - bp[1]) > POS_TOL_M:
            res["D5"].bad(run, f"t {tp:.3f}: panel truth {st['truth']} but the solid duck is at {bp}")
        if ghost and ghost.get("visible"):
            gp = ghost["pos"][:2]
            if math.hypot(st["belief"][0] - gp[0], st["belief"][1] - gp[1]) > POS_TOL_M:
                res["D5"].bad(run, f"t {tp:.3f}: panel belief {st['belief']} but the see-through duck is at {gp}")
            dd = math.hypot(gp[0] - bp[0], gp[1] - bp[1])
            if st["distance"] is None or abs(st["distance"] - dd) > 2 * POS_TOL_M:
                res["D5"].bad(run, f"t {tp:.3f}: panel distance {st['distance']} but the drawn ducks are {dd:.4f} m apart")
        # D2 ring
        ring = (prob or {}).get("alertRing") or {}
        if alert_m is not None:
            got = bool(ring.get("visible"))
            if got:
                first["ring"] = True
            want = any(f <= tp and (to is None or tp < to) for f, to in rec_alerts)
            edge = any(abs(tp - x) < 0.05 for f, to in rec_alerts for x in (f, to) if x is not None)
            if got != want and not edge:
                res["D2"].bad(run, f"t {tp:.3f}: ring {'shown' if got else 'hidden'}, the record's alerts {[(round(f, 3), to and round(to, 3)) for f, to in rec_alerts]}")
            # info: the truth's own distance (B4's matter, not the page's)
            d = nearest_obstacle(tr[0], tr[1], obs)[0]
            if (d < alert_m - EDGE_M) and not want:
                geo_miss += 1
            if got:
                c = ring.get("centre") or [math.nan, math.nan]
                if math.hypot(c[0] - bp[0], c[1] - bp[1]) > POS_TOL_M or abs((ring.get("r") or 0) - alert_m) > 1e-6:
                    res["D2"].bad(run, f"t {tp:.3f}: ring centre {c} r {ring.get('r')} against the solid duck {bp} and alert_m {alert_m}")
        # D3 marks
        cs = (prob or {}).get("contacts") or []
        contacts_seen = cs
        for (part, other, first_t), e in episodes.items():
            if "from" not in e or e.get("said") or not run.current_format():     # an older record has no touch events: judged by its note below
                continue
            if e["pos"] is not None:
                m = [c for c in cs if math.hypot(c["at"][0] - e["pos"][0], c["at"][1] - e["pos"][1]) <= 0.01]
            else:
                m = [c for c in cs if c.get("part") == part and c.get("t") is not None and abs(c["t"] - e["from"]) <= 0.2]
            if not m:
                res["D3"].bad(run, f"t {tp:.3f}: no mark for the touch {part}/{other} from {e['from']:.3f} s at {e['pos']} "
                               f"(marks: {[(c.get('part'), round(c['t'], 3) if c.get('t') is not None else None, c['at']) for c in cs][:4]})")
                e["said"] = True        # one violation per episode
                continue
            if abs(tp - e["from"]) > 0.1 and any(c["past"] != (tp >= e["from"]) for c in m):
                res["D3"].bad(run, f"t {tp:.3f}: the mark of {part}/{other} (from {e['from']:.3f}) is past={[c['past'] for c in m]}")
                e["said"] = True
        # D7 the truth centre inside a box
        dmin = min(point_to_box(tr[0], tr[1], b["cx"], b["cy"], b["hx"], b["hy"], b["yaw"]) for b in obs)
        if dmin < 0:
            res["D7"].bad(run, f"t {tp:.3f}: the truth centre is {-dmin:.3f} m inside a box")
    if unpaired:
        info.append(f"  {run.rel}: {unpaired} samples whose panel tick is not the navigator's (C2), not judged")
    if geo_miss:
        info.append(f"  {run.rel}: {geo_miss} samples with the truth over {EDGE_M * 1000:.0f} mm inside alert_m and no alert in the record (B4's matter)")
    for sid in ("D1", "D5", "D6", "D7", "D8"):
        res[sid].applicable += 1
    if view != "top":
        res[{"3d": "V3d", "chase": "Vchase", "eye": "Veye"}[view]].applicable += 1
    if len(eye_d) >= 3:
        def spread(k):
            # the eye's place in pose k's own frame (ahead, left), and how far it wanders from its median there
            loc = []
            for ep, tr_, be in eye_d:
                P = tr_ if k == 0 else be
                dx, dy, c, sn = ep[0] - P[0], ep[1] - P[1], math.cos(P[2]), math.sin(P[2])
                loc.append((c * dx + sn * dy, -sn * dx + c * dy))
            mx = sorted(v[0] for v in loc)[len(loc) // 2]
            my = sorted(v[1] for v in loc)[len(loc) // 2]
            w = sorted(math.hypot(v[0] - mx, v[1] - my) for v in loc)
            return mx, my, w[len(w) // 2], w[-1]
        st_, sb_ = spread(0), spread(1)
        info.append(f"  {run.rel}: the eye camera in the truth's frame: {st_[0] * 1000:.0f} mm ahead, {st_[1] * 1000:.0f} mm left, wandering "
                    f"median {st_[2] * 1000:.1f} max {st_[3] * 1000:.1f} mm; in the belief's frame: {sb_[0] * 1000:.0f} ahead, {sb_[1] * 1000:.0f} left, "
                    f"wandering median {sb_[2] * 1000:.1f} max {sb_[3] * 1000:.1f} mm ({len(eye_d)} samples)")
    if alert_m is not None:
        res["D2"].applicable += 1
    else:
        res["D2"].skip("run has no alert_m")
    if episodes:
        res["D3"].applicable += 1
    if c1u:
        info.append(f"  {run.rel}: {c1u} samples where the record has no truth but truth.jsonl has a row within 0.1 s (C1u); no solid duck expected")
    if no_truth or c1u:
        res["D4t"].applicable += 1
    if not run.current_format():
        res["D4a"].applicable += 1
    # D1 see-through: one rigid transform
    if len(ghost_pairs) >= 3:
        tf, resid = fit_rigid([(p, q) for p, q, _ in ghost_pairs])
        start = math.hypot(ticks[0]["pose"][0] * math.cos(tf[0]) - ticks[0]["pose"][1] * math.sin(tf[0]) + tf[1] - truth[0]["pose"][0],
                           ticks[0]["pose"][0] * math.sin(tf[0]) + ticks[0]["pose"][1] * math.cos(tf[0]) + tf[2] - truth[0]["pose"][1])
        info.append(f"  {run.rel}: {n} samples; see-through duck = navigator pose by one rigid transform (yaw {math.degrees(tf[0]):.2f} deg, "
                    f"shift {tf[1]:.3f}, {tf[2]:.3f} m), residual max {resid * 1000:.2f} mm; at the first tick it is {start * 1000:.0f} mm from the truth")
        if resid > FIT_TOL_M:
            res["D1"].bad(run, f"the see-through duck is not the navigator's pose under one transform: residual {resid * 1000:.1f} mm")
    # D3 every episode has a mark at all
    if episodes and contacts_seen is not None:
        info.append(f"  {run.rel}: {len(episodes)} touch episodes in truth.jsonl; {len(contacts_seen)} marks drawn")
    # D6 colours and legend
    col = page.evaluate("window.miniview.internals.adapter.colours()")
    legend = page.evaluate("[...document.querySelectorAll('#legend span')].map(e => e.textContent.trim())")
    tr_hex, be_hex = col.get("truth.track") or col.get("truth.pose"), col.get("belief.track") or col.get("belief.pose")
    if tr_hex is None or be_hex is None or not (90 <= hue(tr_hex) <= 160) or not (200 <= hue(be_hex) <= 250):
        res["D6"].bad(run, f"colours truth {tr_hex} belief {be_hex}")
    if ghost_pairs:
        g = page.evaluate("window.miniview.internals.adapter.bodies().ghost")
        if g and g.get("color") and be_hex and g["color"].lower() != be_hex.lower():
            res["D6"].bad(run, f"see-through duck colour {g['color']} is not the belief's {be_hex}")
    if contacts_seen and not any("ontact" in x for x in legend):
        res["D6"].bad(run, f"marks drawn but the legend {legend} has no contact entry")
    if first["ring"] and not any("lert" in x for x in legend):
        res["D6"].bad(run, f"the ring was drawn but the legend {legend} has no alert entry")
    # D3 and D4a, a record from before contact and alert events: it cannot draw them, so the problems lane must say they are not recorded
    if not run.current_format():
        lane = page.evaluate("(() => { const p = document.getElementById('plane'); return p && !p.hidden ? p.textContent : ''; })()")
        said = "not recorded" in lane.lower()
        if episodes and not said and not contacts_seen:
            res["D3"].bad(run, f"{len(episodes)} touch episodes in truth.jsonl, no mark, and the problems lane does not say touches are not recorded ({lane[:80]!r})")
        if spans and not said:
            res["D4a"].bad(run, f"{len(spans)} true stretches inside alert_m, no alert events in the record, and the page says nothing of it ({lane[:80]!r})")
    # D7 drawn boxes
    drawn = page.evaluate("window.miniview.internals.M.scene.boxes")
    want = {b["name"]: b for b in run.boxes if not b["floor"] and b["z0"] < 0.5}
    got = {b["name"]: b for b in drawn}
    if set(want) != set(got):
        res["D7"].bad(run, f"boxes drawn {sorted(set(got) - set(want))} not in scene.xml; missing {sorted(set(want) - set(got))}")
    for nme in set(want) & set(got):
        w, g = want[nme], got[nme]
        if max(abs(w["cx"] - g["cx"]), abs(w["cy"] - g["cy"]), abs(w["hx"] - g["hx"]), abs(w["hy"] - g["hy"])) > 1e-3 or \
                min(abs((w["yaw"] - g["yaw"] + math.pi / 2) % math.pi - math.pi / 2), 9) > 1e-3:
            res["D7"].bad(run, f"box {nme}: drawn {g} but scene.xml {w}")
    # D8 bars against the playhead at the episode's own times
    bars = page.evaluate("[...document.querySelectorAll('#plane .pb')].map(e => ({kind: e.classList.contains('contact') ? 'contact' : 'alert', "
                         "from: +e.dataset.from, l: e.getBoundingClientRect().left, r: e.getBoundingClientRect().right}))")
    own = [("alert", f, t) for f, t in rec_alerts] + [("contact", e["from"], e["to"]) for e in episodes.values() if "from" in e]
    t0, t1 = page.evaluate("[window.miniview.state().t_range[0], window.miniview.state().t_range[1]]")
    px = None
    for b in bars:
        cands = [o for o in own if o[0] == b["kind"]]
        if b["kind"] == "contact" and any("from" not in e for e in episodes.values()) and b["from"] < nav_t_of_wall(truth[0]["wall_ns"]) + 0.05:
            res["D8"].skip("a touch begun before the truth log")
            continue
        if not cands:
            if b["kind"] == "contact" and any("from" not in e for e in episodes.values()):
                res["D8"].skip("a touch begun before the truth log")
            else:
                res["D8"].bad(run, f"a {b['kind']} bar from {b['from']:.3f} with no such episode in the simulator's logs")
            continue
        o = min(cands, key=lambda o: abs(o[1] - b["from"]))
        ends = [(o[1], b["l"], "start")] + ([(o[2], b["r"], "end")] if o[2] is not None else [])
        for t, edge, which in ends:
            set_time(page, min(max(t, t0), t1))
            ph = page.evaluate("(() => { const r = document.getElementById('ph').getBoundingClientRect(); return r.left + r.width / 2; })()")
            if px is None:
                set_time(page, t0)
                a0 = page.evaluate("(() => { const r = document.getElementById('ph').getBoundingClientRect(); return r.left + r.width / 2; })()")
                set_time(page, t1)
                a1 = page.evaluate("(() => { const r = document.getElementById('ph').getBoundingClientRect(); return r.left + r.width / 2; })()")
                px = (a1 - a0) / (t1 - t0)
            tol = 0.12 * px + 1.5
            if abs(ph - edge) > tol:
                res["D8"].bad(run, f"{b['kind']} bar {which}: drawn at x {edge:.1f}, the playhead at the episode's {which} ({t:.3f} s) at {ph:.1f} "
                               f"({(edge - ph) / px:+.3f} s)")
    if len(bars) != len(own):
        info.append(f"  {run.rel}: {len(bars)} problem bars drawn; the record has {len(rec_alerts)} alerts, truth.jsonl {len(episodes)} touch "
                    f"episodes ({len(spans)} truth stretches inside alert_m)")


if __name__ == "__main__":
    main()
