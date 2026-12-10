// The trace under a part's numbers on the sheet: its angle and, where the robot sends it, its target over the last WINDOW_S seconds, drawn from the
// history the page keeps from the state stream (app.js, `S.hist`: { robot: { joint: { a: [[t, rad]], g: [[t, rad]] } } }). Nothing is stored on the server.
import { sgn } from './bodyparts.js';

const NS = 'http://www.w3.org/2000/svg';
const W = 400, H = 96;

export function traceBlock(part, ctx, windowS, el) {
  const rec = (ctx.hist && ctx.hist[part.joint]) || {}, t0 = ctx.now - windowS;
  const within = (list) => (list || []).filter(([t]) => t >= t0 && t <= ctx.now + 1);
  const a = within(rec.a), g = within(rec.g);
  const head = el('div', 'tr-head', el('span', null, `Last ${windowS} s · `, el('b', 'tr-la', 'angle'), part.type === 'continuous' ? el('span', 'none', ' (unwrapped)') : null, g.length ? [' · ', el('b', 'tr-lg', 'target')] : [' · ', el('span', 'none', 'target not sent yet')]),
    el('span', 'mono', `−${windowS} s … now`));
  if (a.length < 2) return el('div', 'ps-trace', head, el('div', 'tr-wait none', `Collecting: ${a.length} of the 2 samples a line needs (the robot reports about twice a second)`));
  const vals = [...a, ...g].map(([, v]) => v);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = Math.max(0.05, (hi - lo) * 0.15);
  lo -= pad; hi += pad;
  const x = (t) => ((t - t0) / windowS) * W, y = (v) => H - ((v - lo) / (hi - lo)) * H;
  const line = (cls, list) => { const l = document.createElementNS(NS, 'polyline'); l.setAttribute('class', cls); l.setAttribute('fill', 'none'); l.setAttribute('points', list.map(([t, v]) => `${x(t).toFixed(1)},${y(v).toFixed(1)}`).join(' ')); return l; };
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('class', 'tr-svg'); svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `${part.name}: angle ${sgn(a[a.length - 1][1], 3)} rad now, ${a.length} samples in the last ${windowS} s`);
  if (lo < 0 && hi > 0) { const z = document.createElementNS(NS, 'line'); z.setAttribute('class', 'tr-zero'); z.setAttribute('x1', 0); z.setAttribute('x2', W); z.setAttribute('y1', y(0)); z.setAttribute('y2', y(0)); svg.append(z); }
  if (g.length > 1) svg.append(line('tr-g', g));
  svg.append(line('tr-a', a));
  return el('div', 'ps-trace', head, svg, el('div', 'tr-range mono', el('span', null, sgn(lo, 2)), el('span', null, `${a.length} samples`), el('span', null, sgn(hi, 2))));
}
