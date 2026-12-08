"""The core's map sources (RFC-0040 section 3.3, RFC-0038 step 6e, D9): where the planner's grid comes from. The navigator plans on its
map source only; the localisation places the robot. Two live here, the ones that need nothing from a file or a site:

`LiveMap(localisation)`: the grid of a localisation that maps (the duck's mapd), as that plugin gives it, unchanged: its scale and its move
into the belief's frame are the plugin's. `live`: the grid grows while the robot moves.

`FreeBox`: every cell free, over an extent the core is given or computes from the start pose, never from a scene file (ADR-0022): the
fallback when a run names no map and the localisation has none to give. Free, not unknown: unknown ground costs more everywhere and so
changes no route, and a robot with no map has no sensor that turns any of it known. It is not a map of the place, so the run records it as
`free_box` and it is never mistaken for one that was planned on (RFC-0040 Q10). Not `live`: frontiers on it mean nothing.
"""

import math
from typing import Callable

from navcore.interfaces import Localisation
from navcore.universal import CELL


class LiveMap:
    ident = "live_map@1"
    live = True

    def __init__(self, localisation: Localisation):
        if not localisation.live_map:
            raise ValueError(f"the {localisation.name} localisation declares no live map (live_map is False): there is no grid to adapt")
        self.localisation = localisation

    def describe(self) -> dict:
        return {"mode": "live", "source": self.localisation.name, "id": self.ident}

    def grid(self, frames_on: bool = True, fault=None, fault_grid: bool = False, t0: float = 0.0) -> dict:
        return self.localisation.grid(frames_on, fault, fault_grid, t0)


class FreeBox:
    ident = "free_box@1"
    live = False

    def __init__(self, side_m: float, res_m: float, pose: Callable, site_extent: tuple | None = None):
        """`side_m`: the square's side, the profile's. `res_m`: the planner's cell. `pose`: the belief's pose (x, y, yaw) or None.
        `site_extent`: the site's (x0, x1, y0, y1) when the site has one, which then is the extent; no site concept exists in the code
        yet, so the navigator gives None and the square is the only branch built (RFC-0040 S1 gives the site's)."""
        if side_m <= 0 or res_m <= 0:
            raise ValueError(f"the free box needs a side and a cell above 0, not {side_m} and {res_m}")
        if site_extent is not None and not (site_extent[0] < site_extent[1] and site_extent[2] < site_extent[3]):
            raise ValueError(f"site_extent is (x0, x1, y0, y1) with x0 < x1 and y0 < y1, not {site_extent}")
        self.side_m, self.res_m, self.pose, self.site_extent = side_m, res_m, pose, site_extent
        self._extent = None

    def extent(self) -> tuple:
        """(x0, x1, y0, y1) in the belief's frame, fixed at the first call: the site's, else the square round the pose then (the start
        pose: a navigator serves one goal, which is placed before it plans). A box that moved with the robot would never be left."""
        if self._extent is None:
            if self.site_extent is not None:
                self._extent = tuple(self.site_extent)
            else:
                at = self.pose()
                if at is None:
                    raise ValueError("the free box is a square round the start pose and the robot has no pose yet")
                h = self.side_m / 2
                self._extent = (at[0] - h, at[0] + h, at[1] - h, at[1] + h)
        return self._extent

    def describe(self) -> dict:
        x0, x1, y0, y1 = self.extent()
        return {"mode": "free_box", "source": self.ident, "extent": [round(v, 3) for v in (x0, x1, y0, y1)], "resolution_m": self.res_m,
                "frame": "site" if self.site_extent is not None else "belief"}

    def grid(self, frames_on: bool = True, fault=None, fault_grid: bool = False, t0: float = 0.0) -> dict:
        x0, x1, y0, y1 = self.extent()
        w, h = math.ceil((x1 - x0) / self.res_m - 1e-9), math.ceil((y1 - y0) / self.res_m - 1e-9)
        return {"res_m": self.res_m, "origin": [x0, y0], "width": w, "height": h, "cells": "." * (w * h)}


FREE_BOX_KEY = "localisation.free_box_m"


def free_box_of(profile, pose: Callable) -> FreeBox:
    """The free box a robot's profile asks for: a square of `localisation.free_box_m` on a side, in the planner's cell
    (`localisation.grid_res_m`). A robot whose localisation draws no map and whose profile has no such number is refused, naming it:
    the extent is never taken from a scene file, so there is no default."""
    side = profile.get(FREE_BOX_KEY)       # by a name, not a literal: these keys are the core's (the planner's cell is universal, D14), test_capability_keys
    if isinstance(side, bool) or not isinstance(side, (int, float)):
        raise LookupError(f"the profile of {profile.get('id', '?')} has no number at {FREE_BOX_KEY}: its localisation draws no map, so the "
                          f"navigator plans on an all-free square round the start pose (RFC-0040 Q10) and the profile gives its side; a robot "
                          f"that has not measured it carries an assumed number, marked `measured: \"assumed\"` with a `why`")
    return FreeBox(float(side), float(profile.get(CELL)), pose)
