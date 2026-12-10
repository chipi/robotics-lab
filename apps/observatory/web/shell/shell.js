// The miniview workbench, built once for both pages (UXS-001 "The whole page"): top bar, outliner and
// stream properties, inspector, timeline, status bar, themes, keys. A page supplies only a renderer
// adapter, which draws into #stage; everything else, and every byte of data, is this file's (the data
// comes only from the API, CONTRACT.md).
//
// adapter = {
//   init(stage, shell)       create the canvas inside the stage element; shell.M is the model
//   setScene(scene)          the scene (world frame) of the run about to open
//   setRun(run, fr)          a run's summary and the frames loaded so far (ticks 0..n-1 without a hole); again when what depends on an epoch changed
//   append(range)            the run grew: range = {i0, i1, plans: [k..], worlds: [k..]}, the ticks i0..i1-1 and the plan and world numbers that became available; nothing is rebuilt
//   setEvents()              the run recorded an anomaly, a contact or an evaluator event (a live run): only its pins and the alerts' ring are drawn again
//   setFound(found)          what the analysis found (the anomalies route's records) for the run drawn: only their pins are drawn again
//   setLayout(view, frame)   rebuild the panes for view (top|front|back|left|right|three|3d) and frame
//   draw(sync)               draw the model now (time, visibility, time modes, relations, selection)
//   settled() -> Promise     resolves once what was drawn has been painted
//   resize(), fit(), theme(palette)
//   describe(sel) -> {stream, detail, p:[x,y], height, tick, t, frame, ...} | null
//   cursor(clientX, clientY) -> {axes:['x','y'], v:[a,b], note?} | null   the world axes of the pane under the pointer
//   fillsDrawn(pane) -> whether the faint box faces are drawn in the pane named so (top and 3d: yes; side views: outlines only)
//   project([x,y,z]) -> [clientX, clientY] of a world point in the first pane (tests probe pixels there)
//   scale() -> pixels per metre of the first (bottom-left) orthographic pane, or null (3D)
//   gizmo() -> {x:[dx,dy,dz], y, z} | null     camera-space unit vectors (3D view only)
// }
// shell (given to the adapter): M, shown(id, view), cfg(id), size(id), pick(sel), viewChanged(), tickAt(t), palette(), seek(t)
import { svgI, paintIcons } from './icons.js';
import { RunStore, endWord } from './runstore.js';
import { createSignalsView, sigColor, sampleAt } from './signals.js';
import { seqScale, inkOn, jointLimits, catVar } from './sigviz.js';
import { chainsOf } from '/lib/body/robot.js';
import { sensorFromFrame, sensorFromTrunk, trunkQuat, axes as sensorAxes, FOV_DEG, attentionAt } from './eye.js';
import { statusOf, glyph, label } from '/lib/status.js';
import { aboutT, problemSpans } from './problems.js';
import { lowest, clearanceAt, segmentsOf, scaleOf } from './clearance.js';
import { mountTopBar } from '/lib/brand.js';
import { lazyOpen } from '/lib/lazy.js';
import { createTimeMode } from './timemode.js';
import { parseMoment, momentLink as buildLink, copyText } from './evidence.js';
import { mountLayout, prefs, savePrefs } from './layout.js';
import { createLanes } from './lanes.js';

const API = '/api/v1/';
const json = (u, o) => fetch(u, o).then((r) => { if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); });
const noScene = (id) => ({ id, name: id, kind: 'no layout', frame: 'world', bounds: [-4, 4, -3, 3], boxes: [], hazards: [] });   // a run whose scene has no layout (ADR-0013 `unmapped`)
// each hazard's outline for the renderers: its rectangle, turned by `yaw` about its centre when it has one (ADR-0015's scenes)
function withCorners(sc) {
  for (const h of sc.hazards) {
    const cx = (h.x0 + h.x1) / 2, cy = (h.y0 + h.y1) / 2, c = Math.cos(h.yaw || 0), s = Math.sin(h.yaw || 0);
    h.corners = [[h.x0, h.y0], [h.x1, h.y0], [h.x1, h.y1], [h.x0, h.y1]].map(([x, y]) => [cx + c * (x - cx) - s * (y - cy), cy + s * (x - cx) + c * (y - cy)]);
  }
  return sc;
}
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
// a recorder's run id (run-YYYYMMDD-HHMMSS) reads as its start, month-day hour:minute, so the top bar fits at 1440 px; the id stays in the tooltip
const runLabel = (id) => { const m = /^run-\d{4}(\d{2})(\d{2})-(\d{2})(\d{2})\d{2}$/.exec(id); return m ? `${m[1]}-${m[2]} ${m[3]}:${m[4]}` : id; };
const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
const f3 = (n) => (n == null ? null : +n.toFixed(4));
const fx = (n, d = 3) => (n == null ? '—' : n.toFixed(d).replace('-', '−'));
const nf = (n) => Number(n).toLocaleString('en');
const deg = (r) => (r * 180) / Math.PI;
const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));

