"""A slow disk is not a robot gone (RFC-0014 section 3.3.1: online is the age of the robot's last answer). The robot's state is read on
its own thread, so a store write that takes seconds (a stalled commit, here a sleep in `Store.execute`) on the tick that drives a run,
or on a request that holds the robot's lock, does not make a robot that answers read offline. Real threads, the fake robot, a store on disk.
Run: cd apps/mission-control && uv run python tests/test_tick_stall.py"""

import tempfile
import threading
import time
from pathlib import Path

from common import check, finish, robot_file

from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

STALL_S = 2.5
FILE = robot_file(online_after_s=1.0, rates={"state_hz": 10.0, "map_hz": 1.0, "max_state_hz": 10.0})
POINT = {"kind": "point", "params": {"x": 2.0, "y": 0.0}}


def offline_seen(mc, until, every=0.05):
    """Whether the robot read offline at any look until `until()` is true."""
    seen = False
    while not until():
        seen = seen or not mc.robots["fake-1"].online()
        time.sleep(every)
    return seen


def stalling(store, needle, release, entered):
    """The store's `execute` made slow for one statement that contains `needle`: it waits for `release`, as a commit on a stalled disk does."""
    real = store.execute
    state = {"done": False}

    def execute(sql, args=()):
        if needle in sql and not state["done"]:
            state["done"] = True
            entered.set()
            release.wait(STALL_S)
        return real(sql, args)

    store.execute = execute


def boot():
    tmp = Path(tempfile.mkdtemp(prefix="mc-stall-"))
    mc = MissionControl([RobotConfig(FILE)], state_dir=tmp, clock=time.monotonic, wall=time.time)
    mc.start()
    t_end = time.monotonic() + 5
    while not mc.robots["fake-1"].online() and time.monotonic() < t_end:
        time.sleep(0.02)
    return mc


# a run's progress is written by the tick that drives it, with the robot's lock held
mc = boot()
entered, release = threading.Event(), threading.Event()
stalling(mc.store, "SET progress", release, entered)
run = mc.run_adhoc({"goal": POINT, "robots": ["fake-1"]})
check("the run's progress write stalls on the tick thread", entered.wait(5), run["state"])
t0 = time.monotonic() + STALL_S
seen = offline_seen(mc, lambda: time.monotonic() > t0)
check("a progress write that takes seconds does not make the robot offline", seen is False, seen)
release.set()
mc.close()

# a run's start writes its record with the robot's lock held, on the request's thread
mc = boot()
entered, release = threading.Event(), threading.Event()
stalling(mc.store, "INSERT INTO goal_runs", release, entered)
starter = threading.Thread(target=lambda: mc.run_adhoc({"goal": POINT, "robots": ["fake-1"]}), daemon=True)
starter.start()
check("the start's insert stalls on the request thread", entered.wait(5))
t0 = time.monotonic() + STALL_S
seen = offline_seen(mc, lambda: time.monotonic() > t0)
check("an insert that takes seconds under the robot's lock does not make the robot offline", seen is False, seen)
release.set()
starter.join(10)
mc.close()

# close() waits for its threads against one deadline, not a timeout each: 2N stuck threads do not make it 2N times as long
mc = boot()
hold = threading.Event()
for _ in range(6):
    t = threading.Thread(target=hold.wait, daemon=True)
    t.start()
    mc._threads.append(t)
t0 = time.monotonic()
mc.close()
took = time.monotonic() - t0
hold.set()
check("close joins its threads against one shared deadline", took < 3.5, took)

finish("test_tick_stall")
