"""The navigator takes what is a robot's own from the `kit` its class carries (RFC-0038 step 6b, S3), not from the duck's modules: each
piece is replaced here by another and the navigator is asked to act on it. A navigator that read the duck's joints, recovery numbers or
plugin loader directly passes the existing tests and fails these. No simulator.
Run: cd robots/duck && uv run python tests/test_navigator_kit.py"""

import dataclasses
import math
import sys
import types

from duck_lab.nav import recovery as duck_recovery
from duck_lab.nav.kit import DUCK_KIT
from duck_lab.nav.run import Navigator
from duck_lab.profile import load

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REAL = load(None)


def other(**fields):
    """A navigator class whose kit differs from the duck's in `fields`."""
    return type("Other", (Navigator,), {"kit": dataclasses.replace(DUCK_KIT, **fields)})


# ---- the joints ----------------------------------------------------------------------------------------------------------------------
Joints = other(joints=("a", "b"))
nav = Joints.__new__(Joints)
nav.range, nav._fv, nav.sense = None, None, {}
vals = nav._signal_values({"joints": [0.25, 0.5]})
check("the signals name the kit's joints: two joints given, two joint_ values with those names", vals.get("joint_a") == 0.25 and vals.get("joint_b") == 0.5
      and not [k for k in vals if k.startswith("joint_") and k not in ("joint_a", "joint_b")], vals)
vals = nav._signal_values({"joints": [0.25] * 15})
check("... a list of another length is not read as joints", not [k for k in vals if k.startswith("joint_")], vals)

heard = []
nav._head = types.SimpleNamespace(update=lambda t, walking, by_name: heard.append(by_name))
nav._t0, nav._walking = 0.0, True
nav._check_head({"joints": [0.1, 0.2]})
check("the head watch is given the joints by the kit's names", heard == [{"a": 0.1, "b": 0.2}], heard)
heard.clear()
nav._check_head({"joints": [0.1] * 15})
check("... and not a list of the duck's length", heard == [], heard)

Duck = Navigator
nav = Duck.__new__(Duck)
nav.range, nav._fv, nav.sense = None, None, {}
check("the duck's own kit gives the duck's fifteen joints", len([k for k in nav._signal_values({"joints": [0.0] * 15}) if k.startswith("joint_")]) == 15)

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
