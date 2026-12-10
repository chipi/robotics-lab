import * as THREE from 'three';
import { gapCells } from '../shell/gaps.js';
import { LANDMARK_MIN } from '../shell/semantic.js';
import { problemSpans, withEvaluatedContacts } from '../shell/problems.js';
import { readStageTokens, parseColor } from '/lib/stage/stage.js';

// The scene's colours, read from the tokens (--data-*, --axis-*, --scene-*, --hud-*, --status-*) by readPalette: CSS text (THREE.Color takes
// it), read again on a theme change. The semantic map's (--data-object and the four after it, RFC-0016) do not change with the theme; the legend uses the same tokens.
export const C = { depth: {} };
export function readPalette(el = document.documentElement) {
  const cs = getComputedStyle(el), v = (n) => cs.getPropertyValue('--' + n).trim(), t = readStageTokens(el), fill = parseColor(THREE, t.boxFill);
  Object.assign(C, {
    belief: v('data-belief'), truth: v('data-truth'), plan: v('data-plan'), obst: v('data-obstacle'), drop: v('data-drop'), hazard: v('data-hazard'), occ: v('data-occupied'),
    object: v('data-object'), landmark: v('data-landmark'), seen: v('data-seen'), wedge: v('data-wedge'), area: v('data-area'),
    free: v('data-free'), contact: v('data-contact'), ring: v('data-ring'), x: v('axis-x'), y: v('axis-y'), z: v('axis-z'), box: v('data-box'), grid: t.grid, rel: t.rel, gap: v('data-gap'), fog: t.label,
    boxFill: [fill.color, fill.alpha], depth: { f: v('data-floor'), o: v('data-depth-obstacle'), v: v('data-depth-overhead'), b: v('data-depth-below') },
    mask: v('text-on-solid'), error: v('status-error'), warn: v('status-warn'), dim: v('text-2'), label: t.label, pill: v('hud-bg'), pillText: v('hud-strong'), tight: v('text-1'),
  });
  return t;
}
const col = (hex) => new THREE.Color(hex);
// everything but the faint fills is transparent, so it is drawn after them (renderOrder) and never tinted by them
const lineMat = (hex) => new THREE.LineBasicMaterial({ color: hex, transparent: true, toneMapped: false });
const dashMat = (hex) => new THREE.LineDashedMaterial({ color: hex, dashSize: 0.06, gapSize: 0.04, transparent: true, toneMapped: false });
const fillMat = (hex, opacity) => new THREE.MeshBasicMaterial({ color: hex, transparent: true, opacity, side: THREE.DoubleSide, depthTest: false, depthWrite: false, toneMapped: false });
const fillMesh = (tri, hex, opacity) => {
  const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(tri, 3));
  const m = new THREE.Mesh(g, fillMat(hex, opacity));
  m.renderOrder = -10; m.frustumCulled = false;
  return m;
};

// WebGL draws every line one pixel wide, so a polyline with a width (and dashes) is a strip of quads that a vertex
// shader widens in screen space; the width stays in pixels when zooming. range(i0, n) draws points i0 .. i0+n-1.
// RES is the size in pixels of the pane being drawn; the views set it before each pane.
export const RES = { value: new THREE.Vector2(1, 1) };
const THICK_VS = `
attribute vec3 pb; attribute vec2 corner; attribute vec2 dist;
uniform vec2 res; uniform float width;
varying float vD;
void main() {
  vec4 A = projectionMatrix * modelViewMatrix * vec4(position, 1.0), B = projectionMatrix * modelViewMatrix * vec4(pb, 1.0);
  // a perspective camera (the eye) stands where lines begin: the part of a segment behind it is cut at the near side, not projected
  if (A.w < 0.02 && B.w < 0.02) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  if (A.w < 0.02) A = mix(A, B, (0.02 - A.w) / (B.w - A.w));
  if (B.w < 0.02) B = mix(B, A, (0.02 - B.w) / (A.w - B.w));
  vec2 sa = A.xy / A.w * res * 0.5, sb = B.xy / B.w * res * 0.5, d = sb - sa;
  float L = length(d); d = L > 1e-4 ? d / L : vec2(1.0, 0.0);
  vec2 off = (vec2(-d.y, d.x) * corner.y + d * (corner.x * 2.0 - 1.0)) * width * 0.5;
  vec4 P = mix(A, B, corner.x);
  gl_Position = vec4(P.xy + off / (res * 0.5) * P.w, P.zw);
  vD = mix(dist.x, dist.y, corner.x);
}`;
const THICK_FS = `
uniform vec3 color; uniform float dash, gap;
varying float vD;
void main() {
  if (dash > 0.0 && mod(vD, dash + gap) > dash) discard;
  gl_FragColor = vec4(color, 1.0);
  #include <colorspace_fragment>
}`;
class ThickLine extends THREE.Mesh {
  constructor(hex, width, dash = 0, gap = 0) {
    super(new THREE.BufferGeometry(), new THREE.ShaderMaterial({ vertexShader: THICK_VS, fragmentShader: THICK_FS, transparent: true, depthWrite: false, side: THREE.DoubleSide,
      uniforms: { res: RES, width: { value: width }, color: { value: new THREE.Color(hex) }, dash: { value: dash }, gap: { value: gap } } }));
    this.frustumCulled = false;
    this.made = 0; this.cap = 0; this.acc = 0;
    this._grow(64);
  }
  _grow(cap) {
    const mk = (T, size, old) => { const a = new T(cap * size); if (old) a.set(old); return a; };
    this.P = mk(Float32Array, 12, this.P); this.Q = mk(Float32Array, 12, this.Q); this.K = mk(Float32Array, 8, this.K); this.D = mk(Float32Array, 8, this.D);
    this.idx = mk(Uint32Array, 6, this.idx);
    this.cap = cap;
    const g = this.geometry;
    g.setAttribute('position', new THREE.BufferAttribute(this.P, 3)); g.setAttribute('pb', new THREE.BufferAttribute(this.Q, 3));
    g.setAttribute('corner', new THREE.BufferAttribute(this.K, 2)); g.setAttribute('dist', new THREE.BufferAttribute(this.D, 2));
    g.setIndex(new THREE.BufferAttribute(this.idx, 1));
  }
  // the polyline is pos[0 .. n); only the segments not made yet are made (appending costs what it adds)
  set(pos, n) {
    const m = Math.max(0, n - 1), cx = [0, 0, 1, 1], cy = [-1, 1, 1, -1];
    if (m > this.cap) this._grow(Math.max(m, this.cap * 2));
    const { P, Q, K, D, idx } = this;
    for (let k = this.made; k < m; k++) {
      const len = Math.hypot(pos[k * 3 + 3] - pos[k * 3], pos[k * 3 + 4] - pos[k * 3 + 1], pos[k * 3 + 5] - pos[k * 3 + 2]);
      for (let c = 0; c < 4; c++) {
        const v = k * 4 + c;
        P.set(pos.subarray(k * 3, k * 3 + 3), v * 3); Q.set(pos.subarray(k * 3 + 3, k * 3 + 6), v * 3);
        K[v * 2] = cx[c]; K[v * 2 + 1] = cy[c]; D[v * 2] = this.acc; D[v * 2 + 1] = this.acc + len;
      }
      this.acc += len;
      for (let q = 0; q < 6; q++) idx[k * 6 + q] = k * 4 + [0, 1, 2, 0, 2, 3][q];
    }
    this.made = Math.max(this.made, m);
    const g = this.geometry;
    for (const name of ['position', 'pb', 'corner', 'dist']) g.getAttribute(name).needsUpdate = true;
    g.index.needsUpdate = true;
  }
  // segment k joins points k and k+1 of pos: made when both are there, wherever they are in the run
  seg(pos, k) {
    if (k >= this.cap) this._grow(Math.max(k + 1, this.cap * 2));
    const { P, Q, K, D, idx } = this, cx = [0, 0, 1, 1], cy = [-1, 1, 1, -1];
    for (let c = 0; c < 4; c++) {
      const v = k * 4 + c;
      P.set(pos.subarray(k * 3, k * 3 + 3), v * 3); Q.set(pos.subarray(k * 3 + 3, k * 3 + 6), v * 3);
      K[v * 2] = cx[c]; K[v * 2 + 1] = cy[c]; D[v * 2] = 0; D[v * 2 + 1] = 0;
    }
    for (let q = 0; q < 6; q++) idx[k * 6 + q] = k * 4 + [0, 1, 2, 0, 2, 3][q];
  }
  flush() {
    const g = this.geometry;
    for (const name of ['position', 'pb', 'corner', 'dist']) g.getAttribute(name).needsUpdate = true;
    g.index.needsUpdate = true;
  }
  setWidth(w) { this.material.uniforms.width.value = w; }
  range(i0, n) { this.geometry.setDrawRange(i0 * 6, Math.max(0, n - 1) * 6); }
  raycast() {}
}

