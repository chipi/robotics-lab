"""The navigator's own run in format 2 and the replay check (ADR-0014): a depth frame paired with the state nearest its time,
derived once (FrameView) and logged with everything a replay needs; the IMU and the navigator's values as signals; a decision
on the event of the rule that fired; an evaluation's goals as segments, a navigator that is no longer the current one dropped;
a failing writer costing the run, never the navigator; `duck-replay` finding the log complete, and finding it incomplete when
what the navigator derived is not what its inputs give. No simulator.
Run: cd robots/duck && uv run python tests/test_replay.py"""

import collections
import contextlib
import io
import json
import math
import sys
import tempfile
from pathlib import Path

from runfile.mcapio import Follower

from duck_lab import replay
from duck_lab.plugins.tof8x8 import Tof8x8
from duck_lab.plugins.tof8x8 import rotate
from navcore.frames import Localizer
from duck_lab.nav.run import Navigator, load_tof
from navcore.decision import decision
from navcore.goals import NO_PROGRESS_S, Progress
from duck_lab.plugins.tof8x8 import FrameView
from duck_lab.nav.runlog import RunLog, SIGNALS
from navcore.side_drops import SuspectMemory
from duck_lab.profile import load as load_profile

P = load_profile("sim")
FIX = P.localisation.fix
REFLEX = P.footprint.radius_m + P.sensors.tof8x8.reflex_margin_m
SENSOR = Tof8x8(P, mount={"pitch_offset_deg": 3.0, "range_kind": "axial"})      # what the frames below are built for: the real duck's mount

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def robot_state(t_ns, pitch_deg=25.0, height=0.118, trunk_pitch=0.0, x=0.0):
    p = math.radians(pitch_deg) / 2
    h = math.radians(trunk_pitch) / 2
    return {"t_ns": t_ns, "odom": {"position": [x, 0.0, height], "yaw": 0.0},
            "imu": {"quat": [math.cos(h), 0.0, math.sin(h), 0.0], "gyro": [0.0, 0.5, 0.0]},
            "frames": {"tof": {"pos": [0.08, 0.0, 0.11], "quat": [math.cos(p), 0.0, math.sin(p), 0.0]}}}


def frame_for(st, t_ns, seq, floor_until_m=None, drop_m=0.3):
    """The frame the sensor would send over flat floor, the floor dropping by drop_m beyond floor_until_m."""
    height, q = SENSOR.sensor_pose(st)
    dist = []
    for beam in SENSOR.beams:
        d = rotate(q, beam)
        if d[2] >= -0.01:
            dist.append(2000)
            continue
        t = -height / d[2]
        if floor_until_m is not None and t * math.hypot(d[0], d[1]) > floor_until_m:
            t = -(height + drop_m) / d[2]
        dist.append(int(t * beam[0] * 1000))
    return {"seq": seq, "t_ns": t_ns, "rows": 8, "cols": 8, "distance_mm": dist, "status": [5] * 64}


def navigator(runlog=None):
    """A Navigator with its sockets left out: what the stream threads call, and what they need."""
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.configure(P)
    nav.scale, nav.loc = 1.0, Localizer(FIX)
    nav.localisation.belief = nav.loc
    nav.range = Tof8x8(P, mount={"pitch_offset_deg": 3.0, "range_kind": "axial"})      # the stand-in was always on the real duck's mount
    nav.range.nearest_mm = lambda: 410
    nav.loc.map_from_odom = (1.2345678901, 2.3456789012, 0.1234567890)     # not round numbers: the pose a frame was placed with is kept as it was
    nav._t0, nav.runlog, nav._sid = __import__("time").monotonic(), runlog, runlog.new_session() if runlog else None
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.floor_seen = set()
    nav.suspects = SuspectMemory(P.sensors.tof8x8.side_drops.suspect_frames, P.sensors.tof8x8.side_drops.suspect_ratio, P.sensors.tof8x8.side_drops.clear_m)
    nav._low = {}
    return nav


