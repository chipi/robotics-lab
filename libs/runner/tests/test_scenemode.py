"""`map_mode: scene` in the runner (RFC-0040 3.5, step S2; outpost_runner/scenemode.py), on its own: the refusals, one per condition that can be
refused (a host with no truth: a real robot; a goal that explores), the values and combinations it does not take, and the hand-over: the
scene converted for the profile's robot (its cell and its height) into a pair the navigator reads, `map_mode` replaced by a plain `map`, the
record naming the mode, the scene and its checksum. The repository's apartment and the NXT's and the duck's real profiles; no navigator, no
simulator. Standard library only.
Run: cd libs/runner && uv run python tests/test_scenemode.py"""

import atexit
import copy
import shutil
import tempfile
from pathlib import Path

from outpost_runner import scenemode
from runfile import gridfile, scenefile, scenemap
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="scenemode-"))
atexit.register(shutil.rmtree, tmp, True)
apt = scenefile.load("apartment")
sha = scenefile.describe(apt.path)["checksum"]
nxt = load_profile(REPO / "robots" / "nxt-shooterbot" / "profile.json", "sim")
duck = load_profile(REPO / "robots" / "duck" / "profile.json", "sim")
GOAL = {"kind": "point", "params": {"x": 1.0, "y": 2.3}, "start_pose": {"x": 0.0, "y": 2.3, "yaw": 1.5707963}, "map_mode": "scene",
        "conditions": {"guardrails": [{"name": "contact"}]}}

# --- the refusals: before anything is converted, leased or moved --------------------------------------------------------------------
check("a goal with no map_mode is not touched: none refused, on a real host or a simulator",
      scenemode.refusal({"kind": "explore"}, False) is None and scenemode.refusal({"kind": "point"}, True) is None
      and scenemode.refusal({"kind": "explore", "map_mode": None}, False) is None)
check("a point goal on a host with a truth is taken", scenemode.refusal(GOAL, True) is None)
check("a go_to_area goal on a host with a truth is taken (only the three discovery kinds are refused)",
      scenemode.refusal({**GOAL, "kind": "go_to_area"}, True) is None)
r = scenemode.refusal(GOAL, False)
check("condition 1: a host with no truth (a real robot) is refused, with its own code, naming the reason and the RFC",
      r and r["code"] == "scene_map_needs_truth" and "reads no truth" in r["message"] and "real robot" in r["message"] and "condition 1" in r["message"], r)
for kind in ("explore", "inventory", "go_to_object"):
    r = scenemode.refusal({**GOAL, "kind": kind}, True)
    check(f"condition 2: a {kind} goal is refused, with its own code, naming the kind",
          r and r["code"] == "scene_map_explores" and kind in r["message"] and "condition 2" in r["message"], r)
r = scenemode.refusal({**GOAL, "kind": "explore"}, False)
check("an explore goal on a real host is refused for the host first (the stronger reason)", r and r["code"] == "scene_map_needs_truth", r)
for mode in ("live", "prior", "", "SCENE", 1, True):
    r = scenemode.refusal({**GOAL, "map_mode": mode}, True)
    check(f"a map_mode of {mode!r} is not taken: bad_map_mode, naming what is", r and r["code"] == "bad_map_mode" and "scene" in r["message"], r)
r = scenemode.refusal({**GOAL, "map": {"path": "x.yaml"}}, True)
check("a goal that names a map and the scene as its map has two: bad_map_mode", r and r["code"] == "bad_map_mode" and "two" in r["message"], r)
r = scenemode.refusal({**GOAL, "map": {"path": "x.yaml"}}, False)
check("... and a bad map_mode is said before the host's truth is asked", r and r["code"] == "bad_map_mode", r)

# --- the hand-over ---------------------------------------------------------------------------------------------------------------
before = copy.deepcopy(GOAL)
out, rec = scenemode.hand_over(GOAL, apt, sha, nxt, tmp / "maps")
check("the goal is not changed in place", GOAL == before)
check("map_mode is gone and the rest of the goal is as it was", "map_mode" not in out and {k: v for k, v in out.items() if k != "map"} ==
      {k: v for k, v in GOAL.items() if k != "map_mode"}, out)
