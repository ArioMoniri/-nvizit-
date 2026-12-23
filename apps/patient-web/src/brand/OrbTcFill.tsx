"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { BrandMark, EASE_IN_OUT, EASE_OUT, onOrbStill, runFrameGuard, useOrbMotion } from "@onvizit/ui/brand";
import { ORB_FILL, OrbFillSchedule } from "./orbFillSchedule";

/**
 * The colourful Ö of the T.C. screen (owner request after decision 156): the Önvizit logo stands in the
 * screen's brand spot (the header corner opposite the Vivax mark), and now and then its Ö fills with a
 * flowing iridescent colour: the Ö drains to pearl, the colour rises in it with a living, irregular edge
 * while its hues turn, a sheen runs round the ring, the dots fill last, and it settles back into the still
 * logo (2 s, ease-in-out). When: orbFillSchedule.ts (on arrival, then every 25–40 s while idle).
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
        anims = playFill(el);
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
        <span className="ob-fill__body">
          <span className="ob-fill__pearl" />
          <span className="ob-fill__liquid">
            <span className="ob-fill__swirl" />
          </span>
          <span className="ob-fill__gloss" />
        </span>
        <span className="ob-fill__ring" />
        <span className="ob-fill__dot ob-fill__dot--l">
          <span className="ob-fill__pearl" />
          <span className="ob-fill__drop" />
        </span>
        <span className="ob-fill__dot ob-fill__dot--r">
          <span className="ob-fill__pearl" />
          <span className="ob-fill__drop" />
        </span>
      </span>
    </div>
  );
}

const end = (a: Animation) => Number(a.effect?.getComputedTiming().endTime ?? 0);

/** One fill, 2 s: every keyframe is `transform` or `opacity`. */
function playFill(el: HTMLElement): Animation[] {
  const D = ORB_FILL.durationMs;
  const out: Animation[] = [];
  const q = (s: string) => [...el.querySelectorAll<HTMLElement>(s)];
  const run = (targets: HTMLElement[], kf: Keyframe[], delay: number, duration: number, easing = EASE_IN_OUT) => {
    for (const t of targets) if (typeof t.animate === "function") out.push(t.animate(kf, { delay, duration, easing, fill: "both" }));
  };
  // The whole overlay: in at once over the still Ö, out at the end onto it (the last colours are the logo's).
  run([el], [{ opacity: 0 }, { opacity: 1, offset: 0.06 }, { opacity: 1, offset: 0.8 }, { opacity: 0 }], 0, D, "linear");
  // The Ö drains to pearl (the colour leaves), then the colour rises from below with a living edge.
  run(q(".ob-fill__body > .ob-fill__pearl"), [{ opacity: 0 }, { opacity: 1 }], 0, 240, EASE_OUT);
  run(q(".ob-fill__liquid"), [
    { transform: "translateY(68%) rotate(-40deg) scale(.82)" },
    { transform: "translateY(30%) rotate(70deg) scale(.92)", offset: 0.45 },
    { transform: "translateY(0%) rotate(200deg) scale(1)" },
  ], 160, 1360);
  // Its hues flow round while it rises (the conic gradient turns inside the blob).
  run(q(".ob-fill__swirl"), [{ transform: "rotate(0turn)" }, { transform: "rotate(-1.2turn)" }], 0, D, "linear");
  // A sheen runs round the ring as the Ö fills.
  run(q(".ob-fill__ring"), [{ opacity: 0, transform: "rotate(-90deg) scale(.96)" }, { opacity: 0.95, offset: 0.4 }, { opacity: 0.95, offset: 0.7 }, { opacity: 0, transform: "rotate(270deg) scale(1.02)" }], 360, 1300);
  run(q(".ob-fill__glow"), [{ opacity: 0, transform: "rotate(0deg) scale(.7)" }, { opacity: 0.85, offset: 0.5 }, { opacity: 0, transform: "rotate(160deg) scale(1)" }], 200, 1600);
  run(q(".ob-fill__gloss"), [{ opacity: 0 }, { opacity: 1 }], 1150, 400, EASE_OUT);
  // The dots drain with the body, then fill last, one after the other.
  run(q(".ob-fill__dot > .ob-fill__pearl"), [{ opacity: 0 }, { opacity: 1 }], 0, 240, EASE_OUT);
  const drops = q(".ob-fill__drop");
  drops.forEach((d, i) => run([d], [{ opacity: 0, transform: "scale(.2)" }, { opacity: 1, transform: "scale(1.18)", offset: 0.65 }, { opacity: 1, transform: "scale(1)" }], 1180 + i * 140, 360, EASE_OUT));
  return out;
}
