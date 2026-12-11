"""What a run records of where it went wrong (ADR-0033): each rule's breach at its onset, a stop rule breaking the goal once, the drop
margin and the lowest trunk with the sample that set each, each touching episode as a `contact` event (enter and exit), and the
`evaluated` event's new fields. The challenge loop is not run: its parts are, with a fake navigator and a fake truth copy."""

import json
import sys
import tempfile
from pathlib import Path

from outpost_runner import challenge, contact
from outpost_runner.evaluator import BROKEN_MAX, Evaluator
from outpost_runner.remote import Remote
from outpost_runner.scene import Scene, slab, wall
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="records-"))
rover = {"profile_version": 3, "id": "rover", "label": "Rover", "kind": "rover",       # test_contact.py's
         "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                       "physicalParameters": {"maximumSpeed": 0.5}},
         "control": {}, "footprint": {"radius_m": 0.5, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
         "evaluator": {"fall_z_m": 0.3, "drop_margin_m": 0.15, "reached_m": 0.6, "bounds_margin_m": 0.05},
         "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1"}, "variants": {"sim": {}, "real": {}}}
(tmp / "rover.json").write_text(json.dumps(rover))
prof = load_profile(tmp / "rover.json", "sim")
# a floor from x -2 to 1 and a pit beyond it (a drop's outline at x 1.0), a wall far off; bounds are the floors'
room = Scene("r", "r", [wall("w", -1.5, -1.0, -1.5, 1.0)],
             [slab("floor", -2.0, 1.0, -2.0, 2.0), slab("floor_pit", 1.0, 2.0, -2.0, 2.0, top=-0.3)], (0.0, 0.0), "reach", 30.0)


def evaluator():
    j = Evaluator(room, profile=prof, contact_by="mujoco")
    said = []
    j.on_broken = said.append
    return j, said


# --- every rule on its own, the first is the run's
j, said = evaluator()
first = j.check(1.0, (0.95, 0.0, 0.0), 0.1)        # 0.05 m from the pit's edge and below the fall height: two rules on one sample
check("two rules on one sample are two onsets", [b["rule"] for b in said] == ["fall", "drop_margin"], said)
check("... the chain's first is the run's first (`first`, `broken`, what check returns)",
      [b["first"] for b in said] == [True, False] and first["rule"] == "fall" and j.broken["rule"] == "fall", (said, first))
for i in range(1, 6):
    j.check(1.0 + i * 0.05, (0.95, 0.0, 0.0), 0.1)
check("a rule that goes on breaking is one onset", len(said) == 2, said)
j.check(1.4, (0.0, 0.0, 0.0), 0.4)
j.check(1.6, (0.0, 0.0, 0.0), 0.4)
j.check(1.85, (0.95, 0.0, 0.0), 0.4)
check("must fail: back inside the margin before ONSET_GAP_S clear is the same episode", len(said) == 2, said)
j.check(2.0, (0.0, 0.0, 0.0), 0.4)
j.check(2.5, (0.0, 0.0, 0.0), 0.4)
j.check(2.6, (0.95, 0.0, 0.0), 0.4)
check("after ONSET_GAP_S clear it is a new onset, not the run's first", [b["rule"] for b in said][-1] == "drop_margin" and said[-1]["first"] is False
      and said[-1]["t"] == 2.6 and len(said) == 3, said)
check("check still returns only the run's first breach", j.check(3.0, (0.95, 0.0, 0.0), 0.1) is None and j.broken["t"] == 1.0, j.broken)

j, said = evaluator()
j.check(1.0, (0.95, 0.0, 0.0), 0.4)
j.check(2.0, (0.0, 0.0, 0.0), 0.1)
check("a fall after a drop margin breach is said, the breach first", [(b["rule"], b["first"]) for b in said] == [("drop_margin", True), ("fall", False)],
      said)
check("... and the verdict's failed is the breach only", len(j.broken_failures()) == 1 and j.broken_failures()[0].startswith("drop_margin at 1.0 s"),
      j.broken_failures())

# --- the cap
j, said = evaluator()
for i in range(BROKEN_MAX + 3):
    t = i * 2.0
    j.check(t, (0.95, 0.0, 0.0), 0.4)
    j.check(t + 0.6, (0.0, 0.0, 0.0), 0.4)
    j.check(t + 1.2, (0.0, 0.0, 0.0), 0.4)
check(f"every onset is handed on, the first {BROKEN_MAX} kept, the rest counted", len(said) == BROKEN_MAX + 3
      and sum(b["kept"] for b in said) == BROKEN_MAX and not any(b["kept"] for b in said[BROKEN_MAX:]) and j.broken_omitted == 3
      and j.stats()["invariant_events_omitted"] == 3, (len(said), j.broken_omitted))
