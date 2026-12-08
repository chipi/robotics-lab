"""LEGO-V1 step 4 / RFC-0037 step 5: the NXT Shooterbot's scripted drives on both engines, side by side, as a markdown table.

    apps/nxt-web/.venv/bin/python docs/wip/lego-v1/compare_engines.py --table /tmp/lego-v1-compare/table.md --raw /tmp/lego-v1-compare/raw.json

For each engine (nxt-web --sim --engine kinematic | mujoco) and each drive, nxt-web is started afresh at the same start pose (0, 0, 0) on
free loopback ports with a scratch config, data folder and scene under --scratch (the operator's ~/.config/robotics-lab files and the
ports 8060 and 8070 are never touched), and the drive is sent through the gate socket's own protocol (JSON-RPC: hello, gate.acquire,
robot.move, robot.state, robot.record.start and .stop), a command every 0.1 s as a client does under the brick's 0.5 s deadman. The
brick's own 15 cm obstacle stop is the one nxt-web's. Truth and odometry are what nxt-web's recorder wrote into its Observatory run
(20 ticks a second): the simulator's pose and the dead-reckoned belief from the tachos, on the geometry the recorder takes for that engine
(WorldParams.track_geometry for the 2D world, MjWorld.track_geometry's measured one for MuJoCo). Nothing here says which engine is right:
only the brick can (NXT-MVP1.md D1, RFC-0037 step 6).

Inputs are fixed numbers below (no randomness). Both engines run in real time on the wall clock, so what varies from one repeat to the
next is the timing of the commands and of the ticks; each drive is repeated --repeats times (3) and the table gives the median with the
range. Needs nxt-web's venv with the mujoco extra (make nxt-sync) and the meshes (make ldraw-fetch robots-lego).
"""

import argparse
import json
import math
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

from nxt_lab.config import Config
from runfile import keys, mcapio

REPO = Path(__file__).resolve().parents[3]
NXT_WEB = REPO / "apps" / "nxt-web" / ".venv" / "bin" / "nxt-web"
ENGINES = ("kinematic", "mujoco")
SENSOR_FORWARD_M = 0.10         # the ultrasonic's place ahead of the pose, both engines (WorldParams.us_forward_m; the MJCF has no site of its own)
WALL_FACE_X = 1.50              # the wall's near face; start pose (0, 0, 0) faces it
SCENE = {"id": "compare-wall", "name": "A wall 1.5 m ahead of the start", "kind": "test", "frame": "world", "bounds": [-2.0, 3.0, -2.0, 2.0],
         "rooms": [{"name": "floor", "x0": -2.0, "x1": 3.0, "y0": -2.0, "y1": 2.0}], "hazards": [],
         "boxes": [{"name": "wall", "cx": WALL_FACE_X + 0.05, "cy": 0.0, "z0": 0.0, "z1": 0.5, "hx": 0.05, "hy": 2.0, "yaw": 0.0}]}
SAMPLE_HZ = 20
SEND_S = 0.1                    # a command every 0.1 s: well inside the deadman's 0.5 s
SETTLE_S = 1.0                  # the robot is left at rest this long before the last tick
NOMINAL_TURN_RAD_S = 1.5        # WorldParams.turn_rad_s, the kinematic world's rate at +100/-100 before its slip: what "commanded" means below
NOMINAL_SPEED_M_S = 0.3         # WorldParams.speed_m_s: both tracks at +100
TURN_DEG = 90.0
WALL_TIMEOUT_S = 25.0
# The drives. Every number is an input.
WALL_POWERS = (50, 100)
TURNS = ((50, +1), (50, -1), (100, +1), (100, -1))      # (power, +1 left / -1 right): the tracks at -sign*power and +sign*power
SQUARE_POWER, SQUARE_LEG_S, SQUARE_GAP_S = 50, 3.0, 0.4
STRAIGHTS = ((100, 3.0), (50, 4.0))                     # (power, seconds) on open floor, the wall 1.5 m away


def turn_seconds(power: int) -> float:
    """The time at which the nominal turn rate (1.5 rad/s at 100, linear in power) makes TURN_DEG: the commanded turn."""
    return math.radians(TURN_DEG) / (NOMINAL_TURN_RAD_S * power / 100.0)


# ---- one nxt-web, one gate connection ----------------------------------------------------------------------------------
def free_port() -> int:
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in (8060, 8061, 8070, 8071):
            return port


