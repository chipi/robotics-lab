"""RFC-0040 step S4 over HTTP: a floor plan imported into a site, previewed without a site, an ad hoc site made with its first map in one call, `kind` optional,
the PNG preview of a stored map and the picture as received. A real socket, a real state folder.
Run: cd apps/mission-control && uv run python tests/test_api_floor_plan.py"""

import base64
import hashlib
import io
import json
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from common import Clock, check, finish, make_mc
from floorplan_fixture import apartment, room

from mission_control.api import MAX_MAP_BODY, serve
from runfile import floorplan, gridfile

tmp = Path(tempfile.mkdtemp(prefix="floor-plan-api-"))
mc = make_mc(Clock(), state_dir=tmp / "state")
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def raw(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=30) as resp:
            return resp.status, resp.headers.get("Content-Type"), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type"), exc.read()


def code(resp):
    return resp[0], resp[1].get("error", {}).get("code")


def body_of(canvas_meta, data, **over):
    c, meta = canvas_meta
    out = {"image": base64.b64encode(data).decode(), "scale": meta["scale"], "origin": meta["origin"], "inside": meta["inside"]}
    out.update(over)
    return out


canvas, meta = room()
png = canvas.png()
plan_body = lambda **o: body_of((canvas, meta), png, **o)       # noqa: E731
direct = floorplan.convert(png, scale_from=meta["scale"]["from"], scale_to=meta["scale"]["to"], length_m=3.0, origin=meta["origin"], inside=meta["inside"])

# --- kind is optional (RFC-0040 Q9) ------------------------------------------------------------------------------------------------------------
st, b = call("POST", "/sites", {"name": "Somewhere"})
check("POST /sites with a name only: 201, kind is 'place'", st == 201 and b["site"]["kind"] == "place", (st, b))
check("a kind that is blank is still refused", code(call("POST", "/sites", {"name": "Blank", "kind": " "}))[0] == 422)
check("a kind that is given is kept", call("POST", "/sites", {"name": "Flat", "kind": "apartment"})[1]["site"]["kind"] == "apartment")

# --- the preview: no site, nothing stored ------------------------------------------------------------------------------------------------------
st, b = call("POST", "/floor-plans/preview", plan_body())
pv = b.get("preview", {})
check("POST /floor-plans/preview: 200 {ok, preview} with the grid as a PNG and its numbers", st == 200 and b["ok"] and sorted(pv) == [
    "extent_m", "free_area_m2", "free_cells", "height", "image_size", "leaks", "metres_per_pixel", "occupied_cells", "origin", "png", "resolution_m",
    "rotation_rad", "unknown_cells", "width"], (st, sorted(pv)))
check("... the numbers are the converter's", (pv["width"], pv["height"], pv["origin"], pv["free_cells"], pv["occupied_cells"], pv["leaks"], pv["image_size"]) ==
      (direct.width, direct.height, list(direct.origin), direct.free, direct.occupied, False, [400, 300]) and pv["extent_m"] == [4.0, 3.0], pv)
check("... the PNG is the grid's, the first row the top", base64.b64decode(pv["png"]) == floorplan.preview_png(direct.cells, direct.width, direct.height))
check("... nothing is stored: no map, no folder", call("GET", "/sites/flat/maps")[1]["maps"] == [] and not (tmp / "state" / "site-maps").exists() and not (tmp / "state" / "site-originals").exists())
check("a preview with a key it does not take is refused, naming it", code(call("POST", "/floor-plans/preview", plan_body(name="x"))) == (422, "bad_map"))
check("a preview with no scale: 422 naming what is missing", (lambda r: r[0] == 422 and "scale" in r[1]["error"]["message"])(call("POST", "/floor-plans/preview", {"image": "AA==", "origin": [1, 1], "inside": [1, 1]})))
leaky = room()
leaky[0].rect(346, 100, 350, 140, 255)
st, b = call("POST", "/floor-plans/preview", body_of(leaky, leaky[0].png()))
check("a gap in the wall: the preview says leaks and still answers", st == 200 and b["preview"]["leaks"] is True and b["preview"]["free_cells"] > pv["free_cells"])
check("a point outside the image is a 422 naming it", (lambda r: r[0] == 422 and "outside the image" in r[1]["error"]["message"])(call("POST", "/floor-plans/preview", plan_body(origin=[999, 999]))))
check("not base64 and not an image", code(call("POST", "/floor-plans/preview", plan_body(image="***"))) == (422, "bad_map")
      and code(call("POST", "/floor-plans/preview", plan_body(image=base64.b64encode(b"hello").decode()))) == (422, "bad_map"))

