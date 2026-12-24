"use client";
import { useEffect, useRef } from "react";
import { EASE_IN_OUT, EASE_OUT, ORB_TIMING, orbMotionNow } from "@onvizit/ui/brand";

/** The disc is drawn at this size (static gradients, painted once) and only scaled. */
const DISC = 600;

/**
 * The page transition of the booth's onboarding (owner decision 156), 420 ms: an iridescent disc grows out
 * of Viva (or the screen's centre) and fades, while the next page's content (`content`) settles in with a
 * 24 px rise. Reduced motion or a slow screen (the frame guard): a 120 ms cross-fade of the content only.
 * Plays when `step` changes, and on mount with `onMount` (a page that arrives in a new view). Never in the
 * interview and never on the RED screen. Decorative: aria-hidden, no pointer events.
 */
export function OrbWipe({ step, content, origin = ".sg-viva", onMount = false }: { step: string; content: string; origin?: string; onMount?: boolean }) {
  const disc = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  useEffect(() => {
    const skip = first.current && !onMount;
    first.current = false;
    if (skip) return;
    const el = disc.current;
    const next = document.querySelector(content);
    const anims: Animation[] = [];
    const run = (target: Element | null, kf: Keyframe[], o: KeyframeAnimationOptions) => {
      if (target && typeof target.animate === "function") anims.push(target.animate(kf, o));
    };
    // The wipe owns the new content's entrance: its own CSS entrance (sg-rise on the same transform and
    // opacity) would run at once with this one, two animations on one property (designRegression's motion
    // check). It is cancelled first; a cancelled CSS animation stays off until its name changes.
    if (next && typeof next.getAnimations === "function") {
      for (const a of next.getAnimations()) if (typeof CSSAnimation !== "undefined" && a instanceof CSSAnimation) a.cancel();
    }
    if (orbMotionNow() === "still") {
      run(next, [{ opacity: 0 }, { opacity: 1 }], { duration: ORB_TIMING.fade, easing: "linear" });
    } else {
      const o = document.querySelector(origin)?.getBoundingClientRect();
      const cx = o && o.width > 0 ? o.left + o.width / 2 : window.innerWidth / 2;
      const cy = o && o.height > 0 ? o.top + o.height / 2 : window.innerHeight / 2;
      // Big enough to cover the farthest corner at its widest.
      const far = Math.max(Math.hypot(cx, cy), Math.hypot(window.innerWidth - cx, cy), Math.hypot(cx, window.innerHeight - cy), Math.hypot(window.innerWidth - cx, window.innerHeight - cy));
      const end = Math.max(4.6, (far * 2) / DISC);
      if (el) {
        el.style.left = `${cx - DISC / 2}px`;
        el.style.top = `${cy - DISC / 2}px`;
      }
      run(el, [{ transform: "scale(.82)", opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 1, offset: 0.7 }, { transform: `scale(${end})`, opacity: 0 }], { duration: ORB_TIMING.wipe, easing: EASE_IN_OUT, fill: "both" });
      run(next, [{ opacity: 0, transform: "translateY(24px)" }, { opacity: 1, transform: "none" }], { delay: 200, duration: 220, easing: EASE_OUT, fill: "backwards" });
    }
    return () => {
      for (const a of anims) a.cancel();
    };
  }, [step, content, origin, onMount]);
  return <div className="ob-wipe" ref={disc} aria-hidden="true" data-testid="orb-wipe" />;
}
