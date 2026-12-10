"""The navigator takes what is a robot's own from the `kit` its class carries (RFC-0038 step 6b, S3), not from the duck's modules: each
piece is replaced here by another and the navigator is asked to act on it. A navigator that read the duck's joints, recovery numbers or
plugin loader directly passes the existing tests and fails these. No simulator.
Run: cd robots/duck && uv run python tests/test_navigator_kit.py"""

import dataclasses
import math
import sys
import types

from duck_lab.nav import recovery as duck_recovery
from duck_lab.nav.kit import DUCK_KIT
from duck_lab.nav.run import Navigator
from duck_lab.profile import load
from navcore.interfaces import no_calibration
from navcore.mapsource import LiveMap

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REAL = load(None)


def other(**fields):
    """A navigator class whose kit differs from the duck's in `fields`."""
    return type("Other", (Navigator,), {"kit": dataclasses.replace(DUCK_KIT, **fields)})


# ---- the joints ----------------------------------------------------------------------------------------------------------------------
Joints = other(joints=("a", "b"))
nav = Joints.__new__(Joints)
nav._init_capture()
nav.range, nav._fv, nav.sense = None, None, {}
vals = nav._signal_values({"joints": [0.25, 0.5]})
check("the signals name the kit's joints: two joints given, two joint_ values with those names", vals.get("joint_a") == 0.25 and vals.get("joint_b") == 0.5
      and not [k for k in vals if k.startswith("joint_") and k not in ("joint_a", "joint_b")], vals)
vals = nav._signal_values({"joints": [0.25] * 15})
check("... a list of another length is not read as joints", not [k for k in vals if k.startswith("joint_")], vals)

heard = []
nav._head = types.SimpleNamespace(update=lambda t, walking, by_name: heard.append(by_name))
nav._t0, nav._walking = 0.0, True
nav._check_head({"joints": [0.1, 0.2]})
check("the head watch is given the joints by the kit's names", heard == [{"a": 0.1, "b": 0.2}], heard)
heard.clear()
nav._check_head({"joints": [0.1] * 15})
check("... and not a list of the duck's length", heard == [], heard)

Duck = Navigator
nav = Duck.__new__(Duck)
nav._init_capture()
nav.range, nav._fv, nav.sense = None, None, {}
check("the duck's own kit gives the duck's fifteen joints", len([k for k in nav._signal_values({"joints": [0.0] * 15}) if k.startswith("joint_")]) == 15)

# ---- the recovery ---------------------------------------------------------------------------------------------------------------------
from navcore.follow import Twist  # noqa: E402
from navcore.grid import EmptyMap  # noqa: E402

calls = []


class Rec:
    """A recovery whose every number and call is its own and says it was asked."""
    CREEP_M, CREEP_FLOOR_MM, ARC_CLEAR_MM, MAX_ATTEMPTS = 0.07, 500, 400, 1

    @staticmethod
    def hazard(pose, drops, obstacles):
        calls.append("hazard")
        return None

    @staticmethod
    def drop_ahead(pose, drops):
        calls.append("drop_ahead")
        return False

    @staticmethod
    def projected_room(pose, points, ahead_m):
        calls.append(("projected_room", ahead_m))
        return 0.4, 0.5

    @staticmethod
    def creep_gains_room(a, b, c):
        calls.append("creep_gains_room")
        return True

    @staticmethod
    def arc_room_ok(room, footprint):
        calls.append("arc_room_ok")
        return True

    @staticmethod
    def choose(attempt, clear_mm, drop_in_front, haz, creep_ok=True, arc_ok=True):
        calls.append(("choose", attempt))
        return "stand"

    @staticmethod
    def pose_refusal(out):
        calls.append("pose_refusal")
        return out.get("status") == "refused"

    @staticmethod
    def turn_away(pose, point):
        return 1.0


Mine = other(recovery=Rec)
fake = types.SimpleNamespace(
    kit=Mine.kit, localisation=types.SimpleNamespace(pose=lambda: (0.0, 0.0, 0.0)), hazards=lambda: [], blocked=[], pivot_obstacle_m=0.1,
    costs_here=lambda pose: (_ for _ in ()).throw(EmptyMap("none")), range=types.SimpleNamespace(nearest_mm=lambda: 900), fp=REAL.footprint,
    survey=lambda: True, record=lambda **row: calls.append(row.get("event")), loco=REAL.locomotion)
Navigator.recover(fake, 2)
check("recover asks the kit's recovery: the hazard, the drop ahead, the room a creep of ITS length leaves (EmptyMap: projected), the two room "
      "tests and then its choice for this attempt",
      calls == ["hazard", "drop_ahead", ("projected_room", 0.07), "creep_gains_room", "arc_room_ok", ("choose", 2), "recovery"], calls)

walked = types.SimpleNamespace(kit=Mine.kit, localisation=types.SimpleNamespace(pose=lambda: (0.0, 0.0, 0.0)), blocked=[], abort=None,
                               range=types.SimpleNamespace(nearest_mm=lambda: 450), _fv=None, cliff_stop_m=0.6, move=lambda tw, **k: None)
check("a creep needs the kit's CREEP_FLOOR_MM and what is left to go (500 + 70): a sensor at 450 mm stops it ('no room ahead'), though the "
      "duck's own 150 + 100 would let it go",
      Navigator._walk(walked, 0.0, 0.07, 0.1, 0.0) == "no room ahead")
walked.range = types.SimpleNamespace(nearest_mm=lambda: 350)
check("an arc needs the kit's ARC_CLEAR_MM (400): 350 mm stops it, though the duck's 300 would let it go",
      Navigator._walk(walked, 0.7, 0.0, 0.1, 1.0) == "no room ahead")
