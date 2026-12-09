"""The navigator's run as an Observatory run, written while it runs, for any robot (ADR-0014, RFC-0008 step 0, RFC-0038 step 9c, D13).

`RunLog` is the navcore.interfaces.RunWriter the core's navigator is given: it turns what the navigator logs into format 2 records through
runfile's `Recorder`. A row of ticks.jsonl becomes the same records the importer would make (`runfile.adapters.duck.DuckLog`, named for the
robot whose log it first read; the row is the navigator's, not the duck's, so a run written live and the same log imported later are the
same run), and the things ticks.jsonl has no place for are added: every sensor frame (raw, with the state it was paired with and what was
derived) and the robot's named values as signals. ticks.jsonl is still written by the navigator; the format 2 run is the record.

What is the robot's is an argument, not a constant of this module: the robot record (its name is the run key's first part), the signals it
declares, the program that writes the run and the record kind of its sensor's frame ("depth_frame" for an 8 x 8, "range_frame" for a 1-D
range sensor). The duck's are in duck_lab.nav.runlog; a LEGO robot's are `robot_record(name, profile)` and
`declared_signals(imu=False, body_state=False)`.

Three threads write (the navigator's loop, the state stream, the sensor stream), so every write is under one lock, held HOLD_S on the
navigator's clock and written in its time order (a thread's record can come after a later one), and a record from a thread's navigator that
is no longer the current one (an evaluation starts a new navigator per goal) is dropped. A failure to write costs the run, never the
navigation: it is said once on stderr and the log goes quiet.
"""

import heapq
import itertools
import math
import sys
import threading
import time
from pathlib import Path

from runfile import keys
from runfile.adapters.duck import DuckLog
from runfile.mcapio import Recorder, new_run

from navcore import body

# A navigator row reaches the writer up to 1.65 s after a depth frame or signals record with a later time (730 runs,
# docs/wip/STABILIZE-C.md, C2); written as they came, the row took the later time. Each record waits this long on the
# navigator's clock, so the run is written in the navigator's time order; the live page is that much behind.
HOLD_S = 2.0
NOWHERE = Path("/nonexistent/navigator-run")        # no folder of a log: nothing to read start.json or results.json from
DEPTH_FRAME, RANGE_FRAME = "depth_frame", "range_frame"

# What the navigator decides on as it last had it, in each state sample (Navigator._signal_values): the nearest return, the block ahead,
# the room and whether it is turning.
NAVIGATOR_SIGNALS = [
    {"name": "nearest_mm", "kind": "number", "unit": "mm"},
    {"name": "block_m", "kind": "number", "unit": "m"},
    {"name": "room_m", "kind": "number", "unit": "m"},
    {"name": "turning", "kind": "number"},
]
# The IMU per state sample, for a robot whose state carries one.
IMU_SIGNALS = [
    {"name": "pitch_deg", "kind": "number", "unit": "deg"},
    {"name": "roll_deg", "kind": "number", "unit": "deg"},
    {"name": "pitch_rate_dps", "kind": "number", "unit": "deg/s"},
    {"name": "qw", "kind": "number"}, {"name": "qx", "kind": "number"},
    {"name": "qy", "kind": "number"}, {"name": "qz", "kind": "number"},
]


def declared_signals(joints: tuple = (), imu: bool = True, body_state: bool = True) -> list:
    """The signals a robot's run declares: the IMU (`imu`), the navigator's own values, then per joint the measured angle (ADR-0016), and
    with `body_state` the joints' commanded angle, velocity and current and the robot-wide loop, safety and health (navcore.body). A robot
    declares what its state carries; a signal a robot never reports would be a stream that is missing in every run."""
    out = (IMU_SIGNALS if imu else []) + NAVIGATOR_SIGNALS
    out += [{"name": f"joint_{n}", "kind": "number", "unit": "rad"} for n in joints]
    if body_state:
        out += body.joint_signals(joints) + body.SIGNALS
    else:
        # every robot's state carries `move.limited_by` (the robot protocol's move, RFC-0038 3.4; the LEGO connector's stops), and
        # the navigator records it whatever the robot: undeclared, the first moving state ends the run's writing
        out += [s for s in body.SIGNALS if s["name"] == "move_limited_by"]
    return out


def robot_record(name: str, profile) -> dict:
    """The run record's `robot`: its name (the run key's first part) and the footprint the pages draw it by, from the profile."""
    return {"name": name, "radius": profile.footprint.radius_m, "height": profile.footprint.height_m}


