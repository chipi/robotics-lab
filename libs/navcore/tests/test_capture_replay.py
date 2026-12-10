"""Recorded frames through the navigator's own frame path, placed with the pose at their capture time (docs/wip/EV3-NOPATH.md, stage 5): no robot, no simulator.

The cases (capture_cases.json) are frames of live runs of 2026-12-10, with the states the navigator held when each arrived and the state of the same gate sample
that came after it (legoconnect stamps a frame and its state alike, so the pose at the frame's capture is that state's belief). Each is pushed through `_on_state`
and `_on_frame` of a navigator built without sockets, with the profile's own range plugin; the pose the frame ends up with (`navigator._fv.pose`) is judged:

  zero latency      a frame that arrived before its state is placed with that state's pose once it is there (1 mm, 1 mrad); the EV3's 13 gap frames put no more
                    points in the door gap than the exact pose does (5 of 13; 12 at the stale pose; what remains is the belief's own error, not the lag);
  declared latency  a sensor that declares `latency_ms` (25 ms on the EV3's, 60 ms on the NXT's, as a test sets it) is placed with the pose at stamp - latency,
                    interpolated between the states round it;
  not placed        a frame whose bracket does not close within the cap (the state after it arrives 300 ms later: states were lost) is flagged `placed` False and
                    nothing of it joins the obstacle memory; so is the oldest of five frames waiting for a state;
  the tick          a frame still waiting at a tick is not lost: the tick after its state arrives takes it (threaded: the state on another thread, after the tick);
  the reflex        a waiting frame's blocking distance and the sensor's nearest echo are there at once: nothing waits for a state;
  the record        the placed frame's payload carries `capture` (the time it describes, the states round it, whether and why); a frame of a run without it is read as it was;
  control           a frame whose state had already arrived is placed with it at once.

The tolerance is the fixture's own: the expected pose is a recorded belief (or the straight line between two), not a truth, so 1 mm and 1 mrad. The measured lag it
removes: the EV3's heading lag p90 0.21 rad, max 0.27; the NXT on MuJoCo p90 0.09, max 0.106.
Run: `uv run python tests/test_capture_replay.py` in libs/navcore."""

import collections
import json
import math
import random
import tempfile
import threading
import time
from pathlib import Path

from navcore import plugins
from navcore.navigator import Navigator
from runfile import gridfile, scenefile, scenemap, validate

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
    def __init__(self):
        self.frames = 0

    def memory_pending(self): return False
    def add_frame(self, seen): self.frames += 1


def navigator(prof) -> Navigator:
    nav = Navigator.__new__(Navigator)
    nav.range = plugins.load(prof)["range_sensing"]
    nav.layer_m, nav.fp, nav.goal_clearance_m = nav.range.layer_m, prof.footprint, None
    nav.blocked, nav._seen, nav._low, nav._map_raw = [], set(), {}, scene_grid(prof)
    nav._states = collections.deque(maxlen=40)
    nav._pending, nav._placed, nav._capture_lock, nav._fv = collections.deque(), collections.deque(maxlen=8), threading.Lock(), None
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


def prof_of(c, latency_ms=0.0):
    prof = profile(c["robot"])
    sid = next(k for k, v in prof.sensors.data.items() if isinstance(v, dict) and v.get("kind", k) == "range")
    if latency_ms:
        prof.data["sensors"][sid]["latency_ms"] = latency_ms
    return prof


def run(c, latency_ms=0.0, state_first=False, stamp_ns=None, next_state=None, deliver_next=True):
    nav = navigator(prof_of(c, latency_ms))
    for s, p in c["history"]:
        nav._on_state(state(s, p))
    if state_first:
        nav._on_state(state(*c["next_state"]))
    nav._on_frame({"t_ns": c["stamp_ns"] if stamp_ns is None else stamp_ns, "range_m": c["range_m"], "seq": 1})
    if deliver_next and not state_first:
        nav._on_state(state(*(next_state or c["next_state"])))
    return nav


def off(fv, want):
    return math.hypot(fv.pose[0] - want[0], fv.pose[1] - want[1]), abs(wrap(fv.pose[2] - want[2]))


def expected_zero(c):
    return tuple(c["next_state"][1])


def expected_latency(c, latency_ms):
    samples = [(s, tuple(p)) for s, p in c["history"]] + [(c["next_state"][0], tuple(c["next_state"][1]))]
    return line(samples, c["stamp_ns"] - round(latency_ms * MS))


def point_of(pose, range_m, prof):
    ax, ay = float(prof.get("sensors.range.mount.x_m", 0.0)) + range_m, float(prof.get("sensors.range.mount.y_m", 0.0))
    return (pose[0] + math.cos(pose[2]) * ax - math.sin(pose[2]) * ay, pose[1] + math.sin(pose[2]) * ax + math.cos(pose[2]) * ay)