j = Evaluator(room, profile=prof, contact_by="mujoco")
for i in range(BROKEN_MAX + 3):
    j.check(i * 2.0, (0.95, 0.0, 0.0), 0.4)
check("an evaluator with no on_broken records nothing, so counts nothing left out", j.stats()["invariant_events_omitted"] == 0, j.stats())

# --- the drop margin and the lowest trunk with their sample
j, _ = evaluator()
j.check(1.0, (0.0, 0.0, 0.0), 0.40)
j.check(2.0, (0.7, 0.5, 0.0), 0.35)
j.check(3.0, (0.2, -0.5, 0.0), 0.38)
st = j.stats()
check("the drop margin's minimum names its sample", st["min_drop"] == {"m": st["min_drop_m"], "truth_t": 2.0, "x": 0.7, "y": 0.5}, st["min_drop"])
check("the lowest trunk names its sample", st["lowest_trunk"] == {"m": 0.35, "truth_t": 2.0, "x": 0.7, "y": 0.5}, st["lowest_trunk"])
check("min_drop_m and lowest_trunk_m stay", st["min_drop_m"] == 0.3 and st["lowest_trunk_m"] == 0.35, st)


# --- a stop rule breaks the goal once, whatever broke before
class Nav:
    def __init__(self):
        self.breaks, self.rows = [], []

    def break_goal(self, name, detail):
        self.breaks.append(name)

    def record(self, at=None, **row):
        self.rows.append((at, row))


nav = Nav()
on = challenge.breaker(nav)
on({"t": 1.0, "rule": "drop_margin", "why": "near", "first": True})
on({"t": 2.0, "rule": "fall", "why": "down", "first": False})
on({"t": 3.0, "rule": "bounds", "why": "out", "first": False})
on({"t": 4.0, "rule": "fall", "why": "down again", "first": False})
check("a fall after another rule's breach breaks the goal, once", nav.breaks == ["fall"], nav.breaks)
check("every onset is an invariant event with `first` and its sample's time",
      [(at, r["rule"], r["first"]) for at, r in nav.rows] == [(1.0, "drop_margin", True), (2.0, "fall", False), (3.0, "bounds", False),
                                                             (4.0, "fall", False)] and all(r["event"] == "invariant" for _, r in nav.rows), nav.rows)
nav = Nav()
on = challenge.breaker(nav)
for i in range(BROKEN_MAX):
    on({"t": float(i), "rule": "drop_margin", "why": "near", "first": i == 0, "kept": True})
on({"t": 60.0, "rule": "fall", "why": "down", "first": False, "kept": False})
check("must fail: a fall past the events' cap still breaks the goal, and is not recorded", nav.breaks == ["fall"] and len(nav.rows) == BROKEN_MAX,
      (nav.breaks, len(nav.rows)))
check("must fail: a drop margin breach alone breaks no goal", (lambda n: (challenge.breaker(n)({"t": 1.0, "rule": "drop_margin", "why": "x",
                                                                                                "first": True}), n.breaks)[1])(Nav()) == [])


# --- touching episodes
def touch(t, part="foot", other="w", depth=0.002, first_pos=None, deep_pos=None, steps=10):
    x = {"t": t, "part": part, "other": other, "depth_m": depth, "first_t": 10.0, "last_t": 10.0 + steps * 0.005, "steps": steps}
    return {**x, **({"first_pos": first_pos} if first_pos else {}), **({"deep_pos": deep_pos} if deep_pos else {})}


out = []
ep = contact.Episodes({"w", "box"}, "simulator", lambda t, r: out.append((t, r)))
ep.see(1.00, [touch(0.98, first_pos=[1.0, 0.1, 0.05], deep_pos=[1.0, 0.1, 0.05])], (0.9, 0.1, 0.0))
ep.see(1.05, [touch(1.03, depth=0.004, deep_pos=[1.01, 0.12, 0.04])], (0.9, 0.1, 0.0))
ep.see(1.10, [touch(1.08, other="floor")], (0.9, 0.1, 0.0))
check("an episode's onset is one enter, with its point and the trunk's truth", len(out) == 1 and out[0][0] == 0.98 and out[0][1] == {
    "phase": "enter", "truth_t": 0.98, "part": "foot", "obstacle": "w", "depth_m": 0.002, "by": "simulator", "truth": [0.9, 0.1],
    "pos": [1.0, 0.1, 0.05]}, out)
