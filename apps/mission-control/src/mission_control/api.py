"""The HTTP API (RFC-0014 §3.2): JSON over HTTP and one server-sent-events stream, standard library only.
Every client uses this and nothing else; `CONTRACT.md` beside the package is the written contract and
`tests/test_api.py` checks it. Replies are {"ok": true, ...} or {"ok": false, "error": {code, message}}."""

import json
import math
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import calibration, description, mapsave, profiles
from .auth import unauthorized
from .core import MissionControl
from .errors import ApiError, invalid, not_found

API = "/api/v1"
# What needs no token even when tokens are required: the health check, and STOP, which is open to everybody (RFC-0017 §3.4).
OPEN_ROUTES = ("health", "stop", "stop_all")
WEB = Path(__file__).resolve().parent / "web"
LIB = Path(__file__).resolve().parents[4] / "libs" / "web"       # the web library both apps serve (RFC-0024): tokens, three.js, the robot body
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".svg": "image/svg+xml", ".woff2": "font/woff2"}
MAX_BODY = 1_000_000
# A map's PGM is a picture: 1100 x 1100 cells (55 m a side at 5 cm) is a megabyte and a third in base64. The one call that takes a map has its own bound.
MAX_MAP_BODY = 16_000_000
BODY_LIMITS = {"maps_import": MAX_MAP_BODY, "sites_create": MAX_MAP_BODY, "floor_plan_preview": MAX_MAP_BODY}
KEEPALIVE_S = 15.0
REQUEST_TIMEOUT_S = 30.0      # a client that stalls mid-request is dropped (the Observatory's bound)
STREAM_TIMEOUT_S = 60.0       # the event stream's own: its keepalive comes every KEEPALIVE_S, so only a client that stops reading hits it
SSE_BATCH = 200


def redact_token(path: str) -> str:
    """A path for a log line, with the value of any `token` query parameter hidden (a `?token=` is a credential)."""
    return re.sub(r"(?i)([?&;]token=)[^&#\s]*", r"\1***", path)


def _number(body: dict, key: str, default=None, *, required: bool = False) -> float:
    value = body.get(key, default)
    if value is None and not required and key not in body:     # absent is the default; a null that was sent is not a number
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise invalid(f"{key} must be a number")
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise invalid(f"{key} must be a finite number")
    return number


def _site(body: dict):
    """The `site` a body names: a site's id, which is text, or nothing."""
    site = body.get("site")
    if site is not None and not isinstance(site, str):
        raise invalid("site is the id of a site: text")
    return site


