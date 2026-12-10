// The page's run store (ADR-0011), shared by both renderers: a run is loaded by window, then by record.
//
//   1. the run's summary (key, status, seq, span, events, epochs, stream counts), and the live stream opened from its seq;
//   2. the window of ticks around the playhead, +-30 s, so the page draws at once, wherever in the run the playhead is;
//   3. the rest of the run in windows, in the background, outwards from what is loaded, one window per turn;
//   4. then the records of the live stream, applied in order. `seq` is checked: a gap reconnects from the last seq held.
//
// `fr` is the run's frames (CONTRACT.md) as the renderers read them: arrays indexed by the tick's number in the run, with
// holes where a tick is not loaded (`fr.ranges` lists what is: [first, end) pairs, sorted, merged). A seek into a part
// that is not loaded loads the window around it first. Plans and worlds are indexed by the number the server gave them;
// only those a loaded tick refers to are fetched. The store never rebuilds: it says what it added, wherever it is:
// onAppend({i0, i1, plans: [k, ...], worlds: [k, ...]}).
//
// A robot's named values (ADR-0013) are the run's `signals` ticks: `sig` holds them as columns, `sig.t[i]` the time of sample
// i and `sig.v[name][i]` its value (null where that sample had none). They are small: every sample is loaded when the run
// opens (in windows of SIG_WINDOW_S), the later ones come by record.

const API = '/api/v1/';
export const WINDOW_S = 60;
export const AHEAD_S = 30;
const SIG_WINDOW_S = 1800;
const RECORDS = ['tick', 'signals', 'plan', 'world', 'event', 'depth_frame', 'range_frame', 'objects', 'sighting', 'epoch', 'segment', 'end'];
export const SIGHTING_FRESH_S = 1.0;       // a sighting is "current" this long (the navigator looks every 0.5 s); the video's is the same
const DEPTH_STREAM = { f: 'sensors.depth.floor', o: 'sensors.depth.obstacle', v: 'sensors.depth.overhead', b: 'sensors.depth.below' };
const TICK_FIELDS = ['t', 'belief', 'truth', 'truth_3d', 'tilt', 'cmd', 'depth', 'plan_at', 'world_at'];
// the navigator's anomaly record (RFC-0019) as an event keeps it: the same fields libs/runfile's store.py keeps
const ANOMALY_FIELDS = ['anomaly', 'source', 'module', 'severity', 'detector', 'version', 'summary', 'values', 'margin', 'where', 'evidence', 'related', 'duration_s', 'truth'];
// the evaluator's records as their events keep them: store.py's EVALUATOR_FIELDS
const EVALUATOR_FIELDS = {
  evaluated: ['pass', 'failed', 'no_verdict', 'contacts_checked', 'contacts_by', 'contacts', 'contacts_omitted', 'contacts_why', 'min_drop', 'lowest_trunk', 'contact_events_omitted', 'invariant_events_omitted'],
  invariant: ['rule', 'why', 'first'],
  contact: ['phase', 't', 'truth_t', 'part', 'obstacle', 'by', 'depth_m', 'truth', 'pos', 'deepest_m', 'deepest_t', 'deep_pos', 'steps', 'duration_s'],
};
const picked = (raw, ks) => Object.fromEntries(ks.filter((k) => k in raw).map((k) => [k, raw[k]]));
// an event pushed live, in the shape the run's summary has it (store.py apply), so a run watched live and one reopened read the same
export function eventOf(d) {
  const own = { anomaly: ANOMALY_FIELDS, ...EVALUATOR_FIELDS }[d.kind], r = own && d.raw ? picked(d.raw, own) : {};
  return { t: d.t, kind: d.kind, text: d.text, ...(d.decision && { decision: d.decision }), ...(d.kind === 'room' && { room: d.room ?? null, votes: d.votes ?? {} }),
    ...(d.kind === 'area' && { area: d.area || {} }), ...(d.kind === 'site' && { site: d.site || {} }), ...(Object.keys(r).length && { [d.kind]: r }) };
}
// the evaluator's verdict in one word, as store.py's outcome_of: the run list's and the run badge's (STABILIZE-E, E1b)
export const outcomeOf = (raw) => (raw.no_verdict || raw.pass == null ? 'no_verdict' : raw.pass ? 'pass' : 'fail');
// a goal the navigator refused after it had moved is "stopped after N s: <why>", not "refused" (the contract's word is for a goal that would not
// start or go on; acceptance pass N7b). N is the one Mission Control says: the navigator's `time_s`, from the goal's start to the refusal, which the
// refusal's decision records (a run recorded before that has the refusal's time from the run's start). A run list row has a count of events, not
// them, so it has no N: it says "stopped: refused" for a run that ran (`length_s` of a row) and `refused` for one that did not.
export const endWord = (r) => {
  if (r.verdict !== 'refused') return r.verdict;
  const ev = (Array.isArray(r.events) ? r.events : []).findLast((e) => e.kind === 'refused');
  if (!ev) return (r.length_s ?? r.t1 - r.t0) > 0 ? 'stopped: refused' : r.verdict;
  const rec = ev.decision?.values?.time_s;
  const s = Math.round((typeof rec === 'number' ? rec : typeof ev.t === 'number' ? ev.t - r.t0 : 0) * 10) / 10;
  return s > 0 ? `stopped after ${s} s: ${ev.decision?.reason || 'refused'}` : r.verdict;
};
const idle = () => new Promise((r) => setTimeout(r, 0));

