"""The EV3's gate (RFC-0036 section 2.2): the NXT gate's protocol, served by one program on the brick under ev3dev.

JSON-RPC 2.0, one object per line, over TCP, as nxt-web's gate socket (apps/nxt-web/src/nxt_lab/gate.py) and robotgate speak it.
Standard library only, written for Python 3.5 (believed to be what ev3dev's last release ships; not verified on a brick): no
f-strings, no variable annotations, no dataclasses, no `secrets`. tests/test_py35_syntax.py holds the file to that. It cannot import
robotgate or runfile on the brick, so the protocol number and the error codes are copied below and tests/test_constants.py checks
them against the libraries.

There is no authentication: anyone who can reach the port can drive the robot. It binds 127.0.0.1 unless told otherwise; on the brick
pass --host with the address of the USB or Wi-Fi link, on a network you trust.

| method | lease | answers |
| --- | --- | --- |
| `hello {client}` | no | `{name, version, protocol}` |
| `gate.who` | no | `{protocol, holder, lease_id, since?, expires_in_s?}` |
| `gate.acquire`, `gate.takeover` | | `{protocol, lease_id, expires_in_s}` |
| `gate.keepalive` | yes | the same |
| `gate.release` | yes | `{protocol, ok}` |
| `robot.move {left, right}` | yes | `{ok}`: each side in percent, -100 to 100 |
| `robot.stop` | no | `{ok, confirmed, errors}` |
| `robot.state` | no | the two duty cycles, positions, joints, gyro, range, battery, mode, `fake`, `simulated`, and `simulator {engine}` under --sim-mujoco only; the ports `motors`, the NXT's `tacho` by port, `powers`, `speeds` and `joint_velocities` |
| `robot.health` | no | `{ok, error, battery_mv, link, link_detail}` |
| `fake.set {...}` | no | `{ok}`: with --fake only, sets the simulated sensors and wheel positions |
| `sim.truth`, `sim.geometry` | no | with --sim-mujoco only (ev3_sim_mujoco.py): the chassis pose from the world; the wheel diameter and track width |

Not served, unlike the NXT's: its recording and diagnostics methods (robot.record.*, robot.diagnostics).

The two deadmen of docs/wip/NXT-MVP1.md live here, on the brick: no `robot.move` for 0.6 s brakes the motors, and a range sensor
under 15 cm stops forward motion (turning and reversing stay allowed). A range sensor that cannot be read stops forward motion as
well: unseen is not clear. A closed connection that held the lease brakes them too."""

import argparse
import collections
import glob
import json
import math
import os
import signal
import socketserver
import sys
import threading
import time

NAME = "ev3-gate"
VERSION = "1"

PROTOCOL = 1                # robotgate.PROTOCOL
PARSE_ERROR = -32700        # runfile.jsonrpc's table
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603
REFUSED = -32000

DEADMAN_S = 0.6
MIN_RANGE_CM = 15.0
LEASE_S = 20.0              # robotgate.LEASE_SECONDS
TICK_S = 0.02               # how often the watchdog looks; the deadman is late by at most this
SENSOR_EVERY_S = 0.05
FULL = 100
SIM_METHODS = {"sim.truth": "sim_truth", "sim.geometry": "sim_geometry"}       # --sim-mujoco only: read-only, no lease


class GateError(Exception):
    """A refusal the gate means: -32000, `data {gate: code, protocol}` (robotgate.GateError)."""

    def __init__(self, code, message, **data):
        super(GateError, self).__init__(message)
        self.code = code
        self.data = data

    def to_rpc(self):
        data = {"gate": self.code, "protocol": PROTOCOL}
        data.update(self.data)
        return {"code": REFUSED, "message": str(self), "data": data}


class UnknownMethod(Exception):
    pass


def port_letter(address):
    """ev3dev's address `outB` as the brick's own letter, `B`."""
    return address[3:] if address.startswith("out") else address


# --- the hardware: ev3dev's sysfs, or memory ---------------------------------------------------------------------------------------

