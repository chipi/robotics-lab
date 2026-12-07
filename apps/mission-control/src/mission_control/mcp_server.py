"""The MCP server (RFC-0014 §3.2, §3.8, §3.9): an outside agent's way in. It is a client of the HTTP API, like the page,
and has no path of its own; it speaks MCP over stdio (`mission-control mcp`).

What an agent may do is what the RFC gives it: watch (robots, status, map, alarms, the robot's description, runs, sites,
areas, objects, profile versions, calibration), set and run goals (from a placed start, simulator first), drive under the
exclusive lock, calibrate and choose among the profile versions of a simulated robot, name an object, and STOP, with the
same limits as the operator. What it may not do is not a tool here, and cannot be reached by one that is added
carelessly: every call goes through `Api`, whose allow-list is the only set of routes this process will call. The tools:
robots (list_robots, get_robot, get_robot_map, get_sighting, get_robot_facts, get_robot_actions, get_robot_description, get_alarms,
get_events, get_health), the lock and
driving (acquire_lock, renew_lock, release_lock, drive, stop_robot, stop_all), goals and runs (list_goals, get_goal,
create_goal, run_goal, run_adhoc_goal, list_runs, get_run, cancel_run, save_run), sites (list_sites, get_site, list_areas,
get_area, area_at, list_objects, get_inventory, get_site_guardrails, export_site, label_object), profile versions
(get_profile, get_profile_version, diff_profile_versions, use_profile_version) and calibration (get_calibration,
start_calibration, cancel_calibration, keep_calibration).

- **No firing** (O21, §3.8): there is no fire tool, and no allowed route could fire.
- **No takeover** (RFC-0017 §3.5.7): an agent is on no takeover list; no tool and no allowed route takes a robot another
  client holds. It has one client name (`mcp-agent`, or MC_MCP_CLIENT) and cannot choose another.
- **No areas, no sites, no import** (§3.5.3: only the operator draws and deletes areas): read-only, plus naming an object,
  which §3.5.2 gives the MCP tool. Nor assigning a robot to a site, editing or retiring a goal, planning in words, or
  tokens.
- **No profile writes** (a profile carries the robot's limits, which a goal may only add to): an agent reads versions and
  diffs them, and chooses among the ones the operator saved; it saves and imports none. A calibration's keep writes only
  the value its procedure measured, inside the procedure's bounds; the operator's tape (`reference`) is not a tool.
- **No real robots by default** (§3.8, RFC-0002 §3.5: a real run needs the operator in the room): unless the operator
  started this server with MC_MCP_ALLOW_REAL=1, `target` is `sim`, and every tool that moves or reconfigures a robot (a
  goal, driving, a calibration, which walks with no wall or cliff check, the choice of a profile version) is refused for a
  robot Mission Control says is `real`. `target: sim` does not make a real robot a simulator: Mission Control runs a real
  robot's goal as real whatever the target.
- **No opting out of the rehearsal**: a goal with `sim_first: false` is refused here, and a library goal the operator saved
  with `sim_first: false` is not run on a real robot by an agent; the real run of a goal waits for a simulator run of it.
- **STOP is never refused and never needs the lock.**"""

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import quote

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

def q(value) -> str:
    """A value as one path segment: a slash in an id cannot make another route."""
    return quote(str(value), safe="")


DEFAULT_URL = "http://127.0.0.1:8060"
DEFAULT_CLIENT = "mcp-agent"
TIMEOUT_S = 15.0

