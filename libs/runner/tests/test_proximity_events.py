"""The proximity alerts and the contacts of a run, said for its replay (ADR-0029, RFC-0019): the evaluator puts an anomaly of the harness in the run
as the trunk enters the alert ring round an obstacle and as it leaves it, the runner writes it at the run's time of the truth sample (not before
a tick still to be copied), and the end-of-run `evaluated` event lists the contacts' onsets and the deepest, or says the contact was not checked.
None of it changes what the result holds. No simulator, no robot: a rover's profile, a made-up wall, a payload run written by hand.
Run: cd libs/runner && uv run python tests/test_proximity_events.py"""

import copy
import json
import sys
import tempfile
import threading
from pathlib import Path

from outpost_runner import challenge, contact, remote
from outpost_runner.evaluator import Evaluator
from outpost_runner.scene import Scene, slab, wall
from runfile import keys, mcapio
from runfile.profile import load_profile
from runfile.truthcopy import TruthCopy, TruthLog
from outpost_host.contactsource import SIM_STEP_S, Source

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="proximity-events-"))
rover = {"profile_version": 3, "id": "rover", "label": "Rover", "kind": "rover",
         "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"}, "physicalParameters": {"maximumSpeed": 0.5}},
         "control": {}, "footprint": {"radius_m": 0.5, "alert_m": 0.6, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
         "evaluator": {"fall_z_m": 0.3, "drop_margin_m": 0.15, "reached_m": 0.6, "bounds_margin_m": 0.05},
         "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1"}, "variants": {"sim": {}, "real": {}}}
(tmp / "rover.json").write_text(json.dumps(rover))
prof = load_profile(tmp / "rover.json", "sim")
room = Scene("r", "r", [wall("w", 1.0, -1.0, 1.0, 1.0)], [slab("floor", -2.0, 2.0, -2.0, 2.0)], (0.5, 0.0), "reach", 30.0)
empty = Scene("e", "e", [], [slab("floor", -2.0, 2.0, -2.0, 2.0)], (0.5, 0.0), "reach", 30.0)


def walk(scene: Scene, xs: list, on_alert=True):
    """An evaluator fed one truth sample per x (the wall's outline is at x 0.98, so the clearance is 0.98 - x), 0.05 s apart; (evaluator, alerts)."""
    j = Evaluator(scene, profile=prof, contact_by="mujoco")
    alerts = []
    if on_alert:
        j.on_alert = alerts.append
    for i, x in enumerate(xs):
        j.check(round(i * 0.05, 3), (x, 0.0, 0.0), 0.4)
    j.end()
    return j, alerts


# ---- the evaluator: one record in, one out, each time the trunk crosses the alert ring (0.6 m) -------------------------------------------------

PATH = [0.0, 0.2, 0.3, 0.40, 0.43, 0.45, 0.35, 0.2] + [0.1] * 9 + [0.4, 0.46, 0.5, 0.3]   # clearances 0.98, 0.78, 0.68, 0.58, 0.55, 0.53, 0.63 ...
j, a = walk(room, PATH)
check("a path that crosses the alert ring twice, out for 0.5 s between: two enters and two exits, in that order",
      [x["values"]["phase"] for x in a] == ["enter", "exit", "enter", "exit"], [x["values"]["phase"] for x in a])
check("the first enter: at its sample's time (0.15 s), the clearance, the obstacle, the ring it used, the trunk's place",
      a[0]["values"]["truth_t"] == 0.15 and a[0]["values"]["clearance_m"] == 0.58 and a[0]["values"]["obstacle"] == "w"
      and a[0]["values"]["alert_m"] == 0.6 and a[0]["truth"] == [0.4, 0.0], a[0])
check("it is an anomaly of the harness as the pages read one: name, source, severity, detector, version, a summary, the margin past the ring",
      (a[0]["anomaly"], a[0]["source"], a[0]["severity"], a[0]["detector"], a[0]["version"]) == ("proximity_alert", "harness", "minor", "proximity_alert", 1)
      and a[0]["margin"] == 0.02 and "0.580 m from w" in a[0]["summary"], a[0])
check("the first exit: out of the ring at 0.35 m (0.63 m clear), the episode's tightest (0.53 m) said beside it, info",
      a[1]["values"]["truth_t"] == 0.3 and a[1]["values"]["clearance_m"] == 0.63 and a[1]["values"]["min_clearance_m"] == 0.53
      and a[1]["severity"] == "info" and a[1]["margin"] == 0.07 and "tightest was 0.530 m from w" in a[1]["summary"], a[1])
