"""The truth added to a run by the process that has it (RFC-0021 step 2): a payload writes its run without the simulator's
truth, and the runner, which reads the truth itself, writes the official run. A format 2 tick holds its truth inside it
(wire.TICK_PARTS) and a run has one writer (mcapio.Recorder's lock), so the runner does not add to the payload's run: it
follows it (mcapio.Follower, live or finished) and copies every record into a run of its own, putting into each tick the
truth sample nearest it in wall-clock time (the row's `wall_ns`, kept in the tick's raw), and writing the map <- world
epoch the payload's writer could not (adapters/duck.py writes it from the first tick with a truth; so does this).

    log = TruthLog()                     # filled by the runner's sampler: log.add(wall_ns, [x, y, yaw], z, quat, sim_time, t=run seconds)
    copy = TruthCopy(payload_run_dir, official_run_dir, key, log.nearest)
    while running: copy.pump()           # live: the Observatory follows the official run, truth about a poll late
    copy.add(copy.last_t, "event", {...})  # the runner's own records (the verdict)
    copy.add_ahead(copy.run_time(sample_t), "event", {...})   # one at the time of a truth sample, which the copy may not have reached
    copy.truth_ended(log.last_ns)        # the sampler stopped (at the verdict): a tick past it is after the truth, not a gap in it
    copy.finish("passed")

A tick with no sample within `max_gap_ns` keeps no truth and is counted (`unpaired`): the Observatory draws a tick with no
truth as it does on a real robot. Once the runner says the truth ended, a tick past its last sample by more than the gap is
counted apart (`after_truth`): the navigator's last tick, written as it is closed after the verdict, is not a gap in the truth. The payload's own `end` is not copied (its writer cannot know the course's verdict);
`finish` writes the runner's. Nothing here knows a robot or a simulator: a truth is a pose by wall-clock time."""

import bisect
import json
import math
import uuid
from pathlib import Path

from runfile.mcapio import Follower, Recorder
from runfile.se2 import compose, inverse

MAX_GAP_NS = 100_000_000       # a sample farther than this from a tick is not that tick's truth (0.1 s: 2 cm at 0.2 m/s)


class TruthLog:
    """The truth samples, (wall_ns, pose [x, y, yaw], z, quat [w, x, y, z]) in wall-clock order, looked up by nearest."""

    def __init__(self, path: Path | None = None):
        self.ns, self.samples = [], []
        self._fh = open(path, "a") if path else None      # every sample also as a line of JSON: the audit trail, the offline input

    def add(self, wall_ns: int, pose, z: float | None = None, quat=None, sim_time: float | None = None, joints=None,
            touches=None, t: float | None = None) -> None:
        if self.ns and wall_ns < self.ns[-1]:
            raise ValueError(f"truth sample at {wall_ns} before the last one at {self.ns[-1]}")
        s = {"wall_ns": int(wall_ns), "pose": [round(v, 4) for v in pose[:3]],
             "z": None if z is None else round(z, 4), "quat": None if quat is None else [round(v, 6) for v in quat]}
        if t is not None:               # seconds since the runner's sampler started: the clock the evaluator and the contact source time by
            s["t"] = round(t, 3)
        if sim_time is not None:        # the simulator's own time beside the wall clock's (ADR-0020 decision 3)
            s["sim_time"] = round(sim_time, 4)
        if joints is not None:          # the body's joint positions (simhost Sample.joints): what a contact check poses the model with
            s["joints"] = [round(v, 4) for v in joints]
        if touches:                     # the simulator's own touches since the sample before (simhost Sample.touches), floors left out
            s["touches"] = list(touches)
        self.ns.append(s["wall_ns"])
        self.samples.append(s)
        if self._fh:
            self._fh.write(json.dumps(s) + "\n")
            self._fh.flush()

    @property
    def last_ns(self) -> int | None:
        return self.ns[-1] if self.ns else None

    @classmethod
    def load(cls, path: Path) -> "TruthLog":
        log = cls()
        for line in Path(path).read_text().splitlines():
            if line.strip():
                s = json.loads(line)
                log.add(s["wall_ns"], s["pose"], s.get("z"), s.get("quat"), s.get("sim_time"), s.get("joints"), s.get("touches"), s.get("t"))
        return log

    def nearest(self, wall_ns: int, max_gap_ns: int = MAX_GAP_NS) -> dict | None:
        i = bisect.bisect_left(self.ns, wall_ns)
        best = min((j for j in (i - 1, i) if 0 <= j < len(self.ns)), key=lambda j: abs(self.ns[j] - wall_ns), default=None)
        if best is None or abs(self.ns[best] - wall_ns) > max_gap_ns:
            return None
        return self.samples[best]

    def close(self) -> None:
        if self._fh:
            self._fh.close()


