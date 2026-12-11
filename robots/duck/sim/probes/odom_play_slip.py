"""Why robotd's odometry reads long in the simulator (docs/wip/STABILIZE-AB.md, item 3): the joints' play or the feet slipping.
Straight walks on duck-sim's open `backlash` scene, with the body server's probe op (patches/body-server-touches.patch, v3) read
as fast as it answers: every joint's angle, the backlash joints' among them, the trunk, the foot sites and the floor contacts.
robotd's odometry and mapd's pose are read beside it. Writes OUT/probe.jsonl (one row per probe) and OUT/walks.json (each walk's
start and end), then the replay input for robotd's own odometry code: OUT/servo.txt (the servo angles robotd reads) and
OUT/link.txt (servo + play: the link's angle), one sample a line, `sim_time qw qx qy qz` and the angles in the header's order.

Run under the simulator lock, with a scratch installation:
    scripts/sim-lock -- robots/duck/.venv/bin/python robots/duck/sim/probes/odom_play_slip.py OUT [speeds, default 0.2,0.3] [seconds 8] [walks 2]
"""
import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from navcore.client import StateStream  # noqa: E402
import outpost_host  # noqa: E402
from outpost_host import simulator  # noqa: E402

out = Path(sys.argv[1])
speeds = [float(v) for v in (sys.argv[2] if len(sys.argv) > 2 else "0.2,0.3").split(",")]
seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 8.0
walks = int(sys.argv[4]) if len(sys.argv) > 4 else 2
out.mkdir(parents=True, exist_ok=True)
host = outpost_host.load()
print("up: duck-sim on the backlash scene, mapd fresh", flush=True)
simulator.reset(host, "backlash")
try:
    body = socket.create_connection(outpost_host.truth_address(host)).makefile("rw")
    body.write(json.dumps({"op": "hello", "protocol": 1, "joints": 15}) + "\n"); body.flush(); body.readline()
    rpc = socket.socket(socket.AF_UNIX); rpc.connect(str(host.sockets["robot"])); rf = rpc.makefile("rw")
    mapd = socket.socket(socket.AF_UNIX); mapd.connect(str(host.sockets["map"])); mf = mapd.makefile("rw")
    state = StateStream(host.sockets["robot"], hz=50)
    time.sleep(0.5)
    n = [0]

    def call(f, method, params):
        n[0] += 1
        f.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params}) + "\n"); f.flush()
        return json.loads(f.readline()).get("result")

    stop = threading.Event()
    rows, phase = [], ["settle"]

    def sample():
        last_map = 0.0
        while not stop.is_set():
            body.write('{"op":"probe"}\n'); body.flush()
            p = json.loads(body.readline())
            st = state.latest or {}
            row = {"wall": time.time_ns(), "phase": phase[0], "probe": p, "odom": (st.get("odom") or {}).get("position"),
                   "odom_yaw": (st.get("odom") or {}).get("yaw")}
            if time.monotonic() - last_map > 0.5:
                row["mapd"] = (call(mf, "map.status", {}).get("state") or {}).get("pose")
                last_map = time.monotonic()
            rows.append(row)
            time.sleep(0.005)

    th = threading.Thread(target=sample, daemon=True)
    th.start()
    marks = []
    for vx in speeds:
        for k in range(walks):
            phase[0] = "settle"
            for _ in range(20):
                call(rf, "robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.0}); time.sleep(0.1)
            a = len(rows)
            phase[0] = f"walk {vx}"
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                call(rf, "robot.move", {"vx": vx, "vy": 0.0, "vyaw": 0.0}); time.sleep(0.1)
            phase[0] = "settle"
            for _ in range(20):
                call(rf, "robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.0}); time.sleep(0.1)
            marks.append({"vx": vx, "walk": k, "from": a, "to": len(rows) - 1})
            print(f"walk vx {vx} #{k + 1}: rows {a}..{len(rows) - 1}", flush=True)
    stop.set()
    th.join(2)
finally:
    print("down", flush=True)
    simulator.down(host, "backlash")

with open(out / "probe.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
(out / "walks.json").write_text(json.dumps(marks))
servos = sorted(j for j in rows[0]["probe"]["joints"] if not j.startswith("passive_"))
for name, link in (("servo.txt", False), ("link.txt", True)):
    with open(out / name, "w") as f:
        f.write(" ".join(servos) + "\n")
        seen = None
        for r in rows:
            p = r["probe"]
            if p["sim_time"] == seen:
                continue
            seen = p["sim_time"]
            j = p["joints"]
            angles = [j[s] + (j.get(f"passive_{s}_backlash", 0.0) if link else 0.0) for s in servos]
            f.write(" ".join(f"{v:.9g}" for v in [p["sim_time"], *p["trunk"][3:7], *angles]) + "\n")
print(f"PROBE-WALKS DONE: {len(rows)} probe rows, {len(marks)} walks, in {out}")
