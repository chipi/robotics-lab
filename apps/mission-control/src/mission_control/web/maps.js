"use strict";
/* The Maps panel and the Map selector (RFC-0040 section 3.1, step S4). Everything is a call of the maps API in CONTRACT.md ("A site's maps"): list, import
   a grid file or a floor plan, preview a floor plan, rename, make default, place by hand, retire, the PNG of a stored map. Loaded before app.js; it uses
   app.js's h, $, api, S, toast, guard, dangerous, setKids, robot, loadSites, requestDraw and V, only when called. The stored map is drawn under the areas and
   objects in the site frame, placed by its anchor; a floor plan is imported by marking, on the picture, a length, the origin, +x and a point inside. */

const MP = {
  site: null, maps: [], show: null, want: null, seq: 0, place: null, bitmaps: {}, ready: {}, tinted: {},
  fp: { file: null, img: null, step: "scale", scale: [], origin: null, xaxis: null, inside: null, prev: null, prevImg: null, busy: false },
  grid: null,
};
const MP_STEPS = [
  ["scale", "1 Length", "Click the two ends of a length you know on the picture (a wall, a doorway), then say how long it is."],
  ["origin", "2 Origin", "Click the point that is the map's origin (0, 0): a corner of the flat is easy to find again."],
  ["xaxis", "3 +x", "Optional: click a point along +x from the origin. Skipped, +x is the picture's right."],
  ["inside", "4 Inside", "Click inside the flat, in the middle of a room: the free space is filled from there, up to the walls."],
];
const mpDeg = (rad) => Math.round(rad * 180 / Math.PI * 100) / 100;
const mpSite = () => S.sites.find((s) => s.id === S.site) || null;

function mpCorners(m, a) {
  const c = Math.cos(a.yaw), s = Math.sin(a.yaw), [ox, oy] = m.origin, w = m.width * m.resolution_m, hh = m.height * m.resolution_m;
  return [[0, 0], [w, 0], [0, hh], [w, hh]].map(([x, y]) => [a.x + c * (ox + x) - s * (oy + y), a.y + s * (ox + x) + c * (oy + y)]);
}

// The picture of a stored map (the server's PNG: occupied dark, free light, unknown grey) as a bitmap with the unknown cells transparent and the others in
// the page's own map colours, kept until the theme changes.
const mpKey = (site, m) => site + "/" + m.id + "/" + m.sha256;
async function mpBitmap(site, m) {
  const key = mpKey(site, m);
  if (!MP.bitmaps[key]) {
    MP.bitmaps[key] = fetch(`${API}/sites/${site}/maps/${m.id}/image`, { headers: S.token ? { Authorization: "Bearer " + S.token } : {} })
      .then((r) => { if (!r.ok) throw new Error(`the map's picture: HTTP ${r.status}`); return r.blob(); }).then((b) => createImageBitmap(b)).then((bmp) => { MP.ready[key] = bmp; return bmp; });
    MP.bitmaps[key].catch(() => { delete MP.bitmaps[key]; });
  }
  return MP.bitmaps[key];
}
function mpTint(bmp, colours, key) {
  const sig = key + "|" + colours.join("|");
  if (key && MP.tinted[key] && MP.tinted[key].sig === sig) return MP.tinted[key].cv;
  const cv = document.createElement("canvas"); cv.width = bmp.width; cv.height = bmp.height;
  const cx = cv.getContext("2d", { willReadFrequently: true }); cx.drawImage(bmp, 0, 0);
  const img = cx.getImageData(0, 0, cv.width, cv.height), d = img.data, paint = colours.map((c) => { const t = document.createElement("canvas").getContext("2d"); t.fillStyle = c; t.fillRect(0, 0, 1, 1); return t.getImageData(0, 0, 1, 1).data; });
  for (let i = 0; i < d.length; i += 4) {
    const v = d[i], p = v < 100 ? paint[0] : v > 200 ? paint[1] : null;
    if (p) { d[i] = p[0]; d[i + 1] = p[1]; d[i + 2] = p[2]; d[i + 3] = 255; } else d[i + 3] = 0;
  }
  cx.putImageData(img, 0, 0);
  if (key) MP.tinted[key] = { sig, cv };
  return cv;
}

