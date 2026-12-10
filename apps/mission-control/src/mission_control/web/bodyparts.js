// The parts of a robot's body for the Body tab's inspector (acceptance gap D7), from three sources and no others: the description (DESCRIPTION: the
// links, joints and their limits of robot.urdf), the robot's state (LIVE: status.joints, and the targets, velocities and currents when the robot
// sends them, status.sensors, battery) and the profile's sensors (PROFILE: capabilities.sensors). What none of them carries is NOT YET, said as such;
// a value is never made up. Pure functions: no DOM, no three.js.

const DEG = 180 / Math.PI;
export const NO_ANGLE = 'no angle sent';
// a simulated robot's "current" is the simulator's actuator force, a stand-in (CONTRACT.md, joint_currents_ma), not a servo's mA: the unit says so
export const simOf = (robot) => !!(robot && robot.profile && robot.profile.variant === 'sim');
export const currentText = (ma, sim) => ma.toFixed(1) + (sim ? ' sim force' : ' mA');
export const CURRENT_TAG = 'sim stand-in (actuator force)';
export const sgn = (v, d) => (v < 0 ? '−' : '+') + Math.abs(v).toFixed(d);
export const deg = (rad, d = 1) => sgn(rad * DEG, d) + '°';
export const pct = (v, lo, hi) => Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100));
// A continuous joint's angle is its motor's encoder count (CONTRACT: status.joints), so it grows with every turn the track ever made: +316.498 rad reads as
// nothing. It is shown wrapped to (-pi, pi] with the whole turns beside it; any other joint is as it is. The trace keeps the raw series (a time series, which
// does not jump where the wrap does) and says so.
export function wrapped(rad, type) {
  if (type !== 'continuous' || !Number.isFinite(rad)) return { angle: rad, turns: 0 };
  const k = Math.ceil((rad - Math.PI) / (2 * Math.PI));
  return { angle: rad - k * 2 * Math.PI, turns: k };
}
export const turnsText = (k) => (k ? `${k < 0 ? '−' : ''}${Math.abs(k)} turn${Math.abs(k) === 1 ? '' : 's'}` : null);
const num = (x) => typeof x === 'number' && Number.isFinite(x);

