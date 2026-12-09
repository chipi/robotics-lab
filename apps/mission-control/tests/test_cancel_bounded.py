"""A cancel answers once the navigator has taken goal.cancel; it does not wait for the run to end (6C, 2026-12-07): the HTTP answer never
depends on the navigator's timing, and the run's end follows by the tick and the event stream.
Run: cd apps/mission-control && uv run python tests/test_cancel_bounded.py"""

import threading
import time

from common import Clock, check, finish, make_mc, robot_file, run_for

from mission_control.duck import DuckNavigatorClient
from mission_control.goals import TERMINAL

# --- the duck's client: goal_cancel sends goal.cancel and returns; it never polls for the run's end
nav = DuckNavigatorClient("127.0.0.1:1")
nav._active = True
calls = []
nav._rpc = lambda method, params=None: calls.append(method) or {}
nav.settle = lambda seconds: calls.append("settle")
nav.goal_cancel()
check("must fail: the duck's goal_cancel sends goal.cancel and does not settle", calls == ["goal.cancel"], calls)

# --- Mission Control: a navigator that took the cancel but has not ended the run yet
clock = Clock()
mc = make_mc(clock, robot_file())
run_for(mc, clock, 0.2)
run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 2.0, "y": 0.0}}, "robots": ["fake-1"]})
rt = mc.robot("fake-1")
real_cancel = rt.navigator.goal_cancel
taken = []
rt.navigator.goal_cancel = lambda: taken.append(clock())         # taken, and the run goes on for now (the navigator ends it at its next tick)
out = mc.cancel_run(run["id"])
check("the cancel was sent to the navigator", len(taken) == 1, taken)
check("must fail: the answer is the run still running, with when the cancel was requested (wall time)",
      out["state"] == "running" and out.get("cancel_requested_at") == clock(), (out["state"], out.get("cancel_requested_at")))
later = mc.get_run(run["id"])
check("must fail: a later read of the run, while it still runs, says the cancel was requested (the page reloads the run on every event)",
      later["state"] == "running" and later.get("cancel_requested_at") == out["cancel_requested_at"], (later["state"], later.get("cancel_requested_at")))
check("and so does the runs list", [r.get("cancel_requested_at") for r in mc.list_runs() if r["id"] == run["id"]] == [out["cancel_requested_at"]])
rt.navigator.goal_cancel = real_cancel
real_cancel()                                                    # the navigator ends the run
run_for(mc, clock, 1.0, until=lambda: mc.get_run(run["id"])["state"] in TERMINAL)
end = mc.get_run(run["id"])
check("the run's end follows by the tick, cancelled", end["state"] == "cancelled", end["state"])
check("an ended run carries no cancel_requested_at", "cancel_requested_at" not in end, end.get("cancel_requested_at"))

# --- a navigator that ends the run at once (the fake): the answer is the end, and carries no 'cancelling'
run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 2.0, "y": 0.0}}, "robots": ["fake-1"]})
out = mc.cancel_run(run["id"])
check("an ended run's answer has no cancel_requested_at", out["state"] == "cancelled" and "cancel_requested_at" not in out, out["state"])

# --- a goal posted while a run's end is being written waits for the robot's lock, and gets the robot: the end state is written
# before rt.active is cleared, so the lock is what makes "the run ended" and "the robot is free" one moment to a client
run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 2.0, "y": 0.0}}, "robots": ["fake-1"]})
real_execute, seen = mc.store.execute, {}


def second():
    try:
        seen["next"] = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 2.0, "y": 0.0}}, "robots": ["fake-1"]})["state"]
    except Exception as exc:  # noqa: BLE001 - the answer is what is checked
        seen["next"] = repr(exc)


def hooked(sql, args=()):
    out = real_execute(sql, args)
    if sql.startswith("UPDATE goal_runs SET state = ?, reason = ?") and args[0] == "cancelled" and "thread" not in seen:
        seen["thread"] = threading.Thread(target=second)
        seen["thread"].start()
        time.sleep(0.3)
    return out


mc.store.execute = hooked
mc.cancel_run(run["id"])
seen["thread"].join(10)
mc.store.execute = real_execute
check("a goal posted while the run's end is written is started, not refused robot_busy", seen.get("next") == "running", seen.get("next"))
mc.close()
finish("test_cancel_bounded")
