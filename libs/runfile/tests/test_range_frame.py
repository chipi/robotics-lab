"""The range frame (RFC-0038 step 9c): a 1-D range sensor's frame is a record of the run format, one message, written, checked and read like a depth frame
but with its own kind. A run's format stays 2 (ADR-0034 decision 3: a new record kind changes no field of an old one); a run with no range frame has no
`sensors.range` stream and reads as before.
Run: cd libs/runfile && uv run python tests/test_range_frame.py"""

import atexit
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import keys, mcapio, validate, wire
from runfile.store import build

check = Checks("RANGE FRAME")
tmp = Path(tempfile.mkdtemp(prefix="range-frame-"))
atexit.register(shutil.rmtree, tmp, True)

ROBOT = {"name": "nxt", "radius": 0.10, "height": 0.12}
FRAMES = [
    (1.0, "range_frame", {"range_m": 0.42, "frame_t_ns": 5_000_000_000, "seq": 3, "state_t_ns": 5_001_000_000, "pair_dt_ms": 1.0, "t_src": 1.0,
                          "pose": [0.1, 0.0, 0.0],
                          "derived": {"points": [[0.52, 0.0, 0.0, "o"]], "drop_points": [], "block_m": 0.52}}),
    (1.1, "range_frame", {"range_m": None, "frame_t_ns": 5_100_000_000, "seq": 4, "t_src": 1.1}),
]


def written(name: str, records: list) -> Path:
    key = keys.make_key("nxt", "unmapped", name)
    return mcapio.write(keys.run_dir(tmp, key), mcapio.new_run(key, dict(ROBOT), "unmapped", "goal-run", 1_700_000_000_000_000_000), records)


run = written("with-ranges", FRAMES + [(1.2, "end", {"verdict": "reached"})])
back = mcapio.read(run.parent, keep_raw=True)
got = [r for r in back if r[1] == "range_frame"]
check("both range frames are written and read back, in order, as the writer gave them (keep_raw: with t_src and derived)",
      [(round(t, 3), p) for t, _, p in got] == [(t, p) for t, _, p in FRAMES], got)
check("a nothing-in-range frame keeps range_m as None, not zero and not missing", got and got[1][2]["range_m"] is None and "range_m" in got[1][2])
view = [r for r in mcapio.read(run.parent) if r[1] == "range_frame"]
check("the pages' view (no keep_raw) leaves out t_src and derived, as a depth frame's", view and "t_src" not in view[0][2] and "derived" not in view[0][2], view)
check("the run's format is still 2", back[0][2]["format"] == 2 == mcapio.FORMAT)

d = build(mcapio.read(run.parent))
check("the run is built with no reject, its range frames kept in order in `ranges`",
      d.run["rejects"] == 0 and [f["seq"] for f in d.ranges] == [3, 4] and d.counts["range"] == 2, (d.run["rejects"], d.run["first_error"]))
rng = next((s for s in d.run["streams"] if s["id"] == "sensors.range"), None)
check("the run lists a sensors.range stream with its two frames", rng is not None and rng["count"] == 2 and not rng["missing"], rng)
check("the range frames did not move the run's span (a frame is not the robot's pose)", d.run["t1"] == d.run["t0"] == 0.0, (d.run["t0"], d.run["t1"]))

plain = build(mcapio.read(written("without", [(1.0, "end", {"verdict": "reached"})]).parent))
check("a run with no range frame has no sensors.range stream, and no more streams than it had before",
      not any(s["id"] == "sensors.range" for s in plain.run["streams"]) and plain.ranges == [], [s["id"] for s in plain.run["streams"]])

bad = {"range_m": -0.1, "frame_t_ns": 1}, {"range_m": 0.3}, {"range_m": 0.3, "frame_t_ns": 1.5}, {"range_m": "far", "frame_t_ns": 1}, \
    {"range_m": 0.3, "frame_t_ns": 1, "seq": "x"}, {"range_m": 0.3, "frame_t_ns": 1, "pose": [0.0, 0.0]}, {"range_m": float("nan"), "frame_t_ns": 1}, \
    {"range_m": 0.3, "frame_t_ns": True}
for p in bad:
    check(f"the validator refuses {p}", validate.check(1.0, "range_frame", p, 0.0) is not None)
check("the validator accepts a frame with only range_m and frame_t_ns", validate.check(1.0, "range_frame", {"range_m": 0.3, "frame_t_ns": 1}, 0.0) is None)
check("... and the derived points of a depth frame's shape", validate.check(1.0, "range_frame", FRAMES[0][2], 0.0) is None)

rej = build([(0.0, "run", mcapio.new_run("nxt/unmapped/rej", dict(ROBOT), "unmapped", "goal-run", 1_700_000_000_000_000_000)),
             (1.0, "range_frame", {"range_m": -1.0, "frame_t_ns": 1})])
check("a bad frame in a run is skipped and counted as a reject, the first one's reason kept", rej.run["rejects"] == 1 and rej.ranges == []
      and "range_frame at t=1.0" in (rej.run["first_error"] or ""), rej.run["first_error"])

check("the kind is in the wire's list and has a channel and a schema", "range_frame" in wire.KINDS and wire.CHANNELS["/miniview/range_frame"] == "miniview.range_frame")
try:
    wire.to_messages(1.0, "range_frames", {}, 0)
    unknown = False
except ValueError:
    unknown = True
check("a kind that is not one (a misspelt range_frames) is still refused by the writer", unknown)

check.done()
