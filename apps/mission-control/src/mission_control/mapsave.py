"""Save a finished run's live map as a site map (RFC-0040 step S6, 3.2.5 and 3.4).

The grid is read through the Observatory's API, never its files (ADR-0038 rule 4): `state` for the run's last tick and the map in force there,
`frames` for that tick's world. The navigator records a world whenever its grid changes, in the belief's frame; a run that was given a start pose
has the belief in the site frame, so its grid is too (the anchor rule is `Sites.save_live_map`'s)."""

import json
import urllib.error
import urllib.parse
import urllib.request

from runfile import installation

from .errors import ApiError, conflict, invalid, not_found
from .store import loads

OBSERVATORY_TIMEOUT_S = 15.0
SAVE_KEYS = {"run", "name", "parent", "default"}


def _observatory(mc, robot: str) -> str:
    """Where the Observatory is: the robot's adapter names it (the duck's `observatory`), else this machine's installation file does."""
    rt = mc.robots.get(robot)
    named = getattr(rt.adapter, "observatory", None) if rt is not None else None
    if not named:
        try:
            inst = installation.load(required=False)
        except installation.InstallationError:
            inst = None
        named = inst.observatory if inst is not None else None
    if not named:
        raise conflict("no_observatory", f"the map of a run is read from the Observatory, and none is named for {robot}: say where it is in the "
                                         f"installation file's `observatory`, or in the robot file's adapter block")
    return named.rstrip("/")


def _get(base: str, path: str, **query) -> dict:
    url = f"{base}/api/v1/runs/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
    try:
        with urllib.request.urlopen(url, timeout=OBSERVATORY_TIMEOUT_S) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        say = _said(exc)
        if exc.code == 404:
            raise conflict("run_not_in_observatory", f"the Observatory at {base} has nothing at /api/v1/runs/{path}: {say}") from None
        if exc.code == 409:
            raise invalid(f"the Observatory says the run has no map yet: {say}", "no_live_map") from None
        raise ApiError(502, "observatory_unreachable", f"the Observatory at {base} answered {exc.code} to {path}: {say}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ApiError(502, "observatory_unreachable", f"the Observatory at {base} did not answer {path}: {exc}") from None


def _said(exc) -> str:
    try:
        return str(json.loads(exc.read()).get("error", ""))
    except (ValueError, OSError, AttributeError):
        return ""


def read_grid(base: str, run_key: str, goal_run: int) -> tuple:
    """(the core's grid dict, `{t, world}`): the map in force at the run's last tick, as the Observatory serves it (`res`, `w`, `h`). The run is
    read only once the Observatory has followed it to its end: Mission Control's goal run ends before the Observatory has read the run's `end`
    record, and a live run is served as the prefix it has so far."""
    key = "/".join(urllib.parse.quote(p, safe="") for p in run_key.split("/"))
    run = _get(base, key)
    if run.get("status") == "live":
        raise conflict("run_not_final", f"the Observatory is still reading the run {run_key} (status live): its map is final when it has the run's end; try again", run_key=run_key)
    if run.get("status") == "broken":
        raise conflict("run_broken", f"the Observatory reads the run {run_key} as broken: its map is not one to keep", run_key=run_key)
    mine = (run.get("goal_run") or {}).get("id")
    if mine is not None and mine != goal_run:
        raise ApiError(502, "observatory_bad_answer", f"the Observatory's run {run_key} is goal run {mine}'s, not {goal_run}'s")
    state = _get(base, f"{key}/state")
    t, index = state.get("t"), state.get("world_index", -1)
    if isinstance(index, bool) or not isinstance(index, int) or not isinstance(t, (int, float)):
        raise ApiError(502, "observatory_bad_answer", f"the Observatory's state of {run_key} has no `t` and `world_index`: {str(state)[:200]}")
    if index < 0:
        raise invalid(f"the run {run_key} has no map in force at its last tick: the navigator wrote none", "no_live_map")
    world = (_get(base, f"{key}/frames", **{"from": repr(float(t)), "to": repr(float(t))}).get("worlds") or {}).get(str(index))
    grid = (world or {}).get("grid")
    try:
        out = {"res_m": float(grid["res"]), "origin": [float(v) for v in grid["origin"]], "width": int(grid["w"]), "height": int(grid["h"]),
               "cells": grid["cells"]}
    except (KeyError, TypeError, ValueError):
        raise ApiError(502, "observatory_bad_answer", f"the Observatory's frames of {run_key} at {t} hold no map {index} in the form "
                                                      f"{{res, origin, w, h, cells}}: {str(world)[:200]}") from None
    return out, {"t": t, "world": index}


def save_run_map(mc, sid: str, body: dict) -> dict:
    """`POST /sites/{s}/maps/save`: the finished goal run `run`, a live map the site keeps. Everything that can be refused is, before the Observatory
    is asked and before a file is kept."""
    mc.sites.get(sid)
    extra = set(body) - SAVE_KEYS
    if extra:
        raise invalid(f"a save takes run, name, parent and default, not {sorted(extra)}")
    run = body.get("run")
    if isinstance(run, bool) or not isinstance(run, int):
        raise invalid("run is the goal run's id, a whole number", "bad_run")
    name, parent, default = body.get("name"), body.get("parent"), body.get("default", False)
    if name is not None and not isinstance(name, str):
        raise invalid("name is text")
    if parent is not None and not isinstance(parent, str):
        raise invalid("parent is the id of one of the site's maps")
    row = mc.store.one("SELECT * FROM goal_runs WHERE id = ?", (run,))
    if row is None:
        raise not_found("goal run", run)
    if row["site_id"] != sid:
        raise invalid(f"goal run {run} ran at {row['site_id']!r}, not at {sid!r}: a map is saved at the site it was made at", "bad_run")
    if row["share"]:
        raise invalid(f"goal run {run} is a group of runs: save one robot's run of it", "not_a_live_map")
    if row["state"] in ("queued", "running"):
        raise conflict("run_not_finished", f"goal run {run} is {row['state']}: its map is not final until it ends", goal_run=run)
    conditions = loads(row["conditions"]) or {}
    if conditions.get("map_mode") in ("prior", "scene"):
        raise invalid(f"goal run {run} planned on a map it was given ({conditions['map_mode']}), so the grid it recorded is that map, not one it made", "not_a_live_map")
    rt = mc.robots.get(row["robot"])
    if rt is not None and not rt.cfg.capabilities.get("map"):
        raise invalid(f"{row['robot']} has no map of its own: what its run recorded is not a map it made", "not_a_live_map")
    if not row["run_key"]:
        raise conflict("no_run_key", f"goal run {run} has no Observatory run (it never started)", goal_run=run)
    base = _observatory(mc, row["robot"])
    if name is None:
        name = f"{row['robot']} run {run}"
    grid, source = read_grid(base, row["run_key"], run)
    provenance = {"goal_run": run, "run_key": row["run_key"], "robot": row["robot"], "start_pose": conditions.get("start_pose"), "from": source,
                  "observatory": base, "mapper": _mapper(rt)}
    return mc.sites.save_live_map(sid, name=name, grid=grid, placed="start_pose" in conditions, provenance=provenance, parent=parent, default=default)


def _mapper(rt):
    """What drew the map, where the robot's profile says (`localisation.source`: the duck's mapd); None where it is not known."""
    profile = getattr(getattr(rt, "cfg", None), "profile", None)
    return profile.get("localisation.source") if profile is not None else None
