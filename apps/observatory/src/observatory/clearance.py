"""A run's clearance and the error-budget terms near obstacles (ADR-0030, RFC-0034): where the ground truth came nearest an obstacle,
how near, and what put it there. The localization error (the belief less the truth) is split in the truth's heading frame into
longitudinal (ahead of the truth, +) and lateral (left of it, +), and measured as the room it costs: the belief's clearance to the
obstacle nearest the truth less the truth's own (the normal error; +: the belief thought it had more room than it had). The
cross-track error is the belief's signed distance from the plan in force (left of the path, +), what the follower sees and corrects.

At the tightest point the room is split three ways, each a clearance to the one obstacle nearest the truth there: the plan's (the
point of the plan in force nearest the belief), the belief's and the truth's. Then truth = plan - following - localization exactly,
where following is plan less belief and localization is belief less truth (the normal error). Their sum per tick, the plan's
clearance less the truth's (the plan loss), is the room the two cost together, measured rather than added: its 95th percentile is
the combined term, smaller than the two percentiles added when the errors do not peak together.

The map frame is anchored to the truth at the run's first paired tick (and at each new epoch), so the localization error is the
drift since then plus the localizer's error, as in every earlier belief-against-truth figure of the lab.

    res = clearance.measure(anomalies.Run(records), anomalies.Truth.from_layouts([layout]))
    line = clearance.series(run, truth)           # the clearance at every tick, for a lane"""

from __future__ import annotations

import bisect
import math
import statistics

from observatory.anomalies import footprint_distance

NEAR_M = 0.30          # ticks within this of an obstacle (ground-truth clearance) are "near": the population of the statistics
KINDS = ("lateral", "longitudinal", "distance", "normal", "cross_track", "plan_loss")


def localization_error(belief: tuple, truth: tuple) -> tuple:
    """(longitudinal, lateral) of the belief less the truth, in the truth's heading frame."""
    ex, ey = belief[0] - truth[0], belief[1] - truth[1]
    c, s = math.cos(truth[2]), math.sin(truth[2])
    return ex * c + ey * s, -ex * s + ey * c


def cross_track(p: tuple, path: list) -> tuple:
    """(signed distance from p to the polyline `path`, left of its direction +, and the path's point nearest p); (None, None) for a
    path under two points. The path's open ends extend along their segments, so a point behind the first waypoint or past the last
    is measured across the path, not to the waypoint (the navigator's path starts at its first waypoint, ahead of the duck)."""
    best, at = None, None
    last = len(path) - 2
    for j, ((ax, ay), (bx, by)) in enumerate(zip(path, path[1:])):
        dx, dy = bx - ax, by - ay
        n = dx * dx + dy * dy
        u = 0.0 if n == 0 else ((p[0] - ax) * dx + (p[1] - ay) * dy) / n
        u = max(-math.inf if j == 0 else 0.0, min(math.inf if j == last else 1.0, u))
        qx, qy = ax + u * dx, ay + u * dy
        d = math.hypot(p[0] - qx, p[1] - qy)
        if best is None or d < abs(best):
            side = dx * (p[1] - ay) - dy * (p[0] - ax)
            best, at = (d if side >= 0 else -d), (qx, qy)
    return best, at


def _p95(v: list) -> float | None:
    if not v:
        return None
    return v[0] if len(v) == 1 else statistics.quantiles(v, n=20, method="inclusive")[-1]


def _plan_in_force(run, i: int):
    """The plan in force at tick i, or None: none yet, or the last one is from before the epoch in force (an earlier goal's map)."""
    k = run.data.frames["plan_at"][i]
    if k is None or k < 0:
        return None
    plan = run.data.frames["plans"][k]
    starts = [e["from_t"] for e in run.epochs]
    e = bisect.bisect_right(starts, run.t[i] + 1e-9) - 1
    if e >= 0 and plan["t"] < starts[e] - 1e-9:
        return None
    return plan


