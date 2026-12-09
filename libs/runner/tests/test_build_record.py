"""A run's build identity and the depth impairment, from the runner (runfile/build.py, labrunner.remote.Remote): the official run's
record carries the identity and its parts beside the evaluator's fields, the runner's `--depth-impairment SEED` reaches the payload as
its own option and is the `tof@` part of the identity, and a real robot refuses it before any process starts. No robot's package: a
stand-in registration, no simulator. Run: cd libs/runner && uv run python tests/test_build_record.py"""

import argparse
import atexit
import shutil
import subprocess
import tempfile
import re
import types
from pathlib import Path

from labrunner import remote, robots
from runfile import build

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="build-record-"))
atexit.register(shutil.rmtree, tmp, True)
own = Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json"      # a valid profile, with the simulator's impairment block (off)
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["rover-payload"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)
head = subprocess.run(["git", "-C", str(Path(remote.__file__).parent), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

sim_repo = tmp / "rl"
sim_repo.mkdir()
for args in (("init", "-q"), ("commit", "-q", "--allow-empty", "-m", "x")):
    subprocess.run(["git", "-C", str(sim_repo), "-c", "user.name=t", "-c", "user.email=t@e.com", *args], check=True, capture_output=True)
sim_head = subprocess.run(["git", "-C", str(sim_repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
state = tmp / "state"
state.mkdir()
policy = tmp / "velstand.onnx"
policy.write_bytes(b"walk")
(state / "robotd-duck-a.toml").write_text(f'[policy]\nwalk = "{policy}"\n')
host = types.SimpleNamespace(sockets={"robot": tmp / "r.sock", "depth": tmp / "d.sock", "map": tmp / "m.sock"}, truth_port=1, kind="pollen-duck-sim",
                             microduck_rl=sim_repo, state=state, robot="duck-a")


class Started(Exception):
    pass


def start(variant="sim", **kw):
    """Remote up to the payload's start: what its command and its official run's record were."""
    seen = {}
    real_get, real_popen, real_copy = robots.get, remote.subprocess.Popen, remote.TruthCopy
    robots.get = lambda name=None: fake
    robots._resolved.clear()
    robots._resolved["rover"] = (None, own)

    def popen(cmd, *a, **k):
        if cmd[0] == "git":          # the build reads the commit with git through the same subprocess module
            return real_popen(cmd, *a, **k)
        seen["cmd"] = cmd
        raise Started()

    def copy(*a, run=None, **k):
        seen["run"] = run
        return types.SimpleNamespace()
    remote.subprocess.Popen, remote.TruthCopy = popen, copy
    out = tmp / f"run{len(list(tmp.glob('run*')))}"
    out.mkdir()
    tempfile.tempdir = str(tmp)
    try:
        remote.Remote(host, out, "apartment", "r", tmp / "data", "rover/apartment/r", truth_log=types.SimpleNamespace(nearest=None),
                      variant=variant, run={"kind": "challenge"}, **kw)
    except Started:
        pass
    except Exception as e:      # noqa: BLE001 - the refusal is the answer
        seen["error"] = e
    finally:
        remote.subprocess.Popen, remote.TruthCopy, robots.get = real_popen, real_copy, real_get
        robots._resolved.clear()
        tempfile.tempdir = None
    return seen


# ---- the official run's record carries the build ---------------------------------------------------------------------------------
seen = start()
b = (seen.get("run") or {}).get("build") or {}
check("a run on a data folder with no scene file gives it the repository's scene (the Observatory draws it, no manual step)",
      (tmp / "data" / "scenes" / "apartment" / "scene.json").exists())
check("the run record has `build`: the string and its parts", {"id", "brain", "ctrl", "walker", "sim", "tof", "seed", "dirty"} <= set(b), b)
check("brain is this checkout's HEAD, 12 characters (-dirty when a tracked file differs)", b.get("brain", "").startswith(head[:12]), (b.get("brain"), head[:12]))
check("ctrl is the local controller of today, rules@1", b.get("ctrl") == "rules@1", b.get("ctrl"))
check("sim is the simulator checkout's HEAD, 8 characters; walker 8 of the policy file's sha256",
      b.get("sim") == sim_head[:8] and b.get("walker") == build.sha8(policy) != "unknown", b)
check("off by default: tof@off-s0, and the payload is not handed the option",
      b.get("id", "").endswith("+tof@off-s0") and "--depth-impairment" not in seen.get("cmd", []), (b.get("id"), seen.get("cmd")))
check("the runner's own fields stay beside it", (seen.get("run") or {}).get("kind") == "challenge" and "evaluator_truth" in seen["run"], seen.get("run"))

# ---- the impairment, from the runner ------------------------------------------------------------------------------------------------
seen = start(depth_impairment=7)
cmd = seen.get("cmd") or []
check("--depth-impairment SEED reaches the payload as its own option", "--depth-impairment" in cmd and cmd[cmd.index("--depth-impairment") + 1] == "7", cmd)
check("and is the identity's tof part: tof@nvidia-s7", seen["run"]["build"]["id"].endswith("+tof@nvidia-s7")
      and seen["run"]["build"]["tof"] == "nvidia" and seen["run"]["build"]["seed"] == 7, seen["run"]["build"])
seen = start(depth_impairment=0)
check("seed 0 is a seed, not off", "--depth-impairment" in (seen.get("cmd") or []) and seen["run"]["build"]["tof"] == "nvidia", seen.get("cmd"))
seen = start(variant="real", depth_impairment=7)
check("must fail: a real robot refuses it, before any process starts or any run is written",
      isinstance(seen.get("error"), ValueError) and "cmd" not in seen and "run" not in seen, seen.get("error"))
seen = start(variant="real")
check("a real robot with no impairment runs: sim is real, walker unknown", seen["run"]["build"]["sim"] == "real"
      and seen["run"]["build"]["walker"] == "unknown", seen.get("run"))

# ---- the local controller, from the runner -----------------------------------------------------------------------------------------
model = tmp / "policy.onnx"
model.write_bytes(b"a navigation policy")
setting = {"name": "learned", "model": str(model)}
learned = f"learned@{build.sha8(model)}"
seen = start(local_controller=setting)
cmd = seen.get("cmd") or []
check("--local-controller learned --model PATH reaches the payload as its own options",
      "--local-controller" in cmd and cmd[cmd.index("--local-controller") + 1] == "learned" and cmd[cmd.index("--model") + 1] == str(model), cmd)
check("and is the identity's ctrl part: learned@<8 of the model's sha256>", seen["run"]["build"]["ctrl"] == learned
      and f"+ctrl@{learned}+" in seen["run"]["build"]["id"], seen["run"]["build"])
check("with lateral off the options are exactly as before: no --lateral", "--lateral" not in cmd, cmd)
seen = start(local_controller={**setting, "lateral": True})
cmd = seen.get("cmd") or []
check("lateral on reaches the payload as --lateral, and is in the identity's ctrl part, so the run is told apart",
      "--lateral" in cmd and seen["run"]["build"]["ctrl"] == f"{learned}-lateral" and f"+ctrl@{learned}-lateral+" in seen["run"]["build"]["id"], (cmd, seen["run"]["build"]))
check("with floor off the options are as before: no --floor", "--floor" not in (start(local_controller=setting).get("cmd") or []))
seen = start(local_controller={**setting, "floor": True})
cmd = seen.get("cmd") or []
check("floor on reaches the payload as --floor, and is in the identity's ctrl part",
      "--floor" in cmd and "--lateral" not in cmd and seen["run"]["build"]["ctrl"] == f"{learned}-floor", (cmd, seen["run"]["build"]))
seen = start(local_controller={**setting, "pivot": True})
cmd = seen.get("cmd") or []
check("pivot on reaches the payload as --pivot, and is in the identity's ctrl part",
      "--pivot" in cmd and "--floor" not in cmd and seen["run"]["build"]["ctrl"] == f"{learned}-pivot", (cmd, seen["run"]["build"]))
seen = start(recover_refusals=True)
cmd = seen.get("cmd") or []
check("recover_refusals reaches the payload as --recover-refusals with the rules too, and -recover follows the controller in ctrl",
      "--recover-refusals" in cmd and seen["run"]["build"]["ctrl"] == "rules@1-recover", (cmd, seen["run"]["build"]))
seen = start(local_controller={**setting, "pivot": True}, recover_refusals=True)
check("... and after a learned controller's own suffixes", seen["run"]["build"]["ctrl"] == f"{learned}-pivot-recover", seen["run"]["build"])
check("off (the default): no --recover-refusals, ctrl as before", "--recover-refusals" not in (start().get("cmd") or []))
rap = argparse.ArgumentParser()
remote.add_recover_arg(rap)
check("--recover-refusals is its own option (a challenge's), off by default",
      rap.parse_args([]).recover_refusals is False and rap.parse_args(["--recover-refusals"]).recover_refusals is True)
cap = argparse.ArgumentParser()
remote.add_controller_args(cap)
try:
    cap.parse_args(["--recover-refusals"])
    in_controller = True
except SystemExit:
    in_controller = False
check("it is not a controller option: add_controller_args (explore, navapi) does not take it", not in_controller)
seen = start(nav_fixes=("stuck-gap",), recover_refusals=True)
cmd = seen.get("cmd") or []
check("nav_fixes reach the payload as --nav-fix, and -fix-<name> follows -recover in ctrl",
      cmd[cmd.index("--nav-fix") + 1:cmd.index("--nav-fix") + 2] == ["stuck-gap"] and seen["run"]["build"]["ctrl"] == "rules@1-recover-fix-stuck-gap",
      (cmd, seen["run"]["build"]))
check("none (the default): no --nav-fix", "--nav-fix" not in (start().get("cmd") or []))
seen = start(nav_fixes=("stuck-gap", "stand-memory"))
cmd = seen.get("cmd") or []
check("stand-memory: handed to the payload and in the build tag, the fixes sorted",
      cmd[cmd.index("--nav-fix") + 1:cmd.index("--nav-fix") + 2] == ["stand-memory,stuck-gap"]
      and seen["run"]["build"]["ctrl"] == "rules@1-fix-stand-memory-fix-stuck-gap", (cmd, seen["run"]["build"]))
seen = start(nav_fixes=("sweep-guard", "stand-memory"))
cmd = seen.get("cmd") or []
check("sweep-guard: handed to the payload and in the build tag, after the others (sorted)",
      cmd[cmd.index("--nav-fix") + 1:cmd.index("--nav-fix") + 2] == ["stand-memory,sweep-guard"]
      and seen["run"]["build"]["ctrl"] == "rules@1-fix-stand-memory-fix-sweep-guard", (cmd, seen["run"]["build"]))
fap = argparse.ArgumentParser()
remote.add_nav_fix_arg(fap)
check("--nav-fix: none by default, a named fix parsed", fap.parse_args([]).nav_fix == () and fap.parse_args(["--nav-fix", "stuck-gap"]).nav_fix == ("stuck-gap",))
check("--nav-fix stand-memory parses, with another, sorted", fap.parse_args(["--nav-fix", "stuck-gap,stand-memory"]).nav_fix == ("stand-memory", "stuck-gap"))
check("--nav-fix sweep-guard parses, with another, sorted", fap.parse_args(["--nav-fix", "sweep-guard,stuck-gap"]).nav_fix == ("stuck-gap", "sweep-guard"))
try:
    fap.parse_args(["--nav-fix", "stuck-gap,nonesuch"])
    unknown_taken = True
except SystemExit:
    unknown_taken = False
check("must fail: a fix that does not exist is a usage error, not silently nothing", not unknown_taken)
check("the runner's fixes are the navigator's (navcore.goals.NAV_FIXES, which duck_lab.nav.run re-exports)",
      remote.NAV_FIXES == tuple(re.search(r'^NAV_FIXES = \(([^)]*)\)', (Path(__file__).resolve().parents[3] / "libs/navcore/src/navcore/goals.py").read_text(), re.M).group(1)
                                .replace('"', "").replace(" ", "").strip(",").split(",")), remote.NAV_FIXES)
seen = start()
check("with none the payload is not handed it, and ctrl stays rules@1", "--local-controller" not in (seen.get("cmd") or []) and seen["run"]["build"]["ctrl"] == "rules@1")
seen = start(variant="real", local_controller=setting)
check("must fail: a real robot refuses it, before any process starts or any run is written",
      isinstance(seen.get("error"), ValueError) and "cmd" not in seen and "run" not in seen, seen.get("error"))

ap = argparse.ArgumentParser()
remote.add_controller_args(ap)
check("the options are --local-controller {rules,learned} and --model PATH; absent: no setting",
      remote.controller_setting(ap.parse_args([]), ap) is None
      and remote.controller_setting(ap.parse_args(["--local-controller", "rules"]), ap) is None
      and remote.controller_setting(ap.parse_args(["--local-controller", "learned", "--model", str(model)]), ap) == setting)
check("--lateral with the learned controller is {\"lateral\": True} in the setting, and --lateral is handed on",
      remote.controller_setting(ap.parse_args(["--local-controller", "learned", "--model", str(model), "--lateral"]), ap) == {**setting, "lateral": True}
      and remote.controller_options({**setting, "lateral": True})[-1] == "--lateral" and "--lateral" not in remote.controller_options(setting))
check("--floor the same: {\"floor\": True} in the setting, --floor handed on, none when off",
      remote.controller_setting(ap.parse_args(["--local-controller", "learned", "--model", str(model), "--floor"]), ap) == {**setting, "floor": True}
      and remote.controller_options({**setting, "floor": True})[-1] == "--floor" and "--floor" not in remote.controller_options(setting))
check("--pivot the same: {\"pivot\": True} in the setting, --pivot handed on, none when off",
      remote.controller_setting(ap.parse_args(["--local-controller", "learned", "--model", str(model), "--pivot"]), ap) == {**setting, "pivot": True}
      and remote.controller_options({**setting, "pivot": True})[-1] == "--pivot" and "--pivot" not in remote.controller_options(setting))
for argv in (["--local-controller", "learned"], ["--model", str(model)], ["--local-controller", "learned", "--model", str(tmp / "no.onnx")],
             ["--local-controller", "rules", "--model", str(model)], ["--lateral"], ["--local-controller", "rules", "--lateral"],
             ["--floor"], ["--local-controller", "rules", "--floor"], ["--pivot"], ["--local-controller", "rules", "--pivot"]):
    try:
        remote.controller_setting(ap.parse_args(argv), ap)
        refused = False
    except SystemExit:
        refused = True
    check(f"must fail: {' '.join(argv[:2])} ... is refused at the command line", refused, argv)

on_in_profile = types.SimpleNamespace(sensors=types.SimpleNamespace(tof8x8={"impairment": {"enabled": True, "seed": 3}}))
check("a profile version with the impairment on (and no option) is recorded as on, with its seed",
      build.tof(remote.impairment_in_force("sim", None, on_in_profile)) == ("nvidia", 3))
check("the option overrides the profile's setting; a real robot has none", remote.impairment_in_force("sim", 9, on_in_profile) == {"enabled": True, "seed": 9}
      and remote.impairment_in_force("real", None, on_in_profile) is None)

# ---- the command line ------------------------------------------------------------------------------------------------------------
ap = argparse.ArgumentParser()
remote.add_impairment_arg(ap)
check("the option is --depth-impairment SEED (an integer), absent: None", ap.parse_args([]).depth_impairment is None
      and ap.parse_args(["--depth-impairment", "4"]).depth_impairment == 4)
check("run i of a batch has seed + i; a probe (one fixed seed) keeps it",
      [remote.impairment_seed(4, i) for i in range(3)] == [4, 5, 6] and remote.impairment_seed(None, 2) is None
      and remote.impairment_seed(4, 2, probe=True) == 4)

print()
print("BUILD RECORD", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