// a typed array that doubles when it is full: what a run being appended to is packed into
class Grow {
  constructor(T, stride, cap = 512) { this.T = T; this.s = stride; this.a = new T(cap * stride); }
  need(n) {
    if (n * this.s <= this.a.length) return;
    const b = new this.T(Math.max(n, (this.a.length / this.s) * 2) * this.s);
    b.set(this.a); this.a = b;
  }
}
// the attribute follows its array: replaced when the array was reallocated, else marked for upload
function sync(geom, name, G, size) {
  const at = geom.getAttribute(name);
  if (!at || at.array !== G.a) geom.setAttribute(name, new THREE.BufferAttribute(G.a, size)); else at.needsUpdate = true;
  geom.boundingSphere = null;
}

function segs(pos, hex) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  return new THREE.LineSegments(g, lineMat(hex));
}

function dashed(pos, hex) {
  const l = segs(pos, hex);
  l.material = dashMat(hex);
  l.computeLineDistances();
  return l;
}

// the top and the four sides of a box, as triangles (the bottom sits on the floor)
function boxFaces(out, b, z0, z1) {
  const c = Math.cos(b.yaw), s = Math.sin(b.yaw);
  const p = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => {
    const x = i * b.hx, y = j * b.hy;
    return [b.cx + c * x - s * y, b.cy + s * x + c * y];
  });
  out.push(...p[0], z1, ...p[1], z1, ...p[2], z1, ...p[0], z1, ...p[2], z1, ...p[3], z1);
  for (let k = 0; k < 4; k++) {
    const [ax, ay] = p[k], [bx, by] = p[(k + 1) % 4];
    out.push(ax, ay, z0, bx, by, z0, bx, by, z1, ax, ay, z0, bx, by, z1, ax, ay, z1);
  }
}

function boxEdges(out, b, z0, z1) {
  const c = Math.cos(b.yaw), s = Math.sin(b.yaw);
  const p = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => {
    const x = i * b.hx, y = j * b.hy;
    return [b.cx + c * x - s * y, b.cy + s * x + c * y];
  });
  for (let k = 0; k < 4; k++) {
    const [ax, ay] = p[k], [bx, by] = p[(k + 1) % 4];
    out.push(ax, ay, z0, bx, by, z0, ax, ay, z1, bx, by, z1, ax, ay, z0, ax, ay, z1);
  }
}

// The scene in the world frame: boxes cut away at `cut` metres, stairs and the hazard in magenta.
// Two groups (the streams scene.boxes and scene.hazards) under one.
export function buildScene(sc, cut = 0.5) {
  const g = new THREE.Group(), boxes = new THREE.Group(), hazards = new THREE.Group();
  const gray = [], mag = [], hz = [], grayFill = [], magFill = [];
  for (const b of sc.boxes) {
    if (b.z0 >= cut) continue;
    const stair = b.name.startsWith('stair');
    boxEdges(stair ? mag : gray, b, b.z0, Math.min(b.z1, cut));
    boxFaces(stair ? magFill : grayFill, b, b.z0, Math.min(b.z1, cut));
  }
  const fill = [];
  for (const h of sc.hazards) {
    const r = h.corners;
    for (let k = 0; k < 4; k++) {
      const [ax, ay] = r[k], [bx, by] = r[(k + 1) % 4];
      hz.push(ax, ay, 0, bx, by, 0, ax, ay, -h.depth, bx, by, -h.depth, ax, ay, 0, ax, ay, -h.depth);
    }
    const q = [0, 1, 2, 0, 2, 3].map((k) => [...r[k], 0.002]);
    fill.push(...q.flat());
  }
  boxes.add(fillMesh(grayFill, C.boxFill[0], C.boxFill[1]), fillMesh(magFill, C.hazard, 0.12), segs(gray, C.box), segs(mag, C.hazard));
  hazards.add(dashed(hz, C.hazard));
  const fg = new THREE.BufferGeometry();
  fg.setAttribute('position', new THREE.Float32BufferAttribute(fill, 3));
  const hf = new THREE.Mesh(fg, fillMat(C.hazard, 0.12));
  hf.renderOrder = -10; hf.frustumCulled = false;
  hazards.add(hf);
  // the real hazards' rims again, over the robot's model (RFC-0013): drawn without depth, after the layers that tint the floor
  const over = new THREE.Group();
  for (const h of sc.hazards) {
    const t = new ThickLine(C.hazard, 2.5, 0.07, 0.05), r = h.corners;
    t.material.depthTest = false; t.renderOrder = 8;
    t.set(new Float32Array([...r, r[0]].flatMap(([x, y]) => [x, y, 0.004])), r.length + 1);
    t.range(0, r.length + 1);
    over.add(t);
  }
  g.add(boxes, hazards, over);
  g.fills = { 'fill.boxes': [boxes.children[0], boxes.children[1]], 'fill.hazards': [hf] };
  g.parts = { 'scene.boxes': boxes, 'scene.hazards': hazards, 'hazards.top': over };
  return g;
}

// a text label as a sprite that faces the camera: the HUD's pill (--hud-bg, --hud-strong: the same in both themes, so it reads on either). Its size is fixed on the
// screen (LABEL_PX tall, whatever the zoom or the distance), set at each draw for the pane being drawn: sized in metres it was a few pixels
// high at the default view's 11 m.
const LABEL_PX = 20, _lp = new THREE.Vector3();
// the metres one screen pixel covers at a point, in the pane being drawn (RES is its size)
const metresPerPx = (cam, p) => (cam.isOrthographicCamera ? (cam.top - cam.bottom) / cam.zoom / RES.value.y
  : (2 * Math.tan((cam.fov * Math.PI) / 360) * Math.max(0.01, -p.clone().applyMatrix4(cam.matrixWorldInverse).z)) / RES.value.y);
