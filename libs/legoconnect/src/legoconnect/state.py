"""The connector's state: the core's minimum (RFC-0038 section 3.4), built from a LEGO gate's `robot.state`.

    t_ns, wall_ns   the connector's wall clock at receipt (RFC-0025 section 3.6 rule 2: the connector is where the clocks meet); t_ns
                    never goes back
    epoch           counts the times the dead-reckoning frame restarted (the gate was lost and came back: its tachos start again, so
                    odom restarts at the origin); a consumer pairing states across a reset reads it
    odom            {"position": [x, y, 0.0], "yaw"}: the tachos by dead reckoning, counter-clockwise positive, as the recorder's
    move            {"applied": [vx, 0.0, vyaw], "limited_by": [...]}: the tracks' powers as a twist (zero when the gate stopped
                    itself), and what stopped it
    safety          {"obstacle_stop", "deadman_stop"}: the gate's own stops, its 15 cm forward stop and its deadman, as flags

Everything else the gate reports is left out: the core reads the rest with `.get`."""

from runfile.adapters import nxt as nxt_run

from .settings import Settings, to_twist

STOPS = ("obstacle_stop", "deadman_stop")


class NoTachos(RuntimeError):
    """The gate's state has no tacho counts: it cannot be dead-reckoned and nothing is made up for it."""


class StateBuilder:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.epoch = 0
        self._t_ns = 0
        self._new_odometry()

    def _new_odometry(self) -> None:
        s = self.settings
        self.odom = nxt_run.Odometry(nxt_run.Geometry(s.sprocket_diameter_m, s.track_width_m, s.left, s.right,
                                                      s.invert_left, s.invert_right, "connector settings"))

    def new_epoch(self) -> None:
        """The gate's counters start again: the dead-reckoning frame does too."""
        self.epoch += 1
        self._new_odometry()

    def build(self, gate: dict, wall_ns: int) -> dict:
        tacho = gate.get("tacho")
        if not isinstance(tacho, dict):
            raise NoTachos("the gate's robot.state has no `tacho` (nxt-web before the connector): no odometry to give")
        x, y, yaw = self.odom.step(tacho)
        stops = gate.get("stops") or {}
        flags = {k: bool(stops.get(k)) for k in STOPS}
        halted = any(flags.values())        # a brick that stopped itself is not moving, whatever was last commanded
        vx, vyaw = (0.0, 0.0) if halted else to_twist(self.settings, gate.get("left") or 0, gate.get("right") or 0)
        self._t_ns = max(wall_ns, self._t_ns + 1)
        return {"t_ns": self._t_ns, "wall_ns": wall_ns, "epoch": self.epoch,
                "odom": {"position": [x, y, 0.0], "yaw": yaw},
                "move": {"applied": [vx, 0.0, vyaw], "limited_by": [k for k in STOPS if flags[k]]},
                "safety": flags}
