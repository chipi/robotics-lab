"""Contact and proximity (ADR-0029): the footprint circle is a proximity alert when the simulator or MuJoCo evaluates contact (outpost_runner.contact),
and still the contact where nothing else can (contact_by "circle"). The host kind's contact source says which (outpost_host.contacts, its own
tests); what each source's reading does to a verdict is evaluated here. The checker is faked here: a script that prints what
robots/duck/sim/contacts.py --json prints (its own test, make test-contacts, runs MuJoCo)."""

import json
import sys
import tempfile
import types
from pathlib import Path

from outpost_runner import contact, robots
from outpost_host.contactsource import SIM_STEP_S, Source
from outpost_runner.evaluator import Evaluator
from outpost_runner.scene import Scene, slab, wall
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="contact-"))
rover = {"profile_version": 3, "id": "rover", "label": "Rover", "kind": "rover",       # outpost_runner tests/test_import.py's
         "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                       "physicalParameters": {"maximumSpeed": 0.5}},
         "control": {}, "footprint": {"radius_m": 0.5, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
         "evaluator": {"fall_z_m": 0.3, "drop_margin_m": 0.15, "reached_m": 0.6, "bounds_margin_m": 0.05},
         "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1"}, "variants": {"sim": {}, "real": {}}}
(tmp / "rover.json").write_text(json.dumps(rover))
prof = load_profile(tmp / "rover.json", "sim")
room = Scene("r", "r", [wall("w", 1.0, -1.0, 1.0, 1.0)], [slab("floor", -2.0, 2.0, -2.0, 2.0)], (0.5, 0.0), "reach", 30.0)

j = Evaluator(room, profile=prof, contact_by="mujoco")
hit = j.check(1.0, (0.55, 0.0, 0.0), 0.4)
check("mujoco: inside the circle (0.43 m from the wall, under 0.5) breaks nothing", hit is None and j.broken is None, hit)
check("... it is the run's first proximity alert: time, obstacle, distance", j.proximity == {"t": 1.0, "obstacle": "w", "clearance_m": 0.43}
      and j.proximity_samples == 1, j.proximity)
fell = j.check(2.0, (0.55, 0.0, 0.0), 0.25)
check("must fail: ... and it does not hide a fall after it (the evaluator keeps only its first invariant)", fell and fell["rule"] == "fall", fell)
v = Evaluator(room, profile=prof, contact_by="mujoco")
v.check(1.0, (0.55, 0.0, 0.0), 0.4)
out = v.verdict({"status": "reached"}, (0.5, 0.0, 0.0))
check("mujoco: a run with only a proximity alert passes, the alert in its stats", out["pass"] and out["proximity"]["obstacle"] == "w"
      and out["proximity_samples"] == 1, out)
c = Evaluator(room, profile=prof)
hit = c.check(1.0, (0.55, 0.0, 0.0), 0.4)
check("must fail: circle (the default): inside the circle is the contact, as before", hit and hit["rule"] == "contact", hit)
check("... and recorded as a proximity alert too", c.proximity is not None and c.proximity["clearance_m"] == 0.43, c.proximity)
try:
    Evaluator(room, profile=prof, contact_by="guess")
    check("an unknown contact_by is refused", False)
except ValueError:
    check("an unknown contact_by is refused", True)


# the proximity alert's own distance (footprint.alert_m, ADR-0029): the alert reads it, falling back to radius_m; the circle contact
# (contact_by "circle") stays the radius
wide = {**rover, "footprint": {**rover["footprint"], "alert_m": 0.6}}
(tmp / "wide.json").write_text(json.dumps(wide))
wprof = load_profile(tmp / "wide.json", "sim")
w = Evaluator(room, profile=wprof, contact_by="mujoco")
w.check(1.0, (0.43, 0.0, 0.0), 0.4)          # 0.55 m from the wall (its outline 0.02 m beyond x 1.0): outside the circle (0.5), inside the alert (0.6)
check("alert_m: a trunk 0.55 m from the wall (radius 0.5, alert 0.6) is a proximity alert, and breaks nothing",
      w.proximity == {"t": 1.0, "obstacle": "w", "clearance_m": 0.55} and w.proximity_samples == 1 and w.broken is None, w.proximity)
check("... and the alert distance used is recorded with the stats, so a reader knows which ring the run had", w.stats()["alert_m"] == 0.6, w.stats())
n = Evaluator(room, profile=prof, contact_by="mujoco")
n.check(1.0, (0.43, 0.0, 0.0), 0.4)
check("no alert_m in the profile: the alert is the radius, as before (0.55 m is no alert), and the stats say 0.5",
      n.proximity is None and n.proximity_samples == 0 and n.stats()["alert_m"] == 0.5, (n.proximity, n.stats().get("alert_m")))
