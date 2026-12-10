// The Body tab's part sheet, the strip of part tiles under the view and the "body at a glance" line (acceptance gap D7), painted from bodyparts.js's
// readouts. Every value says where it comes from: LIVE (the robot's state), DESCRIPTION (robot.urdf), PROFILE (the robot's profile) or NOT YET (no robot
// sends it). Text goes in by textContent. A tile is built once per set of parts and updated in place, so a focused tile stays focused at 2 Hz.
import { sgn, deg, pct, wrapped, turnsText, readout, sensorText, light, missing, alarmsOf, bodyKind, NO_ANGLE, simOf, currentText, CURRENT_TAG } from './bodyparts.js';
import { traceBlock } from './bodytrace.js';

const el = (tag, cls, ...kids) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(String(k)));
  return e;
};
const SRC = { live: 'LIVE', desc: 'DESCRIPTION', profile: 'PROFILE', none: 'NOT YET' };
const src = (kind, what) => { const e = el('span', 'ps-src', SRC[kind] + (what ? ' · ' + what : '')); e.dataset.src = kind; return e; };
const card = (label, value, kind, what, dashed) => {
  const c = el('div', 'ps-card' + (dashed ? ' none' : ''), el('div', 'ps-k', label), el('div', 'ps-v num', value), src(kind, what));
  return c;
};
const WINDOW_S = 20;

function limits(part, rd) {
  const lo = part.lower, hi = part.upper;
  if (part.type === 'continuous' || lo == null || hi == null) {
    return el('div', 'ps-limits', el('div', 'ps-nolimit', 'No limit: a continuous joint turns without end'), src('desc', 'robot.urdf'));
  }
  const bar = el('div', 'ps-track');
  const zero = el('i', 'ps-zero'); zero.style.left = pct(0, lo, hi) + '%';
  bar.append(zero);
  if (rd.angle != null) {
    const a = pct(rd.angle, lo, hi), z = pct(0, lo, hi), fill = el('i', 'ps-fill');
    fill.style.left = Math.min(a, z) + '%'; fill.style.width = Math.abs(a - z) + '%';
    bar.append(fill);
  }
  if (rd.target != null) { const t = el('i', 'ps-tmark'); t.style.left = `calc(${pct(rd.target, lo, hi)}% - 1.5px)`; bar.append(t); }
  if (rd.angle != null) { const m = el('i', 'ps-amark'); m.style.left = `calc(${pct(rd.angle, lo, hi)}% - 8px)`; bar.append(m); }
  return el('div', 'ps-limits', bar, el('div', 'ps-lims', el('span', 'num', deg(lo, 0)), el('span', null, 'limits from robot.urdf'), el('span', 'num', deg(hi, 0))));
}

const meshesText = (p) => !p.meshes.length ? 'none' : p.meshes.slice(0, 3).join(', ') + (p.meshes.length > 3 ? ` +${p.meshes.length - 3}` : '') + (p.meshTotal > p.meshes.length ? ` (${p.meshTotal} meshes)` : '');

// What carries this part, and where that is known from: a motor or an idler by the profile's joints.names, a servo by its mesh name (inferred: nothing
// in the state says so), and a motor with an encoder by its angle being sent
export function hardware(part, rd, ctx) {
  if (part.kind === 'sensor') { const s = part.sensor; return `${s.kind} sensor${s.port != null ? ', port ' + s.port : ''}${s.source ? ', via ' + s.source : ''}`; }
  if (part.kind === 'root') return 'the body\'s root link: no joint';
  const robot = (ctx && ctx.robot) || {}, st = (ctx && ctx.status) || {};
  if (part.role === 'idler') return 'no motor, no encoder' + (bodyKind(robot).drive === 'tracks' ? ': follows the track' : '');
  if (part.role === 'motor') {
    const brand = /^nxt/i.test(robot.kind || '') ? 'NXT ' : /^ev3/i.test(robot.kind || '') ? 'EV3 ' : '', port = st.joint_ports && st.joint_ports[part.joint];
    return `${brand}motor${port ? ', port ' + port : ''}` + (rd.angle != null ? ', reports its angle' : '');
  }
  if (part.servo) return 'XL330 servo (from the mesh name)' + (rd.angle != null ? ', reports its angle' : '');
  return rd.angle != null ? 'a motor with an encoder (inferred from its angle)' : 'not known: nothing sends it';
}

const fromProfile = (part) => part.kind === 'sensor' || part.role === 'motor' || part.role === 'idler';

