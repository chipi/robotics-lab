"""outpost_connect knows no robot and no navigator: every module imports in a fresh interpreter with none of their packages loaded (RFC-0038
section 3.4). Run in outpost_connect's own environment (make test-libs), where no robot is installed."""
import pkgutil
import subprocess
import sys

import outpost_connect

OTHERS = ("duck_lab", "nxt_lab", "mission_control", "outpost_runner", "outpost_host", "navcore")

names = sorted(m.name for m in pkgutil.iter_modules(outpost_connect.__path__))
fails = 0
for name in names:
    code = (f"import sys, outpost_connect.{name}; "
            f"bad = sorted(m for m in sys.modules if m.split('.')[0] in {OTHERS!r}); print(','.join(bad))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FAIL outpost_connect.{name} does not import: {out.stderr.strip().splitlines()[-1:]}")
        fails += 1
    elif out.stdout.strip():
        print(f"FAIL outpost_connect.{name} loads another package of the lab: {out.stdout.strip()}")
        fails += 1
    else:
        print(f"PASS outpost_connect.{name} imports alone")
if not {"settings", "state", "connector", "cli"} <= set(names):
    print(f"FAIL outpost_connect lacks {sorted({'settings', 'state', 'connector', 'cli'} - set(names))}")
    fails += 1
print("LEGOCONNECT IMPORT PASS" if fails == 0 else f"LEGOCONNECT IMPORT FAIL ({fails})")
sys.exit(1 if fails else 0)
