"""Item 7 (A3, A5) on real cases, beside one lab-challenge run (sim-lock held by the run; this attaches to the same simulator).
  fall: once the duck has walked 0.3 m, the body server's torque off (a motor power loss): the duck goes limp and falls.
  slow: once the duck has walked 0.2 m, the body server paused 0.3 s every 2 s (SIGSTOP/SIGCONT on body.pid, checked to be
        body_server first). Its loop drops a stall over 0.25 s instead of catching up, so the clock loses about 0.3 s in 2.3.
Usage: nice python3 scripts/stabilize/fault.py fall|slow, started just before the run (docs/wip/STABILIZE-AB.md, "A3 and A5")"""
import math
import os
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, "/work/robotics-lab/main/libs/simhost/src")
from outpost_host.truth import Body  # noqa: E402

MODE = sys.argv[1]
ADDR = ("127.0.0.1", 7801)
PIDFILE = Path.home() / ".cache/duck-sim/body.pid"
WALKED_M = 0.3 if MODE == "fall" else 0.2


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def walking_body(deadline_s=600):
    """A connection to the body server once the duck has walked WALKED_M from where this connection first saw it."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < deadline_s:
        try:
            b = Body(ADDR, timeout=2.0)
            p0 = b.pose()
            log("connected; first pose", [round(v, 3) for v in p0])
            while True:
                p = b.pose()
                if math.dist(p[:2], p0[:2]) >= WALKED_M:
                    log("walked", round(math.dist(p[:2], p0[:2]), 3), "m")
                    return b
                time.sleep(0.1)
        except (OSError, ConnectionError, ValueError) as e:
            log("waiting for the simulator:", type(e).__name__)
            time.sleep(1.0)
    raise SystemExit("FAULT: the duck never walked")


def body_pid():
    pid = int("".join(c for c in PIDFILE.read_text() if c.isdigit()))
    cmd = (Path("/proc") / str(pid) / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
    if "body_server" not in cmd:
        raise SystemExit(f"FAULT: pid {pid} is not body_server: {cmd[:120]}")
    return pid


b = walking_body()
if MODE == "fall":
    r = b._call({"op": "torque", "on": False})
    log("torque off:", r)
    for _ in range(40):
        _, z, quat, st = b.read()
        log(f"trunk z {z:.4f} m, sim_time {st}")
        time.sleep(0.1)
elif MODE == "slow":
    pid = body_pid()
    log("body_server pid", pid)
    t0, n = time.monotonic(), 0
    try:
        while time.monotonic() - t0 < 150:
            if body_pid() != pid:
                break
            os.kill(pid, signal.SIGSTOP)
            time.sleep(0.3)
            os.kill(pid, signal.SIGCONT)
            n += 1
            time.sleep(1.7)
    except (FileNotFoundError, ProcessLookupError, SystemExit) as e:
        log("stopped pausing:", e)
    finally:
        try:
            os.kill(pid, signal.SIGCONT)
        except ProcessLookupError:
            pass
    log("pauses", n)
print("FAULT DONE")
