"""What the LEGO plugin tests share: the two robots' profiles (the repository's own files) and the check/summary pair."""

import json
import sys
from pathlib import Path

from runfile.profile import load_profile

REPO = Path(__file__).resolve().parents[3]
ROBOTS = {"nxt": REPO / "robots" / "nxt-shooterbot" / "profile.json", "ev3": REPO / "robots" / "ev3-base" / "profile.json"}
failures = []


def profile(robot: str, variant: str = "sim"):
    return load_profile(ROBOTS[robot], variant)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail else ""))
    if not cond:
        failures.append(name)


def finish(label: str) -> None:
    print(label, "FAIL " + ", ".join(failures) if failures else "PASS")
    sys.exit(1 if failures else 0)


class StubRobot:
    """A robot RPC that records what it is sent."""

    def __init__(self):
        self.calls = []

    def call(self, method, params=None):
        self.calls.append((method, params))
        return {}


def ticks_rows(path) -> list:
    """The rows of a ticks.jsonl that may still be written to: the whole lines, as the importer's follow reads them. A last line with no newline is
    a row the writer has not finished (its append is not one atomic write to a reader), not a row that is wrong."""
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in text[:text.rfind("\n") + 1].splitlines()]
