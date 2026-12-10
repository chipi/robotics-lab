"""The time a sensor reading describes, and the pose the robot had then (docs/wip/EV3-NOPATH.md, stage 5).

A frame is stamped by its stream and paired with robot states by their stamps. The state of the frame's own moment usually arrives after the frame
(two sockets), so pairing a frame with the newest state that had arrived put it 50 ms (the LEGO robots) or 32 ms (the duck, median) behind: in a pivot at
4.2 rad/s that is 0.21 rad of heading. A frame is placed with the pose at its capture time instead, interpolated between the two states round it.

    capture_ns(stamp_ns, latency_ms)   the stamp less the sensor's own declared latency (`sensors.<id>.latency_ms`), in integer nanoseconds
    bracket_cap_ns(samples, hz)        the widest bracket a pose may be interpolated across: two and a half median state spacings, or as many periods of
                                       the declared rate until three states have been held
    pose_at(samples, t_ns, ...)        the pose at t_ns, or None

There is no extrapolation: a frame whose capture time is later than the newest state waits for the state after it (the navigator, by events), and a bracket wider
than the cap is a state that was lost, not a stretch to guess across: the frame is not placed. Integer nanoseconds throughout: the stamps are 1.8e18 and a float loses 256 ns.
"""

import math

DECLARED_HZ = 20.0       # the state streams of every robot a navigator drives: the LEGO connector's POLL_HZ and the duck's robotd (docs/wip/ARCHITECTURE-INPUTS.md)
PERIODS = 2.5            # one spacing is the normal bracket; one lost state makes two, and the stamps jitter by a millisecond or three: 2.0 refused half of those


def capture_ns(stamp_ns: int, latency_ms: float = 0.0) -> int:
    return int(stamp_ns) - round(latency_ms * 1_000_000)


def bracket_cap_ns(samples: list, hz: float = DECLARED_HZ, periods: float = PERIODS) -> int:
    """samples: [(t_ns, pose)] oldest first. periods x the median spacing once there are two spacings to take it from, else periods x 1/hz."""
    gaps = sorted(b[0] - a[0] for a, b in zip(samples, samples[1:]) if b[0] > a[0])
    if len(gaps) >= 2:
        return round(periods * gaps[len(gaps) // 2])
    return round(periods * 1_000_000_000 / hz)


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def pose_at(samples: list, t_ns: int, *, max_bracket_ns: int | None = None, hz: float = DECLARED_HZ):
    """samples: [(t_ns, (x, y, yaw))], oldest first. Linear in x and y between the two samples round t_ns, the yaw by the shortest arc; the sample itself at its stamp.
    None for a time before the oldest sample or after the newest (the state after it has not arrived), and for a bracket wider than max_bracket_ns
    (default bracket_cap_ns): the frame is not placed."""
    if not samples or t_ns < samples[0][0] or t_ns > samples[-1][0]:
        return None
    for ts, p in samples:
        if ts == t_ns:
            return tuple(p)                      # a state of that very moment: no bracket to be wide
    cap = bracket_cap_ns(samples, hz) if max_bracket_ns is None else max_bracket_ns
    for (ta, a), (tb, b) in zip(samples, samples[1:]):
        if ta < t_ns < tb:
            if tb - ta > cap:
                return None
            f = (t_ns - ta) / (tb - ta)
            return (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), _wrap(a[2] + f * _wrap(b[2] - a[2])))
    return None
