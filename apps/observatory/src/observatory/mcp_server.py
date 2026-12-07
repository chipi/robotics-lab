"""The Observatory's MCP server: an outside agent's read-only way into the recorded runs. It is a client of the HTTP API (CONTRACT.md,
/api/v1), like the pages, and has no path of its own; it speaks MCP over stdio (`observatory mcp`).

Read only is enforced where it cannot be forgotten: every call goes through `Api`, whose allow-list is GET routes and nothing else.
There is no way to start a video, rebuild the index or reach Mission Control's /control/ routes, whatever a tool asks, and a tool added
carelessly cannot reach them either.

What the replay page shows of a run, an agent reads here too: the summary with the evaluator's verdict (`outcome`), the events, the
moment, the clearance line, the tightest point and the found anomalies, each the route the page reads, passed through as it is.

Not covered, because the API has no read-only HTTP route for it: the archive's dry run (`observatory archive`, CLI only; this server
never shells out), the robot's own anomalies paired into one record each (`observatory anomalies`; here they are the run's `anomaly`
events, an enter and an exit), a diff of two runs (compare_runs returns both summaries), and the heavy windows (frames, signals, the raw
depth frame, the live stream)."""

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import quote

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

DEFAULT_URL = "http://127.0.0.1:8070"
TIMEOUT_S = 15.0

_ID = r"[a-z0-9_-]+"        # a robot, scene or run name (runfile.keys.PART): no slash, no dot, so no way to another route
# (method, path under /api/v1) of every call this server may make. Nothing else is called, whatever a tool asks.
ALLOWED = [(m, re.compile("^" + p + "$")) for m, p in [
    ("GET", "/health"), ("GET", "/scenes"), ("GET", f"/scenes/{_ID}"), ("GET", "/runs"), ("GET", f"/runs/{_ID}/{_ID}/{_ID}"),
    ("GET", f"/runs/{_ID}/{_ID}/{_ID}/(events|state|semantic|presence|clearance|tightest|anomalies)"),
    ("GET", "/robots"), ("GET", f"/robots/{_ID}"),
]]


class Refused(ToolError):
    """This server does not do that, whatever the agent asks."""


def q(value) -> str:
    """A value as one path segment: a slash in an id cannot make another route."""
    return quote(str(value), safe="")


class Api:
    def __init__(self, base_url: str = DEFAULT_URL):
        self.base = base_url.rstrip("/") + "/api/v1"

    def call(self, method: str, path: str, query: dict | None = None):
        if not any(m == method and rx.match(path) for m, rx in ALLOWED):
            raise Refused(f"refused: this server may not call {method} {path}")
        url = self.base + path + ("?" + "&".join(f"{k}={quote(str(v))}" for k, v in query.items() if v is not None) if query else "")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read()).get("error")
            except ValueError:
                err = None
            raise ToolError(f"{exc.code}: {err or exc.reason}") from None
        except urllib.error.URLError as exc:
            raise ToolError(f"unreachable: the Observatory at {self.base} did not answer ({exc.reason})") from None


def _run_path(robot: str, scene: str, run: str) -> str:
    return f"/runs/{q(robot)}/{q(scene)}/{q(run)}"


OUTCOMES = ("pass", "fail", "no_verdict", "none")      # the evaluator's verdict as the run list and the page's badge say it; none: not judged
LIMIT = 50                                             # list_runs' default: the newest this many (879 runs were 374 KB, 2026-12-07)


def _outcome(r: dict) -> str:
    return r.get("outcome") or "none"


