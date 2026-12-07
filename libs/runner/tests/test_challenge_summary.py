"""`ch<N>-summary.json` counts every run of challenge N in its folder (STABILIZE-E, E1a): a batch calls `lab-challenge` once a seed
into one --out, and the file used to hold the last call's runs only (110 of 595 on disk disagreed with their folder). A run with no
verdict is neither passed nor failed."""

import json
import tempfile
from pathlib import Path

from labrunner import challenge

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def run(out, scene, name, ch, passed, failed=(), no_verdict=None):
    d = out / scene / name
    d.mkdir(parents=True)
    row = {"challenge": ch, "scene": scene, "run": f"duck/{scene}/{name}", "pass": passed, "failed": list(failed)}
    if no_verdict:
        row["no_verdict"] = no_verdict
    (d / "result.json").write_text(json.dumps(row))
    return row


out = Path(tempfile.mkdtemp(prefix="summary-"))
run(out, "ch30-s301", "run-1", "30", True)                                  # an earlier call, same --out
run(out, "ch30-s302", "run-2", "30", False, ["stalled: 15 s without getting closer"])
run(out, "ch30-s303", "run-3", "30", None, ["contact: jaw on box"], no_verdict="rtf_low")
run(out, "ch3-s1", "run-4", "3", False, ["timeout"])                        # another challenge in the same folder
last = run(out, "ch30-s304", "run-5", "30", True)                           # this call's one run

s = challenge.summary(out, "30", [last], minutes=1.25)
check("the summary counts every run of the challenge in the folder, not only this call's", s["runs"] == 4 and s["passed"] == 2, s)
check("a run with no verdict is counted apart, not as a failure", s["no_verdict"] == [("duck/ch30-s303/run-3", "rtf_low")]
      and s["failures"] == [("duck/ch30-s302/run-2", ["stalled: 15 s without getting closer"])], s)
check("the rate is over the runs with a verdict", s["rate"] == round(2 / 3, 3), s)
check("another challenge's runs in the same folder are not counted", all("ch3-" not in r for r, _ in s["failures"]), s)
check("this call's own count is kept apart", s["this_call"] == {"runs": 1, "passed": 1, "minutes": 1.25}, s)
s3 = challenge.summary(out, "3", [], minutes=0.0)
check("challenge 3's summary has its own run only", s3["runs"] == 1 and s3["passed"] == 0 and s3["rate"] == 0.0, s3)
empty = challenge.summary(Path(tempfile.mkdtemp(prefix="summary-")), "30", [], minutes=0.0)
check("a folder with no run of it: no rate", empty["runs"] == 0 and empty["rate"] is None, empty)
nv = Path(tempfile.mkdtemp(prefix="summary-"))
run(nv, "ch30-s305", "run-6", "30", None, no_verdict="rtf_low")
only_nv = challenge.summary(nv, "30", [], minutes=0.0)
check("runs with no verdict only: counted, no rate", only_nv["runs"] == 1 and only_nv["rate"] is None and only_nv["failures"] == [], only_nv)

print("FAILED: " + "; ".join(failures) if failures else "ALL PASS")
raise SystemExit(1 if failures else 0)
