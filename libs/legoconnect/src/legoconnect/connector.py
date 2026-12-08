"""The LEGO connector (RFC-0038 section 3.4): a process in front of one LEGO gate (nxt-web's gate socket, JSON-RPC over TCP) that
serves the navigator what it speaks to robotd and to a gate, on a Unix socket: `hello`, `gate.*`, `robot.move {vx, vyaw}`,
`robot.stop`, `robot.health`, `robot.state` and the `robot.subscribe` stream of states (state.py).

Each client of the socket gets its own connection to the gate, under the client's own name, so the lease is the client's: the gate
grants it to the navigator at `gate.acquire`, renews it at each `robot.move`, and ends it, with a stop, when the navigator's
connection closes. The connector holds nothing for the navigator and sends nothing on its own: like lab-gate it never resends a
command and never holds the last one, so a navigator that goes quiet is stopped by the gate's own deadman. The one connection of
its own reads the gate's state; it takes no lease.

Standard library, the lab's JSON-RPC table (runfile.jsonrpc) and the gate's protocol (robotgate)."""

import json
import socket
import socketserver
import threading
import time
from pathlib import Path

from robotgate import PROTOCOL, ProtocolError, check_protocol
from runfile import jsonrpc

from .settings import Settings, to_tracks
from .state import NoTachos, StateBuilder, range_frame

NAME = "lego-connector"
POLL_HZ = 20.0
RECONNECT_S = 0.5
CALL_TIMEOUT_S = 5.0
PASSED = ("gate.who", "gate.acquire", "gate.takeover", "gate.keepalive", "gate.release", "robot.stop", "robot.health")


class Remote(Exception):
    """The gate answered with an error object; it goes back to the client as it came (the gate's -32000 and its data)."""

    def __init__(self, error: dict):
        super().__init__(str(error))
        self.error = error

    def to_rpc(self) -> dict:
        return self.error


class GateLink:
    """One connection to the gate's TCP socket: `hello {client}` answered and its protocol checked, then one request at a time."""

    def __init__(self, address: tuple, client: str):
        self.address, self.client = address, client
        self._lock = threading.Lock()
        self._id = 0
        self._sock = socket.create_connection(address, timeout=CALL_TIMEOUT_S)
        self._f = self._sock.makefile("rw")
        try:
            check_protocol(self.call("hello", {"client": client}))
        except BaseException:
            self.close()
            raise

    def call(self, method: str, params: dict | None = None):
        with self._lock:
            self._id += 1
            req = {"jsonrpc": "2.0", "id": self._id, "method": method, **({"params": params} if params is not None else {})}
            self._f.write(json.dumps(req) + "\n")
            self._f.flush()
            while True:
                line = self._f.readline()
                if not line:
                    raise ConnectionError(f"{method}: the gate closed the connection before it answered")
                msg = json.loads(line)
                if msg.get("id") == self._id:
                    break
        if "error" in msg:
            raise Remote(msg["error"])
        return msg.get("result", {})

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


