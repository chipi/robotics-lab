# RFC-0043: Sensor profiles and units: one page per model, one record per unit, and the robot profile refers to both

**Status:** Proposed, 2026-12-09. Revised 2026-12-09 after the advisor's review
([docs/wip/ADVISOR-REVIEW-2026-12-09-WORKSHOP.md](../wip/ADVISOR-REVIEW-2026-12-09-WORKSHOP.md));
the operator accepted all its findings. Nothing here is built. The product is
[PRD-007](../prd/PRD-007-workshop.md); the app is [RFC-0042](RFC-0042-the-workshop.md); the stages
a sensor goes through are in [Onboarding a sensor](../wip/SENSOR-ONBOARDING.md).
**Date:** 2026-12-09
**Builds on:** [RFC-0033](RFC-0033-seams-and-standards.md) (seam 16, the profile: "schema rules",
no JSON Schema), [RFC-0020](RFC-0020-robot-profiles-and-plugins.md) (robot profiles),
[ADR-0034](../adr/ADR-0034-one-version-of-each-file-format.md) (one version of each file format),
[SENSORS-VS-ROS](../wip/SENSORS-VS-ROS.md) (the sensor kinds against ROS, 2026-11-24).

## 1. Motivation

A robot profile's `sensors` block holds three things that change at different speeds and belong
to different owners: what the maker says about a model (fixed, sourced), what we measured on one
physical unit (its calibration), and how this robot uses it (its port, mount and the navigator's
reflex numbers). Two robots with the same sensor repeat its facts, no fact has a source, and a unit
has no identity. The research of 2026-12-09 found two numbers in use that disagree with, or have
no, source:

- The EV3 base's ultrasonic says `range_m: 2.55` (`robots/ev3-base/profile.json`); LEGO's EV3
  developer kit gives a maximum of 250 cm.
- The NXT's ultrasonic cone is 30° in the simulator and the profile; LEGO states no cone for the
  NXT (its archived pages give 0 to 255 cm, ±3 cm).

## 2. What there is (read 2026-12-09, on main)

- `SENSOR_KINDS` (`libs/runfile/src/runfile/profile.py:206-231`): `tof8x8`, `camera`, `range`,
  `colour`, `gyro`, `imu`, `odometry`, `scan2d`, `image`, `depth_image`. Common fields
  (`SENSOR_COMMON`, line 203): `kind`, `source`, `frame`, `port`, `rate_hz`, `range_m`, `fov_deg`,
  `noise`, `mount {x_m, y_m, z_m, roll_deg, pitch_deg, yaw_deg}`. Angles are degrees where ROS has
  radians; `noise` a standard deviation where ROS has a covariance (the comment at line 221).
- Seam 16 (RFC-0033 section 2) is validated by schema rules in Python, not a JSON Schema; the
  navigator API's JSON Schema is built from code (`runfile/navschema.py`) and checked by a test:
  the precedent here.
- The profile's checksum hashes the canonical profile, `measured` and `why` included
  (`profile.py:713-720`); a run records it.
- The robot file already carries a VDA 5050 `factsheet` (`typeSpecification`), parsed in
  `profile.py` for Mission Control.
- The installation file (`~/.config/robotics-lab/installation.json`) has `installation`, `data`,
  `index`, `observatory`, `state`, `robots`, `telemetry`, `runs` (`KEYS`,
  `libs/runfile/src/runfile/installation.py:37`); it refuses any other key (lines 109-111), and
  `runfile.installation` has no writer: the operator edits the file. No sensors, no units.
- The navigator reads one profile file, handed to it as `--profile`
  (`libs/runner/src/labrunner/robots.py:111-114`, `navapi.py:270`, `remote.py:276`), and navcore may
  not import `runfile.installation` (`scripts/check_boundaries.py:104`). A number reaches the
  navigator only by being in that file.

## 3. Proposal

### 3.1 Three layers

