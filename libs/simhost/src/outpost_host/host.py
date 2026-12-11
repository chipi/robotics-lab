"""The host file (RFC-0021 §3): what one machine that runs Pollen's simulator provides, so nothing of this machine is a
default in the navigator. One JSON file per machine, written once (`simhost init`, or the setup script):

    {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a",
     "pollen": {"microduck": "/work/pollen/microduck", "microduck_rl": "/work/pollen/microduck_rl"},
     "state": "~/.cache/duck-sim", "truth_port": 7801, "cargo_bin": "~/.cargo/bin"}

`state` is duck-sim's own folder: the robot's sockets are `<robot>.sock`, `<robot>-tof.sock`, `<robot>-map.sock`,
the gate's `<robot>-gate.sock` and the camera's `<robot>-camera.sock` there, unless `sockets` names one (keys robot, depth,
map, gate, camera; the camera is served by the runner, RFC-0021 step 6). `truth_port` is the
body server's (the evaluator's only); null on a host with no truth (the real duck behind its forwarded sockets).

The host file above is the duck's (`pollen-duck-sim`). Its `kind` picks the reader (kinds.KINDS); the NXT's kind, `nxt-mujoco-sim`
(nxt-web --sim on MuJoCo, no Pollen keys; docs/wip/NXT-D0.md, RFC-0037, ADR-0039), is read into an NxtHost (its parse refuses a host when
MuJoCo does not import in nxt-web's venv):

    {"host": 1, "kind": "nxt-mujoco-sim", "robot": "nxt-1", "state": "~/.cache/nxt-sim",
     "nxt_web": {"url": "http://127.0.0.1:8000", "project": "/work/robotics-lab/apps/nxt-web"},
     "scene": "scenes/apartment/scene.json", "start": [0, 0, 0], "params": null}

`start` is x, y in metres and yaw in radians (the truth's unit); `project` is where `.venv/bin/nxt-web` is. `nxt_web.gate` is the
host:port of nxt-web's gate socket, where Mission Control reaches the robot (RFC-0033 gap 4); absent, the port beside `url`'s. The optional
`takeover_names` is a file of client names (one per line) that may take the control lock from its holder, passed to nxt-web as
`--takeover-names`; absent or null: nobody may.

An NXT host file with a `connector` block (RFC-0038 step 9b) also has the robot's `robot` and `depth` sockets, `<robot>.sock` and
`<robot>-tof.sock` in `state`: a reset starts lego-connect in front of nxt-web's gate after nxt-web has settled, and stops it with nxt-web.
The block names the effective wheel geometry of the simulated tachos (MuJoCo's own, measured from the model: about 0.16 m of track),
which the connector never guesses, and optionally `program` (default `libs/legoconnect/.venv/bin/lego-connect` beside the nxt-web
checkout), `profile` (default `robots/nxt-shooterbot/profile.json`) and `robot_file` (Mission Control's, whose adapter block's speeds win
over the profile's). Without the block the host has neither socket and no connector is started. The truth stays nxt-web's own port:
the connector never carries it (ADR-0022).

    "connector": {"sprocket_diameter_m": 0.0382, "track_width_m": 0.1599, "robot_file": "apps/mission-control/robots.nxt-registered/nxt-1.json"}

A fourth kind, `ev3-mujoco-sim` (LEGO-V1 step 2), is read into an Ev3Host: the EV3's gate program on a simulated brick
(apps/ev3-gate/ev3_sim.py), in nxt-web's venv:

    {"host": 1, "kind": "ev3-mujoco-sim", "robot": "ev3-mj-1", "state": "~/.cache/ev3-sim",
     "ev3_gate": {"gate": "127.0.0.1:8101", "truth_port": 8100, "project": "/work/robotics-lab/apps/nxt-web"},
     "scene": "scenes/apartment/scene.json", "start": [0, 2, 1.5708]}

`ev3_gate.gate` is where the gate listens and Mission Control reaches it; `truth_port` is the HTTP port of the simulator's truth
(`GET /api/sim/truth`, ADR-0040 decision 8: not on the gate), on the gate's host, default the gate's port less one (nxt-web's own pair is the
other way round, HTTP then gate); `project` is the nxt-web checkout whose venv runs it (MuJoCo, nxt_lab). The optional `program`
(apps/ev3-gate/ev3_sim.py) and `model` (robots/ev3-base/robot.xml) default to the checkout's neighbours.
An EV3 host file may carry the NXT's `connector` block too (RFC-0038 step 11): a reset then starts `lego-connect` in front of the gate, with the
robot and depth sockets, and the profile defaults to robots/ev3-base/profile.json; the block names the wheels' effective geometry
(the truth port's `/api/sim/geometry` measures it), which the connector never guesses.

Where it is read from: `--host` where a command takes one, else $ROBOTICS_LAB_HOST, else
~/.config/outpost/host.json. A missing or wrong file is an error that says which file and why; there is no
fallback to this workstation's paths."""

