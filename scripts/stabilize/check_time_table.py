"""Run with robots/duck/.venv/bin/python (it builds the scenes with outpost_runner). STABILIZE-AB leftover: common.TIME_ALLOWED (typed by hand) against the time each challenge's code gives, over seeds 1-10 and 301-308."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import TIME_ALLOWED  # noqa: E402
from outpost_runner.challenges import CHALLENGES, draw  # noqa: E402

bad = 0
for c, table in sorted(TIME_ALLOWED.items(), key=lambda x: int(x[0])):
    got = set()
    for s in list(range(1, 11)) + list(range(301, 309)):
        try:
            got.add(draw(c, s)[0].time_s)
        except Exception as e:  # noqa: BLE001
            got.add(f"error {type(e).__name__}")
    ok = got == {table}
    bad += not ok
    print(f"ch{c}: table {table}, code {sorted(got, key=str)} {'ok' if ok else 'DIFFERENT'}")
print("challenges in the code not in the table:", sorted(set(CHALLENGES) - set(TIME_ALLOWED), key=int))
print("TIME-TABLE", "PASS" if not bad else f"FAIL {bad}")
sys.exit(1 if bad else 0)
