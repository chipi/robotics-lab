"""The robot's numbers the connector turns a navigator's command and a gate's tachos by (RFC-0038 section 3.4).

None is hard-coded: they come from the robot file's adapter block and the robot's profile, the two places Mission Control's NXT
adapter reads the same speeds from (`mission_control/lego.py`), and the wheel geometry from the adapter block or the caller.
`joints` are the profile's `joints.names`: the joints the robot's state carries angles for, in the order of its `joints` list (state.py). `gyro` is
true when the profile declares a sensor of kind `gyro`: the heading is then the gate's gyro, not the tachos' difference (state.py).
`full_speed_mps` and `full_turn_rps` say what a full track command is: a forward speed of full_speed_mps is both tracks at 100, a
turn of full_turn_rps is the tracks 50 apart each way. The geometry is the effective one, the numbers that read the robot's own
tachos back as its motion (apps/nxt-web ADR-0013); never guessed: a connector without them cannot dead-reckon and refuses to start."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

FULL = 100          # a track at full power, in the gate's percent


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    full_speed_mps: float
    full_turn_rps: float
    sprocket_diameter_m: float
    track_width_m: float
    left: str = "C"
    right: str = "B"
    invert_left: bool = False
    invert_right: bool = False
    joints: tuple = ()
    gyro: bool = False

    def __post_init__(self):
        for name in ("full_speed_mps", "full_turn_rps", "sprocket_diameter_m", "track_width_m"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
                raise SettingsError(f"{name} must be a number above 0, got {v!r}")


def _clamp(v: float) -> int:
    return int(round(max(-FULL, min(FULL, v))))


def to_tracks(s: Settings, vx: float, vyaw: float) -> tuple:
    """(left, right) track power in percent for a forward speed and a turn rate (counter-clockwise positive: the right track is
    the faster for a positive vyaw). Each share is clamped to a full command first, then each track to 100, as the adapter does."""
    fwd = max(-1.0, min(1.0, float(vx) / s.full_speed_mps)) * FULL
    turn = max(-1.0, min(1.0, float(vyaw) / s.full_turn_rps)) * FULL / 2
    return _clamp(fwd - turn), _clamp(fwd + turn)


def to_twist(s: Settings, left: float, right: float) -> tuple:
    """(vx, vyaw) the tracks' powers make: the inverse of to_tracks for what it does not saturate."""
    return (left + right) / 2 / FULL * s.full_speed_mps, (right - left) / FULL * s.full_turn_rps


def load(robot_file: Path | None = None, profile: Path | None = None, **given) -> Settings:
    """Settings from a robot file's adapter block, then the profile's locomotion block (cruise_mps, yaw_max_rad_s), in Mission
    Control's order (the adapter's own value wins); `given` (the command line) wins over both. The geometry keys are nxt-web's own
    config names: odom_sprocket_diameter_m, odom_track_width_m, left, right, invert_left, invert_right."""
    adapter = json.loads(Path(robot_file).read_text()).get("adapter", {}) if robot_file else {}
    locomotion = json.loads(Path(profile).read_text()).get("locomotion", {}) if profile else {}
    pick = lambda key, *alts: next((v for v in (given.get(key), *alts) if v is not None), None)    # noqa: E731
    values = {
        "full_speed_mps": pick("full_speed_mps", adapter.get("full_speed_mps"), locomotion.get("cruise_mps")),
        "full_turn_rps": pick("full_turn_rps", adapter.get("full_turn_rps"), locomotion.get("yaw_max_rad_s")),
        "sprocket_diameter_m": pick("sprocket_diameter_m", adapter.get("odom_sprocket_diameter_m")),
        "track_width_m": pick("track_width_m", adapter.get("odom_track_width_m")),
    }
    missing = [k for k, v in values.items() if v is None]
    if missing:
        raise SettingsError(f"no value for {', '.join(missing)}: name them in the robot file's adapter block "
                            "(full_speed_mps, full_turn_rps, odom_sprocket_diameter_m, odom_track_width_m), the profile's locomotion "
                            "(cruise_mps, yaw_max_rad_s) or on the command line")
    for key in ("left", "right", "invert_left", "invert_right"):
        value = pick(key, adapter.get(key))
        if value is not None:
            values[key] = value
    declared = json.loads(Path(profile).read_text()) if profile else {}
    values["joints"] = tuple(declared.get("joints", {}).get("names", ()))
    values["gyro"] = any(isinstance(v, dict) and v.get("kind") == "gyro" for v in declared.get("sensors", {}).values())
    return Settings(**values)
