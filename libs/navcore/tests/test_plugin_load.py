"""The core's plugin loader (RFC-0038 step 7): a profile's `plugins` block names what a robot runs, and `navcore.plugins.load` resolves each name
through the robot's own registry and then the core's, building it from the profile. The NXT's and the EV3's profiles name the capabilities
(`diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none`, `rules@1`), not a robot's; a name nothing has is refused, naming it, and an old
LEGO name is one of those. No robot's package, no simulator. Run: make test-lego, or `uv run python tests/test_plugin_load.py` in libs/navcore."""

import sys

from navcore import plugins
from navcore.interfaces import RULES, LocalController, Locomotion
from runfile.profile import Profile

from support import check, finish, profile

NAMES = {"locomotion": "diffdrive@1", "range_sensing": "range1d@1", "localisation": "dead_reckoning@1", "looking": "looking@none", "local_controller": RULES}
CLASSES = {"diffdrive@1": plugins.DiffDrive, "range1d@1": plugins.Range1d, "dead_reckoning@1": plugins.DeadReckoning, "looking@none": plugins.NoLooking,
           "rules@1": plugins.Rules}


def with_plugins(prof, **named):
    return Profile({**prof.data, "plugins": {**prof.data["plugins"], **named}}, prof.variant)


def refused(prof, own=None):
    try:
        plugins.load(prof, own)
    except (LookupError, TypeError) as exc:
        return type(exc).__name__, str(exc)
    return None, ""


class Own(plugins.DiffDrive):
    """A locomotion plugin that exists for one robot alone (what a robot's package registers)."""
    name, version, ident = "own-walk", 1, "own-walk@1"


for robot in ("nxt", "ev3"):
    for variant in ("sim", "real"):
        tag = f"{robot}/{variant}"
        prof = profile(robot, variant)
        check(f"{tag}: the profile's block names the capabilities, by the plugins' own idents", prof.plugins.data == NAMES, prof.plugins.data)
        loaded = plugins.load(prof)
        check(f"{tag}: the loader builds each, from the profile, by name", {i: p.ident for i, p in loaded.items()} == NAMES
              and {i: type(p) for i, p in loaded.items()} == {i: CLASSES[n] for i, n in NAMES.items()}, {i: type(p).__name__ for i, p in loaded.items()})
        check(f"{tag}: two loads are two sets, no state shared", plugins.load(prof)["locomotion"] is not loaded["locomotion"])
        check(f"{tag}: the local controller of the core is the profile's rules@1, and it answers its Protocol",
              isinstance(plugins.local_controller(prof, None, 0.1), plugins.Rules) and isinstance(loaded["local_controller"], LocalController))

prof = profile("nxt")
for old in ("nxt-tracks@1", "nxt-ultrasonic@1", "ev3-wheels@1", "ev3-ultrasonic@1"):
    kind, why = refused(with_plugins(prof, locomotion=old))
    check(f"a profile that still names {old} is refused, naming it (no old LEGO name is resolved)", kind == "LookupError" and old in why and "plugins.locomotion" in why, why)
kind, why = refused(with_plugins(prof, locomotion="diffdrive@2"))
check("a version the core does not have is refused, naming it", kind == "LookupError" and "diffdrive@2" in why, why)
kind, why = refused(with_plugins(prof, locomotion="looking@none"))
check("a plugin of another interface is refused as such", kind == "TypeError" and "Locomotion" in why, why)
kind, why = refused(with_plugins(prof, range_sensing="duck-walk@1"))
check("the duck's names are not the core's: a profile naming the duck's gait is refused without the duck's registry", kind == "LookupError" and "duck-walk@1" in why, why)

# the robot's own registry: looked in first, then the core's; the core's names are still there for a robot that has its own
own = {"own-walk@1": Own}
with_own = with_plugins(prof, locomotion="own-walk@1")
check("a plugin that exists for one robot alone resolves through the registry the robot gives", type(plugins.load(with_own, own)["locomotion"]) is Own)
check("... the rest of its set still resolves through the core's", {i: p.ident for i, p in plugins.load(with_own, own).items() if i != "locomotion"}
      == {i: n for i, n in NAMES.items() if i != "locomotion"})
check("... and without that registry the same name is refused, naming it", refused(with_own)[0] == "LookupError" and "own-walk@1" in refused(with_own)[1])
check("... where a robot's registry has the core's name it wins (the robot's package is asked first)",
      type(plugins.load(prof, {"diffdrive@1": Own})["locomotion"]) is Own)

# a learned local controller is the robot's own kit's, never the core's
learned = with_plugins(prof, local_controller="learned@0123abcd")
check("a learned local controller is left out of the set (it needs the run's model, the robot's kit's)", "local_controller" not in plugins.load(learned))
try:
    plugins.local_controller(learned, None, 0.1)
    said = None
except LookupError as exc:
    said = str(exc)
check("... and the core's local_controller refuses it, saying a model is needed", said is not None and "learned@0123abcd" in said, said)
try:
    plugins.local_controller(prof, {"name": "learned", "model": "x.onnx"}, 0.1)
    said = None
except LookupError as exc:
    said = str(exc)
check("... as it refuses a run's learned override: that is the robot's kit's", said is not None and "learned" in said, said)
bare = Profile({**prof.data, "plugins": {k: v for k, v in prof.plugins.data.items() if k != "local_controller"}}, "sim")
check("a profile that names no local controller gets rules@1", plugins.local_controller(bare, None, 0.1).ident == RULES)

check("the loader loaded no robot's package", not [m for m in sys.modules if m.split(".")[0] in ("duck_lab", "outpost_runner", "outpost_host", "nxt_lab", "outpost_connect")])
check("the plugins answer the Protocols the navigator reads", isinstance(plugins.load(prof)["locomotion"], Locomotion))
finish("PLUGIN LOADER")
