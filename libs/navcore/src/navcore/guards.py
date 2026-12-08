"""The cliff and reflex stops: when to stop, with which numbers, and what the stop says (RFC-0038 step 5a). The range plugin's
hazards (its drop points, its blocking distance, its nearest return) and its numbers arrive as plain arguments; recording, the
survey and the turn that follow a stop are the navigator's. Moved unchanged from the tick loop: the comparisons are strict."""

from typing import NamedTuple

from navcore.decision import decision


class CliffStop(NamedTuple):
    drop_m: float           # the nearest drop point, rounded as the event records it
    zones: int
    decision: dict


def next_streak(streak: int, drops: list) -> int:
    """The count of depth frames in a row that showed a drop, after one new frame (a tick may read the same frame again: the
    caller counts a frame once)."""
    return streak + 1 if drops else 0


def confirmed(drops: list, streak: int, frames_needed: int) -> list:
    """The drops once seen in frames_needed frames in a row; none before."""
    return drops if streak >= frames_needed else []


def drop_within(drops: list, stop_m: float) -> bool:
    """A drop point (x, y, distance) nearer than stop_m."""
    return bool(drops) and min(p[2] for p in drops) < stop_m


def cliff_stop(vx: float, drops: list, stop_m: float, streak: int, frames_needed: int) -> CliffStop | None:
    """Walking forward with a confirmed drop point nearer than stop_m: the stop and what it records; None otherwise. `drops` are
    the confirmed ones (confirmed())."""
    if not (vx > 0 and drop_within(drops, stop_m)):
        return None
    nearest = round(min(p[2] for p in drops), 3)
    return CliffStop(nearest, len(drops),
                     decision("cliff_stop", f"a drop ahead seen in {streak} frames in a row",
                              drop_m=nearest, stop_m=stop_m, zones=len(drops), streak=streak, frames_needed=frames_needed, vx=vx))


def reflex_stop(vx: float, block_m: float | None, nearest_mm: float | None, ahead_m: float, emergency_mm: float,
                corridor_half_m: float) -> dict | None:
    """Walking forward with an obstacle in the corridor nearer than ahead_m, or any return nearer than emergency_mm: the stop and
    its decision for the log; None otherwise."""
    blocked_ahead = block_m is not None and block_m < ahead_m
    emergency = nearest_mm is not None and nearest_mm < emergency_mm
    if not (vx > 0 and (blocked_ahead or emergency)):
        return None
    return decision("reflex_stop", f"a return within {emergency_mm} mm" if emergency and not blocked_ahead
                    else f"an obstacle in the corridor within {ahead_m} m",
                    block_m=block_m, ahead_limit_m=ahead_m, nearest_mm=nearest_mm,
                    emergency_mm=emergency_mm, corridor_half_m=corridor_half_m)