class Gate:
    """The gate socket's JSON-RPC, one request at a time: what a client of the gate sends."""

    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=60)
        self.f = self.sock.makefile("rw")
        self.n = 0
        self.call("hello", {"client": "lego-v1-compare"})

    def call(self, method: str, params: dict | None = None) -> dict:
        self.n += 1
        self.f.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, **({} if params is None else {"params": params})}) + "\n")
        self.f.flush()
        msg = json.loads(self.f.readline())
        if "error" in msg:
            raise RuntimeError(f"{method}: {msg['error']}")
        return msg["result"]

    def close(self) -> None:
        self.sock.close()


class Sim:
    """nxt-web --sim on one engine at (0, 0, 0): started here, stopped by its own pid (SIGTERM takes its stop-the-motors path)."""

    def __init__(self, engine: str, scratch: Path, scene: Path):
        self.engine = engine
        self.dir = Path(tempfile.mkdtemp(prefix=f"{engine}-", dir=scratch))
        self.data, nxt_data = self.dir / "data", self.dir / "nxt-data"
        nxt_data.mkdir()
        self.http, self.gate_port = free_port(), free_port()
        cfg = Config(sample_hz=SAMPLE_HZ)
        (self.dir / "config.json").write_text(json.dumps(cfg.to_dict()))
        env = dict(os.environ, NXT_LAB_DATA=str(nxt_data), OBSERVATORY_DATA=str(self.data), ROBOTICS_LAB_INSTALLATION=str(self.dir / "installation.json"))
        cmd = [str(NXT_WEB), "--sim", "--world", str(scene), "--engine", engine, "--start", "0", "0", "0", "--host", "127.0.0.1",
               "--port", str(self.http), "--gate-host", "127.0.0.1", "--gate-port", str(self.gate_port), "--config", str(self.dir / "config.json"),
               "--miniview-data", str(self.data)]
        self.proc = subprocess.Popen(cmd, env=env, stdout=open(self.dir / "nxt-web.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
        self.gate = None
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"nxt-web exited {self.proc.returncode}:\n{(self.dir / 'nxt-web.log').read_text()[-800:]}")
            try:
                st = self.get("/api/status")
                if st.get("connected") and st["deadman"]["running"] and "4" in st["sensors"]:
                    break
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(0.1)
        else:
            self.close()
            raise RuntimeError("nxt-web did not come up")
        self.gate = Gate(self.gate_port)
        self.gate.call("gate.acquire")

    def get(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.http}{path}", timeout=5) as r:
            return json.loads(r.read())

    def truth(self) -> tuple:
        return tuple(self.get("/api/sim/truth")["pose"])

    def state(self) -> dict:
        return self.gate.call("robot.state")

    def move(self, left: int, right: int) -> None:
        self.gate.call("robot.move", {"left": left, "right": right})

    def hold(self, left: int, right: int, seconds: float, until=None) -> float:
        """Commands every SEND_S for `seconds` (or until `until()`), then zero; the time from the first command to the zero, by this clock."""
        t0 = time.monotonic()
        end = t0 + seconds
        while time.monotonic() < end and not (until and until()):
            self.move(left, right)
            time.sleep(max(0.0, min(SEND_S, end - time.monotonic())))
        self.move(0, 0)
        return time.monotonic() - t0

    def rest(self, seconds: float) -> None:
        self.move(0, 0)
        time.sleep(seconds)

    def record_start(self) -> str:
        return self.gate.call("robot.record.start")["recording"][:-4]

    def record_stop(self) -> None:
        self.gate.call("robot.record.stop")

    def run(self, name: str) -> list:
        return mcapio.read(keys.run_dir(self.data, f"nxt/{SCENE['id']}/{name}"))

    def close(self) -> None:
        if self.gate is not None:
            try:
                self.gate.call("robot.stop")
            except (OSError, RuntimeError, ValueError):
                pass
            self.gate.close()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()                  # this pid only
                self.proc.wait(5)


# ---- reading a recorded run --------------------------------------------------------------------------------------------
def wrap(a: float) -> float:
    return math.remainder(a, math.tau)


def to_world(epoch: tuple, b: tuple) -> tuple:
    ex, ey, eyaw = epoch
    c, s = math.cos(eyaw), math.sin(eyaw)
    return (ex + c * b[0] - s * b[1], ey + s * b[0] + c * b[1], wrap(eyaw + b[2]))


def series(records: list) -> dict:
    """The run's ticks with truth, as (t, truth, belief in the world frame), and the drive events' (t, left, right)."""
    epoch, ticks, drives = (0.0, 0.0, 0.0), [], []
    for t, kind, p in records:
        if kind == "epoch":
            epoch = tuple(p["map_to_world"])
        elif kind == "tick" and p.get("truth") is not None and p.get("belief") is not None:
            ticks.append((t, tuple(p["truth"]), to_world(epoch, tuple(p["belief"]))))
        elif kind == "event" and p.get("kind") == "drive":
            words = p["text"].split()                     # "drive left 50 right 50"
            drives.append((t, int(words[2]), int(words[4])))
    return {"ticks": ticks, "drives": drives}


def at(ticks: list, t: float) -> tuple:
    """The truth pose at run time t, linear between the ticks (yaw unwrapped step by step)."""
    for (t0, a, _), (t1, b, _) in zip(ticks, ticks[1:]):
        if t0 <= t <= t1:
            f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), a[2] + f * wrap(b[2] - a[2]))
    return ticks[0][1] if t < ticks[0][0] else ticks[-1][1]


