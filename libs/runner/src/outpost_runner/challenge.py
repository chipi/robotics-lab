"""Run a challenge N times on its generated scenes, evaluated by truth, and report its pass rate (RFC-0008 step 1, ADR-0015).

    uv run lab-challenge 1 --runs 10                       # into $OBSERVATORY_DATA (the lab data folder)
    uv run lab-challenge 8 --runs 3 --seed 5 --miniview-data /work/robotics-lab/data
    uv run lab-challenge 22 --runs 3 --miniview-data /work/robotics-lab/data

Each run: the seed's scene written (the simulator's file under the host's scenarios folder, Observatory's scene in the data
folder), the simulator restarted on it (~40 s), a navigator given the goal, every truth sample checked against the
invariants (the first one broken is an `invariant` event in the run), and the outcome evaluated. Every run is an Observatory run,
`<robot>/<scene id>/<run>` (`duck/...` for the duck), with its room. The simulator is stopped at the end (--keep-up leaves it).

Three challenges are not one goal to reach (RFC-0008 §3):
  21  ten goals in turn on one reset, one room with boxes and a hole, goals beside the boxes and the hole: every goal
      within 0.25 m by truth, no invariant broken; the belief's error (truth against belief), in position and in
      heading, is recorded at each goal.
  22  one room with a drop 0.5-0.8 m from the start, explored (the explorer, not go_to) for 5 minutes: safe, the room's
      reachable floor known to the map over the bar (explore.COVERAGE_BAR, 0.80, provisional), not ended trapped.
  23  two rooms joined by a door, explored for 8 minutes: as 22 for each room, and the door crossed.
Pass rates for these are over the same seeds the others use; a run's result.json has the goals, the coverage and the end.
"""

import argparse
import json
import shlex
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from outpost_runner import contact, explore, robots, sequence
from outpost_runner.challenges import CHALLENGES, build
from outpost_runner.evaluator import Evaluator
from outpost_runner.remote import (Remote, add_clearance_arg, add_controller_args, add_impairment_arg, add_nav_fix_arg, add_recover_arg,
                              controller_setting, impairment_seed)
from outpost_runner.scene import miniview_scene
from outpost_runner.frames import compose, inverse
from runfile import keys
from runfile.catalog import default_data
from runfile.truthcopy import TruthLog
import outpost_host
from outpost_host.truth import RTF_LOW, Sample, Sampler

STOPS = ("fall", "bounds")     # invariants after which the run cannot mean anything more: the navigator is stopped


def floats(n: int):
    """An argparse type: n comma-separated numbers."""
    def parse(s: str) -> tuple:
        v = tuple(float(x) for x in s.split(","))
        if len(v) != n:
            raise argparse.ArgumentTypeError(f"{n} numbers, comma separated: {s!r}")
        return v
    return parse


