"""The five interfaces a robot's plugins implement (RFC-0020 §4, and the local controller of RFC-0025 section 3.7). The navigator decides; the plugins only answer.

A robot's profile names one implementation of each (`plugins`: `duck-walk@1`, `tof8x8@1`, `mapd@1`, `duck-head@1`, or the capabilities
`diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none`), loaded by name (`navcore.plugins.load`, through the robot's own registry first). A plugin is built from the profile and holds the robot's numbers as instance state, so two robots
can run in one process. Hazard memory (edges, drops, suspected drops, what the floor showed) is the navigator's, not a plugin's:
a plugin is handed the hazards it must evaluate a motion against and returns classified frames, never remembers them.

Checked by `isinstance` (the classes are runtime-checkable Protocols): tests/test_plugins.py holds the duck's four to them, and a
robot that cannot look (`capable = False`) to what the navigator then does.
"""

from dataclasses import dataclass
from typing import Any, Callable, Protocol, runtime_checkable

from navcore.frames import Localizer

# The members that are data, not calls, are what the navigator reads around the calls (RFC-0038 section 3.2, step 4): a plugin that
# lacks one is not that interface. The two the navigator reads with a default (`Localisation.place`, `LocalController.lateral`) are
# declared with that default's value, which a plugin states: `place = None`, `lateral = False`.


class ArcLimits(Protocol):
    """The arc a turn while walking sweeps."""

    clear_mm: float            # the nearest the range sensor may read ahead for the arc to be taken


class Impairment(Protocol):
    """What a range sensor was made to get wrong (the simulator's depth impairments), as a run records it."""

    def record(self) -> dict: ...


@dataclass(frozen=True)
class DropRules:
    """What a range sensor that can see a drop gives the navigator to act on one: the numbers of the cliff stop, of the rings round a
    remembered drop and a measured edge, of the glance that measures one, and of the memory that suspects one from the sides (the duck's
    `sensors.tof8x8.drop_frames` and `side_drops`, and its `error_budget`; RFC-0038 step 6d: the core reads them here, not from the
    profile). A sensor that reports no drop gives NO_DROPS: nothing feeds any of them."""

    frames: int                # a drop is real once seen in this many frames in a row
    cliff_stop_m: float        # a drop this close ahead stops the robot
    lethal_m: float            # the ring round a remembered drop that is lethal, and the one beyond it that is inflated
    inflate_m: float
    edge_lethal_m: float       # the same two rings round a drop's edge a glance measured (and round a suspected drop)
    edge_inflate_m: float
    confirm_m: float           # a suspected drop this near is looked at
    hold_off_m: float          # a goal inside a drop's ring is held off at the nearest place out of it this near
    hold_detour: float         # ... and only when the way is no longer than this times the straight line, + 0.3 m
    glanced_m: float           # a suspicion this near one already looked at is not looked at again
    absorb_m: float            # a suspicion this near a measured edge is that drop going on
    beyond_m: tuple            # a drop's hole goes on behind its edge: remembered again at each of these further along the ray
    corridor_m: float          # a hazard this much closer to the path than lethal_m + inflate_m is near the way (the pace's)
    suspect_frames: int        # the suspect memory: frames that put a below-floor return in a cell before it is suspected
    suspect_ratio: float       # ... how much more often below than floor
    suspect_clear_m: float     # ... and how far a glance's floor clears a suspicion


NO_DROPS = DropRules(frames=0, cliff_stop_m=0.0, lethal_m=0.0, inflate_m=0.0, edge_lethal_m=0.0, edge_inflate_m=0.0, confirm_m=0.0, hold_off_m=0.0,
                     hold_detour=0.0, glanced_m=0.0, absorb_m=0.0, beyond_m=(), corridor_m=0.0, suspect_frames=0, suspect_ratio=0.0,
                     suspect_clear_m=0.0)


