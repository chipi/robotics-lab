"""The calibration records (RFC-0044 section 4.2, step 3): the shape of a record, that each value it names is a number of that robot's
profile, that each `real-measured` or `sim-measured` value has a record in the matching folder, the LEGO robots' battery fields, and that no
code reads a record at run time. The repo's own records are checked, and each rule is shown on a fixture that breaks it, so a rule that
refuses nothing fails here. No real robot has a record yet: nothing has been measured on one (AGENTS.md rule 6).
Run: cd libs/runfile && uv run python tests/test_calibration_records.py"""

import ast
import copy
import json
import re
from pathlib import Path

from helpers import Checks
from runfile.profile import merge_variant, validate_profile

check = Checks("CALIBRATION RECORDS")
REPO = Path(__file__).resolve().parents[3]
ENVS = ("real", "sim")
KIND_OF = {"real": "real-measured", "sim": "sim-measured"}
LEGO = re.compile(r"^(nxt|ev3)-")
TOP = {"protocol": str, "protocol_rev": int, "date": str, "by": str, "robot": str, "conditions": dict, "raw": str, "values": dict}
VALUE = ("value", "stat", "n", "tolerance")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def records(root: Path = REPO) -> list:
    """(robot, environment, file, parsed) of every record under robots/<robot>/calibration/{real,sim}/."""
    return [(f.parents[2].name, f.parent.name, f, json.loads(f.read_text()))
            for env in ENVS for f in sorted(root.glob(f"robots/*/calibration/{env}/*.json"))]


def shape_problems(robot: str, env: str, name: str, rec: dict) -> list:
    out = []
    for key, typ in TOP.items():
        if key not in rec:
            out.append(f"no {key}")
        elif not isinstance(rec[key], typ) or isinstance(rec[key], bool):
            out.append(f"{key} is not a {typ.__name__}")
    if out:
        return out
    if not DATE.match(rec["date"]):
        out.append("date is not YYYY-MM-DD")
    if rec["robot"] != robot:
        out.append(f"robot {rec['robot']!r} is not its folder's {robot!r}")
    if name != f"{rec['date']}-{rec['protocol']}.json":
        out.append(f"the file is not named <date>-<protocol>.json ({name})")
    if not rec["values"]:
        out.append("no values")
    for path, v in rec["values"].items():
        if not isinstance(v, dict):
            out.append(f"{path} is not an object")
            continue
        out += [f"{path}: no {k}" for k in VALUE if k not in v]
        if "value" in v and not number(v["value"]):
            out.append(f"{path}: value is not a number")
        if "stat" in v and not (isinstance(v["stat"], str) and v["stat"]):
            out.append(f"{path}: stat is not a text")
        if "n" in v and not (isinstance(v["n"], int) and not isinstance(v["n"], bool) and v["n"] > 0):
            out.append(f"{path}: n is not a count above 0")
        if "tolerance" in v and not (v["tolerance"] is None or number(v["tolerance"])):
            out.append(f"{path}: tolerance is neither a number nor null (null: the procedure sets none)")
    if robot_is_lego(robot) and env == "real":
        c = rec["conditions"]
        out += [f"conditions.{k}: a LEGO robot's real record names the battery it ran on (a number, in mV)"
                for k in ("battery_mv_start", "battery_mv_end") if not number(c.get(k))]
    return out


def robot_is_lego(robot: str) -> bool:
    return bool(LEGO.match(robot))


def get(tree, dotted: str):
    for k in dotted.split("."):
        if not isinstance(tree, dict) or k not in tree:
            return None
        tree = tree[k]
    return tree


def merged(raw: dict, env: str) -> dict:
    return merge_variant(raw, env) if env in (raw.get("variants") or {}) else {}


def names_problems(raw: dict, env: str, rec: dict) -> list:
    """Each value a record names is a number of the robot's merged profile in the record's environment."""
    m = merged(raw, env)
    return [f"{p} is not a number of the {env} profile" for p in rec["values"] if not number(get(m, p))]


def kinds(m: dict, prefix: str = ""):
    """(dotted path, kind) of every `provenance` entry of a merged profile; a block's entry `k` names the number `<block>.<k>`."""
    for k, v in m.items():
        if k == "provenance" and isinstance(v, dict):
            for n, kind in v.items():
                yield f"{prefix}{n}", kind
        elif isinstance(v, dict) and k not in ("measured", "why"):
            yield from kinds(v, f"{prefix}{k}.")


