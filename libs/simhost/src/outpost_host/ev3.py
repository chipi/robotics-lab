"""The host kind `ev3-mujoco-sim` (LEGO-V1 step 2, RFC-0037): the EV3's gate program (apps/ev3-gate/ev3_gate.py) on a simulated brick, started as
apps/ev3-gate/ev3_sim.py: its hardware the EV3 two-wheel base in MuJoCo (robots/ev3-base), in nxt-web's venv (the one with MuJoCo and nxt_lab; the
gate program itself is standard library). Modelled on `nxt-mujoco-sim` (nxt.py): its reset is a restart of that process at the start pose; its
truth is `GET /api/sim/truth` on a port of its own (the host file's `ev3_gate.truth_port`), not the gate's: read-only, it commands nothing and so
needs no lease (ADR-0040 decision 8). Mission Control reaches the robot at the gate's address (the robot file's adapter.gate). Standard library
only.

A restart answers its first truth with the start pose, so this reset meets "returns only when the simulator is settled" without
exercising it (NXT-D0 §1, item 5): the world is created at rest and advances only on commands."""

from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import time
from pathlib import Path

from outpost_host import nxt
from outpost_host.host import Ev3Host, HostError
from outpost_host.simulator import command_of

ENGINE = "mujoco"
SETTLE_S = 60.0                     # the world is built (the model's meshes read) before the gate listens
POSE_TOL = (3e-3, 3e-3, 1e-3)      # m, m, rad: the model rocks 1 degree back onto its caster after a reset and settles about 1.2 mm from where it was placed (nxt.POSE_TOL is 1 mm)


def parse(d: dict, source: Path) -> Ev3Host:
    """The host file's reader. Refused, with the fix, when nxt-web's venv cannot import MuJoCo: the alternative is a reset that fails a minute
    later with the gate's log."""
    from outpost_host.host import parse_ev3

    host = parse_ev3(d, source)
    if not nxt.has_mujoco(host.project):
        raise HostError(f"{source}: kind {host.kind!r} needs MuJoCo in nxt-web's venv, and {host.project / '.venv' / 'bin' / 'python'} "
                        f"cannot import it: run `uv sync --extra mujoco` in {host.project} (make nxt-sync does)")
    return host


def _call(address: str, method: str, timeout: float = 2.0) -> dict:
    """One JSON-RPC call on the gate (`robot.health`: the gate answers). The truth is not asked here: it is on its own port."""
    ghost, _, gport = address.rpartition(":")
    with socket.create_connection((ghost, int(gport)), timeout=timeout) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}) + "\n").encode())
        reply = json.loads(s.makefile("rb").readline())
    if "result" not in reply:
        raise OSError(f"{address} {method}: {reply.get('error')}")
    return reply["result"]


def read_truth(host: Ev3Host) -> tuple:
    """(wall_ns, (x, y, yaw)) now, from the simulated brick's world over HTTP (ev3_sim_mujoco.MujocoHardware.sim_truth)."""
    r = nxt._get(f"http://{host.gate.rpartition(':')[0]}:{host.truth_port}/api/sim/truth")
    return r["wall_ns"], tuple(r["pose"])


class Truth(nxt.Truth):
    """The reader a Sampler uses: nxt's, which reads the pose through this kind's read_truth."""

    def read(self) -> tuple:
        _, pose = read_truth(self._host)
        half = pose[2] / 2
        return tuple(pose), 0.0, (math.cos(half), 0.0, 0.0, math.sin(half)), None


def _answers(host: Ev3Host) -> bool:
    try:
        _call(host.gate, "robot.health", timeout=1.0)
        return True
    except (OSError, ValueError):
        return False


