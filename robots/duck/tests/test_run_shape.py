"""The duck's run file is unchanged by the robot-neutral run writer (RFC-0038 step 9c, the row's proof): four goal runs of the scenario harness
(navsim: a reach, a doorway, a goal held off by a remembered drop, a stuck robot), each with a depth frame and signals before and after, are
written through duck_lab.nav.runlog.RunLog to a temporary folder and read back; the digest of each run's records (the run record, with its
robot, writer and declared signals, every tick, event, segment, depth frame and signals record) is the one the duck's own RunLog wrote
before the move to navcore.runlog, pinned here. The uuid and the start time are fixed; nothing else is normalised. No range frame is in a
duck run. No simulator. Run: cd robots/duck && uv run python tests/test_run_shape.py"""

import hashlib
import json
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

from runfile import mcapio

from navsim import build, summary
from duck_lab.nav.runlog import RunLog

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


counter = iter(range(1, 1000))
uuid.uuid4 = lambda: uuid.UUID(int=next(counter))           # the run record's uuid: fixed, the only random field

START_NS = 1_700_000_000_000_000_000
DOOR = [(1.9, 2.05, 0.0, 2.3), (1.9, 2.05, 2.7, 5.0)]
SCENARIOS = {
    "reach": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40),
    "doorway": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=60, walls=DOOR),
    "held_off": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=40, drops=[(3.2, 2.5)]),
    "stuck": dict(goal=(3.0, 2.5), pose=(1.0, 2.5, 0.0), timeout=30, speed=0.0),
}
FRAME = {"rows": 2, "cols": 2, "distance_mm": [400, 410, 0, 1200], "status": [0, 0, 255, 0], "frame_t_ns": 5_000_000_000, "seq": 3,
         "state_t_ns": 5_001_000_000, "pair_dt_ms": 1.0, "pose": [1.0, 2.5, 0.0],
         "derived": {"points": [[1.4, 2.5, 0.0, "f"], [1.5, 2.6, 0.1, "o"]], "drop_points": [[0.4, 0.0, 0.2]], "block_m": 0.4}}
# the digests of the records of each run, as the duck's own RunLog (before step 9c) wrote them
PINNED = {
    "reach": (84, "2a9d72a1dc93f511057e077ba4ea5abe1232e51ad6424e8cb2c11ab720bd10dc"),
    "doorway": (103, "97b62b276aa3387117230e8591df3f7407302cfd2487ad381fd8b08b67b5d811"),
    "held_off": (94, "5207917b1e446b0babf63b88ea16f0c8b41da9964a4b1dfe69f674547e6c993c"),
    "stuck": (46, "1790247025a49c4520b88f795ee9a7cdfbf1b3830ee2f3683917f55d45ace591"),
}

tmp = Path(tempfile.mkdtemp(prefix="duck-run-shape-"))
try:
    for name, spec in SCENARIOS.items():
        spec = dict(spec)
        goal, pose, timeout = spec.pop("goal"), spec.pop("pose"), spec.pop("timeout")
        clock, sim, nav = build(pose, **spec)
        rl = RunLog(tmp, "apartment", name, "goal-run", None, started_at_ns=START_NS, goal_run={"id": 7, "name": name, "kind": "point", "robot": "duck"})
        nav.runlog, nav._sid = rl, rl.new_session()
        rl.frame(nav._sid, 0.5, dict(FRAME))
        rl.signals(nav._sid, 0.6, {"pitch_deg": 1.5, "nearest_mm": 400.0, "joint_left_knee": 0.25, "turning": 0.0})
        nav.go_to(goal, timeout)
        rl.frame(nav._sid, 9.0, dict(FRAME, seq=4, frame_t_ns=6_000_000_000))
        rl.signals(nav._sid, 9.1, {"pitch_deg": -2.0, "room_m": 1.5})
        run = rl.finish()
        recs = mcapio.read(run.parent, keep_raw=True)
        kinds = {r[1] for r in recs}
        got = (len(recs), hashlib.sha256(json.dumps(recs, sort_keys=True, default=str).encode()).hexdigest())
        check(f"{name}: the run's records are the ones the duck's own writer made before the move (count and digest)", got == PINNED[name], (got, PINNED[name]))
        check(f"{name}: the run is the duck's: key duck/apartment/{name}, robot duck, writer duck-lab, depth frames, signals, no range frame",
              rl.key == f"duck/apartment/{name}" and recs[0][2]["robot"]["name"] == "duck" and recs[0][2]["writer"]["program"] == "duck-lab"
              and {"depth_frame", "signals", "tick", "end"} <= kinds and "range_frame" not in kinds, sorted(kinds))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("DUCK RUN SHAPE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