// the first index in [a, b) whose time is >= x (strict: > x)
function lower(ts, a, b, x, strict) {
  while (a < b) { const m = (a + b) >> 1; if (strict ? ts[m] <= x : ts[m] < x) a = m + 1; else b = m; }
  return a;
}

export class RunStore {
  constructor({ json, onAppend, onRecord, onStatus, onReload }) {
    Object.assign(this, { json, onAppend, onRecord, onStatus, onReload });
    this.gen = 0; this.run = null; this.pres = null; this.key = null;
    this.seq = 0; this.es = null; this.n0 = 0; this.s0 = 0; this.pumping = null;
    this.fr = this._frames();
    this.sig = { t: [], v: {} };
  }

  _frames() {
    const fr = { plans: [], worlds: [], ranges: [], objects: [], sightings: [] };
    for (const f of TICK_FIELDS) fr[f] = [];
    // The semantic map (RFC-0016): `objects` are its snapshots {t, objects, changes} and `sightings` the camera's {t, pose, hfov_deg, range_m, seen},
    // in time order and all loaded when the run opens (they are small next to the ticks), then by record. In the robot's map frame.
    const at = (list, t) => {
      let a = 0, b = list.length;                                 // the last record at or before t
      while (a < b) { const m = (a + b) >> 1; if (list[m].t <= t + 1e-9) a = m + 1; else b = m; }
      return a > 0 ? list[a - 1] : null;
    };
    fr.objectsAt = (t) => at(fr.objects, t);
    fr.sightingAt = (t) => { const l = at(fr.sightings, t); return l && t - l.t <= SIGHTING_FRESH_S ? l : null; };
    // the loaded tick at or before t (the first one after it when none is before; the nearest across a hole)
    fr.tickAt = (t) => {
      let best = -1;
      for (const [a, b] of fr.ranges) {
        if (t < fr.t[a]) return best >= 0 ? best : a;
        if (t <= fr.t[b - 1]) return lower(fr.t, a, b, t, true) - 1;
        best = b - 1;
      }
      return Math.max(best, 0);
    };
    // the first loaded tick whose time is after x (>= x for firstAt); fr.t.length when there is none
    const first = (strict) => (x) => {
      for (const [a, b] of fr.ranges) if (fr.t[b - 1] > x || (!strict && fr.t[b - 1] >= x)) return lower(fr.t, a, b, x, strict);
      return fr.t.length;
    };
    fr.firstAfter = first(true); fr.firstAt = first(false);
    return fr;
  }

  get ticks() { return this.ranges.reduce((n, [a, b]) => n + b - a, 0); }
  get ranges() { return this.fr.ranges; }
  get total() { return this.run?.ticks ?? 0; }
  get complete() { return this.total === 0 || (this.ranges.length === 1 && this.ranges[0][0] === 0 && this.ranges[0][1] >= this.total); }
  get lastT() { return this.fr.t.length ? this.fr.t[this.fr.t.length - 1] : -Infinity; }
  tickAt(t) { return this.fr.tickAt(t); }

  // true when the window around t is loaded (inside one loaded range, or the range reaches the run's edge)
  covers(t) {
    if (this.complete) return true;
    const t0 = t - AHEAD_S, t1 = t + AHEAD_S, fr = this.fr;
    return fr.ranges.some(([a, b]) => (a === 0 || fr.t[a] <= t0) && (b >= this.total || fr.t[b - 1] >= t1));
  }

