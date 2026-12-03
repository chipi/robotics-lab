"""A run file written before the rename to evaluator (the operator's decision, 2026-12-03) reads with the names used since: its
`judged` event as `evaluated`, its record's judge_profile, judge_scene and judge_truth as evaluator_profile, evaluator_scene and
evaluator_truth (runfile.wire, runfile.store); a run recorded since reads as it was written.
Run: cd libs/runfile && uv run python tests/test_before_evaluator.py"""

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


tmp = Path(tempfile.mkdtemp(prefix="before-evaluator-"))
atexit.register(shutil.rmtree, tmp, True)
PROFILE = {"id": "duck", "version": 7, "path": "robots/duck/profile.json", "checksum": "abc"}
SCENE = {"id": "ch24-s4", "checksum": "def"}
TRUTH = {"available": True}


def run(name: str, kind: str, prefix: str) -> Path:
    key = keys.make_key("duck", "ch24-s4", name)
    rec = {**mcapio.new_run(key, dict(ROBOT), "ch24-s4", "challenge", 1_000_000_000),
           f"{prefix}_profile": PROFILE, f"{prefix}_scene": SCENE, f"{prefix}_truth": TRUTH}
    ev = {"kind": kind, "text": "PASS", "notable": True, "t_src": 2.0, "raw": {"pass": True, "failed": [], "contacts_by": "simulator"}}
    return mcapio.write(keys.run_dir(tmp, key), rec, [(2.0, "event", ev), (2.0, "end", {"verdict": "reached"})])


for name, kind, prefix in (("old", "judged", "judge"), ("now", "evaluated", "evaluator")):
    d = build(mcapio.read(run(name, kind, prefix).parent))
    ev = [e for e in d.run["events"] if e["kind"] in ("judged", "evaluated")]
    check(f"the {name} run's verdict event reads as evaluated, with its fields", [e["kind"] for e in ev] == ["evaluated"]
          and ev[0].get("evaluated") == {"pass": True, "failed": [], "contacts_by": "simulator"}, ev)
    check(f"the {name} run's record reads as evaluator_profile, evaluator_scene and evaluator_truth",
          (d.run.get("evaluator_profile"), d.run.get("evaluator_scene"), d.run.get("evaluator_truth")) == (PROFILE, SCENE, TRUTH)
          and not any(k.startswith("judge") for k in d.run), {k: v for k, v in d.run.items() if "judge" in k or "evaluator" in k})

print("FAIL" if failures else "PASS", f"({len(failures)} failed)" if failures else "")
raise SystemExit(1 if failures else 0)