class FakeHardware(object):
    """The brick in memory: records the duty cycles and holds what the sensors read, set by a test."""

    fake = True

    def __init__(self, gyro=True, ranger=True, left="outB", right="outC"):
        self.ports = [port_letter(left), port_letter(right)]
        self.duty = [0, 0]
        self.braked = 0                     # how many times the motors were braked
        self.positions = [0, 0]
        self.speeds = [0.0, 0.0]            # degrees per second
        self.battery_mv = 7400
        self.range_cm = None                # None: nothing in range
        self.has_gyro, self.has_range = gyro, ranger
        self.gyro = [0.0, 0.0]              # angle, rate
        self.failing = None                 # a message: every read says it

    def set_duty(self, left, right):
        self.duty = [left, right]

    def brake(self):
        self.duty = [0, 0]
        self.braked += 1

    def read(self):
        if self.failing:
            raise IOError(self.failing)
        return {"positions": list(self.positions), "speeds": list(self.speeds),
                "gyro": {"angle": self.gyro[0], "rate": self.gyro[1]} if self.has_gyro else None,
                "range_cm": self.range_cm if self.has_range else None, "has_range": self.has_range,
                "battery_mv": self.battery_mv}

    def apply(self, params):
        """`fake.set`: only the keys given change."""
        if "range_cm" in params:
            self.range_cm = None if params["range_cm"] is None else float(params["range_cm"])
        if "battery_mv" in params:
            self.battery_mv = int(params["battery_mv"])
        if "positions" in params:
            self.positions = [int(params["positions"]["left"]), int(params["positions"]["right"])]
        if "speeds" in params:
            self.speeds = [float(params["speeds"]["left"]), float(params["speeds"]["right"])]
        if "gyro_angle" in params:
            self.gyro[0] = float(params["gyro_angle"])
        if "gyro_rate" in params:
            self.gyro[1] = float(params["gyro_rate"])
        if "failing" in params:
            self.failing = params["failing"] or None


class Ev3devHardware(object):
    """ev3dev's sysfs, from its documentation (docs.ev3dev.org, "Motors" and "Sensors"): not verified on a brick.

    Motors: /sys/class/tacho-motor/motorN, found by `address` (outA..outD); duty_cycle_sp then `command` run-direct, `stop_action`
    brake then `command` stop. Sensors: /sys/class/lego-sensor/sensorN, found by `driver_name`: lego-ev3-gyro, lego-ev3-us,
    lego-ev3-ir. Battery: /sys/class/power_supply/lego-ev3-battery/voltage_now, in microvolts."""

    fake = False

    def __init__(self, left="outB", right="outC", root="/sys/class"):
        self.root = root
        self.ports = [port_letter(left), port_letter(right)]
        self.motors = [self._find("tacho-motor", "address", left), self._find("tacho-motor", "address", right)]
        for m in self.motors:
            self._write(m, "stop_action", "brake")
        self.gyro_dir = self._find("lego-sensor", "driver_name", "lego-ev3-gyro", required=False)
        self.us_dir = self._find("lego-sensor", "driver_name", "lego-ev3-us", required=False)
        self.ir_dir = self._find("lego-sensor", "driver_name", "lego-ev3-ir", required=False)
        if self.gyro_dir:
            self._write(self.gyro_dir, "mode", "GYRO-G&A")      # value0 angle in degrees, value1 rate in degrees per second
        if self.us_dir:
            self._write(self.us_dir, "mode", "US-DIST-CM")
        elif self.ir_dir:
            self._write(self.ir_dir, "mode", "IR-PROX")
        self.has_range = bool(self.us_dir or self.ir_dir)
        self.has_gyro = bool(self.gyro_dir)

    def _find(self, kind, attribute, wanted, required=True):
        for d in sorted(glob.glob(os.path.join(self.root, kind, "*"))):
            if self._read(d, attribute) == wanted:
                return d
        if required:
            raise RuntimeError("no {} with {} {} under {}".format(kind, attribute, wanted, self.root))
        return None

    @staticmethod
    def _read(directory, name):
        with open(os.path.join(directory, name)) as f:
            return f.read().strip()

    @staticmethod
    def _write(directory, name, value):
        with open(os.path.join(directory, name), "w") as f:
            f.write(str(value))

    def set_duty(self, left, right):
        for m, duty in zip(self.motors, (left, right)):
            self._write(m, "duty_cycle_sp", duty)
            self._write(m, "command", "run-direct")

    def brake(self):
        """Both motors are told to stop even if the first write fails."""
        error = None
        for m in self.motors:
            try:
                self._write(m, "stop_action", "brake")
                self._write(m, "command", "stop")
            except (IOError, OSError) as exc:
                error = error or exc
        if error:
            raise error

    def _deg_per_s(self, motor):
        """The tacho's `speed` is in counts per second; count_per_rot says how many counts a turn is (360 on the large and medium motors)."""
        return float(self._read(motor, "speed")) * 360.0 / float(self._read(motor, "count_per_rot"))

    def _value(self, directory, index=0):
        return float(self._read(directory, "value{}".format(index))) / (10 ** int(self._read(directory, "decimals")))

    def read(self):
        range_cm = None
        if self.us_dir:
            cm = self._value(self.us_dir)
            range_cm = None if cm >= 255 else cm        # the sensor says 255 cm for nothing in range
        elif self.ir_dir:
            pct = self._value(self.ir_dir)
            range_cm = None if pct >= 100 else pct * 0.7        # IR-PROX is 0 to 100 percent of about 70 cm
        gyro = None
        if self.gyro_dir:
            gyro = {"angle": self._value(self.gyro_dir, 0), "rate": self._value(self.gyro_dir, 1)}
        mv = int(self._read(os.path.join(self.root, "power_supply", "lego-ev3-battery"), "voltage_now")) // 1000
        return {"positions": [int(self._read(m, "position")) for m in self.motors], "speeds": [self._deg_per_s(m) for m in self.motors], "gyro": gyro,
                "range_cm": range_cm, "has_range": self.has_range, "battery_mv": mv}