_ID = r"[^/]+"
# (method, path) of every call this server may make. Nothing else is called, whatever a tool asks.
ALLOWED = [(m, re.compile("^" + p + "$")) for m, p in [
    ("GET", "/health"), ("GET", "/events/recent"), ("GET", "/robots"), ("GET", f"/robots/{_ID}"), ("GET", f"/robots/{_ID}/map"), ("GET", f"/robots/{_ID}/sighting"),
    ("GET", f"/robots/{_ID}/facts"), ("GET", f"/robots/{_ID}/actions"),
    ("GET", f"/robots/{_ID}/description"), ("GET", f"/robots/{_ID}/profile"), ("GET", f"/robots/{_ID}/profile/export"),
    ("GET", f"/robots/{_ID}/profile/diff"), ("PUT", f"/robots/{_ID}/profile/current"),
    ("GET", f"/robots/{_ID}/calibration"), ("POST", f"/robots/{_ID}/calibration"), ("POST", f"/robots/{_ID}/calibration/cancel"),
    ("POST", f"/robots/{_ID}/calibration/keep"),
    ("POST", f"/robots/{_ID}/lock"), ("POST", f"/robots/{_ID}/lock/renew"), ("DELETE", f"/robots/{_ID}/lock"),
    ("POST", f"/robots/{_ID}/drive"), ("POST", f"/robots/{_ID}/stop"), ("POST", "/stop"),
    ("GET", "/goals"), ("POST", "/goals"), ("GET", f"/goals/{_ID}"), ("POST", f"/goals/{_ID}/runs"),
    ("POST", "/goal-runs"), ("GET", "/goal-runs"), ("GET", f"/goal-runs/{_ID}"),
    ("POST", f"/goal-runs/{_ID}/cancel"), ("POST", f"/goal-runs/{_ID}/save"),
    ("GET", "/sites"), ("GET", f"/sites/{_ID}"), ("GET", f"/sites/{_ID}/areas"), ("GET", f"/sites/{_ID}/areas/at"),
    ("GET", f"/sites/{_ID}/areas/{_ID}"), ("GET", f"/sites/{_ID}/objects"), ("GET", f"/sites/{_ID}/inventory"),
    ("GET", f"/sites/{_ID}/guardrails"), ("POST", f"/sites/{_ID}/export"), ("POST", f"/sites/{_ID}/objects/{_ID}/label"),
]]


class Refused(ToolError):
    """This server does not do that, whatever the agent asks."""


class Api:
    def __init__(self, base_url: str = DEFAULT_URL, client: str = DEFAULT_CLIENT, allow_real: bool = False, token: str | None = None):
        self.base = base_url.rstrip("/") + "/api/v1"
        self.client = client
        self.allow_real = allow_real
        self.token = token             # when Mission Control wants tokens: the token names this agent, and its name is the token's

    def call(self, method: str, path: str, body: dict | None = None, query: dict | None = None) -> dict:
        if not any(m == method and rx.match(path) for m, rx in ALLOWED):
            raise Refused(f"refused: an agent may not call {method} {path}")
        url = self.base + path + ("?" + "&".join(f"{k}={quote(str(v))}" for k, v in query.items() if v is not None) if query else "")
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json", "X-Client": self.client, **({"Authorization": f"Bearer {self.token}"} if self.token else {})}
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                err = json.loads(raw)["error"]
            except (ValueError, KeyError, TypeError):      # not Mission Control's answer (a proxy's 502 page): said as it is, never a crash
                raise ToolError(f"http_{exc.code}: {method} {path} answered {exc.code} {exc.reason}: {raw[:200].decode(errors='replace')}") from None
            raise ToolError(f"{err['code']}: {err['message']}") from None
        except urllib.error.URLError as exc:
            raise ToolError(f"unreachable: Mission Control at {self.base} did not answer ({exc.reason})") from None
        except (TimeoutError, OSError) as exc:              # the answer did not come in TIMEOUT_S, or the connection broke mid-answer
            raise ToolError(f"unreachable: Mission Control at {self.base} did not finish answering {method} {path} ({exc})") from None

    def target(self, target: str) -> str:
        if target != "sim" and not self.allow_real:
            raise Refused("refused: an agent runs goals on the simulator only; a real robot needs the operator in the room "
                          "(start this server with MC_MCP_ALLOW_REAL=1 to allow it)")
        return target

    def is_real(self, robot_id: str) -> bool:
        return self.call("GET", f"/robots/{q(robot_id)}")["robot"]["real"]

    def sim_robot(self, robot_id: str) -> None:
        """For what moves or reconfigures a robot: refused when it is a real one, unless the operator allowed real runs. Mission Control
        says which robots are real (`real`: the profile's environment, and a robot file that holds the robot itself is real); a goal's
        `target: sim` does not make a real robot a simulator."""
        if self.allow_real:
            return
        if self.is_real(robot_id):
            raise Refused(f"refused: {robot_id} is a real robot; an agent may not do this to one (start this server with "
                          "MC_MCP_ALLOW_REAL=1 to allow it)")