  // Open a run: its summary, then the window around `at` ('start', 'end' or a time). Resolves once the page can draw.
  async open(key, at = 'start') {
    this.close();
    const gen = ++this.gen;
    this.key = key;
    const [run, pres] = await Promise.all([this.json(`${API}runs/${key}`), this.json(`${API}runs/${key}/presence`).catch(() => null)]);
    if (gen !== this.gen) return null;
    this.run = run; this.pres = pres; this.fr = this._frames(); this.seq = run.seq; this.n0 = run.ticks;
    this.s0 = run.samples ?? 0;
    this.sig = { t: [], v: Object.fromEntries((run.signals || []).map((d) => [d.name, []])) };
    const t = at === 'end' ? run.t1 : at === 'start' || at == null ? run.t0 : at;
    this.want = t;
    const count = (id) => run.streams?.find((s) => s.id === id)?.count ?? 0;
    this.planCount = count('plan.path'); this.worldCount = count('world.grid');
    this.fresh = run.ticks === 0 && !run.samples && !run.events.length && !this.planCount && !this.worldCount;
    if (run.status === 'live') this._connect(gen);
    if (this._hasSemantic()) await this._loadSemantic(gen);
    if (this.s0 > 0) await this._loadSignals(gen);
    if (gen !== this.gen) return null;
    if (this.n0 > 0) await this._fetch(gen, t - AHEAD_S, t + AHEAD_S);
    if (gen !== this.gen) return null;
    this.pumping = this._pump(gen);
    return { run, pres };
  }

  close() {
    this.gen++;
    if (this.es) { this.es.close(); this.es = null; }
  }

  // Resolves when the window around t is loaded: the playhead may be anywhere, the window is fetched first.
  async ensure(t) {
    this.want = t;
    for (let tries = 0, w = AHEAD_S; !this.covers(t) && tries < 4; tries++, w *= 2) await this._fetch(this.gen, t - w, t + w);
  }
  whenComplete() { return this.pumping || Promise.resolve(); }

  async _fetch(gen, from, to) {
    const w = await this.json(`${API}runs/${this.key}/frames?from=${from}&to=${to}`);
    if (gen === this.gen) this._ingest(w);
  }

  _hasSemantic() { return !!this.run.streams?.some((s) => s.id.startsWith('semantic.') && s.count > 0); }

  // The semantic map's snapshots and sightings the run had when it was opened. A live record can arrive while this is asked: both are
  // merged by time, so a record in both is kept once.
  async _loadSemantic(gen) {
    const w = await this.json(`${API}runs/${this.key}/semantic`).catch(() => null);
    if (!w || gen !== this.gen) return;
    for (const [list, got] of [[this.fr.objects, w.objects], [this.fr.sightings, w.sightings]]) {
      const have = new Set(list.map((x) => x.t));
      for (const x of got) if (!have.has(x.t)) list.push(x);
      list.sort((a, b) => a.t - b.t);
    }
  }

  // every sample the run had when it was opened, window by window (a sample on a window's edge comes twice: the index dedups)
  async _loadSignals(gen) {
    const run = this.run;
    for (let from = run.t0; from <= run.t1 + 1e-9 && gen === this.gen; from += SIG_WINDOW_S) {
      const w = await this.json(`${API}runs/${this.key}/signals?from=${from}&to=${from + SIG_WINDOW_S}`);
      if (gen !== this.gen) return;
      const sig = this.sig;
      for (let k = 0; k < w.t.length; k++) {
        const i = w.i0 + k;
        if (i >= this.s0) break;                                                      // later samples come by record
        if (sig.t[i] !== undefined) continue;
        sig.t[i] = w.t[k];
        for (const name of Object.keys(sig.v)) sig.v[name][i] = w.v[name]?.[k] ?? null;
      }
    }
  }

  // ---- windows ----------------------------------------------------------------------------------------------
  // the rest of the run, outwards from what is loaded, nearest the playhead first
  async _pump(gen) {
    let stuck = 0;
    while (gen === this.gen && !this.complete) {
      const gap = this._nextGap();
      if (!gap) break;
      const before = this.ticks;
      await this._fetch(gen, gap.from, gap.to);
      if (gen !== this.gen) return;
      stuck = this.ticks > before ? 0 : stuck + 1;
      if (stuck > 3) break;                                                          // the server holds fewer ticks than it said
      if (this.covers(this.want)) await idle();                                       // background: let the page breathe
    }
  }