check("must fail: a touch into what is not an obstacle is no episode", all(r["obstacle"] != "floor" for _, r in out), out)
ep.see(1.50, [], (0.9, 0.1, 0.0))
check("must fail: not ended within ONSET_GAP_S of its last touch", len(out) == 1, out)
ep.see(1.60, [], (0.9, 0.1, 0.0))
check("ended at the first sample more than ONSET_GAP_S after its last touch, timed at its last step, with its deepest touch",
      len(out) == 2 and out[1][1]["phase"] == "exit" and round(out[1][0], 6) == 1.08 and out[1][1]["deepest_m"] == 0.004 and out[1][1]["deepest_t"] == 1.03
      and out[1][1]["deep_pos"] == [1.01, 0.12, 0.04] and out[1][1]["steps"] == 20 and out[1][1]["duration_s"] == 0.1, out[1:])
ep.see(2.00, [touch(1.99, part="leg", other="box")], (0.5, 0.5, 0.0))
check("must fail: a touch from an old body server (no point) is an enter with no pos", "pos" not in out[-1][1] and out[-1][1]["part"] == "leg",
      out[-1])
ep.end()
check("end() ends the episodes still open", out[-1][1]["phase"] == "exit" and out[-1][1]["part"] == "leg" and "deep_pos" not in out[-1][1], out[-1])

# the same touches as replay groups them: one enter per onset
ts = [0.1, 0.4, 0.7, 1.5, 1.6, 2.5, 2.95, 3.6]        # 0.1 to 0.7: one episode, each touch within 0.5 s of the last
out = []
ep = contact.Episodes({"w"}, "simulator", lambda t, r: out.append((t, r)))
for t in ts:
    ep.see(t + 0.02, [touch(t)], (0.0, 0.0, 0.0))
ep.end()
listed = [{"t": t, "part": "foot", "obstacle": "w", "depth_m": 0.002} for t in ts]
onsets = contact.replay({"contact": {"checked": True, "by": "simulator"}}, listed)["contacts"]
check("one enter per episode as contact.replay counts them", [r["truth_t"] for _, r in out if r["phase"] == "enter"] == [x["truth_t"] for x in onsets]
      == [0.1, 1.5, 2.5, 3.6], ([r["truth_t"] for _, r in out if r["phase"] == "enter"], onsets))
check("every enter has its exit", sum(r["phase"] == "exit" for _, r in out) == 4, out)

out = []
ep = contact.Episodes({"w"}, "simulator", lambda t, r: out.append((t, r)), limit=3)
for i in range(5):
    ep.see(i * 1.0 + 0.02, [touch(i * 1.0)], (0.0, 0.0, 0.0))
ep.end()
check("past the cap, an episode is counted, not written (enter or exit)", sum(r["phase"] == "enter" for _, r in out) == 3
      and sum(r["phase"] == "exit" for _, r in out) == 3 and ep.omitted == 2, (len(out), ep.omitted))
check("the cap is 200 a run", contact.EPISODES_MAX == 200)


# --- the evaluated list's contacts carry their point (ADR-0033): the simulator's first and deepest, the checker's own
verdict = {"pass": True, "failed": [], "contact": {"checked": True, "by": "simulator"}}
listed = []
contact.from_touches(verdict, [dict(touch(1.0, depth=0.002, first_pos=[1.0, 0.1, 0.05], deep_pos=[1.0, 0.11, 0.04]), sample_t=1.0),
                               dict(touch(1.1, depth=0.006, first_pos=[1.0, 0.2, 0.05], deep_pos=[1.0, 0.21, 0.03]), sample_t=1.1),
                               dict(touch(3.0, part="leg"), sample_t=3.0)], {"w"}, 10, 0.005, listed)
said = contact.replay({"contact": {"checked": True, "by": "simulator"}}, listed)["contacts"]
check("must fail: an onset's contact has its first point; the deepest (not an onset) its deepest point; an old patch's none",
      [(c["truth_t"], c.get("pos"), c.get("deepest", False)) for c in said] == [(1.0, [1.0, 0.1, 0.05], False), (1.1, [1.0, 0.21, 0.03], True),
                                                                                (3.0, None, False)], said)
listed = []
out = {"run": "x", "samples": 2, "posed": 2, "joints": "recorded", "gaps": {},      # what robots/duck/sim/contacts.py --json prints
       "contacts": [{"t": 2.0, "part": "foot", "obstacle": "w", "depth_m": 0.003, "pos": [1.0, 0.3, 0.02]}]}
(tmp / "checker.py").write_text(f"print({json.dumps(json.dumps([out]))})")
contact.evaluated(verdict, [sys.executable, str(tmp / "checker.py")], tmp, listed=listed)
said = contact.replay({"contact": {"checked": True, "by": "mujoco"}}, listed)["contacts"]
check("must fail: the checker's contact has its own point", [c.get("pos") for c in said] == [[1.0, 0.3, 0.02]], said)