class Hub:
    """The gate's state, read on its own connection and turned into the connector's (state.py); the clients' subscriptions wait on it.
    A gate that goes away is reconnected to, and each return is a new epoch: its tachos start again."""

    def __init__(self, address: tuple, settings: Settings, poll_hz: float = POLL_HZ, clock=time.time_ns):
        self.address, self.poll_s, self._clock = address, 1.0 / poll_hz, clock
        self.builder = StateBuilder(settings)
        self.cond = threading.Condition()
        self.seq, self.latest, self.error = 0, None, None
        self.range_frame = None          # the newest range frame, published with the state of the same seq; None: no ranger on the gate
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="lego-connector-state", daemon=True)

    def start(self) -> "Hub":
        self._thread.start()
        return self

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def close(self) -> None:
        self._stop.set()
        with self.cond:
            self.cond.notify_all()

    def _publish(self, state: dict | None, error: str | None, gate: dict | None = None) -> None:
        with self.cond:
            self.error = error
            if state is not None:
                self.seq, self.latest = self.seq + 1, state
                self.range_frame = range_frame(gate, state["t_ns"], self.seq) if gate is not None else None
            self.cond.notify_all()

    def _run(self) -> None:
        link, seen = None, False
        while not self._stop.is_set():
            try:
                if link is None:
                    link = GateLink(self.address, NAME)
                    if seen:
                        self.builder.new_epoch()
                    seen = True
                gate = link.call("robot.state")
                if gate.get("connected") is False:
                    self._publish(None, f"the gate has no robot behind it: {gate.get('error')}")
                else:
                    self._publish(self.builder.build(gate, self._clock()), None, gate)
            except NoTachos as exc:
                self._publish(None, str(exc))
            except (OSError, ConnectionError, ValueError, Remote, ProtocolError) as exc:
                if link is not None:
                    link.close()
                link = None
                self._publish(None, f"{type(exc).__name__}: {exc}")
                self._stop.wait(RECONNECT_S)
                continue
            self._stop.wait(self.poll_s)
        if link is not None:
            link.close()

    def wait_newer(self, seq: int, timeout: float) -> tuple:
        """(seq, state) newer than `seq`, or (seq, None) after `timeout`."""
        with self.cond:
            self.cond.wait_for(lambda: self.seq > seq or self._stop.is_set(), timeout)
            return (self.seq, self.latest) if self.seq > seq else (seq, None)

    def wait_range(self, seq: int, timeout: float) -> tuple:
        """(seq, frame) newer than `seq`, or (seq, None) after `timeout` or when the gate has no ranger."""
        with self.cond:
            self.cond.wait_for(lambda: self.seq > seq or self._stop.is_set(), timeout)
            return (self.seq, self.range_frame) if self.seq > seq else (seq, None)


class _Client(socketserver.StreamRequestHandler):
    """One client of the connector's socket: its own gate connection, opened by its first call that needs one."""

    server: "Server"

    def setup(self) -> None:
        super().setup()
        self._wlock = threading.Lock()
        self._link: GateLink | None = None
        self._name = f"anonymous-{self.server.next_client()}"
        self._closed = threading.Event()
        self._starting = None        # the hz of a subscription just answered: its stream starts once the answer is sent

    def send(self, msg: dict) -> None:
        data = (json.dumps(msg) + "\n").encode()
        with self._wlock:
            self.wfile.write(data)
            self.wfile.flush()

    def link(self) -> GateLink:
        if self._link is None:
            self._link = GateLink(self.server.address, self._name)
        return self._link

    def gate(self, method: str, params: dict | None = None):
        """A call on this client's gate connection. A connection the gate closed is the client's lease gone with it (the gate ends a
        lease with its connection): the client is told in the gate's own words, and the next call opens a new one."""
        try:
            return self.link().call(method, params)
        except (OSError, ConnectionError) as exc:
            if self._link is not None:
                self._link.close()
            self._link = None
            raise Remote({"code": -32000, "message": f"the gate connection closed: {exc}",
                          "data": {"gate": "upstream", "protocol": PROTOCOL}}) from None

    def call(self, method: str, params: dict):
        if method == "hello":
            name = params.get("client")
            if isinstance(name, str) and name.strip():
                self._name = name.strip()
            return {"name": NAME, "version": "0.1.0", "protocol": PROTOCOL}
        if method == "robot.move":
            left, right = to_tracks(self.server.settings, params.get("vx", 0.0), params.get("vyaw", 0.0))
            self.gate("robot.move", {"left": left, "right": right})
            return {"ok": True}
        if method == "robot.state":
            seq, state = self.server.hub.wait_newer(-1, 0.0)
            if state is None:
                raise Remote({"code": -32000, "message": self.server.hub.error or "no state yet",
                              "data": {"gate": "upstream", "protocol": PROTOCOL}})
            return state
        if method in PASSED:
            return self.gate(method, params or None)
        raise jsonrpc.UnknownMethod(method)

    def handle(self) -> None:
        try:
            for line in self.rfile:
                line = line.strip()
                if not line:
                    continue
                reply = jsonrpc.answer(line, self.subscribe_or_call)
                if reply is not None:
                    self.send(reply)
                    if self._starting is not None and "result" in reply:
                        threading.Thread(target=self._stream, args=(self._starting,), daemon=True).start()
                    self._starting = None
        except (OSError, ValueError):
            pass
        finally:
            self._closed.set()
            if self._link is not None:
                self._link.close()      # the gate ends the client's lease, with a stop, when its connection closes

    def subscribe_or_call(self, method: str, params: dict):
        if method != "robot.subscribe":
            return self.call(method, params)
        hz = params.get("hz", 10)
        if isinstance(hz, bool) or not isinstance(hz, int) or hz < 1:
            raise Remote({"code": -32000, "message": "robot.subscribe hz must be a whole number, 1 or more",
                          "data": {"gate": "bad_hz", "protocol": PROTOCOL}})
        self._starting = hz
        return {"ok": True}

    def _stream(self, hz: int) -> None:
        """robot.state notifications at most `hz` a second, each the hub's newest state; none while the gate is lost (a gap, not a
        repeat: the navigator's staleness watchdog sees the gap)."""
        hub, seq, next_at = self.server.hub, 0, 0.0
        while not self._closed.is_set() and not hub.stopped:
            seq, state = hub.wait_newer(seq, 0.5)
            if state is None:
                continue
            pause = next_at - time.monotonic()
            if pause > 0:
                self._closed.wait(pause)
            next_at = time.monotonic() + 1.0 / hz
            try:
                self.send({"jsonrpc": "2.0", "method": "robot.state", "params": state})
            except OSError:
                return


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, address: tuple, settings: Settings, hub: Hub):
        path = Path(path)
        if path.is_socket():
            path.unlink()
        self.address, self.settings, self.hub = address, settings, hub
        self._n, self._n_lock = 0, threading.Lock()
        super().__init__(str(path), _Client)

    def next_client(self) -> int:
        with self._n_lock:
            self._n += 1
            return self._n


