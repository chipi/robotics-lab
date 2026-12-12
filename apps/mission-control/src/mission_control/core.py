"""Mission Control's core (RFC-0014 §3): the robots behind their gates, the goal library, goal runs, the
sites. No HTTP in here: `api.py` is one client of this, a test is another.

Time is injected (`clock` for durations, `wall` for stamps), and `tick()` is what moves things on: in
service each robot has two threads (one reads it, one drives its run), so a robot that stops answering holds up
only itself (§3.3.1); a test calls `tick()` by hand with a fake clock."""

import sys
import threading
import time
from pathlib import Path

from robotgate import GateError, ProtocolError
from runfile import gridfile

from . import goals, planning
from .errors import ApiError, conflict, invalid, not_found
from .alarms import RecentAlarms
from .auth import Tokens
from .events import EventBus
from .robots import RobotRuntime, make_adapter
from .sites import UNPLACED, Sites
from .telemetry import adapter_key, make as make_telemetry_hook
from .store import Store, dumps, loads

TICK_S = 0.1
PROGRESS_EVERY_S = 1.0
STOP_ALL_WAIT_S = 3.0
SLOW_CANCEL_S = 5.0
LEFTOVER_CANCEL_S = 3.0     # at most this long at start for the navigators to take the cancel of a run the last process left


class _NoMap(Exception):
    """A map to show that cannot be had now: said as the reason of a `given-map` with none, not as an error."""


class ActiveRun:
    """The goal run on a robot now."""

    def __init__(self, run_id: int, goal: dict, site_id: str | None):
        self.id, self.goal, self.site_id = run_id, goal, site_id
        self.assoc: dict = {}  # navigator object ids -> the site's (sites.merge_run_objects)
        self.decisions = 0
        self.last_progress = None
        self.holder = None      # the lease holder once the navigator took the robot: the name the gate shows for this run


def _map_ids(value, ids: dict):
    """Rewrite the navigator's object ids in a run's result to the site's stable ones."""
    if isinstance(value, dict):
        return {k: (ids.get(v, v) if k == "id" and isinstance(v, str) else _map_ids(v, ids)) for k, v in value.items()}
    if isinstance(value, list):
        return [_map_ids(v, ids) for v in value]
    return value


