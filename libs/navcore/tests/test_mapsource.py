"""The core's map sources (RFC-0038 step 6e, D9; RFC-0040 section 3.3, Q10): `LiveMap` adapts a localisation that draws a map and passes its
arguments and its dict through; `FreeBox` is all free over an extent that is the site's or a square round the start pose, fixed at the first
use, never read from a scene file; `free_box_of` takes its side from the profile and refuses a profile that has none. Run in navcore's own
environment (make test-libs); the navigator's choice between them is held by robots/duck/tests/test_navigator_construction.py (the duck's
mapd is planned on as a LiveMap) and libs/navcore/tests/test_core_nxt.py (the NXT's free box, a prior-map stub). No robot, no simulator."""

import math
import sys
import types

from navcore.grid import CostGrid
from navcore.interfaces import Localisation, MapSource
from navcore.mapsource import FREE_BOX_KEY, FreeBox, LiveMap, free_box_of

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


GRID = {"res_m": 0.05, "origin": [1.0, 2.0], "width": 2, "height": 1, "cells": ".#"}


class Mapping:
    """A localisation that draws a map: records what `grid` was asked, hands back one dict."""
    name, live_map = "mapper", True

    def __init__(self):
        self.asked = []

    def grid(self, frames_on=True, fault=None, fault_grid=False, t0=0.0):
        self.asked.append((frames_on, fault, fault_grid, t0))
        return GRID


class Placing:
    name, live_map, grid = "placer", False, None


# ---- LiveMap ----------------------------------------------------------------------------------------------------------------------------
m = Mapping()
live = LiveMap(m)
got = live.grid(False, (1.0, 0.1, 0.2), True, 7.5)
check("LiveMap is a MapSource, live, and says what it is", isinstance(live, MapSource) and live.live is True and live.ident == "live_map@1"
      and live.describe() == {"mode": "live", "source": "mapper", "id": "live_map@1"}, live.describe())
check("its grid is the localisation's, the arguments passed as given and the dict as it came (scale and frame are the plugin's)",
      got is GRID and m.asked == [(False, (1.0, 0.1, 0.2), True, 7.5)], m.asked)
live.grid()
check("... with the defaults the navigator's seam has (frames on, no fault, grid not faulted, t0 0)", m.asked[-1] == (True, None, False, 0.0), m.asked)
try:
    LiveMap(Placing())
    check("a localisation that draws no map is not adapted: refused, naming it", False)
except ValueError as exc:
    check("a localisation that draws no map is not adapted: refused, naming it", "placer" in str(exc) and "live_map" in str(exc), exc)

# ---- FreeBox ----------------------------------------------------------------------------------------------------------------------------
at = [(1.5, -0.5, 0.3)]
box = FreeBox(8.0, 0.05, lambda: at[0])
check("FreeBox is a MapSource, not live, free_box@1", isinstance(box, MapSource) and box.live is False and box.ident == "free_box@1")
g = box.grid()
check("the extent is a square of the given side round the start pose: (-2.5, 5.5, -4.5, 3.5) for 8 m round (1.5, -0.5)", box.extent() == (-2.5, 5.5, -4.5, 3.5), box.extent())
check("the grid is the extent in cells of the planner's: origin at the low corner, 160 x 160, every cell free",
      g["res_m"] == 0.05 and g["origin"] == [-2.5, -4.5] and (g["width"], g["height"]) == (160, 160) and len(g["cells"]) == 160 * 160 and set(g["cells"]) == {"."}, (g["origin"], g["width"]))
at[0] = (3.0, 3.0, 0.0)
check("the extent is fixed at the first use: a robot that has moved is not followed, the box stays where it was",
      box.extent() == (-2.5, 5.5, -4.5, 3.5) and box.grid()["origin"] == [-2.5, -4.5])
check("it says what it is, for the run: mode free_box, the extent, the cell, the frame the belief's",
      box.describe() == {"mode": "free_box", "source": "free_box@1", "extent": [-2.5, 5.5, -4.5, 3.5], "resolution_m": 0.05, "frame": "belief"}, box.describe())
