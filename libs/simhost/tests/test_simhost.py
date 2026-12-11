"""The host file and the host's reset (RFC-0021 §5 step 1): a host file read, refused when wrong, never defaulted to this
workstation; the sockets it names; `simhost init` and `show`; the reset's refusal of a duck-sim that asks sudo. No
simulator. Run: cd robots/duck && uv run python tests/test_simhost.py"""

import atexit
import contextlib
import io
import json
import os
import shutil
import socket
import tempfile
from pathlib import Path

import outpost_host
from outpost_host import cli
from outpost_host.host import HostError

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="simhost-"))
atexit.register(shutil.rmtree, tmp, True)
GOOD = {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a",
        "pollen": {"microduck": str(tmp / "microduck"), "microduck_rl": str(tmp / "rl")},
        "state": str(tmp / "state"), "truth_port": 7801, "cargo_bin": "~/.cargo/bin"}


def write(d, name="host.json") -> Path:
    p = tmp / name
    p.write_text(json.dumps(d))
    return p


def refused(d) -> str:
    try:
        outpost_host.load(write(d, "bad.json"))
    except HostError as e:
        return str(e)
    return ""


h = outpost_host.load(write(GOOD))
check("the sockets are duck-sim's, in the state folder, by the robot's name",
      h.sockets == {"robot": tmp / "state/duck-a.sock", "depth": tmp / "state/duck-a-tof.sock",
                    "map": tmp / "state/duck-a-map.sock", "gate": tmp / "state/duck-a-gate.sock",
                    "camera": tmp / "state/duck-a-camera.sock"}, h.sockets)
check("the scenarios and Pollen's scene folder come from the host",
      h.scenarios == tmp / "state/scenarios" and h.scene_dir == tmp / "rl/src/mjlab_microduck/robot/microduck")
check("~ in a path is this user's home", h.cargo_bin == Path(os.path.expanduser("~/.cargo/bin")), h.cargo_bin)
named = outpost_host.load(write({**GOOD, "sockets": {"robot": "/fwd/duck.sock"}, "truth_port": None}, "named.json"))
check("a socket the file names is used, the others stay duck-sim's",
      named.sockets["robot"] == Path("/fwd/duck.sock") and named.sockets["map"] == tmp / "state/duck-a-map.sock")
check("a host with no truth says so (null port)", named.truth_port is None)
check("as_json reads back as the same host", outpost_host.parse(h.as_json(), h.source) == h)

for why, d, says in [("an unknown key", {**GOOD, "data": "/x"}, "unknown keys"),
                     ("another version", {**GOOD, "host": 2}, "version 1"),
                     ("another kind", {**GOOD, "kind": "gazebo"}, "kind"),
                     ("a robot with a path in it", {**GOOD, "robot": "../x"}, "robot"),
                     ("one Pollen checkout missing", {**GOOD, "pollen": {"microduck": "/a"}}, "pollen"),
                     ("a port out of range", {**GOOD, "truth_port": 70000}, "truth_port"),
                     ("a port that is a bool", {**GOOD, "truth_port": True}, "truth_port"),
                     ("a socket key not known", {**GOOD, "sockets": {"lidar": "/c"}}, "sockets")]:
    msg = refused(d)
    check(f"refused: {why}, the reason named with the file", says in msg and "bad.json" in msg, msg)

os.environ.pop(outpost_host.ENV, None)
missing = tmp / "none" / "host.json"
try:
    outpost_host.load(missing)
    msg = ""
except HostError as e:
    msg = str(e)
check("a missing host file is an error that names the file and `simhost init` (no fallback)",
      str(missing) in msg and "simhost init" in msg, msg)
os.environ[outpost_host.ENV] = str(write(GOOD, "from-env.json"))
check("$ROBOTICS_LAB_HOST is read when no file is given", outpost_host.where() == tmp / "from-env.json")
check("a file given wins over $ROBOTICS_LAB_HOST", outpost_host.where(tmp / "host.json") == tmp / "host.json")
os.environ.pop(outpost_host.ENV)
check("else the default under ~/.config", outpost_host.where() == Path(os.path.expanduser("~/.config/outpost/host.json")))

out = tmp / "init" / "host.json"
with contextlib.redirect_stdout(io.StringIO()):
    code = cli.main(["--host", str(out), "init", "--microduck", "/p/microduck", "--microduck-rl", "/p/rl"])
check("simhost init writes a host file that loads", code == 0 and outpost_host.load(out).microduck == Path("/p/microduck"))
err = io.StringIO()
with contextlib.redirect_stderr(err):
    code = cli.main(["--host", str(out), "init", "--microduck", "/q", "--microduck-rl", "/q"])
check("simhost init does not replace a host file without --force",
      code == 1 and outpost_host.load(out).microduck == Path("/p/microduck"), err.getvalue())
with contextlib.redirect_stdout(io.StringIO()):
    code = cli.main(["--host", str(out), "init", "--microduck", "/q", "--microduck-rl", "/q", "--truth-port", "0", "--force"])
check("--force replaces it; --truth-port 0 is a host with no truth",
      code == 0 and outpost_host.load(out).microduck == Path("/q") and outpost_host.load(out).truth_port is None)
shown = io.StringIO()
with contextlib.redirect_stdout(shown):
    code = cli.main(["--host", str(out), "show"])
check("simhost show prints the file read and its sockets", code == 0 and str(out) in shown.getvalue()
      and "duck-a-map.sock" in shown.getvalue(), shown.getvalue()[:200])
err = io.StringIO()
with contextlib.redirect_stderr(err):
    code = cli.main(["--host", str(missing), "show"])
check("a command with no host file exits 2 and says why", code == 2 and "no host file" in err.getvalue(), err.getvalue())

# The host's reset never calls a duck-sim that asks sudo with no terminal (docs/wip/DUCK-SIM-FOR-AGENTS.md).
(tmp / "microduck" / "scripts").mkdir(parents=True)
sim_script = tmp / "microduck" / "scripts" / "duck-sim"
sim_script.write_text('        if sudo systemctl is-active --quiet "$name" 2>/dev/null; then\n')
try:
    outpost_host.duck_sim(h)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("an unpatched duck-sim (sudo on every down) is refused, the patch named", "duck-sim-sudo-free-down.patch" in msg, msg)
ether_bare = "    # radio\n    sudo -n systemctl stop duck-ether 2>/dev/null || true\n"
ether_guarded = ("    if systemctl is-active --quiet duck-ether 2>/dev/null; then\n"
                 "        sudo -n systemctl stop duck-ether 2>/dev/null || true\n    fi\n")
sim_script.write_text('        if systemctl is-active --quiet "$name" 2>/dev/null; then\n' + ether_bare)
try:
    outpost_host.duck_sim(h)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("a duck-sim whose down runs sudo for the radio unit unasked is refused, the patch named",
      "duck-sim-sudo-free-ether.patch" in msg, msg)
sim_script.write_text('        if systemctl is-active --quiet "$name" 2>/dev/null; then\n' + ether_guarded)
check("a patched duck-sim is used, from the host's microduck checkout", outpost_host.duck_sim(h) == str(sim_script))

# Stopping mapd: the pid file's process is stopped only when it is mapd, and it is known on a host with no /proc (macOS: on
# the MacBook on 2026-11-21 mapd was left running and its pid file deleted, as the check read /proc only).
import subprocess  # noqa: E402
import sys  # noqa: E402

from outpost_host import simulator  # noqa: E402