wc = Evaluator(room, profile=wprof)
check("must fail: contact_by circle, 0.55 m with alert 0.6: still no contact (the circle is the radius, 0.5)", wc.check(1.0, (0.43, 0.0, 0.0), 0.4) is None
      and wc.proximity is not None, wc.broken)
hit = wc.check(2.0, (0.53, 0.0, 0.0), 0.4)
check("... and 0.45 m is the contact, said by the footprint 0.5 m, not the alert", hit and hit["rule"] == "contact" and "under the footprint 0.5 m" in hit["why"], hit)


def fake(name: str, body: str) -> list:
    f = tmp / f"{name}.py"
    f.write_text(body)
    return [sys.executable, str(f)]


BASE = {"pass": True, "failed": [], "status": "reached"}
TOUCH = {"run": "x", "samples": 1000, "posed": 40, "joints": "recorded", "gaps": {"door_s": {"gap_m": -0.0021, "t": 12.5}},
         "contacts": [{"t": 12.5, "depth_m": 0.0012, "obstacle": "door_s", "part": "foot_left"},
                      {"t": 12.55, "depth_m": 0.0021, "obstacle": "door_s", "part": "foot_left"}]}
v = contact.evaluated(BASE, fake("touch", f"print({json.dumps(json.dumps([TOUCH]))})"), tmp)
check("must fail: a MuJoCo contact fails the run, said as the evaluator's invariants are (contact at T s)",
      v["pass"] is False and v["failed"] == ["contact at 12.5 s: foot_left into door_s, 1.2 mm deep; deepest foot_left into door_s, 2.1 mm at 12.55 s (MuJoCo)"], v)
check("... with its record: samples in contact, the deepest, the part, the gaps", v["contact"]["contact_samples"] == 2
      and v["contact"]["deepest_m"] == 0.0021 and v["contact"]["part"] == "foot_left" and v["contact"]["gap_m"] == {"door_s": -0.0021}, v["contact"])
check("... and the first touch's own part, obstacle and depth beside the deepest's", (v["contact"]["first_t"], v["contact"]["first_part"],
      v["contact"]["first_obstacle"], v["contact"]["first_depth_m"], v["contact"]["deepest_t"]) == (12.5, "foot_left", "door_s", 0.0012, 12.55), v["contact"])
clear = {**TOUCH, "contacts": [], "gaps": {"door_s": {"gap_m": 0.004, "t": 12.5}}}
v = contact.evaluated(BASE, fake("clear", f"print({json.dumps(json.dumps([clear]))})"), tmp)
check("no contact: the verdict stands, the gaps recorded", v["pass"] is True and v["failed"] == [] and v["contact"]["checked"]
      and v["contact"]["gap_m"] == {"door_s": 0.004}, v)
v = contact.evaluated(BASE, fake("crash", "import sys; sys.exit('no scene.xml')"), tmp)
check("must fail: a checker that fails leaves the run without a verdict, saying why", v["pass"] is None
      and v["no_verdict"].startswith("contact_unchecked: the checker ended 1") and "no scene.xml" in v["contact"]["why"], v)
old = {**clear, "joints": "none recorded: no samples checked (give --key)"}
v = contact.evaluated(BASE, fake("old", f"print({json.dumps(json.dumps([old]))})"), tmp)
check("must fail: no joints recorded is no check: no verdict", v["pass"] is None and "joints" in v["no_verdict"], v)
low = contact.evaluated({**BASE, "pass": None, "no_verdict": "rtf_low: 0.8 under 0.95"}, fake("touch2", f"print({json.dumps(json.dumps([TOUCH]))})"), tmp)
check("a run already without a verdict (rtf_low) keeps it, the contact recorded beside", low["pass"] is None
      and low["no_verdict"].startswith("rtf_low") and low["contact"]["contact_samples"] == 2, low)


v = contact.evaluated({**BASE, "contact": {"by": "simulator", "checked": True}}, fake("touch3", f"print({json.dumps(json.dumps([TOUCH]))})"),
                   tmp, decide=False)
check("decide=False (the simulator's touches decided): the checker's contacts are recorded as repose and change nothing",
      v["pass"] is True and v["failed"] == [] and v["contact"]["by"] == "simulator" and v["contact"]["repose"]["contact_samples"] == 2, v)
