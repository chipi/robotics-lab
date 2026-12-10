"""The four small modules of the navigator, pinned from outside (RFC-0038 step 6a): guardrails (the keep-out, RobotSide, Guard),
anomaly (the record, the gates and watches, the returns, the room verdict), recovery (the pure choices) and body (robotd's state
and health as signals, BodyWatch, StopWatch). Written against the code before it moved to navcore and before the duck's remainder
was split from it, and kept unchanged after: every threshold at, under and over, the events' fields, the numbers as they stand.
Everything is reached through `duck_lab.nav.<module>`, the path the navigator and the other tests use. No simulator.
Run: cd robots/duck && uv run python tests/test_small_modules.py"""

import math
import sys
import threading
import time

from duck_lab.joints import JOINTS
from duck_lab.nav import body, guardrails, recovery
from navcore import anomaly as anom
from duck_lab.nav.guardrails import Guard, RobotSide, keepout_points
from runfile.navcontract import GUARDRAILS

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


def raises(fn, exc):
    try:
        fn()
    except exc as e:
        return str(e)
    return None


below = lambda v: math.nextafter(v, -math.inf)      # noqa: E731
above = lambda v: math.nextafter(v, math.inf)       # noqa: E731

# ======================================================================================================== guardrails
check("guardrails: the numbers and names as they stand", guardrails.WATCH_S == 0.05 and guardrails.KEEPOUT_SPACING_M == 0.05
      and guardrails.NAVIGATOR == ("stuck", "time_limit", "no_go_area", "max_speed") and guardrails.SUPPORTED is GUARDRAILS
      and guardrails.ROBOT_SIDE == ("fall", "contact", "drop_clearance")
      and guardrails.MAPD_BREAKS == {"bumped": "contact", "carried": "contact", "fell": "fall"})

sq = keepout_points([(0.0, 0.0), (0.2, 0.0), (0.2, 0.2), (0.0, 0.2)])
check("keepout: a 0.2 m square, the whole list as the code gives it: the interior grid (the low edges are inside, the high ones not), then each outline edge split by the spacing, rounded to 1 mm",
      sq == [(0.0, 0.0), (0.0, 0.05), (0.0, 0.1), (0.0, 0.15), (0.05, 0.0), (0.05, 0.05), (0.05, 0.1), (0.05, 0.15), (0.1, 0.0), (0.1, 0.05),
             (0.1, 0.1), (0.1, 0.15), (0.15, 0.0), (0.15, 0.05), (0.15, 0.1), (0.15, 0.15),
             (0.0, 0.0), (0.05, 0.0), (0.1, 0.0), (0.15, 0.0), (0.2, 0.0), (0.2, 0.0), (0.2, 0.05), (0.2, 0.1), (0.2, 0.15), (0.2, 0.2),
             (0.2, 0.2), (0.15, 0.2), (0.1, 0.2), (0.05, 0.2), (0.0, 0.2), (0.0, 0.2), (0.0, 0.15), (0.0, 0.1), (0.0, 0.05), (0.0, 0.0)], sq)
tri = keepout_points([(0.0, 0.0), (0.3, 0.0), (0.0, 0.3)], 0.1)
check("keepout: spacing is the argument (positional or named); a triangle's list as the code gives it",
      tri == keepout_points([(0.0, 0.0), (0.3, 0.0), (0.0, 0.3)], spacing=0.1)
      and tri == [(0.0, 0.0), (0.0, 0.1), (0.0, 0.2), (0.1, 0.0), (0.1, 0.1), (0.2, 0.0),
                  (0.0, 0.0), (0.15, 0.0), (0.3, 0.0), (0.3, 0.0), (0.225, 0.075), (0.15, 0.15), (0.075, 0.225), (0.0, 0.3),
                  (0.0, 0.3), (0.0, 0.15), (0.0, 0.0)], tri)
thin = keepout_points([(0.0, 0.0), (1.0, 0.0), (1.0, 0.02), (0.0, 0.02)])
check("keepout: a thin area (2 cm) has only its bottom edge in the grid and still blocks along its outline: 66 points, the ends as the code gives them",
      len(thin) == 66 and thin[:4] == [(0.0, 0.0), (0.05, 0.0), (0.1, 0.0), (0.15, 0.0)] and thin[18:24] == [
          (0.9, 0.0), (0.95, 0.0), (0.0, 0.0), (0.05, 0.0), (0.1, 0.0), (0.15, 0.0)] and thin[-3:] == [(0.0, 0.02), (0.0, 0.02), (0.0, 0.0)], thin[:4])


def tilt_rs(names=("fall",), cfg=None, enforce=None):
    return RobotSide([{"name": n} if n != "drop_clearance" else {"name": n, "m": 0.2} for n in names], enforce or list(names),
                     cfg or {"fall_tilt_deg": 45.0, "fall_s": 0.5})


rs = RobotSide([{"name": "contact"}, {"name": "fall"}, {"name": "drop_clearance", "m": 0.2}, {"name": "drop_clearance", "m": 0.3},
                {"name": "max_speed", "mps": 1.0}], ["drop_clearance", "fall", "max_speed", "contact"], {"fall_tilt_deg": 45.0, "fall_s": 0.5})
check("RobotSide: the names are those asked and enforced, in ROBOT_SIDE's order; the margin is the largest asked; the config's two numbers",
      rs.names == ["fall", "contact", "drop_clearance"] and rs.drop_m == 0.3 and rs.tilt_deg == 45.0 and rs.tilt_s == 0.5)
rs2 = RobotSide([{"name": "fall"}, {"name": "contact"}], ["contact"], {"fall_tilt_deg": 45.0, "fall_s": 0.5})
check("RobotSide: a name the runner enforces itself is not checked here; no margin asked: None", rs2.names == ["contact"] and rs2.drop_m is None)

# fall: the larger of |pitch| and |roll| at or over the angle for fall_s
rs = tilt_rs()
check("fall: tilt just under the angle never fires, however long", rs.check(0.0, (below(45.0), 0.0), None, None) is None
      and rs.check(10.0, (0.0, -below(45.0)), None, None) is None)
rs = tilt_rs()
check("fall: at the angle starts the clock; just under the hold: no", rs.check(1.0, (45.0, 0.0), None, None) is None
      and rs.check(1.4, (45.0, 0.0), None, None) is None)
hit = rs.check(1.5, (-50.2, 3.0), None, None)
check("fall: at the hold it fires, its words the larger angle to 0 decimals, the limit as %g and the time to 1 decimal",
      hit == ("fall", "the trunk has been tilted 50 deg, at or over 45 deg, for 0.5 s: the robot fell"), hit)
rs = tilt_rs()
rs.check(0.0, (60.0, 0.0), None, None)
rs.check(0.2, (10.0, 0.0), None, None)
check("fall: back under the angle restarts the hold", rs.check(0.6, (60.0, 0.0), None, None) is None and rs.check(1.0, (60.0, 0.0), None, None) is None
      and rs.check(1.1, (60.0, 0.0), None, None) is not None)
rs = tilt_rs()
check("fall: roll counts as much as pitch, either sign; no tilt reading is not over", rs.check(0.0, (0.0, 70.0), None, None) is None
      and rs.check(0.5, (0.0, -70.0), None, None) is not None and tilt_rs().check(0.0, None, None, None) is None)
rs = tilt_rs(cfg={"fall_tilt_deg": 12.5, "fall_s": 0.0})
check("fall: the limit prints with %g (12.5), a zero hold fires at the first reading",
      rs.check(0.0, (13.0, 0.0), None, None) == ("fall", "the trunk has been tilted 13 deg, at or over 12.5 deg, for 0.0 s: the robot fell"))

# mapd: the first account is the baseline; only a change to a break reason counts
rs = tilt_rs(("fall", "contact"))
check("mapd: the first account, whatever it says, is only the baseline", rs.check(0.0, None, {"lost": "bumped"}, None) is None)
check("mapd: the same reason again is not new", rs.check(0.1, None, {"lost": "bumped"}, None) is None)
check("mapd: a change to carried is a contact, its words say it was lifted",
      rs.check(0.2, None, {"lost": "carried"}, None) == ("contact", "mapd is lost: carried (the robot was lifted)"))
check("mapd: carried then recovered then bumped is a contact felt as a knock",
      rs.check(0.3, None, {"lost": None}, None) is None and rs.check(0.4, None, {"lost": "bumped"}, None) == ("contact", "mapd is lost: bumped (it felt a knock)"))
