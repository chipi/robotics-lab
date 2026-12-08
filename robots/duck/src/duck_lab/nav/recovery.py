"""Before "trapped" (the advisor's R1; docs/wip/EXPLORE-PROGRESS.md, b11): the duck's numbers for the pure choices.

b11 ended four of five runs "trapped" in under four minutes: six refusals at one pose within half a second ("no room to turn"
asked of six different targets, one pose), nothing tried between them. A refusal at a pose says the pose is tight, not that the
target is out of reach. So a refusal first costs a recovery at that pose: a creep forward when the depth sensor shows room
ahead, else an arc away from the nearest hazard, then a stand for mapd (a survey); only when MAX_ATTEMPTS of those have not
freed the duck does a refusal count toward "trapped".

The choices are navcore.recovery's (RFC-0038 step 6a); the numbers are the duck's, here, and the functions below pass them in. The
module's globals are read at each call, so a number changed here is the one the choice uses.
"""

from navcore import recovery as core
from navcore.recovery import creep_gains_room, pose_refusal, projected_room, turn_away     # noqa: F401 - the old names, no number inside

CREEP_FLOOR_MM = 150      # the sensor's reading at the end of a creep: the footprint 83 mm + the following's error and the evaluator's margin 70 mm
CREEP_M = 0.10            # a creep of 0.1-0.2 m; the advisor's derivation (2026-11-19): short, to where a pivot is allowed, not a nudge
CREEP_CLEAR_MM = CREEP_FLOOR_MM + round(CREEP_M * 1000)    # what the sensor must show to begin one: 250 mm
ARC_CLEAR_MM = 300        # an arc needs more: it reaches 0.2 m ahead plus the footprint (run.ARC_CLEAR_MM, the same number)
ARC_MOVE_M = 0.06         # the most an arc moved the duck in the 10 recoveries of b12 and b13 (0.057 m): what it may spend of the room
MAX_ATTEMPTS = 3         # recoveries in a row (no leg reached between) before a refusal counts
HAZARD_DROP_M = 1.0       # a remembered drop this near is what an arc turns away from; else the nearest obstacle point ...
HAZARD_OBSTACLE_M = 0.4   # ... this near
DROP_AHEAD_M = 0.6        # a remembered drop within this (cliff.CLIFF_STOP_M) in front of the duck forbids a creep
DROP_AHEAD_DEG = 35.0     # ... in this cone either side of the heading
START_MARGIN_M = 0.45     # a run that starts with a drop this near leaves it first (run.ARC_REACH_M: what a turn sweeps)
AWAY_M = (0.5, 0.4, 0.6)  # how far the first leg goes, in order of preference
AWAY_SPREAD_DEG = (0, 30, -30, 60, -60)

_wrap = core._wrap


def drop_ahead(pose: tuple, drops: list) -> bool:
    """A remembered drop within DROP_AHEAD_M and DROP_AHEAD_DEG of the heading."""
    return core.drop_ahead(pose, drops, within_m=DROP_AHEAD_M, cone_deg=DROP_AHEAD_DEG)


def hazard(pose: tuple, drops: list, obstacles: list) -> tuple | None:
    """What an arc turns away from: (point, "drop" | "obstacle"), the nearest drop within HAZARD_DROP_M, else the nearest
    obstacle point within HAZARD_OBSTACLE_M; None when there is none."""
    return core.hazard(pose, drops, obstacles, drop_m=HAZARD_DROP_M, obstacle_m=HAZARD_OBSTACLE_M)


def arc_room_ok(room_now: float, footprint_m: float) -> bool:
    """An arc may walk ARC_MOVE_M and the trunk centre must still be a footprint from the remembered obstacles."""
    return core.arc_room_ok(room_now, footprint_m, arc_move_m=ARC_MOVE_M)


def choose(attempt: int, clear_mm: float | None, drop_in_front: bool, haz: tuple | None, creep_ok: bool = True,
           arc_ok: bool = True) -> str:
    """The motion of recovery attempt number `attempt`: "creep", "arc" or "stand" (navcore.recovery.choose), with CREEP_CLEAR_MM
    and ARC_CLEAR_MM."""
    return core.choose(attempt, clear_mm, drop_in_front, haz, creep_ok, arc_ok, creep_clear_mm=CREEP_CLEAR_MM, arc_clear_mm=ARC_CLEAR_MM)


def away_target(pose: tuple, drops: list, ok) -> tuple | None:
    """A place to go first when the run starts within START_MARGIN_M of a remembered drop: AWAY_M out, AWAY_SPREAD_DEG either side
    of directly away from the nearest one, the first that ok(point) accepts."""
    return core.away_target(pose, drops, ok, margin_m=START_MARGIN_M, away_m=AWAY_M, spread_deg=AWAY_SPREAD_DEG)
