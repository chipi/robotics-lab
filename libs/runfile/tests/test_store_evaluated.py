"""A run keeps what its evaluator said (the Observatory's replay, stage 1): an `evaluated` event carries the verdict (`pass`, `failed`,
`no_verdict`) and the contact it was evaluated by, an `invariant` event its rule and why, and the run record the truth it was evaluated by
(`evaluator_truth`). Run: cd libs/runfile && uv run python tests/test_store_evaluated.py"""

import atexit
import shutil
import tempfile
from pathlib import Path

from runfile import keys, mcapio
from runfile.adapters.duck import ROBOT
from runfile.store import build

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="store-evaluated-"))
atexit.register(shutil.rmtree, tmp, True)

CONTACTS = [{"t": 4.2, "truth_t": 104.2, "part": "foot_l", "obstacle": "sofa", "depth_m": 0.012, "by": "mujoco"},
            {"t": 7.9, "truth_t": 107.9, "part": "head", "obstacle": "door_left", "depth_m": 0.031, "by": "mujoco", "deepest": True}]
EVALUATED = {"kind": "evaluated", "text": "evaluated touched sofa; never reached the goal", "notable": True, "t_src": None,
          "raw": {"why": "touched sofa; never reached the goal", "pass": False, "failed": ["touched sofa", "never reached the goal"],
                  "no_verdict": None, "contacts_checked": True, "contacts_by": "mujoco", "contacts": CONTACTS, "contacts_omitted": 3}}
INVARIANT = {"kind": "invariant", "text": "invariant the trunk fell to 0.08 m", "notable": True, "t_src": None,
             "raw": {"rule": "fallen", "why": "the trunk fell to 0.08 m"}}
OTHER = {"kind": "tight_pivot", "text": "tight_pivot room_m 0.156", "notable": True, "t_src": 3.0, "raw": {"room_m": 0.156}}
TRUTH = {"available": True, "reason": None, "unenforced": ["max_tilt"]}


def run_of(name, events, **fields):
    key = keys.make_key("duck", "apartment", name)
    rec = dict(mcapio.new_run(key, dict(ROBOT), "apartment", "challenge", 1_000_000_000), **fields)
    return build(mcapio.read(mcapio.write(keys.run_dir(tmp, key), rec, events).parent)).run


run = run_of("evaluated", [(3.0, "event", OTHER), (5.0, "event", INVARIANT), (9.0, "event", EVALUATED), (9.5, "end", {"verdict": "ended"})],
             evaluator_truth=TRUTH)
by_kind = {e["kind"]: e for e in run["events"]}
j = by_kind["evaluated"].get("evaluated", {})
check("must fail: the evaluated event keeps the verdict, each failed rule apart",
      (j.get("pass"), j.get("failed"), j.get("no_verdict")) == (False, ["touched sofa", "never reached the goal"], None), j)
check("and the contacts it was evaluated by, with what was left out",
      (j.get("contacts_checked"), j.get("contacts_by"), j.get("contacts"), j.get("contacts_omitted")) == (True, "mujoco", CONTACTS, 3), j)
check("not the raw's `why`, which is the event's text", "why" not in j, j)
check("must fail: the invariant keeps its rule and why", by_kind["invariant"].get("invariant") == {"rule": "fallen", "why": "the trunk fell to 0.08 m"},
      by_kind["invariant"])
check("must fail: the run keeps the truth it was evaluated by", run.get("evaluator_truth") == TRUTH, run.get("evaluator_truth"))
check("other events are unchanged", by_kind["tight_pivot"] == {"t": 3.0, "kind": "tight_pivot", "text": OTHER["text"]}, by_kind["tight_pivot"])

old = dict(EVALUATED, text="evaluated NO VERDICT, rtf_low: 0.8 under 0.95",
           raw={"why": "NO VERDICT, rtf_low: 0.8 under 0.95", "contacts_checked": False, "contacts_by": "none", "contacts_why": "a dead touches op"})
run2 = run_of("older", [(9.0, "event", old), (9.5, "end", {"verdict": "ended"})])
check("a run recorded before the verdict's fields keeps the contact fields it has, and no verdict fields",
      run2["events"][0].get("evaluated") == {"contacts_checked": False, "contacts_by": "none", "contacts_why": "a dead touches op"}, run2["events"][0])
