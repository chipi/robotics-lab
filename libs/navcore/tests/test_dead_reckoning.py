"""dead_reckoning@1 on numbers (RFC-0038 step 9; no robot): the pose from the odometry, `place`, and that it draws no map (step 6e: the grid
and the scene read it once had are gone; the core's free box is tested in libs/navcore/tests/test_mapsource.py). Run: make test-lego, or
`uv run python tests/test_dead_reckoning.py` in libs/navcore."""

import ast
import inspect
import math
import sys

from navcore.plugins import dead_reckoning
from navcore.plugins.dead_reckoning import DeadReckoning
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

# ---- it draws no map: the core's map source is the planner's (RFC-0038 D9) ------------------------------------------------------------------
check("it draws no map: live_map is False, grid is None (not a method), no map service named",
      d.live_map is False and d.grid is None and d.source is None and not hasattr(DeadReckoning, "grid") and not hasattr(DeadReckoning, "bounds"))
for kw in ("extent", "scene", "res_m"):
    try:
        DeadReckoning(NXT, **{kw: 1})
        check(f"the grid's setting `{kw}` is gone from the constructor", False)
    except TypeError:
        check(f"the grid's setting `{kw}` is gone from the constructor", True)
imported = {a.name for n in ast.walk(ast.parse(inspect.getsource(dead_reckoning))) if isinstance(n, ast.Import) for a in n.names}
imported |= {f"{n.module}.{a.name}" for n in ast.walk(ast.parse(inspect.getsource(dead_reckoning))) if isinstance(n, ast.ImportFrom) for a in n.names}
check("the module reads no scene file: it imports nothing of runfile.scenefile, nor does the plugin's process load it",
      not [m for m in imported if "scenefile" in m] and "runfile.scenefile" not in sys.modules, sorted(imported))

# ---- the rest of the Protocol: nothing to wait for, nothing to correct by ------------------------------------------------------------------------
check("settle returns at once, true, and sends no hold", d.settle(lambda: (_ for _ in ()).throw(AssertionError("held")), 5.0, 0.1) is True)
d.commanded(0.2, 0.5)
step = d.nudge(0.1, 0.0)
check("commanded changes nothing; nudge moves the belief by the correction", close(step, (0.1, 0.0)), step)

finish("DEAD RECKONING")
