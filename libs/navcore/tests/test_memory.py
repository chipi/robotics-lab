"""The low-band memory and a cliff stop's drop placement on plain numbers (RFC-0038 step 5b): a cell kept after LOW_FRAMES different
frames, moved and forgotten by the same rounding as the navigator's, the drops placed with each beyond distance. Run in navcore's
own environment (make test-libs). The navigator's whole path through the same cases is the duck's tests/test_drop_memory.py."""
import math
import sys

from navcore import memory
from navcore.memory import LOW_CELL_M, LOW_FRAMES

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def r(pts, n=6):
    return [tuple(round(v, n) for v in p) for p in pts]


check("the numbers: 3 frames, 5 cm cells", (LOW_FRAMES, LOW_CELL_M) == (3, 0.05))
POSE0 = (0.0, 0.0, 0.0)
low = {}
got = [memory.persistent_low(low, [(0.5, 0.0)], POSE0, k) for k in range(1, LOW_FRAMES + 2)]
check("persistent_low: under LOW_FRAMES different frames nothing, at it the point, above it still the point",
      got[:LOW_FRAMES - 1] == [[]] * (LOW_FRAMES - 1) and got[LOW_FRAMES - 1] == [(0.5, 0.0)] and got[LOW_FRAMES] == [(0.5, 0.0)], got)
check("persistent_low: the cell maps to the frame keys that saw it", low == {(10, 0): set(range(1, LOW_FRAMES + 2))}, low)
low = {}
for _ in range(LOW_FRAMES * 2):
    out = memory.persistent_low(low, [(0.5, 0.0)], POSE0, 7)
check("persistent_low: one frame key read many times counts once", out == [] and low == {(10, 0): {7}}, (out, low))
low = {}
for k in (1, 2):
    memory.persistent_low(low, [(0.5, 0.0), (1.0, 0.0)], POSE0, k)
out = memory.persistent_low(low, [(0.5, 0.0)], POSE0, 3)
check("persistent_low: only the cell with LOW_FRAMES frames is kept", out == [(0.5, 0.0)] and len(low[(20, 0)]) == 2, (out, low))
low = {}
for k in range(1, LOW_FRAMES + 1):
    out = memory.persistent_low(low, [(0.5, 0.0), (0.0, 0.5)], (1.0, 2.0, math.pi / 2), k)
check("persistent_low: the cell is where the pose puts the point ((0.5, 0) at (1, 2, 90 deg) is (1.0, 2.5)); the points returned are as given, in order",
      out == [(0.5, 0.0), (0.0, 0.5)] and sorted(low) == [(10, 40), (20, 50)], (out, sorted(low)))
low = {}
for k in range(1, LOW_FRAMES + 1):
    memory.persistent_low(low, [(0.074, 0.0)], POSE0, k)
    memory.persistent_low(low, [(0.076, 0.0)], POSE0, k + 9)
check("persistent_low: 0.074 and 0.076 m are cells 1 and 2", sorted(low) == [(1, 0), (2, 0)], low)

mv = lambda p: (p[0] - 0.025, p[1])          # noqa: E731
check("moved_low: cells landing in one pool their frames (round(19.5) = round(20.5) = 20, half to even)",
      memory.moved_low({(20, 0): {1, 2}, (21, 0): {3}}, mv) == {(20, 0): {1, 2, 3}})
check("moved_low: a shift that crosses a cell edge moves the cell and keeps its frames",
      memory.moved_low({(20, 0): {1}}, lambda p: (p[0] + 0.03, p[1])) == {(21, 0): {1}})
check("moved_low: the null move and the empty memory", memory.moved_low({(20, 0): {1}}, lambda p: p) == {(20, 0): {1}} and memory.moved_low({}, mv) == {})
src = {(20, 0): {1}}
memory.moved_low(src, mv)
check("moved_low: the memory it was given is not changed (the depth thread reads it meanwhile)", src == {(20, 0): {1}})

low = {(20, 0): {1}, (0, 20): {2}}                 # 1.0 m east and north of the origin
for rad, kept in ((0.999, 2), (1.0, 2), (1.001, 0)):
    check(f"low_outside: cells exactly 1.0 m away, radius {rad}: {'kept (>=)' if kept else 'forgotten'}",
          len(memory.low_outside(low, (0.0, 0.0), rad)) == kept)
check("low_outside: the near ones go, the far stay", memory.low_outside({(10, 0): {1}, (40, 0): {2}}, (0.0, 0.0), 1.0) == {(40, 0): {2}})

BEYOND = (0.1, 0.2, 0.3, 0.4)
pts = [(0.4, 0.1, 0.5), (0.45, -0.1, 0.3)]
edge, drops = memory.place_drops(pts, (1.0, 2.5, 0.0), BEYOND)
check("place_drops: the edge is the points placed once, in order", r(edge) == [(1.4, 2.6), (1.45, 2.4)], edge)
check("place_drops: five copies of each point, the first as seen, the rest (h + extra) / h times as far along the ray from the pose",
      len(drops) == 10 and r(drops[:2]) == [(1.4, 2.6), (round(1.0 + 0.4 * 0.6 / 0.5, 6), round(2.5 + 0.1 * 0.6 / 0.5, 6))]
      and r(drops[5:6]) == [(1.45, 2.4)], r(drops))
edge, drops = memory.place_drops([(1.0, 0.0, 0.5)], (0.0, 0.0, math.pi / 2), BEYOND)
check("place_drops: the pose's yaw turns the point: (1, 0) seen at 90 deg is (0, 1)", r(edge) == [(0.0, 1.0)] and r(drops[:1]) == [(0.0, 1.0)], (edge, drops))
edge, drops = memory.place_drops([(0.4, 0.0, 0.0)], (1.0, 2.5, 0.0), BEYOND)
check("place_drops: h = 0 is not scaled: the same point five times", r(drops) == [(1.4, 2.5)] * 5, drops)
check("place_drops: no points, nothing; no beyond distances, the point once", memory.place_drops([], (0.0, 0.0, 0.0), BEYOND) == ([], [])
      and r(memory.place_drops([(0.4, 0.0, 0.5)], (0.0, 0.0, 0.0), ())[1]) == [(0.4, 0.0)])

print()
print("MEMORY", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
