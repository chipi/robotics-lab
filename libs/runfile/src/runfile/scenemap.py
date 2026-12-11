"""The simulator scene as a map (RFC-0040 section 3.2.4 and 3.5, step S2): `scenes/<id>/scene.json` to the core's grid for a robot, and
to the PGM + YAML pair a goal's `map` names. A pure function of the scene and two numbers of the robot's profile; only the runner calls it
(`navcore` may never import it: scripts/check_boundaries.py, FORBIDDEN_MODULES), because a navigator that read the scene would no longer be
blind (ADR-0022). What the runner does with it, and when it may (a host with a truth, a goal that does not explore), is outpost_runner.scenemode.

    g = scenemap.to_grid(scene, res_m=0.05, height_m=0.12)      # {res_m, origin, width, height, cells}, the planner's layout
    yaml = scenemap.write(scene, folder, 0.05, 0.12)            # the pair: path of the YAML (runfile.gridfile reads it)

What is occupied (the operator's Q3, section 9, which amends 3.2.4: drops are in the map): every box whose `[z0, z1]` overlaps the robot's band
(`z1 > 0` and `z0 < height_m`), every box below the floor (`z1 <= 0`: the stairs), which together are every box with `z0 < height_m`, and every
`drop` hazard, each with its yaw, over every cell its footprint overlaps (a touch along an edge is not an overlap: a wall that ends on a cell's
edge does not close the next cell). Free: every other cell inside the scene's `bounds`. The grid is the bounds' box from their low corner, in the
scene's frame, which is the site's: the anchor of the goal's map is the identity. Nothing is unknown: the scene is a known world.

A box above the robot (`z0 >= height_m`: a shelf over its head) is not an obstacle to it and is left out. A box with `z0 >= z1` is refused."""

from __future__ import annotations

import math
from pathlib import Path

from runfile import gridfile
from runfile.scenefile import Scene, SceneError

EPS = 1e-9          # an edge a rounding error off a cell's edge is on it


def _number(where: str, d: dict, key: str) -> float:
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise SceneError(f"{where}: {key} is a finite number, not {v!r}")
    return float(v)


def shapes(scene: Scene, height_m: float) -> list:
    """The occupied footprints, `(name, cx, cy, hx, hy, yaw)` in the scene's order (boxes, then drops). A box is kept when `z0 < height_m`: that is
    the band's rule (it reaches above the floor and starts under the robot's height: `z1 > 0`) and the below-the-floor rule (the stairs: `z1 <= 0`
    implies `z0 < 0`) in one, because `z0 < z1`."""
    out = []
    for i, b in enumerate(scene.raw["boxes"]):
        where = f"{scene.path or scene.id}: box {b.get('name', i)!r}"
        z0, z1, hx, hy = (_number(where, b, k) for k in ("z0", "z1", "hx", "hy"))
        cx, cy, yaw = _number(where, b, "cx"), _number(where, b, "cy"), _number(where, {"yaw": b.get("yaw", 0.0)}, "yaw")
        if hx <= 0 or hy <= 0 or z0 >= z1:
            raise SceneError(f"{where}: hx and hy are above 0 and z0 under z1, not {hx}, {hy}, {z0}, {z1}")   # every box is read, one over the robot's head too
        if z0 < height_m:
            out.append((b.get("name", ""), cx, cy, hx, hy, yaw))
    for d in scene.drops:
        out.append((d["name"], (d["x0"] + d["x1"]) / 2, (d["y0"] + d["y1"]) / 2, (d["x1"] - d["x0"]) / 2, (d["y1"] - d["y0"]) / 2,
                    float(d.get("yaw", 0.0))))
    return out


def hazards(scene: Scene) -> dict:
    """What the scene holds that a robot with no way to sense a drop has nothing to keep it off (RFC-0040 Q3, RFC-0038 D19): `{"drop": the
    names of its `drop` hazards, "below_floor": the names of its boxes that end at or under the floor (`z1 <= 0`: the stairs)}`. The same two
    things `shapes` marks as occupied beyond the robot's band, read without a robot's height; a box that rises above the floor is not one."""
    below = []
    for i, b in enumerate(scene.raw["boxes"]):
        if _number(f"{scene.path or scene.id}: box {b.get('name', i)!r}", b, "z1") <= 0:
            below.append(b.get("name") or f"box {i}")
    return {"drop": [d["name"] for d in scene.drops], "below_floor": below}


def _mark(cells: bytearray, width: int, height: int, res_m: float, origin: tuple, shape: tuple) -> None:
    """Occupy every cell a footprint overlaps by more than EPS on each of the four separating axes (the cell's two and the box's two)."""
    _, cx, cy, hx, hy, yaw = shape
    c, s = math.cos(yaw), math.sin(yaw)
    ex, ey = abs(c) * hx + abs(s) * hy, abs(s) * hx + abs(c) * hy
    i0, i1 = max(0, math.floor((cx - ex - origin[0]) / res_m + EPS)), min(width - 1, math.ceil((cx + ex - origin[0]) / res_m - EPS) - 1)
    j0, j1 = max(0, math.floor((cy - ey - origin[1]) / res_m + EPS)), min(height - 1, math.ceil((cy + ey - origin[1]) / res_m - EPS) - 1)
    half = res_m / 2
    reach_u, reach_v = hx + half * (abs(c) + abs(s)), hy + half * (abs(s) + abs(c))
    for j in range(j0, j1 + 1):
        qy = origin[1] + (j + 0.5) * res_m
        for i in range(i0, i1 + 1):
            dx, dy = origin[0] + (i + 0.5) * res_m - cx, qy - cy
            if abs(dx) < ex + half - EPS and abs(dy) < ey + half - EPS and abs(dx * c + dy * s) < reach_u - EPS \
                    and abs(-dx * s + dy * c) < reach_v - EPS:
                cells[j * width + i] = 1


def to_grid(scene: Scene, res_m: float, height_m: float) -> dict:
    """The scene's grid at the planner's cell `res_m` for a robot `height_m` tall: see the module's rule. SceneError for a box that is not a box."""
    if isinstance(res_m, bool) or not isinstance(res_m, (int, float)) or not math.isfinite(res_m) or res_m <= 0:
        raise ValueError(f"the planner's cell is a number above 0 m, not {res_m!r}")
    if isinstance(height_m, bool) or not isinstance(height_m, (int, float)) or not math.isfinite(height_m) or height_m <= 0:
        raise ValueError(f"the robot's height is a number above 0 m, not {height_m!r}")
    x0, x1, y0, y1 = scene.bounds
    width, height = math.ceil((x1 - x0) / res_m - EPS), math.ceil((y1 - y0) / res_m - EPS)
    cells = bytearray(width * height)
    for shape in shapes(scene, height_m):
        _mark(cells, width, height, float(res_m), (x0, y0), shape)
    return {"res_m": float(res_m), "origin": [x0, y0], "width": width, "height": height,
            "cells": cells.translate(bytes.maketrans(bytes([0, 1]), b".#")).decode("ascii")}


def write(scene: Scene, folder, res_m: float, height_m: float, name: str | None = None) -> Path:
    """The scene's grid as a PGM + YAML pair in `folder` (`name`, else the scene's id), the YAML's path. The same scene, cell and height give
    the same bytes, so the pair's sha256 names them."""
    g = to_grid(scene, res_m, height_m)
    return gridfile.write(folder, name or scene.id, g["cells"], g["width"], g["height"], g["res_m"], tuple(g["origin"]))