(tmp / "state").mkdir(exist_ok=True)
for proc_root, where in ((Path("/proc"), "with /proc"), (tmp / "no-proc", "with no /proc (ps, as on macOS)")):
    simulator.PROC = proc_root
    stand_in = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "mapd", "--config", "x"])
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "not-the-map"])
    try:
        (tmp / "state" / "mapd.pid").write_text(str(other.pid))
        simulator.stop_mapd(h)
        check(f"{where}: a process that is not mapd is not stopped", other.poll() is None)
        (tmp / "state" / "mapd.pid").write_text(str(stand_in.pid))
        simulator.stop_mapd(h)
        stand_in.wait(5)
        check(f"{where}: mapd is stopped, and its pid file goes with it",
              stand_in.returncode is not None and not (tmp / "state" / "mapd.pid").exists(), stand_in.returncode)
    finally:
        for p in (stand_in, other):
            if p.poll() is None:
                p.kill()
                p.wait()
simulator.PROC = Path("/proc")

# RFC-0035: robotd scales its odometry by speed from a table the lab keeps; duck-sim appends it (our patch). The environment names
# the file, and a robotd whose settings lack it (an unpatched duck-sim ignores the variable) is refused, not walked uncorrected.
env = simulator._env(h, "backlash")
extra = Path(env.get("DUCK_SIM_ROBOTD_EXTRA", ""))
check("duck-sim is told where the lab's robotd settings are, and they hold the odometry's table",
      extra.is_file() and "[odometry]" in extra.read_text() and "scale_by_speed" in extra.read_text(), env.get("DUCK_SIM_ROBOTD_EXTRA"))
_run, _duck_sim = simulator.subprocess.run, simulator.duck_sim
simulator.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, "standing\n", "")
simulator.duck_sim = lambda host: "duck-sim"
try:
    (h.state / f"robotd-{h.robot}.toml").write_text("[policy]\nenabled = true\n")
    try:
        simulator.reset(h, "backlash")
        check("must fail: robotd's settings without [odometry] are refused", False)
    except RuntimeError as exc:
        check("must fail: robotd's settings without [odometry] are refused, naming the patch", simulator.ODOMETRY_PATCH in str(exc), str(exc))
finally:
    simulator.subprocess.run, simulator.duck_sim = _run, _duck_sim
    (h.state / f"robotd-{h.robot}.toml").unlink(missing_ok=True)

# ---- the truth sampler (RFC-0021 step 2): the runner's own reader of the body server ---------------------------------------
import math  # noqa: E402
import socketserver  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

from outpost_host.truth import Sampler  # noqa: E402


class FakeBody(socketserver.ThreadingTCPServer):
    """The body server's two ops a sampler uses; the trunk at x = sim_time (it moves 1 m per simulated second), its
    simulated time running at `rtf` of the wall clock. Counts its connections."""
    allow_reuse_address = daemon_threads = True

    def __init__(self, rtf: float, touching: bool = False):
        self.rtf, self.t0, self.connections, self.touching, self.asked = rtf, time.monotonic(), 0, touching, 0
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.server.connections += 1
        for line in self.rfile:
            req = json.loads(line)
            if req["op"] == "hello":
                out = {"ok": True}
            elif req["op"] == "touches":         # Pollen's own server has no such op; robotics-lab's patch adds it
                self.server.asked += 1
                out = ({"sim_time": 0.0, "touches": [{"part": "jaw_soft", "other": "wall", "first_t": 0.0, "last_t": 0.0, "depth_m": 0.001,
                                                       "steps": 1}] if self.server.asked == 2 else []}
                       if self.server.touching else {"error": "unknown op 'touches'"})
            else:
                st = (time.monotonic() - self.server.t0) * self.server.rtf
                yaw = 0.5
                out = {"trunk": [st, -1.0, 0.116], "sim_time": st, "positions": [0.1 * i for i in range(15)],
                       "imu": {"quat": [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]}}
            self.wfile.write((json.dumps(out) + "\n").encode())


body = FakeBody(rtf=0.5)
threading.Thread(target=body.serve_forever, daemon=True).start()
seen = []
port_host = outpost_host.parse({**GOOD, "truth_port": body.server_address[1]}, tmp / "fake.json")
sampler = Sampler(port_host, on_sample=seen.append, hz=50).start()
first = sampler.latest
time.sleep(0.6)
sampler.stop()
check("start() returns with a sample in hand: the trunk's x, y, yaw, its height and orientation",
      first is not None and first.pose[1] == -1.0 and abs(first.pose[2] - 0.5) < 1e-9 and first.z == 0.116
      and len(first.quat) == 4, first)
check("... and the 15 joint positions as the body server answers them, in its order (a contact check poses the model with them)",
      first.joints == tuple(0.1 * i for i in range(15)), first.joints)
check("samples come on their own thread, at about the rate asked (50 Hz for 0.6 s)", 20 <= len(seen) <= 40, len(seen))
check("each sample carries the host's wall clock (what a navigator row is paired by) and the runner's own t, in order",
      all(abs(s.wall_ns - time.time_ns()) < 5e9 for s in seen) and [s.t for s in seen] == sorted(s.t for s in seen))
check("the real-time factor is the simulated time against the wall clock (0.5 here)", abs(sampler.rtf() - 0.5) < 0.05,
      sampler.rtf())
check("one connection to the body server", body.connections == 1, body.connections)
check("a body server without the touches op (Pollen's own): the sampler says so and every sample's touches are None",
      sampler.touching is False and all(s.touches is None for s in seen), sampler.touching)
clock = sampler.clock()
check("the clock is the simulated seconds beside the wall seconds and their ratio (0.5 here)",
      clock is not None and abs(clock["rtf"] - 0.5) < 0.05 and abs(clock["sim_s"] / clock["wall_s"] - 0.5) < 0.05 and 0.3 < clock["wall_s"] < 1.5, clock)
check("must fail: 0.5 in 0.6 s of wall time is not evaluated (RTF_MIN_WALL_S, 5 s: the first samples are noise)", sampler.rtf_low() is None)
real_min = outpost_host.truth.RTF_MIN_WALL_S
outpost_host.truth.RTF_MIN_WALL_S = 0.3
check("past the minimum wall time a factor of 0.5 is under RTF_LOW (0.95) and the clock comes back", outpost_host.truth.RTF_LOW == 0.95
      and sampler.rtf_low() == sampler.clock(), sampler.rtf_low())
check("must fail: ... and not under a threshold of 0.4", sampler.rtf_low(0.4) is None)
outpost_host.truth.RTF_MIN_WALL_S = real_min
try:
    Sampler(outpost_host.parse({**GOOD, "truth_port": None}, tmp / "none.json"))
    msg = ""
except ValueError as e:
    msg = str(e)
check("a host with no truth has no sampler, and says so", "no truth" in msg, msg)
probed = Sampler(port_host, hz=50).probe()
time.sleep(0.2)
got = []
check("probe() connects and knows the touches op but takes no sample: latest is None and the clock has not started",
      probed.touching is False and probed.latest is None and probed.samples == 0 and probed._thread is None, (probed.touching, probed.samples))
probed.on_sample = got.append
probed.start()
time.sleep(0.1)
probed.stop()
check("an on_sample set after probe() is given the first sample, at the sampler's start",
      got and got[0] is not None and got[0].t < 0.05 and probed.samples >= len(got), [s.t for s in got[:3]])
body2 = FakeBody(rtf=1.0)
threading.Thread(target=body2.serve_forever, daemon=True).start()
gone = Sampler(outpost_host.parse({**GOOD, "truth_port": body2.server_address[1]}, tmp / "gone.json"), hz=50).start()
body2.shutdown()
body2.server_close()
gone._body._sock.shutdown(2)          # the body server gone: the next read fails
time.sleep(0.3)
check("a body server that goes away stops the sampler with the error said (an evaluator with no truth must know)",
      gone.error is not None, gone.error)
