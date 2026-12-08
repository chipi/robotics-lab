"""Mutation check of the brick program's safety rules: each mutant is a COPY of ev3_gate.py with one rule removed or bent, put first on
PYTHONPATH so the tests load it instead of the real file (the real file is never edited). A mutant is killed when the named test fails,
and the check that failed is named. A survivor is a rule no test holds. Prints KILLED/SURVIVED per mutant; exits 1 on any survivor.
Run: python apps/ev3-gate/tests/run_mutants.py (needs apps/nxt-web's venv for test_constants: make nxt-sync); make test-ev3-mutants runs it (about 40 s, so it is not in make ci)."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parent / "ev3_gate.py").read_text()

# (name, the text in the program, what replaces it, the test that must fail, a fragment of the check that must be the one that fails)
MUTANTS = [
    ("deadman removed", "if (self.duty[0] or self.duty[1]) and now - self.last_move > DEADMAN_S:", "if False:",
     "test_gate.py", "the deadman stops the motors"),
    ("deadman 0.6 s -> 1.5 s", "DEADMAN_S = 0.6", "DEADMAN_S = 1.5", "test_gate.py", "the deadman stops the motors"),
    ("range stop removed from the move", "if left + right > 0 and self._too_close():", "if False:", "test_gate.py", "forward under 15 cm is stopped"),
    ("range stop removed from the watchdog", "elif self._forward() and self._too_close():", "elif False:", "test_gate.py", "an obstacle that appears while driving"),
    ("range stop blocks reversing too", "if left + right > 0 and self._too_close():", "if left + right != 0 and self._too_close():", "test_gate.py", "reversing under 15 cm is allowed"),
    ("range line 15 cm -> 5 cm", "MIN_RANGE_CM = 15.0", "MIN_RANGE_CM = 5.0", "test_gate.py", "14.9 cm is under the line"),
    ("an unreadable range sensor reads as clear", 'return bool(getattr(self.hw, "has_range", False))', "return False", "test_gate.py",
     "a range sensor that cannot be read refuses forward motion"),
    ("a dropped connection does not stop the motors", 'self._end("disconnected")', "pass", "test_gate.py", "a dropped connection that held the lease"),
    ("no lease check on the move", '"""Before every command that moves the robot: renews the holder\'s lease or refuses."""',
     '"""x"""\n        return', "test_gate.py", "a move with no lease is refused"),
    ("any session may move", "if session is not None and session == self.session:\n            self.renewed", "if True:\n            self.renewed",
     "test_gate.py", "a second connection's move is refused"),
    ("STOP needs the lease", "errors = []\n        with self.mutex:\n            self._expire()", "errors = []\n        with self.mutex:\n            self.check(conn.session)",
     "test_gate.py", "STOP from a connection with no lease"),
    ("protocol number drifts", "PROTOCOL = 1 ", "PROTOCOL = 2 ", "test_constants.py", "PROTOCOL is robotgate's"),
    ("an error code drifts", "METHOD_NOT_FOUND = -32601", "METHOD_NOT_FOUND = -32001", "test_constants.py", "METHOD_NOT_FOUND is runfile.jsonrpc's"),
    ("an f-string creeps in", 'NAME = "ev3-gate"', 'NAME = "ev3-gate"\n_x = 1\n_y = f"{_x}"', "test_py35_syntax.py", "has nothing newer than Python 3.5"),
    ("a walrus creeps in", 'NAME = "ev3-gate"', 'NAME = "ev3-gate"\nif (_n := 1):\n    pass', "test_py35_syntax.py", "has nothing newer than Python 3.5"),
]


def run(test: str, pythonpath: str) -> tuple:
    # no .pyc: a mutant of the same size written in the same second would otherwise load the last one's
    proc = subprocess.run([sys.executable, str(HERE / test)], env=dict(os.environ, PYTHONPATH=pythonpath, PYTHONDONTWRITEBYTECODE="1"), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
    return proc.returncode, [line[5:].split("  [")[0] for line in proc.stdout.splitlines() if line.startswith("FAIL ") and "failed:" not in line]


survivors = []
with tempfile.TemporaryDirectory(prefix="ev3-mutants-") as tmp:
    (Path(tmp) / "ev3_gate.py").write_text(SOURCE)
    loaded = subprocess.run([sys.executable, "-c", "import ev3test; print(ev3test.PROGRAM)"], env=dict(os.environ, PYTHONPATH=tmp), cwd=str(HERE),
                            stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
    assert loaded == str(Path(tmp) / "ev3_gate.py"), "the tests would not load the copy: " + loaded
    code, failed = run("test_gate.py", tmp)
    print(("PASS" if code == 0 else "FAIL") + " the unmutated copy passes test_gate.py (the harness loads the copy)", failed if failed else "")
    if code:
        sys.exit(1)
    for name, old, new, test, expect in MUTANTS:
        if SOURCE.count(old) != 1:
            print(f"BROKEN {name}: the text it mutates is in the program {SOURCE.count(old)} times, not once")
            sys.exit(1)
        (Path(tmp) / "ev3_gate.py").write_text(SOURCE.replace(old, new))
        code, failed = run(test, tmp)
        hit = [f for f in failed if expect in f]
        if code != 0 and hit:
            print(f"KILLED   {name}: {test} fails '{hit[0]}'" + (f" (and {len(failed) - 1} more)" if len(failed) > 1 else ""))
        else:
            survivors.append(name)
            print(f"SURVIVED {name}: {test} exit {code}, failed {failed}")
print("run_mutants " + ("FAIL: " + ", ".join(survivors) if survivors else f"PASS: {len(MUTANTS)} mutants, all killed"))
sys.exit(1 if survivors else 0)
