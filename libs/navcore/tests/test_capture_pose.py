"""The pose at a frame's capture time (docs/wip/EV3-NOPATH.md, stage 4): the pure function, no robot, no simulator. FAILS TODAY: `navcore.capture` does not exist.

The interface under test (navcore/capture.py), to be written by the fix:

    capture_ns(stamp_ns, latency_ms=0.0) -> int
        the time a reading describes: the frame's stamp less its sensor's own declared latency (`sensors.<id>.latency_ms`, 0 when it declares none).
    extrapolation_cap_ns(samples, periods=2.0) -> int
        how far past the newest state a pose may be extrapolated: `periods` times the median spacing of the states in the history.
    pose_at(samples, t_ns, *, max_extrapolate_ns=None) -> (x, y, yaw) | None
        samples: [(t_ns, (x, y, yaw))], oldest first, as the navigator keeps its states. Between two samples: linear in x and y, the yaw by the
        shortest arc. Past the newest: constant velocity from the last two (x, y and the yaw rate), up to max_extrapolate_ns (default:
        extrapolation_cap_ns(samples)). None for a time before the oldest sample, past the cap, or (one sample only) off its stamp: the frame is not placed.

Numbers: 20 Hz states (50 ms), the EV3's pivot rate 4.2 rad/s (0.21 rad a state), the duck's 15 Hz frames (66.7 ms).
Run: `uv run python tests/test_capture_pose.py` in libs/navcore."""

import math

from support import check, finish

try:
    from navcore.capture import capture_ns, extrapolation_cap_ns, pose_at
except ImportError as e:
    check("navcore.capture exists (capture_ns, extrapolation_cap_ns, pose_at)", False, e)
    finish("THE POSE AT A FRAME'S CAPTURE TIME")

MS = 1_000_000
T0 = 1_000_000_000_000
near = lambda a, b, tol=1e-9: all(abs(x - y) <= tol for x, y in zip(a, b))        # noqa: E731


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def at(ms):
    return T0 + round(ms * MS)


# ---- the time a reading describes --------------------------------------------------------------------------------------------------
check("zero latency: the capture is the stamp", capture_ns(at(120)) == at(120) and capture_ns(at(120), 0.0) == at(120))
check("a declared latency of 60 ms puts the capture 60 ms before the stamp", capture_ns(at(120), 60.0) == at(60), capture_ns(at(120), 60.0) - T0)
check("a declared latency of 12.5 ms is kept to the nanosecond", capture_ns(at(120), 12.5) == at(107.5))
check("a real stamp (1.797e18 ns, past the 2^53 a float keeps exactly) with zero latency comes back unchanged: integer arithmetic", capture_ns(1_796_922_072_672_571_294) == 1_796_922_072_672_571_294 and capture_ns(1_796_922_072_672_571_294, 25.0) == 1_796_922_072_672_571_294 - 25 * MS)

# ---- inside the history -------------------------------------------------------------------------------------------------------------
line = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.01, 0.02, 0.1)), (at(100), (0.03, 0.02, 0.1))]
check("at a sample's stamp, that sample", near(pose_at(line, at(50)), (0.01, 0.02, 0.1)), pose_at(line, at(50)))
check("between two samples: linear in x, y and yaw (a quarter of the way: 12.5 ms of 50)", near(pose_at(line, at(12.5)), (0.0025, 0.005, 0.025)), pose_at(line, at(12.5)))
check("between the second pair: the right pair is used (75 ms)", near(pose_at(line, at(75)), (0.02, 0.02, 0.1)), pose_at(line, at(75)))
check("before the oldest sample the frame has no pose", pose_at(line, at(-1)) is None)
check("a lone sample places a frame stamped exactly on it, and nothing else", pose_at([line[0]], at(0)) == (0.0, 0.0, 0.0) and pose_at([line[0]], at(10)) is None)

# ---- past the newest: extrapolation and its cap -------------------------------------------------------------------------------------
check("the cap is two median spacings: 100 ms at 20 Hz states, 133.3 ms at 15 Hz",
      extrapolation_cap_ns(line) == 100 * MS
      and extrapolation_cap_ns([(at(66.7 * k), (0.0, 0.0, 0.0)) for k in range(5)]) == round(2 * 66.7 * MS), extrapolation_cap_ns(line))
