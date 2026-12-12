"""The EV3's facts say what runs (acceptance gap N2, for the EV3): under ev3_sim.py (the gate on a simulated brick) the Interface says `simulated true` and the engine, as the
NXT's does, and not "ev3dev, on the brick, fake false"; the brick's own facts and the plain --fake are as they were. No gate runs here: the adapter reads
a stand-in for the gate's state and health.
Run: make test-control"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from common import check, finish

from mission_control.lego import LegoAdapter
from mission_control.robots import RobotConfig
from runfile import installation

ROOT = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="mc-ev3-facts-sim-"))
atexit.register(shutil.rmtree, tmp, True)
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"ev3-base": {"registration": str(ROOT / "robots" / "ev3-base" / "registration.json"), "variant": "sim"}}}))
os.environ[installation.ENV] = str(inst)
cfg = RobotConfig(json.loads((ROOT / "apps" / "mission-control" / "robots.ev3-mujoco" / "ev3-mj-1.json").read_text()))
adapter = LegoAdapter(cfg)

BASE = {"connected": True, "battery_mv": 7400, "left": 0, "right": 0, "link": "local", "name": "ev3-gate"}
BRICK = {"state": {**BASE, "fake": False, "simulated": False}, "health": {"link": "local", "link_detail": "ev3dev, on the brick"}}
FAKE = {"state": {**BASE, "fake": True, "simulated": False}, "health": {"link": "local", "link_detail": "ev3dev, on the brick"}}
MUJOCO = {"state": {**BASE, "fake": False, "simulated": True, "simulator": {"engine": "mujoco"}}, "health": {"link": "local", "link_detail": "mujoco simulator"}}


def interface_of(gate):
    adapter._status = lambda: gate["state"]
    adapter._read = lambda method: gate["health"]
    return adapter.facts()["interface"]


sim = interface_of(MUJOCO)
check("MuJoCo: the interface says it is simulated and by which engine, and not the fake", sim.get("simulated") is True and sim.get("engine") == "mujoco"
      and "fake" not in sim, sim)
check("MuJoCo: its link detail does not say it is on the brick", "brick" not in str(sim.get("link_detail")), sim)
brick = interface_of(BRICK)
check("the brick's own facts are as they were: link local, on the brick, fake false, no engine", brick == {"link": "local", "link_detail": "ev3dev, on the brick", "fake": False,
                                                                                                         "via": "ev3-gate"}, brick)
fake = interface_of(FAKE)
check("a plain --fake still says fake true and no engine", fake.get("fake") is True and "engine" not in fake and "simulated" not in fake, fake)

finish("test_ev3_facts_sim")