from __future__ import annotations

import json
import math
import os
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

VERSION = 1
ENV = "ROBOTICS_LAB_HOST"
DEFAULT = Path("~/.config/outpost/host.json")
SOCKETS = {"robot": "{robot}.sock", "depth": "{robot}-tof.sock", "map": "{robot}-map.sock", "gate": "{robot}-gate.sock",
           "camera": "{robot}-camera.sock"}
SOCKET_NAMES = tuple(SOCKETS)
KEYS = {"host", "kind", "robot", "pollen", "state", "truth_port", "cargo_bin", "sockets"}
NXT_KEYS = {"host", "kind", "robot", "state", "nxt_web", "scene", "start", "params", "takeover_names", "connector"}
CONNECTOR_KEYS = {"sprocket_diameter_m", "track_width_m", "program", "profile", "robot_file"}
CONNECTOR_SOCKETS = {"robot": "{robot}.sock", "depth": "{robot}-tof.sock"}      # the duck's names (SOCKETS), for the two the connector serves
EV3_KEYS = {"host", "kind", "robot", "state", "ev3_gate", "scene", "start", "connector"}
EV3_GATE_KEYS = {"gate", "project", "program", "model", "truth_port"}


class HostError(ValueError):
    """The host file is missing or does not describe a host."""


def _path(v) -> Path:
    return Path(os.path.expanduser(str(v)))


@dataclass(frozen=True)
class Host:
    source: Path
    kind: str
    robot: str
    microduck: Path
    microduck_rl: Path
    state: Path
    truth_port: int | None
    cargo_bin: Path
    sockets: dict = field(default_factory=dict)     # robot, depth, map, gate, camera -> Path

    @property
    def scenarios(self) -> Path:
        """Where challenge scenes are written for the simulator to load."""
        return self.state / "scenarios"

    @property
    def scene_dir(self) -> Path:
        """Pollen's robot folder: the scene files a challenge scene is built from."""
        return self.microduck_rl / "src" / "mjlab_microduck" / "robot" / "microduck"

    def as_json(self) -> dict:
        return {"host": VERSION, "kind": self.kind, "robot": self.robot,
                "pollen": {"microduck": str(self.microduck), "microduck_rl": str(self.microduck_rl)},
                "state": str(self.state), "truth_port": self.truth_port, "cargo_bin": str(self.cargo_bin),
                "sockets": {k: str(v) for k, v in self.sockets.items()}}


@dataclass(frozen=True)
class Connector:
    """The LEGO connector (libs/legoconnect, RFC-0038 section 3.4) a reset starts in front of nxt-web's gate. Its wheel geometry is the
    effective one of the simulated world's own tachos, never guessed (outpost_connect.settings): the host file names it."""
    sprocket_diameter_m: float
    track_width_m: float
    program: Path           # <repo>/libs/legoconnect/.venv/bin/lego-connect
    profile: Path           # the robot's profile: locomotion.cruise_mps and yaw_max_rad_s, where the robot file names none
    robot_file: Path | None  # Mission Control's robot file: its adapter block's full_speed_mps and full_turn_rps win over the profile's


