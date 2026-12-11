"""A run's contact (ADR-0029), evaluated from the source its host kind has (outpost_host.contacts, RFC-0028 step 3). The kind says which source
the host has, its name and time resolution (`by`, `step_s`, both recorded in the result's `contact`), and how the checker is run; what
a source's reading does to a verdict is here:

1. "simulator": the simulator's own touches (Pollen's body server with robotics-lab's touches patch): every 5 ms physics step's
   penetration of a duck geom into an obstacle, polled with each truth sample (outpost_host.contactsource.Source.poll);
2. "mujoco": MuJoCo's collision on the recorded pose (the robot's checker, its simulator folder's contacts.py, run with the host's
   MuJoCo python on the run's truth.jsonl and scene.xml), which misses a touch between two 20 Hz samples;
3. "circle": on a host with no physics of the duck (the NXT's), the footprint circle (outpost_runner.evaluator, contact_by "circle"): the
   NXT's body is that circle.

A host with no source (the duck's with neither 1 nor 2) gives no verdict, as does a check that failed: the same run is never evaluated
one way here and another way on another host. With 1, the checker still runs for the gaps and the (trunk, body) pairs a proximity
alert is placed from, and its contacts are recorded beside the simulator's (`repose`), deciding nothing."""

import json
import subprocess
from pathlib import Path

from outpost_runner import robots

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


def from_touches(verdict: dict, touches: list, obstacles: set, floor_samples: int, step_s: float, listed: list | None = None) -> dict:
    """The verdict by the simulator's touches: each {t (the truth sampler's clock, seconds), sample_t (the truth sample that took it), part, other,
    depth_m, steps}; those into an obstacle fail it. floor_samples: the samples with a foot on a floor; none at all means the
    op answered but reported nothing (the duck always stands on something), so no verdict. step_s: the source's, recorded.
    `listed`: filled with the touches into an obstacle as {t, part, obstacle, depth_m, pos?, deep_pos?} for the replay (`replay`), the
    points from a body server with the v2 patch (ADR-0033); the verdict is the same."""
    if not floor_samples:
        return unchecked(verdict, "the simulator reported no floor touch in the whole run: its touches op is not live", by="simulator",
                         step_s=step_s)
    hits = [x for x in touches if x["other"] in obstacles]
    if listed is not None:
        listed.extend({"t": x["t"], "part": x["part"], "obstacle": x["other"], "depth_m": x["depth_m"],
                       **({"pos": x["first_pos"]} if x.get("first_pos") else {}), **({"deep_pos": x["deep_pos"]} if x.get("deep_pos") else {})}
                      for x in hits)
    contact = {"by": "simulator", "step_s": step_s, "checked": True, "contact_samples": len({x["sample_t"] for x in hits}),
               "floor_samples": floor_samples}
    if not hits:
        return {**verdict, "contact": contact}
    first, deep = min(hits, key=lambda x: x["t"]), max(hits, key=lambda x: x["depth_m"])
    contact.update(first_t=first["t"], first_part=first["part"], first_obstacle=first["other"], first_depth_m=first["depth_m"],
                   deepest_m=deep["depth_m"], deepest_t=deep["t"], obstacle=deep["other"], part=deep["part"])
    why = f"{touch_said(first, deep)} (the simulator, in {contact['contact_samples']} samples of 50 ms)"
    return {**failed(verdict, why), "contact": contact}


def evaluated(verdict: dict, cmd: list, run_out: Path, decide: bool = True, step_s: float | None = None, listed: list | None = None) -> dict:
    """The checker's reading put in. decide: a contact fails the run ("contact at T s", as the evaluator's invariants read) and a
    failed check leaves it without a verdict; else (the simulator's touches decided) it is recorded as `contact.repose`. step_s: the
    source's, recorded when the checker decides. `listed`: as in from_touches, filled with its contacts when it decides."""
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
    if listed is not None:
        listed.extend({k: e[k] for k in ("t", "part", "obstacle", "depth_m", "pos") if k in e} for e in c)
    contact = {"by": "mujoco", **({} if step_s is None else {"step_s": step_s}), **reading}
    if not c:
        return {**verdict, "contact": contact}
    why = f"{touch_said(c[0], deep)} (MuJoCo)"
    return {**failed(verdict, why), "contact": contact}


def by_source(verdict: dict, source, run_out: Path, obstacles: set, listed: list | None = None) -> dict:
    """The run's verdict with its contact evaluated from the host kind's source (outpost_host.contacts; None: the host has none). The source
    says what it is (`by`) and its resolution (`step_s`), and the result's `contact` records both. `listed`: the touches that decided it, for `replay`."""
    if source is None:
        return unchecked(verdict, "this host's kind gave no contact source (the duck's needs the simulator's touches or the checker: scripts/host-setup)", by="none")
    if source.by == "simulator":
        verdict = from_touches(verdict, source.touches, obstacles, source.floor_samples, source.step_s, listed)
        return evaluated(verdict, source.command, run_out, decide=False) if source.command else verdict
    if source.by == "mujoco":
        return evaluated(verdict, source.command, run_out, step_s=source.step_s, listed=listed)
    if source.by == "circle":
        return {**verdict, "contact": {"by": "circle", "step_s": source.step_s}}
    raise ValueError(f"a contact source named {source.by!r}: simulator, mujoco or circle")


ONSET_GAP_S = 0.5        # a part's touch of an obstacle this long after its last one is a new touching episode
LISTED_MAX = 40          # the onsets a run's replay lists; a part dragged along a wall for a minute has hundreds
EPISODES_MAX = 200       # the episodes a run records as `contact` events while it goes on (ADR-0033); the rest are counted


