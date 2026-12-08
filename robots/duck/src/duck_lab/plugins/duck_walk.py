"""The duck's locomotion (RFC-0020 §4, `duck-walk@1`): what a wanted motion has to be for this walk, and where it may turn.

What the simulator taught (docs/wip/PHASE0-SPIKE.md): the duck moves at about half of what it is asked, does not walk below
about 0.2 m/s, and from a stand does not start turning on the spot below about 1.1 rad/s. So turns start with a kick, forward
speed stays above the floor, and a turn on the spot shifts the duck (phase 0: 8 cm over a full turn; exploration trial 5: 26 cm
over 4.3 rad, toward the stairs; phase 1 run 12: a contact beside the office cabinet) and the duck does not walk backwards
(-0.15 and -0.3 m/s: no motion; -0.4: 87 cm with a 51 deg swing). So it turns on the spot only with room for that drift:
`pivot.drop_clear_m` from any remembered drop and the lethal ring plus `pivot.obstacle_margin_m` from any obstacle. Otherwise it
turns while walking slowly (an arc), and only onto clear floor: `arc.clear_mm` by the depth sensor, no lethal cell `arc.ahead_m`
ahead and no remembered drop where the arc sweeps. No room for either: a pivot is still allowed while the clearance stays above
`pivot.tight_m`, rechecked every tick, once per spot. Below it the duck stands and the leg is refused.

Numbers: the profile's `locomotion` block and the footprint's lethal ring (robots/duck/profile.json). The path-following geometry
(the lookahead, the heading error) is shared and lives in nav/follow.py; this is the part of following that is the robot's own.
"""

import math

from duck_lab.nav.client import LeaseLost, odom_pose
from duck_lab.nav.follow import Twist, wrap
from navcore import pivot, rest


