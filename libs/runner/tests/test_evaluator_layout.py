"""The layout a run is simulated in, recorded by the runner (outpost_runner.remote.evaluator_layout; acceptance N11, the duck's half): a robot with a simulator
of its own (the duck) records its layout file (`evaluator_layout`) and the data folder gets its copy, whose free bodies the scene's boxes lack; a robot with
none (the NXT) and a scene the runner built (`kind: challenge`) record none.
Run: cd libs/runner && uv run python tests/test_evaluator_layout.py"""

import json
import tempfile
import types
from pathlib import Path

from outpost_runner import remote, robots
from runfile import scenefile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
data = Path(tempfile.mkdtemp(prefix="evaluator-layout-"))
apartment = scenefile.REPOSITORY / "apartment" / "scene.json"
challenge = data / "scenes" / "ch" / "scene.json"
challenge.parent.mkdir(parents=True)
challenge.write_text(json.dumps({"id": "ch", "kind": "challenge", "boxes": []}))
real_get = robots.get
try:
    robots.get = lambda name=None: types.SimpleNamespace(NAME="duck", SIM=REPO / "robots" / "duck" / "sim")
    rec = remote.evaluator_layout(apartment, data)
    copy, layout = scenefile.recorded_layout(rec, data)
    names = {g["name"] for g in (layout or {}).get("geoms", ())}
    check("the duck in the apartment records its simulator's layout, and the data folder has its copy",
          rec and rec["path"] == str(REPO / "robots" / "duck" / "sim" / "apartment_layout.json") and copy is not None, rec)
    check("... which holds what the scene's boxes do not: a free ball and a landmark", {"ball_0_geom", "lm_living"} <= names
          and not {"ball_0_geom", "lm_living"} & {b["name"] for b in scenefile.load("apartment").raw["boxes"]}, sorted(n for n in names if n.startswith(("ball", "lm_"))))
    check("a run with no scene file known records the layout too (the scene is the repository's)", remote.evaluator_layout(None, data) == rec)
    check("a scene the runner built (a challenge) records none: its boxes are what ran", remote.evaluator_layout(challenge, data) is None)
    robots.get = lambda name=None: types.SimpleNamespace(NAME="nxt-shooterbot", SIM=None)
    check("a robot with no simulator files (the NXT) records none", remote.evaluator_layout(apartment, data) is None)
finally:
    robots.get = real_get

print()
print("EVALUATOR LAYOUT", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