check("the fault arguments of a live map are ignored", box.grid(frames_on=False, fault=(1.0, 1.0, 1.0), fault_grid=True) == box.grid())
cost = CostGrid.from_map_grid(g, lethal_m=0.12, inflate_m=0.25)
blocked = cost.with_blocked([(1.0, 1.0)])
check("the planner's cost grid: free inside, impassable outside, and a remembered point blocks its cell and rings it",
      cost.at(*cost.cell(0.0, 0.0)) == 1.0 and cost.at(*cost.cell(6.0, 0.0)) == math.inf and not cost.inside(*cost.cell(6.0, 0.0))
      and blocked.at(*blocked.cell(1.0, 1.0)) == math.inf and blocked.at(*blocked.cell(3.0, -2.0)) == 1.0 and blocked.at(*blocked.cell(1.1, 1.0)) > 1.0)
odd = FreeBox(1.03, 0.1, lambda: (0.515, 0.515, 0.0)).grid()
check("a side that is not a whole number of cells is covered, not cut: 1.03 m at 0.1 is 11 cells square",
      odd["width"] == odd["height"] == 11 and len(odd["cells"]) == 121, odd["width"])
site = FreeBox(8.0, 0.05, lambda: (9.0, 9.0, 0.0), site_extent=(-4.0, 4.0, -3.0, 3.0))
check("the site's extent, when a site has one, is the extent and the pose does not matter (the seam S1 fills); its frame is the site's",
      site.extent() == (-4.0, 4.0, -3.0, 3.0) and site.grid()["origin"] == [-4.0, -3.0] and (site.grid()["width"], site.grid()["height"]) == (160, 120)
      and site.describe()["frame"] == "site" and site.describe()["extent"] == [-4.0, 4.0, -3.0, 3.0], site.describe())
try:
    FreeBox(8.0, 0.05, lambda: None).grid()
    check("a robot with no pose has no start pose to put the square round: refused", False)
except ValueError as exc:
    check("a robot with no pose has no start pose to put the square round: refused", "no pose" in str(exc), exc)
for bad in ({"side_m": 0.0, "res_m": 0.05}, {"side_m": 8.0, "res_m": 0.0}, {"side_m": 8.0, "res_m": 0.05, "site_extent": (1.0, 0.0, 0.0, 1.0)}):
    try:
        FreeBox(pose=lambda: None, **bad)
        check(f"refused: {bad}", False)
    except ValueError:
        check(f"refused: {bad}", True)

# ---- free_box_of ------------------------------------------------------------------------------------------------------------------------
class Profile(dict):
    def get(self, path, default=None):
        node = self
        for part in path.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node


p = Profile({"id": "a-robot", "localisation": {"grid_res_m": 0.1, "free_box_m": 6.0}})
fb = free_box_of(p, lambda: (0.0, 0.0, 0.0))
check("the box is the profile's side in the profile's cell", fb.side_m == 6.0 and fb.res_m == 0.1 and fb.extent() == (-3.0, 3.0, -3.0, 3.0), fb.extent())
for label, loc in (("has none", {"grid_res_m": 0.1}), ("has it as a string", {"grid_res_m": 0.1, "free_box_m": "6"}), ("has it true", {"grid_res_m": 0.1, "free_box_m": True})):
    try:
        free_box_of(Profile({"id": "a-robot", "localisation": loc}), lambda: None)
        check(f"a profile that {label} is refused, naming the key and the robot", False)
    except LookupError as exc:
        check(f"a profile that {label} is refused, naming the key and the robot", FREE_BOX_KEY in str(exc) and "a-robot" in str(exc), exc)
check("a Localisation Protocol declares live_map and grid, and a MapSource's members are there",
      {"live_map", "grid"} <= Localisation.__protocol_attrs__ and {"ident", "live", "describe", "grid"} <= MapSource.__protocol_attrs__)
check("this test loaded no scene reader and no robot's package", "runfile.scenefile" not in sys.modules and not [m for m in sys.modules if m.startswith(("duck_lab", "lego_lab", "nxt_lab"))])

print("test_mapsource", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
