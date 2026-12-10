"""The connector's conversion, on numbers (RFC-0038 section 3.4): a navigator's {vx, vyaw} to the gate's {left, right} percent, the
settings it takes its numbers from. No socket, no gate.
Run: make test-libs, or `uv run python tests/test_convert.py` in libs/legoconnect."""

import json
import sys
import tempfile
from pathlib import Path

from legoconnect import settings
from legoconnect.settings import Settings, SettingsError, to_tracks, to_twist

failures = []
REPO = Path(__file__).resolve().parents[3]


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


S = Settings(full_speed_mps=0.3, full_turn_rps=1.5, sprocket_diameter_m=0.038, track_width_m=0.4)

check("forward at full speed is both tracks at 100", to_tracks(S, 0.3, 0.0) == (100, 100), to_tracks(S, 0.3, 0.0))
check("half speed is both at 50, reverse at -50", to_tracks(S, 0.15, 0.0) == (50, 50) and to_tracks(S, -0.15, 0.0) == (-50, -50))
check("nothing asked is nothing", to_tracks(S, 0.0, 0.0) == (0, 0))
# counter-clockwise positive (the odometry's and the navigator's yaw): a left turn runs the right track the faster
check("a positive vyaw turns left: the right track faster", to_tracks(S, 0.0, 0.75) == (-25, 25), to_tracks(S, 0.0, 0.75))
check("a negative vyaw turns right: the left track faster", to_tracks(S, 0.0, -0.75) == (25, -25), to_tracks(S, 0.0, -0.75))
check("a turn at full_turn_rps is the tracks 50 apart each way", to_tracks(S, 0.0, 1.5) == (-50, 50), to_tracks(S, 0.0, 1.5))
check("a turn on the spot is symmetric whatever its rate", all(l == -r for l, r in (to_tracks(S, 0.0, w) for w in (0.1, 0.4, 1.2, 1.5, 9.0))))

# saturation: a share is clamped to a full command, then each track to 100 (the adapter's rule)
check("a speed past full is full", to_tracks(S, 5.0, 0.0) == (100, 100))
check("a turn past full is the full turn", to_tracks(S, 0.0, 9.0) == (-50, 50) and to_tracks(S, 0.0, -9.0) == (50, -50))
check("full speed and full turn: the outer track stays at 100, the inner at 50", to_tracks(S, 0.3, 1.5) == (50, 100), to_tracks(S, 0.3, 1.5))
check("full speed and a full turn the other way", to_tracks(S, 0.3, -1.5) == (100, 50))
check("every output is a whole number in -100..100", all(isinstance(v, int) and -100 <= v <= 100
      for vx in (-9, -0.3, -0.07, 0, 0.11, 0.3, 9) for w in (-9, -1.5, -0.33, 0, 0.9, 1.5, 9) for v in to_tracks(S, vx, w)))

# the turn scale is a setting: the registered robot file's 1.85 rad/s (MuJoCo's) is a full turn there
mj = Settings(0.3, 1.85, 0.038, 0.16)
check("a turn of 1.85 rad/s is the full turn on the MuJoCo robot", to_tracks(mj, 0.0, 1.85) == (-50, 50))
check("1 rad/s asked is 27 percent each way with 1.85, 33 with 1.5", to_tracks(mj, 0.0, 1.0) == (-27, 27) and to_tracks(S, 0.0, 1.0) == (-33, 33),
      (to_tracks(mj, 0.0, 1.0), to_tracks(S, 0.0, 1.0)))
check("to_twist reads the tracks back as a twist", to_twist(S, 50, 50) == (0.15, 0.0) and to_twist(S, -25, 25) == (0.0, 0.75), to_twist(S, -25, 25))

# the settings: from the robot file's adapter block and the profile, the command line over both
mc_file = REPO / "apps" / "mission-control" / "robots.nxt-registered" / "nxt-1.json"
profile = REPO / "robots" / "nxt-shooterbot" / "profile.json"
geometry = {"sprocket_diameter_m": 0.0382, "track_width_m": 0.16}
real = settings.load(mc_file, profile, **geometry)
check("a real-brick connector: the registered robot file names no turn rate, so it is the profile's base yaw_max_rad_s 1.5, the speed the profile's cruise_mps",
      real.full_turn_rps == 1.5 and real.full_speed_mps == 0.3 and (real.sprocket_diameter_m, real.track_width_m) == (0.0382, 0.16), real)
s = settings.load(mc_file, profile, full_turn_rps=1.85, **geometry)          # the simulator host gives MuJoCo's turn on the command line
check("the command line's 1.85 (simhost's MuJoCo turn) wins over the profile's 1.5", s.full_turn_rps == 1.85 and s.full_speed_mps == 0.3, s)
check("with the profile alone: cruise_mps and yaw_max_rad_s", settings.load(None, profile, **geometry).full_turn_rps == 1.5)
check("the command line wins over both", settings.load(mc_file, profile, full_turn_rps=2.0, **geometry).full_turn_rps == 2.0)
check("the ports default to nxt-web's (C left, B right) and a given one wins", (s.left, s.right, s.invert_left) == ("C", "B", False)
      and settings.load(mc_file, profile, left="A", invert_left=True, **geometry).left == "A")
check("the joints are the profile's joints.names, none without a profile", s.joints == ("left", "right", "shooter") and settings.load(mc_file, None, **{
      **geometry, "full_speed_mps": 0.3, "full_turn_rps": 1.5}).joints == (), s.joints)
with tempfile.TemporaryDirectory() as tmp:
    robot = Path(tmp) / "r.json"
    robot.write_text(json.dumps({"adapter": {"type": "nxt-web", "full_speed_mps": 0.4, "odom_sprocket_diameter_m": 0.04, "odom_track_width_m": 0.3}}))
    s = settings.load(robot, profile)
    check("the geometry may be the robot file's own (nxt-web's config names)", (s.full_speed_mps, s.sprocket_diameter_m, s.track_width_m, s.full_turn_rps)
          == (0.4, 0.04, 0.3, 1.5), s)
ev3_profile = REPO / "robots" / "ev3-base" / "profile.json"
check("a profile that declares a gyro sensor turns the gyro path on; the NXT's, with none, leaves it off",
      settings.load(None, ev3_profile, **geometry).gyro is True and settings.load(None, profile, **geometry).gyro is False)
try:
    settings.load(mc_file, profile)
    check("no wheel geometry is refused, never guessed", False)
except SettingsError as exc:
    check("no wheel geometry is refused, never guessed", "sprocket_diameter_m" in str(exc) and "track_width_m" in str(exc), exc)
for bad in ({"full_speed_mps": 0.0}, {"full_turn_rps": -1.0}, {"track_width_m": float("nan")}, {"sprocket_diameter_m": True}):
    try:
        Settings(**{**S.__dict__, **bad})
        check(f"{bad} is refused", False)
    except SettingsError:
        check(f"{bad} is refused", True)

print("CONVERT", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
