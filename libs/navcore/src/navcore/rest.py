"""When a robot that was told to stop has stopped (RFC-0038 step 5c): its own odometry, read a window long, moved under a distance
and a turn. The robot's locomotion plugin runs the stop (what it sends, how often); this is the judgement. Moved unchanged from
Navigator.come_to_rest."""

import math
from typing import NamedTuple

from navcore.follow import wrap


class Limits(NamedTuple):
    window_s: float      # the odometry must have been this still for this long
    still_m: float       # ... under this far, ...
    still_rad: float     # ... and under this much turn,
    max_s: float         # a robot still swaying after this is let go, with still: false


def fresh(seen: list, t_ns) -> bool:
    """A state worth keeping: the first, or one with a new stamp (the odometry is read faster than it is published)."""
    return not seen or t_ns != seen[-1][0]


def is_still(seen: list, now: float, t0: float, limits: Limits) -> bool:
    """`seen` is [(t_ns, read at, (x, y, yaw))], oldest first. Still: held at least a window, two readings or more inside it, and
    each of them within still_m and still_rad of the newest."""
    window = [o for _, t, o in seen if now - t <= limits.window_s + 1e-3]
    return now - t0 >= limits.window_s and len(window) >= 2 and all(
        math.dist(o[:2], window[-1][:2]) < limits.still_m and abs(wrap(o[2] - window[-1][2])) < limits.still_rad for o in window)


def moved_m(seen: list) -> float | None:
    """How far the raw odometry went from the first reading to the last; None with none."""
    return round(math.dist(seen[0][2][:2], seen[-1][2][:2]), 4) if seen else None