check("mapd: a change to fell is a fall", rs.check(0.5, None, {"lost": "fell"}, None) == ("fall", "mapd is lost: fell"))
check("mapd: boot and sat are not guardrails", rs.check(0.6, None, {"lost": "boot"}, None) is None and rs.check(0.7, None, {"lost": "sat"}, None) is None)
check("mapd: a missing account is not an account (the baseline stays)", rs.check(0.8, None, None, None) is None)
rs = tilt_rs(("contact",))
check("mapd: a fall it is not asked to watch is not raised", rs.check(0.0, None, {"lost": None}, None) is None
      and rs.check(0.1, None, {"lost": "fell"}, None) is None)
rs = tilt_rs(("fall",))
check("mapd: a contact it is not asked to watch is not raised", rs.check(0.0, None, {"lost": None}, None) is None
      and rs.check(0.1, None, {"lost": "bumped"}, None) is None)
rs = tilt_rs(("fall", "contact"))
rs.check(0.0, (50.0, 0.0), {"lost": None}, None)
check("order: a tilt held fall is answered before a mapd contact of the same call",
      rs.check(0.6, (50.0, 0.0), {"lost": "bumped"}, None)[0] == "fall")

# drop_clearance: strictly under the margin
rs = RobotSide([{"name": "drop_clearance", "m": 0.2}], ["drop_clearance"], {"fall_tilt_deg": 45.0, "fall_s": 0.5})
check("drop_clearance: at the margin or over is fine, under is not, its words the distance to 2 decimals and the margin as %g",
      rs.check(0.0, None, None, 0.2) is None and rs.check(0.0, None, None, above(0.2)) is None
      and rs.check(0.0, None, None, below(0.2)) == ("drop_clearance", "the robot is 0.20 m from a drop its sensor saw, nearer than 0.2 m")
      and rs.check(0.0, None, None, 0.123)[1] == "the robot is 0.12 m from a drop its sensor saw, nearer than 0.2 m")
check("drop_clearance: no distance is not checked; zero is a distance", rs.check(0.0, None, None, None) is None and rs.check(0.0, None, None, 0.0) is not None)
rs = tilt_rs(("fall",))
check("drop_clearance: not asked, not checked", rs.check(0.0, None, None, 0.0) is None)
rs = tilt_rs(("drop_clearance",))
rs.drop_m = None
check("drop_clearance: no margin, not checked", rs.check(0.0, None, None, 0.0) is None)
rs = tilt_rs(("fall", "contact", "drop_clearance"))
rs.check(0.0, None, {"lost": None}, None)
check("order: a contact is answered before a drop_clearance", rs.check(0.1, None, {"lost": "bumped"}, 0.0)[0] == "contact")
check("nothing broken: None", rs.check(0.2, (0.0, 0.0), {"lost": "bumped"}, 5.0) is None)


class Loc:
    def __init__(self, seen=None, pose=None):
        self._seen, self._pose = seen, pose

    @property
    def seen(self):
        return self._seen

    def pose(self):
        return self._pose


class Nav:
    def __init__(self, tilt=None, seen=None, pose=None, drops=(), edges=()):
        self.speed_cap, self.keepout, self.drops, self.edges = None, [], list(drops), list(edges)
        self.localisation, self._t = Loc(seen, pose), tilt

    def _tilt(self):
        return self._t


NO_GO = {"name": "no_go_area", "area": "x", "outline": [[1.0, -1.0], [1.5, -1.0], [1.5, 1.0], [1.0, 1.0]]}
nav = Nav()
g = Guard(nav, [{"name": "max_speed", "mps": 0.2}, {"name": "max_speed", "mps": 0.15}, NO_GO, {"name": "stuck"}, {"name": "contact"}], lambda n, d: None, 0.0)
check("Guard: the navigator's own checks are the asked ones of NAVIGATOR, in the asked order; the list by name",
      g.checked == ["max_speed", "no_go_area", "stuck"] and len(g.by_name["max_speed"]) == 2 and g.robot is None and g.shadow is None, g.checked)
g.arm()
g.stop()
check("Guard.arm: the strictest speed cap, the keep-out the area's keepout_points", nav.speed_cap == 0.15
      and nav.keepout == keepout_points([(1.0, -1.0), (1.5, -1.0), (1.5, 1.0), (1.0, 1.0)]) and len(nav.keepout) > 100)
nav = Nav()
g = Guard(nav, [{"name": "contact"}], lambda n, d: None, 0.0)
g.arm()
check("Guard.arm: no cap asked leaves None, no area an empty keep-out", nav.speed_cap is None and nav.keepout == [])
check("Guard: the thread is called guardrails and is a daemon",
      any(t.name == "guardrails" and t.daemon and t.is_alive() for t in threading.enumerate()))
g.stop()
time.sleep(0.2)

g = Guard(Nav(), [{"name": "time_limit", "seconds": 10}], lambda n, d: None, 100.0)
check("Guard.check: at the limit it holds, just over it breaks", g.check(110.0) is None
      and g.check(above(110.0)) == ("time_limit", "the time limit of 10 s is spent"))
g = Guard(Nav(), [{"name": "time_limit", "seconds": 10}, {"name": "time_limit", "seconds": 5}], lambda n, d: None, 100.0)
check("Guard.check: the first limit listed that is over answers", g.check(108.0) == ("time_limit", "the time limit of 5 s is spent")
      and g.check(112.0) == ("time_limit", "the time limit of 10 s is spent"))
g = Guard(Nav(), [{"name": "time_limit", "seconds": 7.5}], lambda n, d: None, 100.0)
check("Guard.check: the limit prints with %g; no robot side: nothing else is checked",
      g.check(above(107.5)) == ("time_limit", "the time limit of 7.5 s is spent") and g.check(104.0) is None)
t0 = time.monotonic()
g = Guard(Nav(), [{"name": "time_limit", "seconds": 3600}], lambda n, d: None)
check("Guard: t0 defaults to now, `check()` reads the clock", g.t0 >= t0 and g.check() is None)

# the robot's own sensors stand in: what the guard hands RobotSide
seen_calls = []


class Spy:
    names = ["fall"]

    def __init__(self, out=None):
        self.out = out

    def check(self, t, tilt, seen, drop_m):
        seen_calls.append((t, tilt, seen, drop_m))
        return self.out


nav = Nav(tilt=[1.0, 2.0], seen={"lost": None}, pose=(1.0, 1.0, 0.0), drops=[(1.0, 0.5)], edges=[(1.0, 1.25), (4.0, 4.0)])
g = Guard(nav, [], lambda n, d: None, 10.0, robot=Spy(("fall", "x")))
check("Guard.check: with a robot side it hands (now, the tilt, mapd's account, the nearest seen drop or edge in map metres), and returns its answer",
      g.check(12.0) == ("fall", "x") and seen_calls[-1] == (12.0, [1.0, 2.0], {"lost": None}, 0.25), seen_calls[-1])
g = Guard(Nav(seen=None, pose=None, drops=[(1.0, 1.0)]), [], lambda n, d: None, 10.0, robot=Spy())
g.check(11.0)
check("Guard._drop_m: no pose is None; no drop is None; suspects are not read", seen_calls[-1][3] is None)
g = Guard(Nav(pose=(0.0, 0.0, 0.0)), [], lambda n, d: None, 10.0, robot=Spy())
g.check(11.0)
check("Guard._drop_m: no drop or edge seen is None", seen_calls[-1][3] is None)
g = Guard(Nav(pose=(0.0, 0.0, 1.0), drops=[(3.0, 4.0)], edges=[(0.0, 6.0)]), [], lambda n, d: None, 10.0, robot=Spy())
g.check(11.0)
check("Guard._drop_m: the nearest of the drops and the edges, by the pose's x and y alone", seen_calls[-1][3] == 5.0, seen_calls[-1])
g = Guard(Nav(), [{"name": "time_limit", "seconds": 1}], lambda n, d: None, 0.0, robot=Spy(("fall", "x")))
check("Guard.check: the time limit is answered before the robot side", g.check(5.0)[0] == "time_limit")