class MissionControl:
    def __init__(self, robot_configs: list, *, state_dir=None, clock=time.monotonic, wall=time.time, planner=None, telemetry=None):
        self.clock, self.wall = clock, wall
        self.telemetry = telemetry     # a runfile.telemetry Sink or None; the caller (cli) closes it, after close()
        self.planner = planner         # an LLM planner (planner.LlmPlanner) or None: off
        self.state_dir = Path(state_dir) if state_dir else None
        self.store = Store(self.state_dir / "mission-control.sqlite" if self.state_dir else None)
        self.bus = EventBus(wall)
        self.alarms = RecentAlarms(wall)
        self.bus.listen(self.alarms.on_event)
        if telemetry is not None:
            self.bus.listen(make_telemetry_hook(telemetry, lambda rid: adapter_key(self.robots[rid].cfg.adapter)).listener)
        self.sites = Sites(self.store, wall, maps_dir=self.state_dir / "site-maps" if self.state_dir else None)
        self.tokens = Tokens(self.store, wall)
        self._cancel_requested: dict = {}      # run id -> wall time the navigator took its cancel, until the run ends (memory only: a restart ends the run)
        self.robots: dict = {}
        for cfg in robot_configs:
            rt = RobotRuntime(cfg, make_adapter(cfg, clock), clock=clock, wall=wall, bus=self.bus,
                              log_dir=self.state_dir)
            if rt.navigator is not None:
                rt.navigator.bind(lambda text, rt=rt, **data: self._decision(rt, text, data),
                                  lambda objs, rt=rt: self._objects(rt, objs))
                if hasattr(rt.navigator, "on_anomaly"):
                    rt.navigator.on_anomaly = lambda a, rt=rt: self._anomaly(rt, a)
            self.robots[cfg.id] = rt
        self._threads: list = []
        self._stopping = threading.Event()
        self._group_lock = threading.RLock()
        self._cancelling: set = set()
        self._forming: set = set()      # groups whose children are still being created: not ended until all exist
        self._interrupt_leftovers()

    # --- running -------------------------------------------------------------------------------------

    def _interrupt_leftovers(self) -> None:
        """Runs the last process left queued or running have no one driving them now: they end `interrupted`, a group's children before its
        parent. Each robot that had one is told to cancel on its navigator (best effort, a few seconds at most: a navigator that still runs
        the goal would hold the robot under no record)."""
        rows = self.store.all("SELECT id, robot, state, share FROM goal_runs WHERE state IN ('queued', 'running') ORDER BY share IS NOT NULL, id")
        for row in rows:
            reason = f"Mission Control restarted while this run was {row['state']}: nothing of this process was driving it any more"
            self.store.execute("UPDATE goal_runs SET state = 'interrupted', reason = ?, as_expected = 0, ended_at = ? WHERE id = ?",   # as _end_run: no end but its own is as expected
                               (reason, self.wall(), row["id"]))
            self.bus.emit("goal-run", robot=None if row["share"] else row["robot"], goal_run=row["id"], state="interrupted", reason=reason, as_expected=False)
        held = {self.robots[r["robot"]] for r in rows if not r["share"] and r["robot"] in self.robots and self.robots[r["robot"]].navigator is not None}

        def cancel(rt) -> None:
            try:
                rt.navigator.goal_cancel()
            except Exception:           # noqa: BLE001 - best effort: the robot may be off, the navigator down
                pass

        threads = [threading.Thread(target=cancel, args=(rt,), daemon=True) for rt in held]
        for t in threads:
            t.start()
        deadline = time.monotonic() + LEFTOVER_CANCEL_S
        for t in threads:
            t.join(max(0.0, deadline - time.monotonic()))

    def tick(self) -> None:
        for rt in self.robots.values():
            self.tick_robot(rt)

    def tick_robot(self, rt: RobotRuntime) -> None:
        self._read_robot(rt)
        self._drive_robot(rt)

    def _read_robot(self, rt: RobotRuntime) -> None:
        rt.poll()
        rt.gate.tick()

    def _drive_robot(self, rt: RobotRuntime) -> None:
        with rt.mutex:
            act, nav = rt.active, rt.navigator
            if nav is None or act is None:
                return
            nav.step()
            self._sync(rt, act)

    def start(self) -> None:
        """Two threads per robot: one reads it, one drives its run. A run's record is written, with the robot's lock held, by the second
        (and by requests), and a disk that stalls there must not stop the first: `online` is the age of the robot's last answer (RFC-0014
        section 3.3.1), and a robot that answers is not offline because a commit is slow."""
        for rt in self.robots.values():
            for step, role in ((self._read_robot, "read"), (self._drive_robot, "drive")):
                t = threading.Thread(target=self._loop, args=(rt, step, role), name=f"robot-{rt.cfg.id}-{role}", daemon=True)
                t.start()
                self._threads.append(t)

    def _loop(self, rt: RobotRuntime, step, role: str) -> None:
        while not self._stopping.is_set():
            try:
                step(rt)
                rt.said.pop(f"tick-{role}", None)
            except (OSError, GateError, ProtocolError) as exc:
                self.bus.emit("error", robot=rt.cfg.id, message=f"{type(exc).__name__}: {exc}")
            except Exception as exc:        # a bug is said once per type, with its traceback; the loop lives on either way
                rt.unexpected(f"tick-{role}", exc)
            self._stopping.wait(TICK_S)

    def close(self) -> None:
        self._stopping.set()
        self.bus.wake()
        deadline = time.monotonic() + 2.0
        for t in self._threads:
            t.join(timeout=max(0.0, deadline - time.monotonic()))
        self.store.close()

    # --- robots --------------------------------------------------------------------------------------

    def robot(self, rid: str) -> RobotRuntime:
        rt = self.robots.get(rid)
        if rt is None:
            raise not_found("robot", rid)
        return rt

    def _age(self, rt: RobotRuntime):
        return None if rt.link.ok_at is None else round(self.clock() - rt.link.ok_at, 2)

    def robot_brief(self, rt: RobotRuntime) -> dict:
        online = rt.online()
        lock = rt.gate.who()
        act = rt.active
        if act is not None and act.holder is not None and lock.get("holder") == act.holder:
            lock = {**lock, "goal_run": act.id}       # the lease is the run's own navigator's, not someone else's
        return {"id": rt.cfg.id, "label": rt.cfg.label, "kind": rt.cfg.kind, "real": rt.cfg.runs_real, "online": online,
                "lock": lock, "last_seen_age_s": self._age(rt), "driven_by": rt.driven_by(lock.get("holder")),
                **({} if online else {"offline_reason": rt.link.last_error})}      # a robot that never answered says why, not only that

    @staticmethod
    def _profile_brief(cfg) -> dict | None:
        """The profile a robot runs, for its page: the registered robot, the environment, the version this machine runs and its
        parts. None for a robot file that holds the robot itself."""
        if cfg.profile is None:
            return None
        meta = cfg.profile.meta or {}
        return {"robot": cfg.robot, "variant": cfg.variant, "version": meta.get("version"), "checksum": meta.get("checksum"),
                "subsystems": cfg.profile.data.get("subsystems", [])}

    def robot_view(self, rt: RobotRuntime) -> dict:
        return {**self.robot_brief(rt), "factsheet": rt.cfg.factsheet, "control": rt.cfg.control,
                "capabilities": rt.cfg.capabilities, "status": rt.status,
                "guardrails": rt.cfg.guardrails, "rates": rt.cfg.rates, "site": self.sites.robot_site(rt.cfg.id), "site_frame": self.sites.robot_frame(rt.cfg.id),
                "goal_run": rt.active.id if rt.active else None, "profile": self._profile_brief(rt.cfg), "body": rt.cfg.body,
                "alarms": self.alarms.view(rt.cfg.id), "battery": rt.battery_rule.view(rt.status),
                "reads": {"facts": rt.has_facts, "actions": rt.has_actions,       # what GET facts, GET actions and GET calibration answer for it (RFC-0032): a client asks only for these
                          "calibration": hasattr(rt.navigator, "calibration_list")}}

    def list_robots(self) -> list:
        return [self.robot_brief(rt) for rt in self.robots.values()]

    def get_robot(self, rid: str) -> dict:
        return self.robot_view(self.robot(rid))

    def assign_site(self, rid: str, site) -> dict:
        rt = self.robot(rid)
        if rt.active:
            raise conflict("robot_busy", f"goal run {rt.active.id} holds this robot")
        self.sites.assign_robot(rid, site)
        return self.robot_view(rt)

    def stop(self, rid: str, client: str = "api") -> dict:
        rt = self.robot(rid)
        result = rt.stop(client)
        self._after_stop(rt)
        return result

    def stop_all(self, client: str = "api") -> dict:
        """Every robot at once (§3.8): a failing or silent robot is reported and the others still stop."""
        results: dict = {}

        def one(rt):
            try:
                results[rt.cfg.id] = rt.stop(client)       # the robot's own answer is the report; the run's end after it can take longer
            except Exception as exc:
                results[rt.cfg.id] = {"robot": rt.cfg.id, "confirmed": False, "error": f"{type(exc).__name__}: {exc}"}
                return
            try:
                self._after_stop(rt)
            except Exception as exc:        # noqa: BLE001 - the stop was sent and is reported; the run's end is said on the stream
                self.bus.emit("error", robot=rt.cfg.id, message=f"STOP: {type(exc).__name__}: {exc}")

        workers = [threading.Thread(target=one, args=(rt,), daemon=True) for rt in self.robots.values()]
        for w in workers:
            w.start()
        deadline = self.clock() + STOP_ALL_WAIT_S
        for w in workers:
            w.join(max(0.0, deadline - self.clock()))
        out = [results.get(rid, {"robot": rid, "confirmed": False, "error": f"no answer in {STOP_ALL_WAIT_S:g} s"})
               for rid in self.robots]
        self.bus.emit("stop-all", client=client, robots=out)
        return {"robots": out, "all_confirmed": all(r["confirmed"] for r in out)}

    def _after_stop(self, rt: RobotRuntime) -> None:
        """A STOP latches (RFC-0017 §3.4): the run's lease is gone, so it ends `cancelled` now, not at the
        next tick."""
        with rt.mutex:
            if rt.active and rt.navigator is not None:
                settle = getattr(rt.navigator, "settle", None)
                if settle is not None:
                    settle(3.0)            # a navigator in its own process sees the lost lease at its next tick
                rt.navigator.step()
                self._sync(rt, rt.active)
            if rt.active and rt.navigator is not None:
                # still running: its navigator took the lease after the STOP (a start in flight held this lock), so it never lost
                # one. A STOP is never lost: the run is cancelled.
                try:
                    rt.navigator.goal_cancel()
                except Exception as exc:    # noqa: BLE001 - the robot is stopped already; the run's end is said, never raised
                    self.bus.emit("error", robot=rt.cfg.id, message=f"STOP: the run's cancel was not delivered: {exc}")
                self._sync(rt, rt.active)

    # --- the goal library -----------------------------------------------------------------------------

    def _goal_view(self, row: dict) -> dict:
        return {"id": row["id"], **loads(row["spec"]), "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def _folder_clash(self, goal: dict, except_id: int | None = None) -> None:
        for r in self.store.all("SELECT id, name, folder FROM goals WHERE retired = 0"):
            if r["id"] != except_id and r["folder"] == goal["folder"] and r["name"].lower() == goal["name"].lower():
                raise conflict("name_taken", f"the folder {goal['folder'] or '/'} has a goal called {goal['name']!r}")

    def create_goal(self, spec) -> dict:
        goal = planning.validate(spec)
        with self.store.transaction():
            self._folder_clash(goal)
            now = self.wall()
            gid = self.store.execute("INSERT INTO goals (name, folder, spec, created_at, updated_at) VALUES (?,?,?,?,?)",
                                     (goal["name"], goal["folder"], dumps(goal), now, now))
        return self.get_goal(gid)

    def _goal_row(self, gid) -> dict:
        row = self.store.one("SELECT * FROM goals WHERE id = ? AND retired = 0", (gid,)) if isinstance(gid, int) else None
        if row is None:
            raise not_found("goal", gid)
        return row

    def get_goal(self, gid: int) -> dict:
        return self._goal_view(self._goal_row(gid))

    def list_goals(self, folder: str | None = None) -> list:
        rows = self.store.all("SELECT * FROM goals WHERE retired = 0 ORDER BY folder, name")
        if folder is not None:
            folder = planning.normalise_folder(folder)
            rows = [r for r in rows if folder == "" or r["folder"] == folder or r["folder"].startswith(folder + "/")]
        return [self._goal_view(r) for r in rows]

    def _running_goal(self, gid: int) -> None:
        for rt in self.robots.values():
            if rt.active and self.store.one("SELECT goal_id FROM goal_runs WHERE id = ?", (rt.active.id,))["goal_id"] == gid:
                raise conflict("goal_running", f"goal run {rt.active.id} of this goal is running")

    def update_goal(self, gid: int, spec) -> dict:
        self._goal_row(gid)
        self._running_goal(gid)
        goal = planning.validate(spec)
        with self.store.transaction():
            self._folder_clash(goal, gid)
            self.store.execute("UPDATE goals SET name = ?, folder = ?, spec = ?, updated_at = ? WHERE id = ?",
                               (goal["name"], goal["folder"], dumps(goal), self.wall(), gid))
        return self.get_goal(gid)

    def retire_goal(self, gid: int) -> None:
        self._goal_row(gid)
        self._running_goal(gid)
        self.store.execute("UPDATE goals SET retired = 1, updated_at = ? WHERE id = ?", (self.wall(), gid))

    # --- goal runs ------------------------------------------------------------------------------------

    def run_goal(self, gid: int, body, client: str | None = None) -> dict:
        row = self._goal_row(gid)
        return self._start_run(loads(row["spec"]), body, gid, client)

    def run_adhoc(self, body, client: str | None = None) -> dict:
        if not isinstance(body, dict) or "goal" not in body:
            raise invalid("body is {goal, robots, target}")
        return self._start_run(body["goal"], body, None, client)

    def _site_of(self, body: dict, rt: RobotRuntime):
        site = body.get("site") or self.sites.robot_site(rt.cfg.id)
        if site is not None:
            self.sites.get(site)
        return site

    def _area_id(self, site_id, ref: str) -> str:
        """An area of the run's site by id or name. Raises ValueError with the reason when there is none."""
        if site_id is None:
            raise ValueError("this goal names an area and the run has no site")
        try:
            return self.sites.area(site_id, ref)["id"]
        except ApiError:
            raise ValueError(f"no area {ref!r} in this site") from None

    def _canonical(self, site_id, goal: dict) -> dict:
        """The goal's params with every area by id."""
        p = dict(goal["params"])
        if "area" in p:
            p["area"] = self._area_id(site_id, p["area"])
        if "areas" in p:
            p["areas"] = [self._area_id(site_id, a) for a in p["areas"]]
        return p

    def _start_run(self, goal_spec, body, goal_id, client: str | None = None) -> dict:
        if not isinstance(body, dict):
            raise invalid("body is {robots, target, site?}")
        if body.get("team") is not None or (isinstance(body.get("robots"), list) and len(body["robots"]) > 1):
            if body.get("start_pose") is not None:
                raise invalid("a start pose is where one robot stands: name one robot, not several or a team", "bad_start_pose")
            if body.get("map_mode") is not None or body.get("map") is not None:
                raise invalid("a map is placed for one robot: name one robot, not several or a team", "bad_map_mode")
            return self._start_group(goal_spec, body, goal_id, client)
        robots = body.get("robots")
        if not isinstance(robots, list) or not robots or not all(isinstance(r, str) for r in robots):
            raise invalid("robots is a list with the ids of the robots to run on, or team names a team")
        if body.get("share") is not None:
            raise invalid("share says how several robots share a goal: name several robots or a team")
        rt = self.robot(robots[0])
        target = body.get("target", "sim")
        if target not in ("sim", "real"):
            raise invalid("target is 'sim' or 'real'")
        if target == "real" and rt.cfg.kind == "fake":
            raise invalid("the fake robot is not a real robot")
        goal = planning.validate(goal_spec, require_name=False)
        start_pose = goals.start_pose(body.get("start_pose"))
        site_id = self._site_of(body, rt)
        chosen = self._map_choice(rt, *goals.map_request(body), site_id, target)
        if not rt.online():
            raise ApiError(503, "robot_offline", f"{rt.cfg.id} is offline: nothing was queued", robot=rt.cfg.id)
        with rt.mutex:
            if rt.active:
                raise conflict("robot_busy", f"goal run {rt.active.id} holds {rt.cfg.id}", goal_run=rt.active.id)
            return self._create_and_start(rt, goal, goal_id, site_id, target, None, client, start_pose, chosen)

    def _map_choice(self, rt: RobotRuntime, mode, ref, site_id, target: str) -> dict | None:
        """The map a run names, checked (RFC-0040 section 3.1): None when it names none, else `{mode, id?, map?}` with `map` what the navigator is
        handed, `{path, sha256, source, anchor}`, from the stored files. A prior map is the run's site's: by id, else the site's default; one
        that is unknown (404), retired (409 `map_retired`) or another site's is refused before a run exists, and so is the scene for a real robot
        (422 `scene_needs_sim`). The path is read by the navigator's server, which runs on this machine: a stored map's folder is under `--state`."""
        if mode is None:
            return None
        if mode == "live":
            return {"mode": "live"}
        if mode == "scene":
            if self._real(rt, target):
                raise invalid("the scene is the simulator's world: a real robot cannot be given it as a map", "scene_needs_sim")
            return {"mode": "scene"}
        if site_id is None:
            raise invalid("a prior map is a site's: this run has no site (assign the robot one or name it)", "map_needs_site")
        if (ref or {}).get("site") not in (None, site_id):
            raise invalid(f"the map is the site {ref['site']!r}'s and the run is at {site_id!r}: a prior map is the run's own site's", "bad_map")
        mid = (ref or {}).get("id") or self.sites.default_map(site_id)
        if mid is None:
            raise invalid(f"the site {site_id!r} has no default map: name one by id", "no_default_map")
        row = self.sites.get_map(site_id, mid)
        if row["retired"]:
            raise conflict("map_retired", f"the map {mid!r} of the site {site_id!r} is retired", site=site_id, map=mid)
        if row["anchor"].get("by") is None:
            raise invalid(UNPLACED, "map_not_placed")
        path, _ = self.sites.map_file(site_id, mid, "yaml")
        anchor = {k: row["anchor"][k] for k in ("x", "y", "yaw")}
        return {"mode": "prior", "id": mid, "map": {"path": str(path), "sha256": row["sha256"], "source": row["source"], "anchor": anchor}}

    def map_choices(self, rid: str) -> dict:
        """What the Goal panel's Map choice offers for this robot at its site, and which it takes first, with the reason when that is not the
        obvious one (RFC-0040 section 3.1). `live`: the robot's own map, for a robot that has one; the scene, for a simulated robot with a
        navigator of the runner's kind (not the fake's); the site's stored maps, the default first. A robot with no map of its own whose
        navigator does not say it senses drops (the runner's D19 reads `hello` the same way) is offered no empty box: it takes the scene on a
        simulator, else the site's default map. One entry or none: the page hides the choice."""
        rt = self.robot(rid)
        caps, site_id = rt.cfg.capabilities, self.sites.robot_site(rid)
        out: dict = {"robot": rid, "site": site_id, "choices": [], "default": None, "why": None, "senses_drops": None}
        if not caps.get("navigator"):
            return out
        runner = rt.cfg.kind != "fake"          # the fake's navigator takes no map: it would ignore one it is handed
        has_live = bool(caps.get("map"))
        if not has_live and runner:
            senses = getattr(rt.navigator, "senses", None)
            out["senses_drops"] = senses() if senses else None
        blind = runner and not has_live and out["senses_drops"] is not True
        choices = []
        if not blind:
            choices.append({"key": "live", "mode": "live", "label": "the robot's live map" if has_live else "no map (an empty box)"})
        if runner and not self._real(rt, "sim"):
            choices.append({"key": "scene", "mode": "scene", "label": "the simulator's scene (a known map)"})
        if runner and site_id is not None:
            maps = [m for m in self.sites.maps(site_id) if m["anchor"].get("by")]      # a map with no place in the site frame is refused as a prior map
            for m in sorted(maps, key=lambda m: not m["default"]):
                choices.append({"key": f"prior:{m['id']}", "mode": "prior", "map": {"site": site_id, "id": m["id"]},
                                "label": m["name"] + (" (the site's default)" if m["default"] else "")})
        out["choices"] = choices
        if not blind:
            out["default"] = "live" if choices else None
            return out
        first = next((c for c in choices if c["mode"] == "scene"), choices[0] if choices else None)
        out["default"] = first["key"] if first else None
        why = "this robot has no map of its own and its navigator does not sense drops, so an empty box is not offered"
        out["why"] = (f"{why}: it plans on " + ("the simulator's scene" if first["mode"] == "scene" else f"the stored map {first['label']}") if first
                      else f"{why}, and a real robot has no scene: import a map into its site")
        return out

    def given_map(self, rid: str, choice: str | None = None) -> dict:
        """The map a robot with no live map of its own has to show (acceptance gap N6): the one of `map_choices` the page's Map choice names, else its
        default when that is a given map, else the first given one, as an occupancy grid like `GET /robots/{id}/map` plus `choice` (`{key, mode, label}`).
        The scene is the runner's (its `scene.map`), a stored map the site's (its files, shifted by its anchor: a turned anchor is refused). `{map, why}`: `map`
        null with the reason when there is none to show (offered none, the navigator not answering): not an error, the page says why. 404 `no_map` for a
        robot that has a live map or a `choice` it is not offered."""
        rt = self.robot(rid)
        if rt.cfg.capabilities.get("map"):
            raise ApiError(404, "no_map", f"{rid} has a live map of its own: GET its /map")
        offered = self.map_choices(rid)
        given = [c for c in offered["choices"] if c["mode"] != "live"]
        pick = next((c for c in given if c["key"] == (choice or offered["default"])), None if choice else (given[0] if given else None))
        if pick is None and choice:
            raise ApiError(404, "no_map", f"{rid} is not offered the map {choice!r}")
        if pick is None:
            return {"map": None, "why": f"{rid} has no live map, and is offered no scene and no stored map"}
        try:
            grid = self._scene_grid(rt) if pick["mode"] == "scene" else self._stored_grid(pick["map"]["site"], pick["map"]["id"])
        except _NoMap as exc:
            return {"map": None, "why": str(exc)}
        return {"map": {**grid, "choice": {k: pick[k] for k in ("key", "mode", "label")}}, "why": None}

    @staticmethod
    def _scene_grid(rt: RobotRuntime) -> dict:
        scene_map = getattr(rt.navigator, "scene_map", None)
        if scene_map is None:
            raise _NoMap(f"{rt.cfg.id}'s navigator gives no scene map")
        try:
            return scene_map()
        except OSError as exc:
            raise _NoMap(f"the scene map is the runner's, and {rt.cfg.id}'s navigator did not answer: {exc}") from None
        except RuntimeError as exc:
            raise _NoMap(f"{rt.cfg.id}'s navigator gives no scene map: {exc}") from None

    def _stored_grid(self, site_id: str, mid: str) -> dict:
        view = self.sites.get_map(site_id, mid)
        a = view["anchor"]
        if abs(a["yaw"]) > 1e-9:
            raise invalid(f"the map {mid!r} is anchored with a turn ({a['yaw']} rad): the home map draws a grid unturned", "bad_map")
        path, _ = self.sites.map_file(site_id, mid, "yaml")
        g = gridfile.read(path)
        return {"kind": "occupancy_grid", "resolution_m": g.resolution_m, "origin": [g.origin[0] + a["x"], g.origin[1] + a["y"]], "width": g.width, "height": g.height,
                "data": [100 if c == "#" else 0 if c == "." else -1 for c in g.cells], "frame": "site", "version": 0, "map": mid, "sha256": view["sha256"]}

    # --- one goal on several robots (RFC-0014 §3.4.4) ----------------------------------------------------------

    def _group_ids(self, body: dict) -> list:
        if body.get("team") is not None:
            if body.get("robots") is not None:
                raise invalid("name robots or a team, not both")
            name = body["team"]
            ids = sorted(rid for rid, rt in self.robots.items() if name in rt.cfg.teams)
            if not ids:
                raise not_found("team", name)
            return ids
        robots = body.get("robots")
        if not all(isinstance(r, str) for r in robots) or len(set(robots)) != len(robots):
            raise invalid("robots is a list of different robot ids")
        for rid in robots:
            self.robot(rid)
        return sorted(robots)

    def _start_group(self, goal_spec, body: dict, goal_id, client: str | None = None) -> dict:
        """A goal run for several robots: a parent run and one child run per robot. `each`: every robot does the whole goal,
        independently, and the parent holds one result per robot. `any`: the first robot to reach it ends the goal and the
        others are cancelled. A robot that cannot take part is left out with its reason (a child run in the state refused); if none
        can, the group is refused. The leases are taken in the order of the robot ids and, if a robot is held by another client,
        the ones already taken are released and the group fails naming it (RFC-0017 §3.5.3)."""
        ids = self._group_ids(body)
        share = body.get("share", "each")
        if share == "split":
            raise ApiError(501, "not_built", "share: split (dividing the goal's area between robots) is RFC-0014 step 10")
        if share not in ("each", "any"):
            raise invalid("share is 'each' or 'any'")
        target = body.get("target", "sim")
        if target not in ("sim", "real"):
            raise invalid("target is 'sim' or 'real'")
        rts = [self.robot(i) for i in ids]
        if target == "real" and any(rt.cfg.kind == "fake" for rt in rts):
            raise invalid("the fake robot is not a real robot")
        goal = planning.validate(goal_spec, require_name=False)
        sites = {self._site_of(body, rt) for rt in rts}
        now = self.wall()
        parent_id = self.store.execute(
            "INSERT INTO goal_runs (goal_id, goal, robot, site_id, target, state, guardrails, conditions, created_at, started_at, share, client)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (goal_id, dumps(goal), ",".join(ids), sites.pop() if len(sites) == 1 else None, target, "running", "[]",
             dumps({"done_when": goal["done_when"], "not_checkable": []}), now, now, share, client))
        self.bus.emit("goal-run", goal_run=parent_id, state="running", share=share, robots=ids, client=client)
        held = None
        self._forming.add(parent_id)
        try:
            for rt in rts:
                site_id = self._site_of(body, rt)
                if not rt.online():
                    self._refuse_child(rt, goal, goal_id, parent_id, site_id, target, f"{rt.cfg.id} is offline: left out", client)
                    continue
                with rt.mutex:
                    if rt.active:
                        self._refuse_child(rt, goal, goal_id, parent_id, site_id, target, f"goal run {rt.active.id} holds {rt.cfg.id}: left out", client)
                        continue
                    child = self._create_and_start(rt, goal, goal_id, site_id, target, parent_id, client)
                if child["state"] == "refused" and str(child["reason"]).startswith("driven by"):
                    held = (rt.cfg.id, child["reason"])
                    break
        finally:
            self._forming.discard(parent_id)
        if held is not None:
            for k in self.store.all("SELECT id, state FROM goal_runs WHERE parent_id = ?", (parent_id,)):
                if k["state"] in goals.ACTIVE:
                    self.cancel_run(k["id"])
            self._finish_group(parent_id, "refused", f"{held[0]} is held ({held[1]}): the robots already taken were released", None)
        else:
            self._refresh_group(parent_id)
        return self.get_run(parent_id)

    def _refuse_child(self, rt: RobotRuntime, goal: dict, goal_id, parent_id: int, site_id, target, reason: str, client=None) -> int:
        now = self.wall()
        run_id = self.store.execute(
            "INSERT INTO goal_runs (goal_id, goal, robot, site_id, target, state, reason, guardrails, conditions, as_expected, created_at,"
            " ended_at, parent_id, client) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (goal_id, dumps(goal), rt.cfg.id, site_id, target, "refused", reason, "[]", dumps({"done_when": goal["done_when"], "not_checkable": []}),
             int(goal["expect"] == "refuse"), now, now, parent_id, client))
        self.bus.emit("goal-run", robot=rt.cfg.id, goal_run=run_id, state="refused", reason=reason, client=client)
        return run_id

    def _refresh_group(self, parent_id: int) -> None:
        """Called whenever a child run changes: end the group when its children have ended, and for `any` send the others home as
        soon as one has reached the goal."""
        with self._group_lock:
            parent = self.store.one("SELECT * FROM goal_runs WHERE id = ?", (parent_id,))
            if parent is None or parent["state"] in goals.TERMINAL or parent_id in self._forming:
                return
            kids = self.store.all("SELECT * FROM goal_runs WHERE parent_id = ? ORDER BY id", (parent_id,))
            active = [k for k in kids if k["state"] in goals.ACTIVE]
            winner = min((k for k in kids if k["state"] in goals.SUCCESS), key=lambda k: k["ended_at"], default=None)
            if parent["share"] == "any" and winner is not None and active:
                if parent_id not in self._cancelling:
                    self._cancelling.add(parent_id)
                    threading.Thread(target=lambda: [self._cancel_quietly(k["id"]) for k in active], daemon=True).start()
                return
            if active:
                return
            self._cancelling.discard(parent_id)
            took_part = [k for k in kids if k["state"] != "refused"]
            if not took_part:
                reasons = "; ".join(f"{k['robot']}: {k['reason']}" for k in kids)
                self._finish_group(parent_id, "refused", f"no robot could take the goal: {reasons}", None)
                return
            results = {k["robot"]: {"state": k["state"], "reason": k["reason"], "result": loads(k["result"]), "run": k["id"]} for k in kids}
            if parent["share"] == "any" and winner is not None:
                self._finish_group(parent_id, winner["state"], None, {"winner": winner["robot"], "result": loads(winner["result"]), "robots": results})
                return
            states = {k["state"] for k in took_part}
            if all(k["state"] in goals.SUCCESS for k in took_part):
                state, reason = ("done" if states == {"done"} else "reached"), None
            elif len(states) == 1:
                state, reason = states.pop(), "; ".join(f"{k['robot']}: {k['reason']}" for k in took_part if k["reason"])
            else:
                state = "failed"
                reason = "; ".join(f"{k['robot']}: {k['state']}" + (f" ({k['reason']})" if k["reason"] else "") for k in took_part
                                   if k["state"] not in goals.SUCCESS)
            self._finish_group(parent_id, state, reason or None, results)

    def _finish_group(self, parent_id: int, state: str, reason, result) -> None:
        goal = loads(self.store.one("SELECT goal FROM goal_runs WHERE id = ?", (parent_id,))["goal"])
        as_expected = state in goals.SUCCESS if goal["expect"] == "reach" else state == "refused"
        self.store.execute("UPDATE goal_runs SET state = ?, reason = ?, result = ?, as_expected = ?, ended_at = ? WHERE id = ?",
                           (state, reason, dumps(result), int(as_expected), self.wall(), parent_id))
        self.bus.emit("goal-run", goal_run=parent_id, state=state, reason=reason, result=result, as_expected=as_expected)

    def _cancel_quietly(self, run_id: int) -> None:
        try:
            self.cancel_run(run_id)
        except ApiError:
            pass                                   # it ended by itself in the meantime

    def _create_and_start(self, rt: RobotRuntime, goal: dict, goal_id, site_id, target, parent_id=None, client=None,
                          start_pose: dict | None = None, chosen: dict | None = None) -> dict:
        reason = None
        goal_guards = []
        for g in goal["must_not"]:
            if g["name"] == "no_go_area":
                try:
                    g = {"name": "no_go_area", "area": self._area_id(site_id, g["area"])}
                except ValueError as exc:
                    reason = reason or str(exc)
                    continue
            goal_guards.append(g)
        levels = {"robot": rt.cfg.guardrails, "goal": goal_guards}
        if site_id is not None:
            levels["site"] = self.sites.guardrails(site_id)
        merged = planning.merge(levels)
        caps = rt.cfg.capabilities
        conditions = {"done_when": goal["done_when"], "not_checkable": goals.not_checkable(caps, goal),
                      **({"start_pose": start_pose} if start_pose else {}),
                      **({"map_mode": chosen["mode"]} if chosen else {}), **({"map": chosen["id"]} if chosen and chosen.get("id") else {})}
        rehearsal = self._rehearsal(rt, goal, site_id, target)
        if rehearsal is not None:
            conditions["rehearsal"] = rehearsal
        facts = rt.read_facts(quiet=True) if rt.has_facts else None      # what the robot ran, as read now: a read that fails stores the older one, with its read_at
        now = self.wall()
        run_id = self.store.execute(
            "INSERT INTO goal_runs (goal_id, goal, robot, site_id, target, state, guardrails, conditions, created_at, parent_id, client, facts)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (goal_id, dumps(goal), rt.cfg.id, site_id, target, "queued", dumps(merged), dumps(conditions), now, parent_id, client, dumps(facts) if facts else None))
        self.bus.emit("goal-run", robot=rt.cfg.id, goal_run=run_id, state="queued", client=client)
        reason = reason or goals.capability_refusal(caps, goal, merged, has_site=site_id is not None,
                                                    map_mode=chosen and chosen["mode"], placed=start_pose is not None)
        reason = reason or rt.cfg.real_run_refusal()        # before the rehearsal's: a robot not allowed to run for real is not asked whether it rehearsed
        if reason is None and rehearsal is not None and rehearsal["flagged"] and rehearsal["state"] != "rehearsed":
            reason = (f"this goal is simulator-first and has no passing simulator run: run this goal as it is now (version "
                      f"{rehearsal['goal_version']}) on {rehearsal['rehearse_on'] or 'a simulated robot of the same kind'} and have it end "
                      f"as expected, within {goals.REHEARSAL_MAX_AGE_S / 3600:g} h, before it runs on the real one")
        params = None
        if reason is None:
            try:
                params = self._canonical(site_id, goal)
                for g in merged:
                    if g["name"] == "no_go_area":
                        g["outline"] = self._outline(site_id, g["area"])
            except ValueError as exc:
                reason = str(exc)
        if reason is not None:
            self._end_run(run_id, rt, goal, "refused", reason, None, None, None)
            return self.get_run(run_id)
        seed = self.sites.seed(site_id) if site_id is not None else {"objects": [], "areas": []}
        if site_id is not None and (rt.status or {}).get("pose") and caps.get("localisation", {}).get("how") == "dock":
            dock = {**start_pose, "frame": "site", "set_from": "placed_start"} if start_pose else {**rt.status["pose"], "set_from": "robot_pose"}
            self.sites.set_dock_if_unset(site_id, {**dock, "robot": rt.cfg.id})
        rt.active = ActiveRun(run_id, goal, site_id)
        spec = {"kind": goal["kind"], "params": params, "budget": goal.get("budget"),
                "conditions": {"done_when": goal["done_when"], "guardrails": merged}, "seed": seed,
                "goal_run": {"id": run_id, "name": goal["name"], "kind": goal["kind"], "robot": rt.cfg.id, "site": site_id},
                **({"start_pose": start_pose} if start_pose else {}),
                **({"map_mode": "scene"} if chosen and chosen["mode"] == "scene" else {}), **({"map": chosen["map"]} if chosen and chosen.get("map") else {})}
        try:
            started = rt.navigator.goal_start(spec)
        except Exception as exc:
            rt.active = None
            self._end_run(run_id, rt, goal, "failed", f"the navigator did not start the goal: {exc}", None, None, None)
            return self.get_run(run_id)
        status = rt.navigator.goal_status()
        if status["state"] in ("refused", "failed"):      # failed: the start got no answer, the goal may be running and was told to cancel
            self._end_run(run_id, rt, goal, status["state"], status.get("reason"), None, None, None)
            return self.get_run(run_id)
        try:
            who = rt.gate.who()
            rt.active.holder = None if who.get("unreachable") else who.get("holder")
        except (OSError, GateError, ProtocolError):
            pass
        self.store.execute("UPDATE goal_runs SET state = 'running', started_at = ?, run_key = ? WHERE id = ?",
                           (self.wall(), started.get("run_key"), run_id))
        self.bus.emit("goal-run", robot=rt.cfg.id, goal_run=run_id, state="running", run_key=started.get("run_key"))
        self._sync(rt, rt.active)
        return self.get_run(run_id)

    def _real(self, rt: RobotRuntime, target: str) -> bool:
        """Is this run on the real robot? Either the operator says so (`target`) or the robot's profile variant does; a robot with no
        registered profile (the fake) has only the first, since its `variant` is a default, not a fact about an environment."""
        return target == "real" or (rt.cfg.robot is not None and rt.cfg.variant == "real")

    def _simulated_twins(self, rt: RobotRuntime) -> list:
        """The robots of this Mission Control that are `rt`'s kind (the same registered robot) in the simulator variant."""
        if rt.cfg.robot is None:
            return []
        return sorted(r.cfg.id for r in self.robots.values() if r is not rt and r.cfg.robot == rt.cfg.robot and r.cfg.variant == "sim")

    def _rehearsal(self, rt: RobotRuntime, goal: dict, site_id, target: str) -> dict | None:
        """What a run on the real robot records about its rehearsal in the simulator (None for a run that is not real): `flagged` (the
        goal is simulator-first), `state` (`rehearsed` or `not_rehearsed`), `run` (the simulator run that rehearsed it), `goal_version`.

        A run rehearses when it ran this goal's content (planning.version), on a robot of the same registered kind in the simulator variant
        with target `sim`, for the same site, ended as expected with a verdict (an `rtf_low` run has none), within REHEARSAL_MAX_AGE_S.
        The goal is the stored one, so an edit drops it; the newest such run is the one named. Nothing consumes a rehearsal: a refused or
        failed real run can be tried again on the same one, until it is a day old."""
        if not self._real(rt, target):
            return None
        version = planning.version(goal)
        twins = self._simulated_twins(rt)
        found = None
        if twins:
            rows = self.store.all(
                f"SELECT * FROM goal_runs WHERE robot IN ({','.join('?' * len(twins))}) AND target = 'sim' AND as_expected = 1"
                " AND site_id IS ? AND ended_at >= ? AND share IS NULL ORDER BY ended_at DESC, id DESC",
                (*twins, site_id, self.wall() - goals.REHEARSAL_MAX_AGE_S))
            found = next((r for r in rows if planning.version(loads(r["goal"])) == version), None)
        return {"flagged": goal.get("sim_first", True), "state": "rehearsed" if found else "not_rehearsed",
                "run": found["id"] if found else None, "robot": found["robot"] if found else None, "goal_version": version,
                "rehearse_on": twins[0] if twins else None}

    def _outline(self, site_id: str, area_id: str) -> list:
        return self.sites.area(site_id, area_id)["outline"]

    def _sync(self, rt: RobotRuntime, act: ActiveRun) -> None:
        """Bring the run's record up to what the navigator says."""
        status = rt.navigator.goal_status()
        state = status["state"]
        if state in goals.TERMINAL:
            ids = act.assoc.get("ids", {})
            self._end_run(act.id, rt, act.goal, state, status.get("reason"), _map_ids(status.get("result"), ids),
                          status.get("broken"), status.get("progress"))
            return
        now = self.clock()
        if not status.get("progress"):
            return
        if act.last_progress is None or now - act.last_progress >= PROGRESS_EVERY_S:
            act.last_progress = now
            self.store.execute("UPDATE goal_runs SET progress = ? WHERE id = ?", (dumps(status.get("progress")), act.id))
            self.bus.emit("goal-run", robot=rt.cfg.id, goal_run=act.id, state="running", progress=status.get("progress"))

    def _no_verdict(self, run_id: int) -> str | None:
        """Why this run has no verdict (the first anomaly of goals.NO_VERDICT_ANOMALIES it carries, in the navigator's words), or None."""
        for d in self.store.all("SELECT data FROM anomalies WHERE run_id = ? ORDER BY n", (run_id,)):
            a = loads(d["data"])
            if a.get("anomaly") in goals.NO_VERDICT_ANOMALIES:
                return f"{a['anomaly']}: {a.get('summary') or ''}".strip(": ")
        return None

    def _end_run(self, run_id, rt, goal, state, reason, result, broken, progress) -> None:
        self._cancel_requested.pop(run_id, None)
        as_expected = state in goals.SUCCESS if goal["expect"] == "reach" else state == "refused"
        if self._no_verdict(run_id):
            as_expected = None
        self.store.execute(
            "UPDATE goal_runs SET state = ?, reason = ?, result = ?, broken = ?, progress = COALESCE(?, progress),"
            " as_expected = ?, ended_at = ? WHERE id = ?",
            (state, reason, dumps(result), dumps(broken), dumps(progress) if progress is not None else None,
             None if as_expected is None else int(as_expected), self.wall(), run_id))
        if rt.active is not None and rt.active.id == run_id:
            rt.active = None
        self.bus.emit("goal-run", robot=rt.cfg.id, goal_run=run_id, state=state, reason=reason, result=result,
                      broken=broken, as_expected=as_expected)
        parent = self.store.one("SELECT parent_id FROM goal_runs WHERE id = ?", (run_id,))["parent_id"]
        if parent is not None:
            self._refresh_group(parent)

    def _decision(self, rt: RobotRuntime, text: str, data: dict) -> None:
        act = rt.active
        if act is None:
            return
        act.decisions += 1
        self.store.execute("INSERT INTO decisions (run_id, n, at, text, data) VALUES (?,?,?,?,?)",
                           (act.id, act.decisions, self.wall(), text, dumps(data)))
        self.bus.emit("decision", robot=rt.cfg.id, goal_run=act.id, text=text, **data)

    def _anomaly(self, rt: RobotRuntime, a: dict) -> None:
        """One anomaly the navigator raised (RFC-0019's record, contract 1.1): kept with the goal run, and on the bus with the
        Observatory's page for the run at its moment (`#t=`, the run's own clock)."""
        act = rt.active
        if act is None:
            return
        n = int(a.get("n") or 0)
        self.store.execute("INSERT OR IGNORE INTO anomalies (run_id, n, at, data) VALUES (?,?,?,?)", (act.id, n, self.wall(), dumps(a)))
        row = self.store.one("SELECT robot, run_key FROM goal_runs WHERE id = ?", (act.id,))
        watch = self._watch(row) if row else None
        if watch and a.get("t") is not None:
            watch = f"{watch}#t={a['t']}"
        self.bus.emit("anomaly", robot=rt.cfg.id, goal_run=act.id, anomaly=a, watch=watch)

    def _objects(self, rt: RobotRuntime, objs: list) -> None:
        act = rt.active
        if act is None or act.site_id is None:
            return
        for o in objs:
            if o.get("seed"):
                # an object of the site's own that the navigator was seeded with: it is that object, not a new one
                if o["id"] not in act.assoc.setdefault("ids", {}):
                    act.assoc["ids"][o["id"]] = o["seed"]
                    # the sightings it already had are not new ones (the navigator counts from at least the confirm threshold)
                    act.assoc.setdefault("n", {})[o["id"]] = max(int(self.sites.object(act.site_id, o["seed"])["n"]), 3)
        changes = self.sites.merge_run_objects(act.site_id, objs, rt.cfg.id, act.assoc)
        if changes:
            self.bus.emit("objects", robot=rt.cfg.id, goal_run=act.id, site=act.site_id,
                          changes=[{"change": c, "id": i} for c, i in changes])

    def _watch(self, row: dict):
        """The Observatory's page for the run (RFC-0014 §3.11), when the robot's adapter has a run key and an Observatory."""
        rt = self.robots.get(row["robot"])
        url = getattr(rt.adapter, "watch_url", None) if rt is not None else None
        return url(row["run_key"]) if url else None

    def _run_view(self, row: dict, with_decisions: bool = False, decisions_since: int | None = None) -> dict:
        goal = loads(row["goal"])
        expected = goal["expect"]
        view = {
            "id": row["id"], "goal_id": row["goal_id"], "goal": goal, "robot": row["robot"], "site": row["site_id"],
            "target": row["target"], "state": row["state"], "reason": row["reason"], "progress": loads(row["progress"]),
            "result": loads(row["result"]), "broken": loads(row["broken"]), "guardrails": loads(row["guardrails"]),
            "conditions": loads(row["conditions"]), "run_key": row["run_key"], "watch": self._watch(row),
            "expect": expected, "as_expected": None if row["as_expected"] is None else bool(row["as_expected"]),
            "created_at": row["created_at"], "started_at": row["started_at"], "ended_at": row["ended_at"],
            "parent_id": row["parent_id"], "share": row["share"], "client": row["client"], "facts": loads(row["facts"]),
            "no_verdict": self._no_verdict(row["id"]) if row["ended_at"] is not None and row["as_expected"] is None else None,
        }
        if row["ended_at"] is None and row["id"] in self._cancel_requested:
            view["cancel_requested_at"] = self._cancel_requested[row["id"]]     # "cancelling": every read says so, not only the cancel's answer
        if row["share"]:
            view["robots"] = row["robot"].split(",")
            view["children"] = [self._run_view(k) for k in self.store.all("SELECT * FROM goal_runs WHERE parent_id = ? ORDER BY id", (row["id"],))]
        if with_decisions:
            view["decisions"] = [{"n": d["n"], "at": d["at"], "text": d["text"], **loads(d["data"])}
                                 for d in self.store.all("SELECT * FROM decisions WHERE run_id = ? AND n > ? ORDER BY n", (row["id"], decisions_since or 0))]
            if decisions_since is not None:      # only when asked: the run's other answers stay as they were
                view["decisions_n"] = self.store.one("SELECT COUNT(*) AS n FROM decisions WHERE run_id = ?", (row["id"],))["n"]
            view["anomalies"] = [{"n": d["n"], "at": d["at"], **loads(d["data"])}
                                 for d in self.store.all("SELECT * FROM anomalies WHERE run_id = ? ORDER BY n", (row["id"],))]
        return view

    def get_run(self, run_id: int, decisions_since: int | None = None) -> dict:
        """With `decisions_since=k`, only the decisions after the k-th (a poller passes the `decisions_n` it last saw); `decisions_n` (given then only) counts them all."""
        row = self.store.one("SELECT * FROM goal_runs WHERE id = ?", (run_id,)) if isinstance(run_id, int) else None
        if row is None:
            raise not_found("goal run", run_id)
        return self._run_view(row, with_decisions=True, decisions_since=decisions_since)

    def list_runs(self, robot=None, state=None, goal_id=None, parent=None, limit: int = 100, before: int | None = None) -> list:
        return self.runs_page(robot, state, goal_id, parent, limit, before)[0]

    def runs_page(self, robot=None, state=None, goal_id=None, parent=None, limit: int = 100, before: int | None = None) -> tuple:
        """(runs, more): newest first, only those with an id under `before`; `more` is whether older ones match too. Without a robot or
        a parent, the children of a group are not listed on their own: the group is."""
        where, args = [], []
        for col, val in (("robot", robot), ("state", state), ("goal_id", goal_id), ("parent_id", parent)):
            if val is not None:
                where.append(f"{col} = ?")
                args.append(val)
        if robot is None and parent is None:
            where.append("parent_id IS NULL")
        if before is not None:
            where.append("id < ?")
            args.append(before)
        sql = "SELECT * FROM goal_runs" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
        rows = self.store.all(sql, (*args, limit + 1))         # one more than asked: whether it exists is `more`
        return [self._run_view(r) for r in rows[:limit]], len(rows) > limit

    def cancel_run(self, run_id: int) -> dict:
        row = self.get_run(run_id)
        if row["state"] in goals.TERMINAL:
            raise conflict("run_ended", f"goal run {run_id} already ended {row['state']}")
        if row["share"]:
            for kid in row["children"]:
                if kid["state"] in goals.ACTIVE:
                    self._cancel_quietly(kid["id"])
            self._refresh_group(run_id)
            return self.get_run(run_id)
        rt = self.robot(row["robot"])
        t0 = time.monotonic()
        with rt.mutex:
            t1 = time.monotonic()
            if rt.active and rt.active.id == run_id and rt.navigator is not None:
                try:
                    rt.navigator.goal_cancel()
                except (OSError, GateError, ProtocolError) as exc:
                    raise ApiError(503, "cancel_not_sent", f"goal run {run_id} goes on: {exc}; STOP stops the robot",
                                   goal_run=run_id) from None
                self._cancel_requested[run_id] = self.wall()
                t2 = time.monotonic()
                self._sync(rt, rt.active)
                if time.monotonic() - t0 > SLOW_CANCEL_S:     # a cancel took over 30 s once on the simulator (2026-12-07) and never again: where the time went
                    print(f"mission-control: goal run {run_id}: a slow cancel: {t1 - t0:.2f} s for the robot's lock, {t2 - t1:.2f} s for the "
                          f"navigator's cancel, {time.monotonic() - t2:.2f} s after", file=sys.stderr, flush=True)
        return self.get_run(run_id)

    def plan(self, text, robot: str | None = None, site: str | None = None) -> dict:
        """Words in, goals out (§3.4.5): proposals read back for the operator to confirm. Nothing runs, and no robot is touched."""
        rt = self.robot(robot) if robot else None
        site = site or (self.sites.robot_site(rt.cfg.id) if rt else None)
        if site is None and len(self.sites.list()) == 1:
            site = self.sites.list()[0]["id"]
        areas = self.sites.areas(site) if site else []
        objects = self.sites.objects(site) if site else []
        kinds = {k for r in ([rt] if rt else self.robots.values()) for rec in r.cfg.capabilities.get("recognisers", []) for k in rec.get("kinds", [])}
        out = planning.plan(text, planning.Context(areas, objects, kinds, site), self.planner)
        out["site"] = site
        return out

    def save_run(self, run_id: int, body) -> dict:
        """Put the goal of a run in the library (§3.4.2); the run keeps the link."""
        if not isinstance(body, dict) or "name" not in body:
            raise invalid("body is {name, folder?}")
        run = self.get_run(run_id)
        spec = {**run["goal"], "name": body["name"], "folder": body.get("folder", run["goal"]["folder"])}
        saved = self.create_goal(spec)
        self.store.execute("UPDATE goal_runs SET goal_id = ? WHERE id = ?", (saved["id"], run_id))
        return saved