// A map's cells onto the page's canvas, placed by `a` (the anchor: the map file's frame in the site frame): image pixel (i, j), j down, is the file-frame point
// (ox + i res, oy + (height - j) res), turned by the yaw and moved by (x, y), then the view's scale.
function mpPlace(ctx, cv, m, a, view, alpha) {
  const k = view.scale, c = Math.cos(a.yaw), s = Math.sin(a.yaw), r = m.resolution_m, [ox, oy] = m.origin, top = oy + m.height * r;
  ctx.save();
  ctx.globalAlpha = alpha; ctx.imageSmoothingEnabled = false;
  ctx.transform(k * c * r, -k * s * r, k * s * r, k * c * r, view.ox + k * (a.x + c * ox - s * top), view.oy - k * (a.y + s * ox + c * top));
  ctx.drawImage(cv, 0, 0);
  ctx.restore();
}

const Maps = {
  state: () => MP,
  shown: () => MP.maps.find((m) => m.id === MP.show) || null,

  async load() {
    const site = S.site, seq = ++MP.seq;
    if (!site) { MP.site = null; MP.maps = []; MP.show = null; MP.place = null; Maps.render(); requestDraw(); return; }
    const maps = (await api("GET", `/sites/${site}/maps`)).maps;
    if (seq !== MP.seq || S.site !== site) return;
    const changed = MP.site !== site;
    MP.site = site; MP.maps = maps;
    const want = MP.want; MP.want = null;
    if (want && maps.some((m) => m.id === want)) MP.show = want;
    else if (changed || !maps.some((m) => m.id === MP.show)) MP.show = (maps.find((m) => m.default) || {}).id || null;
    if (MP.place && (changed || !maps.some((m) => m.id === MP.place.id))) MP.place = null;
    await Maps.warm();
    if (seq !== MP.seq) return;
    Maps.render(); requestDraw();
  },

  // the pictures the page may draw are fetched before it draws them, so a repaint is never a wait
  async warm() {
    const want = [MP.show, MP.place && MP.place.id, (MP.maps.find((m) => m.default) || {}).id].filter(Boolean);
    await Promise.all([...new Set(want)].map((id) => mpBitmap(MP.site, MP.maps.find((m) => m.id === id)).catch(() => null)));
  },

  // A change of the site's maps (an import, a rename, a default, a retire) is a change of what the Goal panel's Map choice offers the robot, so both are read again.
  async changed() { await Maps.load(); await loadMapChoices(); },

  extent() {
    const out = [];
    for (const m of MP.maps) {
      if (m.id === MP.show && !(MP.place && MP.place.id === m.id)) out.push(...mpCorners(m, m.anchor));
      if (MP.place && MP.place.id === m.id) out.push(...mpCorners(m, Maps.placeAnchor()));
    }
    return out;
  },

  placeAnchor() { const p = MP.place; return { x: p.x, y: p.y, yaw: p.yawDeg * Math.PI / 180 }; },

  // Drawn by app.js's draw() after the grid lines, under the robot's own map, the areas and the objects.
  paint(ctx, col, view) {
    if (!MP.site || MP.site !== S.site) return;
    const colours = [col("--data-occupied"), col("--data-free")], skip = $("layer-grid").checked && S.map && S.map.map;      // the Map layer draws the given map itself when it is on
    const one = (m, a, alpha) => {
      const key = mpKey(MP.site, m);
      if (MP.ready[key]) mpPlace(ctx, mpTint(MP.ready[key], colours, key), m, a, view, alpha);
    };
    const place = MP.place && MP.maps.find((m) => m.id === MP.place.id);
    const baseId = place ? (MP.show !== place.id ? MP.show : (MP.maps.find((x) => x.default && x.id !== place.id) || {}).id) : MP.show;
    const base = MP.maps.find((m) => m.id === baseId);
    if (base && base.id !== skip) one(base, base.anchor, place ? 0.9 : 0.8);
    if (place) one(place, Maps.placeAnchor(), 0.6);
  },

  render() {
    Maps.renderSelector(); Maps.renderPanel(); Maps.renderPlace(); Maps.renderImport();
  },

  renderSelector() {
    const sel = $("map-sel"), sig = JSON.stringify([MP.site, MP.maps.map((m) => [m.id, m.name, m.default])]);
    if (sel.dataset.sig !== sig) {
      sel.dataset.sig = sig;
      sel.replaceChildren(h("option", { value: "" }, "none: explore"), ...MP.maps.map((m) => h("option", { value: m.id }, m.name + (m.default ? " (default)" : ""))));
    }
    sel.disabled = !MP.site;
    sel.value = MP.show || "";
  },

  // the shown map, and the Goal panel's Map choice with it, when the robot is offered that map (`prior:<id>`; none is the robot's own live map)
  choose(id) {
    MP.show = id || null;
    Maps.warm().then(() => { Maps.render(); requestDraw(); });
    const g = $("g-map"), want = id ? "prior:" + id : "live";
    if (g && [...g.options].some((o) => o.value === want) && g.value !== want) { g.value = want; g.dispatchEvent(new Event("change")); }
  },
  followChoice(key) {
    if (key && key.startsWith("prior:") && MP.maps.some((m) => m.id === key.slice(6))) { MP.show = key.slice(6); Maps.warm().then(() => { Maps.render(); requestDraw(); }); }
    else if (key === "live") { MP.show = null; Maps.render(); requestDraw(); }
  },

  renderPanel() {
    const box = $("map-list"), site = mpSite();
    setKids($("maps-site"), site ? `Maps of ${site.name}. A run plans on one of them before the robot has been there.` : "Pick a site for this robot to see its maps, or import one into a new site below.");
    const sig = JSON.stringify([MP.site, MP.show, MP.maps.map((m) => [m.id, m.name, m.default, m.anchor, m.sha256])]);
    if (box.dataset.sig === sig && box.firstChild) return;
    box.dataset.sig = sig;
    if (!MP.site) { box.replaceChildren(); return; }
    if (!MP.maps.length) { box.replaceChildren(h("div", { class: "dim", id: "map-none" }, "No maps yet: the robot explores here and draws its own. Import a floor plan or a map file below.")); return; }
    box.replaceChildren(h("ul", { class: "list" }, MP.maps.map((m) => Maps.row(m))));
  },

  row(m) {
    const a = m.anchor, W = (m.width * m.resolution_m).toFixed(2), H = (m.height * m.resolution_m).toFixed(2);
    const name = h("input", { class: "grow", value: m.name, "aria-label": "Map name", "data-map": m.id, onchange: guard(async (ev) => {
      try { await api("PUT", `/sites/${MP.site}/maps/${m.id}`, { name: ev.target.value }); } catch (e) { ev.target.value = m.name; throw e; }
      await Maps.changed();
    }) });
    const show = h("button", { class: "btn sm", type: "button", "data-map": m.id, "data-action": "show", "aria-pressed": String(m.id === MP.show), onclick: () => Maps.choose(m.id === MP.show ? null : m.id) }, m.id === MP.show ? "Shown" : "Show");
    const def = h("button", { class: "btn sm", type: "button", "data-map": m.id, "data-action": "default", disabled: m.default, onclick: guard(async () => {
      await api("PUT", `/sites/${MP.site}/maps/${m.id}`, { default: true }); await Promise.all([loadSites(), Maps.changed()]); toast(`${m.name} is the default map of this site.`);
    }) }, m.default ? "Default" : "Make default");
    const place = h("button", { class: "btn sm", type: "button", "data-map": m.id, "data-action": "place", onclick: () => Maps.startPlace(m) }, "Place");
    const retire = dangerous(h("button", { class: "btn sm danger", type: "button", "data-map": m.id, "data-action": "retire" }, "Retire"),
      async () => { await api("DELETE", `/sites/${MP.site}/maps/${m.id}`); await Promise.all([loadSites(), Maps.changed()]); toast(`${m.name} is retired. Its files are kept: a run that used it still names it.`); });
    const orig = m.original && m.original.file ? h("a", { class: "open", href: `${API}/sites/${MP.site}/maps/${m.id}/files/original`, target: "_blank", rel: "noopener" }, "picture") : null;
    return h("li", { "data-map-row": m.id },
      h("div", { class: "row" }, name, show, def, place, retire),
      h("div", { class: "faint", style: "font-size:12px" },
        `${m.source.replace("_", " ")} · ${m.width} x ${m.height} cells of ${m.resolution_m} m (${W} x ${H} m) · placed ${a.by === "hand" ? "by hand" : "as the file says"}: ` +
        `(${a.x}, ${a.y}), ${mpDeg(a.yaw)} deg · ${m.sha256.slice(0, 10)} `, orig));
  },

  // --- place by hand: x, y and the turn of the map's file frame in the site frame; the map is drawn at them over the shown one as the fields change ----------
  startPlace(m) {
    MP.place = { id: m.id, x: m.anchor.x, y: m.anchor.y, yawDeg: mpDeg(m.anchor.yaw) };
    Maps.warm().then(() => { Maps.renderPlace(); requestDraw(); });
  },
  renderPlace() {
    const box = $("map-place"), p = MP.place, m = p && MP.maps.find((x) => x.id === p.id);
    box.hidden = !m;
    if (!m) return;
    $("mp-name").textContent = m.name;
    for (const [id, k] of [["mp-x", "x"], ["mp-y", "y"], ["mp-yaw", "yawDeg"]]) if (document.activeElement !== $(id)) $(id).value = p[k];
  },
  readPlace() {
    const p = MP.place;
    if (!p) return;
    for (const [id, k] of [["mp-x", "x"], ["mp-y", "y"], ["mp-yaw", "yawDeg"]]) { const v = parseFloat($(id).value); if (Number.isFinite(v)) p[k] = v; }
    requestDraw();
  },

  // --- import ------------------------------------------------------------------------------------------------------------------
  renderImport() {
    const into = $("mi-new").checked;
    $("mi-newname").hidden = !into;
    $("mi-robot-row").hidden = !(into && robot());
    $("mi-robot-name").textContent = robot() ? robot().id : "";
    if (!$("mi-default").dataset.touched) $("mi-default").checked = into || !MP.maps.some((m) => m.default);
  },
};

