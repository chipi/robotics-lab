"""The environment variables: OBSERVATORY_<NAME> is read, an empty value counts as not set, and the MINIVIEW_<NAME> of
before the rename is no longer read (ADR-0041 decision 12). The helper, the data folder, the index (a command writes its
index where the variable says) and the robots folder.
Run: cd apps/observatory && uv run python tests/test_env.py"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from helpers import FIXTURE, Checks

from runfile import env
from runfile.catalog import default_data

check = Checks("test_env")


def only(**names):
    """The process environment with every OBSERVATORY_* and MINIVIEW_* variable removed, then `names` set."""
    for k in [k for k in os.environ if k.startswith(("OBSERVATORY_", "MINIVIEW_"))]:
        del os.environ[k]
    os.environ.update(names)


only(OBSERVATORY_DATA="/new")
check("the name is read", env.get("DATA") == "/new")
only(MINIVIEW_DATA="/old")
check("the old name is not read", env.get("DATA") is None)
only(OBSERVATORY_DATA="")
check("an empty value counts as not set", env.get("DATA") is None)
only()
check("not set: the default (None, or the one given)", env.get("DATA") is None and env.get("CACHE_MB", 1024) == 1024)

only(OBSERVATORY_DATA="/new")
check("the data folder (catalog.default_data) from the name", default_data() == Path("/new"))

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("OBSERVATORY_", "MINIVIEW_"))}
    data = tmp / "data"
    (data / "runs").mkdir(parents=True)
    (data / "scenes").mkdir()
    index = tmp / "index.sqlite"
    out = subprocess.run([sys.executable, "-m", "observatory.cli", "--data", str(data), "import", str(FIXTURE), "--scene", "apartment"],
                         capture_output=True, text=True, env=dict(clean, OBSERVATORY_INDEX=str(index)))
    check("a command's index is where OBSERVATORY_INDEX says", out.returncode == 0 and index.exists(), out.stderr[-200:])

    robots = tmp / "robots"
    robots.mkdir()
    out = subprocess.run([sys.executable, "-c", "from observatory import robots; print(robots.ROOT)"], capture_output=True, text=True,
                         env=dict(clean, OBSERVATORY_ROBOTS=str(robots)))
    check("the robots folder from OBSERVATORY_ROBOTS", out.returncode == 0 and out.stdout.strip() == str(robots), out.stderr[-200:])
    out = subprocess.run([sys.executable, "-c", "from observatory import robots; print(robots.ROOT)"], capture_output=True, text=True,
                         env=dict(clean, MINIVIEW_ROBOTS=str(robots)))
    check("MINIVIEW_ROBOTS is not read", out.returncode == 0 and out.stdout.strip() != str(robots), out.stdout[-200:])

check.done()