walked.range = types.SimpleNamespace(nearest_mm=lambda: 450)
check("... and 450 mm is room for it (the walk then ends by its time)",
      Navigator._walk(walked, 0.7, 0.0, 0.1, 1.0, timeout_s=0.0) == "time")

calls.clear()
legs = []
leg = types.SimpleNamespace(kit=Mine.kit, recover_refusals=True, abort=None, fp=REAL.footprint, sense={}, goal_clearance_m=None,
                            record=lambda **row: None, come_to_rest=lambda: None, recover=lambda n: legs.append(n),
                            _go_to=lambda goal, t: {"status": "refused", "why": "no room to turn"})
leg._leg = lambda goal, t: Navigator._leg(leg, goal, t)
out = Navigator.go_to(leg, (1.0, 1.0), 100.0)
check("go_to retries a pose refusal as often as the kit's MAX_ATTEMPTS says (1, the duck's is 3) and asks the kit what a pose refusal is",
      legs == [0] and out["status"] == "refused" and "pose_refusal" in calls, (legs, calls))

# ---- the plugins and the local controller -----------------------------------------------------------------------------------------------
asked = []
mine = types.SimpleNamespace(name="mine", version=1, ident="mine@1", lateral=False, reset=lambda: None, bind=lambda p: None,
                             describe=lambda: {"ident": "mine@1"})
Plug = other(load_plugins=lambda p: (asked.append(("load", p.id)), DUCK_KIT.load_plugins(p))[1],
             local_controller=lambda p, setting, tick_s: (asked.append(("controller", setting, tick_s)), mine)[1])
nav = Plug.__new__(Plug)
nav._init_capture()
nav.configure(REAL, {"name": "x"})
check("configure builds its plugins and its local controller through the kit (the controller is handed the run's override and the tick)",
      asked == [("load", "duck"), ("controller", {"name": "x"}, 0.1)] and nav.controller is mine and nav.locomotion is nav.plugins["locomotion"], asked)
check("a controller that is not rules@1 is recorded with each tick (its decision, the follower's command as requested)",
      set(nav._local_record(Twist(0.1, 0.2), Twist(0.3, 0.4))) == {"requested", "local"})
mine.ident = "rules@1"
check("... one that is rules@1 (the core's RULES) adds nothing", nav._local_record(Twist(0.1, 0.2), Twist(0.3, 0.4)) == {})

# ---- the sensor's mount ------------------------------------------------------------------------------------------------------------------
Mount = other(calibration=lambda p: {"sensor": {"pitch_offset_deg": 9.0, "range_kind": "mine"}})
nav = Mount.__new__(Mount)
nav._init_capture()
nav.configure(REAL)
check("the calibration event's extra keys are the kit's, under the key it names", nav.cal_fields == {"sensor": {"pitch_offset_deg": 9.0, "range_kind": "mine"}},
      nav.cal_fields)
nav = Navigator.__new__(Navigator)
nav._init_capture()
nav.configure(REAL)
check("... and the duck's is `tof`, the profile's sensors.tof8x8.mount", nav.cal_fields == {"tof": {"pitch_offset_deg": 3.0, "range_kind": "axial"}}, nav.cal_fields)
Bare = other(calibration=no_calibration)
nav = Bare.__new__(Bare)
nav._init_capture()
nav.configure(REAL)
check("... a kit that gives none adds none: no `tof` and no `sensor`", nav.cal_fields == {}, nav.cal_fields)

# ---- the map's source ---------------------------------------------------------------------------------------------------------------------
args = []
loc = types.SimpleNamespace(name="stub", live_map=True, grid=lambda *a: (args.append(("localisation", a)), {"from": "localisation"})[1])
src = types.SimpleNamespace(grid=lambda *a: (args.append(("source", a)), {"from": "source"})[1])
base = dict(sync_memory=lambda: None, localisation=loc, frames_on=True, fix_fault=(1.0, 0.1, 0.2), fault_grid=True, _t0=5.0)
check("the planner's grid is its map source's alone (RFC-0038 step 6e): with the localisation's LiveMap, the localisation plugin's, asked with the frames flag, the fix fault, the grid fault and t0",
      Navigator.mapd_grid(types.SimpleNamespace(map_source=LiveMap(loc), **base)) == {"from": "localisation"}
      and args == [("localisation", (True, (1.0, 0.1, 0.2), True, 5.0))], args)
nav = Navigator.__new__(Navigator)
nav._init_capture()
nav.configure(REAL)
check("the duck's map source, once configured, is the core's LiveMap over its own mapd localisation, and it is live",
      isinstance(nav.map_source, LiveMap) and nav.map_source.localisation is nav.localisation and nav.map_source.live is True
      and nav.localisation.live_map is True and nav.map_source.ident == "live_map@1", nav.map_source)
nav = Navigator.__new__(Navigator)
nav._init_capture()
mine = types.SimpleNamespace(grid=lambda *a: {})
nav.map_source = mine
nav.configure(REAL)
check("a map source a run gave before configure is kept, not replaced by the localisation's", nav.map_source is mine)
args.clear()
check("with one it is that source's, asked the same, and the localisation is not asked",
      Navigator.mapd_grid(types.SimpleNamespace(map_source=src, **base)) == {"from": "source"} and args == [("source", (True, (1.0, 0.1, 0.2), True, 5.0))], args)
check("the navigator class has no map source of its own (configure gives one)", Navigator.map_source is None)

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
