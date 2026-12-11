# ADRs — architecture decision records

Decisions that shape the *structure* of this project: what's in scope, how it's organised, what
conventions govern it.

Distinct from a decision log (operational choices — what tool, what port). The rule of thumb:

- **ADR:** would a future contributor need to know this to make a consistent change? → ADR.
- **Decision log:** a one-shot choice with a clear context → log entry.

## Format

`ADR-NNNN-short-slug.md`, numbered sequentially, never renumbered.

Required sections:

- **Status** (Proposed / Accepted / Superseded by ADR-XXXX)
- **Date**
- **Context** — the problem
- **Decision**
- **Consequences** — positive, negative, neutral
- **Alternatives considered**

## Two kinds of record

- **Architecture** (below, first): the few decisions that shape the whole platform. Reversing one
  would change many parts at once. Each names the inventory rows it governs.
- **Design records:** decisions about one part (a format, a page, a container), kept as they were
  accepted. They are never renumbered or deleted; a later decision supersedes them.

The decisions the RFCs made, architecture or not, are rows of
[the decision inventory](INVENTORY.md) (352 rows, 2026-12-08), with why, how, whether it is built,
and what changed it later. It was extracted by reviewers reading the RFCs and checked by existence
checks; its own "Not covered" says what it can miss.

An amendment to a record is a dated note ("Amended 2026-12-08") at its top or under the part it
changes; what was decided is not rewritten. Records written before 2026-11-19 keep the names of
their time: miniview is now the Observatory (RFC-0018), and the run file's wire names stay
`miniview` until format 3.

## Architecture

- [ADR-0022 — The truth rule: the navigator sees only what a real robot gives
  it](ADR-0022-the-truth-rule.md) (Accepted)
- [ADR-0020 — Robots behind our own interfaces: robotd and ROS 2 are peer robot
  types](ADR-0020-robots-behind-our-own-interfaces.md) (Accepted 2026-11-23, amended 2026-11-30 and
  2026-12-08)
