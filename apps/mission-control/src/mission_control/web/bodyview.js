// The body of the robot on the robot page (RFC-0024 step 2, RFC-0023 D4, look-and-feel U21): libs/web's body component on the shared 3D stage
// (floor, contact shadow, theme lights, tone mapping, faded grid; z up), posed from the robot's live joint angles, each joint coloured by its
// worst live alarm. Camera presets, Fit robot, an x-ray and a Labels toggle sit over the view, with a dot on each part and labels with leader lines
// (bodylabels.js); the parts of the body (bodyparts.js) are listed in the strip under it and one at a time on the part sheet beside it (bodypanels.js). A module, loaded by app.js only when a robot with a description is opened, so the
// overview (a phone's first page) never fetches three.js or the stage.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { createBody, jointStates, tokenColors } from '/lib/body/body.js';
import { createStage, STAGE_LAYER } from '/lib/stage/stage.js';
import { presetPose, fitPose, moveTo } from '/lib/stage/camera.js';
import { buildParts, simOf } from './bodyparts.js';
import { createPanels } from './bodypanels.js';
import { createOverlay } from './bodylabels.js';

let view = null;      // the one mounted body: { id, box, body, renderer, camera, controls, stage, shadow, pose, states, ... }
let turn = 0;         // each mount and unmount takes the next number: a mount that finished after a later one began was superseded, and makes no view

// after the top view the camera keeps z up, tipped this far (rad) off the vertical so the orbit has a defined azimuth (as the Observatory's views do)
const POLE_TILT = 5e-4;
const Z_UP = [0, 0, 1];
const PRESETS = [['front3q', 'Front ¾'], ['top', 'Top'], ['front', 'Front'], ['side', 'Side']];
// the robot faces +x; the view opens on its front, a little to its right and above (the shared iso looks at its back)
const FRONT3Q = [7.5, -5.5, 5];
const fitTo = (v, b, name) => fitPose(v.camera, b, name === 'front3q' ? { dir: FRONT3Q } : { preset: name });

// the grid's metres per line: about ten to twenty lines across the floor, whatever the robot's size
const gridStep = (half) => [0.02, 0.05, 0.1, 0.25, 0.5, 1].find((s) => half / s <= 10) ?? 1;

// A frame is two jobs: the GL render, which is what costs (the duck is 800k triangles, 300 ms a frame in software GL), and the placement of the labels, which is
// DOM only. A request says which it needs; the render is asked for only when a pixel can differ (docs/wip/RENDER-PERF.md).
const GL = 1, PLACE = 2;
// a joint that moved less than this since it was last posed (rad: 10 micrometres on a duck's link) is not drawn; the next move is measured from what was drawn
const POSE_EPS = 1e-4;

