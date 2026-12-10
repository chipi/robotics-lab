"""`plan_ahead` is the path a leg is walking (runner CONTRACT 1.12: present only while a leg walks a path): not the one a leg ended with, between
legs (a refusal's recovery, the next leg's planning). Stand-in legs: nothing is driven. Run in navcore's own environment (make test-libs)."""
import sys
import types

from navcore.navigator import Navigator

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


PATH = [(0.0, 0.0, 0.0), (0.5, 0.0, 0.0), (1.0, 0.0, 0.0)]
nav = Navigator.__new__(Navigator)
nav._init_capture()
nav.fp = types.SimpleNamespace(lethal_m=0.1)
nav.recover_refusals, nav.abort, nav.goal_clearance_m = True, None, None
nav.kit = types.SimpleNamespace(recovery=types.SimpleNamespace(MAX_ATTEMPTS=2, pose_refusal=lambda out: out["status"] == "refused"))
nav.record = lambda **k: None
nav.come_to_rest = lambda: None
seen = {}
legs = iter([{"status": "refused"}, {"status": "reached"}])


def leg(goal, timeout_s):
    seen.setdefault("at_leg_start", []).append(nav.plan_ahead())
    nav._following = (PATH, types.SimpleNamespace(target_index=0))
    seen.setdefault("while_walking", []).append(nav.plan_ahead())
    return next(legs)


nav._go_to = leg
nav.recover = lambda attempt: seen.setdefault("in_recovery", []).append(nav.plan_ahead())
nav.go_to((1.0, 0.0))
check("a leg walking a path reports what is ahead", all(p and p[-1] == [1.0, 0.0] for p in seen["while_walking"]), seen["while_walking"])
check("must fail: the recovery turn between two legs reports no plan", seen["in_recovery"] == [None], seen["in_recovery"])
check("must fail: the next leg starts with no plan until it has planned", seen["at_leg_start"] == [None, None], seen["at_leg_start"])
check("a finished goal reports none", nav.plan_ahead() is None)

print()
print("LEG PLAN", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