gone.stop()
duck_reader = outpost_host.truth_reader(port_host)       # the kind's reader on the host (RFC-0028 step 4), before the body server goes
r = duck_reader.read()
duck_reader.close()
check("the duck kind's reader: the body server's trunk, as (pose, z, quat, sim_time)", r[0][1] == -1.0 and abs(r[0][2] - 0.5) < 1e-9 and r[1] == 0.116
      and len(r[2]) == 4 and r[3] is not None, r)
body.shutdown()
patched = FakeBody(rtf=1.0, touching=True)
threading.Thread(target=patched.serve_forever, daemon=True).start()
got_t = []
tsampler = Sampler(outpost_host.parse({**GOOD, "truth_port": patched.server_address[1]}, tmp / "touch.json"), on_sample=got_t.append, hz=50).start()
time.sleep(0.2)
tsampler.stop()
patched.shutdown()
check("a patched body server: the sampler asks for touches once at start (dropping what touched before the run), then with every sample",
      tsampler.touching and patched.asked >= len(got_t) + 1, (patched.asked, len(got_t)))
check("... and each sample carries the touches taken since the sample before (here one, in the first sample)",
      [len(s.touches) for s in got_t[:2]] == [1, 0] and got_t[0].touches[0]["other"] == "wall", [s.touches for s in got_t[:2]])

# ---- the host kind mujoco, gate_program nxt-web (RFC-0025 §3.4, NXT-D0, RFC-0037 step 4, ADR-0040 decision 10): nxt-web --sim; no Pollen keys; a restart; a truth over HTTP --
import stat  # noqa: E402
import urllib.error  # noqa: E402

from outpost_host import mujoco  # noqa: E402

# nxt-web's own interpreter, which the parse asks whether MuJoCo imports (it does here: `exit 0`)
_stub = tmp / "nxt-web" / ".venv" / "bin"
_stub.mkdir(parents=True)
(_stub / "python").write_text("#!/bin/sh\nexit 0\n")
(_stub / "python").chmod(0o755)

NXT = {"host": 1, "kind": "mujoco", "robot": "nxt-1", "state": str(tmp / "nxt-state"), "gate_program": "nxt-web", "gate": "127.0.0.1:8124",
       "truth_port": 8123, "project": str(tmp / "nxt-web"), "scene": str(tmp / "scene.json"), "start": [0.5, -1, 1.5], "params": None}
nh = outpost_host.load(write(NXT, "nxt.json"))
check("an nxt host file loads as a MujocoHost, the kind kept, the nxt-web program found in the project's venv",
      isinstance(nh, outpost_host.MujocoHost) and nh.kind == "mujoco" and nh.gate_program == "nxt-web" and nh.program == tmp / "nxt-web" / ".venv" / "bin" / "nxt-web"
      and nh.model is None and nh.start == (0.5, -1.0, 1.5) and nh.scene == tmp / "scene.json" and nh.params is None, nh)
check("its truth port is nxt-web's own, and it names two connections: the truth and the gate socket",
      nh.truth_port == 8123 and nh.connections() == {"truth": "http://127.0.0.1:8123", "gate": "127.0.0.1:8124"}, nh.connections())
ng = outpost_host.parse({**NXT, "gate": "127.0.0.1:9001"}, tmp / "ng.json")
check("a gate the file names is the connection, kept through its json", ng.connections()["gate"] == "127.0.0.1:9001"
      and outpost_host.parse(ng.as_json(), ng.source) == ng)
nd = outpost_host.parse({k: v for k, v in NXT.items() if k != "truth_port"}, tmp / "nd.json")
check("an absent truth_port is the gate's port less one (nxt-web's own pair, HTTP then the gate)", nd.truth_port == 8123, nd.truth_port)
# what a caller asks of a kind about its sockets (RFC-0028 rule 1): `sockets` is the duck's field, not the NXT's
check("the duck's socket by name, through the kind", outpost_host.socket(h, "robot") == h.sockets["robot"] and outpost_host.socket(h, "camera") == h.sockets["camera"])
check("a name the kind has no socket for is None (the duck's and the NXT's both)", outpost_host.socket(h, "lidar") is None and outpost_host.socket(nh, "robot") is None
      and outpost_host.socket(nh, "camera") is None and outpost_host.socket(nh, "gate") is None)
check("a socket a caller cannot do without: the duck's is given, the NXT's is a HostError naming the file, the kind and the socket",
      outpost_host.require_socket(h, "gate") == h.sockets["gate"], outpost_host.require_socket(h, "gate"))
try:
    outpost_host.require_socket(nh, "robot")
    said = ""
except HostError as e:
    said = str(e)
check("... a HostError", str(nh.source) in said and nh.kind in said and "'robot'" in said, said)
check("an nxt host reads back from its own json", outpost_host.parse(nh.as_json(), nh.source) == nh)
nt = outpost_host.parse({**NXT, "takeover_names": str(tmp / "names.txt")}, tmp / "nt.json")
check("takeover_names is read as a path, kept through its json, and absent means None",
      nt.takeover_names == tmp / "names.txt" and outpost_host.parse(nt.as_json(), nt.source) == nt and nh.takeover_names is None)
check("an nxt host has no Pollen fields: a duck field is an AttributeError at once",
      not any(hasattr(nh, a) for a in ("microduck", "sockets", "cargo_bin", "scenarios", "scene_dir")))
check("the duck's host is the same class and fields as before", isinstance(h, outpost_host.Host) and h.kind == "pollen-duck-sim")
check("the table has the two kinds, each with the sensor kinds it simulates",
      list(outpost_host.KINDS) == ["pollen-duck-sim", "mujoco"] and outpost_host.KINDS["mujoco"].simulates == ("range", "gyro")
      and "tof8x8" in outpost_host.KINDS["pollen-duck-sim"].simulates)
try:
    outpost_host.parse({**NXT, "kind": "nxt-kinematic-sim"}, tmp / "gone.json")    # boundaries: allow-removed
    said = ""
except outpost_host.HostError as e:
    said = str(e)
check("the kind nxt-kinematic-sim is gone: a host file naming it is a HostError that says it was removed (ADR-0039) and what to use",  # boundaries: allow-removed
      "nxt-kinematic-sim" in said and "removed" in said and "ADR-0039" in said and "'mujoco'" in said, said)  # boundaries: allow-removed
for old in ("nxt-mujoco-sim", "ev3-mujoco-sim"):
    try:
        outpost_host.parse({**NXT, "kind": old}, tmp / "old.json")
        said = ""
    except outpost_host.HostError as e:
        said = str(e)
    check(f"the kind {old} is replaced: a host file naming it is a HostError that names mujoco and the gate_program, and the file", "'mujoco'" in said and "gate_program" in said and "old.json" in said, said)

# what a caller asks of a kind about its truth (RFC-0028 step 1): never the field itself
check("the duck's host with a truth port has a truth, at loopback (where the body server listens) and that port",
      outpost_host.has_truth(h) is True and outpost_host.truth_address(h) == ("127.0.0.1", 7801), outpost_host.truth_address(h))
check("the duck's host file with `truth_port: null` (the real duck) has no truth and no address",
      outpost_host.has_truth(named) is False and outpost_host.truth_address(named) is None, outpost_host.truth_address(named))
check("the nxt host has a truth, at its truth port (nxt-web's own)",
      outpost_host.has_truth(nh) is True and outpost_host.truth_address(nh) == ("127.0.0.1", 8123), outpost_host.truth_address(nh))
nb = outpost_host.parse({**NXT, "gate": "nxt-box:8201", "truth_port": 8200}, tmp / "nb.json")
check("the nxt kind's address names the gate's host as the file does, not loopback",
      outpost_host.truth_address(nb) == ("nxt-box", 8200), outpost_host.truth_address(nb))
for fn in (outpost_host.has_truth, outpost_host.truth_address):
    try:
        fn(type("X", (), {"kind": "gazebo"})())
        ok = False
    except KeyError:
        ok = True
    check(f"{fn.__name__} of a host whose kind the table does not know is a KeyError, not a guess", ok)
