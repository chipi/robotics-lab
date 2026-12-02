"""Contact and proximity (ADR-0029): the footprint circle is a proximity alert when the simulator or MuJoCo judges contact (labrunner.contact),
and still the contact where nothing else can (contact_by "circle"). The checker is faked here: a script that prints what
robots/duck/sim/contacts.py --json prints (its own test, make test-contacts, runs MuJoCo)."""

import json
import sys
import tempfile
from pathlib import Path

from labrunner import contact
from labrunner.judge import Judge
from labrunner.scene import Scene, slab, wall
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="contact-"))
rover = {"profile_version": 1, "id": "rover", "label": "Rover", "kind": "rover",       # labrunner tests/test_import.py's
         "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                       "physicalParameters": {"maximumSpeed": 0.5}},
         "control": {}, "footprint": {"radius_m": 0.5, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
         "judge": {"fall_z_m": 0.3, "drop_margin_m": 0.15, "reached_m": 0.6, "bounds_margin_m": 0.05},
         "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1"}, "variants": {"sim": {}, "real": {}}}
(tmp / "rover.json").write_text(json.dumps(rover))
prof = load_profile(tmp / "rover.json", "sim")
room = Scene("r", "r", [wall("w", 1.0, -1.0, 1.0, 1.0)], [slab("floor", -2.0, 2.0, -2.0, 2.0)], (0.5, 0.0), "reach", 30.0)

j = Judge(room, profile=prof, contact_by="mujoco")
hit = j.check(1.0, (0.55, 0.0, 0.0), 0.4)
check("mujoco: inside the circle (0.43 m from the wall, under 0.5) breaks nothing", hit is None and j.broken is None, hit)
check("... it is the run's first proximity alert: time, obstacle, distance", j.proximity == {"t": 1.0, "obstacle": "w", "clearance_m": 0.43}
      and j.proximity_samples == 1, j.proximity)
fell = j.check(2.0, (0.55, 0.0, 0.0), 0.25)
check("must fail: ... and it does not hide a fall after it (the judge keeps only its first invariant)", fell and fell["rule"] == "fall", fell)
v = Judge(room, profile=prof, contact_by="mujoco")
v.check(1.0, (0.55, 0.0, 0.0), 0.4)
out = v.verdict({"status": "reached"}, (0.5, 0.0, 0.0))
check("mujoco: a run with only a proximity alert passes, the alert in its stats", out["pass"] and out["proximity"]["obstacle"] == "w"
      and out["proximity_samples"] == 1, out)
c = Judge(room, profile=prof)
hit = c.check(1.0, (0.55, 0.0, 0.0), 0.4)
check("must fail: circle (the default): inside the circle is the contact, as before", hit and hit["rule"] == "contact", hit)
check("... and recorded as a proximity alert too", c.proximity is not None and c.proximity["clearance_m"] == 0.43, c.proximity)
try:
    Judge(room, profile=prof, contact_by="guess")
    check("an unknown contact_by is refused", False)
except ValueError:
    check("an unknown contact_by is refused", True)


def fake(name: str, body: str) -> list:
    f = tmp / f"{name}.py"
    f.write_text(body)
    return [sys.executable, str(f)]


BASE = {"pass": True, "failed": [], "status": "reached"}
TOUCH = {"run": "x", "samples": 1000, "posed": 40, "joints": "recorded", "gaps": {"door_s": {"gap_m": -0.0021, "t": 12.5}},
         "contacts": [{"t": 12.5, "depth_m": 0.0012, "obstacle": "door_s", "part": "foot_left"},
                      {"t": 12.55, "depth_m": 0.0021, "obstacle": "door_s", "part": "foot_left"}]}
v = contact.judged(BASE, fake("touch", f"print({json.dumps(json.dumps([TOUCH]))})"), tmp)
check("must fail: a MuJoCo contact fails the run, said as the judge's invariants are (contact at T s)",
      v["pass"] is False and v["failed"] == ["contact at 12.5 s: foot_left into door_s, 2.1 mm deep (MuJoCo)"], v)
check("... with its record: samples in contact, the deepest, the part, the gaps", v["contact"]["contact_samples"] == 2
      and v["contact"]["deepest_m"] == 0.0021 and v["contact"]["part"] == "foot_left" and v["contact"]["gap_m"] == {"door_s": -0.0021}, v["contact"])