def check_robot(robot: str, latency_ms: float, label: str) -> None:
    cases = [c for c in CASES if c["robot"] == robot]
    lagged = [c for c in cases if c["pair_dt_ms"] < -30]
    res = []
    for c in lagged:
        nav = run(c, latency_ms=latency_ms)
        want = expected_zero(c) if not latency_ms else expected_latency(c, latency_ms)
        fv = nav._fv
        pos, yaw = off(fv, want) if getattr(fv, "pose", None) is not None else (9.9, 9.9)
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
        new = nav._take_placed(tuple(want))
        exp = point_of(want, c["range_m"], prof)
        if c["range_m"] <= 0.8 and new and math.dist(new[0], exp) > 0.002:
            pts_bad.append((c["run"], c["seq"], round(math.dist(new[0], exp), 3)))
    check(f"{label}: the point each frame leaves in the obstacle memory is the point of the capture-time pose, within 2 mm (EV3)", not pts_bad, pts_bad[:4])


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

# ---- not placed: the bracket does not close within the cap, and the waiting is bounded ----------------------------------------------------
for robot in ("ev3", "nxt"):
    c = next(x for x in CASES if x["robot"] == robot)
    late = (c["stamp_ns"] + 300 * MS, c["next_state"][1])               # the states between were lost
    nav = run(c, next_state=late)
    fv = nav._fv
    check(f"{robot}: the state after the frame arrives 300 ms late (states lost): the bracket is wider than the cap, the frame is not placed (`placed` False, a reason in its record), "
          f"and nothing of it joins the memory", fv.placed is False and fv.pose is None and nav._take_placed((0.0, 0.0, 0.0)) == [] and fv.capture["placed"] is False
          and "wider than the cap" in fv.capture["why"], getattr(fv, "capture", None))
c = next(x for x in CASES if x["robot"] == "ev3")
nav = navigator(prof_of(c))
for s, p in c["history"]:
    nav._on_state(state(s, p))
frames = []
for k in range(5):
    nav._on_frame({"t_ns": c["stamp_ns"] + k * 10 * MS, "range_m": c["range_m"], "seq": k})
    frames.append(nav._fv)
check("five frames waiting for a state, the PENDING_KEEP of four: the oldest is pushed out, not placed and flagged; the other four still wait",
      frames[0].placed is False and "pushed out" in frames[0].capture["why"] and all(f.placed == "waiting" for f in frames[1:]) and len(nav._pending) == 4,
      [f.placed for f in frames])

# ---- a restart of the odometry between the two states: nothing is interpolated across it ---------------------------------------------------
c = next(x for x in CASES if x["robot"] == "ev3" and x["pair_dt_ms"] < -30)
nav = navigator(prof_of(c))
for s_, p_ in c["history"]:
    nav._on_state(dict(state(s_, p_), epoch=1))
nav._on_frame({"t_ns": c["stamp_ns"] - 20 * MS, "range_m": c["range_m"], "seq": 1})        # 20 ms before the state of the other epoch, between the two
nav._on_state(dict(state(*c["next_state"]), epoch=2))        # the gate reconnected: its odometry starts again
check("the state after the frame is of another epoch (the odometry restarted): the frame is not placed, the reason says so, nothing of it joins the memory",
      nav._fv.placed is False and "restarted" in nav._fv.capture["why"] and nav._take_placed((0.0, 0.0, 0.0)) == [], nav._fv.capture)

# ---- the tick does not lose a frame that was waiting ---------------------------------------------------------------------------------------
lag = next(c for c in ev3 if c["pair_dt_ms"] < -30 and run(c, state_first=True)._take_placed(tuple(expected_zero(c))))      # one whose exact pose leaves a point
exact = run(lag)
want_pts = exact._take_placed(tuple(expected_zero(lag)))
nav = navigator(prof_of(lag))
for s, p in lag["history"]:
    nav._on_state(state(s, p))
nav._on_frame({"t_ns": lag["stamp_ns"], "range_m": lag["range_m"], "seq": 1})
at_tick = nav._take_placed(tuple(lag["history"][-1][1]))                # the tick comes while the frame waits
nav._on_state(state(*lag["next_state"]))
next_tick = nav._take_placed(tuple(lag["next_state"][1]))
check("a frame still waiting at a tick gives the tick nothing, is placed when its state arrives, and the next tick remembers it (the memory is the exact pose's)",
      at_tick == [] and len(next_tick) == len(want_pts) and (not want_pts or math.dist(next_tick[0], want_pts[0]) < 1e-6) and want_pts and nav._take_placed((0.0, 0.0, 0.0)) == [],
      (at_tick, next_tick, want_pts))