@dataclass(frozen=True)
class NxtHost:
    """The host of `nxt-mujoco-sim`: nxt-web run with --sim (apps/nxt-web), nothing of Pollen's. A caller that reaches for
    a duck field (microduck, sockets, scenarios) gets an AttributeError at once, not a wrong path."""
    source: Path
    kind: str
    robot: str
    state: Path             # where our restart keeps nxt-web's pid file and log
    url: str                # nxt-web's own address: its API, and the truth (/api/sim/truth)
    project: Path           # apps/nxt-web: <project>/.venv/bin/nxt-web is what is started
    scene: Path             # scene.json for --world
    start: tuple            # x, y, yaw: metres, metres, radians (the unit of the truth's pose)
    params: Path | None     # JSON overriding nxt_lab.world.WorldParams, or None
    takeover_names: Path | None = None      # nxt-web's --takeover-names file, or None: nobody may take the lock
    gate: str = ""          # host:port of nxt-web's gate socket (--gate-host, --gate-port): where Mission Control reaches the robot
    connector: Connector | None = None      # started in front of the gate on reset; None: the host has no robot or depth socket

    @property
    def truth_port(self) -> int:
        """nxt-web's port: its truth is served there. Never None: this kind has no host without a truth."""
        return urllib.parse.urlsplit(self.url).port

    @property
    def connector_sockets(self) -> dict:
        """The connector's two Unix sockets (robot, depth) in the state folder, as the duck's are; empty without a connector. The NXT has
        no map and no camera socket, and its gate is TCP (`gate`)."""
        if self.connector is None:
            return {}
        return {k: self.state / pattern.format(robot=self.robot) for k, pattern in CONNECTOR_SOCKETS.items()}

    def connections(self) -> dict:
        return {"nxt-web": self.url, "nxt-gate": self.gate}

    def as_json(self) -> dict:
        d = {"host": VERSION, "kind": self.kind, "robot": self.robot, "state": str(self.state),
             "nxt_web": {"url": self.url, "project": str(self.project), "gate": self.gate}, "scene": str(self.scene),
             "start": list(self.start), "params": None if self.params is None else str(self.params),
             "takeover_names": None if self.takeover_names is None else str(self.takeover_names)}
        if self.connector is not None:
            c = self.connector
            d["connector"] = {"sprocket_diameter_m": c.sprocket_diameter_m, "track_width_m": c.track_width_m, "program": str(c.program),
                              "profile": str(c.profile), "robot_file": None if c.robot_file is None else str(c.robot_file)}
        return d


@dataclass(frozen=True)
class Ev3Host:
    """The host of `ev3-mujoco-sim`: the EV3's gate on a simulated brick. Like NxtHost, none of the duck's fields."""
    source: Path
    kind: str
    robot: str
    state: Path             # where our restart keeps the gate's pid file and log
    gate: str               # host:port the gate listens on: Mission Control's connection
    project: Path           # apps/nxt-web: <project>/.venv/bin/python runs the gate (MuJoCo and nxt_lab are there)
    program: Path           # apps/ev3-gate/ev3_sim.py: the gate program on a simulated brick
    model: Path             # robots/ev3-base/robot.xml
    scene: Path             # scene.json for --world
    start: tuple            # x, y, yaw: metres, metres, radians
    truth_port: int         # the HTTP port of the truth (/api/sim/truth), on the gate's host
    connector: Connector | None = None      # started in front of the gate on reset (RFC-0038 step 11); None: no robot or depth socket

    @property
    def connector_sockets(self) -> dict:
        """The connector's two Unix sockets (robot, depth), as the NXT host's; empty without a connector."""
        if self.connector is None:
            return {}
        return {k: self.state / pattern.format(robot=self.robot) for k, pattern in CONNECTOR_SOCKETS.items()}

    def connections(self) -> dict:
        return {"ev3-gate": self.gate}

    def as_json(self) -> dict:
        d = {"host": VERSION, "kind": self.kind, "robot": self.robot, "state": str(self.state),
             "ev3_gate": {"gate": self.gate, "truth_port": self.truth_port, "project": str(self.project), "program": str(self.program),
                          "model": str(self.model)},
             "scene": str(self.scene), "start": list(self.start)}
        if self.connector is not None:
            c = self.connector
            d["connector"] = {"sprocket_diameter_m": c.sprocket_diameter_m, "track_width_m": c.track_width_m, "program": str(c.program),
                              "profile": str(c.profile), "robot_file": None if c.robot_file is None else str(c.robot_file)}
        return d


def where(path: str | Path | None = None) -> Path:
    """The host file this process reads: the one given, else $ROBOTICS_LAB_HOST, else the default."""
    if path:
        return _path(path)
    return _path(os.environ.get(ENV) or DEFAULT)