MS = 1_000_000
with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp)

    # ---- the pairing: the state nearest the frame's time, the newest for a frame with no time ------------------------
    nav = navigator()
    for k in range(5):
        nav._on_state(robot_state(1_000_000_000 + k * 50 * MS))
    st, dt = nav._pair(1_000_000_000 + 120 * MS)
    check("a frame is paired with the state nearest its time (states at 0, 50, 100, 150, 200 ms; the frame at 120 ms: the 100 ms one)",
          st["t_ns"] == 1_000_000_000 + 100 * MS and abs(dt - (-20.0)) < 1e-9, (st["t_ns"], dt))
    st, dt = nav._pair(1_000_000_000 + 130 * MS)
    check("... and the 150 ms one when that is nearer, the difference positive (the state after the frame)", st["t_ns"] == 1_000_000_000 + 150 * MS and abs(dt - 20.0) < 1e-9, dt)
    check("a frame with no time is paired with the newest state, with no difference to say",
          nav._pair(0) == (nav._states[-1][1], None) and navigator()._pair(5) == (None, None))

    # ---- a frame, derived once ---------------------------------------------------------------------------------------
    s0 = robot_state(1_000_000_000 + 100 * MS)
    fr = frame_for(s0, 1_000_000_000 + 120 * MS, 7, floor_until_m=0.45)
    fv = SENSOR.derive(fr, s0, -20.0, (1.0, 2.0, 0.0))
    check("the drop ahead is in the frame's drop points; the points are in map metres, rounded", fv.ok and fv.drops and fv.points
          and all(round(v, 3) == v for q in fv.points for v in q[:3]) and min(d[2] for d in fv.drops) < 0.6, (len(fv.drops), fv.points[:1]))
    pl = fv.payload()
    check("its record carries the raw frame, both times, the paired state's replay fields, the pose and what was derived",
          pl["distance_mm"] == fr["distance_mm"] and pl["frame_t_ns"] == fr["t_ns"] and pl["state_t_ns"] == s0["t_ns"] and pl["pair_dt_ms"] == -20.0
          and pl["seq"] == 7 and pl["state"]["odom_z"] == 0.118 and pl["pose"] == [1.0, 2.0, 0.0]
          and pl["derived"]["points"] == fv.points and len(pl["derived"]["drop_points"]) == len(fv.drops), sorted(pl))
    wall = {"seq": 8, "t_ns": fr["t_ns"], "rows": 8, "cols": 8, "distance_mm": [300] * 64, "status": [5] * 64}
    fw = SENSOR.derive(wall, s0, -20.0, (1.0, 2.0, math.pi / 2))          # the frame's pose: at (1, 2), facing +y
    mem = navigator()
    mem._seen, mem.blocked = set(), []
    got = mem._remember_frame(fw, (0.0, 0.0, 0.0))                     # the tick's pose, some way off
    check("a frame's obstacle points are remembered with the pose of the state it was paired with, not the tick's",
          got and all(q[1] > 2.1 and abs(q[0] - 1.0) < 0.3 for q in got), got[:3])
    check("a state without what the cliff check needs gives a frame that is logged but not derived",
          not SENSOR.derive(fr, {"t_ns": 1}, None, None).ok and "state" not in SENSOR.derive(fr, {"t_ns": 1}, None, None).payload())

    # ---- a run written by the navigator's own threads and loop -------------------------------------------------------
    rl = RunLog(data, "apartment", "explore99", "exploration", None)
    nav = navigator(rl)
    nav.range.nearest_mm = lambda: 380
    nav.sense = {"room_m": 0.2, "turning": 1}
    for k in range(10):
        nav._on_state(robot_state(1_000_000_000 + k * 50 * MS, trunk_pitch=2.0 * k, x=0.01 * k))
    frames_in = []
    for k in range(6):
        f = frame_for(robot_state(0), 1_000_000_000 + (60 + 70 * k) * MS, 100 + k, floor_until_m=0.4 if k >= 2 else None)
        nav._on_frame(f)
        frames_in.append(nav._fv)
    nav.runlog.row(nav._sid, {"t": 0.05, "pose": [1.0, 2.0, 0.0], "truth": [0.0, 0.0, 0.0], "vx": 0.2, "vyaw": 0.0, "depth": frames_in[-1].points})
    nav.runlog.row(nav._sid, {"t": 0.1, "event": "cliff_stop", "drop_m": 0.4, "pose": [1.0, 2.0, 0.0],
                              "decision": decision("cliff_stop", "a drop ahead seen in 3 frames in a row", drop_m=0.4, stop_m=0.6, streak=3)})
    nav.runlog.row(nav._sid, {"t": 0.2, "pose": [1.1, 2.0, 0.0], "truth": [0.1, 0.0, 0.0], "vx": 0.2, "vyaw": 0.0, "depth": frames_in[0].points})
    path = rl.finish()
    recs = Follower(path.parent, keep_raw=True).poll()
    kinds = [k for _, k, _ in recs]
    run_rec = recs[0][2]
    check("the run is key duck/apartment/explore99, declares the IMU and decision signals, and is compacted when finished",
          run_rec["key"] == "duck/apartment/explore99" and [s["name"] for s in run_rec["signals"]] == [s["name"] for s in SIGNALS]
          and path.name == "run.mcap" and not (path.parent / "run.live.mcap").exists() and kinds[-1] == "end", kinds[:3])
    check("every frame the sensor sent is a depth_frame record, in order", kinds.count("depth_frame") == 6
          and [p["seq"] for _, k, p in recs if k == "depth_frame"] == list(range(100, 106)))
    sig = [p["values"] for _, k, p in recs if k == "signals"]
    check("a signals record per state sample with the IMU values and the navigator's, nothing absent written as zero",
          len(sig) == 10 and {"pitch_deg", "roll_deg", "pitch_rate_dps", "qw", "qx", "qy", "qz", "nearest_mm", "room_m", "turning"} <= set(sig[-1])
          and "block_m" not in sig[0] and abs(sig[-1]["pitch_rate_dps"] - math.degrees(0.5)) < 1e-9 and abs(sig[-1]["pitch_deg"] - 18.0) < 1e-6
          and sig[-1]["nearest_mm"] == 380.0 and sig[-1]["turning"] == 1.0, sig[-1])
    ev = next(p for _, k, p in recs if k == "event")
    check("the event of the rule that fired carries its decision", ev["kind"] == "cliff_stop" and ev["decision"]["rule"] == "cliff_stop"
          and ev["decision"]["values"]["streak"] == 3, ev)
    check("an epoch from the first pose and truth, one (an exploration's goals do not reset the simulator)", kinds.count("epoch") == 1)
    ts = [t for t, _, _ in recs]
    check("run time only grows across the three threads' records", all(b >= a for a, b in zip(ts, ts[1:])), [x for x in ts if x < 0][:3])

    # ---- the replay finds the log complete ---------------------------------------------------------------------------
    rep = replay.replay(recs)
    check("replay: every frame re-derived from its raw frame and its paired state equals what was logged, and every tick's depth is a frame's",
          replay.verdict(rep) and rep["replayed"] == 6 and not rep["diffs"] and rep["ticks_untraced"] == 0 and rep["ticks_with_depth"] == 2,
          (len(rep["diffs"]), rep["ticks_untraced"]))
    check("replay: the drop in the later frames is in what was replayed (the check is not vacuous)", rep["drop_frames"] >= 3 and rep["points"] > 100, (rep["drop_frames"], rep["points"]))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        argv, sys.argv = sys.argv, ["duck-replay", str(path.parent)]
        try:
            replay.main()
            code = 0
        except SystemExit as e:
            code = e.code
        finally:
            sys.argv = argv
    check("duck-replay <run folder> prints the report and exits 0 with REPLAY PASS", code == 0 and "REPLAY PASS" in buf.getvalue(), buf.getvalue()[-120:])

    # ---- ... and finds it incomplete when what was derived is not what the inputs give --------------------------------
    def tampered(edit):
        out = []
        for t, k, p in recs:
            p = json.loads(json.dumps(p))
            if k == "depth_frame" and p["seq"] == 103:
                edit(p)
            out.append((t, k, p))
        return replay.replay(out)

    t1 = tampered(lambda p: p["derived"]["points"][0].__setitem__(0, p["derived"]["points"][0][0] + 0.01))
    t2 = tampered(lambda p: p["distance_mm"].__setitem__(10, p["distance_mm"][10] + 300))
    t3 = tampered(lambda p: p["state"]["quat"].__setitem__(2, 0.05))
    t4 = tampered(lambda p: p.pop("block_m", None) or p["derived"].__setitem__("block_m", 0.1))
    check("a point that moved, a distance that changed, a state that differs and a blocking distance that was not there are each a difference",
          all(not replay.verdict(r) and r["diffs"] for r in (t1, t2, t3, t4)), [len(r["diffs"]) for r in (t1, t2, t3, t4)])
    t5 = replay.replay([(t, k, dict(p, depth=[[9.0, 9.0, 0.0, "f"]]) if k == "tick" and p.get("depth") else p) for t, k, p in recs])
    check("a tick whose depth is not any frame's points is found", not replay.verdict(t5) and t5["ticks_untraced"] == 2, t5["ticks_untraced"])
    check("a run with no depth frames is not a pass", not replay.verdict(replay.replay([r for r in recs if r[1] != "depth_frame"])))

    # ---- a run that predates the replay is said to, by what its file lacks; a failure is not mistaken for one ------------
    nodepth = [r for r in recs if r[1] != "depth_frame"]
    why = replay.predates(nodepth, replay.replay(nodepth))
    check("a file with no depth frames predates the replay: it says so, and why", why is not None and "no depth frames" in why, why)
    nopose = [(t, k, {x: v for x, v in p.items() if x != "derived"} if k == "depth_frame" else p) for t, k, p in recs]
    why = replay.predates(nopose, replay.replay(nopose))
    check("frames with no pose, none replayable (a run cut short): nothing to replay, and it says so", why is not None and "no pose" in why, why)

    def flipped(records):
        """The same run with one point's kind changed in the recorded frame 103 (every coordinate as it was), the way a run recorded
        under an older floor/obstacle rule differs from the present code."""
        out = []
        for t, k, p in records:
            p = json.loads(json.dumps(p))
            if k == "depth_frame" and p["seq"] == 103:
                q = p["derived"]["points"][0]
                q[3] = "o" if q[3] == "f" else "f"
            out.append((t, k, p))
        return out

    old = flipped(recs)
    rep_old = replay.replay(old)
    why = replay.predates(old, rep_old)
    check("only a point's kind differs and no calibration event names the profile: the run predates the replay, and says what differs",
          not replay.verdict(rep_old) and why is not None and "which returns became points" in why and "1 frames" in why, (len(rep_old["diffs"]), why))
    named = old + [(0.0, "event", {"kind": "calibration", "raw": {"profile": {"id": "duck", "variant": "sim"}}})]
    check("... the same difference in a run that names its profile is a failure", replay.predates(named, replay.replay(named)) is None)
    fewer = []
    for t, k, p in recs:
        p = json.loads(json.dumps(p))
        if k == "depth_frame" and p["seq"] == 103:
            del p["derived"]["points"][5]
        fewer.append((t, k, p))
    check("... so does a run whose recorded frame kept fewer points than the present code gives, each in the same place",
          replay.predates(fewer, replay.replay(fewer)) is not None)
    check("... a point that moved is a failure, not an old run (the profile unnamed)", replay.predates(recs, t1) is None)
    check("... a distance that changed is a failure, not an old run", replay.predates(recs, t2) is None)
    check("... a passing run has nothing to predate", replay.verdict(rep) and replay.predates(recs, rep) is None)

    # ---- an evaluation: a goal is a segment, the navigator before the current one is dropped -------------------------
    ev_rl = RunLog(data, "apartment", "phase1x", "go-to evaluation", None, evaluation=True)
    sid1 = ev_rl.new_session()
    ev_rl.row(sid1, {"t": 1.0, "pose": [0.0, 0.0, 0.0], "truth": [0.0, 0.0, 0.0], "vx": 0.2, "vyaw": 0.0})
    ev_rl.frame(sid1, 1.5, {"rows": 8, "cols": 8, "distance_mm": [100] * 64, "status": [5] * 64, "frame_t_ns": 5})
    ev_rl.row(sid1, {"t": 2.0, "event": "reached", "goal": [1.0, 0.0], "pose": [0.5, 0.0, 0.0]})
    ev_rl.frame(sid1, 2.1, {"rows": 8, "cols": 8, "distance_mm": [111] * 64, "status": [5] * 64, "frame_t_ns": 6})   # a leftover of goal 1's streams
    ev_rl.signals(sid1, 2.1, {"pitch_deg": 1.0})                                                                       # ... and one of its states
    sid2 = ev_rl.new_session()
    ev_rl.frame(sid2, 0.1, {"rows": 8, "cols": 8, "distance_mm": [222] * 64, "status": [5] * 64, "frame_t_ns": 7})
    ev_rl.row(sid1, {"t": 2.2, "pose": [0.0, 0.0, 0.0], "truth": [0.0, 0.0, 0.0]})                                    # a stale navigator's row
    ev_rl.row(sid2, {"t": 0.5, "pose": [0.0, 0.0, 0.0], "truth": [0.0, 0.0, 0.0], "vx": 0.2, "vyaw": 0.0})
    ev_rl.row(sid2, {"t": 1.0, "event": "refused", "goal": [2.0, 0.0], "pose": [0.0, 0.0, 0.0]})
    p2 = ev_rl.finish()
    r2 = Follower(p2.parent, keep_raw=True).poll()
    segs = [p for _, k, p in r2 if k == "segment"]
    dfs = [p["distance_mm"][0] for _, k, p in r2 if k == "depth_frame"]
    check("an evaluation's goals are segments with the goal and the outcome, and each goal has its epoch",
          [(s["goal"], s["outcome"]) for s in segs] == [([1.0, 0.0], "reached"), ([2.0, 0.0], "refused")]
          and [k for _, k, _ in r2].count("epoch") == 2, segs)
    check("what goal 1's streams still sent after it ended, and the stale navigator's row, are dropped; goal 2's first frame is kept",
          dfs == [100, 222] and not any(p["values"].get("pitch_deg") == 1.0 for _, k, p in r2 if k == "signals"), dfs)
    t_ = [t for t, _, _ in r2]
    check("the second goal's clock starts after the first's end, not before", all(b >= a for a, b in zip(t_, t_[1:])) and segs[1]["t_start"] > segs[0]["t_end"],
          (segs[0]["t_end"], segs[1]["t_start"]))

    # ---- a row that reaches the writer after a later frame or state keeps its own time (STABILIZE-C.md, C2) ------------
    late = RunLog(data, "apartment", "late1", "exploration", None)
    sid = late.new_session()
    tick = lambda t, x: late.row(sid, {"t": t, "pose": [x, 0.0, 0.0], "truth": [x, 0.0, 0.0], "vx": 0.2, "vyaw": 0.0})  # noqa: E731
    tick(1.0, 0.0)
    late.signals(sid, 1.2, {"pitch_deg": 1.0})
    late.frame(sid, 1.3, {"rows": 8, "cols": 8, "distance_mm": [100] * 64, "status": [5] * 64, "frame_t_ns": 5})
    tick(1.1, 0.1)                                    # 0.2 s behind the frame, as rows came in the recorded runs
    tick(1.15, 0.15)
    tick(5.0, 0.5)
    tick(7.5, 0.75)                                   # the 5.0 row is written now
    tick(4.0, 0.4)                                    # behind what is written: over the hold, written where the writer has got to
    rl3 = Follower(late.finish().parent, keep_raw=True).poll()
    at = {round(p["t_src"], 3): round(t, 3) for t, k, p in rl3 if k == "tick"}
    check("must fail: a row that comes after a later frame and state is written at its own time, not theirs",
          at.get(1.1) == 1.1 and at.get(1.15) == 1.15, at)
    check("... the run is in time order: the row, the state, the frame, the rows",
          [k for _, k, _ in rl3 if k in ("tick", "signals", "depth_frame")][:5] == ["tick", "tick", "tick", "signals", "depth_frame"],
          [k for _, k, _ in rl3])
    check("... one later than the hold is still written, never before what was written, and counted",
          at.get(4.0) == 5.0 and at.get(7.5) == 7.5 and late._log.moved == 1, (at, late._log.moved))

    # ---- a writer that fails costs the run, never the navigator -------------------------------------------------------
    bad = RunLog(data, "apartment", "broken1", "exploration", None)
    nav = navigator(bad)
    bad._rec.add = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        nav._on_state(robot_state(1_000_000_000))
        nav._on_frame(frame_for(robot_state(0), 1_000_000_000, 1))
        nav.runlog.row(nav._sid, {"t": 0.1, "pose": [0.0, 0.0, 0.0]})
        nav.runlog.row(nav._sid, {"t": 3.0, "pose": [0.0, 0.0, 0.0]})      # past the hold: what is held is written
    check("a write that fails is said once and the navigator's own threads carry on", bad.error and "disk full" in bad.error
          and err.getvalue().count("not written any more") == 1 and nav._fv is not None, err.getvalue())

    # ---- the sensor's mounting: the robot's calibration, recorded with the run, applied by the replay --------------------
    check("load_tof: the simulator's sensor, as calibration/sim.json measured it (2.5 deg, along the ray)",
          load_tof("sim") == {"pitch_offset_deg": 2.5, "range_kind": "radial"}, load_tof("sim"))
    check("load_tof: no robot is the real duck's mounting (cliff.py's defaults)",
          load_tof(None) == {"pitch_offset_deg": 3.0, "range_kind": "axial"}, load_tof(None))
    # A navigator applies its robot's mounting when it starts (its sockets stubbed: no simulator here).
    from duck_lab.nav import run as nav_run
    HOME = __import__("sys").modules[nav_run.Navigator.go_to.__module__]      # the module the navigator's code runs in: where its globals are patched
    real = {k: getattr(HOME, k) for k in ("Rpc", "StateStream")}
    real_open = Tof8x8.open
    Tof8x8.open = lambda self, path: None
    for k in real:
        setattr(HOME, k, lambda *a, **kw: type("Stub", (), {"close": lambda self: None})())
    try:
        stub = {"robot": "/nonexistent/robot.sock", "depth": "/nonexistent/tof.sock", "map": "/nonexistent/map.sock"}
        sim_nav = Navigator(stub, calibration="sim")
        sim_applied = (sim_nav.range.pitch_offset_rad, sim_nav.range.range_kind) == (math.radians(2.5), "radial")
        real_nav = Navigator(stub, calibration=None)
        default_applied = (real_nav.range.pitch_offset_rad, real_nav.range.range_kind) == (math.radians(3.0), "axial")
        # a stored version (phase 5 step 1): a copy of the profile with one number changed, as profiles/duck/7.json
        from duck_lab.profile import PROFILE
        store = Path(tempfile.mkdtemp(prefix="profiles-")) / "duck"
        store.mkdir()
        v7 = json.loads(PROFILE.read_text())
        v7["locomotion"]["cruise_mps"] = 0.25
        (store / "7.json").write_text(json.dumps(v7))
        given_log = store / "ticks.jsonl"
        given_nav = Navigator(stub, calibration="sim", profile_path=store / "7.json", log=given_log)
        imp_log = store / "impaired.jsonl"
        imp_nav = Navigator(stub, calibration="sim", log=imp_log, depth_impairment={"enabled": True, "seed": 5})
        try:
            Navigator(stub, calibration=None, depth_impairment={"enabled": True, "seed": 5})
            real_refused = False
        except ValueError:
            real_refused = True
    finally:
        Tof8x8.open = real_open
        for k, v in real.items():
            setattr(HOME, k, v)
    check("a navigator configures the cliff check with its robot's mounting when it starts (and the real duck's without one)",
          sim_applied and default_applied, (sim_applied, default_applied))
    check("a navigator pivots with its robot's calibrated speed: the simulator steps back (-0.06), the real duck stands (0)",
          (sim_nav.locomotion.pivot_vx, real_nav.locomotion.pivot_vx) == (-0.06, 0.0), (sim_nav.locomotion.pivot_vx, real_nav.locomotion.pivot_vx))
    cal_rl = RunLog(data, "apartment", "calib1", "exploration", None)
    cal_sid = cal_rl.new_session()
    cal_rl.row(cal_sid, {"t": 0.0, "event": "calibration", "tof": load_tof("sim"), "odom_scale": 0.91})
    cal_rl.row(cal_sid, {"t": 0.5, "pose": [0.0, 0.0, 0.0]})
    cal_recs = Follower(cal_rl.finish().parent, keep_raw=True).poll()
    check("the run's calibration event is read back as the mounting it was recorded with",
          replay.calibration_of(cal_recs) == load_tof("sim"), replay.calibration_of(cal_recs))
    check("a run from before the event existed: the real duck's mounting", replay.calibration_of(recs) == load_tof(None))
    replay.replay(cal_recs + [r for r in recs if r[1] == "depth_frame"])
    sim_sensor = Tof8x8(replay.profile_of(cal_recs), mount=replay.calibration_of(cal_recs))
    replay.replay(recs)
    plain_sensor = Tof8x8(replay.profile_of(recs), mount=replay.calibration_of(recs))
    # the whole profile in the run (phase 5 step 1)
    meta = given_nav.profile.meta
    check("a navigator handed a stored version runs its numbers and knows where they came from (source, version, checksum)",
          given_nav.profile.locomotion.cruise_mps == 0.25 and meta["source"] == "given" and meta["version"] == 7
          and meta["checksum"].startswith("sha256:") and meta["checksum"] != sim_nav.profile.meta["checksum"], meta)
    check("the robot's own file: source repository, no stored version", sim_nav.profile.meta["source"] == "repository"
          and sim_nav.profile.meta["version"] is None, sim_nav.profile.meta)
    written = next(json.loads(line) for line in given_log.read_text().splitlines() if '"calibration"' in line)
    wp = written.get("profile") or {}
    check("the navigator itself writes it into its calibration event: the merged numbers, the checksum, the version, the source",
          wp.get("data") == given_nav.profile.data and wp.get("checksum") == meta["checksum"] and wp.get("version") == 7
          and wp.get("source") == "given", {k: wp.get(k) for k in ("checksum", "version", "source")})
    plain_cal = next(json.loads(line) for line in given_log.read_text().splitlines() if '"calibration"' in line)
    imp_cal = next(json.loads(line) for line in imp_log.read_text().splitlines() if '"calibration"' in line)
    check("a run's calibration event says whether its depth sensor was impaired: off unless asked",
          plain_cal["depth_impairment"] == {"enabled": False, "seed": 0} and sim_nav.range.impairment.enabled is False, plain_cal["depth_impairment"])
    check("asked for in the run: on, with its seed and numbers, recorded in the event and live on the sensor",
          imp_nav.range.impairment.enabled and imp_cal["depth_impairment"]["enabled"] is True and imp_cal["depth_impairment"]["seed"] == 5
          and imp_cal["depth_impairment"]["min_range_m"] == 0.12 and "episode" in imp_cal["depth_impairment"], imp_cal["depth_impairment"])
    check("asked for on the real duck's frames: the navigator refuses to start", real_refused and real_nav.range.impairment.enabled is False)
    full = RunLog(data, "apartment", "calib2", "exploration", None)
    full_sid = full.new_session()
    full.row(full_sid, {"t": 0.0, "event": "calibration", "tof": load_tof("sim"), "odom_scale": 0.91,
                        "profile": {"id": "duck", "variant": "sim", "checksum": meta["checksum"], "version": 7, "source": "given",
                                    "data": given_nav.profile.data}})
    full.row(full_sid, {"t": 0.5, "pose": [0.0, 0.0, 0.0]})
    full_recs = Follower(full.finish().parent, keep_raw=True).poll()
    back = replay.profile_of(full_recs)
    size = len(json.dumps(given_nav.profile.data))
    check(f"the whole profile ({size} bytes) goes into the run and comes back whole", back.data == given_nav.profile.data, size)
    check("the replay runs the run's own numbers (0.25 m/s), not today's file (0.3)", back.locomotion.cruise_mps == 0.25
          and replay.profile_of(cal_recs).locomotion.cruise_mps == 0.3, back.locomotion.cruise_mps)
    check("the replay applies each run's own mounting, and puts the default back for a run without one",
          (sim_sensor.pitch_offset_rad, sim_sensor.range_kind) == (math.radians(2.5), "radial")
          and (plain_sensor.pitch_offset_rad, plain_sensor.range_kind) == (math.radians(3.0), "axial"))

    # ---- a run that exists is not overwritten -----------------------------------------------------------------------
    try:
        RunLog(data, "apartment", "explore99", "exploration", None)
        refused = False
    except Exception as e:  # noqa: BLE001
        refused = "already exists" in str(e)
    check("a run that exists is refused, not overwritten", refused)