# the shadow: record only, once per name
records, nav = [], Nav(pose=(0.0, 0.0, 0.0))
shadow = RobotSide([{"name": "fall"}, {"name": "contact"}], ["fall", "contact"], {"fall_tilt_deg": 45.0, "fall_s": 0.0})
g = Guard(nav, [], lambda n, d: None, 0.0, shadow=shadow, on_record=lambda n, d: records.append((n, d)))
nav._t = [60.0, 0.0]
check("shadow: nothing is returned (the run goes on), the first break is recorded", g.check(1.0) is None and [r[0] for r in records] == ["fall"], records)
check("shadow: once per name: the name is dropped from the shadow, so a held fall is not said again", g.check(2.0) is None and len(records) == 1 and shadow.names == ["contact"])
shadow2 = RobotSide([{"name": "fall"}], ["fall"], {"fall_tilt_deg": 45.0, "fall_s": 0.0})
shadow2.names = []
g = Guard(Nav(tilt=[90.0, 0.0]), [], lambda n, d: None, 0.0, shadow=shadow2, on_record=lambda n, d: records.append(("x", d)))
check("shadow: with no names left it is not asked at all", g.check(1.0) is None and len(records) == 1)
g = Guard(Nav(tilt=[90.0, 0.0]), [], lambda n, d: None, 0.0, shadow=RobotSide([{"name": "fall"}], ["fall"], {"fall_tilt_deg": 45.0, "fall_s": 0.0}))
check("shadow: no recorder given, the break is dropped silently", g.check(1.0) is None)
nav = Nav(tilt=[90.0, 0.0])
rb = RobotSide([{"name": "fall"}], ["fall"], {"fall_tilt_deg": 45.0, "fall_s": 0.0})
sh = RobotSide([{"name": "fall"}], ["fall"], {"fall_tilt_deg": 45.0, "fall_s": 0.0})
records.clear()
g = Guard(nav, [], lambda n, d: None, 0.0, robot=rb, shadow=sh, on_record=lambda n, d: records.append(n))
check("shadow and robot together: both read the same account; the robot's answer is returned, the shadow's recorded", g.check(1.0)[0] == "fall" and records == ["fall"])

# the watch thread: calls on_break once and ends; a failing check does not end the run
broken = []
nav = Nav()
g = Guard(nav, [{"name": "time_limit", "seconds": 0.0}], lambda n, d: broken.append((n, d)), time.monotonic() - 1.0)
g.arm()
deadline = time.monotonic() + 3.0
while not broken and time.monotonic() < deadline:
    time.sleep(0.01)
time.sleep(0.2)
check("Guard thread: on_break is told (name, detail) once, and the watch ends", broken == [("time_limit", "the time limit of 0 s is spent")], broken)
g.stop()
calls = []


class Flaky(Nav):
    def _tilt(self):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("boom")
        return None


broken.clear()
nav = Flaky()
g = Guard(nav, [{"name": "time_limit", "seconds": 3600}], lambda n, d: broken.append((n, d)), robot=Spy(("fall", "late")))
g.arm()
deadline = time.monotonic() + 3.0
while not broken and time.monotonic() < deadline:
    time.sleep(0.01)
g.stop()
check("Guard thread: a failing check is skipped and the next tick goes on (two raises, then the third answer is told)",
      len(calls) >= 3 and broken == [("fall", "late")], (len(calls), broken))
g = Guard(Nav(), [], lambda n, d: None, 0.0)
g.arm()
g.stop()
time.sleep(0.2)
check("Guard.stop ends the watch thread", not any(t.name == "guardrails" and t.is_alive() for t in threading.enumerate()))

# ======================================================================================================== anomaly
check("anomaly: the numbers as they stand", anom.SEVERITIES == ("info", "minor", "major", "critical") and anom.VERSION == 1
      and anom.SOURCE == {"guardrail_broken": "harness", "guardrail_unenforced": "harness", "rtf_low": "harness"}
      and anom.PLACE_MOVED_M == 0.10 and anom.PLACE_GAP_S == 5.0 and anom.BURST_N == 3 and anom.BURST_MOVED_M == 0.10
      and anom.RETURNS_MAX_FRAMES == 240)
check("anomaly: every kind's module, detector and default severity, as they stand", anom.KINDS == {
    "fix_jump_held": ("localizer", "fix_gate", "major"), "reloc_refused": ("relocaliser", "landmark_window", "minor"),
    "stuck": ("navigator", "stuck_watch", "major"), "frames_parted": ("localizer", "frame_watch", "minor"),
    "refusal_burst": ("explorer", "refusal_burst", "major"), "room_disagrees": ("navigator", "turn_room", "info"),
    "head_off_walk": ("navigator", "head_watch", "minor"), "refused_unexplained": ("planner", "planner_refusal", "minor"),
    "camera_failed": ("camera", "camera_watch", "major"), "thread_failed": ("navigator", "stream_watchdog", "major"),
    "stop_latched": ("gate", "lease_watch", "info"), "lease_lost": ("gate", "lease_watch", "major"),
    "joint_overload": ("body", "joint_current", "major"), "joint_tracking": ("body", "joint_tracking", "major"),
    "motor_hot": ("body", "motor_temperature", "major"), "loop_slow": ("body", "control_loop", "minor"),
    "robot_unhealthy": ("body", "robot_health", "major"), "guardrail_broken": ("runner", "truth_guard", "critical"),
    "guardrail_unenforced": ("runner", "truth_guard", "minor"), "robot_guard": ("navigator", "robot_side_guard", "critical"),
    "rtf_low": ("runner", "real_time_factor", "minor")}, len(anom.KINDS))

r = anom.record("stuck", "walking, going nowhere")
check("record: the bare row, every field, in this order", r == {"event": "anomaly", "anomaly": "stuck", "source": "robot", "module": "navigator",
                                                              "severity": "major", "detector": "stuck_watch", "version": 1,
                                                              "summary": "walking, going nowhere", "values": {}, "margin": None,
                                                              "where": {"frame": "map"}, "evidence": {}, "related": [], "duration_s": 0.0}
      and list(r) == ["event", "anomaly", "source", "module", "severity", "detector", "version", "summary", "values", "margin", "where",
                      "evidence", "related", "duration_s"], r)
r = anom.record("stuck", "s", "info", belief=(1.23456, 2.34567, 9), mapd=(0.00049, -0.00051), values={"a": 1}, margin=0.123456,
                duration_s=1.23456, evidence={"e": 1}, related=["r"])
check("record: severity overrides the default, positions round to 1 mm and keep x, y only, margin to 4 places, duration to 3",
      r["severity"] == "info" and r["where"] == {"frame": "map", "belief": [1.235, 2.346], "mapd": [0.0, -0.001]}
      and r["margin"] == 0.1235 and r["duration_s"] == 1.235 and r["values"] == {"a": 1} and r["evidence"] == {"e": 1} and r["related"] == ["r"], r)
check("record: a zero margin is a margin, not None", anom.record("stuck", "s", margin=0)["margin"] == 0.0)
check("record: the harness's kinds say so, all the others are the robot's", all(anom.record(k, "s")["source"] == ("harness" if k in anom.SOURCE else "robot")
                                                                              for k in anom.KINDS))
check("record: each kind's default severity, module and detector are the table's", all(
    (lambda row, k: (row["module"], row["detector"], row["severity"]) == anom.KINDS[k])(anom.record(k, "s"), k) for k in anom.KINDS))
msg = raises(lambda: anom.record("stuck", "s", "fatal"), ValueError)
check("record: a severity outside the four is refused, naming them", msg == "severity 'fatal': one of info, minor, major, critical", msg)
check("record: a kind outside the table is a KeyError", raises(lambda: anom.record("nope", "s"), KeyError) is not None)
check("record: an empty severity string falls back to the default", anom.record("stuck", "s", "")["severity"] == "major")

check("over: past the distance limit: (metres past, m)", anom.over(0.5, 0.3, 9.0, 0.1) == (0.5 - 0.3, "m"))
check("over: at the distance limit it is the turn's margin, in rad", anom.over(0.3, 0.3, 1.0, 0.25) == (0.75, "rad"))
check("over: under the distance limit, the turn's margin even when it is negative", anom.over(0.1, 0.3, 0.2, 0.25) == (0.2 - 0.25, "rad"))
check("over: just past is metres", anom.over(above(0.3), 0.3, 0.0, 0.0)[1] == "m")

pg = anom.PlaceGate()
check("PlaceGate: the first place is said", pg.allow(0.0, (0.0, 0.0)) is True)
check("PlaceGate: the same place within the gap is not", pg.allow(1.0, (0.05, 0.0)) is False)
check("PlaceGate: moved exactly 0.10 m is the same place, over it is a new one", pg.allow(1.0, (0.10, 0.0)) is False and pg.allow(1.0, (above(0.10), 0.0)) is True)
pg = anom.PlaceGate()
pg.allow(0.0, (0.0, 0.0))
check("PlaceGate: under the gap, no; at the gap, yes (the same place said again)", pg.allow(below(5.0), (0.0, 0.0)) is False and pg.allow(5.0, (0.0, 0.0)) is True)
pg = anom.PlaceGate()
pg.allow(0.0, (0.0, 0.0))
pg.allow(1.0, (0.05, 0.0))
check("PlaceGate: a refusal does not move the place or the clock; the pose's third element is ignored", pg.last == (0.0, (0.0, 0.0))
      and pg.allow(2.0, (0.0, 0.5, 9.9)) is True and pg.last == (2.0, (0.0, 0.5)))
pg = anom.PlaceGate(moved_m=1.0, gap_s=1.0)
pg.allow(0.0, (0.0, 0.0))
check("PlaceGate: its numbers are arguments", pg.allow(0.5, (1.0, 0.0)) is False and pg.allow(1.0, (1.0, 0.0)) is True)