class DerivedView(Protocol):
    """One frame as the navigator reads it, derived once (`RangeSensing.derive`)."""

    frame: dict
    state: dict | None
    dt_ms: float | None
    pose: tuple | None         # the pose of the paired state
    ok: bool                   # the frame and state could be read
    rel: list | None           # the returns in the robot's frame
    drops: list | None         # where the floor is not there
    points: list | None        # the returns in the map frame
    block: float | None        # how far ahead an obstacle sits in the corridor

    def payload(self) -> dict:
        """The depth_frame record: the raw frame, its times, the paired state's replay fields, the pose and what was derived."""


@runtime_checkable
class Locomotion(Protocol):
    """A wanted motion in, the robot's commands out; where it may turn."""

    name: str
    version: int
    pivot_vx: float            # the forward speed a turn on the spot is sent with, against the robot's own creep
    pivot_drop_m: float        # a turn on the spot needs this much room from a remembered drop,
    pivot_edge_m: float        # ... from a measured edge,
    pivot_obstacle_m: float    # ... and from an obstacle
    tight_pivot_m: float       # the least room a tight pivot is still allowed in
    arc: ArcLimits
    tight_spots: list          # [(x, y), last tick] of each tight pivot, one per spot (tight_pivot_ok)
    step_over_m: float | None  # the highest part it walks over (the objects' limit); None for a robot with no objects

    def bind(self, robot) -> None:
        """The channel commands go over (a robot RPC with `call(method, params)`)."""

    def stand_turn_rate(self, elapsed_s: float) -> float:
        """The turn rate (rad/s, a magnitude) a turn on the spot is sent at, `elapsed_s` into it: what the explorer's survey turns by."""

    def command(self, vx: float, vyaw: float, vy: float = 0.0) -> None:
        """Send one motion to the robot (`vy`, sideways, is 0 unless the local controller's `lateral` is on)."""

    def stop(self) -> None:
        """Send a zero motion (the deadman wants one every tick; every stop ends with one)."""

    def drive(self, err: float, yaw: float, now: float, st, near: bool, pivot_ok: bool, close: bool):
        """The motion (a Twist) that takes a robot whose heading is `err` off the lookahead, walking or turning, from the
        follower's state `st` (the part of following a path that is the robot's own: the kick, the slowest walk, the creep)."""

    def can_pivot(self, room_m: float, xy: tuple, drops: list, edges: list) -> bool:
        """Is there room to turn on the spot here: clear of obstacles and of the drops and measured edges."""

    def tight_pivot_ok(self, room_m: float, xy: tuple, drops: list, edges: list, now: float) -> bool:
        """No room for the usual turn: may it pivot anyway, once for this spot, while the room lasts."""

    def arc_clear(self, costs, pose: tuple, turn: float, nearest_mm, drops: list, edges: list, suspected: list) -> bool:
        """Is the floor a turn while walking sweeps clear (turn > 0 to the left)."""

    def come_to_rest(self, hold: Callable[[], None], latest: Callable[[], dict | None], clock, tick_s: float, limits) -> dict:
        """The end of a leg: how this robot comes to rest, and how it says it did. `hold` sends one zero motion, `latest` reads the
        newest state, `clock` has monotonic() and sleep(s), `limits` is navcore.rest.Limits (the navigator's numbers; a robot that
        stops differently may ignore them). Returns {"still": None} when there was nothing to wait on (nothing is recorded), else
        {"held_s", "still", "odom_moved_m"}."""