# --- the gate: lease, deadmen, methods ---------------------------------------------------------------------------------------------

class Conn(object):
    def __init__(self):
        self.client = None
        self.session = None     # kept after the lease ended, so the refusal can say why

    @property
    def name(self):
        return self.client or "unnamed client"


class Gate(object):
    """The lease rules are nxt-web's lock (apps/nxt-web/src/nxt_lab/lock.py): one holder, a lease tied to its connection, a takeover
    list, STOP from anyone. One lock guards the lease and the motors, so a deadman and a move never interleave."""

    def __init__(self, hardware, takeover_names=(), clock=time.monotonic, wall=time.time, lease_s=LEASE_S):
        self.hw = hardware
        self.takeover_names = frozenset(takeover_names)
        self.clock, self.wall, self.lease_s = clock, wall, lease_s
        self.mutex = threading.RLock()
        self.lease_id = 0
        self.session = None
        self.holder = None
        self.since = 0.0
        self.renewed = 0.0
        self.ended = collections.OrderedDict()      # session -> why, the newest 64
        self.duty = [0, 0]
        self.last_move = clock()
        self.stops = {"deadman_stop": False, "obstacle_stop": False}
        self.reading = None             # the newest sensor read
        self.reading_at = 0.0
        self.read_error = None
        self.last_error = None          # the newest motor error

    # -- the motors
    def _drive(self, left, right):
        self.hw.set_duty(left, right)
        self.duty = [left, right]

    def _brake(self):
        """Always latches the duty at zero, whatever the hardware said."""
        self.duty = [0, 0]
        try:
            self.hw.brake()
        except Exception as exc:        # noqa - the caller reports it; the motors are as stopped as they can be made
            self.last_error = "{}: {}".format(type(exc).__name__, exc)
            raise

    # -- the lease
    def _expire(self):
        if self.session is not None and self.clock() - self.renewed > self.lease_s:
            self._end("expired")

    def _end(self, reason):
        """Every end of a lease brakes the motors first, then frees the robot."""
        try:
            self._brake()
        except Exception:               # noqa - the lease ends anyway
            pass
        self.ended[self.session] = reason
        while len(self.ended) > 64:
            self.ended.popitem(last=False)
        self.session = None
        self.holder = None

    def _held(self):
        return GateError("held", "driven by {} since {}".format(self.holder, time.strftime("%H:%M", time.localtime(self.since))),
                         holder=self.holder, since=self.since)

    def _grant(self, client):
        self.lease_id += 1
        self.session = os.urandom(8).hex()
        self.holder, self.since, self.renewed = client, self.wall(), self.clock()
        return {"session": self.session, "lease_id": self.lease_id, "expires_in_s": self.lease_s}

    def check(self, session):
        """Before every command that moves the robot: renews the holder's lease or refuses."""
        self._expire()
        if session is not None and session == self.session:
            self.renewed = self.clock()
            return
        if session is not None:
            reason = self.ended.get(session)
            if reason is not None:
                raise GateError("lease_ended", "your lease ended: {}; acquire again".format(reason), reason=reason)
            raise GateError("no_lease", "unknown session: acquire the lock first")
        if self.session is not None:
            raise self._held()
        raise GateError("no_lease", "no lease: take the control lock first (gate.acquire); STOP stays open")

    def disconnect(self, session):
        """The connection closed: a lease it held ends with it, the motors braked first."""
        with self.mutex:
            self._expire()
            if session is not None and session == self.session:
                self._end("disconnected")

    # -- the watchdog
    def tick(self):
        """The deadman and the range stop; called by the watchdog thread every TICK_S, and by tests."""
        with self.mutex:
            self._expire()
            now = self.clock()
            if now - self.reading_at >= SENSOR_EVERY_S:
                self._sense(now)
            if (self.duty[0] or self.duty[1]) and now - self.last_move > DEADMAN_S:
                self.stops["deadman_stop"] = True
                self._safe_brake()
            elif self._forward() and self._too_close():
                self.stops["obstacle_stop"] = True
                self._safe_brake()

    def _sense(self, now):
        self.reading_at = now
        try:
            self.reading = self.hw.read()
            self.read_error = None
        except Exception as exc:        # noqa - health says it; a sensor that cannot be read is not "nothing ahead"
            self.reading = None
            self.read_error = "{}: {}".format(type(exc).__name__, exc)

    def _safe_brake(self):
        try:
            self._brake()
        except Exception:               # noqa - last_error has it, robot.health says it
            pass

    def _forward(self):
        return self.duty[0] + self.duty[1] > 0

    def _too_close(self):
        if self.reading is None:
            return bool(getattr(self.hw, "has_range", False))       # a range sensor that cannot be read is not "nothing ahead"
        cm = self.reading.get("range_cm")
        return cm is not None and cm < MIN_RANGE_CM

    # -- the methods
    def call(self, conn, method, params):
        if method == "hello":
            name = params.get("client")
            if isinstance(name, str) and name.strip():
                conn.client = name.strip()
            return {"name": NAME, "version": VERSION, "protocol": PROTOCOL}
        with self.mutex:
            if method.startswith("gate."):
                reply = {"protocol": PROTOCOL}
                reply.update(self._gate(conn, method))
                return reply
            if method == "robot.move":
                return self._move(conn, params)
            if method == "robot.stop":
                return self._stop(conn)
            if method == "robot.state":
                return self._state()
            if method == "robot.health":
                return self._health()
            if method == "fake.set" and getattr(self.hw, "fake", False):
                self.hw.apply(params)
                self.reading_at = 0.0       # the next tick reads it
                return {"ok": True}
        if method in SIM_METHODS and getattr(self.hw, "simulated", False):
            return getattr(self.hw, SIM_METHODS[method])()      # outside the mutex: it commands nothing, and the world has its own lock
        raise UnknownMethod(method)

    def _gate(self, conn, method):
        self._expire()
        if method == "gate.who":
            if self.session is None:
                return {"holder": None, "lease_id": self.lease_id}
            return {"holder": self.holder, "since": self.since, "lease_id": self.lease_id,
                    "expires_in_s": round(max(0.0, self.lease_s - (self.clock() - self.renewed)), 3)}
        if method in ("gate.acquire", "gate.takeover"):
            if method == "gate.takeover":
                if conn.name not in self.takeover_names:
                    raise GateError("not_allowed", "{} is not on the takeover list".format(conn.name))
                if self.session is not None:
                    self._end("taken_over_by {}".format(conn.name))
            elif self.session is not None:
                raise self._held()
            got = self._grant(conn.name)
            conn.session = got["session"]
            return {"lease_id": got["lease_id"], "expires_in_s": got["expires_in_s"]}
        if method == "gate.keepalive":
            self.check(conn.session)
            return {"lease_id": self.lease_id, "expires_in_s": self.lease_s}
        if method == "gate.release":
            if conn.session is None or conn.session != self.session:
                raise GateError("not_holder", "this session does not hold the lock")
            self._end("released")
            return {"ok": True}
        raise UnknownMethod(method)

    def _move(self, conn, params):
        self.check(conn.session)
        try:
            left, right = (max(-FULL, min(FULL, int(params.get(k, 0)))) for k in ("left", "right"))
        except (TypeError, ValueError):
            raise GateError("bad_params", "left and right are whole numbers, percent, -100 to 100")
        self.last_move = self.clock()
        self.stops = {"deadman_stop": False, "obstacle_stop": False}
        if left + right > 0:
            self._sense(self.last_move)         # a fresh read: the cached one may be up to SENSOR_EVERY_S old
        if left + right > 0 and self._too_close():
            self.stops["obstacle_stop"] = True
            self._brake()
            return {"ok": True}
        self._drive(left, right)
        return {"ok": True}

    def _stop(self, conn):
        """STOP is never refused: it ends the lease, and a motor that will not stop is `confirmed: false` with the reason."""
        errors = []
        with self.mutex:
            self._expire()
            try:
                self._brake()
            except Exception as exc:        # noqa
                errors.append("{}: {}".format(type(exc).__name__, exc))
            if self.session is not None:
                self._end("stopped_by {}".format(conn.name))
        return {"ok": True, "confirmed": not errors, "errors": errors}

    def _state(self):
        r = self.reading or {}
        halted = self.stops["deadman_stop"] or self.stops["obstacle_stop"]
        moving = bool(self.duty[0] or self.duty[1])
        cm = r.get("range_cm")
        ports = getattr(self.hw, "ports", ("B", "C"))
        speeds = r.get("speeds") or [0.0, 0.0]
        out = {"connected": self.read_error is None, "error": self.read_error, "name": NAME, "fake": bool(getattr(self.hw, "fake", False)),
                "simulated": bool(getattr(self.hw, "simulated", False)),
                "left": self.duty[0], "right": self.duty[1],
                "positions": {"left": r["positions"][0], "right": r["positions"][1]} if r else None,
                "joints": {"left": round(math.radians(r["positions"][0]), 5), "right": round(math.radians(r["positions"][1]), 5)} if r else None,
                "motors": {"left": ports[0], "right": ports[1]},
                "tacho": {ports[0]: r["positions"][0], ports[1]: r["positions"][1]} if r else None,
                "powers": {"left": self.duty[0], "right": self.duty[1]},
                "speeds": {"left": speeds[0], "right": speeds[1]} if r else None,
                "joint_velocities": {"left": round(math.radians(speeds[0]), 5), "right": round(math.radians(speeds[1]), 5)} if r else None,
                "gyro": r.get("gyro"),
                "range_m": None if cm is None else round(cm / 100.0, 3), "has_range": bool(r.get("has_range")),
                "battery_mv": r.get("battery_mv"), "link": "local", "stops": dict(self.stops),
                "mode": "moving" if moving else "stopped" if halted else "idle"}
        if out["simulated"]:
            out["simulator"] = {"engine": getattr(self.hw, "engine", None)}
        if out["fake"]:
            out["fake_hardware"] = {"duty": list(self.hw.duty), "braked": self.hw.braked}      # what the motors were told, not what the gate thinks
        return out

    def _health(self):
        r = self.reading or {}
        error = self.read_error or self.last_error
        detail = "{} simulator".format(getattr(self.hw, "engine", None) or "a") if getattr(self.hw, "simulated", False) else "ev3dev, on the brick"
        return {"ok": self.read_error is None, "error": error, "battery_mv": r.get("battery_mv"), "link": "local", "link_detail": detail}


