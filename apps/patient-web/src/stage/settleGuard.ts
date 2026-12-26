import { useEffect, type RefObject } from "react";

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
 * tile and ends on another clicks neither; this adds the "not while moving" rule.
 *
 * Only pointer taps on answer tiles are guarded. The keyboard (a click with detail 0), voice answers and the
 * controls outside the tray («Bilmiyorum», «Yazarak cevap ver», the round controls) are never blocked.
 */
export const ANSWER_TILES = ".sg-opt, .sg-yes, .sg-no";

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

/**
 * Installs the guard for the answer tray held by `host`. The listeners sit on the document (capture), ahead of
 * React's own, so they hold whether or not the tray is mounted yet; a swallowed click never reaches React.
 */
export function useSettledTaps(host: RefObject<HTMLElement | null>): void {
  useEffect(() => {
    let voided = false;
    const tileIn = (e: Event) => {
      const tile = (e.target as Element | null)?.closest?.(ANSWER_TILES) ?? null;
      return tile && host.current?.contains(tile) ? tile : null;
    };
    const down = (e: PointerEvent) => {
      const tile = tileIn(e);
      voided = !!tile && tileMoving(tile);
    };
    const click = (e: MouseEvent) => {
      if (!voided) return;
      voided = false;
      if (e.detail === 0 || !tileIn(e)) return; // the keyboard, or not a tile
      e.stopPropagation();
      e.preventDefault();
    };
    document.addEventListener("pointerdown", down, true);
    document.addEventListener("click", click, true);
    return () => {
      document.removeEventListener("pointerdown", down, true);
      document.removeEventListener("click", click, true);
    };
  }, [host]);
}