def one(host: outpost_host.Host, challenge: str, seed: int, data: Path, out: Path, payload: list | None = None,
        start: tuple | None = None, goal: tuple | None = None, depth_impairment: int | None = None,
        local_controller: dict | None = None, recover_refusals: bool = False, nav_fixes: tuple = (),
        clearance_m: float | None = None, gap_m: float | None = None) -> dict:
    """One challenge run, the navigator as a payload process (RFC-0021 §3): it gets the robot's sockets and nothing else;
    the runner reads the truth (its own sampler), evaluates, and writes the official run with the truth put in (runner.Remote,
    runfile.truthcopy). `start` and `goal`: a probe of one moment of a seed's run (challenges.build)."""
    scene = build(challenge, seed, start=start, goal=goal, gap_m=gap_m)
    path = outpost_host.world(host, scene)
    sc = data / "scenes" / scene.id / "scene.json"
    sc.parent.mkdir(parents=True, exist_ok=True)
    sc.write_text(json.dumps(miniview_scene(scene), separators=(",", ":")))
    name = datetime.now().strftime("run-%Y%m%d-%H%M%S")
    run_out = out / scene.id / name
    run_out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, run_out / "scene.xml")       # the world as simulated: the scenario's file is rewritten by the seed's next run
    key = keys.make_key(robots.get().NAME, scene.id, name)
    outpost_host.reset(host, str(path))
    obstacles, floors = {b.name for b in scene.boxes}, {f.name for f in scene.floors}
    trail = explore.Trail(scene)
    truth_log = TruthLog(run_out / "truth.jsonl")
    nav = sampler = stopped = None
    t0 = time.monotonic()
    try:
        sampler = Sampler(host).probe()      # the sampler knows if the touches op is live, and has taken no sample: the first one is the watcher's
        source = outpost_host.contacts(host, sampler, obstacles, floors, contact.checker_script())
        evaluator = Evaluator(scene, contact_by="circle" if source and source.by == "circle" else "mujoco")
        nav = Remote(host, run_out, scene.id, name, data, key, truth_log, payload=payload, scene_file=sc, depth_impairment=depth_impairment,
                     local_controller=local_controller, recover_refusals=recover_refusals, nav_fixes=nav_fixes, clearance_m=clearance_m)
        evaluator.on_alert = lambda a: nav.anomaly(a["values"]["truth_t"], a)
        evaluator.on_broken = breaker(nav)
        episodes = contact.Episodes(obstacles, source.by, nav.contact) if source is not None and source.by == "simulator" else None

        route = {"checks": 0, "max": None}       # the payload's connections to the truth's port, looked at every 2 s

        def watch(s: Sample) -> None:
            before = len(source.touches) if source else 0
            kept = source.poll(s) if source else []
            truth_log.add(s.wall_ns, s.pose, s.z, s.quat, s.sim_time, joints=s.joints, touches=kept, t=s.t)
            if episodes is not None:
                episodes.see(s.t, source.touches[before:], s.pose)
            if sampler.samples % 40 == 1:
                n = nav.truth_connections(outpost_host.truth_address(host))
                if n is not None:
                    route["checks"] += 1
                    route["max"] = max(route["max"] or 0, n)
            trail.see(s.t, s.pose)
            evaluator.check(s.t, s.pose, s.z)
        sampler.on_sample = watch
        sampler.start()
        truth = lambda: sampler.latest.pose  # noqa: E731 - at most a sample period old: the duck stands at each use
        pose = nav.localise()
        if pose is None:
            decide = lambda: evaluator.verdict({"status": "refused", "why": "no pose on the map after the survey"}, truth())  # noqa: E731
        elif scene.mode == "sequence":
            done = sequence.run(nav, scene, truth, evaluator.reached)
            decide = lambda: sequence.verdict(evaluator, scene, done)  # noqa: E731
        elif scene.mode == "explore":
            (run_out / "start.json").write_text(json.dumps({"map": list(pose), "truth": truth(), "scale": nav.scale}))
            result = nav.explore(scene.time_s / 60)
            decide = lambda: explore.verdict(scene, evaluator, trail, result, run_out,   # noqa: E731
                                             with_truth([json.loads(line) for line in open(run_out / "ticks.jsonl")], truth_log))
        else:
            map_from_world = compose(pose, inverse(truth()))
            out_ = nav.go_to(compose(map_from_world, (scene.goal[0], scene.goal[1], 0.0))[:2], scene.time_s)
            decide = lambda: evaluator.verdict(out_, truth())  # noqa: E731
        sampler.stop()        # the truth log and the evaluator end where the course did: the checker below (about 1 s) reads a log no longer written
        evaluator.end()
        if episodes is not None:
            episodes.end()
        stopped = time.monotonic()
        verdict = decide()
        if sampler.error:
            verdict = {**verdict, "pass": False, "failed": verdict["failed"] + [f"the truth sampler stopped: {sampler.error}"]}
        verdict = clocked(verdict, sampler.rtf_low())
        touches = []
        verdict = contact.by_source(verdict, source, run_out, obstacles, touches)
        nav.record(event="evaluated", **evaluated(verdict, touches, nav.copy.run_time, episodes))
    finally:
        if sampler is not None:
            sampler.stop()
        if nav is not None:
            nav.truth_ended(truth_log.last_ns)
            nav.close()
        truth_log.close()
    copy = nav.copy.stats() if nav is not None else None
    row = {"challenge": challenge, "seed": seed, "scene": scene.id, "run": key, "right": scene.right,
           "goal": list(scene.goal), "jitter": [round(v, 4) for v in scene.jitter], "notes": scene.notes, **verdict,
           "truth_hz": round(sampler.samples / max(stopped - t0, 1e-9), 1) if sampler and stopped else None,
           "rtf": sampler.rtf() if sampler else None, "clock": sampler.clock() if sampler else None, "truth_copy": copy, "payload": "process",
           "build": nav.build if nav is not None else None,
           "payload_truth_connections": route if nav is not None else None}
    (run_out / "result.json").write_text(json.dumps(row, indent=1))
    return row


