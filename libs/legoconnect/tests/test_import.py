"""legoconnect knows no robot and no navigator: every module imports in a fresh interpreter with none of their packages loaded (RFC-0038
section 3.4). Run in legoconnect's own environment (make test-libs), where no robot is installed."""
import pkgutil
import subprocess
import sys

import legoconnect

OTHERS = ("duck_lab", "nxt_lab", "mission_control", "labrunner", "simhost", "navcore")

names = sorted(m.name for m in pkgutil.iter_modules(legoconnect.__path__))
fails = 0
for name in names:
    code = (f"import sys, legoconnect.{name}; "
            f"bad = sorted(m for m in sys.modules if m.split('.')[0] in {OTHERS!r}); print(','.join(bad))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FAIL legoconnect.{name} does not import: {out.stderr.strip().splitlines()[-1:]}")
        fails += 1
    elif out.stdout.strip():
        print(f"FAIL legoconnect.{name} loads another package of the lab: {out.stdout.strip()}")
        fails += 1
    else:
        print(f"PASS legoconnect.{name} imports alone")
if not {"settings", "state", "connector", "cli"} <= set(names):
    print(f"FAIL legoconnect lacks {sorted({'settings', 'state', 'connector', 'cli'} - set(names))}")
    fails += 1
print("LEGOCONNECT IMPORT PASS" if fails == 0 else f"LEGOCONNECT IMPORT FAIL ({fails})")
sys.exit(1 if fails else 0)
