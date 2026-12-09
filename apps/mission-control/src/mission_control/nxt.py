"""The NXT (RFC-0014 §3.7, step 4; RFC-0033 gap 4): Mission Control's adapter over nxt-web's gate socket.

nxt-web is the only process on the brick's link (USB or Bluetooth), so it is the robot's gate (RFC-0017 §3.2): its exclusive lock,
its STOP and its takeover list are the robot's, and Mission Control keeps no second copy. It serves the gate protocol as JSON-RPC 2.0
over TCP (nxt_lab/gate.py) beside its HTTP API, which is for its own page. `NxtGate` gives the robot runtime the interface of an
in-process gate (open, close, handle, who, tick), as the duck's `RemoteGate` does: one connection to nxt-web per Mission Control
client, the lease its own and ended with it, `hello {client}` checked with `check_protocol`. nxt-web does not push a lost lease, so
`who()`, which the runtime calls at every poll, looks for a connection whose lease is gone and tells that client.

The NXT has no pose and no map of its own: its state is the tracks and the battery. A robot file that points at the registered NXT takes
the profile's `capabilities.navigator` and so a navigator: the core's, behind lab-nav-server (RFC-0038 step 10), reached by the duck's
client at `navigator` (the robot file's adapter block, else the installation's `robots.<robot>.navigator`, else 127.0.0.1:8061). The old
robot file that holds the robot itself declares none, and a goal for it is refused for lack of a navigator. Mission Control reaches the
brick only through nxt-web; never through a device."""

import socket
import threading
import time

from robotgate import PROTOCOL, GateError, ProtocolError
from runfile import installation

from .battery import BatteryRule
from .duck import CALL_TIMEOUT_S, DuckNavigatorClient, _Wire
from .errors import ApiError

GATE_NAME = "mission-control"
DEFAULT_GATE = "127.0.0.1:8001"      # nxt-web's own default (--gate-host, --gate-port)
DEFAULT_NAVIGATOR = "127.0.0.1:8061"      # lab-nav-server's own default (--listen), the duck's too
FULL = 100          # nxt-web drives the tracks in percent, -100 to 100
BATTERY_EMPTY_MV, BATTERY_FULL_MV = 6000, 8400      # 0 % and 100 %: where the brick gives up, and a charged rechargeable pack; fresh alkalines read above


class _NxtWire(_Wire):
    """One TCP connection to nxt-web's gate socket: the duck's wire (hello, requests answered by id, the check of the gate's protocol)
    over TCP instead of a Unix socket. `address` is (host, port)."""

    @staticmethod
    def _open(address) -> socket.socket:
        sock = socket.create_connection(address, timeout=CALL_TIMEOUT_S)
        sock.settimeout(None)
        return sock


class _Conn:
    def __init__(self, client: str, notify):
        self.client, self.notify = client, notify
        self.wire: _NxtWire | None = None       # opened by the connection's first call: nxt-web may be down when Mission Control starts
        self.holding = False                    # this connection took a lease that nobody has said is gone
        self.lease_id = None


def _clamp(v: float) -> int:
    return int(round(max(-FULL, min(FULL, v))))


