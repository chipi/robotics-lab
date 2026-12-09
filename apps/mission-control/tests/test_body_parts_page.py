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
        check("must fail: a part that reports its angle and sends its fields has no NOT SENT YET entry for the temperature the card already says",
              "temperature" not in dict(r["missingLive"]), r["missingLive"])
    finally:
        browser.close()

srv.shutdown()
srv.server_close()
mc.close()
finish("test_body_parts_page")
