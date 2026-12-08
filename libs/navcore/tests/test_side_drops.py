"""Drops beside the way on plain numbers (RFC-0038 step 5b): the suspicion's frames and ratio, the clearing and confirming radii, the
glance's rim and the floor gap, the look's continuation. Run in navcore's own environment (make test-libs). The sensor's own part
(below_counts) and the glance with a head are the duck's tests/test_side_drops.py and test_stand_memory.py."""
import math
import sys

from navcore.side_drops import (CONTINUES_M, RIM_GAP_M, UNSEEN_RIM_MIN, SuspectMemory, cell_of, continues, edge_from_glance,
                                in_the_way, look_targets)

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


FRAMES, RATIO, CLEAR = 5, 3.0, 0.10
check("the module's own numbers: a gap of 0.15 m ends the floor's run, 5 below returns are a drop, a look continues within 0.15 m",
      (RIM_GAP_M, UNSEEN_RIM_MIN, CONTINUES_M) == (0.15, 5, 0.15), (RIM_GAP_M, UNSEEN_RIM_MIN, CONTINUES_M))


def mem():
    return SuspectMemory(FRAMES, RATIO, CLEAR)


for n, fires in ((FRAMES - 1, False), (FRAMES, True), (FRAMES + 1, True)):
    m = mem()
    for _ in range(n):
        m.add_frame([(1.0, 0.5, "below")])
    check(f"suspect: {n} below frames: {'suspected' if fires else 'not'} (needs {FRAMES})", bool(m.suspected) == fires, m.suspected)
for below, floor, fires in ((6, 2, True), (5, 2, False), (9, 3, True), (8, 3, False), (5, 0, True)):
    m = mem()
    for _ in range(floor):
        m.add_frame([(1.0, 0.5, "floor")])
    for _ in range(below):
        m.add_frame([(1.0, 0.5, "below")])
    check(f"suspect: {below} below and {floor} floor frames (at {RATIO} times counts): {'suspected' if fires else 'not'}", bool(m.suspected) == fires)
m = mem()
got = [m.add_frame([(1.0, 0.5, "below"), (1.01, 0.5, "below")]) for _ in range(FRAMES + 1)]
check("suspect: a cell is reported once, on the FRAMES-th frame, however many returns a frame puts there",
      [len(g) for g in got] == [0] * (FRAMES - 1) + [1, 0] and got[FRAMES - 1] == [(20, 10)], got)
m = mem()
m.cleared, m.confirmed = {(20, 10)}, {(30, 10)}
for _ in range(FRAMES * 2):
    m.add_frame([(1.0, 0.5, "below"), (1.5, 0.5, "below")])
check("suspect: a cleared cell and a confirmed one are not suspected again", m.suspected == set())
check("cell_of: round(x / 0.05): 0.024 is 0, 0.026 is 1, -0.026 is -1", (cell_of(0.024, 0.0), cell_of(0.026, 0.0), cell_of(-0.026, 0.0)) == ((0, 0), (1, 0), (-1, 0)))

for d, gone in ((0.099, 1), (0.101, 0)):
    m = mem()
    m.suspected = {(20, 10)}
    check(f"clear: floor {d} m from a suspected cell, clear_m {CLEAR}: {'cleared' if gone else 'stays'}",
          m.clear([(1.0 + d, 0.5)]) == gone and bool(m.cleared) == bool(gone))
for d, gone in ((0.124, 1), (0.125, 1), (0.126, 0)):      # 0.125 is exact in binary: at the limit is at it
    m = mem()
    m.suspected = {(20, 10)}
    check(f"clear: within_m 0.125 given, floor {d} m away (inclusive): {'cleared' if gone else 'stays'}", m.clear([(1.0 + d, 0.5)], 0.125) == gone)
    m = mem()
    m.suspected = {(20, 10)}
    got = m.confirm_near([(1.0 + d, 0.5)], 0.125)
    check(f"confirm_near: an edge point {d} m away, within 0.125 (inclusive): {'confirmed' if gone else 'stays'}",
          len(got) == gone and m.confirmed == ({(20, 10)} if gone else set()) and bool(m.suspected) == (not gone))
