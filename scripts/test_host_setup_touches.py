"""Self-test of scripts/host-setup's body-server step (ADR-0033): a body_server.py carrying an older version of our touches patch is
reverted to Pollen's file before this version is applied, only when the patch is all that changed it (`ours_only`). Run on a scratch
git repository holding Pollen's pinned body_server.py, never the host's checkout. Needs a Pollen checkout for that file (skips
without one) and this repository's history (the patch's first version). Run by `make test-touches`.

    python3 scripts/test_host_setup_touches.py"""

import importlib.machinery
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RL = Path("/work/pollen/microduck_rl")
loader = importlib.machinery.SourceFileLoader("host_setup", str(ROOT / "scripts" / "host-setup"))
spec = importlib.util.spec_from_loader("host_setup", loader)
hs = importlib.util.module_from_spec(spec)
loader.exec_module(hs)
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def git(*args, cwd=None) -> str:
    return subprocess.run(["git", *map(str, args)], cwd=cwd, capture_output=True, text=True, check=True).stdout


if not (RL / hs.SERVER).exists():
    print("HOST-SETUP TOUCHES SKIP: no Pollen checkout at", RL)
    sys.exit(0)

rel = hs.TOUCH_PATCH.relative_to(ROOT)
first = git("-C", ROOT, "log", "--format=%H", "--reverse", "--", rel).split()
if not first:
    print("HOST-SETUP TOUCHES SKIP: no history of", rel, "(a shallow clone)")
    sys.exit(0)
v1 = git("-C", ROOT, "show", f"{first[0]}:{rel}")

tmp = Path(tempfile.mkdtemp(prefix="host-setup-"))
f = tmp / hs.SERVER
f.parent.mkdir(parents=True)
f.write_text(git("-C", RL, "show", f"HEAD:{hs.SERVER}"))
git("init", "-q", cwd=tmp)
git("add", ".", cwd=tmp)
git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "the pin", cwd=tmp)

check("Pollen's own file is not ours to revert", hs.ours_only("git", tmp) is False)
(tmp / "v1.patch").write_text(v1)
git("apply", "v1.patch", cwd=tmp)
(tmp / "v1.patch").unlink()
text = f.read_text()
check("the first version carries the marker of any version, not this one's", hs.TOUCH_ANY in text and hs.TOUCH_PATCHED not in text)
check("must fail: the file with only the first version of our patch is ours to revert", hs.ours_only("git", tmp) is True)
f.write_text(text + "\n# someone's own change\n")
check("must fail: with another change as well, it is not", hs.ours_only("git", tmp) is False)
git("add", hs.SERVER, cwd=tmp)
f.write_text(text)
check("must fail: with another change staged in the index, it is not (the revert resets the index too)", hs.ours_only("git", tmp) is False)
git("reset", "-q", "--", hs.SERVER, cwd=tmp)
check("... and unstaged again, it is", hs.ours_only("git", tmp) is True)
git("checkout", "HEAD", "--", hs.SERVER, cwd=tmp)
applied = subprocess.run(["git", "apply", str(hs.TOUCH_PATCH)], cwd=tmp, capture_output=True, text=True)
check("reverted, this version applies, and its marker is there", applied.returncode == 0 and hs.TOUCH_PATCHED in f.read_text(), applied.stderr)
shutil.rmtree(tmp, ignore_errors=True)

print("HOST-SETUP TOUCHES", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
