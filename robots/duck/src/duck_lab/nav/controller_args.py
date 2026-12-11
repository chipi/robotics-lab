"""The navigator's own command-line options for the local controller (RFC-0025 section 3.7): `--local-controller learned --model PATH`,
which the runner hands on, and `--lateral` (the learned controller's own sideways command reaches the walker) and `--floor` (its forward
command is never under the walker's slowest speed) and `--pivot` (a turn on the spot passes to the walker whole, its hold as well as its kick),
all off by default. The runner has its own copy of these (outpost_runner.remote); the navigator never imports the runner."""

from pathlib import Path


def add_args(ap) -> None:
    ap.add_argument("--local-controller", choices=("rules", "learned"), default=None,
                    help="rules (the profile's rules@1, the default) or learned (an ONNX model, with --model); the simulator only")
    ap.add_argument("--model", type=Path, metavar="PATH", default=None, help="the ONNX model of --local-controller learned")
    ap.add_argument("--model-rate", type=int, choices=(50, 10), default=None, metavar="HZ",
                    help="the rate the model was trained at, 50 (Mjlab-Nav-MicroDuck) or 10 (Mjlab-Nav-Deploy-MicroDuck); read only when the model has no "
                         "ONNX metadata and no <model>.onnx.json beside it, and refused if it disagrees with them")
    ap.add_argument("--lateral", action="store_true",
                    help="with --local-controller learned: the model's own sideways command (at most 0.12 m/s) reaches the walker; off, it is dropped as before")
    ap.add_argument("--floor", action="store_true",
                    help="with --local-controller learned: a forward command the model leaves between 0 and the walker's slowest speed (the walker stands still "
                         "under it) is sent as that speed; off, it is sent as it is")
    ap.add_argument("--pivot", action="store_true",
                    help="with --local-controller learned: a turn on the spot (forward 0 or less, a turn asked) passes to the walker as the follower "
                         "sent it, its hold as well as its kick; off, only the kick passes and the hold goes to the model")


def setting(args, ap) -> dict | None:
    """{"name": "learned", "model": path[, "model_rate": 50|10][, "lateral": True][, "floor": True][, "pivot": True]} for the options, None for the profile's own; a usage error (exit 2) for a model with no
    learned controller, a learned one with no model or one that is not a file, or for the real duck's variant."""
    if args.local_controller != "learned":
        if args.model is not None or args.model_rate is not None or args.lateral or args.floor or args.pivot:
            ap.error("--model, --model-rate, --lateral, --floor and --pivot belong to --local-controller learned")
        return None
    if args.model is None:
        ap.error("--local-controller learned needs --model PATH")
    if not args.model.is_file():
        ap.error(f"--model {args.model}: not a file")
    if getattr(args, "variant", "sim") == "real":
        ap.error("--local-controller learned is the simulator's for now: the real duck refuses it (RFC-0025 R8)")
    return {"name": "learned", "model": str(args.model), **({"model_rate": args.model_rate} if args.model_rate else {}),
            **({"lateral": True} if args.lateral else {}), **({"floor": True} if args.floor else {}),
            **({"pivot": True} if args.pivot else {})}
