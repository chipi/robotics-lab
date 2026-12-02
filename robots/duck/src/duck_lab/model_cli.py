"""duck-model: a learned model's declaration and its name in a profile (ADR-0028 decisions 2 and 3).

    duck-model declare MODEL.onnx [--robot duck] [--layer local_controller]
        writes (or updates) the sidecar MODEL.onnx.json with the robot, the layer and the file's sha256; the rate keys a sidecar
        already holds stay. A model the trainer exported with its robot and layer in its metadata needs none.
    duck-model name MODEL.onnx
        prints the profile's two entries that make a run load this file and no other: plugins.local_controller and models."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from duck_lab.plugins.learned import LAYER


def declare(model: Path, robot: str, layer: str) -> dict:
    sidecar = Path(str(model) + ".json")
    side = json.loads(sidecar.read_text()) if sidecar.is_file() else {}
    if not isinstance(side, dict):
        raise SystemExit(f"duck-model: {sidecar} is not a JSON object")
    side.update(robot=robot, layer=layer, sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    sidecar.write_text(json.dumps(side, indent=2) + "\n")
    return side


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="duck-model", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("declare", help="write the model's sidecar: robot, layer, sha256")
    d.add_argument("model", type=Path)
    d.add_argument("--robot", default="duck")
    d.add_argument("--layer", default=LAYER)
    n = sub.add_parser("name", help="print the profile entries that name this model")
    n.add_argument("model", type=Path)
    a = ap.parse_args(argv)
    if not a.model.is_file():
        ap.error(f"{a.model}: no such file")
    if a.cmd == "declare":
        print(json.dumps(declare(a.model, a.robot, a.layer), indent=2))
    else:
        digest = hashlib.sha256(a.model.read_bytes()).hexdigest()
        print(json.dumps({"plugins": {"local_controller": f"learned@{digest[:8]}"}, "models": {"local_controller": {"sha256": digest}}},
                         indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
