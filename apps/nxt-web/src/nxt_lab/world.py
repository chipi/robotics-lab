"""What the simulated NXT's world shares with its scene: WorldParams (the sensor's and the integration's numbers), the scene.json boxes, and
the check that a start pose is free. The physics is MuJoCo's (nxt_lab.mj_world); the 2D kinematic world that stood here was removed with
ADR-0039, and with it the turn rate, the turn slip and the track geometry it took from WorldParams.

Every number in WorldParams is an assumption until D1 measures it on the brick (NXT-MVP1.md); none is a measurement."""

import hashlib
import json
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from runfile import scenefile

# what a --sim-params file or a WorldParams once had, for the 2D world's turn: refused by name, not as "unknown"
REMOVED = ("turn_rad_s", "turn_slip", "track_geometry")


@dataclass
class WorldParams:
    # K16's assumed full speed (KNOWN-ISSUES.md), the same number robots.nxt/nxt-1.json carries.
    speed_m_s: float = 0.3            # both tracks at +100
    # The footprint the run format draws (runfile adapters/nxt.py FOOTPRINT). A circle: it only tests the start pose here.
    body_radius_m: float = 0.10
    body_height_m: float = 0.12
    # The ultrasonic. UNVERIFIED: cone, range and resolution are from memory of the sensor's data sheet, not checked
    # against the brick; its height and angle are for D1 to measure.
    us_forward_m: float = 0.10        # from the body's centre along its heading
    us_height_m: float = 0.08
    us_cone_deg: float = 30.0         # full angle
    us_max_cm: int = 255              # what the sensor reads with nothing in range
    us_resolution_cm: int = 1
    us_rays: int = 9                  # rays across the cone; thin things can fall between them
    # About what an NXT motor does unloaded; the same number FakeRobot uses.
    tacho_deg_s_per_power: float = 9.0
    step_s: float = 0.02              # integration step: the obstacle stop is tested at this grain

    def validate(self) -> None:
        for name in ("speed_m_s", "body_radius_m", "body_height_m", "us_max_cm", "us_resolution_cm",
                     "tacho_deg_s_per_power", "step_s", "us_cone_deg"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be above 0")
        if not 0 < self.us_cone_deg < 180:
            raise ValueError("us_cone_deg must be between 0 and 180")
        if self.us_rays < 1:
            raise ValueError("us_rays must be at least 1")

    @classmethod
    def from_dict(cls, data: dict) -> "WorldParams":
        gone = sorted(set(data) & set(REMOVED))
        if gone:
            raise ValueError(f"world parameter(s) {gone} were removed with the kinematic engine (ADR-0039): MuJoCo's geometry and contact "
                             "decide how the robot turns and what its tachos read, so they are not parameters")
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"unknown world parameter(s): {sorted(unknown)}")
        params = cls(**data)
        params.validate()
        return params

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Box:
    """A scene.json box: a rotated rectangle `hx` by `hy` around (cx, cy), between heights z0 and z1."""

    name: str
    cx: float
    cy: float
    z0: float
    z1: float
    hx: float
    hy: float
    yaw: float = 0.0

    def local(self, x: float, y: float) -> tuple:
        c, s = math.cos(-self.yaw), math.sin(-self.yaw)
        px, py = x - self.cx, y - self.cy
        return c * px - s * py, s * px + c * py

    def gap(self, x: float, y: float) -> float:
        """Distance from a point to the box's footprint, 0 inside it."""
        lx, ly = self.local(x, y)
        return math.hypot(max(abs(lx) - self.hx, 0.0), max(abs(ly) - self.hy, 0.0))


def load_scene(path) -> tuple:
    """(boxes, bounds, the scene identity the world's constructor takes) of a scene.json."""
    raw = Path(path).read_bytes()
    scene = json.loads(raw)
    scenefile.check_version(scene, str(path))
    boxes = [Box(**{k: b[k] for k in ("name", "cx", "cy", "z0", "z1", "hx", "hy")}, yaw=b.get("yaw", 0.0)) for b in scene["boxes"]]
    return boxes, scene.get("bounds"), {"scene_id": scene.get("id", ""), "scene_sha256": hashlib.sha256(raw).hexdigest(),
                                        "scene_path": str(Path(path).resolve()), "scene_checksum": scenefile.checksum(scene)}


def check_start(boxes: list, bounds: list | None, params: WorldParams, pose: tuple) -> None:
    """Raise ValueError when the start pose's body circle is inside a box or outside the bounds. Boxes wholly below the floor (the stairwell's
    steps) cannot be hit, and a table top above the body's height cannot either."""
    x, y = pose[0], pose[1]
    r = params.body_radius_m - 1e-9
    free = True
    if bounds is not None:
        x0, x1, y0, y1 = bounds
        free = not (x - r < x0 or x + r > x1 or y - r < y0 or y + r > y1)
    if free:
        free = all(b.gap(x, y) >= r for b in boxes if b.z1 > 0.0 and b.z0 < params.body_height_m)
    if not free:
        raise ValueError(f"the start pose ({x}, {y}) is inside a box or outside the bounds")
