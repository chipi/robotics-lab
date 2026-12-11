"""Does the walker sidestep? (the sideways track's S1, docs/wip/LEARNING-ARC-PLAN.md). The navigator has never sent `vy`
(`duck_walk.py` sends `"vy": 0.0`); this sends it straight to robotd and reads the simulator's truth.

    scripts/sim-lock -- robots/duck/.venv/bin/python robots/duck/sim/probes/sideways.py [seconds] [walking]

Every leg starts from a fresh reset (the duck standing at the scene's start), because consecutive legs walked the duck into the
apartment's furniture and it fell (2026-12-01, the first `walking` run). Each leg reports the truth displacement across and along
the starting heading, the yaw change and the trunk height (a leg whose trunk ends under 0.10 m is marked FELL and is not a
reading), and the speed across against the speed asked.

Default: sideways alone (vx 0), vy +-0.05, 0.1, 0.2, 0.3, and one forward leg at 0.2 m/s as the reference.
`walking`: sideways on top of a 0.2 m/s forward walk, as a residual would add it (vy +-0.05, 0.1, 0.12, M2a's lateral limit),
with three forward-only legs as the reference for the drift across and the turn.
The simulator is stopped at the end (outpost_host.down).
"""
import json
import math
import socket
import sys
import time

import outpost_host  # noqa: E402

FELL_M = 0.10
seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
walking = len(sys.argv) > 2 and sys.argv[2] == "walking"
if walking:
    LEGS = [(0.2, 0.0)] + [(0.2, s * v) for v in (0.05, 0.1, 0.12) for s in (1, -1)] + [(0.2, 0.0), (0.2, 0.0)]
else:
    LEGS = [(0.2, 0.0)] + [(0.0, s * v) for v in (0.05, 0.1, 0.2, 0.3) for s in (1, -1)]
host = outpost_host.load()


def leg(vx, vy):
    outpost_host.reset(host)
    body = socket.create_connection(outpost_host.truth_address(host)).makefile("rw")
    body.write(json.dumps({"op": "hello", "protocol": 1, "joints": 15}) + "\n"); body.flush(); body.readline()
    rpc = socket.socket(socket.AF_UNIX); rpc.connect(str(host.sockets["robot"])); rf = rpc.makefile("rw")
    n = [0]

    def pose():
        body.write('{"op":"read"}\n'); body.flush(); r = json.loads(body.readline())
        w, x, y, z = r["imu"]["quat"]
        return r["trunk"][0], r["trunk"][1], math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)), r["trunk"][2]

    def move(a, b):
        n[0] += 1
        rf.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": "robot.move",
                             "params": {"vx": a, "vy": b, "vyaw": 0.0}}) + "\n"); rf.flush()
        return json.loads(rf.readline())

    for _ in range(15):
        move(0.0, 0.0); time.sleep(0.1)
    x0, y0, yaw0, z0 = pose()
    reply = move(vx, vy)
    t = time.monotonic()
    while time.monotonic() - t < seconds:
        move(vx, vy); time.sleep(0.1)
    for _ in range(15):          # robotd keeps the last twist after its deadman: stop explicitly
        move(0.0, 0.0); time.sleep(0.1)
    x1, y1, yaw1, z1 = pose()
    rpc.close()
    dx, dy = x1 - x0, y1 - y0
    along = dx * math.cos(yaw0) + dy * math.sin(yaw0)
    across = -dx * math.sin(yaw0) + dy * math.cos(yaw0)
    dyaw = math.degrees(math.atan2(math.sin(yaw1 - yaw0), math.cos(yaw1 - yaw0)))
    asked = vy if vy else vx
    got = (across if vy else along) / seconds
    print(f"vx {vx:+.2f} vy {vy:+.2f} for {seconds:.0f} s: across {across * 100:+6.1f} cm, along {along * 100:+6.1f} cm, "
          f"yaw {dyaw:+6.1f} deg, trunk {z0:.3f} -> {z1:.3f} m; speed {got:+.3f} of {asked:+.2f} m/s ({got / asked:.2f})"
          f"{'  FELL' if z1 < FELL_M else ''}; reply {reply.get('result', reply.get('error'))}", flush=True)


try:
    for vx, vy in LEGS:
        leg(vx, vy)
finally:
    outpost_host.down(host)
    print("SIDEWAYS PROBE DONE (simulator down)")