function render(v) {
  const { renderer, scene, camera, box } = v;
  const w = box.clientWidth, h = box.clientHeight;
  if (w && h) {
    if (renderer.domElement.width !== Math.round(w * renderer.getPixelRatio()) || renderer.domElement.height !== Math.round(h * renderer.getPixelRatio())) renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  v.shadow.update();
  renderer.render(scene, camera);
  v.frames++;
}

function place(v) {
  const { box } = v;
  const w = box.clientWidth;
  v.labels = v.labelsUser ?? w >= 640;                            // labels need room: off on a phone until the viewer asks, on a desktop until they say no
  v.overlay.setLabels(v.labels);
  if (v.parts && v.shown) v.overlay.place(anchors(v), box.clientWidth, box.clientHeight, v.rank, { sel: v.sel, hover: v.hover, rds: v.shown.rds, sim: simOf(v.ctx.robot), bottom: v.foot ? v.foot.offsetHeight + 16 : undefined });
}

// where each part is on the screen, in pixels of the view: its link's middle on the model (a sensor: its mount from the profile, in the root link's frame)
function anchors(v) {
  const W = v.box.clientWidth, H = v.box.clientHeight, out = new Map(), p3 = new THREE.Vector3();
  v.camera.updateMatrixWorld(true);
  for (const part of v.parts) {
    const at = v.local.get(part.id);
    if (!at) { out.set(part.id, { ok: false }); continue; }
    v.body.links[at.link].localToWorld(p3.copy(at.point));
    p3.project(v.camera);
    out.set(part.id, { approx: !!at.approx, x: (p3.x + 1) / 2 * W, y: (1 - p3.y) / 2 * H, ok: p3.z < 1 && Math.abs(p3.x) <= 1.05 && Math.abs(p3.y) <= 1.05 });
  }
  return out;
}

// each part's anchor point in its link's frame, and the order parts earn a label in: sensors, the root, then the joints by the size of their link
function locate(v) {
  const box = new THREE.Box3(), one = new THREE.Box3(), size = new THREE.Vector3(), local = new Map(), big = new Map();
  for (const part of v.parts) {
    const g = v.body.links[part.link];
    if (!g) continue;
    box.makeEmpty();
    for (const m of g.children) { m.updateMatrix(); if (!m.geometry.boundingBox) m.geometry.computeBoundingBox(); box.union(one.copy(m.geometry.boundingBox).applyMatrix4(m.matrix)); }
    big.set(part.id, box.isEmpty() ? 0 : box.getSize(size).length());
    const m = part.kind === 'sensor' ? part.sensor.mount : null;
    if (m && [m.x_m, m.y_m, m.z_m].every(Number.isFinite)) local.set(part.id, { link: part.link, point: new THREE.Vector3(m.x_m, m.y_m, m.z_m) });
    else if (!box.isEmpty()) local.set(part.id, { link: part.link, point: box.getCenter(new THREE.Vector3()), approx: part.kind === 'sensor' });      // a sensor the profile gives no mount sits at its link's middle, drawn dashed
  }
  v.local = local;
  const tier = (p) => (p.kind === 'sensor' ? 0 : p.kind === 'root' ? 1 : 2);
  v.rank = [...v.parts].sort((a, b) => tier(a) - tier(b) || (big.get(b.id) || 0) - (big.get(a.id) || 0)).map((p) => p.id);
}

function frame(v, what = GL | PLACE) {
  if (what & GL) render(v);
  place(v);
}

function draw(v, what = GL | PLACE) {
  v.need |= what;
  if (v.queued) return;
  v.queued = true;
  requestAnimationFrame(() => { v.queued = false; const need = v.need; v.need = 0; if (view === v) frame(v, need); });
}

const robotBox = (v) => new THREE.Box3().setFromObject(v.body.root);

// z up again from where the camera is; a view straight down is tipped POLE_TILT off the vertical so orbiting goes on around z
function level(v) {
  const t = v.controls.target.toArray(), p = v.camera.position.toArray(), off = p.map((x, i) => x - t[i]), d = Math.hypot(...off);
  let pose = { position: p, target: t, up: Z_UP };
  if (Math.abs(off[2]) / d > 1 - 1e-6) {
    const sgn = Math.sign(off[2]);
    pose = { position: [t[0], t[1] - sgn * Math.sin(POLE_TILT) * d, t[2] + sgn * Math.cos(POLE_TILT) * d], target: t, up: Z_UP };
  }
  moveTo(v.camera, v.controls, pose, { ms: 0 });
}

function go(v, pose, preset) {
  v.cancel?.();
  v.moving = true;
  v.preset = preset;
  syncTools(v);
  const done = () => { v.moving = false; v.cancel = null; if (pose.up && pose.up[2] < 0.999) level(v); draw(v); };
  const stop = moveTo(v.camera, v.controls, pose, { onDone: done });
  if (v.moving) v.cancel = () => { stop(); v.moving = false; v.cancel = null; };      // under reduced motion done() has run already
}

function lookDir(v) {
  const off = v.camera.position.clone().sub(v.controls.target);
  return off.length() > 1e-9 ? off.normalize().toArray() : null;
}

function fitRobot(v) {
  const b = robotBox(v);
  if (b.isEmpty()) return;
  frame(v);                                                       // the aspect is the pane's now
  go(v, fitPose(v.camera, b, { dir: lookDir(v) ?? FRONT3Q }), v.preset);
}

function setPreset(v, name) {
  const b = robotBox(v);
  if (b.isEmpty()) return;
  frame(v);
  go(v, fitTo(v, b, name), name);
}

function syncTools(v) {
  for (const b of v.tools.querySelectorAll('[data-preset]')) b.setAttribute('aria-pressed', String(b.dataset.preset === v.preset));
  v.xrayBtn.setAttribute('aria-pressed', String(v.xray));
  v.labelsBtn.setAttribute('aria-pressed', String(v.labels));
}

// how the body is drawn: see-through when the viewer asks (x-ray), ghosted (dimmed, the same see-through) while a part is pointed at so the lit part and
// its dots stand out, else solid
function drawStyle(v) {
  const mode = v.xray ? 'xray' : v.hover != null ? 'ghost' : 'solid';
  if (mode === v.mode) return false;
  v.mode = mode;
  v.body.setStyle({ mode });
  return true;
}

function setXray(v, on) {
  v.xray = on;
  drawStyle(v);
  syncTools(v);
  draw(v);
}

// the model lights the part the pointer is on, in orange; a pinned part keeps its orange on its tile, label, dot and leader but not on the model, so the
// health colour of a joint an alarm names stays readable on it
function refresh(v) {
  if (!v.parts || !v.ctx) return;
  const part = v.hover != null ? v.parts.find((p) => p.id === v.hover) : null;
  const lit = part && part.kind !== 'sensor' ? part.link : null;
  const moved = lit !== v.litLink;
  v.litLink = lit;
  if (moved) v.body.highlight(v.litLink, { color: tokenColors().alert });
  const restyled = drawStyle(v);
  v.shown = v.panels.paint(v.parts, { ...v.ctx, sel: v.sel, hover: v.hover, states: v.states });
  v.overlay.paint(v.shown.rds, v.shown.lts, { sel: v.sel, hover: v.hover, sim: simOf(v.ctx.robot) });
  draw(v, moved || restyled ? GL | PLACE : PLACE);          // a pinned part or new readouts change the labels, not the body
}

function pick(v, id) { v.sel = id; refresh(v); }
function hover(v, id) { if (v.hover !== id) { v.hover = id; refresh(v); } }

function tools(v) {
  const bar = document.createElement('div');
  bar.className = 'bodytools'; bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-label', 'Camera and view');
  const btn = (text, attrs, title) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'ui-btn'; b.textContent = text; b.title = title;
    for (const [k, val] of Object.entries(attrs)) b.setAttribute(k, val);
    return b;
  };
  for (const [k, t] of PRESETS) bar.append(btn(t, { 'data-preset': k, 'aria-pressed': 'false' }, `${t} view`));
  bar.append(btn('Fit robot', { 'data-act': 'fit' }, 'Frame the whole robot'));
  v.xrayBtn = btn('X-ray', { 'data-act': 'xray', 'aria-pressed': 'false' }, 'See through the body');
  v.labelsBtn = btn('Labels', { 'data-act': 'labels', 'aria-pressed': 'false' }, 'Name each part on the model');
  bar.append(v.xrayBtn, v.labelsBtn);
  bar.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.preset) setPreset(v, b.dataset.preset);
    else if (b.dataset.act === 'fit') fitRobot(v);
    else if (b.dataset.act === 'xray') setXray(v, !v.xray);
    else if (b.dataset.act === 'labels') { v.labelsUser = !v.labels; v.labels = v.labelsUser; syncTools(v); frame(v); }
  });
  v.tools = bar;
}