check("the second episode has its own tightest (0.48 m at x 0.5)", a[3]["values"]["min_clearance_m"] == 0.48 and a[2]["values"]["truth_t"] == 0.85, a[2:])
check("... its exit, out at 1.0 s and the course over before 0.5 s passed, is said by the evaluator's end", a[3]["values"]["truth_t"] == 1.0, a[3])
_, edge = walk(room, [0.0, 0.40, 0.35, 0.41, 0.36, 0.42, 0.35, 0.40, 0.2, 0.1])
check("a path along the ring's edge, out and back within 0.5 s, is one episode: one enter and one exit, the tightest of it all",
      [x["values"]["phase"] for x in edge] == ["enter", "exit"] and edge[1]["values"]["min_clearance_m"] == 0.56, edge)
check("the records' times do not go back", [x["values"]["truth_t"] for x in a] == sorted(x["values"]["truth_t"] for x in a))
check("an enter has no minimum of its own", "min_clearance_m" not in a[0]["values"] and "min_clearance_m" not in a[2]["values"])

clear = [0.0, 0.1, 0.2, 0.3, 0.2, 0.1]
_, none = walk(room, clear)
check("must fail: a path that stays clear of the ring raises nothing", none == [], none)
_, none = walk(empty, PATH)
check("must fail: a scene with no obstacle raises nothing, whatever the path", none == [], none)
end_in, a = walk(room, [0.0, 0.2, 0.45, 0.5])
check("must fail: a run that ends inside the ring has its enter and no exit (the run's end is not the trunk leaving)",
      [x["values"]["phase"] for x in a] == ["enter"], a)
one, _ = walk(room, PATH, on_alert=False)
check("no callback: the evaluator counts and records the alert as it always did, and the stats are the same as with one",
      one.stats() == j.stats() and one.proximity == j.proximity and one.proximity_samples == j.proximity_samples == 6, (one.stats(), j.stats()))
check("the first proximity alert of the result is the first enter's", j.proximity == {"t": 0.15, "obstacle": "w", "clearance_m": 0.58}, j.proximity)
t0 = Evaluator(room, profile=prof)
hit = [t0.check(i * 0.05, (x, 0.0, 0.0), 0.4) for i, x in enumerate([0.0, 0.3, 0.55])]
check("the circle (the default contact_by) still breaks its run on the radius, and the ring still tracks (an alert is not a contact)",
      hit[-1] and hit[-1]["rule"] == "contact" and t0._ring is not None, hit)

# ---- the runner writes them at the run's time of the sample, in order --------------------------------------------------------------------------

T0 = 1_795_000_000 * 10**9
payload_dir = tmp / "payload"
key = keys.make_key("rover", "r", "run-1")
rec = mcapio.Recorder(keys.run_dir(payload_dir, key), mcapio.new_run(key, {"name": "rover", "radius": 0.5, "height": 0.2}, "r", "challenge", T0, "writer"))
OFFSET = 0.1                                                  # the run's clock starts this long before the sampler's
log = TruthLog()


def tick(t: float) -> None:
    wall_ns = T0 + int(t * 1e9)
    log.add(wall_ns, [t, 0.0, 0.0], 0.1, [1.0, 0.0, 0.0, 0.0], t=round(t - OFFSET, 3))
    rec.add(t, "tick", {"belief": [t, 0.0, 0.0], "truth": None, "tilt": None, "cmd": [0.1, 0.0], "depth": None, "t_src": t, "raw": {"wall_ns": wall_ns}})


official = tmp / "official"
okey = keys.make_key("rover", "r", "official")
cp = TruthCopy(keys.run_dir(payload_dir, key), keys.run_dir(official, okey), okey, log.nearest)
stub = remote.Remote.__new__(remote.Remote)
stub._lock, stub.copy, stub._early = threading.Lock(), cp, []
anomaly = lambda t, **kw: remote.Remote.anomaly(stub, t, {  # noqa: E731
    "anomaly": "proximity_alert", "source": "harness", "severity": "minor", "summary": "0.580 m from w", "values": {"phase": "enter", "truth_t": t, **kw}})
