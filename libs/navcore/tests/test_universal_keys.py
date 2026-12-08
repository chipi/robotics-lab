"""The keys every robot's profile carries (RFC-0038 step 6d part i, D14): `navcore.universal.check` refuses a profile without one, naming it, and
each of the repository's three robots' profiles, in both environments, has them all, the LEGO robots' marked `measured: "assumed"` with a `why`
in the block that holds them. Run in navcore's own environment (make test-libs). No robot's package, no simulator."""

import json
import sys
from pathlib import Path

from navcore import universal
from runfile.profile import Profile, load_profile

REPO = Path(__file__).resolve().parents[3]
ROBOTS = {"duck": REPO / "robots" / "duck" / "profile.json", "nxt": REPO / "robots" / "nxt-shooterbot" / "profile.json",
          "ev3": REPO / "robots" / "ev3-base" / "profile.json"}

failures = []

# the list as RFC-0038 D14 and step 6d part i name it, with what the core reads besides (the follower's reach and tolerance, the slowest speed and turn
# rate the recovery walks by, the pace's distances, the footprint's radius): a key dropped from `universal.UNIVERSAL` is not asked of any profile
EXPECTED = {"footprint.radius_m", "footprint.lethal_m", "footprint.inflate_m", "locomotion.slowest_mps", "locomotion.yaw_max_rad_s",
            "locomotion.lookahead_m", "locomotion.lookahead_near_m", "locomotion.goal_tol_m", "locomotion.slow_clearance_m",
            "locomotion.stuck.window_s", "locomotion.stuck.moved_max_m", "locomotion.pace.caution_mps", "locomotion.pace.look_m",
            "locomotion.pace.unknown_reach_m", "locomotion.rest.window_s", "locomotion.rest.still_m", "locomotion.rest.still_deg",
            "locomotion.rest.max_s", "localisation.grid_res_m"}


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


def without(data: dict, path: str) -> dict:
    out = json.loads(json.dumps(data))
    *parents, leaf = path.split(".")
    node = out
    for p in parents:
        node = node[p]
    del node[leaf]
    return out


def refused(data: dict) -> str | None:
    try:
        universal.check(Profile(data))
    except universal.MissingUniversalKey as exc:
        return str(exc)
    return None


check("the universal keys are those of D14 and step 6d, no more and no fewer", set(universal.UNIVERSAL) == EXPECTED and len(universal.UNIVERSAL) == len(EXPECTED),
      set(universal.UNIVERSAL) ^ EXPECTED)

for robot, path in ROBOTS.items():
    for variant in ("sim", "real"):
        tag = f"{robot}/{variant}"
        p = load_profile(path, variant)
        check(f"{tag}: has every universal key", universal.missing(p) == [], universal.missing(p))
        check(f"{tag}: ... and check accepts it", refused(p.data) is None)

full = load_profile(ROBOTS["duck"], "sim").data
for key in universal.UNIVERSAL:
    said = refused(without(full, key))
    check(f"a profile without {key} is refused, naming it", said is not None and key in said and "duck" in said, said)

bare = json.loads(json.dumps(full))
del bare["locomotion"]["stuck"], bare["locomotion"]["rest"]
said = refused(bare)
check("a profile that lacks several is refused naming each", said is not None and all(k in said for k in universal.UNIVERSAL if ".stuck." in k or ".rest." in k), said)
flag = json.loads(json.dumps(full))
flag["footprint"]["lethal_m"] = True
check("a boolean is not a number", refused(flag) is not None and "footprint.lethal_m" in refused(flag))
text = json.loads(json.dumps(full))
text["localisation"]["grid_res_m"] = "0.05"
check("a string is not a number", refused(text) is not None and "localisation.grid_res_m" in refused(text))

# the LEGO robots' numbers are assumptions, said so where they are: the block that holds them carries `measured: assumed...` and a `why`
for robot in ("nxt", "ev3"):
    raw = json.loads(ROBOTS[robot].read_text())
    for block, keys in (("footprint", ("lethal_m", "inflate_m")),
                        ("locomotion", ("lookahead_m", "lookahead_near_m", "goal_tol_m", "slow_clearance_m")),
                        ("locomotion.stuck", ("window_s", "moved_max_m")), ("locomotion.pace", ("caution_mps", "look_m", "unknown_reach_m")),
                        ("locomotion.rest", ("window_s", "still_m", "still_deg", "max_s")), ("localisation", ("grid_res_m",))):
        node = raw
        for part in block.split("."):
            node = node[part]
        measured, why = node.get("measured", ""), node.get("why", "")
        named = [k for k in keys if k in measured]
        check(f"{robot}: {block} says its universal numbers are assumed, and why", "assumed" in measured and why and named == list(keys),
              (block, named))

print("test_universal_keys", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
