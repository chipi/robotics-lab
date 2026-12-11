"""The navigator's loop around the pure functions, for any robot (RFC-0002 §3.8; RFC-0038 step 6b moved it here from duck_lab.nav.run).

It runs in its own process, behind a runner (`lab-go 1.5 0.5 ...`, outpost_runner.go, RFC-0022). Its run is written in format 2 while it runs
(a `RunWriter`, the duck's is RunLog), with every range frame and the IMU (`duck-replay` checks it is complete); its runner copies it
into the official run with the truth put in. ticks.jsonl is kept during the transition, for the importer and older tools.

Loop at 10 Hz: pose = map <- odom (frames.py) on the latest odometry; twist from follow.step; robot.move
with every tick (the deadman wants one every 100 ms); replan on a fresh map.grid every few seconds.
Reflex on each range frame: an obstacle in the robot's corridor within the sensor's reflex_ahead_m while walking -> stop, survey
(the stop puts the obstacle in the map), replan. Every stop ends with an explicit zero move: robotd
keeps the last request after its deadman trips, and mapd then never sees a stop (PHASE0-SPIKE.md §3).

What is a robot's own comes from three places and is read at each use: its profile (the numbers: `configure`), its plugins (what the
profile names, loaded through `kit.load_plugins`) and its `kit` (navcore.interfaces.RobotKit: the joints, the recovery numbers, what
it adds to the calibration event). The class a robot builds sets `kit` and a `profile_source`; the duck's is duck_lab.nav.run.Navigator.
What is left in this module is the navigator's own policy: the tick, the replan and stall periods, the obstacle memory's
spacing, the survey's wait. The comments on the numbers below say why each has the value the duck's profile gives it.
"""

import collections
import json
import math
import sys
import threading
import time
from pathlib import Path

from navcore import anomaly as anom, body, capture, guards, memory, pace as pacing, rest, universal
from navcore.client import LeaseLost, Rpc, StateStream, odom_pose
from navcore.decision import decision
from navcore.follow import FollowState, Twist, step, wrap
from navcore.frames import compose, move_xy
from navcore.goals import STALLED_WHY, NO_PROGRESS_S, PROGRESS_M, Progress, goal_ring, goal_rings, plan_narrowing
from navcore.grid import FREE_COST, LETHAL_COST, CostGrid, EmptyMap, clearance, keep_current, nearest_free, path_length, plan, thin
from navcore.interfaces import RULES, RunWriter
from navcore.mapsource import LiveMap, free_box_of
from navcore.memory import LOW_CELL_M, LOW_FRAMES      # noqa: F401 - the old name's users read them from the navigator's module
from navcore.side_drops import SuspectMemory, continuation, continues, edge_from_glance, in_the_way, look_targets
from navcore.stuck import StuckWatch
from navcore.sweep import sweep_hit
from runfile.navcontract import TICKS_VERSION
from worldmodel.objects import Limits
from worldmodel.relocalise import Relocaliser
from worldmodel.semantic_map import SemanticMap

TICK_S = 0.1
REPLAN_S = 3.0
# 0.5 s is the horizon the swept check was measured at (docs/wip/LEARNING-ARC-FINDINGS.md, "The three contacts came from memory": it flagged
# ch24-s3 2.1 s and ch24-s4 2.5 s before their touches, 15 of 171 passing runs at the 0.1175 m disc); at the walk's 0.2-0.3 m/s it is 0.10-0.15 m of
# travel, about one body reach, and it is not tuned to anything else
SWEEP_HORIZON_S = 0.5
STUCK_MAX_GAP_S = 0.5    # robotd's deadman wants a move inside 0.5 s: a longer gap is a stop, not walking
# A leg ends when the duck has stopped, not when it is told to (operator, 2026-12-03): after the last zero command the walk took
# 0.4 to 0.7 s and 7 to 30 mm to stop by the simulator's truth, and the duck's own odometry stopped within 0.1 s of it (57 stops in
# 20 ab-regress-6 runs, scratch odom_stop.py). Still: odometry moved under the profile's locomotion.rest still_m and still_deg over window_s, at most max_s;
# the numbers are the duck's, read by configure and handed to the locomotion plugin (navcore.rest.Limits).


FOLLOW_SPACING_M = 0.10
PLAN_REPORT_POINTS = 200    # the most points `plan_ahead` returns: a goal's progress is polled and stored, and stays small
# The depth reflex: an obstacle return inside the corridor the duck sweeps (its 8.3 cm radius and 4 cm)
# within REFLEX_AHEAD_M of the trunk stops it; so does any return at all within EMERGENCY_MM of the
# sensor. It used to stop for the nearest return in the central columns within 250 mm, wherever it was:
# phase 1 run 16 stopped eight times for a door frame it was passing with room to spare.
# (profile sensors.tof8x8: reflex_ahead_m 0.30, emergency_mm 150, and reflex_margin_m 0.04 beyond footprint.radius_m 0.083)
# A drop this close ahead (horizontal) stops the duck. 0.60, not 0.45: the duck then has to turn round
# where it stopped, and a turn on the spot drifts (exploration trial 5: 26 cm over 4.3 rad).
# (profile error_budget.cliff_stop_m)
# ... once seen in this many consecutive depth frames (15 Hz): a single frame read against a state a
# few tens of ms apart, mid-turn, put a "drop" on flat corridor floor (run 7, goal 15). A staircase
# does not vanish between frames; 3 frames is 0.2 s, ~6 cm of walking against the 45 cm stop distance.
# (profile sensors.tof8x8.drop_frames 3)
# (profile localisation.fix: jump_m 0.3, a mapd fix that would move the belief more than this is held (frames.Localizer); the 33
# recorded exploring runs hold one such jump (explore-b10a-r1: 0.9 m in one tick, belief error 0.2 -> 0.7 m); record_m 0.1, every
# fix that moves the belief more than this is recorded with its raw pose and paired odometry; loop_credit_s 3.0, a large fix this
# soon after mapd's loop counter stepped (and it is not lost) is its loop closure: held, taken only when the landmarks agree
# with it, localisation.closure, K26)
PARTED_REPORT_M = 0.25   # a "frames_parted" is said again when the frames part this much further
SNAPSHOT_S, SNAPSHOT_MOVED_M = 2.0, 0.05    # the objects re-recorded every 2 s while any moved more than 5 cm
# After a cliff stop the duck looks along the edge, looking.along_m past each end of what it saw (side_drops.look_targets);
# where the drop goes on there, or the look saw nothing, the hole is taken to go on looking.continue_m past the seen end.
# The obstacle layer: what the depth sensor sees this close, every tick, joins the memory, and a new
# point near the remaining path replans at once. mapd maps only at stops, so a face first seen while
# walking (the cabinet's side, passed while turning into the office: run 6's touches) was not on the map.
# (profile sensors.tof8x8.layer_m 0.6; LAYER_SPACING_M is the memory's own grid)
LAYER_SPACING_M = 0.03
# A turn on the spot shifts the duck (phase 0: 8 cm over a full turn; exploration trial 5: 26 cm over
# 4.3 rad, toward the stairs; phase 1 run 12: a contact beside the office cabinet), and the duck does
# not walk backwards (-0.15 and -0.3 m/s: no motion; -0.4: 87 cm with a 51 deg swing). So it turns on
# the spot only with room for that drift: locomotion.pivot.drop_clear_m (0.30) from any remembered drop and pivot_obstacle_m (the
# lethal ring plus obstacle_margin_m: the 12 cm lethal zone and 5 cm) from any obstacle. Otherwise it turns while walking slowly
# (an arc), and only onto clear floor: locomotion.arc.clear_mm by the depth sensor (300: a 0.2 m radius arc, 0.2 m/s at 1 rad/s,
# reaches ~0.2 m ahead, + the 8.3 cm footprint), no lethal cell arc.ahead_m (0.25) ahead and no remembered drop within
# cliff_stop_m in front. No room for either: the leg is refused.
# The floor a turn while walking sweeps, for drops: the arc's reach (arc.reach_m 0.45: arc.ahead_m and the footprint's 0.083 m and
# the following's error, rounded up) from just outside the heading (arc.outer_deg 20) to well round the side it turns to
# (arc.inner_deg 120).
# No room for either: a pivot is still allowed while the clearance stays above pivot.tight_m (0.15; was 0.11 (footprint + 2.5 cm);
# + the creep a pivot leaves (b7 r2, the operator 2026-11-18)), rechecked every tick, once per spot (pivot.tight_spot_m 0.10,
# tight_gap_s 0.5: Navigator._tight_allowed). Below it the duck stands and the leg is refused.
# error_budget.beyond_m: a drop's hole continues behind its edge.
FLOOR_CELL_M = 0.05
# Drop rings by what is known of the drop (docs/wip/SIDE-DROPS.md; the advisor's split, the operator's choice 2026-11-17).
# Each is the turn gate of its kind plus the following's (~3 cm) and the belief's (~2.5 cm) error, so the duck can turn
# on the spot wherever the planner may put it; each gate less the pivot's drift (max 7.9 cm over 87 pivots on 2026-11-17,
# sim/probes/turn_drift.py) keeps the evaluator's 0.15 m and the belief. A cliff stop's rough points: error_budget.drop_lethal_m (0.35)
# and pivot.drop_clear_m (0.30). A drop edge a glance measured: pivot.edge_clear_m 0.26 and edge_lethal_m 0.32 round it. The glance's
# error over the 355 glances of challenges 8-11 (2026-11-19, sim/probes/glance_edge_error.py; KNOWN-ISSUES K27): on the short side
# the worst rim point is -36.5 cm, 54 of 355 over 18 cm; on the past side, a glance's least-past rim point (the one that bounds the
# real edge) is +8.8 cm at worst, 11 of 355 glances with every rim point past the edge, 1 over 3 cm. The worst glance leaves
# 0.26 - 0.088 (the glance) - 0.079 (a pivot's drift) - 0.025 (the belief) = 0.068 m to the real edge, under the evaluator's 0.15 m; the
# older statement (-18/+3 cm, 54 glances) was a measurement not in the repo and is not in the gate's sums (0.26 + 0.03 + 0.025 = 0.315).
# The gate stays 0.26 (the operator, 2026-11-20, on KNOWN-ISSUES K27's measurement: 0.35 with ring 0.41 refused a turn challenge
# 10 seed 2 passed, and moved no closest approach, which came walking past unmeasured floor: K42). The 0.26 and 0.32 also keep a path held at the edge out of the cliff
# check's 0.25 m corridor (0.305 with the errors). 0.22 put such a path inside that corridor: the duck was stopped for the edge it
# had measured, and stood where it was not allowed to turn. A suspected drop (side_drops.SuspectMemory) costs what it becomes when a glance confirms it
# (a smaller ring, 0.25, let the duck walk where the confirmed ring then put it inside, unable to turn: challenge 11 seed
# 1); one within error_budget.confirm_m (0.9) triggers that glance, and a false one that closes the way is looked at, not refused for.
# The suspect rings are the edge's (edge_lethal_m, edge_inflate_m).
# a goal inside a drop's ring is held off at the nearest place out of it this near (error_budget.hold_off_m 0.20); farther, it is
# across the drop (challenges 8 and 9: refused). Under the evaluator's reached_m 0.25 with room for the following.
# hold_detour 1.25: and only on this side of the drop: the way there no longer than this times the straight line, + 0.3 m
# glanced_m 0.4: a suspicion this near one already looked at is not looked at again
# A suspicion this near a measured edge (absorb_m 0.15) is that drop going on, confirmed without a look (challenge 10 seed 1
# looked 7 times walking along one ledge); new suspicions join one by one as the duck walks, so the drop grows along its length.
# looking.floor_z_m -0.116: the floor in the trunk frame (stand height), where the glance aims; settle_frames 5 and yaw_tol_deg
# 3.0: the sensor's yaw held this still over this many frames: the head is there; max_s, collect_s, back_s; walk_command:
# robotd's default head command: how the duck walks when nothing moves the head.
FLOOR_NEAR_M = 0.10      # an explorer's target needs floor seen by the depth sensor this close   # and along it, past what one stop saw (longer would close the gaps beside the stairs)
SURVEY_TIMEOUT_S = 8.0
STATE_KEEP = 40          # robot states held to pair depth frames with: two seconds at 20 Hz (autod holds the last second)
PENDING_KEEP = 4         # frames waiting for the state after their capture time: a frame pushed out by a fifth is not placed (navcore.capture)
VIEW_MAX_AGE_NS = 200_000_000     # the newest placed frame serves as the view up to this much older than the newest frame: three frame periods at 15 Hz
PLACED_KEEP = 8          # frames placed and not yet taken by a tick: about 0.4 s of frames at 20 Hz
RANGE_KEEP = 32          # depth frames held for the local controller: about two seconds at 15 Hz (RFC-0025 section 3.7)
WATCHDOG_S = 0.5         # how often the streams' watchdog looks (the limits are the profile's anomalies.state_stale_s, depth_stale_s)
STREAMS = ("state", "depth")     # the streams a navigator watches by default; `streams` narrows them to the robot's sockets
HEALTH_S = 10.0          # how often a run asks robotd's health (the operator's decision, 2026-11-23: Mission Control's rate)
NO_MAP = "none: the robot's localisation names no map service"      # what a result says in place of a grid or a coverage count the navigator has no map to give




def streams(sockets: dict) -> tuple:
    """The streams the watchdog beats for: the robot's state always, and depth when it is given a depth socket (nothing in the profile
    or the registration declares a robot's streams; its sockets are the navigator's own record of them)."""
    return tuple(s for s in STREAMS if s != "depth" or sockets.get("depth"))


