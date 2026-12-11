"""navcore knows no robot: every module imports in a fresh interpreter with no robot package loaded (RFC-0038 step 3).
Run in navcore's own environment (make test-libs), where no robot is installed, and checked again by name: a navcore module that
imported duck_lab would fail here even where duck_lab is importable."""
import pkgutil
import subprocess
import sys

import navcore
import navcore.plugins

ROBOTS = ("duck_lab", "nxt_lab", "mission_control", "outpost_runner", "outpost_host")
SCENE = ("runfile.scenefile", "runfile.scenemap")     # the scene and its converter are the runner's: a navigator that loaded them could read the world (ADR-0022, RFC-0040 3.5)

names = sorted(m.name for m in pkgutil.iter_modules(navcore.__path__))
names += sorted(f"plugins.{m.name}" for m in pkgutil.iter_modules(navcore.plugins.__path__))    # the capability plugins (step 7a), each alone too
fails = 0
for name in names:
    code = (f"import sys, navcore.{name}; "
            f"bad = sorted(m for m in sys.modules if m.split('.')[0] in {ROBOTS!r} or m in {SCENE!r}); print(','.join(bad))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FAIL navcore.{name} does not import: {out.stderr.strip().splitlines()[-1:]}")
        fails += 1
    elif out.stdout.strip():
        print(f"FAIL navcore.{name} loads a robot's package or the scene reader or its converter: {out.stdout.strip()}")
        fails += 1
    else:
        print(f"PASS navcore.{name} imports alone")
expected = {"follow", "grid", "frames", "pace", "stuck", "sweep", "explore", "contract", "decision", "guards", "memory", "side_drops", "pivot", "rest", "interfaces", "client", "goals", "navigator",
            "guardrails", "anomaly", "recovery", "body", "plugins", "plugins.diffdrive", "plugins.range1d", "plugins.dead_reckoning", "plugins.looking", "plugins.rules"}
if not expected <= set(names):
    print(f"FAIL navcore lacks {sorted(expected - set(names))}")
    fails += 1
print("NAVCORE IMPORT PASS" if fails == 0 else f"NAVCORE IMPORT FAIL ({fails})")
sys.exit(1 if fails else 0)