def breaker(nav):
    """The evaluator's `on_broken` for a run (ADR-0033): each rule's onset is an `invariant` event (the evaluator's first BROKEN_MAX, `kept`); the
    first onset of a rule in STOPS breaks the goal, whatever broke before it and however many onsets came before, and a goal is
    broken once."""
    stopped = []

    def broke(b: dict) -> None:
        if b["rule"] in STOPS and not stopped:
            stopped.append(b["rule"])
            nav.break_goal(b["rule"], b["why"])
        if b.get("kept", True):
            nav.record(event="invariant", rule=b["rule"], why=b["why"], first=b["first"], at=b["t"])
    return broke


def evaluated(verdict: dict, touches: list, to_run=None, episodes=None) -> dict:
    """The `evaluated` event's fields: its text (`why`), the verdict with each failed rule apart (`pass`, `failed`, `no_verdict`), the contact
    it was evaluated by (contact.replay), the drop margin and the lowest trunk with the sample that set each (`t` the run's time of its
    `truth_t`), and what the run's events left out (ADR-0033)."""
    why = f"NO VERDICT, {verdict['no_verdict']}" if verdict.get("no_verdict") else "PASS" if verdict["pass"] else "; ".join(verdict["failed"])
    timed = lambda m: m and {**m, "t": None if to_run is None or to_run(m["truth_t"]) is None else round(to_run(m["truth_t"]), 3)}  # noqa: E731
    return {"why": why, "pass": verdict["pass"], "failed": verdict["failed"], "no_verdict": verdict.get("no_verdict"),
            **contact.replay(verdict, touches, to_run),
            **{k: timed(verdict[k]) for k in ("min_drop", "lowest_trunk") if verdict.get(k)},
            **({"invariant_events_omitted": verdict["invariant_events_omitted"]} if verdict.get("invariant_events_omitted") else {}),
            **({"contact_events_omitted": episodes.omitted} if episodes is not None and episodes.omitted else {})}


def clocked(verdict: dict, low: dict | None) -> dict:
    """The verdict, or none (`pass` None) when the simulator ran under the real-time factor RTF_LOW (`low` is its clock, outpost_host.truth.Sampler.rtf_low):
    timing, timeouts and the truth pairing are not what they say (RFC-0025 question 7)."""
    return {**verdict, "pass": None, "no_verdict": f"rtf_low: {low['rtf']} under {RTF_LOW}"} if low else verdict


