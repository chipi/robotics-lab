"""`map_mode: scene` (RFC-0040 3.5, step S2): a simulated goal planned on the scene's own walls, known-map by construction. The runner's alone:
it holds the scene (the navigator never reads `scenes/`, ADR-0022) and turns it into a map file the navigator is handed as for any prior map
(`goal.start`'s `map`, navigator contract 1.10); `navcore` may not import the converter (scripts/check_boundaries.py).

Allowed only when all four of 3.5's conditions hold, each a refusal with its own code when it does not:
  1. the host has a truth (a simulator): a real robot cannot be given the scene           -> `scene_map_needs_truth`
  2. the goal is not `explore`, `inventory` or `go_to_object` (discovery goals are scored on what the robot finds, which a known map makes
     trivial)                                                                              -> `scene_map_explores`
  3. the runner converts: `hand_over` below; the navigator is given a file and never the scene (the boundary test pins the import)
  4. the run records the mode: `map {mode: "scene", scene, scene_sha256, ...}` in the official run's record and runner.json, and in the
     `goal.start` answer, so a known-map run is never taken for an exploring or a prior-map one

Beyond the four: a `map_mode` that is not `scene` (a prior map is named by `map`, not by a mode) and a goal that also names a `map` are
refused as `bad_map_mode`; a profile with no cell or no height to convert by is refused naming the key. What the navigator is told is a map file
with `source: "scene"` (contract 1.11) and the identity anchor (the scene's frame is the site's here): it records `mode: "scene"`, `source: "scene"`
in its own `map` event, beside the runner's record, which also names the scene and its checksum.

The free box's refusal (RFC-0038 D19, RFC-0040 Q10 as answer 6 amended it) is here too, since it is the same question asked of the scene: a goal
that names neither a `map` nor a `map_mode`, for a robot whose profile declares no live map (no `localisation.source`), plans on the all-free box;
on a host that simulates the scene that is refused when the scene holds a hazard its robot cannot sense (`scenemap.hazards`: a `drop` hazard or a
box below the floor, Q3's) -> `free_box_blind_hazard`. Whether the robot senses drops is its navigator's word in `hello` (contract 1.11
`senses.drops`, from the range plugin), never a table here; a navigator that sends none (below 1.11) did not say, and is refused as blind."""

from __future__ import annotations

from pathlib import Path

from runfile import gridfile, scenemap
from runfile.navcontract import LIVE_MAP_KINDS
from runfile.scenefile import Scene, SceneError

MODES = ("scene",)
CELL_KEY, HEIGHT_KEY = "localisation.grid_res_m", "footprint.height_m"     # the profile's planner cell (navcore.universal.CELL) and robot height
SOURCE = "scene"                                                          # what the navigator is told the file is: contract 1.11's `source`
IDENTITY = {"x": 0.0, "y": 0.0, "yaw": 0.0}


def refusal(p: dict, has_truth: bool) -> dict | None:
    """`{code, message}` for a `goal.start` whose `map_mode` may not be taken, else None (also when it has no `map_mode`). Before anything is
    converted, leased or moved."""
    mode = p.get("map_mode")
    if mode is None:
        return None
    if mode not in MODES:
        return {"code": "bad_map_mode", "message": f"map_mode is {' or '.join(MODES)} here, not {mode!r}: a prior map is named by `map`, and a goal with neither "
                                                   f"plans on what its robot senses"}
    if p.get("map") is not None:
        return {"code": "bad_map_mode", "message": "map_mode scene is the map: a goal that also names a `map` has two"}
    if not has_truth:
        return {"code": "scene_map_needs_truth", "message": "map_mode scene is for a simulator: this host reads no truth (a real robot), and a real robot "
                                                            "cannot be given the world's walls (RFC-0040 3.5, condition 1)"}
    if p.get("kind") in LIVE_MAP_KINDS:
        return {"code": "scene_map_explores", "message": f"map_mode scene is not for a goal of kind {p['kind']}: it is scored on what the robot finds, and "
                                                          f"a map handed to it makes that trivial (RFC-0040 3.5, condition 2)"}
    return None


def plans_on_free_box(p: dict, declares_map: bool) -> bool:
    """Whether this goal would plan on the core's all-free box: its robot's localisation draws no map and the goal gives none (a `map`) or asks
    for none (a `map_mode`)."""
    return not declares_map and p.get("map") is None and p.get("map_mode") is None


def free_box_refusal(p: dict, scene: Scene, declares_map: bool, senses, robot: str) -> dict | None:
    """`{code: "free_box_blind_hazard", message}` when `p` would plan on the free box in a scene that holds a hazard the robot cannot sense,
    else None. `senses` is `hello`'s `senses` (or None when the navigator sent none): a robot that senses drops, or a scene with no such hazard,
    is let through. The caller asks only for a host that simulates the scene."""
    if not plans_on_free_box(p, declares_map):
        return None
    found = scenemap.hazards(scene)
    if not found["drop"] and not found["below_floor"]:
        return None
    if isinstance(senses, dict) and senses.get("drops") is True:
        return None
    what = " and ".join(f"{label} ({', '.join(names)})" for label, names in
                        (("a drop hazard", found["drop"]), ("a box below the floor", found["below_floor"])) if names)
    said = "reports that it senses no drops" if isinstance(senses, dict) and senses.get("drops") is False else "does not say what it senses (contract below 1.11)"
    return {"code": "free_box_blind_hazard",
            "message": f"this goal would plan on the free box (the profile of {robot} declares no live map and the goal names no `map` or `map_mode`), "
                       f"and the scene {scene.id!r} has {what}: the navigator of {robot} {said}, so nothing would keep it off them. Name a `map` or "
                       f"`map_mode: scene` (RFC-0038 D19)"}


def hand_over(p: dict, scene: Scene, scene_sha256: str, profile, folder: Path) -> tuple:
    """`(the goal's params for the navigator, the record of the mode)`: the scene converted for the profile's robot (its cell and its height) into
    a pair in `folder` (named for the scene's checksum, the cell and the height, so a changed scene is a new file and never a changed one), `map_mode`
    removed and `map` set to it. LookupError naming the profile's key when it has none of the two numbers; SceneError for a scene it cannot convert."""
    cell, height = profile.get(CELL_KEY), profile.get(HEIGHT_KEY)
    for key, value in ((CELL_KEY, cell), (HEIGHT_KEY, height)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LookupError(f"the profile of {profile.get('id', '?')} has no number at {key}: the scene is converted to the robot's cell and to its height")
    stem = f"{scene.id}-{scene_sha256.split(':')[-1][:12]}-c{cell:g}-h{height:g}"
    yaml = scenemap.write(scene, Path(folder) / stem, float(cell), float(height), name=scene.id)
    pair = gridfile.read(yaml)
    x0, y0 = pair.origin
    record = {"mode": "scene", "scene": scene.id, "scene_sha256": scene_sha256, "map_path": str(yaml), "map_sha256": pair.sha256,
              "resolution_m": pair.resolution_m, "band_m": float(height),
              "extent": [round(v, 3) for v in (x0, x0 + pair.width * pair.resolution_m, y0, y0 + pair.height * pair.resolution_m)], "frame": "site"}
    out = {k: v for k, v in p.items() if k != "map_mode"}
    out["map"] = {"path": str(yaml), "sha256": pair.sha256, "source": SOURCE, "anchor": dict(IDENTITY)}
    return out, record


__all__ = ["MODES", "refusal", "plans_on_free_box", "free_box_refusal", "hand_over", "SceneError"]
