"""Recorded frames through the navigator's own frame path, placed with the pose at their capture time (docs/wip/EV3-NOPATH.md, stage 4): no robot, no simulator.
FAILS TODAY: a frame is paired with the newest state that had arrived, 50 ms before its stamp on the LEGO robots' 20 Hz states (`navigator._pair`).

The cases (capture_cases.json) are frames of live runs of 2026-12-10, with the states the navigator held when each arrived and the state of the same gate sample that
came after it (legoconnect stamps a frame and its state alike, so the pose at the frame's capture is that state's belief). Each is pushed through `_on_state` and
`_on_frame` of a navigator built without sockets, with the profile's own range plugin, and the pose the frame ends up with (`navigator._fv.pose`) is judged:

  zero latency      a frame that arrived before its state is placed with that state's pose once it is there (1 mm, 1 mrad); the EV3's 13 gap frames put no more
                    points in the door gap than the exact pose does (5 of 13; 12 at the stale pose; what remains is the belief's own error, not the lag);
  declared latency  a sensor that declares `latency_ms` (25 ms on the EV3's, 60 ms on the NXT's, as a test sets it) is placed with the pose at stamp - latency,
                    interpolated between the states round it;
  too old           a frame stamped more than the extrapolation cap (two median state spacings, 100 ms) past the newest state is not placed: `fv.placed` is False
                    and nothing of it joins the obstacle memory;
  control           a frame whose state had already arrived is placed with it (passes today).

The tolerance is the fixture's own: the expected pose is a recorded belief (or the straight line between two), not a truth, so 1 mm and 1 mrad. The measured lag it
removes: the EV3's heading lag p90 0.21 rad, max 0.27 (turning above 1 rad/s: median 0.20); the NXT on MuJoCo p90 0.09, max 0.106; the NXT on the kinematic engine
max 0.035 rad (3 cm at 0.7 m: its cases are not in the fixture).
Run: `uv run python tests/test_capture_replay.py` in libs/navcore."""

import collections
import json
import math
import tempfile
import time
from pathlib import Path

from navcore import plugins
from navcore.navigator import Navigator
from runfile import gridfile, scenefile, scenemap

from support import check, finish, profile

CASES = json.loads((Path(__file__).parent / "capture_cases.json").read_text())["cases"]
GAP = (0.35, 0.60, 1.55, 2.05)
GAP_AT_CAPTURE_POSE = 5            # the EV3 gap frames' points that remain with the exact pose (measured: 12 at the stale pose)
MS = 1_000_000
POS_TOL, YAW_TOL = 1e-3, 1e-3
SCENE = None


def scene_grid(prof):
    global SCENE
    if SCENE is None:
        yaml = scenemap.write(scenefile.load("apartment"), Path(tempfile.mkdtemp(prefix="capture-")), float(prof.get("localisation.grid_res_m")), float(prof.get("footprint.height_m")))
        pair = gridfile.read(yaml)
        SCENE = {"res_m": pair.resolution_m, "origin": list(pair.origin), "width": pair.width, "height": pair.height, "cells": pair.cells}
    return SCENE


class Loc:
    def on_odom(self, t_ns, pose): pass
    def to_map(self, odom): return tuple(odom)


class Mem:
    def memory_pending(self): return False
    def add_frame(self, seen): pass


def navigator(prof) -> Navigator:
    nav = Navigator.__new__(Navigator)
    nav.range = plugins.load(prof)["range_sensing"]
    nav.layer_m, nav.fp, nav.goal_clearance_m = nav.range.layer_m, prof.footprint, None
    nav.blocked, nav._seen, nav._low, nav._map_raw = [], set(), {}, scene_grid(prof)
    nav._states = collections.deque(maxlen=40)
    nav.localisation, nav.loc, nav.suspects = Loc(), Mem(), Mem()
    nav._beat = nav._ranges = nav._returns = nav._body = nav.runlog = None
    nav._logging_failed, nav.frames_on, nav.floor_seen, nav._t0 = False, False, set(), time.monotonic()
    return nav


def state(t_ns, pose) -> dict:
    return {"t_ns": t_ns, "odom": {"position": [pose[0], pose[1], 0.0], "yaw": pose[2]}}


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def line(samples, t_ns):
    """The straight-line pose at t_ns between the recorded states (the test's own interpolation, the expected value)."""
    for (ta, a), (tb, b) in zip(samples, samples[1:]):
        if ta <= t_ns <= tb:
            f = (t_ns - ta) / (tb - ta)
            return (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), wrap(a[2] + f * wrap(b[2] - a[2])))
    return None


def run(c, latency_ms=0.0, state_first=False, stamp_ns=None, deliver_next=True):
    prof = profile(c["robot"])
    sid = next(k for k, v in prof.sensors.data.items() if isinstance(v, dict) and v.get("kind", k) == "range")
    if latency_ms:
        prof.data["sensors"][sid]["latency_ms"] = latency_ms
    nav = navigator(prof)
    for s, p in c["history"]:
        nav._on_state(state(s, p))
    if state_first:
        nav._on_state(state(*c["next_state"]))
    nav._on_frame({"t_ns": c["stamp_ns"] if stamp_ns is None else stamp_ns, "range_m": c["range_m"], "seq": 1})
    if deliver_next and not state_first:
        nav._on_state(state(*c["next_state"]))
    return nav


