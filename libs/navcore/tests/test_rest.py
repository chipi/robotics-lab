"""When a robot told to stop has stopped, on plain numbers (RFC-0038 step 5c): the window, the distance and the turn at, under and over
their limits, a state worth keeping, the distance moved. Run in navcore's own environment (make test-libs). The duck's rest loop is
its plugin's, in the duck's tests/test_pivot_rest.py and test_rest.py."""
import math
import sys

from navcore import rest

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


L = rest.Limits(0.2, 0.002, math.radians(1.0), 2.0)
at = lambda *poses: [(i, 0.1 * i, p) for i, p in enumerate(poses)]      # noqa: E731
check("a fresh state: the first, or a new stamp; the same stamp is not", rest.fresh([], 5) and rest.fresh([(5, 0.0, None)], 6)
      and not rest.fresh([(5, 0.0, None)], 5))
check("still: three readings in a window, none moved, held a window", rest.is_still(at((0, 0, 0), (0, 0, 0), (0, 0, 0)), 0.2, 0.0, L))
check("not held a window yet: not still", not rest.is_still(at((0, 0, 0), (0, 0, 0)), 0.1, 0.0, L))
check("held exactly a window is enough", rest.is_still(at((0, 0, 0), (0, 0, 0)), 0.2, 0.0, L))
check("one reading is not enough", not rest.is_still(at((0, 0, 0)), 0.2, 0.0, L))
check("a step of exactly still_m is not still (strict), a hair under is", not rest.is_still(at((0.0, 0, 0), (0.002, 0, 0)), 0.2, 0.0, L)
      and rest.is_still(at((0.0, 0, 0), (math.nextafter(0.002, 0), 0, 0)), 0.2, 0.0, L))
check("a turn of 1.01 deg is not still, 0.99 deg is", not rest.is_still(at((0, 0, 0), (0, 0, math.radians(1.01))), 0.2, 0.0, L)
      and rest.is_still(at((0, 0, 0), (0, 0, math.radians(0.99))), 0.2, 0.0, L))
check("a turn across the +-pi seam is the wrapped one", rest.is_still(at((0, 0, math.pi - 0.002), (0, 0, -math.pi + 0.002)), 0.2, 0.0, L))
check("a reading older than the window (plus a ms) is not compared: the step is out of it",
      rest.is_still([(0, 0.0, (0, 0, 0)), (1, 0.1, (1, 0, 0)), (2, 0.5, (1, 0, 0)), (3, 0.6, (1, 0, 0))], 0.6, 0.0, L)
      and not rest.is_still([(0, 0.0, (0, 0, 0)), (1, 0.45, (0, 0, 0)), (2, 0.5, (1, 0, 0)), (3, 0.6, (1, 0, 0))], 0.6, 0.0, L))
check("the window's slack is a millisecond: a reading 0.2005 s old is compared (moved: not still), 0.21 s old is not",
      not rest.is_still([(0, 0.4995, (1, 0, 0)), (1, 0.6, (0, 0, 0)), (2, 0.7, (0, 0, 0))], 0.7, 0.0, L)
      and rest.is_still([(0, 0.49, (1, 0, 0)), (1, 0.6, (0, 0, 0)), (2, 0.7, (0, 0, 0))], 0.7, 0.0, L))
check("moved_m: first to last, to 0.1 mm; none with none", rest.moved_m(at((1.0, 2.0, 0), (1.0, 2.0, 0), (1.01234567, 2.0, 0))) == 0.0123
      and rest.moved_m([]) is None)

print("REST PASS" if not failures else "REST FAIL " + ", ".join(failures))
sys.exit(1 if failures else 0)