def unwrapped_yaw(ticks: list) -> float:
    return sum(wrap(b[1][2] - a[1][2]) for a, b in zip(ticks, ticks[1:]))


def path_m(ticks: list) -> float:
    return sum(math.hypot(b[1][0] - a[1][0], b[1][1] - a[1][1]) for a, b in zip(ticks, ticks[1:]))


def p95(values: list) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)]


def odometry(ticks: list) -> dict:
    """The belief against the truth at every tick: position (cm) and heading (deg), at the last tick and at the 95th percentile (nearest rank)."""
    pos = [100.0 * math.hypot(t[0] - b[0], t[1] - b[1]) for _, t, b in ticks]
    head = [math.degrees(abs(wrap(t[2] - b[2]))) for _, t, b in ticks]
    return {"odo_pos_final_cm": pos[-1], "odo_pos_p95_cm": p95(pos), "odo_head_final_deg": head[-1], "odo_head_p95_deg": p95(head)}


def common(sim: Sim, name: str) -> dict:
    s = series(sim.run(name))
    ticks, drives = s["ticks"], s["drives"]
    moving = [t for t, left, right in drives if left or right]
    stopped = [t for t, left, right in drives if not (left or right) and moving and t > moving[0]]
    out = {"ticks": len(ticks), "path_m": path_m(ticks), "end_pose": ticks[-1][1], **odometry(ticks)}
    out["_s"] = {"ticks": ticks, "t_on": moving[0] if moving else None, "t_off": stopped[-1] if stopped else None}
    return out


# ---- the drives --------------------------------------------------------------------------------------------------------
def drive_wall(sim: Sim, power: int) -> dict:
    name = sim.record_start()
    t0 = time.monotonic()
    sim.hold(power, power, WALL_TIMEOUT_S, until=lambda: sim.state()["stops"]["obstacle_stop"])
    fired = bool(sim.state()["stops"]["obstacle_stop"])         # latched until the next command; read before the one that clears it
    sim.rest(SETTLE_S)
    reading = sim.state()["sensors"]["4"]["value"]
    sim.record_stop()
    out = common(sim, name)
    x, y, yaw = out["end_pose"]
    sensor_x = x + SENSOR_FORWARD_M * math.cos(yaw)
    out.update(stop_fired=fired, reading_cm=reading, rest_sensor_to_face_cm=100.0 * (WALL_FACE_X - sensor_x), time_to_stop_s=out["_s"]["t_off"] - out["_s"]["t_on"]
               if out["_s"]["t_on"] is not None and out["_s"]["t_off"] is not None else None,
               end_yaw_deg=math.degrees(yaw), end_y_cm=100.0 * y, wall_s=time.monotonic() - t0)
    return out


def drive_turn(sim: Sim, power: int, sign: int) -> dict:
    seconds = turn_seconds(power)
    name = sim.record_start()
    held = sim.hold(-sign * power, sign * power, seconds)
    sim.rest(SETTLE_S)
    sim.record_stop()
    out = common(sim, name)
    turned = math.degrees(unwrapped_yaw(out["_s"]["ticks"]))
    out.update(commanded_deg=sign * TURN_DEG, achieved_deg=turned, ratio=turned / (sign * TURN_DEG), rate_rad_s=math.radians(abs(turned)) / seconds,
               held_s=held, drift_cm=100.0 * math.hypot(out["end_pose"][0], out["end_pose"][1]))
    return out


