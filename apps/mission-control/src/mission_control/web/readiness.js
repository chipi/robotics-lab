// The robot page's readiness card (look-and-feel U23): named checks, each computed from a field GET /robots/{id} already carries, so no new route.
// A field the view does not carry reads "unknown", never ok: an absent value is not a pass. Loaded by app.js the first time a robot page opens, so
// the phone overview (the page's first load) does not fetch it. Pure apart from paint(), which builds the card from what app.js hands it.

// The link values the adapters report in status.link: the fake's, the duck's gate (sim and real), nxt-web's (usb, bluetooth, or its own fake and sim) and the EV3 gate's (local). Any
// other value is one this card does not know, so it reads unknown instead of passing.
const LINKS = { fake: 'a simulated link', 'duck-gate': "the duck's gate", usb: 'USB', bluetooth: 'Bluetooth', sim: 'the simulator', local: 'local: its gate runs on the robot itself (the brick, or this host in the simulator)' };
const has = (v) => v !== undefined;
const row = (id, what, status, val, extra = {}) => ({ id, what, status, val, ...extra });

// r: the robot view; fit: app.js's alarmChecks(r), for the alarm window it already counts. Returns one check per named requirement, in the card's order.
export function checks(r, fit = []) {
  const l = r.lock, st = r.status;
  // how long it has been silent: from the last state the page saw (state_at, which the page keeps current), not the age the last GET carried, which stops growing
  const silence = r.state_at != null ? Math.round(Math.max(0, Date.now() - r.state_at) / 1000) : r.last_seen_age_s;
  const out = [];
  out.push(!has(r.online) ? row('online', 'Online', 'unknown', 'the robot view does not say')
    : r.online ? row('online', 'Online', 'ok', 'answering')
    : row('online', 'Online', 'error', silence != null ? `offline: it has not answered for ${silence} s` : 'offline: it has not answered yet'));
  out.push(!l ? row('gate', 'Its gate answers', 'unknown', 'no lock in the robot view')
    : l.unreachable ? row('gate', 'Its gate answers', 'error', 'its gate does not answer') : row('gate', 'Its gate answers', 'ok', 'answers'));
  out.push(!l || l.unreachable ? row('free', 'Nobody holds it', 'unknown', 'not known')
    : l.holder && l.goal_run != null && l.goal_run === r.goal_run ? row('free', 'Nobody holds it', 'neutral', `busy: its own goal run #${l.goal_run} holds it`, { busy: true, word: 'busy' })
    : l.holder ? row('free', 'Nobody holds it', 'warn', `held by ${l.holder}${r.goal_run != null ? `: goal run #${r.goal_run}` : ''}`) : row('free', 'Nobody holds it', 'ok', 'free'));
  out.push(!st || st.link == null ? row('link', 'Link to the robot', 'unknown', 'its status carries no link')
    : LINKS[st.link] ? row('link', 'Link to the robot', 'ok', LINKS[st.link])
    : row('link', 'Link to the robot', 'unknown', `a link this page does not know: ${st.link}`));
  // the server's rule (r.battery, from the same hysteresis state that raises low_battery): the page holds no threshold of its own. The view is read again every
  // 5 s on the robot's page, and when a low_battery alarm arrives, so its verdict is not older than that.
  const b = r.battery;
  out.push(!b || typeof b.pct !== 'number' || typeof b.low !== 'boolean' ? row('battery', 'Battery not low', 'unknown', 'the robot view carries no battery')
    : b.low ? row('battery', 'Battery not low', 'error', `${Math.round(b.pct)} %: low (the server raises it under ${b.low_pct} % and clears it over ${b.clear_pct} %)`)
    : row('battery', 'Battery not low', 'ok', `${Math.round(b.pct)} %`));
  const set = st && st.flags ? Object.entries(st.flags).filter(([, v]) => v).map(([k]) => k) : null;
  out.push(!set ? row('flags', 'No status flag set', 'unknown', 'its status carries no flags')
    : set.length ? row('flags', 'No status flag set', 'error', set.join(', ')) : row('flags', 'No status flag set', 'ok', 'none'));
  const alarm = fit.find((c) => c.id === 'alarms');
  out.push(!has(r.alarms) || !alarm ? row('alarms', 'No major or critical alarm in the last 60 s', 'unknown', 'the robot view carries no alarms')
    : alarm.ok === false ? row('alarms', 'No major or critical alarm in the last 60 s', 'error', alarm.val) : row('alarms', 'No major or critical alarm in the last 60 s', 'ok', 'none'));
  // A robot's own must-not limits (RFC-0014 3.4.8: a speed cap, a clearance) are optional: none of its own is a declared state. What it can enforce is its
  // capabilities.guardrails; only a robot that has neither leaves every goal's guardrails unenforced, and that is the warning.
  const can = r.capabilities && Array.isArray(r.capabilities.guardrails) ? r.capabilities.guardrails : [];
  out.push(!Array.isArray(r.guardrails) ? row('guardrails', 'Guardrails declared', 'unknown', 'the robot view carries none')
    : r.guardrails.length ? row('guardrails', 'Guardrails declared', 'ok', `${r.guardrails.length} must-not rule${r.guardrails.length === 1 ? '' : 's'}`)
    : can.length ? row('guardrails', 'Guardrails declared', 'ok', `none of its own; it can enforce ${can.join(', ')}`)
    : row('guardrails', 'Guardrails declared', 'warn', 'none declared, and it can enforce none'));
  out.push(!has(r.profile) ? row('profile', 'Settings known', 'unknown', 'the robot view carries no profile')
    : r.profile === null ? row('profile', 'Settings known', 'neutral', "the robot's own file")
    : row('profile', 'Settings known', 'ok', r.profile.version != null ? `version ${r.profile.version}, ${r.profile.variant} variant` : `the robot's own file, ${r.profile.variant} variant`));
  return out;
}

// The verdict: the worst check decides; any unknown with nothing worse says so instead of "ready".
const ORDER = ['error', 'warn', 'unknown'];
const WORD = { ok: 'ready', warn: 'check first', error: 'not ready', unknown: 'not known', neutral: 'busy' };
export function overall(list) {
  const worst = ORDER.find((s) => list.some((c) => c.status === s));
  // nothing worse than a robot that is running its own goal: neither ready for another nor a warning
  const status = worst || (list.some((c) => c.busy) ? 'neutral' : 'ok');
  return { status, word: WORD[status], passed: list.filter((c) => c.status === 'ok' || c.status === 'neutral').length, of: list.length };
}

// host, sum: the card's body and its head's count; chip: the robot page's header verdict, the same word and glyph as the card's; h, badge: app.js's element builder and status badge (badge(status, word, attrs, wordAttrs));
// label(status): the status's own word, status.js's when it loaded
// sync(el, ...kids): app.js's syncKids, which leaves a child that is the same as before alone (so a link in the card keeps the focus through a repaint);
// extras: { check id: a node } appended to that check's row (the Observatory link for an alarm or for who holds the robot)
export function paint({ host, sum, chip, list, h, badge, label, sync = (el, ...kids) => el.replaceChildren(...kids), extras = {} }) {
  const v = overall(list);
  const count = `${v.passed} of ${v.of}`;
  if (sum.textContent !== count) sum.textContent = count;
  sum.className = 'sum ' + (v.status === 'ok' || v.status === 'neutral' ? 'ok' : v.status === 'error' ? 'bad' : '');
  if (chip) { chip.hidden = false; chip.dataset.status = v.status; sync(chip, badge(v.status, v.word)); }
  sync(host,
    h('div', { class: 'readyhead' }, badge(v.status, v.word, { id: 'readiness-overall' }), h('span', { class: 'faint' }, 'from what the robot reports; an unknown is not a pass')),
    h('ul', { id: 'readiness-checks', class: 'checks' }, list.map((c) => h('li', { 'data-check': c.id, 'data-status': c.status },
      badge(c.status, c.word || label(c.status), { class: 'ui-badge ready-badge' }), h('span', { class: 'what' }, c.what), h('span', { class: 'val' }, c.val), extras[c.id]))));
}
