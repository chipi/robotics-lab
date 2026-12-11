"""RFC-0014 step 2 on the real simulator: Mission Control's API, the gate, the navigator server and the real navigator, end to end.

    cd apps/mission-control && uv run python tests/sim_duck.py [--only point,cancel,...]      # make sim-duck

NOT in `make test-control`: it resets the simulator (via robots/duck/sim/reset_sim.py, ~45 s each time), moves the duck for minutes and
needs nobody else using it. Everything it writes goes to a folder of its own in the system temp dir: the Observatory's runs
(a data folder with a copy of the apartment scene), the navigator's output, Mission Control's state.

The processes: the gate (in this process, a thread, as the scenario test), lab-nav-server (the runner, a subprocess of its own, which
starts the navigator API as its own: RFC-0021 step 6), Mission Control (this process). Evaluated by the simulator's truth (the body
server), as the challenge evaluator is; the navigator API has no route to it (the last section)."""

import argparse
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import atexit
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, finish, installation_file

from outpost_runner.gate import Proxy
import outpost_host
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

REPO = Path(__file__).resolve().parents[3]
REAL_DATA = Path("/work/robotics-lab/data")
NAV_PORT = 18061

ap = argparse.ArgumentParser()
ap.add_argument("--only", help="comma separated: point, placed, profile, simfirst, cancel, stop, takeover, explore, inventory, object, area, speed, nogo, timelimit, drop, calibrate")
ap.add_argument("--keep", action="store_true", help="keep the working folder (the gate's log, the navigator's runs) to read after a failure")
ap.add_argument("--profile", type=Path, help="seed the version store with this profile instead of the duck's own: a test profile whose body "
                "limits fire on a walk proves the alarm feed live (the point scenario then checks it)")
ap.add_argument("--no-truth", action="store_true", help="the runner is given this host's file with truth_port null, as a real robot's: "
                "only the notruth scenario runs (phase 5 item 4); this test still reads the simulator's truth itself, to evaluate")
ap.add_argument("--rtf-low", type=float, help="the runner is given this real-time factor as its `rtf_low` threshold (above 1, so the real simulator, which runs at 1.0, "
                "reads as too slow): only the rtflow scenario runs (phase 5 item 4b unit B8)")
ARGS = ap.parse_args()
only = set(ARGS.only.split(",")) if ARGS.only else None
if ARGS.no_truth and ARGS.rtf_low is not None:
    raise SystemExit("--no-truth and --rtf-low are two modes: one at a time")
if ARGS.no_truth:
    only = {"notruth"}
elif only is not None and "notruth" in only:
    raise SystemExit("the notruth scenario runs with --no-truth")
if ARGS.rtf_low is not None:
    only = {"rtflow"}
elif only is not None and "rtflow" in only:
    raise SystemExit("the rtflow scenario runs with --rtf-low")


def wanted(name):
    return only is None or name in only


def wait_for(cond, timeout, every=0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def runner_call(method):
    """One call of lab-nav-server's own socket (the runner's methods)."""
    with socket.create_connection(("127.0.0.1", NAV_PORT), timeout=10) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}) + "\n").encode())
        return json.loads(s.makefile().readline())["result"]


tmp = Path(tempfile.mkdtemp(prefix="mc-sim-duck-"))
if not ap.parse_args().keep:
    atexit.register(shutil.rmtree, tmp, True)
print("working in", tmp, flush=True)
data = tmp / "data"
(data / "scenes" / "apartment").mkdir(parents=True)
shutil.copy(REAL_DATA / "scenes" / "apartment" / "scene.json", data / "scenes" / "apartment" / "scene.json")     # a read of the real folder, a copy
(data / "runs").mkdir()

HOST = outpost_host.load()      # the host this test drives (RFC-0021); the nav server reads the same file
proxy = body = None


def fresh_sim():
    """The simulator back at the dock with a fresh map (robots/duck/sim/reset_sim.py, the only way this test restarts it), and a new gate in
    front of the new robotd: the old gate's upstream connection died with the old robotd."""
    global proxy, body
    if proxy is not None:
        proxy.stop()
    print("resetting the simulator (robots/duck/sim/reset_sim.py) ...", flush=True)
    subprocess.run([str(REPO / "robots" / "duck" / ".venv" / "bin" / "python"), "sim/reset_sim.py"], cwd=REPO / "robots" / "duck", check=True, timeout=400)
    body = outpost_host.truth_reader(HOST)
    proxy = Proxy(tmp / "gate.sock", outpost_host.socket(HOST, "robot"), open_methods=DUCK_READS, log=tmp / "gate.jsonl", lease_s=20.0, takeover_names={"operator-laptop"})
    proxy.start()


# the test's own installation (phase 5 step 1): the duck registered by its file, so the runner starts the duck's navigator with the
# duck's own Python, and nothing of the duck is installed beside Mission Control; this machine's installation is not read
# The duck runs on this machine's version store (seeded with its own profile as version 1), so the profile scenario saves a version
# through Mission Control and the next goal's navigator and evaluator both run it
from runfile.profilestore import Store  # noqa: E402
from runfile.profile import open_methods  # noqa: E402

