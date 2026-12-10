"""Sites, areas and the site's objects (RFC-0014 §3.5). A site is a named place with a kind and a frame;
its areas are polygons the OPERATOR draws (nothing here creates one on a robot's say-so); its objects
carry Mission Control's own stable ids, merged in from the runs that see them."""

import base64
import binascii
import copy
import hashlib
import math
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from runfile import floorplan, gridfile

from . import geometry, planning
from .errors import ApiError, conflict, invalid, not_found
from .store import dumps, loads

# RFC-0016 / semantic_map.py: a detection this close to an object of its kind is that object; for a
# kind a site has one of (the fridge) the gate is wider, because the belief drifts between sightings.
ASSOC_M = 0.5
UNIQUE_M = 1.5
POSITION_BLEND = 0.3
MAX_EVIDENCE = 5
EXPORT_FORMAT = "mission-control-site"
# A site's maps (RFC-0040 section 3.1): the sources a map may have, which of them this build imports (the rest need a converter: steps S4
# to S6), the stored format, and the names of the stored pair (its folder is named for its sha256)
MAP_SOURCES = ("floor_plan", "scan", "grid_file", "live")
MAP_IMPORTS = ("grid_file", "floor_plan")
FLOOR_PLAN_KEYS = {"scale", "origin", "x_axis", "inside", "image", "image_name", "resolution_m", "wall_below"}
FLOOR_PLAN_IMAGE = "floor_plan"
MAP_FORMAT = "pgm+yaml"
MAP_YAML = "map.yaml"
MAP_IMAGE = "map"       # a saved live map's image is map.pgm: the pair is the grid alone, so one grid is one pair whoever saved it
MAP_PGM_TYPE = "image/x-portable-graymap"
UNPLACED = "this map has no place in the site frame: its run was not placed with a start pose, so its grid is in the robot's own frame; place it by hand (anchor) first"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "x"


