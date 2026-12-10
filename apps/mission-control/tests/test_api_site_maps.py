"""A site's maps over HTTP (RFC-0040 section 3.1, step S3): the calls the page's Maps panel (step S4) will make, with the JSON they take and
give pinned key by key (apps/mission-control/CONTRACT.md, "Sites, areas and objects"): the library's summary on `GET /sites`, list, import
a grid file (a PGM + YAML upload), get, make default, rename, place by hand, retire, the stored files; each with its error answers, and the
bound on the body. A real socket, a real state folder, the core on a fake clock.
Run: cd apps/mission-control && uv run python tests/test_api_site_maps.py"""

import base64
import json
import socket
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from common import Clock, check, finish, make_mc

from mission_control import mcp_server
from mission_control.api import MAX_BODY, MAX_MAP_BODY, serve
from runfile import gridfile

import threading  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="site-maps-api-"))
clock = Clock()
mc = make_mc(clock, state_dir=tmp / "state")
server = serve(mc, "127.0.0.1", 0)
PORT = server.server_address[1]
BASE = f"http://127.0.0.1:{PORT}/api/v1"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def raw(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as resp:
            return resp.status, resp.headers.get("Content-Type"), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type"), exc.read()


def upload(tag, cells="#...#.?..#.?", w=4, h=3, res=0.05, origin=(0.0, 0.0), **extra) -> dict:
    yaml = gridfile.write(tmp / "src" / tag, "flat", cells, w, h, res, origin)
    return {"name": tag, "yaml": yaml.read_text(), "pgm": base64.b64encode((yaml.parent / "flat.pgm").read_bytes()).decode(), **extra}


def code(resp):
    return resp[0], resp[1].get("error", {}).get("code")


MAP_KEYS = ["anchor", "created_at", "default", "format", "frame", "height", "id", "name", "origin", "original", "parent", "provenance",
            "resolution_m", "retired", "sha256", "site", "source", "width"]

# --- the library: a site with no map -------------------------------------------------------------------------------
call("POST", "/sites", {"name": "Flat", "kind": "apartment"})
call("POST", "/sites", {"name": "Annex", "kind": "garage"})
st, b = call("GET", "/sites/flat")
check("GET /sites/{s}: a site with no map says maps 0 and default_map null, beside the counts it had",
      st == 200 and b["site"]["maps"] == 0 and b["site"]["default_map"] is None and set(b["site"]) == {"id", "name", "kind", "frame", "dock_pose", "counts", "maps", "default_map"}
      and set(b["site"]["counts"]) == {"areas", "objects", "labelled"}, b)
st, b = call("GET", "/sites")
check("GET /sites: the same summary for every site", st == 200 and [(s["id"], s["maps"], s["default_map"]) for s in b["sites"]] == [("flat", 0, None), ("annex", 0, None)])
st, b = call("GET", "/sites/flat/maps")
check("GET /sites/{s}/maps: {ok, site, frame, maps: []}", st == 200 and b == {"ok": True, "site": "flat", "frame": "site", "maps": []}, b)

# --- import ---------------------------------------------------------------------------------------------------------
first = upload("First walk")
sha = gridfile.pair_sha256(first["yaml"].encode(), base64.b64decode(first["pgm"]))
st, b = call("POST", "/sites/flat/maps", first)
m = b.get("map", {})
check("POST /sites/{s}/maps: 201 and {ok, map}", st == 201 and b["ok"] is True and set(b) == {"ok", "map"}, (st, b))
check("... the map is exactly: " + ", ".join(MAP_KEYS), sorted(m) == MAP_KEYS, sorted(m))
check("... id, site, name, source, format, frame, sha256 of the pair, the grid as stored, the file as received",
      (m["id"], m["site"], m["name"], m["source"], m["format"], m["frame"], m["sha256"]) == ("first-walk", "flat", "First walk", "grid_file", "pgm+yaml", "site", sha)
      and (m["width"], m["height"], m["resolution_m"], m["origin"]) == (4, 3, 0.05, [0.0, 0.0]) and m["original"] == {"format": "pgm+yaml", "sha256": sha}, m)
check("... not the default, not retired, no parent, no provenance, placed by the identity, made now",
      m["default"] is False and m["retired"] is False and m["parent"] is None and m["provenance"] == {} and m["created_at"] == clock()
      and m["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}, m)
check("... the stored pair is in the state folder under the pair's sha256", sorted(p.name for p in (tmp / "state" / "site-maps" / sha).iterdir()) == ["flat.pgm", "map.yaml"])
check("GET /sites/{s}: it counts the map", call("GET", "/sites/flat")[1]["site"]["maps"] == 1 and call("GET", "/sites/flat")[1]["site"]["default_map"] is None)
st, b = call("POST", "/sites/flat/maps", {**upload("Placed", cells="..#...#...#.", origin=(-1.0, -0.5)), "anchor": {"x": 1.5, "y": -2, "yaw": 0.5}, "provenance": {"scale_m": 2.1},
                                          "sha256": gridfile.pair_sha256((tmp / "src" / "Placed" / "flat.yaml").read_bytes(), (tmp / "src" / "Placed" / "flat.pgm").read_bytes())})
check("POST with an anchor, provenance and the pair's own sha256: kept, the anchor is by hand",
      st == 201 and b["map"]["anchor"] == {"x": 1.5, "y": -2.0, "yaw": 0.5, "by": "hand"} and b["map"]["provenance"] == {"scale_m": 2.1} and b["map"]["origin"] == [-1.0, -0.5], b)

# --- list, get, files -----------------------------------------------------------------------------------------------
st, b = call("GET", "/sites/flat/maps")
check("GET /sites/{s}/maps: the maps oldest first, each as above", st == 200 and [x["id"] for x in b["maps"]] == ["first-walk", "placed"] and b["maps"][0] == m, b)
st, b = call("GET", "/sites/flat/maps/first-walk")
check("GET /sites/{s}/maps/{m}: {ok, map}", st == 200 and b == {"ok": True, "map": m}, b)
st, ctype, body = raw("/sites/flat/maps/first-walk/files/yaml")
check("GET .../files/yaml: the YAML as it was uploaded, as text", st == 200 and ctype.startswith("text/yaml") and body == first["yaml"].encode(), (st, ctype))
st, ctype, body = raw("/sites/flat/maps/first-walk/files/pgm")
check("GET .../files/pgm: the PGM's bytes as uploaded, image/x-portable-graymap", st == 200 and ctype == "image/x-portable-graymap" and body == base64.b64decode(first["pgm"]), (st, ctype))
check("... and the pair the API serves is the pair the sha256 names", gridfile.parse(raw("/sites/flat/maps/first-walk/files/yaml")[2], raw("/sites/flat/maps/first-walk/files/pgm")[2]).sha256 == sha)

# --- default, rename, place by hand ---------------------------------------------------------------------------------
st, b = call("PUT", "/sites/flat/maps/first-walk", {"default": True})
check("PUT {default: true}: 200 and the map, now the default; the site says which", st == 200 and b["map"]["default"] is True and call("GET", "/sites/flat")[1]["site"]["default_map"] == "first-walk", b)
st, b = call("PUT", "/sites/flat/maps/placed", {"default": True, "name": "Placed by hand"})
st2, lst = call("GET", "/sites/flat/maps")
check("another map made the default takes it: one default in the list, the site and the list agree",
      st == 200 and [(x["id"], x["default"]) for x in lst["maps"]] == [("first-walk", False), ("placed", True)] and call("GET", "/sites")[1]["sites"][0]["default_map"] == "placed" and b["map"]["name"] == "Placed by hand", lst)
st, b = call("PUT", "/sites/flat/maps/placed", {"anchor": {"x": 0.25, "y": 0.5}})
check("PUT {anchor: {x, y}}: placed by hand, yaw 0, the sha256 and the file as they were", st == 200 and b["map"]["anchor"] == {"x": 0.25, "y": 0.5, "yaw": 0.0, "by": "hand"} and b["map"]["sha256"] != sha
      and b["map"]["default"] is True, b)
check("PUT {default: false}: the site has none", call("PUT", "/sites/flat/maps/placed", {"default": False})[1]["map"]["default"] is False and call("GET", "/sites/flat")[1]["site"]["default_map"] is None)
call("PUT", "/sites/flat/maps/first-walk", {"default": True})

# --- retire -----------------------------------------------------------------------------------------------------------
st, b = call("DELETE", "/sites/flat/maps/first-walk")
check("DELETE /sites/{s}/maps/{m}: 200 {ok: true}, the map is retired, not deleted", st == 200 and b == {"ok": True}, b)
check("... gone from the list and the count, and the site has no default", [x["id"] for x in call("GET", "/sites/flat/maps")[1]["maps"]] == ["placed"]
      and call("GET", "/sites/flat")[1]["site"]["maps"] == 1 and call("GET", "/sites/flat")[1]["site"]["default_map"] is None)
st, b = call("GET", "/sites/flat/maps?retired=1")
check("GET ...?retired=1 lists it too, marked retired and no longer the default", st == 200 and [(x["id"], x["retired"], x["default"]) for x in b["maps"]] == [("first-walk", True, False), ("placed", False, False)], b)
st, b = call("GET", "/sites/flat/maps/first-walk")
check("GET a retired map still answers, marked retired: a run that recorded its sha256 can say which map it used", st == 200 and b["map"]["retired"] is True and b["map"]["sha256"] == sha, b)
check("... and its files are still served", raw("/sites/flat/maps/first-walk/files/pgm")[2] == base64.b64decode(first["pgm"]))
check("DELETE it again is a 404, and so is a change to it", code(call("DELETE", "/sites/flat/maps/first-walk")) == (404, "not_found") and code(call("PUT", "/sites/flat/maps/first-walk", {"default": True})) == (404, "not_found"))
check("a retired map's name is free: the same file again is a new record with a new id", call("POST", "/sites/flat/maps", first)[1]["map"]["id"] == "first-walk-2")
r = mc.store.execute("INSERT INTO goal_runs (goal, robot, site_id, target, state, guardrails, conditions, created_at) VALUES ('{}', 'fake-1', 'flat', 'sim', 'running', '[]', ?, 1.0)",
                     (json.dumps({"map": "first-walk-2"}),))
st, b = call("DELETE", "/sites/flat/maps/first-walk-2")
check("DELETE a map a running goal run names: 409 map_in_use with the runs", st == 409 and b["error"]["code"] == "map_in_use" and b["error"]["runs"] == [r] and call("GET", "/sites/flat/maps/first-walk-2")[1]["map"]["retired"] is False, b)

# --- the answers to what is wrong ------------------------------------------------------------------------------------
check("an unknown site: 404 not_found on every call", all(code(x) == (404, "not_found") for x in (call("GET", "/sites/nope/maps"), call("POST", "/sites/nope/maps", first),
      call("GET", "/sites/nope/maps/x"), call("PUT", "/sites/nope/maps/x", {}), call("DELETE", "/sites/nope/maps/x"))))
check("an unknown map: 404 not_found with what and id", call("GET", "/sites/flat/maps/nope")[1]["error"] == {"code": "not_found", "message": "no map nope", "what": "map", "id": "nope"})
check("... and its files, and a file that is not yaml or pgm", code(call("GET", "/sites/flat/maps/nope/files/yaml")) == (404, "not_found") and raw("/sites/flat/maps/placed/files/png")[0] == 404)
check("a map of another site is not found under this one", code(call("GET", "/sites/annex/maps/placed")) == (404, "not_found"))
for why, body, expect in (("a name that is empty", {**first, "name": " "}, (422, "invalid")), ("no name", {k: v for k, v in first.items() if k != "name"}, (422, "invalid")),
                          ("the name of a map the site has", {**upload("Again", cells=".#.#.#.#.#.#"), "name": "PLACED BY HAND"}, (409, "name_taken")),
                          ("no pgm", {k: v for k, v in first.items() if k != "pgm"} | {"name": "x"}, (422, "bad_map")),
                          ("a pgm that is not base64", {**first, "name": "x", "pgm": "***"}, (422, "bad_map")),
                          ("a pgm with a character in it that is not base64", {**first, "name": "x", "pgm": first["pgm"][:8] + "!" + first["pgm"][8:]}, (422, "bad_map")),
                          ("a YAML key outside the subset", {**first, "name": "x", "yaml": first["yaml"] + "mode_x: 1\n"}, (422, "bad_map")),
                          ("a turned origin", {**first, "name": "x", "yaml": first["yaml"].replace("0.0, 0.0, 0.0", "0.0, 0.0, 0.5")}, (422, "bad_map")),
                          ("a P2 pgm", {**first, "name": "x", "pgm": base64.b64encode(b"P2\n1 1\n255\n0\n").decode()}, (422, "bad_map")),
                          ("a sha256 that is not the pair's", {**first, "name": "x", "sha256": "0" * 64}, (422, "bad_map")),
                          ("a floor plan, which this call does not convert", {**first, "name": "x", "source": "floor_plan"}, (422, "bad_map")),
                          ("a field it does not take", {**first, "name": "x", "default": True}, (422, "bad_map")),
                          ("an anchor that is not numbers", {**first, "name": "x", "anchor": {"x": "a", "y": 1}}, (422, "bad_anchor"))):
    resp = call("POST", "/sites/flat/maps", body)
    check(f"must fail: POST a map with {why}: {expect[0]} {expect[1]}", code(resp) == expect and resp[1]["ok"] is False and resp[1]["error"]["message"], resp)
check("the sha256's message names the pair's and the one given", sha in call("POST", "/sites/flat/maps", {**first, "name": "x", "sha256": "0" * 64})[1]["error"]["message"])
check("the YAML's message names the key", "mode_x" in call("POST", "/sites/flat/maps", {**first, "name": "x", "yaml": first["yaml"] + "mode_x: 1\n"})[1]["error"]["message"])
check("a refused import left nothing: the site's maps are what they were", [x["id"] for x in call("GET", "/sites/flat/maps")[1]["maps"]] == ["placed", "first-walk-2"]
      and sorted(p.name for p in (tmp / "state" / "site-maps").iterdir() if not p.name.startswith("."))
      == sorted({sha, gridfile.pair_sha256((tmp / "src" / "Placed" / "flat.yaml").read_bytes(), (tmp / "src" / "Placed" / "flat.pgm").read_bytes())}))
for why, body, expect in (("a name that is taken", {"name": "placed by HAND"}, (409, "name_taken")), ("an empty name", {"name": ""}, (422, "invalid")),
                          ("default that is not true or false", {"default": "yes"}, (422, "invalid")), ("an anchor with no x", {"anchor": {"y": 1}}, (422, "bad_anchor")),
                          ("the sha256", {"sha256": "0" * 64}, (422, "invalid")), ("the file", {"pgm": "AA=="}, (422, "invalid")), ("the source", {"source": "scan"}, (422, "invalid"))):
    resp = call("PUT", "/sites/flat/maps/first-walk-2", body)
    check(f"must fail: PUT a map with {why}: {expect[0]} {expect[1]}", code(resp) == expect, resp)
check("a failed change left the map as it was", call("GET", "/sites/flat/maps/first-walk-2")[1]["map"]["name"] == "First walk")
check("DELETE on the collection and PUT or POST on a file are 405", call("DELETE", "/sites/flat/maps")[0] == 405 and call("PUT", "/sites/flat/maps/placed/files/pgm", {})[0] == 405
      and call("POST", "/sites/flat/maps/placed", {})[0] == 405)

# --- the size of an upload ------------------------------------------------------------------------------------------
side = 1100
big = upload("Big", cells="." * (side * side), w=side, h=side)
size = len(json.dumps(big))
check("an upload over the ordinary 1 MB body is taken: a 1100 x 1100 grid, the pair in base64 and the YAML", MAX_BODY < size < MAX_MAP_BODY, size)
st, b = call("POST", "/sites/annex/maps", big)
check("POST a map of 1.2 million cells: 201, as stored", st == 201 and (b["map"]["width"], b["map"]["height"]) == (side, side), (st, str(b)[:200]))


def bare(request: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        s.sendall(request)
        return s.recv(4096)


over = bare(f"POST /api/v1/sites/flat/maps HTTP/1.1\r\nHost: x\r\nContent-Length: {MAX_MAP_BODY + 1}\r\n\r\n".encode())
check("a body over the map bound is refused before it is read: 413 too_large", over.startswith(b"HTTP/1.0 413") or over.startswith(b"HTTP/1.1 413"), over[:60])
other = bare(f"POST /api/v1/sites/flat/areas HTTP/1.1\r\nHost: x\r\nContent-Length: {MAX_BODY + 1}\r\n\r\n".encode())
check("every other call keeps the 1 MB bound: an area's body of 1 MB and a byte is 413 (a site's, which may carry its first map, and a floor plan preview take the map bound)", other.startswith(b"HTTP/1.0 413") or other.startswith(b"HTTP/1.1 413"), other[:60])
other = bare(f"PUT /api/v1/sites/flat/maps/placed HTTP/1.1\r\nHost: x\r\nContent-Length: {MAX_BODY + 1}\r\n\r\n".encode())
check("... including a change to a map", other.startswith(b"HTTP/1.0 413") or other.startswith(b"HTTP/1.1 413"), other[:60])

# --- the agent's MCP server does not take maps in -------------------------------------------------------------------
check("the MCP server may not import, change or retire a map (its allow-list has no map call)",
      not any(m_ == meth and rx.match(path) for m_, rx in mcp_server.ALLOWED for meth, path in (("POST", "/sites/x/maps"), ("PUT", "/sites/x/maps/y"), ("DELETE", "/sites/x/maps/y"))))

# --- the export names the maps, a restart keeps them ----------------------------------------------------------------
st, b = call("POST", "/sites/flat/export")
check("POST /sites/{s}/export: the bundle lists the maps by name, sha256 and source, and carries no file",
      st == 200 and b["bundle"]["maps"] == [{"name": "Placed by hand", "sha256": b["bundle"]["maps"][0]["sha256"], "source": "grid_file"}, {"name": "First walk", "sha256": sha, "source": "grid_file"}]
      and b["bundle"]["version"] == 1, b["bundle"]["maps"])
server.shutdown()
mc.close()
mc2 = make_mc(Clock(), state_dir=tmp / "state")
check("after a restart the maps, the default and the files are there", [x["id"] for x in mc2.sites.maps("flat")] == ["placed", "first-walk-2"]
      and mc2.sites.map_file("flat", "placed", "pgm")[0].is_file())
mc2.close()

# --- no state folder: nowhere to keep a file ------------------------------------------------------------------------
mc3 = make_mc(Clock())
server3 = serve(mc3, "127.0.0.1", 0)
threading.Thread(target=server3.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server3.server_address[1]}/api/v1"
call("POST", "/sites", {"name": "Flat", "kind": "apartment"})
resp = call("POST", "/sites/flat/maps", first)
check("a Mission Control with no state folder has nowhere to keep a map: 409 no_store, nothing recorded",
      code(resp) == (409, "no_store") and call("GET", "/sites/flat/maps")[1]["maps"] == [], resp)
server3.shutdown()
mc3.close()

finish("test_api_site_maps")
