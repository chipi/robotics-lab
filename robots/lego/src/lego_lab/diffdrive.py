"""The LEGO robots' locomotion (RFC-0038 section 3.3, `diffdrive@1`): one plugin for tracks and wheels alike, a differential drive that
takes `{vx, vyaw}`. The conversion to the gate's `{left, right}` is the connector's (libs/legoconnect); a plugin sends the twist as it
is, `vy` dropped (a differential drive has no sideways).

What the robot does about a heading error is the plain part of following: turn on the spot when the target is further off than
`locomotion.pivot_first_deg` (until within `pivot_done_deg`), otherwise walk at `cruise_mps` with `yaw_gain` times the error as the
turn. There is no kick, no restep, no deadband and no creep while pivoting (`pivot.vx_mps` is 0): those are the duck's gait.

Every number is the robot's profile's (RFC-0025 section 3.12: numbers are settings, not plugins): `locomotion` (`cruise_mps`,
`slowest_mps`, `yaw_max_rad_s`, `yaw_gain`, `pivot_first_deg`, `pivot_done_deg`, `pivot.*`, `arc.clear_mm`) and `footprint.radius_m`. A
profile that lacks one is refused by name. The track width and the turn scale are not here: they are the connector's (the geometry its
dead reckoning and its conversion use), so one number is in one place.
"""

import math
from dataclasses import dataclass

from navcore import pivot, rest
from navcore.follow import Twist


def number(profile, path: str) -> float:
    """The profile's number at a dotted path; a profile without it is refused, naming the path and the robot."""
    v = profile.get(path)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise LookupError(f"the profile of {profile.get('id', '?')} has no number at {path}: the LEGO plugins read their numbers there")
    return float(v)


@dataclass(frozen=True)
class ArcLimits:
    clear_mm: float


def odom_pose(state: dict) -> tuple:
    o = state["odom"]
    return o["position"][0], o["position"][1], o["yaw"]


class DiffDrive:
    name = "diffdrive"
    version = 1
    ident = "diffdrive@1"

    def __init__(self, profile):
        n = lambda path: number(profile, path)      # noqa: E731
        self.cruise_mps, self.slowest_mps = n("locomotion.cruise_mps"), n("locomotion.slowest_mps")
        self.yaw_max_rad_s, self.yaw_gain = n("locomotion.yaw_max_rad_s"), n("locomotion.yaw_gain")
        self.pivot_first_rad = math.radians(n("locomotion.pivot_first_deg"))
        self.pivot_done_rad = math.radians(n("locomotion.pivot_done_deg"))
        self.pivot_vx = n("locomotion.pivot.vx_mps")
        self.pivot_drop_m, self.pivot_edge_m = n("locomotion.pivot.drop_clear_m"), n("locomotion.pivot.edge_clear_m")
        self.pivot_obstacle_m = n("footprint.radius_m") + n("locomotion.pivot.obstacle_margin_m")
        self.tight_pivot_m = n("locomotion.pivot.tight_m")
        self.tight_spot_m, self.tight_gap_s = n("locomotion.pivot.tight_spot_m"), n("locomotion.pivot.tight_gap_s")
        self.arc = ArcLimits(n("locomotion.arc.clear_mm"))
        self.tight_spots = []        # [(x, y), last tick] of each tight pivot: one per spot (navcore.pivot.spot_allowed)
        self.step_over_m = profile.get("locomotion.step_over_m")       # optional: the objects' limit, which a robot with no camera has no use for
        self.robot = None

    def bind(self, robot) -> None:
        self.robot = robot

    def stand_turn_rate(self, elapsed_s: float) -> float:
        """A differential drive turns on the spot at its turn rate from the first moment: no kick, no hold."""
        return self.yaw_max_rad_s

    def command(self, vx: float, vyaw: float, vy: float = 0.0) -> None:
        self.robot.call("robot.move", {"vx": vx, "vyaw": vyaw})

    def stop(self) -> None:
        self.command(0.0, 0.0)

    def drive(self, err: float, yaw: float, now: float, st, near: bool, pivot_ok: bool, close: bool) -> Twist:
        """The follower's state in, one motion out: turning on the spot (or, with no room for that, while walking at the slowest speed)
        from `pivot_first_deg` of error to `pivot_done_deg`; else the walk, steered by yaw_gain, at the slowest speed when something is
        near or close and the turn is hard (over half the robot's turn rate)."""
        if st.turning and abs(err) <= self.pivot_done_rad:
            st.turning, st.turn_started = False, None
        elif not st.turning and abs(err) > self.pivot_first_rad:
            st.turning, st.turn_started, st.check_t = True, now, None
        if st.turning:
            return Twist(self.slowest_mps if not pivot_ok else self.pivot_vx, math.copysign(self.yaw_max_rad_s, err))
        vyaw = max(-self.yaw_max_rad_s, min(self.yaw_max_rad_s, self.yaw_gain * err))
        hard = abs(vyaw) >= self.yaw_max_rad_s / 2
        return Twist(self.slowest_mps if (near or close) and hard else self.cruise_mps, vyaw)

    def can_pivot(self, room_m: float, xy: tuple, drops: list, edges: list) -> bool:
        return pivot.can_pivot(room_m, xy, drops, edges, self.pivot_obstacle_m, self.pivot_drop_m, self.pivot_edge_m)

    def tight_pivot_ok(self, room_m: float, xy: tuple, drops: list, edges: list, now: float) -> bool:
        return pivot.tight_pivot_ok(room_m, xy, drops, edges, now, self.tight_pivot_m, self.pivot_drop_m, self.pivot_edge_m,
                                    self.tight_spots, self.tight_spot_m, self.tight_gap_s)

    def arc_clear(self, costs, pose: tuple, turn: float, nearest_mm, drops: list, edges: list, suspected: list) -> bool:
        """A slow turn while walking is clear when the ultrasonic reads at least arc.clear_mm ahead, or nothing at all in its range.
        The duck's rule (navcore.pivot.arc_clear) also reads the grid and the hazards the arc sweeps; this robot's sensor reports no
        drop, edge or suspicion, so there is nothing for those to read."""
        return nearest_mm is None or nearest_mm >= self.arc.clear_mm

    def come_to_rest(self, hold, latest, clock, tick_s: float, limits) -> dict:
        """The end of a leg: a zero motion every tick until the robot's own odometry is still (navcore.rest's judgement), at most
        limits.max_s. A differential drive has no gait to settle, only its momentum, so there is no kick and no restep. `hold` sends
        one zero, `latest` reads the newest state, `clock` has monotonic() and sleep(). A state with no odometry gives {"still": None}
        at once, nothing sent."""
        st = latest()
        if not (st and st.get("odom")):
            return {"still": None}
        t0, seen, still = clock.monotonic(), [], False
        while clock.monotonic() - t0 < limits.max_s:
            hold()
            st = latest()
            if st and st.get("odom") and rest.fresh(seen, st.get("t_ns")):
                seen.append((st.get("t_ns"), clock.monotonic(), odom_pose(st)))
            now = clock.monotonic()
            if rest.is_still(seen, now, t0, limits):
                still = True
                break
            clock.sleep(tick_s)
        return {"held_s": round(clock.monotonic() - t0, 3), "still": still, "odom_moved_m": rest.moved_m(seen)}
