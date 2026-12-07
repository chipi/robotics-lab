// The clearance route's series (ADR-0030, stage 3 of the replay) as the lane and the Moment tab read it: {t[], clearance_m[], obstacle[], obstacles[], alert_m, radius_m}, one
// sample per tick that had a truth. The route rounds a time to the millisecond, so a sample is a tick's own within TICK_EPS.
const TICK_EPS = 6e-4;
const finite = (v) => typeof v === 'number' && Number.isFinite(v);

// the index of the smallest clearance (the first, on a tie); -1 for no sample
export function lowest(c) {
  let k = -1;
  for (let i = 0; i < c.t.length; i++) if (finite(c.clearance_m[i]) && (k < 0 || c.clearance_m[i] < c.clearance_m[k])) k = i;
  return k;
}

// the sample the tick at `tickT` has when the playhead is at `t`: the last one at or before the playhead, kept only if it is that tick's own (a tick with no truth has none;
// an earlier tick's sample is not its clearance); -1 when there is none
export function clearanceAt(c, t, tickT) {
  let a = 0, b = c.t.length;
  while (a < b) { const m = (a + b) >> 1; if (c.t[m] <= t + TICK_EPS) a = m + 1; else b = m; }
  return a > 0 && Math.abs(c.t[a - 1] - tickT) < TICK_EPS ? a - 1 : -1;
}

// [from, to) index ranges of the samples with no hole between them: a hole is a step over 2.5 times the run's tick step (the route's `tick_s`, over all its ticks;
// else the samples' median step, as lanes.js draws its gaps), so a stretch with no truth is a break in the line and not a straight line across it. The samples'
// median alone missed the holes where half the steps or more are holes (stage 3's open item, 2026-12-07)
export function segmentsOf(c) {
  const n = c.t.length, d = [];
  for (let i = 1; i < n; i++) d.push(c.t[i] - c.t[i - 1]);
  const med = c.tick_s > 0 ? c.tick_s : d.length ? d.slice().sort((x, y) => x - y)[d.length >> 1] : 0, out = [];
  let from = 0;
  for (let i = 1; i <= n; i++) if (i === n || (med > 0 && c.t[i] - c.t[i - 1] > 2.5 * med)) { out.push([from, i]); from = i; }
  return n ? out : [];
}

// the lane's scale, 0 to `top` metres: the largest clearance, but never above 4 times the larger of the alert distance, the radius and the minimum (a run that kept
// metres from everything would put the two lines on the floor), and never so low that a line has no room for its label; `cut`: some clearance is above it, drawn at the top
export function scaleOf(c) {
  let peak = 0;
  for (const v of c.clearance_m) if (finite(v) && v > peak) peak = v;
  const k = lowest(c), ref = Math.max(finite(c.alert_m) ? c.alert_m : 0, finite(c.radius_m) ? c.radius_m : 0, k >= 0 ? c.clearance_m[k] : 0);
  const top = ref > 0 ? Math.max(1.25 * ref, Math.min(peak, 4 * ref)) : peak || 1;
  return { top, cut: peak > top + 1e-9 };
}
