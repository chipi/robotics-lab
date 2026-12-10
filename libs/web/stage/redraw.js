// Draw on demand (docs/wip/RENDER-PERF.md): a view that owns a renderer asks to be drawn when something a pixel depends on changed, and is drawn once
// on the next animation frame however often it asked. The stage (stage.js) never draws and owns no renderer, so this is a separate, small helper; a view
// that has its own scheduling (the Observatory's shell calls its adapter) does not need it and only reads the same counter.
//
// createRedraw(flush) -> { invalidate(what = PIXELS), frames, changed(key, value), pending, dispose() }
//   invalidate(what): `what` is a set of bits; the flush gets the bits asked for since the last one. PIXELS (1) means the picture itself,
//     and only a flush that includes it counts in `frames`; a caller may use the other bits for work that is not a render (the labels' placement).
//   frames: how many flushes drew pixels. A test reads it instead of timing anything: paused, it stays flat.
//   changed(key, value): true when `value` is not what was last given under `key` (Object.is), and remembers it. For "did anything a pixel depends on change".
export const PIXELS = 1;

export function createRedraw(flush, { raf = (f) => requestAnimationFrame(f), cancel = (h) => cancelAnimationFrame(h) } = {}) {
  let need = 0, handle = null, frames = 0, dead = false;
  const seen = new Map();
  return {
    invalidate(what = PIXELS) {
      if (dead) return;
      need |= what;
      if (handle !== null) return;
      handle = raf(() => {
        handle = null;
        const n = need;
        need = 0;
        if (dead || !n) return;
        if (n & PIXELS) frames++;
        flush(n);
      });
    },
    get frames() { return frames; },
    get pending() { return handle !== null; },
    changed(key, value) {
      if (seen.has(key) && Object.is(seen.get(key), value)) return false;
      seen.set(key, value);
      return true;
    },
    dispose() { dead = true; if (handle !== null) cancel(handle); handle = null; },
  };
}