# --- the import ------------------------------------------------------------------------------------------------------------------------------------
st, b = call("POST", "/sites/flat/maps", {**plan_body(image_name="my-room.png"), "name": "Floor plan", "source": "floor_plan"})
m = b.get("map", {})
check("POST /sites/{s}/maps source floor_plan: 201 and a map", st == 201 and m["source"] == "floor_plan" and m["name"] == "Floor plan" and m["id"] == "floor-plan", (st, b))
check("... stored as the converter made it: size, cell, origin", (m["width"], m["height"], m["resolution_m"], m["origin"]) == (direct.width, direct.height, 0.05, list(direct.origin)))
check("... placed by the identity until the operator places it", m["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"} and m["default"] is False and m["format"] == "pgm+yaml")
fsha = hashlib.sha256(png).hexdigest()
check("... the original is the picture as received: format, name, sha256, size, file", m["original"] == {"format": "png", "name": "my-room.png", "sha256": fsha, "bytes": len(png),
      "file": f"{fsha}.png", "width": 400, "height": 300}, m["original"])
check("... the provenance is what the operator gave and the scale it made", m["provenance"]["scale"] == {**meta["scale"], "metres_per_pixel": 0.01} and m["provenance"]["origin"] == meta["origin"]
      and m["provenance"]["inside"] == meta["inside"] and m["provenance"]["leaks"] is False and m["provenance"]["wall_below"] == 128, m["provenance"])
stored = gridfile.read(tmp / "state" / "site-maps" / m["sha256"] / "map.yaml", sha256=m["sha256"])
check("... the stored pair reads back as the converter's grid, and its sha256 is the map's", stored.cells == direct.cells and stored.image == "floor_plan.pgm")
check("... the picture is kept read only under its own sha256", (tmp / "state" / "site-originals" / f"{fsha}.png").read_bytes() == png and not ((tmp / "state" / "site-originals" / f"{fsha}.png").stat().st_mode & 0o222))
st, ctype, data = raw("/sites/flat/maps/floor-plan/files/original")
check("GET .../files/original: the picture, image/png, byte for byte", st == 200 and ctype == "image/png" and data == png, (st, ctype))
st, ctype, data = raw("/sites/flat/maps/floor-plan/files/pgm")
check("GET .../files/pgm: the stored image", st == 200 and data.startswith(b"P5\n80 60\n255\n"))
st, ctype, data = raw("/sites/flat/maps/floor-plan/image")
check("GET .../image: a PNG of the grid, no-cache", st == 200 and ctype == "image/png" and data == floorplan.preview_png(direct.cells, direct.width, direct.height), (st, ctype))
check("the image of a map that is not there is 404", raw("/sites/flat/maps/nope/image")[0] == 404 and raw("/sites/nope/maps/floor-plan/image")[0] == 404)

st, b2 = call("POST", "/sites/flat/maps", {**plan_body(), "name": "Same picture again", "source": "floor_plan"})
check("the same picture and marks again under another name: its own record, the one stored pair and picture", st == 201 and b2["map"]["sha256"] == m["sha256"]
      and len(list((tmp / "state" / "site-originals").iterdir())) == 1 and len(list((tmp / "state" / "site-maps").iterdir())) == 1, (st, b2))
check("a name that is taken: 409 name_taken, and no new files", code(call("POST", "/sites/flat/maps", {**plan_body(), "name": "floor plan", "source": "floor_plan"})) == (409, "name_taken"))
st, b3 = call("POST", "/sites/flat/maps", {**plan_body(x_axis=[50, 150]), "name": "Turned", "source": "floor_plan", "anchor": {"x": 1, "y": 2, "yaw": 0.25}})
check("an x_axis and an anchor by hand: stored, the grid turned a quarter, by: hand", st == 201 and b3["map"]["anchor"] == {"x": 1.0, "y": 2.0, "yaw": 0.25, "by": "hand"}
      and b3["map"]["provenance"]["x_axis"] == [50, 150] and (b3["map"]["width"], b3["map"]["height"]) == (60, 80), (st, b3))

leak_body = {**body_of(leaky, leaky[0].png()), "name": "Leaky", "source": "floor_plan"}
st, b = call("POST", "/sites/flat/maps", leak_body)
check("a plan whose fill leaks is refused: 422 floor_plan_leaks, nothing kept", code((st, b)) == (422, "floor_plan_leaks") and "gap" in b["error"]["message"]
      and len(call("GET", "/sites/flat/maps")[1]["maps"]) == 3)
st, b = call("POST", "/sites/flat/maps", {**leak_body, "accept_leak": True})
check("... imported with accept_leak: 201, the provenance says it leaked", st == 201 and b["map"]["provenance"]["leaks"] is True, (st, b))
check("accept_leak that is not a boolean is refused", code(call("POST", "/sites/flat/maps", {**leak_body, "accept_leak": "yes", "name": "Q"}))[0] == 422)