# ---- after a cliff stop, the duck looks along the edge to see where the hole ends ------------------------------------
def along(answers):
    nv = navigator()
    nv.drops, looked = [], []
    nv.record = lambda **kw: None
    nv.glance_at = lambda target, pose: looked.append(target) or answers[len(looked) - 1](target)
    edge = [(1.0, y) for y in (-0.1, -0.05, 0.0, 0.05, 0.1)]       # an edge along y, 1 m ahead of a duck facing +x
    return nv, looked, nv.look_along(edge, 0.0, (0.0, 0.0, 0.0))


goes = lambda t: {"status": "drop", "rim_points": [(t[0], t[1] - 0.05), (t[0], t[1] + 0.05)]}   # noqa: E731
ends = lambda t: {"status": "floor", "rim_points": []}                                          # noqa: E731
nv, looked, out = along([ends, goes])
check("it looks at both ends of the edge it stopped at, past what it saw",
      len(looked) == 2 and sorted(round(t[1], 2) for t in looked) == [-0.5, 0.5], looked)
check("the hole goes on where a look saw it go on, and ends where a look saw floor (challenge 11's pit)",
      out == [False, True] and nv.drops and all(p[1] > 0.1 for p in nv.drops), (out, nv.drops[:3]))
nv, _, out = along([lambda t: {"status": "unseen"}, lambda t: {"status": "failed"}])
check("a look that saw nothing or failed: the hole is taken to go on (challenge 9 must still refuse)",
      out == [True, True] and any(p[1] < -0.1 for p in nv.drops) and any(p[1] > 0.1 for p in nv.drops), out)

