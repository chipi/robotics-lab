"""range1d@1 on numbers (RFC-0038 step 9; no robot): what one ultrasonic frame becomes, the corridor and the reflex's numbers, no drops, no
low points, the stream's frames from a socket, and the profile numbers. Run: make test-lego, or `uv run python tests/test_range1d.py` in
libs/navcore."""

import copy
import json
import socketserver
import tempfile
import threading
import time
from pathlib import Path

from runfile.profile import Profile

from navcore.plugins.range1d import Range1d
from support import check, finish, profile

POSE = (1.0, 2.0, 0.0)
STATE = {"t_ns": 5, "odom": {"position": [0.0, 0.0, 0.0], "yaw": 0.0}}

for tag, prof, mount_x, radius, ahead, emergency in (("nxt", profile("nxt"), 0.10, 0.10, 0.35, 150), ("ev3", profile("ev3"), 0.08609, 0.11, 0.33, 150)):
    r = Range1d(prof)
    check(f"{tag}: name, version, ident", (r.name, r.version, r.ident) == ("range1d", 1, "range1d@1"))
    check(f"{tag}: the sensor and the reflex's numbers are the profile's: mount, corridor = radius {radius} + margin 0, ahead, emergency",
          (r.mount_x_m, r.reflex_half_w_m, r.reflex_ahead_m, r.emergency_mm) == (mount_x, radius, ahead, emergency),
          (r.mount_x_m, r.reflex_half_w_m, r.reflex_ahead_m, r.emergency_mm))
    check(f"{tag}: nearest_mm is None before a frame; on_frame starts unset; the impairment is off and recorded so",
          r.nearest_mm() is None and r.on_frame is None and r.impairment.record() == {"enabled": False, "seed": 0})

    # ---- a frame with an echo: one obstacle point straight ahead at the mount ---------------------------------------------------
    f = {"t_ns": 5, "range_m": 0.40, "seq": 3}
    v = r.derive(f, STATE, 4.0, POSE)
    check(f"{tag}: derive: ok, the one return ahead at the mount plus the range (ahead {mount_x} + 0.40), left the mount's y, as an obstacle",
          v.ok and len(v.rel) == 1 and abs(v.rel[0][0] - (mount_x + 0.40)) < 1e-9 and v.rel[0][1] == r.mount_y_m and v.rel[0][3] == "obstacle", v.rel)
    check(f"{tag}: derive: no drops (an empty list, not None)", v.drops == [])
    check(f"{tag}: derive: block is the return's distance from the centre when inside the corridor",
          v.block is not None and abs(v.block - (mount_x + 0.40)) < 1e-9, v.block)
    check(f"{tag}: derive: the point in the map frame is the pose plus the return (the robot at (1, 2) facing +x)",
          v.points == [[round(1.0 + mount_x + 0.40, 3), 2.0, round(r.mount_z_m, 3), "o"]], v.points)
    check(f"{tag}: derive keeps what it was given", v.frame is f and v.state is STATE and v.dt_ms == 4.0 and v.pose == POSE)
    yawed = r.derive(f, STATE, None, (0.0, 0.0, 3.141592653589793 / 2))
    check(f"{tag}: derive: the point turns with the pose (facing +y: the return is up the map)",
          abs(yawed.points[0][0]) < 1e-3 and abs(yawed.points[0][1] - (mount_x + 0.40)) < 1e-3, yawed.points)
    p = v.payload()
    check(f"{tag}: payload: the frame, the state's time, the pose and what was derived",
          p["range_m"] == 0.40 and p["seq"] == 3 and p["state_t_ns"] == 5 and p["pair_dt_ms"] == 4.0 and p["pose"] == [1.0, 2.0, 0.0]
          and p["derived"]["drop_points"] == [] and abs(p["derived"]["block_m"] - (mount_x + 0.40)) < 1e-9, p)

    # ---- nothing in range, and a state-less frame ------------------------------------------------------------------------------
    n = r.derive({"t_ns": 6, "range_m": None, "seq": 4}, STATE, None, POSE)
    check(f"{tag}: nothing in range: ok, no returns, no block, no drops", n.ok and n.rel == [] and n.block is None and n.drops == [] and n.points == [])
    check(f"{tag}: no state to pair with: not ok, nothing derived", not r.derive(f, None, None, None).ok and r.derive(f, None, None, None).rel is None)
    check(f"{tag}: a frame with no range_m key is not ok", not r.derive({"t_ns": 1}, STATE, None, POSE).ok)
    check(f"{tag}: no pose: the return in the robot's frame only", r.derive(f, STATE, None, None).points is None and r.derive(f, STATE, None, None).ok)

    # ---- the hazards the interface asks of every sensor ------------------------------------------------------------------------
    check(f"{tag}: obstacle_points: one point ahead of the centre by mount + range, none for nothing in range, none beyond within_m",
          r.obstacle_points(f, STATE) == [(mount_x + 0.40, r.mount_y_m)] and r.obstacle_points({"range_m": None}, STATE) == []
          and r.obstacle_points({"range_m": 0.9}, STATE) == [] and r.obstacle_points({"range_m": 0.9}, STATE, within_m=1.0) != [])
    check(f"{tag}: no low points, no below-floor return counts, nothing unseen ahead",
          r.low_points(f, STATE) == [] and r.below_counts(-1.0, 0.5) is False and r.unseen_ahead([(1.0, 0.0)], POSE, lambda p: False) is None)
    before = r.impairment
    r.set_impairment(prof, None)
    check(f"{tag}: set_impairment replaces the impairment, still off", r.impairment is not before and r.impairment.record()["enabled"] is False)
    try:
        r.set_impairment(prof, {"enabled": True})
        check(f"{tag}: an impairment asked of this sensor is refused", False)
    except ValueError:
        check(f"{tag}: an impairment asked of this sensor is refused, not silently ignored", True)

    # ---- the reflex's inputs: block against reflex_ahead_m, nearest_mm against emergency_mm -----------------------------------------
    seen = []
    r.on_frame = seen.append
    r.feed({"t_ns": 7, "range_m": 0.12, "seq": 9})
    check(f"{tag}: feed keeps the frame, counts it, calls on_frame, and nearest_mm is the range in mm",
          r.last["seq"] == 9 and r.frames == 1 and seen == [r.last] and abs(r.nearest_mm() - 120.0) < 1e-9, (r.last, r.nearest_mm()))
    check(f"{tag}: 0.12 m on the sensor is under emergency_mm ({emergency}); its block is under reflex_ahead_m ({ahead})",
          r.nearest_mm() < r.emergency_mm and r.derive(r.last, STATE, None, POSE).block < r.reflex_ahead_m)
    far = r.derive({"t_ns": 8, "range_m": 0.60, "seq": 10}, STATE, None, POSE)
    check(f"{tag}: 0.60 m on the sensor is past reflex_ahead_m: no stop to be made", far.block > r.reflex_ahead_m)
    r.feed({"t_ns": 8, "range_m": None, "seq": 10})
    check(f"{tag}: nothing in range: nearest_mm is None again", r.nearest_mm() is None)

