# ADR-0038 — Apps on one platform: one writer per kind of state, a small STOP path, viewers never command

**Status:** Accepted by the operator on 2026-12-09 ("write ADR-0038 and supersede ADR-0025 that
way"). **Supersedes** [ADR-0025](ADR-0025-three-surfaces.md).
**Date:** 2026-12-09
**Scope:** architecture: how the lab's apps divide state and talk to each other; what any new app
must keep.

## Context

[ADR-0025](ADR-0025-three-surfaces.md) named three surfaces with one job each and closed the set:
"no third app, container or origin for a new feature unless a named trigger fires". The rules it
protected are technical: STOP must not share a process with a heavy reader, the viewer must not
command, apps must not read each other's files. Its framing counted apps. The first new app that
fitted no job (the Workshop, [RFC-0042](../rfc/RFC-0042-the-workshop.md): sensors, units and
benches, which exist without a robot) needed an amendment to exist, and the next one (the
navigator's bench, before MVP 2) would need another. The operator, 2026-12-09: the ADR should not
limit what comes next; it should hold the technical value.

This ADR keeps every rule of ADR-0025 that protects something and drops the count.

## Decision

1. **The STOP path stays small and alone.** The processes STOP goes through (Mission Control and
   each robot's gate, which holds the lease; Mission Control keeps no second copy of it) share
   nothing heavy: no run reading, no rendering, no simulator, no model calls. A failure anywhere
   else cannot take STOP down. STOP is accepted always and needs no lease.
2. **Every kind of state has exactly one writer.** Anyone may read it, through its owner's API;
   only the owner writes it. Today:

   | State | Its one writer |
   | --- | --- |
   | A robot's lease | the robot's gate (`libs/gate`); clients ask through Mission Control |
   | Robots, goals and goal runs' records, sites, areas, maps, profile versions, robot calibration | Mission Control |
   | Runs (and bench sessions, which are runs) | the program that records the run (the runner, the navigator); append-only, never rewritten ([ADR-0034](ADR-0034-one-version-of-each-file-format.md)); the runner's content-addressed layout copies (`layouts/<sha256>.json`) sit beside them, by the same rule |
   | Sensor pages, bench files, adapters | the repository, by reviewed change; the Workshop proposes |
   | Units (each physical sensor) | the Workshop, on the operator's accept |
   | Long-term health and telemetry | the operator's observability stack; the full record stays in the run |

   A program that must change state it does not own asks the owner through its API (the Workshop
   asks Mission Control for a lease, or to run a bench that moves a robot).

   One recorded seam is not an API: the navigator reads a stored map by path, on the same host.
   Mission Control hands it `map.path` into its own state folder (`MissionControl._map_choice`
   in `core.py`), and the navigator checks the file against the `sha256` it was
   handed (RFC-0040 3.1). A navigator on another host would need the file served instead.
3. **A viewer never commands.** A surface whose job is to show (the Observatory) sends no command
   to a robot and writes no state it does not own ([ADR-0005](ADR-0005-miniview-api-live-from-the-start.md)).
4. **Apps talk through versioned HTTP JSON APIs**, each written down in the app's `CONTRACT.md`,
   with one live event stream where an app has live state; every client (a page, an MCP server, an
   agent) uses the same API. No app reads another app's files or database: Mission Control reads
   runs through the Observatory's API, never the files.
5. **One origin, one shell, one design system.** Every app is a process behind the same origin,
   forwarded under its own path (`/control/` today), built on `libs/web` and
   [ADR-0021](ADR-0021-one-design-system-and-3d-stage.md)'s design system. To the operator it is
   one platform.
6. **Link, do not copy.** Apps link to each other's objects at the same moment (a run, a robot, a
   sensor, a goal run); none rebuilds another's view or stores another's record again.
7. **A new app is added by owning a kind of state**, not by a trigger: it names the state it owns
   in [the architecture's "who owns what"](../architecture.md#who-owns-what-and-where-each-part-shows-itself),
   writes its `CONTRACT.md`, and keeps rules 1 to 6. A feature that owns no new kind of state goes
   to the app that owns the state it changes or shows.

## Consequences

### Positive

- The Workshop and the navigator's bench are added by rule 7, with no amendment.
- The checks are technical and can be tested: what process holds STOP, who writes a kind of state,
  whether a viewer has a command path, whether an app opens another's files
  (`scripts/check_boundaries.py` already holds the last for code).
- A new feature has one question to answer: whose state does it change?

### Negative

- More processes behind the origin: each one has a port, a forward and a place in the compose
  file. Cheap, but not free.
- The ownership table must be kept current; an app that writes outside its row breaks the rule
  silently until a test or a review finds it.

### Neutral

- What ADR-0025 decided about Mission Control and the Observatory stands, restated as rules 1 to 6:
  Mission Control operates and owns the robot's state; the Observatory explains, read-only; the
  observability stack keeps the long term; they link, not copy.
- [ADR-0025](ADR-0025-three-surfaces.md) stays as the record of how the first two apps were
  divided; the rows of [the inventory](INVENTORY.md) that cite it are governed by this ADR.

## Alternatives considered

- **Keep ADR-0025 and amend it per app** (the first draft of 2026-12-09): each new app reopens an
  accepted decision, and the rule is about the count, not about what goes wrong.
- **One app and one process:** puts STOP and the lock in the same process as the heaviest reader
  (RFC-0024's reason, still true).
- **An app per feature** with no rule: state gets two writers, and the operator meets the same
  thing in two places, the problem ADR-0025 was written for.

## Built

Rules 1 to 6 hold for Mission Control and the Observatory today (`apps/mission-control`,
`apps/observatory`, `libs/web`, the `/control/` forward, the boundary check). The Workshop is
proposed ([RFC-0042](../rfc/RFC-0042-the-workshop.md)); nothing of it is built.
