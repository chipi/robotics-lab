"""The store's migration to schema version 6 (RFC-0040 section 3.1, step S3; ADR-0034 decision 5): a store as version 5 left it, a fixture
(tests/fixtures/store-v5.sql, the schema of 592b530 and a site with everything a site has), is opened by this build and converts itself:
the `site_maps` table and its one-default index appear, every row that was there is there unchanged, the sites go on working, and a second
open changes nothing.
Run: cd apps/mission-control && uv run python tests/test_site_maps_migration.py"""

import base64
import re
import sqlite3
import tempfile
from pathlib import Path

from common import check, finish
from runfile import gridfile

from mission_control.sites import Sites
from mission_control.store import SCHEMA_VERSION, Store

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "store-v5.sql"
V5_TABLES = ("sites", "areas", "objects", "robot_sites", "goals", "goal_runs", "tokens", "decisions", "anomalies")


def dump(path) -> dict:
    """Every row of every version 5 table, as a plain read of the file."""
    db = sqlite3.connect(path)
    try:
        return {t: sorted(db.execute(f"SELECT * FROM {t}").fetchall(), key=repr) for t in V5_TABLES}
    finally:
        db.close()


def sql_of(db_all, name: str) -> str:
    return re.sub(r"\s+", " ", db_all("SELECT sql FROM sqlite_master WHERE name = ?", (name,))[0]["sql"]).strip()


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "mission-control.sqlite"
    db = sqlite3.connect(path)
    db.executescript(FIXTURE.read_text())
    db.commit()
    check("the fixture is a version 5 store with three sites (one retired), areas, an object, a robot at a site, a run and a token",
          db.execute("PRAGMA user_version").fetchone()[0] == 5 and db.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 3
          and db.execute("SELECT COUNT(*) FROM goal_runs").fetchone()[0] == 1 and "site_maps" not in
          {r[0] for r in db.execute("SELECT name FROM sqlite_master")})
    db.close()
    before = dump(path)

    store = Store(path)
    check("opened by this build the store is at the current version, 6", store.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 6)
    check("the site_maps table is there and empty", store.all("SELECT * FROM site_maps") == [])
    check("every row of every older table is as it was: no site, area, object, run or token dropped or changed", dump(path) == before,
          [t for t in V5_TABLES if dump(path)[t] != before[t]])
    check("... three sites, one of them retired", before["sites"] and len(before["sites"]) == 3 and sum(r[6] for r in before["sites"]) == 1)

    sites = Sites(store)
    check("the sites work on the converted store: the library lists the two that are not retired, in the order they were made",
          [s["id"] for s in sites.list()] == ["home", "garden"])
    home = sites.get("home")
    check("... with what they had: dock, areas, objects", home["dock_pose"]["robot"] == "fake-1" and home["counts"]["areas"] == 2 and home["counts"]["objects"] == 1, home)
    check("... and no map: a site that existed has none, so nothing was made up for it; the library's summary says so",
          home["maps"] == 0 and home["default_map"] is None and sites.maps("home") == [] and sites.maps("garden") == []
          and [(s["maps"], s["default_map"]) for s in sites.list()] == [(0, None), (0, None)])
    check("a guardrail of the old store still names its area", sites.guardrails("home") == [{"name": "no_go_area", "area": "hall"}])

    # a site of the old store takes a map as a new one does
    yaml = gridfile.write(Path(tmp) / "src", "flat", "#...#.?..#.?", 4, 3, 0.05, (0.0, 0.0))
    body = {"name": "Plan", "yaml": yaml.read_text(), "pgm": base64.b64encode((yaml.parent / "flat.pgm").read_bytes()).decode()}
    kept = Sites(store, maps_dir=Path(tmp) / "site-maps")
    made = kept.import_map("home", body)
    kept.update_map("home", made["id"], {"default": True})
    check("a site that came from the old store takes a map and makes it the default, and the others have none",
          kept.get("home")["default_map"] == "plan" and kept.get("garden")["default_map"] is None and kept.get("home")["counts"]["areas"] == 2)
    store.execute("DELETE FROM site_maps")

    # the new table's guard: a site has at most one default map, in the store itself
    row = ("home", "a", "A", "grid_file", "pgm+yaml", "{}", 0.05, 4, 4, "[0,0]", "0" * 64, "{}", "{}", None, 1, 0, 1.0, 1.0)
    insert = ("INSERT INTO site_maps (site_id, id, name, source, format, anchor, resolution_m, width, height, origin, sha256, original, provenance,"
              " parent, is_default, retired, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    store.execute(insert, row)
    try:
        store.execute(insert, ("home", "b", "B") + row[3:])
        two = True
    except sqlite3.IntegrityError:
        two = False
    check("the store itself refuses a second default map of one site", not two)
    store.execute(insert, ("garden", "a", "A") + row[3:])
    store.execute(insert, ("home", "c", "C") + row[3:14] + (0,) + row[15:])
    check("... another site has its own default, and a map that is not the default is any number", store.one("SELECT COUNT(*) AS n FROM site_maps")["n"] == 3)
    try:
        store.execute(insert, ("nowhere", "a", "A") + row[3:14] + (0,) + row[15:])
        orphan = True
    except sqlite3.IntegrityError:
        orphan = False
    check("a map of a site that does not exist is refused (the foreign key)", not orphan)
    store.execute("DELETE FROM site_maps")
    fresh_sql = {n: sql_of(Store(None).all, n) for n in ("site_maps", "site_maps_one_default")}
    migrated_sql = {n: sql_of(store.all, n) for n in ("site_maps", "site_maps_one_default")}
    check("the table and the index a store made at version 6 has are exactly the ones the migration makes (the schema and the migration say the same)",
          fresh_sql == migrated_sql and "UNIQUE INDEX" in migrated_sql["site_maps_one_default"], (fresh_sql, migrated_sql))
    store.close()

    again = Store(path)
    check("a second open converts nothing: the same version and the same rows", again.one("PRAGMA user_version")["user_version"] == 6 and dump(path) == before)
    again.close()

    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.commit()
    db.close()
    try:
        Store(path)
        said = ""
    except RuntimeError as exc:
        said = str(exc)
    check("a store of a newer version is still refused, naming it", "schema version 99" in said, said)

finish("SITE MAPS MIGRATION")
