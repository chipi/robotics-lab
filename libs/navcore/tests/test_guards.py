"""The cliff and reflex guards on plain numbers (RFC-0038 step 5a): each threshold strict (at the limit: no stop), forward walking
only, the streak counted and required, the event's fields as the navigator records them. Run in navcore's own environment
(make test-libs). The navigator's whole tick loop on the same cases is the duck's tests/test_stop_guards.py."""
import sys

from navcore import guards

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def drop(h):
    return [(0.4, 0.0, h)]


STOP, FRAMES = 0.6, 3

for h, fires in ((0.599, True), (0.6, False), (0.601, False)):
    check(f"cliff: a drop at {h} m, limit {STOP}: {'stop' if fires else 'none'}", bool(guards.cliff_stop(0.3, drop(h), STOP, 3, FRAMES)) == fires)
    check(f"drop_within: {h} m", guards.drop_within(drop(h), STOP) == fires)
check("cliff: no drops: none", guards.cliff_stop(0.3, [], STOP, 3, FRAMES) is None and not guards.drop_within([], STOP))
for vx in (0.0, -0.1):
    check(f"cliff: vx {vx}: none however near", guards.cliff_stop(vx, drop(0.1), STOP, 3, FRAMES) is None)
c = guards.cliff_stop(0.25, [(0.4, 0.1, 0.9), (0.5, 0.0, 0.4504), (0.45, -0.1, 0.5)], STOP, 4, FRAMES)
check("cliff: the nearest of the points, rounded to the mm, with the zone count",
      c.drop_m == 0.45 and c.zones == 3, c)
check("cliff: the decision as the log carries it",
      c.decision == {"rule": "cliff_stop", "reason": "a drop ahead seen in 4 frames in a row",
                     "values": {"drop_m": 0.45, "stop_m": STOP, "zones": 3, "streak": 4, "frames_needed": FRAMES, "vx": 0.25}}, c.decision)

check("streak: a frame with a drop adds one, a clean one resets", guards.next_streak(0, drop(0.3)) == 1 and guards.next_streak(2, drop(0.3)) == 3
      and guards.next_streak(2, []) == 0)
d = drop(0.3)
check("confirmed: below the frames needed, none; at it and above, the drops",
      guards.confirmed(d, 2, FRAMES) == [] and guards.confirmed(d, 3, FRAMES) == d and guards.confirmed(d, 7, FRAMES) == d)
streak, seen = 0, []
for frame in [d, d, [], d, d, d, d]:
    streak = guards.next_streak(streak, frame)
    seen.append(bool(guards.confirmed(frame, streak, FRAMES)))
check("streak: two, a gap, then three in a row: confirmed only from the third of the second run", seen == [False, False, False, False, False, True, True], seen)

AHEAD, EMERGENCY, HALF = 0.3, 150, 0.123


def reflex(vx=0.3, block=None, near=600):
    return guards.reflex_stop(vx, block, near, AHEAD, EMERGENCY, HALF)


for b, fires in ((0.299, True), (0.3, False), (0.301, False), (None, False)):
    check(f"reflex: block at {b}, limit {AHEAD}: {'stop' if fires else 'none'}", bool(reflex(block=b)) == fires)
for n, fires in ((149, True), (150, False), (151, False), (None, False)):
    check(f"reflex: a return at {n} mm, limit {EMERGENCY}: {'stop' if fires else 'none'}", bool(reflex(near=n)) == fires)
for vx in (0.0, -0.1):
    check(f"reflex: vx {vx}: none", reflex(vx=vx, block=0.1, near=10) is None)
check("reflex: the corridor's decision",
      reflex(block=0.2) == {"rule": "reflex_stop", "reason": "an obstacle in the corridor within 0.3 m",
                            "values": {"block_m": 0.2, "ahead_limit_m": AHEAD, "nearest_mm": 600, "emergency_mm": EMERGENCY,
                                       "corridor_half_m": HALF}}, reflex(block=0.2))
check("reflex: only an emergency return: its reason", reflex(near=100)["reason"] == "a return within 150 mm")
check("reflex: a block and an emergency return: the corridor's reason", reflex(block=0.2, near=100)["reason"] == "an obstacle in the corridor within 0.3 m")
check("reflex: a block with no nearest return still stops", reflex(block=0.2, near=None)["values"]["nearest_mm"] is None)

print()
print("GUARDS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
