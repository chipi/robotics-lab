"""Which package may import which (RFC-0018 section 10). Run by `make check-boundaries`, which is part of `make lint`
and a step of the CI unit job.

    python3 scripts/check_boundaries.py [ROOT]

Every Python file of a project (a folder with a pyproject.toml and a src/) is read with `ast`; every import of one of the
lab's own packages is mapped to a UNIT by its module name, and the file's own unit is its module's (a file under src/) or
its project's (tests, probes, perf: they may import more, TESTS_EXTRA). An import the table does not allow is a failure,
with file, line and both units. Each project's `[tool.uv.sources]` path sources are held to the same table.

Units are named by module prefix, not by folder (MODULES), so the same table holds while the code is carved out of one
package into several, and after.

A host kind's fields are simhost's (RFC-0028 rule 1): outside libs/simhost, in source and in tests, reading one of KIND_FIELDS (an
attribute, or `getattr(x, "truth_port")`) is a failure; the caller asks `simhost.has_truth(host)` or `simhost.truth_address(host)` for
the truth, `simhost.world(host, scene)` for a scene's world file (`simhost.duckworld.world_file` for one an earlier run wrote),
`simhost.contacts(...)` for the contact source, `simhost.checkout(host)` for the simulator's source, `simhost.socket(host, name)` for a
robot's socket (None when the kind has none; `require_socket` refuses instead). `sockets` is also the navigator's own dictionary
(duck_lab.nav) and the duck's probes read the duck's host (RFC-0028 rule 5): neither is flagged for it. Building a host is not reading it, so a test fake's `truth_port=1`
keyword or `{"truth_port": 1}` dict, or an assignment to the attribute, passes: no file is exempt.
The duck's body server connection, `simhost.truth.Body`, is the duck kind's reader and is simhost's too (RFC-0028 rule 3): outside simhost
importing it (`from simhost.truth import Body`) or naming it (`simhost.truth.Body`, `truth.Body`) is a failure; `simhost.truth_reader(host)`
gives the host kind's reader. No file is exempt: the duck's probes ask for the reader too.

Calling `.as_json()` outside simhost is a failure too: it hands over the host's whole file, every kind field at once.

It is a lint for honest code, not a wall. It does not catch `getattr` with a variable attribute
name, `vars(host)`, `operator.attrgetter`, `dataclasses.asdict`, `.as_json` reached by `getattr` or kept as a bound method, nor reading the
host file's JSON directly, and it does not scan scripts/ (no project there).

What it cannot see: a module named in a string (`python -m duck_lab.x`, `importlib`), a `PYTHONPATH` or `sys.path`
trick, an import in a file outside a project's folders. It reads imports, not behaviour.

Two lists record what the table does not allow yet: EXCEPTIONS (permanent, each with its retiring RFC) and BASELINE
(to be removed; an entry no longer needed is a failure too, so the list only shrinks)."""

import ast
import sys
import tomllib
from pathlib import Path

# module prefix -> unit; the longest matching prefix wins
MODULES = {
    "runfile": "runfile",
    "robotgate": "robotgate",
    "missions": "missions",
    "navcore": "navcore",
    "legoconnect": "legoconnect",
    "lego_lab": "lego_lab",
    "worldmodel": "worldmodel",
    "simhost": "simhost",
    "observatory": "observatory",
    "mission_control": "mission_control",
    "nxt_lab": "nxt_lab",
    "labrunner": "labrunner",
    "duck_lab": "duck_lab",
    # the duck's navigator, a unit of its own (RFC-0022): it never imports the runner or the host library
    "duck_lab.joints": "duck_nav",
    "duck_lab.nav": "duck_nav",
    "duck_lab.payload": "duck_nav",
    "duck_lab.plugins": "duck_nav",
    "duck_lab.profile": "duck_nav",
    "duck_lab.robot": "duck_nav",
}

# who may import whom, in a project's source: libraries import only libraries, apps never import apps, robots never apps;
# the runner (labrunner) never a robot: it finds them by name (RFC-0022)
ALLOWED = {
    "runfile": set(),
    "robotgate": set(),
    "missions": set(),
    # the navigator's robot-neutral core (RFC-0038): no robot, no runner, no host library. worldmodel (step 6a: the guardrails' keep-out
    # asks whether a point is inside an outline) is a library of no robot, standard library only, importing nothing of the lab. robotgate (step
    # 6b: the robot protocol's client, navcore.client, speaks the gate's lease codes) is a leaf of its own
    "navcore": {"runfile", "worldmodel", "robotgate"},
    # the LEGO connector (RFC-0038 section 3.4): the run format's dead-reckoning and JSON-RPC, the gate's protocol; no robot, no navigator
    "legoconnect": {"runfile", "robotgate"},
    # the LEGO robots' navigator plugins (RFC-0038 step 9): the core's Protocols and the run format's JSON-RPC and scene file; never the
    # duck, the runner, the host library or the connector (a process in front of the gate, which a test starts, not imports)
    "lego_lab": {"runfile", "navcore"},
    "worldmodel": set(),
    "simhost": set(),
    "labrunner": {"runfile", "robotgate", "worldmodel", "simhost"},
    "observatory": {"runfile"},
    "mission_control": {"robotgate", "runfile", "missions"},
    "nxt_lab": {"runfile", "robotgate"},
    "duck_nav": {"runfile", "robotgate", "worldmodel", "navcore"},
    "duck_lab": {"runfile", "robotgate", "worldmodel", "simhost", "labrunner", "duck_nav", "navcore"},
}

