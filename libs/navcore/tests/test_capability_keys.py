"""The core reads no capability's keys itself (RFC-0038 step 6d, part ii, D10 and D14): a robot's profile blocks that only some robots have
(`sensors.<id>` such as tof8x8, `error_budget`, `looking`, `localisation`'s fix, closure and landmarks, the head's footprint keys, the gait's
`step_over_m` and kick) are read by the plugin that owns them, and the core asks the plugin (`range.drops`, `looking.along_m`,
`localisation.landmarks`, `locomotion.stand_turn_rate`, ...). Every module of navcore is read with `ast`; an attribute or a path string that names
one of those keys is a failure, with its file and line. A snippet each of the forms is checked first, so the scan is known to see them.
It reads names, not behaviour: a key reached through a variable name built at run time is not seen. Run in navcore's own environment
(make test-libs). No robot, no simulator."""

import ast
import re
import sys
from pathlib import Path

import navcore

# an attribute with one of these names is a capability's key whatever it is read from
ATTRS = {"tof8x8", "error_budget", "side_drops", "overhead_clear_m", "standoff_m", "step_over_m", "kick_rad_s", "kick_s", "hold_rad_s",
         "restep_rad", "survey_steps", "survey_step_deg"}
# the profile's blocks a robot may lack, read as `profile.<block>...` (the profile object, whatever it is called) or by a dotted path string
BLOCKS = ("sensors", "error_budget", "looking", "localisation", "stand_turn")
CHAIN = re.compile(r"(^|\.)profile\.(" + "|".join(BLOCKS) + r")\b")
PATH = re.compile(r"^(" + "|".join(BLOCKS) + r")(\.|$)")
# what a plugin owns that the core may still name as the plugin's own member (`self.looking.survey_steps`, `nav.looking.along_m`):
# an attribute on a name that is a plugin, not on a profile
MEMBERS_OF = {"looking", "locomotion", "range", "localisation", "loc", "lw", "rs", "mp"}      # (lw, rs, mp: configure's names for the loaded plugins)


def violations(source: str, name: str = "<snippet>") -> list:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            chain = ast.unparse(node)
            owner = ast.unparse(node.value).split(".")[-1]
            if node.attr in ATTRS and owner not in MEMBERS_OF:
                found.append((name, node.lineno, f"attribute {node.attr} on {ast.unparse(node.value)}"))
            elif CHAIN.search(chain) and not CHAIN.search(ast.unparse(node.value)):
                found.append((name, node.lineno, f"profile block in {chain}"))
        elif isinstance(node, ast.Call) and node.args:
            f = ast.unparse(node.func)
            attr_form = f == "getattr" and len(node.args) > 1       # getattr(obj, "name"): the receiver is the first, the name the second
            receiver = ast.unparse(node.args[0]) if attr_form else (ast.unparse(node.func.value) if isinstance(node.func, ast.Attribute) else "")
            arg = node.args[1 if attr_form else 0]
            if (f.endswith(".get") or attr_form) and receiver.split(".")[-1] == "profile" and isinstance(arg, ast.Constant) \
                    and isinstance(arg.value, str) and PATH.search(arg.value):
                found.append((name, node.lineno, f"path {arg.value!r} read from the profile by {f}"))
    return found


failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


SEEN = {
    "an attribute of the 8x8": "x = profile.sensors.tof8x8.drop_frames",
    "the error budget": "x = self.profile.error_budget.cliff_stop_m",
    "the looking block": "for _ in range(self.nav.profile.looking.survey_steps): pass",
    "the localisation's fix": "fx = self.profile.localisation.fix",
    "a head footprint key": "x = fp.overhead_clear_m",
    "the gait's kick": "r = loco.kick_rad_s",
    "the gait's step": "x = loco.step_over_m",
    "a dotted path": "x = profile.get('looking.along_m')",
    "a dotted path by getattr": "x = getattr(profile, 'sensors.tof8x8')",
}
for what, src in SEEN.items():
    check(f"the scan sees {what}", bool(violations(src)), src)
PASSES = {
    "a plugin's member": "x = self.looking.survey_steps + self.locomotion.step_over_m + nav.looking.standoff_m",
    "a universal block": "x = profile.footprint.lethal_m + profile.locomotion.stuck.window_s",
    "an optional block read with a default": "x = profile.get('anomalies')",
}
for what, src in PASSES.items():
    check(f"... and passes {what}", not violations(src), violations(src))

root = Path(navcore.__file__).parent
for path in sorted(root.glob("*.py")):
    found = violations(path.read_text(), path.name)
    check(f"navcore/{path.name} reads no capability's key", not found, found)

print("test_capability_keys", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
