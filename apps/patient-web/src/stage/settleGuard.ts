import { useEffect, type MutableRefObject, type RefObject } from "react";

/**
 * Patient safety (C-MED, owner decision 2026-12-26, v1.0.0): a tap on an answer tile while the tiles are still
 * moving into place (the tray sliding from the colleague's hand-over layout into the question's grid, a tray
 * morphing to a new width, a tile's entrance) is ignored, so a finger aimed at «Baskı» can never post «Yanma»
 * because «Yanma» slid under it. The tap is not kept for later: the patient taps again once the tiles stand
 * still. Nothing looks disabled: the tiles keep their look the whole time, and the guard ends when the motion
 * ends (the longest designed move is 760 ms; reduced motion makes it 160 ms), at the latest SETTLE_CAP_MS
 * after the motion began.
 *
 * The browser already hits the tile where it is drawn (transforms included), and a press that starts on one
 * tile and ends on another clicks neither; this adds the "not while moving" rule, for animated moves
 * (tileMoving) and for instant reflows (createShiftTracker).
 *
 * Only pointer taps on answer tiles are guarded. The keyboard (a click with detail 0), voice answers and the
 * controls outside the tray («Bilmiyorum», «Yazarak cevap ver», the round controls) are never blocked, except
 * the onset strip's own «Bilmiyorum» key, which answers the strip's question (ANSWER_TILES below).
 */
// The onset strip's cells and its «Bilmiyorum» key are answer tiles too (C-MED 2026-12-26, with 218 reading A): a
// slip between «Birkaç hafta önce» and «Birkaç ay önce» decides a chest-pain RED. The quiet «Bilmiyorum» keys of
// the other docks stay outside the guard.
export const ANSWER_TILES = ".sg-opt, .sg-yes, .sg-no, .chatx-onset__cell, .sg-onset-unknown button";

/** Properties whose change moves a tile on screen (its own or an ancestor's box, offset or transform). */
const MOVES = /^(transform|translate|scale|rotate|left|right|top|bottom|inset|margin|padding|width|height|inline-size|block-size|min-|max-|grid|flex|gap|offset)/;

/** Hard upper bound: a motion older than this never blocks a tap, whatever its stated length. */
export const SETTLE_CAP_MS = 2000;