def off(fv, want):
    return math.hypot(fv.pose[0] - want[0], fv.pose[1] - want[1]), abs(wrap(fv.pose[2] - want[2]))


def expected_zero(c):
    return tuple(c["next_state"][1])


def expected_latency(c, latency_ms):
    samples = [(s, tuple(p)) for s, p in c["history"]] + [(c["next_state"][0], tuple(c["next_state"][1]))]
    return line(samples, c["stamp_ns"] - round(latency_ms * MS))


def point_of(pose, range_m, prof):
    mx = float(prof.get("sensors.range.mount.x_m")) if prof.get("sensors.range.mount.x_m") is not None else 0.0
    my = float(prof.get("sensors.range.mount.y_m", 0.0))
    ax, ay = mx + range_m, my
    return (pose[0] + math.cos(pose[2]) * ax - math.sin(pose[2]) * ay, pose[1] + math.sin(pose[2]) * ax + math.cos(pose[2]) * ay)


def check_robot(robot: str, latency_ms: float, label: str) -> None:
    cases = [c for c in CASES if c["robot"] == robot]
    lagged = [c for c in cases if c["pair_dt_ms"] < -30]
    res = []
    for c in lagged:
        nav = run(c, latency_ms=latency_ms)
        want = expected_zero(c) if not latency_ms else expected_latency(c, latency_ms)
        pos, yaw = off(nav._fv, want)
        res.append((pos, yaw, c))
    bad = [(round(p, 4), round(y, 3)) for p, y, _ in res if p > POS_TOL or y > YAW_TOL]
    check(f"{label}: {len(lagged)} frames that arrived before their state: each is placed with the pose at its capture time (stamp - {latency_ms:g} ms), within {POS_TOL * 1000:g} mm "
          f"and {YAW_TOL * 1000:g} mrad; {len(bad)} are not (worst yaw error {max(y for _, y, _ in res):.3f} rad, position {max(p for p, _, _ in res):.3f} m)", not bad, bad[:4])
    if robot != "ev3":
        return                  # the NXT's frames leave the same memory at either pose (the map explains them): its pose is the failing part
    prof = profile(robot)
    pts_bad = []
    for c in lagged:
        nav = run(c, latency_ms=latency_ms)
        want = expected_zero(c) if not latency_ms else expected_latency(c, latency_ms)
        new = nav._remember_frame(nav._fv, tuple(nav._fv.pose))
        exp = point_of(want, c["range_m"], prof)
        if c["range_m"] <= 0.8 and new and math.dist(new[0], exp) > 0.002:
            pts_bad.append((c["run"], c["seq"], round(math.dist(new[0], exp), 3)))
    check(f"{label}: the point each frame leaves in the obstacle memory is the point of the capture-time pose, within 2 mm (EV3)",
          not pts_bad, pts_bad[:4])


check_robot("ev3", 0.0, "EV3 ultrasonic, zero latency")
check_robot("nxt", 0.0, "NXT ultrasonic (MuJoCo engine), zero latency")
check_robot("ev3", 25.0, "EV3 ultrasonic, a declared latency of 25 ms")
check_robot("nxt", 60.0, "NXT ultrasonic, a declared latency of 60 ms")

# ---- the EV3's door gap ------------------------------------------------------------------------------------------------------------------
ev3 = [c for c in CASES if c["robot"] == "ev3"]
mem = navigator(profile("ev3"))
for c in ev3:
    n = run(c)
    mem._remember_frame(n._fv, tuple(n._fv.pose))
in_gap = [(round(x, 2), round(y, 2)) for x, y in mem.blocked if GAP[0] <= x <= GAP[1] and GAP[2] <= y <= GAP[3]]
check(f"EV3: the {len(ev3)} frames that put points in the door gap in live runs leave at most {GAP_AT_CAPTURE_POSE} there (the exact pose's own count; 12 at the stale pose)",
      len(in_gap) <= GAP_AT_CAPTURE_POSE, (len(in_gap), in_gap))

# ---- a frame too old to place ------------------------------------------------------------------------------------------------------------
for robot in ("ev3", "nxt"):
    c = next(x for x in CASES if x["robot"] == robot)
    spacing = (c["history"][-1][0] - c["history"][0][0]) // (len(c["history"]) - 1)
    late = c["history"][-1][0] + 4 * spacing                         # 200 ms past the newest state: beyond the cap of two spacings, no state in between
    nav = run(c, stamp_ns=late, deliver_next=False)
    fv = nav._fv
    check(f"{robot}: a frame stamped 4 state spacings ({4 * spacing / MS:g} ms) past the newest state is not placed: `placed` False, and nothing of it in the memory",
          getattr(fv, "placed", True) is False and nav._remember_frame(fv, tuple(c["history"][-1][1])) == [], getattr(fv, "placed", "no such flag"))

# ---- control: the state had already arrived -----------------------------------------------------------------------------------------------
c = next(x for x in CASES if x["robot"] == "ev3")
nav = run(c, state_first=True)
pos, yaw = off(nav._fv, expected_zero(c))
check("control: a frame whose state arrived first is placed with it (passes today)", pos <= POS_TOL and yaw <= YAW_TOL and getattr(nav._fv, "placed", True), (pos, yaw))

finish("RECORDED FRAMES PLACED WITH THE POSE AT THEIR CAPTURE TIME")
