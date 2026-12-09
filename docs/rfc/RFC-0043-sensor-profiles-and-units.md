# RFC-0043: Sensor profiles and units: one page per model, one record per unit, and the robot profile refers to both

**Status:** Proposed, 2026-12-09. Nothing here is built. The product is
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
  `index`, `state`, `robots`, `observatory`, `telemetry`; no sensors.

## 3. Proposal

### 3.1 Three layers

| Layer | File | Holds | Changes |
| --- | --- | --- | --- |
| Sensor page (a model) | `sensors/<id>/sensor.json`, in the repository | documents, facts with sources, pictures, kinds it provides, simulator models, settings | by pull request |
| Unit (a physical sensor) | the installation file's `units` | label, serial, model, where, dates, calibration, notes | on the operator's accept |
| Robot use | the robot profile's `sensors.<id>` | `sensor`, `unit`, port, mount, the navigator's robot-side numbers | as today |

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
- Pictures are files beside `sensor.json`, rendered from 3D models (LDraw for LEGO, the makers' CAD
  where official).

### 3.3 Units, in the installation file

```json
"units": {
  "US-2": {"sensor": "ev3-us", "serial": null, "hardware_revision": null, "firmware": null,
           "where": {"robot": "ev3-base", "port": "4"},
           "since": "2026-11-20", "acquired": "2015", "status": "ok",
           "calibration": {"range_offset_m": {"value": null, "evidence": []}}, "notes": ""}
}
```

- The **label** is the key, written on the unit. A sensor with no serial (every LEGO sensor) is
  identified by its label only, so a live session confirms it with the operator (RFC-0042 section
  3.5); a device that reports a serial (the cameras, the lidar) is checked against `serial`.
- `where` is a robot and port, a shelf, or `on_order`. Its history is the installation file's
  history and the sessions; no separate log.
- Units live per machine because they describe this lab's hardware, not the code.

### 3.4 The robot profile refers, and the chain resolves

```json
"sensors": {"range": {"sensor": "ev3-us", "unit": "US-2", "port": "4",
                      "mount": {"x_m": 0.08609, "y_m": 0.0004},
                      "emergency_mm": 150, "reflex_ahead_m": 0.33}}
```

- **The resolution chain**, later wins: the sensor page's facts → the facts of the unit's
  hardware revision → the page's `sim.<simulator>` terms (simulator runs only) → its `navigator`
  settings → the unit's calibration → the robot profile's own value. Every resolved value records
  the layer it came from, so a page can show it.
- **Inline values stay valid**: a profile without `sensor` reads as today. Adding `sensor` and
  `unit` is additive; `profile_version` does not change.
- **Run identity (decided by the operator, 2026-12-09).** Today one checksum says which numbers a
  robot ran with: the profile's (`profile.py:713-720`), shown on the robot's page
  (`apps/mission-control/src/mission_control/core.py:174`) and compared with the one the navigator
  says it runs when a goal starts, a difference said as a decision on the goal run
  (`duck.py:482-491`). With the chain, a merged sensor page or an accepted unit calibration changes
  what the navigator uses while the profile file, and its checksum, stay the same. So every run
  that uses sensors (a robot's goal run, a challenge or A/B run, and a Workshop session) records:
  - the **resolved** sensors block: every value as used, with the layer it came from;
  - `sensors_checksum`: the same canonical hash as the profile's, over that resolved block;
  - for each sensor: the page's `id`, `revision` and git blob id, and the unit's label, serial,
    `hardware_revision`, `firmware` and the hash of its record.

  Mission Control and the navigator compare `sensors_checksum` at a goal's start as they compare
  the profile's today. Two runs are comparable only when both checksums match.
- **Revisions.** Two sensors can look the same and not be: the D435f is a D435 with an IR-pass
  filter, and its depth starts 4.7 mm behind the front glass where the D435's starts 4.2 mm behind
  (the D400 datasheet, March 2026). A sensor page has a `revision`, raised when a fact changes; a
  model with hardware revisions keeps the facts that differ under `revisions.<name>`, and a unit
  names its `hardware_revision` and `firmware` (read from the device where it reports them, else
  typed by the operator). The chain resolves a unit's revision before its calibration.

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
  by a test that the file is what the builder writes (as `navigator-api-1.9.json` is).
- Seam 16 gains a JSON Schema for the `sensors` block (the profile's other blocks stay on schema
  rules until RFC-0033's gap list reaches them).
- A check, in CI, that every `sensor` a robot profile names has a page, and every fact has a source.
- RFC-0033's register: seam 19 (sensor page) and seam 20 (unit record).

### 3.7 Corrections that wait for benches

The EV3 ultrasonic's `range_m` and the NXT's cone are not edited by this RFC: they are the first
values the Workshop sets from sessions (PRD-007, success criteria). The sensor pages state the
maker's numbers; the robot profiles keep theirs, marked by the CI check as disagreeing with the
page until a bench settles it.

## 4. Steps

1. The schemas, the builder and their test; `sensor_version` 1.
2. The sixteen sensor pages from the 2026-12-09 research (facts with sources and quotes).
3. The resolution chain in `runfile`, the resolved block and its checksum in a run.
4. The two LEGO robots' profiles refer to their sensors and units; units in a scratch installation
   file for the tests (the operator's file is not touched).

## 5. Open questions

1. **Units per machine or in the repository.** Recommended: per machine (the installation file).
2. **Run identity.** Decided by the operator 2026-12-09: record the resolved sensors block and
   its checksum beside the profile's, with the sensor pages' revisions and the units' hardware
   revisions and firmware (section 3.4).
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