# ---- a turn while walking, beside a drop: refused only for a drop where the turn goes ---------------------------------
# challenge 11 seed 1 (2026-11-17): a glance confirmed the pit 0.30 m to the duck's right; turning left, away from it,
# was refused because any drop within 0.6 m in a 60 deg cone ahead vetoed every turn.
import functools  # noqa: E402
from navcore.grid import CostGrid as _CG  # noqa: E402

grid_of = functools.partial(_CG.from_map_grid, lethal_m=P.footprint.lethal_m, inflate_m=P.footprint.inflate_m)

open_floor = grid_of({"res_m": 0.05, "origin": [-1.0, -1.0], "width": 40, "height": 40, "cells": "." * 1600})
nv = navigator()
nv.range.nearest_mm = lambda: 900
nv.drops, nv.edges = [], [(0.3, -0.3), (0.4, -0.3), (0.5, -0.3)]            # a drop's edge ahead and to the right
check("a turn away from a drop beside the duck is clear", nv._arc_clear(open_floor, (0.0, 0.0, 0.0), +1.0))
check("a turn toward it is not", not nv._arc_clear(open_floor, (0.0, 0.0, 0.0), -1.0))
nv.edges = [(0.3, 0.0), (0.3, 0.1), (0.3, -0.1)]                           # a drop straight ahead, 0.3 m
check("a drop straight ahead within the arc's reach refuses either turn",
      not nv._arc_clear(open_floor, (0.0, 0.0, 0.0), +1.0) and not nv._arc_clear(open_floor, (0.0, 0.0, 0.0), -1.0))
