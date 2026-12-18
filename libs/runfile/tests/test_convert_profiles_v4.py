"""The one-off converter of a profile store from version 3 to 4 (RFC-0044 step 2, scripts/convert_profiles_v4.py; deleted when every store is
converted, ADR-0034 decision 2): every number `assumed` except the calibration keep's, the resolved values unchanged, idempotent, a dry run
that writes nothing, and a store it does not understand refused with nothing written. A small profile of its own.
Run: cd libs/runfile && uv run python tests/test_convert_profiles_v4.py"""

import atexit
import contextlib
import copy
import importlib.util
import io
import json
import shutil
import tempfile
from pathlib import Path

from helpers import Checks, small_profile
from runfile.profile import validate_profile

check = Checks("CONVERT PROFILES V4")
SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "convert_profiles_v4.py"
spec = importlib.util.spec_from_file_location("convert_profiles_v4", SCRIPT)
conv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conv)

tmp = Path(tempfile.mkdtemp(prefix="convert-v4-"))
atexit.register(shutil.rmtree, tmp, True)
KEEP_LINE = "2026-12-20, Mission Control's calibration procedure odometry_scale (run 3, replacing version 1): the robot walked straight"


def v3() -> dict:
    """What a machine's store holds: a version 3 profile with a measured block, a sensor, a term and two kept odometry scales."""
    p = small_profile()
    p["profile_version"] = 3
    p["locomotion"] = {"cruise_mps": 0.3, "slowest_mps": 0.1, "measured": "assumed", "why": "a test"}
    p["plugins"] = {"locomotion": "wheels@1", "range_sensing": "range1d@1", "localisation": "mapd@1"}
    p["sensors"] = {"ultrasonic": {"kind": "range", "range_m": 2.55, "mount": {"x_m": 0.1}, "measured": "assumed", "why": "a sensor"}}
    p["localisation"] = {"source": "mapd", "grid_res_m": 0.05, "odometry": {"at_speed_mps": 0.3, "by_speed": {"0.3": 1.0},
                                                                          "scale": 1.0, "measured": "a tape", "why": "the scale"}}
    p["variants"] = {
        "sim": {"localisation": {"odometry": {"scale": 0.9, "by_speed": {"0.3": 0.9}, "measured": KEEP_LINE + " Before this: a tape", "why": "the scale"}},
                "error_budget": {"terms": {"plan_loss_m": {"value": 0.113, "stat": "p95", "n": 192, "procedure": "clearance",
                                                           "measured": "2026-12-03", "why": "a door's margin"}}}},
        "real": {"localisation": {"odometry": {"scale": 0.95, "by_speed": {"0.3": 0.95}, "measured": KEEP_LINE, "why": "the scale"}}},
    }
    return p


def stripped(raw):
    """The profile without what version 4 adds: the numbers and texts left must be the file's own."""
    if isinstance(raw, dict):
        return {k: stripped(v) for k, v in raw.items() if k not in ("provenance", "profile_version")}
    return raw


def refused(fn, why):
    try:
        fn()
    except conv.Refused as e:
        return why in str(e), str(e)
    return False, "accepted"


# ---- one profile -----------------------------------------------------------------------------------------------------------------
old = v3()
new, done = conv.upgrade(copy.deepcopy(old))
check("a version 3 profile comes out in version 4 and validates", new["profile_version"] == 4 and validate_profile(new) is new)
check("every value is as it was: the file without `provenance` and `profile_version` is the old one", stripped(new) == stripped(old))
check("a block with `measured` names every number, the table as one entry and a nested object under dotted keys",
      new["locomotion"]["provenance"] == {"cruise_mps": "assumed", "slowest_mps": "assumed"}
      and new["sensors"]["ultrasonic"]["provenance"] == {"range_m": "assumed", "mount.x_m": "assumed"}
      and new["localisation"]["odometry"]["provenance"] == {"at_speed_mps": "assumed", "by_speed": "assumed", "scale": "assumed"}, new["sensors"])
check("an error-budget term names `value` only", new["variants"]["sim"]["error_budget"]["terms"]["plan_loss_m"]["provenance"] == {"value": "assumed"})
check("a block with no `measured` gets none (the small profile's footprint)", "provenance" not in new["footprint"])
check("the calibration keep's values keep a kind: sim-measured in the sim variant, real-measured in the real one, by_speed and scale only",
      new["variants"]["sim"]["localisation"]["odometry"]["provenance"] == {"scale": "sim-measured", "by_speed": "sim-measured"}
      and new["variants"]["real"]["localisation"]["odometry"]["provenance"] == {"scale": "real-measured", "by_speed": "real-measured"},
      (new["variants"]["sim"]["localisation"]["odometry"].get("provenance"), new["variants"]["real"]["localisation"]["odometry"].get("provenance")))
check("what it did is listed, the keep's values named", ("variants/sim/localisation/odometry", "scale", "sim-measured") in done
      and ("locomotion", "cruise_mps", "assumed") in done)
ordinary = v3()
ordinary["variants"]["sim"]["localisation"]["odometry"]["measured"] = "2026-12-04, a tape, by hand"
check("an odometry block that is not the keep's is `assumed`, kinds are not guessed from the file",
      conv.upgrade(ordinary)[0]["variants"]["sim"]["localisation"]["odometry"]["provenance"] == {"scale": "assumed", "by_speed": "assumed"})
again, nothing = conv.upgrade(copy.deepcopy(new))
check("idempotent: a version 4 profile comes back as it is, with nothing done", again == new and nothing == [])

for bad, name in ((2, "2"), (5, "5"), (True, "true"), ("3", "'3'"), (None, "null")):
    raw = v3()
    raw["profile_version"] = bad
    check(f"must fail: profile_version {name} is refused, not converted", *refused(lambda r=raw: conv.upgrade(r), "only versions 3 and 4"))
