# Roadmap

Order of work as of 2026-11-14. Each item points at where it is designed. Dates are not set.

## Now

1. **NXT safety:** stop on connect and the shooter lockout (done 2026-11-14); **robotd-lite**, the
   deadman on the brick ([RFC-0003](../rfc/RFC-0003-robot-interface.md) §2.3–2.4) — built
   2026-11-14, checked against the simulated brick; next: `make test-hardware` on the brick.
2. **Robot brain phase 0, the spike** — run 2026-11-14 ([PHASE0-SPIKE.md](PHASE0-SPIKE.md)): done; the
   operator changed turning's bar to repeatable turning with a navigator that compensates.
3. **DGX full training run** — started 2026-11-14 12:36Z (4000 iterations, 210 min cap).

## Next

Checked against the code on 2026-12-07; the rest of this file keeps its 2026-11-14 order.

1. Robot brain phases 1–4 in simulation: built are the navigator and exploring
   (`robots/duck/src/duck_lab/nav/`), a simulated camera (`libs/runner/src/labrunner/camera.py`) and
   missions in words, a phrase matcher with an optional LLM planner in Mission Control
   (`apps/mission-control/src/mission_control/planning.py`)
   ([RFC-0002](../rfc/RFC-0002-robot-brain.md), [RFC-0004](../rfc/RFC-0004-perception-and-planning.md)).
   Open: a recogniser on the real camera, which waits for the real duck.
2. **Mission control:** the page and the MCP server are built over the HTTP API
   (`apps/mission-control/`, [RFC-0014](../rfc/RFC-0014-mission-control.md), which supersedes
   [RFC-0006](../rfc/RFC-0006-mission-control.md) in part). Open: a Slack app (RFC-0014 step 7).
3. The robot interface (JSON-RPC) for the NXT: built, under `nxt-web`'s gate socket
   (`apps/nxt-web/src/nxt_lab/gate.py`, [RFC-0003](../rfc/RFC-0003-robot-interface.md)); Mission
   Control's NXT adapter speaks it.
4. Run records in MCAP; Foxglove ([ADR-0001](../adr/ADR-0001-ros-aligned-foxglove.md)).

## When the Microduck arrives

1. Phase 5: the real duck over ssh-forwarded sockets; `mapd`'s CPU cost; the first simulator-vs-real
   comparison (the 2 m sprint) ([RFC-0005](../rfc/RFC-0005-missions.md)). Built before it arrives:
   Mission Control's real-duck adapter, which refuses a run until the robot file sets
   `allow_real_runs` (`duck_real.py`), and the link tooling. What waits for the robot is in
   [REAL-DUCK-BACKLOG.md](REAL-DUCK-BACKLOG.md).

## The platform (RFC-0007)

1. MCAP recording from mission control (`nxt-web` first) — done for `nxt-web` 2026-11-14 as an
   ad-hoc `.mcap` (topics `/nxt/state`, `/nxt/events`). Since [ADR-0013](../adr/ADR-0013-nxt-runs-in-format-2.md)
   every recording is a format 2 run (`/nxt/signals`, a pose when the geometry is set, the command
   log as events), and the ad-hoc MCAP is gone.
2. Viewer spike: Rerun vs Lichtblick on one NXT run and one simulated duck run — done
   2026-11-14: Rerun first, Lichtblick kept usable ([ADR-0002](../adr/ADR-0002-viewers-rerun-and-lichtblick.md));
   `make viewers` starts both.
3. **The world model in the viewer** (operator, 2026-11-15; next, after the phase 2 turning fixes):
   every duck run shows what the brain believed against what happened — mapd's grid, the depth
   points, the remembered obstacles and drops, each planned path, the belief pose against the
   simulator's truth — in Rerun first and in MCAP for Lichtblick. Aim: a good grip on the world model
   and how the robot moves against it, so runs can be reviewed by watching them.
4. A minimal logbook: a folder, an index, search, events.
5. eval-harness reads runs from the logbook; flotilla cases reference recordings.

## Later

1. **The navigator moves onto the robot** (operator, 2026-11-14): onto the duck; for the NXT, onto a
   Raspberry Pi riding on the brick ([RFC-0002](../rfc/RFC-0002-robot-brain.md) §3.9).
2. **Robots working together** — phase 6: a shared map and common frame, shared objects, missions
    across robots. The brain already oversees several missions at once; working together needs these
    new concepts first ([RFC-0002](../rfc/RFC-0002-robot-brain.md) §3.10).
3. flotilla integration: missions as cases, robot hosts, rehearsal on `duck-sim`
    ([FLOTILLA-ASKS.md](FLOTILLA-ASKS.md), assessment deferred by the operator until flotilla's
    planned work is done, 2026-11-14).
4. eval-harness 0.9 capabilities for sim vs real ([EVAL-HARNESS-ASKS.md](EVAL-HARNESS-ASKS.md),
    assessment after eval-harness 0.8.0 is finished, by the operator's decision, 2026-11-14).
5. Bigger NXT robots: the arm robot on two bricks ([IDEAS.md](IDEAS.md), RFC-0003 §2.5).
6. Mission control split out as its own open-source product ([RFC-0006](../rfc/RFC-0006-mission-control.md)).
7. **The duck maps, the LEGO robot uses the map** (operator idea, 2026-11-15): the duck explores and
   builds the world model; the NXT robot plans in it. Needs item 2's shared map and common frame.