function animatedProps(a: Animation): string[] {
  const t = a as Animation & { transitionProperty?: string };
  if (typeof t.transitionProperty === "string") return [t.transitionProperty];
  const effect = a.effect as KeyframeEffect | null;
  if (!effect || typeof effect.getKeyframes !== "function") return [];
  const props = new Set<string>();
  for (const k of effect.getKeyframes()) {
    for (const p of Object.keys(k)) {
      if (p !== "offset" && p !== "computedOffset" && p !== "easing" && p !== "composite") props.add(p.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`));
    }
  }
  return [...props];
}

/**
 * Whether `tile` is moving now: a running, finite animation or transition of a moving property on the tile
 * (its entrance; not its own press transition) or any ancestor, begun less than SETTLE_CAP_MS ago.
 */
export function tileMoving(tile: Element): boolean {
  for (let n: Element | null = tile; n; n = n.parentElement) {
    const list = typeof n.getAnimations === "function" ? n.getAnimations() : [];
    for (const a of list) {
      if (a.playState !== "running" || a.pending) continue;
      // The tile's own transitions are its press and hover feedback; its entrance is an animation.
      if (n === tile && "transitionProperty" in a) continue;
      const timing = a.effect?.getComputedTiming();
      if (!timing || !Number.isFinite(Number(timing.endTime))) continue; // ambient, endless: not a move
      const local = Number(timing.localTime ?? 0);
      if (!(local >= 0 && local < SETTLE_CAP_MS)) continue;
      if (Number(timing.progress ?? 1) >= 1) continue;
      if (animatedProps(a).some((p) => MOVES.test(p))) return true;
    }
  }
  return false;
}

/** A tile whose box changed less than this long before the finger came down is still moving (an instant reflow). */
export const SHIFT_WINDOW_MS = 500;

/**
 * The tile's box without its own transform: its press feedback (`:active` scale) and its entrance are not a
 * move (the entrance is tileMoving's). The offset parent's box carries every ancestor's move and transform.
 */
function layoutBox(el: Element): { left: number; top: number; width: number; height: number } {
  const h = el as HTMLElement;
  const op = h.offsetParent;
  if (!op) return el.getBoundingClientRect();
  const r = op.getBoundingClientRect();
  return { left: r.left + h.offsetLeft, top: r.top + h.offsetTop, width: h.offsetWidth, height: h.offsetHeight };
}

type Track = { x: number; y: number; w: number; h: number; last: number; since: number };

/**
 * Instant shifts (C-MED gate, second source): a card that appears above the tiles after they settled (the
 * microphone's «Sesinizi duyamıyorum», a failed request's notice, any other) reflows them with no animation.
 * Every frame the tray's tiles are measured; a tile whose box moved or resized in the last SHIFT_WINDOW_MS
 * counts as moving, under the same SETTLE_CAP_MS cap (a tile that keeps shifting for longer is tappable). A
 * move the patient made by scrolling the tray is not a shift. A tile that has just appeared counts as just moved.
 */
export function createShiftTracker(root: () => Element | null, now: () => number = () => performance.now()) {
  const seen = new WeakMap<Element, Track>();
  let scrolledAt = -Infinity;
  const appeared = { last: -Infinity, since: -Infinity };
  const measure = (el: Element, t: number) => {
    const r = layoutBox(el);
    const k = seen.get(el);
    if (!k) {
      // A tile that has just appeared (the grid replacing the hand-over layout's tiles, C-VIVA run 51950589746)
      // may sit where another tile was a moment ago: it counts as just moved. Appearances share one run, so tiles
      // that keep being replaced are still tappable after the same cap.
      if (t - appeared.last > SHIFT_WINDOW_MS) appeared.since = t;
      appeared.last = t;
      seen.set(el, { x: r.left, y: r.top, w: r.width, h: r.height, last: t, since: appeared.since });
      return;
    }
    if (Math.abs(r.left - k.x) > 1 || Math.abs(r.top - k.y) > 1 || Math.abs(r.width - k.w) > 1 || Math.abs(r.height - k.h) > 1) {
      if (t - scrolledAt > 150) {
        if (t - k.last > SHIFT_WINDOW_MS) k.since = t;
        k.last = t;
      }
      k.x = r.left;
      k.y = r.top;
      k.w = r.width;
      k.h = r.height;
    }
  };
  return {
    sample() {
      const host = root();
      if (!host) return;
      const t = now();
      for (const el of Array.from(host.querySelectorAll(ANSWER_TILES))) measure(el, t);
    },
    scrolled() {
      scrolledAt = now();
    },
    shifted(el: Element): boolean {
      const t = now();
      measure(el, t);
      const k = seen.get(el);
      return !!k && t - k.last < SHIFT_WINDOW_MS && t - k.since < SETTLE_CAP_MS;
    },
  };
}

/**
 * Installs the guard for the answer tray held by `host`. The listeners sit on the document (capture), ahead of
 * React's own, so they hold whether or not the tray is mounted yet; a swallowed click never reaches React.
 */
export function useSettledTaps(host: RefObject<HTMLElement | null>, voidedTap?: MutableRefObject<boolean>): void {
  useEffect(() => {
    let voided = false;
    // `voidedTap` (barge-in): whether the pointer press now going down is one this guard will void.
    const mark = (v: boolean) => {
      voided = v;
      if (voidedTap) voidedTap.current = v;
    };
    const shifts = createShiftTracker(() => host.current);
    const rafOk = typeof requestAnimationFrame === "function";
    let raf = 0;
    const frame = () => {
      if (!document.hidden) shifts.sample();
      raf = requestAnimationFrame(frame);
    };
    if (rafOk) raf = requestAnimationFrame(frame);
    const tileIn = (e: Event) => {
      const tile = (e.target as Element | null)?.closest?.(ANSWER_TILES) ?? null;
      return tile && host.current?.contains(tile) ? tile : null;
    };
    const down = (e: PointerEvent) => {
      const tile = tileIn(e);
      mark(!!tile && (tileMoving(tile) || shifts.shifted(tile)));
    };
    const click = (e: MouseEvent) => {
      if (!voided) return;
      mark(false);
      if (e.detail === 0 || !tileIn(e)) return; // the keyboard, or not a tile
      e.stopPropagation();
      e.preventDefault();
    };
    const scroll = (e: Event) => {
      if (e.target instanceof Node && host.current?.contains(e.target)) shifts.scrolled();
    };
    // On the window: its capture phase runs before React's own listeners on the document, so `voidedTap` is set
    // before the dock's onPointerDownCapture reads it (barge-in).
    window.addEventListener("pointerdown", down, true);
    document.addEventListener("click", click, true);
    document.addEventListener("scroll", scroll, true);
    return () => {
      if (rafOk) cancelAnimationFrame(raf);
      window.removeEventListener("pointerdown", down, true);
      document.removeEventListener("click", click, true);
      document.removeEventListener("scroll", scroll, true);
    };
  }, [host, voidedTap]);
}