function chain(part, parts) {
  const names = (links) => links.map((l) => l).join(', ');
  if (part.kind === 'sensor') return `mounted on ${part.link}` + (part.sensor.mount ? '' : ' (its position is not declared: the dashed dot marks the link)');
  if (part.kind === 'root') return `${part.link} (root)` + (part.children.length ? `  →  ${names(part.children)}` : '');
  return `${part.parent}  →  ${part.link}` + (part.children.length ? `  →  ${names(part.children)}` : '');
}

function ident(part) {
  if (part.kind === 'sensor') return `sensor · mounted on ${part.parent}`;
  if (part.kind === 'root') return `link ${part.link} · the root of the body`;
  return `link ${part.link} · joint ${part.joint} · ${part.type}${part.axis ? ' · axis ' + part.axis.map((x) => +x.toFixed(2)).join(' ') : ''}`;
}

// the sheet for one part: a fresh element each time its numbers change
export function sheet(part, parts, ctx, rd, lt) {
  const live = part.kind === 'joint' && rd.angle != null;
  const top = el('div', 'ps-top', el('span', 'ps-kicker', 'PART SHEET'), el('span', 'ps-code', `${part.code} of ${parts.length}`), el('span', 'ps-sp'), (() => { const b = el('span', 'ps-state', lt.word); b.dataset.tone = lt.tone; return b; })());
  const head = el('div', 'ps-head', el('h3', 'ps-name', part.name), el('p', 'ps-ident mono', ident(part)));
  const body = [];
  if (live) {
    const target = rd.target != null ? [el('div', 'ps-target num', 'target ' + sgn(rd.target, 3)), el('div', 'ps-err num', 'error ' + sgn(rd.error, 3) + ' rad')]
      : [el('div', 'ps-target none', 'target not sent yet')];
    const w = wrapped(rd.angle, part.type), turns = turnsText(w.turns);
    body.push(el('div', 'ps-big', el('span', 'ps-angle num', sgn(w.angle, 3)), el('span', 'ps-unit num', 'rad · ' + deg(w.angle) + (turns ? ' · ' + turns : '')), el('span', 'ps-sp'), el('div', 'ps-tcol', target)));
    body.push(src('live', 'status.joints'));
    body.push(limits(part, rd));
    body.push(el('div', 'ps-cards3',
      rd.velocity != null ? card('Velocity', sgn(rd.velocity, 2), 'live', 'rad/s') : card('Velocity', '—', 'none', 'not sent', true),
      rd.current != null ? card('Current', rd.current.toFixed(1), 'live', simOf(ctx.robot) ? CURRENT_TAG : 'mA') : card('Current', '—', 'none', 'not sent', true),
      card('Temperature', '—', 'none', 'per motor', true)));
    body.push(traceBlock(part, ctx, WINDOW_S, el));
  } else if (part.kind === 'joint') {
    body.push(el('div', 'ps-big', el('span', 'ps-angle num none', '—'), el('span', 'ps-unit num', 'rad')));
    body.push(limits(part, rd));
  } else if (part.kind === 'sensor') {
    const text = sensorText(part, rd), s = part.sensor;
    body.push(el('div', 'ps-big', el('span', 'ps-angle num' + (text == null ? ' none' : ''), text == null ? '—' : text)));
    const declared = s.fov_deg != null || s.mount, body_ = ctx.robot && ctx.robot.body, used = body_ ? (body_.used_by || {})[s.id] || [] : null;
    body.push(el('div', 'ps-cards3',
      text != null ? card('Reading now', text, 'live', 'status.sensors.' + s.id) : card('Reading', '—', 'none', 'not sent', true),
      card('Cone, mount', [s.fov_deg != null ? s.fov_deg + '°' : null, s.mount ? `${s.mount.x_m} m fwd` : null].filter(Boolean).join(' · ') || '—', declared ? 'profile' : 'none', declared ? 'sensors.' + s.id : 'not declared', !declared),
      used == null ? card('Used by', '—', 'none', 'no profile', true) : card('Used by', used.length ? used.join(', ') : 'nothing', 'profile', 'plugins')));
  } else {
    const fp = ctx.robot && ctx.robot.body && ctx.robot.body.footprint, hangs = card('Hangs from it', `${part.children.length} links, ${parts.filter((x) => x.kind === 'sensor').length} sensors`, 'desc', 'robot.urdf');
    const volts = rd.volts != null ? rd.volts.toFixed(1) + ' V \u00b7 ' : '';
    const print = fp && fp.radius_m != null ? card('Footprint', `r ${fp.radius_m} m`, 'profile', 'footprint') : null;
    if (print && fp.measured) print.title = fp.measured;
    body.push(el('div', print ? 'ps-cards3' : 'ps-cards2',
      rd.battery != null ? card('Battery', volts + rd.battery.toFixed(0) + ' %', 'live', 'status.battery_pct') : card('Battery', '—', 'none', 'not sent', true), print, hangs));
  }
  const gone = missing(part, rd, ctx.robotLabel);
  if (gone.length) body.push(el('div', 'ps-notyet', el('div', 'ps-nk', 'NOT SENT YET'), el('ul', 'ps-nl', gone.map((m) => el('li', null, el('b', null, m.label + ': '), m.why)))));
  const al = alarmsOf(part, ctx.alarms, ctx.now, ctx.within);
  const alarmText = part.kind !== 'joint' ? 'not watched per part' : al.length ? al.map((a) => `${a.anomaly} (${a.severity}, ${a.ago} s ago)`).join('; ') : 'none (watching joint_overload, joint_tracking, motor_hot)';
  const facts = el('dl', 'ps-facts', el('dt', null, 'Chain'), el('dd', 'mono', chain(part, parts)), el('dt', null, 'Hardware'), el('dd', null, hardware(part, rd, ctx), fromProfile(part) ? [' ', src('profile', part.kind === 'sensor' ? 'sensors.' + part.sensor.id : 'joints.names')] : null),
    el('dt', null, 'Meshes'), el('dd', 'mono', meshesText(part)), el('dt', null, 'Alarms, 60 s'), el('dd', al.length ? 'bad' : '', alarmText));
  const legend = el('div', 'ps-legend', src('live', 'the robot\'s state'), src('desc', 'robot.urdf'), src('none', 'no robot sends it'));
  return [top, head, ...body.filter(Boolean), facts, legend];
}