const words = (s) => { const t = s.replace(/_/g, ' '); return t[0].toUpperCase() + t.slice(1); };
const meshName = (m) => m.replace(/^.*\//, '').replace(/\.stl$/i, '');

// What kind of body this is, for what its parts are called: the profile's kinematics (LEGGED is legs, the others wheels or tracks), else the description's own
// joints (one that is not continuous makes it legged). `drive` is the profile's body.drive (tracks or wheels) where it says.
export function bodyKind(robot, desc) {
  const k = robot && robot.factsheet && robot.factsheet.typeSpecification && robot.factsheet.typeSpecification.mobileRobotKinematics;
  const drive = (robot && robot.body && robot.body.drive) || null;
  const moving = ((desc && desc.joints) || []).filter((j) => j.type !== 'fixed');
  const wheeled = k ? k !== 'LEGGED' : moving.length > 0 && moving.every((j) => j.type === 'continuous');
  return { wheeled, drive: wheeled ? drive : null };
}

// a wheeled robot's list of parts is of motors, a legged robot's of joints
export const listTitle = (kind) => (kind.wheeled ? 'Motors' : 'Joints');
const KICKER = { sensor: 'SENSOR', root: 'BODY', motor: 'MOTOR', idler: 'IDLER', joint: 'JOINT' };
export const kicker = (part) => KICKER[part.kind === 'joint' ? part.role : part.kind];

// A wheeled robot's joint is a motor when the profile names it in joints.names (the robot measures it), an idler when the profile names others and not
// this one (no motor, no encoder), else just a joint: with no list nothing says which. Named from the role: the side and the drive's word (Left track).
function roleOf(j, kind, named) {
  if (!kind.wheeled || j.type !== 'continuous' || !named) return 'joint';
  return named.includes(j.name) ? 'motor' : 'idler';
}
function nameOf(j, role, kind) {
  const noun = kind.drive === 'tracks' ? 'track' : kind.drive === 'wheels' ? 'wheel' : null;
  const bits = j.name.split('_').map((t) => (t === 'wheel' && noun ? noun : t));
  if (kind.wheeled && noun && j.type === 'continuous' && bits.every((t) => t === 'left' || t === 'right')) bits.push(noun);
  return words(bits.join('_'));
}

// What a robot may send per joint beside its angle: the page names each one it does not under NOT SENT YET
const FIELDS = [['target', 'Target', 'rad', 'the commanded angle'], ['velocity', 'Velocity', 'rad/s', 'the joint\'s speed'], ['current', 'Current', 'mA', 'the motor\'s current']];

// every part of the body in the order a person reads it: sensors, the root when something hangs from it that is not a joint, then the joints
// walked from the root out (a chain at a time: the left leg, the head, the right leg), each with its code (J03, S01) from that order.
export function buildParts(desc, robot) {
  if (!desc) return [];
  const links = Object.fromEntries(desc.links.map((l) => [l.name, l]));
  const kids = {};
  for (const j of desc.joints) (kids[j.parent] ||= []).push(j);
  const meshesOf = (link) => [...new Set((links[link]?.visuals || []).map((v) => meshName(v.mesh)))];
  const total = (link) => (links[link]?.visuals || []).length;
  const ordered = [];
  const walk = (link) => { for (const j of kids[link] || []) { ordered.push(j); walk(j.child); } };
  walk(desc.root);
  const sensors = ((robot && robot.capabilities && robot.capabilities.sensors) || []).filter((s) => s && s.id);
  const parts = [];
  // a sensor hangs from the link its `frame` names in the profile, else from the root (the frame its mount is given in)
  for (const s of sensors) {
    const at = s.frame && links[s.frame] ? s.frame : desc.root;
    parts.push({ id: 'sensor:' + s.id, kind: 'sensor', name: words(s.id) + ' sensor', link: at, parent: at, children: [], sensor: s, meshes: meshesOf(at), meshTotal: total(at) });
  }
  if (sensors.length) parts.push({ id: 'root:' + desc.root, kind: 'root', name: words(desc.root), link: desc.root, parent: null, children: (kids[desc.root] || []).map((j) => j.child), meshes: meshesOf(desc.root), meshTotal: total(desc.root) });
  const servo = (link) => meshesOf(link).some((m) => /^xl330/i.test(m));
  const kind = bodyKind(robot, desc), named = robot && robot.body && Array.isArray(robot.body.joints) ? robot.body.joints : null;
  for (const j of ordered) {
    if (j.type === 'fixed') continue;
    const role = roleOf(j, kind, named);
    parts.push({ id: j.name, kind: 'joint', role, name: nameOf(j, role, kind), link: j.child, joint: j.name, parent: j.parent, children: (kids[j.child] || []).map((c) => c.child), type: j.type,
      axis: j.axis, lower: j.lower, upper: j.upper, meshes: meshesOf(j.child), meshTotal: total(j.child), servo: servo(j.parent) || servo(j.child) });
  }
  parts.forEach((p, i) => { p.index = i + 1; p.code = (p.kind === 'root' ? 'R' : kicker(p)[0]) + String(i + 1).padStart(2, '0'); });
  return parts;
}

// what the robot says of this part right now: { angle, target, velocity, current, sensor } (null for what it does not send)
export function readout(part, status) {
  const st = status || {};
  const pick = (field) => (st[field] && num(st[field][part.joint]) ? st[field][part.joint] : null);
  if (part.kind === 'joint') {
    const angle = st.joints && num(st.joints[part.joint]) ? st.joints[part.joint] : null;
    const target = pick('joint_targets');
    return { angle, target, velocity: pick('joint_velocities'), current: pick('joint_currents_ma'), error: angle != null && target != null ? target - angle : null,
      sends: { target: !!(st.joint_targets && part.joint in st.joint_targets), velocity: !!(st.joint_velocities && part.joint in st.joint_velocities),
        current: !!(st.joint_currents_ma && part.joint in st.joint_currents_ma) } };
  }
  if (part.kind === 'sensor') return { sensor: (st.sensors && st.sensors[part.sensor.id]) || null };
  return { battery: num(st.battery_pct) ? st.battery_pct : null, volts: num(st.battery_v) ? st.battery_v : num(st.battery_mv) ? st.battery_mv / 1000 : null, pose: st.pose != null };
}

// the one-line reading of a sensor, from what nxt-web reports under the id the profile gave it: null when the robot reports none
export function sensorText(part, rd) {
  const s = rd.sensor;
  if (!s) return null;
  if (s.error) return 'error';
  if ('range_m' in s) return s.range_m == null ? 'nothing in range' : (s.range_m * 100).toFixed(0) + ' cm';
  if ('label' in s || 'value' in s) return s.label != null ? String(s.label) : s.value != null ? String(s.value) : null;
  return null;
}

// The traffic light of a part (the operator, 2026-12-09): ok (green) when the robot reports it and no alarm of the last minute names it, unsure
// (yellow) when it has no data (not sent, or the robot is offline or its state is stale) or a minor alarm names it, bad (red) when a major or critical
// one does or a sensor reports an error. `states` is jointStates' answer; `fresh` is false when the robot's state is not current.
export function light(part, rd, states, fresh) {
  const bad = { tone: 'bad', word: 'FAULT' }, unsure = { tone: 'unsure', word: 'NO DATA' }, ok = { tone: 'ok', word: 'OK' };
  if (part.kind === 'joint') {
    const s = states && states[part.joint];
    if (s && s.state === 'error') return { ...bad, why: `${s.anomaly}, major` };
    if (s) return { tone: 'unsure', word: 'CHECK', why: `${s.anomaly}, minor` };
    if (rd.angle == null) return { ...unsure, why: NO_ANGLE };
    if (!fresh) return { ...unsure, why: 'robot not reporting' };
    return { ...ok, why: 'ok' };
  }
  if (part.kind === 'sensor') {
    if (rd.sensor && rd.sensor.error) return { ...bad, why: 'sensor error' };
    if (!rd.sensor || !fresh) return { ...unsure, why: !rd.sensor ? 'not read' : 'robot not reporting' };
    return { ...ok, why: 'reads' };
  }
  if (!fresh) return { ...unsure, why: 'robot not reporting' };
  return { ...ok, why: 'reporting' };
}

// what this part has not got from the robot: [{ key, label, unit, why }]; the sheet lists them and each card says NOT YET
export function missing(part, rd, robotLabel) {
  const out = [];
  if (part.kind === 'sensor') { if (!rd.sensor) out.push({ key: 'reading', label: 'Reading', unit: '', why: `${robotLabel} sends no reading for ${part.sensor.id}` }); return out; }
  if (part.kind === 'root') {
    if (rd.battery == null) out.push({ key: 'battery', label: 'Battery', unit: '%', why: `${robotLabel} sends no battery` });
    if (!rd.pose) out.push({ key: 'pose', label: 'Pose', unit: '', why: `${robotLabel} sends no pose` });
    return out;
  }
  if (rd.angle == null) out.push({ key: 'angle', label: 'Angle', unit: 'rad', why: `${robotLabel}: ${NO_ANGLE} for ${part.joint}` + (part.role === 'idler' ? ' (no motor, no encoder)' : '') });
  for (const [key, label, unit, what] of FIELDS) if (!rd.sends[key]) out.push({ key, label, unit, why: `${robotLabel} does not send ${what} of ${part.joint}` });
  if (rd.angle == null) out.push({ key: 'temperature', label: 'Temperature', unit: '°C', why: 'no robot sends a joint\'s temperature yet' });      // a part with an angle has the Temperature card, which says it
  return out;
}

// the alarms of the last minute that name this joint, newest first: [{ anomaly, severity, ago }]
export function alarmsOf(part, alarms, now, within) {
  if (part.kind !== 'joint') return [];
  return alarms.filter((x) => x.a && x.a.values && x.a.values.joint === part.joint && x.t <= now && now - x.t <= within)
    .map((x) => ({ anomaly: x.a.anomaly, severity: x.a.severity, ago: Math.max(0, Math.round(now - x.t)) })).sort((a, b) => a.ago - b.ago);
}