def record_problems(raw: dict, recs: dict) -> list:
    """Each `real-measured` or `sim-measured` value of the profile (either environment) has a record naming it in the matching folder.
    recs: {env: [record, ...]} of this robot."""
    out = []
    for env in ENVS:
        for path, kind in kinds(merged(raw, env)):
            for folder, want in KIND_OF.items():
                if kind == want and not any(path in r["values"] for r in recs.get(folder, [])):
                    out.append(f"{path} is {kind} in the {env} profile and no {folder}/ record names it")
    return out


# --- never read at run time ---------------------------------------------------------------------------------------------------
WALK = ("apps/*/src", "libs/*/src", "robots/*/src", "robots/*/sim", "scripts")
SKIP_PARTS = {".venv", "vendor", "node_modules", "__pycache__", "tests", ".git"}
TEXT_SUFFIX = {".py", ".sh", ".toml", ".cfg", ".yml", ".yaml", ".rs", ".mk"}
FOLDER = re.compile(r"calibration/")
# A reader of a record today, each until the step that moves what it reads into a record (RFC-0044 step 5 for the duck's tof) or a
# scanner of the repo's files that never runs with a robot (the profile-source inventory, step 1): named here with its reason.
READERS = {
    "robots/duck/sim/probes/floor_fit.py": "P5's reader of calibration/sim.json, until step 5",
    "scripts/check_profile_sources.py": "the profile-source inventory: scans calibration/*.json for constants that shadow a profile value; a repo check, never run with a robot",
}


def folder_literals(src: str, suffix: str) -> list:
    """The folder literals a file holds: for Python, a string constant that is not a docstring and names `calibration/` (a URL route,
    which starts with `/`, is Mission Control's, not the folder) and a `/ "calibration"` join; for another text file, each line."""
    if suffix != ".py":
        return [l.strip() for l in src.splitlines() if FOLDER.search(l) and not l.lstrip().startswith(("#", "//"))]
    tree = ast.parse(src)
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            if FOLDER.search(n.value) and not n.value.startswith("/"):
                out.append(n.value)
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            for side in (n.left, n.right):
                if isinstance(side, ast.Constant) and side.value == "calibration":
                    out.append("/ 'calibration'")
    return out


def readers(root: Path) -> dict:
    out = {}
    for pat in WALK:
        for d in sorted(root.glob(pat)):
            for f in sorted(d.rglob("*")):
                if not f.is_file() or f.suffix not in TEXT_SUFFIX or SKIP_PARTS & set(f.relative_to(root).parts) or f.name.startswith("test_"):
                    continue
                try:
                    hits = folder_literals(f.read_text(), f.suffix)
                except (UnicodeDecodeError, SyntaxError):
                    continue
                if hits:
                    out[str(f.relative_to(root))] = hits
    return out


# --- the repo's profiles and records -------------------------------------------------------------------------------------------
PROFILES = {p.parent.name: validate_profile(json.loads(p.read_text())) for p in sorted((REPO / "robots").glob("*/profile.json"))}
RECS = records()
by_robot = {r: {env: [rec for rb, e, _, rec in RECS if rb == r and e == env] for env in ENVS} for r in PROFILES}

check("the repo has the five robots' profiles", sorted(PROFILES) == ["duck", "ev3-base", "ev3-spike3r", "ev3-track3r", "nxt-shooterbot"], sorted(PROFILES))

# shape and names, on every record of the repo
for robot, env, f, rec in RECS:
    name = f"{robot}/{env}/{f.name}"
    check(f"shape: {name}", shape_problems(robot, env, f.name, rec) == [], shape_problems(robot, env, f.name, rec))
    check(f"names exist: {name} (each value is a number of the {robot} profile, {env})", names_problems(PROFILES[robot], env, rec) == [],
          names_problems(PROFILES[robot], env, rec))
check("the duck has a sim record (its error-budget terms: the three whose `measured` text holds value, stat, n, procedure and date)",
      len(by_robot["duck"]["sim"]) == 1)

# the kinds have records; and only what the records name is measured
for robot, raw in PROFILES.items():
    check(f"kinds have records: {robot}", record_problems(raw, by_robot[robot]) == [], record_problems(raw, by_robot[robot]))
DUCK_SIM = {"error_budget.terms.plan_loss_m.value", "error_budget.terms.normal_error_m.value", "error_budget.terms.cross_track_m.value"}
duck_measured = {p: k for env in ENVS for p, k in kinds(merged(PROFILES["duck"], env)) if k in KIND_OF.values()}
check("the duck's measured values are the three terms' `value`, `sim-measured`, and no other value is",
      duck_measured == {p: "sim-measured" for p in DUCK_SIM}, duck_measured)