const MARKER_PX = 14;
function labelSprite(text, hex, prio = 0) {
  const c = document.createElement('canvas'), g = c.getContext('2d'), px = 28;
  g.font = `600 ${px}px ui-monospace, monospace`;
  const w = Math.ceil(g.measureText(text).width) + 20;
  c.width = w; c.height = px + 14;
  g.font = `600 ${px}px ui-monospace, monospace`;
  g.fillStyle = C.pill; g.beginPath(); g.roundRect(0, 0, c.width, c.height, 8); g.fill();
  g.strokeStyle = '#' + col(hex).getHexString(); g.lineWidth = 3; g.stroke();
  g.fillStyle = C.pillText; g.textBaseline = 'middle'; g.fillText(text, 10, c.height / 2 + 1);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthTest: false, depthWrite: false, toneMapped: false }));
  s.scale.set((0.15 * c.width) / c.height, 0.15, 1);
  s.renderOrder = 9; s.userData.text = text;
  const aspect = c.width / c.height;
  s.userData.aspect = aspect; s.userData.prio = prio;
  s.onBeforeRender = (renderer, scene, cam) => {
    const h = LABEL_PX * metresPerPx(cam, s.getWorldPosition(_lp));
    s.scale.set(h * aspect, h, 1);
    s.updateMatrixWorld();                      // the sprite's shader reads the scale from its world matrix, which was built before this call
  };
  return s;
}
// Labels are a fixed size on the screen, so they crowd wherever objects are close at the pane's zoom. Before a pane is drawn each label, the higher priority first (an
// object, then a detection, then an area's name), takes its own spot if no label placed before it covers it, else the spot a label's height above or below it, else it is
// not drawn: zooming in spreads them and brings the rest back. A label is moved on the screen by its sprite's anchor, not its place in the scene.
const GAP_PX = 3, SPOTS = [0, -1, 1];
export function declutterLabels(scene, cam, w, h) {
  const labels = [];
  const walk = (o) => { if (!o.visible) return; if (o.isSprite && o.userData.prio !== undefined && cam.layers.test(o.layers)) labels.push(o); o.children.forEach(walk); };
  walk(scene);
  labels.sort((a, b) => b.userData.prio - a.userData.prio);
  const placed = [], bh = LABEL_PX + GAP_PX;
  for (const sp of labels) {
    const v = sp.getWorldPosition(_lp).project(cam), bw = LABEL_PX * sp.userData.aspect + GAP_PX;
    let spot = null;
    if (v.z > -1 && v.z < 1) {
      const cx = ((v.x + 1) / 2) * w, cy = ((1 - v.y) / 2) * h;
      for (const k of SPOTS) {
        const box = [cx - bw / 2, cy + k * bh - bh / 2, cx + bw / 2, cy + k * bh + bh / 2];
        if (!placed.some((q) => box[0] < q[2] && q[0] < box[2] && box[1] < q[3] && q[1] < box[3])) { spot = k; placed.push(box); break; }
      }
    } else spot = 0;
    sp.material.visible = spot !== null;
    sp.center.set(0.5, 0.5 + (spot ?? 0) * (bh / LABEL_PX));
  }
}
const disposeAll = (group) => {
  for (const o of [...group.children]) {
    group.remove(o);
    o.traverse((x) => { x.geometry?.dispose(); if (x.material) { x.material.map?.dispose(); x.material.dispose(); } });
  }
};

function robotMesh(r, h, hex) {
  const g = new THREE.Group();
  const cyl = new THREE.CylinderGeometry(r, r, h, 24).rotateX(Math.PI / 2).translate(0, 0, h / 2);
  g.add(new THREE.Mesh(cyl, new THREE.MeshBasicMaterial({ color: hex, transparent: true, opacity: 0.25, depthWrite: false, toneMapped: false })));
  g.add(new THREE.LineSegments(new THREE.EdgesGeometry(cyl, 30), lineMat(hex)));
  const head = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([0, 0, h, r * 1.8, 0, h], 3));
  g.add(new THREE.Line(head, lineMat(hex)));
  const dot = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([0, 0, h], 3));
  g.add(new THREE.Points(dot, new THREE.PointsMaterial({ color: hex, size: 7, sizeAttenuation: false, toneMapped: false })));
  // the footprint on the floor, which the top view looks straight down on, where the cylinder's one-pixel edge and the dot were all there was
  // of the robot: a ring of its radius, two pixels wide, true at any zoom. A small robot at a wide zoom is a dot (the duck's 0.083 m is about 6 px
  // at the default view), so the heading wedge and a second ring are drawn at the true size or MARKER_PX in radius on the screen, whichever is bigger:
  // zoomed out they stand round the true ring, zoomed in until the true ring is bigger they are the true ring and wedge. +x of the robot is its heading
  if (r > 0) {
    const ring = (rad) => {
      const N = 48, circle = [];
      for (let k = 0; k <= N; k++) circle.push(rad * Math.cos((2 * Math.PI * k) / N), rad * Math.sin((2 * Math.PI * k) / N), 0);
      const edge = new ThickLine(hex, 2);
      edge.set(new Float32Array(circle), N + 1); edge.range(0, N + 1);
      return edge;
    };
    const marker = new THREE.Group();
    const wedge = new THREE.Mesh(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([r, 0, 0, 0.1 * r, 0.55 * r, 0, 0.1 * r, -0.55 * r, 0], 3)),
      new THREE.MeshBasicMaterial({ color: hex, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false, toneMapped: false }));
    marker.add(ring(r), wedge);
    const fit = (renderer, scene, cam) => {
      marker.scale.setScalar(Math.max(1, (MARKER_PX * metresPerPx(cam, marker.getWorldPosition(_lp))) / r));
      marker.updateMatrixWorld(true);       // the shader reads the matrix, which was built before this call
    };
    wedge.onBeforeRender = fit; marker.children[0].onBeforeRender = fit;
    marker.traverse((o) => { o.raycast = () => {}; });       // a marker over the floor round the robot is not a thing to click: it covered what lies within 14 px of it
    g.add(ring(r), marker);
    g.userData.foot = { r, marker };
  }
  return g;
}

function lineObj(pos, hex) {
  const g = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(pos, 3));
  const l = new THREE.Line(g, lineMat(hex));
  l.frustumCulled = false;
  return l;
}

function pointsObj(pos, colors, size) {
  const g = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(pos, 3));
  const m = { size, sizeAttenuation: false, transparent: true, toneMapped: false };
  if (colors) { g.setAttribute('color', new THREE.BufferAttribute(colors, 3)); m.vertexColors = true; }
  const p = new THREE.Points(g, new THREE.PointsMaterial(m));
  p.frustumCulled = false;
  return p;
}

// a pin's shape as a white texture (--text-on-solid, white in both themes) the colour multiplies: a dot, a diamond, a ring (anomalies), a cross (a contact),
// a hollow square (what the analysis found, the replay's stage 4)
const pinTextures = {};
function pinTexture(shape) {
  if (pinTextures[shape]) return pinTextures[shape];
  const c = document.createElement('canvas'), g = c.getContext('2d');
  c.width = c.height = 64;
  g.fillStyle = g.strokeStyle = C.mask; g.lineWidth = 9; g.beginPath();
  if (shape === 'diamond') { g.moveTo(32, 4); g.lineTo(60, 32); g.lineTo(32, 60); g.lineTo(4, 32); g.closePath(); g.fill(); }
  else if (shape === 'ring') { g.arc(32, 32, 24, 0, 7); g.stroke(); }
  else if (shape === 'cross') { g.lineWidth = 12; g.lineCap = 'round'; g.moveTo(10, 10); g.lineTo(54, 54); g.moveTo(54, 10); g.lineTo(10, 54); g.stroke(); }
  else if (shape === 'square') { g.lineWidth = 10; g.strokeRect(9, 9, 46, 46); }
  else if (shape === 'target') { g.lineWidth = 7; g.arc(32, 32, 25, 0, 7); g.stroke(); g.beginPath(); g.arc(32, 32, 9, 0, 7); g.fill(); }
  else { g.arc(32, 32, 27, 0, 7); g.fill(); }
  return (pinTextures[shape] = new THREE.CanvasTexture(c));
}
const sevHex = (s) => (s === 'critical' || s === 'major' ? C.error : s === 'minor' ? C.warn : C.dim);

const epochAt = (run, t) => {
  let e = run.epochs[0];
  for (const x of run.epochs) if (x.from_t <= t) e = x;
  return e.map_to_world;
};

export const DEPTH_KINDS = [['f', 'sensors.depth.floor'], ['o', 'sensors.depth.obstacle'], ['v', 'sensors.depth.overhead'], ['b', 'sensors.depth.below']];
export const TAIL_S = 1.0;

