"""Self-test of the Makefile's `robots` target: the command the pages' "not built on this machine (make robots)" names
plans (make -n; nothing is built) the duck's meshes on a machine with no Pollen checkout (a fresh worktree on any machine) by falling back to robots-duck.

    python3 scripts/test_makefile_robots.py"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def plan(**var) -> str:
    args = ["make", "-n", "-C", str(ROOT), "robots"] + [f"{k}={v}" for k, v in var.items()]
    return subprocess.run(args, capture_output=True, text=True).stdout


pollen = plan(MUJOCO_PYTHON=sys.executable)
check("with a MuJoCo python, robots plans to build from it", f"{sys.executable} robots/duck/from_mjcf.py" in pollen and "duck-model-fetch" not in pollen, pollen)
absent = plan(MUJOCO_PYTHON="/nonexistent/python")
check("without one, robots falls back to the pinned model and a venv of its own (robots-duck)",
      "duck-mujoco-venv" in absent and "from_mjcf.py" in absent and "/nonexistent/python" not in absent, absent)

if failures:
    sys.exit(f"FAIL: {failures}")
print("test_makefile_robots PASS")