# tests, probes and perf scripts of a project also drive neighbours: Chromium through the Observatory's shots, a run's writer
TESTS_EXTRA = {
    "observatory": set(),
    "mission_control": {"runfile", "observatory", "duck_lab", "duck_nav", "labrunner", "worldmodel", "simhost"},
    "nxt_lab": {"observatory"},
    "duck_lab": set(),
}

# modules of an allowed unit that a unit's source still may not import: the navigator gets everything as arguments from whoever
# starts it and never reads this machine's installation file (the operator's decision i, phase 5 step 1); runfile.registry reads it,
# and so do two functions that fall back to it (named as `from m import f` gives m.f; a call through `m.f` after `import m` is not seen)
FORBIDDEN_MODULES = {
    "duck_nav": ("runfile.installation", "runfile.registry", "runfile.catalog.default_data", "runfile.index.default_index"),
    # runfile.scenefile (RFC-0038 step 6e, the advisor's M1, ADR-0022): the scene is the runner's and the evaluator's, never the navigator's or a
    # robot's plugins' (dead_reckoning once read its bounds for a grid); a scene a navigator may plan on is a map a runner hands it (RFC-0040 S2)
    "navcore": ("runfile.installation", "runfile.registry", "runfile.catalog.default_data", "runfile.index.default_index", "runfile.scenefile"),
    "lego_lab": ("runfile.installation", "runfile.registry", "runfile.catalog.default_data", "runfile.index.default_index", "runfile.scenefile"),
    # Mission Control reads runs only through the Observatory's API, never the files (RFC-0024 question 5, the operator's rule of 2026-11-23):
    # nothing that opens the data folder, the index or a run's record. Its container mounts no data folder either (compose).
    "mission_control": ("runfile.catalog", "runfile.index", "runfile.mcapio", "runfile.store", "runfile.truthcopy", "runfile.signals"),
}

# by importing module, each with its retiring RFC; none now (the last, Mission Control's duck adapter importing the duck's
# navigator and the host library, was retired by phase 5 step 1, RFC-0023)
EXCEPTIONS: dict = {}

# to be removed (each a knot cut by a later commit of the restructure)
BASELINE = {}

# attribute names that belong to a host kind, read only inside simhost (RFC-0028 rule 1 also lists `pollen`: it is the duck's host file's
# key, not an attribute of the host, so there is nothing for this check to read)
KIND_FIELDS = {"truth_port", "scene_dir", "microduck_rl", "scenarios", "sockets"}

# where a KIND_FIELDS name is not a read of a host, or the rules let the duck's own code read the duck's host: `sockets` is also the
# dictionary the navigator is handed (duck_lab.nav, unit duck_nav: it never imports the host library), and the duck's probes are not
# the runner (RFC-0028 rule 5)
OWN_FIELDS = {"duck_nav": {"sockets"}}
PROBES = ("robots", "duck", "sim", "probes")

SKIP_DIRS = {".venv", "__pycache__", "node_modules", ".git", "site"}


def unit_of(module: str):
    parts = module.split(".")
    for n in range(len(parts), 0, -1):
        u = MODULES.get(".".join(parts[:n]))
        if u:
            return u
    return None


def projects(root: Path) -> list:
    found = set(root.glob("*/src")) | set(root.glob("*/*/src"))
    return sorted(s.parent for s in found if (s.parent / "pyproject.toml").exists()
                  and not (SKIP_DIRS & set(s.relative_to(root).parts)))


def package_names(project: Path) -> list:
    return sorted(p.name for p in (project / "src").iterdir() if p.is_dir() and (p / "__init__.py").exists())


def py_files(project: Path):
    for f in sorted(project.rglob("*.py")):
        if not SKIP_DIRS & set(f.relative_to(project).parts):
            yield f


def module_of(project: Path, f: Path):
    """The dotted module of a file under src/, else None."""
    rel = f.relative_to(project)
    if rel.parts[0] != "src":
        return None
    parts = list(rel.with_suffix("").parts[1:])
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imports(tree: ast.AST, module, is_pkg: bool):
    """(line, imported module name) for every import of anything, nested ones too; a `from m import a` also gives m.a."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield node.lineno, a.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                if module is None:
                    continue
                pkg = module.split(".") if is_pkg else module.split(".")[:-1]
                pkg = pkg[:len(pkg) - (node.level - 1)] if node.level > 1 else pkg
                base = ".".join(pkg + ([node.module] if node.module else []))
            full = [f"{base}.{a.name}" for a in node.names if a.name != "*"]
            if not any(n in MODULES for n in full):     # `from miniview import keys` imports the module keys, not miniview
                yield node.lineno, base
            for n in full:
                yield node.lineno, n


def kind_field_reads(tree: ast.AST, fields=KIND_FIELDS):
    """(line, field) for every read of a `fields` attribute, and every getattr/hasattr naming one; a store or a delete is
    building a host, not reading it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in fields and isinstance(node.ctx, ast.Load):
            yield node.lineno, node.attr
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("getattr", "hasattr") \
                and len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and node.args[1].value in fields:
            yield node.lineno, node.args[1].value