// the stage follows the page's theme: its tokens, the lights, and the health colours (which are status tokens)
function retheme(v) {
  v.stage.setTheme();
  v.body.health(v.states, tokenColors());
  refresh(v);
  draw(v);                                                        // the colours of the body changed whatever the parts say
}

// Mount the body of robot `id` (its description `desc`, meshes under API `api`) in `box`; the same robot again keeps what is there.
export async function mount(box, id, desc, api, init) {
  if (view?.id === id && view.box === box) return;
  unmount();
  const mine = turn;
  const body = await createBody(THREE, desc, api, init);
  // superseded (a later mount or an unmount began while the meshes loaded), or the pane was hidden meanwhile: nothing was made but the body, which is let go
  if (mine !== turn || box.closest('[hidden]')) { body.dispose(); return; }
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.domElement.setAttribute('aria-label', 'The robot\'s body, drag to turn it');
  const scene = new THREE.Scene();
  scene.add(body.root);
  body.pose({});
  const feet = new THREE.Box3().setFromObject(body.root);
  if (!feet.isEmpty()) body.root.position.z -= feet.min.z;         // the lowest point stands on the floor
  const bounds = new THREE.Box3().setFromObject(body.root), centre = bounds.getCenter(new THREE.Vector3()), size = bounds.getSize(new THREE.Vector3());
  const half = Math.max(0.5, 2 * Math.max(size.x, size.y));
  const stage = createStage(THREE, scene, renderer, { bounds: [centre.x - half, centre.x + half, centre.y - half, centre.y + half], step: gridStep(half) });
  const shadow = stage.contactShadow(body.root);
  const camera = new THREE.PerspectiveCamera(35, 1, 0.01, 50);
  camera.up.set(...Z_UP);                                         // a description is z up
  camera.layers.enable(STAGE_LAYER);
  const controls = new OrbitControls(camera, renderer.domElement);
  const v = { id, desc, box, body, renderer, scene, camera, controls, stage, shadow, pose: {}, states: {}, queued: false, need: 0, frames: 0, posed: {}, healthSig: null, preset: 'front3q', xray: false, mode: 'solid', moving: false, cancel: null, parts: null, ctx: null, sel: null, hover: null, shown: null, litLink: null, labels: false, labelsUser: null, local: new Map(), rank: [] };
  tools(v);
  v.panels = createPanels({ sheet: document.getElementById('rp-partsheet'), strip: document.getElementById('rp-strip'), glance: document.getElementById('rp-glance') },
    { pick: (pid) => pick(v, pid), hover: (pid) => hover(v, pid) });
  controls.addEventListener('change', () => draw(v));
  controls.addEventListener('start', () => { v.cancel?.(); v.preset = null; syncTools(v); });     // a hand on the view stops a move and leaves the preset
  v.watch = new ResizeObserver(() => draw(v));
  v.watch.observe(box);
  v.theme = new MutationObserver(() => retheme(v));
  v.theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  v.media = matchMedia('(prefers-color-scheme: dark)');
  v.mediaFn = () => retheme(v);
  v.media.addEventListener('change', v.mediaFn);
  box.replaceChildren(renderer.domElement);
  v.overlay = createOverlay(box, { pick: (pid) => pick(v, pid), hover: (pid) => hover(v, pid) });
  const foot = document.createElement('div');
  foot.className = 'bodyfoot';
  foot.append(v.overlay.legend, v.tools);
  box.append(foot);
  v.foot = foot;
  pointing(v);
  view = v;
  controls.target.copy(centre);
  frame(v);                                                       // the aspect is the pane's before the first fit
  moveTo(camera, controls, fitPose(camera, bounds, { dir: FRONT3Q }), { ms: 0 });
  syncTools(v);
  draw(v);
}