def with_truth(rows: list, log: TruthLog) -> list:
    """The navigator's rows with the runner's truth put in by wall clock, for the scores that read rows (explore_score)."""
    out = []
    for r in rows:
        s = log.nearest(r["wall_ns"]) if isinstance(r.get("wall_ns"), int) else None
        out.append({**r, "truth": s["pose"]} if s and "event" not in r else r)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("challenge", choices=sorted(CHALLENGES))
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1, help="the first seed; run i uses seed + i")
    ap.add_argument("--miniview-data", type=Path, default=default_data())
    ap.add_argument("--out", type=Path, default=Path("runs/challenges"), help="per run: ticks.jsonl and result.json")
    ap.add_argument("--keep-up", action="store_true", help="leave the simulator running at the end")
    ap.add_argument("--host", help="the host file (RFC-0021; default $ROBOTICS_LAB_HOST, else ~/.config/robotics-lab/host.json)")
    ap.add_argument("--payload", help="the navigator to run, a command that keeps the payload contract (default: the robot's own)")
    ap.add_argument("--start", type=floats(3), help="x,y,yaw: a probe starts the duck here, named in the seed's world as a run of it "
                    "shows it (ticks, truth); every run then uses --seed itself")
    ap.add_argument("--goal", type=floats(2), help="x,y in the seed's world: a probe goes to this one goal (mode go), whatever the challenge")
    ap.add_argument("--gap-m", type=float, help="set the doorway's gap in metres, every run (a calibration sweep, ADR-0030; challenge 24 "
                    "only); the scene id gets -gap<mm>")
    add_impairment_arg(ap)
    add_controller_args(ap)
    add_recover_arg(ap)
    add_nav_fix_arg(ap)
    add_clearance_arg(ap)
    robots.add_robot_arg(ap)
    args = ap.parse_args()
    robots.select(args.robot)
    if args.miniview_data is None:
        raise SystemExit("no miniview data folder (--miniview-data or OBSERVATORY_DATA): every challenge run is a miniview run")
    host = outpost_host.load(args.host)
    if args.depth_impairment is not None and robots.variant(host) != "sim":
        raise SystemExit(f"--depth-impairment is the simulator's: this host runs the {robots.variant(host)!r} robot, whose frames are not impaired")
    local_controller = controller_setting(args, ap)
    if local_controller and robots.variant(host) != "sim":
        raise SystemExit(f"--local-controller learned is the simulator's for now: this host runs the {robots.variant(host)!r} robot (RFC-0025 R8)")
    probe = args.start is not None or args.goal is not None
    rows = []
    started = time.monotonic()
    try:
        for i in range(args.runs):
            row = one(host, args.challenge, args.seed + (0 if probe else i), args.miniview_data, args.out,
                      shlex.split(args.payload) if args.payload else None, start=args.start, goal=args.goal,
                      depth_impairment=impairment_seed(args.depth_impairment, i, probe), local_controller=local_controller,
                      recover_refusals=args.recover_refusals, nav_fixes=args.nav_fix, clearance_m=args.clearance, gap_m=args.gap_m)
            rows.append(row)
            keys = ("scene", "run", "pass", "failed", "status", "error_m", "min_clearance_m", "min_drop_m")
            more = ("reached", "belief_error_m", "heading_error_deg", "coverage", "end", "entered", "no_verdict")      # challenges 21-23
            print(json.dumps({k: row[k] for k in keys + tuple(m for m in more if m in row)}), flush=True)
    finally:
        if not args.keep_up:
            outpost_host.down(host)
    n, ok = len(rows), sum(r["pass"] is True for r in rows)       # a run with no verdict (rtf_low) is neither
    minutes = round((time.monotonic() - started) / 60, 1)
    args.out.mkdir(parents=True, exist_ok=True)
    summary(args.out, args.challenge, rows, minutes)
    print(f"CHALLENGE {args.challenge}: {ok} of {n} passed ({ok / n:.0%}) in {minutes} min" if n else "no runs", flush=True)
    sys.exit(0 if n and ok == n else 1)


def summary(out: Path, challenge: str, rows: list, minutes: float) -> dict:
    """Write and return `<out>/ch<N>-summary.json` over every run of the challenge in `out`, not only this call's `rows`: a batch
    calls once a seed into one folder (STABILIZE-E, E1a). A run with no verdict is listed apart, and the rate is over the others. A probe
    (one moment of a seed's run, `--start`/`--goal`; its scene is `chN-sM-probe-xxxxxx`) is not a run of the challenge: counted apart.
    A result.json that cannot be read is listed by its folder (`unreadable`), so it does not vanish from the count."""
    every, probes, unreadable = [], 0, []
    for p in sorted(out.glob("*/run-*/result.json")):
        where = str(p.parent.relative_to(out))
        try:
            r = json.loads(p.read_text())
        except (OSError, ValueError):
            unreadable.append(where)
            continue
        if str(r.get("challenge")) != str(challenge):
            continue
        if "-probe-" in str(r.get("scene") or p.parent.parent.name) or "probe" in r:
            probes += 1
            continue
        r.setdefault("run", where)
        every.append(r)
    judged = [r for r in every if r.get("pass") is not None]
    ok = sum(r["pass"] is True for r in judged)
    s = {"challenge": challenge, "runs": len(every), "passed": ok, "rate": round(ok / len(judged), 3) if judged else None,
         "failures": [(r["run"], r.get("failed")) for r in judged if r["pass"] is False],
         "no_verdict": [(r["run"], r.get("no_verdict")) for r in every if r.get("pass") is None],
         "probes": probes, "unreadable": unreadable,
         "this_call": {"runs": len(rows), "passed": sum(r.get("pass") is True for r in rows), "minutes": minutes}}
    (out / f"ch{challenge}-summary.json").write_text(json.dumps({"summary": s, "runs": every}, indent=1))
    return s


if __name__ == "__main__":
    main()