def measure(run, truth, near_m: float = NEAR_M, keep: bool = False) -> dict:
    """The tightest point (ground-truth clearance, the obstacle, the localization and cross-track errors there, the split) and, over the
    ticks within near_m of an obstacle, the 95th percentile of each error (sizes; the normal error signed, its upper tail the room the
    belief overstated). `keep` adds the near ticks' values under "samples" for `pooled`. A run with no truth or no obstacle has no
    tightest point."""
    idx = [i for i, tr in enumerate(run.truth) if tr]
    if not idx or not truth.obstacles:
        return {"tightest": None, "near": {"n": 0}, "why": "no truth" if not idx else "no obstacle in the layout"}
    geoms = {g["name"]: g for g in truth.obstacles}
    rows = []
    for i in idx:
        tr = run.truth[i]
        c, name = truth.clearance(tr[0], tr[1])
        g = geoms[name]
        b = run.belief_world(i)
        lon, lat = localization_error(b, tr)
        cb = footprint_distance(b[0], b[1], g)
        plan = _plan_in_force(run, i)
        xt = at = None
        if plan is not None:
            xt, at = cross_track(b, [run.to_world(run.t[i], x, y) for x, y, *_ in plan["path"]])
        loss = footprint_distance(at[0], at[1], g) - c if at else None
        rows.append({"i": i, "c": c, "name": name, "g": g, "b": b, "lon": lon, "lat": lat, "normal": cb - c, "cb": cb, "xt": xt,
                     "at": at, "loss": loss})
    r = min(rows, key=lambda r: r["c"])
    tr, b = run.truth[r["i"]], r["b"]
    cp = footprint_distance(r["at"][0], r["at"][1], r["g"]) if r["at"] else None
    near = [x for x in rows if x["c"] < near_m]
    samples = {"lateral": [abs(x["lat"]) for x in near], "longitudinal": [abs(x["lon"]) for x in near],
               "distance": [math.hypot(x["lat"], x["lon"]) for x in near], "normal": [x["normal"] for x in near],
               "cross_track": [abs(x["xt"]) for x in near if x["xt"] is not None],
               "plan_loss": [x["loss"] for x in near if x["loss"] is not None]}
    r4 = lambda v: None if v is None else round(v, 4)  # noqa: E731
    out = {"tightest": {"t": round(run.t[r["i"]], 3), "clearance_m": r4(r["c"]), "obstacle": r["name"],
                        "truth": [r4(tr[0]), r4(tr[1]), r4(tr[2])], "belief": [r4(b[0]), r4(b[1]), r4(b[2])],
                        "longitudinal_m": r4(r["lon"]), "lateral_m": r4(r["lat"]), "normal_m": r4(r["normal"]),
                        "cross_track_m": r4(r["xt"]),
                        "split": {"plan_m": r4(cp), "belief_m": r4(r["cb"]), "truth_m": r4(r["c"]),
                                  "following_m": r4(None if cp is None else cp - r["cb"]), "localization_m": r4(r["normal"])}},
           "near": {"n": len(near), "within_m": near_m, **{f"{k}_p95_m": r4(_p95(v)) for k, v in samples.items()},
                    **{f"{k}_n": len(v) for k, v in samples.items()}}}
    if keep:
        out["samples"] = samples
    return out


def series(run, truth) -> dict:
    """The ground-truth clearance at every tick that has a truth, as `measure` takes it at the tightest point: {t, clearance_m, obstacle}
    as columns, `obstacle` an index into `obstacles` (the layout's solid geoms by name, in its order) of the one nearest the truth there,
    and `tick_s`, the run's median step over all its ticks, so a reader can tell a hole however few ticks have a truth.
    A run with no truth or a layout with no obstacle has empty columns and says why."""
    names = [g["name"] for g in truth.obstacles]
    steps = [b - a for a, b in zip(run.t, run.t[1:])]
    out = {"t": [], "clearance_m": [], "obstacle": [], "obstacles": names, "tick_s": round(statistics.median(steps), 4) if steps else None}
    if not names or not any(run.truth):
        out["why"] = "no obstacle in the layout" if not names else "no truth"
        return out
    at = {n: k for k, n in reversed(list(enumerate(names)))}
    for i, tr in enumerate(run.truth):
        if tr:
            c, name = truth.clearance(tr[0], tr[1])
            out["t"].append(round(run.t[i], 3))
            out["clearance_m"].append(round(c, 4))
            out["obstacle"].append(at[name])
    return out


def pooled(results: list) -> dict:
    """The near ticks of every run measured with keep=True, pooled: each error's 95th percentile over all of them (a run with many
    near ticks weighs more, as in the lab's earlier pooled figures), with the tick and run counts and each error's own count (`<kind>_n`:
    the cross-track error and the plan loss leave out the ticks with no plan in force)."""
    runs = [r for r in results if r.get("samples") and r["samples"]["lateral"]]
    out = {"runs": len(runs), "ticks": sum(len(r["samples"]["lateral"]) for r in runs)}
    for k in KINDS:
        v = _p95([x for r in runs for x in r["samples"][k]])
        out[f"{k}_p95_m"] = None if v is None else round(v, 4)
        out[f"{k}_n"] = sum(len(r["samples"][k]) for r in runs)
    return out