// the tile of one part in the strip: built once, updated in place
function makeTile(part, on) {
  const t = el('button', 'tile'); t.type = 'button'; t.dataset.part = part.id;
  t.append(el('span', 'tile-head', el('span', 'tile-name', part.name), el('span', 'dot')), el('span', 'tile-val num'), el('span', 'tile-bar', el('i', 'tile-mark')), el('span', 'tile-sub num'));
  t.addEventListener('click', () => on.pick(part.id));
  t.addEventListener('mouseenter', () => on.hover(part.id));
  t.addEventListener('mouseleave', () => on.hover(null));
  t.addEventListener('focus', () => on.hover(part.id));
  t.addEventListener('blur', () => on.hover(null));
  return t;
}

// the value, the second line and where the angle sits within the limits (percent, null when it has no limits), for a tile and a label
export function partText(part, rd, sim = false) {
  let val, sub, mark = null;
  if (part.kind === 'joint') {
    const w = rd.angle != null ? wrapped(rd.angle, part.type) : null;
    val = w ? sgn(w.angle, 2) + ' rad' : '\u2014';
    const bits = [];
    if (rd.angle == null) bits.push(NO_ANGLE);
    else { bits.push(rd.target != null ? 'tgt ' + sgn(rd.target, 2) : deg(w.angle, 0)); if (w.turns) bits.push(turnsText(w.turns)); if (rd.current != null) bits.push(currentText(rd.current, sim)); }
    sub = bits.join(' \u00b7 ');
    if (rd.angle != null && part.lower != null && part.upper != null && part.type !== 'continuous') mark = { at: pct(rd.angle, part.lower, part.upper), target: rd.target != null ? pct(rd.target, part.lower, part.upper) : null, zero: pct(0, part.lower, part.upper) };
  } else if (part.kind === 'sensor') { val = sensorText(part, rd) ?? '\u2014'; sub = 'sensor'; }
  else { val = 'root'; sub = rd.battery != null ? rd.battery.toFixed(0) + ' % battery' : 'no joint'; }
  return { val, sub, mark };
}

function paintTile(t, part, rd, lt, selected, active, sim) {
  t.setAttribute('aria-pressed', String(selected));
  t.classList.toggle('on', active);
  t.querySelector('.dot').dataset.tone = lt.tone;
  const { val, sub, mark } = partText(part, rd, sim);
  t.querySelector('.tile-val').textContent = val;
  t.querySelector('.tile-sub').textContent = sub;
  const m = t.querySelector('.tile-mark');
  m.hidden = mark == null;
  if (mark != null) m.style.left = `calc(${mark.at}% - 3.5px)`;
  t.setAttribute('aria-label', `${part.name}: ${val}, ${lt.word.toLowerCase()}`);
}