class _RangeClient(socketserver.StreamRequestHandler):
    """One client of the depth socket: `hello`, then `range.stream`, answered `{ok: true}` and followed by `range.frame` notifications
    {t_ns, range_m, seq}, the same shape of exchange as the duck's `tof.stream` / `tof.frame`; one frame per gate sample."""

    server: "RangeServer"

    def handle(self) -> None:
        wlock, closed = threading.Lock(), threading.Event()

        def send(msg: dict) -> None:
            with wlock:
                self.wfile.write((json.dumps(msg) + "\n").encode())
                self.wfile.flush()

        def stream() -> None:
            hub, seq = self.server.hub, 0
            while not closed.is_set() and not hub.stopped:
                seq, frame = hub.wait_range(seq, 0.5)
                if frame is None:
                    continue
                try:
                    send({"jsonrpc": "2.0", "method": "range.frame", "params": frame})
                except OSError:
                    return

        starting = []

        def call(method: str, params: dict):
            if method == "hello":
                return {"name": NAME, "version": "0.1.0", "protocol": PROTOCOL}
            if method == "range.stream":
                starting.append(True)
                return {"ok": True}
            raise jsonrpc.UnknownMethod(method)

        try:
            for line in self.rfile:
                line = line.strip()
                if not line:
                    continue
                reply = jsonrpc.answer(line, call)
                if reply is not None:
                    send(reply)
                    if starting and "result" in reply:
                        starting.clear()
                        threading.Thread(target=stream, daemon=True).start()
        except (OSError, ValueError):
            pass
        finally:
            closed.set()


class RangeServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The navigator's depth socket (`sockets["depth"]`): the hub's range frames."""
    daemon_threads = True

    def __init__(self, path: Path, hub: Hub):
        path = Path(path)
        if path.is_socket():
            path.unlink()
        self.hub = hub
        super().__init__(str(path), _RangeClient)


def serve_range(path: Path, hub: Hub) -> RangeServer:
    """The depth socket on the hub `serve` returned, its loop on a daemon thread; `shutdown()` and `server_close()` end it."""
    server = RangeServer(path, hub)
    threading.Thread(target=server.serve_forever, name="lego-connector-range", daemon=True).start()
    return server


def serve(path: Path, address: tuple, settings: Settings, poll_hz: float = POLL_HZ) -> tuple:
    """(server, hub), both running: the server's loop on a daemon thread. `server.shutdown()`, `server.server_close()` and
    `hub.close()` end them."""
    hub = Hub(address, settings, poll_hz).start()
    server = Server(path, address, settings, hub)
    threading.Thread(target=server.serve_forever, name="lego-connector", daemon=True).start()
    return server, hub