check("the table's entries hold both answers", all(callable(k.has_truth) and callable(k.truth_address) for k in outpost_host.KINDS.values()))

# the kind's world file for a lab scene (RFC-0028 step 2): the duck's MJCF, the NXT's own scene.json
import math  # noqa: E402
from dataclasses import dataclass  # noqa: E402


@dataclass(frozen=True)
class Piece:
    """The shape of outpost_runner.scene.Box that a world writer reads; simhost cannot import the runner, and takes the scene by it."""
    name: str
    cx: float
    cy: float
    hx: float
    hy: float
    z0: float
    z1: float
    yaw: float = 0.0


@dataclass
class Lab:
    id: str
    boxes: list
    floors: list


lab = Lab("t-s1", [Piece("wall_n", 1.25, 0.475, math.hypot(1.5, 0.15) / 2, 0.02, 0.0, 0.5, math.atan2(0.15, 1.5))],
          [Piece("floor", 1.0, 0.0, 1.5, 0.4, -0.05, 0.0), Piece("low", 3.0, 0.0, 0.5, 0.4, -0.25, -0.2)])
up = h.scene_dir
(up / "assets").mkdir(parents=True)
SOURCE = ('<mujoco model="scene">\n    <include file="robot_groundcontact_backlash.xml" />\n    <worldbody>\n'
          '        <geom name="floor" size="0 0 0.05" pos="0 0 0" type="plane" material="groundplane" />\n'
          '    </worldbody>\n    <keyframe><key name="SIT" qpos="0"/></keyframe>\n</mujoco>\n')
(up / "scene_backlash.xml").write_text(SOURCE)
# Written by outpost_runner.scene.mjcf (before it moved here) for these pieces and this upstream file, byte for byte but the header line,
# which named outpost_runner and now names simhost.
WORLD = ('<mujoco model="scene">\n    <include file="{up}/robot_allcollisions_backlash.xml" />\n    <worldbody>\n'
         '        <geom name="floor" type="box" size="1.5000 0.4000 0.0250" pos="1.0000 0.0000 -0.0250" quat="1.000000 0 0 0.000000" rgba="0.45 0.5 0.55 1"/>\n'
         '        <geom name="low" type="box" size="0.5000 0.4000 0.0250" pos="3.0000 0.0000 -0.2250" quat="1.000000 0 0 0.000000" rgba="0.35 0.25 0.35 1"/>\n'
         '        <geom name="wall_n" type="box" size="0.7537 0.0200 0.2500" pos="1.2500 0.4750 0.2500" quat="0.998759 0 0 0.049814" rgba="0.75 0.75 0.78 1"/>\n'
         '    </worldbody>\n    <keyframe><key name="SIT" qpos="0"/></keyframe>\n</mujoco>\n').format(up=up)
HEADER = "<!-- Generated by robotics-lab simhost (t-s1); do not edit. -->\n"
w = outpost_host.world(h, lab)
check("the duck's world is the scenario's scene.xml under the host's scenarios, the file its reset takes",
      w == h.scenarios / "t-s1" / "scene.xml" and w.exists(), w)
check("... its text what outpost_runner.scene.mjcf wrote for the same pieces: upstream's file with the full-collision robot by absolute path, "
      "no floor plane, a geom per slab then per box, the keyframes kept", w.read_text() == HEADER + WORLD)
check("... with `assets` linked to Pollen's, which the robot's meshdir is relative to", (w.parent / "assets").resolve() == (up / "assets").resolve())
check("the same scene written again is the same file", outpost_host.world(h, lab).read_text() == HEADER + WORLD)
elsewhere = tmp / "elsewhere"
w2 = outpost_host.world(h, lab, elsewhere)
check("an output folder given is where the scenario's folder goes, and the file is the same",
      w2 == elsewhere / "t-s1" / "scene.xml" and w2.read_text() == HEADER + WORLD and (w2.parent / "assets").resolve() == (up / "assets").resolve(), w2)
(up / "scene_backlash.xml").write_text("<mujoco/>")
try:
    outpost_host.world(h, lab, tmp / "other")
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("an upstream scene of another shape is refused, not half-replaced, naming the writer to update", "scene_backlash.xml changed shape" in msg
      and "outpost_host.duckworld" in msg and not (tmp / "other" / "t-s1" / "scene.xml").exists(), msg)
(up / "scene_backlash.xml").write_text(SOURCE)

@dataclass
class OnDisk:
    path: Path | None


apartment = OnDisk(tmp / "scenes" / "apartment" / "scene.json")
before = sorted(tmp.rglob("*"))
check("the nxt kind's world is the scene's own scene.json, and it writes nothing (the file need not even exist)",
      outpost_host.world(nh, apartment, tmp / "nxt-out") == tmp / "scenes" / "apartment" / "scene.json"
      and not (tmp / "nxt-out").exists() and sorted(tmp.rglob("*")) == before)
try:
    outpost_host.world(nh, OnDisk(None))
    msg = ""
except ValueError as e:
    msg = str(e)
check("a scene with no file of its own is no world for the nxt kind: refused, not a guess", "scene.json" in msg, msg)
try:
    outpost_host.world(nh, lab)
    msg = ""
except ValueError as e:
    msg = str(e)
check("a scene of the duck's shape (pieces, no file) is refused by the nxt kind the same way", "scene.json" in msg, msg)
try:
    outpost_host.world(type("X", (), {"kind": "gazebo"})(), lab)
    ok = False
except KeyError:
    ok = True
check("world of a host whose kind the table does not know is a KeyError, not a guess", ok)
check("the table's entries hold a world each", all(callable(k.world) for k in outpost_host.KINDS.values()))

# the kind's contact source (RFC-0028 step 3, ADR-0029): which one the host has, its name and time resolution, the checker's command
from outpost_host.truth import Sample  # noqa: E402

script = tmp / "contacts.py"
script.write_text("# the robot's checker, given by the runner\n")
checkout_py = h.microduck_rl / ".venv" / "bin" / "python"
checkout_py.parent.mkdir(parents=True)
checkout_py.write_text("")
want_cmd = [str(checkout_py), str(script), "--obstacles", "door_n,door_s"]
live = outpost_host.contacts(h, tsampler, {"door_s", "door_n"}, {"floor"}, script)
check("the duck on a patched body server: the simulator's touches, by 'simulator', at the body server's physics step (0.005 s: its TIMESTEP)",
      live.by == "simulator" and live.step_s == 0.005, live)
check("... with the checker's command beside it (the host's MuJoCo python, the robot's script, the scene's obstacles by name, sorted)",
      live.command == want_cmd, live.command)
dead = outpost_host.contacts(h, sampler, {"door_s", "door_n"}, {"floor"}, script)
check("the duck on a body server without the op: MuJoCo's check of the recorded poses, by 'mujoco', at the truth sample period (0.02 s here, 50 Hz)",
      dead.by == "mujoco" and dead.step_s == sampler.period == 0.02 and dead.command == want_cmd, dead)
check("a sampler at the default rate says 0.05 s, the truth's 20 Hz", outpost_host.contacts(h, Sampler(h, hz=outpost_host.truth.HZ), {"a"}, (), script).step_s == 0.05)
check("without obstacles the command carries no --obstacles", outpost_host.contacts(h, sampler, (), (), script).command == want_cmd[:2])
check("must fail: the duck with no touches and no checker script given: no source (the run gets no verdict)",
      outpost_host.contacts(h, sampler, {"door_s"}, {"floor"}, None) is None)
check("must fail: ... nor with a script that is not there", outpost_host.contacts(h, sampler, {"door_s"}, {"floor"}, tmp / "nothing.py") is None)
checkout_py.unlink()
check("must fail: ... nor with no MuJoCo python in the host's checkout (scripts/host-setup not run)",
      outpost_host.contacts(h, sampler, {"door_s"}, {"floor"}, script) is None)
