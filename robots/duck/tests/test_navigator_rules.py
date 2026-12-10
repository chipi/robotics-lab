"""Three rules of the navigator's loop that no other test pinned (RFC-0038 step 6c, S0; the mutants that survived 6b's checks): where a command
is a walk (`_walking`, which the head watch reads), how much longer than the straight way a held-off goal's way may be (hold_detour), and the
suspected drops beside a measured edge that are that drop (the merge each tick). Each is checked at and either side of its limit. No simulator.
Run: cd robots/duck && uv run python tests/test_navigator_rules.py"""

import math
import sys
import types

from navsim import REAL, run
from navcore.follow import Twist
from duck_lab.nav.run import Navigator
from navcore.side_drops import cell_of

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


# ---- a command is a walk above 0.05 m/s ------------------------------------------------------------------------------------------------
def walking_after(vx):
    sent = []
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.frames_on, nav.speed_cap, nav.controller = False, None, types.SimpleNamespace(lateral=False)
    nav.localisation = types.SimpleNamespace(commanded=lambda *a: None, pose=lambda: None)
    nav.locomotion = types.SimpleNamespace(command=lambda vx, vyaw, vy: sent.append((vx, vyaw, vy)))
    nav.move(Twist(vx, 0.0))
    return nav._walking, sent


for vx, walks in ((0.06, True), (0.0500001, True), (0.05, False), (0.04, False), (0.0, False), (-0.06, False), (0.3, True)):
    got, sent = walking_after(vx)
    check(f"a command of {vx} m/s is {'a walk' if walks else 'not a walk'} (strictly above 0.05)", got is walks and sent == [(vx, 0.0, 0.0)], (got, sent))

# ---- the way to a held-off goal: at most hold_detour times the straight line, and 0.3 m ------------------------------------------------
HD = REAL.error_budget.hold_detour
check("the profile's hold_detour is 1.25", HD == 1.25, HD)
GOAL, START, DROP = (2.25, 2.5), (1.0, 2.5, 0.0), [(2.45, 2.5)]        # the goal is inside the drop's ring; the place out of it is 1.08 m on
for label, wall, status in (("a wall 0.2 m across, round which the way is 1.54 m (the limit is 1.25 * 1.08 + 0.3 = 1.64)", (2.4, 2.6), "reached"),
                            ("a wall 0.4 m across: the way is 1.77 m, over the limit", (2.3, 2.7), "refused")):
    g, nav = run(GOAL, START, 40, walls=[(1.6, 1.75, *wall)], drops=DROP)
    kinds = [e[0] for e in g["events"]]
    check(f"{label}: the leg {status}", g["result"]["status"] == status and "held_off:held_off" in kinds
          and (status == "reached" or g["result"]["why"] == "no path on the map"), (g["result"], kinds[:6]))
for factor, status in ((1.0, "refused"), (1.5, "reached")):
    g, nav = run(GOAL, START, 40, walls=[(1.6, 1.75, 2.4, 2.6)], drops=DROP, tweak=lambda n, f=factor: setattr(n, "hold_detour", f))
    check(f"... the same wall with hold_detour {factor}: {status}", g["result"]["status"] == status, g["result"])

# ---- suspected drops beside a measured edge are that drop --------------------------------------------------------------------------------
edge, near, far = (1.2, 4.3), (1.25, 4.3), (1.2, 4.6)
check("the profile's absorb_m is 0.15: a suspicion 0.05 m from the edge is in, one 0.30 m away is not",
      REAL.error_budget.absorb_m == 0.15 and math.dist(edge, near) < 0.15 < math.dist(edge, far), REAL.error_budget.absorb_m)
g, nav = run((3.0, 2.5), START, 40, suspected=[near, far], tweak=lambda n: n.edges.append(edge))
check("a tick with an edge and suspicions: the near one joins the edge's points and is confirmed, the far one stays suspected",
      near in nav.edges
      and len(nav.edges) == 2 and cell_of(*near) in nav.suspects.confirmed and cell_of(*near) not in nav.suspects.suspected
      and cell_of(*far) in nav.suspects.suspected, (nav.edges, nav.suspects.suspected, nav.suspects.confirmed))
g, nav = run((3.0, 2.5), START, 40, suspected=[near, far])
check("... with no measured edge nothing is merged", nav.edges == [] and cell_of(*near) in nav.suspects.suspected, (nav.edges, nav.suspects.suspected))

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