tick(0.1)
cp.pump()
anomaly(0.0)                                                   # run time 0.1: the copy is there already, so it is written at once
check("the run's clock is the sampler's plus the offset between them, from the paired tick", abs(cp.run_time(0.35) - 0.45) < 1e-6, cp.sampler_to_run)
for t in (0.2, 0.3, 0.4):
    tick(t)
cp.pump()
anomaly(0.35)                                                  # run time 0.45: ahead of the last tick copied (0.4)
check("a record at a time the copy has not reached is held, not written back in time", len(cp._ahead) == 1 and abs(cp._ahead[0][0] - 0.45) < 1e-6, cp._ahead)
remote.Remote.record(stub, event="invariant", rule="fall", why="fell", at=0.35)   # the evaluator's invariant from the same sample as that alert
tick(0.5)
tick(0.6)
cp.pump()
check("... and written once the copy passes it, between the ticks it falls between", not cp._ahead, cp._ahead)
anomaly(0.05, late="yes")                                      # run time 0.15, though the copy is at 0.6: written at the copy's time, not back
rec.close()
cp.finish("passed")
recs = list(mcapio.read(keys.run_dir(official, okey), keep_raw=True))
order = [(round(t, 3), k) for t, k, _ in recs if k in ("tick", "event")]
check("the official run, in file order: the ticks and the events between them, no time going back",
      [x[1] for x in order] == ["tick", "event", "tick", "tick", "tick", "event", "event", "tick", "tick", "event"]
      and [x[0] for x in order] == sorted(x[0] for x in order), order)
check("... and the runner's record, not the payload's, wrote them: the anomalies and the invariant, no ahead record is left",
      [p["kind"] for _, k, p in recs if k == "event"] == ["anomaly", "anomaly", "invariant", "anomaly"] and not cp._ahead)
ev = [(round(t, 3), p) for t, k, p in recs if k == "event"]
check("the one at sampler 0.35 s is at 0.45 s of the run, and is a `harness` anomaly with its values as the pages read them",
      ev[1][0] == 0.45 and ev[1][1]["kind"] == "anomaly" and ev[1][1]["raw"]["source"] == "harness" and ev[1][1]["raw"]["values"]["truth_t"] == 0.35
      and ev[1][1]["text"] == "anomaly proximity_alert (minor): 0.580 m from w", ev[1])
check("must fail: one for a moment the copy has passed is written at the copy's time, not back in time (a time that goes back is dropped by the reader)",
      ev[3][0] == 0.6 and sum(k == "tick" for _, k, _ in recs) == 6, ev[3])
check("must fail: ... and it says the run time it is about beside its truth_t (an exit is said 0.5 s after it, when the copy has passed it)",
      ev[3][1]["raw"]["values"].get("t") == 0.15 and ev[1][1]["raw"]["values"].get("t") == 0.45, (ev[1][1]["raw"]["values"], ev[3][1]["raw"]["values"]))
check("must fail: an invariant from the same sample as an alert is at that sample's run time, after the alert, not before it at the copy's",
      ev[2][0] == 0.45 and ev[2][1]["kind"] == "invariant" and ev[2][1]["text"] == "invariant fell", ev[:3])
fresh = TruthCopy(keys.run_dir(payload_dir, key), keys.run_dir(official, keys.make_key("rover", "r", "other")), "rover/r/other", log.nearest)
check("before a tick is paired with a timed sample there is no offset to give", fresh.run_time(1.0) is None)

# ---- the contacts of the run, for its replay ---------------------------------------------------------------------------------------------------

BASE = {"pass": True, "failed": [], "status": "reached"}
OBST = {"door_s", "door_n"}


def touch(t, part, other, depth, st=None):
    return {"t": t, "sample_t": st or t, "part": part, "other": other, "depth_m": depth, "steps": 1}


TOUCHES = [touch(12.31, "foot_left", "door_s", 0.0004), touch(12.36, "foot_left", "door_s", 0.0011), touch(12.4, "foot_left", "door_s", 0.0005),
           touch(30.0, "foot_left", "door_s", 0.0002), touch(30.05, "foot_left", "door_s", 0.0003),
           touch(30.1, "ankle_right", "door_n", 0.0030), touch(3.0, "foot_left", "rug", 0.002)]