rb = anom.RefusalBurst()
check("RefusalBurst: the first two refusals at a pose count 1 and 2 and say nothing", rb.refused((0.0, 0.0)) is None and rb.refused((0.0, 0.0)) is None)
check("RefusalBurst: the third says 3, once for the streak", rb.refused((0.0, 0.0)) == 3 and rb.refused((0.0, 0.0)) is None and rb.refused((0.0, 0.0)) is None)
rb = anom.RefusalBurst()
rb.refused((0.0, 0.0))
rb.refused((0.10, 0.0))
check("RefusalBurst: 0.10 m from the first still counts (the streak's first stays the anchor)", rb.count == 2 and rb.first == (0.0, 0.0))
check("RefusalBurst: past 0.10 m from the first, a new streak of 1", rb.refused((above(0.10), 0.0)) is None and rb.count == 1
      and rb.first == (above(0.10), 0.0))
rb = anom.RefusalBurst()
for _ in range(3):
    rb.refused((0.0, 0.0))
rb.refused((1.0, 0.0))
check("RefusalBurst: a new streak can be said again", rb.refused((1.0, 0.0)) is None and rb.refused((1.0, 0.0)) == 3)
rb.reset()
check("RefusalBurst: reset forgets the anchor, the count and what was said", rb.first is None and rb.count == 0 and rb.said is False
      and rb.refused((1.0, 0.0)) is None)
rb = anom.RefusalBurst(n=1, moved_m=0.5)
check("RefusalBurst: n=1 says at once; its numbers are arguments; a 3-tuple's z is ignored", rb.refused((0.0, 0.0, 7.0)) == 1 and rb.first == (0.0, 0.0))

ret = anom.Returns(1.0)
ret.add(0.0, [(1.0, 2.0, 0.1, "o"), (3.0, 4.0, 0.2, "f")])
check("Returns: a point is kept as (x, y, kind), z dropped", ret.last(0.0) == [(1.0, 2.0, "o"), (3.0, 4.0, "f")])
ret.add(1.0, [(5.0, 6.0, 0.0, "b")])
check("Returns: a frame a window old stays (the prune is strictly older), newest last", ret.last(1.0) == [(1.0, 2.0, "o"), (3.0, 4.0, "f"), (5.0, 6.0, "b")])
ret.add(above(1.0), [])
check("Returns: older than the window by an ulp goes at the next add", len(ret._frames) == 2 and ret.last(above(1.0)) == [(5.0, 6.0, "b")])
check("Returns.last: [t - window, t] is closed at both ends; a frame after t is not seen",
      ret.last(2.0) == [(5.0, 6.0, "b")] and ret.last(above(2.0)) == [] and ret.last(0.5) == [])
ret = anom.Returns(1000.0)
for i in range(250):
    ret.add(float(i), [(float(i), 0.0, 0.0, "o")])
check("Returns: the bound is 240 frames whatever the window; the oldest go first", len(ret._frames) == 240 and ret.last(249.0)[0] == (10.0, 0.0, "o"))
ret = anom.Returns(10.0)
ret.add(0.0, [(1.0, 1.0, 0.0, "o")])
ret.add(1.0, [(2.0, 2.0, 0.0, "f")])
ret.move(lambda xy: (xy[0] + 10.0, xy[1] - 1.0))
check("Returns.move: every point is replaced by the map's move, kinds and times kept", ret.last(1.0) == [(11.0, 0.0, "o"), (12.0, 1.0, "f")]
      and [t for t, _ in ret._frames] == [0.0, 1.0] and ret._frames.maxlen == 240)

grid = {"res_m": 0.1, "origin": (0.0, 0.0), "width": 5, "height": 5, "cells": "." * 12 + "#" + "." * 12}
check("nearest_obstacle: the centre of mapd's occupied cell (cell 2,2 is (0.25, 0.25)), the distance to it", anom.nearest_obstacle((0.25, 0.0), grid, [], 0.3)
      == (0.25, (0.25, 0.25)))
check("nearest_obstacle: at near_m it counts, past it is None", anom.nearest_obstacle((0.25, 0.0), grid, [], 0.25) == (0.25, (0.25, 0.25))
      and anom.nearest_obstacle((0.25, 0.0), grid, [], below(0.25)) is None)
check("nearest_obstacle: a remembered point nearer than the cell wins; a tie goes to the first (strictly nearer replaces)",
      anom.nearest_obstacle((0.25, 0.0), grid, [(0.25, 0.1, 9)], 0.3) == (0.1, (0.25, 0.1))
      and anom.nearest_obstacle((0.25, 0.0), grid, [(0.25, 0.25)], 0.3) == (0.25, (0.25, 0.25)))
check("nearest_obstacle: points alone, with no grid", anom.nearest_obstacle((0.0, 0.0), None, [(3.0, 4.0), (0.0, 1.0)], 5.0) == (1.0, (0.0, 1.0))
      and anom.nearest_obstacle((0.0, 0.0), None, [], 5.0) is None and anom.nearest_obstacle((0.0, 0.0), {}, [(6.0, 0.0)], 5.0) is None)
walls = {"res_m": 0.1, "origin": (0.0, 0.0), "width": 3, "height": 3, "cells": "#########"}
check("nearest_obstacle: the search window is clipped to the grid", anom.nearest_obstacle((-5.0, -5.0), walls, [], 20.0) is not None
      and anom.nearest_obstacle((0.15, 0.15), walls, [], 0.01)[0] < 1e-9)
check("nearest_obstacle: a cell that is not '#' is not an obstacle", anom.nearest_obstacle((0.0, 0.0), {**grid, "cells": "?" * 25}, [], 5.0) is None)

# room_verdict: pose at the origin, a wall point 0.3 m ahead on +x
KW = dict(look_deg=20.0, near_m=0.6, see_m=1.5, agree_m=0.08, floor_slack_m=0.02)


def verdict(returns, points=((0.3, 0.0),), pose=(0.0, 0.0, 0.0), **kw):
    ret = anom.Returns(4.0)
    ret.add(1.0, [(x, y, 0.0, k) for x, y, k in returns])
    return anom.room_verdict(pose, None, list(points), ret, 1.0, **{**KW, **kw})


check("room_verdict: no obstacle within near_m is None", verdict([], points=((0.7, 0.0),)) is None and verdict([], points=()) is None)
check("room_verdict: an obstacle at near_m counts", verdict([], points=((0.6, 0.0),)) is not None)
v = verdict([])
check("room_verdict: no return that way is 'unseen', the fields as they stand", v == {"verdict": "unseen", "bearing_rad": 0.0, "map_m": 0.3, "obstacle_m": None,
                                                                                      "floor_beyond_m": None, "returns": 0}, v)
check("room_verdict: an obstacle return at the map's distance plus agree_m agrees, past it by an ulp it does not",
      verdict([(0.38, 0.0, "o")])["verdict"] == "agrees" and verdict([(above(0.38), 0.0, "o")])["verdict"] != "agrees")
v = verdict([(0.2, 0.0, "o"), (0.25, 0.0, "o")])
check("room_verdict: the nearest obstacle return is reported, and 'returns' counts those looked at", v["verdict"] == "agrees" and v["obstacle_m"] == 0.2 and v["returns"] == 2, v)
FL = 0.3 - 0.02
check("room_verdict: floor at the map's distance less the slack, none near it: disagrees, the nearest such floor reported; just short of it: unclear",
      verdict([(FL, 0.0, "f"), (0.9, 0.0, "f")])["verdict"] == "disagrees" and verdict([(FL, 0.0, "f"), (0.9, 0.0, "f")])["floor_beyond_m"] == FL
      and verdict([(below(FL), 0.0, "f")])["verdict"] == "unclear")
check("room_verdict: an obstacle return beyond the agree distance, and no floor: unclear", verdict([(0.5, 0.0, "o")])["verdict"] == "unclear"
      and verdict([(0.5, 0.0, "b")])["verdict"] == "unclear")
check("room_verdict: an obstacle that agrees outranks a floor return", verdict([(0.3, 0.0, "o"), (0.5, 0.0, "f")])["verdict"] == "agrees")
check("room_verdict: a return farther than see_m or nearer than 2 cm is not looked at", verdict([(above(1.5), 0.0, "o")])["verdict"] == "unseen"
      and verdict([(1.5, 0.0, "f")])["verdict"] == "disagrees" and verdict([(0.019, 0.0, "o")])["verdict"] == "unseen"
      and verdict([(0.02, 0.0, "o")])["verdict"] == "agrees")
