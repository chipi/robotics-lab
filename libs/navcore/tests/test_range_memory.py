"""The ultrasonic's obstacle memory on a map (acceptance gap N7; RFC-0038 D5, range1d@1): no robot, no simulator.

The echo of range1d@1 is the nearest in a 30 degree cone and the navigator placed it on the beam's axis. Seen from the hall with the office's door
ahead, the cone's edge reads the cabinet beside the door (and the wall's end), and the point landed in the doorway: the memory closed a door the
scene's map has open, and the goal ended refused after 22 s of driving. The recording is run mc103's (n7_hall_beams.json: the belief's pose and
range of every tick whose echo is within 0.8 m, and the memory the refusal was made on), the map is the scene's for this robot (runfile.scenemap, as
the runner hands it), the memory is the navigator's own `_remember_frame`. Without the cone declared (what the navigator did) the memory stands
in the door gap (x 0.44 to 0.56, y -0.2 to 0.6); with it the gap is open and a path crosses it. The rule is not a way to forget a new obstacle: an echo
nearer than the map's surface by more than the lethal ring is remembered on the axis as before; the numbers of that are on a small grid below.
Run: make test-lego, or `uv run python tests/test_range_memory.py` in libs/navcore."""

import json
import math
import tempfile
from pathlib import Path

from navcore import plugins
from navcore.grid import CostGrid, plan
from navcore.navigator import Navigator
from runfile import gridfile, scenefile, scenemap

from support import check, finish, profile

prof = profile("nxt")
rec = json.loads((Path(__file__).parent / "n7_hall_beams.json").read_text())
yaml = scenemap.write(scenefile.load("apartment"), Path(tempfile.mkdtemp(prefix="range-memory-")), float(prof.get("localisation.grid_res_m")),
                      float(prof.get("footprint.height_m")))
pair = gridfile.read(yaml)
SCENE = {"res_m": pair.resolution_m, "origin": list(pair.origin), "width": pair.width, "height": pair.height, "cells": pair.cells}
GOAL, BEAMS, END = tuple(rec["goal"]), rec["beams"], rec["refused_at"]
DOOR = (0.40, 0.60, -0.2, 0.6)       # x0, x1, y0, y1: the office's door gap, a little either side of the wall (x 0.44 to 0.56)
RING = float(prof.get("footprint.lethal_m"))


def navigator(p, grid) -> Navigator:
    """A navigator with only what the memory and the plan read: no sockets, no robot."""
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.range = plugins.load(p)["range_sensing"]
    nav.layer_m, nav.fp, nav.goal_clearance_m = nav.range.layer_m, p.footprint, None
    nav.blocked, nav._seen, nav._low, nav._map_raw = [], set(), {}, grid
    return nav


def feed(nav, beams) -> None:
    for i, (x, y, yaw, m) in enumerate(beams):
        frame = {"t_ns": i, "range_m": m, "seq": i}
        nav._remember_frame(nav.range.derive(frame, {"t_ns": i}, None, (x, y, yaw)), (x, y, yaw))


def way(nav, memory, start) -> list | None:
    """The plan from `start` on the map grown by `memory`'s exact points, as Navigator.go_to's grid is made."""
    g = CostGrid.from_map_grid(nav._map_raw, explained_by=memory, lethal_m=nav.ring_m, inflate_m=nav.fp.inflate_m)
    return plan(g.covering([start[:2], GOAL] + memory).with_points(memory), start[:2], GOAL)


def crosses_door(path) -> bool:
    return path is not None and any(abs(p[0] - 0.5) < 0.08 and DOOR[2] < p[1] < DOOR[3] for p in path)


def in_door(pts) -> list:
    return [(round(x, 2), round(y, 2)) for x, y in pts if DOOR[0] <= x <= DOOR[1] and DOOR[2] <= y <= DOOR[3]]


# ---- the recorded run ---------------------------------------------------------------------------------------------------------------------
undeclared = profile("nxt")
undeclared.data["sensors"]["ultrasonic"].pop("fov_deg", None)     # no cone declared: the navigator as it was
old, new = navigator(undeclared, SCENE), navigator(prof, SCENE)
feed(old, BEAMS)
feed(new, BEAMS)

check("the recording is mc103's: 30 or more beams within 0.8 m, the last of them at the door, and the 29 points the refusal was made on",
      len(BEAMS) >= 30 and BEAMS[-1][1] < 0.5 and len(rec["blocked_at_refusal"]) == 29, (len(BEAMS), len(rec["blocked_at_refusal"])))