def host_json_calls(tree: ast.AST):
    """(line) of every `.as_json()` call: a host's whole file as a dict, every kind field at once (only the hosts have the method)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "as_json":
            yield node.lineno


def body_uses(tree: ast.AST):
    """(line) of every `from simhost.truth import Body`, and every `simhost.truth.Body` or `truth.Body` named."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "simhost.truth" and any(a.name in ("Body", "*") for a in node.names):
            yield node.lineno
        elif isinstance(node, ast.Attribute) and node.attr == "Body" and (
                (isinstance(node.value, ast.Name) and node.value.id == "truth") or (isinstance(node.value, ast.Attribute) and node.value.attr == "truth")):
            yield node.lineno


def check(root: Path) -> list:
    problems, used_baseline = [], set()
    provided = {}
    projs = projects(root)
    for p in projs:
        mods = {unit_of(module_of(p, f)) for f in py_files(p) if module_of(p, f)}
        provided[p.resolve()] = (mods | {unit_of(n) for n in package_names(p)}) - {None}
    for p in projs:
        pkgs = package_names(p)
        if not pkgs:
            continue
        own = unit_of(pkgs[0])
        if own is None:
            continue
        for f in py_files(p):
            rel = f.relative_to(root)
            module = module_of(p, f)
            unit = unit_of(module) if module else own
            allowed = ALLOWED[unit] | ({unit} if unit else set())
            if module is None:
                allowed |= TESTS_EXTRA.get(own, set()) | ALLOWED[own] | {own}
            try:
                tree = ast.parse(f.read_text(), str(f))
            except SyntaxError as e:
                problems.append(f"{rel}:{e.lineno}: does not parse: {e.msg}")
                continue
            if own != "simhost":
                fields = KIND_FIELDS - OWN_FIELDS.get(unit, set()) - ({"sockets"} if rel.parts[:4] == PROBES else set())
                for line, field in kind_field_reads(tree, fields):
                    problems.append(f"{rel}:{line}: reads .{field}, a host kind's field: ask simhost (has_truth, truth_address, world, contacts, checkout, "
                                    f"socket; RFC-0028 rule 1)")
                for line in host_json_calls(tree):
                    problems.append(f"{rel}:{line}: calls .as_json(), a host's whole file with every kind's field in it: ask simhost for what you need "
                                    f"(RFC-0028 rule 1)")
                for line in body_uses(tree):
                    problems.append(f"{rel}:{line}: uses simhost.truth.Body, the duck kind's truth reader: ask simhost.truth_reader(host) (RFC-0028 rule 3)")
            seen = set()
            for line, name in imports(tree, module, f.name == "__init__.py"):
                bad = [m for m in FORBIDDEN_MODULES.get(unit, ()) if module and (name == m or name.startswith(m + "."))]
                if bad and (line, bad[0]) not in seen:
                    seen.add((line, bad[0]))
                    problems.append(f"{rel}:{line}: {unit} imports {name}, a module it may not import (FORBIDDEN_MODULES)")
                target = unit_of(name)
                if (line, target) in seen:
                    continue
                seen.add((line, target))
                if target is None or target in allowed:
                    continue
                if module and target in EXCEPTIONS.get(module, set()):
                    continue
                if module and target in BASELINE.get(module, set()):
                    used_baseline.add(module)
                    continue
                problems.append(f"{rel}:{line}: {unit or own} imports {name} ({target}), which the table does not allow")
        try:
            src = tomllib.loads((p / "pyproject.toml").read_text()).get("tool", {}).get("uv", {}).get("sources", {})
        except tomllib.TOMLDecodeError as e:
            problems.append(f"{p.relative_to(root)}/pyproject.toml: does not parse: {e}")
            continue
        for dist, spec in src.items():
            if isinstance(spec, dict) and "path" in spec:
                dep = (p / spec["path"]).resolve()
                units = provided.get(dep)
                if units is None:
                    problems.append(f"{p.relative_to(root)}/pyproject.toml: path source {dist} = {spec['path']} is not a project here")
                elif not units & (ALLOWED[own] | TESTS_EXTRA.get(own, set()) | {own}):
                    problems.append(f"{p.relative_to(root)}/pyproject.toml: path source {dist} provides {sorted(units)}, "
                                    f"which {own} may not use")
    for module, units in BASELINE.items():
        if module not in used_baseline and any(module.split(".")[0] in package_names(p) for p in projs):
            problems.append(f"BASELINE lists {module}, which no longer breaks the table: remove the entry")
    return problems


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    for line in problems:
        print("FAIL " + line)
    print("boundaries", "FAIL" if problems else "PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