v = contact.evaluated({**BASE, "contact": {"by": "simulator", "checked": True}}, fake("crash2", "import sys; sys.exit('boom')"), tmp, decide=False)
check("... and a checker that fails then leaves the verdict standing, saying why", v["pass"] is True and v["contact"]["repose"]["checked"] is False
      and "boom" in v["contact"]["repose"]["why"], v)

OBST = {"door_s", "door_n"}
T = [{"t": 12.31, "sample_t": 12.35, "part": "foot_left", "other": "door_s", "depth_m": 0.0004, "steps": 2},
     {"t": 12.36, "sample_t": 12.4, "part": "foot_left", "other": "door_s", "depth_m": 0.0011, "steps": 4},
     {"t": 3.0, "sample_t": 3.05, "part": "foot_left", "other": "rug", "depth_m": 0.002, "steps": 10}]
v = contact.from_touches(BASE, T, OBST, 900, SIM_STEP_S)
check("must fail: the simulator's touch into an obstacle fails the run, at the first touch, and says the deepest apart",
      v["pass"] is False and v["failed"] == ["contact at 12.31 s: foot_left into door_s, 0.4 mm deep; deepest foot_left into door_s, 1.1 mm at 12.36 s "
                                  "(the simulator, in 2 samples of 50 ms)"], v)
check("... a world geom the scene does not call an obstacle (a floor, a rug) is not a contact", v["contact"]["contact_samples"] == 2, v["contact"])

# baseline-A's ch3-s2 (rep1, v1): the first touch was jaw_soft 0.9 mm at 42.686 s, the deepest ankle_left 1.8 mm 1.7 s later. The fixture is the
# touches the run's 947 samples took (the log up to the verdict), their `t` the sampler's clock, polled by the source as the sampler does.
rec = Source("simulator", SIM_STEP_S, None, frozenset({"floor"}))
for line in (Path(__file__).parent / "fixtures" / "ch3-s2-touches.jsonl").read_text().splitlines():
    r = json.loads(line)
    rec.poll(types.SimpleNamespace(t=r["t"], sim_time=r["sim_time"], touches=r["touches"]))
v = contact.from_touches(BASE, rec.touches, {"box"}, 947, SIM_STEP_S)
c = v["contact"]
check("ch3-s2: the first touch's part, obstacle, depth and time are recorded as the first touch's", (c["first_t"], c["first_part"], c["first_obstacle"],
      c["first_depth_m"]) == (42.686, "jaw_soft", "box", 0.00088), c)
check("... the deepest keeps its meaning: its part, obstacle and depth, and when", (c["part"], c["obstacle"], c["deepest_m"], c["deepest_t"])
      == ("ankle_left", "box", 0.00182, 44.391) and c["contact_samples"] == 74, c)
check("... the verdict names the first touch's part at the first time, and the deepest apart, not the deepest's part at the first time",
      v["failed"] == ["contact at 42.686 s: jaw_soft into box, 0.9 mm deep; deepest ankle_left into box, 1.8 mm at 44.391 s "
                      "(the simulator, in 74 samples of 50 ms)"], v["failed"])
one = contact.from_touches(BASE, [T[1]], OBST, 900, SIM_STEP_S)
check("a run whose first touch is its deepest says it once, as before", one["failed"] == ["contact at 12.36 s: foot_left into door_s, 1.1 mm deep "
      "(the simulator, in 1 samples of 50 ms)"] and one["contact"]["first_part"] == "foot_left" and one["contact"]["first_depth_m"] == 0.0011, one)
v = contact.from_touches(BASE, T[2:], OBST, 900, SIM_STEP_S)
check("no touch into an obstacle: the verdict stands", v["pass"] is True and v["contact"] == {"by": "simulator", "step_s": 0.005, "checked": True,
      "contact_samples": 0, "floor_samples": 900}, v)
v = contact.from_touches(BASE, [], OBST, 0, SIM_STEP_S)
check("must fail: no floor touch in the whole run is a dead touches op, not a clean run: no verdict", v["pass"] is None
      and "not live" in v["no_verdict"] and v["contact"]["by"] == "simulator" and v["contact"]["step_s"] == 0.005, v)


