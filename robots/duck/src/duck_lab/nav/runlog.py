"""The duck's navigator run as an Observatory run (ADR-0014, RFC-0008 step 0): navcore's robot-neutral `RunLog` with the duck's robot record,
its signals (the IMU, the navigator's values, the joints' measured and commanded values, the body) and its writer's name (RFC-0038 step 9c).
The writing, the holding in time order, the sessions and the failure rule are navcore.runlog's; the run file is the one the duck's own
`RunLog` wrote before the move.
"""

import sys
from pathlib import Path

from runfile.adapters.duck import ROBOT
from runfile.catalog import data_from_env
from runfile.mcapio import WriterBusy

from duck_lab.joints import JOINTS
from navcore import runlog as core
from navcore.runlog import HOLD_S, NOWHERE  # noqa: F401 - re-exported: the names the duck's tests and probes read here

# The robot's named values (ADR-0013's generic signals; ADR-0014): the IMU per state sample, and what the navigator decides on as it last
# had it, in the same sample; the measured joint angles (ADR-0016), in robotd's order (duck_lab.joints; the plugins read it there), so a
# run can be drawn with the robot's own model, moving as it moved; and the body beside them (phase 5 item 3): per joint the commanded
# angle, velocity and current, robot-wide the loop, safety and health.
SIGNALS = core.declared_signals(JOINTS)
WRITER = {"program": "duck-lab", "version": "0.1.0"}


class RunLog(core.RunLog):
    def __init__(self, data: Path, scene: str, name: str, kind: str, out_dir: Path | None = None, evaluation: bool = False,
                 started_at_ns: int | None = None, goal_run: dict | None = None):
        """Opens the run `duck/<scene>/<name>` in the data folder (WriterBusy if it exists or has a writer, ValueError for a key
        that is not one). `out_dir` is the navigator's own output folder (its results.json says the run was an evaluation's);
        `evaluation`: every goal starts on a reset simulator, with its own map, so each has its epoch."""
        super().__init__(data, dict(ROBOT), scene, name, kind, SIGNALS, WRITER, out_dir, evaluation, started_at_ns, goal_run)


def add_args(ap) -> None:
    ap.add_argument("--miniview-data", type=Path, default=None,
                    help="the lab's data folder: the run is written there as a miniview run (format 2) while it runs; "
                         "default $OBSERVATORY_DATA, else only ticks.jsonl is written")
    ap.add_argument("--scene", default="apartment", help="the miniview run's scene (default apartment)")
    ap.add_argument("--run", help="the miniview run's name (default: the output folder's name)")


def open_from_args(args, default_name: str, kind: str, out_dir: Path | None, evaluation: bool = False) -> RunLog | None:
    """The run log the command line asks for, or None (no data folder given); a run that exists is an exit, not an overwrite."""
    data = args.miniview_data or data_from_env()        # never the installation file's: the navigator does not read it (decision i)
    if data is None:
        print("no miniview data folder (--miniview-data or OBSERVATORY_DATA): only ticks.jsonl is written", file=sys.stderr)
        return None
    try:
        rl = RunLog(data, args.scene, args.run or default_name, kind, out_dir, evaluation)
    except (WriterBusy, ValueError) as e:
        raise SystemExit(f"cannot write the miniview run: {e}") from None
    print(f"Observatory run {rl.key} -> {rl.dir}", file=sys.stderr)
    return rl
