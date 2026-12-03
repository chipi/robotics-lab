"""The stall rule (nav/run.py Progress): 15 s without the planned path getting 0.10 m shorter ends the leg."""

import sys

from duck_lab.nav.run import NO_PROGRESS_S, PROGRESS_M, STALLED_WHY, Progress

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def detour(rerouted):
    """ch28-s6 (R5 rules, v2): the way got shorter to 1.83 m, closed, and the new route was a detour (here 8 m, longer than 15 s of walking back under the best); the duck walked
    it at 0.3 m a second and the leg ended "stalled" with 5.77 m left against the best 1.83. Returns the first stalled time."""
    p = Progress(0.0)
    t, left = 0.0, 3.0
    while left > 1.83:
        if p.update(left, t, 0):
            return t
        t, left = t + 1.0, left - 0.3
    left = 8.0
    first = True
    while t < 60.0:
        if p.update(left, t, 0, rerouted=rerouted and first):
            return t
        first = False
        t, left = t + 1.0, left - 0.3
    return None


check("a detour, the reroute not counted (the default): stalled while walking it, as ch28-s6 ended", detour(False) is not None, detour(False))
check("a detour, the reroute counted: the leg walks it, no stall", detour(True) is None, detour(True))
p = Progress(0.0)
p.update(2.0, 0.0, 0)
p.update(1.95, 1.0, 0, rerouted=True)
check("a reroute no longer than the best is not a detour: the clock is not reset", p.update(2.0, NO_PROGRESS_S + 1.0, 0) is True)
p = Progress(0.0)
for t in range(40):
    stalled = p.update(2.0, float(t), 0)
    if stalled:
        break
check("standing still with no reroute: stalled after NO_PROGRESS_S", stalled and t > NO_PROGRESS_S, t)
check("must fail: the reason says the path was measured on its own map, not the true way (the stabilize audit: 3 stalls whose true way got"
      " 0.2 m shorter)", STALLED_WHY == "15 s without getting closer, by its own map", STALLED_WHY)
check("PROGRESS_M is the step that counts as progress", PROGRESS_M == 0.10)

print("PROGRESS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
