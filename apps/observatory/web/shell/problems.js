// The run's problems as spans in time (stage 2 of the replay): a contact episode and a proximity alert each start at an `enter` event and end at that episode's
// `exit`; an enter with no exit after it lasts to the run's end (`to` null: the reader says where that is, a live run's end moves). Both the map's ring and the
// problems lane draw from these, so they cannot disagree. Contacts are the harness's `contact` events (ADR-0033); an alert is the runner's anomaly `proximity_alert`,
// whose `values.alert_m` is the distance the run recorded: the ring is drawn from it, never from the profile as it is now.
const finite = (v) => typeof v === 'number' && Number.isFinite(v);
export const isAlert = (a) => !!a && (a.detector === 'proximity_alert' || a.anomaly === 'proximity_alert');
// The moment an event is about: a contact's `t`, or an anomaly's `values.t` (the runner's, beside `truth_t`), else the record's own time. An exit is said
// 0.5 s after the sample it names, when the run file has passed it, so its record's time is late by that much.
export const aboutT = (e) => { const r = e.contact || e.anomaly?.values || {}; return finite(r.t) ? r.t : e.t; };

// A run evaluated by the MuJoCo checker (ADR-0033 decision 2) writes no contact events: its contacts are the list in the `evaluated` event. Each listed contact is
// then a contact of no length at its time, so the map and the lane show it as they show a recorded one. Recorded contact events, when there are any, win.
export function withEvaluatedContacts(events) {
  if (events.some((e) => e.contact)) return events;
  const j = events.find((e) => e.kind === 'evaluated' && Array.isArray(e.evaluated?.contacts) && e.evaluated.contacts.length);
  if (!j) return events;
  const made = [];
  for (const c of j.evaluated.contacts) {
    if (!finite(c.t)) continue;
    const rec = { part: c.part ?? null, obstacle: c.obstacle ?? null, ...(Array.isArray(c.pos) ? { pos: c.pos } : {}), from_evaluated: true };
    made.push({ t: c.t, kind: 'contact', contact: { ...rec, phase: 'enter' } }, { t: c.t, kind: 'contact', contact: { ...rec, phase: 'exit' } });
  }
  return [...events, ...made].sort((a, b) => a.t - b.t);
}

// [{ kind: 'contact' | 'alert', from, to | null, ev: the enter's index in events, part, obstacle, r }], by start time. Several contacts are open at once (the
// recorder keeps one episode per part and obstacle, ADR-0033): an exit closes the open episode of its own part and obstacle, never another's. An exit written
// before its enter's time (the recorder writes ahead of the file) closes it where it began rather than leaving it open. One alert ring is open at a time.
// A span's times are the moments the records are about (aboutT).
export function problemSpans(events) {
  const open = new Map(), out = [];
  withEvaluatedContacts(events).forEach((e, ev) => {
    const kind = e.contact ? 'contact' : isAlert(e.anomaly) ? 'alert' : null;
    if (!kind || !finite(e.t)) return;
    const rec = kind === 'contact' ? e.contact : e.anomaly.values || {}, phase = rec.phase, at = aboutT(e);
    const key = kind === 'contact' ? `contact|${e.contact.part ?? ''}|${rec.obstacle ?? ''}` : 'alert';
    if (phase === 'enter') {
      const s = { kind, from: at, to: null, ev, part: e.contact?.part ?? null, obstacle: rec.obstacle ?? null, r: kind === 'alert' && finite(rec.alert_m) ? rec.alert_m : null };
      (open.get(key) || open.set(key, []).get(key)).push(s);
      out.push(s);
    } else if (phase === 'exit') {
      const s = open.get(key)?.shift();
      if (s) s.to = Math.max(at, s.from);
    }
  });
  return out.sort((a, b) => a.from - b.from);
}
