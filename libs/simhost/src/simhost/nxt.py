"""The host kind `nxt-mujoco-sim` (RFC-0025 §3.4, docs/wip/NXT-D0.md; RFC-0037 step 4; ADR-0039): nxt-web run with --sim, on MuJoCo,
the only engine it has. Its reset is
a restart of that process at the start pose; its truth is `GET /api/sim/truth` on nxt-web's own port, which carries no
command and so needs no control lock. Standard library only.

A restart answers its first status with the start pose, so this reset meets "returns only when the simulator is settled" without
exercising it (D0 §1, item 5): a simulator that keeps moving after its restart needs a post-reset sample, and this is not the
proof of that."""

from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from simhost.contactsource import Source
from simhost.host import HostError, NxtHost, parse_nxt
from simhost.simulator import command_of

ENGINE = "mujoco"
# What a full turn is on the MuJoCo model (the tracks 50 apart each way): about 1.85 rad/s, where the real brick's assumed 1.5 would turn the
# model by about half a command. The connector resolves its turn rate from the robot file, then the profile's base locomotion (the brick's 1.5), so
# the simulator host gives it this one on the command line; Mission Control gets the same number from the profile's sim variant. A real-brick
# registration is never started here and keeps 1.5.
MUJOCO_FULL_TURN_RPS = 1.85
SETTLE_S = 15.0
POSE_TOL = (1e-3, 1e-3, 1e-3)       # m, m, rad: the world's reset is exact; this is for the JSON round trip