def stop(host: Ev3Host) -> None:
    """The gate our reset started, stopped: the pid file's process, only if it is the EV3 gate (a pid can be reused). SIGTERM takes the
    gate's own stop-the-motors path."""
    nxt._stop_pid(host.state / "lego-connect.pid", "lego-connect")        # first: it must not reconnect to a gate that is going away
    for path in host.connector_sockets.values():
        path.unlink(missing_ok=True)
    pid_file = host.state / "ev3-gate.pid"
    if not pid_file.exists():
        return
    pid = int(pid_file.read_text().strip() or 0)
    cmd = command_of(pid)
    if cmd and host.program.name in cmd:
        os.kill(pid, 15)
        for _ in range(100):
            if not command_of(pid):
                break
            time.sleep(0.1)
    pid_file.unlink(missing_ok=True)


def _command(host: Ev3Host, scene) -> list:
    python = host.project / ".venv" / "bin" / "python"
    if not python.exists():
        raise RuntimeError(f"{python} does not exist: run `uv sync --extra mujoco` in {host.project} (the host file's ev3_gate.project)")
    x, y, yaw = host.start
    ghost, _, gport = host.gate.rpartition(":")
    return [str(python), str(host.program), "--model", str(host.model), "--world", str(scene or host.scene), "--host", ghost, "--port", gport,
            "--truth-port", str(host.truth_port), "--start", str(x), str(y), str(math.degrees(yaw))]


def _at_start(host: Ev3Host) -> bool:
    try:
        _, pose = read_truth(host)
    except (OSError, ValueError, KeyError):
        return False
    return all(abs(a - b) <= t for a, b, t in zip(host.start[:2], pose[:2], POSE_TOL[:2])) and \
        abs(math.remainder(host.start[2] - pose[2], math.tau)) <= POSE_TOL[2]


def _start_connector(host: Ev3Host, cmd: list) -> None:
    """lego-connect started after the gate (the NXT's, nxt._start_connector, but a failure stops this kind's processes), returned when both its sockets
    answer and `robot.state` has the gate's first state."""
    log = open(host.state / "lego-connect.log", "w")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (host.state / "lego-connect.pid").write_text(str(proc.pid))
    deadline = time.monotonic() + nxt.SETTLE_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            stop(host)
            raise RuntimeError(f"lego-connect exited ({proc.returncode}) on start:\n{(host.state / 'lego-connect.log').read_text()[-800:]}")
        if nxt._connector_ready(host):
            return
        time.sleep(0.1)
    tail = (host.state / "lego-connect.log").read_text()[-800:]
    stop(host)
    raise RuntimeError(f"lego-connect did not answer on {host.connector_sockets['robot']} within {nxt.SETTLE_S:.0f} s:\n{tail}")


def reset(host: Ev3Host, scene=None) -> None:
    """The gate restarted on the simulator at the host's start pose; `scene` (a scene.json path) replaces the host's for this start. Returns
    when it answers and its truth reads the start pose and, for a host with a connector block, when lego-connect, started after it, answers on
    the robot and depth sockets and has the gate's first state. Raises if it does not."""
    cmd = _command(host, scene)
    connector = nxt._connector_command(host)
    stop(host)
    if _answers(host):
        raise RuntimeError(f"something already answers at {host.gate} that this reset did not start: stop it first")
    host.state.mkdir(parents=True, exist_ok=True)
    log = open(host.state / "ev3-gate.log", "w")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (host.state / "ev3-gate.pid").write_text(str(proc.pid))
    deadline = time.monotonic() + SETTLE_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the EV3 gate exited ({proc.returncode}) on start:\n{(host.state / 'ev3-gate.log').read_text()[-800:]}")
        if _at_start(host):
            if connector is not None:
                _start_connector(host, connector)
            return
        time.sleep(0.1)
    stop(host)
    raise RuntimeError(f"the EV3 gate did not settle at {host.start} within {SETTLE_S:.0f} s ({host.gate})")


def down(host: Ev3Host, scene=None) -> None:
    stop(host)


def address(host: Ev3Host) -> tuple:
    """Where the truth is served: the truth port, which the referee counts connections to (the gate's is not it)."""
    return host.gate.rpartition(":")[0], host.truth_port


world = nxt.world
contacts = nxt.contacts
socket_of = nxt.socket_of
__all__ = ["ENGINE", "Truth", "address", "contacts", "down", "parse", "read_truth", "reset", "socket_of", "stop", "world"]