def parse(d: dict, source: Path):
    """The host a file describes: its `kind` picks the reader (kinds.KINDS), which knows that kind's keys."""
    from outpost_host.kinds import KINDS     # kinds imports this module: the table is read when a file is, not at import

    if not isinstance(d, dict):
        raise HostError(f"{source}: not a JSON object")
    if d.get("host") != VERSION:
        raise HostError(f"{source}: 'host' is {d.get('host')!r}, this reader knows version {VERSION}")
    if d.get("kind") == "nxt-kinematic-sim":    # boundaries: allow-removed
        raise HostError(f"{source}: the kind 'nxt-kinematic-sim' was removed with the kinematic engine (ADR-0039): the NXT's kind is 'nxt-mujoco-sim'")    # boundaries: allow-removed
    if d.get("kind") not in KINDS:
        raise HostError(f"{source}: 'kind' is {d.get('kind')!r}, known: {list(KINDS)}")
    return KINDS[d["kind"]].parse(d, source)


def _robot(d: dict, bad) -> str:
    robot = d.get("robot")
    if not isinstance(robot, str) or not robot or "/" in robot:
        raise bad(f"'robot' must be a name like duck-a, not {robot!r}")
    return robot


def parse_nxt(d: dict, source: Path) -> NxtHost:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - NXT_KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} for kind {d['kind']!r} (known: {sorted(NXT_KEYS)})")
    robot = _robot(d, bad)
    if not isinstance(d.get("state"), str) or not d["state"]:
        raise bad("'state' must be a path")
    web = d.get("nxt_web")
    if not isinstance(web, dict) or not {"url", "project"} <= set(web) <= {"url", "project", "gate"} \
            or not all(isinstance(v, str) and v for v in web.values()):
        raise bad("'nxt_web' must be {\"url\": nxt-web's address, \"project\": the apps/nxt-web checkout, and optionally "
                  "\"gate\": host:port of its gate socket}")
    try:
        url = urllib.parse.urlsplit(web["url"])
        port = url.port
    except ValueError:
        url, port = None, None
    if url is None or url.scheme != "http" or not url.hostname or not port or url.path not in ("", "/"):
        raise bad(f"'nxt_web.url' must be like http://127.0.0.1:8000, not {web['url']!r}")
    gate = web.get("gate") or f"{url.hostname}:{port + 1}"       # nxt-web's own default: the port beside its HTTP one
    ghost, _, gport = gate.rpartition(":")
    if not ghost or "/" in ghost or not gport.isdigit():
        raise bad(f"'nxt_web.gate' must be like 127.0.0.1:8001, not {web['gate']!r}")
    if not isinstance(d.get("scene"), str) or not d["scene"]:
        raise bad("'scene' must be the path of the scene.json nxt-web drives in")
    start = d.get("start")
    if not isinstance(start, list) or len(start) != 3 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in start):
        raise bad(f"'start' must be [x, y, yaw] in metres and radians, not {start!r}")
    params = d.get("params")
    if params is not None and (not isinstance(params, str) or not params):
        raise bad("'params' must be a path or null")
    names = d.get("takeover_names")
    if names is not None and (not isinstance(names, str) or not names):
        raise bad("'takeover_names' must be a path or null")
    project = _path(web["project"])
    return NxtHost(source, d["kind"], robot, _path(d["state"]), f"http://{url.hostname}:{port}", project,
                   _path(d["scene"]), tuple(float(v) for v in start), None if params is None else _path(params),
                   None if names is None else _path(names), gate, _connector(d.get("connector"), project, bad))


def _connector(c, project: Path, bad, robot: str = "nxt-shooterbot") -> Connector | None:
    if c is None:
        return None
    if not isinstance(c, dict) or not {"sprocket_diameter_m", "track_width_m"} <= set(c) <= CONNECTOR_KEYS:
        raise bad("'connector' must be {\"sprocket_diameter_m\", \"track_width_m\": the effective wheel geometry of the simulated tachos, "
                  "and optionally \"program\": lego-connect, \"profile\": the robot's profile.json, \"robot_file\": Mission Control's}")
    for k in ("sprocket_diameter_m", "track_width_m"):
        if isinstance(c[k], bool) or not isinstance(c[k], (int, float)) or not math.isfinite(c[k]) or c[k] <= 0:
            raise bad(f"'connector.{k}' must be a number above 0, not {c[k]!r}")
    for k in ("program", "profile", "robot_file"):
        if c.get(k) is not None and (not isinstance(c[k], str) or not c[k]):
            raise bad(f"'connector.{k}' must be a path")
    repo = project.parents[1]          # <repo>/apps/nxt-web: the checkout's own neighbours are the defaults
    return Connector(float(c["sprocket_diameter_m"]), float(c["track_width_m"]),
                     _path(c["program"]) if c.get("program") else repo / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect",
                     _path(c["profile"]) if c.get("profile") else repo / "robots" / robot / "profile.json",
                     _path(c["robot_file"]) if c.get("robot_file") else None)