class TruthCopy:
    def __init__(self, src_dir: Path, dst_dir: Path, key: str, truth, reset_per_goal: bool = False,
                 max_gap_ns: int = MAX_GAP_NS, run: dict | None = None):
        """`truth(wall_ns, max_gap_ns)` -> a TruthLog sample or None. `reset_per_goal`: every goal starts on a reset simulator
        with its own map (an evaluation), so each segment's first tick with a truth gets its own epoch, as DuckLog does.
        `run`: fields of the official run's record that are the runner's, not the payload's (its `kind`)."""
        self.src, self.dst, self.key, self.truth = Path(src_dir), Path(dst_dir), key, truth
        self.run_fields = dict(run or {})
        self.reset_per_goal, self.max_gap_ns = reset_per_goal, max_gap_ns
        self.follower = Follower(self.src, keep_raw=True)
        self.rec = None
        self.fresh = True            # the next tick with a truth opens a map <- world epoch
        self.src_end = None          # the payload's own end record, not copied
        self.ticks = self.paired = self.unpaired = self.after_truth = 0
        self.truth_end_ns = None     # the truth's last sample once the runner said it ended (truth_ended)
        self.max_gap_seen_ns = 0
        self.max_gap_t = None          # the run time of the tick paired with the farthest sample
        self.offset = 0.0            # added to the current source's times (0 for the first source)
        self._seg_next = 0           # the official run's segments are numbered as they are written, across sources
        self._held = None            # a segment with no goal, written only if the run goes on in the same source or ends
        self._ahead = []             # the runner's records at a time the copy has not reached yet: (t, kind, payload), in time order
        self.sampler_to_run = None   # the run's time less the sampler's, from the last tick paired with a sample that has a `t` (s)
        self.sources = 1

    @property
    def last_t(self) -> float:
        return self.rec.last_t if self.rec else 0.0

    def next_source(self, src_dir: Path) -> None:
        """Copy the next payload run into the same official run, after the one before (an evaluation: a reset simulator and
        a new payload per goal). Its times follow the last record by a second, as DuckLog leaves a second between goals;
        its segments are numbered on from the last; its first tick with a truth opens a new map <- world epoch."""
        self.pump()
        if self.rec is None:
            raise ValueError(f"{self.src}: no run copied before the next source")
        # A payload's run ends with a short segment of its own, no goal in it (what it logs while it stops); in one run
        # across goals those records were the next goal's. It is dropped when a next goal follows, kept at the very end.
        self._held = None
        self.src, self.follower = Path(src_dir), Follower(Path(src_dir), keep_raw=True)
        self.offset, self.fresh = self.rec.last_t + 1.0, True
        self.sources += 1

    def truth_ended(self, last_ns: int | None) -> None:
        """The truth's source stopped: `last_ns` is its last sample's wall clock. None (it took none) changes nothing: a run with no
        truth at all has every tick unpaired."""
        self.truth_end_ns = last_ns

    def _segment(self, t: float, p: dict) -> None:
        self.rec.add(t, "segment", dict(p, index=self._seg_next))
        self._seg_next += 1
        if self.reset_per_goal:
            self.fresh = True

    def pump(self) -> int:
        """Copy what the payload has written since the last call; the number of records copied."""
        n = 0
        for t, kind, p in self.follower.poll():
            if kind == "run":
                if self.rec is None:
                    self.rec = Recorder(self.dst, {**p, **self.run_fields, "official": True, "key": self.key, "uuid": str(uuid.uuid4())})
                elif self.sources == 1:
                    raise ValueError(f"{self.src}: a second run record")
                continue                 # a later source's own run record: the official run has its own
            if self.rec is None:
                raise ValueError(f"{self.src}: a {kind} record before the run record")
            if kind == "end":
                self.src_end = p
                continue
            t += self.offset
            if self._held is not None:   # a segment with no goal that was not the run's last: written as it came, before what was held ahead of it
                self._flush_ahead(self._held[0])
                self._segment(*self._held)
                self._held = None
            self._flush_ahead(t)
            if kind == "segment":
                p = dict(p, **{k: round(p[k] + self.offset, 6) for k in ("t_start", "t_end")
                               if isinstance(p.get(k), (int, float))})
                if p.get("outcome") is None:
                    self._held = (t, p)
                else:
                    self._segment(t, p)
                n += 1
                continue
            if kind == "tick":
                self._pair(t, p)
            self.rec.add(t, kind, p)
            n += 1
        errors = self.follower.take_errors()
        if errors:
            raise ValueError(f"{self.src}: records that are not what they say: {errors[:3]}")
        return n

    def _pair(self, t: float, p: dict) -> None:
        self.ticks += 1
        wall = (p.get("raw") or {}).get("wall_ns")
        s = self.truth(wall, self.max_gap_ns) if isinstance(wall, int) else None
        if s is None:
            if self.truth_end_ns is not None and isinstance(wall, int) and wall > self.truth_end_ns + self.max_gap_ns:
                self.after_truth += 1
            else:
                self.unpaired += 1
            return
        self.paired += 1
        if abs(s["wall_ns"] - wall) > self.max_gap_seen_ns:
            self.max_gap_seen_ns, self.max_gap_t = abs(s["wall_ns"] - wall), round(t, 3)
        if s.get("t") is not None:
            self.sampler_to_run = t - (s["t"] + (wall - s["wall_ns"]) / 1e9)
        p["truth"] = list(s["pose"])
        if s.get("z") is not None and s.get("quat") is not None:
            p["truth_3d"] = {"z": s["z"], "quat": list(s["quat"])}
        if self.fresh:
            m2w = compose(tuple(p["truth"]), inverse(tuple(p["belief"])))
            self.rec.add(t, "epoch", {"map_to_world": [round(v, 5) for v in m2w]})
            self.fresh = False

    def add(self, t: float, kind: str, payload: dict) -> None:
        """The runner's own record (an invariant, the verdict), at `t` or the run's last time if that is later."""
        self.rec.add(max(t, self.rec.last_t), kind, payload)

    def run_time(self, sampler_t: float) -> float | None:
        """The run's time of a moment on the sampler's clock (a truth sample's `t`, which the evaluator and the contact source time by): the
        two clocks start apart, by about 0.1 s in the records, and run at one rate. None before a tick has been paired with a timed sample."""
        return None if self.sampler_to_run is None else sampler_t + self.sampler_to_run

    def add_ahead(self, t: float, kind: str, payload: dict) -> None:
        """The runner's record at run time `t`, which may be later than the last record copied: it is held until the copy passes `t`, so the
        file stays in time order (a record written ahead of a tick still to be copied would make that tick go back, and the reader drops it)."""
        if t <= self.rec.last_t and not self._ahead:
            self.add(t, kind, payload)
        else:
            self._ahead.append((max(t, self._ahead[-1][0] if self._ahead else t), kind, payload))

    def _flush_ahead(self, t: float) -> None:
        while self._ahead and self._ahead[0][0] <= t:
            self.add(*self._ahead.pop(0))

    def finish(self, verdict: str | None = None) -> Path:
        """What the payload wrote last, then the end (the runner's verdict, else the payload's), then the run compacted."""
        self.pump()
        if self.rec is None:
            raise ValueError(f"{self.src}: no run to copy")
        if self._held is not None:       # the last source's own last segment: the run's last, kept, after what was held for before it
            self._flush_ahead(self._held[0])
            self._segment(*self._held)
            self._held = None
        self._flush_ahead(math.inf)
        end = dict(self.src_end or {"verdict": "ended"})
        if verdict is not None:
            end["verdict"] = verdict
        end["truth_copy"] = self.stats()          # its integrity, in the run file as well as the result (ADR-0033)
        self.rec.add(self.rec.last_t, "end", end)
        return self.rec.close()

    def stats(self) -> dict:
        return {"ticks": self.ticks, "paired": self.paired, "unpaired": self.unpaired, "after_truth": self.after_truth,
                "max_gap_ms": round(self.max_gap_seen_ns / 1e6, 1), "max_gap_t": self.max_gap_t}
