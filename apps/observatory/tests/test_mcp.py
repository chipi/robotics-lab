"""The Observatory's MCP server (apps/observatory/src/observatory/mcp_server.py): read only, a client of the HTTP API through an
allow-list of GET routes, no path of its own. A real Observatory on a temporary data folder with two runs; every tool through the MCP
client (in-process), once over stdio (`observatory mcp`), and the must-fail checks: no tool reaches a non-GET route or a route outside
the list. Run: cd apps/observatory && uv run python tests/test_mcp.py"""

import asyncio
import json
import re
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from helpers import Checks, T0_NS, catalog, make_run, run_record, scene, serve, tick
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters
from observatory.mcp_server import ALLOWED, LIMIT, Api, Refused, build_server
from runfile import keys, mcapio, scenefile

check = Checks("OBSERVATORY MCP")
HEAD = [(0.0, "epoch", {"map_to_world": [1.0, 0.0, 0.0]})]


async def tool(c, name, /, **args):
    r = await c.call_tool(name, args)
    text = r.content[0].text if r.content else ""
    try:
        return r.is_error, json.loads(text)
    except json.JSONDecodeError:
        return r.is_error, text


class Spy(BaseHTTPRequestHandler):
    """An upstream that records every request it gets: what the server calls, whatever the tool."""
    seen: list = []

    def log_message(self, *a):
        pass

    def _h(self):
        Spy.seen.append((self.command, self.path))
        body = b'[]' if self.path.split("?")[0].endswith("/runs") else b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = _h


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(scene("empty-floor"))
    # r1 was judged: the evaluator failed it (a challenge run's navigator ends with its own word, not the evaluator's; STABILIZE-E, E1b)
    make_run(data, "duck/empty-floor/r1", HEAD + [tick(1.0, 0.0), tick(1.1, 0.03), (1.5, "event", {"kind": "trapped", "text": "trapped"}),
                                          (1.8, "event", {"kind": "evaluated", "text": "evaluated FAIL", "notable": True, "t_src": None,
                                                          "raw": {"pass": False, "why": "never reached the goal"}}),
                                          (2.0, "end", {"verdict": "trapped"})], started_at_ns=T0_NS)
    make_run(data, "rover/empty-floor/r2", HEAD + [tick(1.0, 0.0), tick(1.1, 0.05), (2.0, "end", {"verdict": "done"})], started_at_ns=T0_NS + 100 * 10**9)
    httpd, URL = serve(cat)

    spy = ThreadingHTTPServer(("127.0.0.1", 0), Spy)
    spy.daemon_threads = True
    threading.Thread(target=spy.serve_forever, daemon=True).start()
    SPY = f"http://127.0.0.1:{spy.server_address[1]}"

    async def main():
        async with Client(build_server(URL)) as c:
            listed = (await c.list_tools()).tools
            names = {t.name for t in listed}
            check("the tools: runs, one run, its events, state, presence, semantic, compare, scenes, robots, health", {
                "list_runs", "get_run", "get_run_events", "get_run_state", "get_run_presence", "get_run_semantic", "compare_runs",
                "list_scenes", "get_scene", "list_robots", "get_robot", "get_health"} <= names, sorted(names))
            check("every tool says what it does", all(t.description for t in listed))
            lr = next(t for t in listed if t.name == "list_runs").input_schema["properties"]["limit"]
            check("list_runs shows the newest 50 unless asked for another number", lr.get("default") == LIMIT == 50, lr)
            check("no tool writes: nothing about video, index, archive, control, import, repair, compact",
                  not any(re.search(r"video|render|index|archive|control|import|repair|compact|delete|write|start|rebuild", n) for n in names), sorted(names))
            check("no tool is named for the archive: it has no read-only HTTP route", not any(re.search("archive", n) for n in names))
            # the MCP review, 2026-12-07: the page's clearance line, tightest point and found anomalies (stages 3 to 5) each have a GET route
            check("must fail: the clearance line, the tightest point and the found anomalies are tools, as the page shows them",
                  {"get_run_clearance", "get_run_tightest", "get_run_found_anomalies"} <= names, sorted(names))
            desc = {t.name: t.description for t in listed}
            said = build_server(URL).instructions
            check("must fail: the server's instructions do not say the anomaly findings are not available (the found-anomalies route serves them since stage 4)",
                  "get_run_found_anomalies" in said and not re.search(r"[Aa]nomaly findings[^.]*not available", said), said)
            check("must fail: the instructions do not send an agent to the whole run list first", "Start with get_health and list_runs" not in said, said)
            check("must fail: get_run_events says an alert or a contact is written as an enter and an exit (the page counts the pair once)",
                  "enter" in desc.get("get_run_events", "") and "exit" in desc.get("get_run_events", ""), desc.get("get_run_events"))

            err, j = await tool(c, "get_health")
            check("get_health: the index status", not err and j["ok"] is True and j["runs"] == 2, j)
            err, j = await tool(c, "list_runs")
            check("list_runs: both runs", not err and {r["key"] for r in j["runs"]} == {"duck/empty-floor/r1", "rover/empty-floor/r2"}, j)
            out = {r["key"]: r.get("outcome") for r in j["runs"]} if not err else j
            check("list_runs carries the evaluator's verdict (outcome), not only the navigator's word; a run with none says none",
                  out == {"duck/empty-floor/r1": "fail", "rover/empty-floor/r2": None}, out)
            check("must fail: list_runs says how many runs matched, beside the ones it shows", not err and j.get("total") == 2, {k: v for k, v in j.items() if k != "runs"})
            err, j = await tool(c, "list_runs", outcome="fail")
            check("must fail: list_runs by the evaluator's verdict (outcome fail)", not err and [r["key"] for r in j["runs"]] == ["duck/empty-floor/r1"], j)
            err, j = await tool(c, "list_runs", outcome="none")
            check("must fail: list_runs, outcome none: the runs nobody judged", not err and [r["key"] for r in j["runs"]] == ["rover/empty-floor/r2"], j)
            err, j = await tool(c, "list_runs", outcome="won")
            check("list_runs: an outcome that is not one of pass, fail, no_verdict, none is an error naming them", err and "no_verdict" in str(j), j)
            err, j = await tool(c, "list_runs", limit=1)
            check("must fail: list_runs with a limit: the newest that many, and the number that matched",
                  not err and [r["key"] for r in j["runs"]] == ["rover/empty-floor/r2"] and j["total"] == 2, j)
            err, j = await tool(c, "list_runs", limit=0)
            check("list_runs: a limit under 1 is an error", err, j)
            err, j = await tool(c, "list_runs", robot="duck")
            check("list_runs by robot", not err and [r["key"] for r in j["runs"]] == ["duck/empty-floor/r1"], j)
            err, j = await tool(c, "list_runs", scene="empty-floor", status="ended")
            check("list_runs by scene and status", not err and len(j["runs"]) == 2, j)
            err, j = await tool(c, "list_runs", kind="exploration")
            check("list_runs by kind", not err and len(j["runs"]) == 2, j)
            err, j = await tool(c, "list_runs", kind="nothing")
            check("list_runs by a kind nobody has: none", not err and j == {"runs": [], "total": 0}, j)
            err, j = await tool(c, "list_runs", started_after_ns=T0_NS + 50 * 10**9)
            check("list_runs by time (after)", not err and [r["key"] for r in j["runs"]] == ["rover/empty-floor/r2"], j)
            err, j = await tool(c, "list_runs", started_before_ns=T0_NS + 50 * 10**9)
            check("list_runs by time (before)", not err and [r["key"] for r in j["runs"]] == ["duck/empty-floor/r1"], j)
            err, j = await tool(c, "get_run", robot="duck", scene="empty-floor", run="r1")
            check("get_run: the summary with status", not err and j["status"] == "ended" and j["robot"]["name"] == "duck", j.get("status") if isinstance(j, dict) else j)
            check("get_run carries the evaluator's verdict (outcome)", not err and j.get("outcome") == "fail", j.get("outcome") if isinstance(j, dict) else j)
            err, j = await tool(c, "get_run_events", robot="duck", scene="empty-floor", run="r1")
            check("get_run_events", not err and any(e.get("kind") == "trapped" for e in j["events"]), j)
            err, j = await tool(c, "get_run_events", robot="duck", scene="empty-floor", run="r1", kinds="nothing")
            check("get_run_events filtered by kind", not err and j in ({"runs": []}, {"events": []}), j)
            err, j = await tool(c, "get_run_state", robot="duck", scene="empty-floor", run="r1", t=1.0)
            check("get_run_state at t", not err and isinstance(j, dict) and "belief_map" in j, j)
            err, j = await tool(c, "get_run_presence", robot="duck", scene="empty-floor", run="r1")
            check("get_run_presence", not err and isinstance(j, dict) and j, j)
            err, j = await tool(c, "get_run_semantic", robot="duck", scene="empty-floor", run="r1")
            check("get_run_semantic: empty for a run without a map", not err and j == {"objects": [], "sightings": []}, j)
            err, j = await tool(c, "compare_runs", a="duck/empty-floor/r1", b="rover/empty-floor/r2")
            check("compare_runs: both summaries side by side, and it says there is no diff route",
                  not err and j["a"]["key"] == "duck/empty-floor/r1" and j["b"]["key"] == "rover/empty-floor/r2" and "no compare" in j["note"].lower(), j)
            check("must fail: compare_runs leaves out the stream and signal lists (get_run has them; they were 30 of a real run's 48 KB)",
                  not err and not ({"streams", "signals"} & (set(j["a"]) | set(j["b"]))) and j["a"]["outcome"] == "fail", sorted(j["a"]) if not err else j)
            err, j = await tool(c, "compare_runs", a="duck/empty-floor", b="rover/empty-floor/r2")
            check("compare_runs: a key that is not robot/scene/run is an error", err, j)
            err, j = await tool(c, "list_scenes")
            check("list_scenes", not err and j["scenes"][0]["id"] == "empty-floor", j)
            s = j["scenes"][0] if not err else {}
            check("must fail: list_scenes counts each scene's runs by the evaluator's verdict and names the newest, without listing them",
                  s.get("runs") == 2 and s.get("outcomes") == {"pass": 0, "fail": 1, "no_verdict": 0, "none": 1}
                  and s.get("newest") == "rover/empty-floor/r2", s)
            err, j = await tool(c, "list_scenes", runs=True)
            check("list_scenes with runs: each scene's runs, as the API lists them", not err and len(j["scenes"][0]["runs"]) == 2, j)
            # the page's routes, passed through as they are: what the tool answers is what the page reads
            run_url = f"{URL}/api/v1/runs/duck/empty-floor/r1"
            for name, route, extra in [("get_run_clearance", "/clearance", {}), ("get_run_tightest", "/tightest", {}),
                                       ("get_run_found_anomalies", "/anomalies", {}),
                                       ("get_run_found_anomalies", "/anomalies?on=missed_obstacle&off=dithering", {"on": "missed_obstacle", "off": "dithering"})]:
                with urllib.request.urlopen(run_url + route, timeout=60) as resp:
                    page = json.loads(resp.read())
                err, j = await tool(c, name, robot="duck", scene="empty-floor", run="r1", **extra)
                check(f"must fail: {name}{' ' + str(extra) if extra else ''} answers what the page reads from {route}", not err and j == page, (j, page))
            err, j = await tool(c, "get_scene", scene="empty-floor")
            check("get_scene", not err and j["id"] == "empty-floor", j)
            err, j = await tool(c, "list_robots")
            check("list_robots: the descriptions", not err and any(r["name"] == "duck" for r in j["robots"]), j)
            err, j = await tool(c, "get_robot", robot="duck")
            check("get_robot: its description", not err and j["name"] == "duck" and j["links"], str(j)[:200])
            err, j = await tool(c, "get_run", robot="duck", scene="empty-floor", run="nope")
            check("an API error comes back as an error with its message", err and "no run" in j, j)
            err, j = await tool(c, "get_run", robot="duck", scene="empty-floor", run="r1/frames")
            check("an id with a slash cannot make another route", err, j)
            err, j = await tool(c, "get_run", robot="..", scene="empty-floor", run="r1")
            check("a dot-dot id is refused or not found, never another route", err, j)
            err, j = await tool(c, "post_video")
            check("there is no tool that starts a video", err and "Unknown tool" in str(j), j)

        # --- every tool, aimed at a spy: only GETs on listed routes ------------------------------------------
        async with Client(build_server(SPY)) as c:
            args = {"robot": "duck", "scene": "empty-floor", "run": "r1", "t": 1.0, "kinds": "a,b", "a": "duck/empty-floor/r1", "b": "rover/empty-floor/r2",
                    "started_after_ns": 1, "started_before_ns": 2, "kind": "x", "status": "ended", "on": "near_miss", "off": "dithering",
                    "outcome": "fail", "limit": 1, "runs": True}
            for t in (await c.list_tools()).tools:
                props = t.input_schema.get("properties", {})
                await c.call_tool(t.name, {k: v for k, v in args.items() if k in props})
        check("every tool, called, made only GETs", Spy.seen and {m for m, _ in Spy.seen} == {"GET"}, sorted(set(Spy.seen))[:6])
        check("every call went to /api/v1 and to a listed route", all(any(rx.match(p.split("?")[0].removeprefix("/api/v1")) for m, rx in ALLOWED) for _, p in Spy.seen)
              and all(p.startswith("/api/v1/") for _, p in Spy.seen), Spy.seen)

    async def over_stdio():
        params = StdioServerParameters(command=sys.executable, args=["-m", "observatory.cli", "mcp", "--url", URL])
        async with Client(params) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            err, j = await tool(c, "get_health")
            check("over stdio (`observatory mcp`): the same tools and answers", "list_runs" in names and not err and j["runs"] == 2, names)
        async with Client(StdioServerParameters(command=sys.executable, args=["-m", "observatory.cli", "mcp", "--url", "http://127.0.0.1:9"])) as c:
            err, j = await tool(c, "get_health")
            check("with the Observatory down the error says so", err and "unreachable" in j, j)

    asyncio.run(main())
    asyncio.run(over_stdio())

    # --- the allow-list is the only way out: the guard, without MCP ------------------------------------------------
    api = Api(URL)
    for method, path in [("POST", "/runs/duck/empty-floor/r1/video"), ("PUT", "/runs/duck/empty-floor/r1"), ("DELETE", "/runs/duck/empty-floor/r1"),
                         ("POST", "/runs"), ("POST", "/health"), ("GET", "/control/api/v1/robots"), ("GET", "/videos/abc"),
                         ("GET", "/videos/abc/file"), ("GET", "/render"), ("GET", "/runs/duck/empty-floor/r1/live"),
                         ("GET", "/runs/duck/empty-floor/r1/frames"), ("GET", "/runs/duck/empty-floor/r1/signals"), ("GET", "/runs/duck/empty-floor/r1/sensor"),
                         ("GET", "/robots/duck/meshes/body.stl"), ("GET", "/watch/duck/empty-floor/r1"), ("GET", "/web/three/"), ("GET", "/"),
                         ("GET", "/runs/duck/empty-floor/r1/x/y"), ("GET", "/../etc/passwd"), ("get", "/health")]:
        try:
            api.call(method, path)
            ok = False
        except Refused as e:
            ok = "refused" in str(e)
        check(f"the allow-list refuses {method} {path}", ok)
    check("every allowed route is a GET", all(m == "GET" for m, _ in ALLOWED), [m for m, _ in ALLOWED])
    Spy.seen.clear()
    try:
        Api(SPY).call("POST", "/health")
    except Refused:
        pass
    check("a refused call never reaches the network", Spy.seen == [], Spy.seen)
    httpd.shutdown()

