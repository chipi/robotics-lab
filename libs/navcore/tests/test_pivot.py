"""Where a robot may turn, on plain numbers (RFC-0038 step 5c): the room and the drop rings at, under and over each limit, one tight
pivot per spot, the arc's sensor, wall and sweep rules. Run in navcore's own environment (make test-libs). The duck's numbers through
its plugin and the tick loop are the duck's tests/test_pivot_rest.py."""
import math
import sys

from navcore import pivot
from navcore.grid import CostGrid

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


below = lambda v: math.nextafter(v, -math.inf)      # noqa: E731
O = (0.0, 0.0)
OBST, DROP, EDGE, TIGHT, SPOT, GAP = 0.17, 0.3, 0.26, 0.15, 0.1, 0.5

can = lambda room, drops=(), edges=(): pivot.can_pivot(room, O, list(drops), list(edges), OBST, DROP, EDGE)      # noqa: E731
check("room at the limit turns, a hair under does not", can(OBST) and not can(below(OBST)))
check("a drop at its ring turns, a hair nearer does not", can(1.0, [(DROP, 0.0)]) and not can(1.0, [(below(DROP), 0.0)]))
check("an edge at its ring turns, a hair nearer does not", can(1.0, [], [(EDGE, 0.0)]) and not can(1.0, [], [(below(EDGE), 0.0)]))
check("each kind has its own ring: an edge at 0.28 is fine, a drop at 0.28 is not", can(1.0, [], [(0.28, 0.0)]) and not can(1.0, [(0.28, 0.0)]))
check("clear_of_drops is the rings alone", pivot.clear_of_drops(O, [(DROP, 0.0)], [(EDGE, 0.0)], DROP, EDGE)
      and not pivot.clear_of_drops(O, [(0.1, 0.0)], [], DROP, EDGE))

spots = []
ok = lambda room, xy, now, drops=(), edges=(): pivot.tight_pivot_ok(room, xy, list(drops), list(edges), now, TIGHT, DROP, EDGE, spots, SPOT, GAP)  # noqa: E731
check("tight: a hair under the room is refused and leaves no spot; at the limit it is allowed and is kept",
      not ok(below(TIGHT), O, 10.0) and spots == [] and ok(TIGHT, O, 10.0) and spots == [[O, 10.0]], spots)
check("a tick exactly gap_s later continues it and moves the spot's time", ok(1.0, O, 10.5) and spots == [[O, 10.5]], spots)
check("a tick a hair past the gap is refused, the time unchanged", not ok(1.0, O, math.nextafter(11.0, 12.0)) and spots == [[O, 10.5]], spots)
check("a pose exactly spot_m away is the same spot (refused after the gap), a hair further is a new spot",
      not ok(1.0, (SPOT, 0.0), 20.0) and ok(1.0, (math.nextafter(SPOT, 1.0), 0.0), 20.0) and len(spots) == 2, spots)
n = len(spots)
check("room or a ring refuses before the ledger is touched", not ok(0.1, (3.0, 3.0), 1.0) and not ok(1.0, (3.0, 3.0), 1.0, [(3.0, 3.1)])
      and len(spots) == n)

res, org, size = 0.05, -1.0, 40


def floor(walls=()):
    cells = ["."] * (size * size)
    for x0, y0, x1, y1 in walls:
        for cy in range(round((y0 - org) / res), round((y1 - org) / res) + 1):
            for cx in range(round((x0 - org) / res), round((x1 - org) / res) + 1):
                cells[cy * size + cx] = "#"
    return CostGrid.from_map_grid({"res_m": res, "origin": [org, org], "width": size, "height": size, "cells": "".join(cells)},
                                  lethal_m=0.12, inflate_m=0.05)


open_floor, walled = floor(), floor([(0.2, -0.1, 0.3, 0.1)])
arc = lambda costs=open_floor, near=900, turn=1.0, hazards=(), pose=(0.0, 0.0, 0.0), outer=20.0, inner=120.0: \
    pivot.arc_clear(costs, pose, turn, near, list(hazards), 300, 0.25, 0.45, outer, inner, 0.35)      # noqa: E731
check("the sensor at exactly clear_mm is clear, a mm under or none read is not", arc(near=300) and not arc(near=299) and not arc(near=None))
check("a wall's lethal cell ahead refuses either way", not arc(walled) and not arc(walled, turn=-1.0))
check("a hazard within drop_lethal_m of that spot owns the cell (at 0.35), one a hair further does not",
      arc(walled, turn=-1.0, hazards=[(0.25, 0.35)]) and not arc(walled, turn=-1.0, hazards=[(0.25, math.nextafter(0.35, 1.0))]))
check("one near hazard is enough, with a far one beside it", arc(walled, turn=-1.0, hazards=[(0.25, 0.35), (0.25, 0.9)]))
check("a spot ahead off the map is not looked up", arc(pose=(5.0, 5.0, 0.0)))
check("the wall is ahead only along the heading", not arc(walled) and arc(walled, pose=(0.0, 0.0, math.pi / 2)))
check("a hazard at reach_m is out of reach, a hair nearer on the arc is not", arc(hazards=[(0.45, 0.0)]) and not arc(hazards=[(below(0.45), 0.0)]))
check("dead ahead refuses a left and a right turn", not arc(hazards=[(0.3, 0.0)]) and not arc(hazards=[(0.3, 0.0)], turn=-1.0))
check("60 deg left: refuses a left turn, clear to a right one (outer 20)",
      not arc(hazards=[(0.2, 0.2 * math.tan(math.radians(60)))]) and arc(hazards=[(0.2, 0.2 * math.tan(math.radians(60)))], turn=-1.0))
check("behind is clear", arc(hazards=[(-0.3, 0.0)]))
check("turn 0 is a left turn: 90 deg left refuses, 90 deg right does not", not arc(hazards=[(0.0, 0.3)], turn=0.0) and arc(hazards=[(0.0, -0.3)], turn=0.0))
check("exactly on the inner limit (90) refuses, on one degree short of it is clear",
      not arc(hazards=[(0.0, 0.3)], inner=90.0) and arc(hazards=[(0.0, 0.3)], inner=89.0))
check("exactly on the outer limit (90, a left turn, the hazard on the right) refuses, one degree short is clear",
      not arc(hazards=[(0.0, -0.3)], outer=90.0) and arc(hazards=[(0.0, -0.3)], outer=89.0))

print("PIVOT PASS" if not failures else "PIVOT FAIL " + ", ".join(failures))
sys.exit(1 if failures else 0)