class RunLog:
    def __init__(self, data: Path, robot: dict, scene: str, name: str, kind: str, signals: list, writer: dict, out_dir: Path | None = None,
                 evaluation: bool = False, started_at_ns: int | None = None, goal_run: dict | None = None, frame_kind: str = DEPTH_FRAME):
        """Opens the run `<robot name>/<scene>/<name>` in the data folder (WriterBusy if it exists or has a writer, ValueError for a key
        that is not one). `out_dir` is the navigator's own output folder (its results.json says the run was an evaluation's);
        `evaluation`: every goal starts on a reset simulator, with its own map, so each has its epoch; `frame_kind`: the record kind
        of the robot's sensor frames."""
        key = keys.make_key(robot["name"], scene, name)
        run = new_run(key, dict(robot), scene, kind, started_at_ns or time.time_ns(), "writer", signals=signals, writer=writer, goal_run=goal_run)
        self.key = key
        self.dir = keys.run_dir(Path(data), key)
        self.frame_kind = frame_kind
        self._rec = Recorder(self.dir, run)
        self._log = DuckLog(Path(out_dir) if out_dir else NOWHERE, scene)
        self._log.start, self._log.header, self._log.fresh = None, [], True      # this run's own start, from its first pose and truth
        self._log.reset_per_goal = evaluation
        self._lock = threading.Lock()
        self._session = 0
        self._new_session = True              # the current navigator has written nothing yet: its first record opens a segment
        self._held, self._order = [], itertools.count()   # (source time, order, write, from a stream thread), oldest first
        self._newest = self._released = -math.inf
        self.error = None
        self.closed = False

    def new_session(self) -> int:
        """A new navigator starts (an evaluation's next goal): what the one before it still sends is dropped."""
        with self._lock:
            self._release(math.inf)
            self._newest = self._released = -math.inf
            self._session += 1
            self._new_session = True
            return self._session

    def _guard(self, sid: int, ts, fn, thread: bool = False) -> None:
        """Holds the record until the navigator's clock is HOLD_S past it, then writes what is held in time order. One that
        comes later than that is written at once, where the writer's clock has got to (DuckLog counts it in `moved`)."""
        with self._lock:
            if self.closed or self.error or sid != self._session:
                return
            if not isinstance(ts, (int, float)) or ts < self._released:
                self._write(fn, thread)        # before what is held, all of it later than what was written
                return
            heapq.heappush(self._held, (ts, next(self._order), fn, thread))
            self._newest = max(self._newest, ts)
            self._release(self._newest - HOLD_S)

    def _release(self, upto: float) -> None:
        while self._held and self._held[0][0] <= upto and not self.error:
            ts, _, fn, thread = heapq.heappop(self._held)
            self._released = max(self._released, ts)
            self._write(fn, thread)
        if self.error:
            self._held.clear()

    def _write(self, fn, thread: bool) -> None:
        if thread and self._log.reset_per_goal and self._log.boundary and not self._new_session:
            return                             # an evaluation's goal just ended: what its navigator's streams still send is no goal's
        try:
            fn()
            self._new_session = False
        except Exception as e:                 # noqa: BLE001 - the navigator must not stop for its log
            self.error = f"{type(e).__name__}: {e}"
            print(f"Observatory run {self.key}: not written any more ({self.error}); ticks.jsonl goes on", file=sys.stderr)

    def row(self, sid: int, row: dict) -> None:
        """A row as the navigator writes it to ticks.jsonl (with its time and the simulator's truth)."""
        self._guard(sid, row.get("t") if isinstance(row, dict) else None, lambda: [self._rec.add(*r) for r in self._log.feed_row(row)])

    def frame(self, sid: int, ts: float, payload: dict) -> None:
        """A sensor frame record at the navigator's time `ts` (seconds since it started): a depth frame, or a range frame by `frame_kind`
        (the payload's `frame_t_ns` for a 1-D sensor's own clock, the range plugin's `payload()`)."""
        self._guard(sid, ts, lambda: self._rec.add(self._log._time(ts), self.frame_kind, dict(payload, t_src=ts)), thread=True)

    def signals(self, sid: int, ts: float, values: dict) -> None:
        if values:
            self._guard(sid, ts, lambda: self._rec.add(self._log._time(ts), "signals", {"values": values}), thread=True)

    def finish(self) -> Path | None:
        """What is held, the open segment and the verdict, then the run is compacted. Safe to call twice."""
        with self._lock:
            if self.closed:
                return None
            self._release(math.inf)
            self.closed = True
            if self._log.moved:
                print(f"Observatory run {self.key}: {self._log.moved} records came over {HOLD_S} s after a later one and are "
                      "written at its time", file=sys.stderr)
            try:
                for t, kind, p in self._log.finish():
                    self._rec.add(t, kind, p)
                return self._rec.close()
            except Exception as e:             # noqa: BLE001
                self.error = f"{type(e).__name__}: {e}"
                print(f"Observatory run {self.key}: not closed ({self.error}); `observatory repair {self.key}` closes it", file=sys.stderr)
                return None