@runtime_checkable
class RangeSensing(Protocol):
    """The robot's sensor: frames in, obstacles, floor and drops out."""

    name: str
    version: int
    on_frame: Callable | None      # called with each frame as it arrives (the navigator derives and logs it)
    reflex_ahead_m: float          # the reflex: an obstacle return inside the corridor, within this ahead, stops the robot
    reflex_half_w_m: float         # ... the corridor's half width
    emergency_mm: float            # ... and any return at all within this stops it
    impairment: Impairment         # what the sensor was made to get wrong; a run records it
    layer_m: float                 # the obstacle memory: what the sensor sees this close joins it every tick
    drops: DropRules               # what it takes to act on a drop it sees; NO_DROPS for a sensor that cannot tell one from the floor

    def open(self, path) -> None:
        """Start reading the sensor's stream."""

    def derive(self, frame: dict, state: dict | None, dt_ms: float | None, pose: tuple | None) -> DerivedView:
        """A frame, the robot state it was paired with and the pose of that state, as what the navigator makes of it: points in
        the map frame, drop points, how far ahead an obstacle sits in the corridor (a perception, derived once)."""

    def set_impairment(self, profile, override: dict | None = None) -> None:
        """This run's impairment of the sensor, over the profile's (the simulator only)."""

    def below_counts(self, height_m: float, range_m: float) -> bool:
        """A below-floor return (height above the floor, negative) deep enough for its range to count toward a suspicion."""

    def obstacle_points(self, frame: dict, state: dict, within_m: float = 0.8) -> list:
        """The frame's obstacle returns within `within_m`, as (x, y) in the map frame of the state's pose."""

    def low_points(self, frame: dict, state: dict, within_m: float = 0.8) -> list:
        """The returns of the low band: things a few cm tall that the floor margin reads as floor."""

    def unseen_ahead(self, path_ahead: list, pose: tuple, seen: Callable, skip=()) -> tuple | None:
        """The first spot along the path the sensor has not seen the floor of (a spot in `skip` aside), None when all is seen."""

    def nearest_mm(self) -> float | None:
        """The nearest valid return straight ahead, None when there is none."""

    def close(self) -> None:
        """Stop reading."""


@runtime_checkable
class MapSource(Protocol):
    """Where the planner's grid comes from (RFC-0040 section 3.3, RFC-0038 D9): a prior map, a site's map, a live map (`LiveMap` over
    a localisation that maps) or the all-free box (`FreeBox`). The navigator plans on its map source only; the localisation only
    places the robot on it. The navigator asks `grid` at each replan, so a source answers from memory."""

    ident: str      # "live_map@1", "free_box@1", "prior_map@1"
    live: bool      # True: the grid grows while the robot moves, so frontiers mean something

    def describe(self) -> dict:
        """Once, at the start of a run: what the run records of the map (`mode`, the `extent`, and for a file its id and sha256)."""

    def grid(self, frames_on: bool = True, fault=None, fault_grid: bool = False, t0: float = 0.0) -> dict:
        """The grid dict (res_m, origin, width, height, cells) in the belief's frame. The fault arguments are the simulator's test
        injection into a live map; a source that is not one ignores them."""