# --- the contact event in the run, at the run's time of its truth sample
class Copy:
    rec = object()
    last_t = 5.0

    def __init__(self):
        self.added = []

    def run_time(self, sampler_t):
        return sampler_t + 0.1

    def add_ahead(self, t, kind, payload):
        self.added.append((t, kind, payload))


r = Remote.__new__(Remote)
r.copy, r._lock, r._early = Copy(), __import__("threading").Lock(), []
r.contact(0.98, {"phase": "enter", "truth_t": 0.98, "part": "foot", "obstacle": "w", "depth_m": 0.002, "by": "simulator", "truth": [0.9, 0.1]})
t, kind, p = r.copy.added[0]
check("a contact is an event at its run time, its record the raw with `t`", (round(t, 6), kind, p["kind"]) == (1.08, "event", "contact")
      and p["raw"]["t"] == 1.08 and p["raw"]["truth_t"] == 0.98 and p["text"].startswith("contact enter: foot touched w"), r.copy.added)


# --- a touch already on at the first truth sample, before the payload has opened its run (2026-12-04, the item 6 touch run: its
# enter was lost and the run had only the exit)
class EarlyCopy(Copy):
    rec = None                       # the payload's run is not open yet
    offset = None                    # no tick paired with a timed sample yet

    def pump(self):
        pass

    def run_time(self, sampler_t):
        return None if self.offset is None else sampler_t + self.offset

    def add(self, t, kind, payload):
        self.added.append((t, kind, payload))


early = Remote.__new__(Remote)
early.copy, early._lock, early._early = EarlyCopy(), __import__("threading").Lock(), []
on = {"phase": "enter", "truth_t": -0.234, "part": "jaw_soft", "obstacle": "hidden", "depth_m": 0.00004, "by": "simulator"}
early.contact(-0.234, on)
early.anomaly(0.001, {"anomaly": "proximity_alert", "severity": "warn", "summary": "inside 0.13 m", "values": {"truth_t": 0.001}})
check("before the run is open, the runner's records are held, not dropped", early.copy.added == [] and len(early._early) == 2, early._early)
early.copy.rec = object()
early.pump()
check("... and still held once the run is open but no tick has given the clocks' offset", early.copy.added == [], early.copy.added)
early.copy.offset = 0.089
early.pump()
got = [(round(t, 3), p["kind"], p["raw"].get("t", p["raw"].get("values", {}).get("t"))) for t, _, p in early.copy.added]
check("must fail: then written, in the order said, each at the run time it is about: the touch's enter at -0.145 s, before the run's first record",
      got == [(-0.145, "contact", -0.145), (0.09, "anomaly", 0.09)], got)
late = Remote.__new__(Remote)
late.copy, late._lock, late._early = EarlyCopy(), __import__("threading").Lock(), []
late.contact(-0.234, on)
late.copy.rec = object()
late._write_early(force=True)
check("a run that ends before any offset still writes what was held, at its last time and with no `t`",
      [(t, p["kind"], p["raw"]["t"]) for t, _, p in late.copy.added] == [(5.0, "contact", None)], late.copy.added)

# --- the evaluated event's new fields
verdict = {"pass": False, "failed": ["drop_margin at 1.0 s: near"], "contact": {"checked": True, "by": "simulator"},
           "min_drop": {"m": 0.05, "truth_t": 1.0, "x": 0.95, "y": 0.0}, "lowest_trunk": {"m": 0.1, "truth_t": 2.0, "x": 0.0, "y": 0.0},
           "invariant_events_omitted": 2}
ep = contact.Episodes({"w"}, "simulator", lambda t, r: None, limit=0)
ep.see(1.0, [touch(0.9)], (0.0, 0.0, 0.0))
j = challenge.evaluated(verdict, [], lambda t: t + 0.1, ep)
check("evaluated carries the drop margin and the lowest trunk with their run time",
      j["min_drop"] == {"m": 0.05, "truth_t": 1.0, "x": 0.95, "y": 0.0, "t": 1.1} and j["lowest_trunk"]["t"] == 2.1, j)
check("... and what the run's events left out", j["invariant_events_omitted"] == 2 and j["contact_events_omitted"] == 1, j)
j0 = challenge.evaluated({"pass": True, "failed": [], "contact": {"checked": True, "by": "simulator"}}, [], None)
check("must fail: a verdict without them adds none", not {"min_drop", "lowest_trunk", "invariant_events_omitted", "contact_events_omitted"} & set(j0), j0)

print("FAILED: " + "; ".join(failures) if failures else "ALL PASS")
raise SystemExit(1 if failures else 0)