# ---- threaded: the frame on the depth thread, the state on the state thread after the tick, placed once ----------------------------------
random.seed(7)
miss = []
for trial in range(40):
    c = ev3[trial % len(ev3)]
    nav = navigator(prof_of(c))
    for s, p in c["history"]:
        nav._on_state(state(s, p))
    taken, errors = [], []
    ticking = threading.Event()

    def depth():
        try:
            time.sleep(random.random() * 0.003)
            nav._on_frame({"t_ns": c["stamp_ns"], "range_m": c["range_m"], "seq": 1})
        except Exception as e:      # noqa: BLE001
            errors.append(e)

    def states():
        try:
            time.sleep(random.random() * 0.006)
            nav._on_state(state(*c["next_state"]))
        except Exception as e:      # noqa: BLE001
            errors.append(e)

    def tick():
        for _ in range(8):
            taken.extend(nav._take_placed(tuple(c["next_state"][1])))
            time.sleep(0.001)

    threads = [threading.Thread(target=f) for f in (depth, states, tick)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    taken.extend(nav._take_placed(tuple(c["next_state"][1])))
    exp = navigator(prof_of(c))
    ex = run(c)
    want = ex._take_placed(tuple(c["next_state"][1]))
    fv = nav._fv
    if errors or fv.placed is not True or off(fv, expected_zero(c))[0] > POS_TOL or off(fv, expected_zero(c))[1] > YAW_TOL or nav.suspects.frames != 1 or len(taken) != len(want):
        miss.append((trial, c["seq"], [str(e) for e in errors], fv.placed, nav.suspects.frames, len(taken), len(want)))
check("threaded, 40 interleavings of the depth thread, the state thread and a ticking thread: every frame is placed once (the floor and the suspects fed once), at its pose, "
      "and remembered once, wherever the state fell against the tick", not miss, miss[:3])

# ---- the reflex does not wait --------------------------------------------------------------------------------------------------------
c = next(x for x in CASES if x["robot"] == "ev3")
nav = navigator(prof_of(c))
for s, p in c["history"]:
    nav._on_state(state(s, p))
nav.range.on_frame = nav._on_frame
t0 = time.monotonic()
nav.range.feed({"t_ns": c["stamp_ns"], "range_m": 0.30, "seq": 1})        # 0.30 m ahead: inside the body's corridor
took = time.monotonic() - t0
fv = nav._fv
check(f"a frame with no state after it yet: the call returns at once ({took * 1000:.1f} ms), the sensor's nearest echo is 300 mm, and the frame is the newest with its blocking distance "
      f"({fv.block}) set, still waiting for a pose (placed: waiting)", took < 0.05 and nav.range.nearest_mm() == 300.0 and fv.block is not None and fv.placed == "waiting" and fv.pose is None,
      (took, nav.range.nearest_mm(), fv.block, fv.placed))
dropped = nav._drop_pose(fv, (9.0, 9.0, 0.0))
check("a cliff stop on a frame not yet placed puts its drops at the nearest state's pose, not the tick's, and says so (drop memory is never lost)",
      tuple(dropped) == tuple(c["history"][-1][1]), dropped)

# ---- the record ----------------------------------------------------------------------------------------------------------------------
c = next(x for x in CASES if x["robot"] == "ev3" and x["pair_dt_ms"] < -30)
nav = run(c)
p = nav._fv.payload()
cap = p.get("capture")
check("the placed frame's payload carries `capture`: the time it describes, the states round it as {t_ns, odom}, placed, and why; and the runfile validator takes it",
      cap and cap["ns"] == c["stamp_ns"] and cap["placed"] is True and cap["why"] == "at a state's stamp" and [s["t_ns"] for s in cap["states"]] == [c["next_state"][0]]
      and validate.check(1.0, "range_frame", p, 0.0) is None, (cap, validate.check(1.0, "range_frame", p, 0.0)))
legacy = {k: v for k, v in p.items() if k != "capture"}
bad = dict(p, capture={"ns": "late", "placed": True})
check("a record without `capture` (a run before it) validates as it was; a malformed one is refused", validate.check(1.0, "range_frame", legacy, 0.0) is None
      and validate.check(1.0, "range_frame", bad, 0.0) is not None)

# ---- control: the state had already arrived ----------------------------------------------------------------------------------------------
c = next(x for x in CASES if x["robot"] == "ev3")
nav = run(c, state_first=True)
pos, yaw = off(nav._fv, expected_zero(c))
check("control: a frame whose state arrived first is placed with it at once", pos <= POS_TOL and yaw <= YAW_TOL and nav._fv.placed is True and not nav._pending, (pos, yaw))

finish("RECORDED FRAMES PLACED WITH THE POSE AT THEIR CAPTURE TIME")