class NxtGate:
    """The interface RobotRuntime uses of a gate, over nxt-web's gate socket."""

    remote = True

    def __init__(self, address: tuple, link, adapter: "NxtAdapter"):
        self.address, self.link, self.adapter = address, link, adapter
        self._conns: dict = {}
        self._next = 0
        self._lock = threading.Lock()
        # the recording nxt-web is making for a drive session of ours (a format 2 run, ADR-0013): started with the first session that
        # holds the robot, stopped with the last. One that was already running (Record pressed on nxt-web's page) is not ours to stop.
        self.recorded: str | None = None
        self.record_error: str | None = None
        self._rec_lock = threading.Lock()

    # --- connections: a client of Mission Control is a connection here and a connection at nxt-web, where its lease lives ----------

    def open(self, client: str, notify=None) -> int:
        with self._lock:
            self._next += 1
            self._conns[self._next] = _Conn(client, notify)
            return self._next

    def close(self, cid: int) -> None:
        """Closing the connection frees the robot if it held it: nxt-web ends a lease with its connection (RFC-0017 §3.4)."""
        with self._lock:
            conn = self._conns.pop(cid, None)
        if conn is not None and conn.wire is not None:
            conn.wire.close()

    def tick(self) -> None:
        pass

    def _holding(self) -> bool:
        return any(c.holding for c in list(self._conns.values()))

    def _wire(self, conn: _Conn, even_if_lease_lost: bool = False) -> _NxtWire:
        """The connection's wire, opened on first use. A connection that held a lease and whose wire closed has lost it with the
        wire: its calls are refused as the gate refuses an ended lease, until `who` has told the client. STOP is never refused, so
        it opens a wire again."""
        wire = conn.wire
        if wire is not None and wire.alive:
            return wire
        if conn.holding and not even_if_lease_lost:
            raise GateError("lease_ended", f"your lease ended: the connection to {self.adapter.peer} closed; acquire again", reason="disconnected")
        conn.wire = self.adapter.connect(conn.client)
        return conn.wire

    def _record_start(self) -> None:
        """A drive session leaves a run. A failure costs the run, never the session: the error stays in `record_error`, which the
        robot's state shows."""
        with self._rec_lock:
            if self.recorded is not None:
                return
            try:
                reply = self.adapter.rpc("robot.record.start")
            except (OSError, RuntimeError, GateError) as exc:
                self.record_error = f"{type(exc).__name__}: {exc}"
                return
            self.record_error = None
            if not reply.get("already"):
                self.recorded = reply.get("recording")

    def _record_stop(self) -> None:
        """Ends our recording once no session of ours holds the robot (a release, a lease lost, a client gone)."""
        with self._rec_lock:
            if self.recorded is None or self._holding():
                return
            self.recorded = None
            try:
                self.adapter.rpc("robot.record.stop")
            except (OSError, RuntimeError, GateError) as exc:
                self.record_error = f"{type(exc).__name__}: {exc}"

    def _conn(self, cid: int) -> _Conn:
        conn = self._conns.get(cid)
        if conn is None:
            raise GateError("unknown_connection", "this connection is closed")
        return conn

    # --- the gate's methods -------------------------------------------------------------------------------------

    def handle(self, cid: int, method: str, params: dict | None = None):
        params = params or {}
        if method == "robot.state":
            return self.link.via(lambda m, p: self.adapter.state(), method, params)
        return self.link.via(lambda m, p: self._call(cid, m, p), method, params)

    def _call(self, cid: int, method: str, params: dict):
        conn = self._conn(cid)
        if method in ("gate.acquire", "gate.takeover"):
            reply = self._wire(conn, even_if_lease_lost=True).call(method)
            conn.holding, conn.lease_id = True, reply["lease_id"]
            self._record_start()
            return {"lease_id": reply["lease_id"], "expires_in_s": reply["expires_in_s"]}
        if method == "gate.release":
            if not conn.holding:
                raise GateError("not_holder", "this connection does not hold the robot")
            conn.holding = False
            try:
                if conn.wire is not None and conn.wire.alive:
                    conn.wire.call("gate.release")
            finally:
                self._record_stop()
            return {"ok": True}
        if method == "gate.keepalive":
            if not conn.holding:
                raise GateError("no_lease", "this connection does not hold the robot: acquire first")
            return self._wire(conn).call("gate.keepalive")
        if method == "gate.who":
            return self.adapter.rpc("gate.who")
        if method == "robot.move":
            left, right = self.adapter.tracks(params.get("vx", 0.0), params.get("vyaw", 0.0))
            self._wire(conn).call("robot.move", {"left": left, "right": right})
            return {"ok": True, "applied": [params.get("vx", 0.0), 0.0, params.get("vyaw", 0.0)]}
        if method == "robot.stop":
            try:
                reply = self._wire(conn, even_if_lease_lost=True).call("robot.stop")
            except ProtocolError:
                raise
            except RuntimeError as exc:         # nxt-web answered with an error of its own: STOP is never refused, say it was not confirmed
                return {"ok": True, "confirmed": False, "errors": [str(exc)]}
            return {"ok": True, "confirmed": reply.get("confirmed") is True, "errors": list(reply.get("errors") or [])}
        if method == "robot.health":
            return self.adapter.health()
        raise GateError("unknown_method", f"the NXT gate has no method {method}")

    def who(self) -> dict:
        """The lock's holder, from nxt-web. A connection of ours whose lease is no longer the current one is told (the lease_lost
        of the duck's gate), with nxt-web's own reason, which a keepalive on the ended lease returns."""
        try:
            who = self.link.via(lambda m, p: self.adapter.rpc("gate.who"), "gate.who", {})
        except OSError as exc:
            return {"protocol": PROTOCOL, "holder": None, "lease_id": None, "unreachable": str(exc)}
        for conn in list(self._conns.values()):
            wire = conn.wire
            gone = wire is None or not wire.alive
            if conn.holding and (gone or who.get("holder") is None or who.get("lease_id") != conn.lease_id):
                conn.holding = False
                reason = "disconnected" if gone else "lost"
                if not gone:
                    try:
                        wire.call("gate.keepalive")
                    except GateError as exc:
                        reason = exc.data.get("reason") or str(exc)
                    except (OSError, RuntimeError):
                        pass
                if conn.notify:
                    conn.notify("lease_lost", {"reason": reason})
        self._record_stop()
        return {"protocol": PROTOCOL, **who}