a = math.radians(20.0)
a = math.radians(19.9)
check("room_verdict: within look_deg of the bearing is looked at (19.9 deg yes, 20.1 no), either side",
      verdict([(0.3 * math.cos(a), 0.3 * math.sin(a), "o")])["verdict"] == "agrees"
      and verdict([(0.3 * math.cos(math.radians(20.1)), 0.3 * math.sin(math.radians(20.1)), "o")])["verdict"] == "unseen"
      and verdict([(0.3 * math.cos(a), -0.3 * math.sin(a), "o")])["verdict"] == "agrees")
v = verdict([(0.0, 0.0, "o")], points=((0.0, 0.3),), pose=(0.0, 0.0, 0.0))
check("room_verdict: the bearing is the obstacle's from the pose (here +y, pi/2); a return the other way is unseen",
      v["bearing_rad"] == math.pi / 2 and v["verdict"] == "unseen" and verdict([(0.0, 0.3, "o")], points=((0.0, 0.3),))["verdict"] == "agrees")
check("room_verdict: only the window's frames count", anom.room_verdict((0.0, 0.0, 0.0), None, [(0.3, 0.0)], anom.Returns(4.0), 1.0, **KW)["verdict"] == "unseen")
ret = anom.Returns(1.0)
ret.add(0.0, [(0.3, 0.0, 0.0, "o")])
check("room_verdict: a frame older than the window is not seen", anom.room_verdict((0.0, 0.0, 0.0), None, [(0.3, 0.0)], ret, above(1.0), **KW)["verdict"] == "unseen"
      and anom.room_verdict((0.0, 0.0, 0.0), None, [(0.3, 0.0)], ret, 1.0, **KW)["verdict"] == "agrees")

# HeadWatch
POSE = {"neck_pitch": 0.2, "head_yaw": -0.1}
hw0 = anom.HeadWatch({"j": 0.0}, 0.25, 0.0)
check("HeadWatch: a deviation of exactly off_rad is within it (the hold is zero, so over it says at once)", hw0.update(0.0, True, {"j": 0.25}) is None
      and hw0.update(0.0, True, {"j": above(0.25)}) is not None)
hw = anom.HeadWatch(POSE, 0.15, 1.0)
check("HeadWatch: no joint reported is nothing to say", hw.update(0.0, True, {}) is None and hw.update(0.0, True, {"other": 9.0}) is None)
check("HeadWatch: at off_rad is within it, over starts the clock", hw.update(0.0, True, {"neck_pitch": 0.35, "head_yaw": -0.1}) is None and hw.since is None
      and hw.update(1.0, True, {"neck_pitch": above(0.35), "head_yaw": -0.1}) is None and hw.since == 1.0)
check("HeadWatch: under hold_s it is not said, at hold_s it is: the evidence, rounded",
      hw.update(1.9, True, {"neck_pitch": 0.5, "head_yaw": -0.1}) is None
      and hw.update(2.0, True, {"neck_pitch": 0.4567, "head_yaw": -0.1}) == {"joint": "neck_pitch", "deviation_rad": 0.257, "angle_rad": 0.457,
                                                                           "walking_pose_rad": 0.2, "walking_s": 1.0})
check("HeadWatch: said once an episode", hw.update(5.0, True, {"neck_pitch": 0.5, "head_yaw": -0.1}) is None and hw.said)
check("HeadWatch: standing clears the timer, not the episode (still said)", hw.update(6.0, False, {"neck_pitch": 0.5, "head_yaw": -0.1}) is None
      and hw.since is None and hw.said is True)
check("HeadWatch: back within off_rad ends the episode; a new one can be said", hw.update(7.0, True, {"neck_pitch": 0.2, "head_yaw": -0.1}) is None
      and hw.said is False and hw.update(8.0, True, {"neck_pitch": 0.9, "head_yaw": -0.1}) is None
      and hw.update(9.0, True, {"neck_pitch": 0.9, "head_yaw": -0.1}) is not None)
hw = anom.HeadWatch(POSE, 0.15, 1.0)
hw.update(0.0, True, {"neck_pitch": 0.9, "head_yaw": -0.1})
hw.update(0.5, False, {"neck_pitch": 0.9, "head_yaw": -0.1})
check("HeadWatch: walking again after a stand restarts the hold", hw.update(0.6, True, {"neck_pitch": 0.9, "head_yaw": -0.1}) is None and hw.since == 0.6
      and hw.update(1.5, True, {"neck_pitch": 0.9, "head_yaw": -0.1}) is None and hw.update(1.6, True, {"neck_pitch": 0.9, "head_yaw": -0.1}) is not None)
hw = anom.HeadWatch(POSE, 0.15, 0.0)
out = hw.update(0.0, True, {"neck_pitch": 0.25, "head_yaw": 0.5})
check("HeadWatch: the joint furthest off is the one named; a joint the state lacks is not in it; hold 0 says at once",
      out["joint"] == "head_yaw" and out["deviation_rad"] == 0.6 and out["walking_pose_rad"] == -0.1 and out["walking_s"] == 0.0, out)
check("HeadWatch: the pose is copied", (lambda p: (anom.HeadWatch(p, 0.1, 1.0), p.update(x=1))[0].pose == {"a": 1.0})({"a": 1.0}))

# Staleness
st = anom.Staleness(3.0, 10.0)
check("Staleness: at the limit is not stale, over it says the silence once", st.check(13.0) is None and st.check(above(13.0)) == above(13.0) - 10.0
      and st.check(20.0) is None)
st.seen(21.0)
check("Staleness: the stream speaking again clears it, and it can be said again", st.last == 21.0 and st.check(23.0) is None and st.check(25.0) == 4.0)

# ======================================================================================================== recovery
check("recovery: the numbers as they stand", (recovery.CREEP_FLOOR_MM, recovery.CREEP_M, recovery.CREEP_CLEAR_MM, recovery.ARC_CLEAR_MM, recovery.ARC_MOVE_M,
                                              recovery.MAX_ATTEMPTS, recovery.HAZARD_DROP_M, recovery.HAZARD_OBSTACLE_M, recovery.DROP_AHEAD_M,
                                              recovery.DROP_AHEAD_DEG, recovery.START_MARGIN_M, recovery.AWAY_M, recovery.AWAY_SPREAD_DEG)
      == (150, 0.10, 250, 300, 0.06, 3, 1.0, 0.4, 0.6, 35.0, 0.45, (0.5, 0.4, 0.6), (0, 30, -30, 60, -60)))

pose = (0.0, 0.0, 0.0)
check("drop_ahead: within 0.6 m and 35 deg: at both limits yes, over either no",
      recovery.drop_ahead(pose, [(0.6, 0.0)]) and not recovery.drop_ahead(pose, [(above(0.6), 0.0)])
      and recovery.drop_ahead(pose, [(0.5 * math.cos(math.radians(35.0 - 1e-9)), 0.5 * math.sin(math.radians(35.0 - 1e-9)))])
      and not recovery.drop_ahead(pose, [(0.5 * math.cos(math.radians(35.5)), 0.5 * math.sin(math.radians(35.5)))])
      and recovery.drop_ahead(pose, [(0.5 * math.cos(math.radians(35.0 - 1e-9)), -0.5 * math.sin(math.radians(35.0 - 1e-9)))]))
check("drop_ahead: the heading is the pose's third element, wrapped; none is False; any one drop is enough",
      recovery.drop_ahead((1.0, 1.0, math.pi / 2), [(1.0, 1.5)]) and not recovery.drop_ahead((1.0, 1.0, math.pi / 2), [(1.5, 1.0)])
      and recovery.drop_ahead((0.0, 0.0, 2 * math.pi), [(0.3, 0.0)]) and not recovery.drop_ahead(pose, [])
      and recovery.drop_ahead(pose, [(-1.0, 0.0), (0.3, 0.0)]))
check("hazard: a drop within 1.0 m is the nearest drop, at 1.0 yes, over no; it outranks an obstacle",
      recovery.hazard(pose, [(1.0, 0.0), (0.0, 0.9)], [(0.1, 0.0)]) == ((0.0, 0.9), "drop") and recovery.hazard(pose, [(1.0, 0.0)], []) == ((1.0, 0.0), "drop")
      and recovery.hazard(pose, [(above(1.0), 0.0)], []) is None)
check("hazard: else the nearest obstacle within 0.4 m, at 0.4 yes, over no; a 3-tuple's z is dropped",
      recovery.hazard(pose, [], [(0.4, 0.0, 7.0), (0.0, 0.3, 7.0)]) == ((0.0, 0.3), "obstacle") and recovery.hazard(pose, [], [(0.4, 0.0, 7.0)]) == ((0.4, 0.0), "obstacle")
      and recovery.hazard(pose, [], [(above(0.4), 0.0)]) is None and recovery.hazard(pose, [(2.0, 0.0)], [(0.2, 0.0)]) == ((0.2, 0.0), "obstacle"))