  // the unloaded stretch whose loaded neighbour is nearest the playhead, as a time window starting at that neighbour
  _nextGap() {
    const fr = this.fr, n = this.total, r = fr.ranges, gaps = [];
    if (!r.length) return n ? { from: this.want - AHEAD_S, to: this.want + AHEAD_S } : null;
    if (r[0][0] > 0) gaps.push({ at: fr.t[r[0][0]], from: fr.t[r[0][0]] - WINDOW_S, to: fr.t[r[0][0]] });
    for (let k = 0; k < r.length; k++) {
      const end = r[k][1], next = r[k + 1] ? r[k + 1][0] : n;
      if (end < next) gaps.push({ at: fr.t[end - 1], from: fr.t[end - 1], to: fr.t[end - 1] + WINDOW_S });
    }
    gaps.sort((x, y) => Math.abs(x.at - this.want) - Math.abs(y.at - this.want));
    return gaps[0] || null;
  }

  _addRange(a, b) {
    const r = this.fr.ranges;
    r.push([a, b]);
    r.sort((x, y) => x[0] - y[0]);
    for (let k = 0; k + 1 < r.length;) { if (r[k][1] >= r[k + 1][0]) { r[k][1] = Math.max(r[k][1], r[k + 1][1]); r.splice(k + 1, 1); } else k++; }
  }

  // put a window's ticks where they belong; what was not loaded before is reported, run by run
  _ingest(w) {
    const fr = this.fr, runs = [];
    let cur = null;
    for (let k = 0; k < w.t.length; k++) {
      const i = w.i0 + k;
      if (i >= this.n0) break;                                                       // later ticks come by record
      if (fr.t[i] !== undefined) { cur = null; continue; }
      for (const f of TICK_FIELDS) fr[f][i] = w[f][k];
      if (cur && cur[1] === i) cur[1] = i + 1; else { cur = [i, i + 1]; runs.push(cur); }
    }
    const plans = [], worlds = [];
    for (const [k, p] of Object.entries(w.plans)) if (!fr.plans[+k]) { fr.plans[+k] = p; plans.push(+k); }
    for (const [k, x] of Object.entries(w.worlds)) if (!fr.worlds[+k]) { fr.worlds[+k] = x; worlds.push(+k); }
    for (const [a, b] of runs) this._addRange(a, b);
    runs.forEach(([a, b], n) => this.onAppend({ i0: a, i1: b, plans: n ? [] : plans, worlds: n ? [] : worlds }));
    if (!runs.length && (plans.length || worlds.length)) this.onAppend({ i0: 0, i1: 0, plans, worlds });
  }

  // ---- live, by record ------------------------------------------------------------------------------------------
  _connect(gen) {
    if (this.es) this.es.close();
    const es = this.es = new EventSource(`${API}runs/${this.key}/live?since=${this.seq}`);
    for (const kind of RECORDS) {
      es.addEventListener(kind, (e) => {
        if (gen !== this.gen || es !== this.es) return;
        const id = +e.lastEventId;
        if (id !== this.seq + 1) { this._connect(gen); return; }              // a gap: start again from the last seq held
        this.seq = id;
        this._apply(kind, JSON.parse(e.data));
      });
    }
    es.addEventListener('status', (e) => {
      if (gen !== this.gen || es !== this.es) return;
      const d = JSON.parse(e.data);
      if (d.generation != null && d.generation !== this.run.generation) { this.onReload(); return; }      // the file was read again from its start
      if (d.done) { this.run.status = d.status; if (d.status !== 'live') { es.close(); this.es = null; } this.onStatus(d); }
    });
    es.addEventListener('rewritten', () => { if (gen === this.gen) this.onReload(); });
  }

  _span(t) {
    const r = this.run;
    if (this.fresh) { r.t0 = t; r.t1 = t; this.fresh = false; } else { r.t0 = Math.min(r.t0, t); r.t1 = Math.max(r.t1, t); }
  }

  _count(id, n = 1) {
    const s = this.run.streams.find((x) => x.id === id);
    if (!s) return;
    s.count += n; s.missing = s.count === 0; delete s.why;
  }