// glance: what the body is, in numbers from the description and the state; nothing guessed
export function glanceText(parts, ctx) {
  const joints = parts.filter((p) => p.kind === 'joint'), sensors = parts.filter((p) => p.kind === 'sensor');
  const st = ctx.status || {}, angles = joints.filter((p) => st.joints && typeof st.joints[p.joint] === 'number').length;
  const known = new Set(joints.map((p) => p.joint));
  const stray = Object.keys(st.joints || {}).filter((n) => !known.has(n));
  const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
  const wheeled = bodyKind(ctx.robot).wheeled || joints.some((p) => p.role !== 'joint');
  const motors = joints.filter((p) => p.role === 'motor'), idlers = joints.filter((p) => p.role === 'idler'), plain = joints.filter((p) => p.role === 'joint');
  const what = wheeled ? [motors.length ? n(motors.length, 'motor', 'motors') : null, idlers.length ? n(idlers.length, 'idler', 'idlers') : null, plain.length ? n(plain.length, 'joint', 'joints') : null]
    : [n(joints.length, 'joint', 'joints')];
  const reports = joints.length ? (!wheeled && angles === joints.length ? 'all report an angle' : `${angles} report an angle`) : null;
  const hot = st.motor_temp && typeof st.motor_temp.max_c === 'number' ? `hottest motor ${st.motor_temp.max_c.toFixed(0)} \u00b0C (${st.motor_temp.hottest}, whole-body value only)` : null;
  const volts = typeof st.battery_v === 'number' ? st.battery_v : typeof st.battery_mv === 'number' ? st.battery_mv / 1000 : null;
  const battery = typeof st.battery_pct === 'number' ? `battery ${volts != null ? volts.toFixed(1) + ' V \u00b7 ' : ''}${st.battery_pct.toFixed(0)} %` : volts != null ? `battery ${volts.toFixed(1)} V` : null;
  const bits = [...what, sensors.length ? n(sensors.length, 'sensor', 'sensors') : null, reports,
    stray.length ? `${stray.join(', ')} reported, not in the model` : null, hot, battery,
    'temperature per joint: not sent yet'];
  return bits.filter(Boolean).join(' \u00b7 ');
}

export function createPanels(hosts, on) {
  let ids = null, tiles = new Map(), lastSig = null, lastTrace = null;
  return {
    paint(parts, ctx) {
      const states = ctx.states, rds = new Map(parts.map((p) => [p.id, readout(p, ctx.status)])), lts = new Map(parts.map((p) => [p.id, light(p, rds.get(p.id), states, ctx.fresh)]));
      const sig = parts.map((p) => p.id).join('|');
      if (sig !== ids) {
        ids = sig; tiles = new Map(parts.map((p) => [p.id, makeTile(p, on)]));
        hosts.strip.replaceChildren(...tiles.values());
      }
      const active = ctx.hover ?? ctx.sel;
      for (const p of parts) paintTile(tiles.get(p.id), p, rds.get(p.id), lts.get(p.id), p.id === ctx.sel, p.id === active, simOf(ctx.robot));
      hosts.glance.textContent = glanceText(parts, ctx);
      const part = parts.find((p) => p.id === ctx.sel) || parts[0];
      if (!part) { hosts.sheet.replaceChildren(el('div', 'empty', 'This robot has no parts to show.')); return { rds, lts }; }
      const rd = rds.get(part.id), lt = lts.get(part.id);
      const key = JSON.stringify([part.id, rd, lt, alarmsOf(part, ctx.alarms, ctx.now, ctx.within), ctx.fresh, ctx.robotLabel, simOf(ctx.robot), ctx.robot && ctx.robot.body]);
      // the sheet is rebuilt only when what it says changes (a rebuild drops a selection in it); its trace slides every second, so only that block is redrawn
      const traceKey = JSON.stringify([ctx.hist && ctx.hist[part.joint], Math.floor(ctx.now)]);
      if (key !== lastSig) { lastSig = key; lastTrace = traceKey; hosts.sheet.dataset.part = part.id; hosts.sheet.replaceChildren(...sheet(part, parts, ctx, rd, lt)); }
      else if (traceKey !== lastTrace) {
        lastTrace = traceKey;
        const old = hosts.sheet.querySelector('.ps-trace');
        if (old) old.replaceWith(traceBlock(part, ctx, WINDOW_S, el));
      }
      return { rds, lts };
    },
    clear() { ids = null; lastSig = null; lastTrace = null; tiles = new Map(); hosts.strip.replaceChildren(); hosts.sheet.replaceChildren(); hosts.glance.textContent = ''; },
  };
}
