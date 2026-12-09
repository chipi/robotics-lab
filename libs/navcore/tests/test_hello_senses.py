"""`hello`'s `senses` (navigator contract 1.11, RFC-0038 step 10): what a robot's plugin set senses, from the range plugin, which owns the fact.
The NXT's and the EV3's ultrasonic reports no drop (NO_DROPS) and says `drops: false`; a sensor with drop rules of its own says `drops: true`;
a sensor whose rules merely equal NO_DROPS is still blind; the server's hello and the payload's carry it, and a server that gives no range plugin
is not given a made-up answer. No robot's package, no simulator, no connector.
Run: make test-lego, or `uv run python tests/test_hello_senses.py` in libs/navcore."""

import dataclasses
import types
from pathlib import Path

from navcore import contract, plugins
from navcore.interfaces import NO_DROPS, DropRules
from navcore.server import NavServer
from runfile.navcontract import CONTRACT

from support import check, finish, profile

check("the contract is 1.11", CONTRACT == "1.11", CONTRACT)

# --- the range plugin owns it ------------------------------------------------------------------------------------------------
for robot in ("nxt", "ev3"):
    for variant in ("sim", "real"):
        rs = plugins.load(profile(robot, variant))["range_sensing"]
        check(f"{robot} {variant}: the ultrasonic's set senses no drops", contract.senses(rs) == {"drops": False}, contract.senses(rs))

SEES = DropRules(frames=3, cliff_stop_m=0.12, lethal_m=0.3, inflate_m=0.4, edge_lethal_m=0.2, edge_inflate_m=0.3, confirm_m=1.0, hold_off_m=0.4,
                 hold_detour=2.0, glanced_m=0.2, absorb_m=0.3, beyond_m=(0.1,), corridor_m=0.2, suspect_frames=3, suspect_ratio=2.0, suspect_clear_m=0.1)
check("a sensor with drop rules of its own senses drops", contract.senses(types.SimpleNamespace(drops=SEES)) == {"drops": True})
check("a sensor whose rules are NO_DROPS under another name is as blind as NO_DROPS itself",
      contract.senses(types.SimpleNamespace(drops=dataclasses.replace(NO_DROPS))) == {"drops": False})
check("one rule that is not NO_DROPS's is enough: a sensor with only a cliff stop senses drops",
      contract.senses(types.SimpleNamespace(drops=dataclasses.replace(NO_DROPS, cliff_stop_m=0.1))) == {"drops": True})

# --- the server's hello ------------------------------------------------------------------------------------------------------
links = {"robot": Path("/x/r"), "depth": Path("/x/d")}


class Blind(NavServer):
    def range_sensing(self):
        return plugins.load(profile("nxt"))["range_sensing"]


class Sees(NavServer):
    def range_sensing(self):
        return types.SimpleNamespace(drops=SEES)


hb = Blind(links, Path("/x/data"), Path("/x/out")).call("hello", {})
hs = Sees(links, Path("/x/data"), Path("/x/out")).call("hello", {})
check("the server's hello carries senses beside the 1.10 fields", {"name", "version", "contract", "kinds", "camera", "senses"} <= set(hb) and hb["contract"] == "1.11", hb)
check("a server on the NXT's plugin set says drops false; one on a sensor with drop rules says true", hb["senses"] == {"drops": False} and hs["senses"] == {"drops": True}, (hb["senses"], hs["senses"]))
try:
    NavServer(links, Path("/x/data"), Path("/x/out")).call("hello", {})
    said = "answered"
except NotImplementedError as exc:
    said = str(exc)
check("a server that gives no range plugin is not given a made-up `senses`: its hello says so", "range plugin" in said, said)

# --- the payload's -----------------------------------------------------------------------------------------------------------
from navcore.payload import Payload  # noqa: E402

fake = types.SimpleNamespace(name="p", version="0", kinds=("point",), camera=None, nav=types.SimpleNamespace(scale=1.0, range=types.SimpleNamespace(drops=SEES)))
h = Payload._hello(fake, {})
check("the payload's hello carries senses too, from its navigator's range plugin", h["senses"] == {"drops": True} and h["contract"] == "1.11" and h["scale"] == 1.0, h)

finish("HELLO SENSES")