  _apply(kind, d) {
    const r = this.run, fr = this.fr;
    if (kind === 'tick') {
      this._span(d.t);
      const i = r.ticks;
      fr.t[i] = d.t; fr.belief[i] = d.belief; fr.truth[i] = d.truth; fr.truth_3d[i] = d.truth_3d ?? null; fr.tilt[i] = d.tilt; fr.cmd[i] = d.cmd; fr.depth[i] = d.depth;
      fr.plan_at[i] = this.planCount - 1; fr.world_at[i] = this.worldCount - 1;
      r.ticks = i + 1;
      this._addRange(i, i + 1);
      this._count('belief.pose'); this._count('belief.track');
      if (d.truth) { this._count('truth.pose'); this._count('truth.track'); }
      if (d.tilt) this._count('sensors.tilt');
      if (d.depth?.length) { this._count('sensors.depth'); for (const p of d.depth) this._count(DEPTH_STREAM[p[3]] ?? DEPTH_STREAM.o); }
      this.onAppend({ i0: i, i1: i + 1, plans: [], worlds: [] });
    } else if (kind === 'signals') {
      this._span(d.t);
      const i = r.samples ?? 0, sig = this.sig;
      sig.t[i] = d.t;
      for (const name of Object.keys(sig.v)) {
        const v = d.values[name];
        sig.v[name][i] = v === undefined ? null : v;
        if (v !== undefined) this._count('signals.' + name);
      }
      r.samples = i + 1;
      const ts = sig.t[i] - sig.t[0];
      if (ts > 0) for (const s of r.streams) if (s.id.startsWith('signals.')) s.rate_hz = Math.round((s.count / ts) * 10) / 10;
    } else if (kind === 'plan') {
      this._span(d.t);
      fr.plans[this.planCount] = { t: d.t, path: d.path };
      this.onAppend({ i0: 0, i1: 0, plans: [this.planCount], worlds: [] });
      this.planCount++;
      this._count('plan.path');
      const gs = r.streams.find((x) => x.id === 'world.gaps');                      // the gaps need a plan and a world: the first plan brings the worlds already there
      if (gs && !gs.count && this.worldCount) { gs.count = this.worldCount; gs.missing = false; delete gs.why; }
    } else if (kind === 'world') {
      this._span(d.t);
      fr.worlds[this.worldCount] = { t: d.t, grid: d.grid, obstacles: d.obstacles, drops: d.drops };
      this.onAppend({ i0: 0, i1: 0, plans: [], worlds: [this.worldCount] });
      this.worldCount++;
      this._count('world.grid');
      if (this.planCount) this._count('world.gaps');
      for (const [id, list] of [['world.obstacles', d.obstacles], ['world.drops', d.drops]]) {
        const s = r.streams.find((x) => x.id === id);
        if (s) { s.count = list.length; s.missing = !list.length; }
      }
    } else if (kind === 'objects' || kind === 'sighting') {
      const list = kind === 'objects' ? fr.objects : fr.sightings, last = list[list.length - 1];
      if (!last || d.t > last.t) {                                                  // a record the open already loaded is not added twice
        list.push(kind === 'objects' ? { t: d.t, objects: d.objects, changes: d.changes } : { t: d.t, pose: d.pose, hfov_deg: d.hfov_deg, range_m: d.range_m, seen: d.seen });
        this._count(kind === 'objects' ? 'semantic.objects' : 'semantic.sighting');
      }
    } else if (kind === 'event') {
      this._span(d.t);
      r.events.push(eventOf(d));
      if (d.kind === 'evaluated' && d.raw && 'pass' in d.raw) r.outcome = outcomeOf(d.raw);
      this._count('events');
      if (d.kind === 'anomaly') this._count('anomalies');
    } else if (kind === 'depth_frame') {
      this._count('sensors.raw');
    } else if (kind === 'range_frame') {
      this._count('sensors.range');
    } else if (kind === 'epoch') {
      r.epochs.push({ from_t: d.t, map_to_world: d.map_to_world });
    } else if (kind === 'segment') {
      r.segments.push(d);
    } else if (kind === 'end') {
      r.status = d.verdict === 'stopped' ? 'stopped' : 'ended'; r.verdict = d.verdict;
      if (d.truth_copy && typeof d.truth_copy === 'object') r.truth_copy = d.truth_copy;
    }
    const ts = r.t1 - r.t0;
    if (kind === 'tick' && ts > 0 && r.ticks > 1) for (const s of r.streams) if (s.rate_hz != null || s.id.startsWith('belief.')) s.rate_hz = Math.round((s.count / ts) * 10) / 10;
    r.seq = this.seq;
    this.onRecord(kind, d);
  }
}
