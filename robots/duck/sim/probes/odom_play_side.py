"""RFC-0035 step 2: can robotd tell where a joint's play sits? From a v4 probe walk (odom_play_slip.py: probe.jsonl with each servo's
target and signed force), per leg joint and sample, the play's state: at its + or - limit (half of it used or more) or between
(odom_play_model.py's three50, which read within 1 % of the truth). Two signals, each turned into a state the same way (its sign
when its size is past a threshold, else between):
- e: target - servo angle, which robotd has (it wrote the target, it reads the angle);
- f: the servo's signed force, which a real servo gives as signed current (the simulator's `read` gives it without the sign).
A sign and a threshold per joint are fitted on the 0.2 m/s walks and tested on the 0.3 m/s ones. Writes OUT/pred_e.txt and
OUT/pred_f.txt in servo.txt's form, the links taken at the predicted limit, for odom_replay and odom_play_slip_report.py.

    robots/duck/.venv/bin/python robots/duck/sim/probes/odom_play_side.py OUT"""
import json
import math
import sys
from pathlib import Path

LIMIT = math.radians(1.0)
out = Path(sys.argv[1])
rows = [json.loads(x) for x in open(out / "probe.jsonl")]
walks = json.loads((out / "walks.json").read_text())
legs = [j for j in rows[0]["probe"]["targets"] if any(k in j for k in ("hip", "knee", "ankle"))]
fit_rows = [r for w in walks if w["vx"] < 0.25 for r in rows[w["from"]:w["to"] + 1]]
test_rows = [r for w in walks if w["vx"] >= 0.25 for r in rows[w["from"]:w["to"] + 1]]


def truth_state(p, j):
    b = p["joints"][f"passive_{j}_backlash"]
    return (1 if b > 0 else -1) if abs(b) >= 0.5 * LIMIT else 0


def signal(p, j, kind):
    return p["targets"][j] - p["joints"][j] if kind == "e" else p["forces"][j]


def state(v, sign, th):
    return (sign if v > 0 else -sign) if abs(v) >= th else 0


def agreement(rs, kind, fit, only=None):
    hit = tot = 0
    for r in rs:
        for j in (only or legs):
            sign, th = fit[j]
            hit += state(signal(r["probe"], j, kind), sign, th) == truth_state(r["probe"], j)
            tot += 1
    return hit / tot


base = sum(truth_state(r["probe"], j) == 0 for r in test_rows for j in legs) / (len(test_rows) * len(legs))
print(f"leg joints {len(legs)}; test samples where the play is between: {base:.0%}")
fitted = {}
for kind in ("e", "f"):
    fit = {}
    for j in legs:
        sizes = sorted(abs(signal(r["probe"], j, kind)) for r in fit_rows)
        candidates = [sizes[int(len(sizes) * q / 20)] for q in range(1, 20)]
        fit[j] = max(((s, th) for s in (1, -1) for th in candidates), key=lambda st: agreement(fit_rows, kind, {j: st}, [j]))
    fitted[kind] = fit
    print(f"{kind}: a sign and a threshold per joint, fitted on 0.2 m/s: agreement {agreement(fit_rows, kind, fit):.0%};"
          f" tested on 0.3 m/s: {agreement(test_rows, kind, fit):.0%}")
servos = sorted(j for j in rows[0]["probe"]["joints"] if not j.startswith("passive_"))
for kind, fit in fitted.items():
    with open(out / f"pred_{kind}.txt", "w") as f:
        f.write(" ".join(servos) + "\n")
        seen = None
        for r in rows:
            p = r["probe"]
            if p["sim_time"] == seen:
                continue
            seen = p["sim_time"]
            angles = [p["joints"][s] + LIMIT * state(signal(p, s, kind), *fit[s]) if s in legs else p["joints"][s] for s in servos]
            f.write(" ".join(f"{v:.9g}" for v in [p["sim_time"], *p["trunk"][3:7], *angles]) + "\n")
print(f"wrote {out / 'pred_e.txt'}, {out / 'pred_f.txt'}")