check("the duck's sim record names those three and nothing else",
      by_robot["duck"]["sim"] and set(by_robot["duck"]["sim"][0]["values"]) == DUCK_SIM, [sorted(r["values"]) for r in by_robot["duck"]["sim"]])
others = {r: {p: k for env in ENVS for p, k in kinds(merged(raw, env)) if k in KIND_OF.values()} for r, raw in PROFILES.items() if r != "duck"}
check("no other robot has a measured value (nothing is measured on a real robot, and the LEGO values are the later steps')", all(not v for v in others.values()), others)
check("no robot has a real/ record: nothing has been measured on a real robot", not [(r, f.name) for r, e, f, _ in RECS if e == "real"])
check("the three terms' records agree with the profile: the value, the term's stat and its n",
      all(v["value"] == get(merged(PROFILES["duck"], "sim"), p) and v["stat"] == get(merged(PROFILES["duck"], "sim"), p.removesuffix(".value") + ".stat")
          and v["n"] == get(merged(PROFILES["duck"], "sim"), p.removesuffix(".value") + ".n")
          for r in by_robot["duck"]["sim"] for p, v in r["values"].items()))

# --- the rules, on fixtures (real records: nothing is measured on a real robot, so none is in the repo) -------------------------
GOOD = {"protocol": "nxt-d1-turn", "protocol_rev": 1, "date": "2026-12-22", "by": "operator", "robot": "nxt-shooterbot", "units": ["NXT-1"],
        "conditions": {"battery_mv_start": 8120, "battery_mv_end": 7950}, "raw": "data/nxt-d1-turn-2026-12-22",
        "values": {"locomotion.yaw_max_rad_s": {"value": 1.71, "stat": "median", "n": 10, "tolerance": 0.05}}}
NAME = "2026-12-22-nxt-d1-turn.json"


def problems(rec, robot="nxt-shooterbot", env="real", name=NAME):
    return shape_problems(robot, env, name, rec)


def broken(**edit):
    rec = copy.deepcopy(GOOD)
    for k, v in edit.items():
        if v is None:
            rec.pop(k, None)
        else:
            rec[k] = v
    return rec


check("fixture: a whole real record of a LEGO robot passes", problems(GOOD) == [], problems(GOOD))
for key in TOP:
    check(f"shape: a record without {key} is refused", any(f"no {key}" in p for p in problems(broken(**{key: None}))), problems(broken(**{key: None})))
check("shape: a bad date is refused", any("YYYY" in p for p in problems(broken(date="22/12/2026"))))
check("shape: a record whose `robot` is not its folder's is refused", any("folder" in p for p in problems(GOOD, robot="ev3-base", name=NAME)))
check("shape: a file not named <date>-<protocol>.json is refused", any("named" in p for p in problems(GOOD, name="x.json")))
for field in VALUE:
    rec = copy.deepcopy(GOOD)
    del rec["values"]["locomotion.yaw_max_rad_s"][field]
    check(f"shape: a value without {field} is refused", any(f"no {field}" in p for p in problems(rec)), problems(rec))
for field, bad in (("value", "1.7"), ("stat", 3), ("n", 0), ("n", 2.5), ("tolerance", "5 %")):
    rec = copy.deepcopy(GOOD)
    rec["values"]["locomotion.yaw_max_rad_s"][field] = bad
    check(f"shape: {field} {bad!r} is refused", problems(rec) != [], problems(rec))
rec = copy.deepcopy(GOOD)
rec["values"]["locomotion.yaw_max_rad_s"]["tolerance"] = None
check("shape: a null tolerance is allowed (the procedure sets none)", problems(rec) == [], problems(rec))

# the LEGO battery fields
for k in ("battery_mv_start", "battery_mv_end"):
    rec = copy.deepcopy(GOOD)
    del rec["conditions"][k]
    check(f"LEGO battery: a LEGO robot's real record without {k} is refused", any(k in p for p in problems(rec)), problems(rec))
    for robot in ("nxt-shooterbot", "ev3-base", "ev3-track3r", "ev3-spike3r"):
        r2 = copy.deepcopy(rec)
        r2["robot"] = robot
        check(f"LEGO battery: ... for {robot}", any(k in p for p in problems(r2, robot=robot, name=NAME)), problems(r2, robot=robot))
rec = copy.deepcopy(GOOD)
rec["conditions"]["battery_mv_end"] = "7950"
check("LEGO battery: a battery given as text is refused", any("battery_mv_end" in p for p in problems(rec)))
duck_real = broken(robot="duck", conditions={})
check("LEGO battery: the duck's real record is not asked for the LEGO battery", problems(duck_real, robot="duck") == [], problems(duck_real, robot="duck"))
sim_lego = broken(conditions={})
check("LEGO battery: a sim record names no battery (the simulator has none)", problems(sim_lego, env="sim") == [], problems(sim_lego, env="sim"))
check("LEGO battery: the LEGO robots are the nxt- and ev3- ones, not the duck",
      all(robot_is_lego(r) for r in PROFILES if r != "duck") and not robot_is_lego("duck"))

