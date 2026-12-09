// The parts of a robot's body for the Body tab's inspector (acceptance gap D7), from three sources and no others: the description (DESCRIPTION: the
// links, joints and their limits of robot.urdf), the robot's state (LIVE: status.joints, and the targets, velocities and currents when the robot
// sends them, status.sensors, battery) and the profile's sensors (PROFILE: capabilities.sensors). What none of them carries is NOT YET, said as such;
// a value is never made up. Pure functions: no DOM, no three.js.

const DEG = 180 / Math.PI;
export const sgn = (v, d) => (v < 0 ? '−' : '+') + Math.abs(v).toFixed(d);
export const deg = (rad, d = 1) => sgn(rad * DEG, d) + '°';
export const pct = (v, lo, hi) => Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100));
const num = (x) => typeof x === 'number' && Number.isFinite(x);

const words = (s) => { const t = s.replace(/_/g, ' '); return t[0].toUpperCase() + t.slice(1); };
const meshName = (m) => m.replace(/^.*\//, '').replace(/\.stl$/i, '');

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
  for (const s of sensors) parts.push({ id: 'sensor:' + s.id, kind: 'sensor', name: words(s.id) + ' sensor', link: desc.root, parent: desc.root, children: [], sensor: s, meshes: meshesOf(desc.root), meshTotal: total(desc.root) });
  if (sensors.length) parts.push({ id: 'root:' + desc.root, kind: 'root', name: words(desc.root), link: desc.root, parent: null, children: (kids[desc.root] || []).map((j) => j.child), meshes: meshesOf(desc.root), meshTotal: total(desc.root) });
  const servo = (link) => meshesOf(link).some((m) => /^xl330/i.test(m));
  for (const j of ordered) {
    if (j.type === 'fixed') continue;
    parts.push({ id: j.name, kind: 'joint', name: words(j.name), link: j.child, joint: j.name, parent: j.parent, children: (kids[j.child] || []).map((c) => c.child), type: j.type,
      axis: j.axis, lower: j.lower, upper: j.upper, meshes: meshesOf(j.child), meshTotal: total(j.child), servo: servo(j.parent) || servo(j.child) });
  }
  parts.forEach((p, i) => { p.index = i + 1; p.code = (p.kind === 'sensor' ? 'S' : p.kind === 'root' ? 'R' : 'J') + String(i + 1).padStart(2, '0'); });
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
  return { battery: num(st.battery_pct) ? st.battery_pct : null };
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
    if (rd.angle == null) return { ...unsure, why: 'no angle sent' };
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
  if (part.kind !== 'joint') return out;
  if (rd.angle == null) out.push({ key: 'angle', label: 'Angle', unit: 'rad', why: `${robotLabel} sends no angle for ${part.joint}` + (part.type === 'continuous' ? ' (no encoder on it)' : '') });
  for (const [key, label, unit, what] of FIELDS) if (!rd.sends[key]) out.push({ key, label, unit, why: `${robotLabel} does not send ${what} of ${part.joint}` });
  out.push({ key: 'temperature', label: 'Temperature', unit: '°C', why: 'no robot sends a joint\'s temperature yet' });
  return out;
}

// the alarms of the last minute that name this joint, newest first: [{ anomaly, severity, ago }]
export function alarmsOf(part, alarms, now, within) {
  if (part.kind !== 'joint') return [];
  return alarms.filter((x) => x.a && x.a.values && x.a.values.joint === part.joint && x.t <= now && now - x.t <= within)
    .map((x) => ({ anomaly: x.a.anomaly, severity: x.a.severity, ago: Math.max(0, Math.round(now - x.t)) })).sort((a, b) => a.ago - b.ago);
}