class Episodes:
    """The simulator's touches into an obstacle as they come (ADR-0033): one `contact` record at each touching episode's onset and one
    at its end, handed to `emit(truth_t, record)`. Episodes are `replay`'s: a (part, obstacle) pair's touch more than `gap_s` after its
    last one starts a new episode. An episode ends at the first truth sample more than `gap_s` after its last touch, or at `end()`. A
    record is a reading, not a verdict: `from_touches` decides, after the run."""

    def __init__(self, obstacles: set, by: str, emit, gap_s: float = ONSET_GAP_S, limit: int = EPISODES_MAX):
        self.obstacles, self.by, self.emit, self.gap_s, self.limit = obstacles, by, emit, gap_s, limit
        self.open = {}           # (part, obstacle) -> the episode: {onset, last, deep, steps, kept}
        self.count = 0
        self.omitted = 0

    def see(self, t: float, touches: list, truth: tuple) -> None:
        """A truth sample at `t` (the sampler's clock), its touches as `Source.poll` timed them ({t, part, other, depth_m, first_t, last_t,
        steps, first_pos?, deep_pos?}) and the trunk's truth pose."""
        for x in sorted((x for x in touches if x["other"] in self.obstacles), key=lambda x: x["t"]):
            k = (x["part"], x["other"])
            ep = self.open.get(k)
            if ep is not None and x["t"] - ep["last"] > self.gap_s:
                self._close(k)
                ep = None
            if ep is None:
                self.count += 1
                kept = self.count <= self.limit
                self.omitted += not kept
                ep = self.open[k] = {"onset": x["t"], "last": x["t"], "end": x["t"], "deep": x, "steps": 0, "kept": kept}
                if kept:
                    self.emit(x["t"], {"phase": "enter", "truth_t": round(x["t"], 3), "part": x["part"], "obstacle": x["other"],
                                       "depth_m": x["depth_m"], "by": self.by, "truth": [round(truth[0], 3), round(truth[1], 3)],
                                       **({"pos": x["first_pos"]} if x.get("first_pos") else {})})
            ep["last"] = x["t"]
            ep["end"] = max(ep["end"], x["t"] + max(0.0, x.get("last_t", 0.0) - x.get("first_t", 0.0)))
            ep["steps"] += x.get("steps") or 0
            if x["depth_m"] > ep["deep"]["depth_m"]:
                ep["deep"] = x
        for k in [k for k, ep in self.open.items() if t - ep["last"] > self.gap_s]:
            self._close(k)

    def end(self) -> None:
        """The run is over: every open episode ends."""
        for k in list(self.open):
            self._close(k)

    def _close(self, k: tuple) -> None:
        ep = self.open.pop(k)
        if not ep["kept"]:
            return
        d = ep["deep"]
        pos = d.get("deep_pos")
        self.emit(ep["end"], {"phase": "exit", "truth_t": round(ep["end"], 3), "part": k[0], "obstacle": k[1], "by": self.by,
                              "deepest_m": d["depth_m"], "deepest_t": round(d["t"], 3), "steps": ep["steps"],
                              "duration_s": round(ep["end"] - ep["onset"], 3), **({"deep_pos": pos} if pos else {})})


def replay(verdict: dict, listed: list, to_run=None, gap_s: float = ONSET_GAP_S, limit: int = LISTED_MAX) -> dict:
    """What the replay reads of the run's contact, as fields of the `evaluated` event's raw (the result.json is not changed by it). Checked
    (contact.checked): `contacts`, the first touch of each touching episode of a part against an obstacle (`limit` of them, the rest
    counted in `contacts_omitted`) and the run's deepest touch (`deepest`: true) when it is not one of them, each {t, truth_t, part,
    obstacle, depth_m, by, pos?, ...}: `truth_t` is the sampler's clock, as contact.first_t is; `t` is `to_run` of it, the replay's; `pos`
    the contact point (world frame) when the source gave one, the deepest touch's its deepest step's (ADR-0033). Not checked: no list, which
    would read as no contact, but `contacts_checked` false and why."""
    c = verdict.get("contact") or {}
    if not c.get("checked"):
        return {"contacts_checked": False, "contacts_by": c.get("by"),
                "contacts_why": c.get("why") or "evaluated by the footprint circle, which has no body to list a touch of"}
    last, onsets = {}, []
    for x in sorted(listed, key=lambda x: x["t"]):
        k = (x["part"], x["obstacle"])
        if k not in last or x["t"] - last[k] > gap_s:
            onsets.append(x)
        last[k] = x["t"]
    deep = max(listed, key=lambda x: x["depth_m"], default=None)
    kept = onsets[:limit] + ([deep] if deep is not None and not any(deep is x for x in onsets[:limit]) else [])
    def at(x):
        p = (x.get("deep_pos") or x.get("pos")) if x is deep else x.get("pos")
        return {"pos": p} if p else {}
    out = [{"t": None if to_run is None else to_run(x["t"]), "truth_t": x["t"], "part": x["part"], "obstacle": x["obstacle"],
            "depth_m": x["depth_m"], "by": c["by"], **at(x), **({"deepest": True} if x is deep else {})} for x in sorted(kept, key=lambda x: x["t"])]
    return {"contacts_checked": True, "contacts_by": c["by"], "contacts": out,
            **({"contacts_omitted": len(onsets) - limit} if len(onsets) > limit else {})}