check("50 ms past the newest: constant velocity from the last two (0.02 m in 50 ms, no yaw change): x 0.05", near(pose_at(line, at(150)), (0.05, 0.02, 0.1)), pose_at(line, at(150)))
check("exactly at the cap (100 ms past the newest) it is still placed", pose_at(line, at(200)) is not None and near(pose_at(line, at(200)), (0.07, 0.02, 0.1)), pose_at(line, at(200)))
check("one nanosecond past the cap the frame is not placed", pose_at(line, at(200) + 1) is None)
check("an explicit cap overrides the default: with 30 ms, 50 ms past the newest is refused; with 150 ms, 150 ms past is placed",
      pose_at(line, at(150), max_extrapolate_ns=30 * MS) is None and pose_at(line, at(250), max_extrapolate_ns=150 * MS) is not None)

# ---- a pivot at 4.2 rad/s -------------------------------------------------------------------------------------------------------------
pivot = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.0, 0.0, 0.21)), (at(100), (0.0, 0.0, 0.42))]
check("a pivot at 4.2 rad/s, half a state in: 0.105 rad more", abs(pose_at(pivot, at(125))[2] - 0.525) < 1e-9, pose_at(pivot, at(125)))
check("a pivot at 4.2 rad/s, one state past the newest: 0.21 rad more than the newest (the lag a stale pose has)", abs(pose_at(pivot, at(150))[2] - 0.63) < 1e-9, pose_at(pivot, at(150)))

# ---- the wrap at +-pi ------------------------------------------------------------------------------------------------------------------
across = [(at(0), (0.0, 0.0, 3.10)), (at(50), (0.0, 0.0, -3.10))]          # 0.0832 rad the short way, through pi
mid = pose_at(across, at(25))[2]
check("interpolating across +-pi goes the short way: the middle is +-pi, not 0", abs(abs(mid) - math.pi) < 1e-9 or abs(wrap(mid - math.pi)) < 1e-9, mid)
fwd = [(at(0), (0.0, 0.0, 3.00)), (at(50), (0.0, 0.0, 3.10))]
check("extrapolating across pi continues the turn and wraps: 3.1 + 0.2 = 3.3 reads as 3.3 - 2 pi", abs(wrap(pose_at(fwd, at(150))[2] - (3.30))) < 1e-9, pose_at(fwd, at(150)))
check("the yaw is always in (-pi, pi]", all(-math.pi < pose_at(fwd, at(t))[2] <= math.pi for t in (0, 25, 50, 75, 100, 150)))

# ---- a start or a stop inside the gap -----------------------------------------------------------------------------------------------------
still = [(at(0), (1.0, 0.0, 0.0)), (at(50), (1.0, 0.0, 0.0)), (at(100), (1.0, 0.0, 0.0))]
check("at rest the pose stays: a start inside the 50 ms past the newest state is not guessed (the error is at most the speed times the gap, 0.25 m/s * 50 ms = 1.25 cm)",
      near(pose_at(still, at(150)), (1.0, 0.0, 0.0)))
moving = [(at(0), (0.0, 0.0, 0.0)), (at(50), (0.0125, 0.0, 0.0))]          # 0.25 m/s
over = pose_at(moving, at(100))[0] - (0.0125 + 0.25 * 0.010)           # the robot stopped 10 ms after the newest state: the true pose at 100 ms is 0.015
check("a stop inside the gap: constant velocity overshoots (estimate 0.025, true 0.015) by at most the speed times the time past the newest state (0.25 m/s * 50 ms = 1.25 cm)",
      abs(pose_at(moving, at(100))[0] - 0.025) < 1e-9 and 0 < over <= 0.25 * 0.050 + 1e-9, over)
check("a pose after a stop already seen in the last two states is not extrapolated: they are equal, so the pose stays",
      near(pose_at([(at(0), (0.0, 0.0, 0.0)), (at(50), (0.025, 0.0, 0.0)), (at(100), (0.025, 0.0, 0.0))], at(150)), (0.025, 0.0, 0.0)))

finish("THE POSE AT A FRAME'S CAPTURE TIME")
