"""nxt-web's gate socket (RFC-0033 gap 4, RFC-0003 §2.1, RFC-0017): the robot's interface as JSON-RPC 2.0, one object per line, over
TCP, in the gate's protocol (`robotgate.PROTOCOL`). The HTTP API stays beside it for nxt-web's own page; both front the same
Controller, so there is one lock, one deadman and one STOP, and a lease taken over one transport refuses the other.

A lease belongs to the connection that acquired it and ends with it (RFC-0017 §3.4): the connection holds the lock's session id, as the
HTTP client does, so the rules are the lock's own. Replies and errors are the lab's one table (`runfile.jsonrpc`); a refusal the lock
means is -32000 with `data {gate: <code>, protocol}`, as robotgate's GateError says it.

| method | lease | answers |
| --- | --- | --- |
| `hello {client}` | no | `{name, version, protocol}` |
| `gate.who` | no | `{protocol, holder, lease_id, since?, expires_in_s?}` |
| `gate.acquire`, `gate.takeover` | | `{protocol, lease_id, expires_in_s}` |
| `gate.keepalive` | yes | the same |
| `gate.release` | yes | `{protocol, ok}` |
| `robot.move {left, right}` | yes | `{ok}`: the tracks in percent, -100 to 100 |
| `robot.stop` | no | `{ok, confirmed, errors}` |
| `robot.state` | no | what `/api/status` gives |
| `robot.health` | no | `{ok, error, battery_mv, link, link_detail}` |
| `robot.record.start`, `robot.record.stop` | no | `{ok, recording, already?}` |
| `robot.diagnostics` | no | what `/api/diagnostics` gives |"""

import json
import socketserver
import threading
from importlib import metadata

from robotgate import PROTOCOL, GateError
from runfile.jsonrpc import UnknownMethod, answer

from nxt_lab.lock import LockError

NAME = "nxt-web"
UNNAMED = "unnamed client"      # the HTTP API's name for a STOP that says none


def _version() -> str:
    try:
        return metadata.version("nxt-lab")
    except metadata.PackageNotFoundError:
        return "0"


class _Conn:
    def __init__(self):
        self.client: str | None = None
        self.session: str | None = None     # the lock's session of this connection's last lease, kept after it ended so the reason can be said

    @property
    def name(self) -> str:
        return self.client or UNNAMED


class Gate:
    """The methods, over a Controller. One per server; `call` is what `runfile.jsonrpc.answer` runs for a connection."""

    def __init__(self, controller):
        self.c = controller

    def call(self, conn: _Conn, method: str, params: dict):
        if not isinstance(params, dict):
            raise ValueError("params must be an object")
        c = self.c
        if method == "hello":
            name = params.get("client")
            if isinstance(name, str) and name.strip():
                conn.client = name.strip()
            return {"name": NAME, "version": _version(), "protocol": PROTOCOL}
        if method.startswith("gate."):
            return {"protocol": PROTOCOL, **self._gate(conn, method, params)}
        try:
            if method == "robot.move":
                c.lock.check(conn.session, method)
                c.drive(int(params.get("left", 0)), int(params.get("right", 0)))
                return {"ok": True}
            if method == "robot.stop":
                return self._stop(conn)
            if method == "robot.state":
                return c.status()
            if method == "robot.health":
                st = c.status()
                return {"ok": bool(st["connected"]), "error": st.get("error"), "battery_mv": st.get("battery_mv"),
                        "link": st.get("link"), "link_detail": st.get("link_detail")}
            if method == "robot.record.start":
                already = c.recorder.recording is not None       # whoever started it stops it: Mission Control only ends its own
                name = c.recorder.start()["name"]
                c.event("record start")
                return {"ok": True, "already": already, "recording": name}
            if method == "robot.record.stop":
                done = c.recorder.stop()
                c.event("record stop")
                return {"ok": True, "recording": done and done["name"]}
            if method == "robot.diagnostics":
                return c.diagnostics()
        except LockError as exc:
            raise GateError(exc.code, str(exc), **exc.data) from None
        raise UnknownMethod(method)

    def _gate(self, conn: _Conn, method: str, params: dict) -> dict:
        lock = self.c.lock
        action = method.removeprefix("gate.")
        try:
            if method == "gate.who":
                return lock.who()
            if method in ("gate.acquire", "gate.takeover"):
                got = lock.takeover(conn.name) if method == "gate.takeover" else lock.acquire(conn.name)
                conn.session = got["session"]
                self.c.event("lock", action=action, client=conn.name)
                return {"lease_id": got["lease_id"], "expires_in_s": got["expires_in_s"]}
            if method == "gate.keepalive":
                return lock.keepalive(conn.session)
            if method == "gate.release":
                lock.release(conn.session)
                self.c.event("lock", action=action, client=conn.name)
                return {"ok": True}
        except LockError as exc:
            if action not in ("who", "keepalive"):
                self.c.event("lock", ok=False, error=str(exc), lock=exc.code, action=action, client=conn.name)
            raise GateError(exc.code, str(exc), **exc.data) from None
        raise UnknownMethod(method)

    def _stop(self, conn: _Conn) -> dict:
        """STOP is never refused: it ends the lease, and a brick that does not answer is `confirmed: false` with the reason."""
        errors = []
        try:
            self.c.stop(conn.name)
        except Exception as exc:                                   # noqa: BLE001 - the lease is ended; say what the brick did
            errors.append(f"{type(exc).__name__}: {exc}")
        self.c.event("stop", ok=not errors, client=conn.name, **({"error": errors[0]} if errors else {}))
        return {"ok": True, "confirmed": not errors, "errors": errors}


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        conn = _Conn()
        try:
            for line in self.rfile:
                line = line.strip()
                if line:
                    reply = answer(line, lambda method, params: self.server.gate.call(conn, method, params))
                    self.wfile.write((json.dumps(reply) + "\n").encode())
        except (OSError, ValueError):
            pass
        finally:
            self.server.gate.c.lock.disconnect(conn.session)


class GateServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host: str, port: int):
        """Binds now, so a port in use stops nxt-web before it touches the brick; `attach` gives it the Controller it fronts."""
        super().__init__((host, port), _Handler)
        self.gate: Gate | None = None

    def attach(self, controller) -> None:
        self.gate = Gate(controller)

    def serve_in_background(self) -> threading.Thread:
        thread = threading.Thread(target=self.serve_forever, name="gate-socket", daemon=True)
        thread.start()
        return thread
