"""Sites, areas and the site's objects (RFC-0014 §3.5): the library, the operator's areas (create, rename,
redraw, merge, split, which area holds a point), objects with stable ids merged from runs, naming by
hand, the inventory, and that all of it survives a restart (SQLite).
Run: cd apps/mission-control && uv run python tests/test_sites.py"""

import json
import tempfile
from pathlib import Path

from common import Clock, check, finish

from mission_control.errors import ApiError
from mission_control.sites import Sites
from mission_control.store import Store

clock = Clock()


def refusal(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ApiError as exc:
        return exc
    return None


store = Store(None)
sites = Sites(store, clock)

# --- the site library -----------------------------------------------------------------------------
home = sites.create("Home", "apartment")
check("a site has an id, a name, a kind and the site frame", home["id"] == "home" and home["name"] == "Home"
      and home["kind"] == "apartment" and home["frame"] == "site", home)
check("a kind is free text: nothing is fixed to a home", sites.create("Course", "the simulated challenge course")["kind"].startswith("the simulated"))
check("a second site with the same name is refused", refusal(sites.create, "home", "office").code == "name_taken")
check("several sites live side by side", [s["id"] for s in sites.list()] == ["home", "course"])
check("rename and change the kind, the id stays", sites.update("home", name="My flat", kind="flat")["id"] == "home"
      and sites.get("home")["name"] == "My flat")
check("an empty name is refused", refusal(sites.create, " ", "x").code == "invalid")
check("an unknown site is a 404", refusal(sites.get, "nope").status == 404)
sites.assign_robot("fake-1", "home")
check("a site with a robot at it is not retired", refusal(sites.retire, "home").code == "site_in_use")
sites.assign_robot("fake-1", None)
sites.retire("course")
check("a retired site leaves the list and its name is free again", [s["id"] for s in sites.list()] == ["home"]
      and sites.create("Course", "garden")["id"] == "course-2")

# --- areas: the operator's ------------------------------------------------------------------------
KITCHEN = [[0, 0], [4, 0], [4, 4], [0, 4]]
kitchen = sites.create_area("home", "Kitchen", "kitchen", KITCHEN)
check("an area has a name, a type and an outline in the site frame", kitchen["id"] == "kitchen" and kitchen["type"] == "kitchen"
      and kitchen["frame"] == "site" and len(kitchen["outline"]) == 4)
check("an area name is unique in its site", refusal(sites.create_area, "home", "kitchen", None, KITCHEN).code == "name_taken")
check("a bad outline is refused with bad_outline", refusal(sites.create_area, "home", "Bad", None, [[0, 0], [1, 1]]).code == "bad_outline")
hall = sites.create_area("home", "Hall", None, [[4, 0], [6, 0], [6, 4], [4, 4]])
check("an area's type is optional", hall["type"] is None)
check("which area holds a point", sites.area_at("home", 1, 1)["id"] == "kitchen" and sites.area_at("home", 5, 1)["id"] == "hall")
check("none defined where no outline is", sites.area_at("home", 9, 9) is None)
nested = sites.create_area("home", "Pantry", None, [[0, 0], [1, 0], [1, 1], [0, 1]])
check("of nested areas the smallest holds the point", sites.area_at("home", 0.5, 0.5)["id"] == "pantry")
check("an area is found by name too", sites.area("home", "KITCHEN")["id"] == "kitchen")
check("rename, retype and redraw", sites.update_area("home", "pantry", {"name": "Larder", "type": "storage",
      "outline": [[0, 0], [2, 0], [2, 1], [0, 1]]})["name"] == "Larder")
check("the id stays when the name changes", sites.area("home", "pantry")["id"] == "pantry")
check("an area's id and site cannot be changed", refusal(sites.update_area, "home", "pantry", {"id": "x"}).code == "invalid")
check("a rename to a taken name is refused", refusal(sites.update_area, "home", "pantry", {"name": "Hall"}).code == "name_taken")

# merge and split
merged = sites.merge_areas("home", "kitchen", "hall", {"name": "Kitchen and hall"})
check("merging folds the other area in: the outline is the hull of both",
      merged["name"] == "Kitchen and hall" and sites.area_at("home", 5, 1)["id"] == "kitchen")
check("the merged-away area is gone", refusal(sites.area, "home", "hall").status == 404)
check("an area does not merge with itself", refusal(sites.merge_areas, "home", "kitchen", "kitchen").code == "invalid")
kept, new = sites.split_area("home", "kitchen", [[3, -1], [3, 5]], "Hall")
check("splitting by a line: the area keeps the left, a new area takes the right",
      kept["id"] == "kitchen" and new["name"] == "Hall" and sites.area_at("home", 1, 3)["id"] == "kitchen"
      and sites.area_at("home", 5, 1)["id"] == "hall", (kept, new))
check("a line that misses is refused", refusal(sites.split_area, "home", "kitchen", [[99, 0], [99, 9]], "X").code == "bad_outline")

# no-go areas in the site's guardrails
sites.set_guardrails("home", [{"name": "no_go_area", "area": "Hall"}, "contact"])
check("a no-go area is stored by id", sites.guardrails("home")[0] == {"name": "no_go_area", "area": "hall"})
check("a no-go area that does not exist is refused", refusal(sites.set_guardrails, "home", [{"name": "no_go_area", "area": "moon"}]).status == 404)
check("an area a guardrail names cannot be deleted", refusal(sites.delete_area, "home", "hall").code == "area_in_use")
check("nor merged away", refusal(sites.merge_areas, "home", "kitchen", "hall").code == "area_in_use")
check("nor split, the new half would escape it", refusal(sites.split_area, "home", "hall", [[5, -1], [5, 5]], "X").code == "area_in_use")
sites.set_guardrails("home", [])
check("free again, it can be deleted", sites.delete_area("home", "hall") is None and refusal(sites.area, "home", "hall").status == 404)

# --- objects: stable ids, merged from runs --------------------------------------------------------
def rep(nid, kind, x, y, n=1, confirmed=False, **extra):
    return {"id": nid, "kind": kind, "x": x, "y": y, "n": n, "confirmed": confirmed, "confidence": 0.6, **extra}


assoc: dict = {}
ch = sites.merge_run_objects("home", [rep("nav-0", "fridge", 3.0, 1.5, unique=True), rep("nav-1", "sofa", -2.5, -1.5)], "fake-1", assoc)
check("new objects get the site's own ids", [c for c, _ in ch] == ["new", "new"] and sorted(i for _, i in ch) == ["obj-1", "obj-2"], ch)
objs = {o["kind"]: o for o in sites.objects("home")}
check("an object carries kind, position, parts, confidence, sightings, who saw it, evidence",
      objs["fridge"]["n"] == 1 and objs["fridge"]["seen_by"] == ["fake-1"] and objs["fridge"]["parts"] and objs["fridge"]["frame"] == "site")
check("not confirmed yet", not objs["fridge"]["confirmed"])
ch = sites.merge_run_objects("home", [rep("nav-0", "fridge", 3.0, 1.5, n=2, confirmed=True, unique=True),
                                      rep("nav-1", "sofa", -2.5, -1.5, n=1)], "fake-1", assoc)
check("the same navigator object again is the same site object: counted by what is new, confirmed on the second sighting",
      ch == [("confirmed", "obj-1")] and sites.object("home", "obj-1")["n"] == 2 and sites.object("home", "obj-1")["confirmed"], ch)
check("resending the same map changes nothing", sites.merge_run_objects("home", [rep("nav-0", "fridge", 3.0, 1.5, n=2, confirmed=True)], "fake-1", assoc) == [])

# a later run has its own ids: the same kind nearby is the same object
assoc2: dict = {}
ch = sites.merge_run_objects("home", [rep("nav-7", "sofa", -2.3, -1.4, n=2, confirmed=True)], "fake-1", assoc2)
check("a later run's sofa 0.22 m away is the same sofa (the 0.5 m association gate)", ch[0][1] == "obj-2" and len(sites.objects("home")) == 2, ch)
ch = sites.merge_run_objects("home", [rep("nav-8", "sofa", -1.5, -1.5)], "fake-1", assoc2)
check("a sofa 1 m from the known one is a new object", ch == [("new", "obj-3")], ch)
ch = sites.merge_run_objects("home", [rep("nav-9", "fridge", 4.0, 2.2, unique=True)], "fake-1", {})
check("a fridge 1.2 m from the known one is the same fridge: a kind a site has one of has a 1.5 m gate (drift)",
      ch[0][1] == "obj-1" and len(sites.objects("home")) == 3, ch)
ch = sites.merge_run_objects("home", [rep("nav-9", "fridge", 3.0, 3.5, unique=True)], "fake-1", {})
check("but not 2 m away", ch == [("new", "obj-4")], ch)
ch = sites.merge_run_objects("home", [rep("nav-2", "desk", 0, 0)], "second-robot", {})
check("another robot's sighting adds it to seen_by", sites.object("home", ch[0][1])["seen_by"] == ["second-robot"])
sites.merge_run_objects("home", [rep("nav-2", "desk", 0, 0, n=2)], "fake-1", {"ids": {"nav-2": ch[0][1]}, "n": {"nav-2": 1}})
check("and so does a second robot's later sighting", sites.object("home", ch[0][1])["seen_by"] == ["second-robot", "fake-1"])

# a merge that fails midway changes nothing: neither the site's objects nor the run's memory, so the same map sent again is merged whole
snapshot = sorted((o["id"], o["n"], o["x"], o["y"]) for o in sites.objects("home"))
assoc3 = {"ids": {"nav-0": "obj-1"}, "n": {"nav-0": 2}}
whole = [rep("nav-0", "fridge", 3.0, 1.5, n=5, confirmed=True, unique=True), rep("nav-p", "plant", 9.0, 9.0), {"id": "nav-bad", "kind": "plant"}]
try:
    sites.merge_run_objects("home", whole, "fake-1", assoc3)
    broke = False
except KeyError:
    broke = True
check("a merge that fails on its third object leaves the site's objects as they were (no plant, the fridge's sightings not counted)",
      broke and sorted((o["id"], o["n"], o["x"], o["y"]) for o in sites.objects("home")) == snapshot, [(o["id"], o["n"]) for o in sites.objects("home")])
check("... and the run's memory too: the fridge still counted at 2, the plant unknown", assoc3 == {"ids": {"nav-0": "obj-1"}, "n": {"nav-0": 2}}, assoc3)
ch = sites.merge_run_objects("home", whole[:2], "fake-1", assoc3)
check("the map sent again is merged whole: the fridge gains its 3 sightings, the plant is added once",
      sorted(ch) == [("new", "obj-6"), ("updated", "obj-1")] and sites.object("home", "obj-1")["n"] == snapshot[0][1] + 3
      and len([o for o in sites.objects("home") if o["kind"] == "plant"]) == 1, (ch, sites.object("home", "obj-1")["n"]))

# naming by hand
named = sites.label("home", "obj-2", "My sofa")
check("the operator names an object", named["label"] == "My sofa")
check("a label is unique in the site, case-insensitively", refusal(sites.label, "home", "obj-3", "my SOFA").code == "label_taken")
sites.merge_run_objects("home", [rep("nav-70", "sofa", -2.4, -1.45, n=3, confirmed=True)], "fake-1", {})
check("a named object is never merged away: it keeps its id and label when seen again", sites.object("home", "obj-2")["label"] == "My sofa")
check("a label can be cleared", sites.label("home", "obj-2", None)["label"] is None)
sites.label("home", "obj-2", "My sofa")
check("an unknown object is a 404", refusal(sites.label, "home", "obj-99", "x").status == 404)

# objects are in areas by geometry; none until the operator draws one
check("an object outside every outline has no area: it lists under none defined", sites.object("home", "obj-2")["area"] is None)
sites.update_area("home", "kitchen", {"outline": [[-5, -5], [5, -5], [5, 5], [-5, 5]]})
inv = sites.inventory("home")
sofa_area = sites.object("home", "obj-2")["area"]
check("after the operator draws an outline round it, the sofa is in it", sofa_area == "kitchen", sofa_area)
check("the inventory lists confirmed objects by area, with sightings and confidence",
      any(o["id"] == "obj-2" and o["n"] >= 1 and "confidence" in o for a in inv["areas"] for o in a["objects"]), inv)
check("an unconfirmed object is not in the inventory", all(o["id"] != "obj-4" for a in inv["areas"] for o in a["objects"] + inv["none_defined"]))
seed = sites.seed("home")
check("the seed for a navigator is the confirmed objects and the areas' outlines", seed["objects"] and all(o["confirmed"] for o in seed["objects"])
      and seed["areas"][0]["outline"])

# no area is created by anything but the operator's calls
before = len(sites.areas("home"))
sites.merge_run_objects("home", [rep("nav-50", "bed", 9, 9, n=5, confirmed=True)], "fake-1", {})
check("merging a run's objects creates no area", len(sites.areas("home")) == before)

# --- export and import ------------------------------------------------------------------------------
sites.update_area("home", "kitchen", {"name": "Kitchen"})
sites.delete_area("home", "pantry")
sites.set_guardrails("home", [{"name": "no_go_area", "area": "kitchen"}, "contact"])
bundle = sites.export_site("home")
check("an export is a document: format, version, the site, the operator's areas, the labelled objects, the guardrails",
      bundle["format"] == "mission-control-site" and bundle["version"] == 1 and bundle["site"]["name"] == "My flat"
      and [a["name"] for a in bundle["areas"]] == ["Kitchen"] and bundle["areas"][0]["outline"])
check("only the objects somebody named are in it: what a robot saw is the runs' to find again",
      [o["label"] for o in bundle["objects"]] == ["My sofa"] and len(sites.objects("home")) > 1, bundle["objects"])
check("a no-go area is by name, so the file does not depend on ids", bundle["guardrails"][0] == {"name": "no_go_area", "area": "Kitchen"})
import json as _json
check("it is plain JSON", _json.loads(_json.dumps(bundle)) == bundle)

other = sites.create("Copy", "flat")
rep1 = sites.import_site("copy", bundle)
check("an import into another site makes the areas, the named objects and the guardrails",
      [a["name"] for a in sites.areas("copy")] == ["Kitchen"] and [o["label"] for o in sites.objects("copy")] == ["My sofa"]
      and sites.guardrails("copy") == [{"name": "no_go_area", "area": "kitchen"}, {"name": "contact"}], rep1)
check("the report says what was created", rep1["areas"] == {"created": ["kitchen"], "updated": []} and rep1["objects"]["created"] == ["obj-1"]
      and rep1["guardrails"] == 2)
check("an imported named object is confirmed, in the site's own ids, seen by 'import'", sites.object("copy", "obj-1")["confirmed"]
      and sites.object("copy", "obj-1")["seen_by"] == ["import"])
rep2 = sites.import_site("copy", bundle)
check("importing again changes nothing: no duplicate area, object or guardrail",
      rep2["areas"] == {"created": [], "updated": ["kitchen"]} and rep2["objects"] == {"created": [], "labelled": ["obj-1"], "skipped": []}
      and len(sites.areas("copy")) == 1 and len(sites.objects("copy")) == 1 and len(sites.guardrails("copy")) == 2, rep2)
moved = _json.loads(_json.dumps(bundle))
moved["areas"][0]["outline"] = [[0, 0], [1, 0], [1, 1], [0, 1]]
moved["areas"][0]["type"] = "galley"
sites.import_site("copy", moved)
check("an area of the same name has its outline and type replaced", sites.area("copy", "kitchen")["type"] == "galley"
      and sites.area("copy", "kitchen")["outline"][2] == [1.0, 1.0])

sites.merge_run_objects("copy", [rep("nav-1", "sofa", -1.5, -1.5, n=2, confirmed=True)], "fake-1", {})
named = sites.import_site("copy", {**bundle, "objects": [{"kind": "sofa", "x": -1.5, "y": -1.4, "label": "Big sofa"}]})
check("a named object joins an unnamed one of its kind within the association gate and names it",
      named["objects"]["labelled"] == ["obj-2"] and sites.object("copy", "obj-2")["label"] == "Big sofa", named)
clash = sites.import_site("copy", {**bundle, "objects": [{"kind": "desk", "x": 5, "y": 5, "label": "my sofa"}]})
check("a label another object here already has is skipped and reported, not taken", clash["objects"]["skipped"][0]["label"] == "my sofa"
      and clash["objects"]["created"] == [] and sites.object("copy", "obj-1")["label"] == "My sofa", clash)

def bad(b):
    before = (len(sites.areas("copy")), len(sites.objects("copy")))
    e = refusal(sites.import_site, "copy", b)
    return e, before == (len(sites.areas("copy")), len(sites.objects("copy")))

e, same = bad({"format": "something-else"})
check("a file that is not a site file is refused", e.code == "bad_bundle" and same)
e, same = bad({**bundle, "version": 9})
check("a version this build does not read is refused", e.code == "bad_bundle" and same)
e, same = bad({**bundle, "areas": [{"name": "Good", "outline": [[0, 0], [9, 0], [9, 9]]}, {"name": "Bad", "outline": [[0, 0]]}]})
check("all or nothing: a bad area late in the file rolls the earlier ones back", e.code == "bad_outline" and same and refusal(sites.area, "copy", "good").status == 404)
e, same = bad({**bundle, "objects": [{"kind": "fridge", "x": 1, "y": 1}]})
check("an object with no label is refused", e.code == "bad_bundle" and same)
check("a no-go area the file's areas do not have is refused",
      refusal(sites.import_site, "copy", {**bundle, "guardrails": [{"name": "no_go_area", "area": "Nowhere"}]}).status == 404)
check("an import into a site that is not there is a 404", refusal(sites.import_site, "nope", bundle).status == 404)

# --- maps: a site's, immutable (RFC-0040 section 3.1, step S3) ------------------------------------------
import base64  # noqa: E402
import os  # noqa: E402
import stat  # noqa: E402

from runfile import gridfile  # noqa: E402


def upload(tmp_dir, tag, cells="#...#.?..#.?", w=4, h=3, res=0.05, origin=(0.0, 0.0), **extra) -> dict:
    """What an import call is sent for a pair `gridfile.write` makes: the YAML's text, the PGM in base64 (the page's own encoding)."""
    yaml = gridfile.write(tmp_dir / tag, "flat", cells, w, h, res, origin)
    return {"name": tag, "yaml": yaml.read_text(), "pgm": base64.b64encode((yaml.parent / "flat.pgm").read_bytes()).decode(), **extra}


def folders(maps_dir) -> list:
    return sorted(p.name for p in maps_dir.iterdir()) if maps_dir.exists() else []


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    maps_dir = tmp / "site-maps"
    ms = Sites(Store(None), clock, maps_dir=maps_dir)
    ms.create("Flat", "apartment")
    ms.create("Annex", "garage")
    a = upload(tmp, "First walk")
    check("a site with no map: none counted, no default, an empty list", ms.get("flat")["maps"] == 0 and ms.get("flat")["default_map"] is None and ms.maps("flat") == [])

    m = ms.import_map("flat", a)
    want_sha = gridfile.pair_sha256(a["yaml"].encode(), base64.b64decode(a["pgm"]))
    check("an import keeps a record: id, name, source grid_file, the stored format, the site frame, the grid as stored, the sha256 of the pair",
          m["id"] == "first-walk" and m["name"] == "First walk" and m["source"] == "grid_file" and m["format"] == "pgm+yaml" and m["frame"] == "site"
          and m["site"] == "flat" and m["sha256"] == want_sha and (m["width"], m["height"], m["resolution_m"], m["origin"]) == (4, 3, 0.05, [0.0, 0.0]), m)
    check("... the original (the file as received: its format and sha256), no parent, not the default, not retired, when it was made",
          m["original"] == {"format": "pgm+yaml", "sha256": want_sha} and m["parent"] is None and m["default"] is False and m["retired"] is False
          and m["created_at"] == clock() and m["provenance"] == {})
    check("... placed by the identity: the file's frame is the site's, and the record says it was not placed by hand",
          m["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"})
    stored = maps_dir / want_sha
    check("the pair is kept exactly as received, in a folder named for its sha256: the YAML's text, the PGM's bytes, nothing else",
          sorted(p.name for p in stored.iterdir()) == ["flat.pgm", "map.yaml"] and (stored / "map.yaml").read_bytes() == a["yaml"].encode()
          and (stored / "flat.pgm").read_bytes() == base64.b64decode(a["pgm"]) and folders(maps_dir) == [want_sha])
    check("... and the one reader reads the stored pair as that map", gridfile.read(stored / "map.yaml", sha256=want_sha).cells == "#...#.?..#.?")
    check("the stored files are read-only: a map is not edited in place", all(not (os.stat(p).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)) for p in stored.iterdir()))
    check("the site counts it and still has no default", ms.get("flat")["maps"] == 1 and ms.get("flat")["default_map"] is None and ms.maps("flat") == [m])
    check("a map is read by its id", ms.get_map("flat", "first-walk") == m and refusal(ms.get_map, "flat", "nope").status == 404
          and refusal(ms.get_map, "nope", "first-walk").status == 404)

    # what an import refuses, and that a refusal keeps nothing
    def refused_import(**over):
        body = {**a, "name": "Other", **over}
        before = (folders(maps_dir), len(ms.maps("flat", True)))
        e = refusal(ms.import_map, "flat", {k: v for k, v in body.items() if v is not ...})
        return e, before == (folders(maps_dir), len(ms.maps("flat", True)))

    for why, over, code in (("no name", {"name": ...}, "invalid"), ("a blank name", {"name": " "}, "invalid"), ("no yaml", {"yaml": ...}, "bad_map"),
                            ("no pgm", {"pgm": ...}, "bad_map"), ("a pgm that is not base64", {"pgm": "###"}, "bad_map"),
                            ("a pgm with one character in it that is not base64 (a lenient reader would drop it and take the rest)", {"pgm": a["pgm"][:8] + "!" + a["pgm"][8:]}, "bad_map"),
                            ("a YAML key outside the subset", {"yaml": a["yaml"] + "mode_x: 1\n"}, "bad_map"),
                            ("a YAML with no resolution", {"yaml": a["yaml"].replace("resolution", "res")}, "bad_map"),
                            ("a turned origin", {"yaml": a["yaml"].replace("0.0, 0.0, 0.0", "0.0, 0.0, 0.5")}, "bad_map"),
                            ("a P2 (ASCII) pgm", {"pgm": base64.b64encode(b"P2\n1 1\n255\n0\n").decode()}, "bad_map"),
                            ("a pgm of the wrong length", {"pgm": base64.b64encode(base64.b64decode(a["pgm"])[:-1]).decode()}, "bad_map"),
                            ("a sha256 that is not the pair received", {"sha256": "0" * 64}, "bad_map"),
                            ("a sha256 that is not a sha256", {"sha256": "abc"}, "bad_map"),
                            ("a source that is not one", {"source": "dream"}, "bad_map"),
                            ("a floor plan: it needs its converter, which this call has not", {"source": "floor_plan"}, "bad_map"),
                            ("a field it does not take", {"default": True}, "bad_map"),
                            ("provenance that is not an object", {"provenance": "me"}, "bad_map"),
                            ("an image called map.yaml", {"yaml": a["yaml"].replace("flat.pgm", "map.yaml")}, "bad_map"),
                            ("an anchor with no y", {"anchor": {"x": 1.0}}, "bad_anchor")):
        e, same = refused_import(**over)
        check(f"must fail: an import with {why} is {e.status if e else 'accepted'} {e.code if e else ''}, and nothing is kept", e is not None and e.status == 422 and e.code == code and same, e)
    e, same = refused_import(sha256="0" * 64)
    check("the wrong sha256's message names both: the pair's and the one given", want_sha in str(e) and "0" * 64 in str(e), e)
    e, same = refused_import(yaml=a["yaml"] + "mode_x: 1\n")
    check("a key outside the subset is named", "mode_x" in str(e), e)
    check("an import into a site that is not there is a 404", refusal(ms.import_map, "nope", a).status == 404)
    check("a right sha256, the pair's, is accepted", ms.import_map("flat", {**upload(tmp, "Claimed"), "sha256": gridfile.pair_sha256(
        (tmp / "Claimed" / "flat.yaml").read_bytes(), (tmp / "Claimed" / "flat.pgm").read_bytes())})["id"] == "claimed")
    ms.retire_map("flat", "claimed")
    bare = Sites(Store(None), clock)
    bare.create("S", "x")
    e = refusal(bare.import_map, "s", a)
    check("a store in memory has nowhere to keep a file: no_store, nothing recorded", e is not None and e.status == 409 and e.code == "no_store" and bare.maps("s") == [], e)

    # two imports of one pair at once: both pass the "is it there" check, one renames, the other meets a folder that is the map
    import threading  # noqa: E402

    from mission_control import sites as sites_module  # noqa: E402

    race = upload(tmp, "Race", cells="#.#.#.?.#.#.")
    race_yaml, race_pgm = race["yaml"].encode(), base64.b64decode(race["pgm"])
    race_sha = gridfile.pair_sha256(race_yaml, race_pgm)
    at_rename, real_rename, errors = threading.Barrier(2, timeout=10), os.rename, []
    sites_module.os.rename = lambda src, dst: (at_rename.wait(), real_rename(src, dst))[1]

    def keep():
        try:
            ms._keep_pair(race_sha, race_yaml, race_pgm, "flat.pgm")
        except Exception as exc:     # noqa: BLE001 - what the loser raises is the finding
            errors.append(repr(exc))

    try:
        workers = [threading.Thread(target=keep) for _ in range(2)]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
    finally:
        sites_module.os.rename = real_rename
    check("must fail: two imports of the same pair at once both succeed (the loser meets the map the winner kept), none is a 500", errors == [], errors)
    check("... one folder under the sha256, no staging folder left", (maps_dir / race_sha).is_dir() and not [n for n in folders(maps_dir) if n.startswith(".incoming")], folders(maps_dir))

    # names and ids
    check("a map's name is unique in its site, case-insensitively", refusal(ms.import_map, "flat", {**upload(tmp, "second"), "name": "FIRST walk"}).code == "name_taken")
    distinct, before_folders = upload(tmp, "Distinct", cells=".#.#.#.#.#.#"), folders(maps_dir)
    e = refusal(ms.import_map, "flat", {**distinct, "name": "first WALK"})
    check("... and the refusal keeps nothing: the pair of a refused import (a new pair) is not on disk", e.code == "name_taken" and folders(maps_dir) == before_folders, folders(maps_dir))
    e, _ = refused_import(pgm="###")
    check("a pgm that is not base64 says so", "base64" in str(e), e)
    b = ms.import_map("flat", upload(tmp, "Second", cells="#.#.#.#.#.#.", origin=(-1.0, -0.5)))
    check("a second map of the site: another id, another sha256, its own origin as stored", b["id"] == "second" and b["sha256"] != m["sha256"] and b["origin"] == [-1.0, -0.5])
    check("the list is the site's maps, oldest first", [x["id"] for x in ms.maps("flat")] == ["first-walk", "second"] and ms.get("flat")["maps"] == 2)

    # an anchor and provenance
    c = ms.import_map("flat", upload(tmp, "Placed", cells="..#...#...#.", anchor={"x": 1.5, "y": -2, "yaw": 0.5}, provenance={"scale_m": 2.1, "app": "x"}))
    check("an anchor given at import is by hand, in the site frame; provenance is kept as given",
          c["anchor"] == {"x": 1.5, "y": -2.0, "yaw": 0.5, "by": "hand"} and c["provenance"] == {"scale_m": 2.1, "app": "x"}, c)
    check("an anchor with no yaw has yaw 0", ms.import_map("flat", upload(tmp, "Yawless", cells="#.#...#...#.", anchor={"x": 1, "y": 2}))["anchor"]["yaw"] == 0.0)
    for why, anchor in (("a string", {"x": "1", "y": 0}), ("a boolean", {"x": True, "y": 0}), ("infinity", {"x": 1e999, "y": 0}), ("an extra key", {"x": 1, "y": 0, "z": 1}),
                        ("not an object", [1, 2])):
        e, same = refused_import(anchor=anchor)
        check(f"must fail: an anchor that is {why}", e is not None and e.code == "bad_anchor" and same, e)

    # one pair, two records: the files are one and are not written again
    twin = ms.import_map("flat", {**a, "name": "Same file placed again", "anchor": {"x": 3, "y": 0}})
    st0 = os.stat(stored / "map.yaml")
    check("the same pair under another name and anchor is a second record of one stored folder: the sha256 is the same, the anchor is its own",
          twin["sha256"] == m["sha256"] and twin["anchor"]["x"] == 3.0 and len([p for p in maps_dir.iterdir() if p.name == want_sha]) == 1 and twin["id"] == "same-file-placed-again")
    other = ms.import_map("annex", {**a, "name": "The same file"})
    st1 = os.stat(stored / "map.yaml")
    check("another site imports it too: still one folder, and the stored file was not written again (same inode, same mtime)",
          other["sha256"] == m["sha256"] and (st0.st_ino, st0.st_mtime_ns) == (st1.st_ino, st1.st_mtime_ns) and sorted(folders(maps_dir)).count(want_sha) == 1)
    check("... no staging folder is left behind", all(not n.startswith(".incoming") for n in folders(maps_dir)), folders(maps_dir))
    ms.retire_map("flat", twin["id"])

    # a stored file that is no longer the map: refused, never written over
    os.chmod(stored / "flat.pgm", 0o644)
    damaged = base64.b64decode(a["pgm"])[:-1] + b"\x00"       # the last pixel, free (254), turned occupied
    (stored / "flat.pgm").write_bytes(damaged)
    e = refusal(ms.import_map, "flat", {**a, "name": "Again"})
    check("a stored pair that no longer reads as its sha256 is not trusted and not repaired: map_files_damaged, the bytes as they were found",
          e is not None and e.status == 409 and e.code == "map_files_damaged" and (stored / "flat.pgm").read_bytes() == damaged and refusal(ms.get_map, "flat", "again") is not None, e)
    check("... and it is not served either", refusal(ms.map_file, "flat", "first-walk", "pgm").code == "map_files_damaged")
    (stored / "flat.pgm").write_bytes(base64.b64decode(a["pgm"]))
    os.chmod(stored / "flat.pgm", 0o444)

    # the files of a map
    p, ctype = ms.map_file("flat", "first-walk", "yaml")
    q, qtype = ms.map_file("flat", "first-walk", "pgm")
    check("the stored pair is served by name: the YAML as text, the PGM as it was uploaded",
          p.read_bytes() == a["yaml"].encode() and q.read_bytes() == base64.b64decode(a["pgm"]) and ctype.startswith("text/yaml") and qtype == "image/x-portable-graymap")
    check("an unknown map has no files", refusal(ms.map_file, "flat", "nope", "pgm").status == 404)

    # a default map: one at most
    check("making a map the default", ms.update_map("flat", "first-walk", {"default": True})["default"] is True and ms.get("flat")["default_map"] == "first-walk")
    ms.update_map("flat", "second", {"default": True})
    defaults = [x["id"] for x in ms.maps("flat") if x["default"]]
    check("making another the default takes it from the first: one default, the site says which", defaults == ["second"] and ms.get("flat")["default_map"] == "second", defaults)
    check("making the default the default again changes nothing", ms.update_map("flat", "second", {"default": True})["default"] and ms.get("flat")["default_map"] == "second")
    check("another site's default is its own", ms.update_map("annex", "the-same-file", {"default": True})["default"] and ms.get("flat")["default_map"] == "second"
          and ms.get("annex")["default_map"] == "the-same-file")
    check("default false takes it away: the site has none", ms.update_map("flat", "second", {"default": False})["default"] is False and ms.get("flat")["default_map"] is None)
    check("default is true or false", refusal(ms.update_map, "flat", "second", {"default": "yes"}).code == "invalid")
    ms.update_map("flat", "first-walk", {"default": True})

    # change: the name and the place, never the files
    r = ms.update_map("flat", "first-walk", {"name": "Walk one", "anchor": {"x": 0.25, "y": 0.5, "yaw": 1.0}})
    check("rename and place by hand: the id and the sha256 stay, the anchor says by hand, the default stays",
          r["id"] == "first-walk" and r["name"] == "Walk one" and r["sha256"] == want_sha and r["anchor"] == {"x": 0.25, "y": 0.5, "yaw": 1.0, "by": "hand"} and r["default"])
    check("... and the files are not touched (the folder is the one the sha256 names, byte for byte)",
          (stored / "map.yaml").read_bytes() == a["yaml"].encode() and (stored / "flat.pgm").read_bytes() == base64.b64decode(a["pgm"]))
    check("a rename to a taken name is refused; to its own name is not", refusal(ms.update_map, "flat", "second", {"name": "walk ONE"}).code == "name_taken"
          and ms.update_map("flat", "first-walk", {"name": "Walk one"})["name"] == "Walk one")
    for key in ("sha256", "id", "format", "source", "width", "parent", "retired", "yaml"):
        check(f"must fail: a map's {key} cannot be changed ({key} is not in name, default, anchor)", refusal(ms.update_map, "flat", "second", {key: 1}).code == "invalid")
    check("a bad anchor in a change is refused and the map is as it was", refusal(ms.update_map, "flat", "second", {"anchor": {"x": "a", "y": 0}}).code == "bad_anchor"
          and ms.get_map("flat", "second")["anchor"]["by"] == "identity")
    check("a change to a map that is not there is a 404", refusal(ms.update_map, "flat", "nope", {"name": "x"}).status == 404)

    # retire: never delete
    ms.retire_map("flat", "first-walk")
    check("a retired map leaves the list and the count, and the site has no default again", [x["id"] for x in ms.maps("flat")] == ["second", "placed", "yawless"]
          and ms.get("flat")["maps"] == 3 and ms.get("flat")["default_map"] is None)
    check("... but is not forgotten: the list can include it, and it can be read, marked retired and no longer the default",
          [x["id"] for x in ms.maps("flat", True)][0] == "first-walk" and ms.get_map("flat", "first-walk")["retired"] is True and ms.get_map("flat", "first-walk")["default"] is False)
    check("... and its files are still there, byte for byte, and served (a run's record names the map by its sha256)",
          (stored / "map.yaml").read_bytes() == a["yaml"].encode() and ms.map_file("flat", "first-walk", "pgm")[0].read_bytes() == base64.b64decode(a["pgm"]))
    check("a retired map cannot be changed or made the default, or retired again: it is gone from the working set (404)",
          refusal(ms.update_map, "flat", "first-walk", {"default": True}).status == 404 and refusal(ms.retire_map, "flat", "first-walk").status == 404)
    again = ms.import_map("flat", {**a, "name": "First walk"})
    check("its first name is free again; its id is not reused (a run's record may name it), and the files are the one folder",
          again["id"] == "first-walk-2" and again["sha256"] == want_sha and folders(maps_dir).count(want_sha) == 1)
    check("a file shared with another record survives a retire: the other site's map still serves it", ms.map_file("annex", "the-same-file", "pgm")[0].read_bytes()
          == base64.b64decode(a["pgm"]))

    # a run that uses a map keeps it from being retired
    def add_run(state, conditions, site="flat"):
        return ms.store.execute("INSERT INTO goal_runs (goal, robot, site_id, target, state, guardrails, conditions, created_at) VALUES ('{}', 'fake-1', ?, 'sim', ?, '[]', ?, 1.0)",
                                (site, state, json.dumps(conditions)))

    run_id = add_run("running", {"map": "second"})
    add_run("running", {"map": "placed"}, site="annex")
    add_run("reached", {"map": "yawless"})
    add_run("running", {})
    e = refusal(ms.retire_map, "flat", "second")
    check("a map a running goal run names is not retired: 409 map_in_use, the run's id", e is not None and e.status == 409 and e.code == "map_in_use" and e.data["runs"] == [run_id], e)
    check("... and stays listed", "second" in [x["id"] for x in ms.maps("flat")])
    ms.store.execute("UPDATE goal_runs SET state = 'cancelled' WHERE id = ?", (run_id,))
    ms.retire_map("flat", "second")
    check("once the run has ended it can be retired", "second" not in [x["id"] for x in ms.maps("flat")])
    ms.retire_map("flat", "yawless")
    check("a map only a finished run named, or no run, retires", "yawless" not in [x["id"] for x in ms.maps("flat")])
    add_run("queued", {"map": "first-walk-2"})
    check("a queued run counts too", refusal(ms.retire_map, "flat", "first-walk-2").code == "map_in_use")
    ms.retire_map("flat", "placed")
    check("a running run at another site that has a map of the same id does not hold this one", "placed" not in [x["id"] for x in ms.maps("flat")])

    # the library and the export
    bundle = ms.export_site("flat")
    check("the site's export lists its maps by name, sha256 and source, and carries no file",
          bundle["maps"] == [{"name": x["name"], "sha256": x["sha256"], "source": "grid_file"} for x in ms.maps("flat")] and bundle["maps"] and "pgm" not in str(bundle))
    check("a bundle with maps imports (the list is not read: the files download apart)", ms.import_site("annex", bundle)["guardrails"] == 0 and len(ms.maps("annex")) == 1)

    # a restart
    ms.store.close()

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    path = tmp / "db" / "mc.sqlite"
    s1 = Sites(Store(path), clock, maps_dir=tmp / "site-maps")
    s1.create("Office", "office")
    s1.import_map("office", upload(tmp, "Floor"))
    s1.update_map("office", "floor", {"default": True, "anchor": {"x": 1, "y": 2, "yaw": 0.1}})
    s1.store.close()
    s2 = Sites(Store(path), clock, maps_dir=tmp / "site-maps")
    mm = s2.get_map("office", "floor")
    check("maps, their default and their anchor survive a restart, and so do the files",
          s2.get("office")["default_map"] == "floor" and mm["anchor"]["x"] == 1.0 and mm["anchor"]["by"] == "hand"
          and s2.map_file("office", "floor", "yaml")[0].read_bytes().startswith(b"image: flat.pgm"))
    s2.store.close()