@runtime_checkable
class Localisation(Protocol):
    """Where the robot is, how sure, and the map it draws if it draws one (`live_map`), which the core's `LiveMap` adapts."""

    name: str
    version: int
    belief: Localizer       # the shared localizer the plugin owns: the frames logic is the navigator's
    scale: float            # the odometry scale: map and pose are in true metres
    by_speed: list          # [(speed, scale)] sorted; empty when the scale is one number
    source: str | None      # the map service the source draws on (the duck's `mapd`), None for one that has none: the navigator binds a map socket only for the former
    seen: dict | None       # the source's last account of itself (lost, loops, relocalizations, islands); None before it says anything
    place: Callable | None  # place(pose) -> the frame change; None for a source that cannot be placed on the map
    live_map: bool          # True: the source draws a map as it goes (mapd's) and `grid` answers; False: it only places the robot, `grid` is None and the navigator plans on another map source
    grid: Callable | None   # grid(frames_on, fault, fault_grid, t0) -> the map as a grid dict (res_m, origin, width, height, cells), in the belief's frame and the robot's true metres; None unless `live_map`
    # What the navigator needs of a source to keep objects (a camera's, RFC-0016) and to check a loop closure against them; None for a source with
    # no landmark numbers, which refuses the objects. The gate's own numbers (`belief.fix`: jump, parted, move) are the belief's.
    landmarks: Any | None   # the relocaliser's numbers: match_m, range_m, anchor_*, window_s, min_n, spread_m, deadband_m, gain, max_step_m
    closure_agree_m: float | None   # a held loop closure is taken when the landmarks put their anchors within this of where it puts them
    assoc_m: float | None   # a detection this close to a tracked object of its kind is that object
    unique_m: float | None  # ... for a kind the site has one of: drift between two sightings

    def bind(self, rpc) -> None:
        """The channel the source answers on: the map socket's, None for a source with no `source`."""

    def pose(self) -> tuple | None:
        """The belief's pose (x, y, yaw) on the map, None before it has one."""

    def fix(self, record, frames_on: bool = True, fault=None, t0: float = 0.0) -> bool:
        """Ask the source for a fix and apply it (the gate holds a jump too large to believe); what it says about itself it says
        through `record`. False when there was none."""

    def needs_stationary(self) -> bool:
        """Does the source map only when the robot stands still (so the navigator stops to let it)."""

    def settle(self, hold: Callable, survey_timeout_s: float, tick_s: float) -> bool:
        """Stand still (`hold()` each tick) until the source is mapping this stop. True when it was."""

    def on_odom(self, t_ns: int, odom_pose: tuple) -> None:
        """Every odometry sample (the robot's own, unscaled)."""

    def commanded(self, vx: float, vyaw: float = 0.0, vy: float = 0.0) -> None:
        """The motion now commanded: a source whose odometry error depends on speed corrects the steps that follow by it."""

    def to_map(self, odom_pose: tuple) -> tuple | None:
        """An odometry pose on the map, at the odometry's own instant."""

    def frame_delta(self) -> tuple | None:
        """The belief's frame against the source's own: how far a held jump or a correction has moved it."""

    def nudge(self, dx: float, dy: float) -> tuple:
        """Move the belief by a correction (landmarks); returns the step taken."""


@runtime_checkable
class Looking(Protocol):
    """Looking at a spot the sensor cannot see from where the robot stands."""

    name: str
    version: int
    capable: bool       # a robot that cannot look leaves a spot unseen, not blocked
    along_m: float      # after a cliff stop it looks along the edge this far past each end of what it saw
    continue_m: float   # ... and where the drop goes on there (or the look saw nothing) the hole is taken to go on this far past the seen end
    survey_steps: int   # the explorer's survey: this many turns on the spot of survey_step_deg each, a survey before each (0: it turns none)
    survey_step_deg: float
    overhead_clear_m: float | None   # the head's height: a part whose bottom is this high passes over the robot (the objects' limit); None: no objects
    standoff_m: float | None         # where to stand to reach an object: this far from its outline (the objects' limit); None: no objects

    def bind(self, robot) -> None:
        """The channel the look's commands go over."""

    def look_at(self, target: tuple, pose: tuple, hold: Callable, view: Callable, tick_s: float = 0.1) -> dict:
        """Aim at a floor spot (map metres) from a pose and collect what the sensor then sees, holding the robot still with
        `hold()` each tick; `view()` is the newest frame as a perception. Returns the classified frames, or {"failed": why}
        when the robot could not look."""

    def settled(self) -> bool:
        """Is the view steady (the head has stopped moving)."""

    def restore(self, hold: Callable, view: Callable, tick_s: float = 0.1) -> None:
        """Give the head back its walking command."""


