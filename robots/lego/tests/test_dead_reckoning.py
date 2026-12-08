"""dead_reckoning@1 on numbers (RFC-0038 step 9; no robot): the pose from the odometry, `place`, the bounded grid (its bounds, its cells,
never EmptyMap, the planner's cost grid from it with the navigator's remembered points). Run: make test-lego, or
`uv run python tests/test_dead_reckoning.py` in robots/lego."""

import math

from navcore.grid import CostGrid, EmptyMap

from lego_lab.dead_reckoning import DeadReckoning
from support import check, finish, profile

NXT = profile("nxt")


def close(a, b, tol=1e-9):
    return a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


d = DeadReckoning(NXT)
check("name, version, ident, scale 1, no speed table, nothing seen, no stationary mapping",
      (d.name, d.version, d.ident, d.scale, d.by_speed, d.seen, d.needs_stationary()) == ("dead_reckoning", 1, "dead_reckoning@1", 1.0, [], None, False))
check("no pose before any odometry, and a fix with none says so", d.pose() is None and d.fix(lambda **kw: None) is False)

# ---- the pose is the odometry (the map is the odometry's frame until placed) --------------------------------------------------------------
d.on_odom(1_000_000, (0.0, 0.0, 0.0))
d.on_odom(2_000_000, (0.30, 0.10, 0.5))
check("a fix takes the newest odometry as the pose: the map is the odometry's frame before a placement",
      d.fix(lambda **kw: None) and close(d.pose(), (0.30, 0.10, 0.5)), d.pose())
check("to_map of an odometry pose is that pose in the map", close(d.to_map((1.0, -1.0, 0.25)), (1.0, -1.0, 0.25)))
check("the belief's frame is not parted from the source's: no delta beyond the identity", d.frame_delta() is None or close(d.frame_delta(), (0, 0, 0)), d.frame_delta())

# ---- place: the robot stands at a site pose now ---------------------------------------------------------------------------------------------
frame = d.place((2.0, 1.0, math.pi / 2))
check("place puts the robot at the given pose now: the pose is the placement", close(d.pose(), (2.0, 1.0, math.pi / 2), 1e-9), d.pose())
d.on_odom(3_000_000, (0.30 + 0.20 * math.cos(0.5), 0.10 + 0.20 * math.sin(0.5), 0.5))      # 0.20 m straight on, in the robot's heading
d.fix(lambda **kw: None)
check("after a placement facing +y, 0.20 m ahead in the robot's own heading is 0.20 m up the map: (2.0, 1.2)", close(d.pose(), (2.0, 1.2, math.pi / 2), 1e-9), d.pose())
d.on_odom(4_000_000, (0.30 + 0.20 * math.cos(0.5), 0.10 + 0.20 * math.sin(0.5), 0.5 + 0.3))
d.fix(lambda **kw: None)
check("a turn left of 0.3 rad on the spot turns the pose left by 0.3 rad (counter-clockwise positive), the position unchanged",
      close(d.pose(), (2.0, 1.2, math.pi / 2 + 0.3), 1e-9), d.pose())
check("place returns the frame change it made (the site against the odometry's origin) and to_map uses it",
      len(frame) == 3 and close(d.to_map((0.30, 0.10, 0.5)), (2.0, 1.0, math.pi / 2), 1e-9), frame)
fresh = DeadReckoning(NXT)
fresh.on_odom(1, (0.0, 0.0, 0.0))
fresh.place((-1.0, 0.5, 0.0))
check("placed at the odometry's origin: the frame is the pose itself", close(fresh.frame, (-1.0, 0.5, 0.0)) and close(fresh.pose(), (-1.0, 0.5, 0.0)))
early = DeadReckoning(NXT)
check("placed before any odometry: the odometry is taken to start at the robot, the frame is the pose",
      close(early.place((1.0, 1.0, 0.0)), (1.0, 1.0, 0.0)))

