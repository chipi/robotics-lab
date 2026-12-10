"""The EV3's ultrasonic memory on the apartment's map, with the frames live runs remembered in the door gap (docs/wip/EV3-NOPATH.md, stage 3): no robot, no simulator.

test_range_memory_ev3.py declares the cone; with it the computed fixture leaves the gap open, but in nine live runs of the prior-map test the navigator
still remembered 1 to 4 points in the gap (ev3_gap_frames.json, 16 frames). Each is the echo of the wall's end at the cone's edge, and each was placed
and asked of the map with the pose paired to the frame: the state before it, 50 ms old (navigator._pair), which in a pivot at 4.2 rad/s is 0.2 to 0.4 rad of
heading and puts the wall's end outside the cone the map is asked about. With the truth's pose at the frame's capture time the map explains the echo.

Not in the Makefile's LEGO_TESTS: it fails on the code as it is; the fix of the stale pose brings it in.
Run: `uv run python tests/test_range_memory_ev3_live.py` in libs/navcore."""

import json
import tempfile
from pathlib import Path

from navcore import plugins
from navcore.navigator import Navigator
from runfile import gridfile, scenefile, scenemap

from support import check, finish, profile

prof = profile("ev3")
rec = json.loads((Path(__file__).parent / "ev3_gap_frames.json").read_text())
FRAMES = rec["frames"]
yaml = scenemap.write(scenefile.load("apartment"), Path(tempfile.mkdtemp(prefix="ev3-live-")), float(prof.get("localisation.grid_res_m")),
                      float(prof.get("footprint.height_m")))
pair = gridfile.read(yaml)
SCENE = {"res_m": pair.resolution_m, "origin": list(pair.origin), "width": pair.width, "height": pair.height, "cells": pair.cells}
GAP = (0.35, 0.60, 1.55, 2.05)


def remember(poses_and_ranges) -> Navigator:
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.range = plugins.load(prof)["range_sensing"]
    nav.layer_m, nav.fp, nav.goal_clearance_m = nav.range.layer_m, prof.footprint, None
    nav.blocked, nav._seen, nav._low, nav._map_raw = [], set(), {}, SCENE
    for i, (pose, m) in enumerate(poses_and_ranges):
        nav._remember_frame(nav.range.derive({"t_ns": i, "range_m": m, "seq": i}, {"t_ns": i}, None, tuple(pose)), tuple(pose))
    return nav


def in_gap(pts) -> list:
    return [(round(x, 2), round(y, 2)) for x, y in pts if GAP[0] <= x <= GAP[1] and GAP[2] <= y <= GAP[3]]


belief = remember((f["belief"], f["range_m"]) for f in FRAMES)
real = [f for f in FRAMES if f["truth_reproduces_echo"]]
truth = remember((f["truth"], f["range_m"]) for f in real)
paired_real = remember((f["belief"], f["range_m"]) for f in real)

check("the profile declares the cone (the fix of stage 2 is in)", prof.get("sensors.range.fov_deg") == 30)
check(f"the {len(FRAMES)} recorded frames, each remembered in the gap in a live run, put no point in the gap at the pose they were paired with",
      in_gap(belief.blocked) == [], (len(in_gap(belief.blocked)), in_gap(belief.blocked)))
check(f"control: {len(real)} of them, whose echo the 9-ray fan reproduces from the truth's pose, put no point in the gap at the truth's pose at the frame's time "
      f"(the map explains the wall end)", in_gap(truth.blocked) == [], in_gap(truth.blocked))
check("the same frames at the paired pose do put points in the gap (the stale heading is the difference, not the frames)",
      len(in_gap(paired_real.blocked)) >= 8, len(in_gap(paired_real.blocked)))

finish("THE EV3'S ULTRASONIC MEMORY, LIVE FRAMES")
