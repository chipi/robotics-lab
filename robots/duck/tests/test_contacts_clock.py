"""The checker's time (robots/duck/sim/contacts.py) is the run's clock, the sampler's: the `t` of a truth row, which is what the evaluator's
`proximity.t` and the simulator's `contact.first_t` are on. A log from before rows carried `t` has none, and its origin is its first row,
which the runner logged ~0.25 s after the sampler's start (before 2026-12-02). Rows here are three of baseline-A's ch3-s2 (the first
row, and the two before and at the sample that took the first touch into the box), `t` put in as the runner now writes it: the touch row's
is the result's contact.first_t 42.686 plus how long before its sample the touch was (49.28 - 49.265 s of sim_time), and the others
by the wall clock from it. MuJoCo is stubbed: this is the time arithmetic only (make test-contacts runs the collision).
Run: cd robots/duck && uv run python tests/test_contacts_clock.py"""

import importlib.util
import json
import sys
from pathlib import Path
from unittest import mock

for name in ("mujoco", "numpy", "scipy", "scipy.spatial"):
    sys.modules.setdefault(name, mock.MagicMock())
spec = importlib.util.spec_from_file_location("contacts", Path(__file__).resolve().parents[1] / "sim" / "contacts.py")
contacts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contacts)

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


rows = [json.loads(x) for x in (Path(__file__).parent / "fixtures" / "ch3-s2-truth-rows.jsonl").read_text().splitlines()]
first, before, touch = rows
logged_at = (touch["wall_ns"] - first["wall_ns"]) / 1e9       # what the checker read as the touch row's time before: seconds since the first row

check("the fixture is the recorded rows: the first at the sampler's 0.251 s, the touch's sample at 42.701", (first["t"], touch["t"]) == (0.251, 42.701),
      (first["t"], touch["t"]))
check("the first row's wall-clock origin put the touch at 42.45 s, 0.251 s off the run's clock", round(logged_at, 2) == 42.45
      and round(touch["t"] - logged_at, 3) == 0.251, logged_at)
check("a row with `t` is at that time: the run's clock, whatever the log's first row is", contacts.run_t(touch, first["wall_ns"]) == 42.701
      and contacts.run_t(before, first["wall_ns"]) == 42.651, contacts.run_t(touch, first["wall_ns"]))
old = {k: v for k, v in touch.items() if k != "t"}
check("a row of a log from before rows had `t` is seconds since the log's first row, as it was", contacts.run_t(old, first["wall_ns"]) == logged_at, contacts.run_t(old, first["wall_ns"]))

print("test_contacts_clock", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
