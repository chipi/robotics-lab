"""RFC-0035, A2 without a load signal: each leg joint's link taken at a fixed offset from its servo, the play's mean while walking.
The play sits mostly on one side of each joint, mirrored left and right (odom_play_side.py: no signal robotd has predicts it any
better), so a constant per joint may be all the model needs. The offsets are fitted on the walks at one speed and the replay input is
written for all the walks, so the other speed is a test: OUT/offset_fit02.txt (fitted on 0.2 m/s), OUT/offset_fit03.txt (on 0.3).
Prints the offsets in degrees.

    robots/duck/.venv/bin/python robots/duck/sim/probes/odom_play_offset.py OUT"""
import json
import math
import statistics
import sys
from pathlib import Path

out = Path(sys.argv[1])
rows = [json.loads(x) for x in open(out / "probe.jsonl")]
walks = json.loads((out / "walks.json").read_text())
servos = sorted(j for j in rows[0]["probe"]["joints"] if not j.startswith("passive_"))
legs = [s for s in servos if any(k in s for k in ("hip", "knee", "ankle"))]
for tag, pick in (("fit02", lambda v: v < 0.25), ("fit03", lambda v: v >= 0.25)):
    fit = [r for w in walks if pick(w["vx"]) for r in rows[w["from"]:w["to"] + 1]]
    off = {j: statistics.mean(r["probe"]["joints"][f"passive_{j}_backlash"] for r in fit) for j in legs}
    print(tag, " ".join(f"{j} {math.degrees(v):+.2f}" for j, v in off.items()))
    with open(out / f"offset_{tag}.txt", "w") as f:
        f.write(" ".join(servos) + "\n")
        seen = None
        for r in rows:
            p = r["probe"]
            if p["sim_time"] == seen:
                continue
            seen = p["sim_time"]
            f.write(" ".join(f"{v:.9g}" for v in [p["sim_time"], *p["trunk"][3:7], *[p["joints"][s] + off.get(s, 0.0) for s in servos]]) + "\n")