listed = []
v = contact.from_touches(BASE, TOUCHES, OBST, 900, SIM_STEP_S, listed)
r = contact.replay(v, listed, lambda t: round(t + 0.1, 3))
check("checked: the first touch of each episode of a part against an obstacle and the deepest, each with its time on both clocks and its source",
      r["contacts_checked"] is True and r["contacts_by"] == "simulator" and [(c["t"], c["truth_t"], c["part"], c["obstacle"], c["depth_m"], c["by"]) for c in r["contacts"]]
      == [(12.41, 12.31, "foot_left", "door_s", 0.0004, "simulator"), (30.1, 30.0, "foot_left", "door_s", 0.0002, "simulator"),
          (30.2, 30.1, "ankle_right", "door_n", 0.003, "simulator")], r)
check("... the deepest is marked, and a floor or a rug is no contact", [c["obstacle"] for c in r["contacts"] if c.get("deepest")] == ["door_n"]
      and all(c["obstacle"] != "rug" for c in r["contacts"]), r["contacts"])
check("... a touch of the same part and obstacle 0.1 s after the last one is the same episode, not a new onset", len(r["contacts"]) == 3
      and "contacts_omitted" not in r, r)
deep_mid = contact.replay(v, [*listed, {"t": 20.0, "part": "jaw", "obstacle": "door_s", "depth_m": 0.001}, {"t": 20.1, "part": "jaw", "obstacle": "door_s", "depth_m": 0.009}])
check("the deepest touch inside an episode, not its onset, is listed beside the onset, marked (no to_run: the replay's t is none)",
      [(c["truth_t"], c.get("deepest")) for c in deep_mid["contacts"] if c["part"] == "jaw"] == [(20.0, None), (20.1, True)]
      and deep_mid["contacts"][0]["t"] is None, deep_mid)
many = [touch(i * 2.0, "foot_left", "door_s", 0.0001 * (1 + i % 3)) for i in range(60)]
l3 = []
contact.from_touches(BASE, many, OBST, 900, SIM_STEP_S, l3)
r3 = contact.replay(contact.from_touches(BASE, many, OBST, 900, SIM_STEP_S), l3)
check("must fail: the list is bounded: 60 episodes give the limit's worth and say how many were left out", len(r3["contacts"]) <= contact.LISTED_MAX + 1
      and r3["contacts_omitted"] == 60 - contact.LISTED_MAX, (len(r3["contacts"]), r3.get("contacts_omitted")))
clean = contact.from_touches(BASE, [], OBST, 900, SIM_STEP_S, [])
check("checked, no touch: an empty list that is a finding, because it says checked", contact.replay(clean, []) ==
      {"contacts_checked": True, "contacts_by": "simulator", "contacts": []}, contact.replay(clean, []))

dead = contact.from_touches(BASE, [], OBST, 0, SIM_STEP_S, [])
r = contact.replay(dead, [])
check("must fail: a dead touches op is not a check: no list at all, checked false and the why", "contacts" not in r and r["contacts_checked"] is False
      and "not live" in r["contacts_why"], r)
none = contact.by_source(BASE, None, tmp, OBST, [])
r = contact.replay(none, [])
check("must fail: a host with no source: no list, checked false, by none, and why", "contacts" not in r and r["contacts_checked"] is False
      and r["contacts_by"] == "none" and "no contact source" in r["contacts_why"], r)
circle = contact.by_source(BASE, Source("circle", 0.05), tmp, OBST, [])
r = contact.replay(circle, [])
check("must fail: the footprint circle has no body to list a touch of: checked false, said", "contacts" not in r and r["contacts_checked"] is False
      and r["contacts_by"] == "circle" and "circle" in r["contacts_why"], r)

# ---- the evaluated event: the verdict with each failed rule apart, beside its text (the replay's stage 1) ------------------------------------
failed = {**clean, "pass": False, "failed": ["never reached the goal", "touched sofa"]}
j = challenge.evaluated(failed, [], lambda t: t)
check("must fail: evaluated keeps the verdict and each failed rule apart, with the text it always had",
      (j["why"], j["pass"], j["failed"], j["no_verdict"]) == ("never reached the goal; touched sofa", False, ["never reached the goal", "touched sofa"], None), j)
check("and the contact it was evaluated by", (j["contacts_checked"], j["contacts"]) == (True, []), j)
low = challenge.evaluated({**failed, "pass": None, "no_verdict": "rtf_low: 0.8 under 0.95"}, [])
check("no verdict: pass is none and the reason is its own field", (j2 := low)["pass"] is None and j2["no_verdict"] == "rtf_low: 0.8 under 0.95"
      and j2["why"] == "NO VERDICT, rtf_low: 0.8 under 0.95", low)
