"""Self-test of scripts/check_boundaries.py: a forbidden import fails, an allowed one passes, an exception and a stale
baseline entry behave as documented, and a path source is held to the table. Run by `make lint`.

    python3 scripts/test_check_boundaries.py"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_boundaries as cb  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def project(root: Path, where: str, package: str, files: dict, sources: str = ""):
    """A project at root/where with src/<package>/ holding `files` ({relative path: text}), and a tests/ folder for the keys
    starting with tests/."""
    p = root / where
    (p / "src" / package).mkdir(parents=True)
    (p / "src" / package / "__init__.py").write_text("")
    (p / "pyproject.toml").write_text(f'[project]\nname = "{package}"\n{sources}')
    for rel, text in files.items():
        f = p / ("src/" + package + "/" + rel if not rel.startswith("tests/") else rel)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)


def run(build, baseline=None, exceptions=None) -> list:
    saved = cb.BASELINE, cb.EXCEPTIONS
    cb.BASELINE = {} if baseline is None else baseline
    cb.EXCEPTIONS = {} if exceptions is None else exceptions
    try:
        with tempfile.TemporaryDirectory() as tmp:
            build(Path(tmp))
            return cb.check(Path(tmp))
    finally:
        cb.BASELINE, cb.EXCEPTIONS = saved


# an allowed import: the Observatory reads the run format; the duck reads the format, the gate and the world model
got = run(lambda r: (project(r, "libs/runfile", "runfile", {"keys.py": "X = 1\n"}),
                     project(r, "apps/observatory", "observatory", {"a.py": "from runfile import keys\nimport runfile.keys\n"}),
                     project(r, "robots/duck", "duck_lab", {"n.py": "from runfile import keys\nfrom robotgate import gate\nimport worldmodel.site\n"})))
check("allowed imports pass", got == [], got)

# a library importing the app above it
got = run(lambda r: (project(r, "libs/runfile", "runfile", {"x.py": "import observatory.server\n"}),
                     project(r, "apps/observatory", "observatory", {})))
check("a library importing an app fails, with file and line", len(got) == 1 and "libs/runfile/src/runfile/x.py:1" in got[0]
      and "observatory" in got[0], got)

# an app importing an app, a robot importing an app, a nested (function-level) import
got = run(lambda r: (project(r, "apps/observatory", "observatory", {"x.py": "def f():\n    from mission_control import core\n"}),
                     project(r, "apps/mission-control", "mission_control", {}),
                     project(r, "robots/duck", "duck_lab", {"y.py": "import observatory\n"})))
check("an app importing an app, a robot importing an app, and a nested import all fail", len(got) == 2 and any("x.py:2" in g for g in got), got)

# a module whose unit differs from its package (the carve-out in progress: MODULES maps a prefix, not a folder)
cb.MODULES.update({"miniview": "observatory", "miniview.keys": "runfile"})
got = run(lambda r: (project(r, "viewer", "miniview", {"keys.py": "", "server.py": ""}),
                     project(r, "duck", "duck_lab", {"a.py": "from miniview import keys\nfrom miniview.keys import X\n"})))
check("`from miniview import keys` is the format when the table says so, not the Observatory", got == [], got)
del cb.MODULES["miniview.keys"]
got = run(lambda r: (project(r, "viewer", "miniview", {"keys.py": "", "server.py": ""}),
                     project(r, "duck", "duck_lab", {"a.py": "from miniview import server\n"})))
check("`from miniview import server` is the Observatory, which the duck may not import", len(got) == 1, got)
del cb.MODULES["miniview"]

# a test may import its neighbour the table gives it, and nothing else
got = run(lambda r: (project(r, "apps/nxt-web", "nxt_lab", {"tests/t.py": "from observatory.shots import launch\n"}),
                     project(r, "apps/observatory", "observatory", {})))
check("nxt-web's test may launch Chromium through the Observatory", got == [], got)
got = run(lambda r: (project(r, "apps/nxt-web", "nxt_lab", {"nxt.py": "from observatory.shots import launch\n"}),
                     project(r, "apps/observatory", "observatory", {})))
check("... its source may not", len(got) == 1, got)

# an exception is by module and unit, and only that
exc = {"mission_control.duck": {"duck_nav"}}     # (duck_lab.nav is the navigator's own unit, RFC-0022)
got = run(lambda r: (project(r, "apps/mission-control", "mission_control", {"duck.py": "from duck_lab.nav.server import Navigator\n",
                                                                           "other.py": "from duck_lab.nav.server import Navigator\n"}),
                     project(r, "robots/duck", "duck_lab", {})), exceptions=exc)
check("a listed exception passes, the same import elsewhere fails", len(got) == 1 and "other.py" in got[0], got)

# a baseline entry lets a breach through, and fails when it is no longer needed
base = {"worldmodel.objects": {"duck_nav"}}
got = run(lambda r: project(r, "libs/worldmodel", "worldmodel", {"objects.py": "from duck_lab.nav.kit import DUCK_KIT\n"}), baseline=base)
check("a baseline entry lets its breach through", got == [], got)
got = run(lambda r: project(r, "libs/worldmodel", "worldmodel", {"objects.py": "OVERHEAD_M = 0.3\n"}), baseline=base)
check("a baseline entry that no longer breaks the table is a failure (the list only shrinks)", len(got) == 1 and "BASELINE" in got[0], got)

# the runner and the navigator (RFC-0022): the navigator never imports the runner or the host library, the runner never a
# robot's package, and a robot's tools may use the runner
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {"nav/run.py": "import outpost_runner.remote\n",
                                                             "payload.py": "import outpost_host\n",
                                                             "site_cli.py": "from outpost_runner.rooms import ROOMS\nimport outpost_host\n"}),
                     project(r, "libs/runner", "outpost_runner", {}), project(r, "libs/simhost", "outpost_host", {})))
check("the navigator may not import the runner nor the host library; the duck's tools may",
      len(got) == 2 and any("nav/run.py" in g for g in got) and any("payload.py" in g for g in got), got)
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"remote.py": "from duck_lab.nav.server import Navigator\n",
                                                             "go.py": "import duck_lab.robot\n"}),
                     project(r, "robots/duck", "duck_lab", {})))
check("the runner may not import a robot's package (it finds robots by name)", len(got) == 2, got)
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {"nav/server.py": "from runfile import installation\n",
                                                             "profile.py": "import runfile.registry\nfrom runfile.profile import checksum\n",
                                                             "nav/runlog.py": "from runfile.catalog import default_data, data_from_env\n",
                                                             "site_cli.py": "from runfile import installation\n"}),
                     project(r, "libs/runfile", "runfile", {})))
check("must fail: the navigator may not read the installation file (runfile.installation, runfile.registry, catalog.default_data; "
      "the operator's decision i); the rest of runfile and the duck's tools may",
      len(got) == 3 and any("nav/server.py:1" in g for g in got) and any("profile.py:1" in g for g in got)
      and any("nav/runlog.py:1" in g and "default_data" in g for g in got), got)

got = run(lambda r: (project(r, "apps/mission-control", "mission_control", {"core.py": "from runfile.profile import checksum\nfrom runfile import registry, installation\n",
                                                                          "runs.py": "from runfile.catalog import Catalog\nimport runfile.mcapio\nfrom runfile import index\n"}),
                     project(r, "libs/runfile", "runfile", {})))
check("Mission Control reads runs only through the Observatory's API: no catalog, index or MCAP reader of the run format "
      "(RFC-0024 question 5); its profile, registry and installation reads are allowed",
      len(got) == 3 and all("runs.py" in g for g in got) and not any("core.py" in g for g in got), got)

# a path source is held to the table
got = run(lambda r: (project(r, "libs/runfile", "runfile", {}, '[tool.uv.sources]\nduck-lab = { path = "../../robots/duck" }\n'),
                     project(r, "robots/duck", "duck_lab", {})))
check("a library with a path source to a robot fails", len(got) == 1 and "pyproject.toml" in got[0], got)
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {}, '[tool.uv.sources]\nrunfile = { path = "../../libs/runfile" }\n'),
                     project(r, "libs/runfile", "runfile", {})))
check("a robot with a path source to the format passes", got == [], got)
got = run(lambda r: project(r, "robots/duck", "duck_lab", {}, '[tool.uv.sources]\nrunfile = { path = "../../libs/nowhere" }\n'))
check("a path source that is not a project is a failure", len(got) == 1, got)

# mission planning (RFC-0030): Mission Control imports it, and it imports nothing of the lab, so it has no path to a robot
got = run(lambda r: (project(r, "libs/missions", "missions", {"planner.py": "import robotgate\nfrom runfile import navcontract\nimport mission_control.core\nimport outpost_host\n"}),
                     project(r, "libs/gate", "robotgate", {}), project(r, "libs/runfile", "runfile", {}),
                     project(r, "apps/mission-control", "mission_control", {}), project(r, "libs/simhost", "outpost_host", {})))
check("the planning library may import no package of the lab: not the gate, the run format, Mission Control nor the host library",
      len(got) == 4 and all("libs/missions/src/missions/planner.py" in g for g in got), got)
got = run(lambda r: (project(r, "apps/mission-control", "mission_control", {"planning.py": "from missions import goals\nimport missions.planner\n"},
                             '[tool.uv.sources]\nmissions = { path = "../../libs/missions" }\n'),
                     project(r, "libs/missions", "missions", {"goals.py": "import json\n"})))
check("Mission Control may import the planning library, and name it as a path source", got == [], got)
got = run(lambda r: (project(r, "libs/missions", "missions", {}, '[tool.uv.sources]\nrunfile = { path = "../runfile" }\n'),
                     project(r, "libs/runfile", "runfile", {})))
check("the planning library with a path source to another library fails", len(got) == 1 and "pyproject.toml" in got[0], got)
got = run(lambda r: (project(r, "apps/observatory", "observatory", {"a.py": "import missions\n"}), project(r, "libs/missions", "missions", {})))
check("only Mission Control may import the planning library: the Observatory may not", len(got) == 1, got)

# the navigator's core (RFC-0038): the duck's navigator imports it; it imports the run format only, never a robot or the runner
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"grid.py": "from runfile import navcontract\nimport duck_lab.nav.run\nimport outpost_runner\nimport outpost_host\n"}),
                     project(r, "libs/runfile", "runfile", {}), project(r, "robots/duck", "duck_lab", {"nav/__init__.py": ""}),
                     project(r, "libs/runner", "outpost_runner", {}), project(r, "libs/simhost", "outpost_host", {})))
check("the navigator's core may import the run format and nothing else of the lab: not a robot, the runner nor the host library",
      len(got) == 3 and all("libs/navcore/src/navcore/grid.py" in g for g in got), got)
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {"nav/__init__.py": "", "nav/run.py": "from navcore import grid\n"},
                             '[tool.uv.sources]\nnavcore = { path = "../../libs/navcore" }\n'),
                     project(r, "libs/navcore", "navcore", {"grid.py": "import math\n"})))
check("the duck's navigator may import the core and name it as a path source", got == [], got)
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"a.py": "from runfile import installation\n"}), project(r, "libs/runfile", "runfile", {})))
check("the navigator's core never reads the machine's installation file", len(got) == 1, got)
# step 6a: the guardrails moved in and ask worldmodel whether a point is inside an outline; worldmodel knows no robot and imports nothing
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"guardrails.py": "from worldmodel.site import inside\n"},
                             '[tool.uv.sources]\nworldmodel = { path = "../worldmodel" }\n'),
                     project(r, "libs/worldmodel", "worldmodel", {})))
check("the navigator's core may import the world model and name it as a path source", got == [], got)
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"a.py": "import missions\nimport robotgate\nimport worldmodel\n"}),
                     project(r, "libs/missions", "missions", {}), project(r, "libs/gate", "robotgate", {}), project(r, "libs/worldmodel", "worldmodel", {})))
check("the world model and the gate's protocol (step 6b: the robot client) are the additions: the core still may not import the planning library",
      len(got) == 1 and all("libs/navcore/src/navcore/a.py" in g for g in got), got)
got = run(lambda r: (project(r, "libs/worldmodel", "worldmodel", {"a.py": "import navcore\n"}), project(r, "libs/navcore", "navcore", {})))
check("the world model does not import the core back", len(got) == 1, got)

# the LEGO connector (RFC-0038 section 3.4): it imports the run format and the gate's protocol; no robot, no runner, no host library,
# not the navigator's core; and the gate's own program (nxt-web) never imports the connector in front of it
got = run(lambda r: (project(r, "libs/legoconnect", "outpost_connect", {"a.py": "from runfile import jsonrpc\nimport robotgate\nimport duck_lab.nav.run\nimport nxt_lab\nimport outpost_runner\nimport outpost_host\nimport navcore\n"}),
                     project(r, "libs/runfile", "runfile", {}), project(r, "libs/gate", "robotgate", {}), project(r, "robots/duck", "duck_lab", {"nav/__init__.py": ""}),
                     project(r, "apps/nxt-web", "nxt_lab", {}), project(r, "libs/runner", "outpost_runner", {}), project(r, "libs/simhost", "outpost_host", {}),
                     project(r, "libs/navcore", "navcore", {})))
check("the LEGO connector may import the run format and the gate and nothing else: not a robot, the runner, the host library nor the core",
      len(got) == 5 and all("libs/legoconnect/src/outpost_connect/a.py" in g for g in got), got)
got = run(lambda r: (project(r, "apps/nxt-web", "nxt_lab", {"gate.py": "import outpost_connect\n"}), project(r, "libs/legoconnect", "outpost_connect", {})))
check("the NXT's gate program never imports the connector in front of it", len(got) == 1, got)

# the capability plugins (RFC-0038 step 9, in navcore.plugins since step 7a, D8): the core's unit, so the core's rules hold for them: the run
# format, the world model and the gate's protocol; never a robot, the runner, the host library or the connector, nor nxt-web, nor the
# machine's installation file; a robot's navigator may import them
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"plugins/a.py": "from runfile import jsonrpc\nimport navcore\nimport robotgate\nimport duck_lab.nav.run\nimport outpost_runner\nimport outpost_host\nimport outpost_connect\nimport nxt_lab\n"}),
                     project(r, "libs/runfile", "runfile", {}), project(r, "libs/gate", "robotgate", {}), project(r, "robots/duck", "duck_lab", {"nav/__init__.py": ""}),
                     project(r, "libs/runner", "outpost_runner", {}), project(r, "libs/simhost", "outpost_host", {}),
                     project(r, "libs/legoconnect", "outpost_connect", {}), project(r, "apps/nxt-web", "nxt_lab", {})))
check("the capability plugins may import the core, the run format and the gate's protocol and nothing else: not a robot, the runner, the host library, the connector or nxt-web",
      len(got) == 5 and all("libs/navcore/src/navcore/plugins/a.py" in g for g in got), got)
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"plugins/a.py": "from runfile import installation\n"}), project(r, "libs/runfile", "runfile", {})))
check("the capability plugins never read the machine's installation file", len(got) == 1, got)
# RFC-0038 step 6e (the advisor's M1): the scene file is the runner's; the navigator's core and its plugins may not import it in any form
for unit, nm in (("navcore", "navcore/a.py"), ("navcore.plugins", "navcore/plugins/a.py")):
    for form in ("from runfile import scenefile\n", "import runfile.scenefile\n", "from runfile.scenefile import load\n"):
        got = run(lambda r: (project(r, "libs/navcore", "navcore", {nm.split("/", 1)[1]: form}), project(r, "libs/runfile", "runfile", {})))
        check(f"{unit} may not import runfile.scenefile: {form.strip()!r} fails the check, naming it",
              len(got) == 1 and "runfile.scenefile" in got[0] and "FORBIDDEN_MODULES" in got[0] and f"libs/navcore/src/{nm}" in got[0], got)
    got = run(lambda r: (project(r, "libs/navcore", "navcore", {nm.split("/", 1)[1]: "from runfile import jsonrpc\n"}), project(r, "libs/runfile", "runfile", {})))
    check(f"... and {unit} may still import the rest of runfile", got == [], got)
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"a.py": "from runfile import scenefile\n"}), project(r, "libs/runfile", "runfile", {})))
check("the runner, which holds the scene, still imports it", got == [], got)
# RFC-0040 step S2 (3.5 condition 3): the converter that makes the scene a map is the runner's, never the core's or its plugins'
for unit, nm in (("navcore", "navcore/a.py"), ("navcore.plugins", "navcore/plugins/a.py")):
    for form in ("from runfile import scenemap\n", "import runfile.scenemap\n", "from runfile.scenemap import to_grid\n"):
        got = run(lambda r: (project(r, "libs/navcore", "navcore", {nm.split("/", 1)[1]: form}), project(r, "libs/runfile", "runfile", {})))
        check(f"{unit} may not import runfile.scenemap: {form.strip()!r} fails the check, naming it",
              len(got) == 1 and "runfile.scenemap" in got[0] and "FORBIDDEN_MODULES" in got[0] and f"libs/navcore/src/{nm}" in got[0], got)
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"a.py": "from runfile import gridfile\n"}), project(r, "libs/runfile", "runfile", {})))
check("... and the core still imports the grid file reader, which it reads a map with", got == [], got)
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"a.py": "from runfile import scenemap\n"}), project(r, "libs/runfile", "runfile", {})))
check("the runner, which converts the scene, imports the converter", got == [], got)
got = run(lambda r: (project(r, "libs/navcore", "navcore", {"plugins/a.py": "import runfile\n"}, '[tool.uv.sources]\nrunfile = { path = "../runfile" }\noutpost-connect = { path = "../legoconnect" }\n'),
                     project(r, "libs/runfile", "runfile", {}), project(r, "libs/legoconnect", "outpost_connect", {})))
check("the core's path sources are held to the same table: the connector is refused, the run format is not", len(got) == 1 and "outpost_connect" in got[0], got)
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {"nav/__init__.py": "", "nav/run.py": "from navcore.plugins import rules\n"},
                             '[tool.uv.sources]\nnavcore = { path = "../../libs/navcore" }\n'),
                     project(r, "libs/navcore", "navcore", {"plugins/rules.py": "x = 1\n"})))
check("the duck's navigator may import the capability plugins", got == [], got)

# a host kind's field is read only inside outpost_host (RFC-0028 rule 1): a read fails in source and in tests, building a host passes
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"camera.py": "def f(host):\n    return host.truth_port\n",
                                                             "go.py": "def g(host):\n    return getattr(host, 'truth_port', None)\n",
                                                             "tests/t.py": "def h(host):\n    return host.truth_port is None\n"}),
                     project(r, "libs/simhost", "outpost_host", {"truth.py": "def s(host):\n    return host.truth_port\n",
                                                            "tests/t.py": "def h(host):\n    return host.truth_port\n"})))
check("must fail: reading .truth_port (also getattr) outside outpost_host fails in source and in tests; inside outpost_host it passes",
      len(got) == 3 and any("camera.py:2" in g for g in got) and any("go.py:2" in g for g in got)
      and any("libs/runner/tests/t.py:2" in g for g in got) and not any("outpost_host" in g.split(":")[0] for g in got), got)
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"tests/t.py": "import types\nfake = types.SimpleNamespace(truth_port=1)\n"
                                                                          "H = type('H', (), {'truth_port': 7801})\nfake.truth_port = 2\n"}),
                     project(r, "libs/simhost", "outpost_host", {})))
check("a test fake that builds a host (a keyword, a dict key, an assignment) is not a read", got == [], got)

got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"challenge.py": "def f(host):\n    return host.scene_dir\n",
                                                             "tests/t.py": "def h(host):\n    return getattr(host, 'scene_dir')\n"}),
                     project(r, "libs/simhost", "outpost_host", {"duckworld.py": "def w(host):\n    return host.scene_dir\n"})))
check("must fail: reading .scene_dir (Pollen's scene folder: the duck's world writer is the one place) outside outpost_host fails; inside it passes",
      len(got) == 2 and any("challenge.py:2" in g and "scene_dir" in g for g in got) and any("tests/t.py:2" in g for g in got), got)

got = run(lambda r: (project(r, "libs/runfile", "runfile", {"build.py": "def of(host):\n    return getattr(host, 'microduck_rl', None)\n"}),
                     project(r, "libs/runner", "outpost_runner", {"contact.py": "def c(host):\n    return host.microduck_rl\n",
                                                             "tests/t.py": "def t(host):\n    return host.scenarios / 'x'\n"}),
                     project(r, "libs/simhost", "outpost_host", {"contactsource.py": "def c(host):\n    return host.microduck_rl\n",
                                                            "duckworld.py": "def w(host):\n    return host.scenarios\n"})))
check("must fail: reading .microduck_rl (also getattr) or .scenarios outside outpost_host fails in source and in tests; inside it passes",
      len(got) == 3 and any("build.py:2" in g and "microduck_rl" in g for g in got) and any("contact.py:2" in g for g in got)
      and any("tests/t.py:2" in g and "scenarios" in g for g in got) and not any("outpost_host" in g.split(":")[0] for g in got), got)
got = run(lambda r: (project(r, "libs/runfile", "runfile", {"tests/t.py": "import types\nh = types.SimpleNamespace(microduck_rl=1, scenarios=2)\nh.microduck_rl = 3\n"}),
                     project(r, "libs/simhost", "outpost_host", {})))
check("a test fake that builds a host with them (keywords, an assignment) is not a read", got == [], got)

# the sockets are the duck's (RFC-0028 rule 1): outside outpost_host a read fails, the dispatcher passes; the navigator's own `sockets` (a
# dictionary it is handed) and the duck's probes (rule 5) are not reads of a host
def probe(r, text):
    f = r / "robots/duck/sim/probes/p.py"
    f.parent.mkdir(parents=True)
    f.write_text(text)


got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"navapi.py": "def f(host):\n    return host.sockets['camera']\n",
                                                             "gate.py": "def g(host):\n    return getattr(host, 'sockets')\n",
                                                             "ok.py": "import outpost_host\ndef k(host):\n    return outpost_host.socket(host, 'camera')\n",
                                                             "tests/t.py": "def h(host):\n    return host.sockets.values()\n"}),
                     project(r, "libs/simhost", "outpost_host", {"kinds.py": "def s(host, name):\n    return host.sockets.get(name)\n"})))
check("must fail: reading .sockets (also getattr) outside outpost_host fails in source and in tests; outpost_host.socket and outpost_host itself pass",
      len(got) == 3 and any("navapi.py:2" in g and "sockets" in g for g in got) and any("gate.py:2" in g for g in got)
      and any("libs/runner/tests/t.py:2" in g for g in got), got)
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"tests/t.py": "import types\nh = types.SimpleNamespace(sockets={})\nh.sockets = {}\n"}),
                     project(r, "libs/simhost", "outpost_host", {})))
check("a test fake that builds a host with sockets (a keyword, an assignment) is not a read", got == [], got)
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {"nav/server.py": "class S:\n    def f(self):\n        return self.sockets['map']\n",
                                                             "record.py": "def f(sim):\n    return sim.sockets['robot']\n"}),
                     project(r, "libs/simhost", "outpost_host", {})))
check("the navigator's own `sockets` (duck_lab.nav) is not a host's; the duck's other code reading a host's is",
      len(got) == 1 and "record.py:2" in got[0], got)
got = run(lambda r: (project(r, "robots/duck", "duck_lab", {}), probe(r, "def f(host):\n    return host.sockets['robot'] and host.truth_port\n"),
                     project(r, "libs/simhost", "outpost_host", {})))
check("the duck's probes read the duck's sockets (RFC-0028 rule 5), and only those: any other field of a host is still outpost_host's",
      len(got) == 1 and "probes/p.py:2" in got[0] and "truth_port" in got[0], got)

# a host's whole file as a dict hands every kind field over at once: outside outpost_host, calling .as_json() fails
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"contact.py": "def f(host):\n    return host.as_json()['truth_port']\n",
                                                             "tests/t.py": "def h(host):\n    return host.as_json()\n"}),
                     project(r, "libs/simhost", "outpost_host", {"cli.py": "def s(host):\n    return host.as_json()\n",
                                                            "tests/t.py": "def h(host):\n    return host.as_json()\n"})))
check("must fail: calling .as_json() on a host outside outpost_host fails in source and in tests; inside outpost_host it passes",
      len(got) == 2 and any("contact.py:2" in g and "as_json" in g for g in got) and any("libs/runner/tests/t.py:2" in g for g in got), got)

# the duck's body server connection is the duck kind's reader (RFC-0028 rule 3): outside outpost_host, importing or naming Body fails; the reader function passes
got = run(lambda r: (project(r, "libs/runner", "outpost_runner", {"camera.py": "from outpost_host.truth import Body\n",
                                                             "walk.py": "import outpost_host\ndef f(h):\n    return outpost_host.truth.Body(1)\n",
                                                             "tests/t.py": "from outpost_host import truth\nb = truth.Body(2)\n",
                                                             "ok.py": "import outpost_host\ndef f(h):\n    return outpost_host.truth_reader(h)\n",
                                                             "other.py": "from outpost_host.truth import RTF_LOW, Sampler\nbody_server = None\n"}),
                     project(r, "libs/simhost", "outpost_host", {"kinds.py": "from outpost_host.truth import Body\nB = Body\n",
                                                            "tests/t.py": "import outpost_host\nb = outpost_host.truth.Body\n"})))
check("must fail: importing or naming outpost_host.truth.Body outside outpost_host fails (import, outpost_host.truth.Body, truth.Body, also in tests); outpost_host.truth_reader, other truth names and outpost_host itself pass",
      len(got) == 3 and any("camera.py:1" in g for g in got) and any("walk.py:3" in g for g in got) and any("libs/runner/tests/t.py:2" in g for g in got)
      and not any("outpost_host/" in g.split(":")[0] for g in got), got)

# a file that does not parse is a failure, not silence
got = run(lambda r: project(r, "libs/runfile", "runfile", {"bad.py": "def (:\n"}))
check("a file that does not parse fails", len(got) == 1 and "does not parse" in got[0], got)

# RFC-0038 step 8: the removed duck_lab.nav aliases and duck_lab.nav.cliff are named nowhere that is live (text, not imports: a string, a
# comment, a JSON value, a Makefile line, a live doc); the history folders keep the paths as they were when written
def put(r: Path, rel: str, text: str):
    f = r / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


OLD = "duck_lab.nav.client"
got = run(lambda r: (put(r, "scripts/golden.py", "from duck_lab.nav.frames import Localizer\n"),
                     put(r, "tools/bridge.py", "import duck_lab.nav.explore_run as x\n"),
                     put(r, "apps/observatory/web/shell/eye.js", "// duck_lab.nav.cliff's default\n"),
                     put(r, "robots/duck/profiles.json", '{"about": "see duck_lab.plugins.interfaces"}\n'),
                     put(r, "robots/duck/extra.toml", '# duck_lab.nav.side_drops\n'),
                     put(r, "Makefile", "t:\n\tpython -m duck_lab.nav.sweep\n"),
                     put(r, ".github/workflows/ci.yml", "run: python -m duck_lab.nav.stuck\n"),
                     put(r, "apps/observatory/CONTRACT.md", "the navigator's `duck_lab.nav.anomaly`\n"),
                     put(r, "docs/guides/g.md", "`duck_lab.nav.camera`, `duck_lab.nav.contract`, `duck_lab.nav.decision`\n"),
                     put(r, "docs/architecture.md", "duck_lab.nav.follow, duck_lab.nav.grid, duck_lab.nav.pace, duck_lab.nav.explore\n"),
                     put(r, "robots/duck/README.md", "duck_lab.nav.client\n")))
check("must fail: an old alias path or duck_lab.nav.cliff in a .py, .js, .json, .toml, the Makefile, a workflow or a live doc fails (file:line)",
      len(got) == 11 and all("duck_lab.nav" in g or "duck_lab.plugins" in g for g in got)
      and any("scripts/golden.py:1" in g for g in got) and any("eye.js:1" in g and "cliff" in g for g in got) and any("Makefile:2" in g for g in got)
      and any("ci.yml:1" in g for g in got) and any("CONTRACT.md:1" in g for g in got) and any("profiles.json:1" in g for g in got), got)

got = run(lambda r: (put(r, "robots/duck/a.py", "from duck_lab.nav import frames\n"),
                     put(r, "robots/duck/b.py", "from duck_lab.nav import (\n    body,\n    sweep as sw,\n)\n"),
                     put(r, "robots/duck/c.py", "from duck_lab.plugins import interfaces\n"),
                     put(r, "robots/duck/d.py", "import duck_lab.nav.grid as g\n"),
                     put(r, "tools/bridge.py", "from duck_lab.nav import cliff\n")))
check("must fail: `from duck_lab.nav import <alias>` or `cliff` fails too, in one line or in a parenthesis (the line of the name), and from duck_lab.plugins import interfaces",
      len(got) == 5 and any("bridge.py:1" in g for g in got) and any("a.py:1" in g for g in got) and any("b.py:3" in g for g in got) and any("c.py:1" in g for g in got)
      and any("d.py:1" in g for g in got), got)

kept = ("docs/history/h.md", "docs/adr/a.md", "docs/rfc/r.md", "docs/prd/p.md", "docs/wip/w.md", "docs/wip/sub/w.py",
        "apps/x/.venv/lib/m.py", "site/g/index.html", ".claude/s.md")
got = run(lambda r: [put(r, rel, "duck_lab.nav.client, duck_lab.nav.cliff, duck_lab.plugins.interfaces\n") for rel in kept])
check("an old path stays in docs/history, adr, rfc, prd and wip and in .venv, site and .claude (what was written then)", got == [], got)

got = run(lambda r: (put(r, "robots/duck/ok.py", "from duck_lab.nav import server, body, kit, run, runlog\nimport duck_lab.nav.server\n"
                                                  "import duck_lab.nav.explorer_x, duck_lab.nav.client_x\nfrom navcore import client, explorer\n"),
                     put(r, "docs/guides/ok.md", "`navcore.client`, `duck_lab.nav.server`, `duck_lab.nav.kit`, `duck_lab.plugins.mapd`\n")))
check("the real duck modules, the navcore names and the look-alikes (duck_lab.nav.client_x) pass", got == [], got)

# the checker names the paths itself, and its self-test holds them as samples: neither is scanned
got = run(lambda r: [put(r, rel, "OLD = 'duck_lab.nav.client'\n") for rel in ("scripts/check_boundaries.py", "scripts/test_check_boundaries.py")])
check("scripts/check_boundaries.py and its self-test name the old paths and are not flagged", got == [], got)

# ADR-0039: the NXT's kinematic simulator is gone, and so are its host kind, `--engine`, the World class and the robots.nxt-mujoco folder;
# a live file naming them fails, a line that says "boundaries: allow-removed" (a refusal that names the old kind, an old run's value) passes
GONE_LINES = ('kind = "nxt-kinematic-sim"', "uv run nxt-web --sim --engine kinematic --world s.json", "nxt-web --sim --engine mujoco",
              "from nxt_lab.world import World, WorldParams", "from nxt_lab.world import (\n    Box,\n    World,\n)", "robots.nxt-mujoco/nxt-mj-1.json",
              "w = nxt_lab.world.World(boxes)")
got = run(lambda r: [put(r, f"apps/x/f{i}.py" if i < 2 or i in (3, 4, 6) else f"docs/guides/g{i}.md", t + "\n") for i, t in enumerate(GONE_LINES)])
check("must fail: nxt-kinematic-sim, --engine kinematic or mujoco, a World import from nxt_lab.world (one line or a parenthesis), robots.nxt-mujoco and "
      "nxt_lab.world.World fail in a live .py or .md (file:line), each naming ADR-0039",
      len(got) == len(GONE_LINES) and all("ADR-0039" in g for g in got) and any("f0.py:1" in g and "nxt-kinematic-sim" in g for g in got)
      and any("f4.py:3" in g for g in got) and any("g5.md:1" in g for g in got), got)
got = run(lambda r: (put(r, "apps/x/ok.py", 'raise HostError("nxt-kinematic-sim was removed")  # boundaries: allow-removed\n'
                                            'from nxt_lab.world import WorldParams, Box, load_scene, check_start\nx = "nxt-mujoco-sim"\nrobots = "robots.nxt-registered/nxt-1.json"\n'
                                            "kinematic = 'an old run says kinematic'\n"),
                     put(r, "docs/wip/w.md", "nxt-kinematic-sim, --engine kinematic\n"), put(r, "docs/adr/a.md", "nxt-kinematic-sim\n")))
check("the marked line, the shared names, an old run's value and the history folders (wip, adr) pass", got == [], got)
got = run(lambda r: put(r, "scripts/check_boundaries.py", "GONE = 'nxt-kinematic-sim'\n"))
check("the checker's own words are not read", got == [], got)

print("test_check_boundaries", "FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