check("must fail: not an object is refused", *refused(lambda: conv.upgrade([1]), "not a profile"))
bad = v3()
bad["locomotion"]["speed_limit_kph"] = 3
check("must fail: a version 3 file that does not validate once converted is refused, saying so", *refused(lambda: conv.upgrade(bad), "does not validate"))
bad4 = copy.deepcopy(new)
bad4["locomotion"]["provenance"]["cruise_mps"] = "guess"
check("must fail: a version 4 file that is not valid is refused, not passed over", *refused(lambda: conv.upgrade(bad4), "not valid"))


# ---- a store -----------------------------------------------------------------------------------------------------------------------
def make_store(name, files):
    root = tmp / name / "profiles"
    for rel, text in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    return root


def snapshot(root):
    return {str(p.relative_to(root)): p.read_text() for p in sorted(root.rglob("*")) if p.is_file()}


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = conv.main(argv)
    return code, out.getvalue(), err.getvalue()


v4_text = json.dumps(new, indent=1)
store = make_store("good", {"duck/1.json": json.dumps(v3(), indent=1), "duck/2.json": v4_text, "duck/current": "2\n",
                            "nxt-shooterbot/1.json": json.dumps(v3(), indent=1), "nxt-shooterbot/current": "1\n"})
before = snapshot(store)
code, out, err = run(["--store", str(store)])
check("a dry run (the default) exits 0, says what it would change, and writes nothing",
      code == 0 and "would convert  duck/1.json" in out and "would convert  nxt-shooterbot/1.json" in out and "unchanged  duck/2.json" in out
      and "2 of 3 version files to convert" in out and snapshot(store) == before and not store.with_name("profiles.before-v4").exists())
check("... and names the calibration keep's values it will keep", "variants/sim/localisation/odometry.provenance.scale = sim-measured" in out
      or "provenance.scale = sim-measured" in out)
check("--dry-run is the same as the default", run(["--store", str(store), "--dry-run"])[1] == out and snapshot(store) == before)

code, out, err = run(["--store", str(store), "--apply"])
after = snapshot(store)
check("--apply converts the version 3 files, whole, and leaves `current` and the version 4 file alone",
      code == 0 and "converted  duck/1.json" in out and json.loads(after["duck/1.json"])["profile_version"] == 4
      and json.loads(after["nxt-shooterbot/1.json"])["profile_version"] == 4 and after["duck/2.json"] == before["duck/2.json"]
      and after["duck/current"] == "2\n" and after["nxt-shooterbot/current"] == "1\n")
check("every converted file validates and holds the old file's values",
      all(validate_profile(json.loads(after[f])) and stripped(json.loads(after[f])) == stripped(v3()) for f in ("duck/1.json", "nxt-shooterbot/1.json")))
backup = store.with_name("profiles.before-v4")
check("the store as it was is kept beside it, byte for byte", backup.is_dir() and snapshot(backup) == before)
check("no temp file is left behind", not [p for p in store.rglob(".*.tmp")])
code, out2, err2 = run(["--store", str(store), "--apply"])
check("idempotent: a second --apply changes nothing, converts nothing, and does not touch the copy",
      code == 0 and snapshot(store) == after and snapshot(backup) == before and "0 of 3 version files converted" in out2 and "converted  " not in out2.replace("0 of 3 version files converted", ""))

# a store it does not understand: refused, nothing written, no copy made
good_v3 = json.dumps(v3(), indent=1)
for name, files, why in (
        ("stray-file", {"duck/1.json": good_v3, "duck/current": "1\n", "duck/notes.txt": "x"}, "not a version file"),
        ("stray-top-file", {"duck/1.json": good_v3, "duck/current": "1\n", "README": "x"}, "not a robot's folder"),
        ("no-such-current", {"duck/1.json": good_v3, "duck/current": "7\n"}, "names no version file"),
        ("current-text", {"duck/1.json": good_v3, "duck/current": "latest\n"}, "names no version file"),
        ("no-current", {"duck/1.json": good_v3}, "no `current`"),
        ("not-json", {"duck/1.json": good_v3, "duck/2.json": "{oops", "duck/current": "2\n"}, "not JSON"),
        ("old-version", {"duck/1.json": good_v3, "duck/2.json": json.dumps({**v3(), "profile_version": 2}), "duck/current": "2\n"}, "only versions 3 and 4"),
        ("invalid", {"duck/1.json": good_v3, "duck/2.json": json.dumps({**v3(), "plugins": {}}), "duck/current": "2\n"}, "does not validate")):
    root = make_store(name, files)
    was = snapshot(root)
    code, out, err = run(["--store", str(root), "--apply"])
    check(f"must fail: a store with {name} is refused (exit 2) with nothing written, not even its good version 3 file",
          code == 2 and why in err and "REFUSED" in err and snapshot(root) == was and not root.with_name("profiles.before-v4").exists(), err.strip())
code, out, err = run(["--store", str(tmp / "nowhere")])
check("must fail: a store that is not there is refused", code == 2 and "not a folder" in err, err.strip())
root = make_store("taken", {"duck/1.json": good_v3, "duck/current": "1\n"})
root.with_name("profiles.before-v4").mkdir()
code, out, err = run(["--store", str(root), "--apply"])
check("must fail: --apply with a copy already there is refused, nothing written",
      code == 2 and "exists" in err and json.loads((root / "duck" / "1.json").read_text())["profile_version"] == 3, err.strip())
try:
    run(["--store", str(root), "--apply", "--dry-run"])
    usage = None
except SystemExit as e:
    usage = e.code
check("--apply and --dry-run together are a usage error", usage == 2, usage)

check.done()