# ---- the grid: the site's extent, free, bounded, never EmptyMap -----------------------------------------------------------------------------------
site = DeadReckoning(NXT, extent=(-4.0, 4.0, -3.0, 3.0), res_m=0.05)
try:
    g = site.grid()
    cost = CostGrid.from_map_grid(g, lethal_m=0.12, inflate_m=0.25)
    built = True
except EmptyMap as exc:
    built = False
check("the planner builds its cost grid from the plugin's grid: never EmptyMap", built)
if not built:
    finish("DEAD RECKONING")
check("the grid covers the extent: origin at its low corner, width and height in cells of res_m",
      g["res_m"] == 0.05 and g["origin"] == [-4.0, -3.0] and (g["width"], g["height"]) == (160, 120) and len(g["cells"]) == 160 * 120, (g["origin"], g["width"], g["height"]))
check("every cell inside is free, none occupied and none unknown", set(g["cells"]) == {"."})
check("the cost grid is free inside the extent and impassable outside it",
      cost.inside(*cost.cell(0.0, 0.0)) and cost.at(*cost.cell(0.0, 0.0)) == 1.0 and not cost.inside(*cost.cell(4.5, 0.0)) and cost.at(*cost.cell(4.5, 0.0)) == math.inf)
blocked = cost.with_blocked([(1.0, 1.0)])
check("a remembered obstacle point (the navigator's, fed by the range plugin) blocks its cell and rings it; the rest stays free",
      blocked.at(*blocked.cell(1.0, 1.0)) == math.inf and blocked.at(*blocked.cell(3.0, -2.0)) == 1.0 and blocked.at(*blocked.cell(1.1, 1.0)) > 1.0)
odd = DeadReckoning(NXT, extent=(0.0, 1.03, 0.0, 0.5), res_m=0.1).grid()
check("an extent that is not a whole number of cells is covered, not cut: 1.03 m at 0.1 is 11 cells", odd["width"] == 11 and odd["height"] == 5 and len(odd["cells"]) == 55, odd)
check("the grid is the same before any odometry, and with frames on or off, a fault or not (nothing here is displaced)",
      site.grid(frames_on=False, fault=(1.0, 1.0, 1.0), fault_grid=True)["origin"] == [-4.0, -3.0])
default = DeadReckoning(NXT).grid()
check("the default extent is the apartment scene's bounds (-4, 4, -3, 3), the default cell the duck's 0.05",
      default["origin"] == [-4.0, -3.0] and default["res_m"] == 0.05 and default["width"] == 160)
celled = profile("nxt")
celled.data["localisation"]["grid_res_m"] = 0.1
check("the cell is the profile's localisation.grid_res_m (the planner's cell, D14), not a constant here", DeadReckoning(celled).res_m == 0.1
      and DeadReckoning(celled, res_m=0.2).res_m == 0.2 and DeadReckoning().res_m == 0.05)
del celled.data["localisation"]["grid_res_m"]
try:
    DeadReckoning(celled)
    check("a profile with no planner's cell is refused, naming it", False)
except LookupError as exc:
    check("a profile with no planner's cell is refused, naming it", "localisation.grid_res_m" in str(exc), exc)
for bad in ({"extent": (1.0, 0.0, 0.0, 1.0)}, {"res_m": 0.0}):
    try:
        DeadReckoning(NXT, **bad)
        check(f"refused: {bad}", False)
    except ValueError:
        check(f"refused: {bad}", True)

# ---- the rest of the Protocol: nothing to wait for, nothing to correct by ------------------------------------------------------------------------
check("settle returns at once, true, and sends no hold", d.settle(lambda: (_ for _ in ()).throw(AssertionError("held")), 5.0, 0.1) is True)
d.commanded(0.2, 0.5)
step = d.nudge(0.1, 0.0)
check("commanded changes nothing; nudge moves the belief by the correction", close(step, (0.1, 0.0)), step)

finish("DEAD RECKONING")