def drive_square(sim: Sim) -> dict:
    turn_s = turn_seconds(SQUARE_POWER)
    name = sim.record_start()
    for _ in range(4):
        sim.hold(SQUARE_POWER, SQUARE_POWER, SQUARE_LEG_S)
        sim.rest(SQUARE_GAP_S)
        sim.hold(-SQUARE_POWER, SQUARE_POWER, turn_s)
        sim.rest(SQUARE_GAP_S)
    sim.rest(SETTLE_S)
    sim.record_stop()
    out = common(sim, name)
    x, y, yaw = out["end_pose"]
    out.update(end_error_cm=100.0 * math.hypot(x, y), end_heading_deg=math.degrees(yaw), turned_deg=math.degrees(unwrapped_yaw(out["_s"]["ticks"])),
               commanded_path_m=4 * SQUARE_LEG_S * NOMINAL_SPEED_M_S * SQUARE_POWER / 100.0)
    return out


def drive_straight(sim: Sim, power: int, seconds: float) -> dict:
    name = sim.record_start()
    sim.hold(power, power, seconds)
    sim.rest(SETTLE_S)
    sim.record_stop()
    out = common(sim, name)
    ticks, t_on, t_off = out["_s"]["ticks"], out["_s"]["t_on"], out["_s"]["t_off"]
    a, b = at(ticks, t_on), at(ticks, t_off)
    c = at(ticks, t_off - 1.5)
    out.update(commanded_m_s=NOMINAL_SPEED_M_S * power / 100.0, mean_m_s=math.hypot(b[0] - a[0], b[1] - a[1]) / (t_off - t_on),
               steady_m_s=math.hypot(b[0] - c[0], b[1] - c[1]) / 1.5, end_y_cm=100.0 * out["end_pose"][1], end_yaw_deg=math.degrees(out["end_pose"][2]),
               travelled_m=math.hypot(out["end_pose"][0], out["end_pose"][1]))
    return out


DRIVES = ([(f"wall_{p}", lambda s, p=p: drive_wall(s, p)) for p in WALL_POWERS]
          + [(f"turn_{'L' if sg > 0 else 'R'}{p}", lambda s, p=p, sg=sg: drive_turn(s, p, sg)) for p, sg in TURNS]
          + [("square", drive_square)]
          + [(f"straight_{p}", lambda s, p=p, t=t: drive_straight(s, p, t)) for p, t in STRAIGHTS])


# ---- the table ---------------------------------------------------------------------------------------------------------
def cell(values: list, digits: int = 1) -> str:
    """median (min to max) of the repeats."""
    values = [v for v in values if v is not None]
    if not values:
        return "-"
    f = f"{{:.{digits}f}}"
    med, lo, hi = statistics.median(values), min(values), max(values)
    return f.format(med) if lo == hi else f"{f.format(med)} ({f.format(lo)} to {f.format(hi)})"


def table(title: str, columns: list, rows: list, results: dict) -> list:
    """rows: (drive id, label); columns: (header, key, digits). One line per drive and engine."""
    lines = [f"### {title}", "", "| drive | engine | " + " | ".join(h for h, _, _ in columns) + " |", "| --- | --- | " + " | ".join("---" for _ in columns) + " |"]
    for drive, label in rows:
        for engine in ENGINES:
            runs = results[engine][drive]
            lines.append(f"| {label} | {engine} | " + " | ".join(cell([r.get(k) for r in runs], d) for _, k, d in columns) + " |")
    return lines + [""]


ODO = [("odometry position error, last tick (cm)", "odo_pos_final_cm", 1), ("odometry position error, 95th pct (cm)", "odo_pos_p95_cm", 1),
       ("odometry heading error, last tick (deg)", "odo_head_final_deg", 1), ("odometry heading error, 95th pct (deg)", "odo_head_p95_deg", 1)]