def has_mujoco(project: Path) -> bool:
    """Whether MuJoCo imports in nxt-web's own venv (an optional extra: `uv sync --extra mujoco`), asked of that interpreter and not
    of this process, which is another environment."""
    python = project / ".venv" / "bin" / "python"
    if not python.exists():
        return False
    try:
        return subprocess.run([str(python), "-c", "import mujoco"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def parse(d: dict, source: Path) -> NxtHost:
    """The host file's reader. A host is refused here, with the fix, when nxt-web's venv cannot import MuJoCo: the
    alternative is a reset that fails 15 s later with nxt-web's log."""
    host = parse_nxt(d, source)
    if not has_mujoco(host.project):
        raise HostError(f"{source}: kind {host.kind!r} needs MuJoCo in nxt-web's venv, and {host.project / '.venv' / 'bin' / 'python'} "
                        f"cannot import it: run `uv sync --extra mujoco` in {host.project} (make nxt-sync does)")
    return host


def _get(url: str, timeout: float = 2.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def read_truth(host: NxtHost) -> tuple:
    """(wall_ns, (x, y, yaw)) now, from the simulator's own clock and model (nxt_lab SimRobot.truth)."""
    r = _get(host.url + "/api/sim/truth")
    return r["wall_ns"], tuple(r["pose"])


class Truth:
    """The reader a Sampler uses (the duck's is truth.Body): the same `read()` and `close()`. nxt-web's truth is a pose on the floor,
    so z is 0 and the orientation is the yaw alone; it is read on the wall clock, so there is no sim_time."""

    def __init__(self, host: NxtHost):
        self._host = host

    def read(self) -> tuple:
        _, pose = read_truth(self._host)
        half = pose[2] / 2
        return tuple(pose), 0.0, (math.cos(half), 0.0, 0.0, math.sin(half)), None

    def close(self) -> None:
        pass


def _answers(host: NxtHost) -> bool:
    try:
        _get(host.url + "/api/status", timeout=1.0)
        return True
    except (OSError, ValueError):       # URLError is an OSError; ValueError is a body that is not JSON
        return False


def _stop_pid(pid_file: Path, name: str) -> None:
    """The process our reset started, from its pid file, stopped only if its command line names `name` (a pid can be reused)."""
    if not pid_file.exists():
        return
    pid = int(pid_file.read_text().strip() or 0)
    cmd = command_of(pid)
    if cmd and name in cmd:
        os.kill(pid, 15)
        for _ in range(100):
            if not command_of(pid):         # gone, or a zombie (our own child, not yet waited for: empty command line)
                break
            time.sleep(0.1)
    pid_file.unlink(missing_ok=True)


def stop(host: NxtHost) -> None:
    """The connector and then the nxt-web our reset started, stopped: each the pid file's process, only if it is that program. SIGTERM
    takes nxt-web's own stop-the-motors path, and the connector's removal of its two sockets; the connector goes first, so it never
    reconnects to a gate that is going away."""
    _stop_pid(host.state / "lego-connect.pid", "lego-connect")
    _stop_pid(host.state / "nxt-web.pid", "nxt-web")
    for path in host.connector_sockets.values():
        path.unlink(missing_ok=True)       # a connector killed hard leaves them; the next one would unlink them itself, a caller must not see them


def socket_of(host: NxtHost, name: str) -> Path | None:
    """The host's `robot` or `depth` socket, the connector's; None for any other name, and for a host with no connector block."""
    return host.connector_sockets.get(name)


def world(host: NxtHost, scene, out=None) -> Path:
    """The world nxt-web drives in is the scene's own scene.json: nothing is written, so `out` is not used. A scene with no file of
    its own (one built in memory, as the duck's challenges are) is no world for this kind."""
    path = getattr(scene, "path", None)
    if path is None:
        raise ValueError(f"the nxt kind's world is the scene's own scene.json, and {getattr(scene, 'id', scene)!r} has no file: "
                         f"read one with runfile.scenefile")
    return Path(path)


def contacts(host: NxtHost, sampler, obstacles=(), floors=(), checker=None) -> Source:
    """The NXT's body is the footprint circle, which the evaluator reads at every truth sample: its source has no physics step of its own, only
    the sample's, and no checker (the host has no Pollen checkout to run one from)."""
    return Source("circle", sampler.period, None, frozenset(floors))


def _command(host: NxtHost, scene) -> list:
    exe = host.project / ".venv" / "bin" / "nxt-web"
    if not exe.exists():
        raise RuntimeError(f"{exe} does not exist: run `uv sync` in {host.project} (the host file's nxt_web.project)")
    x, y, yaw = host.start
    url = host.url.split("//", 1)[1].rsplit(":", 1)
    ghost, _, gport = host.gate.rpartition(":")
    cmd = [str(exe), "--sim", "--world", str(scene or host.scene), "--host", url[0], "--port", str(url[1]),
           "--gate-host", ghost, "--gate-port", gport, "--start", str(x), str(y), str(math.degrees(yaw))]
    return cmd + (["--sim-params", str(host.params)] if host.params else []) + \
        (["--takeover-names", str(host.takeover_names)] if host.takeover_names else [])


def _connector_command(host: NxtHost) -> list | None:
    """lego-connect in front of the gate (host.gate, nxt-web's own), serving the host's robot and depth sockets; None for a host with no
    connector block."""
    c = host.connector
    if c is None:
        return None
    if not c.program.exists():
        raise RuntimeError(f"{c.program} does not exist: run `uv sync` in {c.program.parents[2]} (the host file's connector.program)")
    socks = host.connector_sockets
    return [str(c.program), "--gate", host.gate, "--socket", str(socks["robot"]), "--depth-socket", str(socks["depth"]),
            "--profile", str(c.profile), "--odom-sprocket-diameter-m", str(c.sprocket_diameter_m),
            "--odom-track-width-m", str(c.track_width_m), "--full-turn-rps", str(MUJOCO_FULL_TURN_RPS)] + (["--robot-file", str(c.robot_file)] if c.robot_file else [])


def _ask(path: Path, method: str, params: dict | None = None):
    """One JSON-RPC call on a Unix socket, its `result`; OSError or ValueError when the socket does not answer, RuntimeError on an error object."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(1.0)
    try:
        s.connect(str(path))
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}) + "\n").encode())
        reply = json.loads(s.makefile().readline())
    finally:
        s.close()
    if "error" in reply:
        raise RuntimeError(str(reply["error"]))
    return reply["result"]


def _connector_ready(host: NxtHost) -> bool:
    """Both sockets answer `hello`, and `robot.state` has the gate's first state: the connector sees the robot, not only its sockets."""
    socks = host.connector_sockets
    try:
        _ask(socks["robot"], "hello", {"client": "simhost"})
        _ask(socks["depth"], "hello", {"client": "simhost"})
        return "odom" in _ask(socks["robot"], "robot.state")
    except (OSError, ValueError, RuntimeError):
        return False


def _start_connector(host: NxtHost, cmd: list) -> None:
    log = open(host.state / "lego-connect.log", "w")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (host.state / "lego-connect.pid").write_text(str(proc.pid))
    deadline = time.monotonic() + SETTLE_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            stop(host)
            raise RuntimeError(f"lego-connect exited ({proc.returncode}) on start:\n{(host.state / 'lego-connect.log').read_text()[-800:]}")
        if _connector_ready(host):
            return
        time.sleep(0.1)
    log_tail = (host.state / "lego-connect.log").read_text()[-800:]
    stop(host)
    raise RuntimeError(f"lego-connect did not answer on {host.connector_sockets['robot']} within {SETTLE_S:.0f} s:\n{log_tail}")


def _at_start(host: NxtHost) -> bool:
    try:
        _, pose = read_truth(host)
    except (OSError, ValueError, KeyError):
        return False
    return all(abs(a - b) <= t for a, b, t in zip(host.start[:2], pose[:2], POSE_TOL[:2])) and \
        abs(math.remainder(host.start[2] - pose[2], math.tau)) <= POSE_TOL[2]


def reset(host: NxtHost, scene=None) -> None:
    """nxt-web restarted at the host's start pose; `scene` (a scene.json path) replaces the host's for this start. Returns
    when it answers, is connected and its truth reads the start pose, and, for a host with a connector block, when lego-connect, started
    after it, answers on the robot and depth sockets and has the gate's first state. Raises if it does not."""
    cmd = _command(host, scene)
    connector = _connector_command(host)
    stop(host)
    if _answers(host):
        # Not ours (no pid file named it): a restart would fail to bind, and the old server's answers would pass for ours.
        raise RuntimeError(f"something already answers at {host.url} that this reset did not start: stop it first")
    host.state.mkdir(parents=True, exist_ok=True)
    log = open(host.state / "nxt-web.log", "w")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (host.state / "nxt-web.pid").write_text(str(proc.pid))
    deadline = time.monotonic() + SETTLE_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"nxt-web exited ({proc.returncode}) on start:\n"
                               f"{(host.state / 'nxt-web.log').read_text()[-800:]}")
        try:
            connected = _get(host.url + "/api/status", timeout=1.0).get("connected")
        except (OSError, ValueError):
            connected = False
        if connected and _at_start(host):
            if connector is not None:
                _start_connector(host, connector)
            return
        time.sleep(0.1)
    stop(host)
    raise RuntimeError(f"nxt-web did not settle at {host.start} within {SETTLE_S:.0f} s ({host.url})")


def down(host: NxtHost, scene=None) -> None:
    stop(host)
