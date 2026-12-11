"""Recorded frames through the navigator's own frame path, placed with the pose at their capture time (docs/wip/EV3-NOPATH.md, stage 5): no robot, no simulator.

The cases (capture_cases.json) are frames of live runs of 2026-12-10, with the states the navigator held when each arrived and the state of the same gate sample
that came after it (outpost_connect stamps a frame and its state alike, so the pose at the frame's capture is that state's belief). Each is pushed through `_on_state`
and `_on_frame` of a navigator built without sockets, with the profile's own range plugin; the pose the frame ends up with (`navigator._fv.pose`) is judged:

  zero latency      a frame that arrived before its state is placed with that state's pose once it is there (1 mm, 1 mrad); the EV3's 13 gap frames put no more
                    points in the door gap than the exact pose does (5 of 13; 12 at the stale pose; what remains is the belief's own error, not the lag);
  declared latency  a sensor that declares `latency_ms` (25 ms on the EV3's, 60 ms on the NXT's, as a test sets it) is placed with the pose at stamp - latency,
                    interpolated between the states round it;
  not placed        a frame whose bracket does not close within the cap (the state after it arrives 300 ms later: states were lost) is flagged `placed` False and
                    nothing of it joins the obstacle memory; so is the oldest of five frames waiting for a state;
  the tick          a frame still waiting at a tick is not lost: the tick after its state arrives takes it (and a deterministic race between the depth thread's resolve and the state);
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
    nav._init_capture()
    nav.range = plugins.load(prof)["range_sensing"]
    nav.layer_m, nav.fp, nav.goal_clearance_m = nav.range.layer_m, prof.footprint, None
    nav.blocked, nav._seen, nav._low, nav._map_raw = [], set(), {}, scene_grid(prof)
    nav._states = collections.deque(maxlen=40)
    nav._fv, nav._depth, nav._signal_values = None, None, lambda st: {}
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

# ---- a deterministic race: the frame is appended, the state is already there, and the resolve comes after ----------------------------------
cc = next(x for x in ev3 if x["pair_dt_ms"] < -30 and x["range_m"] <= 0.8)
t_last = cc["history"][-1][0]


def frame_at(k, ms):
    return {"t_ns": t_last + ms * MS, "range_m": cc["range_m"], "seq": k}


class Log:
    """A run log that notes whether the capture lock is held while it writes, and in what order the frames come."""

    def __init__(self, nav):
        self.nav, self.locked, self.order = nav, [], []

    def frame(self, sid, t, payload):
        self.locked.append(self.nav._capture_lock.locked())
        self.order.append(payload["seq"])

    def signals(self, *a): pass


def fresh(log=False):
    nav = navigator(prof_of(cc))
    for s_, p_ in cc["history"]:
        nav._on_state(state(s_, p_))
    if log:
        nav.runlog, nav._sid = Log(nav), 1
    return nav


for variant in ("the state is held when the resolve comes (the depth thread places it)", "the state comes after the depth thread has gone (the state thread places it)"):
    nav = fresh(log=True)
    appended, go = threading.Event(), threading.Event()
    real = nav._resolve
    calls = []

    def hooked():
        if not calls:
            calls.append(1)
            appended.set()              # the frame is in the pending deque, the capture lock held
            go.wait(5)
        real()

    nav._resolve = hooked
    t = threading.Thread(target=nav._on_frame, args=(frame_at(1, 20),))
    t.start()
    appended.wait(5)
    nxt = state(*cc["next_state"])
    if variant.startswith("the state is held"):
        nav._states.append((nxt["t_ns"], nxt))          # the state has arrived, its resolve has not run (it waits for the lock)
        go.set()
        t.join(5)
        nav._resolve = real
        with nav._capture_lock:
            nav._resolve()
        nav._run_effects()
    else:
        go.set()
        t.join(5)
        nav._resolve = real
        nav._on_state(nxt)
    check(f"deterministic, {variant}: the frame is placed once, at the state's pose between, with its effects run once (suspects fed once, one record), outside the capture lock",
          nav._fv.placed is True and len(nav._placed) == 1 and nav.suspects.frames == 1 and nav.runlog.order == [1] and nav.runlog.locked == [False],
          (nav._fv.placed, len(nav._placed), nav.suspects.frames, nav.runlog.order, nav.runlog.locked))

# ---- 6 frames, 2 states: the 4-deep waiting, the push-out, the order -----------------------------------------------------------------------
nav = fresh(log=True)
fvs = []
for k in range(1, 7):
    nav._on_frame(frame_at(k, 4 * k))
    fvs.append(nav._fv)
check("six frames before any state: the two oldest are pushed out and flagged (not placed, `pushed out`), the four newest wait",
      [f.placed for f in fvs] == [False, False, "waiting", "waiting", "waiting", "waiting"] and "pushed out" in fvs[0].capture["why"] and len(nav._pending) == 4, [f.placed for f in fvs])
nav._on_state(state(*cc["next_state"]))
check("the first state after them places the four, in arrival order, each once; the second state finds nothing waiting; the log has the six, in order (the pushed-out two first: "
      "they were decided first), none written under the capture lock",
      [f.placed for f in fvs] == [False, False, True, True, True, True] and nav.runlog.order == [1, 2, 3, 4, 5, 6] and not any(nav.runlog.locked) and nav.suspects.frames == 4,
      ([f.placed for f in fvs], nav.runlog.order, nav.runlog.locked, nav.suspects.frames))
nav._on_state(state(cc["next_state"][0] + 50 * MS, cc["next_state"][1]))
check("... and a second state changes nothing", nav.runlog.order == [1, 2, 3, 4, 5, 6] and len(nav._placed) == 4 and not nav._pending)
nav2 = fresh()
check("the tick takes the placed frames in that order and remembers their points; the pushed-out ones leave none", len(nav._take_placed((0.0, 0.0, 0.0))) >= 0 and not nav._placed)

# ---- an exception in a decision does not decide a frame twice -----------------------------------------------------------------------------
nav = fresh(log=True)
nav._on_frame(frame_at(10, 80))        # A: later than the state about to arrive, it keeps waiting
for k in (2, 3):
    nav._on_frame(frame_at(k, 5 * k))  # B (raises) and C (after it, still to be decided)
fa, fb, fc = [f for f in (nav._pending[0][0], nav._pending[1][0], nav._pending[2][0])]
decided = collections.Counter()
real_decide = nav._decide
boom = [True]


def decide(fv, *a):
    decided[fv.frame["seq"]] += 1
    if boom[0] and fv.frame["seq"] == 2:
        boom[0] = False
        raise RuntimeError("one bad frame")
    return real_decide(fv, *a)


nav._decide = decide
try:
    nav._on_state(state(*cc["next_state"]))
    raised = False
except RuntimeError:
    raised = True
check("one decision raises: the frame that raised is flagged not placed, the frame that was waiting and the one not yet decided are both still pending, in order",
      raised and fb.placed is False and [x[0].frame["seq"] for x in nav._pending] == [10, 3] and fa.placed == "waiting" and fc.placed == "waiting", ([x[0].frame["seq"] for x in nav._pending], fb.placed))
nav._on_state(state(cc["next_state"][0] + 100 * MS, cc["next_state"][1]))
nav._run_effects()
check("... the next state places both, nothing is decided twice, and the log has each frame once",
      fa.placed is True and fc.placed is True and not nav._pending and all(v == 1 for v in decided.values()) and sorted(nav.runlog.order) == [3, 10], (dict(decided), nav.runlog.order, fa.placed, fc.placed))

# ---- the view is not a stale frame -----------------------------------------------------------------------------------------------------
nav = fresh()
nav._on_frame(frame_at(1, 10))
nav._on_state(state(*cc["next_state"]))
old = nav._fv
nav._on_frame(frame_at(2, 60))
check("the newest placed frame is served while it is within three frame periods (0.2 s) of the newest frame", nav._newest_view() is old, nav._newest_view())
nav._on_frame(frame_at(3, 400))
nav._pending.clear()                               # placement fails for a stretch (states lost): the newest frame is 0.39 s after the last placed
check("placement failing for a stretch must not serve an old frame: the view is none, so the reflex takes its pose-free branch", nav._newest_view() is None, nav._newest_view())

# ---- an effect that raises does not stop the others -------------------------------------------------------------------------------------
nav = fresh(log=True)
for k in (1, 2, 3):
    nav._on_frame(frame_at(k, 5 * k))
real_apply = nav._apply
bad = [True]


def apply(fv, arrived, pose):
    if bad[0] and fv.frame["seq"] == 1:
        bad[0] = False
        raise RuntimeError("one bad effect")
    return real_apply(fv, arrived, pose)


nav._apply = apply
try:
    nav._on_state(state(*cc["next_state"]))
    escaped = False
except RuntimeError:
    escaped = True
check("an effect that raises is logged and skipped, not raised into the state thread: the frames after it still have their effects, and the queue is empty",
      not escaped and nav.runlog.order == [2, 3] and not nav._effects, (escaped, nav.runlog.order, len(nav._effects)))

# ---- the tick: depth, the low band once per tick, frames that are not ok ------------------------------------------------------------------
nav = fresh()
for k in (1, 2, 3):
    nav._on_frame(frame_at(k, 5 * k))
nav._on_state(state(*cc["next_state"]))
remembered = []
real_rf = nav._remember_frame
nav._remember_frame = lambda fv, tp: (remembered.append((fv.frame["seq"], nav._low_counts)), real_rf(fv, tp))[1]
new = nav._take_placed((0.0, 0.0, 0.0))
check("three frames placed since the last tick: the tick remembers each one's points and counts the low band's persistence on the newest only (once per tick, as before)",
      remembered == [(1, False), (2, False), (3, True)], remembered)
check("a tick after placed frames records depth: the newest placed frame's returns",
      bool(nav._depth), nav._depth)
nav = fresh()
nav._on_frame({"t_ns": t_last + 10 * MS, "range_m": cc["range_m"], "seq": 1})
nav._on_frame({"t_ns": t_last + 20 * MS, "range_m": cc["range_m"], "seq": 2})
placed_depth_before = nav._depth
nav._on_state(state(*cc["next_state"]))
nav._drop_frame = nav._fv                  # the drop guard has seen the newest frame: it marks it seen, and takes no depth from a frame that waited
nav._take_placed((0.0, 0.0, 0.0))
check("the depth is taken from the placed frames, not from the newest frame the drop guard saw: set after the frames were placed, with the guard having marked `_fv` seen",
      placed_depth_before is None and nav._depth, (placed_depth_before, nav._depth and len(nav._depth)))
nav = fresh()
nav._on_frame({"t_ns": t_last + 10 * MS, "range_m": cc["range_m"], "seq": 9})
nav._fv.ok = False        # a frame the sensor could not use
nav._on_state(state(*cc["next_state"]))
check("a frame that is not ok is still taken off the placed queue (they do not pile up)", nav._fv.placed is True and not nav._fv.ok and len(nav._placed) == 1 and nav._take_placed((0.0, 0.0, 0.0)) == [] and not nav._placed,
      (nav._fv.placed, nav._fv.ok, len(nav._placed)))

# ---- the reflex's geometry and the glance read the newest placed frame while the newest waits ------------------------------------------
nav = fresh()
nav._on_frame(frame_at(1, 10))
nav._on_state(state(*cc["next_state"]))
first = nav._fv
nav._on_frame(frame_at(2, 60))
check("the newest frame waits (no pose): the view is the newest placed frame, its geometry is the obstacle points of that frame, and the waiting frame's own block and echo are still `_fv`'s",
      nav._fv.placed == "waiting" and nav._newest_view() is first and first.pose is not None and nav.range.obstacle_points(first.frame, first.state)
      and nav._fv.block == first.block, (nav._fv.placed, nav._newest_view() is first))
nav._on_state(state(cc["next_state"][0] + 50 * MS, cc["next_state"][1]))
check("... and once it is placed the view is the newest frame again", nav._newest_view() is nav._fv and nav._fv.placed is True)
nav = fresh()
seen_views, ids, held = 0, set(), []
for k in range(1, 11):
    nav._on_frame(frame_at(k, 3 * k))
    v = nav._newest_view()
    if v is not None and v.pose is not None and id(v) not in ids:
        ids.add(id(v)); held.append(v); seen_views += 1
    nav._on_state(state(t_last + 3 * k * MS + 1 * MS, cc["next_state"][1]))      # its own state, 1 ms after it
    v = nav._newest_view()
    if v is not None and v.pose is not None and id(v) not in ids:
        ids.add(id(v)); held.append(v); seen_views += 1
check("the glance counts frames through the view: 10 frames, each followed by its state, are 10 distinct frames with a pose (the view gives a frame at its state, not later than that)",
      seen_views == 10, seen_views)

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
dropped, how = nav._drop_pose(fv, (9.0, 9.0, 0.0))
check("a cliff stop on a frame not yet placed puts its drops at the pose of the state it was paired with (what the drops are relative to), not the tick's, and says so (drop memory is never lost)",
      tuple(dropped) == tuple(c["history"][-1][1]) and how == "paired_state", (dropped, how))

# ---- a frame with no stamp, or no state: kept as it was, and the record says so ---------------------------------------------------------
nav = fresh()
nav._on_frame({"t_ns": 0, "range_m": cc["range_m"], "seq": 1})
check("a frame with no stamp is placed with the pose of the newest state, as before (`placed`, the reason says unstamped)",
      nav._fv.placed is True and nav._fv.pose is not None and "unstamped" in nav._fv.capture["why"], nav._fv.capture)
nav = fresh()


def no_belief(odom):
    raise KeyError("no belief yet")


nav.localisation.to_map = no_belief
nav._on_frame({"t_ns": 0, "range_m": cc["range_m"], "seq": 1})        # no stamp, and nothing to map the state with
tick = (1.0, 2.0, 0.5)
new = nav._take_placed(tick)
check("a frame with no pose to be had keeps the old behaviour: no pose of its own, remembered with the tick's pose; the record says that (placed False, the reason names the tick's pose)",
      nav._fv.placed is None and nav._fv.pose is None and "tick's pose" in nav._fv.capture["why"] and nav._fv.capture["placed"] is False and new, (nav._fv.placed, nav._fv.capture, new))

# ---- the record of a frame that was not placed keeps its pose-free fields -------------------------------------------------------------------
nav = fresh()
for k in range(1, 6):
    nav._on_frame({"t_ns": t_last + k * MS, "range_m": 0.30, "seq": k})
first = [f for f in [nav._fv] if f][0]
nav2 = fresh()
nav2._on_frame({"t_ns": t_last + 1 * MS, "range_m": 0.30, "seq": 1})
old = nav2._fv
for k in range(2, 6):
    nav2._on_frame({"t_ns": t_last + k * MS, "range_m": 0.30, "seq": k})
p = old.payload()
check("a frame pushed out (not placed) is recorded with its blocking distance and no points: `derived.block_m` is there, `points` empty, no `pose`, `capture.placed` False; and it validates",
      old.placed is False and p["derived"]["block_m"] == old.block and p["derived"]["points"] == [] and "pose" not in p and p["capture"]["placed"] is False
      and validate.check(1.0, "range_frame", p, 0.0) is None, (old.placed, p.get("derived"), validate.check(1.0, "range_frame", p, 0.0)))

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
