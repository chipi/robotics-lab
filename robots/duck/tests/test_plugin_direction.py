"""The import direction between the navigator and its plugins (RFC-0038 step 2; no simulator). Run:
cd robots/duck && uv run python tests/test_plugin_direction.py

One way only: the navigator (duck_lab.nav.*) asks the plugins through the loader (`duck_lab.plugins`; the interfaces are navcore's) and never
imports a plugin module's own names; a plugin imports no duck_lab.nav module (the neutral ones, client, follow, grid, frames and decision, are
navcore's since steps 3 and 6; that navcore imports no duck's module is scripts/check_boundaries.py's). Checked on the source (every import
statement, nested ones too) and at run time (what importing the plugins loads).
"""

import ast
import subprocess
import sys
from pathlib import Path

import duck_lab

SRC = Path(duck_lab.__file__).resolve().parent      # the package under test, so a copy on PYTHONPATH is what is checked
LOADER = {"duck_lab.plugins"}

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def imports(path: Path) -> list:
    """(line, module) of every module a file imports, `from a import b` counting a.b too when a is a package of ours."""
    out = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [(node.lineno, a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.append((node.lineno, node.module))
            out += [(node.lineno, f"{node.module}.{a.name}") for a in node.names if node.module in ("duck_lab", "duck_lab.nav", "duck_lab.plugins")]
    return out


plugin_files = sorted((SRC / "plugins").glob("*.py"))
nav_files = sorted((SRC / "nav").glob("*.py"))

bad = [f"{p.name}:{n} imports {m}" for p in plugin_files for n, m in imports(p) if m.startswith("duck_lab.nav") and m != "duck_lab.nav"]
check("a plugin imports no nav module (the neutral ones are navcore's)", not bad, bad)

bad = [f"{p.name}:{n} imports {m}" for p in nav_files for n, m in imports(p)
       if m.startswith("duck_lab.plugins.") and m not in LOADER]
check("the navigator imports no plugin module's own names (the loader only)", not bad, bad)

probe = ("import sys, duck_lab.plugins, duck_lab.plugins.learned\n"
         "print(' '.join(sorted(m for m in sys.modules if m.startswith('duck_lab.nav.'))))")
loaded = set(subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True).stdout.split())
check("importing every plugin loads no nav module", not loaded, sorted(loaded))

print("PLUGIN DIRECTION", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