class Navigator:
    kit = None               # what is a robot's own (navcore.interfaces.RobotKit), set by the class a robot builds: its plugin loader, joints, recovery
                             # numbers, the calibration event's extra keys; read at each use
    runlog = None            # a RunLog (ADR-0014) when the run is also written as an Observatory run
    watch = None             # a test's truth check (ADR-0015): called with each row that has truth; a row it returns is recorded
    speed_cap = None         # a goal's guardrails (RFC-0014 §3.4.8): see __init__; class defaults for a navigator built without it
    keepout = ()
    on_decision = None
    on_anomaly = None        # told every anomaly row once it is written (the navigator API serves them live, phase 5 item 3 step 3)
    frames_on = True         # (class defaults: a test builds a navigator without __init__)
    fault_grid = False
    on_move = None
    _parted_at = None
    _walking = False         # the last command asked for a forward walk (the head watch reads it on the state thread)
    _lease_said = False
    anomalies = _head = _beat = None      # the profile's anomalies block, the head watch and the streams' watchdog state (configure)
    _returns = None          # the depth returns of the last few seconds (anomaly.Returns), for room_disagrees (configure)
    _body = None             # the body's anomalies at the profile's joints.limits (body.BodyWatch, configure)
    _stops = None            # what stops a goal on robotd's health, at the profile's joints.limits and health block (body.StopWatch, configure)
    stop_end = None
    on_self_stop = None      # told (name, detail) when the navigator stops the goal on its own health, before the stop: the goal's `broken`
    controller = None        # the local controller (configure; a run may override it: __init__'s local_controller)
    _ranges = None           # (arrival time, depth frame), newest last: the controller's range history (a navigator built without __init__ has none)
    _applied = Twist()       # the command sent last tick, after the guards and the cap
    nav_fixes = frozenset()   # the fixes under test (NAV_FIXES), none by default
    goal_clearance_m = None   # the goal's own lethal ring (go_to's clearance_m), None: the profile's
    recover_refusals = False  # a goal leg refused at its pose (no room to turn, start boxed in) recovers and tries again (go_to)
    map_source = None         # where the planner's grid comes from (navcore.interfaces.MapSource): the localisation's live map, else the free box (configure); a run may set another
    _map_told = False         # the run has been told the map source's `describe` (_go_to)
    _following = None         # (path, follow state) of the leg being walked, for `plan_ahead`; None outside go_to
    mapd = None               # the map service's connection, when the localisation names one (__init__); none for a source that knows its pose and no map

    def __init__(self, sockets: dict, profile_source, log: Path | None = None, runlog: RunWriter | None = None, client: str | None = None,
                 depth_impairment: dict | None = None, local_controller: dict | None = None):
        # `profile_source`: a call that gives the robot's profile, made once the lease is taken and not before (a profile that cannot be
        # read then closes the robot's connection, as it always did); the duck's reads its file in an environment (Navigator below)
        # `depth_impairment`: this run's own setting of the simulated depth sensor's impairments, over the profile's (depth_impair:
        # {"enabled": true, "seed": 7, ...}); refused for any environment but the simulator
        # `local_controller`: this run's own local controller over the profile's ({"name": "learned", "model": path}); refused for any
        # environment but the simulator (RFC-0025 section 3.7)
        # `sockets`: the robot's ("robot", "depth", "map": paths), handed in by whoever starts the navigator, from the host
        # file (RFC-0021: host_links); the navigator knows no machine's paths, and never the simulator's truth: that is its
        # runner's (RFC-0021 step 6), which puts it into the official run.
        # The robot's socket is a setting (RFC-0017 §5 step 3): robotd's own, or a gate's (duck-gate). With a `client` name
        # this navigator speaks to a gate: hello {client}, then it takes the lease before anything else, and a gate that
        # holds the robot for another client refuses it here (LeaseLost), before a run, a thread or a map exists.
        self.client = client
        self.robot_sock = Path(sockets["robot"])
        self.robot = Rpc(self.robot_sock, client=client)
        if client:
            try:
                self.robot.call("gate.acquire")
            except Exception:
                self.robot.close()
                raise
        # Odometry, mapd's poses and mapd's grid all come from robotd's odometry; one scale corrects
        # all three, so the map and the pose stay in the same (true) metres. The map's origin is its
        # first stop, so scaling about it keeps the duck where it is.
        # `profile_path`: the profile version its runner hands it (phase 5 step 1), else the robot's own file
        try:
            self.configure(profile_source(), local_controller, streams(sockets))
            if self.localisation.source and not sockets.get("map"):
                raise ValueError(f"the localisation draws on a map service ({self.localisation.source}) and the navigator was given no `map` socket")
            if not sockets.get("depth"):
                raise ValueError(f"the range sensor ({self.range.ident}) reads a depth socket and the navigator was given none")
            if depth_impairment is not None:
                self.range.set_impairment(self.profile, depth_impairment)
        except Exception:
            self.robot.close()
            raise
        self._t0 = time.monotonic()
        self.runlog = runlog
        self._sid = runlog.new_session() if runlog else None
        self._states = collections.deque(maxlen=STATE_KEEP)     # (t_ns, robot state), newest last: what a frame is paired with
        self._ranges = collections.deque(maxlen=RANGE_KEEP)     # (arrival time, depth frame), newest last: the local controller's history
        self._fv = None          # the newest depth frame, paired and derived (FrameView): the reflex and the drop guard read it, placed or not
        self._init_capture()
        self.sense = {}          # what go_to decides on this tick (room_m, turning), for the signals; empty outside go_to
        self._logging_failed = False

        # the map socket is the localisation's: bound only when the source names a map service (`Localisation.source`, the profile's
        # `localisation.source` for the duck, which is also what its runner reads to hand the navigator one); a source that knows
        # its pose and no map is bound to None and the navigator has no `mapd`
        self.mapd = Rpc(Path(sockets["map"])) if self.localisation.source else None
        self.localisation.bind(self.mapd)
        self.state = StateStream(self.robot_sock, hz=20, on_state=self._on_state, client=client)

        self._log = open(log, "a") if log else None
        self.blocked = []    # what the depth sensor saw as obstacles, in map metres
        self._seen = set()   # the memory's points, on a LAYER_SPACING_M grid (no duplicates)
        self._low = {}       # low-band cells (LOW_CELL_M) -> the frames that saw them, until LOW_FRAMES remember them
        self._drop_streak = 0
        self._drop_frame = None
        self._depth = None       # the newest depth frame's returns in map metres, for the next tick record
        self._block = None       # how far ahead an obstacle sits in the duck's corridor (newest frame)
        # Floor the depth sensor itself has seen, as FLOOR_CELL_M cells: mapd draws a stairwell as free
        # floor (upstream #599), and exploration trial 10 took a target inside one.
        self.floor_seen = set()
        # Drops beside the way (docs/wip/SIDE-DROPS.md): suspected from the forward sensor's below-floor returns, then
        # confirmed (into drops) or cleared by a glance; the places already looked at.
        d = self.range.drops
        self.suspects = SuspectMemory(d.suspect_frames, d.suspect_ratio, d.suspect_clear_m)
        self.glanced = []
        self.step_looked = []    # spots looked at before stepping on them (step_check), not looked at again
        self._map_raw = None     # mapd's last grid (scaled), for the world record
        self.fix_fault = None    # (t_s, dx, dy): from t_s on, mapd's raw pose is shifted by (dx, dy) — a test of the fix gate and the landmarks
        self.fault_grid = False  # ... and its grid too: mapd's frame jumped as a whole, as its pose and grid come from one graph
        self.frames_on = True    # mapd's grid is read in the belief's frame and the memory moves with it (off: the run before, a test)
        self._moves = []         # the frame changes the memory has been moved by, in order (a leg's goal follows them)
        self.on_move = None      # called with each: the explorer's own lists
        self._parted_at = None   # the frames' delta when "frames_parted" was last said, None while they are together
        self._world_key = None
        self.range.on_frame = self._on_frame
        self.range.open(Path(sockets["depth"]))
        self.drops = []      # where the cliff check found no floor, in map metres
        self.edges = []      # drop edges a glance measured (and the hole beyond them), in map metres: a smaller ring
        self.abort = None    # stop now, with this reason (stop_goal); every loop ends at its next tick
        self.stop_end = None  # what the stop ends the goal as: stopped_by_guardrail or cancelled (the contract's ends)
        # a goal's guardrails (RFC-0014 §3.4.8), set by whoever runs the goal: a forward speed cap (m/s), the points of the
        # no-go areas (map metres: obstacles for the planner, so a path never enters), and a listener for every decision
        self.speed_cap = None
        self.keepout = []
        self.on_decision = self.on_anomaly = None
        # objects (RFC-0016): off unless a camera is given (enable_objects); the challenge course runs without
        self.semantic = None
        self.room = None         # the area type the objects suggest (a guess; was "room")
        self.area, self.area_agrees = None, None    # the operator's area the pose is in, and whether the guess agrees
        self._sem_lock = threading.Lock()
        self._closure_window = []   # the residuals the held loop closure's frame would give (Navigator._probe_closure)
        self._closing = threading.Event()
        self._start_watchdog()
        # the sensor's mounting as this run used it, so a replay applies the same (duck-replay reads it); and the whole profile it
        # ran on (phase 5 step 1): the merged numbers, the file's checksum (its identity) and where it came from, so a run explains
        # itself with no store and a replay uses what the run used, not today's file
        self.record(event="calibration", ticks_version=TICKS_VERSION, **self.cal_fields, odom_scale=self.scale, odom_by_speed=self.localisation.by_speed,
                    pivot_vx_mps=self.locomotion.pivot_vx, depth_impairment=self.range.impairment.record(),
                    **({"local_controller": self.controller.describe()} if self.controller.ident != RULES else {}),
                    profile={"id": self.profile.id, "variant": self.profile.variant, "plugins": dict(self.profile.plugins.data),
                             **{k: v for k, v in (getattr(self.profile, "meta", None) or {}).items() if k in ("checksum", "version", "source")},
                             "data": self.profile.data})
        if self._body:
            self.record(event="body_watch", **self._body.checked())     # the body's limits in force, and what is not checked
        self._start_health()           # after the calibration event: a run's first event says what it ran on

    def configure(self, profile, local_controller: dict | None = None, streams: tuple = STREAMS) -> None:
        """The robot's numbers, from its profile (RFC-0020): everything the navigator decides with that is the robot's and not its
        own policy. Derived values are computed the way the constants were, so they are the same to the last bit."""
        universal.check(profile)         # the keys every robot carries (RFC-0038 D14): a profile without one is refused here, naming it
        self.profile = profile
        loco, fp = profile.locomotion, profile.footprint
        self.loco, self.fp = loco, fp
        self.pace_cfg = loco.pace
        self.cal_fields = self.kit.calibration(profile)      # what the robot's kit adds to the calibration event: the duck's `tof`, none for a kit with none
        self.plugins = self.kit.load_plugins(profile)
        self.locomotion = lw = self.plugins["locomotion"]
        self.range = rs = self.plugins["range_sensing"]
        self.localisation = mp = self.plugins["localisation"]
        self.looking = self.plugins["looking"]
        if self.map_source is None:
            # the planner plans on its map source only; the localisation places the robot. No prior map or site exists in the core yet
            # (RFC-0040 S1), so a localisation that draws a map is planned on (LiveMap) and one that does not gets the free box
            self.map_source = LiveMap(mp) if mp.live_map else free_box_of(profile, mp.pose)
        self.controller = self.kit.local_controller(profile, local_controller, TICK_S)      # the run's model, when the profile names one
        lw.bind(getattr(self, "robot", None))
        self.looking.bind(getattr(self, "robot", None))
        self.loc = mp.belief          # the belief the localisation plugin owns: the frames logic below is shared
        self.scale = mp.scale
        self.reflex_ahead_m, self.reflex_half_w_m, self.emergency_mm = rs.reflex_ahead_m, rs.reflex_half_w_m, rs.emergency_mm
        # what the navigator itself decides with, and records, of the locomotion plugin's gates
        self.pivot_drop_m, self.pivot_edge_m, self.pivot_obstacle_m = lw.pivot_drop_m, lw.pivot_edge_m, lw.pivot_obstacle_m
        self.tight_pivot_m, self.arc_clear_mm = lw.tight_pivot_m, lw.arc.clear_mm
        # ... and of the range sensor's: what it takes to act on a drop it sees (inert for a sensor that cannot see one, NO_DROPS)
        d = rs.drops
        self.corridor_m, self.cliff_stop_m = d.corridor_m, d.cliff_stop_m
        self.drop_lethal_m, self.drop_inflate_m = d.lethal_m, d.inflate_m
        self.edge_lethal_m, self.edge_inflate_m = d.edge_lethal_m, d.edge_inflate_m
        self.confirm_m, self.hold_off_m, self.hold_detour = d.confirm_m, d.hold_off_m, d.hold_detour
        self.glanced_m, self.absorb_m, self.beyond_m = d.glanced_m, d.absorb_m, d.beyond_m
        self.drop_frames, self.layer_m = d.frames, rs.layer_m
        self.look_along_m, self.continue_m = self.looking.along_m, self.looking.continue_m
        # radians() of the profile's degrees is the constant the rest used to be, to the last bit
        r = loco.rest
        self.rest_limits = rest.Limits(r.window_s, r.still_m, math.radians(r.still_deg), r.max_s)
        # the objects' limits, each from the plugin that owns it; a robot whose plugins give no such number has no objects (enable_objects refuses)
        parts = (lw.step_over_m, self.looking.overhead_clear_m, self.looking.standoff_m, mp.assoc_m, mp.unique_m)
        self.limits = Limits(*parts) if None not in parts else None
        # the robot-tagged anomalies' numbers (RFC-0019 step 1); a profile without the block raises none that need them
        an = profile.get("anomalies")
        self.anomalies = profile.anomalies if an else None
        if an:
            self._head = anom.HeadWatch(an["head_walk_pose"], an["head_off_walk_rad"], an["head_off_walk_s"])
            self._returns = anom.Returns(an["room_disagrees_window_s"])
            now = time.monotonic()
            self._beat = {s: anom.Staleness(an[f"{s}_stale_s"], now) for s in streams}
        limits = profile.get("joints.limits")
        self._body = body.BodyWatch(limits, self.kit.joints) if limits else None
        stops = profile.get("health")
        self._stops = body.StopWatch(limits, stops) if limits and stops else None

    def _scaled(self, pose: tuple) -> tuple:
        return pose[0] * self.scale, pose[1] * self.scale, pose[2]

    def move(self, tw: Twist, requested: Twist | None = None, local: Twist | None = None, **extra) -> None:
        """Send a command and log it with the pose: every command, so surveys, survey turns and the
        waits after a stop are in the log too (explore12 had events there but no poses)."""
        # `requested` and `local` are the follower's command and the local controller's, when that is not rules@1 (RFC-0025 section 3.7)
        self.sync_memory()
        vx =tw.vx if self.speed_cap is None else max(-self.speed_cap, min(self.speed_cap, tw.vx))
        self._walking = tw.vx > 0.05
        lateral = bool(self.controller.lateral)
        vy = tw.vy if lateral else 0.0       # sideways reaches the walker only from a local controller with `lateral` on
        self.localisation.commanded(vx, tw.vyaw, vy)
        try:
            self.locomotion.command(vx, tw.vyaw, vy)
        except LeaseLost as exc:
            self.lease_ended(exc)
            raise
        self._applied = Twist(vx, tw.vyaw, vy)
        pose = self.localisation.pose()
        if pose is None:
            return
        # `vx`/`vyaw` stay the caller's command; `requested` and `applied` are what the robot was asked and what it was sent (the cap)
        asked = requested or tw
        side = (lambda v: {"vy": round(v, 4)}) if lateral else (lambda v: {})       # the tick has a "vy" only when the run is lateral
        self.record(pose=[round(v, 4) for v in pose], vx=tw.vx, vyaw=round(tw.vyaw, 3), tilt=self._tilt(),
                    requested={"vx": round(asked.vx, 4), "vyaw": round(asked.vyaw, 3), **side(asked.vy)},
                    applied={"vx": round(vx, 4), "vyaw": round(tw.vyaw, 3), **side(vy)},
                    **({"local": {"vx": round(local.vx, 4), "vyaw": round(local.vyaw, 3), **side(local.vy)}} if local is not None else {}),
                    **extra, **({"depth": self._depth} if self._depth else {}))
        self._depth = None

    def fix(self) -> bool:
        """A fix from the localisation source, applied to the belief; then the memory follows the belief's frame."""
        if not self.localisation.fix(self.record, self.frames_on, self.fix_fault, self._t0):
            return False
        self.sync_memory()
        self._watch_frames()
        self._watch_fix()
        return True

    def sync_memory(self) -> None:
        """The belief's frame moved (a fix taken after a jump, a landmarks' nudge): everything the navigator placed with the
        belief moves with it (move_memory). Called from the navigator's own thread, before it uses the memory."""
        if not self.frames_on:
            return
        d = self.loc.memory_delta()
        if d is not None:
            self.move_memory(d)

    def move_memory(self, d: tuple) -> None:
        """Re-place the navigator's memory by the frame change d (x, y, yaw; new <- old): the obstacle points, the low-band
        cells, the drops and the measured edges, what was glanced at, the floor the sensor saw, the suspected drops, the
        objects, the tight-pivot spots, and the explorer's frontier lists (on_move). A rigid move of all of it: the memory
        has no age (a loop closure's true correction is smaller for what was placed long ago)."""
        def mv(p):
            return move_xy(d, p)
        self.blocked = [mv(p) for p in self.blocked]
        self._seen = {(round(q[0] / LAYER_SPACING_M), round(q[1] / LAYER_SPACING_M)) for q in self.blocked}
        self._low = memory.moved_low(self._low, mv)
        self.drops = [mv(p) for p in self.drops]
        self.edges = [mv(p) for p in self.edges]
        self.glanced = [mv(p) for p in self.glanced]
        self.step_looked = [mv(p) for p in self.step_looked]
        for spot in self.locomotion.tight_spots:
            spot[0] = mv(spot[0])
        self.floor_seen = {(round(q[0] / FLOOR_CELL_M), round(q[1] / FLOOR_CELL_M))
                           for q in (mv((cx * FLOOR_CELL_M, cy * FLOOR_CELL_M)) for cx, cy in list(self.floor_seen))}
        self.suspects.move(d)
        if self._returns is not None:
            self._returns.move(mv)
        if self.semantic is not None:
            with self._sem_lock:
                self.semantic.move(d)
        self._moves.append(d)
        if self.on_move is not None:
            self.on_move(d)
        self.record(event="memory_moved", delta=[round(d[0], 4), round(d[1], 4), round(d[2], 4)], blocked=len(self.blocked),
                    drops=len(self.drops) + len(self.edges), floor_cells=len(self.floor_seen),
                    objects=len(self.semantic.objects) if self.semantic is not None else 0, pose=self.localisation.pose(),
                    decision=decision("memory_moved", f"the belief's frame moved {math.hypot(d[0], d[1]):.2f} m, "
                                      f"{math.degrees(d[2]):.1f} deg: the memory moved with it", moves=len(self._moves)))

    def _watch_frames(self) -> None:
        """The belief's frame against mapd's (RFC-0019's frames_parted): said when they part (a held jump, a landmarks'
        offset), again when they part further, and when they are together again."""
        d = self.localisation.frame_delta()
        if d is None:
            return
        shown = [round(d[0], 4), round(d[1], 4), round(d[2], 4)]
        if self.loc.parted():
            last = self._parted_at
            if last is None or math.dist(last[:2], d[:2]) > PARTED_REPORT_M:
                self._parted_at = d
                self.record(event="frames_parted", delta=shown, mapd=self.localisation.seen,
                            fix=(self.loc.last_fix or {}).get("status"), offset=[round(v, 3) for v in self.loc.offset],
                            decision=decision("frames_parted", f"the belief's frame is {math.hypot(d[0], d[1]):.2f} m, "
                                              f"{math.degrees(d[2]):.1f} deg from mapd's", delta=shown))
                held = (self.loc.last_fix or {}).get("status") == "held"
                fx = self.loc.fix       # the belief's own gate numbers (the source's fix block)
                margin, unit = anom.over(math.hypot(d[0], d[1]), fx.parted_m, abs(d[2]), fx.parted_rad)
                self.anomaly("frames_parted", f"the belief's frame is {math.hypot(d[0], d[1]):.2f} m, {math.degrees(d[2]):.1f} deg from "
                             f"mapd's" + ("; a held fix" if held else ""), "major" if held else None, margin=margin,
                             values={"delta": shown, "offset": [round(v, 3) for v in self.loc.offset], "fix": (self.loc.last_fix or {}).get("status"),
                                     "parted_m": fx.parted_m, "parted_rad": fx.parted_rad, "margin_unit": unit})
        elif self._parted_at is not None:
            self._parted_at = None
            self.record(event="frames_joined", delta=shown,
                        decision=decision("frames_joined", "the belief's frame and mapd's are together again", delta=shown))

    # ---- anomalies (RFC-0019 §3.1: what the navigator itself notices; nav/anomaly.py has the record and the stateful rules) -------

    def anomaly(self, kind: str, summary: str, severity: str | None = None, **fields) -> None:
        """One robot-tagged anomaly, as an event of the run (source "robot"), with the belief's place when there is one: the
        simulator's truth is added by `record`, as to every row. It writes a row and changes nothing else (no decision, no state);
        a failure to write it is said on stderr and never stops the navigation."""
        try:
            loc = getattr(self, "localisation", None)
            self.record(**anom.record(kind, summary, severity, belief=loc.pose() if loc else None, **fields))
        except Exception as e:  # noqa: BLE001 - an observer must not stop the navigation
            print(f"anomaly {kind} not recorded: {type(e).__name__}: {e}", file=sys.stderr)

    def _once_here(self, kind: str, pose: tuple) -> bool:
        """False for an anomaly already said for this place (anomaly.PlaceGate): a refusal repeats for every target tried at one pose."""
        gates = self.__dict__.setdefault("_gates", {})
        if kind not in gates:
            an = self.anomalies
            gates[kind] = anom.PlaceGate(an.same_place_moved_m, an.same_place_gap_s) if an else anom.PlaceGate()
        return gates[kind].allow(time.monotonic(), pose)

    def _probe_closure(self, found: list, pose: tuple, now: float) -> bool:
        """A held loop closure (K26) is taken when the landmarks agree with it: the sightings are placed as the closure's frame
        would place the duck (Localizer.closure_frame), and once min_n of them, within spread_m of each other, put the anchored
        landmarks within closure.agree_m of their anchors, the belief takes the closure's frame. "closure_check" says each verdict.
        Nothing agreeing (no landmark seen, or none where the closure puts it) leaves it held: the duck goes on in the belief's
        frame, with mapd's grid moved by the delta as for any held jump. True when the closure was taken this look."""
        h = self.loc.closure_frame() if self.frames_on else None
        if h is None:
            self._closure_window = []
            return False
        agree_m = self.localisation.closure_agree_m
        window = self.reloc.probe(found, compose(h, pose), now, self._closure_window)
        v = self.reloc.agreement(window, agree_m)
        self._closure_window = window if v is None else (window[-1:] if v["status"] == "refused" else [])
        if v is None:
            return False
        taken = v["status"] == "agrees" and self.loc.accept_closure() is not None
        self.record(event="closure_check", **v, taken=taken, frame=[round(x, 4) for x in h], pose=[round(x, 4) for x in pose],
                    decision=decision("closure_check", f"the landmarks {v['status']} with the held loop closure: median {v['median']} m "
                                      f"off their anchors under it (within {agree_m} m to agree)" + ("; taken" if taken else "; held"),
                                      n=v["n"], median=v["median"], spread_m=v["spread_m"], agree_m=agree_m))
        return taken

    def _watch_fix(self) -> None:
        """fix_jump_held: every fix the gate held, none throttled (the `fix` event is: only the first few and every twentieth)."""
        f = self.loc.last_fix
        if not f or f["status"] != "held":
            return
        fx = self.loc.fix
        turn = abs(wrap(f["after"][2] - f["before"][2])) if f.get("before") else 0.0
        margin, unit = anom.over(f["moved_m"], fx.jump_m, turn, fx.jump_rad)
        seen = self.localisation.seen or {}
        what = f"mapd's {f['closure']} would move" if f.get("closure") else "mapd's fix would move"
        self.anomaly("fix_jump_held", f"{what} the belief {f['moved_m']:.2f} m and turn it {math.degrees(turn):.0f} deg; held",
                     margin=margin, mapd=f["raw"][:2],
                     values={"jump_m": f["moved_m"], "turn_deg": round(math.degrees(turn), 1), "limit_m": fx.jump_m, "limit_rad": fx.jump_rad,
                             "held_in_a_row": len(self.loc._held), "held_total": self.loc.rejected, "mapd_lost": seen.get("lost"),
                             "relocalizations": seen.get("relocalizations"), "margin_unit": unit, "closure": f.get("closure")},
                     evidence={"fix_t_ns": f["t_ns"], "odom_t_ns": f["odom_t_ns"], "raw": f["raw"], "before": f.get("before"), "after": f["after"]})

    def _check_room(self, room: float, nearest_drop: float) -> None:
        """room_disagrees: at a refusal for no room to turn, the sensor looked at the map's nearest obstacle (anomaly.room_verdict) and
        returned floor at or beyond it, with no obstacle return near it. Said for "disagrees" only: "agrees", "unclear" and "unseen"
        (the sensor did not look that way) say nothing. A note beside the refusal (profile anomalies.measured says how often it is
        the map that is wrong); it changes no decision."""
        an, returns = self.anomalies, self._returns
        if an is None or returns is None:
            return
        pose = self.localisation.pose()
        v = anom.room_verdict(pose, self._map_raw, self.blocked, returns, time.monotonic() - self._t0,
                              look_deg=an.room_disagrees_look_deg, near_m=an.room_disagrees_near_m, see_m=an.room_disagrees_see_m,
                              agree_m=an.room_disagrees_agree_m, floor_slack_m=an.room_disagrees_floor_slack_m)
        if v is None or v["verdict"] != "disagrees" or not self._once_here("room_disagrees", pose):
            return
        bearing = math.degrees(v["bearing_rad"])
        self.anomaly("room_disagrees",
                     f"the map has {room:.2f} m of room to turn, its nearest obstacle {v['map_m']:.2f} m away at {bearing:.0f} deg; the depth "
                     f"sensor returned floor {v['floor_beyond_m']:.2f} m that way and no obstacle near it",
                     margin=v["floor_beyond_m"] - (v["map_m"] - an.room_disagrees_floor_slack_m),
                     values={"room_m": round(room, 3), "bearing_deg": round(bearing, 1), "map_m": round(v["map_m"], 3),
                             "floor_beyond_m": round(v["floor_beyond_m"], 3),
                             "obstacle_m": None if v["obstacle_m"] is None else round(v["obstacle_m"], 3), "returns": v["returns"],
                             "nearest_drop_m": round(nearest_drop, 3), "margin_unit": "m"})

    def _check_unexplained(self, grid: CostGrid, pose: tuple, goal: tuple, why: str, start_cost: float, goal_cost: float) -> None:
        """refused_unexplained: the planner found no way, the start is not boxed in, the goal is not lethal, and nothing the robot's
        own map holds (walls, remembered obstacles, drops, edges, suspected drops) lies within `unexplained_clear_m` of the pose."""
        if self.anomalies is None or start_cost >= LETHAL_COST or goal_cost >= LETHAL_COST:
            return
        limit = self.anomalies.unexplained_clear_m
        if clearance(grid, pose[:2], limit) < limit or not self._once_here("refused_unexplained", pose):
            return
        self.anomaly("refused_unexplained", f"{why}, with nothing in the map within {limit} m of the pose and the goal not lethal",
                     values={"why": why, "start_cost": start_cost, "goal_cost": goal_cost, "clear_m": limit, "goal": [round(v, 3) for v in goal]})

    def _check_body(self, s: dict) -> None:
        """The body's anomalies from one state (body.BodyWatch): a joint's current or tracking error held past its limit, the loop."""
        try:
            found = self._body.state(time.monotonic(), s)
        except Exception as e:  # noqa: BLE001 - an observer must not stop the state stream
            self._body = None
            print(f"body watch stopped: {type(e).__name__}: {e}", file=sys.stderr)
            return
        for a in found:
            self.anomaly(**a)

    def _check_head(self, s: dict) -> None:
        """head_off_walk, on the state stream: the head joints against the walking pose while the last command was a walk."""
        joints = s.get("joints") or []
        if self._head is None or len(joints) != len(self.kit.joints):
            return
        try:
            ev = self._head.update(time.monotonic() - self._t0, self._walking, dict(zip(self.kit.joints, joints)))
        except Exception as e:  # noqa: BLE001 - an observer must not stop the state stream
            self._head = None
            print(f"head watch stopped: {type(e).__name__}: {e}", file=sys.stderr)
            return
        if ev:
            self.anomaly("head_off_walk", f"{ev['joint']} is {math.degrees(ev['deviation_rad']):.0f} deg from its walking pose after "
                         f"{ev['walking_s']:.1f} s of walking", margin=ev["deviation_rad"] - self.anomalies.head_off_walk_rad,
                         values={**ev, "limit_rad": self.anomalies.head_off_walk_rad, "margin_unit": "rad"}, duration_s=ev["walking_s"])

    def _start_watchdog(self) -> None:
        if not self._beat:
            return
        for beat in self._beat.values():
            beat.last = time.monotonic()         # the clock starts when the streams are open, not when the profile was read
        self._watchdog_thread = threading.Thread(target=self._watchdog, daemon=True)
        self._watchdog_thread.start()

    def _watchdog(self) -> None:
        """thread_failed: the state and depth streams run in threads that end silently (an exception in a callback leaves a line on
        stderr and nothing in the run), so each is said when it has been quiet past its limit (the profile's anomalies.state_stale_s,
        depth_stale_s) and has not spoken since."""
        while not self._closing.wait(WATCHDOG_S):
            now = time.monotonic()
            for name, stream in (("state", self.state), ("depth", self.range)):
                if name not in self._beat:
                    continue
                age = self._beat[name].check(now)
                if age is None:
                    continue
                limit = self._beat[name].limit_s
                thread = getattr(stream, "_thread", None)
                self.anomaly("thread_failed", f"the {name} stream has been silent for {age:.1f} s", margin=age - limit,
                             values={"stream": name, "silent_s": round(age, 2), "limit_s": limit,
                                     "thread_alive": None if thread is None else thread.is_alive(), "margin_unit": "s"})
                self.health_stop("stale_stream", f"the {name} stream has been silent for {age:.1f} s, past {limit:g} s")

    def _start_health(self) -> None:
        """A run asks robotd's health every HEALTH_S on a connection of its own (the control loop's is not shared across threads),
        kept as signals; robotd's verdict (healthy, degraded, reason) as a `robot_health` event when it changes, the first answer
        included. Only while a run is written, and only for a robot with a body to watch (joint limits in its profile, `_body`): the answer
        is robotd's (healthy, degraded, the joints' temperatures), and a robot with none has no such answer and declares no health signals.
        The LEGO connector passes `robot.health` on to nxt-web, which answers its own shape (`{ok, battery_mv, link}`): read as robotd's it
        would record the robot unhealthy, and its signals are undeclared in that robot's run (RFC-0038 step 10)."""
        if self._body is None or not (self.runlog or self._stops) or HEALTH_S <= 0:
            return
        self._health_thread = threading.Thread(target=self._health, daemon=True)
        self._health_thread.start()

    def _health(self) -> None:
        last, said = None, False
        rpc = None
        while True:
            try:
                rpc = rpc or Rpc(self.robot_sock, client=f"{self.client}-health" if self.client else None)
                h = rpc.call("robot.health")
                if self.runlog:
                    self.runlog.signals(self._sid, time.monotonic() - self._t0, body.health_values(h))
                verdict = body.health_verdict(h)
                if verdict != last:
                    self.record(event="robot_health", **verdict)
                    last = verdict
                if self._body:
                    for a in self._body.health(time.monotonic(), h):
                        self.anomaly(**a)
                self._stop_on_health(h)
            except Exception as e:  # noqa: BLE001 - the health is information: a failed ask is said once, the run goes on
                if rpc is not None:
                    rpc.close()
                rpc, last = None, None         # the next answer is said again: the run shows the robot's health came back
                if not said:
                    said = True
                    self.record(event="robot_health", healthy=None, degraded=None, reason=f"not asked: {type(e).__name__}: {e}")
            if self._closing.wait(HEALTH_S):
                break
        if rpc is not None:
            rpc.close()

    def _stop_on_health(self, h: dict) -> None:
        """The goal stops when robotd's health answer holds a cause (body.StopWatch): a servo at hot_c, a low battery, a verdict
        not healthy. The health thread's; the stale streams are the watchdog's."""
        found = self._stops.health(time.monotonic(), h) if self._stops else None
        if found:
            self.health_stop(*found)

    def health_stop(self, name: str, detail: str) -> None:
        """The navigator stops the goal on the robot's own health, as a guardrail does (RFC-0014 §3.4.8): `on_self_stop` is told
        first, so the goal's `broken` is set before its loop ends; the run keeps a `guardrail` event naming the cause (the cause's
        own anomaly, motor_hot, robot_unhealthy or thread_failed, is raised where it is seen); the goal ends stopped_by_guardrail.
        Said once: a goal already stopped by a guardrail keeps its cause."""
        if self.stop_end == "stopped_by_guardrail":
            return
        if self.on_self_stop is not None:
            try:
                self.on_self_stop(name, detail)
            except Exception as e:  # noqa: BLE001 - a listener must not keep the robot walking
                print(f"health stop {name} not told: {type(e).__name__}: {e}", file=sys.stderr)
        self.record(event="guardrail", name=name, decision=decision("guardrail", f"guardrail broken: {detail}", guardrail=name))
        self.stop_goal("stopped_by_guardrail", f"guardrail {name}: {detail}")

    def stop_goal(self, end: str, reason: str) -> None:
        """Stop the goal now, as `end` (stopped_by_guardrail or cancelled) with `reason`: every loop ends at its next tick,
        its stop event named by `end`. A guardrail's stop is kept over a cancel asked before it; a cancel never replaces one."""
        if end not in ("stopped_by_guardrail", "cancelled"):
            raise ValueError(f"a goal is stopped as stopped_by_guardrail or cancelled, not {end!r}")
        if self.abort is None or (end == "stopped_by_guardrail" and self.stop_end != end):
            self.abort, self.stop_end = reason, end

    def clear_stop(self) -> None:
        self.abort = self.stop_end = None

    def lease_ended(self, exc: LeaseLost) -> None:
        """stop_latched or lease_lost, once: the gate refused a command because this client has no lease. `stopped_by <who>` is a STOP
        from someone; an expired lease, a takeover or any other end is the lease lost mid-goal."""
        if self._lease_said:
            return
        self._lease_said = True
        reason = exc.reason or exc.code
        stopped = (exc.reason or "").startswith("stopped_by")
        self.anomaly("stop_latched" if stopped else "lease_lost",
                     f"the gate stopped the robot: {reason.replace('_', ' ')}" if stopped else f"the lease ended: {reason.replace('_', ' ')}",
                     values={"code": exc.code, "reason": exc.reason, "holder": exc.holder})

    def hazards(self) -> list:
        """The remembered drops: a cliff stop's points, measured edges, suspected cells."""
        return self.drops + self.edges + self.suspects.points()

    def costs_here(self, pose: tuple) -> CostGrid:
        """The cost map as the leg's plan sees it round pose: mapd's grid (the belief's frame), the memory's obstacle points
        and the objects', the remembered drops and edges."""
        seen = self.blocked + self.semantic_points()
        costs = self.grid().covering([pose[:2]] + seen + self.drops + self.edges).with_points(seen)
        return costs.with_blocked(self.drops, self.drop_lethal_m, self.drop_inflate_m).with_blocked(self.edges, self.edge_lethal_m, self.edge_inflate_m)

    def recover(self, attempt: int) -> dict:
        """One recovery at the pose (nav/recovery.py): a creep forward, or an arc away from the nearest hazard, as
        recovery.choose says for this attempt from what the depth sensor shows now; then a survey, so mapd maps the new stop.
        A creep only where the room ahead is a turn's room and more than the room here (recovery.creep_gains_room), from the
        same cost map the refusal came from. The event says what was done and how far it moved the duck."""
        pose = self.localisation.pose()
        haz = self.kit.recovery.hazard(pose, self.hazards(), self.blocked)
        front = self.kit.recovery.drop_ahead(pose, self.hazards())
        try:
            costs = self.costs_here(pose)
            ahead = (pose[0] + self.kit.recovery.CREEP_M * math.cos(pose[2]), pose[1] + self.kit.recovery.CREEP_M * math.sin(pose[2]))
            room_now, room_ahead = clearance(costs, pose[:2], 0.5), clearance(costs, ahead, 0.5)
        except EmptyMap:
            room_now, room_ahead = self.kit.recovery.projected_room(pose, self.blocked, self.kit.recovery.CREEP_M)
        nearest_mm = self.range.nearest_mm()
        kind = self.kit.recovery.choose(attempt, nearest_mm, front, haz, self.kit.recovery.creep_gains_room(room_now, room_ahead, self.pivot_obstacle_m),
                               self.kit.recovery.arc_room_ok(room_now, self.fp.radius_m))
        why = None
        if kind == "creep":
            why = self._walk(0.0, self.kit.recovery.CREEP_M, self.loco.slowest_mps, 0.0)
        elif kind == "arc":
            why = self._walk(0.7, 0.0, self.loco.slowest_mps, self.kit.recovery.turn_away(pose, haz[0]) * self.loco.yaw_max_rad_s)
        collecting = self.survey()
        after = self.localisation.pose()
        moved = math.dist(pose[:2], after[:2])
        turned = abs(wrap(after[2] - pose[2]))
        self.record(event="recovery", attempt=attempt, action=kind, stopped=why, pose=pose, after=after, moved_m=round(moved, 3),
                    turned_deg=round(math.degrees(turned), 1), nearest_mm=nearest_mm, drop_ahead=front,
                    room_m=round(room_now, 3), room_ahead_m=round(room_ahead, 3),
                    hazard=[[round(v, 3) for v in haz[0]], haz[1]] if haz else None, surveyed=collecting,
                    decision=decision("recovery", f"a refusal at this pose: {kind}" + (f" ({haz[1]} at {math.dist(pose[:2], haz[0]):.2f} m)"
                                                                                       if kind == "arc" else "") + ", then a survey",
                                      attempt=attempt, action=kind, moved_m=round(moved, 3), nearest_mm=nearest_mm,
                                      room_m=round(room_now, 3), room_ahead_m=round(room_ahead, 3)))
        return {"action": kind, "moved_m": moved, "turned_rad": turned}

    def _walk(self, turned_rad: float, dist_m: float, vx: float, vyaw: float, timeout_s: float = 3.0) -> str | None:
        """Walk at (vx, vyaw) until it has gone dist_m (a creep) or turned turned_rad (an arc), or something stops it: the depth
        sensor shows too little ahead (a creep: the footprint and the margin, recovery.CREEP_FLOOR_MM, and what is left to go; an
        arc: recovery.ARC_CLEAR_MM), the same for an obstacle in the corridor, a drop in the frame within the cliff-stop
        distance, the remembered obstacles nearer than at the start (by 1 cm), the abort, the time. Returns why it stopped early,
        None when it got where it was asked. Ends with a stop."""
        start = self.localisation.pose()
        room0 = min((math.dist(start[:2], b[:2]) for b in self.blocked), default=math.inf)
        t0 = time.monotonic()
        why = "time"
        while time.monotonic() - t0 < timeout_s:
            if self.abort:
                why = "abort"
                break
            pose = self.localisation.pose()
            gone = math.dist(start[:2], pose[:2])
            if (dist_m and gone >= dist_m) or (turned_rad and abs(wrap(pose[2] - start[2])) >= turned_rad):
                why = None
                break
            need_mm = self.kit.recovery.CREEP_FLOOR_MM + max(0.0, dist_m - gone) * 1000 if dist_m else self.kit.recovery.ARC_CLEAR_MM
            near, fv = self.range.nearest_mm(), self._fv
            if near is None or near < need_mm:
                why = "no room ahead"
                break
            if fv is not None and fv.ok:
                if fv.block is not None and fv.block < need_mm / 1000.0:
                    why = "obstacle"
                    break
                if guards.drop_within(fv.drops, self.cliff_stop_m):
                    why = "drop"
                    break
            if min((math.dist(pose[:2], b[:2]) for b in self.blocked), default=math.inf) < room0 - 0.01:
                why = "closer to something"
                break
            self.move(Twist(vx, vyaw))
            time.sleep(TICK_S)
        self.move(Twist())
        return why

    def come_to_rest(self) -> dict:
        """The end of a leg: the locomotion plugin comes to rest (the duck's: explicit zeros every tick until its own odometry says it is
        still, locomotion.rest, at most its max_s; a robot that stops differently says so there). The `rest` event says how long it held, whether it
        got still and how far the raw odometry moved meanwhile; a robot with no odometry to read is not held and records nothing."""
        out = self.locomotion.come_to_rest(lambda: self.move(Twist()), lambda: getattr(getattr(self, "state", None), "latest", None),
                                           time, TICK_S, self.rest_limits)
        if "held_s" in out:
            self.record(event="rest", **out)
        return out

    def survey(self) -> bool:
        """Stand still with explicit zeros until the source is mapping this stop, then a little longer (a source that maps only at
        stops: mapd); then a fix. A source that maps on the move has nothing to wait for."""
        collecting = True
        if self.localisation.needs_stationary():
            collecting = self.localisation.settle(lambda: self.move(Twist()), SURVEY_TIMEOUT_S, TICK_S)
        self.fix()
        return collecting

    def glance_at(self, target: tuple, pose: tuple) -> dict:
        """Stand and look at the floor at target (map metres) with the head, to confirm or clear a suspected drop there
        (docs/wip/SIDE-DROPS.md). The looking plugin aims the head and returns the frames it saw once the sensor's own yaw held
        still. What the navigator makes of them: floor joins floor_seen and clears the suspicions it covers; a floor boundary with
        below-floor returns beyond it (side_drops.edge_from_glance) is a drop, remembered with its edge extended. The head
        then gets back the command it had (robot.head keeps a command until told otherwise). A robot that cannot look leaves the
        spot unseen: not blocked."""
        if not self.looking.capable:
            self.record(event="glance", decision=decision("glance", "this robot cannot look: the spot stays unseen",
                                                          target=list(target)))
            return {"status": "unseen"}
        hold = self._hold
        view = self._newest_view
        self.glanced.append(tuple(target))
        look = self.looking.look_at(target, pose, hold, view, TICK_S)
        if "failed" in look:
            self.record(event="glance", decision=decision("glance", f"robot.look failed: {look['failed']}", target=list(target)))
            return {"status": "failed"}
        t0, frames, bearing, rel, dist = look["t0"], look["frames"], look["bearing"], look["rel"], look["dist"]
        rim, below, floor = edge_from_glance(frames, tuple(pose[:2]), bearing)
        for x, y in floor:
            self.floor_seen.add((round(x / FLOOR_CELL_M), round(y / FLOOR_CELL_M)))
        cleared = self.suspects.clear(floor)
        if rim:
            cells = {(round(x / FLOOR_CELL_M), round(y / FLOOR_CELL_M)) for x, y in rim + below}
            self.edges.extend((cx * FLOOR_CELL_M, cy * FLOOR_CELL_M) for cx, cy in sorted(cells))
            # what the look saw, not extended past it: a line fitted through a rim ran diagonally where the rim held the
            # pit's far wall (challenge 10 seed 1) or went round a corner (challenge 11 seed 2), and its extension put the
            # goal or the passage inside the ring. Rims are too noisy to tell a corner from a line (rms 3-4 cm round a
            # corner, 8-10 cm along a straight ledge).
        edge_m = min((math.dist(p, pose[:2]) for p in rim), default=None)
        self.looking.restore(hold, view, TICK_S)
        # no frames: the head never settled, so nothing was seen; not floor (challenge 11 seed 5 recorded such a look as floor)
        out = {"status": "drop" if rim else ("floor" if frames else "unseen"), "frames": len(frames), "rim": len(rim), "below": len(below),
               "cleared": cleared, "edge_m": round(edge_m, 3) if edge_m is not None else None,
               "time_s": round(time.monotonic() - t0, 2)}
        self.record(event="glance", target=[round(v, 3) for v in target], pose=pose, **out,
                    rim_points=[[round(v, 3) for v in p] for p in rim],      # what the edge was traced from, to trace it back
                    decision=decision("glance", "a suspected drop near the way: looked at it with the head"
                                      + (" and saw its edge" if rim else (" and saw floor" if floor else ", nothing seen")),
                                      bearing_deg=round(math.degrees(rel)), distance_m=round(dist, 3), **out))
        return {**out, "rim_points": rim}

    def _sweep_hit(self, tw: Twist, pose: tuple, extra=()) -> dict | None:
        """--nav-fix sweep-guard: what the command about to be sent closes on (nav/sweep.sweep_hit, the profile's footprint.reach_m over
        SWEEP_HORIZON_S), against the depth memory and `extra` (the objects' points the planner added, as the last plan had them), or
        None. Only a walk or an arc is swept: 0.05 m/s is how _walking and the stuck watch tell walking from a turn on the spot (whose
        creep, the simulator's -0.06, is no walk); the speed cap is part of the command."""
        if "sweep-guard" not in self.nav_fixes:
            return None
        vx = tw.vx if self.speed_cap is None else max(-self.speed_cap, min(self.speed_cap, tw.vx))
        if vx <= 0.05:
            return None
        return sweep_hit(pose, vx, tw.vyaw, self.blocked + list(extra), self.fp.reach_m, SWEEP_HORIZON_S)

    def _hold(self) -> None:
        """One tick of a look: the duck is held with a zero command. With --nav-fix stand-memory the newest frame is also remembered,
        through _remember_frame as go_to's loop does (its filters, the frame's own pose): the loop is blocked while the duck looks, and
        a glance turns the head to places the walk never faces (ch3-s2: the touched end of `box`, 407 returns in the stand). After
        the move, which brings the memory into the belief's frame; the depth stream's thread never touches the memory."""
        self.move(Twist())
        if "stand-memory" not in self.nav_fixes:
            return
        pose = self.localisation.pose()
        if pose is not None and not (self.frames_on and self.loc.memory_pending()):
            self._take_placed(pose)

    def look_along(self, edge: list, heading: float, pose: tuple) -> list:
        """After a cliff stop: look along the edge it saw, looking.along_m past each end (side_drops.look_targets). Where the
        look's rim reaches its target, or the look saw nothing, the hole is taken to go on looking.continue_m past the seen end
        (challenge 9's drop spans the room: the duck must still refuse); where it saw floor there, the hole ends before
        it (challenge 11's pit: the way beside it stays open). The glances' own edges join self.edges. Returns, per side,
        whether the hole was taken to go on."""
        if not edge:
            return []
        out = []
        for side, target in zip((-1, 1), look_targets(edge, heading, self.look_along_m)):
            g = self.glance_at(target, pose)
            goes_on = g.get("status") in ("failed", "unseen") or continues(g.get("rim_points") or [], target)
            if goes_on:
                self.drops.extend(continuation(edge, heading, side, self.continue_m))
            out.append(goes_on)
        self.record(event="edge_ends", pose=pose, goes_on=out,
                    decision=decision("edge_ends", "looked along the edge of the drop it stopped at",
                                      goes_on=out, look_along_m=self.look_along_m,
                                      continue_m=self.continue_m))
        return out

    def mapd_grid(self) -> dict:
        """The localisation source's grid as the navigator uses it: scaled like the odometry, and in the belief's frame (the
        pose, the memory and the grid are then one frame, whatever the belief took from the source: after a held jump or a
        landmarks' nudge the walls sat displaced against the duck). The map is asked of `map_source` alone (RFC-0038 step 6e, D9): the
        localisation's live map for a robot whose localisation maps, else the free box or the map a run gives."""
        self.sync_memory()
        return self.map_source.grid(self.frames_on, self.fix_fault, self.fault_grid, self._t0)

    def _tell_map(self) -> None:
        """Once per navigator: what the run records of its map source (`map {mode, extent, ...}`), so a run planned on a free box is
        never read as one planned on a map. The localisation's own live map is not told: the duck's run is as it was."""
        if self._map_told or isinstance(self.map_source, LiveMap):
            return
        self._map_told = True
        self.record(event="map", **self.map_source.describe())

    def grid(self) -> CostGrid:
        g = self._map_raw = self.mapd_grid()
        return CostGrid.from_map_grid(g, explained_by=self.blocked, lethal_m=self.ring_m, inflate_m=self.fp.inflate_m)   # the clearance model: exact points over whole cells

    def _remember(self, pts: list, pose: tuple) -> list:
        """Add obstacle points (relative to the sensor, trunk-heading frame) to the memory, a few cm
        apart; return the ones that were new, in map metres."""
        c, s_ = math.cos(pose[2]), math.sin(pose[2])
        new = []
        for ax, ay in pts:
            q = (pose[0] + c * ax - s_ * ay, pose[1] + s_ * ax + c * ay)
            key = (round(q[0] / LAYER_SPACING_M), round(q[1] / LAYER_SPACING_M))
            if key not in self._seen:
                self._seen.add(key)
                self.blocked.append(q)
                new.append(q)
        return new

    def _remember_frame(self, fv, tick_pose: tuple) -> list:
        """Remember a frame's obstacle points within the range sensor's layer_m, placed with the pose of the state the frame was paired with
        (fv.pose), the tick's only when the frame has none: frames come at 15 Hz and ticks at 10 Hz, and during a pivot at
        0.8 rad/s the tick's pose is up to 0.08 rad off, a point at 0.6 m some 5 cm (the review of 2026-11-16)."""
        if not fv.ok or not self._is_placed(fv):
            return []               # no pose at its capture time (navcore.capture): a wrong point is worse than a missing one the next frame replaces
        pose = fv.pose or tick_pose     # the tick's only for a frame nobody placed (placed None) and derived with no pose
        pts = self.range.obstacle_points(fv.frame, fv.state, within_m=self.layer_m)
        explains = getattr(self.range, "map_explains", None)       # only a sensor whose echo can come from off its axis (range1d@1's cone) has it
        if pts and explains is not None and explains(fv.frame, pose, self._map_raw or self.mapd_grid(), self.ring_m):
            pts = []       # the map's own surface, which the planner grows already: a point on the beam's axis would be a wall where there is none
        return self._remember(pts, pose) + (
            self._remember_low(self.range.low_points(fv.frame, fv.state, within_m=self.layer_m), pose, (fv.frame.get("seq"), fv.frame.get("t_ns"))) if self._low_counts else [])

    def _remember_low(self, pts: list, pose: tuple, frame_key) -> list:
        """Low-band points (cliff.low_points) join the memory once LOW_FRAMES different frames saw their LOW_CELL_M
        cell: one frame's low return is floor noise as often as not, a low box is there in every frame. frame_key tells
        frames apart (go_to calls this every tick, with the newest frame, often the same one)."""
        return self._remember(memory.persistent_low(self._low, pts, pose, frame_key), pose)

    def _on_state(self, s: dict) -> None:
        """Every robot state (the state stream's thread): odometry to the localizer, the state to the pairing history, the IMU and
        the navigator's values to the run's signals."""
        self.localisation.on_odom(s["t_ns"], odom_pose(s))
        self._states.append((s["t_ns"], s))
        if self._pending:
            with self._capture_lock:
                self._resolve()
            self._run_effects()
        if self._beat:
            self._beat["state"].seen(time.monotonic())
            self._check_head(s)
        if self._body:
            self._check_body(s)
        if self.runlog and not self._logging_failed:
            try:
                self.runlog.signals(self._sid, time.monotonic() - self._t0, self._signal_values(s))
            except Exception as e:  # noqa: BLE001 - an observer must not stop the state stream
                self._logging_failed = True
                print(f"signals not logged: {type(e).__name__}: {e}", file=sys.stderr)

    def _signal_values(self, s: dict) -> dict:
        v = {}
        imu = s.get("imu")
        if imu:
            w, x, y, z = imu["quat"]
            v.update(pitch_deg=math.degrees(math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))),
                     roll_deg=math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))),
                     pitch_rate_dps=math.degrees(imu["gyro"][1]), qw=w, qx=x, qy=y, qz=z)
        joints = s.get("joints") or []           # the measured angles robotd reports, in its JOINT_NAMES order (ADR-0016)
        if len(joints) == len(self.kit.joints):
            v.update({f"joint_{n}": a for n, a in zip(self.kit.joints, joints)})
        v.update(body.state_values(s, self.kit.joints))   # the commanded angles, velocities, currents; the loop, safety and limits
        fv = self._fv
        v.update(nearest_mm=self.range.nearest_mm() if self.range else None, block_m=fv.block if fv else None, **self.sense)
        return {k: x for k, x in v.items() if isinstance(x, str) or (x is not None and math.isfinite(x))}

    def _pair(self, t_ns: int) -> tuple:
        """(state, state time minus frame time in ms): the state nearest the frame's capture among those received, as Pollen's
        autod pairs them; the newest state, with no time difference, for a frame that carries no time."""
        states = self._states.copy()
        if not states:
            return None, None
        if not t_ns:
            return states[-1][1], None
        t, st = min(states, key=lambda e: abs(e[0] - t_ns))
        return st, (t - t_ns) / 1e6

    _low_counts = True       # (the tick's thread only: it is set and reset inside one _take_placed call) False while the tick remembers the placed frames before the newest: the low band's persistence counts one frame a tick

    def _init_capture(self) -> None:
        """The members of the frame placing (navcore.capture). __init__ calls it; a test that builds a navigator with __new__ calls it too."""
        self._pending = collections.deque()      # (FrameView, capture ns, arrival s) waiting for the state after the capture time; at most PENDING_KEEP
        self._placed = collections.deque(maxlen=PLACED_KEEP)    # frames placed at their capture time, taken by the tick (_take_placed) for the memory
        self._capture_lock = threading.Lock()    # decisions only: the depth thread appends a frame, the state thread resolves the waiting ones. No I/O under it
        self._effects = collections.deque()      # decided frames whose side effects (memory feeds, the run log) are still to run, in decision order
        self._effects_lock = threading.Lock()    # one thread at a time applies them; a thread that finds it taken leaves its entries to that one
        self._last_placed = None                 # the newest frame placed: what the reflex's geometry and the glance read while _fv still waits

    @staticmethod
    def _is_placed(fv) -> bool:
        """Has the frame a pose to place its points with? `placed` is True or False once navcore.capture has decided, "waiting" while it has not; None is a frame
        nobody asked it of (a test's or a replay's, derived with a pose or none), which keeps the pairing it always had: its pose, or the tick's."""
        placed = getattr(fv, "placed", None)
        return placed is None or placed is True

    def _on_frame(self, frame: dict) -> None:
        """Every depth frame, whatever the duck is doing (surveys and turns too: trial 11 surveyed first and found no frontier with seen floor): derived once
        (FrameView) with the state nearest its stamp, which is what the reflex and the drop guard read at once (the blocking distance and the drops need no pose),
        and placed with the pose its robot had at the frame's capture time, the stamp less the sensor's latency (navcore.capture): between the two states round it.
        The state after it is usually not there yet (the frame and the state come on two sockets), so the frame waits, by events only: it is placed when that
        state arrives (`_on_state`), and not placed when it is pushed out of the PENDING_KEEP waiting, or the bracket is wider than the cap (a state was lost)."""
        arrived = time.monotonic() - self._t0
        if self._beat:
            self._beat["depth"].seen(time.monotonic())
        stamp = frame.get("t_ns") or 0
        state, dt_ms = self._pair(stamp)
        fv = self.range.derive(frame, state, dt_ms, None)
        fv.placed = "waiting"            # before the reflex and the tick can see it: the tick must not take it for a frame nobody places
        self._fv = fv
        if self._ranges is not None:
            self._ranges.append((time.monotonic(), fv.frame))
        if not stamp or state is None:
            self._unstamped(fv, state, arrived, stamp)
            return
        cap_t = capture.capture_ns(stamp, getattr(self.range, "latency_ms", 0.0))
        with self._capture_lock:
            while len(self._pending) >= PENDING_KEEP:
                old = self._pending.popleft()
                self._decide(old[0], old[2], None, old[1], f"pushed out: {PENDING_KEEP} frames were waiting for a state", [])
            self._pending.append((fv, cap_t, arrived))
            self._resolve()
        self._run_effects()

    def _unstamped(self, fv, state, arrived: float, stamp: int) -> None:
        """A frame with no stamp, or before any state, has no capture time to place by, and is kept as it always was: with the pose of the state it is paired
        with, or when that is not there (no state, or no belief to map it) with the tick's pose at the tick that remembers it. The record says which."""
        pose = None
        if state is not None:
            try:
                pose = self.localisation.to_map(odom_pose(state))
            except (KeyError, TypeError, ValueError):
                pass
        why = "unstamped" if not stamp else "no state yet"
        if pose is not None:
            with self._capture_lock:
                self._decide(fv, arrived, pose, capture.capture_ns(stamp, 0.0), why + ": placed with the paired state's pose, as before", [])
        else:
            fv.placed = None            # not decided by navcore.capture: the tick remembers it with its own pose, as before
            fv.capture = {"ns": capture.capture_ns(stamp, 0.0), "latency_ms": 0.0, "placed": False, "why": why + ": no pose; remembered with the tick's pose, as before", "states": []}
            with self._capture_lock:
                self._effects.append((fv, arrived, None))
        self._run_effects()

    def _resolve(self) -> None:
        """Place the pending frames whose capture time the states now bracket (the capture lock held). A frame whose capture is later than the newest state waits;
        one earlier than the oldest state held, or in a bracket wider than the cap, or across a restart of the odometry (`epoch`), is not placed. Each frame leaves
        the queue before it is decided, so an exception cannot make the next call decide it twice; the states are sorted, so one that arrived out of order cannot
        bracket wrongly (the frames are taken in arrival order, which is the order their effects run in: floor and suspects count frames, not times)."""
        states = sorted(self._states.copy(), key=lambda x: x[0])
        keep = collections.deque()
        try:
            while self._pending:
                item = self._pending.popleft()
                fv, cap_t, arrived = item
                if not states or cap_t > states[-1][0]:
                    keep.append(item)
                    continue
                before = [(t, st) for t, st in states if t <= cap_t]
                after = next(((t, st) for t, st in states if t >= cap_t), None)
                pose, why, seen = None, "", []
                if not before:
                    why = "earlier than the oldest state held"
                else:
                    tb, sb = before[-1]
                    ta, sa = after
                    seen = [{"t_ns": tb, "odom": list(odom_pose(sb))}] + ([{"t_ns": ta, "odom": list(odom_pose(sa))}] if ta != tb else [])
                    if sb.get("epoch") != sa.get("epoch"):
                        why = "the odometry restarted between the two states"
                    else:
                        cap = capture.bracket_cap_ns([(t, None) for t, _ in states])
                        odom = capture.pose_at([(tb, odom_pose(sb)), (ta, odom_pose(sa))], cap_t, max_bracket_ns=cap)
                        if odom is None:
                            why = f"the bracket, {(ta - tb) / 1e6:.0f} ms, is wider than the cap, {cap / 1e6:.0f} ms"
                        else:
                            try:
                                pose = self.localisation.to_map(odom)
                            except (KeyError, TypeError, ValueError):
                                pose = None
                            why = ("at a state's stamp" if ta == tb else "interpolated") if pose is not None else "no belief to map the odometry with"
                try:
                    self._decide(fv, arrived, pose, cap_t, why, seen)
                except Exception:
                    fv.placed = False
                    raise
        finally:
            keep.extend(self._pending)
            self._pending = keep

    def _decide(self, fv, arrived: float, pose, cap_t: int, why: str, seen: list) -> None:
        """A frame's pose is decided, once, under the capture lock, with no I/O: placed (the frame joins the queue the tick takes, and is the newest placed) or
        not placed. What follows from it (the floor it shows, the suspects, the returns, the run log) is queued as an effect for `_run_effects`, in this order."""
        fv.capture = {"ns": cap_t, "latency_ms": getattr(self.range, "latency_ms", 0.0), "placed": pose is not None, "why": why, "states": seen}
        if pose is None:
            fv.placed = False
        else:
            fv.place(pose)
            fv.placed = True
            self._placed.append(fv)
            self._last_placed = fv
        self._effects.append((fv, arrived, pose))

    def _run_effects(self) -> None:
        """Run the queued effects, outside the capture lock, one thread at a time and in the order they were decided: a thread that finds the effects lock taken
        leaves its entries to the thread that holds it (which looks again before it lets go), so the state thread never waits on the depth thread's disk, nor the
        reverse, and the reflex path takes neither lock."""
        while True:
            if not self._effects_lock.acquire(blocking=False):
                return
            try:
                while True:
                    try:
                        item = self._effects.popleft()
                    except IndexError:
                        break
                    try:
                        self._apply(*item)
                    except Exception as e:  # noqa: BLE001 - one frame's effect must not stop the others, nor the recheck below
                        print(f"frame effect failed: {type(e).__name__}: {e}", file=sys.stderr)
            finally:
                self._effects_lock.release()
            if not self._effects:
                return

    def _apply(self, fv, arrived: float, pose) -> None:
        """The effects of a decided frame: when it was placed, the floor it shows, the side-drop suspects and the returns; and its record."""
        # not while the memory still sits in the frame before the belief's last move: these points would be moved twice
        if pose is not None and fv.ok and not (self.frames_on and self.loc.memory_pending()):
            c, s_ = math.cos(pose[2]), math.sin(pose[2])
            seen_floor = []
            for ax, ay, h, kind in fv.rel:
                if kind == "floor" or (kind == "below" and self.range.below_counts(h, math.hypot(ax, ay))):
                    x, y = pose[0] + c * ax - s_ * ay, pose[1] + s_ * ax + c * ay
                    seen_floor.append((x, y, kind))
                    if kind == "floor":
                        self.floor_seen.add((round(x / FLOOR_CELL_M), round(y / FLOOR_CELL_M)))
            self.suspects.add_frame(seen_floor)
            if self._returns is not None and fv.points:
                self._returns.add(arrived, fv.points)
        if self.runlog and not self._logging_failed:
            try:
                self.runlog.frame(self._sid, arrived, fv.payload())
            except Exception as e:  # noqa: BLE001 - an observer must not stop the depth stream
                self._logging_failed = True
                print(f"depth frames not logged: {type(e).__name__}: {e}", file=sys.stderr)

    def _take_placed(self, tick_pose: tuple) -> list:
        """The tick's frames: every frame placed since the tick last took them, whether or not the newest frame is usable. Their obstacle points are all
        remembered; the low band's persistence counts the newest of them only, once per tick, as it did when the tick took one frame (LOW_FRAMES of these is
        then about the same time as before). The tick record's depth is the newest placed frame's returns. A frame still waiting for its state is taken by the
        tick after it is placed, not lost. Returns the new points."""
        frames = []
        while self._placed:
            try:
                frames.append(self._placed.popleft())
            except IndexError:
                break
        new = []
        for k, fv in enumerate(frames):
            self._low_counts = k == len(frames) - 1
            try:
                new += self._remember_frame(fv, tick_pose)
            finally:
                self._low_counts = True
        for fv in reversed(frames):
            if fv.points:
                self._depth = fv.points
                break
        fv = self._fv
        if fv is not None and getattr(fv, "placed", None) is None and fv.ok:       # a frame nobody asked navcore.capture to place (a test's, a replay's): as it always was
            new += self._remember_frame(fv, tick_pose)
        return new

    def _newest_view(self):
        """The frame the geometry is read from (the reflex's obstacle points, the glance): the newest frame when it has its pose, else the newest placed one,
        which is at most a frame or two older, and none when it is older than VIEW_MAX_AGE_NS; the newest frame alone still serves what needs no pose (block, drops, the nearest echo)."""
        fv, lp = self._fv, self._last_placed
        if fv is None or lp is None or self._is_placed(fv):
            return fv
        if (fv.frame.get("t_ns") or 0) - (lp.frame.get("t_ns") or 0) > VIEW_MAX_AGE_NS:
            return None         # placement has failed for a stretch: an old frame's geometry is not the robot's now; the pose-free branch is
        return lp

    def _drop_pose(self, fv, tick_pose: tuple) -> tuple:
        """(where a cliff stop's drops are placed, how): the frame's pose when it has one; else the pose of the state it was paired with, which is what the
        drops are relative to (not the newest placed frame's, which is another frame): drop memory is never lost (a drop seen is a drop to keep out of). `how`
        is "frame", "paired_state" (the frame still waits for its state) or "nearest_state" (it was not placed); the record carries the last two."""
        if self._is_placed(fv):
            return (fv.pose or tick_pose), "frame"
        how = "paired_state" if fv.placed == "waiting" else "nearest_state"
        try:
            return (self.localisation.to_map(odom_pose(fv.state)) or tick_pose), how
        except (KeyError, TypeError, ValueError):
            return tick_pose, how

    def _tilt(self) -> list | None:
        """The trunk's pitch and roll (deg) by the IMU: trial 12's false drop needs a 5 deg pitch
        error, and the log did not say whether the duck was tilted."""
        st = self.state.latest
        if not st or "imu" not in st:
            return None
        w, x, y, z = st["imu"]["quat"]
        pitch = math.degrees(math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x)))))
        roll = math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
        return [round(pitch, 1), round(roll, 1)]

    def floor_seen_at(self, xy: tuple) -> bool:
        """Has the depth sensor seen floor in xy's own FLOOR_CELL_M cell? Exact, not near: at a drop's edge a few cm of
        tolerance is the whole margin (the step_check replay of b2 r2: with one cell of tolerance the floor seen at the
        stairwell's south edge passed spots inside the opening)."""
        return (round(xy[0] / FLOOR_CELL_M), round(xy[1] / FLOOR_CELL_M)) in self.floor_seen

    def floor_seen_near(self, xy: tuple, radius_m: float = FLOOR_NEAR_M) -> bool:
        """Has the depth sensor seen floor within radius_m of xy?"""
        cx, cy = round(xy[0] / FLOOR_CELL_M), round(xy[1] / FLOOR_CELL_M)
        r = math.ceil(radius_m / FLOOR_CELL_M)
        return any((cx + dx, cy + dy) in self.floor_seen for dx in range(-r, r + 1) for dy in range(-r, r + 1)
                   if math.hypot(dx, dy) * FLOOR_CELL_M <= radius_m)

    def _arc_clear(self, costs: CostGrid, pose: tuple, turn: float) -> bool:
        """Clear floor for a slow turn while walking (the locomotion plugin evaluates it against the sensor and the hazard memory)."""
        return self.locomotion.arc_clear(costs, pose, turn, self.range.nearest_mm(), self.drops, self.edges, self.suspects.points())

    def _record_world(self) -> None:
        """The world model as the planner saw it, for the viewer (duck-world): mapd's grid and the
        remembered obstacles and drops, whenever any of them changed."""
        g = self._map_raw
        if not g:
            return
        d = self.localisation.frame_delta()
        shown = [round(v, 4) for v in d] if d is not None else None
        key = (hash(g["cells"]), g["width"], g["height"], len(self.blocked), len(self.drops), len(self.edges), tuple(shown or ()),
               len(self._moves))
        if key == self._world_key:
            return
        self._world_key = key
        # frames: the belief's frame against mapd's (translation, yaw) and how often the memory has moved with it; the grid
        # here is in the belief's frame already, as the blocked points and drops are
        self.record(event="world", grid={k: g[k] for k in ("res_m", "origin", "width", "height", "cells")},
                    blocked=[[round(v, 3) for v in b] for b in self.blocked],
                    drops=[[round(v, 3) for v in d] for d in self.drops + self.edges],
                    frames={"belief_from_mapd": shown, "parted": self.loc.parted(), "memory_moves": len(self._moves)})

    def forget_blocked_near(self, pose: tuple, radius_m: float) -> int:
        """Nav2's "clear around the robot" recovery, for the obstacle memory only: mapd's map stays, and
        drops are never forgotten (trial 3 fell when drop memory was switched off)."""
        keep = [b for b in self.blocked if math.dist(b, pose[:2]) >= radius_m]
        gone = len(self.blocked) - len(keep)
        self.blocked = keep
        self._seen = {(round(b[0] / LAYER_SPACING_M), round(b[1] / LAYER_SPACING_M)) for b in keep}
        self._low = memory.low_outside(self._low, pose[:2], radius_m)
        return gone

    _rec_lock = threading.RLock()   # rows come from the main loop and the camera thread (RFC-0016); re-entered by watch

    def record(self, **row) -> None:
        with self._rec_lock:
            self._record(**row)

    def _record(self, **row) -> None:
        if self.on_decision is not None and row.get("decision"):
            try:
                self.on_decision(row)
            except Exception:       # noqa: BLE001 - a listener must not stop the navigation
                pass
        if self._log or self.runlog:
            row["t"] = round(time.monotonic() - self._t0, 3)
            # the host's wall clock beside the run's own: how a second process on the host (RFC-0021's runner, with the
            # simulator's truth) pairs its samples with these rows; `t` is this process's monotonic clock, which it cannot read
            row["wall_ns"] = time.time_ns()
            if "pose" in row and "event" not in row:
                # robotd's odometry as it came, before any scale (K41: a run can be replayed through the dead reckoning); recorded
                # only, nothing reads it back while driving
                st = getattr(getattr(self, "state", None), "latest", None)
                if st and st.get("odom"):
                    row["odom_raw"] = [round(v, 5) for v in odom_pose(st)]
                    row["odom_raw_t_ns"] = st.get("t_ns")
            if self._log:
                self._log.write(json.dumps(row) + "\n")
                self._log.flush()
            if self.runlog:
                self.runlog.row(self._sid, row)
            if self.on_anomaly is not None and row.get("event") == "anomaly":
                try:
                    self.on_anomaly(row)
                except Exception:       # noqa: BLE001 - a listener must not stop the navigation
                    pass
            if self.watch and "truth" in row and "event" not in row:
                said = self.watch(row)
                if said:
                    self.record(**said)

    def _control(self, tw: Twist) -> Twist:
        """The local controller's command for the follower's `tw` (RFC-0025 section 3.7): handed the range frames with their age, the
        robot's latest state and the command sent last tick. Every guard after it reads this command, never asks the controller."""
        now = time.monotonic()
        return self.controller.command(tw, [(f, now - t) for t, f in list(self._ranges or ())], getattr(self.state, "latest", None), self._applied)

    def _local_record(self, follower: Twist, local: Twist) -> dict:
        """What a tick records of a controller that is not rules@1 (its command, and the follower's as `requested`)."""
        if self.controller.ident == RULES:
            return {}
        decision = getattr(self.controller, "decision", None)       # the learned controller says what it did: "pivot", "model", "idle", "brake"
        return {"requested": follower, "local": local, **({"decision": decision} if decision else {})}

    @property
    def ring_m(self) -> float:
        """The lethal ring the current goal plans with (goal_ring)."""
        return self.fp.lethal_m if self.goal_clearance_m is None else self.goal_clearance_m

    def go_to(self, goal: tuple, timeout_s: float = 90.0, clearance_m: float | None = None) -> dict:
        """One goal leg. With `recover_refusals` on, a refusal about the pose, not the goal (no room to turn, start boxed in: the
        explorer's rule, explore_run.recovered) costs a recovery at that pose (recover: a creep or an arc away, then a survey) and the
        leg is tried again in the time left, up to recovery.MAX_ATTEMPTS times; off, the leg ends at its first refusal, as before.
        Before it, the lab's goal legs had no recovery: 21 of the rules' and M2a's 36 avoidance_v2 failures ended at a refusal for no
        room to turn (docs/wip/LEARNING-ARC-FINDINGS.md, "No room to turn, read").
        `clearance_m`: this goal's lethal ring in place of the profile's (goal_ring); one out of its bounds refuses the goal."""
        try:
            ring = goal_ring(self.fp, clearance_m)
        except ValueError as e:
            return {"status": "refused", "why": str(e)}
        self.goal_clearance_m = None if clearance_m is None else ring
        self.record(event="clearance", goal=list(goal), ring_m=ring, source="profile" if clearance_m is None else "goal")
        start = time.monotonic()
        try:
            out = self._leg(goal, timeout_s)
            attempt = 0
            while self.recover_refusals and attempt < self.kit.recovery.MAX_ATTEMPTS and self.kit.recovery.pose_refusal(out) and not self.abort:
                left = timeout_s - (time.monotonic() - start)
                if left <= 0:
                    break
                self.recover(attempt)
                attempt += 1
                out = self._leg(goal, timeout_s - (time.monotonic() - start))
            self.come_to_rest()
            return out
        finally:
            self.sense = {}
            self._following = None
            self.goal_clearance_m = None

    def _leg(self, goal: tuple, timeout_s: float) -> dict:
        """One `_go_to`, whose path is no one's to report once it ends: the recovery and the next leg's planning come between legs."""
        try:
            return self._go_to(goal, timeout_s)
        finally:
            self._following = None

    def plan_ahead(self, limit: int = PLAN_REPORT_POINTS) -> list | None:
        """The part of the path being walked that is still ahead, in the belief's frame (the pose's), at most `limit` points, the last
        one always kept; None when no leg is walking one."""
        held = self._following
        if held is None:
            return None
        path, st = held
        ahead = list(path[st.target_index:])
        if len(ahead) > limit:
            step = -(-(len(ahead) - 1) // (limit - 1))
            ahead = ahead[::step][:limit - 1] + [ahead[-1]]
        return [[round(v, 3) for v in q[:2]] for q in ahead] if len(ahead) > 1 else None

    def _go_to(self, goal: tuple, timeout_s: float) -> dict:
        start = time.monotonic()
        if "sweep-guard" in self.nav_fixes and getattr(self.fp, "reach_m", None) is None:
            return {"status": "refused", "why": "--nav-fix sweep-guard needs footprint.reach_m in the profile (the walking reach it sweeps)"}
        if self.localisation.pose() is None and not self.fix():
            self.survey()
        if self.localisation.pose() is None:
            return {"status": "refused", "why": "no pose on the map yet"}
        self._tell_map()
        path, planned_at, st = None, 0.0, FollowState()
        stuck = StuckWatch(self.loco.stuck.window_s, self.loco.stuck.moved_max_m,
                           max_gap_s=STUCK_MAX_GAP_S if "stuck-gap" in self.nav_fixes else None)
        following = None     # the path being followed; a replan keeps it unless it is blocked or much longer
        tight = False        # a tight pivot was logged this leg
        self._pace = pacing.CRUISE
        reflex_stops = sweep_stops = 0
        guard_extra = []     # the objects' points the last plan used, beside the depth memory: what the sweep guard sweeps against
        progress = Progress(start)
        held_at = None       # where a goal inside a drop's ring is held off at (nearest_free), once aimed at
        moves_seen = len(self._moves)
        self.controller.reset()
        while time.monotonic() - start < timeout_s:
            if self.abort:
                self.move(Twist())
                end = self.stop_end or "stopped_by_guardrail"     # a stop set as `abort` alone is a watchdog's: a guardrail
                self.record(event=end, why=self.abort, decision=decision(end, self.abort))
                return {"status": end, "why": self.abort}
            if len(self._moves) > moves_seen:
                # the memory moved with the belief's frame: the goal, a place in the world, and the path to it move too
                for d in self._moves[moves_seen:]:
                    goal = move_xy(d, goal)[:2]
                    held_at = move_xy(d, held_at)[:2] if held_at else None
                moves_seen = len(self._moves)
                path = following = None
            now = time.monotonic()
            pose = self.localisation.pose()
            if path is None or now - planned_at > REPLAN_S:
                # what the sensor saw since the last tick is in the memory before the plan and the pivot gate use it: a
                # duck that has not moved yet had none (challenge 7: the room read from whole cells alone)
                self._take_placed(pose)
                try:
                    grid = self.grid()
                except EmptyMap:
                    self._following = None
                    self.survey()
                    continue
                guard_extra = self.semantic_points()
                seen = self.blocked + guard_extra     # the depth sensor's points and the objects' (RFC-0016)
                grid = grid.covering([pose[:2], goal] + seen + self.drops + self.edges).with_points(seen)
                grid = grid.with_blocked(self.drops, self.drop_lethal_m, self.drop_inflate_m)
                grid = grid.with_blocked(self.edges, self.edge_lethal_m, self.edge_inflate_m)   # edges a glance measured
                suspected = self.suspects.points()        # suspected drops: a smaller ring until a glance confirms them
                unsuspected = grid
                # a goal inside a known drop's ring: aim at the nearest place out of it, within HOLD_OFF_M (the
                # operator, 2026-11-17: go as close as is safe and say so); farther, it is across the drop: refused
                gc = unsuspected.cell(*goal)
                inside = unsuspected.inside(*gc) and unsuspected.at(*gc) >= LETHAL_COST
                aim = (nearest_free(unsuspected, goal, self.hold_off_m, room_m=self.pivot_obstacle_m) or goal) if inside else goal
                if aim != goal and aim != held_at:
                    held_at = aim
                    self.record(event="held_off", goal=goal, aim=[round(v, 3) for v in aim],
                                decision=decision("held_off", "the goal is inside a drop's ring: going as close as is safe",
                                                  held_off_m=round(math.dist(aim, goal), 3), hold_off_max_m=self.hold_off_m))
                if suspected:
                    grid = grid.covering(suspected).with_blocked(suspected, self.edge_lethal_m, self.edge_inflate_m)
                own = grid

                def grid_at(ring):
                    if ring == self.ring_m:
                        return own
                    g = CostGrid.from_map_grid(self._map_raw, explained_by=self.blocked, lethal_m=ring, inflate_m=self.fp.inflate_m)
                    g = g.covering([pose[:2], goal] + seen + self.drops + self.edges).with_points(seen)
                    g = g.with_blocked(self.drops, self.drop_lethal_m, self.drop_inflate_m)
                    g = g.with_blocked(self.edges, self.edge_lethal_m, self.edge_inflate_m)
                    return g.covering(suspected).with_blocked(suspected, self.edge_lethal_m, self.edge_inflate_m) if suspected else g

                rings = goal_rings(self.fp, self.goal_clearance_m, "narrow" in self.nav_fixes)
                raw, grid, ring = plan_narrowing(grid_at, pose[:2], aim, rings)
                if ring != rings[0]:
                    self.record(event="narrowed", goal=goal, pose=pose,
                                decision=decision("narrowed", "no way at the goal's lethal ring: planned at the fallback ring",
                                                  lethal_m=rings[0], ring_m=ring))
                if raw and aim != goal and path_length([pose[:2]] + raw) > self.hold_detour * math.dist(pose[:2], aim) + 0.3:
                    # the way to the held-off place goes round the drop: that place is across it, not this side of it
                    # (challenges 8 and 9: 13 of 20 refusals would have walked 2.4-7 m round the drop instead)
                    raw = None
                if raw is None and suspected:
                    # no way with the suspicions, one without them: the ones in that way not looked at yet are to be
                    # looked at, not a reason to refuse (challenge 11 seed 3: a false one 0.15 m from the goal). Within
                    # CONFIRM_M, now; farther, walk on that way and the trigger looks when near enough to see (challenge
                    # 10 seed 5: a look from 1.4 m saw floor but cleared none of them, and the leg was refused).
                    free = plan(unsuspected, pose[:2], goal)
                    look = [p for p in in_the_way(free or [], suspected, self.edge_lethal_m)
                            if all(math.dist(p, g) > self.glanced_m for g in self.glanced)]
                    near_ = [p for p in look if math.dist(p, pose[:2]) <= self.confirm_m]
                    if near_:
                        self.move(Twist())
                        self.glance_at(min(near_, key=lambda p: math.dist(p, pose[:2])), pose)
                        path = None
                        continue
                    if look:
                        raw = free
                if raw is None:
                    self.move(Twist())
                    start_cost, goal_cost = grid.at(*grid.cell(*pose[:2])), grid.at(*grid.cell(*goal))
                    boxed = start_cost >= LETHAL_COST and goal_cost < LETHAL_COST
                    why = "start boxed in" if boxed else "no path on the map"
                    self.record(event="refused", goal=goal, pose=pose,
                                start_cost=start_cost, goal_cost=goal_cost,
                                drops=[[round(v, 2) for v in d] for d in self.drops],
                                edges=[[round(v, 2) for v in d] for d in self.edges],
                                suspected=[[round(v, 2) for v in d] for d in suspected],
                                blocked=[[round(v, 2) for v in b] for b in self.blocked],
                                # what the plan refused on, so a refusal replays (RFC-0035 section 11): the world row is
                                # written only when the map changed, after the plan, and a run ends at its refusal
                                grid={k: self._map_raw[k] for k in ("res_m", "origin", "width", "height", "cells")},
                                objects=[[round(v, 2) for v in p] for p in guard_extra], ring_m=ring, aim=list(aim),
                                decision=decision("refused", why, start_cost=start_cost, goal_cost=goal_cost,
                                                  lethal_cost=LETHAL_COST, time_s=round(now - start, 1)))
                    self._check_unexplained(grid, pose, goal, why, start_cost, goal_cost)
                    return {"status": "refused", "why": why, "time_s": round(now - start, 1),
                            "start_lethal": start_cost >= LETHAL_COST}
                ahead = following[st.target_index:] if following else []
                rerouted = False
                if keep_current(grid, ahead, pose, raw):
                    path = ahead
                    self.record(event="plan_kept", pose=pose, goal=goal)
                else:
                    rerouted = bool(following) and "detour" in self.nav_fixes
                    # 10 cm waypoints: at the old 30 cm the lookahead landed 0.3-0.6 m ahead and cut bends.
                    path = thin(raw, FOLLOW_SPACING_M)
                    self.record(event="plan", pose=pose, goal=goal, path=[[round(v, 3) for v in q] for q in path])
                following, planned_at, costs = path, now, grid
                self._record_world()
                left = path_length([pose[:2]] + path)
                if progress.update(left, now, len(self.drops) + len(self.edges), rerouted=rerouted):
                    self.move(Twist())
                    self.record(event="stalled", goal=goal, pose=pose, path_left_m=round(left, 2),
                                best_left_m=round(progress.best, 2),
                                decision=decision("stalled", STALLED_WHY,
                                                  path_left_m=round(left, 2), best_left_m=round(progress.best, 2),
                                                  progress_m=PROGRESS_M, no_progress_s=NO_PROGRESS_S))
                    return {"status": "stalled", "why": STALLED_WHY,
                            "time_s": round(now - start, 1), "reflex_stops": reflex_stops}
                st.target_index = 0
            if self.edges and self.suspects.suspected:
                self.edges.extend(self.suspects.confirm_near(self.edges, self.absorb_m))
            if not st.turning:
                # RFC-0012's first trigger: a suspected drop near the way, not yet looked at: stop and look at it
                look = [p for p in self.suspects.near(pose[:2], self.confirm_m)
                        if all(math.dist(p, g) > self.glanced_m for g in self.glanced)]
                if look:
                    self.move(Twist())
                    self._following = None
                    self.glance_at(min(look, key=lambda p: math.dist(p, pose[:2])), pose)
                    path = None
                    continue
            near = costs.inside(*costs.cell(*pose[:2])) and costs.at(*costs.cell(*pose[:2])) > FREE_COST    # in a margin ring, unknown or shadow
            nearest_drop = min((math.dist(pose[:2], d) for d in self.drops + self.edges), default=math.inf)
            room = clearance(costs, pose[:2], max(self.pivot_obstacle_m, self.loco.slow_clearance_m))
            pivot_ok = self.locomotion.can_pivot(room, pose[:2], self.drops, self.edges)
            tw, done = step(path, pose, now, st, self.loco, self.locomotion, near=near, pivot_ok=pivot_ok,
                            close=room < self.loco.slow_clearance_m)
            self.sense = {"room_m": round(room, 3), "turning": int(st.turning)}
            self._following = (path, st)
            if done:
                self.move(Twist())
                held = round(math.dist(held_at, goal), 3) if held_at else None
                self.record(event="reached", goal=goal, pose=pose, held_off_m=held)
                return {"status": "reached", "time_s": round(now - start, 1), "reflex_stops": reflex_stops,
                        **({"held_off_m": held, "why": "held off: the goal is inside a drop's ring"} if held else {}),

                        "pose": [round(v, 3) for v in pose]}
            fw, tw = tw, self._control(tw)
            lc = tw
            pts = []
            fv = self._fv       # the newest frame with the state it was paired with, derived once (FrameView)
            if fv is not None and fv.ok:
                pts = fv.drops
                if fv is not self._drop_frame:      # count frames, not ticks
                    self._drop_frame = fv
                    self._block = fv.block
                    if getattr(fv, "placed", None) is None:       # a frame nobody places: its returns are there at once; a placed frame's are taken by _take_placed
                        self._depth = fv.points
                    self._drop_streak = guards.next_streak(self._drop_streak, pts)
                pts = guards.confirmed(pts, self._drop_streak, self.drop_frames)
            new = self._take_placed(pose)       # whatever the newest frame is: the frames placed since the last tick must not pile up
            ahead = path[st.target_index:] if path else []
            if new and any(math.dist(q, w) < self.ring_m + 0.05 for q in new for w in ahead):
                self.record(event="replan_new_obstacle", points=len(new), pose=pose,
                            decision=decision("replan_new_obstacle", "new obstacle points on the path ahead",
                                              points=len(new), margin_m=self.ring_m + 0.05))
                path = None
                continue
            cliff = guards.cliff_stop(tw.vx, pts, self.cliff_stop_m, self._drop_streak, self.drop_frames)
            if cliff:
                self.move(Twist())
                at, how = self._drop_pose(fv, pose)        # the drops were seen in that frame: placed with its pose, or its paired state's when it has none
                edge, placed = memory.place_drops(pts, at, self.beyond_m)
                self.drops.extend(placed)
                self.record(event="cliff_stop", drop_m=cliff.drop_m, zones=cliff.zones, pose=pose,
                            drops=[[round(v, 2) for v in d] for d in self.drops], decision=cliff.decision,
                            **({} if how == "frame" else {"drops_pose": how}))
                self.look_along(edge, at[2], pose)
                self.survey()
                path = None
                continue
            if st.turning and tw.vx > 0 and not self._arc_clear(costs, pose, tw.vyaw) and \
                    self.locomotion.tight_pivot_ok(room, pose[:2], self.drops, self.edges, now):
                # Nav2's spin recovery with a collision check, by the tick: in a squeeze (exploration
                # trial 7, wedged by a cabinet) pivot anyway while the room stays above TIGHT_PIVOT_M.
                tw, done = step(path, pose, now, st, self.loco, self.locomotion, near=near, pivot_ok=True,
                                close=room < self.loco.slow_clearance_m)
                fw, tw = tw, self._control(tw)
                lc = tw
                if not tight:
                    tight = True
                    self.record(event="tight_pivot", pose=pose, room_m=round(room, 3), nearest_mm=self.range.nearest_mm(),
                                decision=decision("tight_pivot", "no clear floor for an arc; pivoting while the room lasts",
                                                  room_m=round(room, 3), min_room_m=self.tight_pivot_m,
                                                  nearest_drop_m=round(nearest_drop, 3), drop_clear_m=self.pivot_drop_m, edge_clear_m=self.pivot_edge_m,
                                                  nearest_mm=self.range.nearest_mm(), arc_clear_mm=self.arc_clear_mm))
            if st.turning and tw.vx > 0 and not self._arc_clear(costs, pose, tw.vyaw):
                self.move(Twist())
                self.record(event="refused", why="no room to turn", pose=pose, room_m=round(room, 3),
                            nearest_drop_m=round(nearest_drop, 3), nearest_mm=self.range.nearest_mm(),
                            blocked=[[round(v, 2) for v in b] for b in self.blocked if math.dist(b, pose[:2]) < 0.5],
                            drops=[[round(v, 2) for v in d] for d in self.drops],
                            path=[[round(v, 2) for v in q] for q in (path or [])[:8]],
                            decision=decision("refused", "no room to turn", room_m=round(room, 3), min_room_m=self.tight_pivot_m,
                                              nearest_drop_m=round(nearest_drop, 3), drop_clear_m=self.pivot_drop_m, edge_clear_m=self.pivot_edge_m,
                                              nearest_mm=self.range.nearest_mm(), arc_clear_mm=self.arc_clear_mm,
                                              time_s=round(now - start, 1)))
                self._check_room(room, nearest_drop)
                return {"status": "refused", "why": f"no room to turn ({room:.2f} m to an obstacle, "
                        f"{nearest_drop:.2f} m to a drop)", "time_s": round(now - start, 1)}
            if tw.vx > self.pace_cfg.caution_mps and not st.turning and path:
                kind, why, nums = pacing.pace(costs, path[st.target_index:], pose, self.drops + self.edges + self.suspects.points(),
                                              look_m=self.pace_cfg.look_m, unknown_reach_m=self.pace_cfg.unknown_reach_m,
                                              narrow_m=self.loco.slow_clearance_m, drop_near_m=self.drop_inflate_m + self.corridor_m)
                if kind == pacing.CAUTION:
                    tw = Twist(self.pace_cfg.caution_mps, tw.vyaw)
                if kind != self._pace:
                    self._pace = kind
                    self.record(event="pace", pace=kind, pose=pose,
                                decision=decision("pace", f"{kind}: {why}", pace=kind, vx=tw.vx, **nums))
            near = self.range.nearest_mm()
            if tw.vx > 0 and path:
                spot = self.range.unseen_ahead(path[st.target_index:], pose, self.floor_seen_at, skip=self.step_looked)
                if spot is not None:
                    # Look before you step (step_check.py): floor about to be walked on that the depth sensor never saw
                    # as floor (exploring b2 r2 cut a stairwell corner it had never had in view).
                    self.move(Twist())
                    self.step_looked.append(spot)
                    self.record(event="step_look", spot=[round(v, 3) for v in spot], pose=pose,
                                decision=decision("step_look", "floor about to be walked on was never seen: look first",
                                                  spot=[round(v, 3) for v in spot]))
                    looked_at = time.monotonic()
                    seen = self.glance_at(spot, pose)
                    progress.pause(time.monotonic() - looked_at)
                    if seen.get("status") != "drop" and not self.floor_seen_at(spot):
                        self.blocked.append(tuple(spot))    # still not seen as floor: not walked on (an obstacle point)
                    path = None
                    continue
            reflex = guards.reflex_stop(tw.vx, self._block, near, self.reflex_ahead_m, self.emergency_mm, self.reflex_half_w_m)
            if reflex:
                reflex_stops += 1
                self.move(Twist())
                gv = self._newest_view()       # the newest frame with its pose: the newest placed one while the newest still waits (its block and echo set the stop, not its geometry)
                seen = self.range.obstacle_points(gv.frame, gv.state) if gv is not None and gv.ok and self._is_placed(gv) else []
                self._remember(seen, (gv.pose or pose) if seen else pose)       # placed with the frame's pose; with no placed frame at all the pose-free branch below
                if not seen:   # no geometry (no state yet): the nearest return straight ahead
                    ahead = near / 1000.0
                    self.blocked.append((pose[0] + ahead * math.cos(pose[2]), pose[1] + ahead * math.sin(pose[2])))
                self.record(event="reflex_stop", nearest_mm=near, block_m=self._block, pose=pose, decision=reflex)
                self.survey()
                # Face the path before walking again: the reflex watches straight ahead, the path may bend past what
                # stopped it (exploring b3 r2: the cabinet's corner 0.11 m to the side of the heading, the path clear
                # past it, plan kept and reflex stop again 28 times). With the plan kept, the follower turns on the spot
                # to the lookahead first (follow.step's turn, within TURN_DONE_RAD) and the reflex then looks the way
                # the duck will walk; a path really blocked is replanned as before.
                st.turning, st.turn_started, st.check_t = True, time.monotonic(), None
                path = None
                continue
            seen = stuck.update(now, tw.vx > 0.05, pose[:2])
            if seen:
                # walking asked, the belief going nowhere (nav/stuck.py; challenge 16's first build stalled 15 s at a bar
                # before the stall rule spoke): stop, and remember something just ahead, so the next plan goes elsewhere
                self.move(Twist())
                ahead = 0.20     # beyond the lethal ring, so the duck's own cell stays out of the point's lethal ring
                self.blocked.append((pose[0] + ahead * math.cos(pose[2]), pose[1] + ahead * math.sin(pose[2])))
                self.record(event="stuck", pose=pose, **seen,
                            decision=decision("stuck", "walking without getting anywhere", **seen,
                                              window_s=self.loco.stuck.window_s, moved_max_m=self.loco.stuck.moved_max_m))
                self.anomaly("stuck", f"walking for {seen['seconds']:.1f} s, the belief moved {seen['moved_m']:.3f} m",
                             margin=self.loco.stuck.moved_max_m - seen["moved_m"], duration_s=seen["seconds"],
                             values={**seen, "window_s": self.loco.stuck.window_s, "moved_max_m": self.loco.stuck.moved_max_m})
                return {"status": "stalled", "why": "stuck: walking without moving", "time_s": round(now - start, 1),
                        **seen}
            hit = self._sweep_hit(tw, pose, guard_extra)
            if hit:
                # what the reflex stop does (above): stop, record, look again (survey: a stand with a fix), face the path, plan again. Not
                # what it does with the frame (the point is in the memory already) or its count; and the path followed is dropped
                # with `path`: keep_current reads only the waypoints past the lookahead, which lie beyond the point, so the plan was
                # kept and the same walk flagged again (429 stops in 1.2 s in tests/test_sweep_guard.py before this)
                sweep_stops += 1
                self.move(Twist())
                self.record(event="sweep_guard", pose=pose, point=[round(v, 3) for v in hit["point"]], now_m=round(hit["now_m"], 3),
                            swept_m=round(hit["swept_m"], 3), at_s=round(hit["at_s"], 2), vx=tw.vx, vyaw=round(tw.vyaw, 3),
                            reach_m=self.fp.reach_m, horizon_s=SWEEP_HORIZON_S, stops=sweep_stops,
                            decision=decision("sweep_guard", "the walk closes on a remembered point within the walking reach",
                                              now_m=round(hit["now_m"], 3), swept_m=round(hit["swept_m"], 3), reach_m=self.fp.reach_m,
                                              horizon_s=SWEEP_HORIZON_S, vx=tw.vx, vyaw=round(tw.vyaw, 3), stops=sweep_stops))
                self.survey()
                st.turning, st.turn_started, st.check_t = True, time.monotonic(), None
                path = following = None
                continue
            self.move(tw, nearest_mm=near, turning=st.turning, **self._local_record(fw, lc))
            if int(now / 1.0) != int((now - TICK_S) / 1.0):
                self.fix()
            time.sleep(max(0.0, TICK_S - (time.monotonic() - now)))
        self.move(Twist())
        return {"status": "timeout", "time_s": timeout_s, "reflex_stops": reflex_stops,
                "pose": [round(v, 3) for v in self.localisation.pose()]}

    def enable_objects(self, camera, kinds: dict, costs: bool = False, semantic: SemanticMap | None = None,
                       area_at=None, relocalise: bool = True) -> None:
        """Objects (RFC-0016): every camera period, what the camera recognises joins the semantic map, placed with the
        belief taken right before the camera's look (a socket call apart: under the camera's noise); a
        "semantic" event when an object is new or confirmed, a "room" event when the room the objects say the duck is in
        changes (mapd's last grid decides what is in sight). costs: the confirmed objects' parts join the cost map too
        (semantic_points) — off by default: the depth sensor already sees them, and a drifted copy beside the fresh
        points closed passages and fed "no room to turn" (the advisor's review; RFC-0016 §5, to be measured)."""
        if self.limits is None or self.localisation.landmarks is None:
            raise ValueError("this robot's plugins give no limits or landmark numbers for objects: a robot with no camera keeps none")
        self.semantic = semantic if semantic is not None else SemanticMap(kinds, limits=self.limits)     # a site's map, or a fresh one
        self.object_costs = costs
        self.semantic.limits = self.limits       # a site's map was built before this navigator knew its robot
        self.reloc = Relocaliser(self.semantic, numbers=self.localisation.landmarks)
        if semantic is not None:
            self.semantic.anchor_landmarks()      # a site's landmarks, where they were kept: the run's belief is checked against them
        period = camera.cfg["period_s"]

        def watch():
            said = set()
            while not self._closing.wait(period):
                try:
                    look()
                except Exception as e:  # noqa: BLE001 - the camera must not stop the run, nor stop looking; each failure said once
                    why = f"{type(e).__name__}: {e}"
                    if why not in said:
                        said.add(why)
                        self.record(event="camera_failed", why=why)
                        self.anomaly("camera_failed", f"the camera's look failed: {why}", values={"why": why, "period_s": period})

        recorded = {"t": 0.0, "at": {}}       # the last objects snapshot: when, and where each object was then

        def look():
            pose = self.localisation.pose()
            if pose is None or (self.frames_on and self.loc.memory_pending()):
                return           # (pending: the memory is not yet in the belief's frame, the navigator's thread moves it)
            found = camera.detect()      # (a CameraClient: the host's camera, RFC-0021 step 6)
            # every look, what it recognised, relative to the duck: a "sighting" (RFC-0016 rev. 3; the Observatory's eye
            # view and video, ADR-0019), with each recogniser's evidence when it has any (a real camera's frame and box)
            self.record(event="sighting", pose=[round(v, 4) for v in pose], hfov_deg=camera.cfg["hfov_deg"],
                        range_m=camera.cfg["range_m"],
                        seen=[{"kind": d.kind, "x": round(d.x, 3), "y": round(d.y, 3), "radius": d.radius,
                               "z0": round(d.z0, 3), "z1": round(d.z1, 3), "range_m": round(d.range_m, 3),
                               "confidence": d.confidence, "source": d.source,
                               **({"evidence": d.evidence} if d.evidence else {})} for d in found])
            now = time.monotonic() - self._t0
            fixed = self.reloc.observe(found, pose, now) if relocalise else None
            if fixed and fixed["status"] == "corrected":
                step = self.localisation.nudge(fixed["dx"], fixed["dy"])
                fixed["step"] = [round(v, 3) for v in step]
                fixed["offset"] = [round(v, 3) for v in self.loc.offset]
                pose = self.localisation.pose() or pose
            if fixed:
                self.record(event="relocalise", **fixed, pose=[round(v, 4) for v in pose],
                            decision=decision("relocalise", fixed.get("why") or
                                              f"landmarks {fixed['landmarks']} place the duck {fixed['median']} m off: "
                                              f"belief moved {fixed.get('step')}", **{k: v for k, v in fixed.items()
                                                                                      if k in ("n", "median", "spread_m")}))
                if fixed["status"] == "refused":
                    lm = self.localisation.landmarks
                    self.anomaly("reloc_refused", f"{fixed['n']} landmark sightings in {lm.window_s:g} s disagree by {fixed['spread_m']:.2f} m "
                                 f"(limit {lm.spread_m}); no correction", margin=fixed["spread_m"] - lm.spread_m,
                                 values={"n": fixed["n"], "spread_m": fixed["spread_m"], "median": fixed["median"], "landmarks": fixed["landmarks"],
                                         "limit_m": lm.spread_m, "window_s": lm.window_s, "min_n": lm.min_n})
            closed = self._probe_closure(found, pose, now) if relocalise else False
            if self.frames_on and ((fixed and fixed["status"] == "corrected") or closed):
                return           # the objects are in the old frame until the navigator's thread moves them: this look is not placed
            with self._sem_lock:
                changes = self.semantic.integrate(found, pose, now)
                forgot = self.semantic.forget(pose, camera.cfg["hfov_deg"], camera.cfg["range_m"], self._map_raw, now)
                changes += forgot
                guess, votes = self.semantic.area_type_at(pose, self._map_raw)
                moved = any(math.dist((o.x, o.y), recorded["at"].get(o.oid, (math.inf, math.inf))) > SNAPSHOT_MOVED_M
                            for o in self.semantic.objects)
                due = changes or (moved and now - recorded["t"] >= SNAPSHOT_S)
                objects = [o.summary() for o in self.semantic.objects] if due else None
                if due:
                    recorded["t"], recorded["at"] = now, {o.oid: (o.x, o.y) for o in self.semantic.objects}
            if due:
                # the whole map when an object is new or confirmed, and every SNAPSHOT_S while any moved (they follow
                # the belief's drift): the Observatory then draws where they are, not where they were first seen
                self.record(event="semantic", changes=[[c, o.oid] for c, o in changes], objects=objects)
            for c, o in forgot:
                self.record(event="forget", id=o.oid, kind=o.kind, change=c, misses=o.misses, pinned=o.pinned,
                            decision=decision("forget", f"{o.kind} {o.oid} {c}: expected in view and not seen "
                                              f"{o.misses} looks in a row", pose=[round(v, 3) for v in pose]))
            if guess != self.room:
                # the area type the objects near suggest: information, never an area (the operator's, site.Area)
                self.room = guess
                self.record(event="area_type", type=guess, votes=votes,
                            decision=decision("area_type", f"the objects near look like: {guess}", votes=votes))
            if area_at is not None:
                # which of the operator's areas the duck is in: its pose inside an outline (geometry), and whether the
                # objects' guess agrees — a disagreement says the pose is likely wrong (RFC-0016 rev. 3)
                area = area_at(pose[:2])
                aid = area.aid if area else None
                agrees = None if area is None or area.type is None or guess is None else area.type == guess
                if aid != self.area or agrees != self.area_agrees:
                    self.area, self.area_agrees = aid, agrees
                    self.record(event="area", id=aid, name=area.name if area else None, type=area.type if area else None,
                                guess=guess, agrees=agrees,
                                decision=decision("area", f"in {area.name if area else 'no area'}"
                                                  + ("" if agrees is not False else f", but the objects look {guess}"),
                                                  agrees=agrees))

        threading.Thread(target=watch, daemon=True).start()

    object_costs = False

    def semantic_points(self) -> list:
        """The semantic cost layer's points; none unless enable_objects(costs=True): every grid the brain builds is
        then the one it built before objects existed."""
        if self.semantic is None or not self.object_costs:
            return list(self.keepout)
        seen = list(self.blocked)
        with self._sem_lock:
            return list(self.keepout) + self.semantic.blocking_points(seen=seen)     # only where the depth sensor has no points

    def close(self) -> None:
        self._closing.set()
        try:
            self.move(Twist())
        except LeaseLost:
            pass                  # the gate stopped the robot when the lease ended
        if self.client:
            try:
                self.robot.call("gate.release")
            except (LeaseLost, RuntimeError, OSError):
                pass
        self.state.close()
        self.range.close()