ok = challenge.evaluated({**clean, "pass": True, "failed": []}, [])
check("a pass: PASS, an empty failed list", (ok["why"], ok["pass"], ok["failed"]) == ("PASS", True, []), ok)


def fake(name: str, body: str) -> list:
    f = tmp / f"{name}.py"
    f.write_text(body)
    return [sys.executable, str(f)]


MJ = {"run": "x", "samples": 1000, "posed": 40, "joints": "recorded", "gaps": {"door_s": {"gap_m": -0.0021, "t": 12.5}},
      "contacts": [{"t": 12.5, "depth_m": 0.0012, "obstacle": "door_s", "part": "foot_left"}, {"t": 12.55, "depth_m": 0.0021, "obstacle": "door_s", "part": "foot_left"}]}
mj_cmd = fake("mj", f"print({json.dumps(json.dumps([MJ]))})")
listed = []
v = contact.by_source(BASE, Source("mujoco", 0.05, mj_cmd), tmp, OBST, listed)
r = contact.replay(v, listed)
check("MuJoCo's check: its contacts, two samples of one episode as one onset (the deepest is the second, marked), by mujoco",
      r["contacts_by"] == "mujoco" and [(c["truth_t"], c["depth_m"], c.get("deepest")) for c in r["contacts"]] == [(12.5, 0.0012, None), (12.55, 0.0021, True)]
      and all(c["by"] == "mujoco" for c in r["contacts"]), r)
bad = contact.by_source(BASE, Source("mujoco", 0.05, fake("bad", "import sys; sys.exit('boom')")), tmp, OBST, [])
r = contact.replay(bad, [])
check("must fail: a checker that fails: no list, checked false, and its why", "contacts" not in r and r["contacts_checked"] is False and "boom" in r["contacts_why"], r)
alongside = []
v = contact.by_source(BASE, Source("simulator", SIM_STEP_S, mj_cmd, touches=list(TOUCHES), floor_samples=900), tmp, OBST, alongside)
check("the simulator's touches decide; the checker beside it (repose) adds nothing to the list", len(alongside) == 6 and all(x["part"] != "jaw" for x in alongside)
      and v["contact"]["repose"]["checked"], alongside)

# ---- the result is the same with the list asked for as without: nothing recorded for the replay reaches it -------------------------------------

sources = {"simulator": lambda: Source("simulator", SIM_STEP_S, None, touches=list(TOUCHES), floor_samples=900),
           "simulator, no floor": lambda: Source("simulator", SIM_STEP_S, None, touches=[], floor_samples=0),
           "simulator + checker": lambda: Source("simulator", SIM_STEP_S, mj_cmd, touches=list(TOUCHES), floor_samples=900),
           "mujoco": lambda: Source("mujoco", 0.05, mj_cmd), "mujoco, failed": lambda: Source("mujoco", 0.05, fake("bad2", "import sys; sys.exit('boom')")),
           "circle": lambda: Source("circle", 0.05), "none": lambda: None}
for name, make in sources.items():
    plain = contact.by_source(copy.deepcopy(BASE), make(), tmp, OBST)
    asked = copy.deepcopy(BASE)
    seen = contact.by_source(asked, make(), tmp, OBST, [])
    before = json.dumps(seen, sort_keys=True)
    contact.replay(seen, [], lambda t: t)
    check(f"result.json, {name}: the verdict is the same with the list asked for (and replay leaves it alone)",
          json.dumps(plain, sort_keys=True) == json.dumps(seen, sort_keys=True) == before, (plain, seen))
check("must fail: the keys of the result's `contact` have none of the replay's (a list there would be in every result.json)",
      not any(k.startswith("contacts") for name, make in sources.items() for k in contact.by_source(copy.deepcopy(BASE), make(), tmp, OBST, [])["contact"]))
with_cb, _ = walk(room, PATH)
without_cb, _ = walk(room, PATH, on_alert=False)
check("result.json, the evaluator: the verdict and its stats are the same with the alert callback as without it",
      json.dumps(with_cb.verdict({"status": "reached"}, (0.5, 0.0, 0.0)), sort_keys=True) == json.dumps(without_cb.verdict({"status": "reached"}, (0.5, 0.0, 0.0)), sort_keys=True))

print("PROXIMITY_EVENTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
