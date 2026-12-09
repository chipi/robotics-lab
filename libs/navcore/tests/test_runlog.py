"""The robot-neutral run writer (RFC-0038 step 9c): navcore.runlog.RunLog is a navcore.interfaces.RunWriter for any robot. A run of a robot that is
not the duck (the NXT, by its profile) is written with its own name in the key and the record, its own signals, no IMU and no body, and its sensor's
frames as range frames; a session that is not the current one is dropped; the run is closed once. The signals' helper gives the duck's list (the
IMU, the navigator's four, the joints, the body) when asked for it, in the order the duck's run file has it (the duck's own test pins that file).
No navigator, no simulator: rows, frames and signals are given to the writer as the navigator gives them.
Run: cd libs/navcore && uv run python tests/test_runlog.py"""

import shutil
import tempfile
from pathlib import Path

from navcore import body, runlog
from navcore.interfaces import RunWriter
from runfile import mcapio
from runfile.store import build

from support import check, finish, profile

tmp = Path(tempfile.mkdtemp(prefix="navcore-runlog-"))
prof = profile("nxt")

robot = runlog.robot_record("nxt", prof)
check("the robot record is the robot's name and the profile's footprint, not the duck's",
      robot == {"name": "nxt", "radius": prof.footprint.radius_m, "height": prof.footprint.height_m} and robot["name"] != "duck", robot)

duck_like = runlog.declared_signals(("a", "b"))
names = [s["name"] for s in duck_like]
check("the duck's list: the IMU, the navigator's four, the measured joints, then the joints' commanded values and the body",
      names[:11] == ["pitch_deg", "roll_deg", "pitch_rate_dps", "qw", "qx", "qy", "qz", "nearest_mm", "block_m", "room_m", "turning"]
      and names[11:13] == ["joint_a", "joint_b"] and names[13:] == [s["name"] for s in body.joint_signals(("a", "b")) + body.SIGNALS], names)
lego = runlog.declared_signals(imu=False, body_state=False)
check("a robot with no IMU, no joints and no body declares the navigator's four and the move's limits (every robot's state has them)",
      [s["name"] for s in lego] == ["nearest_mm", "block_m", "room_m", "turning", "move_limited_by"], lego)

try:
    rl = runlog.RunLog(tmp, robot, "unmapped", "g1", "goal-run", lego, {"program": "nxt-nav", "version": "0"}, started_at_ns=1_700_000_000_000_000_000,
                       goal_run={"id": 3, "name": "to the door", "kind": "point", "robot": "nxt"}, frame_kind=runlog.RANGE_FRAME)
    writer: RunWriter = rl
    sid = writer.new_session()
    check("the key's robot is the robot's own name, and the run is under it", rl.key.split("/") == ["nxt", "unmapped", "g1"] and rl.dir == tmp / "runs" / "nxt" / "unmapped" / "g1", rl.key)

    writer.row(sid, {"t": 0.0, "pose": [0.0, 0.0, 0.0], "vx": 0.0, "vyaw": 0.0})
    writer.frame(sid, 0.05, {"range_m": 0.80, "frame_t_ns": 10_000, "seq": 1, "state_t_ns": 10_500, "pair_dt_ms": 0.5, "pose": [0.0, 0.0, 0.0],
                             "derived": {"points": [[0.9, 0.0, 0.0, "o"]], "drop_points": [], "block_m": 0.9}})
    writer.signals(sid, 0.06, {"nearest_mm": 800.0, "block_m": 0.9})
    writer.frame(sid, 0.15, {"range_m": None, "frame_t_ns": 20_000, "seq": 2})
    writer.row(sid, {"t": 0.2, "pose": [0.1, 0.0, 0.0], "vx": 0.2, "vyaw": 0.0})
    writer.row(sid, {"t": 0.3, "event": "reached", "goal": [0.1, 0.0], "pose": [0.1, 0.0, 0.0]})
    old = sid
    sid = writer.new_session()
    writer.frame(old, 0.4, {"range_m": 0.1, "frame_t_ns": 30_000, "seq": 3})
    writer.row(old, {"t": 0.4, "pose": [9.0, 9.0, 0.0]})
    final = rl.finish()
    writer.row(sid, {"t": 5.0, "pose": [7.0, 7.0, 0.0]})
    check("the run is closed once: a second finish is None, and a record after it is dropped without an error", rl.finish() is None and rl.error is None, rl.error)

    recs = mcapio.read(final.parent, keep_raw=True)
    kinds = [r[1] for r in recs]
    run = recs[0][2]
    check("the run record names the robot nxt, the writer, the goal run and the declared signals, and is format 2",
          run["robot"] == robot and run["writer"] == {"program": "nxt-nav", "version": "0"} and run["goal_run"]["id"] == 3 and run["format"] == 2
          and [s["name"] for s in run["signals"]] == [s["name"] for s in lego], {k: run[k] for k in ("robot", "writer", "goal_run")})
    ranges = [r for r in recs if r[1] == "range_frame"]
    check("the sensor's frames are range frames, in order, with the writer's t_src; none is a depth frame",
          [r[2]["seq"] for r in ranges] == [1, 2] and ranges[0][2]["range_m"] == 0.80 and ranges[1][2]["range_m"] is None
          and ranges[0][2]["t_src"] == 0.05 and "depth_frame" not in kinds, ranges)
    check("the old session's frame and row, and a row after the close, are dropped: no frame 3, no pose at (9, 9) or (7, 7)",
          all(r[2]["seq"] != 3 for r in ranges) and not any(r[1] == "tick" and r[2]["belief"][:2] in ([9.0, 9.0], [7.0, 7.0]) for r in recs), kinds)
    check("the rows came through as ticks, the goal's end as an event and a segment, and a verdict ends the run",
          kinds.count("tick") == 2 and "segment" in kinds and kinds[-1] == "end" and any(r[1] == "event" and r[2]["kind"] == "reached" for r in recs), kinds)
    sig = [r for r in recs if r[1] == "signals"]
    check("the navigator's values are signals of the run", len(sig) == 1 and sig[0][2]["values"] == {"nearest_mm": 800.0, "block_m": 0.9}, sig)

    d = build(mcapio.read(final.parent))
    check("the Observatory's builder reads it with no reject, its range frames in `ranges` and a sensors.range stream of two",
          d.run["rejects"] == 0 and [f["seq"] for f in d.ranges] == [1, 2] and d.run["robot"]["name"] == "nxt"
          and next(s for s in d.run["streams"] if s["id"] == "sensors.range")["count"] == 2, (d.run["rejects"], d.run["first_error"]))

    try:
        runlog.RunLog(tmp, {"name": "Not A Name"}, "unmapped", "g2", "goal-run", lego, {"program": "x", "version": "0"})
        refused = False
    except ValueError:
        refused = True
    check("a robot name that is not a key part is refused when the run opens", refused)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

finish("NAVCORE RUNLOG")