for what, over in (("a scale of two equal points", {"scale": {"from": [10, 10], "to": [10, 10], "length_m": 1}}), ("a scale with an extra key", {"scale": {**meta["scale"], "unit": "ft"}}),
                   ("a length of zero", {"scale": {**meta["scale"], "length_m": 0}}), ("a seed on a wall", {"inside": [52, 150]}), ("a yaml in a floor plan", {"yaml": "x"}),
                   ("a sha256 in a floor plan", {"sha256": "0" * 64}), ("a name that is empty", {"name": " "}), ("a cell of 5 m", {"resolution_m": 5})):
    st, b = call("POST", "/sites/flat/maps", {**plan_body(), "name": "R " + what, "source": "floor_plan", **over})
    check(f"refused, 422 and nothing kept: {what}", st == 422 and b["error"]["code"] in ("bad_map", "invalid") and len(call("GET", "/sites/flat/maps")[1]["maps"]) == 4, (st, b))

# --- the image of a grid file's map -------------------------------------------------------------------------------------------------------------
yaml = gridfile.write(tmp / "src", "flat", "#..#?..#.?.?", 4, 3, 0.05, (0.0, 0.0))
st, b = call("POST", "/sites/flat/maps", {"name": "Grid", "yaml": yaml.read_text(), "pgm": base64.b64encode((tmp / "src" / "flat.pgm").read_bytes()).decode()})
st, ctype, data = raw("/sites/flat/maps/grid/image")
check("the image of a grid file's map is its PNG as well", st == 200 and data == floorplan.preview_png("#..#?..#.?.?", 4, 3))
check("... and it has no original picture: 404", raw("/sites/flat/maps/grid/files/original")[0] == 404)

# --- an ad hoc site: the site and its first map in one call ---------------------------------------------------------------------------------
st, b = call("POST", "/sites", {"name": "Apartment B", "map": {**plan_body(), "name": "Plan", "source": "floor_plan"}})
check("POST /sites with a map: 201 {site, map}, the site says it has one map", st == 201 and b["site"]["maps"] == 1 and b["site"]["kind"] == "place" and b["map"]["site"] == "apartment-b"
      and b["map"]["source"] == "floor_plan", (st, b))
before = call("GET", "/sites")[1]["sites"]
st, b = call("POST", "/sites", {"name": "Apartment C", "map": {**plan_body(inside=[52, 150]), "name": "Plan", "source": "floor_plan"}})
check("a map that is refused leaves no site: 422 and the list is as it was, the name is free", code((st, b)) == (422, "bad_map") and call("GET", "/sites")[1]["sites"] == before)
check("... a name that is taken is 409 and no map is stored", code(call("POST", "/sites", {"name": "Apartment B", "map": {**plan_body(), "name": "P2", "source": "floor_plan"}})) == (409, "name_taken")
      and len(call("GET", "/sites/apartment-b/maps")[1]["maps"]) == 1)
check("... a map that is not an object is refused", code(call("POST", "/sites", {"name": "Apartment D", "map": "yes"}))[0] == 422 and len(call("GET", "/sites")[1]["sites"]) == len(before))
st, b = call("POST", "/sites", {"name": "Apartment E", "map": {"name": "Grid", "yaml": yaml.read_text(), "pgm": base64.b64encode((tmp / "src" / "flat.pgm").read_bytes()).decode()}})
check("an ad hoc site with a grid file works the same", st == 201 and b["map"]["source"] == "grid_file" and b["site"]["maps"] == 1, (st, b))

# --- the apartment, as the acceptance imports it -----------------------------------------------------------------------------------------------
adata, am = apartment()
st, b = call("POST", "/sites", {"name": "The apartment", "kind": "apartment", "map": {"name": "Floor plan of the apartment", "source": "floor_plan", "image": base64.b64encode(adata).decode(),
            "image_name": "apartment.png", "scale": am["scale"], "origin": am["origin"], "inside": am["inside"], "anchor": {"x": -4.0, "y": -3.0, "yaw": 0.0}}})
am_map = b.get("map", {})
check("the simulated apartment's plan imported with its anchor by hand at the scene's corner", st == 201 and am_map["anchor"] == {"x": -4.0, "y": -3.0, "yaw": 0.0, "by": "hand"}
      and (am_map["width"], am_map["height"]) == (184, 144), (st, str(b)[:300]))
st, b = call("PUT", "/sites/the-apartment/maps/floor-plan-of-the-apartment", {"default": True})
check("made the site's default", st == 200 and b["map"]["default"] is True and call("GET", "/sites/the-apartment")[1]["site"]["default_map"] == "floor-plan-of-the-apartment")

# --- the bound ---------------------------------------------------------------------------------------------------------------------------------------
import socket  # noqa: E402


def bare(request: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=5) as s:
        s.sendall(request)
        return s.recv(4096)


for path in ("/sites", "/floor-plans/preview"):
    over = bare(f"POST /api/v1{path} HTTP/1.1\r\nHost: x\r\nContent-Length: {MAX_MAP_BODY + 1}\r\n\r\n".encode())
    check(f"POST {path} takes the map bound and refuses one byte over it: 413", over.split(b" ")[1] == b"413", over[:40])

server.shutdown()
finish("test_api_floor_plan")
