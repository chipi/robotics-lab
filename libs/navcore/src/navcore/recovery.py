"""Before "trapped": the pure choices of a recovery at a pose (RFC-0038 step 6a; the duck's story and numbers are in
duck_lab/nav/recovery.py).

A refusal at a pose says the pose is tight, not that the target is out of reach. So a refusal first costs a recovery at that pose: a
creep forward when the range sensor shows room ahead, else an arc away from the nearest hazard, then a stand for the map's survey.

choose(): which motion an attempt makes. away_target(): a first leg that leaves a drop the run started beside. Every number is an
argument, the robot's own (the sensor's millimetre readings, how far a creep or an arc may go): none is here.
"""

import math


def _wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


def drop_ahead(pose: tuple, drops: list, *, within_m: float, cone_deg: float) -> bool:
    """A remembered drop within `within_m` and `cone_deg` of the heading."""
    return any(math.dist(pose[:2], d) <= within_m
               and abs(math.degrees(_wrap(math.atan2(d[1] - pose[1], d[0] - pose[0]) - pose[2]))) <= cone_deg
               for d in drops)


def hazard(pose: tuple, drops: list, obstacles: list, *, drop_m: float, obstacle_m: float) -> tuple | None:
    """What an arc turns away from: (point, "drop" | "obstacle"), the nearest drop within `drop_m`, else the nearest
    obstacle point within `obstacle_m`; None when there is none."""
    d = min(drops, key=lambda p: math.dist(p[:2], pose[:2]), default=None)
    if d is not None and math.dist(d[:2], pose[:2]) <= drop_m:
        return tuple(d[:2]), "drop"
    o = min(obstacles, key=lambda p: math.dist(p[:2], pose[:2]), default=None)
    if o is not None and math.dist(o[:2], pose[:2]) <= obstacle_m:
        return tuple(o[:2]), "obstacle"
    return None


def creep_gains_room(room_now: float, room_ahead: float, min_room_m: float) -> bool:
    """A creep is a move to where a pivot is allowed, not a nudge (the advisor, 2026-11-19): the room (clearance to the
    remembered obstacles) a creep ahead must be a turn's room and more than the room now. b11 r5: 0.136 m here, 0.178 m ahead
    (a creep frees it); r3: 0.114 m of room, 0.088 ahead (a creep walks into the memory: not a recovery)."""
    return room_ahead >= min_room_m and room_ahead >= room_now


def projected_room(pose: tuple, points: list, ahead_m: float) -> tuple:
    """(room now, room ahead_m along the heading): the distance from the pose, and from the point ahead of it, to the nearest of
    points (the remembered obstacle points); inf when there are none."""
    ahead = (pose[0] + ahead_m * math.cos(pose[2]), pose[1] + ahead_m * math.sin(pose[2]))
    return (min((math.dist(pose[:2], p[:2]) for p in points), default=math.inf),
            min((math.dist(ahead, p[:2]) for p in points), default=math.inf))


def arc_room_ok(room_now: float, footprint_m: float, *, arc_move_m: float) -> bool:
    """An arc may walk `arc_move_m` and the trunk centre must still be a footprint from the remembered obstacles. The sensor's
    clearance does not say it: b13 r3 arced at 0.098 m of room (0.016 m ahead) because the head, turned away, showed 408 mm,
    and ended 0.052 m from the obstacle's outline (footprint 0.083)."""
    return room_now >= footprint_m + arc_move_m - 1e-9


def pose_refusal(out: dict) -> bool:
    """A goal leg's result that is about the pose, not the target: refused for no room to turn, a start boxed in, or a start in a
    lethal cell. The same pose refuses every target, so a recovery there comes before anything else."""
    why = out.get("why") or ""
    return out.get("status") == "refused" and (why.startswith("no room to turn") or why == "start boxed in" or bool(out.get("start_lethal")))


def choose(attempt: int, clear_mm: float | None, drop_in_front: bool, haz: tuple | None, creep_ok: bool = True,
           arc_ok: bool = True, *, creep_clear_mm: float, arc_clear_mm: float) -> str:
    """The motion of recovery attempt number `attempt` (0, 1, 2 ...): "creep" (odd attempts try the other motion first when
    both are possible, so a creep that did not free the robot is followed by an arc, and the reverse), "arc", or "stand" (the
    survey alone). Creep: the sensor shows `creep_clear_mm` ahead, no remembered drop is in front and creep_ok (the room ahead
    is a turn's room: creep_gains_room). Arc: there is a hazard to turn away from, the sensor shows `arc_clear_mm` and arc_ok (the
    memory's room: arc_room_ok)."""
    can_creep = clear_mm is not None and clear_mm >= creep_clear_mm and not drop_in_front and creep_ok
    can_arc = clear_mm is not None and clear_mm >= arc_clear_mm and haz is not None and arc_ok
    order = ("creep", "arc") if attempt % 2 == 0 else ("arc", "creep")
    for kind in order:
        if (kind == "creep" and can_creep) or (kind == "arc" and can_arc):
            return kind
    return "stand"


def turn_away(pose: tuple, point: tuple) -> float:
    """The sign of a turn that takes the heading away from `point`: +1 left, -1 right (the point to the left is turned from to
    the right); +1 when it is straight ahead or behind."""
    b = _wrap(math.atan2(point[1] - pose[1], point[0] - pose[0]) - pose[2])
    return -1.0 if 0.0 < b < math.pi - 1e-6 else 1.0


def away_target(pose: tuple, drops: list, ok, *, margin_m: float, away_m: tuple, spread_deg: tuple) -> tuple | None:
    """A place to go first when the run starts within `margin_m` of a remembered drop: from the pose, directly away from the
    nearest one (and `spread_deg` either side), `away_m` out, the first that ok(point) accepts (seen floor, not lethal, room
    to turn: the explorer's test). None when nothing is within the margin, or nothing is accepted."""
    near = min(drops, key=lambda p: math.dist(p[:2], pose[:2]), default=None)
    if near is None or math.dist(near[:2], pose[:2]) > margin_m:
        return None
    away = math.atan2(pose[1] - near[1], pose[0] - near[0])
    for dist in away_m:
        for spread in spread_deg:
            a = away + math.radians(spread)
            p = (pose[0] + dist * math.cos(a), pose[1] + dist * math.sin(a))
            if ok(p):
                return p
    return None
