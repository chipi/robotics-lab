"""The report for odom_play_slip.py's walks. Per walk, distance start to end (straight line) by the true trunk and by:
- robotd's odometry as it ran (robot.state);
- robotd's odometry code replayed on the servo angles (OUT/servo_odom.txt): should match the line above, the check that the replay
  is robotd's;
- the same code on the link angles, servo + play (OUT/link_odom.txt): if the play is the cause, this one matches the truth;
- mapd's pose (map.status, every 0.5 s);
- any other replay in OUT (NAME_odom.txt), such as odom_play_model.py's limit.
What the link replay leaves (truth / link - 1) bounds slip and everything else. A contact point's travel is not slip (a foot rolls
heel to toe), so slip is not measured directly. And how often the leg joints' play sits at its limit (within 10 %).
The replays: cargo run --release --offline -- OUT/servo.txt > OUT/servo_odom.txt (and link), from a crate that depends on Pollen's
`odometry` and `duck-ipc-proto` by path (docs/wip/STABILIZE-AB.md, item 3).

    robots/duck/.venv/bin/python robots/duck/sim/probes/odom_play_slip_report.py OUT"""
import bisect
import json
import math
import sys
from pathlib import Path

out = Path(sys.argv[1])
rows = [json.loads(x) for x in open(out / "probe.jsonl")]
walks = json.loads((out / "walks.json").read_text())


def replay(name):
    t, xy = [], []
    for line in open(out / name):
        v = [float(x) for x in line.split()]
        t.append(v[0])
        xy.append((v[1], v[2]))
    return t, xy


def at(series, t):
    ts, xy = series
    return xy[min(bisect.bisect_left(ts, t), len(ts) - 1)]


servo, link = replay("servo_odom.txt"), replay("link_odom.txt")
extra = {p.name[:-len("_odom.txt")]: replay(p.name) for p in sorted(out.glob("*_odom.txt")) if p.name not in ("servo_odom.txt", "link_odom.txt")}
LIMIT = 0.017453292519943295     # the backlash joints' range, +-1 deg (robot_groundcontact_backlash.xml, class backlash)
print("vx   walk | truth m | truth / robotd  replay-servo  replay-link  mapd | left to slip and the rest | play at its limit"
      + "".join(f" | replay-{k}" for k in extra))
for w in walks:
    a, b = rows[w["from"]], rows[w["to"]]
    ta, tb = a["probe"]["sim_time"], b["probe"]["sim_time"]
    truth = math.dist(a["probe"]["trunk"][:2], b["probe"]["trunk"][:2])
    live = math.dist(a["odom"][:2], b["odom"][:2])
    rs, rl = math.dist(at(servo, ta), at(servo, tb)), math.dist(at(link, ta), at(link, tb))
    maps = [r for r in rows[w["from"]:w["to"] + 1] if r.get("mapd")]
    md = math.dist((maps[0]["mapd"]["x"], maps[0]["mapd"]["y"]), (maps[-1]["mapd"]["x"], maps[-1]["mapd"]["y"])) if len(maps) > 1 else None
    legs = [j for j in a["probe"]["joints"] if j.startswith("passive_") and ("hip" in j or "knee" in j or "ankle" in j)]
    walk_rows = rows[w["from"]:w["to"] + 1]
    at_limit = sum(abs(r["probe"]["joints"][j]) >= 0.9 * LIMIT for r in walk_rows for j in legs) / (len(walk_rows) * len(legs))
    ratio = lambda d: f"{truth / d:.3f}" if d else "  -  "  # noqa: E731
    print(f"{w['vx']:.1f}  {w['walk'] + 1}    | {truth:.3f}   | {ratio(live)}           {ratio(rs)}         {ratio(rl)}        {ratio(md)} |"
          f" {truth / rl - 1:+.1%}                     | {at_limit:.0%} of leg-joint samples"
          + "".join(f" | {ratio(math.dist(at(s, ta), at(s, tb)))}" for s in extra.values()))