// One run's drawable layers, one object per stream id (R.obj). `world` applies the epoch in force
// (map -> world); otherwise the robot's own map frame is drawn as is (the data view). The run is packed
// into buffers indexed by the tick's number in the run: append({i0, i1, plans, worlds}) adds the ticks i0..i1-1 wherever
// they are (a window of a long run, the next tick of a live one) and the plans and worlds that became available, and
// costs what it adds; update() only moves draw ranges and poses. A segment of a track exists once both its ticks are
// loaded; depth returns are packed per loaded stretch of ticks. Every point keeps the tick it came from so a click can
// say which record it is (tick * 100000 + its place in the tick).
export const POINT_ID = 100000;

export function fullRange(fr) {
  const have = (arr) => arr.map((x, k) => (x ? k : -1)).filter((k) => k >= 0);
  return { ranges: fr.ranges.map((r) => [...r]), plans: have(fr.plans), worlds: have(fr.worlds) };
}

export function buildRun(run, fr, world) {
  const r = run.robot.radius, h = run.robot.height;
  const tf = (t) => {
    if (!world) return (x, y) => [x, y, 0];
    const [ox, oy, yaw] = epochAt(run, t), c = Math.cos(yaw), s = Math.sin(yaw);
    return (x, y) => [ox + c * x - s * y, oy + s * x + c * y, yaw];
  };
  const L = { group: new THREE.Group(), obj: {}, pick: {} };
  const add = (id, o) => { L.obj[id] = o; L.group.add(o); return o; };
  L.absent = new Set();       // the objects with nothing to draw at the playhead (update says which), hidden whatever their switch says

  const posG = new Grow(Float32Array, 3), trkG = new Grow(Float32Array, 3), maskG = new Grow(Uint8Array, 1);
  const bTrack = add('belief.track', new ThickLine(C.belief, 2)), bRobot = add('belief.pose', robotMesh(r, h, C.belief));
  bRobot.position.z = 0.02;
  bRobot.traverse((o) => { o.userData.pick = () => ({ kind: 'robot', index: 0 }); });
  Object.defineProperty(L, 'pose', { get: () => posG.a });

  let tTrack, tRobot, rel = null, tpG = null, trG = null, tkG = null;
  if (world) {
    tpG = new Grow(Float32Array, 3); trG = new Grow(Float32Array, 3); tkG = new Grow(Uint8Array, 1);
    tTrack = add('truth.track', new ThickLine(C.truth, 2)); tRobot = add('truth.pose', robotMesh(r, h, C.truth)); tRobot.position.z = 0.02;
    tRobot.traverse((o) => { o.userData.pick = () => ({ kind: 'robot', index: 1 }); });
    Object.defineProperty(L, 'tpose', { get: () => tpG.a });
    // the made segments of the truth's track in its draw range (for this repository's tests): an unmade one is all index 0. A track not drawn yet
    // since it was built has three.js's count, Infinity: what is drawn is the index, so the count is the index's at most
    L.truthTrackMade = () => { const g = tTrack.geometry, a = g.index.array, k0 = g.drawRange.start / 6, n = Math.min(g.drawRange.count, a.length) / 6, out = [];
      for (let k = k0; k < k0 + n; k++) if (a[k * 6 + 1] > 0) out.push(k);
      return out; };
    rel = add('rel.belief_truth', lineObj(new Float32Array(6), C.rel));
  }

  // depth: per stretch of loaded ticks ("chunk"), one buffer per kind; tick i's returns of a kind are
  // [cum[i - i0], cum[i - i0 + 1]) in it, so "at t", "last N s" and "all up to t" are each one draw range per chunk.
  const kindOf = (k) => (k in { f: 1, o: 1, v: 1, b: 1 } ? k : 'o');
  const chunks = [];
  for (const [, id] of DEPTH_KINDS) add(id, new THREE.Group());
  const newChunk = (i0) => {
    const c = { i0, i1: i0, last: new Grow(Int32Array, 1), lastTick: -1, D: {} };
    for (const [k, id] of DEPTH_KINDS) {
      const B = c.D[k] = { id, pos: new Grow(Float32Array, 3), ids: new Grow(Float64Array, 1), cum: new Grow(Int32Array, 1), o: 0 };
      const pts = pointsObj(B.pos.a, null, 4);
      pts.material.color.set(C.depth[k]);
      pts.geometry.setDrawRange(0, 0); pts.visible = false;
      pts.userData.pick = (hit) => ({ kind: 'depth', index: B.ids.a[hit.index] });
      B.obj = pts; L.obj[id].add(pts);
    }
    chunks.push(c);
    return c;
  };

  // tick i's returns as drawn, by kind: [x, y, z] in this layer's frame (for this repository's tests)
  L.returnsAt = (i) => {
    const c = chunks.find((q) => i >= q.i0 && i < q.i1);
    return c && Object.fromEntries(Object.entries(c.D).map(([k, B]) => [k, Array.from({ length: B.cum.a[i - c.i0 + 1] - B.cum.a[i - c.i0] }, (_, n) => [...B.pos.a.slice((B.cum.a[i - c.i0] + n) * 3, (B.cum.a[i - c.i0] + n) * 3 + 3)])]));
  };

  const psG = new Grow(Float32Array, 3), pStart = [], pCount = [];
  let psN = 0;
  const plan = add('plan.path', new ThickLine(C.plan, 2, 0.07, 0.05));

  // The semantic map (RFC-0016), in the map frame like everything of the robot's (moved by the epoch in the world frame): each part of each
  // object a box from its bottom to its top; a confirmed object solid-ish with its kind as a label, an unconfirmed one faint, a landmark
  // (value 0.7 or more) in its own colour. And the current sighting: its field of view on the floor from the belief pose, and what it
  // saw placed from that pose, each as a box with its kind and confidence. Rebuilt when the record in force changes, not at each tick.
  const objects = add('semantic.objects', new THREE.Group()), sightings = add('semantic.sighting', new THREE.Group());
  let objKey = null, sightingKey = null;
  L.semantic = { objects: 0, confirmed: 0, labels: [], landmarks: [], sighting: null };
  // new children wear the layer of the group they are in (the page sets the group's layer once, when it builds the run)
  const wear = (group) => group.traverse((o) => { if (o !== group) o.layers.mask = group.layers.mask; });
  const triMesh = (tri, hex, opacity) => { const m = fillMesh(tri, hex, opacity); m.renderOrder = -7; return m; };
  const setObjects = (snap) => {
    const key = snap ? snap.t : null;
    if (key === objKey) return;
    objKey = key;
    disposeAll(objects);
    L.semantic.objects = snap ? snap.objects.length : 0; L.semantic.confirmed = 0; L.semantic.labels = []; L.semantic.landmarks = [];
    if (!snap) return;
    const f = tf(snap.t), faces = new Map(), edges = new Map();
    for (const o of snap.objects) {
      const hex = o.landmark >= LANDMARK_MIN ? C.landmark : C.object, solid = !!o.confirmed, k = hex + ':' + solid;
      if (!faces.has(k)) { faces.set(k, { hex, solid, tri: [] }); edges.set(k, []); }
      let top = 0, anchor = null;
      if (o.landmark >= LANDMARK_MIN) L.semantic.landmarks.push(o.id);
      for (const [x, y, hx, hy, yaw, z0, z1] of o.parts) {
        const [wx, wy, ey] = f(x, y), b = { cx: wx, cy: wy, hx, hy, yaw: yaw + (ey || 0) };
        boxFaces(faces.get(k).tri, b, z0, z1); boxEdges(edges.get(k), b, z0, z1);
        if (z1 >= top) { top = z1; anchor = [wx, wy]; }
      }
      if (solid) {
        L.semantic.confirmed++;
        if (anchor) { const s = labelSprite(o.kind, hex, 3); s.position.set(anchor[0], anchor[1], top + 0.1); objects.add(s); L.semantic.labels.push(o.kind); }
      }
    }
    for (const [k, { hex, solid, tri }] of faces) {
      objects.add(triMesh(tri, hex, solid ? 0.42 : 0.1));
      const e = segs(edges.get(k), hex);
      e.material.opacity = solid ? 1 : 0.4; e.frustumCulled = false;
      objects.add(e);
    }
    wear(objects);
  };
  // The operator's areas (RFC-0016 rev. 3): each outline on the floor in the site frame (the map frame in the simulator, where every
  // run starts at the dock), with its name, from the run's `site` record. Built once: a site's areas do not change during a run.
  const areas = add('semantic.areas', new THREE.Group());
  L.semantic.areas = [];
  const site = (run.events || []).find((e) => e.kind === 'site' && e.site?.areas?.length);
  if (site) {
    const f = tf(site.t), pos = [];
    for (const a of site.site.areas) {
      if (!Array.isArray(a?.polygon) || a.polygon.length < 3) continue;        // an area named with no outline is not drawn; it does not stop the run opening
      const pts = a.polygon.map(([x, y]) => f(x, y));
      pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; pos.push(p[0], p[1], 0.012, q[0], q[1], 0.012); });
      const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length, cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
      const s = labelSprite(a.name, C.area, 1); s.position.set(cx, cy, 0.05); areas.add(s);
      L.semantic.areas.push(a.name);
    }
    const e = segs(pos, C.area); e.frustumCulled = false; areas.add(e);
    wear(areas);
  }
  // The anomalies the run recorded (RFC-0019): a pin where the robot believed it was (`where.belief`, in the map frame: moved by the epoch in
  // force at its time in the world frame, as it is in the map frame), a dot for what the robot said and a diamond for what the harness found;
  // in the world frame of a simulated run also a ring where it was (`truth`) joined to the pin by a line. Coloured by severity. Built from the
  // run's events, as the areas are; the page builds the run again when a live run records one.
  // The problems on it (the replay's stage 2): a cross in the error colour where each contact began, at its contact point (`pos`, world frame) or, a record
  // without one, at the trunk's truth position; and, while the playhead is inside a proximity alert, a ring of the distance the run recorded round the truth.
  // Both in the world frame only, as the truth is. A pin after the playhead is drawn dimmed, one at or before it at full strength: two draws of the same points,
  // the dimmed one over the range after the playhead (the pins of a group are in time order).
  const pinsG = add('anomalies', new THREE.Group());
  L.anomalies = []; L.contacts = []; L.found = [];
  const isXY = (p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]);
  const pinIn = (m, shape, hex, p, t, entry) => { const k = shape + hex, g = m.get(k) || m.set(k, { shape, hex, items: [] }).get(k); g.items.push({ p, t, entry }); };
  const joinIn = (m, hex, b, w, t) => { const j = m.get(hex) || m.set(hex, []).get(hex); j.push({ t, seg: [b[0], b[1], 0.05, w[0], w[1], 0.05] }); };
  // a group's pins and joins freed (each pin draw has its own geometry and material; the pin textures are shared, kept)
  const clearPins = (g) => { for (const o of [...g.children]) { g.remove(o); o.geometry.dispose(); o.material.dispose(); } };
  // the truth at the tick at or before t: where a contact the checker listed without a point stands (its list has no truth position)
  const truthAt = (t) => {
    let lo = 0, hi = (fr.t?.length || 0) - 1, k = -1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (fr.t[m] <= t) { k = m; lo = m + 1; } else hi = m - 1; }
    for (; k >= 0; k--) if (isXY(fr.truth?.[k])) return fr.truth[k];
    return null;
  };
  const DIM = 0.35;
  // each shape and colour's pins as two draws, those up to the playhead and those after it (dimmed), and the joins, into a group; their draws for setPins
  // a pin's pick names its list (the run's contacts or anomalies, or the analysis' found) and which of its places it is drawn at
  const pinObjs = (groups, joinsBy, into, found = false) => {
    const draws = [];
    for (const { shape, hex, items } of groups) {
      items.sort((x, y) => x.t - y.t);
      const pos = new Float32Array(items.length * 3), ts = items.map((x) => x.t), pin = found ? 'found' : shape === 'cross' ? 'contact' : 'anomaly';
      const side = shape === 'ring' ? 'truth' : shape === 'cross' ? 'at' : 'belief', list = () => ({ found: L.found, contact: L.contacts, anomaly: L.anomalies })[pin];
      items.forEach((x, k) => pos.set([x.p[0], x.p[1], 0.05], k * 3));
      const draw = (opacity) => {
        const p = pointsObj(pos, null, shape === 'ring' ? 20 : 22);        // px on screen: 14 and 12 were lost against the path and the body (2026-12-04)
        Object.assign(p.material, { map: pinTexture(shape), alphaTest: 0.3 * opacity, opacity, depthTest: false, color: col(hex) });
        p.renderOrder = 7; p.userData.pick = (hit) => ({ kind: 'pin', pin, side, t: ts[hit.index], index: list().indexOf(items[hit.index].entry) });
        into.add(p);
        return p;
      };
      draws.push({ items, ts, per: 1, now: draw(1), later: draw(DIM) });
    }
    // the line from a pin's belief to its truth dims with its pins: two draws again, two vertices a line
    for (const [hex, js] of joinsBy) {
      js.sort((x, y) => x.t - y.t);
      const pos = new Float32Array(js.flatMap((j) => j.seg)), ts = js.map((j) => j.t);
      const draw = (opacity) => { const l = segs(pos, hex); Object.assign(l.material, { opacity, depthTest: false }); l.frustumCulled = false; l.renderOrder = 7; into.add(l); return l; };
      draws.push({ items: [], ts, per: 2, now: draw(1), later: draw(DIM) });
    }
    return draws;
  };
  // the run's own pins (its anomaly, contact and evaluator events) and the alerts' ring: a live run records more as it goes, so setEvents draws them again in
  // their own group, not the run (a rebuild costs a long run seconds)
  const eventsG = new THREE.Group();
  pinsG.add(eventsG);
  let pinDraws = [], alerts = [], ringObj = null;
  L.setEvents = () => {
    clearPins(eventsG);
    L.anomalies = []; L.contacts = [];
    const pinned = new Map(), joins = new Map(), pinAt = (...a) => pinIn(pinned, ...a);
    for (const e of withEvaluatedContacts(run.events || [])) {
      const a = e.anomaly, c = e.contact;       // a record's moment is its own `t` when the runner wrote it later (problems.js), else the record's time
      if (c && world && c.phase === 'enter') {
        const ct = Number.isFinite(c.t) ? c.t : e.t;
        // the contact point, else the trunk's truth position it recorded, else the truth track at its time (a record with neither: stage 2's open item)
        const track = !isXY(c.truth) && !c.from_evaluated && !isXY(c.pos) ? truthAt(ct) : null;
        const tr = isXY(c.truth) ? c.truth : c.from_evaluated ? truthAt(e.t) : track;
        const from = isXY(c.pos) ? 'pos' : track ? 'track' : tr ? 'truth' : null;
        if (!from) continue;
        const at = from === 'pos' ? c.pos : tr, entry = { t: ct, part: c.part ?? null, obstacle: c.obstacle ?? null, at: [at[0], at[1]], from, hex: C.contact, past: false };
        L.contacts.push(entry); pinAt('cross', C.contact, at, ct, entry);
      }
      if (!a) continue;
      const at = Number.isFinite(a.values?.t) ? a.values.t : e.t;
      const hex = sevHex(a.severity), b = a.where?.belief ? tf(at)(a.where.belief[0], a.where.belief[1]) : null, w = world && a.truth ? a.truth : null;
      const entry = { t: at, anomaly: a.anomaly ?? null, severity: a.severity, source: a.source, hex, belief: b && [b[0], b[1]], truth: w && [w[0], w[1]], past: false };
      if (b) pinAt(a.source === 'harness' ? 'diamond' : 'dot', hex, b, at, entry);
      if (w) pinAt('ring', hex, w, at, entry);
      if (b && w) joinIn(joins, hex, b, w, at);
      L.anomalies.push(entry);
    }
    pinDraws = pinObjs(pinned.values(), joins, eventsG);
    // the alert's span the playhead is in: a ring of its distance round the truth at the playhead (a unit circle, scaled to the distance, which stays in pixels wide)
    alerts = world ? problemSpans(run.events || []).filter((q) => q.kind === 'alert' && q.r > 0) : [];
    if (alerts.length && !ringObj) {
      ringObj = new ThickLine(C.ring, 2.5);
      const N = 72, unit = [];
      for (let k = 0; k <= N; k++) unit.push(Math.cos((2 * Math.PI * k) / N), Math.sin((2 * Math.PI * k) / N), 0);
      ringObj.set(new Float32Array(unit), N + 1); ringObj.range(0, N + 1);
      ringObj.material.depthTest = false; ringObj.renderOrder = 7; ringObj.visible = false;
      pinsG.add(ringObj);
    }
  };
  L.setEvents();
  // what the analysis found (the replay's stage 4: `run.found`, the anomalies route's records): a hollow square where the robot believed it was and, in the world
  // frame, the ring where it was, joined, in the severity's colour; dimmed after the playhead as the others. Their places are in the world frame, so the map
  // frame takes the belief back through the epoch in force when the places were taken (`where.t`, else the finding's `t`). A finding with neither place
  // (the odometry's scale, over the run) has no pin. They
  // arrive after the run is drawn and change with the detectors' switches, so setFound draws them again in their own group (a rebuild costs a long run seconds).
  const toView = (t) => {
    if (world) return (x, y) => [x, y];
    const [ox, oy, yaw] = epochAt(run, t), c = Math.cos(yaw), s = Math.sin(yaw);
    return (x, y) => [c * (x - ox) + s * (y - oy), -s * (x - ox) + c * (y - oy)];
  };
  const foundG = new THREE.Group();
  pinsG.add(foundG);
  let foundDraws = [];
  L.setFound = (found) => {
    clearPins(foundG);
    const fp = new Map(), fj = new Map();
    L.found = [];
    for (const a of found || []) {
      const at = Number.isFinite(a.where?.t) ? a.where.t : a.t;
      const hex = sevHex(a.severity), b = isXY(a.where?.belief) ? toView(at)(a.where.belief[0], a.where.belief[1]) : null, w = world && isXY(a.where?.truth) ? a.where.truth : null;
      if (!b && !w) continue;
      const entry = { t: a.t, anomaly: a.anomaly, detector: a.detector, severity: a.severity, source: 'analysis', hex, belief: b && [b[0], b[1]], truth: w && [w[0], w[1]], past: false };
      if (b) pinIn(fp, 'square', hex, b, a.t, entry);
      if (w) pinIn(fp, 'ring', hex, w, a.t, entry);
      if (b && w) joinIn(fj, hex, b, w, a.t);
      L.found.push(entry);
    }
    foundDraws = pinObjs(fp.values(), fj, foundG, true);
  };
  L.setFound(run.found);
  // the run's tightest point (the replay's stage 5, `.../tightest`): a target at the truth there, in the world frame only (the truth is not drawn in the map's);
  // a click goes to its moment and selects it, as a pin's does. Not dimmed by the playhead: it is the run's, not a moment's
  const tightG = new THREE.Group();
  pinsG.add(tightG);
  L.tightest = null;
  L.setTightest = (x) => {
    clearPins(tightG);
    L.tightest = null;
    const p = x?.available !== false ? x?.tightest : null;
    if (!p || !world || !isXY(p.truth)) return;
    L.tightest = { t: p.t, clearance_m: p.clearance_m, obstacle: p.obstacle, truth: [p.truth[0], p.truth[1]] };
    const o = pointsObj(new Float32Array([p.truth[0], p.truth[1], 0.05]), null, 24);
    Object.assign(o.material, { map: pinTexture('target'), alphaTest: 0.3, depthTest: false, color: col(C.tight) });
    o.renderOrder = 8; o.userData.pick = () => ({ kind: 'pin', pin: 'tightest', side: 'truth', t: p.t, index: 0 });
    tightG.add(o);
  };
  L.setTightest(run.tight);
  const noRing = () => ({ visible: false, r: null, centre: null, from: null, to: null });
  L.alertRing = noRing();
  // at the playhead (time t, tick i): which pins are past, and the ring. The span of an enter with no exit goes to the run's end, wherever a live run has got to; the
  // exit itself is outside (the trunk has left), the enter inside
  // the belief-to-truth lines as drawn: per group (the run's own, the analysis'), each line's time and whether it is at full strength or dimmed
  L.lines = () => Object.fromEntries([['events', pinDraws], ['found', foundDraws]].map(([k, ds]) => [k, ds.filter((d) => d.per === 2).flatMap((d) => d.ts.map((t, j) => ({
    t, full: j * 2 < d.now.geometry.drawRange.count && d.now.material.opacity === 1, dimmed: j * 2 >= d.later.geometry.drawRange.start
      && j * 2 < d.later.geometry.drawRange.start + d.later.geometry.drawRange.count && d.later.material.opacity < 1 })))]));
  const setPins = (i, t) => {
    for (const { items, ts, per, now, later } of [...pinDraws, ...foundDraws]) {
      let n = 0;
      while (n < ts.length && ts[n] <= t) n++;
      now.geometry.setDrawRange(0, n * per); later.geometry.setDrawRange(n * per, (ts.length - n) * per);
      items.forEach((x, k) => { x.entry.past = k < n; });
    }
    if (!ringObj) return;
    const s = alerts.reduce((m, q) => (q.from <= t && (q.to == null ? t <= run.t1 : t < q.to) ? q : m), null), c = tpG.a;
    ringObj.visible = !!s && !!tkG.a[i];
    if (!ringObj.visible) { L.alertRing = noRing(); return; }
    ringObj.position.set(c[i * 3], c[i * 3 + 1], 0.03); ringObj.scale.set(s.r, s.r, 1);
    L.alertRing = { visible: true, r: ringObj.scale.x, centre: [c[i * 3], c[i * 3 + 1]], from: s.from, to: s.to ?? run.t1 };
  };
  // the ring is round the robot as drawn: the page puts the solid body, then puts the ring at the body's floor position (the truth's, when the body stands at it)
  L.putRing = (x, y) => {
    if (!L.alertRing.visible) return;
    ringObj.position.set(x, y, 0.03);
    L.alertRing = { ...L.alertRing, centre: [x, y] };
  };
  const setSighting = (sighting) => {
    const key = sighting ? sighting.t : null;
    if (key === sightingKey) return;
    sightingKey = key;
    disposeAll(sightings);
    L.semantic.sighting = null;
    if (!sighting) return;
    const f = tf(sighting.t), [px, py, pyaw] = sighting.pose, h = (sighting.hfov_deg * Math.PI) / 360, n = 14, z = 0.012;
    const apex = f(px, py), arc = [];
    for (let k = 0; k <= n; k++) arc.push(f(px + sighting.range_m * Math.cos(pyaw - h + (2 * h * k) / n), py + sighting.range_m * Math.sin(pyaw - h + (2 * h * k) / n)));
    const fan = [], outline = [apex[0], apex[1], z, arc[0][0], arc[0][1], z, arc[n][0], arc[n][1], z, apex[0], apex[1], z];
    for (let k = 1; k <= n; k++) {
      fan.push(apex[0], apex[1], z, arc[k - 1][0], arc[k - 1][1], z, arc[k][0], arc[k][1], z);
      outline.push(arc[k - 1][0], arc[k - 1][1], z, arc[k][0], arc[k][1], z);
    }
    sightings.add(triMesh(fan, C.wedge, 0.16), segs(outline, C.wedge));
    const c = Math.cos(pyaw), s = Math.sin(pyaw), seen = [];
    for (const d of sighting.seen) {
      const mx = px + c * d.x - s * d.y, my = py + s * d.x + c * d.y, r = d.radius || 0.1, z0 = d.z0 ?? 0, z1 = d.z1 ?? 0.3;
      const [wx, wy, ey] = f(mx, my), b = { cx: wx, cy: wy, hx: r, hy: r, yaw: ey || 0 }, ed = [];
      boxEdges(ed, b, z0, z1);
      const box = segs(ed, C.seen); box.frustumCulled = false; box.renderOrder = 8; box.material.depthTest = false;
      sightings.add(box);
      const text = d.confidence == null ? d.kind : `${d.kind} ${Math.round(100 * d.confidence)}%`, lab = labelSprite(text, C.seen, 2);
      lab.position.set(wx, wy, z1 + 0.2); sightings.add(lab);
      seen.push({ kind: d.kind, label: text, map: [mx, my], world: [wx, wy] });
    }
    L.semantic.sighting = { t: sighting.t, pose: sighting.pose, hfov_deg: sighting.hfov_deg, range_m: sighting.range_m, seen };
    wear(sightings);
  };

  // the world model: grid cells as quads in one geometry, obstacles and drops as points, all with
  // per-world ranges. (InstancedMesh has no offset into its instances, so ranges on plain
  // geometry it is.)
  const qP = new Grow(Float32Array, 3, 4096), qC = new Grow(Float32Array, 3, 4096), oG = new Grow(Float32Array, 3, 64), dG = new Grow(Float32Array, 3, 64);
  let qN = 0, oN = 0, dN = 0;
  const quadWorld = [], quadK = [], wCell = [], oRange = [], dRange = [];
  const cg = new THREE.BufferGeometry();
  cg.setAttribute('position', new THREE.BufferAttribute(qP.a, 3)); cg.setAttribute('color', new THREE.BufferAttribute(qC.a, 3));
  cg.setDrawRange(0, 0);
  const cells = add('world.grid', new THREE.Mesh(cg, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, toneMapped: false })));
  cells.frustumCulled = false;
  cells.userData.pick = (hit) => { const q = hit.faceIndex >> 1; return { kind: 'cell', index: quadK[q], world: quadWorld[q] }; };
  const obst = add('world.obstacles', pointsObj(oG.a, null, 5)), drops = add('world.drops', pointsObj(dG.a, null, 6));
  obst.material.color.set(C.obst); drops.material.color.set(C.drop);

  // the gaps (RFC-0013 2.1): the unknown cells of the map in force within the drop margin of the plan in force, tinted and hatched; the other
  // unknown cells as a faint fog. Made when the map or the plan in force changes, not at each tick.
  const gaps = add('world.gaps', new THREE.Group());
  const flat = (hex, opacity) => { const m = new THREE.Mesh(new THREE.BufferGeometry(), fillMat(hex, opacity)); m.renderOrder = -9; m.frustumCulled = false; return m; };
  const gFog = flat(C.fog, 0.1), gTint = flat(C.gap, 0.3);
  const gHatch = new THREE.LineSegments(new THREE.BufferGeometry(), lineMat(C.gap));
  gHatch.frustumCulled = false; gHatch.renderOrder = -8;
  gaps.add(gFog, gTint, gHatch);
  let gapKey = '';
  L.gapCount = { gap: 0, fog: 0 };
  const setGaps = (wi, pi) => {
    const w = fr.worlds[wi], p = fr.plans[pi];
    if (!w || !p) { gapKey = ''; for (const o of [gFog, gTint, gHatch]) o.visible = false; L.gapCount = { gap: 0, fog: 0 }; return; }
    const key = wi + ':' + pi;
    if (key === gapKey) return;
    gapKey = key;
    const { gap, fog } = gapCells(w.grid, p.path), f = tf(w.t), g = w.grid;
    const quad = (k, z) => {
      const i = k % g.w, j = (k / g.w) | 0, x0 = g.origin[0] + i * g.res, y0 = g.origin[1] + j * g.res;
      return [[x0, y0], [x0 + g.res, y0], [x0 + g.res, y0 + g.res], [x0, y0 + g.res]].map(([x, y]) => [...f(x, y).slice(0, 2), z]);
    };
    const tris = (ks, z) => ks.flatMap((k) => { const q = quad(k, z); return [0, 1, 2, 0, 2, 3].flatMap((m) => q[m]); });
    gFog.geometry.setAttribute('position', new THREE.Float32BufferAttribute(tris(fog, 0.0005), 3));
    gTint.geometry.setAttribute('position', new THREE.Float32BufferAttribute(tris(gap, 0.0015), 3));
    gHatch.geometry.setAttribute('position', new THREE.Float32BufferAttribute(gap.flatMap((k) => { const q = quad(k, 0.003); return [...q[0], ...q[2]]; }), 3));
    for (const o of [gFog, gTint, gHatch]) { o.geometry.boundingSphere = null; o.visible = true; }
    L.gapCount = { gap: gap.length, fog: fog.length };
  };

  const extendTicks = (a, b) => {
    posG.need(b); trkG.need(b); maskG.need(b + 1);
    if (world) { tpG.need(b); trG.need(b); tkG.need(b); }
    for (let i = a; i < b; i++) {
      const [x, y, yaw] = fr.belief[i], [wx, wy, ey] = tf(fr.t[i])(x, y);
      posG.a.set([wx, wy, yaw + ey], i * 3);
      trkG.a.set([wx, wy, 0.01], i * 3);
      maskG.a[i] = 1;
      // a tick without a truth has none drawn: no marker, no error line, no ring, a gap in the track (the Moment panel says "none" for it too)
      if (world && fr.truth[i]) {
        tkG.a[i] = 1;
        tpG.a.set(fr.truth[i], i * 3);
        trG.a.set([fr.truth[i][0], fr.truth[i][1], 0.01], i * 3);
      }
    }
    // a track's segment k joins ticks k and k+1: made now if both are loaded (the ones beside the new ticks are)
    for (let k = Math.max(a - 1, 0); k < b; k++) {
      if (!(maskG.a[k] && maskG.a[k + 1])) continue;
      bTrack.seg(trkG.a, k);
      if (world && tkG.a[k] && tkG.a[k + 1]) tTrack.seg(trG.a, k);
    }
    bTrack.flush();
    if (world) tTrack.flush();

    // depth: appended to the stretch this range continues, else a stretch of its own
    const c = chunks.find((q) => q.i1 === a) || newChunk(a);
    c.last.need(b - c.i0 + 1);
    for (const k in c.D) c.D[k].cum.need(b - c.i0 + 2);
    for (let i = a; i < b; i++) {
      const rel0 = i - c.i0;
      for (const k in c.D) c.D[k].cum.a[rel0] = c.D[k].o;
      const d = fr.depth[i];
      if (d && d.length) {
        c.lastTick = i;
        const f = tf(fr.t[i]);
        d.forEach(([x2, y2, z, kk], j) => {
          const B = c.D[kindOf(kk)], [dx, dy] = f(x2, y2);
          B.pos.need(B.o + 1); B.ids.need(B.o + 1);
          B.pos.a.set([dx, dy, z], B.o * 3);
          B.ids.a[B.o] = i * POINT_ID + j;
          B.o++;
        });
      }
      c.last.a[rel0] = c.lastTick;
    }
    c.i1 = b;
    for (const k in c.D) { c.D[k].cum.a[b - c.i0] = c.D[k].o; sync(c.D[k].obj.geometry, 'position', c.D[k].pos, 3); }
  };

  const extendPlans = (ks) => {
    for (const k of ks) {
      const p = fr.plans[k];
      if (!p || pStart[k] !== undefined) continue;
      pStart[k] = psN; pCount[k] = p.path.length;
      const f = tf(p.t);
      psG.need(psN + p.path.length);
      for (const [x, y] of p.path) { psG.a.set([...f(x, y).slice(0, 2), 0.012], psN * 3); psN++; }
      plan.made = pStart[k]; plan.acc = 0;               // the dashes start with each plan, whatever order the plans were loaded in
      plan.set(psG.a, psN);
    }
  };

  const extendWorlds = (ks) => {
    for (const wi of ks) {
      const w = fr.worlds[wi];
      if (!w || wCell[wi] !== undefined) continue;
      const f = tf(w.t), g = w.grid, s0 = qN;
      qP.need(qN + g.cells.length * 6); qC.need(qN + g.cells.length * 6);
      for (let k = 0; k < g.cells.length; k++) {
        const ch = g.cells[k];
        if (ch === '?') continue;
        const i = k % g.w, j = (k / g.w) | 0;
        const x0 = g.origin[0] + i * g.res, y0 = g.origin[1] + j * g.res;
        const q = [[x0, y0], [x0 + g.res, y0], [x0 + g.res, y0 + g.res], [x0, y0 + g.res]].map(([x, y]) => f(x, y));
        const c = col(ch === '#' ? C.occ : C.free);
        for (const m of [0, 1, 2, 0, 2, 3]) { qP.a.set([q[m][0], q[m][1], 0.001], qN * 3); qC.a.set([c.r, c.g, c.b], qN * 3); qN++; }
        quadWorld.push(wi); quadK.push(k);
      }
      wCell[wi] = [s0, qN - s0];
      oG.need(oN + w.obstacles.length); dG.need(dN + w.drops.length);
      oRange[wi] = [oN, w.obstacles.length];
      for (const [x, y] of w.obstacles) { oG.a.set([...f(x, y).slice(0, 2), 0.03], oN * 3); oN++; }
      dRange[wi] = [dN, w.drops.length];
      for (const [x, y] of w.drops) { dG.a.set([...f(x, y).slice(0, 2), 0.03], dN * 3); dN++; }
    }
    sync(cg, 'position', qP, 3); sync(cg, 'color', qC, 3);
    sync(obst.geometry, 'position', oG, 3); sync(drops.geometry, 'position', dG, 3);
  };

  L.append = (range) => {
    for (const [a, b] of range.ranges ?? [[range.i0, range.i1]]) if (b > a) extendTicks(a, b);
    if (range.plans?.length) extendPlans(range.plans);
    if (range.worlds?.length) extendWorlds(range.worlds);
  };

  // where a record sits in this run's frame: [x, y, z, tick] or null
  L.locate = (kind, index, wi) => {
    if (kind === 'depth') {
      const tick = Math.floor(index / POINT_ID), p = fr.depth[tick]?.[index % POINT_ID];
      if (!p) return null;
      const dk = kindOf(p[3]), [wx, wy] = tf(fr.t[tick])(p[0], p[1]);
      return { stream: DEPTH_KINDS.find(([k]) => k === dk)[1], dk, p: [wx, wy, p[2]], tick };
    }
    if (kind === 'cell') {
      const g = fr.worlds[wi]?.grid;
      if (!g || index >= g.cells.length) return null;
      const f = tf(fr.worlds[wi].t), i = index % g.w, j = (index / g.w) | 0;
      const [x, y] = f(g.origin[0] + (i + 0.5) * g.res, g.origin[1] + (j + 0.5) * g.res);
      return { stream: 'world.grid', p: [x, y, 0], cell: g.cells[index], res: g.res, wt: fr.worlds[wi].t };
    }
    return null;
  };

  // cfg(id) -> {mode: 'at'|'window'|'upto', n: seconds}
  L.update = (i, t, cfg, size) => {
    const pose = posG.a, tpose = tpG?.a;
    bRobot.position.set(pose[i * 3], pose[i * 3 + 1], 0.02);
    bRobot.rotation.z = pose[i * 3 + 2];
    const trackRange = (id) => {
      const { mode, n: w } = cfg(id);
      if (mode === 'upto') return [0, i + 1];
      const i0 = Math.min(fr.firstAt(t - (mode === 'window' ? w : TAIL_S)), i);
      return [i0, i - i0 + 1];
    };
    bTrack.range(...trackRange('belief.track')); bTrack.setWidth(size('belief.track'));
    if (world) {
      const known = !!tkG.a[i];
      for (const id of ['truth.pose', 'rel.belief_truth']) L.absent[known ? 'delete' : 'add'](id);
      if (known) {
        tRobot.position.set(tpose[i * 3], tpose[i * 3 + 1], 0.02);
        tRobot.rotation.z = tpose[i * 3 + 2];
        const a = rel.geometry.attributes.position;
        a.array.set([pose[i * 3], pose[i * 3 + 1], 0.05, tpose[i * 3], tpose[i * 3 + 1], 0.05]);
        a.needsUpdate = true;
      }
      tTrack.range(...trackRange('truth.track')); tTrack.setWidth(size('truth.track'));
    }
    for (const [k, id] of DEPTH_KINDS) {
      const { mode, n: w } = cfg(id);
      const from = mode === 'window' ? Math.min(fr.firstAt(t - w), i) : 0;
      for (const c of chunks) {
        const B = c.D[k], cum = B.cum.a;
        let rg = [0, 0];
        if (mode === 'at') {
          const d = i >= c.i0 && i < c.i1 ? c.last.a[i - c.i0] : -1;
          if (d >= c.i0) rg = [cum[d - c.i0], cum[d - c.i0 + 1] - cum[d - c.i0]];
        } else {
          const lo = Math.max(c.i0, from), hi = Math.min(i, c.i1 - 1);
          if (hi >= lo) rg = [cum[lo - c.i0], cum[hi - c.i0 + 1] - cum[lo - c.i0]];
        }
        B.obj.geometry.setDrawRange(rg[0], rg[1]);
        B.obj.visible = rg[1] > 0;
        B.obj.material.size = size(id);
      }
    }
    const pi = fr.plan_at[i];
    plan.setWidth(size('plan.path'));
    plan.range(...(pi >= 0 && pStart[pi] !== undefined ? [pStart[pi], pCount[pi]] : [0, 0]));
    const wi = fr.world_at[i], none = [0, 0];
    cells.geometry.setDrawRange(...(wi >= 0 && wCell[wi] ? wCell[wi] : none));
    obst.geometry.setDrawRange(...(wi >= 0 && oRange[wi] ? oRange[wi] : none));
    drops.geometry.setDrawRange(...(wi >= 0 && dRange[wi] ? dRange[wi] : none));
    obst.material.size = size('world.obstacles'); drops.material.size = size('world.drops');
    setGaps(wi, pi);
    setObjects(fr.objectsAt?.(t) ?? null); setSighting(fr.sightingAt?.(t) ?? null);
    setPins(i, t);
  };
  L.append(fullRange(fr));
  // the page drops this run (another opened, or what it was built from changed): every geometry, material and texture it made is freed; the pin
  // textures are shared by every run, kept
  L.dispose = () => {
    const shared = new Set(Object.values(pinTextures));
    L.group.traverse((x) => {
      x.geometry?.dispose();
      for (const m of Array.isArray(x.material) ? x.material : x.material ? [x.material] : []) { if (m.map && !shared.has(m.map)) m.map.dispose(); m.dispose(); }
    });
  };
  return L;
}
