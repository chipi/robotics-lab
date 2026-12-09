"""The simulator scene as a map (RFC-0040 3.2.4 with the operator's Q3, step S2; runfile/scenemap.py): what is occupied (a box in the robot's band, a
box below the floor, a drop hazard, each with its yaw), what is free (the rest of the bounds), what is not (a box over the robot's head; a touch
along a cell's edge), the grid's extent and origin, a thin wall at a coarse cell, the pair written for the reader (the same bytes for the same
scene, the same cells read back, a different robot's band a different map), a box that is not a box refused, and the repository's apartment:
its walls, its door gap, its stairs, and the start and goal the NXT's e2e test uses. Standard library only, no robot's package.
Run: cd libs/runfile && uv run python tests/test_scenemap.py"""

import atexit
import copy
import json
import math
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import gridfile, scenefile, scenemap
from runfile.scenefile import SceneError

check = Checks("SCENE MAP")
tmp = Path(tempfile.mkdtemp(prefix="scenemap-"))
atexit.register(shutil.rmtree, tmp, True)

H = 0.12
BOX = {"name": "crate", "cx": 0.5, "cy": 0.5, "z0": 0.0, "z1": 0.3, "hx": 0.1, "hy": 0.1, "yaw": 0.0}
ROOM = {"id": "room", "name": "One room", "kind": "test", "frame": "world", "bounds": [-1.0, 1.0, -1.0, 1.0], "boxes": [],
        "hazards": [], "rooms": [{"name": "room", "x0": -1.0, "x1": 1.0, "y0": -1.0, "y1": 1.0}]}


def scene(boxes=(), hazards=(), **kw):
    return scenefile.from_dict({**ROOM, "boxes": list(boxes), "hazards": list(hazards), **kw})


def at(g: dict, x: float, y: float) -> str:
    i, j = math.floor((x - g["origin"][0]) / g["res_m"] + 1e-9), math.floor((y - g["origin"][1]) / g["res_m"] + 1e-9)
    return g["cells"][j * g["width"] + i] if 0 <= i < g["width"] and 0 <= j < g["height"] else "?"


def count(g: dict) -> int:
    return g["cells"].count("#")


empty = scenemap.to_grid(scene(), 0.05, H)
check("an empty scene: the bounds' box from their low corner, every cell free, none unknown",
      (empty["width"], empty["height"], empty["origin"], empty["res_m"]) == (40, 40, [-1.0, -1.0], 0.05) and set(empty["cells"]) == {"."},
      (empty["width"], empty["height"], empty["origin"]))
check("bounds that are not a multiple of the cell round up", scenemap.to_grid(scene(bounds=[-1.0, 1.02, -1.0, 1.0]), 0.05, H)["width"] == 41)

crate = scenemap.to_grid(scene([BOX]), 0.05, H)
check("a box in the band is occupied over the cells it covers: 0.4 to 0.6 is four cells a side, and not the cell beside",
      count(crate) == 16 and at(crate, 0.5, 0.5) == "#" and at(crate, 0.41, 0.41) == "#" and at(crate, 0.59, 0.59) == "#"
      and at(crate, 0.37, 0.5) == "." and at(crate, 0.63, 0.5) == "." and at(crate, 0.5, 0.63) == ".", count(crate))
check("a touch along an edge is not an overlap: a box ending on a cell's edge does not close the next cell (0.40 is a cell's edge)",
      at(crate, 0.38, 0.5) == "." and at(crate, 0.62, 0.5) == ".")

for name, box, occupied in (
        ("a box whose top is above the floor and whose foot is under the robot's height", {**BOX, "z0": 0.0, "z1": 0.02}, True),
        ("a box standing on the floor, as tall as the robot", {**BOX, "z0": 0.0, "z1": H}, True),
        ("a box that starts just under the robot's height (a table top 0.119 up)", {**BOX, "z0": 0.119, "z1": 0.2}, True),
        ("a box that starts at the robot's height: overhead, not an obstacle (a shelf)", {**BOX, "z0": H, "z1": 0.5}, False),
        ("a box well over the robot's head", {**BOX, "z0": 0.5, "z1": 1.6}, False),
        ("a box below the floor: the stairs, a drop (Q3)", {**BOX, "z0": -0.4, "z1": -0.2}, True),
        ("a box whose top is the floor's: below it, a drop", {**BOX, "z0": -0.4, "z1": 0.0}, True),
        ("a box that crosses the floor: in the band", {**BOX, "z0": -0.1, "z1": 0.1}, True)):
    g = scenemap.to_grid(scene([box]), 0.05, H)
    check(f"the band: {name}: {'occupied' if occupied else 'left out'}", (count(g) == 16) is occupied and (count(g) in (0, 16)), count(g))