nv.edges = [(0.55, 0.0)]
check("one beyond the arc's reach does not", nv._arc_clear(open_floor, (0.0, 0.0, 0.0), +1.0))

# ---- turning on the spot near drops: the gate by kind of drop (the operator's choice 2026-11-17, the advisor's split) --
# a measured edge is kept PIVOT_EDGE_M off, a cliff stop's rough points PIVOT_DROP_M: the planner may put the duck at its
# ring less the following's and belief's error, and from there it must still be allowed to turn.
EDGE_LETHAL_M, PIVOT_DROP_M, PIVOT_EDGE_M = P.error_budget.edge_lethal_m, P.locomotion.pivot.drop_clear_m, P.locomotion.pivot.edge_clear_m

nv = navigator()
nv.drops, nv.edges = [], [(PIVOT_EDGE_M + 0.005, 0.0)]
check("a measured edge just past PIVOT_EDGE_M allows a turn on the spot", nv.locomotion.pivot_clear_of_drops((0.0, 0.0), nv.drops, nv.edges))
nv.edges = [(PIVOT_EDGE_M - 0.005, 0.0)]
check("... just inside it does not", not nv.locomotion.pivot_clear_of_drops((0.0, 0.0), nv.drops, nv.edges))
nv.drops, nv.edges = [(PIVOT_EDGE_M + 0.005, 0.0)], []
check("a cliff stop's point at that distance does not either (its gate is PIVOT_DROP_M)",
      not nv.locomotion.pivot_clear_of_drops((0.0, 0.0), nv.drops, nv.edges))