const VIEW_ALIAS = { side: 'right', T: 'top', F: 'front', S: 'right', '3D': '3d' };
const VIEWS = ['top', 'front', 'back', 'left', 'right', 'three', '3d'];
// the three.js page's cameras in the world frame (RFC-0013): the sensor's eye, a camera behind the robot, and the watch layout (eye with the top view inset)
const EYE_VIEWS = ['eye', 'chase', 'watch'];
const VIEW_NOTE = {
  eye: 'Eye · what the depth sensor saw, from where it was', chase: 'Chase · behind and above the robot', watch: 'Watch · the eye, the top view inset',
  top: 'Top · x right, y up', front: 'Front · from +x, y right, z up', back: 'Back · from -x, y left, z up',
  left: 'Left · from +y, x left, z up', right: 'Side · from -y, x right, z up', '3d': '3D · perspective, drag to orbit',
  three: 'Three views · top, front and side',
};
// screen directions of the world axes in the one-view layouts (dx, dy up, dz toward the viewer)
const AXES = {
  top: { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }, front: { x: [0, 0, 1], y: [1, 0, 0], z: [0, 1, 0] },
  back: { x: [0, 0, -1], y: [-1, 0, 0], z: [0, 1, 0] }, left: { x: [-1, 0, 0], y: [0, 0, 1], z: [0, 1, 0] },
  right: { x: [1, 0, 0], y: [0, 0, -1], z: [0, 1, 0] },
};
// a group's name (and the names before the sections, 2026-11-16) to its node
const beliefStored = () => { try { return localStorage.getItem('rl.belief') === '1'; } catch (_) { return false; } };
// the detectors this browser switched against the default track (RFC-0019 section 3.2): {id: true | false}; an id with no switch is its default
// (on for the default track, off for the experimental ones), so a new detector comes in as its author set it
const detStored = () => { try { const v = JSON.parse(localStorage.getItem('rl.detectors') || '{}'); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch (_) { return {}; } };
const GROUP_IDS = { Scene: 'g.scene', 'Robot (belief)': 'g.belief', Belief: 'g.belief', Truth: 'g.truth', 'World model': 'g.world', IMU: 'g.imu',
  World: 'sec.world', Body: 'sec.body', Senses: 'sec.senses', Mind: 'sec.mind', 'Other values': 'sec.other',
  Sensors: 'sec.senses', Robot: 'sec.body', Signals: 'sec.other', 'g.sensors': 'sec.senses', 'g.robot': 'sec.body', 'g.Signals': 'sec.other', Plan: 'plan.path', 'g.plan': 'plan.path' };

// drawn size per stream, in pixels: a point's diameter or a line's width (Display > Point size / Line width)
const SIZE_KIND = {
  'sensors.depth.floor': 'point', 'sensors.depth.obstacle': 'point', 'sensors.depth.overhead': 'point', 'sensors.depth.below': 'point',
  'world.obstacles': 'point', 'world.drops': 'point', 'belief.track': 'line', 'truth.track': 'line', 'plan.path': 'line',
};
const SIZE_DEFAULT = { 'world.obstacles': 5, 'world.drops': 6 };

// event kinds: [colour token, stop-like (drawn as a triangle)]. The stops and the refusal take their status's colour (status.js, kind 'event');
// the three neutral kinds are told apart by the categorical ramp, a status never being colour alone
const KINDS = {
  cliff_stop: ['--status-error', 1], reflex_stop: ['--status-alert', 1], refused: ['--status-warn', 1], trapped: ['--status-alert', 1],
  reached: ['--status-ok', 0], tight_pivot: ['--ramp-cat-8', 0], leg: ['--status-neutral', 0], no_survey_turn: ['--ramp-cat-5', 0],
};
// a kind with no colour of its own that the status table calls a problem (stage 7) takes that status's colour, as the lanes draw it; the rest a categorical one
const PROBLEM = { error: 1, alert: 1, warn: 1 };
const kindColor = (k) => (KINDS[k] ? `var(${KINDS[k][0]})` : PROBLEM[statusOf('event', k)] ? `var(--status-${statusOf('event', k)})` : catVar([...k].reduce((a, c) => a * 31 + c.charCodeAt(0), 7)));
const isStop = (k) => (k in KINDS ? !!KINDS[k][1] : /stop|refus|trap/.test(k));
// anomalies (RFC-0019): the severities, in order of how much they matter; each one shows as a status badge (status.js, kind 'severity')
const SEVERITY = ['critical', 'major', 'minor', 'info'];
// A status as the kit's badge: its glyph, a word (the value itself, or the status's word when there is none) and its colour. Colour is for a problem:
// statusOf makes a correct end neutral.
const badge = (kind, value, status = statusOf(kind, value), title = '') => `<span class="ui-badge" data-status="${status}"${title ? ` title="${esc(title)}"` : ''}>`
  + `<span class="ui-glyph" aria-hidden="true">${glyph(status)}</span><span class="ui-word">${esc(value ?? label(status))}</span></span>`;
const MODES = [['at', 'At t'], ['window', 'Window'], ['upto', 'Up to t']];
const MODE_WORD = { at: 'at t', window: 'window', upto: 'up to t' };
const SPEEDS = [0.25, 0.5, 1, 2, 4, 8];
const LANE_NAME = {
  'belief.pose': 'Belief pose', 'truth.pose': 'Truth pose', 'sensors.depth.floor': 'Depth floor', 'sensors.depth.obstacle': 'Depth obstacle',
  'sensors.depth.overhead': 'Depth overhead', 'sensors.depth.below': 'Depth below', 'sensors.tilt': 'Tilt', 'sensors.raw': 'Raw depth frame', 'world.grid': 'Map grid', 'plan.path': 'Plan',
};

// colour (a token) and icon of a stream, by id
function styleOf(id) {
  const c = (v, i) => ({ c: `var(--${v})`, i });
  if (id === 'scene.boxes') return c('data-box', 'box');
  if (id === 'scene.hazards') return c('data-hazard', 'hazard');
  if (id.startsWith('belief.')) return c('data-belief', id.endsWith('track') ? 'track' : 'pose');
  if (id.startsWith('truth.')) return c('data-truth', id.endsWith('track') ? 'track' : 'pose');
  if (id === 'sensors.depth') return c('data-floor', 'points');
  if (id.endsWith('.floor')) return c('data-floor', 'points');
  if (id.endsWith('.obstacle')) return c('data-depth-obstacle', 'points');
  if (id.endsWith('.overhead')) return c('data-depth-overhead', 'points');
  if (id.endsWith('.below')) return c('data-depth-below', 'points');
  if (id === 'sensors.tilt') return c('text-2', 'tilt');
  if (id === 'sensors.raw') return c('data-floor', 'grid');
  if (id === 'world.grid') return c('data-occupied', 'grid');
  if (id === 'world.obstacles') return c('data-obstacle', 'points');
  if (id === 'world.drops') return c('data-drop', 'points');
  if (id === 'world.gaps') return c('data-gap', 'grid');
  if (id === 'plan.path') return c('data-plan', 'route');
  if (id === 'semantic.objects') return c('data-floor', 'box');
  if (id === 'semantic.sighting') return c('data-plan', 'points');
  if (id === 'semantic.areas') return c('data-plan', 'route');
  if (id === 'events') return c('warn', 'flag');
  if (id === 'anomalies') return c('error', 'hazard');
  if (id.startsWith('signals.')) return { c: sigColor(id.slice(8)), i: 'track' };
  return c('text-2', 'points');
}

// ---- the outliner's tree, from the run's stream list: sections by what a stream means for the robot (UXS-001, operator
// 2026-11-16): World (what was there), Body (what the robot is: its model and joints by chain), Senses, Mind (what it
// believed and decided), Other values. The groups inside keep their ids (g.scene, g.truth, g.belief, g.world, ...). ----------
const IMU_SIGNALS = ['pitch_deg', 'roll_deg', 'pitch_rate_dps'];
const SECTION_SUB = { 'sec.world': 'what was really there', 'sec.body': 'what the robot is', 'sec.senses': 'what it perceived',
  'sec.mind': 'what it believed and decided', 'sec.other': 'the robot’s other values' };
// A robot with one range sensor (the NXT's ultrasonic, RFC-0038 step 9c) writes range frames and no depth frame: the run's own streams say
// so, and for it Senses lists what it has, not the 8 x 8 sensor's absent streams.
const isRangeRobot = (streams) => { const by = Object.fromEntries((streams || []).map((s) => [s.id, s])); return by['sensors.range']?.missing === false && by['sensors.raw']?.missing !== false; };
function buildTree(run, desc = null) {
  const S = run.streams || [], taken = new Set(), byId = Object.fromEntries(S.map((s) => [s.id, s]));
  const absent = (s) => isRangeRobot(S) && s.group === 'Sensors' && s.missing;
  S.filter(absent).forEach((s) => taken.add(s.id));
  const mk = (s) => {
    taken.add(s.id);
    const kids = S.filter((x) => x.parent === s.id && !absent(x)).map(mk);
    return kids.length ? { id: s.id, s, kids, i: 'points', sfx: s.frame } : { id: s.id, s, leaf: true };
  };
  const ids = (list) => list.filter((id) => byId[id] && !taken.has(id)).map((id) => mk(byId[id]));
  const ofGroup = (groups) => S.filter((s) => groups.includes(s.group) && !s.parent && !taken.has(s.id)).map(mk);
  const frameOf = (kids) => { const fr = new Set(); const walk = (k) => k.forEach((n) => (n.kids ? walk(n.kids) : fr.add(n.s.frame))); walk(kids); return fr.size === 1 ? [...fr][0] : ''; };
  const grp = (id, name, kids, sfx, i = 'group') => (kids.length ? { id, name, kids, i, sfx: sfx ?? frameOf(kids) } : null);
  const section = (id, name, kids, sfx = '') => { const k = kids.filter(Boolean); return k.length ? { id, name, kids: k, i: 'group', sfx, section: true } : null; };
  const sig = (name) => `signals.${name}`;

  // the joints (ADR-0016's joint_* signals), by the chains of the robot's description; a joint it does not name, or a robot
  // with none, goes in one Joints group. Their names are the robot's own (technical names only, for now).
  const jointIds = S.filter((s) => s.id.startsWith('signals.joint_')).map((s) => s.id);
  const jointNode = (id) => { taken.add(id); return { id, s: byId[id], leaf: true, label: id.slice('signals.joint_'.length), joint: id.slice('signals.joint_'.length) }; };
  const chainGroups = [];
  if (desc) for (const c of chainsOf(desc)) {
    const kids = c.joints.map((j) => sig('joint_' + j.name)).filter((id) => byId[id] && !taken.has(id)).map(jointNode);
    if (kids.length) chainGroups.push({ id: 'g.chain.' + c.name.toLowerCase().replace(/[^a-z0-9]+/g, '_'), name: c.name, kids, i: 'group', sfx: `${kids.length} joints` });
  }
  const rest = jointIds.filter((id) => !taken.has(id)).map(jointNode);
  if (rest.length) chainGroups.push({ id: 'g.joints', name: 'Joints', kids: rest, i: 'group', sfx: `${rest.length} joints` });
  const model = desc ? { id: 'body.model', name: '3D model', leaf: true, model: true, sfx: `${desc.links.length} parts`, i: 'robot' } : null;

  const tree = [
    section('sec.world', 'World', [grp('g.scene', 'Scene', ofGroup(['Scene'])), grp('g.truth', 'Truth', ofGroup(['Truth']), 'world · sim only')]),
    section('sec.body', 'Body', [model, ...chainGroups], run.robot?.name || ''),
    section('sec.senses', 'Senses', [...ids(['sensors.range', 'sensors.depth', 'sensors.raw']),
      grp('g.imu', 'IMU', [...ids(['sensors.tilt']), ...ids(IMU_SIGNALS.map(sig))], '')]),
    section('sec.mind', 'Mind', [grp('g.belief', 'Belief', ofGroup(['Robot (belief)'])), grp('g.world', 'World model', ofGroup(['World model'])),
      grp('g.semantic', 'Semantic map', ofGroup(['Semantic map'])), ...ids(['plan.path', 'anomalies', 'events'])]),
  ].filter(Boolean);
  const others = S.filter((s) => !taken.has(s.id) && !s.parent);
  const other = section('sec.other', 'Other values', others.map(mk), others.length ? `${others.length}` : '');
  if (other) tree.push(other);
  const nodes = {}, parents = {}, order = [];
  const walk = (list, ps) => list.forEach((n) => {
    if (nodes[n.id]) return;
    nodes[n.id] = n; parents[n.id] = ps; order.push(n.id);
    if (n.kids) walk(n.kids, [...ps, n.id]);
  });
  walk(tree, []);
  // a group's streams (the Body's 3D model row is not a stream)
  const leaves = (id) => { const n = nodes[id], out = []; const w = (x) => (x.kids ? x.kids.forEach(w) : x.s && out.push(x.id)); if (n) w(n); return out; };
  return { tree, nodes, parents, order, leaves };
}

// a robot's description (RFC-0011), asked for only when the robots listing has it: a robot with none (the NXT) is no 404
const robotCache = {};
let robotList = null;
const robotNames = () => (robotList ||= fetch(`${API}robots`).then((r) => (r.ok ? r.json() : [])).then((ls) => new Set(ls.map((x) => x.name))).catch(() => new Set()));
const robotDesc = async (name) => ((await robotNames()).has(name)
  ? (robotCache[name] ||= fetch(`${API}robots/${encodeURIComponent(name)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null)) : null);

// options: `eye` turns on the eye, chase and watch views (RFC-0013) for an adapter that has the cameras; `watch` is the watch page (the run
// named by the path /watch/<robot>/<scene>/<run|latest>, the eye with the top view inset, the decisions beside it)
export function createShell(adapter, { title = 'miniview', eye = false, watch = false } = {}) {
  document.title = title;
  // ---- the model ---------------------------------------------------------------------------------
  const M = {
    index: null, sceneId: null, runId: null, scene: null, run: null, fr: null, pres: null, clr: null, bw: [],
    t: 0, i: 0, view: 'top', frame: 'world', on: {}, vv: {}, modes: {}, rel: { belief_truth: true, depth_pose: false },
    size: {}, sel: null, selNode: null, ov: { coords: !watch, gizmo: true, legend: true, hazards_top: watch }, open: {}, query: '', hideMissing: false,
    tab: watch ? 'decided' : 'moment', secOpen: {}, kinds: {}, rows: !watch, play: { on: false, speed: 1, loop: false }, loading: false, theme: 'dark', follow: true, sigs: false,
    angles: prefs().angles !== false, robot: null, watch, belief: beliefStored(), det: detStored(),
  };
  const knownViews = () => (eye ? [...VIEWS, ...EYE_VIEWS] : VIEWS);
  let T = { tree: [], nodes: {}, parents: {}, order: [], leaves: () => [] };
  const sceneCache = {};
  let busy = 0, laidOut = false;

  document.body.innerHTML = TEMPLATE;
  mountTopBar($('topbar'), { app: 'observatory', nav: [{ label: 'Scenes', href: '#scenes' }], themeControl: $('themeBtn') });
  const scenesLink = $('topbar').querySelector('[data-slot="nav"] a');
  scenesLink.id = 'scenes-link'; scenesLink.title = 'All scenes and runs';
  paintIcons();
  const stage = $('stage'), app = $('app');
  // the left panel's sections, the joint-angle switch and the columns' widths are the layout in use (layout.js); a layout loaded or reset re-reads the first two
  let lastOpen = {};                                    // the sections as the layout last said them: only a section the layout changes is touched
  const layoutApi = !watch ? mountLayout({ host: app, button: $('layBtn'), left: $('left'), split: $('split'), onApply: () => fromLayout() }) : null;
  const sigView = createSignalsView($('sigview'), { seek: (t) => setTime(t), limits: (name) => jointLimits(M.robot, name) });
  // Live and Replay as a named mode, and the jumps between marks (timemode.js); marks = the events a viewer has not hidden
  const TM = createTimeMode({ el: $('timemode'), jumps: $('jumps'), goLive: () => setFollow(true), marks: () => (M.run?.events || []).filter((e) => M.kinds[e.kind] !== false).map(({ t, kind }) => ({ t, kind })) });

  const stream = (id) => (M.run?.streams || []).find((s) => s.id === id);
  // the anomalies stream carries what the analysis found too (the replay's stage 4): while found pins are on the map it is not missing, whatever the run
  // recorded, so the outliner has its switch and the list says what the picture shows
  const foundPlaced = () => (M.run?.found || []).filter((a) => a.where?.belief || a.where?.truth).length;
  const foundAll = () => (M.run?.found || []).length;
  const isMissing = (s) => !!s?.missing && !(s.id === 'anomalies' && foundPlaced());
  const cfg = (id) => M.modes[id] || { mode: 'at', n: 2 };
  const nodeId = (id) => {
    if (T.nodes[id]) return id;
    const k = String(id).replace(/^group:/, '');
    return T.nodes[k] ? k : T.nodes[GROUP_IDS[k]] ? GROUP_IDS[k] : (T.order.find((x) => T.nodes[x].name === k) || null);
  };
  // the loaded tick at or before t (the nearest loaded one when t lies in a part that is not loaded yet)
  const tickAt = (t) => store.tickAt(t);
  const hasTicks = () => !!M.fr && M.fr.ranges.length > 0;
  // a robot's named values (ADR-0013): the run declares them; a run with them and no pose shows them as charts in the viewport
  const hasSignals = () => !!M.run?.signals?.length;
  const signalsOnly = () => !!M.runId && hasSignals() && !hasTicks();
  // a run with a pose and signals keeps its 3D views; the viewer can lay the Signals view over them (so a joint shows its limit bands there too)
  const signalsAlso = () => !!M.runId && hasSignals() && hasTicks();
  const signalsShown = () => signalsOnly() || (signalsAlso() && M.sigs);
  const sampleN = () => store.sig.t.length;
  const sampleIdx = (t) => sampleAt(store.sig.t, t);
  // the span of the run's ticks (from the data rows), whatever is loaded
  const tickSpan = () => { const sp = M.pres?.streams?.['belief.pose']?.spans; return sp?.length ? [sp[0][0], sp[sp.length - 1][1]] : [M.run.t0, M.run.t1]; };
  // the span the timeline marks as recorded: the ticks', else the samples' (a run with signals and no pose); null when there is nothing yet
  const dataSpan = () => (hasTicks() ? tickSpan() : hasSignals() && sampleN() ? [store.sig.t[0], store.sig.t[sampleN() - 1]] : null);

  // a stream shows when it is in the run and it, its parent and its groups are on, here and (given a view) in that view. The Belief switch hides the belief group
  // in the world frame (its pose, its track, the ghost, the line to the truth); in the map frame the belief is the robot itself, so the switch does not apply there.
  const beliefHidden = (id) => !M.belief && M.frame === 'world' && (id === 'g.belief' || (T.parents[id] || []).includes('g.belief'));
  function shown(id, view) {
    if (beliefHidden(id)) return false;
    if (id === 'rel.belief_truth') return M.rel.belief_truth && M.frame === 'world' && shown('belief.pose', view) && shown('truth.pose', view);
    // the scene's real hazards drawn over the robot's model, so what is there and not in the model reads (RFC-0013 mockup A)
    if (id === 'hazards.top') return M.ov.hazards_top && M.frame === 'world' && shown('scene.hazards', view);
    const s = stream(id);
    if (id === 'body.model') { if (!M.robot || !hasTicks()) return false; }      // the Robot layer: not a stream, the robot's description
    else if (!s || isMissing(s)) return false;
    return [id, ...(T.parents[id] || [])].every((k) => M.on[k] !== false && !(view && M.vv[view]?.[k] === false));
  }
  const size = (id) => M.size[id] ?? SIZE_DEFAULT[id] ?? (SIZE_KIND[id] === 'line' ? 2 : 4);
  const frameName = () => (M.frame === 'map' ? 'Map' : 'World');
  const palette = () => {
    const cs = getComputedStyle(document.documentElement), v = (n) => cs.getPropertyValue('--' + n).trim();
    return Object.fromEntries(['surface-1', 'data-belief', 'data-truth', 'data-plan', 'data-obstacle', 'data-drop', 'data-hazard', 'data-depth-below', 'data-floor', 'data-depth-obstacle', 'data-depth-overhead', 'data-box', 'data-occupied', 'data-free',
      'axis-x', 'axis-y', 'axis-z', 'scene-grid', 'scene-label', 'scene-rel', 'scene-select', 'scene-box-fill', 'text-1', 'status-error', 'status-warn', 'text-2'].map((n) => [n, v(n)]).concat([['dark', M.theme === 'dark']]));
  };

  // ---- epochs, belief in the world, the moment ---------------------------------------------------------
  const epochAt = (t) => { const eps = (store.run || M.run).epochs; let e = eps[0]; for (const x of eps) if (x.from_t <= t) e = x; return e; };
  const toWorld = ([tx, ty, h], [x, y, yaw]) => { const c = Math.cos(h), s = Math.sin(h); return [tx + c * x - s * y, ty + s * x + c * y, yaw + h]; };
  const lastEvent = () => {
    if (!M.run) return null;
    const lim = Math.max(M.t, hasTicks() ? M.fr.t[M.i] : M.t);
    return [...M.run.events].reverse().find((e) => e.kind !== 'room' && e.t <= lim + 1e-9) || null;      // the room has its own line in the Eye (semanticAt), it is not what the robot is doing
  };
  // The semantic map at the playhead (RFC-0016): the current sighting and what it saw, the room the robot believes it is in with its
  // votes, and the objects it knows (the snapshot in force). `sighting` is null when the last sighting is older than SIGHTING_FRESH_S.
  function semanticAt() {
    const fr = M.fr, t = M.t, evs = M.run?.events || [];
    const snap = fr?.objectsAt(t) ?? null, objects = snap?.objects ?? [];
    const room = [...evs].reverse().find((e) => e.kind === 'room' && e.t <= t + 1e-9) || null;
    const area = [...evs].reverse().find((e) => e.kind === 'area' && e.t <= t + 1e-9) || null;
    const has = !!(fr?.objects.length || fr?.sightings.length || evs.some((e) => e.kind === 'room' || e.kind === 'area'));
    return { has, objectsT: snap?.t ?? null, sighting: fr?.sightingAt(t) ?? null, anySighting: !!(fr?.sightings.length && fr.sightings[0].t <= t + 1e-9), objects, confirmed: objects.filter((o) => o.confirmed).length,
      room: room ? { name: room.room ?? null, votes: room.votes ?? {}, t: room.t } : null,
      area: area ? { t: area.t, ...(area.area || {}) } : null };
  }
  // the semantic map at the playhead as state() and GET .../state?t= give it (ADR-0019); null for a run with none
  function semanticOut() {
    const s = semanticAt();
    if (!s.has) return null;
    const lk = s.sighting, r3 = (n) => (n == null ? null : +n.toFixed(3));      // 3 decimals, as the API rounds
    return { objects_t: s.objectsT, objects: s.objects.map((o) => ({ kind: o.kind, id: o.id, x: r3(o.x), y: r3(o.y), confirmed: !!o.confirmed, landmark: o.landmark ?? null, confidence: o.confidence ?? null })),
      sighting: lk && { t: lk.t, pose: lk.pose.map(r3), hfov_deg: lk.hfov_deg, range_m: lk.range_m, seen: lk.seen.map((d) => ({ kind: d.kind, range_m: d.range_m ?? null, confidence: d.confidence ?? null })) },
      room: s.room, area: s.area };
  }

  function moment() {
    const { fr, run } = M, i = M.i, bm = fr.belief[i], bw = M.bw[i], tr = fr.truth[i];
    const dist = tr ? Math.hypot(bw[0] - tr[0], bw[1] - tr[1]) : null;
    let di = -1; for (let k = i; k >= 0; k--) if (fr.depth[k]) { di = k; break; }
    const cnt = { f: 0, o: 0, v: 0, b: 0 };
    for (const p of fr.depth[di] || []) if (p[3] in cnt) cnt[p[3]]++;
    const pi = fr.plan_at[i], wi = fr.world_at[i];
    return {
      t: fr.t[i], tick: i, n: run.ticks, epoch: epochAt(fr.t[i]).from_t, bm, bw, tr, dist,
      herr: tr ? deg(wrap(bw[2] - tr[2])) : null, cmd: fr.cmd[i], depthTick: di, cnt,
      plan: pi >= 0 ? { k: pi + 1, n: store.planCount, t: fr.plans[pi].t } : null, world: wi >= 0 ? { k: wi + 1, n: store.worldCount, t: fr.worlds[wi].t } : null,
      ev: lastEvent(), run,
    };
  }
  // the nearest obstacle at the playhead: the clearance route's sample of the tick the playhead is on (clearance.js), in the world frame whatever the view's; the route's own
  // reason when it has none for the run, and what is missing when it has none for this tick
  // the route's reason as the page says it: a scene file is named by its scene, not by where the data folder keeps it
  const plainWhy = (why) => String(why).replace(/\S*\/scenes\/([^/\s]+)\/scene\.json/g, '"$1"');
  // the alert or touch in force at the playhead (problems.js's spans, as the map's ring and the problems lane), said in the Moment section
  function problemsNow() {
    if (!M.run) return '';
    const end = M.run.t1, on = problemSpans(M.run.events || []).filter((q) => q.from <= M.t && M.t <= (q.to ?? end));
    return on.map((q) => kv(q.kind === 'alert' ? 'Alert' : 'Touch', esc(q.kind === 'alert' ? `inside ${fx(q.r)} m${q.obstacle ? `, ${q.obstacle}` : ''}`
      : `${q.part ?? 'a part'} into ${q.obstacle ?? 'an obstacle'}`) + ` <span class="pn-span">${q.from.toFixed(2)} to ${q.to == null ? 'the end' : `${q.to.toFixed(2)} s`}</span>`,
      '', 'wrap problem')).join('');
  }
  function nearestObstacle(m) {
    const c = M.clr;
    if (!c) return kv('Nearest obstacle', M.run?.ticks ? 'not loaded yet' : 'the run has no ticks', '', 'na');
    if (!c.available) return kv('Nearest obstacle', `<span title="${esc(plainWhy(c.why))}">not available</span>`, '', 'na');
    const i = clearanceAt(c, m.t, m.t);
    return i < 0 ? kv('Nearest obstacle', 'no truth at this tick', '', 'na') : kv('Nearest obstacle', esc(c.obstacles[c.obstacle[i]]), '', 'wrap') + kv('Clearance', fx(c.clearance_m[i]), 'm', 'derived');
  }
  // the run's tightest point (the replay's stage 5, `observatory clearance`): where the truth came nearest an obstacle, a button to go there, and
  // what put it there. The room is split as the analysis splits it, so the lines add up: the plan's clearance, less what the following lost (the plan
  // less the belief), less what the localization lost (the belief's room less the truth's) is the truth's clearance.
  function tightestSection() {
    const x = M.tight, sec = (body) => isec('x', 'Tightest point', '', body);
    if (!x) return sec(kv('Tightest point', M.run?.ticks ? 'not loaded yet' : 'the run has no ticks', '', 'na'));
    if (!x.available) return sec(kv('Tightest point', `<span title="${esc(plainWhy(x.why))}">not available</span>`, '', 'na'));
    const p = x.tightest, s = p.split, n = x.near;
    const room = s.plan_m == null ? kv("Plan's clearance", 'no plan in force there', '', 'na')
      : kv("Plan's clearance", fx(s.plan_m), 'm', 'derived') + kv('Lost to following', fx(s.following_m), 'm', 'derived');
    return sec(kv('At', `<button class="tp-go" data-seek="${p.t}" title="Go to the tightest point">${fx(p.t, 2)} s</button>`, '')
      + kv('Obstacle', esc(p.obstacle), '', 'wrap') + room + kv('Lost to localization', fx(s.localization_m), 'm', 'derived')
      + kv('Truth\'s clearance', fx(s.truth_m), 'm', 'derived')
      + kv('Longitudinal error', fx(p.longitudinal_m), 'm', 'derived') + kv('Lateral error', fx(p.lateral_m), 'm', 'derived')
      + (p.cross_track_m == null ? kv('Cross-track error', 'no plan in force there', '', 'na') : kv('Cross-track error', fx(p.cross_track_m), 'm', 'derived'))
      + kv('Near ticks', `${n.n} within ${fx(n.within_m, 2)}`, 'm')
      + kv('Localization, p95', fx(n.distance_p95_m), 'm', 'derived') + kv('Cross-track, p95', fx(n.cross_track_p95_m), 'm', 'derived')
      + kv('Room lost, p95', fx(n.plan_loss_p95_m), 'm', 'derived'));
  }
  // the signals' values at the playhead: the sample at or before it (ADR-0013); null when there is no sample yet
  function sigMoment() {
    const n = sampleN(), i = sampleIdx(M.t);
    if (!n || i < 0) return null;
    const { t, v } = store.sig;
    return { i, n, t: t[i], values: Object.fromEntries((M.run.signals || []).map((d) => [d.name, v[d.name]?.[i] ?? null])) };
  }

  // The raw depth frame at the playhead (ADR-0014), for the inspector: asked of /sensor, and kept while the playhead stays between that
  // frame and the next (`next_t`); the last frame stays current until the stream's count (it arrives by record) says a newer one exists.
  // One request at a time.
  const RAW_VALID = [5, 9];          // the sensor's "range valid" statuses
  // `failed` starts at -Infinity: performance.now() counts from the page's start, so 0 read as "failed just now" for the first 500 ms
  // and a page that drew its inspector that early never asked for a frame (CI 2026-11-16)
  const raw = { key: null, fr: null, busy: false, failed: -Infinity };
  function rawFrame(strict = false) {
    const s = stream('sensors.raw');
    if (!M.runId || !M.run || s?.missing) return null;
    const r = raw, f = r.fr, now = performance.now();
    const fresh = f && r.key === M.runId && (f.index === 0 || M.t >= f.t) && (f.next_t != null ? M.t < f.next_t : f.index >= (s?.count ?? f.n) - 1);
    if (!fresh && !r.busy && now - r.failed > 500) {
      r.busy = true;
      const key = M.runId;
      // a failed request (or one unanswered for 5 s) is asked again once the pause is over: nothing else may redraw the inspector before then
      json(`${API}runs/${key}/sensor?t=${M.t}`, { signal: AbortSignal.timeout(5000) }).then((a) => { r.fr = a; r.key = key; },
        () => { r.fr = null; r.failed = performance.now(); setTimeout(() => M.runId === key && scheduleInsp(), 550); })
        .finally(() => { r.busy = false; if (M.runId === key) { scheduleInsp(); redrawEye(); } });
    }
    return f && r.key === M.runId && (fresh || !strict) ? f : null;
  }
  // for scripts: the frame at the playhead, or null while it is still being asked for (the inspector keeps showing the last one meanwhile)
  const rawSummary = () => { const f = rawFrame(true); return f ? { i: f.index, n: f.n, t: f.t, frame_t_ns: f.frame_t_ns, state_t_ns: f.state_t_ns ?? null, pair_dt_ms: f.pair_dt_ms ?? null } : null; };
  // the 8 x 8 distances as an image, coloured by distance (near warm, far cool) with the mm in each zone; a zone whose status is not valid is hatched and says its status
  const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const rawInk = () => ({ on: cssVar('--text-on-solid'), off: cssVar('--surface-section'), hatch: cssVar('--line-strong'), note: cssVar('--status-warn-on'), edge: cssVar('--line') });
  function paintRaw(cv, f) {
    const cell = cv.width / f.cols, g = cv.getContext('2d'), ink = rawInk(), heat = seqScale();
    g.font = `${Math.round(cell * 0.3)}px ui-monospace, monospace`; g.textAlign = 'center'; g.textBaseline = 'middle';
    for (let r = 0; r < f.rows; r++) for (let c = 0; c < f.cols; c++) {
      const k = r * f.cols + c, x = c * cell, y = r * cell, d = f.distance_mm[k], ok = RAW_VALID.includes(f.status[k]);
      if (ok) { const fill = heat(1 - Math.min(Math.max(d, 0) / 4000, 1)); g.fillStyle = fill; g.fillRect(x, y, cell, cell); g.fillStyle = inkOn(fill); g.fillText(String(d), x + cell / 2, y + cell / 2); }
      else {
        g.fillStyle = ink.off; g.fillRect(x, y, cell, cell);
        g.strokeStyle = ink.hatch; g.lineWidth = 1; g.beginPath();
        for (let o = -cell; o < cell; o += 6) { g.moveTo(x + Math.max(o, 0), y + Math.max(-o, 0)); g.lineTo(x + Math.min(o + cell, cell), y + Math.min(cell - o, cell)); }
        g.stroke(); g.fillStyle = ink.note; g.fillText('s' + f.status[k], x + cell / 2, y + cell / 2);
      }
      g.strokeStyle = ink.edge; g.strokeRect(x + 0.5, y + 0.5, cell - 1, cell - 1);
    }
  }
  function rawSection() {
    if (!M.runId || stream('sensors.raw')?.missing !== false) return kv('Raw frame', 'not in this run', '', 'na');
    const f = rawFrame();
    if (!f) return kv('Raw frame', 'loading', '', 'na');
    const ok = f.status.map((s, k) => (RAW_VALID.includes(s) ? f.distance_mm[k] : null)).filter((d) => d != null);
    const dt = f.pair_dt_ms;
    return `<canvas class="rawcv" id="rawcv" width="240" height="240" data-i="${f.index}" data-t="${f.t}" data-valid="${ok.length}" data-rows="${f.rows}" data-cols="${f.cols}" title="The sensor's ${f.rows} x ${f.cols} zones, row 0 at the top, mm; hatched = status not valid"></canvas>`
      + kv('Raw frame', `${f.index + 1} of ${f.n}`) + kv('Recorded at', fx(f.t, 3), 's')
      + kv('Valid zones', `${ok.length} of ${f.rows * f.cols}`) + kv('Nearest valid', ok.length ? String(Math.min(...ok)) : 'none', ok.length ? 'mm' : '', ok.length ? '' : 'na')
      + (dt != null ? kv('State minus frame', (dt > 0 ? '+' : '') + fx(dt, 1), 'ms') : kv('Paired state', f.state_t_ns != null ? 'no time to pair by' : 'none', '', 'na'));
  }

  // ---- the robot's eye (RFC-0013): where the depth sensor was at the playhead, and the HUD over what it saw ------------------
  const eyeOn = () => eye && (M.view === 'eye' || M.view === 'watch');
  const redrawEye = () => { if (M.run && hasTicks() && eye && (eyeOn() || M.view === 'chase')) adapter.draw(); };
  // The sensor's pose in the world frame at the playhead: from the depth frame's recorded state and pose when it carries them
  // (`source: 'recorded'`), else estimated from the trunk's pose at the tick and a nominal mount (`'estimated'`). {pending: true}
  // while the frame is being asked for: the camera stays where it was rather than jump to an estimate.
  function eyePose() {
    if (!M.run || !hasTicks()) return null;
    const rs = stream('sensors.raw');
    let f = null;
    if (rs && !rs.missing) {
      f = rawFrame(true);
      if (!f && performance.now() - raw.failed > 600) return { pending: true };
    }
    if (f?.state?.tof && f.pose) return { ...sensorFromFrame(f, epochAt(f.t).map_to_world), source: 'recorded', t: f.t };
    const i = M.i, t3 = M.fr.truth_3d?.[i], tr = M.fr.truth?.[i];
    let pos, quat;
    if (tr && t3) { pos = [tr[0], tr[1], t3.z]; quat = t3.quat; }
    else { const b = M.bw[i]; pos = [b[0], b[1], M.robot?.stand_z ?? 0.12]; quat = trunkQuat(b[2], M.fr.tilt?.[i]); }
    return { ...sensorFromTrunk(pos, quat), source: 'estimated', t: M.fr.t[i] };
  }
  const sgn = (v, d = 2) => (v < 0 ? '−' : '+') + Math.abs(v).toFixed(d);
  // a decision's value as words: a dict of numbers as its pairs by size, the most first (the votes), any other dict in its order, a list as its items, a number as fx gives it
  const valPlain = (v) => (v == null ? 'none' : typeof v === 'number' ? fx(v, Number.isInteger(v) ? 0 : 3) : Array.isArray(v) ? v.map(valPlain).join(', ')
    : typeof v === 'object' ? Object.entries(v).sort((a, b) => (typeof a[1] === 'number' && typeof b[1] === 'number' ? b[1] - a[1] : 0)).map(([k, x]) => `${k} ${valPlain(x)}`).join(' · ') : String(v));
  const valText = (v) => (typeof v === 'number' ? valPlain(v) : esc(valPlain(v)));
  // the HUD shows only recorded values or values computed from them: the tick's command, the newest event and the numbers its
  // decision compared, this frame's returns by kind, the raw distances
  // the alert: what the robot did that RFC-0012 would call attention, from the recorded event and its decision's values
  function alertOut() {
    return (M.run ? attentionAt(M.run.events, M.t) : []).slice(-2).map(({ ev, phase }) => {
      const d = ev.decision, v = d?.values || {};
      const head = phase === 'looking' ? 'LOOKING' : phase === 'looked' ? 'LOOKED' : 'STOPPED';
      const body = ev.kind === 'glance'
        ? `bearing <b>${sgn(v.bearing_deg ?? 0, 0)}°</b> · ${fx(v.distance_m, 2)} m ahead${phase === 'looking' ? '' : ` · saw <b>${esc(String(v.status))}</b>${v.edge_m == null ? '' : ` · edge <b>${fx(v.edge_m, 3)} m</b>`}`}`
        : `drop <b>${fx(v.drop_m, 3)} m</b> ahead, stops at ${fx(v.stop_m, 2)} m · ${valText(v.streak)} frames in a row`;
      return { kind: ev.kind, phase, t: ev.t, rule: d?.rule ?? ev.kind, html: `<b class="ah">${head}</b> ${phase === 'looking' ? 'with the head' : esc(d?.reason || ev.kind)}<br>${body}` };
    });
  }
  // what the camera sees now, the room and the objects confirmed (RFC-0016); nothing for a run with no semantic map
  function semanticHud() {
    const s = semanticAt();
    if (!s.has) return '';
    const sees = s.sighting ? (s.sighting.seen.length ? s.sighting.seen.map((d) => `<b>${esc(d.kind)}</b> ${fx(d.range_m ?? Math.hypot(d.x, d.y), 1)} m ${d.confidence == null ? '' : Math.round(100 * d.confidence) + '%'}`.trim()).join(' · ') : 'nothing in view')
      : s.anySighting ? 'nothing in view' : 'no sighting yet';
    const votes = Object.entries(s.room?.votes || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${esc(k)} ${fx(v, 2)}`).join(' · ');
    const room = s.room ? `<b>${esc(s.room.name ?? 'unnamed')}</b>${votes ? ` (${votes})` : ''}` : 'not told yet';
    const total = s.objects.length;
    const area = s.area && `<b>${esc(s.area.name ?? 'no area')}</b>${s.area.agrees === false ? ` · the objects look ${esc(s.area.guess ?? '?')}` : ''}`;
    return `<div class="sem-sees"><span class="hk">SEES</span>${sees}</div>`
      + (area ? `<div class="sem-area"><span class="hk">AREA</span>${area}</div>` : '')
      + `<div class="sem-room"><span class="hk">ROOM</span>${room}</div>`
      + `<div class="sem-objects"><span class="hk">OBJECTS</span><b>${s.confirmed}</b> confirmed · ${total - s.confirmed} not yet</div>`;
  }
  function paintHud() {
    const on = eyeOn() && !!M.run && hasTicks();
    $('eyehud').hidden = $('eyecone').hidden = !on;
    app.classList.toggle('eyeview', on);
    if (!on) return;
    const m = moment(), ev = m.ev, d = ev?.decision, live = M.run.status === 'live', al = alertOut();
    const view = adapter.eyeView?.();
    if (view) { const side = (view.h * Math.tan((FOV_DEG * Math.PI) / 360)) / Math.tan((view.fov * Math.PI) / 360); Object.assign($('eyecone').firstChild.style, { width: side + 'px', height: side + 'px' }); }
    const ep = adapter.eye?.();
    $('hudtxt').innerHTML = `<h4>${esc((M.run.robot?.name || 'robot').toUpperCase())} · EYE</h4>`
      + al.map((a) => `<div class="alert ${a.kind}">${a.html}</div>`).join('')
      + `<div>${esc(M.sceneId)} · t <b>${m.t.toFixed(1)} s</b> · ${live ? (M.follow ? 'LIVE' : 'live') : 'REPLAY'}</div>`
      + `<div><span class="hk">PACE</span><b>${fx(m.cmd?.[0], 2)} m/s</b> · turn <b>${m.cmd ? sgn(m.cmd[1]) : '—'} rad/s</b></div>`
      + `<div><span class="hk">DOING</span>${ev ? `<b>${esc(d?.rule || ev.kind)}</b> · ${esc(d?.reason || (ev.text.startsWith(ev.kind) ? ev.text.slice(ev.kind.length) : ev.text).trim())} · ${Math.max(0, M.t - ev.t).toFixed(1)} s ago` : 'nothing decided yet'}</div>`
      + (d ? `<div><span class="hk">NUMBERS</span><span class="hv">${Object.entries(d.values).map(([k, v]) => `${esc(k)} <b>${valText(v)}</b>`).join(' · ')}</span></div>` : '')
      + semanticHud()
      + `<div><span class="hk">FRAME</span>${m.depthTick < 0 ? 'no depth yet' : `floor <b>${m.cnt.f}</b> · obstacle <b>${m.cnt.o}</b> · overhead <b>${m.cnt.v}</b> · below <b>${m.cnt.b}</b>`}</div>`
      + `<div class="src"><span class="hk">SENSOR</span>${ep ? (ep.source === 'recorded' ? 'pose recorded with the frame' : 'pose estimated: this run records no frame state') : '—'}</div>`;
    const cv = $('hudcv'), f = rawFrame(false);
    if (f && cv.dataset.i !== String(f.index)) {
      cv.dataset.i = String(f.index);
      cv.width = f.cols; cv.height = f.rows;
      const g = cv.getContext('2d'), off = rawInk().off, heat = seqScale();
      for (let k = 0; k < f.distance_mm.length; k++) {
        const ok = RAW_VALID.includes(f.status[k]);
        g.fillStyle = ok ? heat(1 - Math.min(Math.max(f.distance_mm[k], 0) / 4000, 1)) : off;
        g.fillRect(k % f.cols, (k / f.cols) | 0, 1, 1);
      }
    }
  }

  // ---- what it decided (RFC-0013 2.3): the run's events with the rule and reason behind them, the one at the playhead marked ----
  const decidedList = () => (M.run?.events || []).filter((e) => M.kinds[e.kind] !== false);
  const isEvaluator = (e) => e.kind === 'invariant' || e.kind === 'evaluated';
  // the evaluator's verdict (the runner's `evaluated` event; a run recorded before its fields has only its text): PASS, FAIL or NO VERDICT, each failed rule
  const evaluatedWord = (j) => (j.no_verdict ? ['NO VERDICT', 'warn'] : j.pass ? ['PASS', 'ok'] : ['FAIL', 'error']);
  function evaluatedRow(e) {
    const j = e.evaluated || {};
    if (!('pass' in j)) return null;
    const [word, st] = evaluatedWord(j);
    // a run with no verdict can still carry the rules it broke (a touch, a timeout): listed, under their own heading, not as a FAIL
    const fails = j.failed?.length && j.pass !== true ? `${j.no_verdict ? '<div class="dsub">its failed rules (no verdict, so not a FAIL):</div>' : ''}<ul class="dfail">${j.failed.map((f) => `<li>${esc(f)}</li>`).join('')}</ul>` : '';
    return `<div class="dec evaluator evaluated" data-t="${e.t}" role="button" tabindex="0" title="Go to ${e.t.toFixed(2)} s"><span class="dt">${e.t.toFixed(1)}</span><div>`
      + `<div class="dr">evaluator's verdict</div><div class="dw">${badge('evaluated', word, st)}${j.no_verdict ? ` ${esc(j.no_verdict)}` : ''}</div>${fails}</div></div>`;
  }
  // what the evaluator read beside its verdict: the contacts it was evaluated by (each seeks to its time) and the truth it had (the run's evaluator_truth)
  function evaluatedMore(e) {
    const j = e?.evaluated || {}, jt = M.run.evaluator_truth, parts = [];
    if (j.contacts_checked === true) {
      const cs = j.contacts || [], more = j.contacts_omitted ? `, ${j.contacts_omitted} more not listed` : '';
      parts.push(`<div class="dsub">Contacts, by ${esc(j.contacts_by)}: ${cs.length ? `${cs.length} listed${more}` : 'none'}</div>`);
      if (cs.length) {
        parts.push('<table class="dcontacts"><thead><tr><th>t</th><th>part</th><th>obstacle</th><th>depth</th></tr></thead><tbody>'
          + cs.map((c) => {
            const t = Number.isFinite(c.t) ? c.t : null;        // null while no tick was paired; a non-finite number is written as a string ("nan")
            return `<tr class="dc${c.deepest ? ' deepest' : ''}"${t == null ? '' : ` data-ct="${t}" role="button" tabindex="0" title="Go to ${t.toFixed(2)} s"`}>`
              + `<td>${t == null ? '—' : t.toFixed(2)}</td><td>${esc(c.part)}</td><td>${esc(c.obstacle)}</td>`
              + `<td>${Number.isFinite(c.depth_m) ? `${(c.depth_m * 1000).toFixed(1)} mm` : '—'}${c.deepest ? ' <span class="dk">deepest</span>' : ''}</td></tr>`;
          }).join('')
          + '</tbody></table>');
      }
    } else if (j.contacts_checked === false) {
      parts.push(`<div class="dsub">Contacts not checked${j.contacts_by ? ` (${esc(j.contacts_by)})` : ''}: ${esc(j.contacts_why || 'no reason recorded')}</div>`);
    }
    // what the evaluator measured beside its rules (ADR-0033): the lowest trunk and the drop margin, each going to the moment it was set
    for (const [key, name] of [['lowest_trunk', 'Lowest trunk'], ['min_drop', 'Drop margin']]) {
      const q = j[key];
      if (q && Number.isFinite(q.m)) parts.push(`<div class="dsub dmeas"${Number.isFinite(q.t) ? ` data-ct="${q.t}" role="button" tabindex="0" title="Go to ${q.t.toFixed(2)} s"` : ''}>`
        + `${name}: ${fx(q.m)} m${Number.isFinite(q.t) ? ` at ${q.t.toFixed(2)} s` : ''}</div>`);
    }
    const tc = M.run.truth_copy;
    if (tc && Number.isFinite(tc.ticks)) parts.push(`<div class="dsub">Truth copy: ${tc.unpaired ?? 0} of ${tc.ticks} ticks without a truth sample`
      + `${Number.isFinite(tc.max_gap_ms) ? `, largest gap ${Math.round(tc.max_gap_ms)} ms${Number.isFinite(tc.max_gap_t) ? ` at ${tc.max_gap_t.toFixed(2)} s` : ''}` : ''}</div>`);
    if (jt) {
      parts.push(`<div class="dsub">${jt.available ? 'Evaluated with the simulator\'s truth' : `No truth: ${esc(jt.reason || 'no reason recorded')}`}</div>`);
      if (jt.unenforced?.length) parts.push(`<div class="dsub">Asked for, not enforced: ${jt.unenforced.map(esc).join(', ')}</div>`);
    }
    return parts.length ? `<div class="devaluator">${parts.join('')}</div>` : '';
  }
  function decidedHtml() {
    const evs = decidedList();
    const evaluated = evs.find((e) => e.kind === 'evaluated' && e.evaluated && 'pass' in e.evaluated);
    // the evaluator's event, with its fields or (a run recorded before them) its text only, heads the tab with the navigator's verdict
    const verdictEv = evaluated || evs.findLast((e) => e.kind === 'evaluated');
    const rowOf = (e) => {
      const d = e.decision, why = d?.reason ?? e.invariant?.why ?? (e.text.startsWith(e.kind) ? e.text.slice(e.kind.length) : e.text).trim();
      return `<div class="dec ${isEvaluator(e) ? 'evaluator' : isStop(e.kind) ? 'hot' : ''}" data-t="${e.t}" role="button" tabindex="0" title="Go to ${e.t.toFixed(2)} s">`
        + `<span class="dt">${e.t.toFixed(1)}</span><div><div class="dr">${esc(d?.rule ?? e.kind)}</div>${why ? `<div class="dw">${esc(why)}</div>` : ''}`
        + (d ? `<div class="dv">${Object.entries(d.values).map(([k, v]) => `<span class="dvp"><span class="dvk">${esc(k)}</span> ${valText(v)}</span>`).join('')}</div>` : '')
        + (e.invariant?.rule ? `<div class="dv">rule ${esc(e.invariant.rule)}</div>` : '') + '</div></div>';
    };
    const rows = evs.filter((e) => e !== verdictEv).map(rowOf).join('') || '<div class="dnone">Nothing decided yet.</div>';      // a run with no events still has its verdict and the evaluator's truth
    // the navigator's own word for how it ended, in that word's tone (ended is neutral, not an error)
    const r = M.run, end = r.status !== 'live' && r.verdict ? `<div class="dec verdict" data-t="${r.t1}" role="button" tabindex="0"><span class="dt">${r.t1.toFixed(1)}</span><div><div class="dr">${evaluated ? "navigator's verdict" : 'verdict'}</div><div class="dw">${badge('verdict', endWord(r), statusOf('verdict', r.verdict), endWord(r) === r.verdict ? '' : `the navigator's word: ${r.verdict}`)}</div></div></div>` : '';
    const truth = !evs.some((e) => e.kind === 'evaluated') && r.evaluator_truth ? evaluatedMore(null) : '';
    const verdicts = (verdictEv ? (evaluatedRow(verdictEv) || rowOf(verdictEv)) + evaluatedMore(verdictEv) : '') + end + truth;
    return `<div class="decided">${verdicts ? `<div class="dh">Verdict</div><div class="dverdicts">${verdicts}</div>` : ''}<div class="dh">What it decided</div><div class="dlist">${rows}</div></div>`;
  }
  // the row of the last event at or before the playhead is marked (and kept in view on the watch page)
  function paintDecidedNow() {
    if (M.tab !== 'decided' || !M.run) return;
    const rows = [...document.querySelectorAll('#inspBody .dlist .dec')];       // the decisions in time order; the verdicts above them are not the moment's
    let now = null;
    for (const r of rows) if (+r.dataset.t <= M.t + 1e-9) now = r;
    rows.forEach((r) => r.classList.toggle('now', r === now));
    if (now && M.watch) {                              // the list's own scroll only: scrollIntoView would also scroll a phone's page down to the row
      const box = now.closest('.decided'), b = box.getBoundingClientRect(), n = now.getBoundingClientRect();
      if (n.top < b.top) box.scrollTop -= b.top - n.top; else if (n.bottom > b.bottom) box.scrollTop += n.bottom - b.bottom;
    }
  }
  // the links between the explorer and the watch page, at this moment
  function paintLinks() {
    if (!M.runId) return;
    const t = M.t.toFixed(2);
    $('watchLink').hidden = !eye || M.watch;
    $('exploreLink').hidden = !M.watch;
    $('watchLink').href = `/watch/${M.runId}#${new URLSearchParams({ t })}`;
    $('exploreLink').href = `/web/three/#${new URLSearchParams({ scene: M.sceneId, run: M.runId, view: M.view === 'watch' ? 'eye' : M.view, frame: 'world', t })}`;
  }

  // ---- loading (ADR-0011): the run store loads by window, then by record; the renderers take appends ----------
  const store = new RunStore({
    json,
    onAppend: (range) => {
      for (let k = range.i0; k < range.i1; k++) M.bw[k] = toWorld(epochAt(store.fr.t[k]).map_to_world, store.fr.belief[k]);
      if (built) adapter.append(range);
      grew();
    },
    onRecord: (kind, d) => {
      if (kind === 'epoch' && built && hasTicks() && d.t <= store.lastT) {        // an epoch behind drawn ticks: what depends on it is drawn again
        M.bw = store.fr.belief.map((p, k) => toWorld(epochAt(store.fr.t[k]).map_to_world, p));
        adapter.setRun(M.run, M.fr);
      }
      if (kind === 'event' && !(d.kind in M.kinds)) M.kinds[d.kind] = d.kind !== 'leg';
      if (kind === 'event' && (d.kind === 'anomaly' || d.kind === 'contact' || d.kind === 'evaluated') && built && hasTicks()) adapter.setEvents();      // the pins and crosses are built from the run's events: only they are drawn again
      grew();
    },
    onStatus: () => { renderChrome(); grew(); },
    onReload: () => { const sc = M.sceneId, r = M.runId; if (r) openRun(sc, r).catch((e) => console.warn(e)); },
  });
  let built = false;                           // the adapter has the run: from now on it is told what was appended
  const ensureIndex = async (fresh) => { if (!M.index || fresh) M.index = await json(API + 'scenes'); return M.index; };
  const runsOf = (sc) => sc.runs;
  // a run of a scene by key, or by name when only one run has it
  function findRun(sc, id) {
    const exact = sc.runs.find((r) => r.key === id);
    if (exact) return exact;
    const named = sc.runs.filter((r) => r.id === id);
    if (named.length > 1) throw new Error(`${named.length} runs are called ${id} in scene ${sc.id}: ${named.map((r) => r.key).join(', ')}`);
    return named[0] || null;
  }

  function layout() { laidOut = hasTicks(); if (laidOut) adapter.setLayout(M.view, M.frame); }

  async function openRun(sceneId, runId) {
    M.loading = true;
    try {
      await ensureIndex(true);
      if (sceneId === undefined && runId === undefined) { M.loading = false; return scenesPage(); }
      const sc = sceneId === undefined ? (M.index.scenes.find((s) => s.id === M.sceneId) || M.index.scenes[0]) : M.index.scenes.find((s) => s.id === sceneId);
      if (!sc) throw new Error(`unknown scene ${sceneId}`);
      const r0 = runId === undefined ? sc.runs[0] : findRun(sc, runId);
      if (!r0) throw new Error(runId === undefined ? `scene ${sc.id} has no runs` : `unknown run ${runId} in scene ${sc.id}`);
      // the index says which scenes have no layout (their runs are listed, nothing of the scene is drawn): no request for one
      const scene = sceneCache[sc.id] ||= withCorners(sc.kind === 'no layout' ? noScene(sc.id) : await json(`${API}scenes/${sc.id}`).catch((e) => { if (/ 404$/.test(String(e))) return noScene(sc.id); throw e; }));
      built = false;
      const first = await store.open(r0.key, M.follow && r0.status === 'live' ? 'end' : 'start');
      if (!first) return null;                                           // another load took over
      const { run, pres } = first;
      if (scene.kind === 'no layout') for (const s of run.streams || []) if (s.id.startsWith('scene.')) Object.assign(s, { count: 0, missing: true, why: 'no scene' });
      if (M.sceneId !== sc.id || M.scene !== scene) { M.scene = scene; adapter.setScene(scene); }
      M.sceneId = sc.id; M.runId = r0.key;
      M.on = {}; M.vv = {}; M.size = {}; M.sel = null; M.kinds = {}; M.sigs = false;
      M.robot = run.robot?.name ? await robotDesc(run.robot.name) : null;
      T = buildTree(run, M.robot);
      const live0 = (id) => T.nodes[id]?.leaf && T.nodes[id].s && !T.nodes[id].s.missing;
      M.selNode = live0('belief.pose') || !run.signals?.length ? (T.nodes['belief.pose'] ? 'belief.pose' : T.order[0] || null) : T.order.find((id) => id.startsWith('signals.') && live0(id)) || 'sec.other';
      // sections closed until the viewer opens them (remembered); the groups inside open
      const open = prefs().open || {};
      lastOpen = Object.fromEntries(T.order.filter((id) => T.nodes[id].section).map((id) => [id, !!open[id]]));
      M.open =Object.fromEntries(T.order.filter((id) => T.nodes[id].kids).map((id) => [id, T.nodes[id].section ? !!open[id] : true]));
      for (const p of T.parents[M.selNode] || []) M.open[p] = true;                // the selected stream is in view
      M.modes = Object.fromEntries((run.streams || []).map((s) => [s.id, { mode: s.default_mode || 'at', n: 2 }]));
      M.run = run; M.fr = store.fr; M.pres = pres; M.clr = null; clrAsked = -1; M.found = null; fdAsked = null; M.tight = null;
      if (hasSignals() && !hasTicks()) M.hideMissing = true;                   // what the run has is the signals: the streams it lacks are a click away ("Show them")
      M.bw = M.fr.belief.map((p, k) => toWorld(epochAt(M.fr.t[k]).map_to_world, p));
      for (const e of run.events) if (!(e.kind in M.kinds)) M.kinds[e.kind] = e.kind !== 'leg';
      if (hasTicks()) { adapter.setRun(run, M.fr); built = true; }
      const live = run.status === 'live';
      M.t = M.follow && live ? run.t1 : run.t0;
      M.i = hasTicks() ? tickAt(M.t) : 0;
      TM.open(run, M.t); TM.kind = ''; $('jkind').firstChild.textContent = 'any';
      app.classList.remove('scenes');
      M.loading = false;
      layout();
      askRender();
      renderAll();
      loadClearance(); loadFound(); loadTightest();
      return state();
    } finally { M.loading = false; }
  }

  function scenesPage() {
    play(false);
    app.classList.add('scenes');
    M.runId = null; store.close(); built = false;
    writeHash();
    $('scenespage').innerHTML = M.index.scenes.map((s) => `<div class="sc"><h2>${esc(s.name)}</h2><span class="dim">${esc(s.id === s.kind ? s.kind : s.id + ' · ' + s.kind)} · ${s.runs.length} runs</span>`
      + '<table><thead><tr><th>run</th><th>kind</th><th>robot</th><th>length</th><th>verdict</th><th>events</th></tr></thead><tbody>'
      + s.runs.map((r) => `<tr data-scene="${esc(s.id)}" data-run="${esc(r.key)}"><td><b>${esc(r.id)}</b></td><td>${esc(r.kind)}</td><td>${esc(r.robot)}</td><td class="num">${r.length_s} s</td>`
        + `<td>${runBadge(r)}</td><td class="num">${r.events}</td></tr>`).join('')
      + '</tbody></table></div>').join('');
    renderChrome();
    return null;
  }
  // a run's end as a badge: live is its own status (yellow, never the error colour), a file that would not read is an error, the rest is statusOf's
  // a run the evaluator judged shows its verdict (PASS, FAIL, NO VERDICT), the navigator's own word in the tooltip: a challenge run's navigator
  // ends `ended` whether the run passed or failed (STABILIZE-E, E1b); a run with no evaluated verdict shows the navigator's word as before
  const OUTCOME = { pass: { pass: true }, fail: { pass: false }, no_verdict: { no_verdict: true } };
  const runBadge = (r) => {
    if (r.status === 'live' && !r.outcome) return badge('conn', 'live');
    if (r.status === 'broken') return badge('verdict', 'broken', 'error', r.error || '');
    if (OUTCOME[r.outcome]) { const [word, st] = evaluatedWord(OUTCOME[r.outcome]); return badge('evaluated', word, st, `evaluator's verdict; the navigator's: ${r.verdict}`); }
    return badge('verdict', endWord(r), statusOf('verdict', r.verdict), endWord(r) === r.verdict ? '' : `the navigator's word: ${r.verdict}`);
  };

  // ---- live (ADR-0005, ADR-0011): the store applies the records; the page follows what it gained, at most 4 times a second ----
  let growTimer = 0, presAt = 0;
  function grew() {
    if (growTimer || !M.run) return;
    growTimer = setTimeout(async () => {
      growTimer = 0;
      if (!M.run || M.loading || !M.runId) return;
      const live = M.run.status === 'live';
      if (hasTicks() && !built) { adapter.setRun(M.run, M.fr); built = true; }
      if (hasTicks() && !laidOut) { M.t = M.follow && live ? M.run.t1 : M.run.t0; layout(); }
      if (M.follow && live && (hasTicks() || hasSignals())) M.t = clamp(M.run.t1, M.run.t0, M.run.t1);
      M.i = hasTicks() ? tickAt(M.t) : 0;
      TM.range(M.run, M.t, M.follow && live);
      for (const sx of M.run.streams || []) M.modes[sx.id] ||= { mode: sx.default_mode || 'at', n: 2 };
      T = buildTree(M.run, M.robot);
      // a group new in this tree (a stream that arrived) opens as at load: a section as the viewer left it, a group open
      const open = prefs().open || {};
      for (const id of T.order) if (T.nodes[id].kids && !(id in M.open)) M.open[id] = T.nodes[id].section ? !!open[id] : true;
      renderAll();
      if (live || presStatus !== M.run.status) { presStatus = M.run.status; wantPresence(); }
    }, 250);
  }
  // the timeline's data rows: refetched at most every 2 s while live, and once more after the last change (also at the end)
  let presTimer = 0, presStatus = null;
  function wantPresence() {
    if (presTimer) return;
    presTimer = setTimeout(() => {
      presTimer = 0; presAt = Date.now();
      const key = M.runId;
      if (key) json(`${API}runs/${key}/presence`).then((p) => { if (M.runId === key) { M.pres = p; renderLanes(); } }).catch(() => {});
      if (M.run && M.run.ticks !== clrAsked) loadClearance();       // the clearance line follows the ticks on the presence rows' beat: never more often than they are
      if (M.run && fdAsked && (M.run.status !== fdAsked.status || (M.run.ticks !== fdAsked.ticks && Date.now() - fdAsked.at >= FOUND_EVERY_MS))) loadFound();
      if (M.run && tpAsked && (M.run.status !== tpAsked.status || (M.run.ticks !== tpAsked.ticks && Date.now() - tpAsked.at >= FOUND_EVERY_MS))) loadTightest();
    }, Math.max(0, 2000 - (Date.now() - presAt)));
  }
  // the clearance route (ADR-0030) is the truth against the run's layout, computed per request: asked when the run opens (a run with ticks) and again only when its ticks have
  // grown. A failed request is a lane that says so, as an unavailable answer is.
  let clrAsked = -1, clrSeq = 0;
  // the found anomalies (RFC-0019 section 3.2, the replay's stage 4): the analysis reads the whole run, so a live run is asked again at most every
  // FOUND_EVERY_MS while it grows, and once more when it ends
  const FOUND_EVERY_MS = 10000;
  let fdAsked = null, fdSeq = 0;
  async function loadFound() {
    const run = M.run, key = M.runId;
    if (!run || !key) return;
    fdAsked = { ticks: run.ticks, status: run.status, at: Date.now() };
    const mine = ++fdSeq;
    const ask = (det) => {
      const on = Object.keys(det).filter((k) => det[k] === true), off = Object.keys(det).filter((k) => det[k] === false);
      const q = [on.length ? `on=${on.map(encodeURIComponent).join(',')}` : '', off.length ? `off=${off.map(encodeURIComponent).join(',')}` : ''].filter(Boolean).join('&');
      return fetch(`${API}runs/${key}/anomalies${q ? `?${q}` : ''}`)
        .then(async (r) => (r.ok ? r.json() : { available: false, status: r.status, why: `the analysis did not load: ${r.status} ${(await r.json().catch(() => ({}))).error || ''}`.trim() }))
        .catch((e) => ({ available: false, why: `the analysis did not load: ${e.message}` }));
    };
    let f = await ask(M.det);
    // a stored switch for a detector the server does not have (renamed, removed, written by hand) is refused (400): ask without the switches,
    // keep the ones it knows (saved), and ask with those
    if (f.status === 400 && Object.keys(M.det).length) {
      const d = await ask({});
      if (d.available && d.detectors) {
        M.det = Object.fromEntries(Object.entries(M.det).filter(([k]) => k in d.detectors));
        try { if (Object.keys(M.det).length) localStorage.setItem('rl.detectors', JSON.stringify(M.det)); else localStorage.removeItem('rl.detectors'); } catch (_) { /* private mode */ }
        f = Object.keys(M.det).length ? await ask(M.det) : d;
      }
    }
    if (mine !== fdSeq || M.run !== run) return;
    M.found = f; renderFound(); scheduleInsp();
    if (popEl && popFrom === $('detBtn')) {           // the detectors popover is open: its rows take the new answer where they are, the focus kept
      const at = document.activeElement?.dataset?.det;
      popEl.innerHTML = detRows(); paintIcons(popEl); detBind(popEl);
      (at && popEl.querySelector(`[data-det="${CSS.escape(at)}"]`))?.focus();
    }
    // the map's pins: a run built later takes them from the run (build.js); one built already has only its pins drawn again, when the placed findings changed
    const pinKey = (fs) => JSON.stringify((fs || []).filter((a) => a.where?.belief || a.where?.truth).map((a) => [a.anomaly, a.t, a.severity, a.where]));
    const before = pinKey(run.found);
    run.found = f.available ? f.found || [] : [];
    if (pinKey(run.found) !== before) {
      if (built && hasTicks()) { adapter.setFound(run.found); adapter.draw(); }
      renderTree();                                     // the anomalies row: present or missing with the found pins
    }
    renderLegend();
  }
  // the tightest point (stage 5) reads the whole run too: asked on the found anomalies' beat
  let tpAsked = null, tpSeq = 0;
  async function loadTightest() {
    const run = M.run, key = M.runId;
    if (!run || !key) return;
    tpAsked = { ticks: run.ticks, status: run.status, at: Date.now() };
    const mine = ++tpSeq;
    const x = await json(`${API}runs/${key}/tightest`).catch((e) => ({ available: false, why: `the tightest point did not load: ${e.message}` }));
    if (mine !== tpSeq || M.run !== run) return;
    M.tight = x; scheduleInsp();
    run.tight = x;                                      // a run built later draws it (build.js); one built already has it drawn now
    if (built && hasTicks()) { adapter.setTightest(x); adapter.draw(); }
    renderLegend();
  }
  async function loadClearance() {
    const run = M.run, key = M.runId;
    if (!run || !key || !run.ticks) return;
    clrAsked = run.ticks;
    const mine = ++clrSeq;
    const c = await json(`${API}runs/${key}/clearance`).catch((e) => ({ available: false, why: `the clearance did not load: ${e.message}` }));
    if (mine !== clrSeq || M.run !== run) return;
    M.clr = c; renderClearance(); scheduleInsp();
  }

  // ---- state changes: each one is a function, a click and a script call do the same thing -----------
  // `following` is the one caller that does not turn Follow live off: the follow itself
  function setTime(t, sync, following = false) {
    if (!M.run) return M.t;
    if (!following && M.follow) { M.follow = false; renderChrome(); }
    M.t = clamp(+t, M.run.t0, M.run.t1);
    TM.seen(M.t, following);
    if (hasTicks()) { M.i = tickAt(M.t); adapter.draw(sync); }
    syncTime();
    if (signalsShown()) sigView.update(M.t);
    if (!store.covers(M.t)) store.ensure(M.t).then(() => { if (M.run && hasTicks()) { M.i = tickAt(M.t); adapter.draw(); syncTime(); } });
    return M.t;
  }
  function setView(v) {
    v = VIEW_ALIAS[v] || v;
    if (!knownViews().includes(v)) return false;
    M.view = v;
    if (EYE_VIEWS.includes(v)) M.frame = 'world';              // the sensor and the chase camera are placed in the world frame
    layout();
    renderChrome(); writeHash();
    if (M.run) { renderProps(); renderInsp(); if (hasTicks()) adapter.draw(); updateGizmo(); }
    return true;
  }
  function setFrame(f) {
    M.frame = f === 'map' && !EYE_VIEWS.includes(M.view) ? 'map' : 'world';
    layout();
    renderChrome(); writeHash();
    if (M.run) { renderTree(); renderProps(); renderInsp(); if (hasTicks()) adapter.draw(); }
    return M.frame;
  }
  // the Belief switch, remembered in this browser; off until a viewer turns it on
  function setBelief(on) {
    M.belief = !!on;
    try { localStorage.setItem('rl.belief', M.belief ? '1' : '0'); } catch (_) { /* private mode */ }
    refresh();
    return M.belief;
  }
  function setVisible(id, v) {
    const nid = nodeId(id);
    if (!nid && !stream(id)) { console.warn('miniview: no stream', id); return false; }
    M.on[nid || id] = !!v;
    refresh();
    return !!v;
  }
  function setTimeMode(id, mode, n) {
    const nid = nodeId(id) || id, ids = T.nodes[nid] ? [...(stream(nid) ? [nid] : []), ...T.leaves(nid)] : [id];
    const hit = ids.filter((k) => stream(k)?.time_modes?.includes(mode));
    if (!hit.length) { console.warn('miniview: stream', id, 'has no time mode', mode); return false; }
    for (const k of hit) M.modes[k] = { mode, n: n ?? M.modes[k]?.n ?? 2 };
    refresh();
    return true;
  }
  function setRelation(name, on) {
    if (name === 'depth_pose') { console.warn('miniview: depth_pose is unavailable, the run has no frame times'); return false; }
    if (name !== 'belief_truth') return false;
    M.rel[name] = !!on;
    refresh();
    return M.rel[name];
  }
  function setViewVisible(view, id, on) {
    view = VIEW_ALIAS[view] || view;
    (M.vv[view] ||= {})[nodeId(id) || id] = !!on;
    refresh();
    return !!on;
  }
  function normSel(sel) {
    if (!sel || sel.kind == null) return null;
    if (sel.kind === 'belief' || sel.kind === 'truth') return { kind: 'robot', index: sel.kind === 'truth' ? 1 : 0 };
    if (sel.kind === 'pin') return { kind: 'pin', pin: sel.pin, side: sel.side, index: sel.index };
    return { kind: sel.kind, index: sel.index, ...(sel.kind === 'cell' && { world: sel.world ?? M.fr?.world_at[M.i] }) };
  }
  function select(sel, tab = true) {
    M.sel = hasTicks() ? normSel(sel) : null;
    if (M.sel && !adapter.describe(M.sel)) M.sel = null;
    if (M.sel && tab) M.tab = 'sel';
    renderInsp();
    if (hasTicks()) adapter.draw();
    return M.sel && selectionOut();
  }
  const selectionOut = () => {
    const d = M.sel && hasTicks() ? adapter.describe(M.sel) : null;
    if (!d) return null;
    const { p, ...rest } = d;
    return { kind: M.sel.kind, index: M.sel.index, ...(M.sel.world !== undefined && { world: M.sel.world }), ...rest, position: [f3(p[0]), f3(p[1])], height: f3(d.height) };
  };
  // the left panel's sections (open or closed, what each holds) and the right panel's tab
  // the eye's camera as drawn, and the decisions listed with the one at the playhead: what the page tests of RFC-0013 read
  const eyeOut = () => (eyeOn() && M.run && hasTicks() ? adapter.eye?.() ?? null : null);
  const decidedOut = () => {
    const evs = decidedList(), now = [...evs].reverse().find((e) => e.t <= M.t + 1e-9);
    return { n: evs.length, now: now ? now.t : null };
  };
  const panels = () => ({ tab: M.tab, angles: M.angles, robot: M.robot ? M.robot.name : null,
    sections: T.tree.filter((n) => n.section).map((n) => ({ id: n.id, name: n.name, open: !!M.open[n.id], streams: T.leaves(n.id) })) });
  const identity = () => ({ ...panels(), run: M.runId ? M.run?.key ?? null : null, scene: M.runId ? M.sceneId : null, status: M.runId ? M.run?.status ?? null : null,
    seq: M.runId ? store.seq : null, follow: M.follow, time: M.runId ? TM.out() : null, loaded: M.runId ? { ticks: store.ticks, of: M.run?.ticks ?? 0, complete: store.complete, ranges: store.ranges.map((r) => [...r]), samples: sampleN() } : null });
  function state() {
    if (!M.run || !hasTicks()) {
      return { ...identity(), t: M.t, tick: 0, frame: M.frame, view: M.view, belief: null, truth: null, distance: null, last_event: M.run ? lastEvent() : null, selection: null,
        t_range: M.run ? [M.run.t0, M.run.t1] : null, ...(M.run && hasSignals() && { signals: sigMoment(), signals_view: signalsShown() }), ...(M.run && semanticOut() && { semantic: semanticOut() }) };
    }
    const m = moment();
    return {
      ...identity(), t: M.t, tick: m.tick, tick_t: m.t, frame: M.frame, view: M.view, ...(hasSignals() && { signals: sigMoment(), signals_view: signalsShown() }), ...(semanticOut() && { semantic: semanticOut() }), raw_frame: rawSummary(),
      belief: m.bw.map(f3), belief_map: m.bm.map(f3), truth: m.tr ? m.tr.map(f3) : null, distance: f3(m.dist), last_event: m.ev,
      selection: selectionOut(), t_range: [M.run.t0, M.run.t1], eye: eyeOut(), alerts: eyeOn() ? alertOut() : [], decided: decidedOut(),
      hidden: (M.run.streams || []).filter((s) => !isMissing(s) && !shown(s.id)).map((s) => s.id),
    };
  }

  // ---- playback ---------------------------------------------------------------------------------
  let raf = 0, lastTs = 0;
  function play(on) {
    M.play.on = !!on && !!M.run;
    cancelAnimationFrame(raf);
    if (M.play.on) {
      if (M.t >= M.run.t1 - 1e-6) setTime(M.run.t0);
      lastTs = performance.now();
      raf = requestAnimationFrame(function step(now) {
        if (!M.play.on) return;
        let t = M.t + ((now - lastTs) / 1000) * M.play.speed;
        lastTs = now;
        if (t >= M.run.t1) {
          if (M.play.loop) t = M.run.t0 + (t - M.run.t1); else { setTime(M.run.t1); play(false); return; }
        }
        setTime(t);
        raf = requestAnimationFrame(step);
      });
    }
    renderTransport();
    if (!M.play.on) syncTime();                 // stopped: the work playback skipped is done once, at the playhead where it stopped
  }
  // the tick numbered k (0-based) of the run: when it is not loaded, the window around where it should be is loaded first
  async function gotoTick(k) {
    k = clamp(k, 0, M.run.ticks - 1);
    if (M.fr.t[k] === undefined) {
      const [a, b] = tickSpan(), est = a + ((b - a) * k) / Math.max(1, M.run.ticks - 1);
      await store.ensure(est);
    }
    setTime(M.fr.t[k] ?? M.fr.t[tickAt(M.t)]);
  }
  function stepSample(d) {
    const ts = store.sig.t, i = sampleIdx(M.t);
    if (i < 0) return;
    setTime(ts[clamp(d < 0 ? (M.t > ts[i] + 1e-6 ? i : i - 1) : i + 1, 0, ts.length - 1)]);
  }
  function stepTick(d) {
    if (!hasTicks()) { if (signalsOnly()) stepSample(d); return; }
    const i = M.i, at = M.fr.t[i];
    gotoTick(d < 0 ? (M.t > at + 1e-6 ? i : i - 1) : i + 1);
  }
  // the next (d > 0) or previous event mark, of kind k (default: the kind chosen on the jump control, '' any); the playhead stays when there is none
  function stepEvent(d, k) {
    if (!M.run) return;
    const t = TM.jump(M.t, d, k);
    if (Math.abs(t - M.t) > 1e-6) setTime(t);
  }
  // Follow live as one switch: the top bar's, the timeline's Return to live, a script's
  function setFollow(on) {
    M.follow = !!on;
    TM.follow(M.follow);
    renderChrome();
    if (M.follow && M.run?.status === 'live') setTime(M.run.t1, false, true);
  }

  // ---- popovers ---------------------------------------------------------------------------------
  let popEl = null, popFrom = null;         // the open popover, and the button that opened it (the focus goes back there)
  function popover(anchor, html, bind) {
    closePop();
    popEl = document.createElement('div'); popEl.className = 'pop'; popEl.innerHTML = html; document.body.appendChild(popEl); popFrom = anchor;
    paintIcons(popEl);
    const r = anchor.getBoundingClientRect(), w = popEl.offsetWidth, h = popEl.offsetHeight;
    popEl.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + 'px';
    popEl.style.top = (r.bottom + 4 + h > innerHeight ? Math.max(8, r.top - h - 4) : r.bottom + 4) + 'px';
    bind && bind(popEl);
    popEl.querySelector('button, input, select')?.focus();       // a keyboard user opened it: the focus goes in, Tab walks the items, Esc closes it
    setTimeout(() => document.addEventListener('pointerdown', outside), 0);
  }
  const outside = (e) => { if (popEl && !popEl.contains(e.target)) closePop(); };
  function closePop() { const held = popEl?.contains(document.activeElement); popEl?.remove(); popEl = null; document.removeEventListener('pointerdown', outside); if (held) popFrom?.focus(); }

  // ---- export video (ADR-0017): the render service's engines, asked when a run opens; a job, polled once a second ----------
  let render = null;                      // /api/v1/render's answer, null while it is asked
  let xjob = null, xtimer = null;         // the export started here: { run, engine, id, status, error }
  const SIZES = ['1280x720', '960x540'];
  const BUSY = ['starting', 'queued', 'running'];
  const exportEngines = () => (render?.engines || []).filter((e) => e.available && e.robots.includes(M.runId.split('/')[0]));
  function exportWhy() {
    if (!M.runId) return 'open a run first';
    if (!render) return 'asking the render service';
    if (!render.engines) return render.why || 'no render service';
    if (exportEngines().length) return null;
    const robot = M.runId.split('/')[0];
    return `no engine can render ${robot} runs (${render.engines.map((e) => `${e.name}: ${e.why || 'no model for ' + robot}`).join('; ')})`;
  }
  function renderExport() {
    const why = exportWhy(), b = $('exportBtn');
    b.disabled = !!why;
    b.title = why ? `Export video: ${why}` : 'Render this run as a video';
    paintExport();
  }
  function askRender() {
    const key = M.runId;
    render = null;
    fetch(API + 'render').then((r) => r.json()).catch((e) => ({ available: false, why: `miniview not answering: ${e.message}` }))
      .then((j) => { if (M.runId === key) { render = j; renderExport(); } });
  }
  function openExport(anchor) {
    const engines = exportEngines();
    popover(anchor, `<h6>Export video</h6><div class="xp" id="xp">
      <label>Engine<select id="xEngine">${engines.map((e) => `<option>${esc(e.name)}</option>`).join('')}</select></label>
      <label>From<input id="xFrom" type="number" step="0.1" value="${M.run.t0.toFixed(2)}"><span class="faint">s</span></label>
      <label>To<input id="xTo" type="number" step="0.1" value="${M.run.t1.toFixed(2)}"><span class="faint">s</span></label>
      <label>Size<select id="xSize">${SIZES.map((s) => `<option>${s}</option>`).join('')}</select></label>
      <button class="pick-btn" id="xGo">Start</button>
      <div class="xs" id="xStatus" role="status"></div><div id="xResult"></div></div>`,
    (p) => { p.querySelector('#xGo').onclick = startExport; paintExport(); });
  }
  async function startExport() {
    const key = M.runId, v = (id) => popEl.querySelector(id).value;
    const from = parseFloat(v('#xFrom')), to = parseFloat(v('#xTo'));
    const job = xjob = { run: key, engine: v('#xEngine'), id: null, status: 'starting', error: null };
    if (!Number.isFinite(from) || !Number.isFinite(to) || from > to) { job.status = 'failed'; job.error = 'From must be a number, not after To'; return paintExport(); }
    const body = { engine: job.engine, size: v('#xSize') };
    if (Math.abs(from - M.run.t0) > 0.01) body.from = from;               // the whole run is the default: send a span only when it was changed
    if (Math.abs(to - M.run.t1) > 0.01) body.to = to;
    paintExport();
    try {
      const r = await fetch(`${API}runs/${key}/video`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
      job.id = j.id; job.status = 'queued';
      pollExport(job);
    } catch (e) { job.status = 'failed'; job.error = e.message; }
    if (job === xjob) paintExport();
  }
  function pollExport(job) {
    clearTimeout(xtimer);
    xtimer = setTimeout(async () => {
      try { Object.assign(job, await json(API + 'videos/' + job.id)); } catch (e) { job.status = 'failed'; job.error = e.message; }
      if (job === xjob) paintExport();
      if (BUSY.includes(job.status)) pollExport(job);
    }, 1000);
  }
  function paintExport() {
    const p = popEl?.querySelector('#xp');
    if (!p) return;
    const j = xjob && xjob.run === M.runId ? xjob : null;
    p.querySelector('#xGo').disabled = !!j && BUSY.includes(j.status);
    p.querySelector('#xStatus').innerHTML = !j ? '' : j.status === 'failed' ? `<span class="err">Failed: ${esc(j.error)}</span>` : `Status: <b>${esc(j.status)}</b>`;
    const res = p.querySelector('#xResult'), want = j?.status === 'done' ? j.id : '';
    if (res.dataset.id !== want) {                                          // drawn once: a new innerHTML every second would restart the video
      res.dataset.id = want;
      const url = `${API}videos/${want}/file`;
      res.innerHTML = want ? `<video controls preload="metadata" src="${url}"></video><a class="dl" href="${url}" download="${esc(j.run.replace(/\//g, '-'))}-${esc(j.engine)}.mp4">Download</a>` : '';
    }
  }

  // ---- rendering: the outliner ------------------------------------------------------------------------
  const hl = (s) => { const q = M.query; if (!q) return esc(s); const i = s.toLowerCase().indexOf(q); return i < 0 ? esc(s) : esc(s.slice(0, i)) + '<mark>' + esc(s.slice(i, i + q.length)) + '</mark>' + esc(s.slice(i + q.length)); };
  const nodeName = (n) => n.label || (n.s ? cap(n.s.name) : n.name);
  const matches = (n) => !M.query || nodeName(n).toLowerCase().includes(M.query) || n.id.toLowerCase().includes(M.query) || (n.kids || []).some(matches);
  function triState(n) {
    if (M.on[n.id] === false) return 'off';
    if (!n.kids) return 'on';
    const L = T.leaves(n.id).filter((l) => !isMissing(stream(l))), k = L.filter((l) => M.on[l] !== false).length;
    return !L.length ? 'off' : k === L.length ? 'on' : k === 0 ? 'off' : 'mix';
  }
  const notDrawnHere = (id) => M.frame === 'map' && (id.startsWith('scene.') || id.startsWith('truth.'));
  const rate = (s) => (isMissing(s) ? 'missing' : s.missing ? `${foundAll()} found` : !s.rate_hz && s.count ? 'static' : `${nf(s.count)} · ${s.rate_hz} Hz`);

  function renderTree() {
    if (!M.run) { $('tree').innerHTML = ''; return; }
    let h = '', nMiss = 0;
    const row = (n, d) => {
      const s = n.s, miss = isMissing(s);
      if (miss) nMiss++;
      const ps = T.parents[n.id], opened = M.open[n.id] || (M.query && n.kids);
      // a row hidden by a group above it, or by the Belief switch, reads dimmed: the list says what the picture shows
      const st = triState(n), inh = !ps.every((x) => M.on[x] !== false) || beliefHidden(n.id), sty = styleOf(n.id);
      if (n.section) return sectionRow(n, opened, st);
      if (n.model) {
        h += `<div class="row model" role="treeitem" data-id="${esc(n.id)}" aria-level="${d + 1}" aria-selected="${M.selNode === n.id}" title="Explore the robot's body (the Explore tab)" style="padding-left:${4 + d * 14}px">`
          + `<span class="caret"></span><span class="ti" style="color:var(--accent)">${svgI('robot', 13)}</span><span class="name">${esc(n.name)}</span><span class="sfx">${esc(n.sfx)}</span>`
          + `<span class="extra"><button class="mini" data-explore="1">Explore</button><button class="eye" data-eye="${esc(n.id)}" aria-pressed="${st !== 'off'}" aria-label="Show the robot's body in the views">`
          + `${svgI(st === 'on' ? 'eye' : 'eyeoff', 13)}</button></span></div>`;
        return;
      }
      const meta = n.joint ? (M.angles ? angleText(n.joint) : '') : s ? rate(s) : '';
      const title = s ? `${n.id}\n${miss ? s.why || 'missing' : s.count + ' records' + (s.rate_hz ? ', ' + s.rate_hz + ' Hz' : '')}\nframe ${s.frame}` : n.id;
      const na = !n.kids && notDrawnHere(n.id);
      h += `<div class="row ${n.kids ? 'group' : ''} ${st === 'off' ? 'off' : ''} ${inh ? 'inh' : ''} ${miss ? 'missing' : ''} ${na ? 'na' : ''}" role="treeitem" data-id="${esc(n.id)}" aria-level="${d + 1}"`
        + `${n.kids ? ` aria-expanded="${!!opened}"` : ''} aria-selected="${M.selNode === n.id}" title="${esc(title + (na ? '\nnot drawn in the map frame' : ''))}" style="padding-left:${4 + d * 14}px">`
        + `<span class="caret">${n.kids ? svgI('chev', 12) : ''}</span>`
        + `<span class="ti" style="color:${s && !miss && !n.kids ? sty.c : ''}">${svgI(miss ? 'hazard' : s ? sty.i : n.i, 13)}</span>`
        + `<span class="name">${hl(nodeName(n))}</span>${n.sfx ? `<span class="sfx">${esc(n.sfx)}</span>` : ''}`
        + `<span class="extra"><span class="meta${n.joint ? ' angle' : ''}"${n.joint ? ` data-angle="${esc(n.joint)}"` : ''}>${esc(meta)}</span><button class="eye" data-eye="${esc(n.id)}" ${miss ? 'disabled' : ''} aria-pressed="${st !== 'off'}" aria-label="Show ${esc(nodeName(n))}">`
        + `${svgI(st === 'on' ? 'eye' : st === 'mix' ? 'eyemix' : 'eyeoff', 13)}</button></span></div>`;
    };
    // a section's header: what it answers, how much it holds when closed, the Body's switch for the joints' angles
    const sectionRow = (n, opened, st) => {
      const count = T.leaves(n.id).length, angles = n.id === 'sec.body' && opened && T.leaves(n.id).some((l) => T.nodes[l].joint);
      h += `<div class="row section ${st === 'off' ? 'off' : ''}" role="treeitem" data-id="${esc(n.id)}" aria-level="1" aria-expanded="${!!opened}" aria-selected="${M.selNode === n.id}" title="${esc(n.id)}">`
        + `<span class="caret">${svgI('chev', 12)}</span><span class="name">${esc(n.name)}</span><span class="sub">${esc(SECTION_SUB[n.id] || '')}</span>`
        + `<span class="extra">${angles ? `<button class="mini" data-angles="1" aria-pressed="${M.angles}" title="Show or hide the joints' angles">${M.angles ? 'hide angles' : 'show angles'}</button>` : ''}`
        + `${opened ? '' : `<span class="meta">${count || ''}</span>`}<button class="eye" data-eye="${esc(n.id)}" aria-pressed="${st !== 'off'}" aria-label="Show ${esc(n.name)}">`
        + `${svgI(st === 'on' ? 'eye' : st === 'mix' ? 'eyemix' : 'eyeoff', 13)}</button></span></div>`;
    };
    const walk = (list, d) => list.forEach((n) => {
      if (isMissing(n.s) && M.hideMissing) { nMiss++; return; }
      if (!matches(n)) return;
      row(n, d);
      if (n.kids && (M.open[n.id] || M.query)) walk(n.kids, d + 1);
    });
    walk(T.tree, 0);
    const missing = (M.run.streams || []).filter((s) => isMissing(s)).length;
    h += `<div class="tfoot">${missing} streams missing in this run${missing ? ` · <button id="hm">${M.hideMissing ? 'Show them' : 'Hide them'}</button>` : ''}</div>`;
    $('tree').innerHTML = h;
    $('hm') && ($('hm').onclick = () => { M.hideMissing = !M.hideMissing; renderTree(); });
  }

  // ---- Explore (the right panel's third tab): what is explored: the robot's body (RFC-0011), the depth frame or the map at the playhead ----
  let explore = null;
  // what the depth frame and map kinds read of the run now: the frames the store holds, the world, plan, objects and areas in force at the playhead
  function exploreData() {
    const has = hasTicks(), fr = has ? M.fr : null, i = M.i, wi = has ? fr.world_at[i] : -1, pi = has ? fr.plan_at[i] : -1;
    const site = (M.run?.events || []).find((e) => e.kind === 'site' && e.site?.areas?.length);
    return { runId: M.runId, t: M.t, i, ticks: M.run?.ticks ?? 0, frames: fr, rawStream: stream('sensors.raw') || null, worldStream: stream('world.grid') || null,
      belief: has ? fr.belief[i] : null, world: wi >= 0 ? fr.worlds[wi] : null, worldN: wi + 1, worldCount: store.worldCount, plan: pi >= 0 ? fr.plans[pi] : null,
      objects: fr?.objectsAt(M.t)?.objects ?? [], areas: site?.site.areas ?? [], radius: M.run?.robot?.radius };
  }
  async function ensureExplore() {
    M.tab = 'explore'; renderInsp();
    if (!explore) {
      const { createExplore } = await import('./explore.js');
      explore ||= createExplore($('explore'), {
        api: API, robotDesc,
        recorded: () => (hasSignals() ? Object.fromEntries(Object.entries(sigMoment()?.values || {}).filter(([k, v]) => k.startsWith('joint_') && typeof v === 'number').map(([k, v]) => [k.slice(6), v])) : {}),
        hasRun: () => !!M.run, t: () => M.t, data: exploreData,
      });
    }
  }
  // `keep`: the tab was clicked, so it comes back as it was left (the kind), not on the robot's body
  async function openExplore(robot, keep = false) {
    await ensureExplore();
    await explore.open(robot || M.run?.robot?.name || null, keep);
    return explore.state();
  }
  async function openExploreKind(kind) {
    await ensureExplore();
    await explore.openKind(kind);
    return explore.state();
  }
  function toggleOpen(id) { M.open[id] = !M.open[id]; if (T.nodes[id]?.section) saveOpen(); renderTree(); }
  function saveOpen() { savePrefs({ open: Object.fromEntries(T.order.filter((id) => T.nodes[id].section).map((id) => [id, !!M.open[id]])) }); }
  function fromLayout() {
    const p = prefs(), want = p.angles !== false;
    let changed = M.angles !== want;
    M.angles = want;
    const holdsSelection = new Set(T.parents[M.selNode] || []);
    for (const id of T.order) {
      if (!T.nodes[id].section) continue;
      const o = !!p.open[id];
      if (lastOpen[id] === o) continue;                  // this layout change is about something else: the section stays as the viewer (or the run's opening) left it
      lastOpen[id] = o;
      const now = o || holdsSelection.has(id);           // a layout never folds the section that holds the selected stream out of view
      if (M.open[id] !== now) { M.open[id] = now; changed = true; }
    }
    if (changed) renderTree();
    if (M.run) renderLanes();
  }
  function setAngles(on) { M.angles = !!on; savePrefs({ angles: M.angles }); renderTree(); return M.angles; }
  // a joint's angle at the playhead (its joint_* signal, radians), in degrees
  function angleText(joint) {
    const v = hasSignals() ? sigMoment()?.values?.['joint_' + joint] : null;
    return typeof v === 'number' ? `${(v * 180 / Math.PI).toFixed(1)}°` : '';
  }
  // the joints' angles follow the playhead without rebuilding the tree
  function paintAngles() {
    if (!M.angles) return;
    document.querySelectorAll('#tree [data-angle]').forEach((el) => { el.textContent = angleText(el.dataset.angle); });
  }

  function eyeClick(id) {
    const n = T.nodes[id]; if (!n) return;
    if (!n.kids) { M.on[id] = M.on[id] === false; return refresh(); }
    const st = triState(n);
    if (M.on[id] === false) M.on[id] = true;                          // a hidden group comes back as it was
    else if (st === 'on') M.on[id] = false;                           // children keep their own state, shown dimmed
    else for (const l of T.leaves(id)) if (!isMissing(stream(l))) M.on[l] = true;
    refresh();
  }

  // ---- rendering: the selected stream's properties (left, under the outliner) ----------------------------
  const sec = (key, title, body, extra = '') => `<div class="sec" data-open="${M.secOpen[key] !== false}" data-sec="${key}"><button class="shead"><span class="caret">${svgI('chev', 12)}</span>${title}<span class="act">${extra}</span></button><div class="sbody">${body}</div></div>`;
  const segMode = (cur, avail, id) => `<div class="seg sm" role="group" aria-label="Time mode">${MODES.map(([k, l]) => `<button data-mode="${k}" data-for="${esc(id)}" aria-pressed="${cur === k}" ${avail.includes(k) ? '' : 'disabled title="this stream does not offer it"'}>${l}</button>`).join('')}</div>`;
  const cssColour = (c) => { const m = /^var\((--[^)]+)\)$/.exec(c); return m ? getComputedStyle(document.documentElement).getPropertyValue(m[1]).trim() : c; };
  function presenceRange(id) {
    const p = M.pres?.streams?.[id]; if (!p) return null;
    const ts = p.spans ? p.spans.flat() : p.times || [];
    return ts.length ? [Math.min(...ts), Math.max(...ts)] : null;
  }

  // A live run refreshes the panels every second; a field being typed in or dragged must not be rebuilt
  // under the cursor, so the panel waits and redraws once the edit ends.
  let propsBusy = false, propsStale = false;
  const propsIdle = () => { propsBusy = false; if (propsStale) { propsStale = false; renderProps(); } };
  function renderProps() {
    const el = $('props');
    if (propsBusy || (el.contains(document.activeElement) && document.activeElement.matches('input, select, textarea'))) {
      propsStale = true; return;
    }
    if (!M.run) { el.innerHTML = '<div class="empty">No run open.</div>'; return; }
    const n = T.nodes[M.selNode];
    if (!n) { el.innerHTML = '<div class="empty">Select a stream in the list.</div>'; return; }
    if (n.model) { el.innerHTML = '<div class="empty">The robot’s 3D model: open it in the Explore tab.</div>'; return; }
    const s = n.s, sty = s ? styleOf(n.id) : null, group = !!n.kids;
    const leafIds = group ? T.leaves(n.id) : [n.id], live = leafIds.filter((l) => !isMissing(stream(l)));
    let h;
    if (s) {
      h = `<div class="phead"><span style="color:${isMissing(s) ? 'var(--status-warn)' : sty.c}">${svgI(isMissing(s) ? 'hazard' : sty.i, 16)}</span><span class="nm">${esc(cap(s.name))}</span><span class="fchip">${esc(s.frame)}</span>`
        + `<span class="id">${esc(n.id)}</span><span class="stat">${isMissing(s) ? `<span style="color:var(--status-warn)">${esc(cap(s.why || 'missing'))}</span>` : s.missing ? `${foundAll()} found by the analysis (${foundPlaced()} on the map), none recorded` : `${nf(s.count)} records${s.rate_hz ? ` · ${s.rate_hz} Hz` : ' · static'}`}</span></div>`;
    } else {
      h = `<div class="phead"><span>${svgI(n.i, 16)}</span><span class="nm">${esc(n.name)}</span>${n.sfx ? `<span class="fchip">${esc(n.sfx)}</span>` : '<span></span>'}`
        + `<span class="id">${esc(n.id)}</span><span class="stat">${leafIds.length} streams · ${leafIds.length - live.length} missing</span></div>`;
    }
    const timed = live.filter((l) => !(l.startsWith('scene.') || l === 'events' || l === 'anomalies') && stream(l).time_modes?.length);
    if (timed.length) {
      const modes = new Set(timed.map((l) => cfg(l).mode)), cur = modes.size === 1 ? [...modes][0] : null;
      const avail = [...new Set(timed.flatMap((l) => stream(l).time_modes))];
      const win = timed.filter((l) => cfg(l).mode === 'window'), wv = win.length ? cfg(win[0]).n : cfg(timed[0]).n;
      h += sec('time', 'Time', `<span class="lab">Show</span><span>${segMode(cur, avail, n.id)}${modes.size > 1 ? `<span class="ro faint" style="margin-left:6px">mixed: ${[...modes].map((m) => MODE_WORD[m]).join(', ')}</span>` : ''}</span>`
        + `<span class="lab">Window</span><span class="field" id="winf" aria-disabled="${!win.length}" title="Drag to change, click to type; Shift fine, Ctrl coarse"><input id="winv" value="${(+wv).toFixed(1)}" aria-label="Window length in seconds"><span class="u">s</span></span>`);
    }
    const ptIds = live.filter((l) => SIZE_KIND[l] === 'point'), lnIds = live.filter((l) => SIZE_KIND[l] === 'line');
    const hidden = M.on[n.id] !== false && !T.parents[n.id].every((p) => M.on[p] !== false);
    const vis = group ? `${live.filter((l) => shown(l)).length} of ${live.length} shown` : '';
    h += sec('display', 'Display', `<span class="lab">Visible</span><label class="cb"><input type="checkbox" id="vis" ${M.on[n.id] !== false ? 'checked' : ''} ${isMissing(s) ? 'disabled' : ''}>`
      + `${hidden ? '<span class="faint">hidden by its group</span>' : ''}${vis ? `<span class="dim">${vis}</span>` : ''}</label>`
      + (live.length && !live.every((l) => l.startsWith('signals.')) ? `<span class="lab">In views</span><span class="toggles">${[['top', 'T', 'Top'], ['front', 'F', 'Front'], ['right', 'S', 'Side'], ['3d', '3D', '3D']].map(([v, l, t]) =>
        `<button class="tg" data-vv="${v}" aria-pressed="${M.vv[v]?.[n.id] !== false}" title="${t}">${l}</button>`).join('')}</span>` : '')
      + (s && !s.missing ? `<span class="lab">Colour</span><span class="swatch"><i style="background:${sty.c}"></i>${esc(cssColour(sty.c))}</span>` : '')
      + (ptIds.length ? `<span class="lab">Point size</span><span class="field" id="pszf" title="Drag to change, click to type; Shift fine, Ctrl coarse"><input id="pszv" value="${size(ptIds[0]).toFixed(1)}" aria-label="Point size in pixels"><span class="u">px</span></span>` : '')
      + (lnIds.length ? `<span class="lab">Line width</span><span class="field" id="lszf" title="Drag to change, click to type; Shift fine, Ctrl coarse"><input id="lszv" value="${size(lnIds[0]).toFixed(1)}" aria-label="Line width in pixels"><span class="u">px</span></span>` : ''));
    if (s) {
      const pr = presenceRange(n.id);
      h += sec('source', 'Source', `<span class="lab">Frame</span><span class="ro">${esc(s.frame)}</span><span class="lab">Records</span><span class="ro">${nf(s.count)}</span>`
        + `<span class="lab">Rate</span><span class="ro">${s.rate_hz ? s.rate_hz + ' Hz' : 'static'}</span>`
        + (s.kind ? `<span class="lab">Value</span><span class="ro">${esc(s.kind)}${s.unit ? ' · ' + esc(s.unit) : ''}</span>` : '')
        + (pr ? `<span class="lab">First – last</span><span class="ro">${pr[0].toFixed(2)} – ${pr[1].toFixed(2)} s</span>` : '')
        + (isMissing(s) ? `<span class="lab">Why missing</span><span class="ro" style="color:var(--status-warn);font-family:var(--font-ui)">${esc(s.why || 'missing')}</span>` : ''));
    }
    const m = hasTicks() ? moment() : null;
    if (/^(belief|truth)\./.test(n.id) || n.id === 'g.belief' || n.id === 'g.truth' || n.id === 'g.robot') {
      const noTruth = stream('truth.pose')?.missing;
      h += sec('rel', 'Relations', `<span class="lab">Belief ↔ truth</span><label class="cb"><input type="checkbox" id="relcb" ${M.rel.belief_truth ? 'checked' : ''} ${noTruth || M.frame === 'map' ? 'disabled' : ''}>`
        + `<span class="ro">${noTruth ? 'no truth in this run' : M.frame === 'map' ? 'world frame only' : m?.dist != null ? m.dist.toFixed(3) + ' m now' : ''}</span></label>`);
    }
    if (n.id.startsWith('sensors.depth')) h += sec('rel', 'Relations', '<span class="lab">Depth ↔ pose</span><label class="cb"><input type="checkbox" disabled><span class="dim">unavailable: the run has no frame times</span></label>');
    el.innerHTML = h;
    bindSecs(el);
    el.querySelectorAll('[data-mode]').forEach((b) => (b.onclick = () => { setTimeMode(b.dataset.for, b.dataset.mode, undefined); }));
    el.querySelectorAll('[data-vv]').forEach((b) => (b.onclick = () => setViewVisible(b.dataset.vv, n.id, M.vv[b.dataset.vv]?.[n.id] === false)));
    const vc = $('vis'); if (vc) vc.onchange = () => setVisible(n.id, vc.checked);
    const rc = $('relcb'); if (rc) rc.onchange = () => setRelation('belief_truth', rc.checked);
    const wf = $('winf');
    if (wf && wf.getAttribute('aria-disabled') === 'false') {
      const targets = () => leafIds.filter((l) => !stream(l).missing && cfg(l).mode === 'window');
      dragField(wf, { get: () => cfg(targets()[0] || n.id).n, set: (v) => { for (const l of targets()) M.modes[l] = { ...M.modes[l], n: v }; syncTime(); if (hasTicks()) adapter.draw(); }, lo: 0.1, hi: 600, k: 0.05, fmt: (v) => v.toFixed(1) });
    }
    for (const [fid, ids, lo, hi] of [['pszf', ptIds, 1, 24], ['lszf', lnIds, 0.5, 12]]) {
      const f = $(fid);
      if (f) dragField(f, { get: () => size(ids[0]), set: (v) => { for (const l of ids) M.size[l] = v; if (hasTicks()) adapter.draw(); }, lo, hi, k: 0.05, fmt: (v) => v.toFixed(1) });
    }
    renderBand();
  }
  function bindSecs(el) {
    el.querySelectorAll('.shead').forEach((b) => (b.onclick = () => { const s = b.parentElement, k = s.dataset.sec; M.secOpen[k] = s.dataset.open !== 'true'; s.dataset.open = M.secOpen[k]; }));
  }

  // a field you drag sideways to change, or click to type in (Shift fine, Ctrl coarse)
  function dragField(el, { get, set, lo, hi, k, fmt }) {
    const input = el.querySelector('input');
    let x0 = null, v0 = 0, dragged = false;
    const apply = (v) => { v = clamp(v, lo, hi); input.value = fmt(v); set(v); };
    el.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || el.getAttribute('aria-disabled') === 'true') return;
      if (document.activeElement === input) return;
      e.preventDefault(); x0 = e.clientX; v0 = get(); dragged = false; el.setPointerCapture(e.pointerId);
      propsBusy = true;
    });
    el.addEventListener('pointermove', (e) => {
      if (x0 === null) return;
      if (Math.abs(e.clientX - x0) > 3) dragged = true;
      if (dragged) apply(v0 + (e.clientX - x0) * (typeof k === 'function' ? k() : k) * (e.shiftKey ? 0.1 : e.ctrlKey ? 10 : 1));
    });
    el.addEventListener('pointerup', () => {
      if (x0 === null) return;
      x0 = null; propsBusy = false;
      if (!dragged) { input.focus(); input.select(); } else propsIdle();
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { const v = parseFloat(input.value); if (Number.isFinite(v)) apply(v); input.blur(); }
      else if (e.key === 'Escape') { input.value = fmt(get()); input.blur(); }
      e.stopPropagation();
    });
    input.addEventListener('blur', () => { input.value = fmt(get()); setTimeout(propsIdle, 0); });
  }

  // ---- rendering: the inspector (right) -----------------------------------------------------------------
  // a value too long for the row's one line (about 24 characters at the panel's width) wraps inside it, the row growing with it, not over the next
  const kvLong = (v) => String(v).replace(/<[^>]+>/g, '').length > 24;
  // a row's copy is its text as shown: the markup stripped and the value's own escapes undone before the attribute escapes it once
  const plainText = (html) => html.replace(/<[^>]+>/g, '').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
  const kv = (k, v, u = '', cls = '') => `<div class="kv ${cls}${kvLong(v) && !/\bwrap\b/.test(cls) ? ' wrap' : ''}"><span class="k">${k}</span><span class="v">${v}</span><span class="u">${u}</span><button class="cp" title="Copy" data-copy="${esc(plainText(`${k}: ${v} ${u}`))}">${svgI('copy', 11)}</button></div>`;
  const isec = (key, title, dot, body, act = '') => `<div class="sec" data-open="${M.secOpen['i' + key] !== false}" data-sec="i${key}"><button class="shead"><span class="caret">${svgI('chev', 12)}</span>${dot ? `<span class="dot" style="background:${dot}"></span>` : ''}${title}<span class="act">${act}</span></button><div class="ibody">${body}</div></div>`;
  let momentJson = null;
  const MOMENT_ACTS = '<span class="mono" data-link="1" style="cursor:pointer" title="Copy a link to this moment, framed on the robot">copy link</span><span class="mono" data-json="1" style="cursor:pointer">copy JSON</span>';
  // the inspector's last event, and the events before and after the playhead to jump to
  function eventSections(ev) {
    const prev = [...M.run.events].reverse().find((e) => M.kinds[e.kind] !== false && e.t < M.t - 1e-6), next = M.run.events.find((e) => M.kinds[e.kind] !== false && e.t > M.t + 1e-6);
    return isec('v', 'Last event', '', (ev ? `<div class="evrow"><span class="sw" style="background:${kindColor(ev.kind)}"></span><span class="mono">${fx(ev.t, 2)} s</span><b style="font-weight:500">${esc(ev.kind)}</b><span class="txt">${esc((ev.text.startsWith(ev.kind) ? ev.text.slice(ev.kind.length) : ev.text).trimStart())}${Math.max(0, M.t - ev.t) > 0 ? ` · ${Math.max(0, M.t - ev.t).toFixed(2)} s ago` : ''}</span></div>` : '<div class="evrow"><span></span><span class="faint">none yet</span></div>')
      + (ev?.decision ? decisionRows(ev.decision) : '') + (ev?.anomaly ? anomalyRows(ev.anomaly) : ''))
      + `<div class="evnav"><button data-seek="${prev ? prev.t : ''}" ${prev ? '' : 'disabled'}>${svgI('left', 12)} ${prev ? esc(prev.kind) + ' ' + prev.t.toFixed(2) : 'no earlier event'}</button><button data-seek="${next ? next.t : ''}" ${next ? '' : 'disabled'}>${next ? next.t.toFixed(2) + ' ' + esc(next.kind) : 'no later event'} ${svgI('right', 12)}</button></div>`;
  }
  // the rule that fired and the values it compared (ADR-0014): the reason, then each value
  const decisionRows = (d) => `<div class="decision" data-rule="${esc(d.rule)}"><div class="why"><span class="faint">${esc(d.rule)}</span> ${esc(d.reason)}</div>`
    + Object.entries(d.values).map(([k, v]) => kv(esc(k), valText(v), '', v == null ? 'na' : '')).join('') + '</div>';
  // the robot's record of an anomaly (RFC-0019): what, how bad, who said so, the summary, how far past its limit and for how long, the values compared
  const anomalyRows = (a) => `<div class="anomaly" data-anomaly="${esc(a.anomaly ?? '')}" data-severity="${esc(a.severity ?? '')}"><div class="why">${esc(a.summary ?? '')}</div>`
    + kv('Anomaly', esc(a.anomaly ?? '—')) + kv('Severity', a.severity ? badge('severity', a.severity) : '—')
    + kv('Source', esc([a.source, a.module, a.detector].filter(Boolean).join(' · ') || '—'))
    + (a.margin != null ? kv('Margin', fx(a.margin, 3), esc(a.values?.margin_unit || 'm')) : '') + (a.duration_s ? kv('Duration', fx(a.duration_s, 2), 's') : '')
    + Object.entries(a.values || {}).filter(([k]) => k !== 'margin_unit').map(([k, v]) => kv(esc(k), valText(v))).join('') + '</div>';
  // the values of the robot's signals at the playhead (ADR-0013), one row each, in the left panel's order (a joint in Body,
  // the IMU in Senses, then the rest)
  function signalsSection(sg) {
    const rank = Object.fromEntries(T.order.map((id, i) => [id, i]));
    const rows = [...(M.run.signals || [])].sort((a, b) => (rank['signals.' + a.name] ?? 1e9) - (rank['signals.' + b.name] ?? 1e9)).map((d) => {
      const v = sg?.values[d.name];
      return v == null ? kv(esc(d.name), 'none', '', 'na') : kv(esc(d.name), typeof v === 'number' ? fx(v, Number.isInteger(v) ? 0 : 2) : esc(v), esc(d.unit || ''));
    }).join('');
    return isec('g', 'Signals', '', rows || kv('Signals', 'none yet', '', 'na'), sg ? `<span class="fchip">sample ${sg.i + 1} of ${sg.n} · ${fx(sg.t, 2)} s</span>` : '');
  }

  function renderInsp() {
    const el = $('inspBody');
    $('tabMoment').setAttribute('aria-selected', M.tab === 'moment'); $('tabSel').setAttribute('aria-selected', M.tab === 'sel');
    $('tabExplore').setAttribute('aria-selected', M.tab === 'explore'); $('tabDecided').setAttribute('aria-selected', M.tab === 'decided');
    el.hidden = M.tab === 'explore'; $('explore').hidden = M.tab !== 'explore';
    if (M.tab === 'explore') { explore?.follow(); return; }
    momentJson = null;               // drawn below for this run and moment only: never the last run's
    if (!M.run || (!hasTicks() && !hasSignals())) { el.innerHTML = `<div class="empty">${M.run ? 'The run has no ticks yet.' : 'No run open.'}</div>`; return; }
    if (M.tab === 'decided') {         // rebuilt on a live event or, with a selection, on a time step: a focused row keeps the focus (else Space plays)
      const rows = () => [...el.querySelectorAll('[tabindex="0"]')], at = el.contains(document.activeElement) ? rows().indexOf(document.activeElement) : -1;
      el.innerHTML = decidedHtml(); paintDecidedNow();
      if (at >= 0) rows()[at]?.focus({ preventScroll: true });
      return;
    }
    if (M.tab === 'moment' && !hasTicks()) {
      const sg = sigMoment(), ev = lastEvent();
      momentJson = { t: M.t, sample: sg ? sg.i : null, signals: sg ? sg.values : null, last_event: ev };
      el.innerHTML = isec('m', 'Moment', '', kv('Time', fx(M.t, 2), 's') + kv('Sample', sg ? `${sg.i + 1} of ${sg.n}` : 'none yet', '', sg ? '' : 'na'), MOMENT_ACTS)
        + signalsSection(sg) + eventSections(ev);
    } else if (M.tab === 'moment') {
      const m = moment(), map = M.frame === 'map', ev = m.ev, sg = hasSignals() ? sigMoment() : null;
      const pose = (p) => kv('x', fx(p[0]), 'm') + kv('y', fx(p[1]), 'm') + kv('Yaw', fx(deg(p[2]), 1), '°');
      momentJson = { t: m.t, tick: m.tick, frame: M.frame, belief: (map ? m.bm : m.bw).map(f3), truth: m.tr && !map ? m.tr.map(f3) : null, distance: f3(m.dist), heading_error_deg: f3(m.herr), cmd: m.cmd, last_event: ev, ...(sg && { signals: sg.values }) };
      el.innerHTML =
        isec('m', 'Moment', '', kv('Time', fx(M.t, 2), 's') + kv('Tick', `${m.tick + 1} of ${m.n}`) + kv('Map epoch from', fx(m.epoch, 2), 's') + problemsNow(), MOMENT_ACTS)
        + foundSection(m)
        + isec('b', 'Belief', 'var(--data-belief)', pose(map ? m.bm : m.bw), `<span class="fchip">${map ? 'map' : 'world'}</span>`)
        + isec('t', 'Truth', 'var(--data-truth)', map ? kv('Truth', 'hidden in the map frame', '', 'na') : m.tr ? pose(m.tr) : kv('Truth', stream('truth.pose')?.missing ? 'none in this run' : 'none at this tick', '', 'na'), '<span class="fchip">world</span>')
        + isec('e', 'Error', '', (map ? kv('Belief to truth', 'world frame only', '', 'na derived') : m.dist != null ? kv('Belief to truth', fx(m.dist), 'm', 'derived') + kv('Heading error', fx(m.herr, 1), '°', 'derived') : kv('Belief to truth', 'no truth', '', 'na derived')) + nearestObstacle(m))
        + tightestSection()
        + isec('c', 'Command', '', kv('Forward', fx(m.cmd?.[0]), 'm/s') + kv('Turn', fx(m.cmd?.[1]), 'rad/s'))
        + (isRangeRobot(M.run.streams)
          ? isec('d', 'Range', '', m.depthTick < 0 ? kv('Range', 'no frame yet', '', 'na') : kv('Frame tick', `${m.depthTick + 1} of ${m.n}`) + kv('Return', m.cnt.o ? 'a hit point ahead' : 'nothing in range', '', m.cnt.o ? '' : 'na'))
          : isec('d', 'Depth frame', '', m.depthTick < 0 ? kv('Depth', 'no frame yet', '', 'na') : kv('Frame tick', `${m.depthTick + 1} of ${m.n}`) + kv('Floor returns', String(m.cnt.f)) + kv('Obstacle returns', String(m.cnt.o)) + kv('Overhead returns', String(m.cnt.v)) + kv('Below the floor', String(m.cnt.b)))
          + isec('r', 'Raw depth frame', '', rawSection()))
        + isec('w', 'Plan and map', '', (m.plan ? kv('Plan', `${m.plan.k} of ${m.plan.n}`) + kv('Plan made at', fx(m.plan.t, 2), 's') : kv('Plan', 'none yet', '', 'na')) + (m.world ? kv('Map', `${m.world.k} of ${m.world.n}`) + kv('Map made at', fx(m.world.t, 2), 's') : kv('Map', 'none yet', '', 'na')))
        + (hasSignals() ? signalsSection(sg) : '')
        + eventSections(ev);
    } else {
      const d = M.sel ? adapter.describe(M.sel) : null;
      if (!d) el.innerHTML = `<div class="empty">${svgI('crosshair', 20)}<br>Nothing picked.<br>${signalsOnly() ? 'This run has no pose to pick: click a chart to move the playhead.' : 'Click a point in the view: a depth return, a robot or a map cell.'}</div>`;
      else {
        const sty = styleOf(d.stream), id = d.stream;
        el.innerHTML = isec('s', esc(cap(d.detail || d.kind)), sty.c, kv('x', fx(d.p[0]), 'm') + kv('y', fx(d.p[1]), 'm') + kv('Height z', fx(d.height), 'm')
          + (d.yaw != null ? kv('Yaw', fx(deg(d.yaw), 1), '°') : '') + (d.res ? kv('Cell size', fx(d.res, 4), 'm') : '') + kv('Frame tick', `${d.tick + 1} of ${M.run.ticks}`) + kv('Time', fx(d.t, 2), 's')
          + (d.rows || []).map(([k, v]) => kv(esc(k), v == null ? '—' : esc(valPlain(v)), '', v == null ? 'na' : '')).join(''), `<span class="fchip">${esc(d.frame)}</span>`)
          + `<div class="evnav" style="padding-top:8px"><button id="toRow" data-stream="${esc(id)}" title="${esc(id)}">${svgI('chev', 12)} Select the stream</button></div>`;
      }
    }
    bindSecs(el);
    const rcv = $('rawcv'), rf = rcv && raw.fr;
    if (rcv && rf) paintRaw(rcv, rf);
    el.querySelectorAll('.cp').forEach((b) => (b.onclick = (e) => { e.stopPropagation(); try { navigator.clipboard.writeText(b.dataset.copy.trim()).catch(() => {}); } catch (_) { /* no clipboard here */ } b.style.color = 'var(--status-ok)'; setTimeout(() => (b.style.color = ''), 600); }));
    el.querySelectorAll('[data-seek]').forEach((b) => (b.onclick = () => b.dataset.seek !== '' && setTime(+b.dataset.seek)));
    const jb = el.querySelector('[data-json]');
    if (jb) jb.onclick = (e) => { e.stopPropagation(); try { navigator.clipboard.writeText(JSON.stringify(momentJson, null, 1)).catch(() => {}); } catch (_) { /* no clipboard here */ } jb.textContent = 'copied'; setTimeout(() => (jb.textContent = 'copy JSON'), 800); };
    const lb = el.querySelector('[data-link]');
    if (lb) lb.onclick = async (e) => { e.stopPropagation(); lb.textContent = (await copyText(momentLink())) ? 'copied' : 'not copied'; setTimeout(() => (lb.textContent = 'copy link'), 800); };
    const tr = $('toRow');
    if (tr) tr.onclick = () => { selectNode(tr.dataset.stream); };
  }
  function selectNode(id) {
    if (!T.nodes[id]) return;
    M.selNode = id;
    for (const p of T.parents[id]) M.open[p] = true;
    renderTree(); renderProps(); renderLanesSel();
  }

  // ---- rendering: top bar, viewport chrome, legend, status ----------------------------------------------
  function renderChrome() {
    // the chrome follows the run that is open: on the scenes page (M.runId null) M.run is only the last one opened
    const r = M.runId ? M.run : null, sc = r && M.index?.scenes.find((s) => s.id === M.sceneId), live = r?.status === 'live';
    if (!r) TM.close();
    $('sceneName').textContent = sc ? sc.id : '—';
    $('runName').textContent = r ? runLabel(r.id) : 'choose a run';
    $('runBtn').title = r ? r.id : '';
    $('runVerdict').innerHTML = r ? runBadge(r) : '';
    if (app.classList.contains('scenes')) $('scenes-link').setAttribute('aria-current', 'page'); else $('scenes-link').removeAttribute('aria-current');
    $('layoutSeg').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.view === M.view));
    $('frameSeg').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.frame === M.frame));
    $('beliefBtn').setAttribute('aria-pressed', M.belief || M.frame === 'map'); $('beliefBtn').disabled = M.frame === 'map';
    $('runinfo').innerHTML = r ? `<b>${esc(r.robot.name)}</b> · ${esc(r.kind)} · <span class="num">${(r.t1 - r.t0).toFixed(1)} s</span> · ${r.ticks || !r.samples ? `<span class="num">${r.ticks}</span> ticks` : ''}${r.ticks && r.samples ? ' · ' : ''}${r.samples ? `<span class="num">${r.samples}</span> samples` : ''}` : 'no run open';
    $('runinfo').title = $('runinfo').textContent;      // the chip shortens with an ellipsis in a narrow bar; the whole text stays in the tooltip. The verdict is not in it: the Run button beside it shows it
    app.classList.toggle('signals-only', signalsOnly());
    app.classList.toggle('signals-over', signalsAlso() && M.sigs);
    $('sigBtn').hidden = !signalsAlso();
    $('sigBtn').setAttribute('aria-pressed', String(signalsAlso() && M.sigs));
    // a phone's header leaves the title room for the frame and the view's first word ("World · Three", "World · Top"): the rest of the note is dropped there
    const [name, ...note] = (signalsShown() ? 'Signals · time series, click or drag to seek' : VIEW_NOTE[M.view] || M.view).split(' · '), [word, ...more] = name.split(' ');
    const tail = [more.join(' '), ...note].filter(Boolean).join(' · ');
    $('vt').innerHTML = (signalsShown() ? `<b>${word}</b>` : `<b>${frameName()}</b> · ${word}`) + (tail ? `<span class="vnote">${more.length ? ' ' : ' · '}${tail}</span>` : '');
    $('st-run').textContent = r ? `${M.sceneId} / ${r.id}` : 'no run open';
    $('st-live').textContent = live ? (M.follow ? 'live · following' : 'live') : r ? `${r.status} · ${endWord(r)}` : '';
    $('st-live').className = live ? 'live' : '';
    $('gizmo').style.display = M.ov.gizmo && M.view !== 'three' && !EYE_VIEWS.includes(M.view) ? '' : 'none';
    $('layoutSeg').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.view === M.view));
    paintLinks();
    $('legend').style.display = M.ov.legend ? '' : 'none';
    $('themeBtn').innerHTML = svgI(M.theme === 'dark' ? 'sun' : 'moon', 14);
    $('themeBtn').title = M.theme === 'dark' ? 'Switch to the light theme' : 'Switch to the dark theme';
    renderLegend(); updateGizmo(); updateScale(); renderExport();
  }
  function legendHtml() {
    if (!M.run) return '';
    const w = M.frame === 'world', sh = (id) => shown(id), sem = (id) => !!adapter.semantic && sh(id), sp = problemSpans(M.run.events || []);
    const L = [['Belief', 'data-belief', sh('belief.pose') || sh('belief.track')], ['Truth', 'data-truth', w && (sh('truth.pose') || sh('truth.track'))], ['Plan', 'data-plan', sh('plan.path'), 1],
      ['Floor', 'data-floor', sh('sensors.depth.floor')], ['Obstacle', 'data-depth-obstacle', sh('sensors.depth.obstacle')], ['Overhead', 'data-depth-overhead', sh('sensors.depth.overhead')], ['Below floor', 'data-depth-below', sh('sensors.depth.below')],
      ['Memory', 'data-obstacle', sh('world.obstacles')], ['Drop', 'data-drop', sh('world.drops')], ['Gap near the plan', 'data-gap', sh('world.gaps')], ['Occupied', 'data-occupied', sh('world.grid')], ['Hazard', 'data-hazard', w && sh('scene.hazards')],
      // the semantic map (ADR-0019): its colours are tokens that do not change with the theme; a faint key is an object not yet confirmed
      ['Object', 'data-object', sem('semantic.objects')], ['Object, not yet', 'data-object', sem('semantic.objects'), 0, 1], ['Landmark', 'data-landmark', sem('semantic.objects')],
      ['Field of view', 'data-wedge', sem('semantic.sighting')], ['Detection', 'data-seen', sem('semantic.sighting')],
      ['Area', 'data-area', sem('semantic.areas'), true],
      // the marks the problems draw in the world frame (the truth's): a cross where a part touched, a ring of the alert's distance round the body
      ['Error (belief to truth)', 'scene-rel', w && sh('rel.belief_truth'), true],
      ['Contact', 'data-contact', w && sh('anomalies') && sp.some((x) => x.kind === 'contact'), 'x'],
      ['Alert distance', 'data-ring', w && sh('anomalies') && sp.some((x) => x.kind === 'alert' && x.r > 0), 'ring'],
      // what the analysis found (the replay's stage 4): a hollow square, in its severity's colour on the map, so the key is the shape alone
      ['Found by the analysis', 'text-2', sh('anomalies') && (M.run.found || []).some((a) => a.where?.belief || (w && a.where?.truth)), 'sq'],
      ['Tightest point', 'text-1', w && sh('anomalies') && (M.run.tight?.tightest?.truth || []).slice(0, 2).filter(Number.isFinite).length === 2, 'tg']];
    const shape = (ln) => (['x', 'ring', 'sq', 'tg'].includes(ln) ? ln : ln ? 'ln' : '');
    return L.filter((x) => x[2]).map(([n, c, , ln, faint]) => `<span><i class="${shape(ln)}" style="--c:var(--${c});background:var(--${c})${faint ? ';opacity:.4' : ''}"></i>${n}</span>`).join('');
  }
  const renderLegend = () => { $('legend').innerHTML = legendHtml(); };
  // where the legend is hidden (narrow windows) the overlays popover carries the colour keys
  const legendHidden = () => matchMedia('(max-width: 1099px)').matches;
  // a scale bar the length of 1 m on the screen (a nicer length when zooming makes 1 m too long or too short)
  const SCALE_M = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20];
  function updateScale() {
    const el = $('scale'), ppm = M.run && hasTicks() ? adapter.scale?.() : null;
    el.hidden = !(ppm > 0);
    if (el.hidden) return;
    const L = ppm >= 30 && ppm <= 220 ? 1 : [...SCALE_M].reverse().find((m) => m * ppm <= 160) || SCALE_M[0];
    el.dataset.m = L; el.dataset.px = (L * ppm).toFixed(2);
    el.innerHTML = `<i style="width:${(L * ppm).toFixed(1)}px"></i><span>${L} m</span>`;
  }
  const fit = () => { adapter.fit(); updateScale(); };
  function updateGizmo() {
    const g = $('gizmo');
    if (!M.run || !hasTicks() || M.view === 'three') return;
    const a = M.view === '3d' ? adapter.gizmo?.() : AXES[M.view];
    if (!a) { g.innerHTML = ''; return; }
    const R = 20, C = 28, items = ['x', 'y', 'z'].map((k) => ({ k, v: a[k] })).sort((p, q) => p.v[2] - q.v[2]);
    g.innerHTML = '<circle cx="28" cy="28" r="26" fill="var(--hairline-1)" stroke="var(--hairline-2)"/>' + items.map(({ k, v }) => {
      const x = C + v[0] * R, y = C - v[1] * R, flat = Math.hypot(v[0], v[1]) < 0.2, col = `var(--axis-${k})`;
      return (flat ? '' : `<line x1="${C}" y1="${C}" x2="${x}" y2="${y}" stroke="${col}" stroke-width="2"/>`)
        + `<circle cx="${flat ? C : x}" cy="${flat ? C : y}" r="${flat ? 4 : 6}" fill="${col}"/>` + (flat ? '' : `<text x="${x}" y="${y + 3.2}" text-anchor="middle" font-size="8" font-family="var(--font-mono)" fill="var(--surface-0)" font-weight="700">${k.toUpperCase()}</text>`);
    }).join('');
  }

  // ---- rendering: the timeline --------------------------------------------------------------------------
  const span = () => {
    const r = M.run, pad = Math.max(0.05, 0.012 * (r.t1 - r.t0));
    return [r.t0 - pad, r.t1 + pad];
  };
  const pct = (t) => { const [a, b] = span(); return ((t - a) / (b - a)) * 100; };
  const tFromX = (x) => { const r = $('overlay').getBoundingClientRect(), [a, b] = span(); return clamp(a + clamp((x - r.left) / r.width, 0, 1) * (b - a), M.run.t0, M.run.t1); };
  const NICE = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300, 600];
  const MINOR = { 0.1: 0.02, 0.2: 0.05, 0.5: 0.1, 1: 0.2, 2: 0.5, 5: 1, 10: 2, 20: 5, 30: 5, 60: 10, 120: 20, 300: 60, 600: 120 };

  function renderRuler() {
    if (!M.run) return;
    const [a, b] = span(), w = $('overlay').clientWidth || 800, pps = w / (b - a), step = NICE.find((s) => s * pps >= 70) || 600, minor = MINOR[step];
    let h = '';
    const each = (st, k) => { for (let t = Math.ceil(a / st - 1e-9) * st; t <= b + 1e-9; t += st) k(+t.toFixed(4)); };
    each(minor, (t) => { if (Math.abs(t / step - Math.round(t / step)) > 1e-6) h += `<span class="t min" style="left:${pct(t)}%"></span>`; });
    each(step, (t) => { h += `<span class="t maj" style="left:${pct(t)}%"></span><span class="lb" style="left:${pct(t)}%">${+t.toFixed(2)}</span>`; });
    const ds = dataSpan();
    if (ds) h += `<span class="data" style="left:${pct(ds[0])}%;width:${pct(ds[1]) - pct(ds[0])}%" title="Recorded ${hasTicks() ? 'ticks' : 'samples'} ${ds[0].toFixed(2)} – ${ds[1].toFixed(2)} s"></span>`;
    $('ruler').innerHTML = h;
    if (ds) $('rbar').style.cssText = `left:${pct(ds[0])}%;width:${pct(ds[1]) - pct(ds[0])}%`;
  }
  function renderMarkers() {
    if (!M.run) return;
    $('mlane').innerHTML = M.run.events.map((e, i) => (M.kinds[e.kind] === false ? '' : `<span class="mk ${isStop(e.kind) ? 'stop' : ''}" style="left:${pct(e.t)}%;color:${kindColor(e.kind)}" data-ev="${i}" data-kind="${esc(e.kind)}" aria-label="${esc(e.kind)} at ${e.t.toFixed(2)} s"><i style="background:${isStop(e.kind) ? 'none' : kindColor(e.kind)}"></i></span>`)).join('');
    const n = M.run.events.filter((e) => M.kinds[e.kind] !== false).length;
    $('kindsN').textContent = n;
    const al = anomalyEvents();
    $('alane').hidden = $('alabel').hidden = !al.length;
    // an alarm carries its status glyph (never colour alone) and says its severity and its status to a screen reader; it is placed, said and sought at the
    // moment it is about (aboutT), as the problems lane and the map draw it
    $('alane').innerHTML = al.map(([e, i]) => { const a = e.anomaly, st = statusOf('severity', a.severity); return `<span class="mk al ${SEVERITY.includes(a.severity) ? a.severity : 'info'} ${a.source === 'harness' ? 'harness' : 'robot'}" style="left:${pct(aboutT(e))}%" data-ev="${i}" role="img" aria-label="${esc(`${a.severity ?? 'info'} alarm, ${label(st)}: ${a.anomaly ?? e.kind} at ${aboutT(e).toFixed(2)} s`)}"><i></i><b class="g" aria-hidden="true">${glyph(st)}</b></span>`; }).join('');
    // an alarm's exit record (a proximity alert writes its enter and its exit) ends an alarm already counted (STABILIZE-E, E1c)
    $('alarmsN').textContent = al.filter(([e]) => e.anomaly.values?.phase !== 'exit').length;
    renderFound(); renderProblems(); renderClearance();
  }
  // the found lane: a mark per anomaly the analysis found, at its start (a bar to its end when it lasted), hollow so it is not taken for an alarm the run
  // recorded; with nothing found it says how many detectors ran, and with no answer it says why
  function renderFound() {
    const f = M.found, lane = $('flane');
    lane.hidden = $('flabel').hidden = !f;
    $('detN').textContent = f?.chosen ? f.chosen.length : '–';
    lane.classList.remove('na', 'none'); lane.removeAttribute('title');
    if (!f) { lane.innerHTML = ''; return; }
    const list = f.available ? f.found || [] : [];
    $('foundN').textContent = list.length;
    if (!f.available) { lane.classList.add('na'); lane.title = `Found anomalies not available: ${plainWhy(f.why)}`; lane.innerHTML = `<span class="fd-na">Not available: ${esc(plainWhy(f.why))}</span>`; return; }
    const skipped = Object.entries(f.not_applied || {});
    lane.title = `What the analysis found (RFC-0019): ${(f.ran || []).length} detectors ran (${(f.ran || []).join(', ')})`
      + (skipped.length ? `; not applied: ${skipped.map(([d]) => d).join(', ')}, ${f.why_no_layout || skipped[0][1]}` : '');
    if (!list.length) { lane.classList.add('none'); lane.innerHTML = `<span class="fd-na">Nothing found by ${(f.ran || []).length} detectors${skipped.length ? `; ${skipped.length} not applied` : ''}</span>`; return; }
    lane.innerHTML = list.map((a, k) => {
      const sev = SEVERITY.includes(a.severity) ? a.severity : 'info', st = statusOf('severity', sev), bar = a.t_end > a.t ? `<span class="fd-span ${sev}" style="left:${pct(a.t)}%;width:${pct(a.t_end) - pct(a.t)}%"></span>` : '';
      return `${bar}<span class="mk fd ${sev}" style="left:${pct(a.t)}%" data-fd="${k}" role="button" tabindex="0" aria-label="${esc(`${sev} anomaly found by the analysis, ${label(st)}: ${a.anomaly} at ${a.t.toFixed(2)} s`)}"><i></i><b class="g" aria-hidden="true">${glyph(st)}</b></span>`;
    }).join('');
  }
  // the found anomalies in force at the tick the Moment tab shows: from its start to its end, each with the detector and version that found it
  const foundAt = (t) => (M.found?.available ? (M.found.found || []).filter((a) => a.t - 6e-4 <= t && t <= a.t_end + 6e-4) : []);
  const foundSection = (m) => { const at = foundAt(m.t); return at.length ? isec('f', `Found by the analysis`, '', at.map((a) => anomalyRows(a) + kv('Found by', esc(`${a.detector} version ${a.version}`)) + kv('From', fx(a.t, 2), 's') + kv('To', fx(a.t_end, 2), 's')).join('')) : ''; };
  // the problems lane (the replay's stage 2): a bar per contact and per proximity alert, from its enter to its exit (an enter with no exit, to the run's end), and a status
  // that is never colour alone: the glyph in the bar, the word in its label. A contact is an error and an alert a warning, as the map draws them.
  const PROBLEM_STATUS = { contact: 'error', alert: 'warn' };
  function renderProblems() {
    const sp = problemSpans(M.run.events), end = M.run.t1;
    // a record from before contact and alert events (its verdict has only its words): an absent bar is not an absent touch, so the lane says so (STABILIZE-D, D4)
    const ev = (M.run.events || []).find((e) => e.kind === 'evaluated'), older = !!ev && !('pass' in (ev.evaluated || {}));
    if (!sp.length && older) {
      $('plane').hidden = $('plabel').hidden = false;
      $('plane').innerHTML = `<span class="pnote">Touches and alerts not recorded: this run predates their events. Its verdict: ${esc(ev.text || 'none')}</span>`;
      $('problemsN').textContent = '?';
      return;
    }
    $('plane').hidden = $('plabel').hidden = !sp.length;
    $('plane').innerHTML = sp.map((s) => {
      const st = PROBLEM_STATUS[s.kind], to = s.to ?? end, what = s.kind === 'contact' ? `contact, ${s.part ?? 'a part'} on ${s.obstacle ?? 'an obstacle'}` : `proximity alert, ${s.obstacle ?? 'an obstacle'}`;
      return `<span class="pb ${s.kind}" style="left:${pct(s.from)}%;width:${Math.max(0, pct(to) - pct(s.from))}%" data-from="${s.from}" role="button" tabindex="0" `
        + `aria-label="${esc(`${label(st)}: ${what}, from ${s.from.toFixed(2)} s to ${s.to == null ? 'the end of the run' : s.to.toFixed(2) + ' s'}`)}"><b class="g" aria-hidden="true">${glyph(st)}</b></span>`;
    }).join('');
    $('problemsN').textContent = sp.length;
  }
  // the clearance lane (the replay's stage 3, clearance.js): the ground truth's clearance to the nearest obstacle as a line over time, the distance the run alerted at and the robot's
  // radius as lines of their own, each with its word, and the run's minimum as a button that seeks there. One SVG in percent of the lane's width (x is the time as the other lanes
  // place it, and it needs no redraw on a resize; y is in pixels of the lane, CL_H, so the lines stay a pixel thick). A run the route has no layout or truth for keeps the lane,
  // with the route's reason.
  const CL_H = 56, CL_TOP = 5, CL_BOT = 5;
  function renderClearance() {
    const c = M.clr, lane = $('clane'), na = !!c && !c.available;
    lane.hidden = $('clabel').hidden = !c;
    lane.classList.toggle('na', na); $('clabel').classList.toggle('na', na);
    lane.removeAttribute('title');
    if (!c) { lane.innerHTML = ''; return; }
    if (na) { const why = plainWhy(c.why); lane.title = `Clearance not available: ${why}`; lane.innerHTML = `<span class="cl-na">Clearance not available: <span class="cl-why">${esc(why)}</span></span>`; return; }
    const { top, cut } = scaleOf(c), yOf = (v) => CL_H - CL_BOT - (Math.min(Math.max(v, 0), top) / top) * (CL_H - CL_TOP - CL_BOT);
    const refs = [['alert', c.alert_m, 'warn'], ['radius', c.radius_m, 'error']].filter(([, v]) => typeof v === 'number');
    const k = lowest(c), name = (i) => c.obstacles[c.obstacle[i]] ?? 'an obstacle';
    // a stretch above the scale's top is not a value the run had: it is drawn dotted along the top ("above"), never as a flat line at the top's value
    const over = (i) => c.clearance_m[i] > top;
    const poly = (a, b, cls) => { const p = []; for (let i = a; i < b; i++) p.push(`${pct(c.t[i]).toFixed(3)},${yOf(c.clearance_m[i]).toFixed(2)}`); return `<polyline class="${cls}" points="${(b - a === 1 ? [p[0], p[0]] : p).join(' ')}"/>`; };
    const join = (i) => `<polyline class="cl-join" points="${pct(c.t[i - 1]).toFixed(3)},${yOf(c.clearance_m[i - 1]).toFixed(2)} ${pct(c.t[i]).toFixed(3)},${yOf(c.clearance_m[i]).toFixed(2)}"/>`;
    const line = (a, b) => { let s = '', from = a; for (let i = a + 1; i <= b; i++) if (i === b || over(i) !== over(from)) { s += poly(from, i, over(from) ? 'cl-line over' : 'cl-line') + (i < b ? join(i) : ''); from = i; } return s; };
    lane.title = `Clearance of the ground truth to the nearest obstacle, read against ${(c.source?.layout || []).join(', ') || 'the layout'}. Scale 0 to ${top.toFixed(2)} m${cut ? '; clearance above it is drawn dotted along the top' : ''}.`;
    lane.innerHTML = `<svg class="cl-svg" viewBox="0 0 100 ${CL_H}" preserveAspectRatio="none" aria-hidden="true" data-top="${top}" data-cut="${cut}">`
      + refs.map(([w, v]) => `<line class="cl-rl ${w}" data-v="${v}" x1="0" x2="100" y1="${yOf(v).toFixed(2)}" y2="${yOf(v).toFixed(2)}"/>`).join('')
      + segmentsOf(c).map(([a, b]) => line(a, b)).join('') + '</svg><span class="cl-name" aria-hidden="true">Clearance</span>'
      + `<span class="cl-top" aria-hidden="true">${top.toFixed(2)} m${cut ? ', above it dotted' : ''}</span>`
      + refs.map(([w, v, st]) => `<span class="cl-tag ${w}" style="top:${(yOf(v) - 1).toFixed(2)}px" title="${esc(`${w} ${v.toFixed(3)} m: ${c.source?.[w === 'alert' ? 'alert_m' : 'radius_m'] ?? 'unknown source'}`)}"><b aria-hidden="true">${glyph(st)}</b> ${w} ${v.toFixed(3)} m</span>`).join('')
      + (k < 0 ? '' : (() => {
        const text = `min ${c.clearance_m[k].toFixed(3)} m, ${name(k)}, at ${c.t[k].toFixed(2)} s`;
        return `<span class="cmin" role="button" tabindex="0" data-t="${c.t[k]}" data-v="${c.clearance_m[k]}" data-obstacle="${esc(name(k))}" aria-label="${esc(text)}" title="${esc(text)}" style="left:${pct(c.t[k]).toFixed(3)}%;top:${yOf(c.clearance_m[k]).toFixed(2)}px"><i></i><b data-short="min ${c.clearance_m[k].toFixed(3)} m">${esc(text)}</b></span>`;
      })());
    placeMin();
  }
  // the minimum's label beside its marker, on a side with room that covers no other label in the lane (px: it depends on the lane's width, so a resize places it again);
  // where it fits on neither side, above the marker. It is the value alone at every width: the whole label (obstacle and time) covered about 4 s of the line at the
  // minimum, the part of it most looked at (stage 3's open item, 2026-12-07); the obstacle and time stay in its tooltip and name
  function placeMin() {
    const lane = $('clane'), mk = lane.querySelector('.cmin'), b = mk?.querySelector('b');
    if (!b || lane.hidden) return;
    b.style.cssText = '';
    const L = lane.getBoundingClientRect(), m = mk.getBoundingClientRect(), W = L.width, x = m.left + m.width / 2 - L.left, y = m.top + m.height / 2 - L.top;
    const tags = [...lane.querySelectorAll('.cl-tag, .cl-top, .cl-name')].map((t) => t.getBoundingClientRect()).filter((q) => q.width > 0).map((q) => [q.left - L.left, q.right - L.left, q.top - L.top, q.bottom - L.top]);
    const free = (a, z) => a >= 2 && z <= W - 2 && !tags.some(([l, r, t, bt]) => a < r && z > l && y - 7 < bt && y + 7 > t);
    b.textContent = b.dataset.short;
    const w = b.offsetWidth;
    if (free(x + 12, x + 12 + w)) { b.style.left = '18px'; return; }
    if (free(x - 12 - w, x - 12)) { b.style.left = 'auto'; b.style.right = '18px'; return; }
    b.style.top = y - 24 >= 0 ? '-18px' : '18px'; b.style.transform = 'none'; b.style.left = `${Math.min(Math.max(x - w / 2, 2), W - w - 2) - (x - 6)}px`;
  }
  // the events that are anomalies (RFC-0019), with their place in the run's events
  const anomalyEvents = () => M.run.events.flatMap((e, i) => (e.anomaly ? [[e, i]] : []));
  // the lanes under the scrubber (lanes.js): sections that fold, the data inside the bars; the shell says what the run has and what is selected
  const lanes = createLanes({
    wrap: $('lanes'), left: $('lanesL'), right: $('dlanes'), marks: [$('mlane'), $('alane')],
    run: () => M.run, pres: () => M.pres, tree: () => T, sel: () => M.selNode, stream, shown: (id) => shown(id), hasTicks, hasSignals, sig: () => store.sig, fr: () => M.fr, robot: () => M.robot,
    version: () => `${store.ticks}:${store.sig.t.length}`, span, pct, time: () => M.t, events: () => M.run?.events || [], isStop, gaps: () => depthGaps(),
    name: (id) => LANE_NAME[id] || T.nodes[id]?.label || cap(stream(id)?.name || id), icon: svgI, select: (id) => selectNode(id),
  });
  function renderLanes() {
    $('lanes').hidden = !M.rows;
    $('lanesBtn').setAttribute('aria-pressed', M.rows);
    if (!M.run || !M.rows) { lanes.clear(); return; }
    lanes.render();
  }
  // where the run has ticks but no depth frames: between the depth spans (the presence of floor, obstacle and
  // overhead returns, merged), inside the span of the ticks
  function depthGaps() {
    if (!hasTicks()) return [];
    const sp = ['floor', 'obstacle', 'overhead'].flatMap((k) => M.pres?.streams?.['sensors.depth.' + k]?.spans || []).sort((a, b) => a[0] - b[0]), merged = [];
    for (const [a, b] of sp) { const l = merged[merged.length - 1]; if (l && a <= l[1]) l[1] = Math.max(l[1], b); else merged.push([a, b]); }
    const [t0, t1] = tickSpan();
    return merged.slice(1).map((m, i) => [merged[i][1], m[0]]).filter(([a, b]) => a >= t0 && b <= t1 && b > a);
  }
  function renderLanesSel() { renderLanes(); renderBand(); renderSignals(); }
  function renderBand() {
    document.querySelectorAll('.wband').forEach((b) => b.remove());
    const id = M.selNode, s = stream(id);
    if (!M.run || !hasTicks() || !s || s.missing || cfg(id).mode !== 'window' || !s.time_modes?.includes('window')) return;
    const w = cfg(id).n, b = document.createElement('div');
    b.className = 'wband'; b.style.left = pct(M.t - w) + '%'; b.style.width = (pct(M.t) - pct(M.t - w)) + '%'; b.title = `${cap(s.name)}: the last ${w.toFixed(1)} s`;
    $('overlay').appendChild(b);
  }
  function renderTransport() {
    $('playBtn').innerHTML = svgI(M.play.on ? 'pause' : 'play', 12);
    $('playBtn').title = M.play.on ? 'Pause (Space)' : 'Play (Space)';
    $('speedBtn').firstChild.textContent = M.play.speed + '×';
    $('loopBtn').setAttribute('aria-pressed', M.play.loop);
  }
  function renderTimeline() { renderRuler(); renderMarkers(); renderLanes(); renderBand(); syncTime(); renderTransport(); }

  // While the run plays, the work that only follows the playhead (the event under it in the lanes, the inspector) runs at most every HEAVY_MS: a frame of playback
  // asks for it all and it was most of the main thread's time (the Eye view, 46 to 100 % busy). Paused or stopped, every call does it. Counted, for a test.
  const HEAVY_MS = 125, work = { syncs: 0, heavy: 0 };
  let heavyAt = -Infinity;
  function syncTime() {
    if (!M.run) return;
    work.syncs++;
    const now = performance.now(), heavy = !M.play.on || now - heavyAt >= HEAVY_MS;
    if (heavy) { heavyAt = now; work.heavy++; }
    const ph = $('ph'), at = pct(M.t); ph.style.left = at + '%'; ph.firstChild.textContent = M.t.toFixed(2) + ' s';
    if (M.rows && heavy) lanes.syncTime();
    // the time label is centred on the playhead but kept inside the strip, by its measured width
    const head = ph.firstChild, hw = head.offsetWidth, sw = $('overlay').clientWidth, x = (at / 100) * sw;
    head.style.transform = 'none';
    head.style.left = clamp(x - hw / 2, 0, Math.max(0, sw - hw)) - x + 'px';
    const ti = $('tin'), ki = $('kin');
    if (document.activeElement !== ti) ti.value = M.t.toFixed(2);
    const bySample = !hasTicks() && hasSignals();
    $('tfK').firstElementChild.textContent = bySample ? 'sample' : 'tick';
    if (document.activeElement !== ki) ki.value = hasTicks() ? M.i + 1 : bySample ? Math.max(0, sampleIdx(M.t) + 1) : 0;
    $('kn').textContent = 'of ' + (hasTicks() ? M.run.ticks : bySample ? sampleN() : 0);
    renderBand();
    paintAngles(); paintDecidedNow(); paintLinks();
    if (M.tab === 'explore') explore?.pose();
    if (heavy && (M.tab === 'moment' || M.sel)) scheduleInsp();
  }
  // the inspector follows the time at most once a frame; a script call flushes it before it says it is ready
  let inspDirty = false, inspRaf = false;
  function flushInsp() { if (inspDirty) { inspDirty = false; renderInsp(); } }
  function scheduleInsp() {
    inspDirty = true;
    if (!inspRaf) { inspRaf = true; requestAnimationFrame(() => { inspRaf = false; flushInsp(); }); }
  }

  // ---- the whole thing ------------------------------------------------------------------------------
  function refresh() {
    renderTree(); renderProps(); renderInsp(); renderChrome(); renderLanes(); renderSignals();
    if (hasTicks()) adapter.draw();
  }
  function renderAll() {
    renderTree(); renderProps(); renderInsp(); renderChrome(); renderTimeline(); renderSignals(); writeHash();
    if (hasTicks()) adapter.draw();
  }
  // the Signals view takes the viewport of a run that has signals and no pose (ADR-0013); a run with a pose keeps its views
  function renderSignals() {
    const on = signalsShown();
    $('sigview').hidden = !on;
    if (!on) return;
    const ids = T.order.filter((id) => id.startsWith('signals.') && T.nodes[id].leaf && shown(id));
    sigView.render({ run: M.run, sig: store.sig, ids, selected: M.selNode, t: M.t });
  }
  // the evidence link (evidence.js) to the playhead; a run with a pose is linked on the 3D view, which is the camera `focus` moves
  function momentLink({ focus = 'robot' } = {}) {
    if (!M.run || !M.runId || !M.sceneId) return null;                // the scenes page keeps the last run in M.run, but no run is open
    const framed = hasTicks() && knownViews().includes('3d');
    return buildLink({ loc: location, scene: M.sceneId, run: M.runId, view: framed && focus === 'robot' ? '3d' : M.view, t: M.t, focus: framed ? focus : null });
  }
  // `focus=robot`: the 3D camera frames the robot at the playhead, and the run stays paused where the link put it
  function focusOn(what) {
    if (what !== 'robot' || !M.run || !hasTicks()) return false;
    play(false);
    return !!adapter.focusRobot?.();
  }
  function writeHash() {
    history.replaceState(history.state, '', M.runId ? '#' + new URLSearchParams({ scene: M.sceneId, run: M.runId, view: M.view, frame: M.frame }) : '#scenes');
  }

  // ---- theme (D1): dark by default, follows the system, a switch overrides and is remembered -------------
  const mq = matchMedia('(prefers-color-scheme: light)');
  const stored = () => { try { return localStorage.getItem('rl.theme') || localStorage.getItem('miniview.theme'); } catch (_) { return null; } };
  function applyTheme(name, remember) {
    M.theme = name === 'light' ? 'light' : 'dark';
    document.documentElement.dataset.theme = M.theme;
    if (remember) { try { localStorage.setItem('rl.theme', M.theme); localStorage.setItem('miniview.theme', M.theme); } catch (_) { /* private mode */ } }
    adapter.theme(palette());
    renderChrome();
    if (hasTicks()) adapter.draw();
    if (M.run) { renderTree(); renderProps(); renderLanes(); renderSignals(); scheduleInsp(); }      // the signals' colours and the inspector's raw depth frame (a canvas) follow the theme
  }
  mq.addEventListener?.('change', () => { if (!stored()) applyTheme(mq.matches ? 'light' : 'dark'); });

  // ---- the script API (CONTRACT.md): every call clears __ready, does its work, sets it once drawn --------
  const begin = () => { busy++; window.__ready = false; };
  const end = () => { busy--; if (busy <= 0) { busy = 0; window.__ready = true; } };
  const call = (fn) => async (...a) => {
    begin();
    try {
      const out = await fn(...a);
      if (M.run && hasTicks()) await adapter.settled();
      else await new Promise((r) => requestAnimationFrame(() => r()));
      flushInsp();
      return out;
    } finally { end(); }
  };
  const api = {
    load: (scene, run) => openRun(scene, run),
    scenes: () => scenesPage(),
    setTime: async (t, sync = false) => { if (M.run) await store.ensure(+t); return setTime(t, sync); },
    // the next (dir > 0) or previous event mark, of one kind or any; resolves with the time after the jump (it stays when there is no mark)
    jump: async (dir, kind) => { if (M.run) stepEvent(dir, kind); return M.t; },
    // the 3D camera on what is named (only 'robot' now): true when it moved, false for another value or a run with no pose
    focus: async (what) => focusOn(what),
    setView, setFrame, setVisible, setTimeMode, setRelation, setViewVisible, setBelief,
    // an overlay on or off: coords, gizmo, legend, hazards_top (the scene's real hazards drawn over the robot's model)
    setOverlay: (name, on) => { if (!(name in M.ov)) return false; M.ov[name] = !!on; renderChrome(); if (hasTicks()) adapter.draw(); adapter.persist?.(); return !!on; },
    select: (sel) => select(sel),
    // the left panel (UXS-001): a section open or closed, the joints' angles shown or not
    setSection: (id, open = true) => { const k = nodeId(id); if (!T.nodes[k]?.section) return false; M.open[k] = !!open; saveOpen(); renderTree(); return M.open[k]; },
    setAngles: (on) => setAngles(on),
    // Explore (the right panel's third tab): open it on a robot (the run's when none is named) and act on its body
    explore: (robot) => openExplore(robot),
    exploreKind: (kind) => openExploreKind(kind),
    explorePart: (link) => (explore ? explore.select(link) : null),
    explorePose: (mode) => (explore ? explore.setPose(mode) : false),
    exploreJoint: (name, radians) => (explore ? explore.setJoint(name, radians) : false),
    exploreHide: (link, on = true) => (explore ? explore.hide(link, on) : false),
    exploreIsolate: (link) => (explore ? explore.isolate(link) : false),
  };
  window.miniview = Object.fromEntries(Object.entries(api).map(([k, f]) => [k, call(f)]));
  window.miniview.state = state;
  window.miniview.momentLink = momentLink;
  window.miniview.exploreState = () => (explore ? explore.state() : null);
  window.miniview.exploreView = (kind) => (explore ? explore.view(kind) : null);
  window.miniview.exploreSnapshot = () => (explore ? explore.snapshot() : null);
  window.miniview.exploreScreenOf = (link) => (explore ? explore.screenOf(link) : null);
  // the clearance lane and the Moment tab's nearest obstacle as drawn (for this repository's tests), read back from the DOM: the line's points in page pixels by segment, each reference
  // line's value, y, stroke, dash, tag and tooltip, the minimum's marker and label, the scale, and the Moment tab's two rows
  // the found lane as drawn (for this repository's tests): shown, available, why, its count and text, each mark's anomaly, time, severity, place and name,
  // its bar, and the Moment tab's found rows
  window.miniview.found = () => {
    flushInsp();
    const lane = $('flane'), box = (el) => { const q = el.getBoundingClientRect(); return { left: q.left, right: q.right, top: q.top, bottom: q.bottom, x: q.left + q.width / 2 }; };
    const sec = document.querySelector('#inspBody [data-sec="if"]');
    return {
      visible: !lane.hidden, available: M.found ? !!M.found.available : null, count: $('foundN').textContent, label: $('flname').textContent.trim(), text: lane.textContent.trim(), title: lane.title || null,
      marks: [...lane.querySelectorAll('.mk.fd')].map((m) => { const a = M.found.found[+m.dataset.fd]; return { anomaly: a.anomaly, t: a.t, t_end: a.t_end, severity: a.severity, cls: m.className, aria: m.getAttribute('aria-label'), role: m.getAttribute('role'), tabindex: m.getAttribute('tabindex'), rect: box(m), color: getComputedStyle(m).color, fill: getComputedStyle(m.querySelector('i')).backgroundColor }; }),
      spans: [...lane.querySelectorAll('.fd-span')].map(box),
      moment: sec ? [...sec.querySelectorAll('.kv')].map((e) => [e.querySelector('.k')?.textContent, e.querySelector('.v')?.textContent]) : [],
    };
  };
  window.miniview.clearance = () => {
    flushInsp();
    const lane = $('clane'), svg = lane.querySelector('svg'), r = svg?.getBoundingClientRect(), box = (el) => { const q = el.getBoundingClientRect(); return { left: q.left, right: q.right, top: q.top, bottom: q.bottom }; };
    const px = (s) => { const [x, y] = s.split(',').map(Number); return { x: r.left + (x / 100) * r.width, y: r.top + (y / CL_H) * r.height }; };
    const refs = {};
    for (const l of lane.querySelectorAll('.cl-rl')) {
      const w = l.classList[1], tag = lane.querySelector(`.cl-tag.${w}`), st = getComputedStyle(l);
      refs[w] = { value: +l.dataset.v, y: r.top + (+l.getAttribute('y1') / CL_H) * r.height, stroke: st.stroke, dashed: st.strokeDasharray !== 'none', label: tag?.textContent.trim(), title: tag?.title, rect: tag && box(tag) };
    }
    const mk = lane.querySelector('.cmin'), dot = mk?.querySelector('i').getBoundingClientRect(), row = (k) => [...document.querySelectorAll('#inspBody .kv')].find((e) => e.querySelector('.k')?.textContent === k)?.querySelector('.v')?.textContent ?? null;
    const nearest = row('Nearest obstacle'), clearance = row('Clearance');
    return {
      visible: !lane.hidden, available: M.clr ? !!M.clr.available : null, why: lane.querySelector('.cl-why')?.textContent ?? null, title: lane.title || null, labelShown: !$('clabel').hidden,
      segments: [...lane.querySelectorAll('.cl-line')].map((p) => p.getAttribute('points').trim().split(' ').map(px)), over: [...lane.querySelectorAll('.cl-line')].map((p) => p.classList.contains('over')), refs,
      joins: [...lane.querySelectorAll('.cl-join')].map((p) => p.getAttribute('points').trim().split(' ').map(px)), cap: lane.querySelector('.cl-line') ? getComputedStyle(lane.querySelector('.cl-line')).strokeLinecap : null,
      topLabel: lane.querySelector('.cl-top')?.textContent ?? null,
      scale: svg ? { top: +svg.dataset.top, cut: svg.dataset.cut === 'true' } : null,
      min: mk ? { t: +mk.dataset.t, value: +mk.dataset.v, obstacle: mk.dataset.obstacle, label: mk.querySelector('b').textContent, role: mk.getAttribute('role'), tabindex: mk.getAttribute('tabindex'), aria: mk.getAttribute('aria-label'),
        x: dot.left + dot.width / 2, y: dot.top + dot.height / 2, labelRect: box(mk.querySelector('b')), labelWhole: mk.querySelector('b').scrollWidth <= mk.querySelector('b').clientWidth } : null,
      moment: { nearest, clearance: clearance == null ? null : parseFloat(clearance.replace('−', '-')), title: [...document.querySelectorAll('#inspBody .kv')].find((e) => e.querySelector('.k')?.textContent === 'Nearest obstacle')?.querySelector('.v [title]')?.title ?? null },
    };
  };
  // the settings a script can have changed, as plain data: per-stream time modes, visibility (global and per view), drawn
  // sizes, event kinds, the playback state, overlays, the relation flag
  window.miniview.config = () => JSON.parse(JSON.stringify({ modes: M.modes, on: M.on, vv: M.vv, size: M.size, kinds: M.kinds, play: M.play, rel: M.rel, overlays: M.ov,
    view: M.view, frame: M.frame, theme: M.theme, follow: M.follow, scene: M.sceneId, run: M.runId }));
  // resolves when every tick of the open run is loaded (the page draws from the first window on; this waits for the rest)
  window.miniview.whenLoaded = async () => { await store.whenComplete(); return { ticks: store.ticks }; };
  window.miniview.scenes = () => { scenesPage(); };
  window.miniview.setData = (d) => window.miniview.setFrame(d ? 'map' : 'world');
  // FOR THE TESTS OF THIS REPOSITORY ONLY: the model and the renderer's probes. Scripts use the functions above (load, state, config, ...).
  window.miniview.internals = { M, adapter, work: () => ({ ...work }), store, raw, shell: () => shell, lanes: () => lanes.marks(), laneGaps: (id) => lanes.gaps(id) };

  // ---- wiring ---------------------------------------------------------------------------------------
  const shell = {
    M, shown, cfg, size, tickAt, palette,
    // a pin on the map was clicked: the playhead goes to its anomaly
    seek: (t) => window.miniview.setTime(t),
    // the Robot layer (RFC-0011): the run's robot's description (null when it has none) and its joints' values at the playhead
    robot: () => M.robot,
    joints: () => (hasSignals() ? Object.fromEntries(Object.entries(sigMoment()?.values || {}).filter(([k, v]) => k.startsWith('joint_') && typeof v === 'number').map(([k, v]) => [k.slice(6), v])) : {}),
    // the run's anomalies (RFC-0019) as { t, a }: the record's fields under a, so the body can colour the joints they name
    anomalies: () => (M.run ? M.run.events.flatMap((e) => (e.anomaly ? [{ t: e.t, a: e.anomaly }] : [])) : []),
    api: API,
    pick: (sel) => select(sel),
    viewChanged: () => { updateGizmo(); updateScale(); },
    // the robot's eye (RFC-0013): the sensor's pose at the playhead, and what the adapter drew; called at the end of a draw
    eyePose,
    drawn: () => paintHud(),
  };

  $('scenes-link').onclick = (e) => { e.preventDefault(); window.miniview.scenes(); };
  $('scenespage').onclick = (e) => { const tr = e.target.closest('tr[data-run]'); if (tr) window.miniview.load(tr.dataset.scene, tr.dataset.run); };
  $('layoutSeg').onclick = (e) => { const b = e.target.closest('button'); if (b) window.miniview.setView(b.dataset.view); };
  $('frameSeg').onclick = (e) => { const b = e.target.closest('button'); if (b) window.miniview.setFrame(b.dataset.frame); };
  $('beliefBtn').onclick = () => setBelief(!M.belief);
  $('themeBtn').onclick = () => applyTheme(M.theme === 'dark' ? 'light' : 'dark', true);
  $('tm-badge').onclick = () => setFollow(!M.follow);
  $('sigBtn').onclick = () => { M.sigs = !M.sigs; renderChrome(); renderSignals(); };
  $('sceneBtn').onclick = (e) => ensureIndex().then(() => popover(e.currentTarget, '<h6>Scenes</h6>' + M.index.scenes.map((s) => `<button class="item ${s.id === M.sceneId ? 'cur' : ''}" data-scene="${esc(s.id)}"><span>${esc(s.id)}</span><span class="mono dim">${s.runs.length} runs</span><small>${esc(s.name)}</small></button>`).join(''),
    (p) => p.querySelectorAll('[data-scene]').forEach((b) => (b.onclick = () => { closePop(); window.miniview.load(b.dataset.scene); }))));
  $('runBtn').onclick = (e) => ensureIndex().then(() => {
    const sc = M.index.scenes.find((s) => s.id === M.sceneId) || M.index.scenes[0];
    if (!sc) return;
    popover(e.currentTarget, `<h6>Runs in ${esc(sc.id)}</h6>` + sc.runs.map((r) => `<button class="item ${r.key === M.runId ? 'cur' : ''}" data-run="${esc(r.key)}"><span>${esc(r.id)}</span><span class="mono dim">${r.length_s} s</span>`
      + `<small>${esc(r.kind)} · ${runBadge(r)} · ${r.events} events</small></button>`).join(''),
    (p) => p.querySelectorAll('[data-run]').forEach((b) => (b.onclick = () => { closePop(); window.miniview.load(sc.id, b.dataset.run); })));
  });
  $('ovBtn').onclick = (e) => popover(e.currentTarget, `<h6>Overlays</h6>
    <label class="cb"><input type="checkbox" data-ov="coords" ${M.ov.coords ? 'checked' : ''}>Coordinate system and grid</label>
    <label class="cb"><input type="checkbox" data-ov="rel" ${M.rel.belief_truth ? 'checked' : ''}>Belief ↔ truth line</label>
    <label class="cb"><input type="checkbox" data-ov="hazards_top" ${M.ov.hazards_top ? 'checked' : ''}>Real hazards over the model</label>
    <label class="cb"><input type="checkbox" data-ov="gizmo" ${M.ov.gizmo ? 'checked' : ''}>Axis gizmo</label>
    <label class="cb"><input type="checkbox" data-ov="floor" ${M.ov.floor ? 'checked' : ''}>Floor (3D and chase)</label>
    ${'open_scene' in M.ov ? `<div class="cb" role="group" aria-label="Open the 3D view on">Open the 3D view on <span class="seg sm">${[['robot', 'Robot', !M.ov.open_scene], ['scene', 'Whole scene', M.ov.open_scene]].map(([k, l, on]) => `<button type="button" data-open="${k}" aria-pressed="${on}">${l}</button>`).join('')}</span></div>` : ''}
    ${'trail' in M.ov ? [['trail', 'Trail to the playhead'], ['xray', 'X-ray body'], ['inspector', 'Model inspector (I)']].map(([k, l]) => `<label class="cb"><input type="checkbox" data-ov="${k}" ${M.ov[k] ? 'checked' : ''}>${l}</label>`).join('') : ''}
    <label class="cb"><input type="checkbox" data-ov="legend" ${M.ov.legend ? 'checked' : ''}>Legend</label>${legendHidden() && M.run ? `<h6>Legend</h6><div class="lg" id="lgpop">${legendHtml()}</div>` : ''}`,
  (p) => {
    p.querySelectorAll('[data-ov]').forEach((c) => (c.onchange = () => {
      if (c.dataset.ov === 'rel') setRelation('belief_truth', c.checked); else { M.ov[c.dataset.ov] = c.checked; renderChrome(); if (hasTicks()) adapter.draw(); adapter.persist?.(); }
    }));
    p.querySelectorAll('[data-open]').forEach((b) => (b.onclick = () => {
      M.ov.open_scene = b.dataset.open === 'scene';
      p.querySelectorAll('[data-open]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
      adapter.persist?.();
    }));
  });
  $('exportBtn').onclick = (e) => openExport(e.currentTarget);
  $('fitBtn').onclick = () => fit();
  $('helpBtn').onclick = () => help();
  $('filterBtn').onclick = (e) => popover(e.currentTarget, `<h6>Show in the list</h6><label class="cb"><input type="checkbox" id="fm" ${M.hideMissing ? '' : 'checked'}>Missing streams</label>`,
    (p) => (p.querySelector('#fm').onchange = (ev) => { M.hideMissing = !ev.target.checked; renderTree(); }));
  $('collapseBtn').onclick = () => { for (const k in M.open) M.open[k] = false; saveOpen(); renderTree(); };
  $('q').oninput = (e) => { M.query = e.target.value.trim().toLowerCase(); renderTree(); };
  $('tree').onclick = (e) => {
    const eye = e.target.closest('[data-eye]');
    if (eye) { eyeClick(eye.dataset.eye); return; }
    if (e.target.closest('[data-angles]')) { setAngles(!M.angles); return; }
    const row = e.target.closest('.row'); if (!row) return;
    const id = row.dataset.id, n = T.nodes[id];
    if (n.model || e.target.closest('[data-explore]')) { openExplore(); return; }
    if (n.section || (e.target.closest('.caret') && n.kids)) { toggleOpen(id); if (!n.section) return; }
    M.selNode = id; renderTree(); renderProps(); renderLanesSel();
  };
  $('tree').ondblclick = (e) => { const row = e.target.closest('.row'); const n = row && T.nodes[row.dataset.id]; if (n?.kids && !n.section) toggleOpen(row.dataset.id); };
  $('tabMoment').onclick = () => { M.tab = 'moment'; renderInsp(); };
  $('tabSel').onclick = () => { M.tab = 'sel'; renderInsp(); };
  $('tabExplore').onclick = () => openExplore(undefined, true);
  $('tabDecided').onclick = () => { M.tab = 'decided'; renderInsp(); };
  // a decision in the list: seek to it
  $('inspBody').addEventListener('click', (e) => { const r = e.target.closest('.dec, .dc[data-ct], .dmeas[data-ct]'); if (r) setTime(+(r.dataset.t ?? r.dataset.ct)); });
  $('inspBody').addEventListener('keydown', (e) => { const r = e.target.closest('.dec, .dc[data-ct], .dmeas[data-ct]'); if (r && e.key === 'Enter') setTime(+(r.dataset.t ?? r.dataset.ct)); });
  $('lanesBtn').onclick = () => { M.rows = !M.rows; renderLanes(); };
  $('loopBtn').onclick = () => { M.play.loop = !M.play.loop; renderTransport(); };
  $('speedBtn').onclick = (e) => popover(e.currentTarget, '<h6>Playback speed</h6>' + SPEEDS.map((s) => `<button class="item ${s === M.play.speed ? 'cur' : ''}" data-speed="${s}"><span>${s}×</span></button>`).join(''),
    (p) => p.querySelectorAll('[data-speed]').forEach((b) => (b.onclick = () => { M.play.speed = +b.dataset.speed; closePop(); renderTransport(); })));
  $('kindsBtn').onclick = (e) => M.run && popover(e.currentTarget, '<h6>Event kinds</h6>' + Object.keys(M.kinds).map((k) =>
    `<label class="cb"><input type="checkbox" data-k="${esc(k)}" ${M.kinds[k] ? 'checked' : ''}><span style="width:8px;height:8px;background:${kindColor(k)};border-radius:1px;display:inline-block"></span>${esc(k)}<span class="mono faint" style="margin-left:auto">${M.run.events.filter((x) => x.kind === k).length}</span></label>`).join(''),
  (p) => p.querySelectorAll('[data-k]').forEach((c) => (c.onchange = () => { M.kinds[c.dataset.k] = c.checked; renderMarkers(); renderInsp(); })));
  // the detectors: a switch per detector, this browser's choice; a change asks the analysis again
  const detRows = () => {
    const f = M.found, ds = f?.detectors || {};
    if (!f?.detectors) return `<h6>Detectors</h6><p class="det-why">${esc(f?.why || 'The analysis has not answered yet.')}</p><button class="item" data-det-reset="1">Back to the defaults</button>`;
    return '<h6>Detectors</h6>' + Object.entries(ds).map(([id, d]) => {
      const on = (f.chosen || []).includes(id), n = (f.found || []).filter((a) => a.detector === id).length;
      const state = f.failed?.[id] ? 'failed' : f.not_applied?.[id] ? 'not applied' : on && f.ran?.includes(id) ? String(n) : '';
      const why = f.failed?.[id] || (f.not_applied?.[id] && (f.why_no_layout && /layout/.test(f.not_applied[id]) ? f.why_no_layout : f.not_applied[id])) || '';
      const tip = `${d.rule}${d.default ? '' : `. Experimental, off unless switched on: ${d.note}`}${why ? `. ${state}: ${why}` : ''}`;
      return `<label class="cb det" title="${esc(tip)}"><input type="checkbox" data-det="${esc(id)}" ${on ? 'checked' : ''}>${esc(id)}${d.default ? '' : '<span class="exp">experimental</span>'}`
        + `<span class="mono n ${f.failed?.[id] ? 'bad' : ''}">${esc(state)}</span></label>`;
    }).join('') + '<button class="item" data-det-reset="1">Back to the defaults</button>';
  };
  const detBind = (p) => {
    p.querySelectorAll('[data-det]').forEach((c) => (c.onchange = () => {
      const id = c.dataset.det, def = !!M.found?.detectors?.[id]?.default;
      if (c.checked === def) delete M.det[id]; else M.det[id] = c.checked;
      try { localStorage.setItem('rl.detectors', JSON.stringify(M.det)); } catch (_) { /* private mode: the choice lasts for this page */ }
      loadFound();
    }));
    const r = p.querySelector('[data-det-reset]');
    if (r) r.onclick = () => { M.det = {}; try { localStorage.removeItem('rl.detectors'); } catch (_) { /* private mode */ } closePop(); loadFound(); };
  };
  $('detBtn').onclick = (e) => M.found && popover(e.currentTarget, detRows(), detBind);
  // the button sits in the Found lane's label where the lanes have labels (the bar shares their column and has no room for it), in the bar where they do not
  const placeDet = () => {
    const d = $('detBtn'), narrow = matchMedia('(max-width: 1099px)').matches;
    if (popEl && popFrom === d) closePop();
    if (narrow && d.parentElement !== $('kindsBtn').parentElement) $('kindsBtn').before(d);
    else if (!narrow && d.parentElement !== $('flabel')) $('flabel').append(d);
  };
  placeDet();
  matchMedia('(max-width: 1099px)').addEventListener('change', placeDet);
  $('jprev').onclick = () => stepEvent(-1);
  $('jnext').onclick = () => stepEvent(1);
  $('jkind').onclick = (e) => M.run && popover(e.currentTarget, '<h6>Jump to</h6>' + [['', 'any kind', M.run.events.length], ...Object.keys(M.kinds).map((k) => [k, k, M.run.events.filter((x) => x.kind === k).length])].map(([k, name, n]) =>
    `<button class="item ${k === TM.kind ? 'cur' : ''}" data-jkind="${esc(k)}"><span>${k ? `<span style="width:8px;height:8px;background:${kindColor(k)};border-radius:1px;display:inline-block;margin-right:6px"></span>` : ''}${esc(name)}</span><span class="mono dim">${n}</span></button>`).join(''),
  (p) => p.querySelectorAll('[data-jkind]').forEach((b) => (b.onclick = () => { TM.kind = b.dataset.jkind; $('jkind').firstChild.textContent = TM.kind || 'any'; closePop(); })));
  $('tFirst').onclick = () => setTime(M.run?.t0 ?? 0);
  $('tPrev').onclick = () => stepTick(-1);
  $('playBtn').onclick = () => play(!M.play.on);
  $('tNext').onclick = () => stepTick(1);
  $('tLast').onclick = () => setTime(M.run?.t1 ?? 0);

  // seeking on the strip: click or drag on the ruler, the data rows, the range bar, or an event marker
  for (const id of ['ruler', 'dlanes', 'range', 'mlane', 'alane', 'flane', 'plane', 'clane']) {
    const el = $(id);
    el.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || !M.run) return;
      if (e.target.closest('.mk, .pb, .cmin, .dl-name')) return;
      el.setPointerCapture(e.pointerId); setTime(tFromX(e.clientX));
    });
    el.addEventListener('pointermove', (e) => { if (M.run && el.hasPointerCapture(e.pointerId)) setTime(tFromX(e.clientX)); });
  }
  const tip = $('tip');
  $('mlane').addEventListener('click', (e) => { const m = e.target.closest('.mk'); if (m) setTime(M.run.events[m.dataset.ev].t); });
  $('mlane').addEventListener('mousemove', (e) => {
    const m = e.target.closest('.mk');
    if (!m) { tip.hidden = true; return; }
    const ev = M.run.events[m.dataset.ev];
    tip.innerHTML = `<b>${ev.t.toFixed(2)} s</b> · <span style="color:${kindColor(ev.kind)}">${esc(ev.kind)}</span><br><span class="dim">${esc(ev.text)}</span>${ev.decision ? `<br><span class="dim">${esc(ev.decision.reason)}</span>` : ''}${hasTicks() && ev.t > tickSpan()[1] ? `<br><span style="color:var(--status-warn)">after the last recorded tick (${tickSpan()[1].toFixed(2)} s)</span>` : ''}`;
    tip.hidden = false; tip.style.left = Math.min(e.clientX + 12, innerWidth - 330) + 'px'; tip.style.top = (e.clientY - 60) + 'px';
  });
  $('mlane').addEventListener('mouseleave', () => { tip.hidden = true; });
  $('alane').addEventListener('click', (e) => { const m = e.target.closest('.mk'); if (m) setTime(aboutT(M.run.events[m.dataset.ev])); });
  $('alane').addEventListener('mousemove', (e) => {
    const m = e.target.closest('.mk');
    if (!m) { tip.hidden = true; return; }
    const ev = M.run.events[m.dataset.ev], a = ev.anomaly;
    tip.innerHTML = `<b>${aboutT(ev).toFixed(2)} s</b> · ${esc(a.anomaly ?? ev.kind)} · ${a.severity ? badge('severity', a.severity) : ''}<br><span class="dim">${esc(a.summary ?? ev.text)}</span>`;
    tip.hidden = false; tip.style.left = Math.min(e.clientX + 12, innerWidth - 330) + 'px'; tip.style.top = (e.clientY - 60) + 'px';
  });
  $('alane').addEventListener('mouseleave', () => { tip.hidden = true; });
  const fdOf = (m) => M.found?.found?.[+m.dataset.fd];
  $('flane').addEventListener('click', (e) => { const m = e.target.closest('.mk'); if (m && fdOf(m)) setTime(fdOf(m).t); });
  $('flane').addEventListener('keydown', (e) => { const m = e.target.closest('.mk'); if (m && fdOf(m) && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); setTime(fdOf(m).t); } });
  $('flane').addEventListener('mousemove', (e) => {
    const m = e.target.closest('.mk'), a = m && fdOf(m);
    if (!a) { tip.hidden = true; return; }
    tip.innerHTML = `<b>${a.t.toFixed(2)}${a.t_end > a.t ? `–${a.t_end.toFixed(2)}` : ''} s</b> · ${esc(a.anomaly)} · ${badge('severity', a.severity)}<br><span class="dim">${esc(a.summary)}</span><br><span class="dim">found by ${esc(a.detector)} version ${esc(String(a.version))}</span>`;
    tip.hidden = false; tip.style.left = Math.min(e.clientX + 12, innerWidth - 330) + 'px'; tip.style.top = (e.clientY - 60) + 'px';
  });
  $('flane').addEventListener('mouseleave', () => { tip.hidden = true; });
  $('plane').addEventListener('click', (e) => { const m = e.target.closest('.pb'); if (m) setTime(+m.dataset.from); });
  $('plane').addEventListener('keydown', (e) => { const m = e.target.closest('.pb'); if (m && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); setTime(+m.dataset.from); } });
  $('plane').addEventListener('mousemove', (e) => {
    const m = e.target.closest('.pb');
    if (!m) { tip.hidden = true; return; }
    tip.textContent = m.getAttribute('aria-label');
    tip.hidden = false; tip.style.left = Math.min(e.clientX + 12, innerWidth - 330) + 'px'; tip.style.top = (e.clientY - 60) + 'px';
  });
  $('plane').addEventListener('mouseleave', () => { tip.hidden = true; });
  $('clane').addEventListener('click', (e) => { const m = e.target.closest('.cmin'); if (m) setTime(+m.dataset.t); });
  $('clane').addEventListener('keydown', (e) => { const m = e.target.closest('.cmin'); if (m && e.key === 'Enter') setTime(+m.dataset.t); });
  dragField($('tfT'), { get: () => M.t, set: (v) => setTime(v), lo: -1e9, hi: 1e9, k: () => (M.run ? (M.run.t1 - M.run.t0) / 700 : 0.05), fmt: (v) => (+v).toFixed(2) });
  dragField($('tfK'), {
    get: () => (hasTicks() ? M.i + 1 : sampleIdx(M.t) + 1),
    set: (v) => { if (hasTicks()) gotoTick(Math.round(v) - 1); else if (signalsOnly() && sampleN()) setTime(store.sig.t[clamp(Math.round(v) - 1, 0, sampleN() - 1)]); },
    lo: 1, hi: 1e9, k: () => 0.3, fmt: (v) => String(Math.round(v)),
  });
  new ResizeObserver(() => { if (M.run) { renderRuler(); renderMarkers(); if (M.rows) lanes.paint(); syncTime(); } }).observe($('overlay'));

  // the splitter between the outliner and the properties
  $('split').addEventListener('pointerdown', (e) => { e.preventDefault(); $('split').setPointerCapture(e.pointerId); $('split').classList.add('drag'); });
  $('split').addEventListener('pointermove', (e) => {
    if (!$('split').hasPointerCapture(e.pointerId)) return;
    const r = $('left').getBoundingClientRect();
    $('left').style.setProperty('--split', clamp(e.clientY - r.top, 120, r.height - 125) + 'px');
  });
  $('split').addEventListener('pointerup', () => $('split').classList.remove('drag'));

  // the cursor's world coordinates, from whichever view the pointer is over
  stage.addEventListener('pointermove', (e) => {
    if (!hasTicks()) return;
    const c = adapter.cursor(e.clientX, e.clientY);
    $('readout').textContent = c ? `${c.axes[0]} ${fx(c.v[0])}  ${c.axes[1]} ${fx(c.v[1])} m  ${M.frame}${c.note ? ' · ' + c.note : ''}` : `x —  y — m  ${M.frame}`;
  });
  stage.addEventListener('pointerleave', () => { $('readout').textContent = 'x —  y — m'; });
  new ResizeObserver(() => { adapter.resize(); updateScale(); if (M.run) renderSignals(); }).observe(stage);
  // the lane's width changes with the columns beside the view, not only with the view; and the label's width with the font, once it has loaded
  new ResizeObserver(() => placeMin()).observe($('clane'));
  document.fonts?.ready.then(() => placeMin());

  function help() {
    if (document.querySelector('.help')) return;
    const d = document.createElement('div'); d.className = 'help';
    d.innerHTML = '<div><h3>Keyboard</h3>' + [['Space', 'Play / pause'], ['← →', 'Step a tick'], ['Shift ← →', 'Step 1 s'], [', .', 'Previous / next event (of the chosen kind)'], ['Home End', 'Start / end'],
      ['Shift ↑ ↓', 'Speed'], ['H', 'Hide selected'], ['Alt H', 'Show all'], ['Shift H', 'Isolate selected'], ['/', 'Search streams'],
      ['1 2 3', 'Top / Three / 3D'], ['W', 'World / map'], ['B', 'Belief on / off'], ['F', 'Fit the run'], ...('inspector' in M.ov ? [['I', 'Model inspector']] : []), ['?', 'This list'], ['Esc', 'Close']]
      .map(([k, v]) => `<span class="kbd" style="font-size:11px;padding:1px 5px">${k}</span><span>${v}</span>`).join('') + '</div>';
    d.onclick = () => d.remove(); document.body.appendChild(d);
  }
  addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey) return;
    if (e.target.matches?.('input, textarea, select')) { if (e.key === 'Escape') e.target.blur(); return; }
    if (e.key === ' ' && e.target.matches?.('.lane-s, .lane-l, .lane-m, .dl-name, .tm-badge, .pop button, .pb')) return;       // Space on a focused lane, a popover's item, a problem's bar, or on the Live / Replay badge, folds, selects, seeks or toggles it, as on any button
    const k = e.key, lk = k.toLowerCase();
    if (k === '/') { e.preventDefault(); $('q').focus(); }
    else if (k === '?') help();
    else if (k === 'Escape') { closePop(); document.querySelector('.help')?.remove(); }
    else if (!M.run) return;
    else if (k === ' ') { e.preventDefault(); play(!M.play.on); }
    else if (k === 'ArrowLeft' || k === 'ArrowRight') { e.preventDefault(); const d = k === 'ArrowLeft' ? -1 : 1; if (e.shiftKey) setTime(M.t + d); else stepTick(d); }
    else if ((k === 'ArrowUp' || k === 'ArrowDown') && e.shiftKey) { e.preventDefault(); const i = SPEEDS.indexOf(M.play.speed); M.play.speed = SPEEDS[clamp(i + (k === 'ArrowUp' ? 1 : -1), 0, SPEEDS.length - 1)]; renderTransport(); }
    else if (k === 'Home') { e.preventDefault(); setTime(M.run.t0); }
    else if (k === 'End') { e.preventDefault(); setTime(M.run.t1); }
    else if (k === ',') stepEvent(-1);
    else if (k === '.') stepEvent(1);
    else if (lk === 'h' && e.altKey) { M.on = {}; refresh(); }
    else if (lk === 'h' && e.shiftKey) {
      const sel = M.selNode, keep = new Set(T.nodes[sel]?.kids ? T.leaves(sel) : [sel]);
      M.on = {}; for (const id of T.order) if (T.nodes[id].leaf) M.on[id] = keep.has(id);
      refresh();
    } else if (lk === 'h') { if (M.selNode) { M.on[M.selNode] = M.on[M.selNode] === false; refresh(); } }
    else if (k === '1') setView('top');
    else if (k === '2') setView('three');
    else if (k === '3') setView('3d');
    else if (lk === 'w') setFrame(M.frame === 'world' ? 'map' : 'world');
    else if (lk === 'b') setBelief(!M.belief);
    else if (lk === 'f') fit();
  });

  // ---- the command palette (verbs.js, on libs/web/palette): loaded by the first Ctrl/Cmd+K or press of its button, never by the page's first paint ----
  let flashTimer = 0;
  function flash(text, err) {       // the palette closes before a verb runs, so a verb's result and its errors are told here
    let m = $('verbmsg');
    if (!m) { m = document.createElement('div'); m.id = 'verbmsg'; document.body.append(m); }
    m.setAttribute('role', err ? 'alert' : 'status'); m.className = 'vmsg' + (err ? ' err' : ''); m.textContent = text; m.hidden = false;
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => { m.hidden = true; }, err ? 7000 : 3500);
  }
  lazyOpen({
    button: $('paletteBtn'), onError: (m) => flash(m, true),
    load: () => import('./verbs.js').then(async (m) => {
      await ensureIndex().catch(() => {});       // the scenes and runs the verbs open come from the index the page already holds
      return m.mount({
        M, shown: (id) => shown(id), say: flash, play, fit, theme: () => applyTheme(M.theme === 'dark' ? 'light' : 'dark', true),
        views: () => [...$('layoutSeg').querySelectorAll('button')].map((b) => [b.dataset.view, b.textContent.trim()]),
        canLive: () => !$('tm-golive').hidden, goLive: () => setFollow(true), layout: layoutApi?.act ?? null,
        // the Moment tab's `copy JSON`: its JSON is made as the tab is drawn, so the tab is drawn first
        copyMoment: () => {
          M.tab = 'moment'; renderInsp();
          if (!momentJson) throw new Error('There is no moment to copy: the run has no ticks yet.');
          return copyText(JSON.stringify(momentJson, null, 1));
        },
      });
    }),
  });

  // ---- hash navigation: a link pasted into the address bar, or followed on this page, is not a reload -----------------------
  // writeHash uses replaceState, which fires no hashchange, so only the viewer's own navigations land here. Each history entry is
  // stamped, and the playhead is kept for the entry being left: writeHash drops `t`, so Back could not read it from the hash.
  let navChain = Promise.resolve(); const left = new Map();
  const stamp = () => { if (history.state?.rl === undefined) history.replaceState({ rl: Math.random().toString(36).slice(2) }, ''); return history.state.rl; };
  let here = stamp();
  async function followHash() {
    const from = here; here = stamp();
    if (M.run) left.set(from, M.t);
    const q = new URLSearchParams(location.hash.slice(1)), at = parseMoment(location.hash), want = VIEW_ALIAS[q.get('view')] || q.get('view');
    const sc = q.get('scene') || undefined, run = q.get('run') || undefined;
    if (!watch && (sc || run) && (!M.runId || (run !== undefined && run !== M.runId && run !== M.run?.id) || (sc !== undefined && sc !== M.sceneId))) {
      try { await openRun(sc, run); } catch (e) { console.warn('the URL names no run:', String(e)); return; }
    } else if (!watch && !sc && !run && M.runId && /^#?(scenes)?$/.test(location.hash)) { scenesPage(); return; }
    if (!M.runId) return;
    if (want && want !== M.view && knownViews().includes(want)) setView(want);
    const t = at.t ?? left.get(here) ?? null;
    if (t !== null) { await store.ensure(t); setTime(t); }
    if (at.focus) focusOn(at.focus);
    renderChrome();
  }
  window.addEventListener('hashchange', () => { navChain = navChain.then(followHash).catch((e) => console.warn(e)); });

  // ---- boot ---------------------------------------------------------------------------------------------
  adapter.init(stage, shell);
  applyTheme(stored() || (mq.matches ? 'light' : 'dark'));
  const h = new URLSearchParams(location.hash.slice(1)), at = parseMoment(location.hash);       // writeHash drops t and focus once the run is open
  M.view = VIEW_ALIAS[h.get('view')] || (knownViews().includes(h.get('view')) ? h.get('view') : watch ? 'watch' : 'top');
  M.frame = (h.get('frame') === 'map' || h.get('data') === '1') && !EYE_VIEWS.includes(M.view) ? 'map' : 'world';
  if (eye) {
    if (watch) $('layoutSeg').innerHTML = '';
    $('layoutSeg').insertAdjacentHTML('beforeend', (watch ? [['eye', 'Eye'], ['top', 'Above'], ['watch', 'Both']] : [['eye', 'Eye'], ['chase', 'Chase']])
      .map(([v, l]) => `<button data-view="${v}" aria-pressed="false" title="${esc(VIEW_NOTE[v] || VIEW_NOTE.top)}">${l}</button>`).join(''));
  }
  app.classList.toggle('watch', watch);
  // the watch page names its run in the path: /watch/<robot>/<scene>/<run>, or `latest` for the scene's newest (and the next, once this one has ended)
  const wp = watch ? location.pathname.split('/').filter(Boolean).slice(1) : null;
  const newest = async () => (await json(`${API}runs?robot=${encodeURIComponent(wp[0])}&scene=${encodeURIComponent(wp[1])}`))[0]?.key;
  renderChrome(); renderProps(); renderInsp(); renderTransport();
  window.__ready = false;
  begin();
  (async () => {
    try {
      await ensureIndex();
      if (watch) {
        const key = wp[2] === 'latest' ? await newest() : `${wp[0]}/${wp[1]}/${wp[2]}`;
        try { await openRun(wp[1], key); } catch (e) { console.warn('the URL names no run:', String(e)); scenesPage(); }
        if (wp[2] === 'latest') setInterval(async () => {
          if (M.run?.status === 'live' || M.loading) return;
          const k = await newest().catch(() => null);
          if (k && k !== M.runId) openRun(wp[1], k).catch((e) => console.warn(e));
        }, 4000);
      } else if (h.get('run') || h.get('scene')) {
        try { await openRun(h.get('scene') || undefined, h.get('run') || undefined); } catch (e) { console.warn('the URL names no run:', String(e)); scenesPage(); }
      } else if (!M.run && !M.loading) scenesPage();
      if (M.runId && at.t !== null) { await store.ensure(at.t); setTime(at.t); if (at.focus) focusOn(at.focus); }       // a link from the other page, or an evidence link: the same moment
      renderChrome();
      await fontsReady();
    } catch (e) { console.error(e); document.body.append(String(e)); } finally { end(); }
  })();
  return shell;
}