check("creep_gains_room: the room ahead is at least a turn's room and at least the room now (both at the limit: yes)",
      recovery.creep_gains_room(0.1, 0.17, 0.17) and recovery.creep_gains_room(0.17, 0.17, 0.17) and not recovery.creep_gains_room(0.1, below(0.17), 0.17)
      and not recovery.creep_gains_room(0.2, below(0.2), 0.17) and recovery.creep_gains_room(0.3, 0.3, 0.17) and not recovery.creep_gains_room(0.1, 0.16, 0.17))
check("projected_room: the distance from the pose and from the point ahead; inf when there are no points",
      recovery.projected_room((0.0, 0.0, 0.0), [(0.3, 0.0), (5.0, 5.0)], 0.1) == (0.3, math.dist((0.1, 0.0), (0.3, 0.0)))
      and recovery.projected_room((1.0, 1.0, math.pi / 2), [(1.0, 1.5, 9)], 0.2) == (0.5, math.dist((1.0 + 0.2 * math.cos(math.pi / 2), 1.2), (1.0, 1.5)))
      and recovery.projected_room(pose, [], 0.1) == (math.inf, math.inf))
check("arc_room_ok: a footprint plus 0.06 m less 1e-9: at it yes, an ulp under no",
      recovery.arc_room_ok(0.083 + 0.06 - 1e-9, 0.083) and not recovery.arc_room_ok(0.083 + 0.06 - 2e-9, 0.083) and recovery.arc_room_ok(math.inf, 0.083)
      and recovery.arc_room_ok(0.143, 0.083) and not recovery.arc_room_ok(0.142, 0.083) and not recovery.arc_room_ok(0.2, 0.15))
check("pose_refusal: no room to turn (a prefix), a start boxed in (exactly), a lethal start; only when refused",
      recovery.pose_refusal({"status": "refused", "why": "no room to turn (x)"}) and recovery.pose_refusal({"status": "refused", "why": "start boxed in"})
      and not recovery.pose_refusal({"status": "refused", "why": "start boxed in (x)"}) and recovery.pose_refusal({"status": "refused", "start_lethal": True})
      and not recovery.pose_refusal({"status": "refused", "why": "no path on the map"}) and not recovery.pose_refusal({"status": "done", "why": "no room to turn"})
      and not recovery.pose_refusal({"status": "refused", "why": None}) and not recovery.pose_refusal({}) and not recovery.pose_refusal({"status": "refused", "why": "x room to turn"}))
haz = ((0.0, 0.3), "obstacle")
check("choose: 250 mm is a creep's room, 249 is not; 300 an arc's, 299 is not", recovery.choose(0, 250, False, None) == "creep"
      and recovery.choose(0, 249, False, None) == "stand" and recovery.choose(0, 300, False, haz) == "creep"
      and recovery.choose(1, 300, False, haz) == "arc" and recovery.choose(1, 299, False, haz) == "creep" and recovery.choose(1, 299, False, None) == "creep"
      and recovery.choose(1, 249, False, haz) == "stand")
check("choose: even attempts try the creep first, odd the arc; each falls to the other", [recovery.choose(a, 400, False, haz) for a in range(5)]
      == ["creep", "arc", "creep", "arc", "creep"] and recovery.choose(0, 400, True, haz) == "arc" and recovery.choose(1, 400, True, haz) == "arc"
      and recovery.choose(0, 400, False, haz, creep_ok=False) == "arc" and recovery.choose(1, 400, False, haz, arc_ok=False) == "creep"
      and recovery.choose(0, 400, False, haz, creep_ok=False, arc_ok=False) == "stand" and recovery.choose(0, 400, True, None) == "stand")
check("choose: no sensor reading is the survey alone; a zero reading too", recovery.choose(0, None, False, haz) == "stand" and recovery.choose(0, 0, False, haz) == "stand")
check("turn_away: a point to the left is turned from to the right (-1), to the right: +1, straight ahead or behind: +1",
      recovery.turn_away(pose, (0.0, 0.3)) == -1.0 and recovery.turn_away(pose, (0.0, -0.3)) == 1.0 and recovery.turn_away(pose, (0.3, 0.0)) == 1.0
      and recovery.turn_away(pose, (-0.3, 0.0)) == 1.0 and recovery.turn_away(pose, (-0.3, 1e-9)) == 1.0 and recovery.turn_away(pose, (-0.3, 1e-4)) == -1.0
      and recovery.turn_away((0.0, 0.0, math.pi / 2), (-0.3, 0.0)) == -1.0)

cands = []
dock = (0.0, 0.0, 0.0)


def ok_log(p):
    cands.append(p)
    return False


check("away_target: nothing accepted is None; the candidates, in order: each distance in AWAY_M, each spread of AWAY_SPREAD_DEG, from directly away",
      recovery.away_target(dock, [(0.0, -0.3)], ok_log) is None and len(cands) == 15
      and all(abs(math.dist(c, (0.0, 0.0)) - d) < 1e-9 for c, d in zip(cands, [0.5] * 5 + [0.4] * 5 + [0.6] * 5))
      and all(abs(math.degrees(math.atan2(c[1], c[0])) - (90 + s)) < 1e-9 for c, s in zip(cands[:5], (0, 30, -30, 60, -60))))
check("away_target: the first accepted wins", recovery.away_target(dock, [(0.0, -0.3)], lambda p: True) == (0.0 + 0.5 * math.cos(math.pi / 2),
                                                                                                            0.5 * math.sin(math.pi / 2))
      and recovery.away_target(dock, [(0.0, -0.3)], lambda p: p[0] > 0.1)[1] > 0.0)
check("away_target: the nearest drop within 0.45 m (at it yes, over no); none: None", recovery.away_target(dock, [(0.0, -0.45)], lambda p: True) is not None
      and recovery.away_target(dock, [(0.0, -above(0.45))], lambda p: True) is None and recovery.away_target(dock, [], lambda p: True) is None
      and recovery.away_target(dock, [(0.0, -0.8), (0.0, -0.3)], lambda p: True) is not None)
check("away_target: the direction is away from the nearest one, from the pose's x and y", abs(recovery.away_target((5.0, 3.0, 0.0), [(5.2, 3.0)], lambda p: True)[0] - 4.5) < 1e-9)

# ======================================================================================================== body
check("body: the names as they stand", body.JOINT_LISTS == (("targets", "target"), ("velocities", "vel"), ("currents_ma", "ma"))
      and body.FLAGS == ("fallen", "limp", "picked_up") and body.LIMITS == ("current_ma", "current_s", "tracking_rad", "tracking_s", "hot_c",
                                                                           "loop_min_hz", "loop_slow_s"))
check("body._num: a finite number that is not a bool", body._num(1) and body._num(0.5) and body._num(0) and not body._num(True) and not body._num(math.nan)
      and not body._num(math.inf) and not body._num("1") and not body._num(None) and not body._num(-math.inf))
n = len(JOINTS)
full = {"targets": [0.1 * i for i in range(n)], "velocities": [1.0] * n, "currents_ma": [2] * n, "loop": {"hz": 50.0, "missed": 0},
        "safety": {"fallen": True, "limp": False, "picked_up": False, "gravity": [0, 0, 1], "other": True},
        "move": {"limited_by": ["a", 3]}}
v = body.state_values(full)
check("state_values: the default joints are the duck's, in robotd's order", v["joint_left_hip_yaw_target"] == 0.0 and v["joint_mouth_vel"] == 1.0
      and v["joint_right_ankle_ma"] == 2 and len([k for k in v if k.startswith("joint_")]) == 3 * n and v == body.state_values(full, JOINTS))
check("state_values: the rest: loop hz and missed, flags 0/1 in FLAGS' order only for bools, limits as text", {k: v[k] for k in v if not k.startswith("joint_")}
      == {"loop_hz": 50.0, "loop_missed": 0, "fallen": 1, "limp": 0, "picked_up": 0, "move_limited_by": "a,3"})
w = body.state_values({"targets": [1.0, 2.0], "velocities": [1.0], "currents_ma": [1.0, True]}, ("a", "b"))
check("state_values: joints are an argument; a list of the wrong length or with a non-number in it is left out whole",
      w == {"joint_a_target": 1.0, "joint_b_target": 2.0}, w)
check("state_values: the loop's keys one by one, a non-number left out; safety flags that are not bools left out; limited_by that is not a list left out",
      body.state_values({"loop": {"hz": 9.0, "missed": "x"}}, ()) == {"loop_hz": 9.0}
      and body.state_values({"safety": {"fallen": 1, "limp": True}}, ()) == {"limp": 1}
      and body.state_values({"move": {"limited_by": "ramp"}}, ()) == {} and body.state_values({"loop": [1], "safety": 3, "move": 1}, ()) == {}
      and body.state_values({"targets": None}, ("a",)) == {} and body.state_values({}, ()) == {} and body.state_values({"targets": []}, ()) == {})

