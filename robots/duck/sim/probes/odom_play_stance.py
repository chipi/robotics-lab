"""RFC-0035, A2 by gait phase: does a joint's play sit where its leg's phase says? The load on a leg reverses between carrying the duck
(its foot on the floor: stance) and swinging, and robotd's contact odometry already knows which foot carries it (its anchor). Here
the phase is the probe's floor contacts (ankle_left, ankle_right). Per leg joint and phase (stance, swing, both feet down), the play's
most frequent state (at - or + limit, half of it used or more, or between) is fitted on the walks at one speed; the replay input
takes each link at that state's limit (or the servo's angle, between), written for all walks so the other speed is a test:
OUT/stance_fit02.txt and OUT/stance_fit03.txt. Prints each fit's agreement, on its own walks and on the others.

    robots/duck/.venv/bin/python robots/duck/sim/probes/odom_play_stance.py OUT"""
import collections
import json
import math
import sys
from pathlib import Path

LIMIT = math.radians(1.0)
out = Path(sys.argv[1])
rows = [json.loads(x) for x in open(out / "probe.jsonl")]
walks = json.loads((out / "walks.json").read_text())
servos = sorted(j for j in rows[0]["probe"]["joints"] if not j.startswith("passive_"))
legs = [s for s in servos if any(k in s for k in ("hip", "knee", "ankle"))]


def truth_state(p, j):
    b = p["joints"][f"passive_{j}_backlash"]
    return (1 if b > 0 else -1) if abs(b) >= 0.5 * LIMIT else 0


def phase(p, j):
    down = {c["part"] for c in p["floor"]}
    mine, other = ("ankle_left", "ankle_right") if j.startswith("left") else ("ankle_right", "ankle_left")
    return "both" if mine in down and other in down else "stance" if mine in down else "swing"


def agreement(rs, fit):
    return sum(fit[(j, phase(r["probe"], j))] == truth_state(r["probe"], j) for r in rs for j in legs) / (len(rs) * len(legs))


for tag, pick in (("fit02", lambda v: v < 0.25), ("fit03", lambda v: v >= 0.25)):
    fit_rows = [r for w in walks if pick(w["vx"]) for r in rows[w["from"]:w["to"] + 1]]
    test_rows = [r for w in walks if not pick(w["vx"]) for r in rows[w["from"]:w["to"] + 1]]
    count = collections.defaultdict(collections.Counter)
    for r in fit_rows:
        for j in legs:
            count[(j, phase(r["probe"], j))][truth_state(r["probe"], j)] += 1
    fit = collections.defaultdict(int, {k: c.most_common(1)[0][0] for k, c in count.items()})
    print(f"{tag}: agreement on its own walks {agreement(fit_rows, fit):.0%}, on the other speed's {agreement(test_rows, fit):.0%}")
    with open(out / f"stance_{tag}.txt", "w") as f:
        f.write(" ".join(servos) + "\n")
        seen = None
        for r in rows:
            p = r["probe"]
            if p["sim_time"] == seen:
                continue
            seen = p["sim_time"]
            angles = [p["joints"][s] + LIMIT * fit[(s, phase(p, s))] if s in legs else p["joints"][s] for s in servos]
            f.write(" ".join(f"{v:.9g}" for v in [p["sim_time"], *p["trunk"][3:7], *angles]) + "\n")