bare = outpost_host.contacts(h, tsampler, {"door_s"}, {"floor"}, script)
check("the simulator's touches without the checker: still the simulator's, no command (no gaps, no pairs)",
      bare.by == "simulator" and bare.command is None, bare)
nx = outpost_host.contacts(nh, sampler, {"door_s"}, {"floor"}, script)
check("the nxt kind: the footprint circle, by 'circle', at the truth sample period, no command (it has no Pollen checkout to run one from)",
      nx.by == "circle" and nx.step_s == 0.02 and nx.command is None, nx)
check("... whatever the sampler says of touches", outpost_host.contacts(nh, tsampler, set(), set(), None).by == "circle")
try:
    outpost_host.contacts(type("X", (), {"kind": "gazebo"})(), sampler, set())
    ok = False
except KeyError:
    ok = True
check("contacts of a host whose kind the table does not know is a KeyError, not a guess", ok)
check("the table's entries hold a contact source each", all(callable(k.contacts) for k in outpost_host.KINDS.values()))

# what a source keeps from each truth sample: a floor's touch is the foot standing (counted, not kept), an obstacle's is kept with its run time
TOUCH = {"part": "foot_left", "other": "door_s", "first_t": 10.0, "last_t": 10.01, "depth_m": 0.001, "steps": 3}
FLOOR = {**TOUCH, "other": "floor", "depth_m": 0.0002}
src = outpost_host.contacts(h, tsampler, {"door_s"}, {"floor"}, None)


def at(t, touches, sim=10.04):
    return Sample(0, t, (0.0, 0.0, 0.0), 0.116, (1.0, 0.0, 0.0, 0.0), sim, None, touches)


check("poll: a sample with a floor touch alone keeps nothing and counts a floor sample",
      src.poll(at(1.0, (FLOOR,))) == [] and src.floor_samples == 1 and src.touches == [])
kept = src.poll(at(2.0, (FLOOR, TOUCH)))
check("poll: ... a floor and an obstacle together keeps the obstacle's (what the truth log writes), counts the floor",
      kept == [TOUCH] and src.floor_samples == 2, kept)
check("... its time on the run's clock is the sample's, less how long before it in simulated time (2.0 - (10.04 - 10.0)), and the sample's own",
      src.touches == [{**TOUCH, "t": 1.96, "sample_t": 2.0}], src.touches)
src.poll(at(3.0, None, sim=None))
src.poll(at(4.0, (TOUCH,), sim=None))
check("a sample with no touches (None: no op) changes nothing; a touch with no simulated time is placed at the sample's own time",
      src.floor_samples == 2 and [x["t"] for x in src.touches] == [1.96, 4.0], src.touches)
other = outpost_host.contacts(h, tsampler, {"door_s"}, {"floor"}, None)
check("a source's record is its own (a second run starts empty)", other.touches == [] and other.floor_samples == 0)

# where the simulator's source is, for a run's build (runfile.build records its commit); and the file a scene id was written to
check("the duck's simulator source is its microduck_rl checkout; the nxt kind names none",
      outpost_host.checkout(h) == h.microduck_rl == tmp / "rl" and outpost_host.checkout(nh) is None, outpost_host.checkout(h))
try:
    outpost_host.checkout(type("X", (), {"kind": "gazebo"})())
    ok = False
except KeyError:
    ok = True
check("checkout of a host whose kind the table does not know is a KeyError, not a guess", ok)
check("the table's entries hold a checkout each", all(callable(k.checkout) for k in outpost_host.KINDS.values()))
from outpost_host.duckworld import world_file  # noqa: E402

check("world_file: the scene file a scene id was written to, which is where world writes it, default or under an output folder",
      world_file(h, "t-s1") == outpost_host.world(h, lab) == h.scenarios / "t-s1" / "scene.xml"
      and world_file(h, "t-s1", tmp / "elsewhere") == outpost_host.world(h, lab, tmp / "elsewhere"), world_file(h, "t-s1"))

for why, d, says in [("a Pollen key on the nxt kind (a duck file copied over)", {**NXT, "pollen": {"microduck": "/a", "microduck_rl": "/b"}}, "unknown keys"),
                     ("cargo_bin on the nxt kind", {**NXT, "cargo_bin": "~/.cargo/bin"}, "unknown keys"),
                     ("sockets on the nxt kind", {**NXT, "sockets": {}}, "unknown keys"),
                     ("the old nxt_web block", {**NXT, "nxt_web": {}}, "unknown keys"),
                     ("a truth_port that is the gate's", {**NXT, "truth_port": 8124}, "truth_port"),
                     ("a truth_port that is a string", {**NXT, "truth_port": "8123"}, "truth_port"),
                     ("no project", {k: v for k, v in NXT.items() if k != "project"}, "project"),
                     ("no gate_program", {k: v for k, v in NXT.items() if k != "gate_program"}, "gate_program"),
                     ("a gate_program it does not know", {**NXT, "gate_program": "gazebo"}, "gate_program"),
                     ("a model on nxt-web, which has its robot built in", {**NXT, "model": "/m.xml"}, "model"),
                     ("a gate that is a URL", {**NXT, "gate": "http://127.0.0.1:8124"}, "gate"),
                     ("a gate with no port", {**NXT, "gate": "127.0.0.1"}, "gate"),
                     ("no gate", {k: v for k, v in NXT.items() if k != "gate"}, "gate"),
                     ("no scene", {k: v for k, v in NXT.items() if k != "scene"}, "scene"),
                     ("a start of two numbers", {**NXT, "start": [0, 0]}, "start"),
                     ("a start with a string in it", {**NXT, "start": [0, 0, "x"]}, "start"),
                     ("a robot with a path in it", {**NXT, "robot": "a/b"}, "robot"),
                     ("a takeover_names that is a list, not a path", {**NXT, "takeover_names": ["a"]}, "takeover_names"),
                     ("an empty takeover_names", {**NXT, "takeover_names": ""}, "takeover_names"),
                     ("a duck key missing is not asked of the nxt kind, but a wrong version is", {**NXT, "host": 2}, "version 1")]:
    msg = refused(d)
    check(f"refused: {why}, the reason named with the file", says in msg and "bad.json" in msg, msg)



from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


def stand_in(pose, connected=True, truth=True):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/api/status":
                body, code = {"connected": connected}, 200
            elif self.path == "/api/sim/truth" and truth:
                body, code = {"wall_ns": time.time_ns(), "pose": list(pose)}, 200
            else:
                body, code = {"ok": False}, 404
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


web = stand_in((1.0, 2.0, 0.5))
live = outpost_host.parse({**NXT, "gate": f"127.0.0.1:{web.server_address[1] + 1}", "truth_port": web.server_address[1]}, tmp / "live.json")
wall, pose = mujoco.read_truth(live)
check("the truth reader gives (wall_ns, pose) from nxt-web's own port", abs(wall - time.time_ns()) < 5e9 and pose == (1.0, 2.0, 0.5), (wall, pose))
got = []
nsampler = Sampler(live, on_sample=got.append, hz=50).start()
first = nsampler.latest
time.sleep(0.2)
nsampler.stop()
check("a Sampler works on an nxt host: z is 0, the quaternion is the yaw alone, there is no sim_time and so no rtf",
      first.pose == (1.0, 2.0, 0.5) and first.z == 0.0 and first.sim_time is None and nsampler.rtf() is None and first.joints is None
      and abs(first.quat[0] - math.cos(0.25)) < 1e-12 and abs(first.quat[3] - math.sin(0.25)) < 1e-12 and first.quat[1] == first.quat[2] == 0.0
      and len(got) >= 3, first)
