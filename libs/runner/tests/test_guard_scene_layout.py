"""The runner's truth guard for a robot with no simulator files of its own (RFC-0038 step 10; outpost_runner/guard.py): the NXT's simulator, nxt-web, reads the
scene's own scene.json, so its truth is checked against the scene's boxes (what was simulated) and not against the duck's apartment layout, which the
NXT's registration has no folder for. Before this the runner exited (SystemExit from robots.sim_dir) when it built the guard for a goal on the NXT.
On the repository's apartment and the NXT's profile: a wall and a piece of furniture are contacts by the footprint, the stairs' treads are no contact and
the drop is the drop guard's, what rises above the robot's height (a table top, a desk) passes over it, and a robot that has simulator files is read as it was.
Run: cd libs/runner && uv run python tests/test_guard_scene_layout.py"""

import json
import os
import tempfile
import types
from pathlib import Path

from outpost_runner import guard, robots
from runfile import installation, scenefile
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
# the duck's profile is found through the registry: an installation of this test's own, so the machine's (or CI's lack of one) does not decide it
tmp = Path(tempfile.mkdtemp(prefix="guard-scene-"))
(tmp / "installation.json").write_text(json.dumps({"installation": 1, "robots": {"duck": {"registration": str(REPO / "robots" / "duck" / "registration.json")}}}))
os.environ[installation.ENV] = str(tmp / "installation.json")
apt = scenefile.load("apartment")
nxt = load_profile(REPO / "robots" / "nxt-shooterbot" / "profile.json", "sim")
real_get = robots.get
robots.get = lambda name=None: types.SimpleNamespace(NAME="nxt-shooterbot", SIM=None)
try:
    g = guard.TruthGuard([{"name": "contact"}, {"name": "drop_clearance", "m": 0.15}], profile=nxt, scene=apt)
    names = {o["name"] for o in g.obs}
    check("the guard is built for a robot with no simulator files: no exit, the scene's boxes are its obstacles", len(g.obs) > 40 and "wall_south" in names and "bed_base" in names, len(g.obs))
    check("... without the stairs' treads (the hole is the drop guard's), and the drop is the scene's", not any(n.startswith("stair") for n in names)
          and [d["name"] for d in g.drops] == ["stairs"], (sorted(n for n in names if n.startswith("stair")), [d["name"] for d in g.drops]))
    check("... and without what rises above the robot's height (0.12 m): a table top and a desk top pass over it, their legs do not",
          "liv_table" not in names and "off_desk" not in names and "liv_table_l1" in names and "off_desk_l1" in names, sorted(n for n in names if "table" in n or "desk" in n))
    check("a pose in the open corridor, away from the stairs, breaks nothing", g.check((-0.7, -2.0, 0.0), 0.05) is None, g.check((-0.7, -2.0, 0.0), 0.05))
    hit = g.check((0.5, 2.6, 0.0), 0.05)
    check("a pose in the bedroom's wall is a contact, by the footprint (0.10 m)", hit and hit[0] == "contact" and "wC_n" in hit[1], hit)
    check("a pose on the stairs is the drop guard's, not a contact with a tread", (g.check((-0.2, -1.0, 0.0), 0.05) or ("",))[0] == "drop_clearance", g.check((-0.2, -1.0, 0.0), 0.05))
    check("a pose at the table's centre, under its top, is no contact: the top passes over the robot", g.check((-2.8, -1.0, 0.0), 0.05) is None)
    check("a goal that names no truth guardrail checks nothing", guard.TruthGuard([], profile=nxt, scene=apt).check((0.5, 2.6, 0.0), 0.05) is None)

    # a robot that has simulator files keeps reading them (the duck's layout is its own)
    robots.get = lambda name=None: types.SimpleNamespace(NAME="duck", SIM=REPO / "robots" / "duck" / "sim")
    duck = load_profile(REPO / "robots" / "duck" / "profile.json", "sim")
    obs, drops = guard.load_layout(apt, height_m=duck.get("footprint.height_m"))
    check("a robot with simulator files is checked against its layout file, as it was: not the scene's boxes", obs and {o["name"] for o in obs} != names, len(obs))
finally:
    robots.get = real_get

print()
print("GUARD SCENE LAYOUT", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
