"""The LEGO robots' range sensing (RFC-0038 section 3.3, D5, `range1d@1`): the ultrasonic, the second shape of the interface after the
duck's 8x8 (a third, a 2D scan, is written down as the Burger's case). One distance, the nearest echo in the sensor's cone: a frame
is `{t_ns, range_m, seq}` (`range_m` None for nothing in range), read from the connector's depth socket (`range.stream`, notifications
`range.frame`; libs/legoconnect), as the duck's depth socket serves `tof.stream` and `tof.frame`.

What the navigator makes of one frame, derived once (`derive`): one obstacle return straight ahead, at the sensor's mount
(`sensors.<id>.mount.x_m`, `y_m`) plus the range, no drops and no low points: an ultrasonic cannot tell a floor from a drop, so it
reports neither, and `unseen_ahead` has no floor to have seen (None: nothing is unseen). `block` is how far ahead of the robot's centre
the return lies when it is inside the reflex's corridor (`footprint.radius_m` + `reflex_margin_m` each side), as tof8x8's is.

Nothing here assumes an 8x8 or a number of beams: `rel` is a list of returns in the robot's frame (ahead, left, height, kind), whatever the
sensor, and the hazards are lists that may be empty.

Numbers: the profile's `sensors.<id>` of the one sensor of kind `range` (`mount`, `range_m`, `reflex_ahead_m`, `reflex_margin_m`,
`emergency_mm`) and `footprint.radius_m`.
"""

import math
import threading

from navcore.interfaces import NO_DROPS
from runfile import jsonrpc

from .diffdrive import number

WITHIN_M = 0.8


class NoImpairment:
    """The sensor has no simulated impairment stage (the duck's depth impairments are the 8x8's): what a run records is that it is off."""

    def record(self) -> dict:
        return {"enabled": False, "seed": 0}


class RangeView:
    """One frame as the navigator reads it (navcore.interfaces.DerivedView): the return in the robot's frame (`rel`: ahead, left, height,
    kind), in the map frame (`points`), the drops (none) and the blocking distance."""

    def __init__(self, sensor: "Range1d", frame: dict, state: dict | None, dt_ms: float | None, pose: tuple | None):
        self.sensor, self.frame, self.state, self.dt_ms, self.pose = sensor, frame, state, dt_ms, pose
        self.rel = self.drops = self.block = self.points = None
        self.ok = False
        if state is None or not isinstance(frame, dict) or "range_m" not in frame:
            return
        self.ok = True
        self.rel = [(sensor.mount_x_m + frame["range_m"], sensor.mount_y_m, sensor.mount_z_m, "obstacle")] if frame["range_m"] is not None else []
        self.drops = []
        self.block = sensor.blocking_ahead(self.rel, sensor.reflex_half_w_m)
        if pose is not None:
            c, s = math.cos(pose[2]), math.sin(pose[2])
            self.points = [[round(pose[0] + c * ax - s * ay, 3), round(pose[1] + s * ax + c * ay, 3), round(z, 3), kind[0]]
                           for ax, ay, z, kind in self.rel]

    def payload(self) -> dict:
        """The frame's record: the frame, its times, the paired state's time, the pose and what was derived. (Not runfile's depth_frame,
        which is an 8x8's: the writer of a LEGO goal run is step 10's decision.)"""
        fr = self.frame
        p = {"range_m": fr.get("range_m"), "frame_t_ns": int(fr.get("t_ns") or 0), "seq": fr.get("seq")}
        if self.state is not None and "t_ns" in self.state:
            p["state_t_ns"] = int(self.state["t_ns"])
            if self.dt_ms is not None:
                p["pair_dt_ms"] = round(self.dt_ms, 3)
        if self.ok and self.pose is not None:
            p["pose"] = list(self.pose[:3])
            p["derived"] = {"points": self.points, "drop_points": [], "block_m": self.block} if self.block is not None else \
                {"points": self.points, "drop_points": []}
        return p