# --- the page's clearance line and tightest point on a run that has them: a challenge scene, a truth that walks by a wall ------------------
WALL = {"geoms": [{"name": "wall", "type": "box", "pos": [0.0, 0.5, 0.25], "size": [2.0, 0.05, 0.25], "yaw": 0.0, "collides": True}]}
with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    path = data / "scenes" / "ch-syn" / "scene.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"id": "ch-syn", "kind": "challenge", "boxes": scenefile.boxes_from_layout(WALL)}))
    rec = mcapio.Recorder(keys.run_dir(data, "duck/ch-syn/near"), {**run_record("duck/ch-syn/near"), "evaluator_scene": scenefile.describe(path)})
    for r in HEAD + [tick(1.0 + 0.1 * i, 0.2 * i, truth=[0.2 * i, y, 0.0]) for i, y in enumerate((0.0, 0.1, 0.32, 0.15, 0.05))] + [(1.5, "end", {"verdict": "reached"})]:
        rec.add(*r)
    rec.close()
    httpd, URL = serve(cat)

    async def near():
        async with Client(build_server(URL)) as c:
            for name, route in (("get_run_clearance", "/clearance"), ("get_run_tightest", "/tightest")):
                with urllib.request.urlopen(f"{URL}/api/v1/runs/duck/ch-syn/near{route}", timeout=60) as resp:
                    page = json.loads(resp.read())
                err, j = await tool(c, name, robot="duck", scene="ch-syn", run="near")
                check(f"{name} on a run that has it: available, and what the page reads", not err and page.get("available") is True and j == page,
                      (j, page))
            err, j = await tool(c, "get_run_tightest", robot="duck", scene="ch-syn", run="near")
            check("... the tightest point is the walk's nearest (0.45 - 0.32 = 0.13 m from the wall)",
                  not err and j["tightest"]["obstacle"] == "wall" and abs(j["tightest"]["clearance_m"] - 0.13) < 1e-6, j)
    asyncio.run(near())
    httpd.shutdown()

check.done()
