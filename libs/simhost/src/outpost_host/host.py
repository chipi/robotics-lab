"""The host file (RFC-0021 §3): what one machine that runs Pollen's simulator provides, so nothing of this machine is a
default in the navigator. One JSON file per machine, written once (`simhost init`, or the setup script):

    {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a",
     "pollen": {"microduck": "/work/pollen/microduck", "microduck_rl": "/work/pollen/microduck_rl"},
     "state": "~/.cache/duck-sim", "truth_port": 7801, "cargo_bin": "~/.cargo/bin"}

`state` is duck-sim's own folder: the robot's sockets are `<robot>.sock`, `<robot>-tof.sock`, `<robot>-map.sock`,
the gate's `<robot>-gate.sock` and the camera's `<robot>-camera.sock` there, unless `sockets` names one (keys robot, depth,
map, gate, camera; the camera is served by the runner, RFC-0021 step 6). `truth_port` is the
body server's (the evaluator's only); null on a host with no truth (the real duck behind its forwarded sockets).

The host file above is the duck's (`pollen-duck-sim`). Its `kind` picks the reader (kinds.KINDS); the LEGO robots' kind, `mujoco` (a robot's own
gate program on MuJoCo, no Pollen keys; ADR-0040 decision 10, RFC-0037, ADR-0039), is read into a MujocoHost (its parse refuses a host when
MuJoCo does not import in nxt-web's venv). `gate_program` names which program is the robot's gate: `nxt-web` (the NXT's: nxt-web run with
--sim) or `ev3-gate` (the EV3's: its gate program on a simulated brick, apps/ev3-gate/ev3_sim.py):

    {"host": 1, "kind": "mujoco", "robot": "nxt-1", "state": "~/.cache/nxt-sim", "gate_program": "nxt-web",
     "gate": "127.0.0.1:8001", "truth_port": 8000, "project": "/work/robotics-lab/apps/nxt-web",
     "scene": "scenes/apartment/scene.json", "start": [0, 0, 0]}

    {"host": 1, "kind": "mujoco", "robot": "ev3-mj-1", "state": "~/.cache/ev3-sim", "gate_program": "ev3-gate",
     "gate": "127.0.0.1:8101", "truth_port": 8100, "project": "/work/robotics-lab/apps/nxt-web",
     "scene": "scenes/apartment/scene.json", "start": [0, 2, 1.5708]}

`gate` is the host:port the gate listens on, where Mission Control reaches the robot (RFC-0033 gap 4). `truth_port` is the HTTP port of the
simulator's truth (`GET /api/sim/truth`, on the gate's host; never the gate's port, ADR-0040 decision 8): for nxt-web it is also its own
page's and API's port (`--port`), for the EV3 it is `--truth-port` of ev3_sim.py; absent, the gate's port less one (nxt-web's own pair
is that way round: HTTP, then the gate). `start` is x, y in metres and yaw in radians (the truth's unit); `project` is the nxt-web checkout
whose venv runs the simulator (MuJoCo, nxt_lab). The optional `program` is the gate program's file (default `.venv/bin/nxt-web` in `project`,
or `apps/ev3-gate/ev3_sim.py` beside it); `model` (EV3 only; default robots/ev3-base/robot.xml) is the robot's MuJoCo model, which
nxt-web has built in; `params` (nxt-web only) is a JSON overriding nxt_lab.world.WorldParams, passed as `--sim-params`; `takeover_names`
(nxt-web only) is a file of client names (one per line) that may take the control lock from its holder, passed as `--takeover-names`;
absent or null: nobody may.

A host file with a `connector` block (RFC-0038 steps 9b and 11) also has the robot's `robot` and `depth` sockets, `<robot>.sock` and
`<robot>-tof.sock` in `state`: a reset starts lego-connect in front of the gate after the gate program has settled, and stops it with it.
The block names the effective wheel geometry of the simulated tachos (MuJoCo's own, measured from the model: about 0.16 m of track for the
NXT; the truth port's `/api/sim/geometry` measures the EV3's), which the connector never guesses, and optionally `program` (default
`libs/legoconnect/.venv/bin/lego-connect` beside the nxt-web checkout), `profile` (default `robots/nxt-shooterbot/profile.json`, or
`robots/ev3-base/profile.json` for the EV3) and `robot_file` (Mission Control's, whose adapter block's speeds win over the profile's).
Without the block the host has neither socket and no connector is started. The truth stays on its own port: the connector never carries
it (ADR-0022).

    "connector": {"sprocket_diameter_m": 0.0382, "track_width_m": 0.1599, "robot_file": "apps/mission-control/robots.nxt-registered/nxt-1.json"}

The kinds `nxt-mujoco-sim` and `ev3-mujoco-sim` this replaced are refused, naming `mujoco`; recorded runs keep the kind they were made with.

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
MUJOCO_KEYS = {"host", "kind", "robot", "state", "gate_program", "gate", "truth_port", "project", "program", "model", "scene", "start", "params",
               "takeover_names", "connector"}
GATE_PROGRAMS = ("nxt-web", "ev3-gate")
CONNECTOR_KEYS = {"sprocket_diameter_m", "track_width_m", "program", "profile", "robot_file"}
CONNECTOR_SOCKETS = {"robot": "{robot}.sock", "depth": "{robot}-tof.sock"}      # the duck's names (SOCKETS), for the two the connector serves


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
class MujocoHost:
    """The host of `mujoco`: a LEGO robot's gate program on MuJoCo (nxt-web --sim, or the EV3's gate on a simulated brick), nothing of Pollen's.
    A caller that reaches for a duck field (microduck, sockets, scenarios) gets an AttributeError at once, not a wrong path."""
    source: Path
    kind: str
    robot: str
    state: Path             # where our restart keeps the gate program's pid file and log
    gate_program: str       # "nxt-web" or "ev3-gate"
    gate: str               # host:port the gate listens on: where Mission Control reaches the robot, and lego-connect's upstream
    truth_port: int         # the HTTP port of the truth (/api/sim/truth), on the gate's host
    project: Path           # apps/nxt-web: <project>/.venv/bin/python runs ev3_sim.py, and <project>/.venv/bin/nxt-web is nxt-web
    program: Path           # what is started: .venv/bin/nxt-web, or apps/ev3-gate/ev3_sim.py
    scene: Path             # scene.json for --world
    start: tuple            # x, y, yaw: metres, metres, radians (the unit of the truth's pose)
    model: Path | None = None               # the robot's MuJoCo model (--model), where the gate program takes one: the EV3's; None for nxt-web
    params: Path | None = None              # JSON overriding nxt_lab.world.WorldParams (nxt-web), or None
    takeover_names: Path | None = None      # nxt-web's --takeover-names file, or None: nobody may take the lock
    connector: Connector | None = None      # started in front of the gate on reset; None: the host has no robot or depth socket

    @property
    def connector_sockets(self) -> dict:
        """The connector's two Unix sockets (robot, depth) in the state folder, as the duck's are; empty without a connector. The LEGO robots
        have no map and no camera socket, and their gate is TCP (`gate`)."""
        if self.connector is None:
            return {}
        return {k: self.state / pattern.format(robot=self.robot) for k, pattern in CONNECTOR_SOCKETS.items()}

    def connections(self) -> dict:
        return {"truth": f"http://{self.gate.rpartition(':')[0]}:{self.truth_port}", "gate": self.gate}

    def as_json(self) -> dict:
        d = {"host": VERSION, "kind": self.kind, "robot": self.robot, "state": str(self.state), "gate_program": self.gate_program, "gate": self.gate,
             "truth_port": self.truth_port, "project": str(self.project), "program": str(self.program), "scene": str(self.scene),
             "start": list(self.start)}
        if self.model is not None:
            d["model"] = str(self.model)
        if self.gate_program == "nxt-web":
            d["params"] = None if self.params is None else str(self.params)
            d["takeover_names"] = None if self.takeover_names is None else str(self.takeover_names)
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
    if d.get("kind") in ("nxt-mujoco-sim", "ev3-mujoco-sim"):
        raise HostError(f"{source}: the kind {d['kind']!r} was replaced by 'mujoco' with a `gate_program` (ADR-0040 decision 10): "
                        f"'nxt-web' for the NXT, 'ev3-gate' for the EV3")
    if d.get("kind") == "nxt-kinematic-sim":    # boundaries: allow-removed
        raise HostError(f"{source}: the kind 'nxt-kinematic-sim' was removed with the kinematic engine (ADR-0039): the NXT's kind is 'mujoco'")    # boundaries: allow-removed
    if d.get("kind") not in KINDS:
        raise HostError(f"{source}: 'kind' is {d.get('kind')!r}, known: {list(KINDS)}")
    return KINDS[d["kind"]].parse(d, source)


def _robot(d: dict, bad) -> str:
    robot = d.get("robot")
    if not isinstance(robot, str) or not robot or "/" in robot:
        raise bad(f"'robot' must be a name like duck-a, not {robot!r}")
    return robot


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


def parse_mujoco(d: dict, source: Path) -> MujocoHost:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - MUJOCO_KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} for kind {d['kind']!r} (known: {sorted(MUJOCO_KEYS)})")
    robot = _robot(d, bad)
    if not isinstance(d.get("state"), str) or not d["state"]:
        raise bad("'state' must be a path")
    program_name = d.get("gate_program")
    if program_name not in GATE_PROGRAMS:
        raise bad(f"'gate_program' must be one of {list(GATE_PROGRAMS)}, not {program_name!r}")
    gate = d.get("gate")
    ghost, _, gport = gate.rpartition(":") if isinstance(gate, str) else ("", "", "")
    if not ghost or "/" in ghost or not gport.isdigit() or not 0 < int(gport) < 65536:
        raise bad(f"'gate' must be like 127.0.0.1:8001, not {gate!r}")
    truth_port = d.get("truth_port", int(gport) - 1)
    if not isinstance(truth_port, int) or isinstance(truth_port, bool) or not 0 < truth_port < 65536 or truth_port == int(gport):
        raise bad(f"'truth_port' must be a port number other than the gate's (default the gate's less one), not {truth_port!r}")
    if not isinstance(d.get("project"), str) or not d["project"]:
        raise bad("'project' must be the path of the apps/nxt-web checkout")
    if not isinstance(d.get("scene"), str) or not d["scene"]:
        raise bad("'scene' must be the path of the scene.json the gate program's simulator drives in")
    start = d.get("start")
    if not isinstance(start, list) or len(start) != 3 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in start):
        raise bad(f"'start' must be [x, y, yaw] in metres and radians, not {start!r}")
    only = {"nxt-web": ("params", "takeover_names"), "ev3-gate": ("model",)}      # the keys one gate program takes and the other does not
    for k in {k for ks in only.values() for k in ks} - set(only[program_name]):
        if d.get(k) is not None:
            raise bad(f"'{k}' is not a key of gate_program {program_name!r}")
    for k in ("program", "model", "params", "takeover_names"):
        if d.get(k) is not None and (not isinstance(d[k], str) or not d[k]):
            raise bad(f"'{k}' must be a path or null")
    project = _path(d["project"])
    nxt = program_name == "nxt-web"
    program = _path(d["program"]) if d.get("program") else \
        project / ".venv" / "bin" / "nxt-web" if nxt else project.parent / "ev3-gate" / "ev3_sim.py"
    model = None if nxt else _path(d["model"]) if d.get("model") else project.parents[1] / "robots" / "ev3-base" / "robot.xml"
    return MujocoHost(source, d["kind"], robot, _path(d["state"]), program_name, d["gate"], truth_port, project, program, _path(d["scene"]),
                      tuple(float(v) for v in start), model, _path(d["params"]) if d.get("params") else None,
                      _path(d["takeover_names"]) if d.get("takeover_names") else None,
                      _connector(d.get("connector"), project, bad, "nxt-shooterbot" if nxt else "ev3-base"))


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