health = {"healthy": True, "degraded": False, "reason": None, "battery": {"volts": 7.4, "percent": 50}, "motors": {"hottest": "left_knee", "max_c": 32.0, "mean_c": 31},
          "cpu_temp_c": 48.2, "control_loop": {"target_hz": 50.0, "achieved_hz": 49.9, "last_tick_age_ms": 4}, "bus": {"consecutive_errors": 2, "missing": [1, 2]}}
check("health_values: every block, by name", body.health_values(health) == {
    "health_ok": 1, "health_degraded": 0, "battery_v": 7.4, "battery_pct": 50, "motor_hottest": "left_knee", "motor_max_c": 32.0, "motor_mean_c": 31,
    "cpu_temp_c": 48.2, "loop_target_hz": 50.0, "loop_achieved_hz": 49.9, "loop_tick_age_ms": 4, "bus_errors": 2, "bus_missing": 2})
check("health_values: an empty answer is two zeros; a block that is not what it says is left out; a bus without errors counts missing only",
      body.health_values({}) == {"health_ok": 0, "health_degraded": 0}
      and body.health_values({"healthy": 1, "degraded": "x", "battery": {"volts": "7", "percent": True}, "motors": {"hottest": 3, "max_c": math.nan},
                              "cpu_temp_c": None, "control_loop": {"target_hz": math.inf}}) == {"health_ok": 1, "health_degraded": 1}
      and body.health_values({"bus": {"missing": None}}) == {"health_ok": 0, "health_degraded": 0, "bus_errors": 0, "bus_missing": 0}
      and body.health_values({"bus": {"consecutive_errors": "x", "missing": [3]}}) == {"health_ok": 0, "health_degraded": 0, "bus_missing": 1}
      and body.health_values({"bus": 5}) == {"health_ok": 0, "health_degraded": 0})
check("health_verdict: healthy, degraded as bools, the reason as it is", body.health_verdict({}) == {"healthy": False, "degraded": False, "reason": None}
      and body.health_verdict({"healthy": 1, "degraded": 1, "reason": "x"}) == {"healthy": True, "degraded": True, "reason": "x"})
names = [s["name"] for s in body.SIGNALS]
check("SIGNALS: the robot-wide declarations in order, units where there are some, the two texts last", names == [
    "loop_hz", "loop_missed", "fallen", "limp", "picked_up", "health_ok", "health_degraded", "battery_v", "battery_pct", "motor_max_c", "motor_mean_c",
    "cpu_temp_c", "loop_target_hz", "loop_achieved_hz", "loop_tick_age_ms", "bus_errors", "bus_missing", "move_limited_by", "motor_hottest"]
      and body.SIGNALS[0] == {"name": "loop_hz", "kind": "number", "unit": "Hz"} and body.SIGNALS[1] == {"name": "loop_missed", "kind": "number"}
      and body.SIGNALS[-2] == {"name": "move_limited_by", "kind": "text"} and body.SIGNALS[9] == {"name": "motor_max_c", "kind": "number", "unit": "degC"}
      and body.SIGNALS[8] == {"name": "battery_pct", "kind": "number", "unit": "%"} and body.SIGNALS[14]["unit"] == "ms")
js = body.joint_signals(("a", "b"))
check("joint_signals: per joint, target then vel then ma, with their units", [s["name"] for s in js] == ["joint_a_target", "joint_a_vel", "joint_a_ma", "joint_b_target",
                                                                                                          "joint_b_vel", "joint_b_ma"]
      and [s["unit"] for s in js[:3]] == ["rad", "rad/s", "mA"] and all(s["kind"] == "number" for s in js) and body.joint_signals(()) == [])

h = body.Held(2.0)
check("Held: not over resets; over starts; under hold_s is None; at hold_s it says the time held, once", h.over(0.0, False) is None and h.over(1.0, True) is None
      and h.over(2.9, True) is None and h.over(3.0, True) == 2.0 and h.over(4.0, True) is None)
check("Held: coming back under makes it sayable again", h.over(5.0, False) is None and h.over(6.0, True) is None and h.over(8.5, True) == 2.5)
check("Held: a zero hold says at once, with 0.0", body.Held(0.0).over(7.0, True) == 0.0)

LIM = {"current_ma": 800, "current_s": 1.0, "tracking_rad": 0.5, "tracking_s": 1.0, "hot_c": 70.0, "loop_min_hz": 45.0, "loop_slow_s": 1.0, "extra": 1}
bw = body.BodyWatch(LIM, ("a", "b"))
check("BodyWatch: the limits kept are LIMITS' only", set(bw.lim) == set(body.LIMITS) and bw.lim["current_ma"] == 800 and "extra" not in bw.lim and bw.joints == ("a", "b"))
check("BodyWatch.checked: the limits in force and nothing not checked when tracking is measured", bw.checked() == {"limits": bw.lim, "not_checked": {}} and bw.checked()["limits"] is not bw.lim)
bw2 = body.BodyWatch({**LIM, "tracking_rad": None}, ["a"])
check("BodyWatch.checked: a null tracking limit says so", bw2.checked()["not_checked"] == {
    "joint_tracking": "the profile's joints.limits.tracking_rad is null: not measured on this robot"} and bw2.joints == ("a",))
check("BodyWatch: a missing limit is None in the table", body.BodyWatch({}, ())._held == {} and body.BodyWatch({}, ()).lim["hot_c"] is None)

bw = body.BodyWatch(LIM, ("a", "b"))
S = lambda cur, t=None, ang=None, hz=None: {"currents_ma": cur, "targets": t or [], "joints": ang or [], **({"loop": {"hz": hz}} if hz is not None else {})}      # noqa: E731
check("current: under the limit, nothing; at it starts the hold", bw.state(0.0, S([below(800), 0])) == [] and bw.state(1.0, S([800, 0])) == [])
check("current: under the hold, nothing", bw.state(1.9, S([800, 0])) == [])
out = bw.state(2.0, S([812.34, 0]))
check("current: at the hold the anomaly, its fields as they stand", out == [{"kind": "joint_overload", "margin": 12.3,
                                                                          "summary": "a at 812 mA, at or over 800 mA for 1.0 s",
                                                                          "values": {"joint": "a", "ma": 812.3, "limit_ma": 800, "held_s": 1.0, "margin_unit": "mA"}}], out)
check("current: once a stretch", bw.state(3.0, S([812, 0])) == [])
bw = body.BodyWatch(LIM, ("a", "b"))
bw.state(0.0, S([900, 0]))
out = bw.state(1.0, S([900, 900]))
check("current: a joint that went over later has its own clock; the one over longest is said", [o["values"]["joint"] for o in out] == ["a"]
      and [o["values"]["joint"] for o in bw.state(2.0, S([900, 900]))] == ["b"])
check("current: a list of the wrong length, a non-number, a bool: not checked", body.BodyWatch(LIM, ("a", "b")).state(0.0, S([900])) == []
      and body.BodyWatch(LIM, ("a",)).state(0.0, S(["x"])) == [] and body.BodyWatch(LIM, ("a",)).state(0.0, S([True])) == []
      and body.BodyWatch(LIM, ("a",)).state(0.0, {}) == [])
bw = body.BodyWatch(LIM, ("a",))
bw.state(0.0, S([900]))
bw.state(0.5, S([100]))
check("current: back under restarts the hold", bw.state(1.0, S([900])) == [] and bw.state(1.9, S([900])) == [] and len(bw.state(2.0, S([900]))) == 1)

bw = body.BodyWatch(LIM, ("a", "b"))
T = lambda ang, tgt: {"joints": ang, "targets": tgt}      # noqa: E731
check("tracking: an error at the limit is not over, over it starts the hold", bw.state(0.0, T([0.0, 0.0], [0.5, 0.0])) == [] and bw.state(5.0, T([0.0, 0.0], [0.5, 0.0])) == []
      and bw.state(6.0, T([0.0, 0.0], [above(0.5), 0.0])) == [])
out = bw.state(7.0, T([0.0, 0.0], [0.7549, 0.0]))
check("tracking: at the hold the anomaly, the error absolute, its fields as they stand", out == [{
    "kind": "joint_tracking", "margin": 0.255, "summary": "a 0.75 rad from its commanded angle, over 0.5 rad for 1.0 s",
    "values": {"joint": "a", "error_rad": 0.755, "target_rad": 0.755, "angle_rad": 0.0, "limit_rad": 0.5, "held_s": 1.0, "margin_unit": "rad"}}], out)