// the model answers the pointer too: the part under it lights, and a click that was not a drag pins it
function pointing(v) {
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2(), cv = v.renderer.domElement;
  const under = (e) => {
    const r = cv.getBoundingClientRect();
    ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, v.camera);
    const hit = ray.intersectObjects(Object.values(v.body.links).filter((g) => g.visible), true)[0];
    const link = hit && hit.object.userData.link;
    const part = link && v.parts && v.parts.find((p) => p.kind !== 'sensor' && p.link === link);
    return part ? part.id : null;
  };
  let down = null;
  cv.addEventListener('pointermove', (e) => { if (!e.buttons && v.parts) hover(v, under(e)); });
  cv.addEventListener('pointerleave', () => hover(v, null));
  cv.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  cv.addEventListener('click', (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const id = under(e);
    if (id != null) pick(v, id);
  });
}

// pin a part from outside the view (a row of the joints table): true when the robot has such a part
export function select(id) {
  if (!view || !view.parts || !view.parts.some((p) => p.id === id)) return false;
  pick(view, id);
  return true;
}

export function unmount() {
  turn++;
  if (!view) return;
  const v = view;
  view = null;
  v.cancel?.();
  v.media.removeEventListener('change', v.mediaFn);
  v.theme.disconnect();
  v.watch.disconnect();
  v.panels.clear();
  v.overlay.dispose();
  v.shadow.dispose();
  v.stage.dispose();
  v.body.dispose();
  v.controls.dispose();
  v.renderer.dispose();
  v.box.replaceChildren();
}

