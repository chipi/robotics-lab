"""The duck's depth frames placed with the pose at their capture time (docs/wip/EV3-NOPATH.md, stage 5), on a recorded run: no simulator, no robot.

fixtures/capture_duck.json: 24 consecutive depth frames of a simulated duck's point goal (apartment, 2026-12-10, rtf 1.0), as lab-nav-server wrote them to the run:
the raw frame, the state it was paired with, the pose it was placed with, and the `capture` block with the stamps and odometry poses of the states round it.
The states and frames go through the duck's navigator in the order of the run (the state after a frame arrives after it, on its own socket); the frame's pose,
the block, and the points must come out as recorded, and the pose it would have had before (the paired state's) is shown to be the other one.

The belief is the run's: the odometry-to-map offset at each frame is what the recorded odometry and the recorded pose give (the run did not keep it).
Run: cd robots/duck && uv run python tests/test_capture_duck.py"""

import collections
import json
import math
import time
from pathlib import Path

from navcore.frames import Localizer, compose
from duck_lab.nav.run import Navigator
from duck_lab.plugins.tof8x8 import Tof8x8
from navcore.side_drops import SuspectMemory
from duck_lab.profile import load as load_profile

P = load_profile("sim")
FRAMES = json.loads((Path(__file__).parent / "fixtures" / "capture_duck.json").read_text())["frames"]
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def inverse(p):
    c, s = math.cos(p[2]), math.sin(p[2])
    return (-(c * p[0] + s * p[1]), -(-s * p[0] + c * p[1]), -p[2])


def line(a, b, f):
    return (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), wrap(a[2] + f * wrap(b[2] - a[2])))


def navigator():
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.configure(P)
    nav.scale, nav.loc = 1.0, Localizer(P.localisation.fix)
    nav.localisation.belief = nav.loc
    nav.range = Tof8x8(P, mount=P.sensors.tof8x8.mount.data)      # the simulator's mount, as the run had
    nav._t0, nav.runlog, nav._sid = time.monotonic(), None, None
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.floor_seen = set()
    nav.suspects = SuspectMemory(P.sensors.tof8x8.side_drops.suspect_frames, P.sensors.tof8x8.side_drops.suspect_ratio, P.sensors.tof8x8.side_drops.clear_m)
    nav._low = {}
    return nav


def full_state(t_ns, odom, like):
    """A robot state at t_ns with that odometry; the trunk and the sensor as the frame it is shown with was paired with."""
    return {"t_ns": t_ns, "odom": {"position": [odom[0], odom[1], like["odom_z"]], "yaw": odom[2]}, "imu": {"quat": like["quat"], "gyro": [0.0, 0.0, 0.0]},
            "frames": {"tof": like["tof"]}}


states = {}
for f in FRAMES:                                  # the frame's own paired state first: the trunk and the sensor as the record has them
    for s in f["capture"]["states"]:
        if s["t_ns"] == f["state_t_ns"]:
            states[s["t_ns"]] = full_state(s["t_ns"], s["odom"], f["state"])
for f in FRAMES:                                  # the others borrow the nearest frame's: only their odometry is read for the placing
    for s in f["capture"]["states"]:
        states.setdefault(s["t_ns"], full_state(s["t_ns"], s["odom"], f["state"]))
stamps = sorted(states)


def offset_of(f):
    """The belief's odometry-to-map offset at that frame: the run did not keep it, so it is what makes the recorded odometry give the recorded pose
    (the belief moved 13 mrad over these 24 frames). The test's own interpolation, kept apart from navcore's."""
    a, b = f["capture"]["states"][0], f["capture"]["states"][-1]
    odom = line(a["odom"], b["odom"], (f["capture"]["ns"] - a["t_ns"]) / (b["t_ns"] - a["t_ns"])) if b["t_ns"] != a["t_ns"] else tuple(a["odom"])
    return compose(tuple(f["pose"]), inverse(odom))


nav = navigator()
got, delivered = [], 0
for f in FRAMES:
    stamp = f["frame_t_ns"]
    while delivered < len(stamps) and stamps[delivered] <= stamp:
        nav._on_state(states[stamps[delivered]])
        delivered += 1
    nav.loc.map_from_odom = offset_of(f)
    nav._on_frame({"t_ns": stamp, "seq": f["seq"], "rows": f["rows"], "cols": f["cols"], "distance_mm": f["distance_mm"], "status": f["status"]})
    fv = nav._fv
    if delivered < len(stamps):
        nav._on_state(states[stamps[delivered]])
        delivered += 1
    got.append(fv)

lag = [f for f in FRAMES if f["pair_dt_ms"] < -30]
check(f"{len(FRAMES)} recorded frames, {len(lag)} of them paired with a state 30 ms or more before them (the duck's median is -31 ms)", len(lag) >= 6, [round(f["pair_dt_ms"]) for f in FRAMES][:12])
check("every frame is placed once its state after it has arrived (`placed` True, none still waiting)", all(fv.placed is True for fv in got), [fv.placed for fv in got if fv.placed is not True])
perr = [math.hypot(fv.pose[0] - f["pose"][0], fv.pose[1] - f["pose"][1]) for fv, f in zip(got, FRAMES)]
yerr = [abs(wrap(fv.pose[2] - f["pose"][2])) for fv, f in zip(got, FRAMES)]
check(f"the pose of each frame is the recorded one: the odometry interpolated between the recorded states, mapped once (worst {max(perr) * 1000:.2f} mm, {max(yerr) * 1000:.2f} mrad)",
      max(perr) < 0.005 and max(yerr) < 0.005, (max(perr), max(yerr)))
same = all([s["t_ns"] for s in fv.capture["states"]] == [s["t_ns"] for s in f["capture"]["states"]] and fv.capture["ns"] == f["capture"]["ns"] and fv.capture["why"] == f["capture"]["why"]
           for fv, f in zip(got, FRAMES))
check("its capture block is the recorded one: the capture time, the two state stamps, the reason", same, got[3].capture)
pts = [max((abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in zip(fv.points, f["points"])), default=0.0) for fv, f in zip(got, FRAMES) if len(fv.points) == len(f["points"])]
check("the points it leaves are the recorded points (the map metres of the same pose, within 1 cm)", len(pts) == len(FRAMES) and max(pts) < 0.02, (len(pts), max(pts, default=None)))
paired = [abs(wrap(compose(offset_of(f), (0.0, 0.0, states[fv.state["t_ns"]]["odom"]["yaw"]))[2] - fv.pose[2])) for fv, f in zip(got, FRAMES) if fv.state and fv.state["t_ns"] in states]
check(f"what pairing alone put the heading off by, over these frames: median {sorted(paired)[len(paired) // 2] * 1000:.1f} mrad, worst {max(paired) * 1000:.1f} mrad (the stage 4 measure: median 1 mrad, p99 45 mrad); the capture pose is not the paired state's",
      max(paired) > 0.002, [round(x, 4) for x in paired])

print("CAPTURE POSE ON A DUCK RUN " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
raise SystemExit(1 if failures else 0)
