"""The navigator's goal leg end to end, pinned from outside (RFC-0038 step 6b, S0b): `go_to` on a navigator whose robot is a small kinematic
stand-in (`robot.move` integrates the odometry over a fake clock; mapd's `map.status` and `map.grid` answer from it), in thirteen scenarios
(a reach, a turn first, a detour through a doorway, a goal inside a drop's ring, no path, a start boxed in with recovery on, stuck, a stall,
a timeout, a cancel, a health stop, the speed cap, a new obstacle on the path, the --nav-fix set). Each pins the result, the ordered event
kinds with their decision rules (run-length coded), the commands the robot was sent (run-length coded) and a digest of every row the run
wrote (floats to 4 places; the clock's own `t`; no wall clock). Written against the class where it was (duck_lab.nav.run) and kept unchanged
when it moved to navcore: the module whose globals it patches is the one that defines `go_to`. No simulator.

Run: cd robots/duck && uv run python tests/test_navigator_scenarios.py          (add --regen to write tests/fixtures/navigator_scenarios.json)"""

import hashlib
import json
import math
import sys
from pathlib import Path

from navsim import HOME, REAL, frame, norm, run, runs  # noqa: F401

FIXTURE = Path(__file__).parent / "fixtures" / "navigator_scenarios.json"
REGEN = "--regen" in sys.argv

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:400]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)




def stop_after(n, how):
    return lambda nav, k: how(nav) if k == n else None


DOOR = [(1.9, 2.05, 0.0, 2.3), (1.9, 2.05, 2.7, 5.0)]       # a wall at x 1.9 with a doorway 0.4 m wide at y 2.3 to 2.7
SCENARIOS = {
    "reach": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40),
    "turn_first": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, math.pi / 2), timeout=40),
    "doorway": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, walls=DOOR),
    "held_off": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, drops=[(3.2, 2.5)]),
    "no_path": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=20, walls=[(1.9, 2.05, 0.0, 5.0)]),
    "boxed_recovery": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, recover=True,
                           walls=[(0.8, 0.85, 2.3, 2.7), (1.15, 1.2, 2.3, 2.7), (0.8, 1.2, 2.3, 2.35), (0.8, 1.2, 2.65, 2.7)]),
    "stuck": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=30, speed=0.0),
    "stalled": dict(goal=(4.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, speed=0.02, wobble=0.12),
    "timeout": dict(goal=(4.5, 2.5), pose=(1.0, 2.5, 0.0), timeout=4),
    "cancel": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40,
                   hook=stop_after(15, lambda nav: nav.stop_goal("cancelled", "scripted cancel"))),
    "health_stop": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40,
                        hook=stop_after(15, lambda nav: nav.health_stop("battery_low", "scripted: 3 percent"))),
    "speed_cap": dict(goal=(2.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, cap=0.1),
    "watchdog_abort": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, hook=stop_after(15, lambda nav: setattr(nav, "abort", "scripted: a stream went quiet"))),
    "stuck_gap": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=30, speed=0.0, fixes=("stuck-gap",)),
    "clearance_top": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, clearance=REAL.footprint.inflate_m),
    "clearance_over": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, clearance=REAL.footprint.inflate_m + 0.01),
    "clearance_floor": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, clearance=REAL.footprint.radius_m),
    "new_obstacle": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, script=lambda n: frame(obstacle=n >= 25)),
    "fixes": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, fixes=("sweep-guard", "narrow", "detour", "stuck-gap"),
                  blocked=[(1.55, 2.58), (1.55, 2.61)]),
}

got = {}
for name, spec in SCENARIOS.items():
    spec = dict(spec)
    goal, pose, timeout = spec.pop("goal"), spec.pop("pose"), spec.pop("timeout")
    got[name], _ = run(goal, pose, timeout, **spec)
got = json.loads(json.dumps(got))        # as the fixture reads back: tuples are lists

if REGEN:
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    print(f"wrote {FIXTURE}")
    for name, g in got.items():
        print(f"  {name}: {g['result'].get('status')} in {g['clock_s']} s, {g['rows']} rows, {len(g['commands'])} command runs")
    sys.exit(0)

want = json.loads(FIXTURE.read_text())
check("the fixture holds exactly the scenarios run", sorted(want) == sorted(got), (sorted(want), sorted(got)))
for name in SCENARIOS:
    w, g = want.get(name, {}), got[name]
    for key in ("result", "events", "commands", "rpc", "end", "told", "clock_s", "rows", "state", "digest"):
        check(f"{name}: {key}", w.get(key) == g[key], f"want {json.dumps(w.get(key))[:300]} got {json.dumps(g[key])[:300]}")

by = {n: g["result"].get("status") for n, g in got.items()}
check("the scenarios end as they are meant to (the fixture pins the rest)",
      by["reach"] == "reached" and by["turn_first"] == "reached" and by["no_path"] == "refused" and by["stuck"] == "stalled"
      and by["timeout"] == "timeout" and by["cancel"] == "cancelled" and by["health_stop"] == "stopped_by_guardrail", by)

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
