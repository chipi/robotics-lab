"""The map service is optional (RFC-0038 step 6d, part iii): a navigator whose localisation names none has no `mapd`, and what used to ask it
(the explorer's last grid, a goal's coverage) says so in its result instead of failing. Run in navcore's own environment (make test-libs);
the navigator's binding is held by robots/duck/tests/test_navigator_construction.py (the duck's, bound) and libs/navcore/tests/test_core_nxt.py
(the NXT's, not bound). No robot, no simulator."""

import sys
import tempfile
import types
from pathlib import Path

from navcore.explorer import Explorer
from navcore.navigator import NO_MAP, Navigator
from navcore.server import GoalRun

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Mapd:
    def __init__(self):
        self.asked = []

    def call(self, method, params=None):
        self.asked.append((method, params))
        return {"res_m": 0.05, "cells": "..?#"}


out = Path(tempfile.mkdtemp(prefix="map-optional-"))
ex = Explorer.__new__(Explorer)
ex.out = out

ex.nav = types.SimpleNamespace(mapd=None)
said = ex.write_grid()
check("an explorer with no map service writes no map_grid.json and its result says so", said == {"map_grid": NO_MAP} and not (out / "map_grid.json").exists(), said)

mapd = Mapd()
ex.nav = types.SimpleNamespace(mapd=mapd)
said = ex.write_grid()
check("... with one it writes mapd's grid at 0.05 m and adds nothing to the result",
      said == {} and mapd.asked == [("map.grid", {"res_m": 0.05})] and '"cells": "..?#"' in (out / "map_grid.json").read_text(), (said, mapd.asked))

run = types.SimpleNamespace(nav=types.SimpleNamespace(mapd=None, semantic=types.SimpleNamespace(objects=[1, 2])))
done = GoalRun._coverage(run, None, "budget")
check("a goal on a navigator with no map service says no map, not a cell count of zero",
      done == {"cells_explored": None, "objects_found": 2, "ended_by": "budget", "map": NO_MAP}, done)

mapd = Mapd()
run = types.SimpleNamespace(nav=types.SimpleNamespace(mapd=mapd, semantic=None))
done = GoalRun._coverage(run, None, "budget")
check("... with one it counts the known cells, as before", done == {"cells_explored": 3, "objects_found": 0, "ended_by": "budget"}
      and mapd.asked == [("map.grid", {"res_m": 0.05})], (done, mapd.asked))

check("a navigator built without a map has none until its localisation names one (the class default)", Navigator.mapd is None)

print("test_map_optional", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
