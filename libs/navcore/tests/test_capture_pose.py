"""The pose at a frame's capture time (docs/wip/EV3-NOPATH.md, stage 5): the pure function, no robot, no simulator.

navcore/capture.py:

    capture_ns(stamp_ns, latency_ms=0.0) -> int
        the time a reading describes: the frame's stamp less its sensor's own declared latency (`sensors.<id>.latency_ms`, 0 when it declares none), in integer ns.
    bracket_cap_ns(samples, hz=20.0, periods=2.5) -> int
        the widest bracket a pose may be interpolated across: `periods` (2.5) times the median spacing of the states held, or of 1/hz until two spacings are held.
    pose_at(samples, t_ns, *, max_bracket_ns=None, hz=20.0) -> (x, y, yaw) | None
        samples: [(t_ns, (x, y, yaw))], oldest first. A sample at exactly t_ns is that sample; between two samples, linear in x and y and the yaw by the
        shortest arc; None before the oldest sample, after the newest (the state after has not arrived: nothing is extrapolated), and across a bracket wider
        than the cap (a state was lost): the frame is not placed.

Numbers: 20 Hz states (50 ms), the EV3's pivot rate 4.2 rad/s (0.21 rad a state), the duck's 15 Hz frames (66.7 ms).
Run: `uv run python tests/test_capture_pose.py` in libs/navcore."""

import math

from support import check, finish

try:
    from navcore.capture import bracket_cap_ns, capture_ns, pose_at
except ImportError as e:
    check("navcore.capture exists (capture_ns, bracket_cap_ns, pose_at)", False, e)
    finish("THE POSE AT A FRAME'S CAPTURE TIME")

MS = 1_000_000
T0 = 1_000_000_000_000
near = lambda a, b, tol=1e-9: a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))        # noqa: E731


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def at(ms):
    return T0 + round(ms * MS)


# ---- the time a reading describes --------------------------------------------------------------------------------------------------
check("zero latency: the capture is the stamp", capture_ns(at(120)) == at(120) and capture_ns(at(120), 0.0) == at(120))
check("a declared latency of 60 ms puts the capture 60 ms before the stamp", capture_ns(at(120), 60.0) == at(60), capture_ns(at(120), 60.0) - T0)
check("a declared latency of 12.5 ms is kept to the nanosecond", capture_ns(at(120), 12.5) == at(107.5))
check("a real stamp (1.797e18 ns, past the 2^53 a float keeps exactly) comes back exact: integer arithmetic",
      capture_ns(1_796_922_072_672_571_294) == 1_796_922_072_672_571_294 and capture_ns(1_796_922_072_672_571_294, 25.0) == 1_796_922_072_672_571_294 - 25 * MS)

# ---- inside the history -------------------------------------------------------------------------------------------------------------
line = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.01, 0.02, 0.1)), (at(100), (0.03, 0.02, 0.1))]
check("at a sample's stamp, that sample", near(pose_at(line, at(50)), (0.01, 0.02, 0.1)), pose_at(line, at(50)))
check("between two samples: linear in x, y and yaw (a quarter of the way: 12.5 ms of 50)", near(pose_at(line, at(12.5)), (0.0025, 0.005, 0.025)), pose_at(line, at(12.5)))
check("between the second pair: the right pair is used (75 ms)", near(pose_at(line, at(75)), (0.02, 0.02, 0.1)), pose_at(line, at(75)))
check("before the oldest sample the frame has no pose", pose_at(line, at(-1)) is None)
check("a lone sample places a frame stamped exactly on it, and nothing else", pose_at([line[0]], at(0)) == (0.0, 0.0, 0.0) and pose_at([line[0]], at(10)) is None)

# ---- no extrapolation: a frame later than the newest state waits for the state after it ----------------------------------------------
check("1 ns past the newest state: no pose (nothing is extrapolated; the frame waits for the next state)", pose_at(line, at(100) + 1) is None)
check("50 ms past the newest state: no pose", pose_at(line, at(150)) is None)

# ---- the cap on the bracket ---------------------------------------------------------------------------------------------------------
check("the cap is two and a half median spacings (one lost state and its jitter fit, two do not): 125 ms at 20 Hz states, 166.75 ms at 15 Hz",
      bracket_cap_ns(line) == 125 * MS and bracket_cap_ns([(at(66.7 * k), None) for k in range(5)]) == round(2.5 * 66.7 * MS), bracket_cap_ns(line))