m = mem()
m.suspected = {(20, 10), (30, 10)}
check("near: inclusive, as points, in cell order", m.near((0.0, 0.5), 1.0) == [(1.0, 0.5)] and m.near((0.0, 0.5), 1.5) == [(1.0, 0.5), (1.5, 0.5)])
m.below[(20, 10)] = 7
m.move((0.0, 1.0, 0.0))
check("move: the suspected cells and their counts move by the frame change",
      sorted(m.suspected) == [(20, 30), (30, 30)] and m.below[(20, 30)] == 7, (m.suspected, dict(m.below)))
check("in_the_way: suspicions within reach of a segment, in the order given; none for no way",
      in_the_way([(0.0, 0.0), (2.0, 0.0)], [(1.0, 0.2), (1.0, 0.4)], 0.25) == [(1.0, 0.2)] and in_the_way([], [(1.0, 0.2)], 0.25) == [])

check("continues: a rim point CONTINUES_M from the target continues, 0.001 more does not",
      continues([(1.0 + CONTINUES_M, 0.0)], (1.0, 0.0)) and not continues([(1.0 + CONTINUES_M + 0.001, 0.0)], (1.0, 0.0)), CONTINUES_M)


check("continues: a rim point exactly CONTINUES_M from the target (at the origin) continues",
      continues([(CONTINUES_M, 0.0)], (0.0, 0.0)) and not continues([(CONTINUES_M + 0.001, 0.0)], (0.0, 0.0)), CONTINUES_M)


def line(rs, kind, y=0.0):
    return [(r, y, kind) for r in rs]


floor_run = line([0.30, 0.40, 0.50], "floor")
for gap, rim_r in ((RIM_GAP_M - 0.001, 0.50 + RIM_GAP_M - 0.001), (RIM_GAP_M + 0.001, 0.50)):
    rim, below, floor = edge_from_glance([floor_run + line([0.50 + gap], "floor") + line([1.2], "below")], (0.0, 0.0), 0.0)
    check(f"glance: a gap of {gap:.3f} m after the floor's run (limit {RIM_GAP_M}): the rim is at {rim_r:.3f}",
          len(rim) == 1 and abs(rim[0][0] - rim_r) < 1e-9 and len(below) == 1, rim)
rim, below, floor = edge_from_glance([line([0.15, 0.30], "floor") + line([1.2], "below")], (0.0, 0.0), 0.0)
check("glance: a gap of exactly RIM_GAP_M (0.30 - 0.15) does not end the floor's run (wider does): the rim is at 0.30",
      len(rim) == 1 and abs(rim[0][0] - 0.30) < 1e-9, rim)
for n, drop in ((UNSEEN_RIM_MIN - 1, False), (UNSEEN_RIM_MIN, True), (UNSEEN_RIM_MIN + 1, True)):
    rim, below, floor = edge_from_glance([line([0.5 + 0.01 * i for i in range(n)], "below")], (0.0, 0.0), 0.0)
    check(f"glance: {n} below returns and no floor before them: {'a drop at the nearest' if drop else 'not a drop'} (needs {UNSEEN_RIM_MIN})",
          (len(rim) == 1 and abs(rim[0][0] - 0.5) < 1e-9 and len(below) == n - 1) if drop else (rim == [] and below == []), (rim, len(below)))
rim, below, floor = edge_from_glance([line([0.4], "below") + line([0.2, 0.5], "floor")], (0.0, 0.0), 0.0)
check("glance: floor beyond the nearest below return is not before it", len(rim) == 1 and abs(rim[0][0] - 0.2) < 1e-9 and len(floor) == 2, (rim, floor))
rim, below, floor = edge_from_glance([], (0.0, 0.0), 0.0)
check("glance: no frames: no rim, no below, no floor", (rim, below, floor) == ([], [], []))

t = look_targets([(1.0, 0.0), (1.0, 0.2)], 0.0, 0.4)
check("look_targets: beyond_m past each end of what was seen, on the edge's line", [tuple(round(v, 6) for v in p) for p in t] == [(1.0, -0.4), (1.0, 0.6)], t)

print()
print("SIDE DROPS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
