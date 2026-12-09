"""The prior map (RFC-0040 step S1; navcore.mapsource.PriorMap and its resampler) on fixture maps written here (mapfiles.py): a file at the
planner's cell comes through cell for cell with its YAML origin; the anchor places it in the site frame (a shift moves the origin, a yaw turns
the grid onto an axis-aligned one); a coarser cell keeps a thin wall (occupied wins over free over unknown) and an off-lattice ratio covers
what it overlaps; a finer cell repeats each cell; it is a MapSource, not live, answers the same dict at every call and ignores the fault
arguments; its `describe` is what the run records; the file's own refusals (a key outside the subset, a sha256 that is not the pair's, naming
both), a bad anchor and a bad cell are refused; the planner's cost grid reads it. No robot, no simulator, no PIL, no scene reader.
Run: make test-libs, or `uv run python tests/test_prior_map.py` in libs/navcore."""

import atexit
import math
import shutil
import sys
import tempfile
from pathlib import Path

from navcore.grid import CostGrid
from navcore.interfaces import MapSource
from navcore.mapsource import PriorMap, anchor_of, resample
from runfile import gridfile
from runfile.gridfile import GridFileError

from mapfiles import at, write_map

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="prior-map-"))
atexit.register(shutil.rmtree, tmp, True)
IDENT = {"x": 0.0, "y": 0.0, "yaw": 0.0}
A = ["#..?",
     "....",
     "#.#."]                                 # top row first; the grid runs from the bottom row
a_yaml = write_map(tmp / "a", A, 0.05, (1.0, -0.5))

# ---- a file at the planner's cell, the identity anchor ------------------------------------------------------------------------------------
m = PriorMap(a_yaml, IDENT, 0.05)
g = m.grid()
check("a file at the planner's cell comes through cell for cell, at its YAML origin, the bottom row first",
      g == {"res_m": 0.05, "origin": [1.0, -0.5], "width": 4, "height": 3, "cells": "#.#." + "...." + "#..?"}, g)
check("it is a MapSource, not live, prior_map@1", isinstance(m, MapSource) and m.live is False and m.ident == "prior_map@1")
check("it answers the same dict at every call and ignores the fault arguments of a live map",
      m.grid() is g and m.grid(False, (1.0, 0.1, 0.2), True, 7.5) is g)
d = m.describe()
check("it says what it is for the run: prior, the file's path and sha256, the anchor, both cells, the extent in the site frame",
      d == {"mode": "prior", "source": "grid_file", "id": "prior_map@1", "path": str(a_yaml), "sha256": m.file.sha256, "anchor": IDENT,
            "resolution_m": 0.05, "file_resolution_m": 0.05, "extent": [1.0, 1.2, -0.5, -0.35], "frame": "site"}, d)
check("... and the sha256 is the pair's", d["sha256"] == gridfile.read(a_yaml).sha256 and len(d["sha256"]) == 64)
check("the source the goal names is recorded", PriorMap(a_yaml, IDENT, 0.05, source="floor_plan").describe()["source"] == "floor_plan")

# ---- the anchor ---------------------------------------------------------------------------------------------------------------------------
s = PriorMap(a_yaml, {"x": 2.0, "y": 3.0, "yaw": 0.0}, 0.05).grid()
check("a shifting anchor moves the origin and nothing else: (1.0, -0.5) + (2.0, 3.0), the cells as they were",
      s["origin"] == [3.0, 2.5] and s["cells"] == g["cells"] and (s["width"], s["height"]) == (4, 3), s)
check("... and the describe says the anchor and the extent in the site frame",
      PriorMap(a_yaml, {"x": 2.0, "y": 3.0, "yaw": 0.0}, 0.05).describe()["extent"] == [3.0, 3.2, 2.5, 2.65])
one = write_map(tmp / "one", ["#."], 0.05, (0.0, 0.0))
r = PriorMap(one, {"x": 0.0, "y": 0.0, "yaw": math.pi / 2}, 0.05).grid()
check("a quarter turn about the site's origin: the occupied cell (0.025, 0.025) of the file is the site's (-0.025, 0.025), the free one (0.075, 0.025) is (-0.025, 0.075)",
      at(r, -0.025, 0.025) == "#" and at(r, -0.025, 0.075) == "." and at(r, 0.5, 0.5) == "?" and at(r, -0.025, 0.2) == "?", r)
t = PriorMap(one, {"x": 1.0, "y": 2.0, "yaw": math.pi / 2}, 0.05).grid()
check("a quarter turn and a shift: the same two cells at (0.975, 2.025) and (0.975, 2.075)",
      at(t, 0.975, 2.025) == "#" and at(t, 0.975, 2.075) == "." and at(t, 1.0, 2.0) != "#", t)
check("an anchor's yaw under 1e-3 rad is only a shift, as move_grid does the duck's",
      PriorMap(one, {"x": 0.0, "y": 0.0, "yaw": 5e-4}, 0.05).grid()["cells"] == "#.")

# ---- the resampler ------------------------------------------------------------------------------------------------------------------------
fine = write_map(tmp / "fine", ["?#??....", "?#??....", "?#??.?.?", "?#??...."], 0.025, (0.0, 0.0))
c = PriorMap(fine, IDENT, 0.1).grid()
check("a coarser cell keeps a thin wall: 4 x 4 source cells with one column of wall are one occupied target cell, the free block with unknown pixels is free",
      (c["width"], c["height"], c["res_m"], c["cells"]) == (2, 1, 0.1, "#."), c)
