// The labels, dots and leader lines laid over the 3D view of the Body tab, and the small card of the part the pointer is on (acceptance gap D7). Pure
// DOM and arithmetic: bodyview.js gives each part's place on the screen (where its link is on the model) and this puts a dot on it, and for the parts
// that get one, a label in a gutter at the side with a leader line to the dot. A dot, a label and a tile all do the same two things: hover lights the
// part, a click pins it in the part sheet. Orange (--sel) marks only the part the pointer is on or that is pinned, with its leader line.
import { partText } from './bodypanels.js';
import { sgn, kicker, currentText, wrapped, turnsText, CURRENT_TAG } from './bodyparts.js';

const CARD_W = 156, CARD_H = 78, GAP = 8, PAD = 10, STUB = 16, TOP = 12, FOOT = 46, APART = 20, DRIFT = 34;      // FOOT: room for the legend and the toolbar when the view does not say how much they take
const NS = 'http://www.w3.org/2000/svg';
const el = (tag, cls) => { const e = document.createElement(tag); if (cls) e.className = cls; return e; };

export function createOverlay(box, on) {
  const root = el('div', 'bl'), svg = document.createElementNS(NS, 'svg'), dots = el('div', 'bl-dots'), cards = el('div', 'bl-cards'), tip = el('div', 'bl-tip');
  svg.setAttribute('class', 'bl-lines'); svg.setAttribute('aria-hidden', 'true');
  tip.hidden = true; tip.setAttribute('aria-hidden', 'true');
  const legend = el('div', 'bl-legend');
  for (const [tone, text] of [['ok', 'OK'], ['unsure', 'CHECK / NO DATA'], ['bad', 'FAULT']]) {
    const i = el('i'); i.dataset.tone = tone;
    const w = el('span'); w.append(i, text);
    legend.append(w);
  }
  const line = el('span'); line.append(el('b', 'bl-lline'), 'SELECTED AND ITS LINK');
  legend.append(line);
  root.append(svg, cards, dots, tip);
  box.append(root);
  let parts = [], items = new Map(), labelled = [], showLabels = true, last = { W: 0, H: 0, anchors: new Map() };

  const bind = (e, part) => {
    e.dataset.part = part.id;
    e.addEventListener('click', () => on.pick(part.id));
    e.addEventListener('mouseenter', () => on.hover(part.id));
    e.addEventListener('mouseleave', () => on.hover(null));
  };

  function build(list) {
    parts = list; items = new Map();
    dots.replaceChildren(); cards.replaceChildren(); svg.replaceChildren();
    for (const p of parts) {
      const dot = el('button', 'bl-dot'); dot.type = 'button'; dot.tabIndex = -1; dot.setAttribute('aria-hidden', 'true'); dot.append(el('i'));
      const card = el('button', 'bl-card'); card.type = 'button'; card.tabIndex = -1; card.setAttribute('aria-hidden', 'true'); card.hidden = true;
      const head = el('span', 'bl-head'), name = el('span', 'bl-name'), code = el('span', 'bl-code'), val = el('span', 'bl-val num'), bar = el('span', 'bl-bar'), flag = el('span', 'bl-flag num');
      name.textContent = p.name; code.textContent = p.code;
      const fill = el('i', 'bl-fill'), tm = el('i', 'bl-tm');
      bar.append(fill, tm); head.append(name, code); card.append(head, val, bar, flag);
      const line = document.createElementNS(NS, 'polyline'); line.setAttribute('class', 'bl-line'); line.setAttribute('fill', 'none'); line.setAttribute('visibility', 'hidden');
      bind(dot, p); bind(card, p);
      dots.append(dot); cards.append(card); svg.append(line);
      items.set(p.id, { dot, card, line, val, flag, fill, tm, bar });
    }
  }

  // what each label says, the tone of each dot and which one is pinned or lit: called with the readouts of the moment
  function paint(rds, lts, state) {
    for (const p of parts) {
      const it = items.get(p.id), rd = rds.get(p.id), lt = lts.get(p.id), t = partText(p, rd, state.sim);
      it.dot.dataset.tone = lt.tone; it.card.dataset.tone = lt.tone;
      it.val.textContent = t.val;
      it.flag.textContent = p.kind === 'joint' && rd.angle != null && rd.current != null ? lt.why + ' · ' + currentText(rd.current, state.sim) : lt.why;
      it.bar.hidden = t.mark == null;
      if (t.mark) {
        it.fill.style.left = Math.min(t.mark.at, t.mark.zero) + '%'; it.fill.style.width = Math.abs(t.mark.at - t.mark.zero) + '%';
        it.tm.hidden = t.mark.target == null;
        if (t.mark.target != null) it.tm.style.left = `calc(${t.mark.target}% - 1px)`;
      }
      const lit = p.id === (state.hover ?? state.sel);
      it.dot.classList.toggle('on', lit); it.dot.classList.toggle('hot', p.id === state.hover); it.dot.classList.toggle('pinned', p.id === state.sel);
      it.card.classList.toggle('on', lit); it.card.setAttribute('aria-pressed', String(p.id === state.sel));
    }
    state.rds = rds; state.lts = lts;
    tipFor(state);
  }

  function tipFor(state) {
    const p = state.hover != null ? parts.find((x) => x.id === state.hover) : null;
    if (!p || !state.rds) { tip.hidden = true; return; }
    const rd = state.rds.get(p.id), a = last.anchors.get(p.id);
    if (!a || !a.ok) { tip.hidden = true; return; }
    const w = p.kind === 'joint' && rd.angle != null ? wrapped(rd.angle, p.type) : null;
    const rows = p.kind === 'joint' ? [['angle', w ? sgn(w.angle, 3) + (w.turns ? ' · ' + turnsText(w.turns) : '') : '—'], ['target', rd.target != null ? sgn(rd.target, 3) : '—'], ['current', rd.current != null ? currentText(rd.current, state.sim) : '—']]
      : p.kind === 'sensor' ? [['reading', partText(p, rd).val]] : [['battery', rd.battery != null ? rd.battery.toFixed(0) + ' %' : '—']];
    tip.replaceChildren();
    const k = el('div', 'bl-tk'); k.textContent = kicker(p) + (p.joint ? ' · ' + p.joint : '');
    const n = el('div', 'bl-tn'); n.textContent = p.name;
    const g = el('div', 'bl-tg');
    for (const [a1, b1] of rows) { const x = el('span'), y = el('span', 'num'); x.textContent = a1; y.textContent = b1; if (a1 === 'target' && b1 !== '—') y.className = 'num tgt'; g.append(x, y); }
    const h = el('div', 'bl-th'); h.textContent = 'Click to pin it in the part sheet';
    tip.append(k, n, g);
    if (state.sim && p.kind === 'joint' && rd.current != null) { const t = el('div', 'bl-ts'); t.textContent = 'LIVE · ' + CURRENT_TAG; tip.append(t); }
    tip.append(h);
    tip.hidden = false;
    tip.style.left = Math.max(PAD, a.x + 26 + 210 > last.W - PAD ? a.x - 236 : a.x + 26) + 'px';
    tip.style.top = Math.max(PAD, Math.min(last.H - tip.offsetHeight - PAD, a.y - 16)) + 'px';
  }

  // Links that sit in one spot on the model would put their dots on top of each other, and a dot under another cannot be clicked: each dot is pushed off
  // the others until they are APART px from one another, and never further than DRIFT px from the part's own place.
  function apart(truth) {
    const pts = [...truth].filter(([, a]) => a.ok).map(([id, a], i) => ({ id, ox: a.x, oy: a.y, x: a.x, y: a.y, i }));
    for (let round = 0; round < 40; round++) {
      let moved = false;
      for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
        const a = pts[i], b = pts[j];
        let dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
        if (d >= APART) continue;
        if (d < 0.01) { const t = (i + j) * 2.4; dx = Math.cos(t); dy = Math.sin(t); d = 1; }
        const push = (APART - d) / 2 + 0.01;
        a.x -= (dx / d) * push; a.y -= (dy / d) * push; b.x += (dx / d) * push; b.y += (dy / d) * push;
        moved = true;
      }
      for (const q of pts) { const dx = q.x - q.ox, dy = q.y - q.oy, d = Math.hypot(dx, dy); if (d > DRIFT) { q.x = q.ox + (dx / d) * DRIFT; q.y = q.oy + (dy / d) * DRIFT; } }
      if (!moved) break;
    }
    const out = new Map(truth);
    for (const q of pts) out.set(q.id, { ...truth.get(q.id), x: q.x, y: q.y });
    return out;
  }

  // The places: `anchors` is a Map id -> { x, y, ok } in pixels of the view, `rank` the ids in the order they earn a label. Labels fill the two gutters
  // (as many as fit under the toolbar), each on the side its dot is, in the order of its dot's height, pushed apart until none overlaps; the rest keep a dot.
  function place(truth, W, H, rank, state) {
    const anchors = apart(truth), BOTTOM = state.bottom ?? FOOT;
    last = { W, H, anchors };
    const room = Math.max(0, Math.floor((H - TOP - BOTTOM + GAP) / (CARD_H + GAP)));
    const mid = W / 2, side = { L: [], R: [] };
    const fits = showLabels && W >= 480;
    labelled = [];
    if (fits) {
      for (const id of state.sel != null ? [state.sel, ...rank.filter((x) => x !== state.sel)] : rank) {         // the pinned part always has its label
        const a = anchors.get(id);
        if (!a || !a.ok) continue;
        const want = a.x < mid ? 'L' : 'R', other = want === 'L' ? 'R' : 'L';
        if (side[want].length < room) side[want].push(id);
        else if (side[other].length < room) side[other].push(id);
      }
    }
    for (const [name, ids] of Object.entries(side)) {
      ids.sort((p, q) => anchors.get(p).y - anchors.get(q).y);
      const ys = ids.map((id) => Math.min(Math.max(anchors.get(id).y - CARD_H / 2, TOP), H - BOTTOM - CARD_H));
      for (let i = 1; i < ys.length; i++) ys[i] = Math.max(ys[i], ys[i - 1] + CARD_H + GAP);
      if (ys.length) ys[ys.length - 1] = Math.min(ys[ys.length - 1], H - BOTTOM - CARD_H);
      for (let i = ys.length - 2; i >= 0; i--) ys[i] = Math.min(ys[i], ys[i + 1] - CARD_H - GAP);
      ids.forEach((id, i) => labelled.push({ id, side: name, x: name === 'L' ? PAD : W - PAD - CARD_W, y: ys[i] }));
    }
    const byId = new Map(labelled.map((l) => [l.id, l]));
    for (const p of parts) {
      const it = items.get(p.id), a = anchors.get(p.id), l = byId.get(p.id);
      const visible = !!a && a.ok;
      it.dot.hidden = !visible;
      it.dot.classList.toggle('approx', visible && !!a.approx);
      if (visible) { it.dot.style.transform = `translate(${a.x.toFixed(1)}px, ${a.y.toFixed(1)}px)`; }
      it.card.hidden = !l;
      if (l) {
        it.card.style.transform = `translate(${l.x}px, ${l.y.toFixed(1)}px)`;
        const edge = l.side === 'L' ? l.x + CARD_W : l.x, ex = l.side === 'L' ? edge + STUB : edge - STUB, ly = l.y + CARD_H / 2;
        it.line.setAttribute('points', `${edge},${ly} ${ex},${ly} ${a.x},${a.y}`);
        it.line.setAttribute('visibility', 'visible');
      } else it.line.setAttribute('visibility', 'hidden');
      it.line.classList.toggle('on', !!l && p.id === (state.hover ?? state.sel));
    }
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    tipFor(state);
  }

  return {
    build, paint, place, legend,
    setLabels(on_) { showLabels = on_; },
    state: () => ({ labels: labelled.map((l) => l.id), dots: parts.filter((p) => { const a = last.anchors.get(p.id); return a && a.ok; }).map((p) => p.id), tip: !tip.hidden }),
    dispose() { root.remove(); },
  };
}