class NxtWatcher:
    """The NXT's alarms (RFC-0019's record, source "robot"), from each poll's state: a low battery, a lost link, a deadman stop, an
    obstacle stop. The runtime asks `update` after every poll and puts what it returns on the bus, where the page's fit verdict and
    the robot's `alarms` read them like the duck's. The NXT has no navigator, which is where the duck's alarms come from.

    One alarm of a name is not raised twice inside its gap: a held drive meets the same wall every 200 ms, and the battery sags under
    load. The low battery is battery.py's rule, raised again while it holds;
    the others fire on the change."""

    GAP_S = {"obstacle_stop": 10.0, "deadman_stop": 10.0, "link_lost": 10.0}

    def __init__(self):
        self._last: dict = {}
        self._flags = {"obstacle_stop": False, "deadman_stop": False}
        self.battery_rule = BatteryRule("nxt-web", "; the brick will stop driving soon")      # the one rule every robot gets (battery.py); the runtime reads its view
        self._was_online = False

    def _raise(self, name: str, severity: str, module: str, summary: str, now: float, **values) -> list:
        if name in self._last and now - self._last[name] < self.GAP_S[name]:
            return []
        self._last[name] = now
        return [{"anomaly": name, "severity": severity, "source": "robot", "module": module, "summary": summary, "values": values}]

    def update(self, status: dict | None, online: bool, now: float) -> list:
        out = []
        if self._was_online and not online:
            out += self._raise("link_lost", "major", "nxt-web", "the NXT stopped answering: nxt-web or the brick's link is gone; "
                               "the brick stops its tracks by itself when commands stop", now)
        self._was_online = online
        if status is None:
            return out
        flags = status.get("flags") or {}
        rng = ((status.get("sensors") or {}).get("ultrasonic") or {}).get("range_m")
        if flags.get("obstacle_stop") and not self._flags["obstacle_stop"]:
            out += self._raise("obstacle_stop", "minor", "robotd-lite", "the brick stopped the tracks: something is closer than 15 cm ahead"
                               + (f" ({rng * 100:.0f} cm)" if rng is not None else ""), now, range_m=rng)
        if flags.get("deadman_stop") and not self._flags["deadman_stop"]:
            out += self._raise("deadman_stop", "major", "robotd-lite", "the tracks stopped because no drive command arrived for 0.5 s", now)
        self._flags = {k: bool(flags.get(k)) for k in self._flags}
        out += self.battery_rule.update(status, now)
        return out


