"""Which package may import which (RFC-0018 section 10). Run by `make check-boundaries`, which is part of `make lint`
and a step of the CI unit job.

    python3 scripts/check_boundaries.py [ROOT]

Every Python file of a project (a folder with a pyproject.toml and a src/) is read with `ast`; every import of one of the
lab's own packages is mapped to a UNIT by its module name, and the file's own unit is its module's (a file under src/) or
its project's (tests, probes, perf: they may import more, TESTS_EXTRA). An import the table does not allow is a failure,
with file, line and both units. Each project's `[tool.uv.sources]` path sources are held to the same table.

Units are named by module prefix, not by folder (MODULES), so the same table holds while the code is carved out of one
package into several, and after.

A host kind's fields are outpost_host's (RFC-0028 rule 1): outside libs/simhost, in source and in tests, reading one of KIND_FIELDS (an
attribute, or `getattr(x, "truth_port")`) is a failure; the caller asks `outpost_host.has_truth(host)` or `outpost_host.truth_address(host)` for
the truth, `outpost_host.world(host, scene)` for a scene's world file (`outpost_host.duckworld.world_file` for one an earlier run wrote),
`outpost_host.contacts(...)` for the contact source, `outpost_host.checkout(host)` for the simulator's source, `outpost_host.socket(host, name)` for a
robot's socket (None when the kind has none; `require_socket` refuses instead). `sockets` is also the navigator's own dictionary
(duck_lab.nav) and the duck's probes read the duck's host (RFC-0028 rule 5): neither is flagged for it. Building a host is not reading it, so a test fake's `truth_port=1`
keyword or `{"truth_port": 1}` dict, or an assignment to the attribute, passes: no file is exempt.
The duck's body server connection, `outpost_host.truth.Body`, is the duck kind's reader and is outpost_host's too (RFC-0028 rule 3): outside outpost_host
importing it (`from outpost_host.truth import Body`) or naming it (`outpost_host.truth.Body`, `truth.Body`) is a failure; `outpost_host.truth_reader(host)`
gives the host kind's reader. No file is exempt: the duck's probes ask for the reader too.

Calling `.as_json()` outside outpost_host is a failure too: it hands over the host's whole file, every kind field at once.

It is a lint for honest code, not a wall. It does not catch `getattr` with a variable attribute
name, `vars(host)`, `operator.attrgetter`, `dataclasses.asdict`, `.as_json` reached by `getattr` or kept as a bound method, nor reading the
host file's JSON directly, and it does not scan scripts/ (no project there).

The paths RFC-0038 step 8 removed are a text rule, because an alias is named in strings, comments, JSON, a Makefile and the docs, not only in
imports: the fifteen `duck_lab.nav.<name>` and `duck_lab.plugins.interfaces` aliases (REMOVED) and `duck_lab.nav.cliff` (gone since the numbers
moved to the duck's profile) fail anywhere in a `*.py`, `*.js`, `*.json`, `*.toml`, `*.md`, the Makefile and `.github/workflows`, in a project or
not (scripts/, a folder outside the projects); in a `*.py` also `from duck_lab.nav import <alias>` (one line or a parenthesis) and `from duck_lab.plugins import
interfaces`. A path with slashes (`duck_lab/nav/frames.py`, an old file read from git or a base checkout) is not read. The history folders (HISTORY_DIRS)
keep the paths as they were when written; this file and its self-test name them and are not read.

What it cannot see: a module named in a string (`python -m duck_lab.x`, `importlib`), a `PYTHONPATH` or `sys.path`
trick, an import in a file outside a project's folders. It reads imports, not behaviour.

Two lists record what the table does not allow yet: EXCEPTIONS (permanent, each with its retiring RFC) and BASELINE
(to be removed; an entry no longer needed is a failure too, so the list only shrinks)."""

import ast
import os
import re
import sys
import tomllib
from pathlib import Path

