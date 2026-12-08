"""The explorer's run end to end, pinned from outside (RFC-0038 step 6c, S0b): `Explorer.run` on the stand-in robot of tests/navsim.py (a
kinematic robot, a fake clock, a map that is known inside a box and unknown outside it, so frontiers are where the box ends). Each scenario pins the
explorer's result, its events (kind and decision rule, run-length coded), the commands the robot was sent, and a digest of every row the run wrote.
The module whose clock it replaces is the one that defines `Explorer.run`, so the test passes before and after the class moved to navcore. No simulator.

Run: cd robots/duck && uv run python tests/test_explorer_scenarios.py          (add --regen to write tests/fixtures/explorer_scenarios.json)"""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

from navsim import RES, build, norm, runs, summary
from duck_lab.nav.explore_run import Explorer

HOME_E = sys.modules[Explorer.run.__module__]       # the module the explorer's code runs in: where its clock is patched
FIXTURE = Path(__file__).parent / "fixtures" / "explorer_scenarios.json"
REGEN = "--regen" in sys.argv
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


def floor_of(box):
    x0, x1, y0, y1 = box
    return lambda nav: setattr(nav, "floor_seen", {(round(cx * 0.05 / 0.05), round(cy * 0.05 / 0.05)) for cx in range(int(x0 / RES), int(x1 / RES))
                                                   for cy in range(int(y0 / RES), int(y1 / RES))})


def explore(minutes, pose, known=None, walls=(), within=None, find=None, **kw):
    clock, sim, nav = build(pose, known=known, walls=walls, clock_in=(HOME_E,), tweak=floor_of(known) if known else None, **kw)
    out_dir = Path(tempfile.mkdtemp(prefix="explorer-"))
    ex = Explorer(nav, out_dir)
    ex.within, ex.find = within, find
    res = ex.run(minutes)
    got = summary(clock, sim, nav, res)
    got["explorer"] = {"events": runs([e["event"] for e in ex.events]), "failed": norm(ex.failed), "retired": len(ex.retired), "reached": norm(ex.reached),
                       "attempts": ex.attempts}
    for key in ("commands", "rpc", "events"):       # long runs: kept as digests (the explorer's own events, above, are the readable part)
        got[key] = {"runs": len(got[key]), "digest": hashlib.sha256(json.dumps(got[key]).encode()).hexdigest()[:16]}
    got["map_grid"] = hashlib.sha256((out_dir / "map_grid.json").read_bytes()).hexdigest()[:16]
    return got


BOX = (0.5, 3.0, 1.5, 3.5)
ROOM = [(0.8, 0.85, 2.3, 2.7), (1.15, 1.2, 2.3, 2.7), (0.8, 1.2, 2.3, 2.35), (0.8, 1.2, 2.65, 2.7)]
SCENARIOS = {
    "nothing_to_explore": dict(minutes=2.0, pose=(1.0, 2.5, 0.0)),
    "a_room": dict(minutes=2.5, pose=(1.0, 2.5, 0.0), known=BOX),
    "a_room_within": dict(minutes=2.5, pose=(1.0, 2.5, 0.0), known=BOX, within=lambda xy: xy[0] < 2.0),
    "a_room_short_budget": dict(minutes=0.3, pose=(1.0, 2.5, 0.0), known=BOX),
    "boxed_in": dict(minutes=2.0, pose=(1.0, 2.5, 0.0), known=BOX, walls=ROOM),
    "beside_a_drop": dict(minutes=1.0, pose=(1.0, 2.5, 0.0), known=BOX, drops=[(1.2, 2.5)]),
    "wall_across": dict(minutes=1.5, pose=(1.0, 2.5, 0.0), known=BOX, walls=[(2.0, 2.1, 1.5, 3.5)]),
    "slow_robot": dict(minutes=2.0, pose=(1.0, 2.5, 0.0), known=BOX, speed=0.3),
    "cancelled": dict(minutes=2.5, pose=(1.0, 2.5, 0.0), known=BOX,
                      hook=lambda nav, n: nav.stop_goal("cancelled", "scripted cancel") if n == 40 else None),
}

got = {}
for name, spec in SCENARIOS.items():
    got[name] = explore(**spec)
got = json.loads(json.dumps(got))

if REGEN:
    FIXTURE.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    print(f"wrote {FIXTURE}")
    for name, g in got.items():
        print(f"  {name}: {g['result']} in {g['clock_s']} s, {g['rows']} rows, explorer {g['explorer']['events']}")
    sys.exit(0)

want = json.loads(FIXTURE.read_text())
check("the fixture holds exactly the scenarios run", sorted(want) == sorted(got), (sorted(want), sorted(got)))
for name in SCENARIOS:
    w, g = want.get(name, {}), got[name]
    for key in ("result", "events", "commands", "rpc", "end", "clock_s", "rows", "state", "explorer", "map_grid", "digest"):
        check(f"{name}: {key}", w.get(key) == g[key], f"want {json.dumps(w.get(key))[:300]} got {json.dumps(g[key])[:300]}")

ends = {n: [e[0] for e in g["explorer"]["events"]] for n, g in got.items()}
check("the scenarios end as they are meant to (the fixture pins the rest)",
      "no_frontier_left" in ends["nothing_to_explore"] and "leg" in ends["a_room"], ends)
print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