class NxtAdapter:
    """Robot file: {"type": "nxt-web", "gate": "127.0.0.1:8001", "full_speed_mps": 0.3, "full_turn_rps": 1.5}. `gate` is nxt-web's gate
    socket, host:port (its --gate-host and --gate-port; this default when neither the file nor the installation names one). The HTTP
    `url` this block named before RFC-0033 gap 4 is no longer read: a file that still has it is refused, saying so. `full_speed_mps` and
    `full_turn_rps` say what a full track command is: a forward speed of full_speed_mps is both tracks at 100, a turn of full_turn_rps is
    the tracks 50 apart each way. For a robot file that points at the registered NXT they are the profile's locomotion.cruise_mps and
    yaw_max_rad_s, and the address is the installation's `connections.nxt-gate`; a file that holds the robot itself, or an adapter block
    that names them, keeps its own. Else the factsheet's maximumSpeed and maximumAngularSpeed when the file has those; the NXT's
    speeds are not measured, so they are assumed values, and the factsheet's limits are left out."""

    peer = "nxt-web"        # what error messages call the process behind the gate socket (the EV3's adapter says its own)

    def __init__(self, cfg, clock=time.monotonic):
        from .robots import ConfigError

        options = cfg.adapter
        limits = cfg.factsheet.get("physicalParameters", {})
        locomotion = cfg.profile.data.get("locomotion", {}) if cfg.profile is not None else {}
        if "url" in options:
            raise ConfigError(f"{cfg.id}: the NXT adapter reaches nxt-web's gate socket, not its HTTP API (RFC-0033 gap 4): name "
                              f"\"gate\": \"host:port\" (nxt-web's --gate-port, default 8001) in the adapter block instead of \"url\"")
        gate = options.get("gate") or self._connection(cfg, ConfigError) or DEFAULT_GATE
        self.gate_address = self._address(cfg.id, gate, ConfigError)
        self.nav_address = options.get("navigator") or self._navigator(cfg, ConfigError) or DEFAULT_NAVIGATOR
        self.navigator_declared = bool(cfg.capabilities.get("navigator"))
        self.max_vx = options.get("full_speed_mps") or locomotion.get("cruise_mps") or limits.get("maximumSpeed")
        self.max_vyaw = options.get("full_turn_rps") or locomotion.get("yaw_max_rad_s") or limits.get("maximumAngularSpeed")
        if not self.max_vx or not self.max_vyaw:
            raise ConfigError(f"{cfg.id}: the nxt-web adapter needs full_speed_mps and full_turn_rps (or the profile's locomotion.cruise_mps and "
                              "yaw_max_rad_s, or the factsheet's maximumSpeed and maximumAngularSpeed) to turn a speed into a track command")
        self.max_vx, self.max_vyaw = float(self.max_vx), float(self.max_vyaw)
        # the brick's battery in millivolts, as a percent of this span: assumed, not measured (NXT-MVP1.md D1 measures the pack); a
        # robot file may set its own, as for the speeds
        self.empty_mv = float(options.get("battery_empty_mv", BATTERY_EMPTY_MV))
        self.full_mv = float(options.get("battery_full_mv", BATTERY_FULL_MV))
        # the sensors the profile (or the robot file) declares, by the id the state names them with: {id: (nxt-web's port, kind)}
        self.sensors = {s["id"]: (str(s["port"]), s.get("kind")) for s in cfg.capabilities.get("sensors", []) if "port" in s}
        self.clock = clock
        self._gate = None
        self._probe: _NxtWire | None = None
        self._probe_lock = threading.Lock()

    @staticmethod
    def _address(robot_id: str, text, error) -> tuple:
        host, _, port = str(text).rpartition(":")
        if not host or "/" in host or not port.isdigit() or not 0 < int(port) < 65536:
            raise error(f"{robot_id}: the NXT's gate is host:port (nxt-web's --gate-host and --gate-port), not {text!r}")
        return host, int(port)

    @staticmethod
    def _connection(cfg, error) -> str | None:
        """nxt-web's gate socket from this machine's installation (`robots.<robot>.connections.nxt-gate`), for a robot file that points
        at a registered robot; None when it names none."""
        if cfg.robot is None:
            return None
        try:
            inst = installation.load(required=False)
        except installation.InstallationError as exc:
            raise error(f"{cfg.id}: {exc}") from None
        r = inst.robot(cfg.robot) if inst is not None else None
        if r is not None and "nxt-web" in r.connections and "nxt-gate" not in r.connections:
            raise error(f"{cfg.id}: the installation names nxt-web's HTTP address (robots.{cfg.robot}.connections.nxt-web); Mission Control "
                        f"reaches its gate socket now (RFC-0033 gap 4): add robots.{cfg.robot}.connections.nxt-gate, host:port")
        return r.connections.get("nxt-gate") if r is not None else None

    @staticmethod
    def _navigator(cfg, error) -> str | None:
        """lab-nav-server's address from this machine's installation (`robots.<robot>.navigator`, as the duck's), for a robot file that points
        at a registered robot; None when it names none."""
        if cfg.robot is None:
            return None
        try:
            inst = installation.load(required=False)
        except installation.InstallationError as exc:
            raise error(f"{cfg.id}: {exc}") from None
        r = inst.robot(cfg.robot) if inst is not None else None
        return r.navigator if r is not None else None

    @property
    def address_text(self) -> str:
        return f"{self.gate_address[0]}:{self.gate_address[1]}"

    def connect(self, client: str) -> _NxtWire:
        """A new connection to nxt-web's gate, `hello {client}` answered and its protocol checked (ProtocolError: another is refused)."""
        try:
            return _NxtWire(self.gate_address, client)
        except ProtocolError:
            raise
        except OSError as exc:
            raise ConnectionError(f"{self.peer} does not answer at {self.address_text}: {exc}") from None

    def rpc(self, method: str, params: dict | None = None):
        """One call on the adapter's own connection (state, health, who, the recording, the diagnostics): it needs no lease. Opened
        on first use and again when it has closed, so a restarted nxt-web is found again."""
        with self._probe_lock:
            if self._probe is None or not self._probe.alive:
                self._probe = self.connect(GATE_NAME + "-who")
            wire = self._probe
        return wire.call(method, params)

    def call(self, method: str, params: dict | None = None):
        raise NotImplementedError("the NXT's calls go through its gate (make_gate)")

    def make_gate(self, link) -> NxtGate:
        self._gate = NxtGate(self.gate_address, link, self)
        return self._gate

    def make_watcher(self) -> NxtWatcher:
        return NxtWatcher()

    def make_navigator(self, gate, clock=time.monotonic) -> DuckNavigatorClient:
        """The navigator API of RFC-0014 §3.7 over TCP to lab-nav-server, as the duck's: the same client, since the server in front of the
        navigator is the same one (RFC-0038 step 10). Only a robot whose profile declares a navigator capability is given it (RobotRuntime);
        asked for one on a robot file that declares none, it says so (501), as it did."""
        if not self.navigator_declared:
            raise ApiError(501, "not_built", "this NXT's robot file declares no navigator capability")
        return DuckNavigatorClient(self.nav_address, clock)

    def watch_url(self, run_key):
        return None

    def tracks(self, vx: float, vyaw: float) -> tuple:
        fwd = max(-1.0, min(1.0, float(vx) / self.max_vx)) * FULL
        turn = max(-1.0, min(1.0, float(vyaw) / self.max_vyaw)) * FULL / 2
        return _clamp(fwd - turn), _clamp(fwd + turn)

    def _read(self, method: str) -> dict:
        """A read on nxt-web: one that fails is nxt-web not answering, whatever the reason it gives (a brick whose link broke included)."""
        try:
            return self.rpc(method)
        except (ProtocolError, ConnectionError):
            raise
        except (OSError, RuntimeError, GateError) as exc:
            raise ConnectionError(f"{self.peer} does not answer at {self.address_text}: {exc}") from None

    def _status(self) -> dict:
        st = self._read("robot.state")
        if not st.get("connected"):
            raise ConnectionError(f"nxt-web has no brick: {st.get('error') or 'not connected'}")
        return st

    def battery_pct(self, mv) -> int | None:
        if mv is None:
            return None
        return int(round(max(0.0, min(1.0, (mv - self.empty_mv) / (self.full_mv - self.empty_mv))) * 100))

    def _sensors(self, st: dict) -> dict:
        """Each declared sensor's newest reading, from nxt-web's sampler (`/api/status` `sensors`, by port). One that nxt-web does not
        report (another program owns the brick) is left out, never made up. An ultrasonic reads 255 cm when nothing is in range."""
        out = {}
        for sid, (port, kind) in self.sensors.items():
            reading = (st.get("sensors") or {}).get(port)
            if reading is None:
                continue
            if kind == "range":
                cm = reading.get("value")
                out[sid] = {"range_m": None if cm is None or cm >= 255 else round(cm / 100, 2)}
            else:
                out[sid] = {"value": reading.get("value"), "label": reading.get("label")}
            if reading.get("error"):
                out[sid]["error"] = reading["error"]
        return out

    def state(self) -> dict:
        st = self._status()
        stops = st.get("stops") or {}
        # the tracks nxt-web last commanded; a brick that stopped itself (the obstacle, the deadman) is not moving, whatever was asked
        halted = bool(stops.get("deadman_stop") or stops.get("obstacle_stop"))
        left, right = st.get("left", 0), st.get("right", 0)
        vx = 0.0 if halted else (left + right) / 2 / FULL * self.max_vx
        vyaw = 0.0 if halted else (right - left) / FULL * self.max_vyaw
        joints = {n: a for n, a in (st.get("joints") or {}).items() if isinstance(a, (int, float)) and not isinstance(a, bool)}     # the angles nxt-web measures: the tracks' and the shooter's motors
        ports = {n: p for n, p in (st.get("motors") or {}).items() if isinstance(p, str)}      # which port each of those motors is on, as nxt-web's Setup has it
        rec = st.get("recording")
        miniview = (rec or {}).get("miniview") or {}
        gate = self._gate
        # the run nxt-web is recording (ours for a drive session, or one started on its page): its key is the Observatory's
        recording = None if rec is None else {"name": rec["name"], "rows": rec["rows"], "run": miniview.get("key"),
                                              "run_error": miniview.get("error"), "ours": gate is not None and gate.recorded == rec["name"]}
        # flags are the conditions that make it not fit to go: the running program is a fact, not a flag, so it stands beside them
        return {"recording": recording, "recording_error": gate.record_error if gate is not None else None,"velocity": {"vx": round(vx, 4), "vyaw": round(vyaw, 4)},
                "mode": "stopped" if halted and (left or right) else "moving" if left or right else "idle",
                "tracks": {"left": left, "right": right},
                "link": st.get("link"), "battery_mv": st.get("battery_mv"), "battery_pct": self.battery_pct(st.get("battery_mv")),
                "fake": bool(st.get("fake")), "program": st.get("program"),
                "sensors": self._sensors(st),
                **({"joints": joints} if joints else {}),
                **({"joint_ports": ports} if ports else {}),
                "flags": {"deadman_stop": bool(stops.get("deadman_stop")), "obstacle_stop": bool(stops.get("obstacle_stop"))}}

    # --- RFC-0032: what the brick is and runs, from what nxt-web already says; the file names the one action (`fire`), here only its kind ---

    action_kinds = {"fire": "effector"}

    @staticmethod
    def _what_simulates(st: dict) -> dict:
        """What nxt-web says stands in for the brick: the engine under --sim, else whether it is the plain fake (nothing moves)."""
        sim = st.get("simulator")
        return {"simulated": True, "engine": sim.get("engine")} if sim else {"fake": bool(st.get("fake"))}

    def facts(self) -> dict:
        st = self._status()
        out = {"identity": {"model": "NXT", "name": st.get("name")},
               "software": [], "interface": {"link": st.get("link"), "link_detail": st.get("link_detail"), **self._what_simulates(st), "via": "nxt-web"},
               "battery": {"mv": st.get("battery_mv"), "pct": self.battery_pct(st.get("battery_mv"))},
               "behaviours": [{"slot": "program", "artefact": {"kind": "rxe", "origin": "local", "name": st["program"]}}] if st.get("program") else [],
               "absent": []}
        try:       # the firmware is in nxt-web's diagnostics, not its status
            firmware = self._read("robot.diagnostics").get("firmware")
        except (OSError, RuntimeError) as exc:
            firmware = None
            out["absent"].append({"part": "software", "reason": f"nxt-web's diagnostics did not answer: {exc}"})
        if firmware:
            out["software"].append({"name": "nxt-firmware", "running": firmware, "installed": None})
        return out

    def health(self) -> dict:
        st = self._read("robot.health")
        if not st.get("ok"):
            raise ConnectionError(f"nxt-web has no brick: {st.get('error') or 'not connected'}")
        return {"ok": True, "battery_mv": st.get("battery_mv"), "battery_pct": self.battery_pct(st.get("battery_mv")), "link": st.get("link")}

    def map(self) -> dict:
        raise ApiError(404, "no_map", "the NXT has no map")

    def map_version(self) -> int:
        return 0

    def sighting(self) -> dict:
        raise ApiError(404, "no_recogniser", "the NXT has no camera")
