"""How a goal run ends in the official run and in the Observatory's catalog (acceptance pass 2026-12-09, gap N8): the navigator's own run
says `ended` whatever its goal came to, so a goal that was reached showed as `ended` in the catalog and the run header. The runner knows
the goal's state, and the official run's end carries it: `reached`, `refused`, `failed`... A goal that is still running when the run is
closed has no end state yet, so the navigator's own word stays. Stand-in runner; the copy and the catalog are the real ones.
Run: cd libs/runner && uv run python tests/test_navapi_end.py"""

import atexit
import shutil
import tempfile
import types
from pathlib import Path

from outpost_runner import navapi
from runfile import keys, mcapio
from runfile.catalog import Catalog

failures = []
navapi.evaluator_layout = lambda scene_file, data: None      # a goal's layout is test_navapi_clock's: this one is about how the run ends


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="navapi-end-"))
atexit.register(shutil.rmtree, tmp, True)
T0 = 1_795_000_000 * 10**9
runner = types.SimpleNamespace(out=tmp / "out", data=tmp / "official", payload_data=tmp / "payload", has_truth=False,
                               host=types.SimpleNamespace(source=tmp / "host.json", kind="pollen-duck-sim", truth_port=None), variant="real",
                               evaluator_scene=None, scene=types.SimpleNamespace(path=None))


def navigator_run(name: str, last: str) -> str:
    """The run the navigator wrote, as the acceptance pass found it: its goal's last event and segment outcome, and the end `ended`."""
    key = keys.make_key("rover", "apartment", name)
    rec = mcapio.new_run(key, {"name": "rover", "radius": 0.1, "height": 0.2}, "apartment", "goal", T0, "writer")
    seg = {"index": 0, "t_start": 0.0, "t_end": 2.0, "origin_src": 0.0, "goal": [1.0, 0.0]}
    if last != "failed":
        seg["outcome"] = last
    records = [(0.5, "tick", {"belief": [0.0, 0.0, 0.0]}), (1.0, "tick", {"belief": [0.5, 0.0, 0.0]}),
               (2.0, "event", {"kind": last, "text": last, "notable": True, "t_src": 2.0, "raw": {}}), (2.0, "segment", seg),
               (2.0, "end", {"verdict": "ended"})]
    mcapio.write(keys.run_dir(runner.payload_data, key), rec, records)
    return key


def official(name: str, state: str | None, last: str) -> dict:
    """The goal's run as the runner closes it with `state`, and what the catalog says of it."""
    key = navigator_run(name, last)
    evaluator = types.SimpleNamespace(meta={"path": "profile.json", "checksum": "sha256:0", "version": None, "profile_version": 3})
    watch = navapi.GoalWatch(runner, key, [], evaluator)
    watch.state = state
    watch.finish()
    cat = Catalog(tmp / "official", index=tmp / f"index-{name}.sqlite")
    cat.scan()
    return {r["key"]: r for r in cat.list_runs()}[key]


for state in ("reached", "refused", "failed", "timeout", "stalled", "cancelled"):
    row = official(f"g-{state}", state, state)
    check(f"must fail: a goal that ended {state} shows {state} as the run's verdict, not ended", row["verdict"] == state, row)
    check(f"a goal that ended {state} is an ended run, and the evaluator judged nothing: no outcome", row["status"] == "ended"
          and row["outcome"] is None, row)

row = official("g-open", "running", "reached")
check("a goal still running when its run is closed has no end state: the navigator's own word stays", row["verdict"] == "ended", row)
row = official("g-none", None, "reached")
check("a run closed before any state was seen keeps the navigator's own word", row["verdict"] == "ended", row)

print()
print("NAVAPI END", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