# the reader a caller asks of the host kind (RFC-0028 step 4): the same read() for both kinds, no kind named by the caller
reader = outpost_host.truth_reader(live)
r = reader.read()
reader.close()
check("the nxt kind's reader: read() gives (pose, z, quat, sim_time) and close() is safe", r[0] == (1.0, 2.0, 0.5) and r[1] == 0.0 and len(r[2]) == 4 and r[3] is None, r)
try:
    outpost_host.truth_reader(named)
    refused = None
except ValueError as e:
    refused = str(e)
check("must fail: no reader for a duck host file with truth_port null: refused saying so, never a connection to None", refused is not None and "no truth" in refused, refused)
try:
    outpost_host.truth_reader(type("X", (), {"kind": "gazebo"})())
    ok = False
except KeyError:
    ok = True
check("truth_reader of a host whose kind the table does not know is a KeyError, not a guess", ok)
web.shutdown()
web.server_close()
web = stand_in((0, 0, 0), truth=False)
live404 = outpost_host.parse({**NXT, "gate": f"127.0.0.1:{web.server_address[1] + 1}", "truth_port": web.server_address[1]}, tmp / "live.json")
try:
    mujoco.read_truth(live404)
    code = None
except urllib.error.HTTPError as e:
    code = e.code
check("outside --sim the truth is a 404, never a made-up pose", code == 404, code)
web.shutdown()
web.server_close()

