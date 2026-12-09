# ADR-0025 — Three surfaces, one job each: Mission Control operates, the Observatory explains, the operator's stack keeps

**Status:** Accepted by the operator: Mission Control as its own app on 2026-11-17 and 2026-11-18
([RFC-0014](../rfc/RFC-0014-mission-control.md)), the three jobs on 2026-11-21
([RFC-0023](../rfc/RFC-0023-the-views.md), D1 and D2), one platform on 2026-11-23
([RFC-0024](../rfc/RFC-0024-one-platform.md)). Written as an ADR on 2026-11-30. **Amended** by
the operator 2026-12-09: a third job, the Workshop (section "Amendment, 2026-12-09").
**Date:** 2026-11-30
**Scope:** architecture: the product's user-visible structure; where any new feature lands.

## Context

The lab grew two web apps (the Observatory, Mission Control) and an observability stack, and
every new item (robot pages, calibration, alarms, learning, missions) has to land somewhere. Without
a rule each lands where it was easiest, and the operator meets the same thing twice. The operator
also asked whether the two apps should be one.

## Decision

1. **Mission Control operates.** It is the only surface that changes anything: robots, goals,
   sites and areas, profile versions, calibration, STOP. It is its own app, with one HTTP JSON API
   and one live event stream that every client uses equally (page, MCP server, agents), versioned
   and written down in its `CONTRACT.md`. Its own state is SQLite; a goal run points at the
   Observatory's run and does not store the record again.
2. **The Observatory explains.** It is read-only over runs, live or past, and shows a run's robot
   as it was. It never sends a command.
3. **The operator's observability stack keeps the long term**: low-rate health and telemetry over
   weeks; the full record stays in the run.
4. **One platform in front, two processes behind.** One web library and shell, one origin; the
   Observatory forwards Mission Control's API. The process that holds the lock and STOP stays small
   and separate from the one that reads gigabytes of runs, and Mission Control reads runs only
   through the Observatory's API, never the files.
5. **They link to each other at the same moment; neither copies the other's view.**

## Consequences

- A new feature is placed by its job: operating goes to Mission Control, understanding to the
  Observatory (learning: requests and promotion in Mission Control, the Learning view in the
  Observatory, RFC-0031).
- A viewer failure cannot take down the lock or STOP.
- The robot's page (live, editable) is Mission Control's; its Layers tab will show each layer's
  provider, plugins and versions ([ADR-0023](ADR-0023-the-layer-model.md); not built: RFC-0025
  step 5b).
- No third app, container or origin for a new feature unless a named trigger fires.

## Amendment, 2026-12-09: the Workshop tests sensors

Decided by the operator ([RFC-0042](../rfc/RFC-0042-the-workshop.md) section 3.1). The trigger
the last consequence asks for: **a job whose objects exist without a robot**. Sensor models,
units, benches and bench sessions are such objects (a camera on the desk, a lidar on order), so
operating (Mission Control) and explaining (the Observatory) do not hold them.

1. **The Workshop tests sensors.** It is a third process behind the same origin and shell
   (`/workshop/`, forwarded as `/control/` is), on `libs/web` and
   [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md)'s design system; no new container.
2. **What it may change:** sensor pages and unit records, only as proposals the operator accepts.
   It never drives, never holds STOP, never writes a profile version.
3. **What stays Mission Control's:** robots, leases, STOP, profile versions, robot calibration,
   and every bench that moves a robot (run as a calibration under a lease; the Workshop reads the
   session).
4. **What stays the Observatory's:** reading runs; a bench session is a run it shows like any
   other.

Decision 1's "the only surface that changes anything" now reads: the only surface that changes a
robot or anything a robot is running.

## Alternatives considered

- **One app and one process:** "the largest rewrite for no new capability, and it puts the STOP
  bar and the lock in the same process as the heaviest reader" (RFC-0024).
- **Goals inside the Observatory:** breaks [ADR-0005](ADR-0005-miniview-api-live-from-the-start.md)
  (the viewer sends no commands).
- **Growing the NXT's page into the control centre:** it would carry an NXT-shaped API into a
  many-robot app (RFC-0014).
- **JSON-RPC, WebSocket, gRPC or MQTT for clients:** rejected for one HTTP JSON API with SSE.

## Built

Yes: `apps/mission-control`, `apps/observatory`, `libs/web`, the `/control/` proxy, the boundary
rule. [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md) is the design system under it.

## Inventory

RFC-0014-1, -2, -16, -17, -18, -20; RFC-0023-1, -2, -10; RFC-0024-1, -2, -3, -5, -6, -7;
RFC-0006-1 ([the inventory](INVENTORY.md)).
