"""A run's contact (ADR-0029), from the best source the host has:

1. the simulator's own touches (Pollen's body server with robotics-lab's touches patch): every 5 ms physics step's
   penetration of a duck geom into an obstacle, polled with each truth sample (simhost.truth.Sampler.touching);
2. else MuJoCo's collision on the recorded pose (the robot's checker, its simulator folder's contacts.py, run with the host's
   MuJoCo python on the run's truth.jsonl and scene.xml), which misses a touch between two 20 Hz samples;
3. else, on a host with no physics of the duck (the NXT's, no Pollen checkout), the footprint circle (labrunner.judge,
   contact_by "circle"): the NXT's body is that circle.

A duck host with neither 1 nor 2 gives no verdict, as does a check that failed: the same run is never judged one way here and
another way on another host. With 1, the checker still runs for the gaps and the (trunk, body) pairs a proximity alert is placed
from, and its contacts are recorded beside the simulator's (`repose`), deciding nothing."""

import json
import subprocess
from pathlib import Path

from labrunner import robots

CHECKER = "contacts.py"
TIMEOUT_S = 600          # about 1 s for a 1,600-sample challenge run (2026-12-02); an explore run has up to 6,000


def circle_host(host) -> bool:
    """A host whose only body model is the footprint circle: no Pollen checkout (the NXT's)."""
    return getattr(host, "microduck_rl", None) is None


def checker(host, obstacles: list | None = None) -> list | None:
    """The checker's command on this host for the selected robot, else None."""
    rl = getattr(host, "microduck_rl", None)
    try:
        sim = robots.sim_dir()
    except SystemExit:
        return None
    if rl is None:
        return None
    py, script = Path(rl) / ".venv" / "bin" / "python", sim / CHECKER
    if not (py.exists() and script.exists()):
        return None
    return [str(py), str(script)] + (["--obstacles", ",".join(sorted(obstacles))] if obstacles else [])


def unchecked(verdict: dict, why: str, by: str = "mujoco") -> dict:
    return {**verdict, "pass": None, "no_verdict": verdict.get("no_verdict") or f"contact_unchecked: {why}",
            "contact": {"by": by, "checked": False, "why": why}}


def failed(verdict: dict, why: str) -> dict:
    return {**verdict, "pass": False if verdict.get("pass") is not None else None, "failed": verdict.get("failed", []) + [why]}


def from_touches(verdict: dict, touches: list, obstacles: set, floor_samples: int) -> dict:
    """The verdict by the simulator's touches: each {t (run seconds), sample_t (the truth sample that took it), part, other,
    depth_m, steps}; those into an obstacle fail it. floor_samples: the samples with a foot on a floor; none at all means the
    op answered but reported nothing (the duck always stands on something), so no verdict."""
    if not floor_samples:
        return unchecked(verdict, "the simulator reported no floor touch in the whole run: its touches op is not live", by="simulator")
    hits = [x for x in touches if x["other"] in obstacles]
    contact = {"by": "simulator", "checked": True, "contact_samples": len({x["sample_t"] for x in hits}), "floor_samples": floor_samples}
    if not hits:
        return {**verdict, "contact": contact}
    first, deep = min(hits, key=lambda x: x["t"]), max(hits, key=lambda x: x["depth_m"])
    contact.update(first_t=first["t"], deepest_m=deep["depth_m"], obstacle=deep["other"], part=deep["part"])
    why = (f"contact at {first['t']} s: {deep['part']} into {deep['other']}, {deep['depth_m'] * 1000:.1f} mm deep "
           f"(the simulator, in {contact['contact_samples']} samples of 50 ms)")
    return {**failed(verdict, why), "contact": contact}


def judged(verdict: dict, cmd: list, run_out: Path, decide: bool = True) -> dict:
    """The checker's reading put in. decide: a contact fails the run ("contact at T s", as the judge's invariants read) and a
    failed check leaves it without a verdict; else (the simulator's touches decided) it is recorded as `contact.repose`."""
    try:
        p = subprocess.run([*cmd, str(run_out), "--json"], capture_output=True, text=True, timeout=TIMEOUT_S)
        if p.returncode:
            raise ValueError(f"the checker ended {p.returncode}: {(p.stderr.strip().splitlines() or [''])[-1]}")
        o = json.loads(p.stdout)[0]
        if o.get("joints") != "recorded":
            raise ValueError(f"joints {o.get('joints')}")
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as e:
        why = str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"
        if decide:
            return unchecked(verdict, why)
        return {**verdict, "contact": {**verdict["contact"], "repose": {"checked": False, "why": why}}}
    c = o["contacts"]
    reading = {"checked": True, "samples": o["samples"], "posed": o["posed"], "contact_samples": len({e["t"] for e in c}),
               "gap_m": {k: v["gap_m"] for k, v in sorted(o["gaps"].items())}, "pairs": o.get("pairs", [])}
    if c:
        deep = max(c, key=lambda e: e["depth_m"])
        reading.update(first_t=c[0]["t"], deepest_m=deep["depth_m"], obstacle=deep["obstacle"], part=deep["part"])
    if not decide:
        return {**verdict, "contact": {**verdict["contact"], "repose": reading}}
    contact = {"by": "mujoco", **reading}
    if not c:
        return {**verdict, "contact": contact}
    why = f"contact at {c[0]['t']} s: {contact['part']} into {contact['obstacle']}, {contact['deepest_m'] * 1000:.1f} mm deep (MuJoCo)"
    return {**failed(verdict, why), "contact": contact}