# --- the socket ------------------------------------------------------------------------------------------------------------------------

def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def answer(line, call):
    """The reply to one request line, in runfile.jsonrpc.answer's terms."""
    try:
        req = json.loads(line.decode("utf-8") if isinstance(line, bytes) else line)
    except ValueError as exc:
        return _error(None, PARSE_ERROR, "not JSON: {}".format(exc))
    if not isinstance(req, dict):
        return _error(None, INVALID_REQUEST, "a request is a JSON object")
    rid = req.get("id")
    if not isinstance(req.get("method"), str):
        return _error(rid, INVALID_REQUEST, "a request names its method")
    params = req.get("params") or {}
    if not isinstance(params, dict):
        return _error(rid, INVALID_REQUEST, "params must be an object")
    try:
        return {"jsonrpc": "2.0", "id": rid, "result": call(req["method"], params)}
    except UnknownMethod as exc:
        return _error(rid, METHOD_NOT_FOUND, "no method {!r}".format(str(exc)))
    except GateError as exc:
        return {"jsonrpc": "2.0", "id": rid, "error": exc.to_rpc()}
    except Exception as exc:            # noqa - every error is the caller's answer
        return _error(rid, INTERNAL_ERROR, "{}: {}".format(type(exc).__name__, exc))


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        conn = Conn()
        try:
            for line in self.rfile:
                line = line.strip()
                if line:
                    reply = answer(line, lambda method, params: self.server.gate.call(conn, method, params))
                    self.wfile.write((json.dumps(reply) + "\n").encode("utf-8"))
        except (OSError, ValueError):
            pass
        finally:
            self.server.gate.disconnect(conn.session)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host, port, gate):
        socketserver.ThreadingTCPServer.__init__(self, (host, port), Handler)
        self.gate = gate


