"""The EV3 (RFC-0036 section 2.2): Mission Control's adapter over the brick's own gate, apps/ev3-gate/ev3_gate.py on ev3dev.

The NXT needs nxt-web between Mission Control and the brick; the EV3 does not: its gate runs on the brick and speaks the NXT gate's
protocol (JSON-RPC 2.0 over TCP), with the lease, the 0.6 s deadman and the stop under 15 cm on the brick itself. So this is the NXT's
adapter (nxt.py: the gate client, the lease bookkeeping, the poll) pointed at that socket, with what differs said here: no HTTP API, no
recording (the gate serves none), a state of its own (`robot.state` of ev3_gate.py: duty cycles, gyro, range in metres, battery), and
the gyro and range sensors named by kind in the robot file instead of by NXT port.

Like the NXT it has no pose and no map. A robot file that holds the EV3 itself has no navigator either, and a goal is refused for lack of one;
a robot registered with a profile that declares a navigator (robots/ev3-base, RFC-0038 step 11) is given the core's, behind lab-nav-server, as the NXT
is."""

import threading
import time

from .errors import ApiError
from .duck import DuckNavigatorClient
from .nxt import DEFAULT_NAVIGATOR, FULL, NxtAdapter, NxtGate, NxtWatcher

DEFAULT_GATE_PORT = 8001      # ev3_gate.py's --port
BATTERY_EMPTY_MV, BATTERY_FULL_MV = 6000, 8400      # 0 % and 100 % of the rechargeable pack: assumed, not measured; a robot file may set its own


class Ev3Gate(NxtGate):
    """The NXT's gate proxy without the recording nxt-web makes: the EV3's gate has no robot.record.* to ask."""

    def _record_start(self) -> None:
        pass

    def _record_stop(self) -> None:
        pass


class Ev3Watcher(NxtWatcher):
    """The NXT's alarms, in the EV3's words: a lost link, the brick's two stops, and the battery rule."""

    def update(self, status: dict | None, online: bool, now: float) -> list:
        out = []
        if self._was_online and not online:
            out += self._raise("link_lost", "major", "ev3-gate", "the EV3 stopped answering: its gate or the network link is gone; "
                               "the brick stops its tracks by itself when commands stop", now)
        self._was_online = online
        if status is None:
            return out
        flags = status.get("flags") or {}
        rng = ((status.get("sensors") or {}).get("range") or {}).get("range_m")
        if flags.get("obstacle_stop") and not self._flags["obstacle_stop"]:
            out += self._raise("obstacle_stop", "minor", "ev3-gate", "the brick stopped the tracks: something is closer than 15 cm ahead"
                               + (f" ({rng * 100:.0f} cm)" if rng is not None else ""), now, range_m=rng)
        if flags.get("deadman_stop") and not self._flags["deadman_stop"]:
            out += self._raise("deadman_stop", "major", "ev3-gate", "the tracks stopped because no drive command arrived for 0.6 s", now)
        self._flags = {k: bool(flags.get(k)) for k in self._flags}
        out += self.battery_rule.update(status, now)
        return out