check("until two spacings are held the cap is two and a half periods of the declared rate: 125 ms at 20 Hz, 166.7 ms at 15 Hz",
      bracket_cap_ns([line[0]]) == 125 * MS and bracket_cap_ns(line[:2]) == 125 * MS and bracket_cap_ns([line[0]], hz=15.0) == round(2.5 * 1e9 / 15.0))
lost = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.01, 0.0, 0.0)), (at(100), (0.02, 0.0, 0.0)), (at(250), (0.05, 0.0, 0.0))]          # the states at 150 and 200 were lost
one_lost = [(at(0), (0.0, 0.0, 0.0)), (at(50.5), (0.01, 0.0, 0.0)), (at(101), (0.02, 0.0, 0.0)), (at(203), (0.04, 0.0, 0.0))]          # one state lost, 102 ms of bracket, 1 ms of jitter
check("one lost state (a 102 ms bracket with jitter, 2.0 spacings and a hair) is placed: the cap is not so tight that half of those are refused", pose_at(one_lost, at(150)) is not None, bracket_cap_ns(one_lost))
check("a bracket of 150 ms against a cap of 125 ms is a state that was lost: the frame in it is not placed, the frames round it are",
      pose_at(lost, at(175)) is None and near(pose_at(lost, at(75)), (0.015, 0.0, 0.0)), (pose_at(lost, at(175)), bracket_cap_ns(lost)))
check("a state's own stamp is placed even at the edge of a lost stretch", near(pose_at(lost, at(250)), (0.05, 0.0, 0.0)) and near(pose_at(lost, at(100)), (0.02, 0.0, 0.0)))
check("an explicit cap overrides the derived one: 200 ms places the frame in the 150 ms bracket, 120 ms does not",
      near(pose_at(lost, at(175), max_bracket_ns=200 * MS), (0.035, 0.0, 0.0)) and pose_at(lost, at(175), max_bracket_ns=120 * MS) is None)

# ---- a pivot at 4.2 rad/s -------------------------------------------------------------------------------------------------------------
pivot = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.0, 0.0, 0.21)), (at(100), (0.0, 0.0, 0.42))]
check("a pivot at 4.2 rad/s, half a state in: 0.105 rad more than the earlier state", abs(pose_at(pivot, at(25))[2] - 0.105) < 1e-9, pose_at(pivot, at(25)))
check("a pivot at 4.2 rad/s, the second bracket: 0.315 at 75 ms", abs(pose_at(pivot, at(75))[2] - 0.315) < 1e-9, pose_at(pivot, at(75)))

# ---- the wrap at +-pi ------------------------------------------------------------------------------------------------------------------
across = [(at(0), (0.0, 0.0, 3.10)), (at(50), (0.0, 0.0, -3.10))]          # 0.0832 rad the short way, through pi
mid = pose_at(across, at(25))[2]
check("interpolating across +-pi goes the short way: the middle is +-pi, not 0", abs(abs(mid) - math.pi) < 1e-9, mid)
back = pose_at([(at(0), (0.0, 0.0, -3.10)), (at(50), (0.0, 0.0, 3.10))], at(12.5))[2]
check("and the other way: from -3.10 a quarter of the way to 3.10 (the short way, -0.0832 rad) is -3.1208", abs(wrap(back - (-3.10 - 0.0208))) < 1e-3, back)
check("the yaw is always within [-pi, pi]", all(-math.pi <= pose_at(across, at(t))[2] <= math.pi for t in (0, 10, 25, 40, 50)))

# ---- a start or a stop inside the bracket -----------------------------------------------------------------------------------------------
still_then_go = [(at(0), (1.0, 0.0, 0.0)), (at(50), (1.0125, 0.0, 0.0))]            # the robot started inside this bracket: the states say 1.25 cm, not when
x = pose_at(still_then_go, at(30))[0]
check("a start inside a bracket: the pose is between the two states, so wrong by at most the distance moved in the bracket (0.25 m/s * 50 ms = 1.25 cm)",
      1.0 <= x <= 1.0125 and abs(x - 1.0075) < 1e-9, x)
go_then_stop = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.0125, 0.0, 0.0)), (at(100), (0.0125, 0.0, 0.0))]
check("a stop before the third state: the pose at the third state's stamp is the stopped pose, and none of it is extrapolated past it",
      near(pose_at(go_then_stop, at(100)), (0.0125, 0.0, 0.0)) and pose_at(go_then_stop, at(101)) is None)

finish("THE POSE AT A FRAME'S CAPTURE TIME")