# module prefix -> unit; the longest matching prefix wins
MODULES = {
    "runfile": "runfile",
    "robotgate": "robotgate",
    "missions": "missions",
    "navcore": "navcore",
    "outpost_connect": "outpost_connect",
    "worldmodel": "worldmodel",
    "outpost_host": "outpost_host",
    "observatory": "observatory",
    "mission_control": "mission_control",
    "nxt_lab": "nxt_lab",
    "outpost_runner": "outpost_runner",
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
# the runner (outpost_runner) never a robot: it finds them by name (RFC-0022)
ALLOWED = {
    "runfile": set(),
    "robotgate": set(),
    "missions": set(),
    # the navigator's robot-neutral core (RFC-0038): no robot, no runner, no host library. `navcore.plugins` (the capability plugins of step 7a,
    # once robots/lego's `lego_lab`) is in this unit, so it is held to the same: no robot, no runner, no host library, no connector, no
    # `runfile.scenefile`. worldmodel (step 6a: the guardrails' keep-out asks whether a point is inside an outline) is a library of no robot, standard library only, importing nothing of the lab. robotgate (step
    # 6b: the robot protocol's client, navcore.client, speaks the gate's lease codes) is a leaf of its own
    "navcore": {"runfile", "worldmodel", "robotgate"},
    # the LEGO connector (RFC-0038 section 3.4): the run format's dead-reckoning and JSON-RPC, the gate's protocol; no robot, no navigator
    "outpost_connect": {"runfile", "robotgate"},
    "worldmodel": set(),
    "outpost_host": set(),
    "outpost_runner": {"runfile", "robotgate", "worldmodel", "outpost_host"},
    "observatory": {"runfile"},
    "mission_control": {"robotgate", "runfile", "missions"},
    "nxt_lab": {"runfile", "robotgate"},
    "duck_nav": {"runfile", "robotgate", "worldmodel", "navcore"},
    "duck_lab": {"runfile", "robotgate", "worldmodel", "outpost_host", "outpost_runner", "duck_nav", "navcore"},
}

# tests, probes and perf scripts of a project also drive neighbours: Chromium through the Observatory's shots, a run's writer
TESTS_EXTRA = {
    "observatory": set(),
    "mission_control": {"runfile", "observatory", "duck_lab", "duck_nav", "outpost_runner", "worldmodel", "outpost_host"},
    "nxt_lab": {"observatory"},
    "duck_lab": set(),
}

# modules of an allowed unit that a unit's source still may not import: the navigator gets everything as arguments from whoever
# starts it and never reads this machine's installation file (the operator's decision i, phase 5 step 1); runfile.registry reads it,
# and so do two functions that fall back to it (named as `from m import f` gives m.f; a call through `m.f` after `import m` is not seen)
FORBIDDEN_MODULES = {
    "duck_nav": ("runfile.installation", "runfile.registry", "runfile.catalog.default_data", "runfile.index.default_index"),
    # runfile.scenefile (RFC-0038 step 6e, the advisor's M1, ADR-0022): the scene is the runner's and the evaluator's, never the navigator's or a
    # robot's plugins' (dead_reckoning once read its bounds for a grid); a scene a navigator may plan on is a map a runner hands it (RFC-0040 S2).
    # runfile.scenemap, the converter that makes that map (S2, RFC-0040 3.5 condition 3), is the runner's alone for the same reason
    "navcore": ("runfile.installation", "runfile.registry", "runfile.catalog.default_data", "runfile.index.default_index", "runfile.scenefile",
                "runfile.scenemap"),
    # Mission Control reads runs only through the Observatory's API, never the files (RFC-0024 question 5, the operator's rule of 2026-11-23):
    # nothing that opens the data folder, the index or a run's record. Its container mounts no data folder either (compose).
    "mission_control": ("runfile.catalog", "runfile.index", "runfile.mcapio", "runfile.store", "runfile.truthcopy", "runfile.signals"),
}

# by importing module, each with its retiring RFC; none now (the last, Mission Control's duck adapter importing the duck's
# navigator and the host library, was retired by phase 5 step 1, RFC-0023)
EXCEPTIONS: dict = {}

# to be removed (each a knot cut by a later commit of the restructure)
BASELINE = {}

# attribute names that belong to a host kind, read only inside outpost_host (RFC-0028 rule 1 also lists `pollen`: it is the duck's host file's
# key, not an attribute of the host, so there is nothing for this check to read)
KIND_FIELDS = {"truth_port", "scene_dir", "microduck_rl", "scenarios", "sockets"}

# where a KIND_FIELDS name is not a read of a host, or the rules let the duck's own code read the duck's host: `sockets` is also the
# dictionary the navigator is handed (duck_lab.nav, unit duck_nav: it never imports the host library), and the duck's probes are not
# the runner (RFC-0028 rule 5)
OWN_FIELDS = {"duck_nav": {"sockets"}}
PROBES = ("robots", "duck", "sim", "probes")

SKIP_DIRS = {".venv", "__pycache__", "node_modules", ".git", "site"}

# RFC-0038 step 8: what was a module alias of a navcore module, with the module that stands in its place (duck_lab.nav.explore_run is
# navcore.explorer); duck_lab.nav.cliff is no module at all (its numbers are the duck's profile: sensors.tof8x8.mount)
REMOVED = {"anomaly": "navcore.anomaly", "camera": "navcore.camera", "client": "navcore.client", "contract": "navcore.contract",
           "decision": "navcore.decision", "explore": "navcore.explore", "explore_run": "navcore.explorer", "follow": "navcore.follow",
           "frames": "navcore.frames", "grid": "navcore.grid", "pace": "navcore.pace", "side_drops": "navcore.side_drops",
           "stuck": "navcore.stuck", "sweep": "navcore.sweep"}
GONE = {"cliff": "the duck's profile (sensors.tof8x8.mount)"}
_REMOVED_RX = re.compile(r"duck_lab\.nav\.(" + "|".join(sorted(list(REMOVED) + list(GONE), key=len, reverse=True)) + r")\b|duck_lab\.plugins\.interfaces\b")

# ADR-0039: the NXT's kinematic simulator is gone: its host kind, `--engine`, the World class (WorldParams, Box, load_scene and check_start stay in
# nxt_lab.world) and the robots.nxt-mujoco robot folder (it is robots.nxt-registered). A live file naming one fails; a line saying
# `boundaries: allow-removed` (a refusal that names the old kind) is let through. Runs recorded on the engine keep their value: that is data, not text.
_GONE_RX = re.compile(r"nxt-kinematic-sim|--engine[ =]kinematic\b|nxt-web[^\n]*--engine[ =]mujoco\b|nxt_lab\.world\.World\b|from nxt_lab\.world import[^\n#]*\bWorld\b|robots\.nxt-mujoco|nxt-mj-1")
ALLOW_GONE = "boundaries: allow-removed"
# the paths as they were when written: history, decisions, RFCs, PRDs and work in progress (and what is not the repository's own)
HISTORY_DIRS = {("docs", "history"), ("docs", "adr"), ("docs", "rfc"), ("docs", "prd"), ("docs", "wip")}
NOT_SCANNED_DIRS = {".claude"}
SELF = {("scripts", "check_boundaries.py"), ("scripts", "test_check_boundaries.py")}
TEXT_SUFFIXES = {".py", ".js", ".json", ".toml", ".md"}
MAX_TEXT_BYTES = 2_000_000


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
    """(line) of every `from outpost_host.truth import Body`, and every `outpost_host.truth.Body` or `truth.Body` named."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "outpost_host.truth" and any(a.name in ("Body", "*") for a in node.names):
            yield node.lineno
        elif isinstance(node, ast.Attribute) and node.attr == "Body" and (
                (isinstance(node.value, ast.Name) and node.value.id == "truth") or (isinstance(node.value, ast.Attribute) and node.value.attr == "truth")):
            yield node.lineno


def removed_paths(root: Path) -> list:
    """RFC-0038 step 8 and ADR-0039: "file:line: ..." for every line of a live text file that names a removed alias, duck_lab.nav.cliff or the removed kinematic engine."""
    out = []
    for dirpath, dirs, files in os.walk(root):
        here = Path(dirpath).relative_to(root).parts
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS | NOT_SCANNED_DIRS and here + (d,) not in HISTORY_DIRS)
        for name in sorted(files):
            rel = here + (name,)
            f = Path(dirpath) / name
            workflow = here[:2] == (".github", "workflows")
            if rel in SELF or not (f.suffix in TEXT_SUFFIXES or name == "Makefile" or workflow) or f.is_symlink():
                continue
            if f.stat().st_size > MAX_TEXT_BYTES:
                continue
            text = f.read_text(errors="replace")
            hits, lines, dead = {}, text.splitlines(), {}
            for n, line in enumerate(lines, 1):
                m = _REMOVED_RX.search(line)
                if m:
                    hits[n] = m.group(0)
                g = _GONE_RX.search(line)
                if g and ALLOW_GONE not in line:
                    dead[n] = g.group(0)
            if f.suffix == ".py":
                try:
                    tree = ast.parse(text, str(f))
                except SyntaxError:
                    tree = None
                for node in ast.walk(tree) if tree else ():
                    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in ("duck_lab.nav", "duck_lab.plugins"):
                        for a in node.names:
                            if (node.module == "duck_lab.nav" and (a.name in REMOVED or a.name in GONE)) or (node.module == "duck_lab.plugins" and a.name == "interfaces"):
                                hits.setdefault(a.lineno, f"{node.module}.{a.name}")
                    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "nxt_lab.world":
                        for a in node.names:
                            if a.name == "World" and not (a.lineno <= len(lines) and ALLOW_GONE in lines[a.lineno - 1]):
                                dead.setdefault(a.lineno, "from nxt_lab.world import World")
            for n, path in sorted(hits.items()):
                gone = path.rsplit(".", 1)[-1]
                now = GONE.get(gone) or REMOVED.get(gone) or "navcore.interfaces"
                out.append(f"{'/'.join(rel)}:{n}: names {path}, removed (RFC-0038 step 8): it is {now}")
            for n, what in sorted(dead.items()):
                out.append(f"{'/'.join(rel)}:{n}: names {what}, removed (ADR-0039): the NXT is simulated on MuJoCo only (host kind nxt-mujoco-sim, robots.nxt-registered)")
    return out


def check(root: Path) -> list:
    problems, used_baseline = removed_paths(root), set()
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
            if own != "outpost_host":
                fields = KIND_FIELDS - OWN_FIELDS.get(unit, set()) - ({"sockets"} if rel.parts[:4] == PROBES else set())
                for line, field in kind_field_reads(tree, fields):
                    problems.append(f"{rel}:{line}: reads .{field}, a host kind's field: ask outpost_host (has_truth, truth_address, world, contacts, checkout, "
                                    f"socket; RFC-0028 rule 1)")
                for line in host_json_calls(tree):
                    problems.append(f"{rel}:{line}: calls .as_json(), a host's whole file with every kind's field in it: ask outpost_host for what you need "
                                    f"(RFC-0028 rule 1)")
                for line in body_uses(tree):
                    problems.append(f"{rel}:{line}: uses outpost_host.truth.Body, the duck kind's truth reader: ask outpost_host.truth_reader(host) (RFC-0028 rule 3)")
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
