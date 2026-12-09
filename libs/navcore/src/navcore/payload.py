"""A robot's navigator as a payload (RFC-0021 §3; robot-neutral since RFC-0038 step 6c): its own process, given only the robot's
connections, a socket to answer the runner on, and a folder for its own run. It names no host path, no port and never reads the
simulator's truth; the runner, which has the truth, evaluates it and writes the official run (runfile.truthcopy). What is a robot's own
comes through the hooks of its subclass: the run log and the navigator (`new_runlog`, `new_navigator`) and the payload's name. The
duck's is duck_lab.payload, which is also its command: `duck-payload --robot R.sock --depth T.sock --map M.sock [--camera C.sock]
--listen P.sock --out DIR --data DATA --scene S --name N`.

It keeps the navigator contract (libs/runner/CONTRACT.md: newline JSON-RPC 2.0 on --listen), as a payload: hello, goal.start,
goal.status, goal.cancel, goal.break, and its own localise and stop. Its goal kinds: point {params {x, y} in its map,
conditions.done_when.within_s}; explore {budget.minutes, and with a camera params objects, find (a kind), site (an id in
--sites), object_costs, relocalise}, whose `result` is the explorer's. One goal at a time; the navigator (its map and its
memory) is kept from one goal to the next. An explore with objects writes the semantic map and the inventory into --out,
records the inventory in its run, and saves a site back."""

import json
import socketserver
import threading
from pathlib import Path

from navcore import contract
from navcore.camera import CameraClient
from navcore.client import LeaseLost
from navcore.decision import decision
from navcore.explorer import ENDS, Explorer
from runfile import jsonrpc
from runfile.jsonrpc import UnknownMethod
from runfile.navcontract import ENDS as GOAL_ENDS
from worldmodel.objects import load_kinds
from worldmodel.site import Site

KINDS = ("point", "explore")