def parse_ev3(d: dict, source: Path) -> Ev3Host:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - EV3_KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} for kind {d['kind']!r} (known: {sorted(EV3_KEYS)})")
    robot = _robot(d, bad)
    if not isinstance(d.get("state"), str) or not d["state"]:
        raise bad("'state' must be a path")
    gate = d.get("ev3_gate")
    if not isinstance(gate, dict) or not {"gate", "project"} <= set(gate) <= EV3_GATE_KEYS \
            or not all(isinstance(v, str) and v for k, v in gate.items() if k != "truth_port"):
        raise bad("'ev3_gate' must be {\"gate\": host:port the gate listens on, \"project\": the apps/nxt-web checkout, and optionally "
                  "\"truth_port\": the truth's HTTP port, \"program\": ev3_sim.py, \"model\": robot.xml}")
    ghost, _, gport = gate["gate"].rpartition(":")
    if not ghost or "/" in ghost or not gport.isdigit() or not 0 < int(gport) < 65536:
        raise bad(f"'ev3_gate.gate' must be like 127.0.0.1:8101, not {gate['gate']!r}")
    truth_port = gate.get("truth_port", int(gport) - 1)
    if not isinstance(truth_port, int) or isinstance(truth_port, bool) or not 0 < truth_port < 65536 or truth_port == int(gport):
        raise bad(f"'ev3_gate.truth_port' must be a port number other than the gate's (default the gate's less one), not {truth_port!r}")
    if not isinstance(d.get("scene"), str) or not d["scene"]:
        raise bad("'scene' must be the path of the scene.json the gate's simulator drives in")
    start = d.get("start")
    if not isinstance(start, list) or len(start) != 3 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in start):
        raise bad(f"'start' must be [x, y, yaw] in metres and radians, not {start!r}")
    project = _path(gate["project"])
    program = _path(gate["program"]) if "program" in gate else project.parent / "ev3-gate" / "ev3_sim.py"
    model = _path(gate["model"]) if "model" in gate else project.parents[1] / "robots" / "ev3-base" / "robot.xml"
    return Ev3Host(source, d["kind"], robot, _path(d["state"]), gate["gate"], project, program, model, _path(d["scene"]),
                   tuple(float(v) for v in start), truth_port, _connector(d.get("connector"), project, bad, "ev3-base"))


def parse_duck(d: dict, source: Path) -> Host:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} (known: {sorted(KEYS)})")
    robot = _robot(d, bad)
    pollen = d.get("pollen")
    if not isinstance(pollen, dict) or set(pollen) != {"microduck", "microduck_rl"} or \
            not all(isinstance(v, str) and v for v in pollen.values()):
        raise bad("'pollen' must name the two checkouts: {\"microduck\": path, \"microduck_rl\": path}")
    for k in ("state", "cargo_bin"):
        if not isinstance(d.get(k), str) or not d[k]:
            raise bad(f"'{k}' must be a path")
    port = d.get("truth_port")
    if port is not None and (not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536):
        raise bad(f"'truth_port' must be a port number or null, not {port!r}")
    named = d.get("sockets") or {}
    if not isinstance(named, dict) or set(named) - set(SOCKETS) or not all(isinstance(v, str) and v for v in named.values()):
        raise bad(f"'sockets' may name only {sorted(SOCKETS)}, each a path")
    state = _path(d["state"])
    sockets = {k: _path(named[k]) if k in named else state / pattern.format(robot=robot) for k, pattern in SOCKETS.items()}
    return Host(source, d["kind"], robot, _path(pollen["microduck"]), _path(pollen["microduck_rl"]), state, port,
                _path(d["cargo_bin"]), sockets)


def load(path: str | Path | None = None):
    """The host this process runs on (see `where`). Raises HostError when the file is missing or wrong."""
    p = where(path)
    try:
        text = p.read_text()
    except FileNotFoundError:
        raise HostError(f"{p}: no host file. Write one for this machine: simhost init (RFC-0021 §4), "
                        f"or point ${ENV} at one") from None
    try:
        d = json.loads(text)
    except json.JSONDecodeError as e:
        raise HostError(f"{p}: not JSON ({e})") from None
    return parse(d, p)
