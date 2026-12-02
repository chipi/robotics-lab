"""Versions on the seams that had none (RFC-0033 §3.4, gap 3): scene.json's scene_version and ticks.jsonl's ticks_version. A file
without one is version 1 (everything written before 2026-12-02); a reader refuses another, naming it; the scene's checksum is the
world's, so adding the version changes no recorded identity.
Run: cd libs/runfile && uv run python tests/test_versions.py"""

import json
import sys
import tempfile
from pathlib import Path

from runfile import scenefile
from runfile.adapters.duck import DuckLog
from runfile.navcontract import TICKS_VERSION

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


def refused(fn, *words):
    try:
        fn()
    except (ValueError, scenefile.SceneError) as e:
        return all(w in str(e) for w in words), str(e)
    return False, "not refused"


raw = json.loads((scenefile.REPOSITORY / "apartment" / "scene.json").read_text())
check("a stored scene without scene_version reads (it is version 1)", "scene_version" not in raw and scenefile.from_dict(raw).id == "apartment")
v1 = {**raw, "scene_version": 1}
check("scene_version 1 reads", scenefile.from_dict(v1).id == "apartment")
check("must fail: scene_version 2 is refused, naming both", *refused(lambda: scenefile.from_dict({**raw, "scene_version": 2}), "scene_version 2", "reads 1"))
check("the checksum is the world's: the same with and without scene_version", scenefile.checksum(raw) == scenefile.checksum(v1))

with tempfile.TemporaryDirectory() as d:
    run = Path(d) / "run-20261202-000000"
    run.mkdir()
    log = DuckLog(run, "apartment")
    check("a calibration line with ticks_version 1 reads", isinstance(log.feed(json.dumps({"event": "calibration", "ticks_version": 1, "t": 0.0})), list))
    check("a calibration line without one reads (older runs)", isinstance(DuckLog(run, "apartment").feed(json.dumps({"event": "calibration", "t": 0.0})), list))
    check("must fail: ticks_version 2 is refused, naming both",
          *refused(lambda: DuckLog(run, "apartment").feed(json.dumps({"event": "calibration", "ticks_version": TICKS_VERSION + 1, "t": 0.0})),
                   "ticks_version 2", "reads 1"))

print()
print("VERSIONS " + ("PASS" if not failures else f"FAIL ({len(failures)}): " + "; ".join(failures)))
sys.exit(1 if failures else 0)