- [ADR-0023 — The layer model: a robot fills the platform's layers with its own
  plugins](ADR-0023-the-layer-model.md) (Accepted 2026-11-30; advisor's second review pending)
- [ADR-0024 — Who can stop or act: one gate, STOP always, safety declared, irreversible acts the
  operator's](ADR-0024-who-can-stop-or-act.md) (Accepted)
- One run record: [ADR-0004 — MCAP the record of truth, a derived
  index](ADR-0004-runs-in-mcap-with-derived-index.md) and
  [ADR-0007 — The run file, format 2](ADR-0007-run-file-format-2.md) (Accepted)
- [ADR-0025 — Three surfaces, one job each](ADR-0025-three-surfaces.md) (Superseded by ADR-0038,
  2026-12-09)
- [ADR-0026 — Goals are the unit of operation, and an LLM never moves the
  robot](ADR-0026-goals-are-the-unit-of-operation.md) (Accepted; missions Accepted in
  [RFC-0030](../rfc/RFC-0030-missions.md), amended 2026-12-08, not built)
- [ADR-0027 — Simulator first](ADR-0027-simulator-first.md) (Accepted)
- [ADR-0028 — The learning lifecycle](ADR-0028-the-learning-lifecycle.md) (Accepted; the
  declaration part awaits the advisor's second review)
- [ADR-0029 — Contact is MuJoCo's collision (the simulator's, else on the recorded pose); the footprint
  circle is a proximity alert](ADR-0029-contact-and-proximity.md)
  (Accepted, revised as findings come in)
- [ADR-0030 — Milestone A's scenes are built from the measured error budget; narrower ones are a
  stretch set](ADR-0030-scenes-from-the-error-budget.md) (Accepted)
- [ADR-0031 — An abstraction across robots is built when three different cases have recorded
  runs](ADR-0031-generalise-at-three-cases.md) (Accepted)
- [ADR-0032 — The Observatory draws with three.js only; the deck.gl page is
  removed](ADR-0032-the-observatory-draws-with-three-js-only.md) (Accepted)
- [ADR-0033 — A run records each contact, every broken invariant, the drop margin and its truth
  copy's integrity, at their time](ADR-0033-what-a-run-records-of-where-it-went-wrong.md) (Accepted)
- [ADR-0034 — One version of each file format is read; old files are converted
  once](ADR-0034-one-version-of-each-file-format.md) (Accepted)
- [ADR-0035 — A robot is a type of robot: one navigator, plugins by capability, the map is the
  core's, locations are sites](ADR-0035-a-robot-is-a-type-of-robot.md) (Accepted)
- [ADR-0036 — One register of seams: every contract between the lab's parts has an owner, a
  version, a shape and a test](ADR-0036-one-register-of-seams.md) (Accepted)

The repository's layout and its import rule (`apps/`, `libs/`, `robots/`; who may import whom,
checked by `scripts/check_boundaries.py` on every `make lint`;
[RFC-0018](../rfc/RFC-0018-lab-projects-and-seams.md), [RFC-0022](../rfc/RFC-0022-platform-layout-and-names.md))
hold ADR-0022's and ADR-0038's boundaries in code; they have no ADR of their own.

## Design records

- [ADR-0001 — ROS-aligned terms, no ROS foundation yet, Foxglove from the start](ADR-0001-ros-aligned-foxglove.md)
  (Accepted, 2026-11-14)
- [ADR-0002 — Viewers: Rerun first, Lichtblick kept usable, MCAP the record](ADR-0002-viewers-rerun-and-lichtblick.md)
  (Accepted, 2026-11-14)
- [ADR-0003 — miniview draws with three.js, the same page for the operator and the
  agent](ADR-0003-miniview-drawing-three-js.md) (Accepted for this step, 2026-11-15; final pick in ADR-0032)
- [ADR-0004 — Runs: MCAP the record of truth; a SQLite index and prepared frames derived from
  it](ADR-0004-runs-in-mcap-with-derived-index.md) (Accepted, 2026-11-15; in part superseded by
  RFC-0010)
- [ADR-0005 — miniview: one API over the run store, live from the
  start](ADR-0005-miniview-api-live-from-the-start.md) (Accepted, 2026-11-15; in part superseded by
  RFC-0010)
- With [RFC-0010](../rfc/RFC-0010-run-store-v2.md), all Accepted 2026-11-15:
  - [ADR-0006 — A run is robot/scene/run, and says who it is](ADR-0006-run-identity.md)
  - [ADR-0007 — The run file, format 2](ADR-0007-run-file-format-2.md)
  - [ADR-0008 — Reading runs: validated, isolated, aware of rewrites](ADR-0008-reading-runs.md)
  - [ADR-0009 — The index, run states and a bounded cache](ADR-0009-index-and-lifecycle.md)
  - [ADR-0010 — The API, version 2](ADR-0010-api-2.md)
  - [ADR-0011 — Loading a run into the UI: by window, then by record](ADR-0011-loading-into-the-ui.md)
  - [ADR-0012 — Docker: the data read only, the index in the host's state folder](ADR-0012-docker-read-only-data.md)
- [ADR-0013 — NXT runs in format 2: signals, odometry, a scene with no
  layout](ADR-0013-nxt-runs-in-format-2.md) (Accepted, 2026-12-08; built, checked 2026-12-08)
- [ADR-0014 — The duck writes its runs itself, with what a replay needs](ADR-0014-replay-logging.md)
  (Accepted, 2026-12-08; built, checked 2026-12-08)
- [ADR-0015 — The scenario runner: small generated scenes, scored by truth, as pass rates](ADR-0015-scenario-runner.md)
  (Accepted, 2026-11-16; amended 2026-12-08)
- [ADR-0016 — A run records the robot's joints and the truth's whole pose](ADR-0016-joints-and-whole-truth-pose.md)
  (Accepted, 2026-11-16)
- [ADR-0017 — A run as a video, with any rendering engine and the robot's own model](ADR-0017-video-export.md)
  (Accepted, 2026-11-16)
- [ADR-0018 — ROS 2 may run in a container, as a comparison and learning
  tool](ADR-0018-ros2-in-a-container-for-comparison.md) (Accepted, 2026-11-18; amends ADR-0001; its
  RFC-0015 Parked)
- [ADR-0019 — The semantic map in a run: `objects` and `sighting` records, and what the pages and the video
  draw of them](ADR-0019-semantic-map-records.md) (Accepted, 2026-11-18)
- [ADR-0020 — Robots behind our own interfaces: robotd and ROS 2 are peer robot
  types](ADR-0020-robots-behind-our-own-interfaces.md) (Accepted, 2026-11-23)
- [ADR-0021 — One design system and one 3D stage for both web
  apps](ADR-0021-one-design-system-and-3d-stage.md) (Accepted, 2026-11-24)
- [ADR-0037 — A robot is onboarded by procedures that write its measured error budget into its
  profile, in two rounds](ADR-0037-onboarding-writes-the-error-budget.md) (Accepted, 2026-12-03,
  written 2026-12-08)
- [ADR-0038 — Apps on one platform: one writer per kind of state, a small STOP path, viewers
  never command](ADR-0038-apps-on-one-platform.md) (Accepted, 2026-12-09; supersedes ADR-0025)
- [ADR-0039 — The lab simulates the LEGO robots in MuJoCo only; the kinematic engine and RFC-0037's
  engine comparison are dropped](ADR-0039-lego-simulated-in-mujoco-only.md) (Accepted, 2026-12-10)
- [ADR-0040 — The core path: a robot in an environment is brought up, placed and driven through
  Mission Control, and every run lands in the Observatory](ADR-0040-the-core-path.md) (Accepted,
  2026-12-11)
- [ADR-0041 — One ecosystem, one naming: outpost, components by role, no robot names in
  commands](ADR-0041-one-ecosystem-one-naming.md) (Accepted, 2026-12-11)

Accepted RFCs ([Proposals](../rfc/README.md)) become ADRs here, or rows of the inventory.