def _int(text: str, what: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise not_found(what, text) from None


def _whole(text, name: str, low: int, high: int | None = None) -> int | None:
    """A query value as a whole number in [low, high]; absent is None. Out of range is refused, not clamped: the answer says what was asked."""
    if text is None:
        return None
    try:
        n = int(text)
    except ValueError:
        n = low - 1
    if n < low or (high is not None and n > high):
        raise invalid(f"{name} is a whole number from {low}" + (f" to {high}" if high is not None else ""))
    return n


def downsample_map(m: dict, max_cells: int) -> dict:
    """The grid as it is when it fits `max_cells`, else a coarser one by the smallest whole factor k that fits: each coarse cell is the
    maximum of its k x k block (occupied 100 over free 0 over unknown -1, so unknown only when the whole block is), the blocks at the
    right and top edges the cells that exist. `resolution_m`, `width` and `height` follow; the origin stays; `downsampled` is k."""
    w, h, data = m.get("width"), m.get("height"), m.get("data")
    if not (isinstance(w, int) and isinstance(h, int) and isinstance(data, list)) or len(data) != w * h or w * h <= max_cells:
        return m
    k = max(2, math.ceil(math.sqrt(w * h / max_cells)))
    while math.ceil(w / k) * math.ceil(h / k) > max_cells:      # the ragged edge can leave the first guess over
        k += 1
    cw, ch = math.ceil(w / k), math.ceil(h / k)
    out = []
    for j in range(ch):
        rows = [data[y * w:(y + 1) * w] for y in range(j * k, min(h, (j + 1) * k))]
        out.extend(max(max(r[i * k:(i + 1) * k]) for r in rows) for i in range(cw))
    return {**m, "resolution_m": round(m["resolution_m"] * k, 6), "width": cw, "height": ch, "data": out, "downsampled": k}


class Route:
    def __init__(self, method: str, pattern: str, fn):
        self.method, self.fn = method, fn
        self.regex = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", API + pattern) + "$")


ROUTES: list = []


def route(method: str, pattern: str):
    def deco(fn):
        ROUTES.append(Route(method, pattern, fn))
        return fn
    return deco


class Ctx:
    """What a route function gets: the core, the path's parts, the query, the body."""

    def __init__(self, mc: MissionControl, args: dict, query: dict, body, headers, server, identity: str | None = None):
        self.mc, self.args, self.query, self.body, self.headers, self.server = mc, args, query, body, headers, server
        self.identity = identity            # the client a valid token names, else None

    def client(self) -> str:
        """Who is calling: what the token says, else (home-lab mode) what the caller says, else 'api'. A token's client cannot
        be overridden: it is how a client is held to the name it was given."""
        if self.identity:
            return self.identity
        name = self.body.get("client") if isinstance(self.body, dict) else None
        return str(name or self.headers.get("X-Client") or "api")

    def own(self) -> str:
        """The caller's own name, never the one a body asks for: the token's client, else X-Client, else 'api'."""
        return self.identity or str(self.headers.get("X-Client") or "api")

    def q(self, key: str, default=None):
        return self.query.get(key, [default])[0]


# --- robots ----------------------------------------------------------------------------------------

@route("GET", "/health")
def health(c: Ctx):
    return {"ok": True, "service": "mission-control", "robots": len(c.mc.robots)}


@route("GET", "/robots")
def robots(c: Ctx):
    return {"ok": True, "robots": c.mc.list_robots()}


@route("GET", "/robots/{id}")
def robot(c: Ctx):
    return {"ok": True, "robot": c.mc.get_robot(c.args["id"])}


@route("POST", "/robots/{id}/drive")
def drive(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    vx, vyaw = _number(c.body, "vx", required=True), _number(c.body, "vyaw", 0.0)
    if not rt.online():
        raise ApiError(503, "robot_offline", f"{rt.cfg.id} is offline: nothing was queued", robot=rt.cfg.id)
    return {"ok": True, "drive": rt.drive(c.body.get("session"), vx, vyaw)}


@route("POST", "/robots/{id}/lock")
def lock_acquire(c: Ctx):
    return {"ok": True, "lock": c.mc.robot(c.args["id"]).acquire(c.identity or c.body.get("client"))}


@route("POST", "/robots/{id}/lock/renew")
def lock_renew(c: Ctx):
    return {"ok": True, "lock": c.mc.robot(c.args["id"]).renew(c.body.get("session"))}


@route("DELETE", "/robots/{id}/lock")
def lock_release(c: Ctx):
    c.mc.robot(c.args["id"]).release(c.body.get("session") or c.q("session"))
    return {"ok": True}


@route("POST", "/robots/{id}/lock/takeover")
def lock_takeover(c: Ctx):
    return {"ok": True, "lock": c.mc.robot(c.args["id"]).acquire(c.identity or c.body.get("client"), takeover=True)}


@route("POST", "/robots/{id}/stop")
def stop(c: Ctx):
    return {"ok": True, "stop": c.mc.stop(c.args["id"], c.client())}


@route("POST", "/stop")
def stop_all(c: Ctx):
    return {"ok": True, "stop": c.mc.stop_all(c.client())}


@route("GET", "/robots/{id}/map-choices")
def robot_map_choices(c: Ctx):
    return {"ok": True, **c.mc.map_choices(c.args["id"])}


@route("GET", "/robots/{id}/map")
def robot_map(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    if not rt.cfg.capabilities.get("map"):
        raise ApiError(404, "no_map", f"{rt.cfg.id} has no map")
    grid, budget = rt.adapter.map(), _whole(c.q("max_cells"), "max_cells", 1)
    return {"ok": True, "map": grid if budget is None else downsample_map(grid, budget)}


@route("GET", "/robots/{id}/given-map")
def robot_given_map(c: Ctx):
    return {"ok": True, **c.mc.given_map(c.args["id"], c.q("choice"))}


@route("GET", "/robots/{id}/facts")
def robot_facts(c: Ctx):
    """What the robot is and runs (RFC-0032 section 3.1), as last read; `refresh=1` reads it again. Read only, no lease. `404 no_facts` for a robot
    whose adapter reads none, `503 facts_unavailable` when the read fails."""
    return {"ok": True, "facts": c.mc.robot(c.args["id"]).facts(refresh=c.q("refresh") in ("1", "true"))}


@route("GET", "/robots/{id}/actions")
def robot_actions(c: Ctx):
    """The action catalogue (RFC-0032 section 3.3): what the robot reports merged with its robot file. Read only: nothing here runs an action.
    `404 no_actions` for a robot that reports none and whose file names none."""
    return {"ok": True, **c.mc.robot(c.args["id"]).actions(refresh=c.q("refresh") in ("1", "true"))}


@route("GET", "/robots/{id}/sighting")
def robot_sighting(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    if not rt.cfg.capabilities.get("recognisers"):
        raise ApiError(404, "no_recogniser", f"{rt.cfg.id} has no recogniser")
    return {"ok": True, "sighting": rt.adapter.sighting()}


# --- a robot's body (RFC-0024 step 2): its description and meshes, as the Observatory serves them ------------------------

def _registered_name(c: Ctx) -> tuple:
    """(the robot's id, the name of the registered robot its file points at, or None when its file holds the robot itself)."""
    rt = c.mc.robot(c.args["id"])
    return rt.cfg.id, rt.cfg.robot


@route("GET", "/robots/{id}/description")
def robot_description(c: Ctx):
    """`description` is null for a robot that has none (its file holds the robot itself, or its registration has no robot.urdf): no
    description is an answer, not a missing page."""
    rid, name = _registered_name(c)
    return {"ok": True, "description": description.describe(name, rid) if name else None}


@route("GET", "/robots/{id}/meshes/{file}")
def robot_mesh(c: Ctx):
    _, name = _registered_name(c)
    p = description.mesh_file(name, unquote(c.args["file"]), c.q("detail", "display")) if name else None
    if p is None:
        raise not_found("mesh", c.args["file"])
    return ("file", p, "model/stl")


# --- a robot's profile versions (phase 5 step 1: profiles.py) ------------------------------------------

@route("GET", "/robots/{id}/profile")
def profile_view(c: Ctx):
    return {"ok": True, "profile": profiles.view(c.mc.robot(c.args["id"]))}


@route("POST", "/robots/{id}/profile")
def profile_save(c: Ctx):
    return 201, {"ok": True, "saved": profiles.save(c.mc.robot(c.args["id"]), c.body.get("profile"))}


@route("PUT", "/robots/{id}/profile/current")
def profile_use(c: Ctx):
    return {"ok": True, "profile": profiles.use(c.mc.robot(c.args["id"]), c.body.get("version"))}


@route("GET", "/robots/{id}/profile/export")
def profile_export(c: Ctx):
    n = c.q("version")
    return {"ok": True, "export": profiles.export(c.mc.robot(c.args["id"]), _int(n, "version") if n else None)}


@route("POST", "/robots/{id}/profile/import")
def profile_import(c: Ctx):
    return {"ok": True, "imported": profiles.import_(c.mc.robot(c.args["id"]), c.body.get("export"))}


@route("GET", "/robots/{id}/profile/diff")
def profile_diff(c: Ctx):
    a, b = c.q("a"), c.q("b")
    if not a or not b:
        raise invalid("diff needs ?a=<version>&b=<version>")
    return {"ok": True, "diff": profiles.compare(c.mc.robot(c.args["id"]), _int(a, "version"), _int(b, "version"),
                                                 c.q("notes") in ("1", "true"))}


# --- a robot's calibration (phase 5 item 4a unit A3: calibration.py, the navigator contract 1.3) --------------------------------

@route("GET", "/robots/{id}/calibration")
def calibration_view(c: Ctx):
    return {"ok": True, "calibration": calibration.view(c.mc.robot(c.args["id"]))}


@route("POST", "/robots/{id}/calibration")
def calibration_start(c: Ctx):
    return 201, {"ok": True, "run": calibration.start(c.mc.robot(c.args["id"]), c.body)}


@route("POST", "/robots/{id}/calibration/cancel")
def calibration_cancel(c: Ctx):
    return {"ok": True, "run": calibration.cancel(c.mc.robot(c.args["id"]))}


@route("POST", "/robots/{id}/calibration/reference")
def calibration_reference(c: Ctx):
    return {"ok": True, "run": calibration.reference(c.mc.robot(c.args["id"]), c.body)}


@route("POST", "/robots/{id}/calibration/keep")
def calibration_keep(c: Ctx):
    return 201, {"ok": True, "run": calibration.keep(c.mc.robot(c.args["id"]), c.body)}


@route("DELETE", "/robots/{id}/calibration")
def calibration_discard(c: Ctx):
    return {"ok": True, **calibration.discard(c.mc.robot(c.args["id"]))}


@route("PUT", "/robots/{id}/site")
def robot_site(c: Ctx):
    return {"ok": True, "robot": c.mc.assign_site(c.args["id"], _site(c.body))}


# --- goals and goal runs -----------------------------------------------------------------------------

@route("GET", "/goals")
def goals_list(c: Ctx):
    return {"ok": True, "goals": c.mc.list_goals(c.q("folder"))}


@route("POST", "/goals")
def goals_create(c: Ctx):
    return 201, {"ok": True, "goal": c.mc.create_goal(c.body)}


@route("GET", "/goals/{id}")
def goal_get(c: Ctx):
    return {"ok": True, "goal": c.mc.get_goal(_int(c.args["id"], "goal"))}


@route("PUT", "/goals/{id}")
def goal_put(c: Ctx):
    return {"ok": True, "goal": c.mc.update_goal(_int(c.args["id"], "goal"), c.body)}


@route("DELETE", "/goals/{id}")
def goal_delete(c: Ctx):
    c.mc.retire_goal(_int(c.args["id"], "goal"))
    return {"ok": True}


@route("POST", "/goals/{id}/runs")
def goal_run(c: Ctx):
    _site(c.body)
    return 201, {"ok": True, "run": c.mc.run_goal(_int(c.args["id"], "goal"), c.body, c.client())}


@route("POST", "/goal-runs")
def adhoc_run(c: Ctx):
    _site(c.body)
    return 201, {"ok": True, "run": c.mc.run_adhoc(c.body, c.client())}


@route("GET", "/goal-runs")
def runs_list(c: Ctx):
    goal, parent = c.q("goal"), c.q("parent")
    runs, more = c.mc.runs_page(robot=c.q("robot"), state=c.q("state"),
                                goal_id=_int(goal, "goal") if goal is not None else None,
                                parent=_int(parent, "goal run") if parent is not None else None,
                                limit=_whole(c.q("limit", "100"), "limit", 1, 500), before=_whole(c.q("before"), "before", 0))
    return {"ok": True, "runs": runs, "more": more}


@route("GET", "/goal-runs/{id}")
def run_get(c: Ctx):
    return {"ok": True, "run": c.mc.get_run(_int(c.args["id"], "goal run"), decisions_since=_whole(c.q("decisions_since"), "decisions_since", 0))}


@route("POST", "/goal-runs/{id}/cancel")
def run_cancel(c: Ctx):
    return {"ok": True, "run": c.mc.cancel_run(_int(c.args["id"], "goal run"))}


@route("POST", "/goal-runs/{id}/save")
def run_save(c: Ctx):
    return 201, {"ok": True, "goal": c.mc.save_run(_int(c.args["id"], "goal run"), c.body)}


@route("POST", "/plan")
def plan(c: Ctx):
    """Words in, goals out: proposals to confirm, nothing run (§3.4.5). The phrase matcher answers the simple ones with no model;
    an LLM is asked only when planner.json configured one."""
    return {"ok": True, "plan": c.mc.plan(c.body.get("text"), c.body.get("robot"), _site(c.body))}


# --- sites, areas, objects ---------------------------------------------------------------------------

@route("GET", "/sites")
def sites_list(c: Ctx):
    return {"ok": True, "sites": c.mc.sites.list()}


@route("POST", "/sites")
def sites_create(c: Ctx):
    if c.body.get("map") is not None:
        site, m = c.mc.sites.create_with_map(c.body.get("name"), c.body.get("kind"), c.body["map"])
        return 201, {"ok": True, "site": c.mc.sites.get(site["id"]), "map": m}
    return 201, {"ok": True, "site": c.mc.sites.create(c.body.get("name"), c.body.get("kind"))}


@route("POST", "/floor-plans/preview")
def floor_plan_preview(c: Ctx):
    return {"ok": True, "preview": c.mc.sites.floor_plan_preview(c.body)}


@route("GET", "/sites/{s}")
def site_get(c: Ctx):
    return {"ok": True, "site": c.mc.sites.get(c.args["s"])}


@route("PUT", "/sites/{s}")
def site_put(c: Ctx):
    return {"ok": True, "site": c.mc.sites.update(c.args["s"], c.body.get("name"), c.body.get("kind"))}


@route("DELETE", "/sites/{s}")
def site_delete(c: Ctx):
    c.mc.sites.retire(c.args["s"])
    return {"ok": True}


@route("POST", "/sites/{s}/export")
def site_export(c: Ctx):
    return {"ok": True, "bundle": c.mc.sites.export_site(c.args["s"])}


@route("POST", "/sites/{s}/import")
def site_import(c: Ctx):
    bundle = c.body.get("bundle", c.body)
    return {"ok": True, "imported": c.mc.sites.import_site(c.args["s"], bundle)}


@route("GET", "/sites/{s}/maps")
def maps_list(c: Ctx):
    return {"ok": True, "site": c.args["s"], "frame": "site", "maps": c.mc.sites.maps(c.args["s"], bool(_whole(c.q("retired"), "retired", 0, 1)))}


@route("POST", "/sites/{s}/maps")
def maps_import(c: Ctx):
    return 201, {"ok": True, "map": c.mc.sites.import_map(c.args["s"], c.body)}


@route("POST", "/sites/{s}/maps/save")
def maps_save(c: Ctx):
    return 201, {"ok": True, "map": mapsave.save_run_map(c.mc, c.args["s"], c.body)}


@route("GET", "/sites/{s}/maps/{m}")
def map_get(c: Ctx):
    return {"ok": True, "map": c.mc.sites.get_map(c.args["s"], c.args["m"])}


@route("PUT", "/sites/{s}/maps/{m}")
def map_put(c: Ctx):
    return {"ok": True, "map": c.mc.sites.update_map(c.args["s"], c.args["m"], c.body)}


@route("DELETE", "/sites/{s}/maps/{m}")
def map_delete(c: Ctx):
    c.mc.sites.retire_map(c.args["s"], c.args["m"])
    return {"ok": True}


@route("GET", "/sites/{s}/maps/{m}/image")
def map_image(c: Ctx):
    return "bytes", c.mc.sites.map_image(c.args["s"], c.args["m"]), "image/png"


@route("GET", "/sites/{s}/maps/{m}/files/{which}")
def map_file(c: Ctx):
    if c.args["which"] not in ("yaml", "pgm", "original"):
        raise not_found("file", c.args["which"])
    path, ctype = c.mc.sites.map_file(c.args["s"], c.args["m"], c.args["which"])
    return "file", path, ctype


@route("GET", "/sites/{s}/areas")
def areas_list(c: Ctx):
    return {"ok": True, "frame": "site", "areas": c.mc.sites.areas(c.args["s"])}


@route("POST", "/sites/{s}/areas")
def areas_create(c: Ctx):
    return 201, {"ok": True, "area": c.mc.sites.create_area(c.args["s"], c.body.get("name"), c.body.get("type"), c.body.get("outline"))}


@route("GET", "/sites/{s}/areas/at")
def area_at(c: Ctx):
    try:
        x, y = float(c.q("x")), float(c.q("y"))
    except (TypeError, ValueError):
        raise invalid("x and y are numbers, in metres in the site frame") from None
    area = c.mc.sites.area_at(c.args["s"], x, y)
    return {"ok": True, "frame": "site", "x": x, "y": y, "area": area, **({} if area else {"message": "none defined"})}


@route("GET", "/sites/{s}/areas/{a}")
def area_get(c: Ctx):
    return {"ok": True, "area": c.mc.sites.area(c.args["s"], c.args["a"])}


@route("PUT", "/sites/{s}/areas/{a}")
def area_put(c: Ctx):
    return {"ok": True, "area": c.mc.sites.update_area(c.args["s"], c.args["a"], c.body)}


@route("DELETE", "/sites/{s}/areas/{a}")
def area_delete(c: Ctx):
    c.mc.sites.delete_area(c.args["s"], c.args["a"])
    return {"ok": True}


@route("POST", "/sites/{s}/areas/{a}/merge")
def area_merge(c: Ctx):
    body = dict(c.body)
    other = body.pop("other", None)
    if not isinstance(other, str):
        raise invalid("body is {other, name?, type?, outline?}")
    return {"ok": True, "area": c.mc.sites.merge_areas(c.args["s"], c.args["a"], other, body)}


@route("POST", "/sites/{s}/areas/{a}/split")
def area_split(c: Ctx):
    return {"ok": True, "areas": c.mc.sites.split_area(c.args["s"], c.args["a"], c.body.get("line"), c.body.get("name"),
                                                       c.body.get("name_kept"))}


@route("GET", "/sites/{s}/objects")
def objects_list(c: Ctx):
    return {"ok": True, "frame": "site", "objects": c.mc.sites.objects(c.args["s"])}


@route("POST", "/sites/{s}/objects/{o}/label")
def object_label(c: Ctx):
    obj = c.mc.sites.label(c.args["s"], c.args["o"], c.body.get("label"))
    c.mc.bus.emit("object-named", site=c.args["s"], object=obj["id"], label=obj["label"])
    return {"ok": True, "object": obj}


@route("GET", "/sites/{s}/inventory")
def inventory(c: Ctx):
    return {"ok": True, "inventory": c.mc.sites.inventory(c.args["s"])}


@route("GET", "/sites/{s}/guardrails")
def guardrails_get(c: Ctx):
    return {"ok": True, "guardrails": c.mc.sites.guardrails(c.args["s"])}


@route("PUT", "/sites/{s}/guardrails")
def guardrails_put(c: Ctx):
    return {"ok": True, "guardrails": c.mc.sites.set_guardrails(c.args["s"], c.body.get("guardrails"))}


# --- tokens (§3.9) -------------------------------------------------------------------------------------

@route("GET", "/tokens")
def tokens_list(c: Ctx):
    scope = c.server.require_tokens
    return {"ok": True, "tokens": c.mc.tokens.list(), "required": bool(scope), "scope": "actions" if scope == "actions" else "all" if scope else None}


def _forbidden_client(name: str, what: str) -> ApiError:
    return ApiError(403, "forbidden_client", f"over HTTP a client may {what} for its own name only, and never for a name on a robot's takeover list; "
                    f"on the host run: mission-control token create --client {name}", client=name)


@route("POST", "/tokens")
def tokens_create(c: Ctx):
    """A new token for the caller's own client, never for a name on any robot's takeover list (a token is the identity: a leaked or
    careless one must not mint another's, or a takeover's). The token is in this reply and nowhere else: only its hash is kept."""
    client = c.body.get("client")
    if isinstance(client, str) and client.strip():
        client = client.strip()
        takeover = {n for rt in c.mc.robots.values() for n in rt.cfg.takeover}
        if client != c.own() or client in takeover:
            raise _forbidden_client(client, "make a token")
    tid, token = c.mc.tokens.create(client)
    return 201, {"ok": True, "token": {"id": tid, "client": client, "token": token}}


@route("DELETE", "/tokens/{id}")
def token_revoke(c: Ctx):
    """The caller revokes its own client's tokens (itself included), not another's: that is `mission-control token revoke` on the host."""
    tid = _int(c.args["id"], "token")
    owner = c.mc.tokens.client_of(tid)
    if owner is not None and owner != c.own():
        raise _forbidden_client(owner, "revoke a token")
    return {"ok": True, "token": c.mc.tokens.revoke(tid)}


# --- the live stream ---------------------------------------------------------------------------------

@route("GET", "/events")
def events(c: Ctx):
    return ("stream", c)


@route("GET", "/events/recent")
def events_recent(c: Ctx):
    """GET /events/recent?since=&kinds=a,b&robot=&limit=: the ring as one JSON answer, for a client that cannot hold the stream. Read only."""
    since, limit = _whole(c.q("since"), "since", 0), _whole(c.q("limit", "100"), "limit", 1, 1000)
    kinds = set(c.q("kinds").split(",")) if c.q("kinds") else None
    events, gap = c.mc.bus.recent(since, kinds, c.q("robot"), limit)
    return {"ok": True, "events": events, "seq": c.mc.bus.seq, "gap": gap}


def serve_events(h, c: Ctx) -> None:
    """GET /events?since=&state_hz=&robots=a,b&goal_run=: server-sent events, one per bus event, each with
    its sequence number as the SSE id. Without `since` the stream starts from now; `since=0` replays
    what the ring holds. `state_hz` lowers the state rate for this subscription, within what the
    robot's own rate allows (§3.2.2)."""
    mc, stopping = c.mc, c.server.stopping
    try:
        since = int(c.q("since", c.headers.get("Last-Event-ID") or mc.bus.seq))  # a browser's EventSource resumes with the header
        state_hz = float(c.q("state_hz")) if c.q("state_hz") is not None else None
        goal_run = int(c.q("goal_run")) if c.q("goal_run") is not None else None
        if state_hz is not None and state_hz <= 0:
            raise ValueError
    except ValueError:
        raise invalid("since and goal_run are whole numbers, state_hz a number above 0") from None
    wanted = set(c.q("robots").split(",")) if c.q("robots") else None
    h.send_response(200)
    h.send_header("Content-Type", "text/event-stream")
    h.send_header("Cache-Control", "no-cache")
    h.end_headers()
    h.connection.settimeout(STREAM_TIMEOUT_S)      # not the request timeout: a quiet stream is alive; a client that stops reading is dropped
    last_state: dict = {}
    idle = 0.0
    seq = since
    h.wfile.write(b": connected\n\n")
    h.wfile.flush()
    while not stopping.is_set():
        batch, gap = mc.bus.since(seq, SSE_BATCH)
        if gap:
            h.wfile.write(f"event: gap\ndata: {json.dumps({'after': seq})}\n\n".encode())
            if not batch:
                seq = 0                  # a Last-Event-ID from before a restart is ahead of the bus, which holds nothing yet: go on from its start
        for e in batch:
            seq = e["seq"]
            if wanted is not None and e.get("robot") not in wanted:
                continue
            if goal_run is not None and e.get("goal_run") != goal_run:
                continue
            if e["kind"] == "state" and state_hz is not None:
                if e["t"] - last_state.get(e["robot"], -1e18) < 1.0 / state_hz - 1e-6:
                    continue
                last_state[e["robot"]] = e["t"]
            h.wfile.write(f"id: {e['seq']}\nevent: {e['kind']}\ndata: {json.dumps(e)}\n\n".encode())
        h.wfile.flush()
        if not batch:
            if mc.bus.wait(seq, 1.0):
                continue
            idle += 1.0
            if idle >= KEEPALIVE_S:
                idle = 0.0
                h.wfile.write(b": keepalive\n\n")
                h.wfile.flush()
        else:
            idle = 0.0


# --- the server --------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "mission-control/0.1"
    timeout = REQUEST_TIMEOUT_S

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path: str) -> None:
        """The page: index.html at / and the files of web/ under /web/. A name is one plain file name."""
        name = "index.html" if path == "/" else path[len("/web/"):]
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name) or not (WEB / name).is_file():
            raise ApiError(404, "no_route", f"no such file {path}")
        self._file(WEB / name, CONTENT_TYPES.get(Path(name).suffix, "application/octet-stream"))

    def _lib(self, path: str) -> None:
        """The shared web library (libs/web) under /lib/: a file in it, never a path outside it; the vendored three.js is cached for a day."""
        rel = unquote(path[len("/lib/"):])
        p = (LIB / rel).resolve()
        if not rel or LIB.resolve() not in p.parents or not p.is_file():
            raise ApiError(404, "no_route", f"no such file {path}")
        self._file(p, CONTENT_TYPES.get(p.suffix, "application/octet-stream"), "public, max-age=86400" if "vendor" in p.relative_to(LIB.resolve()).parts else "no-cache")

    def _file(self, p: Path, ctype: str, cache: str = "no-cache") -> None:
        """A file with an ETag (304 when the client has it)."""
        st = p.stat()
        etag = f'"{st.st_size:x}-{st.st_mtime_ns:x}"'
        self.send_response(304 if self.headers.get("If-None-Match") == etag else 200)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache)
        if self.headers.get("If-None-Match") == etag:
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = p.read_bytes()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _bytes(self, data: bytes, ctype: str) -> None:
        self.send_response(200)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _identity(self, query: dict) -> str | None:
        """The client a valid token names. The token is `Authorization: Bearer ...`, or `?token=` (an EventSource sets no header)."""
        auth = self.headers.get("Authorization", "")
        token = auth[len("Bearer "):] if auth.startswith("Bearer ") else (query.get("token") or [None])[0]
        return self.server.mc.tokens.verify(token) if token else None

    def _body(self, limit: int = MAX_BODY):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            raise ApiError(400, "bad_length", "Content-Length is a count of bytes")
        if length > limit:
            raise ApiError(413, "too_large", f"a body is at most {limit} bytes")
        if length == 0:
            return {}
        def not_json(name):
            raise ValueError(f"{name} is not JSON")

        try:
            body = json.loads(self.rfile.read(length), parse_constant=not_json)      # NaN and Infinity are not JSON; a number from them would move a robot
        except (ValueError, RecursionError) as exc:      # JSONDecodeError and a body that is not UTF-8 are ValueErrors
            raise ApiError(400, "bad_json", f"the body is not JSON: {exc}") from None
        if not isinstance(body, dict):
            raise ApiError(400, "bad_json", "the body is a JSON object")
        return body

    def _handle(self, method: str) -> None:
        url = urlsplit(self.path)
        try:
            if method == "GET" and (url.path == "/" or url.path.startswith("/web/")):
                self._static(url.path)
                return
            if method == "GET" and url.path.startswith("/lib/"):
                self._lib(url.path)
                return
            for r in ROUTES:
                m = r.regex.match(url.path.rstrip("/") or "/")
                if m and r.method == method:
                    break
            else:
                known = [r for r in ROUTES if r.regex.match(url.path.rstrip("/"))]
                if known:
                    raise ApiError(405, "method_not_allowed", f"{method} is not allowed here: {sorted({r.method for r in known})}")
                raise ApiError(404, "no_route", f"no such path {url.path}")
            query = parse_qs(url.query)
            identity = self._identity(query)
            scope = self.server.require_tokens      # True: every call; "actions": only what is not a read (RFC-0024 question 4)
            if identity is None and r.fn.__name__ not in OPEN_ROUTES and (scope is True or (scope == "actions" and method != "GET")):
                raise unauthorized("this server wants a token: Authorization: Bearer mc_... (the event stream also takes ?token=)"
                                   if "Authorization" not in self.headers and "token" not in query else "that token is not valid (revoked or unknown)")
            body = {}
            if method in ("POST", "PUT", "DELETE"):
                try:
                    body = self._body(BODY_LIMITS.get(r.fn.__name__, MAX_BODY))
                except ApiError:
                    if r.fn.__name__ not in ("stop", "stop_all"):
                        raise                  # STOP is accepted whatever the body says (RFC-0017 §3.4): the client falls back to X-Client
            ctx = Ctx(self.server.mc, m.groupdict(), query, body, self.headers, self.server, identity)
            result = r.fn(ctx)
            if isinstance(result, tuple) and result and result[0] == "stream":
                serve_events(self, result[1])
                return
            if isinstance(result, tuple) and result and result[0] == "file":
                self._file(result[1], result[2])
                return
            if isinstance(result, tuple) and result and result[0] == "bytes":
                self._bytes(result[1], result[2])
                return
            status, payload = result if isinstance(result, tuple) else (200, result)
            self._send(status, payload)
        except ApiError as exc:
            self._send(exc.status, exc.to_json())
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception as exc:
            print(f"mission-control: {method} {redact_token(self.path)}: {type(exc).__name__}: {exc}", file=sys.stderr)
            try:
                self._send(500, {"ok": False, "error": {"code": "internal", "message": f"{type(exc).__name__}: {exc}"}})
            except OSError:
                pass

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, mc: MissionControl, require_tokens: bool | str = False):
        super().__init__(address, Handler)
        self.mc = mc
        self.require_tokens = require_tokens
        self.stopping = threading.Event()

    def shutdown(self) -> None:
        self.stopping.set()
        self.mc.bus.wake()
        super().shutdown()


def serve(mc: MissionControl, host: str = "127.0.0.1", port: int = 8060, require_tokens: bool | str = False) -> Server:
    """Build the server; the caller runs `serve_forever` (in a thread, for a test)."""
    return Server((host, port), mc, require_tokens)
