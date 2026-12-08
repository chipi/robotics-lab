"""The payload's goal runs end to end, pinned from outside (RFC-0038 step 6c, S0b): `Payload.call` with hello, localise, goal.start, goal.status,
goal.cancel, goal.break and stop, its navigator the stand-in robot of tests/navsim.py (a kinematic robot, a fake clock, a mapd that answers
from it) and its run log a stub. What the runner reads is pinned: each reply, the final status with its result, and a digest of every row the
navigator wrote. The goals that need a camera are not run here. The test patches `Navigator` and `RunLog` of the duck's payload module, where
they have always been looked up; it passes before and after the payload moved to navcore. No simulator.

Run: cd robots/duck && uv run python tests/test_payload_goals.py          (add --regen to write tests/fixtures/payload_goals.json)"""

import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from navsim import build, norm
from duck_lab import payload
from duck_lab.nav.explore_run import Explorer
from runfile.jsonrpc import UnknownMethod

HOME_E = sys.modules[Explorer.run.__module__]
FIXTURE = Path(__file__).parent / "fixtures" / "payload_goals.json"
REGEN = "--regen" in sys.argv
failures = []
ENDED = ("reached", "done", "refused", "not_found", "timeout", "stalled", "stopped_by_guardrail", "cancelled", "interrupted", "failed")


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


class RunLog:
    log = []

    def __init__(self, data, scene, name, kind, out=None, **kw):
        self.key = f"duck/{scene}/{name}"
        RunLog.log.append(("RunLog", scene, name, kind))

    def new_session(self):
        return 1

    def finish(self):
        RunLog.log.append(("finish",))

    def signals(self, *a): pass
    def frame(self, *a): pass
    def row(self, *a): pass


BOX = (0.5, 4.0, 1.5, 3.5)


def floor_of(box):
    x0, x1, y0, y1 = box
    return lambda nav: setattr(nav, "floor_seen", {(cx, cy) for cx in range(int(x0 / 0.05), int(x1 / 0.05)) for cy in range(int(y0 / 0.05), int(y1 / 0.05))})


def session(calls, pose=(1.0, 2.5, 0.0), known=None, walls=(), faults=None, hook_at=None, **kw):
    """One payload: `calls` is [(method, params)] run in order; a call named "wait" polls goal.status until the goal has ended; a ("hook", n, method,
    params) call is made by the navigator itself after its n-th command (so it falls inside the goal, at a fixed place)."""
    RunLog.log = []
    clock, sim, nav = build(pose, known=known, walls=walls, clock_in=(HOME_E,), tweak=floor_of(known) if known else None, **kw)
    sim.close = lambda: None
    nav.state = sim
    box = {}
    if hook_at:
        at, hook_method, hook_params = hook_at
        nav.hook = lambda _nav, k: box.setdefault("reply", box["pl"].call(hook_method, hook_params)) if k == at else None
    real_nav, real_log = payload.Navigator, payload.RunLog
    built = []
    payload.Navigator, payload.RunLog = lambda *a, **k: (built.append(k), nav)[1], RunLog
    out = Path(tempfile.mkdtemp(prefix="pl-out-"))
    try:
        pl = box["pl"] = payload.Payload({"robot": Path("/x/r"), "depth": Path("/x/d"), "map": Path("/x/m")}, out, Path(tempfile.mkdtemp(prefix="pl-data-")),
                                         "apartment", "n1", "sim", faults=faults, client="c1")
        replies = []
        for method, params in calls:
            if method == "wait":
                for _ in range(3000):
                    st = pl.call("goal.status", {})
                    if st["state"] in ENDED:
                        break
                    time.sleep(0.01)
                replies.append(["wait", norm(st)])
            else:
                try:
                    replies.append([method, norm(pl.call(method, params))])
                except UnknownMethod as e:
                    replies.append([method, f"UnknownMethod: {e}"])
    finally:
        payload.Navigator, payload.RunLog = real_nav, real_log
    for _ in range(100):
        time.sleep(0.005)
    rows = [json.loads(line) for line in nav._log.getvalue().splitlines()]
    return {"replies": replies, "runlog": norm(RunLog.log), "hook": norm(box.get("reply")), "stopped": pl.stopped.is_set(),
            "commands": hashlib.sha256(json.dumps(sim.commands).encode()).hexdigest()[:16], "n_commands": len(sim.commands),
            "digest": hashlib.sha256(json.dumps(norm(rows), sort_keys=True).encode()).hexdigest()[:16], "rows": len(rows),
            "end": [round(sim.x, 3), round(sim.y, 3), round(sim.yaw, 3)], "files": sorted(p.name for p in out.iterdir()),
            "flags": [nav.frames_on, nav.fault_grid, nav.fix_fault, nav.loc.max_jump_m], "told": norm(nav.told),
            "navigator_args": {k: str(v) for k, v in sorted(built[0].items()) if k in ("calibration", "client", "profile_path", "depth_impairment", "local_controller")}}