check("the planner's closest place to an edge (its ring less following 3 cm and belief 2.5 cm) is past the edge gate",
      EDGE_LETHAL_M - 0.055 >= PIVOT_EDGE_M - 1e-9, (EDGE_LETHAL_M, PIVOT_EDGE_M))
check("... and the edge gate less the pivot drift (7.9 cm max, today's runs) keeps the evaluator's 0.15 m and belief",
      PIVOT_EDGE_M - 0.079 >= 0.15 + 0.025 - 1e-9, PIVOT_EDGE_M)
check("the cliff stop's gate is unchanged", PIVOT_DROP_M == 0.30)

# ---- the forward sensor's suspicions use the range-dependent threshold (side_drops.below_counts) -----------------------
def suspicions_after(drop_m):
    nv = navigator()
    for k in range(5):
        nv._on_state(robot_state(1_000_000_000 + k * 50 * MS))
    for k in range(8):
        nv._on_frame(frame_for(robot_state(0), 1_000_000_000 + 200 * MS, 300 + k, floor_until_m=0.4, drop_m=drop_m))
    return len(nv.suspects.suspected)


check("floor that falls 7 cm beyond 0.4 m raises no suspicion (it reads as below, but not for its range)",
      suspicions_after(0.07) == 0, suspicions_after(0.07))
