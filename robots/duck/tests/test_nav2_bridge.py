"""nav2/bridge.py imports and reads a depth frame through the duck's own sensor, with the ROS modules stubbed (rclpy lives only in the Nav2
container; the spike's image mounts this repository's duck at /duck). What is exercised: the module's imports (duck_lab and navcore), `Bridge.__init__`
mounting the sensor from the profile, and `tof_loop` on one flat frame and one with a drop, each through depth_points and drop_points to the three clouds.
Not exercised: ROS itself, the sockets, the odometry and tf half, `send`. Run: cd robots/duck && uv run python tests/test_nav2_bridge.py"""

import importlib.util
import json
import math
import struct
import sys
import types
from pathlib import Path
from unittest import mock

from duck_lab.plugins.tof8x8 import Tof8x8, rotate
from duck_lab.profile import load

ROOT = Path(__file__).resolve().parents[3]
BRIDGE = ROOT / "nav2" / "bridge.py"
CAL_TEXT = (ROOT / "robots/duck/calibration/sim.json").read_text()

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


class Pub:
    def __init__(self):
        self.sent = []

    def publish(self, m):
        self.sent.append(m)


class Node:
    def __init__(self, name):
        self.name = name

    def create_publisher(self, *a, **k):
        return Pub()

    def create_subscription(self, *a, **k):
        return None

    def create_timer(self, *a, **k):
        return None

    def get_clock(self):
        return types.SimpleNamespace(now=lambda: types.SimpleNamespace(to_msg=lambda: 0))


class Msg:
    def __init__(self, **k):
        self.header = types.SimpleNamespace(stamp=None, frame_id=None)
        self.__dict__.update(k)


class Field(Msg):
    FLOAT32 = 7


def stub(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


stub("rclpy")
stub("rclpy.node", Node=Node)
stub("geometry_msgs")
stub("geometry_msgs.msg", Twist=Msg, TransformStamped=Msg)
stub("nav_msgs")
stub("nav_msgs.msg", Odometry=Msg)
stub("sensor_msgs")
stub("sensor_msgs.msg", PointCloud2=Msg, PointField=Field)
stub("tf2_ros", TransformBroadcaster=lambda node: None)

real_read = Path.read_text
with mock.patch.object(Path, "read_text", lambda self, *a, **k: CAL_TEXT if str(self) == "/duck/calibration/sim.json" else real_read(self, *a, **k)):
    spec = importlib.util.spec_from_file_location("nav2_bridge", BRIDGE)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
check("the bridge imports: no module the duck no longer has", hasattr(bridge, "Bridge") and bridge.Tof8x8 is Tof8x8)

with mock.patch.object(bridge, "Rpc", lambda path: None), mock.patch.object(bridge, "StateStream", lambda *a, **k: None), \
        mock.patch.object(bridge.threading, "Thread", lambda *a, **k: types.SimpleNamespace(start=lambda: None)):
    b = bridge.Bridge()

# the sensor is mounted as the old cliff.configure(calibration/sim.json's tof) did: the profile's sim mount is that file's numbers
P = load("sim")
cal_tof = json.loads(CAL_TEXT)["tof"]
check("the bridge's sensor has the sim profile's mount, which is calibration/sim.json's tof block",
      (b.tof.pitch_offset_rad, b.tof.range_kind) == (math.radians(cal_tof["pitch_offset_deg"]), cal_tof["range"])
      == (math.radians(P.sensors.tof8x8.mount.pitch_offset_deg), P.sensors.tof8x8.mount.range_kind), (b.tof.pitch_offset_rad, b.tof.range_kind))

p = math.radians(25.0) / 2
STATE = {"imu": {"quat": [1.0, 0.0, 0.0, 0.0]}, "odom": {"position": [0.0, 0.0, 0.118], "yaw": 0.0},
         "frames": {"tof": {"pos": [0.08, 0.0, 0.11], "quat": [math.cos(p), 0.0, math.sin(p), 0.0]}}}


def frame(floor_until_m=None, drop_m=0.3):
    """Flat floor as the simulator reports it (radial ranges); beyond floor_until_m the floor drops by drop_m."""
    height, q = b.tof.sensor_pose(STATE)
    dist = []
    for beam in b.tof.beams:
        d = rotate(q, beam)
        if d[2] >= -0.01:
            dist.append(2000)
            continue
        t = -height / d[2]
        if floor_until_m is not None and t * math.hypot(d[0], d[1]) > floor_until_m:
            t = -(height + drop_m) / d[2]
        dist.append(int(t * 1000))
    return {"distance_mm": dist, "status": [5] * 64}


class _Lines:
    def __init__(self, lines):
        self.lines = lines

    def write(self, s):
        pass

    def flush(self):
        pass

    def __iter__(self):
        return iter(self.lines)


class FakeSocket:
    """The depth socket: tof.stream is accepted, then a flat frame and a frame with a drop arrive."""

    def __init__(self, *a):
        pass

    def connect(self, path):
        pass

    def makefile(self, mode):
        return _Lines([json.dumps({"jsonrpc": "2.0", "method": "tof.frame", "params": f}) + "\n" for f in (frame(), frame(floor_until_m=0.45))])


def npoints(msg):
    return len(msg.data) // 12


b.state = STATE
with mock.patch.object(bridge.socket, "socket", FakeSocket):
    b.tof_loop()
check("two frames went through the loop", b.counts["frames"] == 2, b.counts)
flat_drops, hole_drops = (npoints(m) for m in b.drops.sent)
flat_floor, hole_floor = (npoints(m) for m in b.floor.sent)
check("flat floor: floor points, no drop points", flat_floor > 0 and flat_drops == 0, (flat_floor, flat_drops))
check("floor ends 0.45 m ahead: drop points, and fewer floor points", hole_drops > 0 and hole_floor < flat_floor, (hole_floor, hole_drops))
pts = struct.unpack("<" + "f" * (3 * hole_drops), b.drops.sent[1].data)
direct = Tof8x8(P).drop_points(frame(floor_until_m=0.45), STATE)
check("the drop cloud is the sensor's drop_points: (ahead, left, 0.15)",
      len(direct) == hole_drops and all(abs(pts[3 * i] - direct[i][0]) < 1e-5 and abs(pts[3 * i + 1] - direct[i][1]) < 1e-5 for i in range(hole_drops)), len(direct))

print("NAV2 BRIDGE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