POINT = ("goal.start", {"kind": "point", "params": {"x": 3.0, "y": 2.5}})
SCENARIOS = {
    "hello_and_localise": lambda: session([("hello", {}), ("localise", {}), ("goal.status", {})]),
    "point": lambda: session([POINT, ("wait", {})]),
    "point_refused": lambda: session([POINT, ("wait", {})], walls=[(1.9, 2.05, 0.0, 5.0)]),
    "point_not_enforced": lambda: session([("goal.start", {"kind": "point", "params": {"x": 2.0, "y": 2.5}, "not_enforced": ["contact", "fall"]}), ("wait", {})]),
    "explore": lambda: session([("goal.start", {"kind": "explore", "params": {}, "budget": {"minutes": 1.0}}), ("wait", {})], known=BOX),
    "explore_nothing": lambda: session([("goal.start", {"kind": "explore", "params": {}, "budget": {"minutes": 1.0}}), ("wait", {})]),
    "cancel": lambda: session([POINT, ("wait", {})], hook_at=(15, "goal.cancel", {"reason": "scripted"})),
    "break": lambda: session([POINT, ("wait", {})], hook_at=(15, "goal.break", {"name": "contact", "detail": "scripted"})),
    "busy": lambda: session([POINT, ("wait", {})], hook_at=(10, "goal.start", {"kind": "point", "params": {"x": 1.0, "y": 1.0}})),
    "errors": lambda: session([("goal.start", {"kind": "dance"}), ("goal.start", {"kind": "explore", "params": {"objects": True}}),
                               ("goal.start", {"kind": "explore", "params": {"find": "nothing-like-this"}}), ("nope", {})]),
    "stop": lambda: session([("stop", {}), ("stop", {})]),
    "faults": lambda: session([("localise", {})], faults={"no_fix_gate": True, "no_frames": True, "fault": [2.0, 0.1, 0.2], "fault_grid": True}),
}


def run_all():
    out = {}
    for name, fn in SCENARIOS.items():
        try:
            out[name] = fn()
        except Exception as e:      # noqa: BLE001 - an exception is a result too: pinned by its type and text
            out[name] = {"raised": f"{type(e).__name__}: {e}"}
    return out


got = json.loads(json.dumps(run_all()).replace("\"run_key\"", "\"run\""))        # the scanner reads a key named run_key as a secret

if REGEN:
    FIXTURE.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    print(f"wrote {FIXTURE}")
    for name, g in got.items():
        print(f"  {name}: {g.get('raised') or [str(r)[:110] for r in g['replies'][-1:]]}")
    sys.exit(0)

want = json.loads(FIXTURE.read_text())
check("the fixture holds exactly the scenarios run", sorted(want) == sorted(got), (sorted(want), sorted(got)))
for name in SCENARIOS:
    w, g = want.get(name, {}), got[name]
    for key in sorted(g):
        check(f"{name}: {key}", w.get(key) == g[key], f"want {json.dumps(w.get(key))[:300]} got {json.dumps(g[key])[:300]}")
check("no scenario raised", not [n for n, g in got.items() if "raised" in g], [(n, g["raised"]) for n, g in got.items() if "raised" in g])
print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