| Layer | File | Holds | Changes |
| --- | --- | --- | --- |
| Sensor page (a model) | `sensors/<id>/sensor.json`, in the repository | documents, facts with sources, pictures, kinds it provides, simulator models, settings | by pull request |
| Unit (a physical sensor) | the Workshop's units file, per machine, under the installation's `state` folder; the installation file points to it with `"units": "<path>"` | label, serial, model, where and its history, dates, calibration, notes | on the operator's accept |
| Robot use | the robot profile's `sensors.<id>` | `sensor`, port, mount, the navigator's robot-side numbers | as today |

### 3.2 The sensor page: `sensor.json`

```json
{
  "sensor_version": 1,
  "revision": 1,
  "id": "ev3-us",
  "name": "LEGO MINDSTORMS EV3 Ultrasonic Sensor",
  "maker": "LEGO",
  "provides": [{"kind": "range", "id": "range"}],
  "documents": [{"title": "EV3 hardware developer kit", "kind": "developer-kit", "url": "...",
                 "read_at": "2026-12-09", "archive": false}],
  "facts": {
    "range_max_m": {"value": 2.5, "unit": "m", "source": "...", "quote": "...",
                    "read_at": "2026-12-09", "official": true}
  },
  "pictures": [{"view": "front", "file": "front.png", "from": "ldraw", "dims_mm": null}],
  "sim": {"mujoco": {"adapter": "range_fan@1", "terms": {}}},
  "settings": {
    "navigator": {"range_m": {"value": 2.5, "evidence": ["<session>"], "why": "..."}},
    "sim.mujoco": {"noise_m": {"value": null, "evidence": [], "why": "not fitted"}},
    "driver": {}
  }
}
```

- **`provides`**: a model may give several streams (the OAK-D Lite: `depth_image`, `image`, an
  IMU), each of a kind in `SENSOR_KINDS`.
- **Facts** carry the maker's numbers in SI with the unit named; each has a source, a quote and the
  date read; `official` false marks a secondary source. A fact is never edited without its source.
- **Settings** are of three kinds (RFC-0042 section 3.7): `navigator`, `sim.<simulator>`,
  `driver`. Each value carries its evidence (session ids) and why; `value` null is "not set".
  `navigator` settings are sensor properties (range, cone, minimum range, MinZ), never a robot's
  reflex distance or mount.
- **Dates** are ISO 8601: `YYYY-MM-DD`, or `YYYY-MM` where the day is not known. A bare year is
  refused by the schema; an unknown date is `null`.
- Pictures are files beside `sensor.json`, rendered from 3D models (LDraw for LEGO, the makers' CAD
  where official).

### 3.3 Units, in a Workshop-owned file

The units file is the Workshop's, per machine, under the installation's `state` folder. The
installation file gains one key, `"units": "<path>"`, a pointer like `index` and `observatory`
(`runfile.installation` adds `units` to `KEYS`, additively; it has no writer, so the operator
adds the line).

```json
"units": {
  "US-2": {"sensor": "ev3-us", "serial": null, "hardware_revision": null, "firmware": null,
           "where": {"robot": "ev3-base", "port": "4"},
           "since": "2026-11-20", "acquired": null, "status": "ok",
           "history": [{"at": "2026-11-20", "where": {"robot": "ev3-base", "port": "4"},
                        "by": "operator"}],
           "calibration": {"range_offset_m": {"value": null, "evidence": []}}, "notes": ""}
}
```

- The **label** is the key, written on the unit. A sensor with no serial (every LEGO sensor) is
  identified by its label only, so a live session confirms it with the operator (RFC-0042 section
  3.5); a device that reports a serial (the cameras, the lidar) is checked against `serial`.
- `where` is a robot and port, a shelf, or `on_order`. `history` is a list of `{at, where, by}`,
  appended when the operator accepts a move; the sessions hold the rest.
- The robot profile does not name a unit. The unit on a robot's port is found from the unit
  record's `where`, so a swap is one edit to one file.
- Units live per machine because they describe this lab's hardware, not the code.

### 3.4 The robot profile refers; a number is resolved when it is accepted

```json
"sensors": {"range": {"sensor": "ev3-us", "port": "4",
                      "mount": {"x_m": 0.08609, "y_m": 0.0004},
                      "emergency_mm": 150, "reflex_ahead_m": 0.33}}
```

