"""Every sensor that feeds the obstacle memory declares its own latency (docs/wip/EV3-NOPATH.md, stage 4): the profiles as files, no robot, no simulator.
FAILS TODAY: no profile has `sensors.<id>.latency_ms`.

The pose a reading is placed with is the pose at `stamp - latency_ms` (navcore.capture.capture_ns), so a sensor that feeds the memory says how old its reading is
when it is stamped: `latency_ms`, a number of milliseconds, 0 when none is known or the stamp is the capture itself, and `latency_measured`, one line saying which
of the three it is: "measured" (with where), "datasheet" (with which), or "unknown" (a default taken). A sensor that says neither fails. The sensors that feed
the memory: every sensor of kind `range` and the duck's `tof8x8`, of the robots a navigator drives (ev3-base, nxt-shooterbot, duck); Track3r's and Spike3r's
infrared sensors are read from the LDraw files and no gate drives them. The duck's camera is not here: its detections are an RPC call with no stamp and join the
semantic map, not the obstacle memory (navcore.camera).
Run: `uv run python tests/test_capture_profiles.py` in libs/navcore."""

import json
from pathlib import Path

from support import REPO, check, finish

ROBOTS = ("ev3-base", "nxt-shooterbot", "duck")
KINDS = ("measured", "datasheet", "unknown")


def feeding(profile: dict) -> dict:
    return {k: v for k, v in (profile.get("sensors") or {}).items() if isinstance(v, dict) and (v.get("kind") == "range" or k == "tof8x8")}


seen = 0
for robot in ROBOTS:
    prof = json.loads((REPO / "robots" / robot / "profile.json").read_text())
    for sid, s in feeding(prof).items():
        seen += 1
        lat, why = s.get("latency_ms"), s.get("latency_measured")
        ok = isinstance(lat, (int, float)) and not isinstance(lat, bool) and lat >= 0
        said = isinstance(why, str) and any(w in why.lower() for w in KINDS)
        check(f"{robot} sensors.{sid} declares latency_ms (a number of ms, 0 for none) and a latency_measured line naming measured, datasheet or unknown",
              ok and said, {"latency_ms": lat, "latency_measured": why})

check("the three robots between them have the sensors this checks: the EV3's range, the NXT's ultrasonic, the duck's tof8x8", seen == 3, seen)
finish("EVERY SENSOR THAT FEEDS THE MEMORY DECLARES ITS LATENCY")
