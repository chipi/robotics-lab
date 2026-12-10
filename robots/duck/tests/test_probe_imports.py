"""Every module a file under robots/duck/sim imports resolves, from the duck's own venv (RFC-0038 step 8). The probes are scripts no test
imports and `make lint`'s compileall reads syntax, not imports, so a module that moved (the aliases step 8 removed) broke them silently.
Each `import a.b` and `from a.b import c` is looked up with importlib.util.find_spec (c as a submodule, else as an attribute of a.b);
a sibling script is looked up with its own folder on the path and is never imported (importing it would run it).
Run: cd robots/duck && uv run python tests/test_probe_imports.py"""

import ast
import importlib
import importlib.util
import sys
import tempfile
from pathlib import Path

SIM = Path(__file__).resolve().parents[1] / "sim"

# Not in the duck's venv: the simulator's own python has them (the Makefile's MUJOCO_PYTHON / the probes' docstrings say which one runs a probe)
SIMULATOR_PYTHON_ONLY = {"mujoco": "the simulator's MuJoCo", "scipy": "the simulator's python (contacts.py reads a mesh with it)"}

GONE = "duck_lab." + "nav."      # in two pieces: scripts/check_boundaries.py reads this file for the removed paths too

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def wanted(tree: ast.AST):
    """(line, module, name or None) for every absolute import of a file, nested ones too."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield node.lineno, a.name, None
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for a in node.names:
                if a.name != "*":
                    yield node.lineno, node.module, a.name


def spec_of(name: str):
    try:
        return importlib.util.find_spec(name)
    except Exception:      # a parent that fails to import is not a spec
        return None


def unresolved(sim: Path) -> list:
    """["file:line: module (why)"] for every import under `sim` that does not resolve."""
    out, saved = [], list(sys.path)
    try:
        for f in sorted(sim.rglob("*.py")):
            sys.path.insert(0, str(f.parent))
            for line, mod, name in wanted(ast.parse(f.read_text(), str(f))):
                where = f"{f.relative_to(sim)}:{line}"
                spec = spec_of(mod)
                if spec is None:
                    if mod.split(".")[0] not in SIMULATOR_PYTHON_ONLY:
                        out.append(f"{where}: {mod} (no such module)")
                elif name and not (spec.origin and Path(spec.origin).resolve().parent == f.resolve().parent) \
                        and spec_of(f"{mod}.{name}") is None:
                    try:
                        has = hasattr(importlib.import_module(mod), name)
                    except Exception as e:
                        out.append(f"{where}: {mod} (does not import: {type(e).__name__}: {e})")
                        continue
                    if not has:
                        out.append(f"{where}: {mod}.{name} (the module has no such name)")
            sys.path.pop(0)
    finally:
        sys.path[:] = saved
    return out


bad = unresolved(SIM)
check("every import of every file under robots/duck/sim resolves", not bad, bad)
check("the files and their imports were found", len(list(SIM.rglob("*.py"))) > 50)

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    (t / "good.py").write_text("import json\nfrom duck_lab.plugins import mapd\nfrom navcore import frames\nimport mujoco\nfrom scipy.spatial import KDTree\n")
    check("self-test: real modules, a submodule by `from`, and the simulator's mujoco and scipy pass", unresolved(t) == [], unresolved(t))
    (t / "bad_module.py").write_text(f"from {GONE}frames import Localizer\n")
    (t / "bad_name.py").write_text("from duck_lab.nav import no_such_module\n")
    (t / "bad_plain.py").write_text(f"import {GONE}explore_run\n")
    got = unresolved(t)
    check("self-test: a module that is gone, a name the package lacks and a plain import of a gone module each fail",
          len(got) == 3 and any("bad_module.py:1" in g for g in got) and any("bad_name.py:1" in g for g in got) and any("bad_plain.py:1" in g for g in got), got)

print("PROBE IMPORTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