unk = write_map(tmp / "unk", ["????....", "????....", "????....", "????...."], 0.025, (0.0, 0.0))
check("a block of unknown stays unknown, free beside it stays free", PriorMap(unk, IDENT, 0.1).grid()["cells"] == "?.")
mixed = write_map(tmp / "mixed", ["?.", ".?"], 0.025, (0.0, 0.0))
check("one free pixel among unknown makes the target cell free: free over unknown", PriorMap(mixed, IDENT, 0.05).grid()["cells"] == ".")
odd = write_map(tmp / "odd", ["..#."], 0.05, (0.0, 0.0))
o = PriorMap(odd, IDENT, 0.04).grid()
check("a ratio that is off the lattice covers what it overlaps: 4 cells of 0.05 are 5 columns and 2 rows of 0.04, the wall (0.10 to 0.15) in columns 2 and 3 only",
      (o["width"], o["height"], o["cells"]) == (5, 2, "..##." + "..##."), o)
up = write_map(tmp / "up", ["#."], 0.1, (0.0, 0.0))
u = PriorMap(up, IDENT, 0.05).grid()
check("a finer cell repeats each cell: 2 cells of 0.1 are 4 x 2 of 0.05", (u["width"], u["height"], u["cells"]) == (4, 2, "##.." + "##.."), u)
direct = resample("#.", 2, 1, 0.1, (0.5, 0.5), 0.05)
check("the resampler keeps the origin: the lattice starts at the file's corner", direct["origin"] == [0.5, 0.5] and direct["cells"] == "##.." + "##..", direct)
big = write_map(tmp / "big", ["." * 60] * 40, 0.05, (0.0, 0.0))
check("a 60 x 40 map at the planner's cell loads as it is (the identity path)", PriorMap(big, IDENT, 0.05).grid()["cells"] == "." * 2400)

# ---- what the planner makes of it ---------------------------------------------------------------------------------------------------------
cost = CostGrid.from_map_grid(g, lethal_m=0.12, inflate_m=0.25)
check("the planner's cost grid reads it: the wall cell is impassable, a point outside the grid is not inside it",
      cost.at(*cost.cell(1.025, -0.475)) == math.inf and not cost.inside(*cost.cell(5.0, 5.0)))

# ---- refusals -----------------------------------------------------------------------------------------------------------------------------
pair = gridfile.read(a_yaml).sha256
check("the right sha256 is accepted", PriorMap(a_yaml, IDENT, 0.05, sha256=pair).file.sha256 == pair)
try:
    PriorMap(a_yaml, IDENT, 0.05, sha256="f" * 64)
    said = None
except GridFileError as exc:
    said = str(exc)
check("a sha256 that is not the pair's is refused naming both", said is not None and pair in said and "f" * 64 in said, said)
try:
    PriorMap(gridfile.read(a_yaml), IDENT, 0.05, sha256="e" * 64)
    said = None
except GridFileError as exc:
    said = str(exc)
check("a file already read is held to the sha256 too: a GridFile whose pair is not the one named is refused, naming both",
      said is not None and pair in said and "e" * 64 in said, said)
bad = write_map(tmp / "bad", A, 0.05, (0.0, 0.0), yaml_extra="colour: red\n")
try:
    PriorMap(bad, IDENT, 0.05)
    said = None
except GridFileError as exc:
    said = str(exc)
check("a key outside the YAML subset is refused naming it", said is not None and "colour" in said, said)
try:
    PriorMap(tmp / "nowhere.yaml", IDENT, 0.05)
    said = None
except GridFileError as exc:
    said = str(exc)
check("a path with no file is refused naming it", said is not None and "nowhere.yaml" in said, said)
for label, anchor in (("none", None), ("no yaw", {"x": 1.0, "y": 2.0}), ("a string", {"x": "1", "y": 0.0, "yaw": 0.0}), ("a bool", {"x": True, "y": 0.0, "yaw": 0.0}),
                      ("infinite", {"x": math.inf, "y": 0.0, "yaw": 0.0}), ("nan", {"x": 0.0, "y": 0.0, "yaw": math.nan}), ("a list", [0, 0, 0])):
    try:
        PriorMap(a_yaml, anchor, 0.05)
        ok = False
    except ValueError as exc:
        ok = "anchor" in str(exc)
    check(f"an anchor that is {label} is refused naming the anchor", ok)
check("anchor_of gives the three numbers as floats", anchor_of({"x": 1, "y": 2, "yaw": 0.5, "by": "hand"}) == (1.0, 2.0, 0.5))
for cell in (0, -0.05, math.nan, "0.05", True):
    try:
        PriorMap(a_yaml, IDENT, cell)
        ok = False
    except ValueError as exc:
        ok = "cell" in str(exc)
    check(f"a planner's cell of {cell!r} is refused", ok)

check("this test loaded no image or YAML library, no scene reader and no robot's package",
      not [n for n in sys.modules if n.split(".")[0] in ("PIL", "pxr", "yaml", "duck_lab", "lego_lab", "nxt_lab")] and "runfile.scenefile" not in sys.modules)

print("test_prior_map", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