class Ev3Adapter(NxtAdapter):
    """Robot file: {"type": "ev3", "gate": "ev3dev.local:8001", "full_speed_mps": 0.3, "full_turn_rps": 1.5}. `gate` is the brick's gate,
    host:port (ev3_gate.py's --host and --port), and has no default: where the brick is depends on how it is networked. `full_speed_mps`
    and `full_turn_rps` say what a full track command is, as for the NXT (a forward speed of full_speed_mps is both tracks at 100, a
    turn of full_turn_rps the tracks 50 apart each way); they are assumed values until measured. Else the factsheet's maximumSpeed and
    maximumAngularSpeed. The robot file's capabilities.sensors name the brick's sensors by kind, `range` and `gyro`; the gate reports
    what it finds, and a declared sensor the brick does not have is left out of the state."""

    peer = "the EV3's gate"
    action_kinds: dict = {}

    def __init__(self, cfg, clock=time.monotonic):
        from .robots import ConfigError

        options = cfg.adapter
        limits = cfg.factsheet.get("physicalParameters", {})
        locomotion = cfg.profile.data.get("locomotion", {}) if cfg.profile is not None else {}
        if "gate" not in options:
            raise ConfigError(f"{cfg.id}: the EV3 adapter needs \"gate\": \"host:port\" (ev3_gate.py's --host and --port, default port {DEFAULT_GATE_PORT}) "
                              "in the adapter block: it has no default address")
        self.gate_address = self._address(cfg.id, options["gate"], ConfigError)
        self.nav_address = options.get("navigator") or self._navigator(cfg, ConfigError) or DEFAULT_NAVIGATOR
        self.navigator_declared = bool(cfg.capabilities.get("navigator"))
        self.max_vx = options.get("full_speed_mps") or locomotion.get("cruise_mps") or limits.get("maximumSpeed")
        self.max_vyaw = options.get("full_turn_rps") or locomotion.get("yaw_max_rad_s") or limits.get("maximumAngularSpeed")
        if not self.max_vx or not self.max_vyaw:
            raise ConfigError(f"{cfg.id}: the ev3 adapter needs full_speed_mps and full_turn_rps (or the factsheet's maximumSpeed and "
                              "maximumAngularSpeed) to turn a speed into a track command")
        self.max_vx, self.max_vyaw = float(self.max_vx), float(self.max_vyaw)
        self.empty_mv = float(options.get("battery_empty_mv", BATTERY_EMPTY_MV))
        self.full_mv = float(options.get("battery_full_mv", BATTERY_FULL_MV))
        self.sensors = {s["id"]: s.get("kind") for s in cfg.capabilities.get("sensors", [])}
        self.clock = clock
        self._gate = None
        self._probe = None
        self._probe_lock = threading.Lock()

    def _address(self, robot_id: str, text, error) -> tuple:
        host, _, port = str(text).rpartition(":")
        if not host or "/" in host or not port.isdigit() or not 0 < int(port) < 65536:
            raise error(f"{robot_id}: the EV3's gate is host:port (ev3_gate.py's --host and --port), not {text!r}")
        return host, int(port)

    def make_gate(self, link) -> Ev3Gate:
        self._gate = Ev3Gate(self.gate_address, link, self)
        return self._gate

    def make_watcher(self) -> Ev3Watcher:
        watcher = Ev3Watcher()
        watcher.battery_rule.module, watcher.battery_rule.hint = "ev3-gate", "; the brick will stop driving soon"
        return watcher

    def make_navigator(self, gate, clock=time.monotonic) -> DuckNavigatorClient:
        """The NXT's: the duck's client at lab-nav-server, for a robot whose profile declares a navigator; 501 for one that declares none."""
        if not self.navigator_declared:
            raise ApiError(501, "not_built", "this EV3's robot file declares no navigator capability")
        return DuckNavigatorClient(self.nav_address, clock)

    def call(self, method: str, params: dict | None = None):
        raise NotImplementedError("the EV3's calls go through its gate (make_gate)")

    def _status(self) -> dict:
        st = self._read("robot.state")
        if not st.get("connected"):
            raise ConnectionError(f"the EV3's gate cannot read the brick: {st.get('error') or 'not connected'}")
        return st

    def _sensors(self, st: dict) -> dict:
        """What the declared sensors read: `range` in metres (None for nothing in range), `gyro` as an angle in degrees and a rate in
        degrees per second. A sensor the brick does not have is left out, never made up."""
        out = {}
        for sid, kind in self.sensors.items():
            if kind == "range" and st.get("has_range"):
                out[sid] = {"range_m": st.get("range_m")}
            elif kind == "gyro" and st.get("gyro"):
                out[sid] = {"angle_deg": st["gyro"]["angle"], "rate_dps": st["gyro"]["rate"]}
        return out

    def state(self) -> dict:
        st = self._status()
        stops = st.get("stops") or {}
        halted = bool(stops.get("deadman_stop") or stops.get("obstacle_stop"))
        left, right = st.get("left", 0), st.get("right", 0)
        vx = 0.0 if halted else (left + right) / 2 / FULL * self.max_vx
        vyaw = 0.0 if halted else (right - left) / FULL * self.max_vyaw
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)         # noqa: E731
        joints = {n: a for n, a in (st.get("joints") or {}).items() if number(a)}     # the wheels' motor angles the gate reads off the tachos
        velocities = {n: v for n, v in (st.get("joint_velocities") or {}).items() if number(v)}        # their measured speeds, rad/s
        powers = {n: p for n, p in (st.get("powers") or {}).items() if number(p)}      # the duty cycles they were commanded: percent, a power and not an angle
        ports = {n: p for n, p in (st.get("motors") or {}).items() if isinstance(p, str)}      # the ports the gate has the motors on
        gate = self._gate
        return {"recording": None, "recording_error": gate.record_error if gate is not None else None,
                "velocity": {"vx": round(vx, 4), "vyaw": round(vyaw, 4)},
                "mode": st.get("mode") or ("stopped" if halted and (left or right) else "moving" if left or right else "idle"),
                "tracks": {"left": left, "right": right}, "positions": st.get("positions"),
                "link": st.get("link"), "battery_mv": st.get("battery_mv"), "battery_pct": self.battery_pct(st.get("battery_mv")),
                "fake": bool(st.get("fake")), "program": None,
                "sensors": self._sensors(st),
                **({"joints": joints} if joints else {}),
                **({"joint_velocities": velocities} if velocities else {}),
                **({"joint_powers": powers} if powers else {}),
                **({"joint_ports": ports} if ports else {}),
                "flags": {"deadman_stop": bool(stops.get("deadman_stop")), "obstacle_stop": bool(stops.get("obstacle_stop"))}}

    @staticmethod
    def _what_simulates(st: dict) -> dict:
        """What the gate says stands in for the brick (`simulator.engine`, under --sim-mujoco), else whether it is the plain fake."""
        sim = st.get("simulator")
        return {"simulated": True, "engine": sim.get("engine")} if sim else {"fake": bool(st.get("fake"))}

    def facts(self) -> dict:
        st = self._status()
        health = self._read("robot.health")
        wire = self._probe
        hello = wire.hello if wire is not None else {}
        return {"identity": {"model": "EV3", "name": st.get("name")},
                "software": [{"name": hello.get("name", "ev3-gate"), "running": hello.get("version"), "installed": None}],
                "interface": {"link": st.get("link"), "link_detail": health.get("link_detail"), **self._what_simulates(st), "via": "ev3-gate"},
                "battery": {"mv": st.get("battery_mv"), "pct": self.battery_pct(st.get("battery_mv"))},
                "behaviours": [], "absent": []}

    def health(self) -> dict:
        st = self._read("robot.health")
        if not st.get("ok"):
            raise ConnectionError(f"the EV3's gate cannot read the brick: {st.get('error') or 'not ok'}")
        return {"ok": True, "battery_mv": st.get("battery_mv"), "battery_pct": self.battery_pct(st.get("battery_mv")), "link": st.get("link")}

    def map(self) -> dict:
        raise ApiError(404, "no_map", "the EV3 has no map")

    def sighting(self) -> dict:
        raise ApiError(404, "no_recogniser", "the EV3 has no camera")