def build_server(base_url: str | None = None) -> MCPServer:
    api = Api(base_url or os.environ.get("OBSERVATORY_URL", DEFAULT_URL))
    mcp = MCPServer("observatory", instructions=(
        "The Observatory: the lab's recorded runs, read only, as its replay page shows them. Find runs with list_scenes (each scene's "
        f"runs counted by verdict) or list_runs (the newest {LIMIT}, filtered by robot, scene, status, kind, outcome or start time), then "
        "get_run for a run's summary and get_run_events for what happened; get_run_clearance, get_run_tightest and get_run_found_anomalies "
        "for its clearance line, its tightest point and what the detectors found. A run is named by robot, scene and run name (its key is "
        "robot/scene/run). A challenge run's `verdict` is its navigator's last word (`ended`, pass or fail); its `outcome` is the evaluator's: "
        "pass, fail, no_verdict, or null for a run nobody judged (and for a record from before 2026-12-03, which holds the verdict as text "
        "only). You cannot start a video, rebuild the index, or control a robot. The archive is not here (the `observatory archive` command)."))

    @mcp.tool()
    def get_health() -> dict:
        """The index's status: ok, the number of runs it holds, the data folder, the cache size."""
        return api.call("GET", "/health")

    @mcp.tool()
    def list_runs(robot: str | None = None, scene: str | None = None, status: str | None = None, kind: str | None = None,
                  outcome: str | None = None, started_after_ns: int | None = None, started_before_ns: int | None = None,
                  limit: int = LIMIT) -> dict:
        """The runs from the index, newest first: key, robot, scene, kind, status, length, verdict (the navigator's), outcome (the
        evaluator's pass, fail or no_verdict; null if none judged it), event count, start time. Filters: robot, scene, status (the API's);
        kind, outcome (pass, fail, no_verdict, or none for the runs nobody judged) and the start time (nanoseconds since the epoch,
        after/before) are applied here. The newest `limit` (default 50) are shown; `total` is how many matched."""
        if outcome is not None and outcome not in OUTCOMES:
            raise ToolError(f"outcome {outcome!r}: one of " + ", ".join(OUTCOMES))
        if limit < 1:
            raise ToolError(f"limit {limit}: at least 1")
        runs = api.call("GET", "/runs", {"robot": robot, "scene": scene, "status": status})
        got = [r for r in runs if (kind is None or r["kind"] == kind) and (outcome is None or _outcome(r) == outcome)
               and (started_after_ns is None or (r["started_at_ns"] or 0) >= started_after_ns)
               and (started_before_ns is None or (r["started_at_ns"] or 0) < started_before_ns)]
        return {"runs": got[:limit], "total": len(got)}

    @mcp.tool()
    def get_run(robot: str, scene: str, run: str) -> dict:
        """One run's summary: its record without the per-tick data (robot, scene, kind, times, verdict, outcome, epochs, segments, status)."""
        return api.call("GET", _run_path(robot, scene, run))

    @mcp.tool()
    def get_run_events(robot: str, scene: str, run: str, kinds: str | None = None) -> dict:
        """What happened in a run, when; `kinds` is a comma-separated list to keep. A proximity alert (an `anomaly` event, its
        `anomaly.values.phase`) and a contact (`contact.phase`) are each written as an enter and an exit: the page counts the pair as one
        problem, and an enter with no exit lasts to the run's end. The evaluator's verdict and the contacts it was judged by are the
        `evaluated` event."""
        return {"events": api.call("GET", _run_path(robot, scene, run) + "/events", {"kinds": kinds})}

    @mcp.tool()
    def get_run_state(robot: str, scene: str, run: str, t: float | None = None) -> dict:
        """A run at time t (default its end): belief, truth, distance, depth returns, the last event, the semantic map if it has one."""
        return api.call("GET", _run_path(robot, scene, run) + "/state", {"t": t})

    @mcp.tool()
    def get_run_presence(robot: str, scene: str, run: str) -> dict:
        """Per stream, the time spans or times a run has data for."""
        return api.call("GET", _run_path(robot, scene, run) + "/presence")

    @mcp.tool()
    def get_run_semantic(robot: str, scene: str, run: str, t_from: float | None = None, t_to: float | None = None) -> dict:
        """A run's semantic map: object snapshots and camera sightings in a time window (empty lists for a run with neither)."""
        return api.call("GET", _run_path(robot, scene, run) + "/semantic", {"from": t_from, "to": t_to})

    @mcp.tool()
    def get_run_clearance(robot: str, scene: str, run: str) -> dict:
        """The page's clearance line: the ground truth's clearance to the nearest obstacle at every tick with a truth (columns t,
        clearance_m, obstacle as an index into obstacles), the alert ring the run used (alert_m), the robot's radius, and tick_s; or
        {"available": false, "why"}."""
        return api.call("GET", _run_path(robot, scene, run) + "/clearance")

    @mcp.tool()
    def get_run_tightest(robot: str, scene: str, run: str) -> dict:
        """The page's tightest point (`observatory clearance` for the run): where the ground truth came nearest an obstacle, the
        clearance there split into the plan, the following and the localization error, the errors there, and their 95th percentiles over
        the ticks near obstacles; or {"available": false, "why"}."""
        return api.call("GET", _run_path(robot, scene, run) + "/tightest")

    @mcp.tool()
    def get_run_found_anomalies(robot: str, scene: str, run: str, on: str | None = None, off: str | None = None) -> dict:
        """What the detectors found in the run, as the page's found layer shows it: the default track, with the detectors named in `on`
        (comma-separated) added and those in `off` left out; what ran, what did not apply and why. Computed by the Observatory on the
        first ask and kept. The robot's own anomalies are the run's events (get_run_events), not these."""
        return api.call("GET", _run_path(robot, scene, run) + "/anomalies", {"on": on, "off": off})

    @mcp.tool()
    def compare_runs(a: str, b: str) -> dict:
        """Two runs' summaries side by side, `a` and `b` being run keys (robot/scene/run), each without its stream and signal lists
        (get_run has them). The Observatory has no compare or diff route, so this does not compute a difference: it returns both
        summaries and says so."""
        def one(key: str) -> dict:
            parts = key.split("/")
            if len(parts) != 3:
                raise ToolError(f"{key!r} is not a run key (robot/scene/run)")
            return {k: v for k, v in api.call("GET", _run_path(*parts)).items() if k not in ("streams", "signals")}
        return {"a": one(a), "b": one(b), "note": "No compare route in the Observatory's API: these are the two summaries side by side, not a diff."}

    @mcp.tool()
    def list_scenes(runs: bool = False) -> dict:
        """The scenes, each with how many runs it has, those counted by the evaluator's verdict (pass, fail, no_verdict, none) and its
        newest run's key. With `runs` true, each scene's runs listed instead, newest first (879 runs made 458 KB)."""
        out = api.call("GET", "/scenes")
        if runs:
            return out
        def counted(s: dict) -> dict:
            rs = s.get("runs") or []
            newest = max(rs, key=lambda r: r.get("started_at_ns") or 0) if rs else None
            return {**{k: v for k, v in s.items() if k != "runs"}, "runs": len(rs),
                    "outcomes": {o: sum(1 for r in rs if _outcome(r) == o) for o in OUTCOMES}, "newest": newest["key"] if newest else None}
        return {**{k: v for k, v in out.items() if k != "scenes"}, "scenes": [counted(s) for s in out.get("scenes", [])]}

    @mcp.tool()
    def get_scene(scene: str) -> dict:
        """A scene as it really is, in the world frame: bounds, boxes, hazards."""
        return api.call("GET", f"/scenes/{q(scene)}")

    @mcp.tool()
    def list_robots() -> dict:
        """The robots that have a description: name, label, links, joints, meshes, simulator, backend."""
        return {"robots": api.call("GET", "/robots")}

    @mcp.tool()
    def get_robot(robot: str) -> dict:
        """One robot's description: links with their visuals, joints, missing meshes, stand height."""
        return api.call("GET", f"/robots/{q(robot)}")

    return mcp
