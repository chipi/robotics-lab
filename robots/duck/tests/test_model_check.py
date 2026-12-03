"""The model check (ADR-0028 decisions 2, 3 and 6; RFC-0033 gap 2): a learned model declares its robot and layer, a sidecar vouches for one
file, the profile names the one model a run may load, and a real profile cannot name one. Hand-written ONNX, no simulator.
Run: cd robots/duck && uv run python tests/test_model_check.py"""

import atexit
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from handonnx import write_onnx  # noqa: E402

from duck_lab import plugins  # noqa: E402
from duck_lab.plugins.learned import Learned  # noqa: E402
from duck_lab.profile import load  # noqa: E402
from runfile.profile import FormatError, Profile, merge_variant, validate_profile  # noqa: E402

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


def refused(fn, *words):
    try:
        fn()
    except (ValueError, LookupError) as e:
        return all(w in str(e) for w in words), str(e)
    return False, "not refused"


tmp = Path(tempfile.mkdtemp(prefix="model-check-"))
atexit.register(shutil.rmtree, tmp, True)
SIM = load("sim")
RAW = json.loads(Path(SIM.meta["path"]).read_text())
ZEROS = [0.0] * (1343 * 3)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def naming(digest, where="sim"):
    """The duck's profile with the sim variant (or the base, where="base") naming learned@<digest[:8]> and its full sha256."""
    raw = json.loads(json.dumps(RAW))
    plugs = {**raw["plugins"], "local_controller": f"learned@{digest[:8]}"}
    if where == "base":
        raw["plugins"], raw["models"] = plugs, {"local_controller": {"sha256": digest}}
    else:
        raw["variants"]["sim"].update({"plugins": plugs, "models": {"local_controller": {"sha256": digest}}})
    return raw


def sim_profile(raw):
    return Profile(merge_variant(validate_profile(raw), "sim"), "sim")


# ---- the profile -----------------------------------------------------------------------------------------------------------------
good = write_onnx(tmp / "good.onnx", ZEROS, [0.0, 0.0, 0.0])
other = write_onnx(tmp / "other.onnx", ZEROS, [0.1, 0.0, 0.0])
G, O = sha(good), sha(other)
ok = True
try:
    validate_profile(naming(G))
except FormatError as e:
    ok = str(e)
check("a sim variant may name learned@<sha8> with its full sha256 in models", ok is True, ok)
bare = naming(G)
del bare["variants"]["sim"]["models"]
check("must fail: learned@<sha8> without models.local_controller.sha256 is refused",
      *refused(lambda: validate_profile(bare), "models.local_controller.sha256"))
wrong = naming(G)
wrong["variants"]["sim"]["models"]["local_controller"]["sha256"] = O
check("must fail: a sha256 whose first 8 are not the plugin's name is refused", *refused(lambda: validate_profile(wrong), "learned@"))
short = naming(G)
short["variants"]["sim"]["models"]["local_controller"]["sha256"] = G[:32]
check("must fail: a sha256 that is not 64 hex is refused", *refused(lambda: validate_profile(short), "64"))
check("must fail: a learned controller in the base profile reaches the real variant and is refused (ADR-0028 decision 6)",
      *refused(lambda: validate_profile(naming(G, "base")), "variants.real", "decision 6"))

# ---- the loader ------------------------------------------------------------------------------------------------------------------
undeclared = write_onnx(tmp / "undeclared.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
check("must fail: a model that declares no robot and layer is refused, saying how to declare it (decision 3)",
      *refused(lambda: Learned(SIM, undeclared, model_rate=10), "robot and layer", "duck-model declare"))
nxt = write_onnx(tmp / "nxt.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
Path(str(nxt) + ".json").write_text(json.dumps({"robot": "nxt", "layer": "local_controller"}))
check("must fail: a model declared for another robot is refused", *refused(lambda: Learned(SIM, nxt, model_rate=10), "'nxt'", "'duck'"))
layer = write_onnx(tmp / "layer.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
Path(str(layer) + ".json").write_text(json.dumps({"robot": "duck", "layer": "locomotion"}))
check("must fail: a model declared for another layer is refused", *refused(lambda: Learned(SIM, layer, model_rate=10), "'locomotion'"))
meta = write_onnx(tmp / "meta.onnx", ZEROS, [0.0, 0.0, 0.0], meta={"task": "t", "policy_step_s": "0.1", "lateral_limit": "0.0",
                                                                 "obs_layout": "nav-1343-v1"})
m = Learned(SIM, meta)
check("a declaration in the ONNX metadata is enough, and the run's record carries it",
      m.describe()["model"]["robot"] == "duck" and m.describe()["model"]["layer"] == "local_controller"
      and m.describe()["model"]["declared_by"] == "metadata", m.describe()["model"])
vouched = write_onnx(tmp / "vouched.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
side = Path(str(vouched) + ".json")
side.write_text(json.dumps({"robot": "duck", "layer": "local_controller", "sha256": sha(vouched)}))
check("a sidecar that names this file's sha256 loads", Learned(SIM, vouched, model_rate=10).sha256 == sha(vouched))
side.write_text(json.dumps({"robot": "duck", "layer": "local_controller", "sha256": O}))
check("must fail: a sidecar that names another sha256 is refused: the model was replaced under it",
      *refused(lambda: Learned(SIM, vouched, model_rate=10), "replaced"))

named = sim_profile(naming(G))
check("the profile's model loads", Learned(named, good, model_rate=10).sha256 == G)
check("must fail: a model other than the profile's is refused (decision 2)",
      *refused(lambda: Learned(named, other, model_rate=10), O[:8], G[:8], "refuses another model"))
check("a profile that names rules@1 still takes a candidate in the simulator (it is evaluated there, its sha256 recorded)",
      Learned(SIM, other, model_rate=10).sha256 == O)
check("must fail: a profile that names a learned model and a run that gives none is refused, naming --model",
      *refused(lambda: plugins.local_controller(named), f"learned@{G[:8]}", "--model"))
via = plugins.local_controller(named, {"name": "learned", "model": str(good), "model_rate": 10})
check("... and with its file the run loads it through the plugin seam", via.sha256 == G and via.ident.startswith(f"learned@{G[:8]}"), via.ident)

# ---- duck-model: the declaration and the profile's entries, from the file ------------------------------------------------------
import contextlib  # noqa: E402
import io  # noqa: E402

from duck_lab import model_cli  # noqa: E402

fresh = write_onnx(tmp / "fresh.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
Path(str(fresh) + ".json").write_text(json.dumps({"policy_step_s": 0.1, "lateral_limit": 0.0}))
model_cli.main(["declare", str(fresh)])
side = json.loads(Path(str(fresh) + ".json").read_text())
check("duck-model declare writes robot, layer and sha256, and keeps the rate keys",
      side == {"policy_step_s": 0.1, "lateral_limit": 0.0, "robot": "duck", "layer": "local_controller", "sha256": sha(fresh)}, side)
check("... and the declared model loads", Learned(SIM, fresh).declared["source"] == "sidecar")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    model_cli.main(["name", str(fresh)])
entries = json.loads(out.getvalue())
raw = json.loads(json.dumps(RAW))
raw["variants"]["sim"].update({"plugins": {**raw["plugins"], **entries["plugins"]}, "models": entries["models"]})
check("duck-model name prints entries a profile validates with, and that profile loads this file",
      Learned(sim_profile(raw), fresh).sha256 == sha(fresh), entries)

print()
print("MODEL CHECK " + ("PASS" if not failures else f"FAIL ({len(failures)}): " + "; ".join(failures)))
sys.exit(1 if failures else 0)
