// The run's problems as spans in time (stage 2 of the replay): a contact episode and a proximity alert each start at an `enter` event and end at the next `exit` of
// their kind; an enter with no exit after it lasts to the run's end (`to` null: the reader says where that is, a live run's end moves). Both the map's ring and the
// problems lane draw from these, so they cannot disagree. Contacts are the harness's `contact` events (ADR-0033); an alert is the runner's anomaly `proximity_alert`,
// whose `values.alert_m` is the distance the run recorded: the ring is drawn from it, never from the profile as it is now.
const finite = (v) => typeof v === 'number' && Number.isFinite(v);
export const isAlert = (a) => !!a && (a.detector === 'proximity_alert' || a.anomaly === 'proximity_alert');

// [{ kind: 'contact' | 'alert', from, to | null, ev: the enter's index in events, part, obstacle, r }], by start time
export function problemSpans(events) {
  const open = { contact: [], alert: [] }, out = [];
  events.forEach((e, ev) => {
    const kind = e.contact ? 'contact' : isAlert(e.anomaly) ? 'alert' : null;
    if (!kind || !finite(e.t)) return;
    const rec = kind === 'contact' ? e.contact : e.anomaly.values || {}, phase = rec.phase;
    if (phase === 'enter') {
      const s = { kind, from: e.t, to: null, ev, part: e.contact?.part ?? null, obstacle: rec.obstacle ?? null, r: kind === 'alert' && finite(rec.alert_m) ? rec.alert_m : null };
      open[kind].push(s); out.push(s);
    } else if (phase === 'exit') {
      for (const s of open[kind]) if (e.t >= s.from) s.to = e.t;
      open[kind] = [];
    }
  });
  return out.sort((a, b) => a.from - b.from);
}