tall = scenemap.to_grid(scene([{**BOX, "z0": H, "z1": 0.5}]), 0.05, 0.3)
check("the band is the robot's: the same shelf is an obstacle to a robot 0.3 m tall", count(tall) == 16, count(tall))

pit = scenemap.to_grid(scene(hazards=[{"name": "pit", "kind": "drop", "x0": -0.5, "x1": -0.2, "y0": -0.5, "y1": 0.0, "yaw": 0.0, "depth": 0.4}]), 0.05, H)
check("a drop hazard is occupied (Q3): 0.3 by 0.5 m is 6 by 10 cells, in the scene's world frame",
      count(pit) == 60 and at(pit, -0.35, -0.25) == "#" and at(pit, -0.1, -0.25) == "." and at(pit, -0.35, 0.05) == ".", count(pit))
stairs = [{"name": f"s{i}", "cx": 0.0, "cy": -0.5 + 0.1 * i, "z0": -0.2 * (i + 1), "z1": -0.2 * i - 0.05, "hx": 0.2, "hy": 0.05, "yaw": 0.0} for i in range(4)]
g = scenemap.to_grid(scene(stairs), 0.05, H)
check("a flight of steps below the floor is occupied whole: each box's cells (8 by 2 each, four boxes: 64)", count(g) == 64, count(g))

diamond = scenemap.to_grid(scene([{**BOX, "cx": 0.0, "cy": 0.0, "hx": 0.3, "hy": 0.3, "yaw": math.pi / 4}]), 0.05, H)
check("a box with a yaw is occupied by its turned footprint: a square of half side 0.3 turned 45 degrees reaches 0.42 on the axes and "
      "leaves its corners' cells free",
      at(diamond, 0.0, 0.0) == "#" and at(diamond, 0.40, 0.01) == "#" and at(diamond, 0.0, -0.40) == "#" and at(diamond, 0.33, 0.33) == "."
      and at(diamond, 0.46, 0.01) == "." and 0.36 < count(diamond) * 0.0025 < 0.50, (count(diamond) * 0.0025))
quarter = scenemap.to_grid(scene([{**BOX, "cx": 0.0, "cy": 0.0, "hx": 0.3, "hy": 0.1, "yaw": math.pi / 2}]), 0.05, H)
check("a yaw of a quarter turn swaps the sides: 0.2 wide and 0.6 high", at(quarter, 0.0, 0.28) == "#" and at(quarter, 0.28, 0.0) == "."
      and at(quarter, 0.0, -0.28) == "#", count(quarter))

thin = [{"name": "wall", "cx": 0.0, "cy": 0.025, "z0": 0.0, "z1": 1.6, "hx": 0.5, "hy": 0.01, "yaw": 0.0}]
fine, coarse = scenemap.to_grid(scene(thin), 0.05, H), scenemap.to_grid(scene(thin), 0.2, H)
check("a thin wall (2 cm) is still a wall at the planner's cell (one row of 20) and at a coarser one (one row of 6)",
      count(fine) == 20 and count(coarse) == 6 and all(at(coarse, x, 0.1) == "#" for x in (-0.45, 0.0, 0.45)), (count(fine), count(coarse)))
out = scenemap.to_grid(scene([{**BOX, "cx": 1.0, "cy": 0.0}]), 0.05, H)
check("a box half outside the bounds fills only its cells inside; one wholly outside fills none", count(out) == 8
      and count(scenemap.to_grid(scene([{**BOX, "cx": 3.0}]), 0.05, H)) == 0, count(out))