def _name(value, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise invalid(f"{what} must be a non-empty string")
    return value.strip()


def _finite(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise invalid(f"{what} must be a finite number", "bad_anchor")
    return float(value)


def _anchor(value) -> dict:
    """An anchor the operator gives: {x, y, yaw?} of the map's file frame in the site frame (RFC-0040 3.4), placed by hand."""
    if not isinstance(value, dict) or set(value) - {"x", "y", "yaw"} or "x" not in value or "y" not in value:
        raise invalid("anchor is {x, y, yaw?}: the pose of the map's origin in the site frame, metres and radians", "bad_anchor")
    return {"x": _finite(value["x"], "anchor x"), "y": _finite(value["y"], "anchor y"), "yaw": _finite(value.get("yaw", 0.0), "anchor yaw"), "by": "hand"}


class Sites:
    def __init__(self, store, wall=time.time, maps_dir=None):
        """`maps_dir`: the folder the maps' files are kept in (one folder per map, named for the sha256 of its pair); None for a store in
        memory, which has nowhere to keep a file, so it imports none."""
        self.store = store
        self._wall = wall
        self.maps_dir = Path(maps_dir) if maps_dir is not None else None

    # --- sites ---------------------------------------------------------------------------------

    def create_with_map(self, name, kind, map_body) -> tuple:
        """An ad hoc site (RFC-0040 section 3.1): the site and its first map in one transaction, so a map that is refused leaves no site."""
        if not isinstance(map_body, dict):
            raise invalid("map is an import body: {name, yaml, pgm} or a floor plan", "bad_map")
        with self.store.transaction():
            site = self.create(name, kind)
            return site, self.import_map(site["id"], map_body)

    def create(self, name, kind=None) -> dict:
        name, kind = _name(name, "name"), _name(kind, "kind") if kind is not None else "place"
        with self.store.transaction():
            self._unique_site_name(name)
            ids = {r["id"] for r in self.store.all("SELECT id FROM sites")}
            sid, n = _slug(name), 1
            while sid in ids:
                n += 1
                sid = f"{_slug(name)}-{n}"
            now = self._wall()
            self.store.execute("INSERT INTO sites (id, name, kind, created_at, updated_at) VALUES (?,?,?,?,?)",
                               (sid, name, kind, now, now))
        return self.get(sid)

    def _unique_site_name(self, name: str, except_id: str | None = None) -> None:
        for r in self.store.all("SELECT id, name FROM sites WHERE retired = 0"):
            if r["name"].lower() == name.lower() and r["id"] != except_id:
                raise conflict("name_taken", f"a site called {r['name']!r} exists")

    def _row(self, sid: str, *, retired_ok: bool = False) -> dict:
        row = self.store.one("SELECT * FROM sites WHERE id = ?", (sid,))
        if row is None or (row["retired"] and not retired_ok):
            raise not_found("site", sid)
        return row

    def get(self, sid: str) -> dict:
        row = self._row(sid)
        return {
            "id": row["id"], "name": row["name"], "kind": row["kind"], "frame": row["frame"],
            "dock_pose": loads(row["dock_pose"]),
            "counts": {
                "areas": self.store.one("SELECT COUNT(*) AS n FROM areas WHERE site_id = ?", (sid,))["n"],
                "objects": self.store.one("SELECT COUNT(*) AS n FROM objects WHERE site_id = ?", (sid,))["n"],
                "labelled": self.store.one("SELECT COUNT(*) AS n FROM objects WHERE site_id = ? AND label IS NOT NULL",
                                           (sid,))["n"],
            },
            "maps": self.store.one("SELECT COUNT(*) AS n FROM site_maps WHERE site_id = ? AND retired = 0", (sid,))["n"],
            "default_map": self.default_map(sid),
        }

    def list(self) -> list:
        return [self.get(r["id"]) for r in self.store.all("SELECT id FROM sites WHERE retired = 0 ORDER BY created_at, rowid")]

    def update(self, sid: str, name=None, kind=None) -> dict:
        row = self._row(sid)
        name = _name(name, "name") if name is not None else row["name"]
        kind = _name(kind, "kind") if kind is not None else row["kind"]
        self._unique_site_name(name, sid)
        self.store.execute("UPDATE sites SET name = ?, kind = ?, updated_at = ? WHERE id = ?", (name, kind, self._wall(), sid))
        return self.get(sid)

    def retire(self, sid: str) -> None:
        self._row(sid)
        robots = [r["robot_id"] for r in self.store.all("SELECT robot_id FROM robot_sites WHERE site_id = ?", (sid,))]
        if robots:
            raise conflict("site_in_use", f"robots are at this site: {', '.join(robots)}", robots=robots)
        self.store.execute("UPDATE sites SET retired = 1, updated_at = ? WHERE id = ?", (self._wall(), sid))

    def set_dock_if_unset(self, sid: str, pose: dict) -> None:
        """The first run at a site sets the site frame from where it starts (§3.5.1)."""
        if self._row(sid)["dock_pose"] is None:
            self.store.execute("UPDATE sites SET dock_pose = ? WHERE id = ?", (dumps(pose), sid))

    # --- the robot's site ----------------------------------------------------------------------

    def robot_site(self, robot_id: str) -> str | None:
        row = self.store.one("SELECT site_id FROM robot_sites WHERE robot_id = ?", (robot_id,))
        return row["site_id"] if row else None

    def robot_frame(self, robot_id: str) -> str | None:
        """Whether a robot's pose is in its site's frame (RFC-0036 3.2). "dock": its run set the site's dock; "placed": its latest
        started run there began from a pose the operator placed on the site; "own": neither, so its pose is in a frame of its own
        and nothing on the site's map may be drawn against it; "unset": the site has no dock yet; None: no site. A robot restarted
        since cannot be seen from here: its frame is what its last run left."""
        sid = self.robot_site(robot_id)
        if sid is None:
            return None
        dock = loads(self._row(sid)["dock_pose"])
        if dock is None:
            return "unset"
        if dock.get("robot") == robot_id:
            return "dock"
        last = self.store.one("SELECT conditions FROM goal_runs WHERE robot = ? AND site_id = ? AND started_at IS NOT NULL ORDER BY id DESC LIMIT 1",
                              (robot_id, sid))
        return "placed" if last and "start_pose" in (loads(last["conditions"]) or {}) else "own"

    def assign_robot(self, robot_id: str, sid: str | None) -> None:
        """A robot is at one site at a time (§3.1.1)."""
        if sid is None:
            self.store.execute("DELETE FROM robot_sites WHERE robot_id = ?", (robot_id,))
            return
        self._row(sid)
        self.store.execute("INSERT INTO robot_sites (robot_id, site_id) VALUES (?, ?) "
                           "ON CONFLICT(robot_id) DO UPDATE SET site_id = excluded.site_id", (robot_id, sid))

    # --- maps: a site's, immutable (RFC-0040 section 3.1) -----------------------------------------
    # A map is a record and a pair of files. The files are written once, in a folder named for the sha256 of the pair, and never changed
    # or deleted (a run may have used them); the record's name, default flag and anchor change, a retired map stays. A revision is a new map.

    def default_map(self, sid: str) -> str | None:
        row = self.store.one("SELECT id FROM site_maps WHERE site_id = ? AND is_default = 1", (sid,))
        return row["id"] if row else None

    def _map_row(self, sid: str, mid: str, *, retired_ok: bool = False) -> dict:
        self._row(sid)
        row = self.store.one("SELECT * FROM site_maps WHERE site_id = ? AND id = ?", (sid, mid))
        if row is None or (row["retired"] and not retired_ok):
            raise not_found("map", mid)
        return row

    @staticmethod
    def _map_view(row: dict) -> dict:
        return {"id": row["id"], "site": row["site_id"], "name": row["name"], "source": row["source"], "original": loads(row["original"]),
                "format": row["format"], "frame": "site", "anchor": loads(row["anchor"]), "resolution_m": row["resolution_m"],
                "width": row["width"], "height": row["height"], "origin": loads(row["origin"]), "created_at": row["created_at"],
                "sha256": row["sha256"], "provenance": loads(row["provenance"]), "parent": row["parent"],
                "default": bool(row["is_default"]), "retired": bool(row["retired"])}

    def maps(self, sid: str, include_retired: bool = False) -> list:
        self._row(sid)
        rows = self.store.all("SELECT * FROM site_maps WHERE site_id = ?" + ("" if include_retired else " AND retired = 0")
                              + " ORDER BY created_at, rowid", (sid,))
        return [self._map_view(r) for r in rows]

    def get_map(self, sid: str, mid: str) -> dict:
        """A retired map is still readable: a run that recorded its sha256 can always say which map it used."""
        return self._map_view(self._map_row(sid, mid, retired_ok=True))

    def _check_map_name(self, sid: str, name: str, except_id: str | None = None) -> None:
        for r in self.store.all("SELECT id, name FROM site_maps WHERE site_id = ? AND retired = 0", (sid,)):
            if r["name"].lower() == name.lower() and r["id"] != except_id:
                raise conflict("name_taken", f"this site has a map called {r['name']!r}")

    def _keep_pair(self, sha: str, yaml_bytes: bytes, pgm_bytes: bytes, image: str) -> None:
        """The pair on disk under its sha256, once. A folder that is there already is the same map (the name is the content): it is
        checked and left as it is, never written over; a folder that no longer reads as that map is refused, not repaired."""
        if self.maps_dir is None:
            raise conflict("no_store", "this Mission Control has no state folder, so a map's files have nowhere to be kept")
        final = self.maps_dir / sha

        def already_kept() -> bool:
            if not final.exists():
                return False
            try:
                gridfile.read(final / MAP_YAML, sha256=sha)
            except gridfile.GridFileError as exc:
                raise conflict("map_files_damaged", f"the stored files of the map {sha} are not that map any more ({exc}); they were not "
                                                    f"overwritten", sha256=sha) from None
            return True

        if already_kept():
            return
        stage = self.maps_dir / f".incoming-{uuid.uuid4().hex}"
        stage.mkdir(parents=True)
        try:
            (stage / MAP_YAML).write_bytes(yaml_bytes)
            (stage / image).write_bytes(pgm_bytes)
            gridfile.read(stage / MAP_YAML, sha256=sha)         # what was written is the map the sha256 is of
            for f in stage.iterdir():
                f.chmod(0o444)
            try:
                os.rename(stage, final)
            except OSError:
                if not already_kept():      # an import of the same pair renamed first (ENOTEMPTY): its folder is this map
                    raise
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def import_map(self, sid: str, body: dict) -> dict:
        """A grid file, a ROS PGM + YAML pair, as an upload: `yaml` the YAML's text, `pgm` the PGM's bytes in base64, `name`, optional
        `sha256` (the pair's, as the sender computed it: refused when it is not the pair received), `anchor` {x, y, yaw?} (else the
        identity: the file's frame is the site's) and `provenance` (an object, kept as given). Checked whole by the one reader
        (runfile.gridfile: the YAML subset, a P5 PGM) before anything is kept; the pair is kept exactly as received."""
        self._row(sid)
        source = body.get("source", "grid_file")
        if source not in MAP_SOURCES:
            raise invalid(f"source is one of {', '.join(MAP_SOURCES)}, not {source!r}", "bad_map")
        if source not in MAP_IMPORTS:
            raise invalid(f"a {source} map is not imported by this call: it needs its own converter (this one takes {', '.join(MAP_IMPORTS)})", "bad_map")
        if source == "floor_plan":
            return self._import_floor_plan(sid, body)
        extra = set(body) - {"name", "source", "yaml", "pgm", "sha256", "anchor", "provenance"}
        if extra:
            raise invalid(f"a map import takes name, source, yaml, pgm, sha256, anchor and provenance, not {sorted(extra)}", "bad_map")
        name = _name(body.get("name"), "name")
        text, encoded, claimed = body.get("yaml"), body.get("pgm"), body.get("sha256")
        if not isinstance(text, str) or not isinstance(encoded, str):
            raise invalid("yaml is the YAML file's text and pgm the PGM file in base64", "bad_map")
        if claimed is not None and not (isinstance(claimed, str) and re.fullmatch(r"[0-9a-f]{64}", claimed)):
            raise invalid("sha256 is 64 lowercase hex digits: the pair's, as pair_sha256 computes it", "bad_map")
        provenance = body.get("provenance", {})
        if not isinstance(provenance, dict):
            raise invalid("provenance is an object", "bad_map")
        anchor = _anchor(body["anchor"]) if body.get("anchor") is not None else {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}
        try:
            pgm_bytes = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise invalid("pgm is not base64", "bad_map") from None
        yaml_bytes = text.encode("utf-8")
        try:
            grid = gridfile.parse(yaml_bytes, pgm_bytes, "upload.yaml", claimed)
        except gridfile.GridFileError as exc:
            raise invalid(str(exc), "bad_map") from None
        if grid.image == MAP_YAML:
            raise invalid(f"the image is called {MAP_YAML!r}, the name the stored YAML has: rename the PGM", "bad_map")
        with self.store.transaction():
            self._check_map_name(sid, name)
            return self._store_map(sid, name, source, anchor, provenance, None, False, grid, yaml_bytes, pgm_bytes)

    def _store_map(self, sid, name, source, anchor, provenance, parent, default, grid, yaml_bytes, pgm_bytes, original=None, before=None) -> dict:
        """The pair kept and the record written, in the caller's transaction (the name already checked): what an import and a saved live
        map have in common, so the two are stored one way."""
        if before is not None:
            before()
        self._keep_pair(grid.sha256, yaml_bytes, pgm_bytes, grid.image)
        ids = {r["id"] for r in self.store.all("SELECT id FROM site_maps WHERE site_id = ?", (sid,))}     # retired ids are not reused
        mid, n = _slug(name), 1
        while mid in ids:
            n += 1
            mid = f"{_slug(name)}-{n}"
        if default:
            self.store.execute("UPDATE site_maps SET is_default = 0 WHERE site_id = ? AND is_default = 1", (sid,))
        now = self._wall()
        self.store.execute(
            "INSERT INTO site_maps (site_id, id, name, source, format, anchor, resolution_m, width, height, origin, sha256, original,"
            " provenance, parent, is_default, retired, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, mid, name, source, MAP_FORMAT, dumps(anchor), grid.resolution_m, grid.width, grid.height, dumps(list(grid.origin)),
             grid.sha256, dumps(original or {"format": MAP_FORMAT, "sha256": grid.sha256}), dumps(provenance), parent, int(default), 0, now, now))
        return self.get_map(sid, mid)

    def save_live_map(self, sid: str, *, name, grid: dict, placed: bool, provenance: dict, parent=None, default: bool = False) -> dict:
        """A run's live map kept as a site map (RFC-0040 step S6): `grid` is the core's dict (`res_m`, `origin`, `width`, `height`, `cells`),
        written as a PGM + YAML pair and stored as an import is. `placed`: the run's belief was placed in the site frame (it had a
        start pose), so the grid is in it and the anchor is the identity; else the grid is in the robot's own frame, the anchor has no `by`,
        and the map is not made the default until it is placed by hand (3.4). `parent`: a map of this site (retired too) this one revises.
        `provenance["goal_run"]`, when given, is saved once per site: a map not retired already made from that run is a 409."""
        self._row(sid)
        name = _name(name, "name")
        if not isinstance(default, bool):
            raise invalid("default is true or false")
        anchor = {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity" if placed else None}
        if default and not placed:
            raise invalid(UNPLACED, "map_not_placed")
        try:
            yaml_bytes, pgm_bytes = gridfile.encode(grid["cells"], grid["width"], grid["height"], grid["res_m"], tuple(grid["origin"]), MAP_IMAGE)
            parsed = gridfile.parse(yaml_bytes, pgm_bytes, "live map")
        except (KeyError, TypeError, ValueError) as exc:
            raise invalid(f"the live map is not a grid in the core's layout: {exc}", "bad_map") from None
        if set(parsed.cells) <= {"?"}:
            raise invalid("the run's map has no cell that is known: nothing was mapped", "no_live_map")
        with self.store.transaction():
            self._check_map_name(sid, name)
            if parent is not None:
                self._map_row(sid, parent, retired_ok=True)
            run = provenance.get("goal_run")
            if run is not None:
                for r in self.store.all("SELECT id, provenance FROM site_maps WHERE site_id = ? AND retired = 0 AND source = 'live'", (sid,)):
                    if loads(r["provenance"]).get("goal_run") == run:
                        raise conflict("already_saved", f"goal run {run} was saved at this site as the map {r['id']!r}", map=r["id"])
            return self._store_map(sid, name, "live", anchor, provenance, parent, default, parsed, yaml_bytes, pgm_bytes)

    # --- a floor plan: an image, a scale, an origin and a point inside (RFC-0040 section 3.2.2) -------------------------------------

    @staticmethod
    def _floor_plan_args(body: dict, allowed: set) -> tuple:
        """(the image's bytes, the kwargs of `floorplan.convert`) from a floor plan body, refusing a key it does not take."""
        extra = set(body) - allowed
        if extra:
            raise invalid(f"a floor plan takes {', '.join(sorted(allowed))}, not {sorted(extra)}", "bad_map")
        missing = [k for k in ("image", "scale", "origin", "inside") if k not in body]
        if missing:
            raise invalid(f"a floor plan needs image, scale {{from, to, length_m}}, origin and inside: missing {', '.join(missing)}", "bad_map")
        scale = body["scale"]
        if not isinstance(scale, dict) or set(scale) != {"from", "to", "length_m"}:
            raise invalid("scale is {from: [u, v], to: [u, v], length_m}: two points on the image and the distance between them, metres", "bad_map")
        if not isinstance(body["image"], str):
            raise invalid("image is the picture file in base64", "bad_map")
        try:
            data = base64.b64decode(body["image"], validate=True)
        except (binascii.Error, ValueError):
            raise invalid("image is not base64", "bad_map") from None
        kw = {"scale_from": scale["from"], "scale_to": scale["to"], "length_m": scale["length_m"], "origin": body["origin"], "inside": body["inside"],
              "x_axis": body.get("x_axis")}
        for key in ("resolution_m", "wall_below"):
            if key in body:
                kw[key] = body[key]
        return data, kw

    @staticmethod
    def _convert(data: bytes, kw: dict):
        try:
            return floorplan.convert(data, **kw)
        except floorplan.FloorPlanError as exc:
            if exc.code == "no_image_reader":
                raise conflict("no_image_reader", str(exc)) from None
            raise invalid(str(exc), exc.code) from None

    def floor_plan_preview(self, body: dict) -> dict:
        """What a floor plan would become, stored nowhere (no site is needed: an ad hoc site previews before it exists): the grid as a PNG
        (`preview_png`, the first row the top), its size, origin and counts, and `leaks`. Takes the import's body without `name`, `source`,
        `anchor` and `accept_leak`."""
        data, kw = self._floor_plan_args(body, FLOOR_PLAN_KEYS)
        plan = self._convert(data, kw)
        return {"png": base64.b64encode(floorplan.preview_png(plan.cells, plan.width, plan.height)).decode(), "width": plan.width, "height": plan.height,
                "resolution_m": plan.resolution_m, "origin": list(plan.origin), "extent_m": [round(plan.width * plan.resolution_m, 6), round(plan.height * plan.resolution_m, 6)],
                "metres_per_pixel": plan.metres_per_pixel, "rotation_rad": plan.rotation_rad, "image_size": list(plan.image_size),
                "free_cells": plan.free, "occupied_cells": plan.occupied, "unknown_cells": plan.unknown,
                "free_area_m2": round(plan.free * plan.resolution_m ** 2, 3), "leaks": plan.leaks}

    def _import_floor_plan(self, sid: str, body: dict) -> dict:
        """A floor plan image, converted here (`runfile.floorplan`) to the stored PGM + YAML pair and kept beside the picture as received. The
        flood fill reaching the picture's edge is a gap in the outer wall: refused (`floor_plan_leaks`) unless `accept_leak` is true."""
        data, kw = self._floor_plan_args(body, FLOOR_PLAN_KEYS | {"name", "source", "anchor", "accept_leak"})
        name = _name(body.get("name"), "name")
        accept = body.get("accept_leak", False)
        if not isinstance(accept, bool):
            raise invalid("accept_leak is true or false", "bad_map")
        anchor = _anchor(body["anchor"]) if body.get("anchor") is not None else {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}
        plan = self._convert(data, kw)
        if plan.leaks and not accept:
            raise invalid(f"the free space reaches the edge of the picture: there is a gap in the outer wall, or the point marked inside is outside the "
                          f"building. Close the gap, mark the point inside, or import it with accept_leak", "floor_plan_leaks")
        yaml_bytes, pgm_bytes = gridfile.encode(plan.cells, plan.width, plan.height, plan.resolution_m, plan.origin, FLOOR_PLAN_IMAGE)
        grid = gridfile.parse(yaml_bytes, pgm_bytes, "floor_plan.yaml")
        file_sha = hashlib.sha256(data).hexdigest()
        ext = "jpg" if plan.image_format == "JPEG" else re.sub(r"[^a-z0-9]", "", plan.image_format.lower())[:5] or "img"
        original = {"format": plan.image_format.lower() or "image", "name": body.get("image_name") if isinstance(body.get("image_name"), str) else None,
                    "sha256": file_sha, "bytes": len(data), "file": f"{file_sha}.{ext}", "width": plan.image_size[0], "height": plan.image_size[1]}
        provenance = {"scale": {**body["scale"], "metres_per_pixel": plan.metres_per_pixel}, "origin": body["origin"], "x_axis": body.get("x_axis"),
                      "inside": body["inside"], "resolution_m": plan.resolution_m, "wall_below": kw.get("wall_below", floorplan.DEFAULT_WALL_BELOW),
                      "leaks": plan.leaks, "free_cells": plan.free, "occupied_cells": plan.occupied}
        with self.store.transaction():
            self._check_map_name(sid, name)
            return self._store_map(sid, name, "floor_plan", anchor, provenance, None, False, grid, yaml_bytes, pgm_bytes, original,
                                   before=lambda: self._keep_original(original["file"], data))

    def _originals_dir(self) -> Path:
        if self.maps_dir is None:
            raise conflict("no_store", "this Mission Control has no state folder, so a map's files have nowhere to be kept")
        return self.maps_dir.with_name("site-originals")

    def _keep_original(self, filename: str, data: bytes) -> None:
        """The picture as received, once, named for its sha256 and read only: the same picture imported again is the same file."""
        folder = self._originals_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / filename
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() != filename.split(".")[0]:
                raise conflict("map_files_damaged", f"the stored picture {filename} is not that picture any more; it was not overwritten")
            return
        stage = folder / f".incoming-{uuid.uuid4().hex}"
        stage.write_bytes(data)
        stage.chmod(0o444)
        os.replace(stage, target)

    def update_map(self, sid: str, mid: str, changes: dict) -> dict:
        """The record's name, its place (`anchor`, by hand) and whether it is the site's default; nothing of the files. Making a map the
        default takes the default from the one that had it; `default: false` leaves the site with none."""
        row = self._map_row(sid, mid)
        extra = set(changes) - {"name", "default", "anchor"}
        if extra:
            raise invalid(f"a map's name, default and anchor can change, not {sorted(extra)}: its files never do (a revision is a new map)")
        name = _name(changes["name"], "name") if "name" in changes else row["name"]
        default = changes.get("default", bool(row["is_default"]))
        if not isinstance(default, bool):
            raise invalid("default is true or false")
        anchor = _anchor(changes["anchor"]) if "anchor" in changes else loads(row["anchor"])
        if default and anchor.get("by") is None:
            raise invalid(UNPLACED, "map_not_placed")
        with self.store.transaction():
            self._check_map_name(sid, name, mid)
            if default:
                self.store.execute("UPDATE site_maps SET is_default = 0 WHERE site_id = ? AND is_default = 1 AND id != ?", (sid, mid))
            self.store.execute("UPDATE site_maps SET name = ?, anchor = ?, is_default = ?, updated_at = ? WHERE site_id = ? AND id = ?",
                               (name, dumps(anchor), int(default), self._wall(), sid, mid))
        return self.get_map(sid, mid)

    def retire_map(self, sid: str, mid: str) -> None:
        """Hidden from the list and never the default again; the record and the files stay, since a run's record names the map by its
        sha256. Refused while a queued or running goal run at the site names it (`conditions.map`)."""
        self._map_row(sid, mid)
        using = [r["id"] for r in self.store.all("SELECT id, conditions FROM goal_runs WHERE site_id = ? AND state IN ('queued', 'running')", (sid,))
                 if (loads(r["conditions"]) or {}).get("map") == mid]
        if using:
            raise conflict("map_in_use", f"goal runs are using this map: {', '.join(str(i) for i in using)}", runs=using)
        self.store.execute("UPDATE site_maps SET retired = 1, is_default = 0, updated_at = ? WHERE site_id = ? AND id = ?", (self._wall(), sid, mid))

    def map_image(self, sid: str, mid: str) -> bytes:
        """The stored grid as a PNG (occupied dark, free near white, unknown grey; the first row the top), in the map's own frame: the page
        places it by the anchor. Retired or not."""
        path, _ = self.map_file(sid, mid, "yaml")
        g = gridfile.read(path)
        return floorplan.preview_png(g.cells, g.width, g.height)

    def map_file(self, sid: str, mid: str, which: str) -> tuple:
        """(path, content type) of a stored file of a map, `pgm`, `yaml` or the floor plan's `original` picture, retired or not."""
        row = self._map_row(sid, mid, retired_ok=True)
        if which == "original":
            original = loads(row["original"]) or {}
            path = self._originals_dir() / original["file"] if original.get("file") else None
            if path is None or not path.is_file():
                raise not_found("original picture of the map", mid)
            return path, f"image/{'jpeg' if original['format'] == 'jpeg' else original['format']}"
        folder = self.maps_dir / row["sha256"] if self.maps_dir is not None else None
        if folder is None or not (folder / MAP_YAML).is_file():
            raise not_found("file of the map", mid)
        try:
            image = gridfile.read(folder / MAP_YAML, sha256=row["sha256"]).image      # a file that is not the map it was kept as is never served
        except gridfile.GridFileError as exc:
            raise conflict("map_files_damaged", f"the stored files of this map are not the map any more: {exc}", sha256=row["sha256"]) from None
        return (folder / MAP_YAML, "text/yaml; charset=utf-8") if which == "yaml" else (folder / image, MAP_PGM_TYPE)

    # --- areas: the operator's ----------------------------------------------------------------

    def _area_view(self, row: dict, objects=None) -> dict:
        view = {"id": row["id"], "site": row["site_id"], "name": row["name"], "type": row["type"],
                "outline": loads(row["outline"]), "frame": "site"}
        if objects is not None:
            view["objects"] = [o["id"] for o in objects if o["area"] == row["id"]]
        return view

    def _area_rows(self, sid: str) -> list:
        return self.store.all("SELECT * FROM areas WHERE site_id = ? ORDER BY created_at, rowid", (sid,))

    def areas(self, sid: str) -> list:
        self._row(sid)
        objects = self.objects(sid)
        return [self._area_view(r, objects) for r in self._area_rows(sid)]

    def area(self, sid: str, ref: str) -> dict:
        """By id, else by name (case-insensitive)."""
        self._row(sid)
        rows = self._area_rows(sid)
        for r in rows:
            if r["id"] == ref:
                return self._area_view(r)
        for r in rows:
            if r["name"].lower() == str(ref).lower():
                return self._area_view(r)
        raise not_found("area", ref)

    def _check_area_name(self, sid: str, name: str, except_id: str | None = None) -> None:
        for r in self._area_rows(sid):
            if r["name"].lower() == name.lower() and r["id"] != except_id:
                raise conflict("name_taken", f"this site has an area called {r['name']!r}")

    def create_area(self, sid: str, name, type_, outline) -> dict:
        self._row(sid)
        name = _name(name, "name")
        if type_ is not None:
            type_ = _name(type_, "type")
        try:
            outline = geometry.clean_outline(outline)
        except geometry.GeometryError as exc:
            raise invalid(str(exc), "bad_outline") from None
        with self.store.transaction():
            self._check_area_name(sid, name)
            ids = {r["id"] for r in self._area_rows(sid)} | {"at"}  # GET .../areas/at is the point query
            aid, n = _slug(name), 1
            while aid in ids:
                n += 1
                aid = f"{_slug(name)}-{n}"
            now = self._wall()
            self.store.execute("INSERT INTO areas (site_id, id, name, type, outline, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                               (sid, aid, name, type_, dumps(outline), now, now))
        return self.area(sid, aid)

    def update_area(self, sid: str, ref: str, changes: dict) -> dict:
        row = self.area(sid, ref)
        extra = set(changes) - {"name", "type", "outline"}
        if extra:
            raise invalid(f"an area's name, type and outline can change, not {sorted(extra)}")
        name = _name(changes["name"], "name") if "name" in changes else row["name"]
        type_ = row["type"]
        if "type" in changes:
            type_ = None if changes["type"] is None else _name(changes["type"], "type")
        outline = row["outline"]
        if "outline" in changes:
            try:
                outline = geometry.clean_outline(changes["outline"])
            except geometry.GeometryError as exc:
                raise invalid(str(exc), "bad_outline") from None
        self._check_area_name(sid, name, row["id"])
        self.store.execute("UPDATE areas SET name = ?, type = ?, outline = ?, updated_at = ? WHERE site_id = ? AND id = ?",
                           (name, type_, dumps(outline), self._wall(), sid, row["id"]))
        return self.area(sid, row["id"])

    def _guardrail_areas(self, sid: str) -> set:
        return {g["area"] for g in self.guardrails(sid) if g["name"] == "no_go_area"}

    def delete_area(self, sid: str, ref: str) -> None:
        row = self.area(sid, ref)
        if row["id"] in self._guardrail_areas(sid):
            raise conflict("area_in_use", f"{row['name']} is a no-go area of this site's guardrails")
        self.store.execute("DELETE FROM areas WHERE site_id = ? AND id = ?", (sid, row["id"]))

    def merge_areas(self, sid: str, ref: str, other_ref: str, changes: dict | None = None) -> dict:
        """The other area is folded into the first: its outline becomes the convex hull of both, or the
        `outline` given. Merging into a no-go area is allowed; merging one away is not."""
        keep, gone = self.area(sid, ref), self.area(sid, other_ref)
        if keep["id"] == gone["id"]:
            raise invalid("an area cannot merge with itself")
        if gone["id"] in self._guardrail_areas(sid):
            raise conflict("area_in_use", f"{gone['name']} is a no-go area of this site's guardrails")
        changes = dict(changes or {})
        changes.setdefault("outline", geometry.convex_hull(keep["outline"] + gone["outline"]))
        with self.store.transaction():
            self.store.execute("DELETE FROM areas WHERE site_id = ? AND id = ?", (sid, gone["id"]))
            return self.update_area(sid, keep["id"], changes)

    def split_area(self, sid: str, ref: str, line, name_new, name_kept=None) -> list:
        """Cut an area by a line [[x, y], [x, y]]. The area keeps the half on the left of the directed
        line, a new area called `name_new` takes the right. An area that a guardrail names is not split:
        the new half would not be bound by it."""
        row = self.area(sid, ref)
        if row["id"] in self._guardrail_areas(sid):
            raise conflict("area_in_use", f"{row['name']} is a no-go area of this site's guardrails")
        if not (isinstance(line, list) and len(line) == 2 and all(isinstance(p, list) and len(p) == 2 for p in line)):
            raise invalid("line is [[x, y], [x, y]]")
        try:
            left, right = geometry.split_polygon(row["outline"], line[0], line[1])
            left, right = geometry.clean_outline(left), geometry.clean_outline(right)
        except geometry.GeometryError as exc:
            raise invalid(str(exc), "bad_outline") from None
        with self.store.transaction():
            kept = self.update_area(sid, row["id"], {"outline": left, **({"name": name_kept} if name_kept else {})})
            new = self.create_area(sid, name_new, row["type"], right)
        return [kept, new]

    def area_at(self, sid: str, x: float, y: float) -> dict | None:
        """The area that holds a point of the site frame; of nested areas, the smallest. None: no area
        is defined there (§3.5.3)."""
        self._row(sid)
        best = None
        for r in self._area_rows(sid):
            outline = loads(r["outline"])
            if geometry.point_in_polygon([x, y], outline):
                size = geometry.area(outline)
                if best is None or size < best[0]:
                    best = (size, r)
        return self._area_view(best[1]) if best else None

    # --- guardrails: the site's ---------------------------------------------------------------

    def guardrails(self, sid: str) -> list:
        return loads(self._row(sid)["guardrails"])

    def set_guardrails(self, sid: str, entries) -> list:
        """The site's guardrails, including its no-go areas; an area is stored by id."""
        self._row(sid)
        out = []
        for g in planning.normalise_list(entries):
            if g["name"] == "no_go_area":
                g = {"name": "no_go_area", "area": self.area(sid, g["area"])["id"]}
            if g not in out:
                out.append(g)
        self.store.execute("UPDATE sites SET guardrails = ?, updated_at = ? WHERE id = ?", (dumps(out), self._wall(), sid))
        return out

    # --- objects -------------------------------------------------------------------------------

    def _object_view(self, row: dict, areas=None) -> dict:
        areas = areas if areas is not None else self._area_rows(row["site_id"])
        holder = None
        for a in areas:
            outline = loads(a["outline"])
            if geometry.point_in_polygon([row["x"], row["y"]], outline):
                size = geometry.area(outline)
                if holder is None or size < holder[0]:
                    holder = (size, a["id"])
        return {
            "id": row["id"], "kind": row["kind"], "label": row["label"], "x": row["x"], "y": row["y"], "frame": "site",
            "parts": loads(row["parts"]), "confirmed": bool(row["confirmed"]), "landmark": row["landmark"],
            "permanence": row["permanence"], "confidence": row["confidence"], "n": row["n"],
            "unique": bool(row["unique_kind"]), "first_seen": row["first_seen"], "last_seen": row["last_seen"],
            "seen_by": loads(row["seen_by"]), "evidence": loads(row["evidence"]),
            "area": holder[1] if holder else None,
        }

    def objects(self, sid: str) -> list:
        self._row(sid)
        areas = self._area_rows(sid)
        rows = self.store.all("SELECT * FROM objects WHERE site_id = ? ORDER BY first_seen, rowid", (sid,))
        return [self._object_view(r, areas) for r in rows]

    def object(self, sid: str, oid: str) -> dict:
        self._row(sid)
        row = self.store.one("SELECT * FROM objects WHERE site_id = ? AND id = ?", (sid, oid))
        if row is None:
            raise not_found("object", oid)
        return self._object_view(row)

    def label(self, sid: str, oid: str, label) -> dict:
        """The operator names an object ("this is my desk"). A label is unique in the site."""
        self.object(sid, oid)
        if label is not None:
            label = _name(label, "label")
            for o in self.objects(sid):
                if o["label"] and o["label"].lower() == label.lower() and o["id"] != oid:
                    raise conflict("label_taken", f"{o['id']} is already called {o['label']!r}")
        self.store.execute("UPDATE objects SET label = ? WHERE site_id = ? AND id = ?", (label, sid, oid))
        return self.object(sid, oid)

    def inventory(self, sid: str) -> dict:
        """The confirmed objects by area, with sightings and confidence (§3.2.1)."""
        areas = self.areas(sid)
        confirmed = [o for o in self.objects(sid) if o["confirmed"]]
        brief = lambda o: {k: o[k] for k in ("id", "kind", "label", "x", "y", "n", "confidence", "landmark", "seen_by")}
        by_area = [{"area": a["id"], "name": a["name"], "objects": [brief(o) for o in confirmed if o["area"] == a["id"]]}
                   for a in areas]
        none = [brief(o) for o in confirmed if o["area"] is None]
        return {"site": sid, "frame": "site", "areas": by_area, "none_defined": none, "confirmed": len(confirmed)}

    # --- export and import (§3.2.1, §3.5.2): the operator's work as a file -------------------------

    def export_site(self, sid: str) -> dict:
        """The site, the operator's areas, its labelled objects and its guardrails, as one JSON document
        to keep in a file, diff and back up. What a robot saw and nobody named is not in it: it is the
        runs' to find again. No-go areas are by area name, so the file does not depend on ids."""
        site = self.get(sid)
        areas = self.areas(sid)
        names = {a["id"]: a["name"] for a in areas}
        guards = [{"name": "no_go_area", "area": names[g["area"]]} if g["name"] == "no_go_area" else g
                  for g in self.guardrails(sid)]
        return {
            "format": EXPORT_FORMAT, "version": 1,
            "site": {"name": site["name"], "kind": site["kind"], "frame": "site", "dock_pose": site["dock_pose"]},
            "areas": [{"name": a["name"], "type": a["type"], "outline": a["outline"]} for a in areas],
            "objects": [{"id": o["id"], "kind": o["kind"], "label": o["label"], "x": o["x"], "y": o["y"],
                         "parts": o["parts"], "landmark": o["landmark"], "unique": o["unique"],
                         "confidence": o["confidence"]} for o in self.objects(sid) if o["label"]],
            "guardrails": guards,
            "maps": [{"name": m["name"], "sha256": m["sha256"], "source": m["source"]} for m in self.maps(sid)],
        }

    def import_site(self, sid: str, bundle) -> dict:
        """Merge an export into this site, all or nothing. An area of the same name has its type and outline
        replaced, a new name is created. A labelled object joins the object of its kind within the
        association gate when there is one that has no label (it takes the name), else becomes a new,
        confirmed object; a label that another object here already has is skipped and reported.
        The file's guardrails are added to the site's. The file's site name, kind and dock are not
        applied: the site is the one imported into."""
        self._row(sid)
        if not isinstance(bundle, dict) or bundle.get("format") != EXPORT_FORMAT:
            raise invalid(f"not a Mission Control site file: format is {EXPORT_FORMAT!r}", "bad_bundle")
        if bundle.get("version") != 1:
            raise invalid(f"site file version {bundle.get('version')!r}: this build reads 1", "bad_bundle")
        areas, objects = bundle.get("areas", []), bundle.get("objects", [])
        if not isinstance(areas, list) or not isinstance(objects, list) or not isinstance(bundle.get("guardrails", []), list):
            raise invalid("areas, objects and guardrails are lists", "bad_bundle")
        report = {"areas": {"created": [], "updated": []}, "objects": {"created": [], "labelled": [], "skipped": []},
                  "guardrails": 0}
        now = self._wall()
        with self.store.transaction():
            for a in areas:
                if not isinstance(a, dict):
                    raise invalid("an area is an object", "bad_bundle")
                try:
                    have = self.area(sid, str(a.get("name")))
                except ApiError:
                    have = None
                if have:
                    self.update_area(sid, have["id"], {"type": a.get("type"), "outline": a.get("outline")})
                    report["areas"]["updated"].append(have["id"])
                else:
                    report["areas"]["created"].append(self.create_area(sid, a.get("name"), a.get("type"), a.get("outline"))["id"])
            for o in objects:
                if not (isinstance(o, dict) and isinstance(o.get("kind"), str) and isinstance(o.get("x"), (int, float))
                        and isinstance(o.get("y"), (int, float)) and isinstance(o.get("label"), str) and o["label"].strip()):
                    raise invalid("an object needs kind, x, y and a label", "bad_bundle")
                label = o["label"].strip()
                taken = next((x for x in self.objects(sid) if (x["label"] or "").lower() == label.lower()), None)
                near = self._nearest(sid, o)
                if taken and not (near and near["id"] == taken["id"]):
                    report["objects"]["skipped"].append({"label": label, "why": f"{taken['id']} is already called {taken['label']!r}"})
                    continue
                if near and (near["label"] is None or near["label"].lower() == label.lower()):
                    self.store.execute("UPDATE objects SET label = ? WHERE site_id = ? AND id = ?", (label, sid, near["id"]))
                    report["objects"]["labelled"].append(near["id"])
                    continue
                assoc = {"ids": {}}
                rep = {**o, "id": "import", "confirmed": True, "n": 1}
                oid = self._insert_object(sid, rep, "import", now, assoc)
                self.store.execute("UPDATE objects SET label = ? WHERE site_id = ? AND id = ?", (label, sid, oid))
                report["objects"]["created"].append(oid)
            wanted = []
            for g in bundle.get("guardrails", []):
                g = planning.normalise(g)
                if g["name"] == "no_go_area":
                    g = {"name": "no_go_area", "area": self.area(sid, g["area"])["id"]}
                wanted.append(g)
            merged = self.guardrails(sid)
            self.set_guardrails(sid, merged + [g for g in wanted if g not in merged])
            report["guardrails"] = len(wanted)
        return report

    def seed(self, sid: str) -> dict:
        """What a navigator is seeded with (§3.5.2): the confirmed objects and the areas' outlines."""
        return {"objects": [o for o in self.objects(sid) if o["confirmed"]],
                "areas": [{"id": a["id"], "name": a["name"], "type": a["type"], "outline": a["outline"]}
                          for a in self.areas(sid)]}

    def merge_run_objects(self, sid: str, reported: list, robot: str, assoc: dict) -> list:
        """Fold a run's objects into the site's (§3.5.2). `reported` is the navigator's map (the whole map
        each time); `assoc` is the run's own memory, {"ids": {navigator id: site id}, "n": {navigator
        id: sightings already counted}}, which a caller keeps for the run's life because navigator ids
        belong to one run. A navigator object that is
        new to the run joins a site object of its kind within the association gate (wider for a kind
        a site has one of), else it becomes a new site object with a new id. Labels are the operator's
        and are never touched here. Returns [(change, site object id)]. All or nothing: a failure midway rolls the site's objects back and
        leaves `assoc` as it was, so the same map sent again is merged whole."""
        self._row(sid)
        work = copy.deepcopy(assoc)
        with self.store.transaction():
            changes = self._merge_objects(sid, reported, robot, work, self._wall())
        assoc.clear()
        assoc.update(work)
        return changes

    def _merge_objects(self, sid: str, reported: list, robot: str, assoc: dict, now: float) -> list:
        changes = []
        ids, counted = assoc.setdefault("ids", {}), assoc.setdefault("n", {})
        for rep in reported:
            nid = rep["id"]
            n_total = int(rep.get("n", 1))
            row = None
            if nid in ids:
                row = self.store.one("SELECT * FROM objects WHERE site_id = ? AND id = ?", (sid, ids[nid]))
            if row is None:
                row = self._nearest(sid, rep)
            if row is None:
                changes.append(("new", self._insert_object(sid, rep, robot, now, assoc)))
                counted[nid] = n_total
                continue
            ids[nid] = row["id"]
            gained = max(0, n_total - counted.get(nid, 0))
            counted[nid] = n_total
            was_confirmed = bool(row["confirmed"])
            confirmed = was_confirmed or bool(rep.get("confirmed"))
            blend = lambda old, new: old + POSITION_BLEND * (new - old)
            seen_by = loads(row["seen_by"])
            if robot not in seen_by:
                seen_by.append(robot)
            evidence = (loads(row["evidence"]) + list(rep.get("evidence", [])))[-MAX_EVIDENCE:]
            self.store.execute(
                "UPDATE objects SET x = ?, y = ?, parts = ?, confirmed = ?, landmark = MAX(landmark, ?), confidence = MAX(confidence, ?),"
                " n = n + ?, last_seen = ?, seen_by = ?, evidence = ? WHERE site_id = ? AND id = ?",
                (blend(row["x"], rep["x"]), blend(row["y"], rep["y"]), dumps(rep.get("parts") or loads(row["parts"])),
                 int(confirmed), float(rep.get("landmark", 0.0)), float(rep.get("confidence", 0.0)), gained, now,
                 dumps(seen_by), dumps(evidence), sid, row["id"]))
            if gained or confirmed != was_confirmed:
                changes.append(("confirmed" if confirmed and not was_confirmed else "updated", row["id"]))
        return changes

    def _nearest(self, sid: str, rep: dict):
        best = None
        for row in self.store.all("SELECT * FROM objects WHERE site_id = ? AND kind = ?", (sid, rep["kind"])):
            gate = UNIQUE_M if (rep.get("unique") or row["unique_kind"]) else ASSOC_M
            d = math.hypot(row["x"] - rep["x"], row["y"] - rep["y"])
            if d <= gate and (best is None or d < best[0]):
                best = (d, row)
        return best[1] if best else None

    def _insert_object(self, sid: str, rep: dict, robot: str, now: float, assoc: dict) -> str:
        n = 1 + max([int(r["id"].split("-")[1]) for r in self.store.all("SELECT id FROM objects WHERE site_id = ?", (sid,))] or [0])
        oid = f"obj-{n}"
        parts = rep.get("parts") or [[rep["x"], rep["y"], rep.get("hx", 0.2), rep.get("hy", 0.2), 0.0, 0.0, rep.get("height", 0.5)]]
        self.store.execute(
            "INSERT INTO objects (site_id, id, kind, label, x, y, parts, confirmed, landmark, permanence, confidence, n, unique_kind,"
            " first_seen, last_seen, seen_by, evidence) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, oid, rep["kind"], None, float(rep["x"]), float(rep["y"]), dumps(parts), int(bool(rep.get("confirmed"))),
             float(rep.get("landmark", 0.0)), rep.get("permanence"), float(rep.get("confidence", 0.0)), int(rep.get("n", 1)),
             int(bool(rep.get("unique"))), now, now, dumps([robot]), dumps(list(rep.get("evidence", []))[-MAX_EVIDENCE:])))
        assoc["ids"][rep["id"]] = oid
        return oid
