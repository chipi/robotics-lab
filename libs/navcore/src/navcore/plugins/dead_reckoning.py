"""The LEGO robots' localisation (RFC-0038 section 3.3, D2, `dead_reckoning@1`): the pose from the state's odometry (the connector
already integrates the tachos; the EV3's heading from its gyro is its connector's business), and nothing else: it draws no map.

The odometry starts at the robot's first pose; `place(pose)` says where on the site that is (the operator's word: no truth reads it), and
from then on the belief is that placement composed with the odometry. Before a placement the map is the odometry's frame. A fix here is
the placement applied to the newest odometry: nothing corrects the odometry, so there is no jump to hold and `scale` is 1.

The map is the core's (RFC-0038 D9, step 6e): `live_map` is False and `grid` is None, so the navigator plans on another map source, the
core's free box when a run names none (RFC-0040 Q10). This plugin once built that box from the scene file's bounds; it reads no scene now
(ADR-0022: the scene is the runner's, and `runfile.scenefile` is forbidden to this package, scripts/check_boundaries.py).

Settings, as constructor arguments:
  profile  the robot's, given by the plugin set to every plugin; nothing of it is read here (the planner's cell is the core's)
  fix     the Localizer's numbers (navcore.frames); default FIX, the duck's `localisation.fix` block, of which only `move_m`,
           `move_rad`, `parted_m` and `parted_rad` act here (the navigator moves its memory when the placement moves the belief)
"""

from types import SimpleNamespace

from navcore.frames import Localizer, compose, inverse

FIX = SimpleNamespace(jump_m=0.3, jump_rad=0.35, record_m=0.1, loop_credit_s=3.0, hold_n=5, hold_agree_m=0.15, hold_agree_rad=0.1,
                      offset_max_m=1.0, offset_half_s=90.0, move_m=0.05, move_rad=0.02, parted_m=0.25, parted_rad=0.1)


class DeadReckoning:
    name = "dead_reckoning"
    version = 1
    ident = "dead_reckoning@1"

    def __init__(self, profile=None, fix=FIX):
        self.belief = Localizer(fix, max_jump_m=None, hold_n=None)
        self.scale = 1.0
        self.by_speed = []
        self.seen = None             # a source with no account of itself says nothing
        self.source = None           # no map service: the navigator binds no map socket for this source
        self.live_map = False        # it draws no map: the navigator plans on the core's map source, not on this plugin
        self.grid = None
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

    def needs_stationary(self) -> bool:
        return False

    def settle(self, hold, survey_timeout_s: float, tick_s: float) -> bool:
        """Nothing maps at a stop, so there is nothing to wait for."""
        return True