# The reset: a stand-in nxt-web (a script of that name serving the two routes at --start) is started, answered, and found settled.
proj = tmp / "nxt-web"
(proj / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
exe = proj / ".venv" / "bin" / "nxt-web"
exe.write_text(f"""#!{sys.executable}
import json, math, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
a = sys.argv
port, start = int(a[a.index("--port") + 1]), [float(v) for v in a[a.index("--start") + 1:a.index("--start") + 4]]
mode = open("{tmp}/mode").read().strip()
if mode == "die":
    sys.exit(3)
pose = [start[0], start[1], math.radians(start[2]) + (0.5 if mode == "drift" else 0.0)]
class H(BaseHTTPRequestHandler):
    def log_message(self, *x): pass
    def do_GET(self):
        body = {{"connected": True}} if self.path == "/api/status" else {{"wall_ns": time.time_ns(), "pose": pose}}
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
print(" ".join(a[1:]), flush=True)
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
""")
exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
probe = socket.socket()
probe.bind(("127.0.0.1", 0))
free = probe.getsockname()[1]
probe.close()
rh = outpost_host.parse({**NXT, "gate": f"127.0.0.1:{free + 1}", "truth_port": free, "project": str(proj)}, tmp / "reset.json")
mujoco.SETTLE_S = 3.0
(tmp / "mode").write_text("ok")
outpost_host.reset(rh)
log = (rh.state / "nxt-web.log").read_text()
check("reset starts nxt-web --sim with the host's scene, port and start pose (yaw in degrees), and returns settled at it",
      f"--sim --world {tmp / 'scene.json'}" in log and f"--port {free}" in log and "--start 0.5 -1.0 85.9" in log
      and f"--gate-host 127.0.0.1 --gate-port {free + 1}" in log
      and mujoco._at_start(rh) and (rh.state / "nxt-web.pid").exists(), log)
check("with no takeover_names nxt-web is not given the flag (nobody may take the lock)", "--takeover-names" not in log, log)
first_pid = int((rh.state / "nxt-web.pid").read_text())
rt = outpost_host.parse({**NXT, "gate": f"127.0.0.1:{free + 1}", "truth_port": free, "project": str(proj), "takeover_names": str(tmp / "names.txt")},
                   tmp / "reset-names.json")
outpost_host.reset(rt)
check("with takeover_names the same nxt-web is started with --takeover-names FILE, so the host file is the whole story",
      f"--takeover-names {tmp / 'names.txt'}" in (rt.state / "nxt-web.log").read_text(), (rt.state / "nxt-web.log").read_text())
outpost_host.down(rt)
outpost_host.reset(rh, str(tmp / "other.json"))
second_pid = int((rh.state / "nxt-web.pid").read_text())
check("a second reset stops the first process, starts another, and takes the scene given instead of the host's",
      not mujoco.command_of(first_pid) and second_pid != first_pid and f"--world {tmp / 'other.json'}" in (rh.state / "nxt-web.log").read_text())
squatter = stand_in((0, 0, 0))
squat = outpost_host.parse({**NXT, "state": str(tmp / "squat-state"), "gate": f"127.0.0.1:{squatter.server_address[1] + 1}", "truth_port": squatter.server_address[1],
                            "project": str(proj)}, tmp / "squat.json")
try:
    outpost_host.reset(squat)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("something already answering at the address that this reset did not start is an error, not a pass", "did not start" in msg, msg)
squatter.shutdown()
squatter.server_close()
outpost_host.down(rh)
check("down stops it and removes the pid file", not mujoco.command_of(second_pid) and not (rh.state / "nxt-web.pid").exists())

# ---- MuJoCo is the LEGO kind's one engine (RFC-0037 step 4, ADR-0039): the parse asks nxt-web's venv; nxt-web is started with no --engine -------
check("no kind names an engine: MuJoCo is the only one the LEGO robots have, and the duck's is not a choice", not any(hasattr(k, "engine") for k in outpost_host.KINDS.values()))
pyexe = proj / ".venv" / "bin" / "python"           # nxt-web's own interpreter: the parse asks it whether MuJoCo imports
MJ = {**NXT, "state": str(tmp / "mj-state"), "gate": f"127.0.0.1:{free + 1}", "truth_port": free, "project": str(proj)}


def refused(d):
    try:
        outpost_host.parse(d, tmp / "mj.json")
    except outpost_host.HostError as e:
        return str(e)
    return ""


pyexe.unlink()
msg = refused(MJ)
check("a host is refused when nxt-web's venv has no interpreter, naming the sync that installs MuJoCo",
      "MuJoCo" in msg and "uv sync --extra mujoco" in msg and str(proj) in msg, msg)
pyexe.write_text("#!/bin/sh\nexit 1\n")             # `import mujoco` fails
pyexe.chmod(pyexe.stat().st_mode | stat.S_IXUSR)
msg = refused(MJ)
check("a host is refused when MuJoCo does not import in nxt-web's venv", "MuJoCo" in msg and "uv sync --extra mujoco" in msg, msg)
pyexe.write_text("#!/bin/sh\nexit 0\n")             # `import mujoco` works
mh = outpost_host.parse(MJ, tmp / "mj.json")
check("with MuJoCo importable it loads as a MujocoHost, and reads back from its json",
      isinstance(mh, outpost_host.MujocoHost) and mh.kind == "mujoco" and outpost_host.parse(mh.as_json(), mh.source) == mh)
cmd_mj = mujoco._command(mh, None)
check("the command line it builds is nxt-web --sim, and names no engine (nxt-web has one)", "--sim" in cmd_mj and "--engine" not in cmd_mj, cmd_mj)
outpost_host.reset(mh)
check("reset starts nxt-web and settles at the start pose", "--sim" in (mh.state / "nxt-web.log").read_text() and mujoco._at_start(mh),
      (mh.state / "nxt-web.log").read_text())
outpost_host.down(mh)
check("a host with no connector block starts no connector and has no robot or depth socket",
      not (mh.state / "lego-connect.pid").exists() and outpost_host.socket(mh, "robot") is None and outpost_host.socket(mh, "depth") is None
      and "connector" not in mh.as_json())

# ---- the connector block (RFC-0038 step 9b): lego-connect started in front of the gate once nxt-web has settled ----------------------
CONN = {"sprocket_diameter_m": 0.0382, "track_width_m": 0.4}
repo = tmp / "repo"                          # a checkout of its own, so the defaults land inside the test's folder: <repo>/apps/nxt-web
shutil.copytree(proj, repo / "apps" / "nxt-web")
MJ = {**MJ, "project": str(repo / "apps" / "nxt-web")}
ch = outpost_host.parse({**MJ, "connector": CONN}, tmp / "conn.json")
check("a connector block: the defaults are the nxt-web checkout's neighbours (lego-connect's venv, the NXT's profile), no robot file",
      ch.connector.program == repo / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect"
      and ch.connector.profile == repo / "robots" / "nxt-shooterbot" / "profile.json" and ch.connector.robot_file is None
      and ch.connector.sprocket_diameter_m == 0.0382 and ch.connector.track_width_m == 0.4)
check("it reads back from its json, the resolved paths written", outpost_host.parse(ch.as_json(), ch.source) == ch and ch.as_json()["connector"]["program"] == str(ch.connector.program))
check("it names the robot and depth sockets, `<robot>.sock` and `<robot>-tof.sock` in the state folder, and no map, gate or camera socket",
      outpost_host.socket(ch, "robot") == ch.state / "nxt-1.sock" and outpost_host.socket(ch, "depth") == ch.state / "nxt-1-tof.sock"
      and all(outpost_host.socket(ch, n) is None for n in ("map", "gate", "camera")) and outpost_host.require_socket(ch, "depth") == ch.state / "nxt-1-tof.sock", outpost_host.socket(ch, "robot"))
for why, c, says in [("no geometry", {}, "connector"), ("a width only", {"track_width_m": 0.4}, "connector"),
                     ("a key it does not know", {**CONN, "gate": "x"}, "connector"),
                     ("a width of zero", {**CONN, "track_width_m": 0}, "track_width_m"), ("a width that is text", {**CONN, "track_width_m": "0.4"}, "track_width_m"),
                     ("a diameter that is a bool", {**CONN, "sprocket_diameter_m": True}, "sprocket_diameter_m"),
                     ("an empty program", {**CONN, "program": ""}, "program"), ("a robot file that is a list", {**CONN, "robot_file": ["a"]}, "robot_file")]:
    msg = refused({**MJ, "connector": c})
    check(f"refused: a connector with {why}, the reason named with the file", says in msg and "mj.json" in msg, msg)
msg = refused({**MJ, "connector": "yes"})
check("refused: a connector that is not a block", "connector" in msg, msg)

# a stand-in lego-connect: the arguments it was given in its log, the two sockets (hello, and robot.state once `cmode` allows) until SIGTERM
conn_exe = repo / "libs" / "legoconnect" / ".venv" / "bin" / "lego-connect"
conn_exe.parent.mkdir(parents=True)
conn_exe.write_text(f"""#!{sys.executable}
import json, os, signal, socket, sys, threading
a = sys.argv
mode = open("{tmp}/cmode").read().strip()
if mode == "die":
    sys.exit(4)
print(" ".join(a[1:]), flush=True)
paths = [a[a.index("--socket") + 1], a[a.index("--depth-socket") + 1]]
def serve(path):
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)
    s.listen(4)
    while True:
        c, _ = s.accept()
        f = c.makefile("rw")
        for line in f:
            m = json.loads(line)
            if m["method"] == "robot.state" and mode == "nostate":
                r = {{"jsonrpc": "2.0", "id": m["id"], "error": {{"code": -32000, "message": "no state yet"}}}}
            else:
                r = {{"jsonrpc": "2.0", "id": m["id"], "result": {{"name": "stand-in", "odom": {{}}}}}}
            f.write(json.dumps(r) + "\\n"); f.flush()
        c.close()
if mode != "silent":
    for p in paths:
        threading.Thread(target=serve, args=(p,), daemon=True).start()
def bye(*_):
    for p in paths:
        if os.path.exists(p): os.unlink(p)
    sys.exit(0)
signal.signal(signal.SIGTERM, bye)
signal.pause()
""")
conn_exe.chmod(conn_exe.stat().st_mode | stat.S_IXUSR)
(tmp / "cmode").write_text("ok")
(tmp / "mode").write_text("ok")
robot_file = tmp / "nxt-1.json"
ch = outpost_host.parse({**MJ, "state": str(tmp / "conn-state"), "connector": {**CONN, "robot_file": str(robot_file)}}, tmp / "conn.json")
outpost_host.reset(ch)
clog = (ch.state / "lego-connect.log").read_text()
check("reset starts lego-connect with the gate nxt-web serves, the host's two sockets, the profile, the geometry and the robot file",
      f"--gate 127.0.0.1:{free + 1} --socket {ch.state / 'nxt-1.sock'} --depth-socket {ch.state / 'nxt-1-tof.sock'} --profile {ch.connector.profile} "
      f"--odom-sprocket-diameter-m 0.0382 --odom-track-width-m 0.4 --robot-file {robot_file}" in clog and (ch.state / "lego-connect.pid").exists(), clog)
_profile = json.loads((Path(outpost_host.__file__).resolve().parents[4] / "robots" / "nxt-shooterbot" / "profile.json").read_text())
check("the connector gets no turn rate of the host's own: it reads the profile's, which the sim variant does not override",
      "--full-turn-rps" not in clog and "locomotion" not in _profile["variants"]["sim"] and _profile["locomotion"]["yaw_max_rad_s"] == 1.85)
check("reset returned with both sockets answering and a state behind them", mujoco._connector_ready(ch))
cpid, wpid = int((ch.state / "lego-connect.pid").read_text()), int((ch.state / "nxt-web.pid").read_text())
outpost_host.reset(ch)
check("a second reset stops the first connector and nxt-web and starts both anew",
      not mujoco.command_of(cpid) and not mujoco.command_of(wpid) and int((ch.state / "lego-connect.pid").read_text()) != cpid and mujoco._connector_ready(ch))
cpid = int((ch.state / "lego-connect.pid").read_text())
outpost_host.down(ch)
check("down stops the connector and nxt-web: no process, no pid file, no socket",
      not mujoco.command_of(cpid) and not (ch.state / "lego-connect.pid").exists() and not (ch.state / "nxt-web.pid").exists()
      and not outpost_host.socket(ch, "robot").exists() and not outpost_host.socket(ch, "depth").exists())
for mode, says in [("die", "lego-connect exited (4)"), ("silent", "lego-connect did not answer"), ("nostate", "lego-connect did not answer")]:
    (tmp / "cmode").write_text(mode)
    try:
        outpost_host.reset(ch)
        msg = ""
    except RuntimeError as e:
        msg = str(e)
    check(f"a connector that is {mode}: the reset raises saying so, and leaves neither it nor nxt-web running",
          says in msg and not (ch.state / "lego-connect.pid").exists() and not (ch.state / "nxt-web.pid").exists(), msg)
(tmp / "cmode").write_text("ok")
conn_exe.unlink()
try:
    outpost_host.reset(ch)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("no lego-connect installed says which folder to `uv sync`, before anything is started",
      "uv sync" in msg and str(repo / "libs" / "legoconnect") in msg and not (ch.state / "nxt-web.pid").exists(), msg)
(tmp / "mode").write_text("drift")
try:
    outpost_host.reset(rh)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("a start pose the truth does not read is not settled: the reset raises after its timeout", "did not settle" in msg, msg)
(tmp / "mode").write_text("die")
try:
    outpost_host.reset(rh)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("an nxt-web that exits on start is an error carrying its log", "exited (3)" in msg, msg)
(proj / ".venv" / "bin" / "nxt-web").unlink()
try:
    outpost_host.reset(rh)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("no nxt-web installed in the project says which folder to `uv sync`", "uv sync" in msg and str(proj) in msg, msg)
shown = io.StringIO()
with contextlib.redirect_stdout(shown):
    code = cli.main(["--host", str(write(NXT, "nxt.json")), "show"])
check("simhost show prints an nxt host", code == 0 and '"gate_program"' in shown.getvalue(), shown.getvalue()[:200])

# ---- the host kind mujoco, gate_program ev3-gate (LEGO-V1 step 2): the EV3's gate on a simulated brick (ev3_sim.py), a restart, a truth on a port of its own ------

eproj = tmp / "ev3-apps" / "apps" / "nxt-web"          # <repo>/apps/nxt-web: the gate program and the model are found beside it
(eproj / ".venv" / "bin").mkdir(parents=True)
(tmp / "ev3-apps" / "apps" / "ev3-gate").mkdir()
program = tmp / "ev3-apps" / "apps" / "ev3-gate" / "ev3_sim.py"
program.write_text("""import http.server, json, math, socketserver, sys, threading, time
a = sys.argv
host, port = a[a.index("--host") + 1], int(a[a.index("--port") + 1])
start = [float(v) for v in a[a.index("--start") + 1:a.index("--start") + 4]]
mode = open("%s/mode").read().strip()
if mode == "die":
    sys.exit(3)
pose = [start[0], start[1], math.radians(start[2]) + (0.5 if mode == "drift" else 0.0)]
class H(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            if req["method"] == "sim.truth":      # the gate serves no simulator method (ADR-0040 decision 8)
                self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32601, "message": "no method"}}) + "\\n").encode())
            else:
                self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"ok": True}}) + "\\n").encode())
class T(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"wall_ns": time.time_ns(), "pose": pose}).encode() if self.path == "/api/sim/truth" else b"{}"
        self.send_response(200 if self.path == "/api/sim/truth" else 404)
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass
print(" ".join(a[1:]), flush=True)
truth_port = int(a[a.index("--truth-port") + 1])
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", truth_port), T).serve_forever, daemon=True).start()
socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer((host, port), H).serve_forever()
""" % tmp)
epy = eproj / ".venv" / "bin" / "python"             # the gate runs under nxt-web's interpreter; `-c` is the import check (fails at first), anything else runs the stand-in
epy.write_text(f"#!/bin/sh\n[ \"$1\" = -c ] && exit 1\nexec {sys.executable} \"$@\"\n")
epy.chmod(epy.stat().st_mode | stat.S_IXUSR)
probe = socket.socket()
probe.bind(("127.0.0.1", 0))
efree = probe.getsockname()[1]
probe.close()
probe2 = socket.socket()
probe2.bind(("127.0.0.1", 0))
etruth = probe2.getsockname()[1]
probe2.close()
EV3 = {"host": 1, "kind": "mujoco", "robot": "ev3-mj-1", "state": str(tmp / "ev3-state"), "gate_program": "ev3-gate", "gate": f"127.0.0.1:{efree}",
       "truth_port": etruth, "project": str(eproj), "scene": str(tmp / "scene.json"), "start": [0.5, -1.0, 1.5]}
msg = refused(EV3)
check("an ev3 host is refused when nxt-web's venv cannot import MuJoCo, naming the sync that installs it", "MuJoCo" in msg and "uv sync --extra mujoco" in msg and str(eproj) in msg, msg)
epy.write_text(f"#!/bin/sh\n[ \"$1\" = -c ] && exit 0\nexec {sys.executable} \"$@\"\n")
eh = outpost_host.parse(EV3, tmp / "ev3.json")
check("with MuJoCo importable it loads as a MujocoHost, the gate program and the model found beside the checkout, and reads back from its json",
      isinstance(eh, outpost_host.MujocoHost) and eh.kind == "mujoco" and eh.gate_program == "ev3-gate" and eh.program == tmp / "ev3-apps" / "apps" / "ev3-gate" / "ev3_sim.py"
      and eh.model == tmp / "ev3-apps" / "robots" / "ev3-base" / "robot.xml" and outpost_host.parse(eh.as_json(), eh.source) == eh, eh)
check("it has no Pollen fields and no HTTP url: a duck field is an AttributeError at once", not any(hasattr(eh, a) for a in ("microduck", "sockets", "url", "scenarios")))
k = outpost_host.KINDS["mujoco"]
check("its kind has a truth at its own port, not the gate's, and simulates the range and the gyro",
      outpost_host.has_truth(eh) and outpost_host.truth_address(eh) == ("127.0.0.1", etruth) and eh.truth_port != efree and k.simulates == ("range", "gyro"), outpost_host.truth_address(eh))
for what, d, fragment in (("a gate that is a URL", {**EV3, "gate": "http://127.0.0.1:8101"}, "gate"),
                          ("a gate with no port", {**EV3, "gate": "127.0.0.1"}, "gate"),
                          ("no project", {k_: v for k_, v in EV3.items() if k_ != "project"}, "project"),
                          ("a truth port that is the gate's", {**EV3, "truth_port": efree}, "truth_port"),
                          ("a truth port that is a string", {**EV3, "truth_port": "8100"}, "truth_port"),
                          ("a key of nxt-web's: params", {**EV3, "params": "/p.json"}, "params"),
                          ("a key of nxt-web's: takeover_names", {**EV3, "takeover_names": "/n.txt"}, "takeover_names"),
                          ("a key of the old kind", {**EV3, "ev3_gate": {}}, "unknown keys"),
                          ("a start of two numbers", {**EV3, "start": [0, 0]}, "start"),
                          ("no scene", {k_: v for k_, v in EV3.items() if k_ != "scene"}, "scene")):
    msg = refused(d)
    check(f"the parse refuses {what}, naming it", fragment in msg and str(tmp / "mj.json") in msg, msg)
cmd = mujoco._command(eh, None)
check("the command line is ev3_sim.py under nxt-web's interpreter with --model, the scene, the gate's host and port, the truth port, and the start (yaw in degrees)",
      cmd[:3] == [str(epy), str(eh.program), "--model"] and cmd[3] == str(eh.model) and cmd[cmd.index("--world") + 1] == str(tmp / "scene.json")
      and cmd[cmd.index("--host") + 1] == "127.0.0.1" and cmd[cmd.index("--port") + 1] == str(efree) and cmd[cmd.index("--truth-port") + 1] == str(etruth)
      and cmd[cmd.index("--start") + 1:] == ["0.5", "-1.0", str(math.degrees(1.5))], cmd)
mujoco.SETTLE_S = 5.0
(tmp / "mode").write_text("ok")
outpost_host.reset(eh)
elog = (eh.state / "ev3-gate.log").read_text()
first = int((eh.state / "ev3-gate.pid").read_text())
check("reset starts the gate with the host's start and returns when its truth reads it; a truth reader of the kind reads the same",
      f"--truth-port {etruth}" in elog and mujoco._at_start(eh) and (eh.state / "ev3-gate.pid").exists()
      and abs(outpost_host.truth_reader(eh).read()[0][0] - 0.5) < 1e-9, elog)
outpost_host.reset(eh, str(tmp / "other.json"))
check("a second reset stops the first process, starts another, and takes the scene given instead of the host's",
      not mujoco.command_of(first) and int((eh.state / "ev3-gate.pid").read_text()) != first and f"--world {tmp / 'other.json'}" in (eh.state / "ev3-gate.log").read_text())
outpost_host.down(eh)
check("down stops it and removes the pid file", not (eh.state / "ev3-gate.pid").exists() and not mujoco._answers(eh))
(tmp / "mode").write_text("drift")
try:
    outpost_host.reset(eh)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("a start pose the truth does not read is not settled: the reset raises after its timeout", "did not settle" in msg, msg)
(tmp / "mode").write_text("die")
try:
    outpost_host.reset(eh)
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("a gate that exits on start is an error carrying its log", "exited (3)" in msg, msg)

print()
print("FAIL: " + ", ".join(failures) if failures else "all passed")
raise SystemExit(1 if failures else 0)