class DuckWalk:
    name = "duck-walk"
    version = 1

    def __init__(self, profile, pivot_vx: float | None = None):
        loco = self.loco = profile.locomotion
        self.pivot_vx = float(loco.pivot.vx_mps) if pivot_vx is None else pivot_vx
        self.lethal_m = profile.footprint.lethal_m
        self.pivot_obstacle_m = self.lethal_m + loco.pivot.obstacle_margin_m
        self.pivot_drop_m, self.pivot_edge_m = loco.pivot.drop_clear_m, loco.pivot.edge_clear_m
        self.tight_pivot_m, self.tight_spot_m, self.tight_gap_s = loco.pivot.tight_m, loco.pivot.tight_spot_m, loco.pivot.tight_gap_s
        self.arc = loco.arc
        self.stand_turn_min = float(loco.get("stand_turn.min_rad_s") or 0.0)   # the profile refuses a kick under it (runfile.profile)
        self.deadband = float(loco.get("steer.deadband_rad") or 0.0)
        self.drop_lethal_m = profile.error_budget.drop_lethal_m
        self.tight_spots = []        # [(x, y), last tick] of each tight pivot: one per spot (tight_pivot_ok)
        self.step_over_m = loco.step_over_m
        self.robot = None

    def bind(self, robot) -> None:
        self.robot = robot

    def stand_turn_rate(self, elapsed_s: float) -> float:
        """A turn on the spot from a stand: the kick for kick_s, then the hold (the same two rates `drive` pivots by)."""
        return self.loco.kick_rad_s if elapsed_s < self.loco.kick_s else self.loco.hold_rad_s

    def command(self, vx: float, vyaw: float, vy: float = 0.0) -> None:
        self.robot.call("robot.move", {"vx": vx, "vy": vy, "vyaw": vyaw})

    def stop(self) -> None:
        self.command(0.0, 0.0)

    def drive(self, err: float, yaw: float, now: float, st, near: bool, pivot_ok: bool, close: bool) -> Twist:
        """The follower's state in, one motion out. st.turning: turn on the spot first when the heading is further off than
        pivot_first_deg, and walk again once within pivot_done_deg. Turning, with no room to pivot: an arc at the slowest speed
        (the caller checks it has clear floor ahead). Turning on the spot: a kick (kick_rad_s for kick_s, standing still: stepping
        back while the gait starts sometimes left the turn unstarted, old challenge 6 seed 3: 13 deg in 15 s;
        sim/probes/pivot_start.py), then hold_rad_s, and a pivot that gains under restep_rad in a second kicks again (phase 1 run
        13, goal 9: 0.16 rad in the kick, then 14 s at 0.8 rad/s without turning). Walking: the steering by yaw_gain, at the
        slowest speed when the turn is hard (slow_yaw_rad_s) and an obstacle is near (RFC-0012's caution pace)."""
        loco = self.loco
        if st.turning and abs(err) <= math.radians(loco.pivot_done_deg):
            st.turning, st.turn_started = False, None
        elif not st.turning and abs(err) > math.radians(loco.pivot_first_deg):
            st.turning, st.turn_started, st.check_t = True, now, None

        if st.turning:
            if not pivot_ok:     # too close to something to turn on the spot: turn while walking, slowly
                return Twist(loco.slowest_mps, math.copysign(loco.yaw_max_rad_s, err))
            if st.check_t is None or now - st.check_t >= 1.0:
                if st.check_t is not None and now - st.turn_started >= loco.kick_s and abs(wrap(yaw - st.check_yaw)) < loco.restep_rad:
                    st.turn_started = now
                st.check_t, st.check_yaw = now, yaw
            kicking = now - st.turn_started < loco.kick_s
            return Twist(0.0 if kicking else self.pivot_vx, math.copysign(loco.kick_rad_s if kicking else loco.hold_rad_s, err))
        vyaw = max(-loco.yaw_max_rad_s, min(loco.yaw_max_rad_s, loco.yaw_gain * err))
        if self.deadband and not close:
            # not in a squeeze: no turn while the heading is within the band, a correction once past it (K1: a turn commanded while the
            # feet meet a 0.5-1 cm edge stops the step-over; the walk's own drift, 0.07 rad/s, does not)
            if abs(err) >= self.deadband:
                st.steering = True
            elif abs(err) <= self.deadband / 2:
                st.steering = False
            if not st.steering:
                vyaw = 0.0
        else:
            st.steering = False
        return Twist(loco.slowest_mps if (near or close) and abs(vyaw) >= loco.slow_yaw_rad_s else loco.cruise_mps, vyaw)

    def pivot_clear_of_drops(self, xy: tuple, drops: list, edges: list) -> bool:
        """Room to turn on the spot, as far as drops go: pivot.drop_clear_m from a cliff stop's points, pivot.edge_clear_m from a
        measured edge (navcore.pivot has the rule; these are the duck's numbers)."""
        return pivot.clear_of_drops(xy, drops, edges, self.pivot_drop_m, self.pivot_edge_m)

    def can_pivot(self, room_m: float, xy: tuple, drops: list, edges: list) -> bool:
        return pivot.can_pivot(room_m, xy, drops, edges, self.pivot_obstacle_m, self.pivot_drop_m, self.pivot_edge_m)

    def _tight_allowed(self, xy: tuple, now: float) -> bool:
        """One tight pivot per spot (the ledger is this plugin's: tight_spots, which the navigator moves with the belief)."""
        return pivot.spot_allowed(self.tight_spots, xy, now, self.tight_spot_m, self.tight_gap_s)

    def tight_pivot_ok(self, room_m: float, xy: tuple, drops: list, edges: list, now: float) -> bool:
        return pivot.tight_pivot_ok(room_m, xy, drops, edges, now, self.tight_pivot_m, self.pivot_drop_m, self.pivot_edge_m,
                                    self.tight_spots, self.tight_spot_m, self.tight_gap_s)

    def arc_clear(self, costs, pose: tuple, turn: float, nearest_mm, drops: list, edges: list, suspected: list) -> bool:
        """Clear floor for a slow turn while walking, turn > 0 to the left (navcore.pivot has the rule; the arc's numbers are the
        profile's locomotion.arc): the depth sensor, the grid ahead and the drop memory, where the arc sweeps."""
        a = self.arc
        return pivot.arc_clear(costs, pose, turn, nearest_mm, drops + edges + suspected, a.clear_mm, a.ahead_m, a.reach_m,
                               a.outer_deg, a.inner_deg, self.drop_lethal_m)

    def come_to_rest(self, hold, latest, clock, tick_s: float, limits) -> dict:
        """The end of a leg, robotd's zero-move rule: an explicit zero every tick (the gate keeps walking the last command it was
        given until it is told otherwise) until the duck's own odometry says it is still (navcore.rest), at most limits.max_s. Without
        it a leg ended at its zero command and the run's end, the truth's last pose and the evaluator's verdict came while the walk was
        still stopping. `hold` sends one zero, `latest` reads the newest state, `clock` has monotonic() and sleep(). A state with no
        odometry gives {"still": None} at once, nothing sent; else held_s, still and how far the raw odometry moved meanwhile."""
        st = latest()
        if not (st and st.get("odom")):
            return {"still": None}
        t0, seen, still = clock.monotonic(), [], False
        try:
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
        except LeaseLost:
            pass
        return {"held_s": round(clock.monotonic() - t0, 3), "still": still, "odom_moved_m": rest.moved_m(seen)}