class Range1d:
    name = "range1d"
    version = 1
    ident = "range1d@1"

    def __init__(self, profile):
        found = [(k, v) for k, v in profile.sensors.data.items() if isinstance(v, dict) and v.get("kind", k) == "range"]
        if len(found) != 1:
            raise LookupError(f"the profile of {profile.get('id', '?')} has {len(found)} sensors of kind range: range1d@1 reads exactly one")
        self.sensor_id = found[0][0]
        req = lambda path: number(profile, f"sensors.{self.sensor_id}.{path}")                           # noqa: E731
        opt = lambda path: float(profile.get(f"sensors.{self.sensor_id}.{path}", 0.0))                   # noqa: E731
        self.mount_x_m, self.mount_y_m, self.mount_z_m = req("mount.x_m"), opt("mount.y_m"), opt("mount.z_m")
        self.range_m = req("range_m")
        self.reflex_ahead_m, self.emergency_mm = req("reflex_ahead_m"), req("emergency_mm")
        self.reflex_half_w_m = number(profile, "footprint.radius_m") + req("reflex_margin_m")
        self.impairment = NoImpairment()
        self.layer_m = WITHIN_M          # what it sees this close joins the obstacle memory: its own reach for `obstacle_points`
        self.drops = NO_DROPS            # an ultrasonic cannot tell a floor from a drop: nothing feeds the cliff stop or the drops' rings
        self.on_frame = None             # called with each frame (the navigator derives, logs and remembers it)
        self.last, self.frames = None, 0
        self._nearest_mm = None
        self._stream = None
        self._lock = threading.Lock()

    # ---- the stream ----------------------------------------------------------------------------------------------------
    def open(self, path) -> None:
        """range.stream on the connector's depth socket, read on a thread: each range.frame is fed in."""
        self._stream = jsonrpc.Stream(path, "range.stream", None, "range.frame", self.feed, hello={"client": "navigator"})

    def feed(self, frame: dict) -> None:
        """One frame from the stream (or a test): keep it, its nearest return, and tell the navigator."""
        m = frame.get("range_m")
        with self._lock:
            self.last, self.frames = frame, self.frames + 1
            self._nearest_mm = None if m is None else m * 1000.0
        if self.on_frame:
            self.on_frame(frame)

    def nearest_mm(self) -> float | None:
        return self._nearest_mm

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()

    def set_impairment(self, profile, override: dict | None = None) -> None:
        """This sensor has no impairment stage: a run that asks for one is refused, not recorded as unimpaired."""
        if override and override.get("enabled"):
            raise ValueError("range1d@1 has no impairment stage: the simulator's depth impairments are the 8x8's")
        self.impairment = NoImpairment()

    # ---- what a frame says ---------------------------------------------------------------------------------------------------
    def derive(self, frame: dict, state: dict | None, dt_ms: float | None, pose: tuple | None) -> RangeView:
        return RangeView(self, frame, state, dt_ms, pose)

    @staticmethod
    def blocking_ahead(rel: list, half_width_m: float) -> float | None:
        """How far ahead (m, from the robot's centre) the nearest obstacle return lies inside the corridor; None when there is none."""
        ahead = [p[0] for p in rel if p[3] == "obstacle" and p[0] > 0 and abs(p[1]) <= half_width_m]
        return min(ahead) if ahead else None

    def obstacle_points(self, frame: dict, state: dict, within_m: float = WITHIN_M) -> list:
        """(ahead, left) of the return when it is within within_m of the sensor, relative to the robot's centre and heading (the
        navigator places it with the pose); [] for nothing in range."""
        m = frame.get("range_m")
        return [] if m is None or m > within_m else [(self.mount_x_m + m, self.mount_y_m)]

    def low_points(self, frame: dict, state: dict, within_m: float = WITHIN_M) -> list:
        """An ultrasonic has no low band."""
        return []

    def below_counts(self, height_m: float, range_m: float) -> bool:
        """No return of this sensor is below the floor."""
        return False

    def unseen_ahead(self, path_ahead: list, pose: tuple, seen, skip=(), **kw) -> tuple | None:
        """The floor is not looked at before it is stepped on: nothing is unseen."""
        return None