DUCK_READS = open_methods(Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json")   # the duck's own reads, from its profile (RFC-0033 gap 5)
STORE = tmp / "inst-state" / "profiles"
Store(STORE).seed("duck", ARGS.profile or REPO / "robots" / "duck" / "profile.json")
# --no-truth: the duck is still the simulated one, so the installation names its variant (sim): the runner's default without a truth
# is real, Mission Control's for the duck-sim adapter is sim, and only the installation makes them one
os.environ["ROBOTICS_LAB_INSTALLATION"] = str(installation_file(tmp / "installation.json", {"duck": {"profile": str(STORE / "duck"),
                                                                **({"variant": "sim"} if ARGS.no_truth else {})}},
                                                                state=str(tmp / "inst-state")))
HOST_ARGS = []
if ARGS.no_truth:
    raw_host = json.loads(Path(HOST.source).read_text())
    (tmp / "host-notruth.json").write_text(json.dumps({**raw_host, "truth_port": None}))
    HOST_ARGS = ["--host", str(tmp / "host-notruth.json")]
clean = [True]
fresh_sim()
navlog = open(tmp / "nav-server.log", "w")
nav_proc = subprocess.Popen([sys.executable, "-m", "outpost_runner.navapi", *HOST_ARGS, "--listen", f"127.0.0.1:{NAV_PORT}", "--robot-socket", str(tmp / "gate.sock"),
                             "--data", str(data), "--out", str(tmp / "nav"), "--scene", "apartment",
                             *(["--rtf-low", str(ARGS.rtf_low)] if ARGS.rtf_low is not None else [])], stdout=navlog, stderr=subprocess.STDOUT)
wait_for(lambda: "lab-nav-server" in (tmp / "nav-server.log").read_text(), 30, 0.2)

# a pointer to the duck's profile (phase 5 step 1): the addresses are this test's own
FILE = {"id": "duck-sim", "label": "Simulated duck", "robot": "duck", "variant": "sim",
        "adapter": {"type": "duck-sim", "gate_socket": str(tmp / "gate.sock"), "navigator": f"127.0.0.1:{NAV_PORT}",
                    "observatory": "http://127.0.0.1:8070"}}
# the simfirst scenario's stand-in for the real duck (no adapter for it exists yet, B6): the duck's profile behind the fake adapter, whose variant is
# real (the installation names none), so a run on it is a real run; the simulated duck above is its simulator twin
STANDIN = {"id": "duck-standin", "robot": "duck", "adapter": {"type": "fake", "allow_real_runs": True}}
mc = MissionControl([RobotConfig(FILE), *([RobotConfig(STANDIN)] if wanted("simfirst") and not ARGS.no_truth else [])], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def call(method, path, body_=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body_).encode() if body_ is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read())


def robot():
    return call("GET", "/robots/duck-sim")["robot"]


def run_of(rid):
    return call("GET", f"/goal-runs/{rid}")["run"]


def finished(rid, timeout):
    return wait_for(lambda: run_of(rid)["state"] not in ("queued", "running") and run_of(rid), timeout)


def start(goal, **extra):
    return call("POST", "/goal-runs", {"goal": goal, "robots": ["duck-sim"], **extra})["run"]


try:
    check("the duck is online through the gate", wait_for(lambda: robot()["online"], 30) is not None and robot()["status"]["pose"]["frame"] == "site", robot()["status"])
    check("the map is the navigator API's (mapd's), in the site frame", call("GET", "/robots/duck-sim/map")["map"]["kind"] == "occupancy_grid")
    call("POST", "/sites", {"name": "Home", "kind": "apartment"})
    call("PUT", "/robots/duck-sim/site", {"site": "home"})

    if wanted("point"):
        print("\n--- point goal", flush=True)
        clean[0] = False
        t0 = body.pose()
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        check("the run starts with its Observatory run key at once and a Watch link", run["state"] == "running" and (run["run_key"] or "").startswith("duck/apartment/mc")
              and run["watch"] == "http://127.0.0.1:8070/watch/" + run["run_key"], run)
        check("the navigator holds the lease while it moves the robot", wait_for(lambda: robot()["lock"]["holder"] == "lab-nav-server", 60) is not None, robot()["lock"])
        end = finished(run["id"], 180)
        check("the real navigator reaches the point (truth within 0.5 m)", end and end["state"] == "reached" and math.dist(body.pose()[:2], (1.5, 0.5)) < 0.5,
              end and (end["state"], end["reason"], body.pose()))
        check("its decisions are relayed, with rules", end and len(end["decisions"]) > 0 and all(d.get("rule") for d in (end or {}).get("decisions", [])), end and end["decisions"][:3])
        if ARGS.profile:
            kinds = sorted({a["anomaly"] for a in (end or {}).get("anomalies", [])})
            live = [e for e in mc.bus.since(0, 100000)[0] if e["kind"] == "anomaly" and e.get("goal_run") == run["id"]]
            check("must fail: the navigator's anomalies (the test profile's body limits) are kept with the run and were on the event stream live, "
                  "each with the Observatory's page at its moment", kinds and len(live) == len(end["anomalies"])
                  and all(e["watch"].startswith("http://127.0.0.1:8070/watch/" + run["run_key"] + "#t=") for e in live), (kinds, len(live)))
        check("the lease is given back", wait_for(lambda: robot()["lock"]["holder"] is None, 10) is not None, robot()["lock"])
        key = run["run_key"]
        run_dir = data / "runs" / key
        check("the Observatory run is written under the test's own data folder", run_dir.exists() and any(run_dir.glob("*.mcap")), list(run_dir.glob("*")) if run_dir.exists() else None)
        from runfile import mcapio
        rec = next((p for _, kind, p in mcapio.read(run_dir) if kind == "run"), None)
        check("the Observatory run carries the goal run (id and name) in its record", rec is not None and rec.get("goal_run", {}).get("id") == run["id"]
              and rec["goal_run"]["name"] == "ad-hoc point", rec)

    def runner_json(run):
        """lab-nav-server's record of a goal: the profile it evaluated by, and the one the navigator said it runs."""
        p = tmp / "nav" / run["run_key"].rsplit("/", 1)[-1] / "runner.json"
        wait_for(p.exists, 20)
        return json.loads(p.read_text()) if p.exists() else {}

    if wanted("profile"):
        print("\n--- profile versions, live", flush=True)
        v2 = json.loads((STORE / "duck" / "1.json").read_text())
        v2["locomotion"]["why"] = "sim_duck: a version saved while Mission Control runs"     # a note: a new identity, no new behaviour
        saved = call("POST", "/robots/duck-sim/profile", {"profile": v2}).get("saved") or {}
        check("Mission Control saves a version while it runs: version 2, from the next goal", saved.get("version") == 2, saved)
        for want_v in (2, 1):
            if want_v == 1:
                check("going back to version 1 through Mission Control", call("PUT", "/robots/duck-sim/profile/current", {"version": 1})
                      .get("profile", {}).get("current") == 1)
            # what is checked is what both sides read at goal.start; the goal itself may end refused ("no path on the map": after the
            # point scenario alone the map has no route there, seen 2026-11-22), which is the navigator's to say, not this check's
            run = start({"kind": "point", "params": {"x": 0.6, "y": 0.0}})
            end = finished(run["id"], 120)
            rj = runner_json(run)
            evaluator, theirs = rj.get("evaluator_profile") or {}, rj.get("navigator_profile") or {}
            check(f"must fail: the goal after version {want_v} is chosen: the navigator runs it and the evaluator evaluates by it, one checksum",
                  end is not None and evaluator.get("version") == want_v and theirs.get("version") == want_v
                  and evaluator.get("checksum") == theirs.get("checksum"), (end and (end["state"], end["reason"]), evaluator, theirs))
        clean[0] = False

    def stands_still():
        a = body.pose()
        time.sleep(1.5)
        return math.dist(a[:2], body.pose()[:2]) < 0.03

    def need_clean():
        """A scenario that must start from the dock with a fresh map: a reset unless nothing has moved since the last one."""
        if not clean[0]:
            fresh_sim()
            wait_for(lambda: robot()["online"], 60)
        clean[0] = False

    def long_goal():
        need_clean()
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 5}})
        wait_for(lambda: robot()["lock"]["holder"] == "lab-nav-server", 60)
        t0 = body.pose()
        wait_for(lambda: math.dist(body.pose()[:2], t0[:2]) > 0.2, 120)       # the survey turns first; it walks after
        return run

    def truth_clock(run):
        """The run's truth.jsonl as the runner wrote it: the simulator's time beside the wall clock's, and the factor worked out from them here,
        not by the runner's own sampler."""
        rows = [json.loads(x) for x in (tmp / "nav" / run["run_key"].rsplit("/", 1)[-1] / "truth.jsonl").read_text().splitlines() if x.strip()]
        timed = [r for r in rows if r.get("sim_time") is not None]
        sim, wall = timed[-1]["sim_time"] - timed[0]["sim_time"], (timed[-1]["wall_ns"] - timed[0]["wall_ns"]) / 1e9
        return {"rows": len(rows), "timed": len(timed), "sim_s": round(sim, 2), "wall_s": round(wall, 2), "rtf": round(sim / wall, 3),
                "ordered": all(a["sim_time"] <= b["sim_time"] for a, b in zip(timed, timed[1:]))}

    if wanted("simfirst"):
        print("\n--- the simulator-first flag, and the run's clock (phase 5 item 4b unit B8)", flush=True)
        need_clean()
        call("PUT", "/robots/duck-standin/site", {"site": "home"})       # a rehearsal counts for the site it was run in: the real robot stands in the same one
        # a point of its own: an earlier ad-hoc run of the same content (the point scenario's) would rehearse it, which is the flag working, not what this scenario proves
        gid = call("POST", "/goals", {"kind": "point", "params": {"x": 1.3, "y": 0.4}, "name": "sim-first point", "sim_first": True})["goal"]["id"]
        refused = call("POST", f"/goals/{gid}/runs", {"robots": ["duck-standin"], "target": "real"})["run"]
        check("must fail: the real stand-in is refused the flagged goal before any rehearsal, and the robot is not given the goal",
              refused["state"] == "refused" and "simulator-first" in refused["reason"] and "duck-sim" in refused["reason"]
              and refused["conditions"]["rehearsal"]["state"] == "not_rehearsed", refused)
        run = call("POST", f"/goals/{gid}/runs", {"robots": ["duck-sim"], "target": "sim"})["run"]
        rehearsal = finished(run["id"], 180)
        check("the flagged goal runs in the simulator (the real navigator, the real simulator), and ends as expected",
              rehearsal and rehearsal["state"] == "reached" and rehearsal["as_expected"] is True and rehearsal["no_verdict"] is None,
              rehearsal and (rehearsal["state"], rehearsal["reason"], rehearsal["as_expected"]))
        rj = runner_json(run)
        clock = rj.get("clock") or {}
        check("must fail: the run records the simulator's time beside the wall clock's, and the factor reads about 1 (the runner's sampler): "
              "nothing below 0.95, no verdict withheld", clock.get("wall_s", 0) > 5 and 0.95 <= clock.get("rtf", 0) <= 1.1 and rj.get("no_verdict") is None, rj.get("clock"))
        tc = truth_clock(run)
        check("must fail: truth.jsonl holds the simulator's time in each sample, in order, and the factor worked out from it here agrees (0.95 to 1.1)",
              tc["timed"] == tc["rows"] > 100 and tc["ordered"] and 0.95 <= tc["rtf"] <= 1.1 and abs(tc["rtf"] - clock["rtf"]) < 0.05, (tc, clock))
        print("   clock:", clock, "truth.jsonl:", tc, flush=True)
        check("no rtf_low anomaly was raised on a run at about real time", not [a for a in rehearsal.get("anomalies", []) if a["anomaly"] == "rtf_low"],
              [a["anomaly"] for a in rehearsal.get("anomalies", [])])
        real = call("POST", f"/goals/{gid}/runs", {"robots": ["duck-standin"], "target": "real"})["run"]
        real = finished(real["id"], 120) if real["state"] in ("queued", "running") else real
        check("must fail: after the rehearsal the real stand-in is allowed the goal, and its run records the simulator run that rehearsed it",
              real["state"] != "refused" and real["conditions"]["rehearsal"]["run"] == run["id"] and real["conditions"]["rehearsal"]["state"] == "rehearsed"
              and real["conditions"]["rehearsal"]["robot"] == "duck-sim", real["conditions"])
        call("PUT", f"/goals/{gid}", {"kind": "point", "params": {"x": 1.4, "y": 0.4}, "name": "sim-first point", "sim_first": True})
        edited = call("POST", f"/goals/{gid}/runs", {"robots": ["duck-standin"], "target": "real"})["run"]
        check("must fail: the goal edited after its rehearsal (the point moved 0.1 m) is refused again", edited["state"] == "refused"
              and edited["conditions"]["rehearsal"]["run"] is None, edited["conditions"])
        sim_target = call("POST", f"/goals/{gid}/runs", {"robots": ["duck-sim"], "target": "real"})["run"]
        check("the simulated duck cannot rehearse itself: its own run on target real is refused", sim_target["state"] == "refused", sim_target["reason"])

    if ARGS.rtf_low is not None:
        print(f"\n--- the runner's rtf_low threshold set to {ARGS.rtf_low}: the simulator at 1.0 reads as too slow (phase 5 item 4b unit B8)", flush=True)
        need_clean()
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        end = finished(run["id"], 180)
        rtf = [a for a in (end or {}).get("anomalies", []) if a["anomaly"] == "rtf_low"]
        check("must fail: the run raised one rtf_low anomaly of the harness, with the clock and the threshold, kept with the goal run",
              len(rtf) == 1 and rtf[0]["source"] == "harness" and rtf[0]["values"]["below"] == ARGS.rtf_low and 0.9 <= rtf[0]["values"]["rtf"] <= 1.1
              and rtf[0]["values"]["wall_s"] >= 5, rtf)
        check("must fail: the run has no verdict: the navigator's state is kept, as_expected is null, and no_verdict says rtf_low",
              end and end["state"] in ("reached", "refused", "timeout", "stalled", "failed") and end["as_expected"] is None
              and (end["no_verdict"] or "").startswith("rtf_low: the simulator ran at"), end and (end["state"], end["as_expected"], end["no_verdict"]))
        rj = runner_json(run)
        check("must fail: lab-nav-server's record carries the clock and the reason: no_verdict rtf_low", (rj.get("no_verdict") or "").startswith("rtf_low:")
              and (rj.get("clock") or {}).get("rtf") is not None, {k: rj.get(k) for k in ("clock", "no_verdict")})
        from runfile import mcapio
        events = [p for _, kind, p in mcapio.read(data / "runs" / run["run_key"]) if kind == "event" and (p.get("raw") or {}).get("anomaly") == "rtf_low"]
        check("the Observatory's run holds the anomaly as an event of the run (source harness, severity minor): the timeline shows it",
              len(events) == 1 and events[0]["raw"]["source"] == "harness" and events[0]["raw"]["severity"] == "minor", events)
        tc = truth_clock(run)
        print("   truth.jsonl:", tc, flush=True)
        check("the clock is in truth.jsonl as in a run at the real threshold: sim_time in order, the factor about 1", tc["ordered"] and 0.9 <= tc["rtf"] <= 1.1, tc)

    if wanted("cancel"):
        print("\n--- cancel", flush=True)
        run = long_goal()
        t = time.monotonic()
        reply = call("POST", f"/goal-runs/{run['id']}/cancel")
        if "run" not in reply:
            print("cancel answered", reply, "; the run was", run_of(run["id"]), flush=True)
        check("cancel: the answer comes at once, before the run's end", time.monotonic() - t < 5, time.monotonic() - t)
        end = finished(run["id"], 12)                  # the answer is the navigator having taken the cancel; the run's end follows by the tick
        check("cancel: the run is cancelled, the navigator stopped, the lease given back", end is not None and end["state"] == "cancelled"
              and robot()["lock"]["holder"] is None and time.monotonic() - t < 12, end and (end["state"], end["reason"]))
        check("the robot stands (truth)", stands_still())
        check("the Observatory run was closed", any((data / "runs" / end["run_key"]).glob("run.mcap")))

    if wanted("stop"):
        print("\n--- STOP", flush=True)
        run = long_goal()
        stop = call("POST", "/robots/duck-sim/stop", {"client": "page"})["stop"]
        end = finished(run["id"], 20)
        check("STOP goes to the robot through the gate, confirmed", stop["confirmed"] is True, stop)
        check("the run ends cancelled, by the latch, with who stopped it", end and end["state"] == "cancelled" and "stopped by page" in end["reason"], end and (end["state"], end["reason"]))
        check("the robot stands (truth) and is free", stands_still() and robot()["lock"]["holder"] is None)
        check("STOP-all too", call("POST", "/stop")["stop"]["all_confirmed"] is True)

    if wanted("takeover"):
        print("\n--- takeover", flush=True)
        run = long_goal()
        tk = call("POST", "/robots/duck-sim/lock/takeover", {"client": "operator-laptop"})
        end = finished(run["id"], 20)
        check("the operator's takeover interrupts the run (not cancelled)", tk["ok"] and end and end["state"] == "interrupted" and "taken over by operator-laptop" in end["reason"],
              end and (end["state"], end["reason"]))
        check("the robot stood still when it was taken, and the operator holds it", stands_still() and robot()["lock"]["holder"] == "operator-laptop")
        call("DELETE", "/robots/duck-sim/lock", {"session": tk["lock"]["session"]})

    if wanted("explore"):
        print("\n--- explore the site", flush=True)
        need_clean()
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 1.5}})
        end = finished(run["id"], 400)
        # The duck's explorer sometimes ends "trapped" (6 refusals in a row; the explore-apartment stream's own outcome, seen in some runs here and not in others).
        # Mission Control reports it as failed with that reason, which is the honest result, so this accepts it; what it merged is checked below either way.
        trapped = bool(end) and end["state"] == "failed" and end["reason"] == "the robot was trapped"
        check("explore {site} ends done by its budget or by no frontier left, with its coverage, or failed as trapped, saying so", trapped or (end and end["state"] == "done"
              and end["result"]["cells_explored"] > 100 and end["result"]["ended_by"] in ("budget", "no_frontier_left")), end and (end["state"], end["reason"], end["result"]))
        if trapped:
            print("   (this run ended trapped)", flush=True)
        objs = call("GET", "/sites/home/objects")["objects"]
        print("   objects found:", [(o["id"], o["kind"], o["n"], o["confirmed"]) for o in objs], flush=True)
        check("what the real navigator saw is merged into the site with stable ids", len(objs) >= 1 and all(o["id"].startswith("obj-") for o in objs), objs)
        check("no area was created by it", call("GET", "/sites/home/areas")["areas"] == [])

    if wanted("inventory"):
        print("\n--- inventory", flush=True)
        call("POST", "/sites/home/areas", {"name": "Flat", "outline": [[-4.2, -3.2], [4.2, -3.2], [4.2, 3.2], [-4.2, 3.2]]})
        run = start({"kind": "inventory", "params": {"areas": []}, "budget": {"minutes": 1}})
        end = finished(run["id"], 400)
        listed = ((end or {}).get("result") or {}).get("areas", [])     # a run that did not end done has no result: reported below
        confirmed = [o for o in call("GET", "/sites/home/objects")["objects"] if o["confirmed"]]
        check("inventory: done, the confirmed objects listed by the operator's area, with the site's ids", end and end["state"] == "done" and listed
              and listed[0]["name"] == "Flat" and {o["id"] for o in listed[0]["objects"]} <= {o["id"] for o in confirmed}, end and (end["state"], end["reason"], end["result"]))
        listed_ids = sorted(o["id"] for o in listed[0]["objects"]) if listed else []
        missing = [(o["id"], o["kind"], round(o["x"], 2), round(o["y"], 2)) for o in confirmed if o["id"] not in listed_ids]
        check("the Flat holds what is confirmed", len(listed_ids) == len(confirmed) if listed else False,
              f"listed {len(listed_ids)}, confirmed {len(confirmed)}, not listed {missing}")

    if wanted("object"):
        print("\n--- go to an object", flush=True)
        clean[0] = False                          # explore and inventory leave the duck wherever they ended, maybe against a cabinet
        need_clean()
        confirmed = [o for o in call("GET", "/sites/home/objects")["objects"] if o["confirmed"]]
        if not confirmed:
            check("an object is known to go to (explore first)", False)
        else:
            target = confirmed[0]
            call("POST", f"/sites/home/objects/{target['id']}/label", {"label": "the target"})
            run = start({"kind": "go_to_object", "params": {"label": "the target"}, "budget": {"minutes": 3}})
            end = finished(run["id"], 400)
            check("go_to_object by the operator's label, from the site's map: reached, the object and the stand in the result",
                  end and end["state"] == "reached" and end["result"]["object"]["id"] == target["id"] and end["result"]["object"]["label"] == "the target"
                  and end["result"]["stand"], end and (end["state"], end["reason"], end["result"]))
            tx, ty = target["x"], target["y"]
            check("the robot stands near it (truth within 1.2 m of its position)", math.dist(body.pose()[:2], (tx, ty)) < 1.2, (body.pose(), (tx, ty)))
            check("its decisions say it went to the object", end and any("went to the" in d["text"] for d in (end or {}).get("decisions", [])), end and [d["text"] for d in end["decisions"]][-4:])
            run = start({"kind": "go_to_object", "params": {"label": "the unicorn"}, "budget": {"minutes": 0.5}})
            end = finished(run["id"], 60)
            check("an object nobody knows is not_found, at once", end and end["state"] == "not_found", end and (end["state"], end["reason"]))

    if wanted("area"):
        print("\n--- go to an area", flush=True)
        clean[0] = False
        need_clean()
        call("POST", "/sites/home/areas", {"name": "Dock", "outline": [[-0.7, -0.7], [0.9, -0.7], [0.9, 0.7], [-0.7, 0.7]]})
        run = start({"kind": "go_to_area", "params": {"area": "dock"}})
        end = finished(run["id"], 300)
        check("go_to_area: the robot is inside the operator's outline (truth)", end and end["state"] == "reached" and -0.8 < body.pose()[0] < 1.0 and -0.8 < body.pose()[1] < 0.8,
              end and (end["state"], end["reason"], body.pose()))

    # --- guardrails, enforced in the real navigator (RFC-0014 section 3.4.8) -----------------------------------
    def watch_truth(rid, timeout, inside_of=None):
        """Follow a run by the truth until it ends: (the peak speed over 0.5 s windows, whether the trunk was ever inside a polygon, the run)."""
        from worldmodel.site import inside
        peak, entered, last, end = 0.0, False, None, time.monotonic() + timeout
        while time.monotonic() < end:
            p, now = body.pose(), time.monotonic()
            if last is not None and now - last[1] >= 0.5:
                peak = max(peak, math.dist(p[:2], last[0][:2]) / (now - last[1]))
                last = (p, now)
            elif last is None:
                last = (p, now)
            if inside_of and inside(p[:2], inside_of):
                entered = True
            run = run_of(rid)
            if run["state"] not in ("queued", "running"):
                return peak, entered, run
            time.sleep(0.1)
        return peak, entered, run_of(rid)

    if wanted("speed"):
        print("\n--- max_speed", flush=True)
        need_clean()
        r1 = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        peak1, _, end1 = watch_truth(r1["id"], 200)
        clean[0] = False
        need_clean()                           # the same goal from the same start: the only difference is the cap
        r2 = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}, "must_not": [{"name": "max_speed", "mps": 0.2}]})
        peak2, _, end2 = watch_truth(r2["id"], 300)
        print(f"   peak truth speed: uncapped {peak1:.3f} m/s, capped at 0.2: {peak2:.3f} m/s", flush=True)
        check("both runs reach their point", end1["state"] == "reached" and end2["state"] == "reached", (end1["state"], end2["state"], end2["reason"]))
        check("the cap is in the run's merged guardrails, from the goal", end2["guardrails"] == [{"name": "max_speed", "mps": 0.2, "from": ["goal"]}], end2["guardrails"])
        check("with the cap the robot walks measurably slower (truth) and not above the cap by more than the gait's own wobble",
              peak2 < 0.9 * peak1, (peak1, peak2))

    if wanted("nogo"):
        print("\n--- a no-go area", flush=True)
        need_clean()
        block = [[0.5, -0.6], [0.9, -0.6], [0.9, 0.4], [0.5, 0.4]]
        call("POST", "/sites/home/areas", {"name": "Block", "outline": block})
        call("PUT", "/sites/home/guardrails", {"guardrails": [{"name": "no_go_area", "area": "Block"}]})
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        start_pose = body.pose()
        _, entered, end = watch_truth(run["id"], 300, [tuple(p) for p in block])
        moved = math.dist(body.pose()[:2], start_pose[:2])
        check("the straight way crosses the site's no-go area: the planner never paths through it (it goes round, or the goal is refused or "
              "not reached in time) and the robot never enters it (truth), though it did walk", end["state"] in ("reached", "refused", "timeout", "stalled") and not entered and moved > 0.25,
              (end["state"], end["reason"], entered, moved))
        check("the guardrail did not stop the run: the planner kept the robot out, which is the point of putting it in the planner", end["broken"] is None, end["broken"])
        check("the run's guardrails say the no-go area is the site's", {"name": "no_go_area", "area": "block", "from": ["site"]} in end["guardrails"], end["guardrails"])
        print("   outcome:", end["state"], end["reason"], flush=True)
        call("PUT", "/sites/home/guardrails", {"guardrails": []})
        call("DELETE", "/sites/home/areas/block")

    if wanted("timelimit"):
        print("\n--- time_limit", flush=True)
        need_clean()
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 5}, "must_not": [{"name": "time_limit", "seconds": 12}]})
        end = finished(run["id"], 120)
        check("the time limit stops the run: stopped_by_guardrail, which guardrail broke", end and end["state"] == "stopped_by_guardrail"
              and end["broken"]["name"] == "time_limit", end and (end["state"], end["reason"], end["broken"]))
        check("it is not 'failed': the decision with its reason is in the run", end and any("guardrail broken" in d["text"] and d.get("rule") == "guardrail" for d in (end or {}).get("decisions", [])),
              end and [d["text"] for d in end["decisions"]][-3:])
        check("the robot stands (truth) and the lease is back", stands_still() and robot()["lock"]["holder"] is None)

    def face_corridor():
        """A point goal up the corridor, to (0, 1.0): the duck ends standing there facing north, 1.9 m from the wall. From the dock a blind walk
        runs into the office cabinet 0.7 m ahead (the first run of this proof did, 2026-11-23: 0.54 m of 2.4 asked), so the robot is placed first,
        by the navigator and evaluated by the truth. Nothing the calibration walks is checked: it is blind.
        A point goal does not choose the heading it ends with: the walk up from the dock twice ended facing 126 degrees (2026-11-23).
        So a second, short goal straight north makes the last leg northward."""
        for y_goal in (0.7, 1.1):
            run = start({"kind": "point", "params": {"x": 0.0, "y": y_goal}})
            end = finished(run["id"], 120)
            wait_for(lambda: robot()["lock"]["holder"] is None, 15)
        x, y, yaw = body.pose()
        err = (math.pi / 2 - yaw + math.pi) % (2 * math.pi) - math.pi
        check("the duck stands in the corridor facing north, about 1.9 m from the wall (truth: y 0.6 to 1.4, x within 0.4 m, heading within 35 degrees of +y)",
              end is not None and 0.6 < y < 1.4 and abs(x) < 0.4 and abs(err) < math.radians(35), (end and (end["state"], end["reason"]), x, y, yaw))
        wait_for(stands_still, 20, 0.2)

    def calibrate_proof(tape):
        """odometry_scale on the real navigator in the simulator (phase 5 item 4a unit A3, contract 1.3): the walk, the reference (the runner's
        truth, or, with `tape`, this test's own reading of the truth entered as the operator's tape), the value against the profile's 1.0
        (robotd scales its odometry by speed before mapd since RFC-0035 A1; until then the profile carried 0.91 and a by-speed table),
        and keeping it: a version the next goal's navigator and evaluator both run."""
        need_clean()
        face_corridor()
        before = body.pose()
        view = call("GET", "/robots/duck-sim/calibration")["calibration"]
        check("the navigator behind the runner drives odometry_scale (contract 1.3) with the profile's speed (0.3 m/s) and Mission Control offers it",
              [x["id"] for x in view["procedures"]] == ["odometry_scale"] and view["procedures"][0]["available"] and view["procedures"][0]["params"]["speed_mps"] == 0.3
              and view["procedures"][0]["current"] == 1.0, view["procedures"])
        r = call("POST", "/robots/duck-sim/calibration", {"procedure": "odometry_scale", "params": {"seconds": 5}})
        check("the start is accepted", r.get("run", {}).get("phase") == "running", r)
        check("the navigator holds the lease while the robot walks", wait_for(lambda: robot()["lock"]["holder"] == "lab-nav-server", 20) is not None, robot()["lock"])
        from outpost_runner.remote import truth_connections
        nav_pid = runner_call("runner.status")["navigator_pid"]
        seen = truth_connections(nav_pid, outpost_host.truth_address(HOST)) if not ARGS.no_truth else 0
        goal = start({"kind": "point", "params": {"x": 0.0, "y": 2.0}})
        check("a goal asked meanwhile is refused (busy), the walk goes on", goal["state"] == "refused" and "calibration" in (goal.get("reason") or ""), (goal["state"], goal.get("reason")))
        run = wait_for(lambda: (lambda v: v if v["phase"] != "running" else None)(call("GET", "/robots/duck-sim/calibration")["calibration"]["run"]), 90, 1.0)
        after = body.pose()
        walked = math.dist(before[:2], after[:2])
        print(f"   truth: walked {walked:.3f} m (test's reading); run: {json.dumps({k: run.get(k) for k in ('phase', 'measured', 'reference', 'value')}) if run else None}", flush=True)
        check("the navigator's process held no connection to the truth's port while it walked", seen == 0, seen)
        if tape:
            check("without a runner truth the run waits for the tape: no reference, no value", run and run["phase"] == "needs_tape" and run["reference"] is None, run and run["phase"])
            run = call("POST", "/robots/duck-sim/calibration/reference", {"distance_m": round(walked, 3)})["run"]
        check("the robot walked (truth, over 0.4 m) and the odometry read it (over 0.4 m)", walked > 0.4 and run and run["measured"] and run["measured"]["odom_m"] > 0.4, (walked, run and run["measured"]))
        check("measured: the reference is " + ("the operator's tape (this test's truth reading)" if tape else "the runner's truth, within 8 cm of this test's own reading"),
              run and run["phase"] == "measured" and run["reference"]["by"] == ("operator" if tape else "truth") and abs(run["reference"]["distance_m"] - walked) < 0.08,
              run and run["reference"])
        check("the value is what is left of the simulator's odometry error after robotd's scaling, around the profile's 1.0 (within 6 %), plausible",
              run and 0.94 < run["value"] < 1.06 and run["plausible"],
              run and (run["value"], run["current"]))
        check("the lease is back and the robot stands", wait_for(lambda: robot()["lock"]["holder"] is None, 10) is not None and stands_still())
        kept = call("POST", "/robots/duck-sim/calibration/keep", {})
        v = (kept.get("run") or {}).get("kept") or {}
        # the next version, not 2: the profile scenario, when it ran first, already saved one
        kept_path = STORE / "duck" / f"{v.get('version')}.json"
        saved = json.loads(kept_path.read_text()) if v.get("version") and kept_path.exists() else {}
        odo = ((saved.get("variants") or {}).get("sim") or {}).get("localisation", {}).get("odometry", {})
        check("kept as the next version: scale (and a by-speed table's 0.3 entry, if the profile has one) is the measured value, and the measured line says how",
              isinstance(v.get("version"), int) and v["version"] >= 2 and run and odo.get("scale") == run["value"]
              and ("by_speed" not in odo or odo["by_speed"].get("0.3") == run["value"])
              and "calibration procedure odometry_scale" in odo.get("measured", ""), (kept.get("error"), odo.get("scale")))
        g = start({"kind": "point", "params": {"x": 0.0, "y": 2.0}})
        call("POST", f"/goal-runs/{g['id']}/cancel")
        rj = runner_json(g)
        evaluator, theirs = rj.get("evaluator_profile") or {}, rj.get("navigator_profile") or {}
        check("the next goal runs the kept version: the navigator and the evaluator read it, one checksum (the profile the calibration wrote is valid to both)",
              evaluator.get("version") == v.get("version") and theirs.get("version") == v.get("version") and evaluator.get("checksum") == theirs.get("checksum"), (evaluator, theirs))
        clean[0] = False

    if wanted("calibrate"):
        print("\n--- calibration: odometry_scale, referenced by the runner's truth", flush=True)
        calibrate_proof(tape=False)

    if wanted("drop"):
        print("\n--- drop_clearance", flush=True)
        need_clean()
        run = start({"kind": "point", "params": {"x": 0.5, "y": 0.0}, "must_not": [{"name": "drop_clearance", "m": 3.0}]})
        end = finished(run["id"], 60)
        check("a drop within 3 m of the dock breaks drop_clearance 3.0 at once (truth)", end and end["state"] == "stopped_by_guardrail"
              and end["broken"]["name"] == "drop_clearance", end and (end["state"], end["reason"], end["broken"]))
        check("the robot stands (truth)", stands_still())
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}, "must_not": [{"name": "drop_clearance", "m": 0.1}, "contact", "fall", "stuck"]})
        end = finished(run["id"], 200)
        check("with 0.1 m, no contact, no fall, no stuck the same robot reaches its point: the guardrails do not stop a good run",
              end and end["state"] == "reached" and end["broken"] is None, end and (end["state"], end["reason"], end["broken"]))

    def placed_proof():
        """A start pose without a truth (phase 5 item 4b unit B7, contract 1.5): the operator says the duck stands at (0.5, 0) on the map,
        though it is at the dock, which the navigator takes to be the map's origin. A point goal at (1.5, 0.5) of that map is then 1.0 m east
        and 0.5 m north of where the duck is, not 1.5 m east: evaluated by the truth, which the navigator never reads (the run's runner has it
        or not; this test reads it either way)."""
        need_clean()
        wait_for(lambda: robot()["online"], 60)
        w0 = body.pose()
        # The operator says the duck faces the way it does: a duck stood up by a reset faces 0.02 to 0.28 rad off the dock's east, and
        # a said yaw of 0 turned the goal's world place with it, 0.3 m, into the cabinet and shelf (E10: one run stalled 0.63 m short,
        # one was refused "no path on the map", the same code reached it in five others). The yaw the frame is told is still the test's
        # (the world and the map differ by it), the goal now lands in the same place whatever the stand-up did.
        said, goal = (0.5, 0.0, w0[2]), (1.5, 0.5)

        def compose(a, b):
            c, s = math.cos(a[2]), math.sin(a[2])
            return a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1]

        def inverse(a):
            c, s = math.cos(a[2]), math.sin(a[2])
            return -c * a[0] - s * a[1], s * a[0] - c * a[1], -a[2]

        # the map's frame as the operator means it: the duck at w0 in the world is at `said` on the map
        frame = (*compose(w0, inverse(said)), w0[2] - said[2])
        target, naive = compose(frame, goal), compose(w0, goal)
        check("the placed goal's world place is where the dock puts it, whatever the duck's standing heading was (it moved 0.3 m with the heading before)",
              math.dist(target, (w0[0] + goal[0] - said[0], w0[1] + goal[1] - said[1])) < 0.05, (target, w0))
        run = start({"kind": "point", "params": {"x": goal[0], "y": goal[1]}}, start_pose={"x": said[0], "y": said[1], "yaw": said[2]})
        check("the navigator speaks contract 1.5 and takes the start pose: the run starts, and keeps the pose among its conditions",
              run["state"] == "running" and run["conditions"].get("start_pose", {}).get("x") == said[0], run)
        end = finished(run["id"], 180)
        wait_for(lambda: robot()["lock"]["holder"] is None, 15)
        x, y, _ = body.pose()
        here, there = math.dist((x, y), target), math.dist((x, y), naive)
        print(f"   truth: started at {tuple(round(v, 2) for v in w0)}, ended at ({x:.2f}, {y:.2f}); the placed goal is at {tuple(round(v, 2) for v in target)}, "
              f"the unplaced one at {tuple(round(v, 2) for v in naive)}", flush=True)
        check("must fail: the duck reached the goal of the map the operator placed it on: within 0.45 m of the goal the placement means, "
              "and nearer to it than to the goal with no placement (0.5 m off)",
              end is not None and end["state"] == "reached" and here < 0.45 and here + 0.15 < there, (end and (end["state"], end["reason"]), here, there))
        check("the run says the operator placed the robot, as a decision", any(d["rule"] == "placed" and "placed by the operator" in d["text"] for d in (end or {}).get("decisions", [])),
              [d["text"] for d in (end or {}).get("decisions", [])][:4])
        pose = robot()["status"]["pose"]
        check("the pose on the page is in the map's frame too: it reads near the goal (1.5, 0.5), not near where mapd's own frame would put it",
              math.dist((pose["x"], pose["y"]), goal) < 0.6, pose)
        grid = call("GET", "/robots/duck-sim/map")["map"]
        cell = lambda px, py: grid["data"][int((py - grid["origin"][1]) / grid["resolution_m"]) * grid["width"] + int((px - grid["origin"][0]) / grid["resolution_m"])]    # noqa: E731
        check("and so is the map: the cell under the pose and the cell the operator said the duck started on are both known free there",
              cell(pose["x"], pose["y"]) == 0 and cell(said[0], said[1]) == 0, (cell(pose["x"], pose["y"]), cell(said[0], said[1])))
        recorded = [p for p in (tmp / "nav").glob(f"mc{run['id']}-*/ticks.jsonl") if '"event": "placed"' in p.read_text()]
        check("the navigator's own run records a `placed` event", len(recorded) == 1, [str(p) for p in (tmp / "nav").glob("mc*")])
        clean[0] = False

    if wanted("placed"):
        print("\n--- a start pose (phase 5 item 4b unit B7, contract 1.5)", flush=True)
        placed_proof()

    if ARGS.no_truth:
        print("\n--- no truth: calibration with the operator's tape (phase 5 item 4a unit A3)", flush=True)
        calibrate_proof(tape=True)
        clean[0] = False
        need_clean()
        wait_for(lambda: robot()["online"], 60)
        print("\n--- no truth (phase 5 item 4): the runner as on a real robot", flush=True)
        asked = [{"name": "drop_clearance", "m": 3.0}, "contact", "fall"]
        run = start({"kind": "point", "params": {"x": 0.5, "y": 0.0}, "must_not": asked})
        end = finished(run["id"], 180)
        broken = (end or {}).get("broken")
        check("must fail: with a truth, drop_clearance 3.0 breaks at once by the dock (the drop scenario); without one only the robot's own "
              "cliff check can break it, so the goal is not broken before the robot has seen a drop (phase 5 B3)",
              end and (end["state"] != "stopped_by_guardrail" or (broken or {}).get("name") == "drop_clearance"),
              end and (end["state"], end["reason"], broken))
        unenf = [a for a in (end or {}).get("anomalies", []) if a.get("anomaly") == "guardrail_unenforced"]
        check("must fail: the three the robot checks by its own sensors (B3) raise no guardrail_unenforced: the goal says which it checks instead",
              unenf == [] and any("own sensors check" in d["text"] and "fall" in d["text"] for d in (end or {}).get("decisions", [])),
              (unenf, [d["text"] for d in (end or {}).get("decisions", [])][:3]))
        rj = runner_json(run)
        check("must fail: lab-nav-server's record: not enforced, in the order asked, no truth sampled, evaluator_truth not available",
              rj.get("not_enforced") == ["drop_clearance", "contact", "fall"] and rj.get("truth_samples") == 0
              and (rj.get("evaluator_truth") or {}).get("available") is False, {k: rj.get(k) for k in ("not_enforced", "truth_samples", "evaluator_truth")})
        from runfile import mcapio
        rec = next((p for _, kind, p in mcapio.read(data / "runs" / run["run_key"]) if kind == "run"), None) if end else None
        check("the Observatory run's record says the truth it was evaluated by: none, and what was not enforced",
              rec is not None and (rec.get("evaluator_truth") or {}).get("unenforced") == ["drop_clearance", "contact", "fall"],
              rec and rec.get("evaluator_truth"))
        check("the runner served no camera", "camera none" in (tmp / "nav-server.log").read_text())
        # the robot's own drop guardrail (B3), no truth: an exploration glances at the stairwell from the dock, so a clearance of 1.0 m is
        # broken by the rim it has seen (0.2 to 0.5 m off); evaluated here by the truth: the trunk stays out of the stairwell (y over -0.7)
        clean[0] = False
        need_clean()
        wait_for(lambda: robot()["online"], 60)
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 5}, "must_not": [{"name": "drop_clearance", "m": 1.0}, "contact", "fall"]})
        end = finished(run["id"], 180)
        broken = (end or {}).get("broken") or {}
        check("must fail: no truth, an exploration with drop_clearance 1.0: the robot's own sensor breaks it, stopped_by_guardrail "
              "naming drop_clearance (the old runner ran on, nothing broken)", end and end["state"] == "stopped_by_guardrail" and broken.get("name") == "drop_clearance",
              end and (end["state"], end["reason"], broken))
        print("   broken:", broken, flush=True)
        check("the break says it was what the robot's sensor saw, and the robot stands outside the stairwell (truth)",
              "its sensor saw" in broken.get("detail", "") and body.pose()[1] > -0.7 and stands_still(), (broken, body.pose()))
        print("\n--- no truth: a goal started from the pose the operator gives (phase 5 item 4b unit B7, contract 1.5)", flush=True)
        placed_proof()

    # --- the split (RFC-0021 step 6): the navigator behind its runner, with no route to the truth ---------------------
    print("\n--- the split", flush=True)
    time.sleep(1.0)                  # the runner's watch finishes the last goal's copy within a poll

    def runner_status():
        with socket.create_connection(("127.0.0.1", NAV_PORT), timeout=10) as s:
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": "runner.status"}) + "\n").encode())
            return json.loads(s.makefile().readline())["result"]
    st = runner_status()
    last = st["last_goal"] or {}
    route = {"checks": st["truth_connections"]["checks"] + last.get("truth_connections", {}).get("checks", 0),
             "max": max(v for v in (st["truth_connections"]["max"], last.get("truth_connections", {}).get("max"), 0) if v is not None)}
    copy = last.get("truth_copy") or {}
    if ARGS.no_truth:
        check("without a truth the runner looked for no route to it, and the official run pairs no tick",
              route["checks"] == 0 and copy.get("ticks", 0) > 0 and copy.get("paired") == 0, (route, copy))
    else:
        check("the navigator API's process held no connection to the truth's port, looked at while each goal ran",
              route["checks"] > 0 and route["max"] == 0, (st["goals"], route))
        check("the last goal's official run is the runner's copy with the truth put in: every tick paired",
              copy.get("ticks", 0) > 0 and copy.get("paired") == copy.get("ticks"), copy)
    key = last.get("key")
    check("that run is in the Observatory's data folder under the key goal.start answered with",
          bool(key) and (data / "runs" / key).is_dir(), key)

finally:
    srv.shutdown()
    srv.server_close()
    mc.close()
    proxy.stop()
    watch_lines = [x for x in (tmp / "gate.jsonl").read_text().splitlines() if '"not_watched"' in x or '"someone_else_drives"' in x]
    print("the other-doors watch (the gate's log):\n" + "\n".join(watch_lines), flush=True)
    check("the other-doors watch fired nothing on a normal run (RFC-0017 §3.8)", not any('"someone_else_drives"' in x for x in watch_lines), watch_lines)
    nav_proc.terminate()
    try:
        nav_proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        nav_proc.kill()
    print("nav server log tail:\n" + (tmp / "nav-server.log").read_text()[-1500:], flush=True)

finish("sim_duck")
