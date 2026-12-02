"""The sweep guard's geometry (--nav-fix sweep-guard, nav/run.py): a disc the size of the walking reach swept round the trunk along the
commanded motion, against the remembered obstacle points. Pure, so it is tested without a navigator (tests/test_sweep_guard.py).

The motion is a unicycle: the trunk advances `vx` along its heading while the heading turns at `vyaw`. A point is flagged when the sweep
comes within `reach_m` of it AND closer than the trunk is now: a duck already near a point may still move away from it, or past it, and a
turn on the spot (vx 0) moves no disc, so it never flags."""

import math

SWEEP_DT_S = 0.02            # the integration step: 25 steps for the 0.5 s horizon, 4 mm of walking each at 0.2 m/s
CLOSING_EPS_M = 0.001        # a sweep must come closer than the trunk is now by more than this: the belief is not exact to a millimetre


def sweep_hit(pose: tuple, vx: float, vyaw: float, points: list, reach_m: float, horizon_s: float,
              dt_s: float = SWEEP_DT_S, closing_eps_m: float = CLOSING_EPS_M) -> dict | None:
    """The remembered point the sweep gets nearest, among those it flags, or None. pose: (x, y, yaw) of the trunk in the points' frame;
    vx, vyaw: the command (m/s, rad/s); points: (x, y) each. Returns {"point": (x, y), "now_m": the trunk's distance to it now,
    "swept_m": the least distance over the horizon, "at_s": when}."""
    travel = abs(vx) * horizon_s
    if travel <= 0.0:
        return None
    x0, y0, th = pose[0], pose[1], pose[2]
    x, y = x0, y0
    path = []
    for k in range(1, max(1, round(horizon_s / dt_s)) + 1):
        x += vx * math.cos(th) * dt_s
        y += vx * math.sin(th) * dt_s
        th += vyaw * dt_s
        path.append((k * dt_s, x, y))
    best = None
    for p in points:
        now = math.hypot(p[0] - x0, p[1] - y0)
        if now >= reach_m + travel:         # the path is no longer than `travel`: this point is out of reach all along
            continue
        swept, at = now, 0.0
        for t, qx, qy in path:
            d = math.hypot(p[0] - qx, p[1] - qy)
            if d < swept:
                swept, at = d, t
        if swept < reach_m and swept < now - closing_eps_m and (best is None or swept < best["swept_m"]):
            best = {"point": (p[0], p[1]), "now_m": now, "swept_m": swept, "at_s": at}
    return best
