"""RFC-0035 step 1: the best A2 can do. From odom_play_slip.py's probe.jsonl, the replay input for robotd's odometry with each
joint's link taken at its play limit on the side its play really sat (the sign of the logged backlash angle), the play's size the
MJCF's (+-1 deg). A model of the play needs only the side from the robot; this gives it the true side, so what it reads is an upper
bound on A2. Writes OUT/limit.txt in servo.txt's form; replay it with odom_replay and read it with odom_play_slip_report.py.

    robots/duck/.venv/bin/python robots/duck/sim/probes/odom_play_model.py OUT"""
import json
import math
import sys
from pathlib import Path

LIMIT = math.radians(1.0)       # robot_groundcontact_backlash.xml, class backlash: range +-0.0174533
out = Path(sys.argv[1])
rows = [json.loads(x) for x in open(out / "probe.jsonl")]
servos = sorted(j for j in rows[0]["probe"]["joints"] if not j.startswith("passive_"))
with open(out / "limit.txt", "w") as f:
    f.write(" ".join(servos) + "\n")
    seen = None
    for r in rows:
        p = r["probe"]
        if p["sim_time"] == seen:
            continue
        seen = p["sim_time"]
        j = p["joints"]
        angles = [j[s] + math.copysign(LIMIT, j[f"passive_{s}_backlash"]) if f"passive_{s}_backlash" in j else j[s] for s in servos]
        f.write(" ".join(f"{v:.9g}" for v in [p["sim_time"], *p["trunk"][3:7], *angles]) + "\n")
print(f"wrote {out / 'limit.txt'}")
