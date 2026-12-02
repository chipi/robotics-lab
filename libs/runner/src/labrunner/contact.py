"""A run's contact by MuJoCo's collision on the recorded pose (ADR-0029): the robot's checker (its simulator folder's
contacts.py) run with the host's MuJoCo python (Pollen's venv; no venv of ours has MuJoCo) on the run's truth.jsonl and
scene.xml. A run it could not check has no verdict; a host or robot with no checker judges contact by the footprint circle
(labrunner.judge, contact_by "circle")."""

import json
import subprocess
from pathlib import Path

from labrunner import robots

CHECKER = "contacts.py"
TIMEOUT_S = 600          # about 1 s for a 1,600-sample challenge run (2026-12-02); an explore run has up to 6,000


def checker(host) -> list | None:
    """The checker's command on this host for the selected robot, else None (the circle judges contact)."""
    rl = getattr(host, "microduck_rl", None)       # a duck simulator host's Pollen checkout; the NXT's has none
    try:
        sim = robots.sim_dir()
    except SystemExit:
        return None
    if rl is None:
        return None
    py, script = Path(rl) / ".venv" / "bin" / "python", sim / CHECKER
    return [str(py), str(script)] if py.exists() and script.exists() else None


def unchecked(verdict: dict, why: str) -> dict:
    return {**verdict, "pass": None, "no_verdict": verdict.get("no_verdict") or f"contact_unchecked: {why}",
            "contact": {"by": "mujoco", "checked": False, "why": why}}


def judged(verdict: dict, cmd: list, run_out: Path) -> dict:
    """The verdict with the run's contact put in: a contact fails it ("contact at T s", as the judge's invariants read)."""
    try:
        p = subprocess.run([*cmd, str(run_out), "--json"], capture_output=True, text=True, timeout=TIMEOUT_S)
        if p.returncode:
            return unchecked(verdict, f"the checker ended {p.returncode}: {(p.stderr.strip().splitlines() or [''])[-1]}")
        o = json.loads(p.stdout)[0]
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as e:
        return unchecked(verdict, f"{type(e).__name__}: {e}")
    if o.get("joints") != "recorded":
        return unchecked(verdict, f"joints {o.get('joints')}")
    c = o["contacts"]
    contact = {"by": "mujoco", "checked": True, "samples": o["samples"], "posed": o["posed"],
               "contact_samples": len({e["t"] for e in c}), "gap_m": {k: v["gap_m"] for k, v in sorted(o["gaps"].items())}}
    if not c:
        return {**verdict, "contact": contact}
    deep = max(c, key=lambda e: e["depth_m"])
    contact.update(first_t=c[0]["t"], deepest_m=deep["depth_m"], obstacle=deep["obstacle"], part=deep["part"])
    why = f"contact at {c[0]['t']} s: {deep['part']} into {deep['obstacle']}, {deep['depth_m'] * 1000:.1f} mm deep (MuJoCo)"
    return {**verdict, "pass": False if verdict.get("pass") is not None else None, "failed": verdict.get("failed", []) + [why],
            "contact": contact}
