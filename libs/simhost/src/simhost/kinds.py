"""The host kinds: per kind, how its host file is read, what world file it writes for a lab scene, how it is reset, whether and where
it has a truth, what its truth reader is, and which sensor kinds it simulates. A table of functions; nothing more is generalised
(docs/wip/NXT-D0.md §1: two kinds do not yet show what a base class would hold, and RFC-0028 writes the contract from what these two
have in common)."""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from typing import Callable

from simhost import host as H
from simhost import duckworld, nxt, simulator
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
    simulates: tuple         # sensor kinds the simulator makes readings for (RFC-0025 §3.9); recorded, not yet enforced


def _duck_address(host):
    # Body's own default: Pollen's body server listens on loopback only
    return None if host.truth_port is None else ("127.0.0.1", host.truth_port)


def _nxt_address(host):
    return urllib.parse.urlsplit(host.url).hostname, host.truth_port


KINDS = {
    "pollen-duck-sim": Kind(H.parse_duck, duckworld.world, simulator.reset, simulator.down, lambda host: host.truth_port is not None,
                            _duck_address, lambda host: Body(_duck_address(host)), ("tof8x8", "camera")),
    "nxt-kinematic-sim": Kind(H.parse_nxt, nxt.world, nxt.reset, nxt.down, lambda host: True, _nxt_address, nxt.Truth, ("range",)),
}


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