- **Inline values stay valid**: a profile without `sensor` reads as today. Adding `sensor` is
  additive; `profile_version` does not change.
- **No runtime chain.** The navigator reads one profile file and navcore may not read the
  installation file (section 2), so a layer merged at run time would need a path to the navigator
  that does not exist. A number is resolved when it is accepted, and the profile holds the result.
- **Run identity (decided by the operator, 2026-12-09, on the advisor's recommendation).** One
  checksum says which numbers a robot ran with: the profile's (`profile.py:713-720`, "identity
  across machines" in `profilestore.py:9`), shown on the robot's page
  (`apps/mission-control/src/mission_control/core.py:174`) and compared with the one the navigator
  says it runs when a goal starts (`duck.py:482-491`). It stays the one identity, and it changes
  whenever a number does. The earlier chain mixed three operations; they are separate:

| Operation | Written to | When |
| --- | --- | --- |
| Replace a navigator parameter (range, cone, minimum range) | the sensor page's `settings.navigator` and every robot profile that names that `sensor`, in one change | a sensor-page proposal, on accept |
| Correct a reading (a range offset, a gyro scale) | a profile version on that machine, written by Mission Control's profile version store; the Workshop owns the unit record (value and evidence) and proposes | a unit calibration, on accept |
| Adapter terms (`sim.<simulator>`) | the sensor page's `sim.<simulator>` block; the navigator never sees them | a sensor-page proposal |

- A **CI check** holds each robot profile's value equal to the page's `settings.navigator` value,
  or requires a `why` on the override. Agreement is enforced there; nothing merges at run time.
- A calibration that corrects a reading needs a field to land in on the robot profile's sensor (for
  example `range_offset_m`); `SENSOR_KINDS` has none today, and adding one is additive (ADR-0034).
- **Provenance, not identity.** A run that uses sensors also records, in its header (additive):
  each sensor page used (`id`, `revision`, git blob id) and each unit used (label, serial,
  `hardware_revision`, `firmware`, the hash of its record), the units found from the unit record's
  `where`. Two runs are comparable when their profile checksums match; provenance says which
  look-alike hardware and which page revision stood behind them.
- **Revisions.** Two sensors can look the same and not be: the D435f is a D435 with an IR-pass
  filter, and its depth starts 4.7 mm behind the front glass where the D435's starts 4.2 mm behind
  (the D400 datasheet, March 2026). A sensor page has a `revision`, raised when a fact changes; a
  model with hardware revisions keeps the facts that differ under `revisions.<name>`, and a unit
  names its `hardware_revision` and `firmware` (read from the device where it reports them, else
  typed by the operator). A proposal reads the facts of the unit's revision when it writes a
  profile, and provenance tells look-alike units apart in a run.
- **Fact to field.** A page's fact becomes a profile field on accept (names from `SENSOR_COMMON`
  and `SENSOR_KINDS`, `libs/runfile/src/runfile/profile.py:203-231`):

| Page fact | Profile field | Kinds |
| --- | --- | --- |
| `range_max_m` | `range_m` | every declared kind (`SENSOR_COMMON`) |
| `fov_deg` | `fov_deg` | every declared kind (`SENSOR_COMMON`) |
| `range_min_m` | `range_min_m` | `range`, `scan2d`, `depth_image` |
| `rate_hz` | `rate_hz` | every declared kind (`SENSOR_COMMON`) |
| `noise` (a standard deviation) | `noise` | every declared kind (`SENSOR_COMMON`) |
| `hfov_deg`, `width_px`, `height_px` | the same names | `image`, `depth_image` |
| `angle_min_deg`, `angle_max_deg`, `angle_increment_deg`, `samples` | the same names | `scan2d` |

### 3.5 Standards

