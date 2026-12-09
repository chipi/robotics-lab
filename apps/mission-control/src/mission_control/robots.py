"""Robots (RFC-0014 §3.3): robot files, one link per robot, the gate in front of it, the sessions of the
clients that hold it.

The robot file is JSON, one file per robot, `robots/<id>.json` (the format of RFC-0014 §3.3.1, decided in
docs/wip/ROBOT-FILE-FORMAT-PROPOSAL.md): a `factsheet` that is a subset of VDA 5050 3.0.0's with VDA's names (robotfile.py),
and our own snake_case blocks beside it:

    {"id": "fake-1", "label": "Fake robot", "kind": "fake",
     "adapter": {"type": "fake", "call_timeout_s": 2.0},
     "factsheet": {"typeSpecification": {...}, "physicalParameters": {"maximumSpeed": 0.5, ...}, "protocolFeatures": {...}},
     "control": {"deadman_s": 0.5, "lease_s": 20.0, "takeover": ["operator-laptop"]},
     "capabilities": {sensors, recognisers, localisation, map, navigator, guardrails, skills, description},
     "guardrails": [{"name": "max_speed", "mps": 0.4}],          # the robot's own, on every run (§3.4.8)
     "rates": {"state_hz": 2.0, "map_hz": 1.0, "max_state_hz": 10.0},
     "online_after_s": 2.0, "teams": ["pair"]}

A robot with a profile (RFC-0020, phase 5 step 1) has a robot file that points at it instead: its registered name and the
adapter; its kind, factsheet, control, capabilities, guardrails and rates are the profile's, from the version
this machine runs (runfile.registry: the installation's, else the robot's own file), and the file may not repeat them:

    {"id": "duck-sim", "label": "Simulated duck", "robot": "duck", "adapter": {"type": "duck-sim"}}

The environment (the profile's variant, sim or real) is not the file's: it is the installation's `robots.<robot>.variant`, else sim for
the duck-sim adapter and real for any other. A file that still names one is refused when it differs."""

import json
import re
import secrets
import sys
import threading
import time
import traceback
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable

from robotgate import Gate, GateError, JsonlLog, ProtocolError
from runfile import registry
from runfile.profile import FormatError, Profile, checksum, merge_variant, validate_profile
from runfile.profilestore import StoreError

from . import planning, robotfile
from .battery import BatteryRule
from .errors import ApiError, conflict, invalid

MOVED = {"lease_s": "control.lease_s", "takeover": "control.takeover"}   # fields of the first format, with where they went
MAX_SESSIONS = 128
SENSOR_FEEDS = {"range": "range_sensing"}      # the plugin interface a sensor's kind feeds, for the body's "used by"
FROM_PROFILE = ("kind", "factsheet", "control", "capabilities", "guardrails", "rates")   # a pointer file's blocks: the profile's


REAL_REVIEW = "docs/wip/REAL-DUCK-SAFETY-REVIEW.md"


class ConfigError(ValueError):
    pass


def read_profile(robot: str, variant: str) -> Profile:
    """The version of a robot's profile this machine runs now, in one environment; `meta` says which (checksum, version, path)."""
    try:
        path = registry.profile_file(robot)
        stored = json.loads(path.read_text())
        raw = validate_profile(stored)
    except (LookupError, registry.ProfileSourceError, StoreError, FormatError, OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"robot {robot!r}: {exc}") from None
    if variant not in raw.get("variants", {}):
        raise ConfigError(f"robot {robot!r}: its profile has no variant {variant!r} (it has {sorted(raw.get('variants', {}))})")
    profile = Profile(merge_variant(raw, variant), variant)
    profile.meta = {"checksum": checksum(stored), "version": int(path.stem) if path.stem.isdigit() else None, "path": str(path)}
    return profile


def profile_of(raw: dict, variant: str, meta: dict) -> Profile:
    """A profile not yet stored (one about to be saved), in one environment, as read_profile gives a stored one."""
    if variant not in raw.get("variants", {}):
        raise ConfigError(f"the profile has no variant {variant!r} (it has {sorted(raw.get('variants', {}))})")
    profile = Profile(merge_variant(raw, variant), variant)
    profile.meta = meta
    return profile