// The live joint angles ({ name: radians }) and the alarms ([{ t, a }], wall seconds) of the robot, now: pose and colour the body. Returns the
// joints that are not ok, { joint: { state, anomaly } }, for the page to say in words.
export function update(joints, alarms, now, within, ctx) {
  if (!view) return {};
  const states = jointStates(alarms, now, within);
  view.pose = joints || {};
  // the body is posed and drawn again only when a joint moved or a joint's health changed: the robot's state arrives several times a second whether or not it did
  const names = new Set([...Object.keys(view.pose), ...Object.keys(view.posed)]);
  const moved = [...names].some((n) => (typeof view.pose[n] === 'number') !== (typeof view.posed[n] === 'number') || Math.abs(view.pose[n] - view.posed[n]) > POSE_EPS);
  const sig = JSON.stringify(states);
  const recoloured = sig !== view.healthSig;
  if (moved) { view.posed = { ...view.pose }; view.body.pose(view.pose); }
  if (recoloured) { view.healthSig = sig; view.body.health(states, tokenColors()); }
  view.states = states;
  if (ctx) {
    view.ctx = { ...ctx, alarms, now, within };
    if (!view.parts) {
      view.parts = buildParts(view.desc, ctx.robot);
      view.overlay.build(view.parts);
      locate(view);
      view.sel = (view.parts.find((p) => p.kind === 'joint' && ctx.status && ctx.status.joints && typeof ctx.status.joints[p.joint] === 'number') || view.parts[0] || {}).id ?? null;
    }
    refresh(view);
  }
  if (moved || recoloured) draw(view);
  return states;
}

// what is drawn, for this repository's tests: the parts, the meshes, the extent in metres, the joints last posed with, each link's turn, each joint's state and colour
export function state() {
  if (!view) return null;
  const size = new THREE.Box3().setFromObject(view.body.root).getSize(new THREE.Vector3());
  return { drawn: view.body.drawn(), frames: view.frames, meshes: Object.values(view.body.links).reduce((n, g) => n + g.children.length, 0), size: [size.x, size.y, size.z], pose: view.pose, joints: view.body.healthOf(),
    stage: stageState(view), camera: cameraState(view), xray: view.xray, style: view.body.style().mode, parts: (view.parts || []).map((p) => p.id), selected: view.sel, hover: view.hover, lit: view.litLink ?? null, overlay: view.overlay.state(), labels: view.labels,
    links: Object.fromEntries(Object.entries(view.body.links).map(([n, g]) => [n, { quat: [g.quaternion.w, g.quaternion.x, g.quaternion.y, g.quaternion.z].map((x) => +x.toFixed(5)) }])) };
}

function stageState(v) {
  const lights = [];
  v.scene.traverse((o) => { if (o.isLight) lights.push(o.type); });
  return { floor: v.stage.floor.visible && v.stage.floor.parent === v.scene, grid: v.stage.grid.visible, shadow: v.shadow.visible, shadowOpacity: v.shadow.mesh.material.opacity,
    lights, toneMapping: v.renderer.toneMapping, neutral: v.renderer.toneMapping === THREE.NeutralToneMapping, cameraSeesStage: ((v.camera.layers.mask >> STAGE_LAYER) & 1) === 1, tokens: v.stage.tokens };
}

// where the camera is, what it looks at, its up, the preset, and the robot's box in normalised device coordinates (inside: every corner in view)
function cameraState(v) {
  const b = robotBox(v), lo = [Infinity, Infinity], hi = [-Infinity, -Infinity];
  v.camera.updateMatrixWorld(true);
  for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) for (const z of [b.min.z, b.max.z]) {
    const p = new THREE.Vector3(x, y, z).project(v.camera);
    lo[0] = Math.min(lo[0], p.x); hi[0] = Math.max(hi[0], p.x); lo[1] = Math.min(lo[1], p.y); hi[1] = Math.max(hi[1], p.y);
  }
  return { position: v.camera.position.toArray(), target: v.controls.target.toArray(), up: v.camera.up.toArray(), preset: v.preset, moving: v.moving,
    ndc: { min: lo, max: hi, inside: lo.every((x) => x >= -1) && hi.every((x) => x <= 1), height: (hi[1] - lo[1]) / 2, width: (hi[0] - lo[0]) / 2 } };
}