at_refusal = way(new, [tuple(p) for p in rec["blocked_at_refusal"]], END)
check("the run's own memory at its refusal closes the door on this map: no path from (0.34, 0.40) to (2.0, 0.5) (the recorded fact, no code of the rule)",
      at_refusal is None and not crosses_door(at_refusal), at_refusal)
check("no cone declared: the beams put points in the door gap, on the beams' axes (what the cabinet's and the wall end's cone-edge echoes became)",
      len(in_door(old.blocked)) >= 8, (len(old.blocked), in_door(old.blocked)[:8]))
check("the cone declared (the NXT's profile, fov_deg 30): the door gap holds no point, and the plan from the refusal's pose crosses it",
      in_door(new.blocked) == [] and crosses_door(way(new, new.blocked, END)), (in_door(new.blocked), way(new, new.blocked, END)))
check("the rule only takes points away: every point it kept was kept before, and it kept fewer (the map's own echoes are not obstacles)",
      set(map(tuple, new.blocked)) <= set(map(tuple, old.blocked)) and len(new.blocked) < len(old.blocked), (len(new.blocked), len(old.blocked)))

# ---- the rule's numbers on a small grid -------------------------------------------------------------------------------------------------
# 40 by 40 cells of 0.05 from (0, 0): a wall on x 1.0 to 1.05, from y 0 to 2; a post on x 1.0 to 1.05, y 1.10 to 1.15 is the same wall. The sensor, at
# (0.5, 1.0) facing +x with its mount 0.10 ahead of the centre, stands at x 0.6: the wall's face is 0.40 m from it.
def small(cells: dict) -> dict:
    rows = [["."] * 40 for _ in range(40)]
    for (cx, cy) in cells:
        rows[cy][cx] = "#"
    return {"res_m": 0.05, "origin": [0.0, 0.0], "width": 40, "height": 40, "cells": "".join("".join(r) for r in rows)}


WALL = small({(20, y) for y in range(40)})
POST = small({(20, y) for y in (22, 23)})                     # a post at x 1.0, y 1.10 to 1.20: 0.1 to 0.2 m off the axis, 14 to 27 degrees at 0.4 m
BOX = small({(20, y) for y in (26, 27)})                      # y 1.30 to 1.40: beyond the cone
r = new.range
asks = lambda m, g, yaw=0.0: r.map_explains({"range_m": m}, (0.5, 1.0, yaw), g, RING)       # noqa: E731
check(f"the wall's face is 0.40 m from the sensor: an echo of 0.40, or beyond (the sensor read farther than the map), is the map's; one nearer than the "
      f"face by more than the ring {RING} (0.20 against 0.40 - {RING}) is not: a new obstacle",
      asks(0.40, WALL) and asks(0.45, WALL) and asks(0.30, WALL) and not asks(0.20, WALL) and not asks(0.10, WALL))
check("a post at the cone's edge (0.1 to 0.2 m off the axis at 0.4 m) explains the echo it makes though the axis is free; the same post past the cone "
      "(0.3 m off) does not",
      asks(0.41, POST) and not asks(0.41, BOX))
check("no echo is never the map's, nor is any echo of a sensor with no declared cone; the NXT's profile gives a cone of 30 degrees",
      not r.map_explains({"range_m": None}, (0.5, 1.0, 0.0), WALL, RING)
      and not old.range.map_explains({"range_m": 0.4}, (0.5, 1.0, 0.0), WALL, RING)
      and old.range.half_cone_rad == 0.0 and abs(r.half_cone_rad - math.radians(15)) < 1e-9)

# ---- a new obstacle is remembered ----------------------------------------------------------------------------------------------------
# in the hall at (0.2, 0.4) facing the open door, an echo of 0.4 m: nothing the map has is within it and the ring, so it is a new obstacle, on the
# axis 0.4 m beyond the mount (0.2 + 0.10 + 0.4, 0.4); the same pose with the echo a post's, in the grid above, is not.
fresh = navigator(prof, SCENE)
feed(fresh, [(0.2, 0.4, 0.0, 0.4)])
check("in the scene, an echo of 0.4 m at (0.2, 0.4) facing the door is a new obstacle: remembered at (0.7, 0.4)",
      len(fresh.blocked) == 1 and abs(fresh.blocked[0][0] - 0.7) < 1e-6 and abs(fresh.blocked[0][1] - 0.4) < 1e-6, fresh.blocked)
posted = navigator(prof, POST)
feed(posted, [(0.5, 1.0, 0.0, 0.41)])
check("on the small grid the post's echo adds no point", posted.blocked == [], posted.blocked)

finish("THE ULTRASONIC'S MEMORY ON A MAP")