# ---- the corridor: a mount off to the side is outside it, so it blocks nothing ---------------------------------------------------------
side = copy.deepcopy(profile("nxt").data)
side["sensors"]["ultrasonic"]["mount"]["y_m"] = 0.30
off = Range1d(Profile(side))
check("a sensor mounted 0.30 m to the left of the centre is outside the 0.10 m corridor: the return is there, block is None",
      off.derive({"t_ns": 1, "range_m": 0.2, "seq": 1}, STATE, None, POSE).block is None and off.derive({"t_ns": 1, "range_m": 0.2, "seq": 1}, STATE, None, POSE).rel[0][1] == 0.30)
wide = copy.deepcopy(profile("nxt").data)
wide["sensors"]["ultrasonic"]["reflex_margin_m"] = 0.25
check("the corridor's half width is the radius plus the profile's margin", Range1d(Profile(wide)).reflex_half_w_m == 0.35)
lost = copy.deepcopy(profile("nxt").data)
del lost["sensors"]["ultrasonic"]["emergency_mm"]
try:
    Range1d(Profile(lost))
    check("a profile with no emergency_mm is refused", False)
except LookupError as exc:
    check("a profile with no emergency_mm is refused, naming the path", "emergency_mm" in str(exc), exc)
none = copy.deepcopy(profile("nxt").data)
del none["sensors"]["ultrasonic"]
try:
    Range1d(Profile(none))
    check("a profile with no range sensor is refused", False)
except LookupError:
    check("a profile with no range sensor is refused", True)

# ---- the stream: range.stream on a Unix socket, frames in as range.frame -----------------------------------------------------------------
tmp = Path(tempfile.mkdtemp(prefix="r1d-"))
asked = []


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            msg = json.loads(line)
            asked.append(msg["method"])
            if msg["method"] == "range.stream":
                self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"ok": True}}) + "\n").encode())
                for i, m in enumerate((0.5, 0.4, None)):
                    self.wfile.write((json.dumps({"jsonrpc": "2.0", "method": "range.frame",
                                                  "params": {"t_ns": 10 + i, "range_m": m, "seq": 1 + i}}) + "\n").encode())
                self.wfile.flush()
                time.sleep(0.5)
                return


server = socketserver.ThreadingUnixStreamServer(str(tmp / "depth.sock"), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
r = Range1d(profile("nxt"))
got = []
r.on_frame = got.append
r.open(tmp / "depth.sock")
end = time.monotonic() + 5
while len(got) < 3 and time.monotonic() < end:
    time.sleep(0.02)
r.close()
server.shutdown()
server.server_close()
check("open subscribes with range.stream and feeds each range.frame to on_frame", "range.stream" in asked and [f["seq"] for f in got] == [1, 2, 3], (asked, got))
check("the stream's last frame (nothing in range) leaves nearest_mm None and the frames counted", r.nearest_mm() is None and r.frames == 3, (r.nearest_mm(), r.frames))

finish("RANGE1D")