check("a 30 cm drop there does", suspicions_after(0.3) > 0, suspicions_after(0.3))

# ---- the stall rule: progress is measured on the map as it is now ----------------------------------------------------
pr = Progress(0.0)
check("a leg getting shorter is progress", not pr.update(2.5, 1.0, 0) and not pr.update(2.3, 10.0, 0))
check("NO_PROGRESS_S without getting PROGRESS_M shorter is a stall", pr.update(2.3, 10.0 + NO_PROGRESS_S + 0.1, 0))
# challenge 11 seed 5: a cliff stop and a glance found the pit ahead; the way round it is 4.15 m against the 2.54 m
# best on the map that did not have the pit, and the leg stalled 15 s later while walking that way round
pr = Progress(0.0)
pr.update(2.54, 12.0, 0)
check("a longer way after the map learned a drop is not a stall: progress counts from it",
      not pr.update(4.15, 20.0, 5) and not pr.update(4.0, 28.0, 5) and not pr.update(3.9, 34.0, 5))
check("and a stall on the new way is still a stall", pr.update(3.9, 34.0 + NO_PROGRESS_S + 0.1, 5))
# exploring b3 r1 leg 4: four looks before stepping (~3 s each) inside one leg; standing to look is not a stall
pr = Progress(0.0)
pr.update(1.0, 1.0, 0)
pr.pause(12.0)
check("time spent looking does not count toward a stall", not pr.update(1.0, 1.0 + NO_PROGRESS_S - 1.0 + 12.0, 0))
check("... the rest of the time still does", pr.update(1.0, 1.0 + NO_PROGRESS_S + 0.1 + 12.0, 0))

