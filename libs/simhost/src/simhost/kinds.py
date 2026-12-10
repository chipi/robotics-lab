"""The host kinds: per kind, how its host file is read, what world file it writes for a lab scene, how it is reset, whether and where
it has a truth, what its truth reader is, what contact source it has, where its simulator's source is, which sockets it names, and which sensor kinds it
simulates. A table of functions; nothing more is generalised
(docs/wip/NXT-D0.md §1: two kinds do not yet show what a base class would hold, and RFC-0028 writes the contract from what these two
have in common)."""

from __future__ import annotations

import dataclasses
import urllib.parse
from dataclasses import dataclass
from typing import Callable

from simhost import host as H
from simhost import contactsource, duckworld, ev3, nxt, simulator
from simhost.truth import Body


@dataclass(frozen=True)
class Kind:
    parse: Callable          # (dict, source path) -> the kind's host
    world: Callable          # (host, scene, out) -> the path reset takes: a lab scene's world file, written under `out` if the kind writes one
    reset: Callable          # (host, scene) -> None, when the simulator stands at the start (scene optional where it has a default)
    down: Callable           # (host, scene) -> None
    has_truth: Callable      # (host) -> bool: the host reads a truth (a real robot's host file has none)
    truth_address: Callable  # (host) -> (host, port) the truth is served at, or None when has_truth is false
    truth: Callable          # (host) -> a reader with read() -> (pose, z, quat, sim_time) and close()
    contacts: Callable       # (host, sampler, obstacles, floors, checker) -> a contactsource.Source, or None: the host has no contact source
    checkout: Callable       # (host) -> the simulator's source checkout (a run's build records its commit), or None
    socket: Callable         # (host, name) -> the Path of the robot's Unix socket of that name (robot, depth, map, gate, camera), or None: the kind has none
    simulates: tuple         # sensor kinds the simulator makes readings for (RFC-0025 §3.9); recorded, not yet enforced
    engine: str | None = None   # the physics the simulator runs on, where a kind has a choice (the NXT's: kinematic or mujoco); None: one only
    gate_is_robot: bool = False  # the kind has no `gate` socket because its robot socket is the gate: the LEGO connector relays `gate.*` on it (the NXT's)


def _duck_address(host):
    # Body's own default: Pollen's body server listens on loopback only
    return None if host.truth_port is None else ("127.0.0.1", host.truth_port)


def _nxt_address(host):
    return urllib.parse.urlsplit(host.url).hostname, host.truth_port


KINDS = {
    "pollen-duck-sim": Kind(H.parse_duck, duckworld.world, simulator.reset, simulator.down, lambda host: host.truth_port is not None,
                            _duck_address, lambda host: Body(_duck_address(host)), contactsource.duck, lambda host: host.microduck_rl,
                            lambda host, name: host.sockets.get(name), ("tof8x8", "camera")),
    "nxt-kinematic-sim": Kind(nxt.parse, nxt.world, nxt.reset, nxt.down, lambda host: True, _nxt_address, nxt.Truth, nxt.contacts,
                              lambda host: None, nxt.socket_of, ("range",), nxt.ENGINES["nxt-kinematic-sim"], gate_is_robot=True),
}
KINDS["nxt-mujoco-sim"] = dataclasses.replace(KINDS["nxt-kinematic-sim"], engine=nxt.ENGINES["nxt-mujoco-sim"])      # the same contract; only the engine differs
KINDS["ev3-mujoco-sim"] = Kind(ev3.parse, ev3.world, ev3.reset, ev3.down, lambda host: True, ev3.address, ev3.Truth, ev3.contacts, lambda host: None,
                               ev3.socket_of, ("range", "gyro"), ev3.ENGINE, gate_is_robot=True)


def world(host, scene, out=None):
    """The path the host's reset takes for a lab scene: the duck's scene.xml, written under `out` (default: the host's own scenarios
    folder); the NXT's, the scene's own scene.json, nothing written. `scene` is read by shape (each kind says which, in its module)."""
    return KINDS[host.kind].world(host, scene, out)


def reset(host, *scene) -> None:
    """The host's simulator at its start. `scene` is the kind's own (the duck's: a scene name or path, default
    apartment_backlash; the NXT's: a scene.json path, default the host's)."""
    KINDS[host.kind].reset(host, *scene)


def down(host, *scene) -> None:
    KINDS[host.kind].down(host, *scene)


def has_truth(host) -> bool:
    """Whether the host's simulator has a truth to read: a duck host file with `truth_port: null` is a real robot's, with none."""
    return KINDS[host.kind].has_truth(host)


def truth_address(host) -> tuple | None:
    """(host, port) of the host's truth, or None when it has none: what a caller connects to, or counts connections to."""
    return KINDS[host.kind].truth_address(host)


def contacts(host, sampler, obstacles=(), floors=(), checker=None):
    """The host's contact source for a run, or None when it has none (a duck host with neither the simulator's touches nor a checker: its
    runs get no verdict). `sampler` is the run's started truth sampler (it knows whether the body server has the touches op, and its
    period); `obstacles` and `floors` the scene's geom names; `checker` the robot's checker script, which the runner knows and the host
    does not. The source says its `by`, its `step_s`, and the checker's `command`; labrunner.contact reads what it found."""
    return KINDS[host.kind].contacts(host, sampler, obstacles, floors, checker)


def truth_reader(host):
    """A reader of the host's truth, `read()` -> (pose, z, quat, sim_time) and `close()`: the duck's is its body server's connection (which also
    has `pose()`, `height`, `joints` and `touches()`), the NXT's a read of nxt-web. The caller closes it; a read that fails raises OSError or
    ValueError. A host with no truth is refused (ValueError), not connected to."""
    if not has_truth(host):
        raise ValueError(f"{host.source}: this host has no truth: no reader")
    return KINDS[host.kind].truth(host)


def checkout(host):
    """The simulator's source checkout, whose commit a run's build records (runfile.build), or None when the kind has none to name."""
    return KINDS[host.kind].checkout(host)


def socket(host, name):
    """The Unix socket of the host's robot called `name` (robot, depth, map, gate, camera), or None when the kind has no such socket (the
    NXT's has robot and depth only, the LEGO connector's, and only with a connector block in its host file; its gate is TCP, through its
    connections; the EV3's has none). What a caller that can do without it asks: no camera, no zero move."""
    return KINDS[host.kind].socket(host, name)


def gate(host):
    """The Unix socket a navigator takes the robot's lease at: the host's `gate` socket; for a kind whose robot socket is the gate (the NXT's:
    lego-connect relays `gate.*` and the robot protocol on it, RFC-0038 step 9) that `robot` socket; None when the host has neither. A kind
    that has a gate and none named is not given its `robot` socket, which for the duck is robotd's, a robot with no lease."""
    path = socket(host, "gate")
    if path is None and KINDS[host.kind].gate_is_robot:
        return socket(host, "robot")
    return path


def require_socket(host, name):
    """`socket(host, name)` for a caller that cannot do without it: a HostError naming the file, the kind and the socket, not a None."""
    path = socket(host, name)
    if path is None:
        raise H.HostError(f"{host.source}: a {host.kind} host has no {name!r} socket")
    return path
