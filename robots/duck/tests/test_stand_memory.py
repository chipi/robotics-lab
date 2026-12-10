"""--nav-fix stand-memory (nav/run.py Navigator._hold, glance_at): what the depth sensor sees while the duck stands for a look joins the
obstacle memory through _remember_frame, with each frame's own pose. From baseline A's ch3-s2 (tests/fixtures/stand_ch3_s2.json: the
step-look and glance at nav 35.62-39.75 s, the touched end of `box` in view from 36.03 to 37.93 s, 32 frames; the first touch came at 42.686 s
with the nearest remembered `box` point 24 cm from it, docs/wip/LEARNING-ARC-FINDINGS.md "The three contacts came from memory"). The
glance's own loop runs here with a stand-in looking plugin that replays the recorded frames; no simulator.
Run: cd robots/duck && uv run python tests/test_stand_memory.py"""

import collections
import json
import math
import sys
from pathlib import Path

from navcore.frames import Localizer
from duck_lab.nav.run import Navigator, load_tof
from navcore.side_drops import SuspectMemory
from duck_lab.plugins.tof8x8 import Tof8x8
from navcore.goals import NAV_FIXES, nav_fixes
from duck_lab.profile import load as load_profile
from duck_lab.replay import state_of

P = load_profile("sim")
FX = json.load(open(Path(__file__).parent / "fixtures" / "stand_ch3_s2.json"))
FACE = tuple(FX["touching_point_belief"])
BOX = FX["box_belief"]

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def outline_m(p):
    """The distance from p to the box's outline (2-D), as the evaluator measures it."""
    dx, dy = p[0] - BOX["pos"][0], p[1] - BOX["pos"][1]
    c, s = math.cos(-BOX["yaw"]), math.sin(-BOX["yaw"])
    lx, ly = c * dx - s * dy, s * dx + c * dy
    return math.hypot(max(abs(lx) - BOX["size"][0], 0.0), max(abs(ly) - BOX["size"][1], 0.0))


class Replay:
    """The looking plugin as the glance sees it: each tick the frames that have arrived reach the navigator's frame handler
    (the depth stream's thread, here in line), then the glance's hold() and view()."""
    capable = True

    def __init__(self, nav, tick_pose=None):
        self.nav, self.tick_pose = nav, tick_pose

    def look_at(self, target, pose, hold, view, tick_s=0.1):
        nav, due = self.nav, collections.deque(FX["frames"])
        for tk in FX["ticks"]:
            while due and due[0]["t"] <= tk["t"]:
                fr = due.popleft()
                st = state_of(fr)
                st["t_ns"] = fr["state_t_ns"]
                st["odom"]["position"][:2], st["odom"]["yaw"] = fr["pose"][:2], fr["pose"][2]      # the belief's own pose: the map is the odometry here
                nav._states.append((fr["state_t_ns"], st))
                nav._on_frame({"t_ns": fr["frame_t_ns"], "seq": fr["seq"], "rows": fr["rows"], "cols": fr["cols"],
                               "distance_mm": fr["distance_mm"], "status": fr["status"]})
            nav.loc.on_odom(int(tk["t"] * 1e9), tuple(self.tick_pose or tk["pose"]))
            hold()
            view()
        return {"frames": [], "bearing": 0.0, "rel": 0.0, "dist": 1.0, "t0": 0.0}

    def restore(self, hold, view, tick_s=0.1):
        pass


def navigator(fixes, tick_pose=None):
    """A Navigator with its sockets left out, the memory as the run had it before the stand, glancing at the recorded stand."""
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.configure(P)
    nav.scale, nav.loc = 1.0, Localizer(P.localisation.fix)
    nav.localisation.belief, nav.localisation.scale = nav.loc, 1.0
    nav.loc.map_from_odom = (0.0, 0.0, 0.0)
    nav.range = Tof8x8(P, mount=FX["tof"])         # the sensor as that run mounted it
    nav._t0, nav.runlog, nav._sid, nav._beat = 0.0, None, None, None
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav._ranges = collections.deque(maxlen=32)
    nav.floor_seen, nav._low, nav.glanced, nav.edges, nav.drops = set(), {}, [], [], []
    nav.suspects = SuspectMemory(P.sensors.tof8x8.side_drops.suspect_frames, P.sensors.tof8x8.side_drops.suspect_ratio,
                                 P.sensors.tof8x8.side_drops.clear_m)
    nav.blocked = [tuple(q) for q in FX["seed_blocked"]]
    nav._seen = {(round(q[0] / 0.03), round(q[1] / 0.03)) for q in nav.blocked}
    nav.nav_fixes = frozenset(fixes)
    nav.looking = Replay(nav, tick_pose)
    nav.records, nav.sent = [], []
    nav.record = lambda **row: nav.records.append(row)
    nav.move = lambda tw, **kw: nav.sent.append(tw)       # the held duck's command: the tick's own part (sync_memory, the robot) is not under test
    nav.frames_on = True
    return nav


