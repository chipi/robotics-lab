"""The NXT's MuJoCo world (RFC-0037): the 2D world's interface (nxt_lab.world.World: pose, step, range_cm, reset, scene_id, params) over
the Shooterbot's physics model, robots/nxt-shooterbot/robot.xml, so SimRobot runs on either. Needs MuJoCo (nxt-web's `mujoco` extra) and the
meshes `make robots-lego` builds.

What is physics here and what is not. The pose is the chassis body's, whatever the wheels and the floor make of the commands. Each track is
a row of velocity-driven wheels (the model's own, from from_ldraw.py): a power sets the row's wheel speed to power/100 * speed_m_s / the
wheel's radius, and the floor, the friction and the mass decide the rest. So turn_rad_s, turn_slip and body_height_m of WorldParams do not
apply (the geometry and the contact turn the robot; the 2D world's 1.5 rad/s at +100/-100 is a guess this model does not share), and
body_radius_m only tests the start pose. The ultrasonic is us_rays rangefinder rays on sites at us_forward_m and us_height_m. Every number in
the model is an assumption until D1 measures it on the brick (the MJCF's header says which)."""

import math
from pathlib import Path

import mujoco
import numpy as np

from nxt_lab import mj_scene
from nxt_lab.world import World, WorldParams, load_scene

DEFAULT_ROBOT = Path(__file__).resolve().parents[4] / "robots" / "nxt-shooterbot" / "robot.xml"
SIDES = ("left", "right")