clear = {**TOUCH, "contacts": [], "gaps": {"door_s": {"gap_m": 0.004, "t": 12.5}}}
v = contact.judged(BASE, fake("clear", f"print({json.dumps(json.dumps([clear]))})"), tmp)
check("no contact: the verdict stands, the gaps recorded", v["pass"] is True and v["failed"] == [] and v["contact"]["checked"]
      and v["contact"]["gap_m"] == {"door_s": 0.004}, v)
v = contact.judged(BASE, fake("crash", "import sys; sys.exit('no scene.xml')"), tmp)
check("must fail: a checker that fails leaves the run without a verdict, saying why", v["pass"] is None
      and v["no_verdict"].startswith("contact_unchecked: the checker ended 1") and "no scene.xml" in v["contact"]["why"], v)
old = {**clear, "joints": "none recorded: no samples checked (give --key)"}
v = contact.judged(BASE, fake("old", f"print({json.dumps(json.dumps([old]))})"), tmp)
check("must fail: no joints recorded is no check: no verdict", v["pass"] is None and "joints" in v["no_verdict"], v)
low = contact.judged({**BASE, "pass": None, "no_verdict": "rtf_low: 0.8 under 0.95"}, fake("touch2", f"print({json.dumps(json.dumps([TOUCH]))})"), tmp)
check("a run already without a verdict (rtf_low) keeps it, the contact recorded beside", low["pass"] is None
      and low["no_verdict"].startswith("rtf_low") and low["contact"]["contact_samples"] == 2, low)


v = contact.judged({**BASE, "contact": {"by": "simulator", "checked": True}}, fake("touch3", f"print({json.dumps(json.dumps([TOUCH]))})"),
                   tmp, decide=False)
check("decide=False (the simulator's touches decided): the checker's contacts are recorded as repose and change nothing",
      v["pass"] is True and v["failed"] == [] and v["contact"]["by"] == "simulator" and v["contact"]["repose"]["contact_samples"] == 2, v)
v = contact.judged({**BASE, "contact": {"by": "simulator", "checked": True}}, fake("crash2", "import sys; sys.exit('boom')"), tmp, decide=False)
check("... and a checker that fails then leaves the verdict standing, saying why", v["pass"] is True and v["contact"]["repose"]["checked"] is False
      and "boom" in v["contact"]["repose"]["why"], v)

OBST = {"door_s", "door_n"}
T = [{"t": 12.31, "sample_t": 12.35, "part": "foot_left", "other": "door_s", "depth_m": 0.0004, "steps": 2},
     {"t": 12.36, "sample_t": 12.4, "part": "foot_left", "other": "door_s", "depth_m": 0.0011, "steps": 4},
     {"t": 3.0, "sample_t": 3.05, "part": "foot_left", "other": "rug", "depth_m": 0.002, "steps": 10}]
v = contact.from_touches(BASE, T, OBST, 900)
check("must fail: the simulator's touch into an obstacle fails the run, at the first touch, the deepest's part and depth",
      v["pass"] is False and v["failed"] == ["contact at 12.31 s: foot_left into door_s, 1.1 mm deep (the simulator, in 2 samples of 50 ms)"], v)
check("... a world geom the scene does not call an obstacle (a floor, a rug) is not a contact", v["contact"]["contact_samples"] == 2, v["contact"])
v = contact.from_touches(BASE, T[2:], OBST, 900)
check("no touch into an obstacle: the verdict stands", v["pass"] is True and v["contact"] == {"by": "simulator", "checked": True,
      "contact_samples": 0, "floor_samples": 900}, v)
v = contact.from_touches(BASE, [], OBST, 0)
check("must fail: no floor touch in the whole run is a dead touches op, not a clean run: no verdict", v["pass"] is None
      and "not live" in v["no_verdict"] and v["contact"]["by"] == "simulator", v)


class NoDuck:
    pass


class Duck:
    microduck_rl = tmp / "no-checkout"


check("a host with no Pollen checkout (the NXT's) has no checker: the circle judges", contact.checker(NoDuck()) is None
      and contact.circle_host(NoDuck()))
check("must fail: a duck host is never judged by the circle, with or without a checker (no verdict instead, in challenge.py)",
      not contact.circle_host(Duck()) and contact.checker(Duck()) is None)
v = contact.unchecked(BASE, "a duck host with neither", by="none")
check("... its runs say why they have no verdict", v["pass"] is None and v["no_verdict"].startswith("contact_unchecked") and v["contact"]["by"] == "none", v)

print("CONTACT", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