path = scenemap.write(scene([BOX], [{"name": "pit", "kind": "drop", "x0": -0.5, "x1": -0.2, "y0": -0.5, "y1": 0.0, "depth": 0.4}]), tmp / "a", 0.05, H)
g = gridfile.read(path)
expect = scenemap.to_grid(scene([BOX], [{"name": "pit", "kind": "drop", "x0": -0.5, "x1": -0.2, "y0": -0.5, "y1": 0.0, "depth": 0.4}]), 0.05, H)
check("write: the pair the reader takes, named for the scene, and what it reads is the grid, cell for cell, at its origin and cell",
      path == tmp / "a" / "room.yaml" and g.cells == expect["cells"] and (g.width, g.height) == (40, 40) and g.origin == (-1.0, -1.0)
      and g.resolution_m == 0.05, (path, g.origin))
again = scenemap.write(scene([BOX], [{"name": "pit", "kind": "drop", "x0": -0.5, "x1": -0.2, "y0": -0.5, "y1": 0.0, "depth": 0.4}]), tmp / "b", 0.05, H)
check("the same scene, cell and height are the same pair, byte for byte: one sha256", gridfile.read(again).sha256 == g.sha256)
check("a different cell is a different pair", gridfile.read(scenemap.write(scene([BOX]), tmp / "c", 0.1, H)).sha256 != g.sha256)
check("a different height with a box the band decides is a different pair",
      gridfile.read(scenemap.write(scene([{**BOX, "z0": 0.2}]), tmp / "d", 0.05, H)).sha256
      != gridfile.read(scenemap.write(scene([{**BOX, "z0": 0.2}]), tmp / "e", 0.05, 0.3)).sha256)
check("write: a name of its own", scenemap.write(scene(), tmp / "f", 0.05, H, name="plan").name == "plan.yaml")


def refused(fn, why):
    try:
        fn()
    except (SceneError, ValueError) as e:
        return why in str(e), str(e)
    return False, "no error"


for name, fn, said in (
        ("a box with no height", lambda: scenemap.to_grid(scene([{k: v for k, v in BOX.items() if k != "z1"}]), 0.05, H), "z1"),
        ("a box with a size of text", lambda: scenemap.to_grid(scene([{**BOX, "hx": "big"}]), 0.05, H), "hx"),
        ("a box with no size", lambda: scenemap.to_grid(scene([{**BOX, "hy": 0.0}]), 0.05, H), "above 0"),
        ("a box whose top is under its foot", lambda: scenemap.to_grid(scene([{**BOX, "z0": 0.3, "z1": 0.1}]), 0.05, H), "z0 under z1"),
        ("a box with no thickness", lambda: scenemap.to_grid(scene([{**BOX, "z0": 0.3, "z1": 0.3}]), 0.05, H), "z0 under z1"),
        ("a box with a height that is not finite", lambda: scenemap.to_grid(scene([{**BOX, "z0": math.inf}]), 0.05, H), "z0"),
        ("a cell of 0", lambda: scenemap.to_grid(scene(), 0.0, H), "cell"),
        ("a robot of no height", lambda: scenemap.to_grid(scene(), 0.05, 0.0), "height"),
        ("a boolean for the cell", lambda: scenemap.to_grid(scene(), True, H), "cell")):
    ok, why = refused(fn, said)
    check(f"must fail: {name}, refused naming it", ok, why)
ok, why = refused(lambda: scenemap.to_grid(scene([{**BOX, "z0": 1.0, "z1": 2.0, "hx": 0.0}]), 0.05, H), "above 0")
check("must fail: a box over the robot's head with a bad size is refused too (a scene is checked whole, not only what is kept)", ok, why)

# the repository's apartment, with the NXT's numbers (footprint.height_m 0.12, localisation.grid_res_m 0.05)
apt = scenefile.load("apartment")
g = scenemap.to_grid(apt, 0.05, H)
check("the apartment: 8 m by 6 m at 0.05 from (-4, -3): 160 by 120 cells", (g["width"], g["height"], g["origin"]) == (160, 120, [-4.0, -3.0]),
      (g["width"], g["height"]))
