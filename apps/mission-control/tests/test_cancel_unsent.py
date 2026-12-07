"""A cancel the navigator did not take is said, never answered as done while the goal runs on (review of 2026-12-07): the duck's
navigator client raises when goal.cancel is not delivered, and Mission Control answers 503 cancel_not_sent with the run still running.
Run: cd apps/mission-control && uv run python tests/test_cancel_unsent.py"""

import socket
import threading

from common import Clock, check, finish, make_mc, robot_file, run_for

from mission_control.duck import DuckNavigatorClient
from mission_control.errors import ApiError

free = socket.socket()
free.bind(("127.0.0.1", 0))
port = free.getsockname()[1]
free.close()                     # a port nothing listens on: the navigator server is gone
nav = DuckNavigatorClient(f"127.0.0.1:{port}")
try:
    nav.goal_cancel()
    check("must fail: a goal.cancel that reached no navigator server raises", False)
except ConnectionError as exc:
    check("must fail: a goal.cancel that reached no navigator server raises", "did not take the cancel" in str(exc), str(exc))

clock = Clock()
mc = make_mc(clock, robot_file())
run_for(mc, clock, 0.2)
run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 2.0, "y": 0.0}}, "robots": ["fake-1"]})
rt = mc.robot("fake-1")


def unsent():
    raise ConnectionError("the navigator server did not take the cancel: [Errno 111] Connection refused")


rt.navigator.goal_cancel = unsent
try:
    mc.cancel_run(run["id"])
    check("must fail: Mission Control answers 503 cancel_not_sent, naming the run", False, mc.get_run(run["id"])["state"])
except ApiError as exc:
    check("must fail: Mission Control answers 503 cancel_not_sent, naming the run", exc.status == 503 and exc.code == "cancel_not_sent"
          and exc.data.get("goal_run") == run["id"] and "STOP" in str(exc), (exc.status, exc.code, str(exc)))
check("and the run is still running, as it is", mc.get_run(run["id"])["state"] == "running", mc.get_run(run["id"])["state"])
del rt.navigator.goal_cancel
done = mc.cancel_run(run["id"])
check("a cancel that is delivered ends the run cancelled", done["state"] == "cancelled", done["state"])
mc.close()

# --- a STOP while a goal's start is in flight (review of 2026-12-07): the start holds the robot's lock across goal.start, the STOP reaches
# the gate first and finds no lease to end, then the navigator takes the lease. The run must end all the same: a STOP is never lost.
clock = Clock()
mc = make_mc(clock, robot_file())
run_for(mc, clock, 0.2)
rt = mc.robot("fake-1")
said = rt.stop("operator")                                       # the gate's STOP, before the start below takes the lease
run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 2.0, "y": 0.0}}, "robots": ["fake-1"]})
check("the start went through after the gate's STOP (the interleaving under test)", run["state"] == "running" and said["confirmed"], run["state"])
mc._after_stop(rt)                                               # what the STOP does once it has the robot's lock
check("must fail: the run that started under the STOP ends cancelled, and the robot is free", mc.get_run(run["id"])["state"] == "cancelled"
      and mc.get_robot("fake-1")["lock"]["holder"] is None, (mc.get_run(run["id"])["state"], mc.get_robot("fake-1")["lock"]))
mc.close()

# --- STOP ALL reports the robot's own answer: confirmed when the robot confirmed, however long the run's end takes after it
clock = Clock()
mc = make_mc(clock, robot_file())
run_for(mc, clock, 0.2)
rt = mc.robot("fake-1")
held, done = threading.Event(), threading.Event()


def busy():                                                      # the run's lock held elsewhere (a slow navigator call) for the whole STOP ALL
    with rt.mutex:
        held.set()
        done.wait(10)


threading.Thread(target=busy, daemon=True).start()
held.wait(5)
out = mc.stop_all("operator")
done.set()
check("must fail: STOP ALL says confirmed for a robot that confirmed its stop, though the run's lock was busy",
      out["robots"][0]["confirmed"] is True and "error" not in out["robots"][0], out)
mc.close()
finish("test_cancel_unsent")