async function mpBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

// --- the file chosen: a grid file (a .yaml with its .pgm) or a picture (a floor plan) ---------------------------------------------------------------------------
async function mpChooseFiles(files) {
  const list = [...files], yaml = list.find((f) => /\.ya?ml$/i.test(f.name)), pgm = list.find((f) => /\.pgm$/i.test(f.name)), img = list.find((f) => /^image\//.test(f.type) || /\.(png|jpe?g|bmp|gif|tiff?|webp)$/i.test(f.name));
  MP.grid = null; MP.fp.file = null; MP.fp.img = null;
  $("fp-wizard").hidden = true; $("gi-box").hidden = true;
  if (yaml || pgm) {
    if (!(yaml && pgm)) throw new Error("A grid file is two files: the .yaml and the .pgm it names. Choose both.");
    MP.grid = { yaml, pgm };
    $("mi-name").value = $("mi-name").value || yaml.name.replace(/\.ya?ml$/i, "");
    setKids($("gi-text"), `Grid file: ${yaml.name} and ${pgm.name}.`);
    $("gi-box").hidden = false;
  } else if (img) {
    MP.fp.file = img;
    $("mi-name").value = $("mi-name").value || img.name.replace(/\.[^.]+$/, "");
    await mpOpenPicture(img);
    $("fp-wizard").hidden = false;
  } else if (list.length) throw new Error("This is not a map this takes: a .yaml with its .pgm, or a picture (PNG, JPEG) of a floor plan. A PDF must be saved as a picture first.");
  setKids($("mi-file-name"), list.map((f) => f.name).join(", "));
  Maps.renderImport();
}

function mpOpenPicture(file) {
  const fp = MP.fp;
  Object.assign(fp, { scale: [], origin: null, xaxis: null, inside: null, prev: null, prevImg: null, step: "scale" });
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file), img = new Image();
    img.onload = () => { fp.img = img; fp.url = url; mpFpDraw(); mpFpSteps(); resolve(); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("The browser cannot show this picture, so its points cannot be marked on it. Save it as PNG or JPEG.")); };
    img.src = url;
  });
}