def render(results: dict, repeats: int, commit: str) -> str:
    out = [f"Run {date.today().isoformat()} on {commit}, {repeats} repeats of each drive; each cell is the median, with the range of the repeats in brackets "
           f"when they differ. Start pose (0, 0, 0) facing a wall whose face is at x = {WALL_FACE_X} m; the ultrasonic sits {SENSOR_FORWARD_M} m ahead of the pose.",
           "", *table("Straight at the wall, to the gate's 15 cm stop",
                      [("stop fired", "stop_fired", 0), ("ultrasonic at rest (cm)", "reading_cm", 0), ("rest, sensor to wall face by truth (cm)", "rest_sensor_to_face_cm", 1),
                       ("time from first command to zero (s)", "time_to_stop_s", 2), ("side drift (cm)", "end_y_cm", 1), ("end heading (deg)", "end_yaw_deg", 1)],
                      [(f"wall_{p}", f"power {p}") for p in WALL_POWERS], results)]
    turns = [(f"turn_{'L' if sg > 0 else 'R'}{p}", f"{'left' if sg > 0 else 'right'} on the spot at {p}, {turn_seconds(p):.2f} s") for p, sg in TURNS]
    out += table(f"Turns on the spot: tracks at minus and plus the power for the time at which {NOMINAL_TURN_RAD_S} rad/s at 100 makes {TURN_DEG:.0f} degrees",
                 [("commanded (deg)", "commanded_deg", 0), ("achieved by truth (deg)", "achieved_deg", 1), ("achieved / commanded", "ratio", 2),
                  ("achieved rate (rad/s)", "rate_rad_s", 2), ("position drift (cm)", "drift_cm", 1)], turns, results)
    out += table(f"Square: four legs of {SQUARE_LEG_S} s at {SQUARE_POWER} and four left turns of {turn_seconds(SQUARE_POWER):.2f} s at minus and plus {SQUARE_POWER}, "
                 f"{SQUARE_GAP_S} s pauses",
                 [("path by truth (m)", "path_m", 2), ("path commanded at the nominal speed (m)", "commanded_path_m", 2), ("end position error (cm)", "end_error_cm", 1),
                  ("end heading against start (deg)", "end_heading_deg", 1), ("turned in all by truth (deg)", "turned_deg", 0)],
                 [("square", "square")], results)
    out += table("Straight on open floor (speed)",
                 [("commanded speed (m/s)", "commanded_m_s", 3), ("mean speed over the drive (m/s)", "mean_m_s", 3), ("speed over the last 1.5 s (m/s)", "steady_m_s", 3),
                  ("travelled (m)", "travelled_m", 3), ("side drift (cm)", "end_y_cm", 1), ("end heading (deg)", "end_yaw_deg", 1)],
                 [(f"straight_{p}", f"power {p} for {t:g} s") for p, t in STRAIGHTS], results)
    labels = ([(f"wall_{p}", f"wall, power {p}") for p in WALL_POWERS] + [(d, l) for d, l in turns] + [("square", "square")]
              + [(f"straight_{p}", f"straight, power {p} for {t:g} s") for p, t in STRAIGHTS])
    out += table("Odometry against truth: the recorder's dead-reckoned belief (from the tachos, on each engine's own track geometry) against the simulator's pose, "
                 "at every 20 Hz tick of the recording (the settle after the drive included)", ODO, labels, results)
    return "\n".join(out)


def git_commit() -> str:
    run = lambda *a: subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True).stdout.strip()
    dirty = " plus uncommitted changes" if run("status", "--porcelain", "--untracked-files=no") else ""
    return f"{run('rev-parse', '--short', 'HEAD')}{dirty}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scratch", type=Path, default=Path("/tmp/lego-v1-compare"), help="scratch folder: the scene, a data folder and a config per start")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--only", help="comma-separated drive ids (e.g. wall_100,square) to run just those")
    ap.add_argument("--table", type=Path, help="write the markdown here (default: stdout)")
    ap.add_argument("--raw", type=Path, help="write every repeat's numbers here as JSON")
    args = ap.parse_args()
    if not NXT_WEB.exists():
        sys.exit(f"{NXT_WEB} does not exist: make nxt-sync")
    if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
        sys.exit("no meshes for the MuJoCo model: make ldraw-fetch robots-lego")
    args.scratch.mkdir(parents=True, exist_ok=True)
    scene = args.scratch / "scene.json"
    scene.write_text(json.dumps(SCENE))
    chosen = set(args.only.split(",")) if args.only else None
    drives = [(d, fn) for d, fn in DRIVES if chosen is None or d in chosen]
    results = {e: {d: [] for d, _ in DRIVES} for e in ENGINES}
    for rep in range(args.repeats):
        for drive, fn in drives:
            for engine in ENGINES:
                sim = Sim(engine, args.scratch, scene)
                try:
                    start = sim.truth()
                    r = fn(sim)
                finally:
                    sim.close()
                r.pop("_s")
                r["start_pose"] = start
                results[engine][drive].append(r)
                print(f"repeat {rep + 1} {drive} {engine}: " + " ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in r.items()
                                                                    if k in ("rest_sensor_to_face_cm", "achieved_deg", "mean_m_s", "end_error_cm", "odo_pos_final_cm")), file=sys.stderr, flush=True)
    if chosen is not None:
        for e in ENGINES:
            for d, _ in DRIVES:
                results[e][d] = results[e][d] or [{}]
    text = render(results, args.repeats, git_commit())
    if args.table:
        args.table.write_text(text + "\n")
    else:
        print(text)
    if args.raw:
        args.raw.write_text(json.dumps({"date": date.today().isoformat(), "commit": git_commit(), "repeats": args.repeats, "results": results}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
