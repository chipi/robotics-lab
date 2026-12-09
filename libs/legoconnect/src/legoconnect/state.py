"""The connector's state: the core's minimum (RFC-0038 section 3.4), built from a LEGO gate's `robot.state`.

    t_ns, wall_ns   the connector's wall clock at receipt (RFC-0025 section 3.6 rule 2: the connector is where the clocks meet); t_ns
                    never goes back
    epoch           counts the times the dead-reckoning frame restarted (the gate was lost and came back: its tachos start again, so
                    odom restarts at the origin); a consumer pairing states across a reset reads it
    odom            {"position": [x, y, 0.0], "yaw"}: the tachos by dead reckoning, counter-clockwise positive, as the recorder's
    move            {"applied": [vx, 0.0, vyaw], "limited_by": [...]}: the tracks' powers as a twist (zero when the gate stopped
                    itself), and what stopped it
    safety          {"obstacle_stop", "deadman_stop"}: the gate's own stops, its 15 cm forward stop and its deadman, as flags
    joints          the measured angles in radians, one per name of the profile's joints.names and in its order (robotd's shape), from the gate's
                    `joints` {name: radians}; left out when the profile names none or the gate did not measure every one of them: a joint the
                    robot does not measure is not in the profile's names, and a list with a hole in it would put an angle on the wrong joint

Everything else the gate reports is left out: the core reads the rest with `.get`."""

import math

from runfile.adapters import nxt as nxt_run

from .settings import Settings, to_twist

STOPS = ("obstacle_stop", "deadman_stop")


class NoTachos(RuntimeError):
    """The gate's state has no tacho counts: it cannot be dead-reckoned and nothing is made up for it."""


NXT_NOTHING_CM = 255        # what the NXT's ultrasonic reads with nothing in range


def _reading(gate: dict) -> tuple:
    """(has a reading, metres or None for nothing in range) from the gate's state in either gate's words: the EV3 gate's `range_m` and
    `has_range`, or the NXT gate's `sensors[port] = {kind: ultrasonic, value: cm}` (255 is nothing; a null value is no reading)."""
    if "has_range" in gate:
        m = gate.get("range_m")
        return bool(gate["has_range"]), None if m is None else float(m)
    for reading in (gate.get("sensors") or {}).values():
        if isinstance(reading, dict) and reading.get("kind") == "ultrasonic" and reading.get("value") is not None:
            cm = float(reading["value"])
            return True, None if cm >= NXT_NOTHING_CM else cm / 100.0
    return False, None


def range_frame(gate: dict, t_ns: int, seq: int) -> dict | None:
    """The range frame of the navigator's depth socket, from the same gate state as the robot state (so `t_ns` pairs them): `range_m`
    the nearest echo in metres, None for nothing in range. None (no frame at all) when the gate gave no reading: a robot with no
    sensor, or a sensor not read this sample, is silent, not blind-and-clear."""
    has, m = _reading(gate)
    return {"t_ns": t_ns, "range_m": m, "seq": seq} if has else None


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
        out = {"t_ns": self._t_ns, "wall_ns": wall_ns, "epoch": self.epoch,
               "odom": {"position": [x, y, 0.0], "yaw": yaw},
               "move": {"applied": [vx, 0.0, vyaw], "limited_by": [k for k in STOPS if flags[k]]},
               "safety": flags}
        angles = self._joints(gate.get("joints"))
        if angles is not None:
            out["joints"] = angles
        return out

    def _joints(self, measured) -> list | None:
        names = self.settings.joints
        if not names or not isinstance(measured, dict):
            return None
        angles = [measured.get(n) for n in names]
        ok = all(isinstance(a, (int, float)) and not isinstance(a, bool) and math.isfinite(a) for a in angles)
        return [float(a) for a in angles] if ok else None