| Concern | Standard | Our use |
| --- | --- | --- |
| Message shapes per kind | ROS `sensor_msgs`: Range, LaserScan, Imu, Image, CameraInfo, PointCloud2 | the kinds' fields and the conformance tests (RFC-0042 section 3.6) |
| Units and frames | REP-103 (SI, right-handed, x forward), REP-105 (frames) | SI with the unit in the name (`_m`, `_deg`, `_hz`); degrees kept where ROS uses radians (SENSORS-VS-ROS) |
| Special range values | REP-117 (`+inf`, `-inf`, NaN) | adapters and drivers; a conformance check |
| Depth images | REP-118 | the `depth_image` kind |
| IMU | REP-145 (Draft) | the `imu` kind |
| Mounts | URDF, SDFormat, MJCF | `mount` maps to a URDF joint origin, an SDFormat `pose`, an MJCF `body pos/euler` |
| Camera calibration | the `camera_info` YAML | a unit's intrinsics, kept in that shape |
| Robot facts | VDA 5050 factsheet | already the robot file's; unchanged |
| The files themselves | JSON Schema | built from `SENSOR_KINDS` like `navschema`, one file per format |
| Read, not adopted | OGC SensorML 3.0, IEEE 1451.4 (TEDS), IEEE 1872 (CORA) | SensorML and CORA describe far more than a bench needs; TEDS's split of model data from per-unit calibration is the one we take |

### 3.6 Schemas and checks

- `libs/runfile/src/runfile/schemas/sensor-1.json` and `units-1.json`, built from code and checked
  by a test that the file is what the builder writes (as `navigator-api-1.12.json` is).
- Seam 16 gains a JSON Schema for the `sensors` block (the profile's other blocks stay on schema
  rules until RFC-0033's gap list reaches them).
- A check, in CI, that every `sensor` a robot profile names has a page, every fact has a source,
  and every robot profile's navigator value equals the page's or carries a `why` (section 3.4).
- RFC-0033's register: seam 19 (sensor page) and seam 20 (unit record), each added in the change
  that makes it (ADR-0036 decision 1), step 1 below.

### 3.7 Corrections that wait for benches

The inline values in `robots/ev3-base/profile.json` (`range_m` 2.55) and
`robots/nxt-shooterbot/profile.json` (`range_m` 2.55, `fov_deg` 30) are not edited by this RFC:
they are what the first accepted proposals rewrite, from sessions (PRD-007, success criteria). The
sensor pages state the maker's numbers; the robot profiles keep theirs, marked by the CI check as
disagreeing with the page until a bench settles it.

## 4. Steps

1. The schemas, the builder and their test; `sensor_version` 1.
2. The sixteen sensor pages from the 2026-12-09 research (facts with sources and quotes).
3. The proposal writer (a page and every profile naming it, in one change), the CI check of
   section 3.6, and the provenance block in a run header.
4. The two LEGO robots' profiles refer to their sensors; units in a scratch units file for the
   tests (the operator's installation file is not touched).

## 5. Open questions

1. **Units per machine or in the repository.** Decided 2026-12-09: per machine, in a
   Workshop-owned file the installation file points to (section 3.3).
2. **Run identity.** Decided 2026-12-09: resolve at accept time; one checksum; provenance
   recorded (section 3.4).
3. **Degrees or radians.** Keep degrees (recommended: the profiles already use them, and
   SENSORS-VS-ROS decided it), converting at a ROS boundary.

## 6. Alternatives considered

- **Keep everything in the robot profile.** Repeats facts per robot, gives no unit an identity, and
  mixes sourced facts with robot choices.
- **SensorML as the file format.** A complete standard for describing sensors and processes; far
  more than a bench needs, and nothing here reads it.
- **Units in the repository.** Serials and the lab's layout would be public in the code.

## 7. Not covered

- Rigs of several sensors and their extrinsics.
- Pictures from STEP files (a converter is a new dependency).
- Migrating the duck's `tof8x8` and `camera` blocks: they stay inline.

## 8. Not verified

- The URDF wiki pages could not be read (a bot challenge); the URDF mapping above is from the urdfdom
  repository and SDFormat's own specification.
- That a JSON Schema built from `SENSOR_KINDS` can express every rule the Python checks make: not
  tried.
- Which writer records the provenance block for a robot's goal run (Mission Control, the runner or
  the navigator): not designed here.
