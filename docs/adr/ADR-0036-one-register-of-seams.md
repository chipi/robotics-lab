# ADR-0036 — One register of seams: every contract between the lab's parts has an owner, a version, a shape and a test

**Status:** Accepted by the operator on 2026-12-02, as
[RFC-0033](../rfc/RFC-0033-seams-and-standards.md): every gap built now ("why not do everything?
that seems like where we want to be"), the four open questions as recommended. Written as an ADR on
2026-12-08.
**Date:** 2026-12-08
**Scope:** architecture: every socket, file format and API between two parts that ship or run apart.
**Context documents:** [RFC-0033](../rfc/RFC-0033-seams-and-standards.md) (sections 2 to 5),
[RFC-0018](../rfc/RFC-0018-lab-projects-and-seams.md) (section 5.2 and 5.3: the contracts and their
versions), [RFC-0003](../rfc/RFC-0003-robot-interface.md) (JSON-RPC for every robot),
[ADR-0001](ADR-0001-ros-aligned-foxglove.md) (names), [ADR-0007](ADR-0007-run-file-format-2.md) (the
run file), [ADR-0034](ADR-0034-one-version-of-each-file-format.md) (one version of a file format)

## Context

The operator, 2026-12-02: "would like to define better seams and standards between components".
RFC-0018 said four contracts hold the platform and "nothing else may cross a project line"; the
inventory of 2026-12-02 found sixteen that cross one, and five of them carried a version. What that
cost, measured:

- Four error conventions. The navigator API answered every error with `id: null`, and the runner's
  client then waited out its whole socket timeout: 10.01 s
  (`libs/runner/tests/test_rpc_replies.py`).
- Names defined three times: the guardrail names and the goal kinds, in three packages, equal
  because nobody had changed one.
- A seam nobody versioned (the camera socket, `scene.json`, `ticks.jsonl`), and a seam with the
  robot's own names in it (the gate's open methods were Pollen's).

## Decision

1. **There is one register of seams**, in RFC-0033 section 2: a row for each thing that crosses
   between two parts that ship or run apart, with its owner, its version, its shape and its test.
   A new seam is a new row in the change that makes it. Eighteen rows on 2026-12-08 (rows 17 and 18,
   the EV3 and the LEGO connector, were added that day).
2. **One transport.** JSON-RPC 2.0, one object per line, on every socket between our parts. HTTP only
   where a browser is the client (Mission Control's and the Observatory's APIs). Records are MCAP in
   run format 2. Names follow ADR-0001.
3. **One error table, one code path.** `runfile.jsonrpc` holds the table and one `answer(line, call)`
   that every server uses: -32700 not JSON (`id` null), -32600 not a request, -32601 no such method,
   -32603 the method raised, -32000 the server's own refusal with its reason in `data`. Every reply
   echoes the request's id. A refusal a method means to make is a result or -32000 with `data`,
   never an exception.
4. **Every socket answers `hello`** with its name, its version and the number of the contract it
   speaks: `protocol` on the gate, `contract` on a navigator. Both names stay.
5. **A minor version only adds.** A reader accepts its own major version (RFC-0018 section 5.3: its
   own number and the ones before it) and refuses another with a message that names it. Every row
   of the register carries a number: a socket's at `hello`, a file's in its first line or a
   top-level field. For files,
   [ADR-0034](ADR-0034-one-version-of-each-file-format.md) is the same rule.
6. **A shape for the seam most crossed, a test for each.** The navigator API has a JSON Schema per
   method (`runfile.navschema` writes `schemas/navigator-api-<contract>.json`; `make test-libs`
   fails while the file differs). Another seam gets a shape when it has a second implementer. Each
   seam has one test that runs the real client against the real server; a test that mocks one side
   does not count.
7. **One vocabulary.** `runfile.navcontract` holds the goal kinds and the guardrail names;
   `labrunner`, the navigator and the payload import them. `missions` is standard library only by
   design, so it keeps its own copies, which `test_vocabulary.py` holds equal.
8. **One JSON-RPC client** in `runfile` (`runfile.jsonrpc.Client`) for the runner, the duck's
   navigator and a payload. Two SE2 implementations stay, because merging them changes recorded
   numbers, until a run shows a difference.

## Consequences

Positive:

- A second implementer of a seam (another navigator, another host kind, another connector) has one
  place to read what it must speak, and one test to pass.
- An unknown method or a bad line gets its reply at once, not after the client's timeout.
- A change of a seam shows in the register: a row without a number or a test is a visible gap.

Negative:

- The register is a table in an RFC, kept by hand; a seam that is added without its row is not
  found by anything.
- Two names for one thing stay (`protocol` and `contract`), because clients read them.
- JSON Schema is kept up for one seam only.

Neutral:

- ROS stays inside the host kind that needs it ([ADR-0027](ADR-0027-simulator-first.md)); ROS 2
  topics and services are not a seam of ours.

## Alternatives considered

- **Protobuf or gRPC on every seam:** typed, generated code, but a new dependency, every client
  rewritten and grpc-web for the browsers. Rejected.
- **ROS 2 topics and services on every seam:** it would tie the duck, which has no ROS, to a ROS
  install. Rejected ([ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md)).
- **JSON Schema on every seam at once:** the cost comes before any value. Rejected; the navigator
  API first.
- **Leave it as it is:** the two problems were real, and the first cost a measured 10 s.

## Built

Mostly (RFC-0033, merged 2026-12-02; checked 2026-12-08). Built: the error table and `answer`
(`libs/runfile/src/runfile/jsonrpc.py`), the one client (`Client`, `Stream`), the shared names
(`libs/runfile/src/runfile/navcontract.py`, `apps/mission-control/tests/test_vocabulary.py`), the
navigator API's schema (`libs/runfile/src/runfile/schemas/navigator-api-<contract>.json`),
versions on the camera socket, `scene.json` and `ticks.jsonl`, the NXT's JSON-RPC seam, the gate's
open methods from the profile. Not built: a version and a shape for the LEGO connector's robot
methods (register row 18), a `hello` on the host kind, a shape for any seam but the navigator API
and the run format, and the register's "(to verify)" cells, where a test that runs both sides of
the truth reader, the Observatory API and `ticks.jsonl` was not found. The register's row for the
profile still says `profile_version` 1; the file is version 3.

## Inventory

RFC-0033-1 to -7, -12; RFC-0018-4 ([the inventory](INVENTORY.md)).