# --- a live map saved (RFC-0040 step S6): the grid a run built, kept as an import is --------------------------
LIVE = {"res_m": 0.05, "origin": [-0.1, -0.05], "width": 4, "height": 3, "cells": "#...#.?..#.?"}
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    maps_dir = tmp / "site-maps"
    ls = Sites(Store(None), clock, maps_dir=maps_dir)
    ls.create("Flat", "apartment")
    ls.create("Annex", "garage")

    def save(sid="flat", name="Run 1 map", run=1, placed=True, **kw):
        return ls.save_live_map(sid, name=name, grid=kw.pop("grid", LIVE), placed=placed, provenance={"goal_run": run, "robot": "duck-sim"}, **kw)

    m = save()
    pair = gridfile.encode(LIVE["cells"], 4, 3, 0.05, (-0.1, -0.05), "map")
    check("a saved live map is a record of source live, in the site frame, with the grid as the run built it",
          m["source"] == "live" and m["frame"] == "site" and m["id"] == "run-1-map" and m["format"] == "pgm+yaml"
          and (m["width"], m["height"], m["resolution_m"], m["origin"]) == (4, 3, 0.05, [-0.1, -0.05]), m)
    check("... the sha256 of the pair, the provenance as given, no parent, not the default, the original's format and sha256",
          m["sha256"] == gridfile.pair_sha256(*pair) and m["provenance"] == {"goal_run": 1, "robot": "duck-sim"} and m["parent"] is None
          and m["default"] is False and m["original"] == {"format": "pgm+yaml", "sha256": m["sha256"]}, m)
    check("a run that was placed is in the site frame already: the anchor is the identity, by identity", m["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}, m["anchor"])
    stored = ls.map_file("flat", "run-1-map", "yaml")[0]
    g = gridfile.read(stored, sha256=m["sha256"])
    check("the stored pair is the encoded one and reads back as the grid (cells, cell, origin)",
          stored.parent.name == m["sha256"] and (g.cells, g.width, g.height, g.resolution_m, g.origin) == (LIVE["cells"], 4, 3, 0.05, (-0.1, -0.05))
          and stored.read_bytes() == pair[0] and (stored.parent / g.image).read_bytes() == pair[1])
    check("the site counts it and still has no default (Q6: a revisit does not replace the default)", ls.get("flat")["maps"] == 1 and ls.get("flat")["default_map"] is None)

    def refused_save(**kw):
        before = (sorted(p.name for p in maps_dir.iterdir()), len(ls.maps("flat", True)))
        e = refusal(save, **kw)
        return e, before == (sorted(p.name for p in maps_dir.iterdir()), len(ls.maps("flat", True)))

    e, same = refused_save(run=1, name="Again")
    check("the same run saved twice is refused naming the map it is, and nothing is kept", e is not None and e.status == 409 and e.code == "already_saved"
          and e.data["map"] == "run-1-map" and same, e)
    e, same = refused_save(run=2, name="run 1 MAP")
    check("a name in use is refused as an import's is, and nothing is kept", e is not None and e.status == 409 and e.code == "name_taken" and same, e)
    ls.retire_map("flat", "run-1-map")
    check("once its map is retired the run can be saved again, under the name that is free", save(run=1)["id"] == "run-1-map-2")
    check("a run saved at another site is that site's own record: the same run id is not already saved there", save("annex", name="Annex only", run=1)["site"] == "annex")

    for why, kw, code, status in (("a site that is not there", {"sid": "nope"}, "not_found", 404),
                                  ("a parent that is not a map of the site", {"parent": "nope", "run": 5, "name": "P1"}, "not_found", 404),
                                  ("another site's map as its parent", {"parent": "annex-only", "run": 6, "name": "P2"}, "not_found", 404),
                                  ("a grid of no known cell: nothing was mapped", {"grid": {**LIVE, "cells": "?" * 12}, "run": 7}, "no_live_map", 422),
                                  ("a grid whose cells are not its size", {"grid": {**LIVE, "cells": LIVE["cells"][:-1]}, "run": 8}, "bad_map", 422),
                                  ("a grid with no resolution", {"grid": {k: v for k, v in LIVE.items() if k != "res_m"}, "run": 9}, "bad_map", 422),
                                  ("an empty name", {"name": " ", "run": 10}, "invalid", 422)):
        e = refusal(save, **kw)
        check(f"must fail: a save with {why} is {e.status if e else 'accepted'} {e.code if e else ''}", e is not None and e.status == status and e.code == code, e)
    check("... none of them kept a map", len(ls.maps("flat", True)) == 2 and len(ls.maps("annex", True)) == 1)

    child = save(run=11, name="Revisit", parent="run-1-map")
    check("a revision names its parent, a map of the site (a retired one too: the record is still there)", child["parent"] == "run-1-map" and ls.get_map("flat", "run-1-map")["retired"], child)
    check("the same grid saved from another run is one folder, as an import of one pair is", child["sha256"] == m["sha256"] and sorted(p.name for p in maps_dir.iterdir()).count(m["sha256"]) == 1)

    # the anchor rule (RFC-0040 3.4): a map with no place in the site frame is not made the default
    free = save(run=12, name="Own frame", placed=False)
    check("a run that was not placed is in the robot's own frame: its anchor has no `by`, the map is kept and shown", free["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": None}, free["anchor"])
    e, same = refused_save(run=13, name="Own default", placed=False, default=True)
    check("must fail: saving it as the default is refused, 422 map_not_placed, and nothing is kept", e is not None and e.status == 422 and e.code == "map_not_placed" and same, e)
    e = refusal(ls.update_map, "flat", "own-frame", {"default": True})
    check("must fail: making it the default afterwards is refused the same way", e is not None and e.status == 422 and e.code == "map_not_placed"
          and ls.get_map("flat", "own-frame")["default"] is False, e)
    check("a rename or a default false does not need a place", ls.update_map("flat", "own-frame", {"name": "Walk, own frame", "default": False})["name"] == "Walk, own frame")
    placed = ls.update_map("flat", "own-frame", {"anchor": {"x": 1.0, "y": 0.5, "yaw": 0.1}, "default": True})
    check("placed by hand it can be the default, in the same change", placed["anchor"]["by"] == "hand" and placed["default"] and ls.get("flat")["default_map"] == "own-frame", placed)
    d = save(run=14, name="Default now", default=True)
    check("a placed map saved with default takes the default from the one that had it, in the same call",
          d["default"] is True and ls.get("flat")["default_map"] == "default-now" and not ls.get_map("flat", "own-frame")["default"], d)
    check("an imported map's anchor has a `by`, as before", ls.import_map("flat", upload(tmp, "Imported"))["anchor"]["by"] == "identity")
    check("the list's order is the order they were made", [x["id"] for x in ls.maps("flat")] == ["run-1-map-2", "revisit", "own-frame", "default-now", "imported"],
          [x["id"] for x in ls.maps("flat")])

    bare = Sites(Store(None), clock)
    bare.create("S", "x")
    e = refusal(bare.save_live_map, "s", name="n", grid=LIVE, placed=True, provenance={"goal_run": 1})
    check("a store in memory has nowhere to keep a file: no_store, nothing recorded", e is not None and e.status == 409 and e.code == "no_store" and bare.maps("s") == [], e)
    ls.store.close()

# --- persistence ------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "db" / "mc.sqlite"
    s1 = Sites(Store(path), clock)
    s1.create("Office", "office")
    s1.create_area("office", "Lab", "lab", KITCHEN)
    s1.merge_run_objects("office", [rep("nav-0", "fridge", 1, 1, n=2, confirmed=True, unique=True)], "fake-1", {})
    s1.label("office", "obj-1", "Break room fridge")
    s1.set_guardrails("office", [{"name": "no_go_area", "area": "lab"}])
    s1.store.close()
    s2 = Sites(Store(path), clock)
    check("sites, areas, labelled objects and guardrails survive a restart",
          s2.get("office")["counts"] == {"areas": 1, "objects": 1, "labelled": 1} and s2.object("office", "obj-1")["label"] == "Break room fridge"
          and s2.guardrails("office") == [{"name": "no_go_area", "area": "lab"}])

finish("test_sites")