# ---- after a glance the head gets back the command it had, not the angles it was measured at --------------------------
# challenge 11, gate3 (2026-11-18): robot.head is a command to the walking policy, whose head sits at neck ~13°, pitch
# ~20° under the default command of zeros; sending those measured angles back as the command ratcheted the head down
# glance by glance (neck 44°, pitch 83° for the rest of the walk) and the odometry then read 10-14 % short
# (sim/probes/head_after_glance.py)
import duck_lab.nav.run as _run  # noqa: E402


nv = navigator()
nv.glanced, nv.edges, nv.record = [], [], lambda **kw: None
nv.looking.max_s, nv.looking.back_s = 0.05, 0.05
walking = [0.0] * 5 + [math.radians(13), math.radians(20), 0.0, 0.0] + [0.0] * 6
nv._states.append((1, {"joints": walking}))
heads = []


class _Robot:
    def call(self, method, params=None):
        if method == "robot.head":
            heads.append(dict(params))
        if method == "robot.look":
            return {"head": {"neck_pitch": 0.6, "head_pitch": 1.2, "head_yaw": 0.3, "head_roll": 0.0}}
        return {}


nv.robot = _Robot()
nv.looking.bind(nv.robot)
nv.locomotion.bind(nv.robot)
nv.glance_at((0.5, 0.2), (0.0, 0.0, 0.0))
check("a glance ends by sending the head command it found (the default zeros), not the measured angles",
      heads and heads[-1] == {"neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0},
      heads[-1] if heads else None)

# ---- a low cell is remembered once LOW_FRAMES different frames saw it (cliff.LOW_MARGIN_M) ---------------------------
from navcore.memory import LOW_FRAMES  # noqa: E402

nv = navigator()
nv.blocked, nv._seen, nv._low = [], set(), {}
box_side = [(0.5, 0.0), (0.5, 0.02)]
for _ in range(LOW_FRAMES + 2):
    nv._remember_low(box_side, (0.0, 0.0, 0.0), frame_key=7)
check("one frame read again and again: not remembered", nv.blocked == [], nv.blocked)
for k in range(8, 8 + LOW_FRAMES - 2):
    nv._remember_low(box_side, (0.0, 0.0, 0.0), frame_key=k)
check(f"{LOW_FRAMES - 1} different frames: not yet", nv.blocked == [], nv.blocked)
new = nv._remember_low(box_side, (1.0, 0.0, 0.0), frame_key=99)
check("a different cell in the next frame: not remembered", new == [] and nv.blocked == [], nv.blocked)
new = nv._remember_low(box_side, (0.0, 0.0, 0.0), frame_key=100)
check(f"{LOW_FRAMES} different frames: remembered, as obstacle points", len(new) >= 1 and nv.blocked == new, new)

# ---- one tight pivot per spot (the operator, 2026-11-18, option 3): each turn on the spot creeps 3-4 cm the odometry
# does not see; b7 r2 turned four times beside lm_office, 0.206 -> 0.034 m from it while believing 0.16 ----------------
TIGHT_PIVOT_M = P.locomotion.pivot.tight_m

nv = navigator()
nv.locomotion.tight_spots = []
check("the tight pivot room is the footprint plus the creep (0.15 m)", abs(TIGHT_PIVOT_M - 0.15) < 1e-9, TIGHT_PIVOT_M)
check("a first tight pivot here: allowed", nv.locomotion._tight_allowed((1.0, 1.0), 10.0))
check("... the same pivot going on, tick after tick: allowed", nv.locomotion._tight_allowed((1.01, 1.0), 10.3)
      and nv.locomotion._tight_allowed((1.02, 1.01), 10.6))
check("a new tight pivot at the same spot after that one ended: refused", not nv.locomotion._tight_allowed((1.03, 1.0), 14.0))
check("a tight pivot 0.2 m away: allowed", nv.locomotion._tight_allowed((1.2, 1.0), 14.0))

print("REPLAY-LOG", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