bw = body.BodyWatch(LIM, ("a",))
bw.state(0.0, T([0.0], [-0.6]))
check("tracking: the error is absolute (a negative one counts)", len(bw.state(1.0, T([0.0], [-0.6]))) == 1)
check("tracking: not checked when the limit is null, or the lists differ in length, or a value is not a number",
      body.BodyWatch({**LIM, "tracking_rad": None}, ("a",)).state(9.0, T([0.0], [9.0])) == [] and body.BodyWatch(LIM, ("a",)).state(9.0, T([0.0, 1.0], [9.0])) == []
      and body.BodyWatch(LIM, ("a",)).state(9.0, T(["x"], [9.0])) == [])

bw = body.BodyWatch(LIM, ())
check("loop: at the minimum is not slow (strictly under), under it starts the hold", bw.state(0.0, {"loop": {"hz": 45.0}}) == [] and bw.state(9.0, {"loop": {"hz": 45.0}}) == []
      and bw.state(10.0, {"loop": {"hz": below(45.0)}}) == [])
out = bw.state(11.0, {"loop": {"hz": 41.234}})
check("loop: at the hold the anomaly, the margin in Hz", out == [{"kind": "loop_slow", "margin": 3.77, "summary": "robotd's control loop at 41.2 Hz, under 45 Hz for 1.0 s",
                                                                "values": {"loop_hz": 41.23, "limit_hz": 45.0, "held_s": 1.0, "margin_unit": "Hz"}}], out)
check("loop: no rate, or not a number: not checked", body.BodyWatch(LIM, ()).state(0.0, {"loop": {}}) == [] and body.BodyWatch(LIM, ()).state(0.0, {"loop": None}) == []
      and body.BodyWatch(LIM, ()).state(0.0, {"loop": {"hz": "x"}}) == [])

bw = body.BodyWatch(LIM, ())
check("motor_hot: under the limit nothing; at it said at once (no hold), once a stretch", bw.health(0.0, {"healthy": True, "motors": {"max_c": below(70.0)}}) == []
      and [o["kind"] for o in bw.health(1.0, {"healthy": True, "motors": {"max_c": 70.0, "hottest": "k"}})] == ["motor_hot"]
      and bw.health(2.0, {"healthy": True, "motors": {"max_c": 71.0}}) == [])
bw = body.BodyWatch(LIM, ())
out = bw.health(0.0, {"healthy": True, "motors": {"max_c": 72.4, "hottest": "left_knee"}})
check("motor_hot: its fields as they stand", out == [{"kind": "motor_hot", "margin": 2.4, "summary": "the hottest servo, left_knee, at 72 C, at or over 70 C",
                                                     "values": {"joint": "left_knee", "max_c": 72.4, "limit_c": 70.0, "margin_unit": "C"}}], out)
check("motor_hot: no name is '?'; back under, then over, is said again; no temperature, or not a number: not checked",
      bw.health(1.0, {"healthy": True, "motors": {"max_c": 20.0}}) == [] and "hottest servo, ?, at" in bw.health(2.0, {"healthy": True, "motors": {"max_c": 80.0}})[0]["summary"]
      and bw.health(3.0, {"healthy": True, "motors": {"max_c": "x"}}) == [] and bw.health(3.0, {"healthy": True}) == [])
bw = body.BodyWatch(LIM, ())
check("robot_unhealthy: healthy and not degraded: nothing", bw.health(0.0, {"healthy": True, "degraded": False}) == [])
out = bw.health(1.0, {"healthy": False, "reason": "bus down"})
check("robot_unhealthy: not healthy is major, with the reason; its fields as they stand", out == [{"kind": "robot_unhealthy", "severity": "major",
                                                                                                "summary": "robotd says it is not healthy: bus down",
                                                                                                "values": {"healthy": False, "degraded": False, "reason": "bus down"}}], out)
check("robot_unhealthy: the same verdict again is not said again", bw.health(2.0, {"healthy": False, "reason": "bus down"}) == [])
out = bw.health(3.0, {"healthy": True, "degraded": True, "reason": None})
check("robot_unhealthy: a different verdict is said; degraded alone is minor, with no reason in the words",
      [(o["severity"], o["summary"]) for o in out] == [("minor", "robotd says it is degraded")])
check("robot_unhealthy: healthy again forgets it; the same fault after it is said again", bw.health(4.0, {"healthy": True}) == []
      and len(bw.health(5.0, {"healthy": True, "degraded": True})) == 1 and len(bw.health(6.0, {"healthy": False})) == 1
      and bw.health(7.0, {"healthy": False}) == [])
check("robot_unhealthy: a hot motor and an unhealthy verdict in one answer: both, hot first", [o["kind"] for o in body.BodyWatch(LIM, ()).health(
    0.0, {"healthy": False, "motors": {"max_c": 99.0}})] == ["motor_hot", "robot_unhealthy"])
check("robot_unhealthy: a robot that does not say healthy is not healthy", len(body.BodyWatch(LIM, ()).health(0.0, {})) == 1)

HL = {"hot_c": 70.0}
HEALTH = {"battery_min_pct": 20.0, "battery_low_s": 10.0}
sw = body.StopWatch(HL, HEALTH)
check("StopWatch: the numbers it keeps", (sw.hot_c, sw.min_pct, sw.low_s, sw._low_since) == (70.0, 20.0, 10.0, None))
check("StopWatch: healthy, cool, charged: None", sw.health(0.0, {"healthy": True, "motors": {"max_c": 40.0}, "battery": {"percent": 80}}) is None)
check("StopWatch.motor_hot: at the limit it stops, under it does not; the words say the name (or ?), the temperature to 0 decimals, the limit as %g",
      sw.health(0.0, {"healthy": True, "motors": {"max_c": 70.0, "hottest": "k"}}) == ("motor_hot", "the hottest servo, k, is at 70 C, at or over 70 C")
      and sw.health(0.0, {"healthy": True, "motors": {"max_c": below(70.0)}}) is None
      and sw.health(0.0, {"healthy": True, "motors": {"max_c": 70.6}})[1] == "the hottest servo, ?, is at 71 C, at or over 70 C")
check("StopWatch.motor_hot: it is answered at every poll while it holds", sw.health(1.0, {"healthy": True, "motors": {"max_c": 99.0}}) is not None
      and sw.health(2.0, {"healthy": True, "motors": {"max_c": 99.0}}) is not None)
sw = body.StopWatch(HL, HEALTH)
check("StopWatch.battery_low: strictly under min_pct starts the hold; at it is fine", sw.health(0.0, {"healthy": True, "battery": {"percent": 20.0}}) is None and sw._low_since is None
      and sw.health(1.0, {"healthy": True, "battery": {"percent": below(20.0)}}) is None and sw._low_since == 1.0)
check("StopWatch.battery_low: under the hold no, at it yes, the words the percent to 0 decimals, the limit %g and the time to 0 decimals",
      sw.health(1.0 + below(10.0), {"healthy": True, "battery": {"percent": 15}}) is None
      and sw.health(11.0, {"healthy": True, "battery": {"percent": 14.6}}) == ("battery_low", "the battery is at 15 %, under 20 % for 10 s"))
check("StopWatch.battery_low: said at every poll while it holds; coming back over, or no reading, restarts the hold",
      sw.health(12.0, {"healthy": True, "battery": {"percent": 5}}) is not None and sw.health(13.0, {"healthy": True, "battery": {"percent": 50}}) is None
      and sw._low_since is None and sw.health(14.0, {"healthy": True, "battery": {"percent": 5}}) is None and sw._low_since == 14.0
      and sw.health(15.0, {"healthy": True}) is None and sw._low_since is None)
sw = body.StopWatch(HL, HEALTH)
check("StopWatch.battery: not a number is not checked", sw.health(0.0, {"healthy": True, "battery": {"percent": "5"}}) is None and sw._low_since is None
      and sw.health(0.0, {"healthy": True, "battery": {"percent": True}}) is None)
check("StopWatch.robot_unhealthy: not healthy stops, with the reason; degraded alone does not; no `healthy` is not healthy",
      sw.health(0.0, {"healthy": False, "reason": "bus"}) == ("robot_unhealthy", "robotd says it is not healthy: bus")
      and sw.health(0.0, {"healthy": False}) == ("robot_unhealthy", "robotd says it is not healthy")
      and sw.health(0.0, {"healthy": True, "degraded": True}) is None and sw.health(0.0, {})[0] == "robot_unhealthy")
check("StopWatch: the order is hot, then battery, then health", sw.health(0.0, {"healthy": False, "motors": {"max_c": 99.0}, "battery": {"percent": 0}})[0] == "motor_hot"
      and body.StopWatch(HL, {"battery_min_pct": 20.0, "battery_low_s": 0.0}).health(0.0, {"healthy": False, "battery": {"percent": 0}})[0] == "battery_low")

print("SMALL-MODULES " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
