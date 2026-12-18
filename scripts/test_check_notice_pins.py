"""Self-test of scripts/check_notice_pins.py: a notice that names the pin passes, one that names another commit, or a repository without
its pin, is flagged, and the repository's own two files agree. Run by `make lint`."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_notice_pins as c  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


RL, MD = "0daab160d3fb1c2cbaba16a4a19052f36709dd9e", "094d4bb4af31ec181156e1ea772437fdd7a55978"
OTHER = "1111111111111111111111111111111111111111"
PINS = json.dumps({"why": "the pins", "microduck": {"url": "https://github.com/pollen-robotics/microduck.git", "commit": MD},
                   "microduck_rl": {"url": "https://github.com/pollen-robotics/microduck_rl.git", "commit": RL}})
NOTICE = f"The model comes from <https://github.com/pollen-robotics/microduck_rl>, at the commit this lab pins (`{RL}`). Licence commit `7cc19616`."

check("a notice that names the pinned commit of its repository agrees", c.check(NOTICE, PINS) == [], c.check(NOTICE, PINS))
check("must fail: a notice naming another full commit is flagged, naming it", any(OTHER in line for line in c.check(NOTICE.replace(RL, OTHER), PINS)),
      c.check(NOTICE.replace(RL, OTHER), PINS))
check("must fail: a notice naming the repository with no commit is flagged", len(c.check(NOTICE.replace(f"(`{RL}`)", ""), PINS)) == 1)
check("a notice may name the other pin's commit too", c.check(NOTICE + f" And `{MD}`.", PINS) == [])
check("an abbreviated commit is not compared (a licence's own commit)", c.check(NOTICE + " Added in `deadbeef`.", PINS) == [])
check("a repository the notice does not name needs no commit (microduck is not credited here)", c.check(NOTICE, PINS) == [])
check("a repository named as a prefix of another does not count (microduck in microduck_rl)",
      c.check(f"<https://github.com/pollen-robotics/microduck_rl> `{RL}`", PINS) == [])
check("must fail: pins that are not JSON are reported, not raised", len(c.check(NOTICE, "{oops")) == 1)
check("must fail: pins with no commit are reported", len(c.check(NOTICE, json.dumps({"why": "x"}))) == 1)

repo = Path(__file__).resolve().parents[1]
check("the repository's NOTICE and pins agree (green on main's files)", c.main(["x", str(repo)]) == 0)
with tempfile.TemporaryDirectory(prefix="notice-pins-") as tmp:
    root = Path(tmp)
    (root / "robots/duck/sim").mkdir(parents=True)
    (root / c.PINS).write_text(PINS)
    (root / c.NOTICE).write_text(NOTICE.replace(RL, OTHER))
    check("must fail: a planted mismatch between the two files exits 1", c.main(["x", str(root)]) == 1)
    (root / c.NOTICE).write_text(NOTICE)
    check("... and the same files, made to agree, exit 0", c.main(["x", str(root)]) == 0)
    (root / c.NOTICE).unlink()
    check("must fail: a missing NOTICE exits 1", c.main(["x", str(root)]) == 1)
print("test_check_notice_pins " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