# where the checker's script is: the selected robot's simulator folder, given to the host kind (simhost imports no robot)
real_get = robots.get
robots.get = lambda name=None: types.SimpleNamespace(NAME="rover", SIM=tmp)
check("the checker's script is the selected robot's, in its simulator folder", contact.checker_script() == tmp / "contacts.py", contact.checker_script())
robots.get = lambda name=None: types.SimpleNamespace(NAME="rover", SIM=None)
check("must fail: a robot with no simulator folder has none, and no source can name one", contact.checker_script() is None)
robots.get = real_get
v = contact.unchecked(BASE, "no source", by="none")
check("... its runs say why they have no verdict", v["pass"] is None and v["no_verdict"].startswith("contact_unchecked") and v["contact"]["by"] == "none", v)
check("an unchecked block carries the source's step_s when the source is known, and none when it is not",
      contact.unchecked(BASE, "x", by="mujoco", step_s=0.05)["contact"] == {"by": "mujoco", "step_s": 0.05, "checked": False, "why": "x"}
      and "step_s" not in v["contact"], v["contact"])

# a run's verdict by the host kind's source (outpost_runner.contact.by_source): every block says by and step_s
ok_checker = fake("clear2", f"print({json.dumps(json.dumps([clear]))})")
bad_checker = fake("crash3", "import sys; sys.exit('boom')")
sim = lambda cmd=None: Source("simulator", SIM_STEP_S, cmd, frozenset({"rug"}), touches=list(T), floor_samples=900)  # noqa: E731
v = contact.by_source(BASE, sim(), tmp, OBST)
check("by_source, the simulator's touches: the verdict is from_touches', its block says by simulator at 0.005 s",
      v["pass"] is False and v["contact"]["by"] == "simulator" and v["contact"]["step_s"] == SIM_STEP_S and v["contact"]["contact_samples"] == 2, v)
v = contact.by_source(BASE, sim(ok_checker), tmp, OBST)
check("... with the checker beside it, its reading is the block's `repose` and the block's by and step_s stay the simulator's",
      v["pass"] is False and v["contact"]["by"] == "simulator" and v["contact"]["step_s"] == SIM_STEP_S
      and v["contact"]["repose"]["checked"] is True and "step_s" not in v["contact"]["repose"], v["contact"])
v = contact.by_source(BASE, Source("simulator", SIM_STEP_S, None, touches=[], floor_samples=0), tmp, OBST)
check("... a dead op (no floor touch): no verdict, the unchecked block says by simulator and its step_s",
      v["pass"] is None and v["contact"] == {"by": "simulator", "step_s": SIM_STEP_S, "checked": False,
                                             "why": "the simulator reported no floor touch in the whole run: its touches op is not live"}, v["contact"])
v = contact.by_source(BASE, Source("mujoco", 0.05, ok_checker), tmp, OBST)
check("by_source, MuJoCo's check: the checker's verdict, the block says by mujoco at the sample period (0.05 s)",
      v["pass"] is True and v["contact"]["by"] == "mujoco" and v["contact"]["step_s"] == 0.05 and v["contact"]["checked"], v["contact"])
v = contact.by_source(BASE, Source("mujoco", 0.05, fake("touch4", f"print({json.dumps(json.dumps([TOUCH]))})")), tmp, OBST)
check("... a touch it found fails the run as before, the block still says by and step_s",
      v["pass"] is False and v["failed"] == ["contact at 12.5 s: foot_left into door_s, 1.2 mm deep; deepest foot_left into door_s, 2.1 mm at 12.55 s (MuJoCo)"]
      and v["contact"]["step_s"] == 0.05, v)
v = contact.by_source(BASE, Source("mujoco", 0.05, bad_checker), tmp, OBST)
check("... a checker that fails: no verdict, and the unchecked block says by mujoco and its step_s", v["pass"] is None
      and v["contact"]["by"] == "mujoco" and v["contact"]["step_s"] == 0.05 and "boom" in v["contact"]["why"], v["contact"])
v = contact.by_source(BASE, Source("circle", 0.05), tmp, OBST)
check("by_source, the footprint circle: the evaluator's verdict stands, the block says by circle at the sample period",
      v["pass"] is True and v["contact"] == {"by": "circle", "step_s": 0.05}, v)
v = contact.by_source(BASE, None, tmp, OBST)
check("must fail: no source (the duck with neither the touches nor the checker, or any kind that gives none) is no verdict, by none, as before; there is no step_s to say",
      v["pass"] is None and v["no_verdict"] == "contact_unchecked: this host's kind gave no contact source (the duck's needs the simulator's touches or the checker: scripts/host-setup)"
      and v["contact"] == {"by": "none", "checked": False, "why": "this host's kind gave no contact source (the duck's needs the simulator's touches or the checker: scripts/host-setup)"}, v)
try:
    contact.by_source(BASE, Source("guess", 0.1), tmp, OBST)
    check("a source named by something the evaluator does not know is refused", False)
except ValueError:
    check("a source named by something the evaluator does not know is refused", True)

print("CONTACT", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