// The picture on the canvas at the width the page has; a click is a point in the picture's own pixels (what the server reads).
function mpFpScale() { const cv = $("fp-canvas"), fp = MP.fp; return fp.img ? cv.clientWidth / fp.img.naturalWidth : 1; }
function mpFpDraw() {
  const fp = MP.fp, cv = $("fp-canvas");
  if (!fp.img || !cv.clientWidth) return;
  const f = mpFpScale(), w = cv.clientWidth, hh = Math.round(fp.img.naturalHeight * f), dpr = window.devicePixelRatio || 1;
  cv.style.height = hh + "px";
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(hh * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(hh * dpr); }
  const ctx = cv.getContext("2d"), css = getComputedStyle(document.documentElement), col = (n) => css.getPropertyValue(n).trim();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = col("--surface-field"); ctx.fillRect(0, 0, w, hh);
  ctx.drawImage(fp.img, 0, 0, w, hh);
  if (fp.prevImg) {
    const p = fp.prev, c = Math.cos(p.rotation_rad), sn = Math.sin(p.rotation_rad), r = p.resolution_m, s = p.metres_per_pixel, [ox, oy] = p.origin, top = oy + p.height * r;
    const O = fp.origin, k = f / s;
    ctx.save(); ctx.globalAlpha = 0.55; ctx.imageSmoothingEnabled = false;
    ctx.transform(c * r * k, -sn * r * k, sn * r * k, c * r * k, f * O[0] + (c * ox - sn * top) * k, f * O[1] - (sn * ox + c * top) * k);
    ctx.drawImage(fp.prevImg, 0, 0);
    ctx.restore();
  }
  const mark = (pt, label, colour) => {
    if (!pt) return;
    const x = pt[0] * f, y = pt[1] * f;
    ctx.strokeStyle = colour; ctx.fillStyle = colour; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(x, y, 6, 0, 7); ctx.moveTo(x - 10, y); ctx.lineTo(x + 10, y); ctx.moveTo(x, y - 10); ctx.lineTo(x, y + 10); ctx.stroke();
    ctx.font = "12px " + col("--font-ui"); ctx.textBaseline = "bottom"; ctx.fillText(label, x + 8, y - 6);
  };
  if (fp.scale.length === 2) { ctx.strokeStyle = col("--status-warn"); ctx.lineWidth = 2; ctx.setLineDash([6, 4]); ctx.beginPath(); ctx.moveTo(fp.scale[0][0] * f, fp.scale[0][1] * f); ctx.lineTo(fp.scale[1][0] * f, fp.scale[1][1] * f); ctx.stroke(); ctx.setLineDash([]); }
  fp.scale.forEach((p, i) => mark(p, "length " + (i + 1), col("--status-warn")));
  mark(fp.origin, "origin", col("--data-plan"));
  if (fp.origin && fp.xaxis) { ctx.strokeStyle = col("--data-plan"); ctx.beginPath(); ctx.moveTo(fp.origin[0] * f, fp.origin[1] * f); ctx.lineTo(fp.xaxis[0] * f, fp.xaxis[1] * f); ctx.stroke(); }
  mark(fp.xaxis, "+x", col("--data-plan"));
  mark(fp.inside, "inside", col("--status-ok"));
}
function mpFpSteps() {
  const fp = MP.fp, box = $("fp-steps");
  const done = { scale: fp.scale.length === 2, origin: !!fp.origin, xaxis: !!fp.xaxis, inside: !!fp.inside };
  box.replaceChildren(...MP_STEPS.map(([id, label]) => h("button", { class: "btn sm", type: "button", "data-step": id, "aria-pressed": String(fp.step === id), onclick: () => { fp.step = id; if (id === "scale") fp.scale = []; mpFpSteps(); mpFpDraw(); } },
    label + (done[id] ? " (set)" : ""))));
  setKids($("fp-prompt"), (MP_STEPS.find((s) => s[0] === fp.step) || [])[2]);
  $("fp-xaxis-clear").hidden = !fp.xaxis;
  const ready = done.scale && done.origin && done.inside && parseFloat($("fp-length").value) > 0;
  $("fp-preview").disabled = !ready || fp.busy; $("fp-import").disabled = !ready || fp.busy;
}
// What the page sends for the picture: the points are the picture's pixels, the rest the operator's choices.
async function mpFpBody() {
  const fp = MP.fp, length = parseFloat($("fp-length").value);
  if (fp.scale.length !== 2 || !fp.origin || !fp.inside) throw new Error("Mark the length (two points), the origin and a point inside the flat first.");
  if (!(length > 0)) throw new Error("Say how long the marked length is, in metres.");
  const cell = parseFloat($("fp-cell").value), wall = parseInt($("fp-wall").value, 10);
  return { image: await mpBase64(fp.file), image_name: fp.file.name, scale: { from: fp.scale[0], to: fp.scale[1], length_m: length }, origin: fp.origin, ...(fp.xaxis ? { x_axis: fp.xaxis } : {}),
    inside: fp.inside, ...(cell > 0 ? { resolution_m: cell } : {}), ...(wall > 0 ? { wall_below: wall } : {}) };
}
// --- the import itself: into this site, or into a new one made with it (the ad hoc site) -------------------------------------------------------------------------
async function mpImport(body) {
  const into = $("mi-new").checked, name = $("mi-name").value.trim();
  if (!name) throw new Error("Name the map.");
  const map = { name, ...body };
  let j, siteId;
  if (into) {
    const sname = $("mi-newname-in").value.trim();
    if (!sname) throw new Error("Name the new site.");
    j = await api("POST", "/sites", { name: sname, kind: $("mi-kind").value.trim() || null, map });
    siteId = j.site.id;
  } else {
    if (!S.site) throw new Error("Pick a site for this robot, or import into a new site.");
    siteId = S.site;
    j = await api("POST", `/sites/${siteId}/maps`, map);
    if ($("mi-default").checked) await api("PUT", `/sites/${siteId}/maps/${j.map.id}`, { default: true });
  }
  if ($("mi-default").checked && into) await api("PUT", `/sites/${siteId}/maps/${j.map.id}`, { default: true });
  await loadSites();
  MP.want = j.map.id;
  if (into) {
    const r = robot();
    if (r && $("mi-robot").checked) {
      await api("PUT", `/robots/${r.id}/site`, { site: siteId });
      S.site = siteId; resetForm(); await refreshRobot(r.id); await Promise.all([loadSite(), loadMapChoices()]);
    }
    toast(`Site ${j.site.name} created with the map ${j.map.name}.` + (S.site === siteId ? "" : " Pick it above to put the robot there."));
  } else { toast(`Map ${j.map.name} imported.`); await Maps.changed(); }
  MP.fp.file = null; MP.grid = null; $("fp-wizard").hidden = true; $("gi-box").hidden = true; $("mi-file").value = ""; setKids($("mi-file-name")); $("mi-name").value = ""; $("mi-newname-in").value = "";
  return j;
}