m = out["map"]
check("the navigator is handed a map: path, sha256 of the pair, source scene (contract 1.11), the identity anchor (the scene's frame is the site's)",
      set(m) == {"path", "sha256", "source", "anchor"} and m["source"] == "scene" and m["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0}
      and m["sha256"] == gridfile.read(m["path"]).sha256, m)
g = gridfile.read(m["path"], m["sha256"])
want = scenemap.to_grid(apt, 0.05, 0.12)
check("the pair is the apartment converted for the NXT: its cell 0.05 (localisation.grid_res_m) and its height 0.12 (footprint.height_m)",
      g.cells == want["cells"] and g.resolution_m == 0.05 and g.origin == (-4.0, -3.0) and (g.width, g.height) == (160, 120), (g.resolution_m, g.origin))
check("the record names the mode, the scene and its checksum, the file and its sha256, the cell, the band and the extent",
      rec == {"mode": "scene", "scene": "apartment", "scene_sha256": sha, "map_path": m["path"], "map_sha256": m["sha256"], "resolution_m": 0.05,
              "band_m": 0.12, "extent": [-4.0, 4.0, -3.0, 3.0], "frame": "site"}, rec)
check("the scene's checksum in the record is the one the evaluator records for the run", rec["scene_sha256"] == sha and sha.startswith("sha256:"), sha)
check("the pair is in a folder named for the scene, its checksum, the cell and the height",
      Path(m["path"]).parent.name == f"apartment-{sha.split(':')[1][:12]}-c0.05-h0.12" and Path(m["path"]).parent.parent == tmp / "maps", m["path"])

again, rec2 = scenemode.hand_over(GOAL, apt, sha, nxt, tmp / "maps")
check("the same scene and robot again is the same file, the same sha256: a second goal reads what the first did", again["map"] == m and rec2 == rec)
duck_out, duck_rec = scenemode.hand_over(GOAL, apt, sha, duck, tmp / "maps")
check("another robot is another map: the duck's height (0.272) catches the furniture the NXT's 0.12 passes under or over",
      duck_out["map"]["sha256"] != m["sha256"] and duck_rec["band_m"] == 0.272 and Path(duck_out["map"]["path"]).parent != Path(m["path"]).parent,
      (duck_rec["band_m"], duck_rec["resolution_m"]))
other, _ = scenemode.hand_over(GOAL, apt, "sha256:" + "0" * 64, nxt, tmp / "maps")
check("a scene whose checksum changed is a new file, never a changed one: the first goal's path still holds its own bytes",
      other["map"]["path"] != m["path"] and gridfile.read(m["path"], m["sha256"]).sha256 == m["sha256"])

class Bare:
    def get(self, key, default=None):
        return {"id": "bare", "footprint.height_m": 0.12}.get(key, default)


class NoHeight:
    def get(self, key, default=None):
        return {"id": "bare", "localisation.grid_res_m": 0.05}.get(key, default)


for name, prof, key in (("no cell", Bare(), "localisation.grid_res_m"), ("no height", NoHeight(), "footprint.height_m")):
    try:
        scenemode.hand_over(GOAL, apt, sha, prof, tmp / "maps")
        check(f"must fail: a profile with {name} is refused naming the key", False, "no error")
    except LookupError as e:
        check(f"must fail: a profile with {name} is refused naming the key", key in str(e) and "bare" in str(e), str(e))

# --- the free box's refusal (RFC-0038 D19, contract 1.11): a blind robot, a scene with hazards, a goal that names no map ---------------------------
FREE = {"kind": "point", "params": {"x": 1.0, "y": 2.3}}
BLIND, SEES = {"drops": False}, {"drops": True}
check("a goal with no map and no map_mode plans on the free box for a robot whose localisation draws no map; with a map, a map_mode or a live map it does not",
      scenemode.plans_on_free_box(FREE, False) and not scenemode.plans_on_free_box({**FREE, "map": {"path": "x"}}, False)
      and not scenemode.plans_on_free_box({**FREE, "map_mode": "scene"}, False) and not scenemode.plans_on_free_box(FREE, True))
r = scenemode.free_box_refusal(FREE, apt, False, BLIND, "nxt-shooterbot")
check("the apartment, a blind robot, a goal on the free box: refused free_box_blind_hazard, naming the robot, the scene and both kinds of hazard",
      r and r["code"] == "free_box_blind_hazard" and "nxt-shooterbot" in r["message"] and "'apartment'" in r["message"]
      and "a drop hazard (stairs)" in r["message"] and "a box below the floor (stair_1, stair_2, stair_3, stair_4)" in r["message"]
      and "senses no drops" in r["message"] and "map_mode: scene" in r["message"], r)
check("a robot that senses drops is let through", scenemode.free_box_refusal(FREE, apt, False, SEES, "duck") is None)
check("a goal that names a map, a map_mode or a robot with a live map is let through, blind or not",
      all(scenemode.free_box_refusal(g, apt, d, BLIND, "nxt") is None for g, d in (({**FREE, "map": {"path": "x"}}, False), ({**FREE, "map_mode": "scene"}, False), (FREE, True))))
flat = scenefile.from_dict({"id": "flat", "name": "Flat", "kind": "test", "frame": "world", "bounds": [-1.0, 1.0, -1.0, 1.0], "boxes": [
    {"name": "crate", "cx": 0.5, "cy": 0.5, "z0": 0.0, "z1": 0.3, "hx": 0.1, "hy": 0.1, "yaw": 0.0}], "hazards": [],
    "rooms": [{"name": "room", "x0": -1.0, "x1": 1.0, "y0": -1.0, "y1": 1.0}]})
check("a scene with no such hazard is let through, even for a blind robot", scenemode.free_box_refusal(FREE, flat, False, BLIND, "nxt") is None)
pit = scenefile.from_dict({**flat.raw, "id": "pit", "boxes": [], "hazards": [{"name": "pit", "kind": "drop", "x0": 0.2, "x1": 0.4, "y0": 0.2, "y1": 0.4, "depth": 0.3}]})
r = scenemode.free_box_refusal(FREE, pit, False, BLIND, "nxt")
check("a scene with only a drop hazard is refused, and its message names that kind alone", r and "a drop hazard (pit)" in r["message"] and "below the floor" not in r["message"], r)
check("a navigator that sent no `senses` (below 1.11) did not say: refused as blind, and the message says so",
      all((r := scenemode.free_box_refusal(FREE, apt, False, s, "nxt")) and r["code"] == "free_box_blind_hazard" and "does not say what it senses" in r["message"]
          for s in (None, {}, {"drops": None})))

print()
print("SCENE MODE", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