class MjWorld:
    engine = "mujoco"

    def __init__(self, boxes: list, bounds: list | None, params: WorldParams | None = None, start: tuple = (0.0, 0.0, 0.0),
                 scene_id: str = "", scene_sha256: str = "", scene_path: str = "", scene_checksum: str = "",
                 robot: Path | str | None = None):
        self.params = params or WorldParams()
        self.params.validate()
        self.scene_id, self.scene_sha256 = scene_id, scene_sha256
        self.scene_path, self.scene_checksum = scene_path, scene_checksum
        self.bounds = bounds
        robot = Path(robot or DEFAULT_ROBOT)
        if not (robot.is_file() and (robot.parent / "meshes" / "chassis_collision.stl").is_file()):
            raise FileNotFoundError(f"{robot} or its meshes are missing: the MuJoCo world needs `make ldraw-fetch robots-lego`")
        # the 2D world, kept for one thing: it says whether a start pose is free (inside a box, outside the bounds), the same way and in the
        # same words
        self._footprint = World(boxes, bounds, self.params, start)
        spec = mujoco.MjSpec.from_file(str(robot))
        mj_scene.add_scene(spec, boxes, bounds)
        self._add_ultrasonic(spec)
        self.model = spec.compile()
        self.data = mujoco.MjData(self.model)
        self._box_geoms = np.array([mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, b.name) for b in boxes], dtype=int)
        self.contact = False
        self._carry = 0.0                 # physics time owed to MuJoCo's step, so odd-length steps lose nothing over a run
        self._jid = lambda name: mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, name)
        self._free_qpos = self.model.jnt_qposadr[self._jid(f"{self._root_name()}_free")]
        radius = float(self.model.numeric("wheel_radius_m").data[0])
        self._stand_z = float(self.model.numeric("stand_z_m").data[0])
        # a row's actuators: the joint that is the side's name and the ones named for it (left, left_idler, left_w1 ...)
        self._rows = {s: [a for a in range(self.model.nu)
                          if (n := mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)) == s or n.startswith(s + "_")] for s in SIDES}
        self._sprocket = {s: self.model.jnt_qposadr[self._jid(s)] for s in SIDES}
        no_load = [n for n in spec.numerics if n.name == "no_load_rad_s"]
        if no_load:
            # a wheeled base (robots/ev3-base): the wheel sits on the motor's shaft, so power 100 is the motor's no-load speed (the model's
            # own number, not WorldParams.speed_m_s) and the tacho counts the wheel's degrees, the motor's own
            self._rad_s_at_100 = float(no_load[0].data[0])
            self._tacho_ratio = 1.0
        else:
            self._rad_s_at_100 = self.params.speed_m_s / radius
            # The tachos count the sprocket's degrees. The motor-to-track ratio is not known: it is taken so that full power reads the 2D
            # world's tacho_deg_s_per_power, so the two engines' tachos run at the same rate (their track widths differ: track_geometry).
            self._tacho_ratio = self.params.tacho_deg_s_per_power * 100.0 / math.degrees(self._rad_s_at_100)
        self._radius, self._robot, self._geometry = radius, robot, None
        self._rest_z = None
        self.start = start
        self._place(start, self._stand_z + 0.004)
        for _ in range(round(1.0 / self.model.opt.timestep)):      # it falls its few millimetres onto the floor and rests
            mujoco.mj_step(self.model, self.data)
        self._rest_z = float(self.data.qpos[self._free_qpos + 2])
        self.reset(start)

    @classmethod
    def from_scene(cls, path, params: WorldParams | None = None, start: tuple = (0.0, 0.0, 0.0), robot=None) -> "MjWorld":
        boxes, bounds, meta = load_scene(path)
        return cls(boxes, bounds, params, start, robot=robot, **meta)

    def _root_name(self) -> str:
        return mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_BODY, 1)

    def _add_ultrasonic(self, spec: "mujoco.MjSpec") -> None:
        """us_rays rangefinder rays across us_cone_deg, from a site us_forward_m ahead of the body's centre and us_height_m above the floor
        (or, when the model has a site called "ultrasonic", from that: the sensor's own place on the built robot)."""
        p = self.params
        body = spec.worldbody.first_body()
        stand_z = next(n for n in spec.numerics if n.name == "stand_z_m").data[0]
        there = next((s for s in spec.sites if s.name == "ultrasonic"), None)
        origin = list(there.pos) if there is not None else [p.us_forward_m, 0.0, p.us_height_m - stand_z]
        half = math.radians(p.us_cone_deg) / 2.0
        to_x = [math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0]          # a site's ray runs along its z: turn z to x, then by the ray's angle about z
        for k in range(p.us_rays):
            offset = 0.0 if p.us_rays == 1 else -half + k * 2.0 * half / (p.us_rays - 1)
            quat = np.zeros(4)
            mujoco.mju_mulQuat(quat, np.array([math.cos(offset / 2), 0.0, 0.0, math.sin(offset / 2)]), np.array(to_x))
            body.add_site(name=f"us{k}", pos=origin, quat=quat, size=[0.002, 0.002, 0.002], group=4)
            sensor = spec.add_sensor(name=f"us{k}", type=mujoco.mjtSensor.mjSENS_RANGEFINDER, objtype=mujoco.mjtObj.mjOBJ_SITE,
                                     objname=f"us{k}")
            sensor.intprm[0] = 1                                   # what <rangefinder> writes: one value, the distance

    def _place(self, start: tuple, z: float) -> None:
        x, y, yaw = start
        mujoco.mj_resetData(self.model, self.data)
        q = self._free_qpos
        self.data.qpos[q:q + 3] = (x, y, z)
        self.data.qpos[q + 3:q + 7] = (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))
        mujoco.mj_forward(self.model, self.data)

    def reset(self, start: tuple | None = None) -> None:
        """Back to the start pose, at rest on the floor, wheels at zero, motors told zero. Settled the moment it returns."""
        if start is not None:
            self._footprint.reset(start)         # raises ValueError for a pose inside a box or outside the bounds
            self.start = start
        else:
            self._footprint.reset()
        self._place(self.start, self._rest_z)
        self._carry = 0.0
        self.contact = False

    def pose(self) -> tuple:
        q = self._free_qpos
        w, x, y, z = self.data.qpos[q + 3:q + 7]
        return (float(self.data.qpos[q]), float(self.data.qpos[q + 1]), math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))

    def tacho_deg(self, side: str) -> float:
        """The side's sprocket angle in the tacho's degrees (positive going forward): counts what the wheels turn, which slips on the floor."""
        return math.degrees(float(self.data.qpos[self._sprocket[side]])) * self._tacho_ratio

    def track_geometry(self) -> tuple:
        """(sprocket diameter, effective track width) in metres that read this model's own tachos back as its commanded motion, as
        WorldParams.track_geometry does for the 2D world. The diameter is the wheel's, over the tacho ratio. The width is measured, not the
        wheel spacing: a skid-steer scrubs, so the width that turns the robot by what the tachos say is wider than its rows are apart
        (0.157 m against 0.14 m on the Shooterbot). It is measured once, on first use, by a turn on the spot on a bare floor in a copy of
        this world, so a change to the model's friction, mass or motor changes it with them. Like a real robot's calibration, which would
        write the same two numbers into the profile (RFC-0034) and have the config's odom_* override these."""
        if self._geometry is None:
            diameter = 2.0 * self._radius / self._tacho_ratio
            self._geometry = (diameter, self._measure_track_width(math.pi * diameter / 360.0))
        return self._geometry

    def _measure_track_width(self, m_per_deg: float, power: int = 50, seconds: float = 3.0, dt: float = 0.02) -> float:
        """(right travel - left travel) / the yaw turned, from a turn on the spot each way (power each side, opposite ways), averaged.
        The yaw is summed step by step: a turn is more than half a circle."""
        bare = MjWorld([], None, self.params, (0.0, 0.0, 0.0), robot=self._robot)
        widths = []
        for sign in (1, -1):
            bare.reset()
            l0, r0, prev, yaw = bare.tacho_deg("left"), bare.tacho_deg("right"), 0.0, 0.0
            for _ in range(round(seconds / dt)):
                bare.step(-sign * power, sign * power, dt)
                now = bare.pose()[2]
                yaw += math.remainder(now - prev, math.tau)
                prev = now
            widths.append((bare.tacho_deg("right") - r0 - (bare.tacho_deg("left") - l0)) * m_per_deg / yaw)
        return sum(widths) / len(widths)

    def step(self, left: int, right: int, dt: float) -> None:
        """Advance dt seconds on track powers (-100..100, forward as the robot sees it), in MuJoCo's own steps."""
        for side, power in zip(SIDES, (left, right)):
            self.data.ctrl[self._rows[side]] = max(-100.0, min(100.0, power)) / 100.0 * self._rad_s_at_100
        self._carry += dt
        n = int(self._carry / self.model.opt.timestep + 1e-9)
        self._carry -= n * self.model.opt.timestep
        # touching at any physics step of this one: a robot pushed against a wall hops by a millimetre and would flicker if only the last were read
        self.contact = False
        for _ in range(n):
            mujoco.mj_step(self.model, self.data)
            c = self.data.contact[:self.data.ncon]
            self.contact = self.contact or bool(np.isin(c.geom1, self._box_geoms).any() or np.isin(c.geom2, self._box_geoms).any())

    def range_cm(self) -> int:
        """What the ultrasonic reads from the current pose: the nearest echo across the cone, in whole resolution steps."""
        p = self.params
        mujoco.mj_forward(self.model, self.data)
        best = p.us_max_cm / 100.0
        for d in self.data.sensordata[:self.model.nsensor]:
            if 0.0 <= d < best:                  # a ray that hits nothing reads -1
                best = float(d)
        steps = round(best * 100.0 / p.us_resolution_cm)
        return min(p.us_max_cm, int(steps * p.us_resolution_cm))