// The page's own elements are wired once, when app.js has defined what these use (it calls Maps.init() before it starts).
function mpWire() {
  $("fp-canvas").addEventListener("click", (ev) => {
    const fp = MP.fp, cv = $("fp-canvas");
    if (!fp.img) return;
    const rect = cv.getBoundingClientRect(), f = mpFpScale(), p = [Math.round((ev.clientX - rect.left) / f * 100) / 100, Math.round((ev.clientY - rect.top) / f * 100) / 100];
    fp.prev = null; fp.prevImg = null; setKids($("fp-result")); $("fp-leak-row").hidden = true;
    if (fp.step === "scale") { fp.scale = fp.scale.length >= 2 ? [p] : [...fp.scale, p]; if (fp.scale.length === 2) fp.step = "origin"; }
    else if (fp.step === "origin") { fp.origin = p; fp.step = "xaxis"; }
    else if (fp.step === "xaxis") { fp.xaxis = p; fp.step = "inside"; }
    else fp.inside = p;
    mpFpSteps(); mpFpDraw();
  });
  $("fp-xaxis-clear").addEventListener("click", () => { MP.fp.xaxis = null; MP.fp.step = "inside"; MP.fp.prev = null; MP.fp.prevImg = null; mpFpSteps(); mpFpDraw(); });
  $("fp-length").addEventListener("input", mpFpSteps);
  new ResizeObserver(() => mpFpDraw()).observe($("fp-canvas"));

  $("fp-preview").addEventListener("click", guard(async () => {
    const fp = MP.fp;
    fp.busy = true; mpFpSteps(); setKids($("fp-result"), "Converting...");
    try {
      const p = (await api("POST", "/floor-plans/preview", await mpFpBody())).preview;
      fp.prev = p;
      fp.prevImg = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = "data:image/png;base64," + p.png; })
        .then((i) => createImageBitmap(i)).then((b) => { const css = getComputedStyle(document.documentElement); return mpTint(b, [css.getPropertyValue("--data-occupied").trim(), css.getPropertyValue("--data-free").trim()], null); });
      setKids($("fp-result"), `${p.width} x ${p.height} cells of ${p.resolution_m} m (${p.extent_m[0]} x ${p.extent_m[1]} m), ${p.free_area_m2} m2 free, ${p.occupied_cells} wall cells, ${Math.round(p.metres_per_pixel * 1000) / 10} cm to a pixel. `,
        p.leaks ? h("b", { class: "leakwarn", id: "fp-leak" }, "The free space reaches the edge of the picture: a gap in an outer wall, or the inside point is outside the building.") : h("span", { id: "fp-noleak" }, "The fill stays inside the walls."));
      $("fp-leak-row").hidden = !p.leaks; $("fp-leak-ok").checked = false;
    } finally { fp.busy = false; mpFpSteps(); mpFpDraw(); }
  }));

  $("fp-import").addEventListener("click", guard(async () => {
    const fp = MP.fp;
    const body = await mpFpBody();
    fp.busy = true; mpFpSteps();
    try {
      await mpImport({ source: "floor_plan", ...body, ...($("fp-leak-ok").checked ? { accept_leak: true } : {}) });
    } catch (e) {
      if (e.code === "floor_plan_leaks") { $("fp-leak-row").hidden = false; setKids($("fp-result"), h("b", { class: "leakwarn" }, e.message)); }
      throw e;
    } finally { fp.busy = false; mpFpSteps(); }
  }));
  $("gi-import").addEventListener("click", guard(async () => {
    const g = MP.grid;
    if (!g) throw new Error("Choose the .yaml and the .pgm first.");
    await mpImport({ source: "grid_file", yaml: await g.yaml.text(), pgm: await mpBase64(g.pgm) });
  }));

  $("mi-file").addEventListener("change", guard(async (ev) => { await mpChooseFiles(ev.target.files); }));
  for (const id of ["mi-here", "mi-new"]) $(id).addEventListener("change", () => Maps.renderImport());
  $("map-sel").addEventListener("change", (ev) => Maps.choose(ev.target.value));
  for (const id of ["mp-x", "mp-y", "mp-yaw"]) $(id).addEventListener("input", () => Maps.readPlace());
  $("mp-save").addEventListener("click", guard(async () => {
    const p = MP.place;
    if (!p) return;
    Maps.readPlace();
    await api("PUT", `/sites/${MP.site}/maps/${p.id}`, { anchor: { x: p.x, y: p.y, yaw: p.yawDeg * Math.PI / 180 } });
    MP.place = null; await Maps.load(); toast("The map is placed.");
  }));
  $("mp-cancel").addEventListener("click", () => { MP.place = null; Maps.renderPlace(); requestDraw(); });
  $("mi-default").addEventListener("change", (ev) => { ev.target.dataset.touched = "1"; });
}
Maps.init = mpWire;
