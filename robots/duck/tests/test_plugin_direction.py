"""The import direction between the navigator and its plugins (RFC-0038 step 2; no simulator). Run:
cd robots/duck && uv run python tests/test_plugin_direction.py

One way only: the navigator (duck_lab.nav.*) asks the plugins through the loader (`duck_lab.plugins`, `.interfaces`) and never imports a
plugin module's own names; a plugin imports only the neutral nav modules (NEUTRAL; `client` aside, step 3 moved them to libs/navcore and
their duck_lab.nav names are shims until step 8) or navcore itself, and nothing that imports `nav.run`. Checked on the source (every import statement, nested ones too) and at run time (what importing the plugins loads).
"""

import ast
import subprocess
import sys
from pathlib import Path

import duck_lab

SRC = Path(duck_lab.__file__).resolve().parent      # the package under test, so a copy on PYTHONPATH is what is checked
NEUTRAL = {"duck_lab.nav.client", "duck_lab.nav.follow", "duck_lab.nav.grid", "duck_lab.nav.frames", "duck_lab.nav.decision"}
LOADER = {"duck_lab.plugins", "duck_lab.plugins.interfaces"}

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

bad = [f"{p.name}:{n} imports {m}" for p in plugin_files for n, m in imports(p) if m.startswith("duck_lab.nav") and m not in NEUTRAL | {"duck_lab.nav"}]
check("a plugin imports only the neutral nav modules (client, follow, grid, frames, decision)", not bad, bad)

bad = [f"{p.name}:{n} imports {m}" for p in nav_files for n, m in imports(p)
       if m.startswith("duck_lab.plugins.") and m not in LOADER]
check("the navigator imports no plugin module's own names (the loader and the interfaces only)", not bad, bad)

neutral_files = [SRC / "nav" / (m.rsplit(".", 1)[1] + ".py") for m in sorted(NEUTRAL)]
bad = [f"{p.name}:{n} imports {m}" for p in neutral_files for n, m in imports(p)
       if m.startswith("duck_lab.plugins") or m in ("duck_lab.nav.run", "duck_lab.nav.runlog", "duck_lab.nav.server")]
check("a neutral nav module imports no plugin and not nav.run, runlog or server", not bad, bad)

probe = ("import sys, duck_lab.plugins, duck_lab.plugins.learned\n"
         "print(' '.join(sorted(m for m in sys.modules if m.startswith('duck_lab.nav.'))))")
loaded = set(subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True).stdout.split())
check("importing every plugin loads no nav module beyond the neutral ones", loaded <= NEUTRAL, sorted(loaded - NEUTRAL))

print("PLUGIN DIRECTION", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