// The pages link Inter and JetBrains Mono from the service (libs/web/fonts at /lib/fonts, no CDN). A font file is fetched only when
// text first uses it, so a screenshot taken at once used to show the system fallbacks; ready waits for them,
// but never longer than 3 s (offline, the system fonts in the --font-ui and --font-mono stacks stay).
async function fontsReady() {
  await new Promise((r) => requestAnimationFrame(() => r()));
  await Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 3000))]);
}

const TEMPLATE = `
<div class="app" id="app">
  <header class="top ui-topbar" id="topbar">
    <span data-slot="brand"></span>
    <nav data-slot="nav" aria-label="Pages"></nav>
    <button class="pick-btn" id="sceneBtn" aria-haspopup="listbox"><span class="k">Scene</span><span id="sceneName">—</span><svg class="i" data-i="down"></svg></button>
    <button class="pick-btn" id="runBtn" aria-haspopup="listbox"><span class="k">Run</span><span id="runName">—</span><span id="runVerdict" class="verdict"></span><svg class="i" data-i="down"></svg></button>
    <span class="sep"></span>
    <div class="seg" role="group" aria-label="Layout" id="layoutSeg">
      <button data-view="top" aria-pressed="true" title="One top view (1)">Top</button>
      <button data-view="three" aria-pressed="false" title="Top, front and side (2)">Three</button>
      <button data-view="3d" aria-pressed="false" title="3D (3)">3D</button>
    </div>
    <div class="seg" role="group" aria-label="Frame" id="frameSeg">
      <button data-frame="world" aria-pressed="true" title="The scene's frame, where truth is (W)">World</button>
      <button data-frame="map" aria-pressed="false" title="The robot's own map frame (W)">Map</button>
    </div>
    <span class="grow"></span>
    <a class="tlink" id="watchLink" href="#" hidden title="Watch this run, at this moment (the eye, live)">Watch</a>
    <a class="tlink" id="exploreLink" href="#" hidden title="Open this run, at this moment, in the explorer">Explorer</a>
    <span class="timemode" id="timemode" data-mode="replay" hidden role="group" aria-label="Time mode"><button type="button" class="tm-badge" id="tm-badge" aria-pressed="false"></button><span class="num behind" id="tm-behind" aria-live="polite"></span><button class="mini" id="tm-golive" hidden title="Follow the run's edge again">Return to live</button></span>
    <span class="chip" id="runinfo"></span>
    <button class="pick-btn" id="exportBtn" disabled aria-haspopup="dialog">Export</button>
    <button class="icon-btn" id="helpBtn" title="Keyboard shortcuts (?)"><svg class="i" data-i="key"></svg></button>
    <span data-slot="theme"><button class="icon-btn" id="themeBtn" title="Theme"></button></span>
  </header>

  <aside class="left" id="left">
    <section class="region">
      <div class="rhead">
        <span class="rtitle">Streams</span>
        <label class="search"><svg class="i" data-i="search" style="width:12px;height:12px"></svg><input id="q" placeholder="Search" aria-label="Search streams"><span class="kbd">/</span></label>
        <button class="icon-btn" id="filterBtn" title="Filter"><svg class="i" data-i="funnel"></svg></button>
        <button class="icon-btn" id="collapseBtn" title="Collapse all"><svg class="i" data-i="collapse"></svg></button>
      </div>
      <div class="tree" id="tree" role="tree" aria-label="Streams" tabindex="0"></div>
    </section>
    <div class="split" id="split" title="Drag to resize"></div>
    <section class="props" id="props" aria-label="Stream properties"></section>
  </aside>

  <main class="view" id="stage">
    <div class="vhead">
      <span class="vt" id="vt"></span>
      <span class="grow"></span>
      <button type="button" class="vbtn" id="beliefBtn" aria-pressed="false" aria-label="Belief" aria-keyshortcuts="B" title="Show the robot's belief beside the truth: its pose, its track, the see-through body and the line between them (B). In the map frame the robot is the belief."><svg class="i" data-i="pose"></svg><span class="vbtn-t">Belief</span></button>
      <button type="button" class="vbtn" id="sigBtn" hidden aria-pressed="false" aria-label="Signals" title="Signals: the robot's values as charts, with the joints' limits, over the view"><svg class="i" data-i="signals"></svg><span class="vbtn-t">Signals</span></button>
      <span class="timemode jumps" id="jumps" hidden role="group" aria-label="Jump between events"><button class="mini" id="jprev" title="Previous event of the chosen kind (,)" aria-label="Previous event"><svg class="i" data-i="left" style="width:12px;height:12px"></svg></button><button class="mini" id="jkind" title="The kind of event , and . jump to" aria-haspopup="true">any</button><button class="mini" id="jnext" title="Next event of the chosen kind (.)" aria-label="Next event"><svg class="i" data-i="right" style="width:12px;height:12px"></svg></button></span>
      <button class="icon-btn" id="paletteBtn" title="Command palette (Ctrl+K)" aria-label="Command palette" aria-keyshortcuts="Control+K Meta+K"><svg class="i" data-i="command"></svg></button>
      <button class="icon-btn" id="layBtn" title="Panels and layouts" aria-label="Layout" aria-haspopup="true" aria-expanded="false" aria-controls="lay-menu"><svg class="i" data-i="panels"></svg></button>
      <button class="icon-btn" id="ovBtn" title="Overlays"><svg class="i" data-i="layers"></svg></button>
      <button class="icon-btn" id="fitBtn" title="Fit the run (F)"><svg class="i" data-i="fit"></svg></button>
    </div>
    <svg class="gizmo" id="gizmo" viewBox="0 0 56 56" aria-hidden="true"></svg>
    <div class="vcorner"><div class="scale" id="scale" hidden></div><div class="legend" id="legend"></div></div>
    <div class="readout" id="readout">x —  y — m</div>
    <div class="sigview" id="sigview" hidden aria-label="Signals"></div>
    <div class="eyecone" id="eyecone" hidden><i></i></div>
    <div class="eyehud" id="eyehud" hidden><div class="hudbox" id="hudtxt"></div><div class="hudraw">DEPTH 8×8 · mm<canvas id="hudcv" width="8" height="8"></canvas></div></div>
  </main>

  <aside class="right region" id="insp">
    <div class="tabs" role="tablist">
      <button class="tab" role="tab" aria-selected="true" id="tabMoment">Moment</button>
      <button class="tab" role="tab" aria-selected="false" id="tabSel">Selection</button>
      <button class="tab" role="tab" aria-selected="false" id="tabExplore">Explore</button>
      <button class="tab" role="tab" aria-selected="false" id="tabDecided">Decided</button>
      <span class="grow"></span>
    </div>
    <div class="props" id="inspBody"></div>
    <div class="explore" id="explore" hidden></div>
  </aside>

  <section class="tl" id="tl" aria-label="Timeline">
    <div class="transport">
      <button class="icon-btn" id="tFirst" title="Start (Home)"><svg class="i" data-i="first"></svg></button>
      <button class="icon-btn" id="tPrev" title="Previous tick (←)"><svg class="i" data-i="left"></svg></button>
      <button class="play" id="playBtn" title="Play (Space)"></button>
      <button class="icon-btn" id="tNext" title="Next tick (→)"><svg class="i" data-i="right"></svg></button>
      <button class="icon-btn" id="tLast" title="End (End)"><svg class="i" data-i="last"></svg></button>
      <span class="tfield num" id="tfT" title="Drag to scrub, click to type"><input id="tin" aria-label="Time in seconds" value="0.00"><span class="u">s</span></span>
      <span class="tfield tick num" id="tfK" title="Tick: drag to scrub, click to type"><span class="u">tick</span><input id="kin" aria-label="Tick (1-based)" value="1"><span class="u" id="kn">of 0</span></span>
    </div>
    <div class="tlopts">
      <button class="mini" id="speedBtn" title="Playback speed (Shift+↑/↓)">1×<svg class="i" data-i="down" style="width:11px;height:11px"></svg></button>
      <button class="mini" id="loopBtn" aria-pressed="false" title="Loop"><svg class="i" data-i="repeat" style="width:12px;height:12px"></svg></button>
      <button class="mini" id="detBtn" title="Which detectors the analysis runs (the Found lane)" aria-haspopup="dialog">Detectors <span class="mono" id="detN">–</span><svg class="i" data-i="down" style="width:11px;height:11px"></svg></button>
      <button class="mini" id="kindsBtn" title="Event kinds shown">Events <span class="mono" id="kindsN">0</span><svg class="i" data-i="down" style="width:11px;height:11px"></svg></button>
      <span class="grow"></span>
      <button class="mini" id="lanesBtn" aria-pressed="true" title="Data rows, one per stream"><svg class="i" data-i="rows" style="width:12px;height:12px"></svg>Rows</button>
    </div>
    <div class="ruler" id="ruler"></div>
    <div class="mlane" id="mlane"></div>
    <div class="alabel" id="alabel" hidden>Alarms <span class="mono" id="alarmsN">0</span></div>
    <div class="mlane alane" id="alane" hidden></div>
    <div class="alabel flabel" id="flabel" hidden><span id="flname">Found <span class="mono" id="foundN">0</span></span></div>
    <div class="mlane flane" id="flane" hidden></div>
    <div class="alabel plabel" id="plabel" hidden>Problems <span class="mono" id="problemsN">0</span></div>
    <div class="mlane plane" id="plane" hidden></div>
    <div class="alabel clabel" id="clabel" hidden>Clearance</div>
    <div class="mlane clane" id="clane" hidden></div>
    <div class="lanes" id="lanes"><div class="lanes-l" id="lanesL"></div><div class="dlanes" id="dlanes"></div></div>
    <div class="tlfill-l"></div>
    <div class="range" id="range"><div class="bar" id="rbar"></div></div>
    <div class="overlay" id="overlay"><div class="ph" id="ph"><span class="head">0.00 s</span></div></div>
  </section>

  <section class="scenespage" id="scenespage"></section>

  <footer class="status">
    <span>Space play · ←/→ step · , . events · H hide · / search · ? keys</span>
    <span class="mono" id="st-run"></span>
    <span id="st-live"></span>
  </footer>
</div>
<div class="tip" id="tip" hidden></div>`;
