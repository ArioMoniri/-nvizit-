"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { BrandMark, EASE_IN_OUT, EASE_OUT, onOrbStill, runFrameGuard, useOrbMotion } from "@onvizit/ui/brand";
import { ORB_FILL, OrbFillSchedule } from "./orbFillSchedule";

/**
 * The colourful Ö of the T.C. screen (owner request after decision 156, then the owner's "a shaking glass,
 * a moving fluid fill"): the Önvizit logo stands in the screen's brand spot (the top line, opposite the
 * Vivax mark), and now and then its Ö becomes a small glass with colour inside: it rocks, the liquid
 * sloshes with a wave on its surface and rises to the brim while its hues turn, the dots fill last, and it
 * settles into the still logo (2.5 s). When: orbFillSchedule.ts (on arrival, then every 25–40 s while idle).
 *
 * Only `transform` and `opacity` animate (Web Animations, on the compositor); the gradients are painted
 * once. Reduced motion or a slow screen (the page's frame guard, or this fill's own first second over
 * 20 ms p95): the still logo, no fill. Reduced transparency: no glow, no translucent sheen. Decorative and
 * wordless: aria-hidden (the Vivax mark and the page's words are unchanged).
 */
export function OrbTcFill({ keys, notice, busy }: { keys: number; notice: boolean; busy: boolean }) {
  const motion = useOrbMotion();
  const root = useRef<HTMLDivElement>(null);
  const fill = useRef<HTMLSpanElement>(null);
  const schedule = useRef<OrbFillSchedule | null>(null);
  const [geo, setGeo] = useState<CSSProperties | null>(null);
  const [state, setState] = useState<"idle" | "playing">("idle");

  // Where the logo's Ö is (measured when the logo changes size, never per frame).
  useLayoutEffect(() => {
    const host = root.current;
    const glyph = host?.querySelector(".ob-glyph");
    if (!host || !glyph) return;
    const measure = () => {
      const h = host.getBoundingClientRect();
      const g = glyph.getBoundingClientRect();
      if (g.width < 1) return;
      setGeo((old) => {
        const next = { "--fx": `${g.left - h.left}px`, "--fy": `${g.top - h.top}px`, "--fw": `${g.width}px`, "--fh": `${g.height}px` } as CSSProperties;
        return old && JSON.stringify(old) === JSON.stringify(next) ? old : next;
      });
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(host);
    return () => ro.disconnect();
  }, []);

  // The schedule lives while the screen does, and only with full motion.
  useEffect(() => {
    if (motion !== "full") return;
    const el = fill.current;
    if (!el) return;
    let anims: Animation[] = [];
    let guard: { cancel: () => void } | null = null;
    let off = false;
    const clear = () => {
      guard?.cancel();
      guard = null;
      for (const a of anims) a.cancel();
      anims = [];
      setState("idle");
    };
    const s = new OrbFillSchedule({
      play: () => {
        clear();
        anims = playFill(el, root.current?.querySelector<HTMLElement>(".ob-tcbrand__wm .ob-glyph") ?? null);
        setState("playing");
        const last = anims.reduce<Animation | null>((m, a) => (!m || end(a) > end(m) ? a : m), null);
        // No Web Animations here: nothing to play, the still logo stays.
        if (!last) {
          queueMicrotask(() => {
            clear();
            s.ended();
          });
          return;
        }
        void last.finished.then(
          () => {
            if (!anims.includes(last)) return;
            clear();
            s.ended();
          },
          () => undefined,
        );
        // This fill's own first second: a screen that cannot keep up gets the still logo from now on.
        if (window.__ONVIZIT_ORB__ !== "full" && typeof window.requestAnimationFrame === "function") {
          const g = runFrameGuard();
          guard = g;
          void g.done.then((r) => {
            if (!r.slow || off) return;
            off = true;
            s.stop();
            clear();
          });
        }
      },
      cancel: clear,
    });
    schedule.current = s;
    // The welcome orb covers the page at first: the arrival fill waits until it has gone.
    const intro = () => !!document.querySelector(".ob-intro");
    let poll: number | null = null;
    if (intro()) {
      s.hold("intro", true);
      poll = window.setInterval(() => {
        if (intro()) return;
        if (poll !== null) window.clearInterval(poll);
        poll = null;
        s.hold("intro", false);
      }, 200);
    }
    // Viva's hand-over-eyes gesture (data-eyes on her figure, while the number is typed).
    const stage = root.current?.closest(".stg") ?? document.body;
    const eyes = () => {
      const v = stage.querySelector<HTMLElement>(".sg-viva[data-eyes]");
      const e = v?.dataset.eyes;
      s.hold("eyes", !!e && e !== "open");
    };
    const mo = typeof MutationObserver === "undefined" ? null : new MutationObserver(eyes);
    mo?.observe(stage, { subtree: true, attributes: true, attributeFilter: ["data-eyes"] });
    eyes();
    const vis = () => s.hold("hidden", document.visibilityState === "hidden");
    document.addEventListener("visibilitychange", vis);
    vis();
    const still = onOrbStill(() => {
      s.stop();
      clear();
    });
    s.start();
    return () => {
      still();
      document.removeEventListener("visibilitychange", vis);
      mo?.disconnect();
      if (poll !== null) window.clearInterval(poll);
      s.stop();
      clear();
      schedule.current = null;
    };
  }, [motion]);

  // Typing, the error notice and the lookup hold it back (the view says when).
  const firstKeys = useRef(keys);
  useEffect(() => {
    if (keys !== firstKeys.current) schedule.current?.key();
  }, [keys]);
  useEffect(() => schedule.current?.hold("notice", notice), [notice, motion]);
  useEffect(() => schedule.current?.hold("busy", busy), [busy, motion]);

  return (
    <div className="ob-tcbrand" ref={root} aria-hidden="true" data-testid="orb-tc-fill" data-fill={state} data-motion={motion}>
      <BrandMark variant="wordmark" size={28} className="ob-tcbrand__wm" />
      <span className="ob-fill" ref={fill} style={geo ?? undefined} data-on={state === "playing" ? "" : undefined}>
        <span className="ob-fill__glow" />
        <span className="ob-fill__glass">
          <span className="ob-fill__clip">
            <span className="ob-fill__level">
              <span className="ob-fill__tilt">
                <span className="ob-fill__wave ob-fill__wave--back" />
                <span className="ob-fill__liquid">
                  <span className="ob-fill__swirl" />
                </span>
                <span className="ob-fill__wave ob-fill__wave--rough" />
                <span className="ob-fill__wave ob-fill__wave--calm" />
              </span>
            </span>
            <span className="ob-fill__gloss" />
          </span>
          <span className="ob-fill__ring" />
          <span className="ob-fill__dot ob-fill__dot--l">
            <span className="ob-fill__drop" />
          </span>
          <span className="ob-fill__dot ob-fill__dot--r">
            <span className="ob-fill__drop" />
          </span>
        </span>
      </span>
    </div>
  );
}

const end = (a: Animation) => Number(a.effect?.getComputedTiming().endTime ?? 0);

/** Damped oscillation keyframes: `amp` degrees, `n` half-swings, each smaller by `decay` (a spring settling). */
function swings(amp: number, n: number, decay: number, from = 0, to = 1): Keyframe[] {
  const out: Keyframe[] = [{ transform: "rotate(0deg)", offset: 0 }];
  for (let k = 0; k < n; k += 1) out.push({ transform: `rotate(${(k % 2 ? -1 : 1) * amp * decay ** k}deg)`, offset: from + ((to - from) * (k + 1)) / (n + 1) });
  out.push({ transform: "rotate(0deg)", offset: 1 });
  return out;
}

/**
 * One fill, 2.5 s: the Ö is a small glass with colour inside. It rocks on its base (a few degrees, a damped
 * spring) and the liquid sloshes the other way, a beat later, with waves running on its surface that calm
 * as it rises to the brim; the dots fill last; it settles into the still logo. Every keyframe is `transform`
 * or `opacity`.
 */
function playFill(el: HTMLElement, glyph: HTMLElement | null): Animation[] {
  const D = ORB_FILL.durationMs;
  const out: Animation[] = [];
  const q = (s: string) => [...el.querySelectorAll<HTMLElement>(s)];
  const run = (targets: HTMLElement[], kf: Keyframe[], delay: number, duration: number, easing = EASE_IN_OUT) => {
    for (const t of targets) if (typeof t.animate === "function") out.push(t.animate(kf, { delay, duration, easing, fill: "both" }));
  };
  // The overlay: in over the still Ö, out onto it at the end (the brim-full colours are the logo's).
  run([el], [{ opacity: 0 }, { opacity: 1, offset: 0.08 }, { opacity: 1, offset: 0.8 }, { opacity: 0 }], 0, D, "linear");
  // The still Ö steps back while the glass rocks (so it never shows round its edge), and comes back under it.
  if (glyph) run([glyph], [{ opacity: 1 }, { opacity: 0, offset: 0.08 }, { opacity: 0, offset: 0.8 }, { opacity: 1 }], 0, D, "linear");
  // The glass rocks: -6° to +6°, settling in about 1.4 s.
  run(q(".ob-fill__glass"), swings(-6, 6, 0.62), 120, 1400, "linear");
  // The liquid lags it and swings the other way, a little wider, settling a little later.
  run(q(".ob-fill__tilt"), swings(9, 7, 0.64), 220, 1650, "linear");
  // It rises from a third full to over the brim.
  run(q(".ob-fill__level"), [
    { transform: "translateY(64%)" },
    { transform: "translateY(58%)", offset: 0.15 },
    { transform: "translateY(22%)", offset: 0.62 },
    { transform: "translateY(-16%)", offset: 0.88 },
    { transform: "translateY(-34%)" },
  ], 0, D);
  // Waves run on the surface (two tiles, seamless); rough at first, calm as it fills; the far wave the other way.
  run(q(".ob-fill__wave--rough, .ob-fill__wave--calm"), [{ transform: "translateX(0)" }, { transform: "translateX(-50%)" }], 0, D, "cubic-bezier(.25,.6,.45,1)");
  run(q(".ob-fill__wave--back"), [{ transform: "translateX(-50%)" }, { transform: "translateX(0)" }], 0, D, "cubic-bezier(.25,.6,.45,1)");
  run(q(".ob-fill__wave--rough"), [{ opacity: 1 }, { opacity: 1, offset: 0.35 }, { opacity: 0 }], 0, 1900, "linear");
  run(q(".ob-fill__wave--calm"), [{ opacity: 0 }, { opacity: 0, offset: 0.35 }, { opacity: 1 }], 0, 1900, "linear");
  // Its hues turn inside.
  run(q(".ob-fill__swirl"), [{ transform: "rotate(0turn)" }, { transform: "rotate(-1.1turn)" }], 0, D, "linear");
  // A sheen round the rim and a soft glow while it moves.
  run(q(".ob-fill__ring"), [{ opacity: 0, transform: "rotate(-90deg)" }, { opacity: 0.9, offset: 0.45 }, { opacity: 0.9, offset: 0.7 }, { opacity: 0, transform: "rotate(270deg)" }], 500, 1500);
  run(q(".ob-fill__glow"), [{ opacity: 0, transform: "rotate(0deg) scale(.7)" }, { opacity: 0.8, offset: 0.5 }, { opacity: 0, transform: "rotate(160deg) scale(1)" }], 200, 1900);
  // The dots fill last, one after the other.
  q(".ob-fill__drop").forEach((d, i) => run([d], [{ opacity: 0, transform: "scale(.2)" }, { opacity: 1, transform: "scale(1.18)", offset: 0.65 }, { opacity: 1, transform: "scale(1)" }], 1500 + i * 140, 360, EASE_OUT));
  return out;
}
