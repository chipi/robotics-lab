"""The core's map sources (RFC-0040 section 3.3, RFC-0038 step 6e, D9): where the planner's grid comes from. The navigator plans on its
map source only; the localisation places the robot. Two live here, the ones that need nothing from a file or a site:

`LiveMap(localisation)`: the grid of a localisation that maps (the duck's mapd), as that plugin gives it, unchanged: its scale and its move
into the belief's frame are the plugin's. `live`: the grid grows while the robot moves.

`FreeBox`: every cell free, over an extent the core is given or computes from the start pose, never from a scene file (ADR-0022): the
fallback when a run names no map and the localisation has none to give. Free, not unknown: unknown ground costs more everywhere and so
changes no route, and a robot with no map has no sensor that turns any of it known. It is not a map of the place, so the run records it as
`free_box` and it is never mistaken for one that was planned on (RFC-0040 Q10). Not `live`: frontiers on it mean nothing.

`PriorMap(file, anchor, res_m)` (RFC-0040 step S1): a map from a file, an occupancy grid (`runfile.gridfile`: PGM + YAML), read once, resampled
once to the planner's cell `res_m` and placed in the site frame by the anchor, then the same dict at every call. Not `live`: nothing in the
run changes it, so a prior wall stays a wall (RFC-0040 3.3, no prior plus live in v1).

The anchor is the pose `{x, y, yaw}` of the file's frame (the frame its YAML `origin` is given in) in the site frame: a point (px, py) of
the file is the site's anchor ∘ (px, py), so the identity anchor leaves the map where its file puts it, and the YAML's origin stays the
lower-left pixel's place. A yaw turns the grid onto an axis-aligned one as `frames.move_grid` does the duck's; a shift moves the origin only.

The resampler: a source cell covers the target cells it overlaps, and the strongest state wins there (occupied over free over unknown), so
a thin wall survives a coarser cell and a free cell is never taken from a wall. The target lattice starts at the file's origin, so a file at the
planner's cell comes through cell for cell.
"""

import math
from pathlib import Path
from typing import Callable

from navcore.frames import move_grid
from navcore.interfaces import Localisation
from navcore.universal import CELL
from runfile import gridfile
from runfile.gridfile import GridFile

EPS = 1e-9      # a cell edge that is a rounding error off a lattice line is on it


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


def anchor_of(anchor) -> tuple:
    """(x, y, yaw) of a goal's map anchor, ValueError naming what is wrong: three finite numbers, metres and radians."""
    if not isinstance(anchor, dict) or not all(isinstance(anchor.get(k), (int, float)) and not isinstance(anchor.get(k), bool)
                                               and math.isfinite(anchor[k]) for k in ("x", "y", "yaw")):
        raise ValueError(f"the map's anchor is {{x, y, yaw}}: where the file's frame stands in the site's, metres and radians, all finite numbers, not {anchor!r}")
    return float(anchor["x"]), float(anchor["y"]), float(anchor["yaw"])


RANK = {"?": 0, ".": 1, "#": 2}
BY_RANK = bytes.maketrans(bytes([0, 1, 2]), b"?.#")


def resample(cells: str, width: int, height: int, res_m: float, origin: tuple, to_m: float) -> dict:
    """A grid (cells row-major from the lowest y, `res_m` a cell, `origin` the low corner of cell (0, 0)) as the grid of cell `to_m` on the
    lattice from the same corner: each source cell gives its state to every target cell it overlaps and the strongest state a target cell
    is given stays (occupied, then free, then unknown). Equal cells come through as they were."""
    if res_m <= 0 or to_m <= 0:
        raise ValueError(f"a cell above 0 m, not {res_m} and {to_m}")
    if abs(res_m - to_m) < EPS:
        return {"res_m": to_m, "origin": [origin[0], origin[1]], "width": width, "height": height, "cells": cells}
    k = res_m / to_m
    nw, nh = max(1, math.ceil(width * k - EPS)), max(1, math.ceil(height * k - EPS))

    def spans(n: int, limit: int) -> list:
        out = []
        for i in range(n):
            lo = math.floor(i * k + EPS)
            out.append((lo, min(limit, max(lo + 1, math.ceil((i + 1) * k - EPS)))))
        return out

    xs, ys = spans(width, nw), spans(height, nh)
    out = bytearray(nw * nh)
    for j in range(height):
        row = cells[j * width:(j + 1) * width]
        y0, y1 = ys[j]
        for i, c in enumerate(row):
            r = RANK[c]
            if not r:
                continue
            x0, x1 = xs[i]
            for ty in range(y0, y1):
                base = ty * nw
                for tx in range(x0, x1):
                    if out[base + tx] < r:
                        out[base + tx] = r
    return {"res_m": to_m, "origin": [origin[0], origin[1]], "width": nw, "height": nh, "cells": out.translate(BY_RANK).decode("ascii")}


class PriorMap:
    ident = "prior_map@1"
    live = False

    def __init__(self, file, anchor: dict, res_m: float, sha256: str | None = None, source: str = "grid_file"):
        """`file`: a path to the grid file's YAML, or a `GridFile` already read (and checked: the navigator reads it once). `anchor`: where the
        file's frame stands in the site's (`anchor_of`). `res_m`: the planner's cell, the profile's. `sha256`: the pair's, which a path's
        read must match (GridFileError naming both otherwise). `source`: what the file is, as the goal names it, recorded."""
        self.file: GridFile = file if isinstance(file, GridFile) else gridfile.read(Path(file), sha256)
        if sha256 is not None and self.file.sha256 != sha256:
            raise gridfile.GridFileError(f"{self.file.yaml_path}: the pair's sha256 is {self.file.sha256}, the goal names {sha256}")
        self.anchor = anchor_of(anchor)
        if isinstance(res_m, bool) or not isinstance(res_m, (int, float)) or not math.isfinite(res_m) or res_m <= 0:
            raise ValueError(f"the planner's cell is a number above 0 m, not {res_m!r}")
        self.res_m, self.source = float(res_m), source
        f = self.file
        self._grid = move_grid(resample(f.cells, f.width, f.height, f.resolution_m, f.origin, self.res_m), self.anchor)

    def describe(self) -> dict:
        g = self._grid
        x0, y0 = g["origin"]
        return {"mode": "scene" if self.source == "scene" else "prior", "source": self.source, "id": self.ident, "path": str(self.file.yaml_path), "sha256": self.file.sha256,
                "anchor": dict(zip(("x", "y", "yaw"), self.anchor)), "resolution_m": self.res_m, "file_resolution_m": self.file.resolution_m,
                "extent": [round(v, 3) for v in (x0, x0 + g["width"] * g["res_m"], y0, y0 + g["height"] * g["res_m"])], "frame": "site"}

    def grid(self, frames_on: bool = True, fault=None, fault_grid: bool = False, t0: float = 0.0) -> dict:
        return self._grid