def nearest(nav, p):
    return min((math.dist(q, p) for q in nav.blocked), default=math.inf)


def on_box(nav, within=0.05):
    return [q for q in nav.blocked if outline_m(q) < within]


check("stand-memory is a named navigator fix", "stand-memory" in NAV_FIXES, NAV_FIXES)
check("--nav-fix stand-memory parses (the payload's option), with another", nav_fixes("stuck-gap, stand-memory") == frozenset({"stand-memory", "stuck-gap"}))
check("the default is no fix: a navigator names none, so the stand is not remembered", Navigator.nav_fixes == frozenset())
check("the fixture's sensor is the sim's mount, as that run had it", FX["tof"] == load_tof("sim"), FX["tof"])
check("the recorded stand: the memory before it had no point within 20 cm of the touching point",
      len(FX["seed_blocked"]) == 9 and min(math.dist(q, FACE) for q in FX["seed_blocked"]) > 0.20,
      min(math.dist(q, FACE) for q in FX["seed_blocked"]))

# ---- off (the default): the glance does what it did, the memory has nothing from the stand ----------------------------------
off = navigator(())
out = off.glance_at((1.613, 0.31), (1.56, -0.05, 0.42))
check("off: the glance runs its loop and its held duck is commanded each tick", out["status"] in ("unseen", "floor") and len(off.sent) >= len(FX["ticks"]), (out["status"], len(off.sent)))
check("off: the memory is what it was (9 points), none from the stand", len(off.blocked) == 9, len(off.blocked))
check("off: the nearest remembered point to the touching point is still over 20 cm away", nearest(off, FACE) > 0.20, nearest(off, FACE))

# ---- on: the stand's frames go through _remember_frame ------------------------------------------------------------------------
on = navigator(("stand-memory",))
calls = []
real = on._remember_frame
on._remember_frame = lambda fv, pose: calls.append(fv.pose) or real(fv, pose)
out = on.glance_at((1.613, 0.31), (1.56, -0.05, 0.42))
check("on: the glance gives the same answer as off (its own result is not the memory's)", out["status"] == "floor" or out["status"] == "unseen", out["status"])
check("on: _remember_frame ran on the stand's frames (the same path as go_to's, its filters and all)", len(calls) >= 20, len(calls))
check("on: the memory gained points", len(on.blocked) >= 9 + 10, len(on.blocked))
check("on: the nearest remembered point to the touching point is within 3 cm of it (the analysis: 1.2 cm with every frame)",
      nearest(on, FACE) < 0.03, nearest(on, FACE))
check("on: points on the touched end of box: the 407 returns make 11 points on the 3 cm grid, 10 or more, none among the new further than 8 cm from its outline",
      len(on.blocked) - 9 >= 10 and all(outline_m(q) < 0.08 for q in on.blocked[9:]), (len(on_box(on)), max((outline_m(q) for q in on.blocked[9:]), default=0)))
check("on: the seed's points are kept and not repeated", on.blocked[:9] == [tuple(q) for q in FX["seed_blocked"]] and len(on.blocked) == len(set(on.blocked)))

# ---- the frame's own pose, not the tick's ----------------------------------------------------------------------------------------
away = navigator(("stand-memory",), tick_pose=(5.0, 5.0, 2.0))
away.glance_at((1.613, 0.31), (1.56, -0.05, 0.42))
check("on: a tick pose 4 m away changes nothing: the points are placed with the pose of the state each frame was paired with",
      nearest(away, FACE) < 0.03 and len(away.blocked) >= 9 + 10, (nearest(away, FACE), len(away.blocked)))

# ---- a frame the memory is not yet in the frame of is not remembered (_on_frame's own rule) ------------------------------------
late = navigator(("stand-memory",))
late.loc.memory_pending = lambda: True
late.glance_at((1.613, 0.31), (1.56, -0.05, 0.42))
check("on: while the belief's frame has moved from the memory's, nothing is remembered (the points would be moved twice)",
      len(late.blocked) == 9, len(late.blocked))

print("STAND-MEMORY", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
