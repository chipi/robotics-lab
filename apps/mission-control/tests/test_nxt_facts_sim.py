"""The NXT's facts and parts say what runs (acceptance gap N2): in nxt-web --sim the brick is simulated by an engine (MuJoCo; ADR-0039), and the
Facts card says which, from what the connector reports (`simulator.engine` in its status), not that the brick is the fake; a plain --fake still says
fake. The sim variant's Parts text names MuJoCo and not the removed kinematic world. No nxt-web runs here: the adapter reads a
stand-in for its status.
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
FOLDER = ROOT / "robots" / "nxt-shooterbot"
tmp = Path(tempfile.mkdtemp(prefix="mc-nxt-facts-sim-"))
atexit.register(shutil.rmtree, tmp, True)
POINTER = json.loads((ROOT / "apps" / "mission-control" / "robots.nxt-registered" / "nxt-1.json").read_text())
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"nxt-shooterbot": {"registration": str(FOLDER / "registration.json"), "variant": "sim",
                                                                          "placement": "workstation", "connections": {"nxt-gate": "127.0.0.1:18767"}}}}))
os.environ[installation.ENV] = str(inst)
cfg = RobotConfig(POINTER)
adapter = LegoAdapter(cfg)

BASE = {"connected": True, "battery_mv": 7800, "left": 0, "right": 0, "link": "sim", "program": None}
STATUS = {
    "mujoco": {**BASE, "fake": True, "name": "sim", "simulator": {"engine": "mujoco"}, "link_detail": "mujoco simulator, world apartment"},
    "kinematic": {**BASE, "fake": True, "name": "sim", "simulator": {"engine": "kinematic"}, "link_detail": "kinematic simulator, world apartment"},
    "fake": {**BASE, "fake": True, "name": "fake", "link": "fake", "link_detail": "simulated"},
}


def facts_of(status):
    adapter._read = lambda method: {"firmware": "simulated"} if method == "robot.diagnostics" else status
    return adapter.facts()


mj = facts_of(STATUS["mujoco"])
check("MuJoCo: the interface says it is simulated and by which engine", mj["interface"].get("simulated") is True and mj["interface"].get("engine") == "mujoco", mj["interface"])
check("MuJoCo: the brick is not said to be the fake, by name or by flag", mj["identity"]["name"] != "fake" and "fake" not in mj["interface"], (mj["identity"], mj["interface"]))
kin = facts_of(STATUS["kinematic"])
check("an engine name a connector reports is shown as it is: the removed engine's own, which an older nxt-web may still report", kin["interface"].get("simulated") is True and kin["interface"].get("engine") == "kinematic" and "fake" not in kin["interface"], kin["interface"])
fake = facts_of(STATUS["fake"])
check("a plain --fake still says fake: name fake, fake true, no engine", fake["identity"]["name"] == "fake" and fake["interface"].get("fake") is True
      and "engine" not in fake["interface"] and "simulated" not in fake["interface"], (fake["identity"], fake["interface"]))

parts = " ".join(s.get("what", "") for s in cfg.profile.data.get("subsystems", []))
check("the sim variant's Parts say MuJoCo and no kinematic world", "kinematic world" not in parts and "MuJoCo" in parts, parts)

finish("test_nxt_facts_sim")