class RobotConfig:
    def __init__(self, raw: dict, profile: Profile | None = None):
        """`profile`: for a pointer file, this profile instead of the version this machine runs (a check before a save)."""
        if not isinstance(raw, dict):
            raise ConfigError("a robot file is a JSON object")
        self.file = raw                     # the robot file as written: reload() builds the robot from it again
        extra = set(raw) - {"id", "label", "kind", "adapter", "factsheet", "control", "capabilities", "guardrails", "rates",
                            "online_after_s", "teams", "robot", "variant"}
        if extra:
            hint = "".join(f"; {k} moved to {MOVED[k]}" for k in sorted(extra) if k in MOVED)
            raise ConfigError(f"unknown fields {sorted(extra)}{hint}")
        self.robot, self.variant, self.profile = raw.get("robot"), "real", None
        if "variant" in raw and self.robot is None:
            raise ConfigError(f"{raw.get('id')}: variant is the environment of the robot's profile: it needs robot")
        if self.robot is not None:
            named = raw.get("variant")
            if not isinstance(self.robot, str) or not (named is None or isinstance(named, str)):
                raise ConfigError(f"{raw.get('id')}: robot is a registered robot's name and variant an environment, both strings")
            # one source: the installation's, else the adapter's default (the duck-sim adapter runs on a host with a truth). Mission
            # Control does not read the host file, so it cannot ask the host as the runner does
            adapter = raw.get("adapter")
            self.variant = registry.variant(self.robot, "sim" if isinstance(adapter, dict) and adapter.get("type") == "duck-sim" else "real")
            if named is not None and named != self.variant:
                raise ConfigError(f"{raw.get('id')}: the robot file names variant {named!r}, but this machine runs robot {self.robot!r} "
                                  f"in {self.variant!r} (the installation's robots.{self.robot}.variant, else the adapter's default): "
                                  f"name it there, and remove it from the robot file")
            repeated = [k for k in FROM_PROFILE if k in raw]
            if repeated:
                raise ConfigError(f"{raw.get('id')}: {', '.join(repeated)} come from the profile of robot {self.robot!r}: "
                                  f"remove them from the robot file (one copy of the robot)")
            self.profile = profile if profile is not None else read_profile(self.robot, self.variant)
            d = self.profile.data
            raw = {**raw, "kind": d["kind"], "label": raw.get("label", d.get("label")),
                   **{k: d[k] for k in FROM_PROFILE[1:] if d.get(k) is not None}}
            # the sensors a profile declares (its `sensors` block, E4) are the robot's `capabilities.sensors` as clients read them: a list
            # with the id inside. The duck's two named blocks carry no `kind`: they are the navigator's numbers, not declarations
            declared = [{"id": i, **e} for i, e in (d.get("sensors") or {}).items() if isinstance(e, dict) and "kind" in e]
            if declared:
                raw["capabilities"] = {**(raw.get("capabilities") or {}), "sensors": declared}
        self.id = raw.get("id")
        if not isinstance(self.id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", self.id):
            raise ConfigError(f"id must be lower case letters, digits and dashes, got {self.id!r}")
        self.label = raw.get("label", self.id)
        self.kind = raw.get("kind")
        if not isinstance(self.label, str) or not isinstance(self.kind, str) or not self.kind:
            raise ConfigError(f"{self.id}: label and kind are strings")
        self.adapter = raw.get("adapter")
        if not isinstance(self.adapter, dict) or not isinstance(self.adapter.get("type"), str):
            raise ConfigError(f"{self.id}: adapter needs a type")
        caps = raw.get("capabilities", {})
        if isinstance(caps, dict) and "drive" in caps:
            raise ConfigError(f"{self.id}: capabilities.drive moved: max_vx and max_vyaw are factsheet.physicalParameters.maximumSpeed "
                              "and maximumAngularSpeed, deadman_s is control.deadman_s")
        self.capabilities = caps
        try:
            self.factsheet = robotfile.parse_factsheet(raw.get("factsheet"))
            control = robotfile.parse_control(raw.get("control"))
        except robotfile.FormatError as exc:
            raise ConfigError(f"{self.id}: {exc}") from None
        self.control = control
        try:
            self.guardrails = planning.normalise_list(raw.get("guardrails"))
        except ApiError as exc:
            raise ConfigError(f"{self.id}: {exc}") from None
        try:                                # the profile's own rules (runfile.profile): one set for the robot file and the profile
            robotfile.check_max_speed(self.guardrails, self.factsheet)
            robotfile.check_capabilities(caps, self.guardrails)
            rates = robotfile.check_rates(raw.get("rates"))
        except robotfile.FormatError as exc:
            raise ConfigError(f"{self.id}: {exc}") from None
        self.rates = rates
        self.lease_s = control["lease_s"]
        self.takeover = control["takeover"]
        self.online_after_s = float(raw.get("online_after_s", max(2.0, 3.0 / rates["state_hz"])))
        self.teams = list(raw.get("teams", []))
        if not all(isinstance(t, str) and t for t in self.teams):
            raise ConfigError(f"{self.id}: teams is a list of team names")
        self.call_timeout_s = self.adapter.get("call_timeout_s")
        allow = self.adapter.get("allow_real_runs", False)
        if not isinstance(allow, bool):
            raise ConfigError(f"{self.id}: adapter.allow_real_runs is true or false, got {allow!r}")
        self.allow_real_runs = allow

    @property
    def body(self) -> dict | None:
        """What the Body tab names a robot's parts from, out of its profile (None for a file that holds the robot itself): the drive (tracks or wheels,
        `body.drive`), the joints the robot measures (`joints.names`: its motors), the footprint with its own note, and the plugin that reads each sensor
        (the interface its kind feeds, `range` the range_sensing one; a sensor no plugin reads has no entry)."""
        if self.profile is None:
            return None
        d = self.profile.data
        plugins = d.get("plugins") or {}
        used = {s["id"]: [plugins[SENSOR_FEEDS[s["kind"]]]] for s in (self.capabilities or {}).get("sensors", []) if SENSOR_FEEDS.get(s.get("kind")) in plugins}
        fp = d.get("footprint") or {}
        return {"drive": (d.get("body") or {}).get("drive"), "joints": list((d.get("joints") or {}).get("names") or []),
                "footprint": {k: fp[k] for k in ("shape", "radius_m", "height_m", "measured") if k in fp}, "used_by": used}

    @property
    def runs_real(self) -> bool:
        """Does a goal run, a hand drive or a calibration on this robot move the real one? The profile's variant says so; a robot with no registered
        profile has only a default variant, not a fact about an environment: there the adapter decides, and only the fake is not real
        (a file that holds the robot itself, as the NXT's does, is a real robot; operator, 2026-11-26)."""
        if self.robot is not None:
            return self.variant == "real"
        return self.adapter["type"] != "fake"

    def real_run_refusal(self) -> str | None:
        """Why a run that moves the real robot is refused (None: it is not one, or the robot file allows it). The default is no: a
        run on the real robot happens because a person read the safety review and wrote the key, never because nobody said no."""
        if not self.runs_real or self.allow_real_runs:
            return None
        return (f"{self.id} runs the real robot and its robot file does not allow real runs: set \"allow_real_runs\": true in the file's "
                f"adapter block only after the first-run safety review ({REAL_REVIEW}); a calibration walk and a hand drive are real "
                f"runs too (a calibration walks with no wall or cliff check); STOP is never refused")

    def reload(self) -> None:
        """A pointer file's robot read again from the version this machine runs now (after Mission Control saved or chose one):
        the kind, factsheet, control, capabilities, guardrails and rates. A file that holds the robot itself does not change."""
        if self.robot is not None:
            self.__dict__.update(RobotConfig(self.file).__dict__)


def load_robot_files(directory) -> list:
    """Every robots/*.json of a directory, in file order; a bad file is an error naming it."""
    out, seen = [], set()
    for path in sorted(Path(directory).glob("*.json")):
        if path.name == "planner.json":      # the planner's settings (planner.py) sit beside the robot files, not in them
            continue
        try:
            cfg = RobotConfig(json.loads(path.read_text()))
        except (ConfigError, json.JSONDecodeError) as exc:
            raise ConfigError(f"{path.name}: {exc}") from None
        if cfg.id in seen:
            raise ConfigError(f"{path.name}: the robot id {cfg.id} is used twice")
        seen.add(cfg.id)
        out.append(cfg)
    return out


class Link:
    """One robot's connection (§3.3.1): every call counts as an answer or an error, so `online` is a
    measured fact (the last answer within a bound), never a flag. With a timeout, a call that does not
    answer is abandoned on its own thread and raises, so a hung robot holds up nobody else; a late
    answer may still arrive and the robot's deadman covers it."""

    def __init__(self, call, clock=time.monotonic, timeout_s: float | None = None):
        self._call = call
        self._clock = clock
        self.timeout_s = timeout_s
        self.ok_at = None
        self.errors = 0
        self.last_error = None

    def __call__(self, method: str, params: dict | None = None):
        return self.via(self._call, method, params)

    def via(self, call, method: str, params: dict | None = None):
        """The same, through another callable: a gate in another process has one connection per client, and each
        goes through the one Link, so what the robot answered is one fact."""
        try:
            result = self._run(call, method, params or {})
        except GateError:
            self.ok_at = self._clock()          # the gate answered: it refused, the link is up
            raise
        except Exception as exc:
            self.errors += 1
            self.last_error = f"{type(exc).__name__}: {exc}"
            raise
        self.ok_at = self._clock()
        return result

    def _run(self, call, method: str, params: dict):
        if self.timeout_s is None:
            return call(method, params)
        box: dict = {}

        def work():
            try:
                box["result"] = call(method, params)
            except BaseException as exc:
                box["error"] = exc

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        worker.join(self.timeout_s)
        if worker.is_alive():
            raise TimeoutError(f"no answer to {method} in {self.timeout_s:g} s")
        if "error" in box:
            raise box["error"]
        return box["result"]

    def online(self, within_s: float) -> bool:
        return self.ok_at is not None and self._clock() - self.ok_at <= within_s


def gate_error(exc: GateError) -> ApiError:
    status = {"not_allowed": 403, "unknown_method": 400}.get(exc.code, 409)
    return ApiError(status, exc.code, str(exc), **exc.data)


class Session:
    """A client's hold on a robot over HTTP. HTTP has no connection to tie a lease to, so the lease is tied
    to a session id that `acquire` returns and the holder sends with every motion command; a lease
    that ends (expiry, STOP, takeover) ends the session, and a client that comes back late must
    acquire again (RFC-0017 §3.3, as nxt-web's lock does)."""

    def __init__(self, cid: int, client: str):
        self.cid, self.client, self.ended = cid, client, None


@runtime_checkable
class RobotAdapter(Protocol):
    """What RobotRuntime, the API and the core call on any robot's adapter (RFC-0014 §3.3.1). `call` is the robot's own interface
    when it has one (the fake's); an adapter whose robot sits behind a gate of its own (duck, NXT) raises NotImplementedError there and
    answers through `make_gate`. `map`, `sighting` and `make_navigator` raise ApiError (404, 404, 501) for a robot without one; they
    are called only for the capability the robot file declares, or on a request, so the refusal is the answer.

    Beside these, an adapter may give `make_gate(link)` (see GatedAdapter), `make_watcher()` (its own alarms: the NXT's) and
    `watch_url(run_key)` (the Observatory's page for a goal run): the runtime and the core look for each with hasattr/getattr.
    RFC-0032 adds two the same way, both read-only and optional: `facts() -> dict` (what the robot is and runs: `identity`, `software`,
    `interface`, `update`, `behaviours`, `absent`, `raw`; a part the robot does not give is left out, never made up) and `actions() -> list`
    (what the robot reports it can be asked to do, one dict per action, `actionType` first). `action_kinds` (a dict) says the `kind` of an
    action only the robot file lists, and `own_sources` the names the robot shows for our own connection."""

    call: Callable[..., Any]

    def make_navigator(self, gate: Any, clock: Callable[[], float] = ...) -> Any: ...

    def map(self) -> dict: ...

    def map_version(self) -> int: ...

    def sighting(self) -> dict: ...


@runtime_checkable
class GatedAdapter(RobotAdapter, Protocol):
    """An adapter whose robot sits behind a gate that is not robotgate.Gate in this process: the duck's remote gate and the NXT's.
    The runtime uses the gate it makes in place of its own, with its lease, takeover list and log."""

    def make_gate(self, link: Any) -> Any: ...


def normalise_action(entry: dict, source: str) -> dict:
    """One action in the shape of RFC-0032 section 3.3: VDA's `actionType`, `blockingTypes` (and `actionScopes`, `pauseAllowed`, `cancelAllowed`),
    ours `kind`, `irreversible`, `duration_s`, `params`, `backed_by`, and where it was named (`source`: robot or file). A field nobody gave is
    None, so the shape is the same for every robot."""
    return {"actionType": entry["actionType"], "kind": entry.get("kind"), "blockingTypes": entry.get("blockingTypes"),
            "actionScopes": entry.get("actionScopes"), "pauseAllowed": entry.get("pauseAllowed"), "cancelAllowed": entry.get("cancelAllowed"),
            "irreversible": bool(entry.get("irreversible", False)), "duration_s": entry.get("duration_s"),
            "params": entry.get("params") or {}, "backed_by": entry.get("backed_by"), "source": source,
            **({"raw": entry["raw"]} if "raw" in entry else {})}


def filed_actions(cfg, kinds: dict) -> list:
    """What the robot file names: the factsheet's `protocolFeatures.mobileRobotActions` and `capabilities.skills` (a name, or a dict with
    `actionType` or `name`). `kinds` is the adapter's word for the kind of a name only the file lists: the factsheet has no field for it."""
    out: dict = {}
    for a in (cfg.factsheet.get("protocolFeatures") or {}).get("mobileRobotActions") or []:
        out[a["actionType"]] = dict(a)
    for sk in cfg.capabilities.get("skills") or []:
        entry = {"actionType": sk} if isinstance(sk, str) else {**sk, "actionType": sk.get("actionType") or sk.get("name")}
        if entry["actionType"]:
            out.setdefault(entry["actionType"], {}).update(entry)
    for name, entry in out.items():
        entry.setdefault("kind", kinds.get(name))
    return list(out.values())


def merge_actions(reported: list, filed: list) -> list:
    """The catalogue: the robot's report merged with the robot file, by name. What the robot reports wins (measured, not declared, RFC-0032
    section 2.5); the file fills what the robot cannot tell (`irreversible`, VDA's fields). An action both name is `robot`'s."""
    out: dict = {}
    for a in filed:
        out[a["actionType"]] = normalise_action(a, "file")
    for a in reported:
        have = out.get(a["actionType"], {})
        given = {k: v for k, v in a.items() if v is not None and v != {}}
        out[a["actionType"]] = normalise_action({**{k: v for k, v in have.items() if v is not None}, **given,
                                                 "irreversible": bool(have.get("irreversible") or a.get("irreversible"))}, "robot")
    return list(out.values())


def control_source(state, own: set) -> dict | None:
    """Who moved the robot last and whether its own autonomy is on, from one state (RFC-0032 section 3.2): `move.source` and `autonomous`, as
    the gate reads them (libs/gate, Gate.observe_state). `ours` is whether the source is a name of ours (the gate's, the lease holder's), None
    when the robot names none. None for a robot that reports neither. Display only: the stop is the gate's."""
    if not isinstance(state, dict):
        return None
    move = state.get("move") if isinstance(state.get("move"), dict) else {}
    source = move.get("source") if isinstance(move.get("source"), str) else None
    autonomous = state.get("autonomous") if isinstance(state.get("autonomous"), bool) else None
    if source is None and autonomous is None:
        return None
    return {"source": source, "ours": None if source is None else source in own, "autonomous": autonomous}


class RobotRuntime:
    OWN_SOURCE = "mission-control"

    def __init__(self, cfg: RobotConfig, adapter: RobotAdapter, *, clock, wall, bus, log_dir=None):
        self.cfg, self.adapter, self.clock, self.bus, self.wall = cfg, adapter, clock, bus, wall
        self.link = Link(adapter.call, clock, cfg.call_timeout_s)
        sink = JsonlLog(Path(log_dir) / f"gate-{cfg.id}.jsonl", wall) if log_dir else None
        self._sink = sink
        if hasattr(adapter, "make_gate"):
            # a gate in its own process (duck-gate, RFC-0017 §3.2): its lease, takeover list and log are its own
            self.gate = adapter.make_gate(self.link)
        else:
            self.gate = Gate(self.link, clock=clock, wall=wall, lease_s=cfg.lease_s, takeover_names=cfg.takeover, log=self._log,
                             own_sources=(self.OWN_SOURCE,), open_methods=cfg.control["open_methods"])
        self._holder = None
        self.watcher = adapter.make_watcher() if hasattr(adapter, "make_watcher") else None     # an adapter's own alarms (the NXT has no navigator to raise them)
        # one battery rule for every robot: the NXT's watcher already runs it inside its own update, the others get it from the runtime
        self.battery_rule = getattr(self.watcher, "battery_rule", None)
        self._runs_battery = self.battery_rule is None
        if self._runs_battery:
            self.battery_rule = BatteryRule(cfg.adapter["type"])
        self.navigator = adapter.make_navigator(self.gate, clock) if cfg.capabilities.get("navigator") else None
        self.mutex = threading.RLock()
        self.sessions: OrderedDict = OrderedDict()
        self._sessions_lock = threading.Lock()     # the table is touched from every HTTP thread
        self._conn = self.gate.open(self.OWN_SOURCE, self._notified)  # Mission Control's own connection: reads and polls
        self.status = None
        self.status_at = None
        self._next_poll = 0.0
        self._next_map = 0.0
        self._map_version = None
        self._was_online = None
        self.said: dict = {}          # where -> the exception type already said, until that read works again
        self.active = None  # the goal run on this robot now (a core.ActiveRun)
        self._facts_lock = threading.Lock()
        self.facts_read: dict | None = None     # the latest facts the robot gave, with `read_at` (wall clock); kept when a later read fails
        self.facts_error: str | None = None     # why the latest read failed, None when it worked
        self._actions_read: tuple | None = None     # (read_at, the robot's own report) of the latest `actions()`
        self.someone_else: dict | None = None   # the gate's latest someone_else_drives notice, with `at`
        self.calibration, self.calibration_n = None, 0      # the latest calibration run (calibration.py) and how many there have been

    def _notified(self, method: str, params: dict) -> None:
        """The gate says something else drives (RFC-0017 §3.8): an alarm on the bus, as the robot's own alarms are, so the page lists it."""
        if method == "someone_else_drives":
            signal = params.get("signal")
            self.someone_else = {**params, "at": self.wall()}
            self.bus.emit("anomaly", robot=self.cfg.id, goal_run=None, watch=None, anomaly={
                "anomaly": "someone_else_drives", "severity": "critical", "source": "gate", "t": self.wall(),
                "summary": f"something other than the lease holder drives the robot ({signal}); the robot was stopped and the lease ended",
                "values": {k: v for k, v in params.items()}})

    def _log(self, entry: dict) -> None:
        if self._sink:
            self._sink(entry)
        self.bus.emit("lock", robot=self.cfg.id, **entry)

    # --- measured facts ----------------------------------------------------------------------------

    def online(self) -> bool:
        return self.link.online(self.cfg.online_after_s)

    def unexpected(self, where: str, exc: Exception) -> None:
        """A failed read stays "offline" whatever raised it, but only link trouble (an OSError, the gate's or the protocol's
        error) is just that: any other type is an adapter bug, so it is said, once per type until `where` works again, on stderr
        with its traceback and as an `error` event."""
        if isinstance(exc, (OSError, GateError, ProtocolError)) or self.said.get(where) == type(exc).__name__:
            return
        self.said[where] = type(exc).__name__
        print(f"mission-control: robot {self.cfg.id}: {where}: unexpected {type(exc).__name__} (shown offline, not link loss):", file=sys.stderr)
        traceback.print_exception(exc, file=sys.stderr)
        self.bus.emit("error", robot=self.cfg.id, message=f"{where}: {type(exc).__name__}: {exc}")

    def poll(self, force: bool = False) -> None:
        """Read the robot's state at its rate (§3.2.2) and note whether it answered."""
        now = self.clock()
        answered = None
        if force or now >= self._next_poll:
            self._next_poll = now + 1.0 / self.cfg.rates["state_hz"]
            try:
                self.status = answered = self.gate.handle(self._conn, "robot.state")
                self.status_at = now
                self.bus.emit("state", robot=self.cfg.id, driven_by=self.driven_by(self._holder), **self.status)
                if not getattr(self.gate, "remote", False):     # a remote gate (duck-gate) watches its own stream
                    self.gate.observe_state(self.status)
                self.said.pop("state", None)
            except Exception as exc:
                self.unexpected("state", exc)
        if self.cfg.capabilities.get("map") and now >= self._next_map:
            # paced whether or not it changed: a robot's map can be a call through its navigator API, beside its goals
            self._next_map = now + 1.0 / self.cfg.rates["map_hz"]
            try:
                version = self.adapter.map_version()
                if version != self._map_version:
                    self._map_version = version
                    self.bus.emit("map", robot=self.cfg.id, map=self.adapter.map())
                self.said.pop("map", None)
            except Exception as exc:
                self.unexpected("map", exc)
        if getattr(self.gate, "remote", False):
            try:
                holder = self.gate.who().get("holder")
                if holder != self._holder:
                    self._holder = holder
                    self.bus.emit("lock", robot=self.cfg.id, event="holder", holder=holder)
                self.said.pop("holder", None)
            except Exception as exc:
                self.unexpected("holder", exc)
        online = self.online()
        if online != self._was_online:
            self._was_online = online
            if online and self.has_facts:
                self.read_facts(quiet=True)
            self.bus.emit("robot-online" if online else "robot-offline", robot=self.cfg.id,
                          error=None if online else self.link.last_error)
        if self.watcher is not None and (answered is not None or not online):
            for anomaly in self.watcher.update(answered, online, self.wall()):
                self.bus.emit("anomaly", robot=self.cfg.id, goal_run=None, watch=None, anomaly=anomaly)
        if self._runs_battery and answered is not None:
            for anomaly in self.battery_rule.update(answered, self.wall()):
                self.bus.emit("anomaly", robot=self.cfg.id, goal_run=None, watch=None, anomaly=anomaly)

    # --- what the robot is and runs, what it can be asked to do, who drives it (RFC-0032, read only) ---------------------------

    @property
    def has_facts(self) -> bool:
        return hasattr(self.adapter, "facts")

    @property
    def has_actions(self) -> bool:
        return hasattr(self.adapter, "actions") or bool(self._filed())

    def read_facts(self, quiet: bool = False) -> dict | None:
        """Ask the robot what it is and runs (the adapter's `facts()`) and keep it with `read_at`. A failed read keeps the older facts, is said
        as `unexpected()` says a failed read, and raises 503 unless `quiet` (the poll and a run's start: a read that fails stops neither)."""
        if not self.has_facts:
            raise ApiError(404, "no_facts", f"{self.cfg.id} gives no facts: its adapter reads none")
        with self._facts_lock:
            try:
                facts = {"read_at": self.wall(), **self.adapter.facts()}
            except Exception as exc:
                self.facts_error = f"{type(exc).__name__}: {exc}"
                self.unexpected("facts", exc)
                if quiet:
                    return self.facts_read
                raise ApiError(503, "facts_unavailable", f"{self.cfg.id}: the facts could not be read ({self.facts_error})",
                               robot=self.cfg.id, read_at=(self.facts_read or {}).get("read_at")) from None
            self.facts_read, self.facts_error = facts, None
            self.said.pop("facts", None)
            return facts

    def facts(self, refresh: bool = False) -> dict:
        """The facts as last read; read now when none is held or `refresh`."""
        if not self.has_facts:
            raise ApiError(404, "no_facts", f"{self.cfg.id} gives no facts: its adapter reads none")
        return self.read_facts() if refresh or self.facts_read is None else self.facts_read

    def _filed(self) -> list:
        return filed_actions(self.cfg, getattr(self.adapter, "action_kinds", {}))

    def actions(self, refresh: bool = False) -> dict:
        """The catalogue (RFC-0032 section 3.3): what the robot reports merged with the robot file. A robot whose adapter reports none and whose
        file names none has no catalogue: 404. A report that fails leaves the file's part and says why in `error`."""
        if not self.has_actions:
            raise ApiError(404, "no_actions", f"{self.cfg.id} has no actions: its adapter reports none and its robot file names none")
        error = None
        if hasattr(self.adapter, "actions") and (refresh or self._actions_read is None):
            try:
                self._actions_read = (self.wall(), list(self.adapter.actions()))
                self.said.pop("actions", None)
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                self.unexpected("actions", exc)
        at, reported = self._actions_read or (None, [])
        return {"robot": self.cfg.id, "read_at": at, "error": error, "actions": merge_actions(reported, self._filed())}

    def driven_by(self, holder=False) -> dict | None:
        """Who drives the robot: the latest state's `move.source` and `autonomous` (control_source) and the gate's latest `someone_else_drives`
        notice. `holder` is the lease holder's name when the caller has it (else asked of the gate); the holder's own name is ours. Display
        only: stopping is the gate's."""
        if holder is False:
            holder = self._holder if getattr(self.gate, "remote", False) else self.gate.who().get("holder")
        own = {self.OWN_SOURCE, *getattr(self.gate, "own_sources", ()), *getattr(self.adapter, "own_sources", ())}
        if holder:
            own.add(holder)
        seen = control_source(self.status, own)
        if seen is None and self.someone_else is None:
            return None
        return {**(seen or {"source": None, "ours": None, "autonomous": None}), "notice": self.someone_else}

    # --- the lock: sessions over the gate ---------------------------------------------------------

    def _prune(self) -> list:
        """Drop the oldest ended sessions while over the limit. The caller holds the lock and closes the returned sessions' connections."""
        dropped = []
        while len(self.sessions) > MAX_SESSIONS:
            for token, s in self.sessions.items():
                if s.ended is not None:
                    self.sessions.pop(token)
                    dropped.append(s)
                    break
            else:
                break
        return dropped

    def acquire(self, client: str, takeover: bool = False) -> dict:
        if not isinstance(client, str) or not client.strip():
            raise invalid("client names who is asking: a non-empty string")
        client = client.strip()
        session = Session(0, client)

        def notify(method, params):
            if method == "lease_lost":
                session.ended = params.get("reason")

        cid = self.gate.open(client, notify)
        session.cid = cid
        try:
            reply = self.gate.handle(cid, "gate.takeover" if takeover else "gate.acquire")
        except GateError as exc:
            self.gate.close(cid)
            raise gate_error(exc) from None
        token = secrets.token_hex(8)
        with self._sessions_lock:
            self.sessions[token] = session
            dropped = self._prune()
        for s in dropped:
            self.gate.close(s.cid)
        return {"session": token, **reply}

    def _session(self, token) -> Session:
        with self._sessions_lock:
            s = self.sessions.get(token) if isinstance(token, str) else None
        if s is None:
            raise conflict("no_lease", "unknown session: acquire the lock first (POST /lock)")
        return s

    def renew(self, token) -> dict:
        s = self._session(token)
        try:
            return self.gate.handle(s.cid, "gate.keepalive")
        except GateError as exc:
            raise gate_error(exc) from None

    def release(self, token) -> None:
        s = self._session(token)
        try:
            self.gate.handle(s.cid, "gate.release")
        except GateError as exc:
            raise gate_error(exc) from None
        finally:
            with self._sessions_lock:
                self.sessions.pop(token, None)
            self.gate.close(s.cid)

    def drive(self, token, vx: float, vyaw: float) -> dict:
        refusal = self.cfg.real_run_refusal()        # a hand drive moves the real robot as a goal does; STOP (below) is never held to the key
        if refusal:
            raise conflict("real_runs_not_allowed", refusal)
        floor = self.cfg.profile.get("locomotion.stand_turn.min_rad_s") if self.cfg.profile is not None else None
        if floor and vx == 0 and 0 < abs(vyaw) < floor:        # the walking network starts no turn on the spot from a stand below this rate (profile)
            raise invalid(f"a turn on the spot below {floor:g} rad/s does not start from a stand: ask {floor:g} rad/s or more, or walk while turning",
                          "stand_turn_below_floor", min_rad_s=floor)
        s = self._session(token)
        try:
            return self.gate.handle(s.cid, "robot.move", {"vx": vx, "vy": 0.0, "vyaw": vyaw})
        except GateError as exc:
            raise gate_error(exc) from None

    def stop(self, client: str) -> dict:
        """STOP: through the gate on a connection of its own, from anyone, with no lease (RFC-0017 §3.4).
        `confirmed` is the gate's own word that the robot answered robot.stop, never inferred from the call to the gate
        returning (a gate whose robot did not answer still returns); a reply without it is not confirmed. An offline
        robot's STOP is accepted and cannot be confirmed (§3.8)."""
        confirmed = False
        try:
            cid = self.gate.open(client)
            try:
                reply = self.gate.handle(cid, "robot.stop")
                confirmed = isinstance(reply, dict) and reply.get("confirmed") is True
            finally:
                self.gate.close(cid)
        except Exception as exc:    # a gate that does not answer, speaks another protocol, refuses (GateError) or breaks: accepted, not confirmed; STOP is never raised to the caller
            self.link.last_error = f"{type(exc).__name__}: {exc}"
        self.bus.emit("stop", robot=self.cfg.id, client=client, confirmed=confirmed)
        return {"robot": self.cfg.id, "confirmed": confirmed, "online": self.online()}


def make_adapter(cfg: RobotConfig, clock) -> RobotAdapter:
    """The adapter for a robot file's adapter type. Built: fake; duck-sim (the simulated duck behind lab-gate and lab-nav-server,
    RFC-0014 step 2); nxt-web (the NXT behind nxt-web's gate socket, JSON-RPC in the gate protocol; RFC-0033 gap 4); ev3 (the EV3 behind
    its own gate on the brick, the same protocol; RFC-0036 section 2.2)."""
    if cfg.adapter["type"] == "fake":
        from .fake import FakeAdapter
        return FakeAdapter(cfg, clock)
    if cfg.adapter["type"] == "duck-sim":
        from .duck import DuckAdapter
        return DuckAdapter(cfg, clock)
    if cfg.adapter["type"] == "duck-real":
        from .duck_real import RealDuckAdapter
        return RealDuckAdapter(cfg, clock)
    if cfg.adapter["type"] == "nxt-web":
        from .nxt import NxtAdapter
        return NxtAdapter(cfg, clock)
    if cfg.adapter["type"] == "ev3":
        from .ev3 import Ev3Adapter
        return Ev3Adapter(cfg, clock)
    raise ConfigError(f"{cfg.id}: no adapter for the type {cfg.adapter['type']!r} (built: fake, duck-sim, duck-real, nxt-web, ev3)")