def watchdog(gate, stop):
    while not stop.is_set():
        try:
            gate.tick()
        except Exception as exc:        # noqa - the watchdog must outlive any one bad tick
            sys.stderr.write("watchdog: {}: {}\n".format(type(exc).__name__, exc))
        stop.wait(TICK_S)


def main(argv=None):
    ap = argparse.ArgumentParser(description="The EV3's gate: the NXT gate's JSON-RPC protocol over TCP, on ev3dev")
    ap.add_argument("--host", default="127.0.0.1", help="the address to listen on (default 127.0.0.1; there is no authentication)")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--fake", action="store_true", help="in-memory hardware: nothing on the brick is touched")
    ap.add_argument("--sim-mujoco", metavar="ROBOT_XML", help="workstation only: the hardware is a MuJoCo model (ev3_sim_mujoco.py, needs nxt-web's venv), e.g. robots/ev3-base/robot.xml")
    ap.add_argument("--world", metavar="SCENE_JSON", help="with --sim-mujoco: the scene's boxes and bounds (default: a bare floor)")
    ap.add_argument("--start", nargs=3, type=float, metavar=("X", "Y", "YAW_DEG"), default=(0.0, 0.0, 0.0), help="with --sim-mujoco: the start pose, metres and degrees")
    ap.add_argument("--left", default="outB", help="the motor port of the left track")
    ap.add_argument("--right", default="outC", help="the motor port of the right track")
    ap.add_argument("--takeover", action="append", default=[], metavar="NAME", help="a client name that may take the lease over (repeatable)")
    args = ap.parse_args(argv)
    if args.sim_mujoco:
        if args.fake:
            ap.error("--fake and --sim-mujoco are two different hardwares: pick one")
        import ev3_sim_mujoco       # only here: it needs nxt-web's venv, which the brick does not have
        hardware = ev3_sim_mujoco.MujocoHardware(args.sim_mujoco, args.world, (args.start[0], args.start[1], math.radians(args.start[2])))
    else:
        hardware = FakeHardware(left=args.left, right=args.right) if args.fake else Ev3devHardware(args.left, args.right)
    gate = Gate(hardware, args.takeover)
    server = Server(args.host, args.port, gate)
    stop = threading.Event()
    # a killed program leaves run-direct motors running: SIGTERM ends serve_forever so the `finally` brakes them (SIGKILL cannot be caught)
    signal.signal(signal.SIGTERM, lambda signum, frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        gate.hw.brake()             # whatever the last program left running
    except Exception as exc:        # noqa
        sys.stderr.write("could not brake at start: {}: {}\n".format(type(exc).__name__, exc))
    threading.Thread(target=watchdog, args=(gate, stop), name="watchdog", daemon=True).start()
    sys.stdout.write("{} listening on {}:{}{}\n".format(NAME, args.host, server.server_address[1], " (fake hardware)" if args.fake else " (MuJoCo simulation)" if args.sim_mujoco else ""))
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        try:
            gate.hw.brake()
        except Exception:               # noqa
            pass


if __name__ == "__main__":
    main()
