"""JSON-RPC 2.0 over a unix socket, newline framed (RFC-0003): the runner's client for a payload, a navigator API, a robot's
socket or a gate. The client is runfile's (runfile.jsonrpc.Client, RFC-0033 question 4), one for the runner, the duck's navigator
and a payload; this is its gate-aware form: the first message is hello {client} read by robotgate.check_protocol, and a lease
refusal is robotgate's LeaseLost. The runner imports no robot's package (RFC-0022)."""

from pathlib import Path

from robotgate import GATE_LEASE_CODES, LeaseLost, check_protocol, lease_lost
from runfile import jsonrpc

__all__ = ["GATE_LEASE_CODES", "LeaseLost", "Rpc"]


class Rpc(jsonrpc.Client):
    """Request/response on one socket. Not for streams. With `client`, the first message is hello {client} (the name a gate
    knows this connection by); the robot's own socket has no gate and never needs it."""

    def __init__(self, path: Path, timeout: float = 5.0, client: str | None = None):
        super().__init__(path, timeout, hello={"client": client} if client else None, check_hello=check_protocol, errors=lease_lost)
