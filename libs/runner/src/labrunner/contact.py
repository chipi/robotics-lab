"""A run's contact (ADR-0029), judged from the source its host kind has (simhost.contacts, RFC-0028 step 3). The kind says which source
the host has, its name and time resolution (`by`, `step_s`, both recorded in the result's `contact`), and how the checker is run; what
a source's reading does to a verdict is here:

1. "simulator": the simulator's own touches (Pollen's body server with robotics-lab's touches patch): every 5 ms physics step's
   penetration of a duck geom into an obstacle, polled with each truth sample (simhost.contactsource.Source.poll);
2. "mujoco": MuJoCo's collision on the recorded pose (the robot's checker, its simulator folder's contacts.py, run with the host's
   MuJoCo python on the run's truth.jsonl and scene.xml), which misses a touch between two 20 Hz samples;
3. "circle": on a host with no physics of the duck (the NXT's), the footprint circle (labrunner.judge, contact_by "circle"): the
   NXT's body is that circle.

A host with no source (the duck's with neither 1 nor 2) gives no verdict, as does a check that failed: the same run is never judged
one way here and another way on another host. With 1, the checker still runs for the gaps and the (trunk, body) pairs a proximity
alert is placed from, and its contacts are recorded beside the simulator's (`repose`), deciding nothing."""

import json
import subprocess
from pathlib import Path

from labrunner import robots

CHECKER = "contacts.py"
TIMEOUT_S = 600          # about 1 s for a 1,600-sample challenge run (2026-12-02); an explore run has up to 6,000


def checker_script() -> Path | None:
    """The selected robot's checker, its simulator folder's contacts.py: what the host kind is given to run, since it knows no robot."""
    try:
        return robots.sim_dir() / CHECKER
    except SystemExit:
        return None


def unchecked(verdict: dict, why: str, by: str = "mujoco", step_s: float | None = None) -> dict:
    """The run without a verdict for its contact. `step_s`: the source's time resolution, when the host has a source (none has not)."""
    return {**verdict, "pass": None, "no_verdict": verdict.get("no_verdict") or f"contact_unchecked: {why}",
            "contact": {"by": by, **({} if step_s is None else {"step_s": step_s}), "checked": False, "why": why}}


def failed(verdict: dict, why: str) -> dict:
    return {**verdict, "pass": False if verdict.get("pass") is not None else None, "failed": verdict.get("failed", []) + [why]}


def touch_said(first: dict, deep: dict) -> str:
    """The first touch (its time, part, obstacle, depth), and the deepest apart when it is another touch: a verdict that named the deepest's
    part at the first's time would mix two touches. A touch is {t, part, obstacle or other, depth_m}."""
    def one(x):
        return f"{x['part']} into {x.get('obstacle') or x['other']}, {x['depth_m'] * 1000:.1f} mm"
    if first is deep:
        return f"contact at {first['t']} s: {one(first)} deep"
    return f"contact at {first['t']} s: {one(first)} deep; deepest {one(deep)} at {deep['t']} s"


def from_touches(verdict: dict, touches: list, obstacles: set, floor_samples: int, step_s: float) -> dict:
    """The verdict by the simulator's touches: each {t (run seconds), sample_t (the truth sample that took it), part, other,
    depth_m, steps}; those into an obstacle fail it. floor_samples: the samples with a foot on a floor; none at all means the
    op answered but reported nothing (the duck always stands on something), so no verdict. step_s: the source's, recorded."""
    if not floor_samples:
        return unchecked(verdict, "the simulator reported no floor touch in the whole run: its touches op is not live", by="simulator",
                         step_s=step_s)
    hits = [x for x in touches if x["other"] in obstacles]
    contact = {"by": "simulator", "step_s": step_s, "checked": True, "contact_samples": len({x["sample_t"] for x in hits}),
               "floor_samples": floor_samples}
    if not hits:
        return {**verdict, "contact": contact}
    first, deep = min(hits, key=lambda x: x["t"]), max(hits, key=lambda x: x["depth_m"])
    contact.update(first_t=first["t"], first_part=first["part"], first_obstacle=first["other"], first_depth_m=first["depth_m"],
                   deepest_m=deep["depth_m"], deepest_t=deep["t"], obstacle=deep["other"], part=deep["part"])
    why = f"{touch_said(first, deep)} (the simulator, in {contact['contact_samples']} samples of 50 ms)"
    return {**failed(verdict, why), "contact": contact}


def judged(verdict: dict, cmd: list, run_out: Path, decide: bool = True, step_s: float | None = None) -> dict:
    """The checker's reading put in. decide: a contact fails the run ("contact at T s", as the judge's invariants read) and a
    failed check leaves it without a verdict; else (the simulator's touches decided) it is recorded as `contact.repose`. step_s: the
    source's, recorded when the checker decides."""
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
            return unchecked(verdict, why, step_s=step_s)
        return {**verdict, "contact": {**verdict["contact"], "repose": {"checked": False, "why": why}}}
    c = o["contacts"]
    reading = {"checked": True, "samples": o["samples"], "posed": o["posed"], "contact_samples": len({e["t"] for e in c}),
               "gap_m": {k: v["gap_m"] for k, v in sorted(o["gaps"].items())}, "pairs": o.get("pairs", [])}
    if c:
        deep = max(c, key=lambda e: e["depth_m"])
        reading.update(first_t=c[0]["t"], first_part=c[0]["part"], first_obstacle=c[0]["obstacle"], first_depth_m=c[0]["depth_m"],
                       deepest_m=deep["depth_m"], deepest_t=deep["t"], obstacle=deep["obstacle"], part=deep["part"])
    if not decide:
        return {**verdict, "contact": {**verdict["contact"], "repose": reading}}
    contact = {"by": "mujoco", **({} if step_s is None else {"step_s": step_s}), **reading}
    if not c:
        return {**verdict, "contact": contact}
    why = f"{touch_said(c[0], deep)} (MuJoCo)"
    return {**failed(verdict, why), "contact": contact}


def by_source(verdict: dict, source, run_out: Path, obstacles: set) -> dict:
    """The run's verdict with its contact judged from the host kind's source (simhost.contacts; None: the host has none). The source
    says what it is (`by`) and its resolution (`step_s`), and the result's `contact` records both."""
    if source is None:
        return unchecked(verdict, "this host's kind gave no contact source (the duck's needs the simulator's touches or the checker: scripts/host-setup)", by="none")
    if source.by == "simulator":
        verdict = from_touches(verdict, source.touches, obstacles, source.floor_samples, source.step_s)
        return judged(verdict, source.command, run_out, decide=False) if source.command else verdict
    if source.by == "mujoco":
        return judged(verdict, source.command, run_out, step_s=source.step_s)
    if source.by == "circle":
        return {**verdict, "contact": {"by": "circle", "step_s": source.step_s}}
    raise ValueError(f"a contact source named {source.by!r}: simulator, mujoco or circle")
