"""The duck's NOTICE names the Pollen commit the lab pins (the operator, 2026-12-18; the NOTICE was written at 88cbd453). Run by `make lint`.

    python3 scripts/check_notice_pins.py [ROOT]

`robots/duck/NOTICE.md` says which Pollen commit the model comes from, and `robots/duck/sim/pollen-pins.json` is the commit every host runs
(RFC-0021 section 4). When a pin moves and the notice does not, the notice credits a commit nobody runs. A failure is:
  - a full commit (40 hex) in the NOTICE that is none of the pins' commits;
  - a Pollen repository the NOTICE names (`pollen-robotics/<repo>`, a pin's url) whose pinned commit it does not give in full.
An abbreviated commit (a licence's own commit, `7cc19616`) is not compared: it is some commit of Pollen's, not a claim about the pin."""

import json
import re
import sys
from pathlib import Path

FULL = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{40}(?![0-9a-fA-F])")
NOTICE, PINS = Path("robots/duck/NOTICE.md"), Path("robots/duck/sim/pollen-pins.json")


def pinned(pins_text: str) -> dict:
    """{repo name: commit} of the pins file (each entry with a url and a commit; its `why` is a text)."""
    out = {}
    for key, entry in json.loads(pins_text).items():
        if isinstance(entry, dict) and "commit" in entry:
            repo = str(entry.get("url", key)).rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
            out[repo] = entry["commit"]
    return out


def check(notice_text: str, pins_text: str) -> list:
    """What is wrong between the notice and the pins, one line each (none: they agree)."""
    try:
        pins = pinned(pins_text)
    except (json.JSONDecodeError, AttributeError) as e:
        return [f"{PINS}: not readable as the pins ({e})"]
    if not pins:
        return [f"{PINS}: names no pinned commit"]
    out = [f"{NOTICE}: names the commit {sha}, which is none of the pins ({', '.join(f'{r} {c}' for r, c in sorted(pins.items()))})"
           for sha in dict.fromkeys(FULL.findall(notice_text)) if sha not in pins.values()]
    for repo, commit in sorted(pins.items()):
        if re.search(rf"pollen-robotics/{re.escape(repo)}(?![\w-])", notice_text) and commit not in notice_text:
            out.append(f"{NOTICE}: names pollen-robotics/{repo} but not its pinned commit {commit}")
    return out


def main(argv: list) -> int:
    root = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parents[1])
    for f in (NOTICE, PINS):
        if not (root / f).is_file():
            print(f"{f}: missing")
            return 1
    bad = check((root / NOTICE).read_text(), (root / PINS).read_text())
    for b in bad:
        print(b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