@runtime_checkable
class LocalController(Protocol):
    """What the robot does about what its range sensor sees now, between the path follower and the guards (RFC-0025 section 3.7).
    The guards (cliff stop, pace, reflex, stuck stop) and the speed cap stay outside and above it: they read its command and a
    guard that stops sends zero, which the controller learns only through `applied` of the next tick."""

    name: str
    version: int
    ident: str          # `rules@1` or `learned@<8 of the model's sha256>`: the build identity's ctrl part
    lateral: bool       # its sideways part reaches the walker; False for a controller that sends none

    def bind(self, profile) -> None:
        """The robot's numbers, from its profile."""

    def reset(self) -> None:
        """A goal starts (or the robot was reset): whatever the controller remembers of the last tick is dropped."""

    def command(self, requested, ranges: list, body: dict | None, applied):
        """The command to send (a Twist) for the follower's `requested`. `ranges`: [(frame, age_s), ...], oldest first, the
        range sensor's recent frames and how old each is now; `body`: the robot's latest state; `applied`: the command sent last tick,
        after the guards and the cap."""

    def describe(self) -> dict:
        """What a run records of the controller: its identity and, for a model, its files' checksums and shapes."""


RULES = "rules@1"      # the local controller a profile that names none gets; a run records no controller entry for it


class RunWriter(Protocol):
    """What the navigator asks of a run log (`navcore.runlog.RunLog` is the one for any robot; the duck's, `duck_lab.nav.runlog.RunLog`, is a use of it); a run with none passes None."""

    def new_session(self) -> int: ...

    def signals(self, session: int, t: float, values: dict) -> None: ...

    def frame(self, session: int, t: float, payload: dict) -> None: ...

    def row(self, session: int, row: dict) -> None: ...


class Recovery(Protocol):
    """A robot's recovery at a pose (navcore.recovery has the choices; the numbers are the robot's). The navigator reads the numbers and
    calls the functions at each use, so a module of constants and wrappers satisfies it (duck_lab.nav.recovery)."""

    CREEP_M: float             # how far a creep goes
    CREEP_FLOOR_MM: float      # the range sensor's reading at the end of a creep
    ARC_CLEAR_MM: float        # what the range sensor must show for an arc
    MAX_ATTEMPTS: int          # recoveries in a row before a refusal counts
    START_MARGIN_M: float      # a run that starts with a remembered drop this near leaves it first (the explorer's first leg)

    def hazard(self, pose: tuple, drops: list, obstacles: list) -> tuple | None: ...

    def drop_ahead(self, pose: tuple, drops: list) -> bool: ...

    def choose(self, attempt: int, clear_mm: float | None, drop_in_front: bool, haz: tuple | None, creep_ok: bool = True,
               arc_ok: bool = True) -> str: ...

    def arc_room_ok(self, room_now: float, footprint_m: float) -> bool: ...

    def creep_gains_room(self, room_now: float, room_ahead: float, min_room_m: float) -> bool: ...

    def pose_refusal(self, out: dict) -> bool: ...

    def projected_room(self, pose: tuple, points: list, ahead_m: float) -> tuple: ...

    def turn_away(self, pose: tuple, point: tuple) -> float: ...

    def away_target(self, pose: tuple, drops: list, ok) -> tuple | None: ...


def no_calibration(profile) -> dict:
    """What a kit that gives the calibration event nothing of its own adds: nothing. A kit that records its range sensor's mount names the
    key (the duck's is `tof`; a neutral `sensor` only when a kit gives one, RFC-0038 D21)."""
    return {}


@dataclass(frozen=True)
class RobotKit:
    """What the navigator is given of a robot's own, as a class attribute of the navigator a robot builds (RFC-0038 step 6b): a class
    attribute, not a constructor argument, so a navigator built without `__init__` (a test's) has it. Each callable is called at its use."""

    load_plugins: Callable[[Any], dict]                                   # profile -> {interface: plugin} of the four capabilities
    local_controller: Callable[[Any, dict | None, float], LocalController]    # (profile, a run's override, tick_s) -> the run's controller
    joints: tuple                                                         # the names of a state's per-joint lists, () for a robot with none
    recovery: Recovery
    calibration: Callable[[Any], dict] = no_calibration                   # profile -> the keys the robot adds to the calibration event (the duck's: `tof`)