# names exist, on a fixture profile
FIX = {"variants": {"real": {}, "sim": {"error_budget": {"terms": {"plan_loss_m": {"value": 0.1}}}}}, "locomotion": {"yaw_max_rad_s": 1.85, "label": "x"}}
check("names exist: a value that is a number of the profile passes", names_problems(FIX, "real", GOOD) == [], names_problems(FIX, "real", GOOD))
check("names exist: a value the profile does not have is refused", names_problems(FIX, "real", broken(values={"locomotion.nope": GOOD["values"]["locomotion.yaw_max_rad_s"]})) != [])
check("names exist: a value that is not a number is refused", names_problems(FIX, "real", broken(values={"locomotion.label": GOOD["values"]["locomotion.yaw_max_rad_s"]})) != [])
check("names exist: a record of the sim folder is read against the sim variant", names_problems(FIX, "sim", broken(values={"error_budget.terms.plan_loss_m.value": GOOD["values"]["locomotion.yaw_max_rad_s"]})) == []
      and names_problems(FIX, "real", broken(values={"error_budget.terms.plan_loss_m.value": GOOD["values"]["locomotion.yaw_max_rad_s"]})) != [])

# kinds have records, on a fixture profile
KP = {"locomotion": {"yaw_max_rad_s": 1.85, "measured": "x", "provenance": {"yaw_max_rad_s": "real-measured"}},
      "variants": {"real": {}, "sim": {"localisation": {"odometry": {"scale": 0.9, "measured": "x", "why": "y", "provenance": {"scale": "sim-measured"}}}}}}
SIM_REC = {"values": {"localisation.odometry.scale": {}}}
REAL_REC = {"values": {"locomotion.yaw_max_rad_s": {}}}
check("kinds have records: each measured value with a record in its folder passes", record_problems(KP, {"real": [REAL_REC], "sim": [SIM_REC]}) == [])
check("kinds have records: a real-measured value with no record is refused", any("yaw_max_rad_s" in p for p in record_problems(KP, {"sim": [SIM_REC]})))
check("kinds have records: a sim-measured value with no record is refused", any("odometry.scale" in p for p in record_problems(KP, {"real": [REAL_REC]})))
check("kinds have records: a real-measured value whose record is in sim/ is refused", record_problems(KP, {"sim": [SIM_REC, REAL_REC]}) != [])
check("kinds have records: a value of another kind needs none", record_problems({"locomotion": {"cruise_mps": 0.3, "measured": "x", "provenance": {"cruise_mps": "assumed"}}}, {}) == [])

# never read at run time: the repo
found = readers(REPO)
check("never read at run time: no file under apps/*/src, libs/*/src, robots/*/src, robots/*/sim or scripts names a calibration/ folder file, but the listed readers",
      sorted(set(found) - set(READERS)) == [], sorted(set(found) - set(READERS)))
check("... and each listed reader still reads it (a reader moved or removed leaves the list: delete its line)", sorted(set(READERS) - set(found)) == [],
      sorted(set(READERS) - set(found)))
check("Mission Control's /calibration routes and calibration.py are not matched", not [f for f in found if f.startswith("apps/mission-control/")], sorted(found))

# the scanner, on fixtures
check("scanner: a Path join of a folder literal is found", folder_literals('p = Path("robots/duck/calibration/sim/x.json")', ".py") != [])
check("scanner: a `/ \"calibration\"` join is found", folder_literals('p = root / "calibration" / "sim.json"', ".py") != [])
check("scanner: a docstring that names the folder is not a read", folder_literals('"""the table (calibration/sim.json)"""\nx = 1', ".py") == []
      and folder_literals('def f():\n    """calibration/sim.json"""\n', ".py") == [])
check("scanner: a URL route is not the folder", folder_literals('route("POST", "/robots/{id}/calibration/keep")', ".py") == []
      and folder_literals('x = f"/robots/{i}/calibration/cancel"', ".py") == [])
check("scanner: a comment is not a read", folder_literals("x = 1  # see calibration/sim.json\n", ".py") == [])
check("scanner: another text file's line is found, a comment line not", folder_literals("cp robots/duck/calibration/sim.json .\n", ".sh") != []
      and folder_literals("# robots/duck/calibration/sim.json\n", ".sh") == [])

check.done()