class Payload:
    name, version = "navcore-payload", "0.2.0"      # what `hello` says; a robot's subclass names itself
    kinds = KINDS

    def __init__(self, sockets: dict, out: Path, data: Path, scene: str, name: str, camera: Path | None = None, sites: Path | None = None,
                 faults: dict | None = None):
        """`faults`: the navigator's test switches, set before it localises (duck-explore's --no-fix-gate, --no-frames,
        --fix-fault, --frame-fault). `sites`: the folder of the sites' maps (none: an explore that names a site is refused)."""
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.sites = Path(sites) if sites is not None else None
        self.runlog = self.new_runlog(Path(data), scene, name)
        self.nav = self.new_navigator(sockets)
        f = faults or {}
        if f.get("no_fix_gate"):
            self.nav.loc.max_jump_m = None
        if f.get("fault"):
            self.nav.fix_fault = tuple(f["fault"])
            self.nav.fault_grid = bool(f.get("fault_grid"))
        self.nav.frames_on = not f.get("no_frames")
        self.camera = CameraClient(camera) if camera else None
        self.objects_on = False
        self.site = None
        self.state, self.reason, self.result, self.broken, self.cancelled = "idle", None, None, None, None
        self._lock = threading.Lock()
        self.stopped = threading.Event()
        self.nav.on_self_stop = self._noted

    def new_runlog(self, data: Path, scene: str, name: str):
        """The payload's own run (a RunWriter), kind "challenge", written under `data` and its files into `self.out`."""
        raise NotImplementedError("a robot's Payload gives its run log")

    def new_navigator(self, sockets: dict):
        """The navigator on the robot's sockets, with `self.out / "ticks.jsonl"` as its log and `self.runlog` as its run."""
        raise NotImplementedError("a robot's Payload gives its navigator")

    def call(self, method: str, p: dict):
        if method not in self.METHODS:
            raise UnknownMethod(method)
        return getattr(self, self.METHODS[method])(p)

    def _hello(self, _p: dict) -> dict:
        return contract.hello(self.name, self.version, self.kinds, self.camera is not None, contract.senses(self.nav.range), scale=self.nav.scale)

    def _localise(self, _p: dict) -> dict:
        nav = self.nav
        if nav.loc.pose() is None and not nav.fix():
            nav.survey()
        pose = nav.loc.pose()
        if pose is None:
            raise ValueError("no pose on the map after the survey")
        return {"pose": list(pose)}

    def _start(self, spec: dict) -> dict:
        kind, params = spec.get("kind"), spec.get("params") or {}
        with self._lock:
            if self.state == "running":
                return {"error": {"code": "busy", "message": "a goal is running"}}
            if kind not in self.kinds:
                return {"error": {"code": "unknown_kind", "message": f"kind {kind!r}: this payload takes {list(self.kinds)}"}}
            if kind == "explore" and (params.get("objects") or params.get("find")) and self.camera is None:
                return {"error": {"code": "no_camera", "message": "objects need a camera: this payload was started without --camera"}}
            if params.get("find") and params["find"] not in load_kinds():
                return {"error": {"code": "bad_goal", "message": f"no kind {params['find']!r}"}}
            self.nav.clear_stop()
            self.state, self.reason, self.result, self.broken, self.cancelled = "running", None, None, None, None
        for name in spec.get("not_enforced") or []:
            self.nav.anomaly("guardrail_unenforced", f"the runner cannot check {name}: it has no truth", values={"guardrail": str(name)})
        threading.Thread(target=self._work, args=(kind, spec), name=f"goal-{kind}", daemon=True).start()
        return {"run_key": self.runlog.key}

    def _status(self, _p: dict) -> dict:
        pose = self.nav.loc.pose()
        return {"state": self.state, "reason": self.reason, "result": self.result, "broken": self.broken,
                "pose": list(pose) if pose else None}

    def _cancel(self, p: dict) -> dict:
        if self.state == "running":
            self.cancelled = str(p.get("reason") or "cancelled by the runner")
            self.nav.stop_goal("cancelled", self.cancelled)
        return {"ok": True}

    def _break(self, p: dict) -> dict:
        """A guardrail its runner checks by the truth broke (a truth guard, an invariant): the goal stops, saying which."""
        with self._lock:
            if self.state != "running" or self.broken is not None:
                return {"ok": True}
            name, detail = str(p.get("name") or "guardrail"), str(p.get("detail") or "broken, says the runner")
            self.broken = {"name": name, "detail": detail}
        self.nav.record(event="guardrail", name=name, decision=decision("guardrail", f"guardrail broken: {detail}", guardrail=name))
        self.nav.anomaly("guardrail_broken", f"the runner's truth guard: {name}: {detail}", values={"guardrail": name, "detail": detail})
        self.nav.stop_goal("stopped_by_guardrail", f"guardrail {name}: {detail}")
        return {"ok": True}

    def _noted(self, name: str, detail: str) -> None:
        """The navigator stopped the goal on the robot's own health (motor_hot, battery_low, robot_unhealthy, stale_stream): `broken`
        names it, as for a guardrail broken from outside. Nothing is noted between goals."""
        with self._lock:
            if self.state == "running" and self.broken is None:
                self.broken = {"name": name, "detail": detail}

    def _stop(self, _p: dict) -> dict:
        self.close()
        return {"ok": True}

    METHODS = {"hello": "_hello", "goal.start": "_start", "goal.status": "_status", "goal.cancel": "_cancel",
               "goal.break": "_break", "localise": "_localise", "stop": "_stop"}

    def _work(self, kind: str, spec: dict) -> None:
        params = spec.get("params") or {}
        result = None
        try:
            if kind == "point":
                out = self.nav.go_to((float(params["x"]), float(params["y"])), contract.within_s(spec), contract.clearance_m(spec))
                (state, reason), result = contract.of_go_to(out), out
            else:
                if params.get("objects") or params.get("find"):
                    self._objects(params)
                ex = Explorer(self.nav, self.out)
                ex.find = params.get("find")
                try:
                    res = ex.run(contract.minutes(spec))
                finally:
                    kept = self._keep_objects()
                ended = [e for e in ex.events if e.get("event") in ENDS]
                reached = (res.get("found") or {}).get("status") == "reached"     # a find ends when it stands at the object
                result = {**res, "end": ended[-1]["event"] if ended else ("found" if reached else "time"),
                          "end_s": ended[-1]["t"] if ended else None,
                          "why": ended[-1].get("why") if ended else None, **kept}
                state, reason = "done", None
        except LeaseLost as exc:
            self.nav.lease_ended(exc)
            state, reason = contract.of_lease(exc)
        except Exception as e:      # noqa: BLE001 - a goal's failure is its outcome, said to the runner
            state, reason = "failed", f"{type(e).__name__}: {e}"
        state, reason = contract.settle(state, reason, self.broken, self.cancelled)
        with self._lock:
            self.result, self.reason = result, reason
            self.state = state if state in GOAL_ENDS else "failed"     # last: a poll that sees it ended sees the rest

    def _objects(self, p: dict) -> None:
        """The camera and the semantic map on (once: the navigator is kept between starts), from a site's map when one
        is named (its objects are known before they are seen again; the run starts at the dock, the site's frame)."""
        if self.objects_on:
            return
        if p.get("site"):
            if self.sites is None:
                raise ValueError(f"site {p['site']!r}: this payload was started without a sites folder")
            self.site = Site.load(self.sites, p["site"], load_kinds())
            s = self.site
            self.nav.record(event="site", id=s.sid, name=s.name, kind=s.kind, objects=len(s.semantic.objects),
                            areas=[a.to_json() for a in s.areas])
        s = self.site
        self.nav.enable_objects(self.camera, load_kinds(), costs=bool(p.get("object_costs")),
                                semantic=s.semantic if s else None, area_at=s.area_at if s and s.areas else None,
                                relocalise=p.get("relocalise", True))
        self.objects_on = True

    def _keep_objects(self) -> dict:
        """The semantic map and the inventory written (files and the run: the Observatory and Mission Control read runs),
        the site saved back; what the runner reports."""
        nav = self.nav
        if nav.semantic is None:
            return {}
        with nav._sem_lock:
            (self.out / "semantic_map.json").write_text(json.dumps(nav.semantic.to_json(), indent=1))
            inventory = nav.semantic.inventory(nav._map_raw)
        (self.out / "inventory.json").write_text(json.dumps(inventory, indent=1))
        nav.record(event="inventory", objects=inventory["objects"], rooms=inventory["rooms"],
                   decision=decision("inventory", f"{inventory['objects']} objects found", objects=inventory["objects"]))
        kept = {"inventory": {"objects": inventory["objects"],
                              "rooms": {room: [o["kind"] for o in objs] for room, objs in inventory["rooms"].items()}}}
        if self.site is not None:
            with nav._sem_lock:
                self.site.save()          # the run worked on the site's own map: its ids stay, the new objects join
            kept["site"] = {"id": self.site.sid, "objects": len(self.site.semantic.objects), "folder": str(self.site.folder)}
        return kept

    def close(self) -> None:
        if self.stopped.is_set():
            return
        self.stopped.set()
        try:
            self.nav.close()
        finally:
            if self.camera is not None:
                self.camera.close()
            self.runlog.finish()


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        for line in self.rfile:
            out = jsonrpc.answer(line, self.server.payload.call)
            self.wfile.write((json.dumps(out) + "\n").encode())
            self.wfile.flush()
            if self.server.payload.stopped.is_set():
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


def serve(payload: Payload, listen: Path, label: str = "payload") -> None:
    """Answer the runner on the unix socket `listen` until the payload is stopped. A robot's command parses its own arguments, builds its
    Payload and calls this."""
    listen.unlink(missing_ok=True)
    srv = Server(str(listen), Handler)
    srv.payload = payload
    print(f"{label}: listening on {listen}", flush=True)
    try:
        srv.serve_forever()
    finally:
        payload.close()
        listen.unlink(missing_ok=True)