check("the start (0, 2.3), in the corridor, and the goal (1.0, 2.3), in the bedroom, are free", at(g, 0.0, 2.3) == "." and at(g, 1.0, 2.3) == ".")
check("the bedroom's wall (x 0.5, y 2.2 to 3.0) is occupied between them, and the door gap (y 1.4 to 2.2) is free",
      all(at(g, 0.5, y) == "#" for y in (2.25, 2.5, 2.95)) and all(at(g, 0.5, y) == "." for y in (1.5, 1.8, 2.1)), [at(g, 0.5, y) for y in (1.5, 2.1, 2.25)])
check("the stairs (x -0.4 to 0, y -1.4 to -0.7): the drop and the steps below the floor are occupied; the floor beside is free",
      all(at(g, -0.2, y) == "#" for y in (-1.3, -1.05, -0.75)) and at(g, -0.6, -1.0) == "." and at(g, 0.2, -1.0) == ".")
check("the outer wall closes the grid's edge", all(at(g, x, -2.97) == "#" for x in (-3.0, 0.0, 3.0)) and at(g, 3.9, 0.0) == "#")
check("a sofa's seat (z 0 to 0.32) is in the NXT's band, a shelf's top is not an obstacle only above it: the TV stand (to 0.4) is occupied",
      at(g, -3.78, -0.95) == "#" and at(g, -2.5, -2.84) == "#")
check("no cell of the apartment is unknown: the scene is a known world", "?" not in g["cells"])
check("the apartment is not mostly walls: between 10 and 30 per cent occupied", 0.10 < count(g) / len(g["cells"]) < 0.30, count(g) / len(g["cells"]))

before = json.dumps(apt.raw, sort_keys=True)
scenemap.to_grid(apt, 0.05, H)
check("the scene is not changed by converting it", json.dumps(apt.raw, sort_keys=True) == before and copy.deepcopy(apt.raw) == apt.raw)

# --- the hazards a drop-blind robot has nothing to keep it off (RFC-0038 D19): a drop hazard, a box that ends at or under the floor -------
DROP = {"name": "pit", "kind": "drop", "x0": 0.2, "x1": 0.4, "y0": 0.2, "y1": 0.4, "depth": 0.3}
check("an empty scene has none", scenemap.hazards(scene()) == {"drop": [], "below_floor": []}, scenemap.hazards(scene()))
check("a box standing on the floor, a table top and a shelf are no hazard (they rise above it)",
      scenemap.hazards(scene([BOX, {**BOX, "name": "table", "z0": 0.119, "z1": 0.2}, {**BOX, "name": "shelf", "z0": 0.5, "z1": 0.9}])) == {"drop": [], "below_floor": []})
check("a drop hazard is one, by name", scenemap.hazards(scene(hazards=[DROP])) == {"drop": ["pit"], "below_floor": []}, scenemap.hazards(scene(hazards=[DROP])))
unnamed = {k: v for k, v in BOX.items() if k != "name"}
found = scenemap.hazards(scene([{**BOX, "name": "step", "z0": -0.2, "z1": 0.0}, {**unnamed, "z0": -0.4, "z1": -0.2}, BOX]))
check("a box whose top is at the floor (z1 0) or under it is one, by name (a box with no name by its place in the list)",
      found == {"drop": [], "below_floor": ["step", "box 1"]}, found)
check("a box that is sunk and rises past the floor (z0 under 0, z1 above) is not one: its top is a surface",
      scenemap.hazards(scene([{**BOX, "z0": -0.1, "z1": 0.05}])) == {"drop": [], "below_floor": []})
check("the apartment has its stairs both ways: the drop hazard and the four boxes below the floor",
      scenemap.hazards(apt) == {"drop": ["stairs"], "below_floor": ["stair_1", "stair_2", "stair_3", "stair_4"]}, scenemap.hazards(apt))
try:
    scenemap.hazards(scene([{**BOX, "z1": "high"}]))
    said = "answered"
except SceneError as exc:
    said = str(exc)
check("a box with no number for its top is refused naming it", "z1" in said and "crate" in said, said)

check.done()