check("a run with no evaluator_truth has none", "evaluator_truth" not in run2, run2.get("evaluator_truth"))
run3 = run_of("bare", [(9.0, "event", dict(EVALUATED, raw={})), (9.5, "end", {"verdict": "ended"})])
check("an evaluated event with an empty raw has no `evaluated` key", "evaluated" not in run3["events"][0], run3["events"][0])

# the run's outcome, the evaluator's verdict in one word for the run list and the run's badge (STABILIZE-E, E1b: every challenge
# run's navigator ends `ended`, so its badge said `ended` whether it passed or failed)
check("must fail: a run the evaluator failed has the outcome `fail`, beside the navigator's verdict",
      (run.get("outcome"), run["verdict"]) == ("fail", "ended"), (run.get("outcome"), run["verdict"]))
passed = run_of("passed", [(9.0, "event", dict(EVALUATED, raw={"pass": True, "failed": [], "no_verdict": None})), (9.5, "end", {"verdict": "ended"})])
check("must fail: a run it passed, `pass`", passed.get("outcome") == "pass", passed.get("outcome"))
nv = run_of("noverdict", [(9.0, "event", dict(EVALUATED, raw={"pass": None, "failed": ["timeout"], "no_verdict": "rtf_low"})),
                          (9.5, "end", {"verdict": "ended"})])
check("must fail: a run with no verdict, `no_verdict`, whatever it broke", nv.get("outcome") == "no_verdict", nv.get("outcome"))
check("a run recorded before the verdict's fields, or with none, has no outcome", run2.get("outcome") is None and run3.get("outcome") is None,
      (run2.get("outcome"), run3.get("outcome")))

# ADR-0033: each touching episode as a `contact` event, every invariant with `first`, the evaluated event's minima and what was left out,
# the truth copy's integrity in the end record
ENTER = {"phase": "enter", "t": 4.2, "truth_t": 104.2, "part": "foot_l", "obstacle": "sofa", "depth_m": 0.002, "by": "simulator",
         "truth": [1.2, 0.4], "pos": [1.31, 0.45, 0.03]}
EXIT = {"phase": "exit", "t": 4.6, "truth_t": 104.6, "part": "foot_l", "obstacle": "sofa", "by": "simulator", "deepest_m": 0.004,
        "deepest_t": 104.3, "deep_pos": [1.32, 0.45, 0.02], "steps": 60, "duration_s": 0.4}
MINIMA = {"min_drop": {"m": 0.05, "truth_t": 101.0, "x": 0.95, "y": 0.0, "t": 1.0},
          "lowest_trunk": {"m": 0.1, "truth_t": 102.0, "x": 0.0, "y": 0.0, "t": 2.0}, "contact_events_omitted": 4, "invariant_events_omitted": 1}
COPY = {"ticks": 90, "paired": 88, "unpaired": 2, "max_gap_ms": 41.0, "max_gap_t": 6.5}
ev = lambda kind, raw, text: {"kind": kind, "text": text, "notable": True, "t_src": None, "raw": raw}  # noqa: E731
run4 = run_of("records", [(4.2, "event", ev("contact", ENTER, "contact enter: foot_l touched sofa")),
                          (4.6, "event", ev("contact", EXIT, "contact exit: foot_l off sofa")),
                          (5.0, "event", dict(INVARIANT, raw={**INVARIANT["raw"], "first": False})),
                          (9.0, "event", dict(EVALUATED, raw={**EVALUATED["raw"], **MINIMA})),
                          (9.5, "end", {"verdict": "ended", "truth_copy": COPY})])
evs = run4["events"]
check("must fail: a contact event keeps its record, enter and exit", [e.get("contact") for e in evs[:2]] == [ENTER, EXIT], evs[:2])
check("must fail: an invariant keeps `first`", evs[2].get("invariant", {}).get("first") is False, evs[2])
check("must fail: the evaluated event keeps the minima and what the events left out",
      {k: evs[3].get("evaluated", {}).get(k) for k in MINIMA} == MINIMA, evs[3].get("evaluated"))
check("must fail: the run keeps its truth copy's integrity", run4.get("truth_copy") == COPY, run4.get("truth_copy"))
check("a run whose end has none has no truth_copy", "truth_copy" not in run, run.get("truth_copy"))

print()
print("STORE EVALUATED", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