def build_server(base_url: str | None = None, client: str | None = None, allow_real: bool | None = None, token: str | None = None) -> MCPServer:
    api = Api(base_url or os.environ.get("MC_URL", DEFAULT_URL), client or os.environ.get("MC_MCP_CLIENT", DEFAULT_CLIENT),
              os.environ.get("MC_MCP_ALLOW_REAL") == "1" if allow_real is None else allow_real, token or os.environ.get("MC_TOKEN"))
    mcp = MCPServer("mission-control", instructions=(
        "Mission Control: the operator's robots, goals, sites and areas. Read first (list_robots, get_robot, list_sites), "
        "then set a goal with run_goal or run_adhoc_goal and follow it with get_run. stop_robot and stop_all are always allowed. "
        "You cannot fire, take a robot from another client, draw areas, write a profile, or opt a goal out of its rehearsal. "
        + ("The operator allowed real runs: a real robot moves only after its goal was rehearsed in the simulator." if api.allow_real else
           "You cannot move a real robot (`real` in list_robots): goals, driving and calibration are for simulated ones.")))

    def no_opt_out(goal: dict) -> dict:
        if isinstance(goal, dict) and goal.get("sim_first") is False:
            raise Refused("refused: an agent may not opt a goal out of the simulator-first rehearsal (sim_first: false); "
                          "run it on the simulator first")
        return goal

    # --- robots ----------------------------------------------------------------------------------------
    @mcp.tool()
    def list_robots() -> dict:
        """The robots: id, label, kind, `real` (moving it moves a real robot), whether each is online (measured from its last answer;
        `last_seen_age_s`, and `offline_reason` when it is not), who holds its lock, and who drives it (`driven_by`)."""
        return api.call("GET", "/robots")

    @mcp.tool()
    def get_robot(robot_id: str) -> dict:
        """One robot: as list_robots, plus its capabilities (what it can do), its status (pose, battery, mode), its site, the goal run
        on it, its guardrails, rates, profile (null for a robot whose file holds the robot itself), the battery rule's verdict, the
        alarm feed's last minute, and `reads` (whether get_robot_facts and get_robot_actions answer for it)."""
        return api.call("GET", f"/robots/{q(robot_id)}")

    @mcp.tool()
    def get_robot_map(robot_id: str, max_cells: int | None = 10000) -> dict:
        """The robot's occupancy grid in the site frame, if it has a map: `resolution_m`, `origin` [x, y] of cell 0, `width`,
        `height`, and `data`, one int per cell, row by row from the origin (-1 unknown, 0 free, 100 occupied). A grid with more than
        `max_cells` cells (default 10,000) comes back coarser, by a whole factor `downsampled` (k): each cell is the maximum of its
        k x k block, so occupied wins over free and a cell is unknown only when the whole block is; `resolution_m`, `width` and
        `height` are the coarse ones. Pass null for the full grid: a 200 x 200 grid is 40,000 numbers."""
        return api.call("GET", f"/robots/{q(robot_id)}/map", query={"max_cells": max_cells})

    @mcp.tool()
    def get_sighting(robot_id: str) -> dict:
        """The robot's latest camera record: what it recognised, ahead and left of it, if it has a recogniser."""
        return api.call("GET", f"/robots/{q(robot_id)}/sighting")

    @mcp.tool()
    def get_robot_facts(robot_id: str, refresh: bool = False) -> dict:
        """What the robot is and runs: identity, software and interface versions, the network behind each behaviour slot, and what the robot
        does not say (`absent`, with the reason). `read_at` is when it was read; `refresh` reads it again. Read only; a robot that reads none is 404."""
        return api.call("GET", f"/robots/{q(robot_id)}/facts", query={"refresh": "1"} if refresh else None)

    @mcp.tool()
    def get_robot_actions(robot_id: str, refresh: bool = False) -> dict:
        """What the robot can be asked to do: each action's name (VDA's `actionType`), `kind` (motion, expression, effector), `irreversible`,
        `duration_s` and where it was named (`source`: robot or file). A catalogue only: no tool runs an action. A robot with none is 404."""
        return api.call("GET", f"/robots/{q(robot_id)}/actions", query={"refresh": "1"} if refresh else None)

    @mcp.tool()
    def get_robot_description(robot_id: str) -> dict:
        """The robot's body as the page draws it: links with their visuals, joints from the root out. `description` is null
        for a robot that has none. Meshes are binary files and are not served here."""
        return api.call("GET", f"/robots/{q(robot_id)}/description")

    @mcp.tool()
    def get_alarms(robot_id: str) -> dict:
        """The robot's alarm feed for the last minute: the worst alarm, and the worst naming each joint. Read only; an alarm
        is not acknowledged, it ages out. Older alarms outside a run are not kept for an agent; a run's own are in get_run."""
        return {"ok": True, "alarms": api.call("GET", f"/robots/{q(robot_id)}")["robot"]["alarms"]}

    @mcp.tool()
    def get_events(since: int | None = None, kinds: list[str] | None = None, robot_id: str | None = None, limit: int = 100) -> dict:
        """What happened lately, from Mission Control's event ring: `events` (each `seq`, `t`, `kind`, `robot`, and its data), oldest first,
        and `seq`, the newest event's number. Kinds: state, map, goal-run, decision, anomaly, lock, stop, stop-all, robot-online, robot-offline,
        objects, error. With `since` (a `seq`): the first `limit` after it, so pass the last `seq` you saw to read on; without: the newest
        `limit`. `kinds` and `robot_id` filter before `limit` (1 to 1000, default 100). The ring holds only the recent past (the latest 5000
        events, state events included, so minutes): `gap` true means older events were dropped, or `since` is from before a restart, and
        what you have is from the start of the ring. Read only; a run's own record is in get_run."""
        return api.call("GET", "/events/recent", query={"since": since, "kinds": ",".join(kinds) if kinds else None, "robot": robot_id, "limit": limit})

    @mcp.tool()
    def get_health() -> dict:
        """Whether Mission Control answers, and how many robots it knows."""
        return api.call("GET", "/health")

    # --- profile versions: read, and choose among the operator's ------------------------------------------
    @mcp.tool()
    def get_profile(robot_id: str) -> dict:
        """The robot's profile on this machine: the version that runs, the store's versions (version, checksum, current),
        whether it can be changed, and the running profile whole. Not for a robot whose file holds the robot itself."""
        return api.call("GET", f"/robots/{q(robot_id)}/profile")

    @mcp.tool()
    def get_profile_version(robot_id: str, version: int | None = None) -> dict:
        """One profile version whole (default the current), with its checksum."""
        return api.call("GET", f"/robots/{q(robot_id)}/profile/export", query={"version": version})

    @mcp.tool()
    def diff_profile_versions(robot_id: str, a: int, b: int, notes: bool = False) -> dict:
        """What differs between two versions, leaf by leaf. `notes` adds the notes (`measured`, `why`)."""
        return api.call("GET", f"/robots/{q(robot_id)}/profile/diff", query={"a": a, "b": b, "notes": "1" if notes else None})

    @mcp.tool()
    def use_profile_version(robot_id: str, version: int) -> dict:
        """Make a version the operator or a calibration saved the current one again; it runs from the next goal. Not for a real
        robot unless the operator allowed real runs. An agent cannot write a profile."""
        api.sim_robot(robot_id)
        return api.call("PUT", f"/robots/{q(robot_id)}/profile/current", {"version": version})

    # --- calibration ---------------------------------------------------------------------------------------------
    @mcp.tool()
    def get_calibration(robot_id: str) -> dict:
        """The robot's calibration procedures (what each sets, its value now, whether the navigator drives it) and the
        latest run: its phase, measurement, the value it would write and whether that is plausible."""
        return api.call("GET", f"/robots/{q(robot_id)}/calibration")

    @mcp.tool()
    def start_calibration(robot_id: str, procedure: str, params: dict | None = None) -> dict:
        """Start a calibration procedure (odometry_scale; `params` {speed_mps, seconds}, defaults from the procedure, see
        get_calibration): the robot walks, holding the robot like a goal run, and STOP ends it. Not for a real robot unless the operator allowed real runs: it walks with no wall or cliff check. Follow it with
        get_calibration."""
        api.sim_robot(robot_id)
        return api.call("POST", f"/robots/{q(robot_id)}/calibration", {"procedure": procedure, "params": params or {}})

    @mcp.tool()
    def cancel_calibration(robot_id: str) -> dict:
        """End the run: the robot stands. Always allowed."""
        return api.call("POST", f"/robots/{q(robot_id)}/calibration/cancel")

    @mcp.tool()
    def keep_calibration(robot_id: str) -> dict:
        """Keep the measured value as the next profile version, current from the next goal. Refused by Mission Control when
        nothing is measured, the value is outside the procedure's bounds, or it was kept already. Not for a real robot unless
        the operator allowed real runs."""
        api.sim_robot(robot_id)
        return api.call("POST", f"/robots/{q(robot_id)}/calibration/keep", {})

    # --- the lock and driving --------------------------------------------------------------------------
    @mcp.tool()
    def acquire_lock(robot_id: str) -> dict:
        """Take the exclusive control lock of a robot to drive it. Refused, naming the holder, while another client holds it
        (a goal run holds it too). Returns a session to send with every drive. The lease ends after the robot's lease time
        (`control.lease_s` in get_robot, 20 s by default) of silence."""
        return api.call("POST", f"/robots/{q(robot_id)}/lock", {"client": api.client})

    @mcp.tool()
    def renew_lock(robot_id: str, session: str) -> dict:
        """Keep the lease."""
        return api.call("POST", f"/robots/{q(robot_id)}/lock/renew", {"session": session})

    @mcp.tool()
    def release_lock(robot_id: str, session: str) -> dict:
        """Let the robot go: it is stopped, then free."""
        return api.call("DELETE", f"/robots/{q(robot_id)}/lock", {"session": session})

    @mcp.tool()
    def drive(robot_id: str, session: str, vx: float, vyaw: float = 0.0) -> dict:
        """Drive: forward speed vx in m/s, turn rate vyaw in rad/s. The command lasts the robot's deadman time (`control.deadman_s`,
        0.5 s by default), so send it again to keep going; the robot's own limits apply, and a turn on the spot slower than the
        profile's floor is refused (stand_turn_below_floor). Not for a real robot unless the operator allowed real runs."""
        api.sim_robot(robot_id)
        return api.call("POST", f"/robots/{q(robot_id)}/drive", {"vx": vx, "vyaw": vyaw, "session": session})

    @mcp.tool()
    def stop_robot(robot_id: str) -> dict:
        """STOP one robot. Always accepted, needs no lock; it ends whoever's lease and latches. `confirmed` says whether the
        robot answered."""
        return api.call("POST", f"/robots/{q(robot_id)}/stop", {"client": api.client})

    @mcp.tool()
    def stop_all() -> dict:
        """STOP every robot at once. Always accepted; a silent robot is reported and the others still stop."""
        return api.call("POST", "/stop", {"client": api.client})

    # --- goals and runs ----------------------------------------------------------------------------------
    @mcp.tool()
    def list_goals(folder: str | None = None) -> dict:
        """The goal library, all of it or one folder (and its subfolders)."""
        return api.call("GET", "/goals", query={"folder": folder})

    @mcp.tool()
    def get_goal(goal_id: int) -> dict:
        """One library goal."""
        return api.call("GET", f"/goals/{goal_id}")

    @mcp.tool()
    def create_goal(goal: dict) -> dict:
        """Define a goal in the library: {name, folder?, kind, params, done_when?, must_not?, expect?, budget?}. Kinds: point
        {x, y}; go_to_object {kind | label | id, area?}; go_to_area {area}; explore {area} or {site: true}; inventory {areas?}.
        must_not lists guardrails (contact, fall or drop, stuck or stall, time_limit {seconds}, max_speed {mps}, drop_clearance {m},
        no_go_area {area}); a goal adds to the robot's and the site's and never loosens them. `scene` names a simulator scene;
        `sim_first` may only be true here."""
        return api.call("POST", "/goals", no_opt_out(goal))

    @mcp.tool()
    def run_goal(goal_id: int, robot_id: str, site: str | None = None, target: str = "sim", start_pose: dict | None = None) -> dict:
        """Run a library goal on one robot. A goal the robot cannot take comes back as a run in the state `refused`, with
        the reason. Follow it with get_run. `start_pose` {x, y, yaw} (site frame, metres, radians) says where the robot stands
        when it starts; the first one a site sees is its dock (get_site). A real run waits for a simulator run of the same goal:
        its `conditions.rehearsal` says rehearsed or not_rehearsed, and which robot to rehearse on."""
        body = {"robots": [robot_id], "target": api.target(target)}
        api.sim_robot(robot_id)
        if (target == "real" or api.is_real(robot_id)) and api.call("GET", f"/goals/{goal_id}")["goal"].get("sim_first") is False:
            raise Refused(f"refused: goal {goal_id} is saved with sim_first false; an agent runs no goal on a real robot without its "
                          "rehearsal (the operator runs this one)")
        if site:
            body["site"] = site
        if start_pose:
            body["start_pose"] = start_pose
        return api.call("POST", f"/goals/{goal_id}/runs", body)

    @mcp.tool()
    def run_adhoc_goal(goal: dict, robot_id: str, site: str | None = None, target: str = "sim", start_pose: dict | None = None) -> dict:
        """Run a goal that is not in the library (same shape as create_goal's); nothing is saved. Follow it with get_run.
        `start_pose` as in run_goal."""
        body = {"goal": no_opt_out(goal), "robots": [robot_id], "target": api.target(target)}
        api.sim_robot(robot_id)
        if site:
            body["site"] = site
        if start_pose:
            body["start_pose"] = start_pose
        return api.call("POST", "/goal-runs", body)

    @mcp.tool()
    def list_runs(robot_id: str | None = None, state: str | None = None, goal_id: int | None = None, limit: int = 100,
                  before_id: int | None = None) -> dict:
        """Goal runs, newest first, optionally of one robot, in one state, or of one library goal. At most `limit` (1 to 500, default
        100); `more` says whether older ones match too, and `before_id` (the oldest id of the last page) asks for the next page."""
        return api.call("GET", "/goal-runs", query={"robot": robot_id, "state": state, "goal": goal_id, "limit": limit, "before": before_id})

    @mcp.tool()
    def get_run(run_id: int, decisions_since: int | None = None) -> dict:
        """One goal run: state, reason, progress, result, the guardrails it ran with, and the navigator's decisions. A long run has many:
        pass `decisions_since` (0 the first time, then the `decisions_n` of your last answer) to get only the newer ones; `decisions_n` counts them all."""
        return api.call("GET", f"/goal-runs/{run_id}", query={"decisions_since": decisions_since})

    @mcp.tool()
    def cancel_run(run_id: int) -> dict:
        """Cancel a running goal: the navigator stops and the robot is stopped."""
        return api.call("POST", f"/goal-runs/{run_id}/cancel")

    @mcp.tool()
    def save_run(run_id: int, name: str, folder: str = "") -> dict:
        """Put the goal of a run in the library."""
        return api.call("POST", f"/goal-runs/{run_id}/save", {"name": name, "folder": folder})

    # --- sites, areas, objects: read, and naming an object ---------------------------------------------
    @mcp.tool()
    def list_sites() -> dict:
        """The sites the operator keeps."""
        return api.call("GET", "/sites")

    @mcp.tool()
    def get_site(site: str) -> dict:
        """One site: name, kind, frame, counts, and its dock pose (the first placed start it saw, or the robot's own pose)."""
        return api.call("GET", f"/sites/{q(site)}")

    @mcp.tool()
    def list_areas(site: str) -> dict:
        """The operator's areas of a site, each with its outline and the ids of the objects in it. Only the operator draws them."""
        return api.call("GET", f"/sites/{q(site)}/areas")

    @mcp.tool()
    def get_area(site: str, area: str) -> dict:
        """One area of a site by id: its outline and the objects in it."""
        return api.call("GET", f"/sites/{q(site)}/areas/{q(area)}")

    @mcp.tool()
    def area_at(site: str, x: float, y: float) -> dict:
        """Which area holds a point of the site frame (metres), or none defined."""
        return api.call("GET", f"/sites/{q(site)}/areas/at", query={"x": x, "y": y})

    @mcp.tool()
    def list_objects(site: str) -> dict:
        """The site's objects: stable id, kind, label, position, area, confidence."""
        return api.call("GET", f"/sites/{q(site)}/objects")

    @mcp.tool()
    def get_inventory(site: str) -> dict:
        """The confirmed objects by area."""
        return api.call("GET", f"/sites/{q(site)}/inventory")

    @mcp.tool()
    def get_site_guardrails(site: str) -> dict:
        """The site's guardrails, including its no-go areas."""
        return api.call("GET", f"/sites/{q(site)}/guardrails")

    @mcp.tool()
    def export_site(site: str) -> dict:
        """The site, its areas, its named objects and its guardrails as one document (read only)."""
        return api.call("POST", f"/sites/{q(site)}/export")

    @mcp.tool()
    def label_object(site: str, object_id: str, label: str) -> dict:
        """Name an object ("this is my desk"). The label works in goals: go_to_object {label}."""
        return api.call("POST", f"/sites/{q(site)}/objects/{q(object_id)}/label", {"label": label})

    return mcp
