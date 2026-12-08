"""The LEGO robots' localisation (RFC-0038 section 3.3, D2, `dead_reckoning@1`): the pose from the state's odometry (the connector
already integrates the tachos; the EV3's heading from its gyro is its connector's business), and, for the planner, a bounded grid.

The map is the site's frame. The odometry starts at the robot's first pose; `place(pose)` says where on the site that is (the
operator's word: no truth reads it), and from then on the belief is that placement composed with the odometry. Before a placement the
map is the odometry's frame. A fix here is the placement applied to the newest odometry: nothing corrects the odometry, so there is
no jump to hold and `scale` is 1.

The grid is free inside the site's extent and nothing outside it (the planner reads outside the grid as infinitely costly): never
`EmptyMap`, never a map made from a sensor. Free, not unknown: unknown ground costs more everywhere and so changes no route, and
this robot has no sensor that would turn any of it known. The obstacles are the navigator's remembered points, which the range
plugin feeds (`CostGrid.with_blocked`), not this plugin's.

Settings, as constructor arguments (the profile's `localisation` block holds only the planner's cell, RFC-0038 D14):
  extent   the site's (x0, x1, y0, y1) in metres; None takes the bounds of the scene file `scene` (runfile.scenefile, the scene the
           navigator and the runner already read: the evaluator's bounds), read at the first grid
  scene    the scene id, default "apartment": the one scene nxt-web and the EV3 gate run in (`--world scenes/apartment/scene.json`)
  res_m    the grid's cell: the profile's `localisation.grid_res_m` (a profile that has none is refused, naming it); with no profile, 0.05,
           the duck's (robots/duck/profile.json), the cell the planner's rings and shadows were tuned on
  fix     the Localizer's numbers (navcore.frames); default FIX, the duck's `localisation.fix` block, of which only `move_m`,
           `move_rad`, `parted_m` and `parted_rad` act here (the navigator moves its memory when the placement moves the belief)
"""

import math
from types import SimpleNamespace

from navcore.frames import Localizer, compose, inverse
from runfile import scenefile

from .diffdrive import number

FIX = SimpleNamespace(jump_m=0.3, jump_rad=0.35, record_m=0.1, loop_credit_s=3.0, hold_n=5, hold_agree_m=0.15, hold_agree_rad=0.1,
                      offset_max_m=1.0, offset_half_s=90.0, move_m=0.05, move_rad=0.02, parted_m=0.25, parted_rad=0.1)
RES_M = 0.05
SCENE = "apartment"


class DeadReckoning:
    name = "dead_reckoning"
    version = 1
    ident = "dead_reckoning@1"

    def __init__(self, profile=None, extent: tuple | None = None, scene: str = SCENE, res_m: float | None = None, fix=FIX):
        if res_m is None:
            res_m = number(profile, "localisation.grid_res_m") if profile is not None else RES_M
        if res_m <= 0:
            raise ValueError(f"res_m must be above 0, not {res_m}")
        if extent is not None and not (extent[0] < extent[1] and extent[2] < extent[3]):
            raise ValueError(f"extent is (x0, x1, y0, y1) with x0 < x1 and y0 < y1, not {extent}")
        self.extent, self.scene, self.res_m = extent, scene, res_m
        self.belief = Localizer(fix, max_jump_m=None, hold_n=None)
        self.scale = 1.0
        self.by_speed = []
        self.seen = None             # a source with no account of itself says nothing
        self.source = None           # no map service: the navigator binds no map socket for this source
        self.landmarks = self.closure_agree_m = self.assoc_m = self.unique_m = None      # no landmark numbers: the objects are refused (no camera)
        self.frame = (0.0, 0.0, 0.0)  # the site <- odometry change `place` set; none until then
        self.rpc = None

    def bind(self, rpc) -> None:
        self.rpc = rpc

    # ---- the pose ------------------------------------------------------------------------------------------------------
    def on_odom(self, t_ns: int, odom_pose: tuple) -> None:
        self.belief.on_odom(t_ns, odom_pose)

    def _apply(self) -> bool:
        if not self.belief._odom:
            return False
        t_ns, odom = self.belief._odom[-1]
        return self.belief.on_fix(t_ns, compose(self.frame, odom))

    def fix(self, record, frames_on: bool = True, fault=None, t0: float = 0.0) -> bool:
        """The placement applied to the newest odometry; False before any odometry. Nothing is recorded: nothing here can be wrong."""
        return self._apply()

    def place(self, pose: tuple) -> tuple:
        """The robot stands at `pose` on the site (x, y, yaw) now. Returns the frame change, the site against the odometry's origin."""
        here = self.belief._odom[-1][1] if self.belief._odom else (0.0, 0.0, 0.0)
        self.frame = compose(tuple(pose), inverse(here))
        self._apply()
        return self.frame

    def pose(self) -> tuple | None:
        return self.belief.pose()

    def to_map(self, odom_pose: tuple) -> tuple | None:
        return self.belief.to_map(odom_pose)

    def frame_delta(self) -> tuple | None:
        return self.belief.delta()

    def nudge(self, dx: float, dy: float) -> tuple:
        return self.belief.nudge(dx, dy)

    def commanded(self, vx: float, vyaw: float = 0.0, vy: float = 0.0) -> None:
        """The odometry is taken as it is at every speed: nothing to correct by."""

    # ---- the map -------------------------------------------------------------------------------------------------------------
    def bounds(self) -> tuple:
        return self.extent if self.extent is not None else tuple(scenefile.load(self.scene).bounds)

    def grid(self, frames_on: bool = True, fault=None, fault_grid: bool = False, t0: float = 0.0) -> dict:
        """The site's extent as a grid dict (res_m, origin, width, height, cells): every cell free, in the site's frame."""
        x0, x1, y0, y1 = self.bounds()
        w, h = math.ceil((x1 - x0) / self.res_m - 1e-9), math.ceil((y1 - y0) / self.res_m - 1e-9)
        return {"res_m": self.res_m, "origin": [x0, y0], "width": w, "height": h, "cells": "." * (w * h)}

    def needs_stationary(self) -> bool:
        return False

    def settle(self, hold, survey_timeout_s: float, tick_s: float) -> bool:
        """Nothing maps at a stop, so there is nothing to wait for."""
        return True
