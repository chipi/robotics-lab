"""JSON-RPC 2.0 over the robot's Unix sockets (RFC-0003): robotd and mapd for the duck, a connector's for a LEGO robot (RFC-0038 section
3.4). The same code drives the simulator (the host file's sockets, RFC-0021) and, through ssh-forwarded sockets, the real duck
(RFC-0002 §3.3). The client and the stream are runfile's (runfile.jsonrpc, RFC-0033 question 4), one for the runner, this navigator
and a payload; this module is their gate-aware form and `odom_pose`. It was the duck's `duck_lab.nav.client` until RFC-0038 step 6b."""

from pathlib import Path

from robotgate import GATE_LEASE_CODES, LeaseLost, check_protocol, lease_lost
from runfile import jsonrpc

__all__ = ["GATE_LEASE_CODES", "LeaseLost", "Rpc", "StateStream", "odom_pose"]


class Rpc(jsonrpc.Client):
    """Request/response on one socket. Not for streams. With `client`, the first message is hello {client} (the name a gate
    knows this connection by); the robot's own socket has no gate and never needs it."""

    def __init__(self, path: Path, timeout: float = 5.0, client: str | None = None):
        super().__init__(path, timeout, hello={"client": client} if client else None, check_hello=check_protocol, errors=lease_lost)


class StateStream(jsonrpc.Stream):
    """robot.subscribe in a thread; keeps the latest robot.state and calls on_state for each."""

    def __init__(self, path: Path, hz: int = 20, on_state=None, client: str | None = None):
        super().__init__(path, "robot.subscribe", {"hz": hz}, "robot.state", on_state, hello={"client": client} if client else None)


def odom_pose(state: dict) -> tuple:
    o = state["odom"]
    return o["position"][0], o["position"][1], o["yaw"]
