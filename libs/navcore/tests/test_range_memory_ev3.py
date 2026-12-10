"""The EV3's ultrasonic memory on the apartment's map (docs/wip/EV3-NOPATH.md): the same gap as the NXT's N7 (test_range_memory.py), on the other robot.

The EV3 gate's simulated sensor reads the nearest of nine rays across 30 degrees (apps/nxt-web mj_world), as the NXT's does; ev3-base's profile declares no
`fov_deg`, so range1d@1 cannot ask the map whether an echo is the map's own and remembers every echo on the beam's axis. Approaching the bedroom's door
gap from the hall, the cone's edge reads the jamb and the point lands in the gap: the plan through the gap is then refused, "no path on the map"
(test_ev3_navigator_sim.py, prior map, 2 runs in 9 locally, and main's CI at 3ab5c945).

The beams are the truth poses of one such run (ev3_hall_beams.json) with the echo the fan reads from each on the scene's map. No robot, no simulator.
Run: `uv run python tests/test_range_memory_ev3.py` in libs/navcore."""

import json
import tempfile
from pathlib import Path

from navcore import plugins
from navcore.grid import CostGrid, plan
from navcore.navigator import Navigator
from runfile import gridfile, scenefile, scenemap

from support import check, finish, profile

prof = profile("ev3")
rec = json.loads((Path(__file__).parent / "ev3_hall_beams.json").read_text())
yaml = scenemap.write(scenefile.load("apartment"), Path(tempfile.mkdtemp(prefix="ev3-range-memory-")), float(prof.get("localisation.grid_res_m")),
                      float(prof.get("footprint.height_m")))
pair = gridfile.read(yaml)
SCENE = {"res_m": pair.resolution_m, "origin": list(pair.origin), "width": pair.width, "height": pair.height, "cells": pair.cells}
GOAL, START, BEAMS = tuple(rec["goal"]), tuple(rec["start"]), rec["beams"]
GAP = (0.35, 0.60, 1.55, 2.05)       # x0, x1, y0, y1: the gap in the bedroom wall (wall x 0.40 to 0.50, open y 1.40 to 2.20) less the lethal ring either side


def navigator(p) -> Navigator:
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.range = plugins.load(p)["range_sensing"]
    nav.layer_m, nav.fp, nav.goal_clearance_m = nav.range.layer_m, p.footprint, None
    nav.blocked, nav._seen, nav._low, nav._map_raw = [], set(), {}, SCENE
    return nav


def feed(nav) -> None:
    for i, (x, y, yaw, m) in enumerate(BEAMS):
        nav._remember_frame(nav.range.derive({"t_ns": i, "range_m": m, "seq": i}, {"t_ns": i}, None, (x, y, yaw)), (x, y, yaw))


def way(nav):
    """The plan from the start on the map grown by the memory's exact points, as Navigator.go_to's grid is made."""
    g = CostGrid.from_map_grid(nav._map_raw, explained_by=nav.blocked, lethal_m=nav.ring_m, inflate_m=nav.fp.inflate_m)
    return plan(g.covering([START[:2], GOAL] + nav.blocked).with_points(nav.blocked), START[:2], GOAL)


def in_gap(pts) -> list:
    return [(round(x, 2), round(y, 2)) for x, y in pts if GAP[0] <= x <= GAP[1] and GAP[2] <= y <= GAP[3]]


ev3 = navigator(prof)
feed(ev3)
declared = profile("ev3")
declared.data["sensors"]["range"]["fov_deg"] = 30
cone = navigator(declared)
feed(cone)

check("the map alone has a way from the start to the goal through the gap", way(navigator(prof)) is not None)
check("ev3-base's profile as it is: the gate's cone is 30 degrees and the profile declares it, so the map can explain an echo",
      abs(ev3.range.half_cone_rad - 0.2617993877991494) < 1e-9, ev3.range.half_cone_rad)
check("the EV3 hall beams put no point in the gap (its jamb's cone-edge echoes are the map's own, as the NXT's are)",
      in_gap(ev3.blocked) == [], (in_gap(ev3.blocked), len(ev3.blocked), len(cone.blocked)))
check("control: with fov_deg 30 declared the same beams leave the gap open (the test measures the cone, not the beams)",
      in_gap(cone.blocked) == [] and way(cone) is not None, (in_gap(cone.blocked), way(cone) is not None))

finish("THE EV3'S ULTRASONIC MEMORY ON A MAP")
