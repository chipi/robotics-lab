"""The names, kinds and wording of the Body inspector's parts (acceptance gap D7), on bodyparts.js and bodypanels.js imported in headless Chromium
and fed a description, a robot and a state by hand: no meshes, no 3D, no robot. A legged robot's parts are joints; a wheeled or tracked one's are
motors (a continuous joint the profile names in joints.names), idlers (one it does not name) and sensors, named from their role and the profile's
`body.drive` ("Left track", "Left idler"). The robot's kind is the profile's (`factsheet.typeSpecification.mobileRobotKinematics`), else the
description's: a revolute joint is a legged robot's, only continuous ones a wheeled robot's.

Runs in the viewer's environment (see test_page.py): make test-control-page"""

import json
import os
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import FAKE_FILE, check, finish, installation_file
from pageboot import boot  # noqa: F401

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="mc-body-parts-"))
os.environ[installation.ENV] = str(installation_file(tmp / "installation.json"))
mc = MissionControl([RobotConfig(FAKE_FILE)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()

SCRIPT = """
async () => {
  const P = await import('/web/bodyparts.js'), Q = await import('/web/bodypanels.js');
  const cont = (name, parent, child) => ({ name, type: 'continuous', parent, child, axis: [0, 1, 0] });
  const link = (name) => ({ name, visuals: [{ mesh: `meshes/${name}.stl` }] });
  const nxt = { root: 'chassis', links: ['chassis', 'left', 'right', 'left_idler', 'right_idler', 'shooter'].map(link),
    joints: [cont('left', 'chassis', 'left'), cont('right', 'chassis', 'right'), cont('left_idler', 'chassis', 'left_idler'), cont('right_idler', 'chassis', 'right_idler'), cont('shooter', 'chassis', 'shooter')] };
  const sensors = [{ id: 'ultrasonic', kind: 'range', port: '4', source: 'nxt-web' }, { id: 'colour', kind: 'colour', port: '3', source: 'nxt-web' }];
  const body = { drive: 'tracks', joints: ['left', 'right', 'shooter'] };
  const robot = (extra) => ({ kind: 'nxt-shooterbot', label: 'NXT Shooterbot', factsheet: { typeSpecification: { mobileRobotKinematics: 'DIFFERENTIAL' } }, capabilities: { sensors }, body, ...extra });
  const rev = (name, parent, child) => ({ name, type: 'revolute', parent, child, axis: [0, 1, 0], lower: -1, upper: 1 });
  const duck = { root: 'trunk', links: ['trunk', 'thigh', 'shin'].map(link), joints: [rev('left_hip_pitch', 'trunk', 'thigh'), rev('left_knee', 'thigh', 'shin')] };
  const status = { joints: { left: 0.5, right: 0.4, shooter: 0.1 }, joint_ports: { left: 'C', right: 'B', shooter: 'A' } };
  const out = {};
  const parts = P.buildParts(nxt, robot()), by = Object.fromEntries(parts.map((p) => [p.id, p]));
  out.names = Object.fromEntries(parts.map((p) => [p.id, p.name]));
  out.kickers = Object.fromEntries(parts.map((p) => [p.id, P.kicker(p)]));
  out.codes = parts.map((p) => p.code);
  out.wheels = Object.fromEntries(P.buildParts(nxt, robot({ body: { drive: 'wheels', joints: ['left', 'right', 'shooter'] } })).map((p) => [p.id, p.name]));
  const dparts = P.buildParts(duck, { kind: 'duck', capabilities: {}, factsheet: { typeSpecification: { mobileRobotKinematics: 'LEGGED' } } });
  out.duck = dparts.map((p) => [p.id, p.name, P.kicker(p), p.code]);
  out.kinds = [P.bodyKind(robot(), nxt), P.bodyKind({}, nxt), P.bodyKind({}, duck), P.bodyKind({ factsheet: { typeSpecification: { mobileRobotKinematics: 'LEGGED' } } }, nxt)];
  out.titles = [P.listTitle(P.bodyKind(robot(), nxt)), P.listTitle(P.bodyKind({}, duck))];
  out.glance = Q.glanceText(parts, { status, robot: robot() });
  out.glanceOffline = Q.glanceText(parts, { status: {}, robot: robot() });
  const rd = (name, st) => P.readout(by[name], st);
  out.hw = { left: Q.hardware(by.left, rd('left', status), { robot: robot(), status }), leftOffline: Q.hardware(by.left, rd('left', {}), { robot: robot(), status: {} }),
    idler: Q.hardware(by.left_idler, rd('left_idler', status), { robot: robot(), status }),
    us: Q.hardware(by['sensor:ultrasonic'], rd('sensor:ultrasonic', status), { robot: robot(), status }),
    duck: Q.hardware(dparts[0], P.readout(dparts[0], { joints: { left_hip_pitch: 0.1 } }), { robot: {}, status: { joints: { left_hip_pitch: 0.1 } } }) };
  const miss = (name, st) => P.missing(by[name], rd(name, st), 'NXT Shooterbot').map((m) => [m.key, m.why]);
  out.missingMotor = miss('left', {});
  out.missingIdler = miss('left_idler', status);
  out.missingLive = miss('left', status);
  out.lightMotor = P.light(by.left, rd('left', {}), {}, true).why;
  out.tile = Q.partText(by.left, rd('left', {})).sub;
  const withCurrent = { joints: { left: 0.5 }, joint_currents_ma: { left: 13.14 } };
  out.currentReal = Q.partText(by.left, rd('left', withCurrent), false).sub;
  out.currentSim = Q.partText(by.left, rd('left', withCurrent), true).sub;
  out.simOf = [P.simOf({ profile: { variant: 'sim' } }), P.simOf({ profile: { variant: 'real' } }), P.simOf({}), P.simOf(null)];
  const arm = { ...nxt, links: [...nxt.links, link('arm')], joints: [...nxt.joints, { name: 'arm_joint', type: 'revolute', parent: 'chassis', child: 'arm', axis: [0, 1, 0], lower: -1, upper: 1 }] };
  const framed = P.buildParts(arm, robot({ capabilities: { sensors: [{ id: 'cam', kind: 'camera', frame: 'arm' }, { id: 'ultrasonic', kind: 'range' }, { id: 'ghost', kind: 'range', frame: 'nowhere' }] } }));
  out.frames = Object.fromEntries(framed.filter((p) => p.kind === 'sensor').map((p) => [p.id, [p.link, p.parent]]));
  out.missingSensor = [P.missing(by['sensor:colour'], P.readout(by['sensor:colour'], {}), 'NXT Shooterbot').map((m) => m.key), P.missing(by['sensor:colour'], P.readout(by['sensor:colour'], { sensors: { colour: { label: 'red' } } }), 'x').map((m) => m.key)];
  const root = by['root:chassis'];
  out.missingRoot = [P.missing(root, P.readout(root, {}), 'NXT Shooterbot').map((m) => m.key), P.missing(root, P.readout(root, { battery_pct: 75, pose: { x: 0 } }), 'x').map((m) => m.key)];
  out.volts = [P.readout(root, { battery_mv: 7800, battery_pct: 75 }).volts, P.readout(root, { battery_v: 7.4, battery_pct: 63 }).volts, P.readout(root, {}).volts];
  const hot = { battery_pct: 63, battery_v: 7.4, joints: {}, motor_temp: { hottest: 'left_hip_yaw', max_c: 32, mean_c: 28.5 } };
  out.glanceHot = Q.glanceText(dparts, { status: hot, robot: { kind: 'duck', factsheet: { typeSpecification: { mobileRobotKinematics: 'LEGGED' } } } });
  out.wrap = [P.wrapped(316.498, 'continuous'), P.wrapped(-316.498, 'continuous'), P.wrapped(Math.PI, 'continuous'), P.wrapped(-Math.PI, 'continuous'), P.wrapped(7, 'revolute'), P.wrapped(0.5, 'continuous')];
  const far = { joints: { left: 316.498 } }, farNeg = { joints: { left: -316.498 } }, near = { joints: { left: 0.5 } };
  out.farTile = Q.partText(by.left, rd('left', far)), out.farNegTile = Q.partText(by.left, rd('left', farNeg)), out.nearTile = Q.partText(by.left, rd('left', near));
  out.farRevolute = Q.partText({ ...by.left, type: 'revolute' }, rd('left', far));
  const sheetOf = (part, st) => [...Q.sheet(part, parts, { robot: robot(), status: st, alarms: [], now: 100, within: 60, hist: { left: { a: [[90, 316.0], [99, 316.498]] } }, robotLabel: 'NXT Shooterbot' }, P.readout(part, st), { word: 'ok', tone: 'ok', why: '' })].map((e) => e.textContent).join(' | ');
  out.farSheet = sheetOf(by.left, far);
  out.nearSheet = sheetOf(by.left, near);
  return out;
}
"""

with sync_playwright() as p:
    browser = launch(p)
    try:
        page = browser.new_page()
        page.goto(BASE + "/")
        r = page.evaluate(SCRIPT)
        print(json.dumps(r)[:600])
        check("must fail: a tracked robot's parts are named from their role and the profile's drive: Left track, Right track, Left idler, Right idler, Shooter",
              r["names"]["left"] == "Left track" and r["names"]["right"] == "Right track" and r["names"]["left_idler"] == "Left idler"
              and r["names"]["right_idler"] == "Right idler" and r["names"]["shooter"] == "Shooter", r["names"])
        check("must fail: a two-wheel robot's motors are wheels", r["wheels"]["left"] == "Left wheel" and r["wheels"]["right"] == "Right wheel", r["wheels"])
        check("must fail: the hover kicker says MOTOR for a named continuous joint, IDLER for one the profile does not name, SENSOR, BODY",
              r["kickers"]["left"] == "MOTOR" and r["kickers"]["shooter"] == "MOTOR" and r["kickers"]["left_idler"] == "IDLER" and r["kickers"]["sensor:ultrasonic"] == "SENSOR"
              and r["kickers"]["root:chassis"] == "BODY", r["kickers"])
        check("must fail: the codes are M, I and S for a wheeled robot, numbered in reading order", r["codes"] == ["S01", "S02", "R03", "M04", "M05", "I06", "I07", "M08"], r["codes"])
        check("a legged robot keeps its joints: the joint's own words, kicker JOINT, code J",
              r["duck"] == [["left_hip_pitch", "Left hip pitch", "JOINT", "J01"], ["left_knee", "Left knee", "JOINT", "J02"]], r["duck"])
        check("must fail: the kind is the profile's (DIFFERENTIAL: wheeled, LEGGED: legged), else the description's (a revolute joint: legged, only continuous: wheeled)",
              [k["wheeled"] for k in r["kinds"]] == [True, True, False, False] and r["kinds"][0]["drive"] == "tracks", r["kinds"])
        check("must fail: the list of parts is titled Motors for a wheeled robot and Joints for a legged one", r["titles"] == ["Motors", "Joints"], r["titles"])
        check("must fail: the glance counts motors, idlers and sensors, and how many report an angle",
              r["glance"].startswith("3 motors · 2 idlers · 2 sensors · 3 report an angle"), r["glance"])
        check("the glance of an offline robot says none report an angle, not 'all'", "0 report an angle" in r["glanceOffline"], r["glanceOffline"])
        check("must fail: Hardware names the motor and its port, from the robot's status", r["hw"]["left"].startswith("NXT motor, port C"), r["hw"]["left"])
        check("must fail: an offline motor still says it is a motor, and does not say it has no encoder", r["hw"]["leftOffline"].startswith("NXT motor") and "no encoder" not in r["hw"]["leftOffline"], r["hw"]["leftOffline"])
        check("must fail: an idler has no motor and no encoder and follows the track", r["hw"]["idler"].startswith("no motor, no encoder: follows the track"), r["hw"]["idler"])
        check("a sensor's hardware is its kind and port from the profile", "port 4" in r["hw"]["us"], r["hw"]["us"])
        check("a part whose hardware is only inferred from an angle or a mesh name says so", "inferred" in r["hw"]["duck"] or "mesh name" in r["hw"]["duck"], r["hw"]["duck"])
        wording = [r["tile"], r["lightMotor"], dict(r["missingMotor"]).get("angle", "")]
        check("must fail: one wording for a missing angle on the tile, the dot and the sheet: 'no angle sent'", all("no angle sent" in w for w in wording), wording)
        check("must fail: a named motor with no angle (offline, not yet reported) is not said to have no encoder", "no encoder" not in dict(r["missingMotor"]).get("angle", ""), r["missingMotor"])
        check("an idler's missing angle says why: no motor, no encoder", "no motor, no encoder" in dict(r["missingIdler"]).get("angle", ""), r["missingIdler"])
        check("must fail: a real robot's current is in mA, a simulated one's is the actuator force and says so, never mA",
              "13.1 mA" in r["currentReal"] and "13.1 sim force" in r["currentSim"] and "mA" not in r["currentSim"], [r["currentReal"], r["currentSim"]])
        check("must fail: a robot is simulated when its profile's variant is sim", r["simOf"] == [True, False, False, False], r["simOf"])
        check("must fail: a sensor hangs from the link the profile names in its frame, else from the root; a frame the description lacks is the root too",
              r["frames"] == {"sensor:cam": ["arm", "arm"], "sensor:ultrasonic": ["chassis", "chassis"], "sensor:ghost": ["chassis", "chassis"]}, r["frames"])
        check("must fail: a sensor with no reading lists it under NOT SENT YET, one that reads has nothing missing", r["missingSensor"] == [["reading"], []], r["missingSensor"])
        check("must fail: the root lists what it does not send (the battery, the pose), and nothing when it sends both", r["missingRoot"] == [["battery", "pose"], []], r["missingRoot"])
        check("must fail: the battery's volts are the robot's battery_v, or the NXT's battery_mv in volts, else none", r["volts"] == [7.8, 7.4, None], r["volts"])
        check("must fail: the glance has the hottest motor, said to be a whole-body value, and the battery in volts and percent",
              "hottest motor 32 \u00b0C (left_hip_yaw, whole-body value only)" in r["glanceHot"] and "battery 7.4 V \u00b7 63 %" in r["glanceHot"], r["glanceHot"])
        check("must fail: a part that reports its angle and sends its fields has no NOT SENT YET entry for the temperature the card already says",
              "temperature" not in dict(r["missingLive"]), r["missingLive"])
        check("a continuous joint's angle is wrapped to (-pi, pi] with the whole turns apart: 316.498 rad is 2.339 rad and 50 turns, a half turn is pi, no turn is itself, a revolute joint is never wrapped",
              abs(r["wrap"][0]["angle"] - 2.33873) < 1e-4 and r["wrap"][0]["turns"] == 50 and abs(r["wrap"][1]["angle"] + 2.33873) < 1e-4 and r["wrap"][1]["turns"] == -50
              and abs(r["wrap"][2]["angle"] - 3.14159) < 1e-4 and r["wrap"][2]["turns"] == 0 and abs(r["wrap"][3]["angle"] - 3.14159) < 1e-4
              and r["wrap"][4] == {"angle": 7, "turns": 0} and r["wrap"][5] == {"angle": 0.5, "turns": 0}, r["wrap"])
        check("the tile of a track that has turned 50 times reads the wrapped angle, its degrees and the turns, not +316.50 rad",
              r["farTile"]["val"] == "+2.34 rad" and r["farTile"]["sub"].startswith("+134°") and "50 turns" in r["farTile"]["sub"] and "316" not in r["farTile"]["val"], r["farTile"])
        check("the other way: -50 turns, a minus sign", r["farNegTile"]["val"] == "−2.34 rad" and "−50 turns" in r["farNegTile"]["sub"], r["farNegTile"])
        check("a track that has not turned a whole turn says no turns, as it did", r["nearTile"]["val"] == "+0.50 rad" and "turn" not in r["nearTile"]["sub"], r["nearTile"])
        check("a revolute joint is shown as it is, never wrapped", r["farRevolute"]["val"] == "+316.50 rad" and "turn" not in r["farRevolute"]["sub"], r["farRevolute"])
        check("the part sheet reads the wrapped angle, its degrees and the turns; the trace says it is the raw series",
              "+2.339" in r["farSheet"] and "+134.0°" in r["farSheet"] and "50 turns" in r["farSheet"] and "+316.498" not in r["farSheet"] and "18134" not in r["farSheet"]
              and "unwrapped" in r["farSheet"], r["farSheet"])
        check("the sheet of a track within a turn has no turns", "+0.500" in r["nearSheet"] and "turn" not in r["nearSheet"].replace("turns without end", ""), r["nearSheet"])
    finally:
        browser.close()

srv.shutdown()
srv.server_close()
mc.close()
finish("test_body_parts_page")
