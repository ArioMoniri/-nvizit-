"use client";
import { useEffect, useRef, useState } from "react";
import { BrandMark, BrandOrb, EASE_IN_OUT, EASE_OUT, ORB_TIMING, onOrbStill, orbMotionNow } from "@onvizit/ui/brand";

/** The big orb is rendered at this size and scaled down at the start, so it is never upscaled. */
const FLY = 480;
/** The pre-rendered loop (06-orb-loop-400-alpha.webm): a 400 px orb in a 660 px frame with its glow. */
const VIDEO = { src: "/brand/orb-loop.webm", frame: 660, orb: 400 } as const;

/** Played once per page (the booth reloads `/` for every patient). */
let played = false;
/** For unit tests. */
export function resetIntro(): void {
  played = false;
}

type Fx = (el: Element | null, kf: Keyframe[], delay: number, duration: number, easing?: string, fill?: FillMode) => Animation | null;
const fx: Fx = (el, kf, delay, duration, easing = EASE_OUT, fill = "both") => (el && typeof el.animate === "function" ? el.animate(kf, { delay, duration, easing, fill }) : null);

/**
 * The welcome (owner decision 156): the Ö-orb lockup arrives with her greeting, the orb leaves the word,
 * travels to Viva's place, and she resolves out of it, 2.5 s in all. Once per page; a tap skips it.
 * Reduced motion (or a slow screen, the frame guard): the lockup holds with a still orb, then one 120 ms
 * cross-fade. Transform and opacity only. `target` is where Viva stands (nothing found: the orb fades
 * where it is). Decorative (aria-hidden): the page beneath says the same in words.
 */
export function OrbIntro({ greeting, target = ".sg-viva" }: { greeting: string; target?: string }) {
  const [gone, setGone] = useState(played);
  const root = useRef<HTMLDivElement>(null);
  const skip = useRef<() => void>(() => undefined);

  useEffect(() => {
    if (played) return;
    const el = root.current;
    if (!el) return;
    const q = (s: string) => el.querySelector(s);
    const viva = document.querySelector(target);
    const anims: Animation[] = [];
    /** Parts held where a skip found them; let go (back to the page's own styles) once it has faded. */
    const held: Animation[] = [];
    let ended = false;
    let round = 0;
    const keep = (a: Animation | null) => {
      if (a) anims.push(a);
      return a;
    };
    const finish = () => {
      if (ended) return;
      ended = true;
      played = true;
      for (const a of held) a.cancel();
      setGone(true);
    };
    // It ends when its longest animation has played out (so it follows their clock, paused or not).
    const settle = () => {
      const mine = ++round;
      const end = (a: Animation) => Number(a.effect?.getComputedTiming().endTime ?? 0);
      const last = anims.reduce<Animation | null>((m, a) => (!m || end(a) > end(m) ? a : m), null);
      if (!last) return finish();
      void last.finished.then(
        () => mine === round && finish(),
        () => undefined,
      );
    };
    // The quiet way out: one 120 ms cross-fade from wherever it is (reduced motion, a slow screen, a tap).
    const fadeOut = (delay: number) => {
      // Owner bug (24 Dec, Mac Safari: "the keypad vanishes and the digit is not entered"): a cancel put every
      // part back where it starts, the full-screen wash opaque again over the page for the fade. Each part is
      // held where it is instead, and the layer takes no further tap while it fades.
      el.style.pointerEvents = "none";
      for (const a of anims) a.pause();
      held.push(...anims);
      anims.length = 0;
      keep(fx(el, [{ opacity: 1 }, { opacity: 0 }], delay, ORB_TIMING.fade, "linear"));
      settle();
    };
    skip.current = () => fadeOut(0);

    if (orbMotionNow() === "still") {
      el.dataset.mode = "still";
      fadeOut(ORB_TIMING.hold);
      return () => {
        round += 1;
        for (const a of [...anims, ...held]) a.cancel();
      };
    }
    el.dataset.mode = "full";

    // Where the lockup's orb is, so the big one starts exactly on it; where Viva stands, so it ends on her.
    const body = q(".ob-intro__lockup .ob-o__body")?.getBoundingClientRect();
    const vr = viva?.getBoundingClientRect();
    const from = body ? { s: body.width / FLY, x: body.left + body.width / 2 - FLY / 2, y: body.top + body.height / 2 - FLY / 2 } : { s: 0.2, x: window.innerWidth / 2 - FLY / 2, y: window.innerHeight / 2 - FLY / 2 };
    const to = vr && vr.width > 0 ? { s: vr.width / FLY, x: vr.left + vr.width / 2 - FLY / 2, y: vr.top + vr.height / 2 - FLY / 2 } : { s: from.s, x: from.x, y: from.y };
    const at = (p: { s: number; x: number; y: number }, k = 1) => `translate(${p.x}px, ${p.y}px) scale(${p.s * k})`;

    const flyer = q(".ob-intro__flyer");
    const video = q("video") as HTMLVideoElement | null;
    // The pre-rendered loop is lighter than the CSS orb at this size; the CSS orb stands in until it can play.
    if (video && video.readyState >= 2) el.dataset.video = "";
    else video?.addEventListener("canplay", () => (el.dataset.video = ""), { once: true });

    // 0–500 ms: the lockup arrives; 350–770 ms: the greeting.
    keep(fx(q(".ob-intro__wm"), [{ opacity: 0, transform: "translateY(12px) scale(.98)" }, { opacity: 1, transform: "none" }], 0, 500));
    keep(fx(q(".ob-intro__hello"), [{ opacity: 0, transform: "translateY(10px)" }, { opacity: 1, transform: "none" }], 350, 420));
    // 1100–1300 ms: the letters, dots and greeting leave; the big orb takes the small one's place.
    keep(fx(q(".ob-intro__lockup"), [{ opacity: 1 }, { opacity: 0 }], 1100, 200, "linear"));
    // 1100–2200 ms: the orb travels to Viva and grows to her size, then opens and fades.
    keep(
      fx(
        flyer,
        [
          { transform: at(from), opacity: 0 },
          { transform: at(from), opacity: 1, offset: 0.02 },
          { transform: at(to, 1.06), opacity: 1, offset: 0.7 },
          { transform: at(to), opacity: 0.9, offset: 0.85 },
          { transform: at(to, 1.14), opacity: 0 },
        ],
        1100,
        1100,
        EASE_IN_OUT,
      ),
    );
    // 1500–1900 ms: the wash gives way to the page. Once it has, the page's own keys take a tap again (the
    // owner's Mac Safari bug: the keypad stood in view and a tap on it only skipped what was left of this).
    const wash = keep(fx(q(".ob-intro__wash"), [{ opacity: 1 }, { opacity: 0 }], 1500, 400, "linear"));
    void wash?.finished.then(
      () => (el.style.pointerEvents = "none"),
      () => undefined,
    );
    // 1650–2050 ms: Viva resolves inside the orb.
    // Held hidden until then, and handed back to the stage's own styles once done (fill: backwards).
    keep(fx(viva, [{ opacity: 0, transform: "scale(.94)" }, { opacity: 1, transform: "none" }], 1650, 400, EASE_OUT, "backwards"));
    settle();
    // The frame guard can turn the page still while this runs: then the quiet way out.
    const off = onOrbStill(() => {
      if (!ended) fadeOut(0);
    });
    return () => {
      off();
      round += 1;
      for (const a of [...anims, ...held]) a.cancel();
    };
  }, [target]);

  if (gone) return null;
  return (
    <div className="ob-intro" ref={root} aria-hidden="true" data-testid="orb-intro" onPointerDown={() => skip.current()}>
      <div className="ob-intro__wash" />
      <div className="ob-intro__lockup">
        <BrandMark variant="wordmark" live size={112} className="ob-intro__wm" />
        <p className="ob-intro__hello">{greeting}</p>
      </div>
      <div className="ob-intro__flyer">
        <BrandOrb size={FLY} phase={2000} className="ob-intro__css" />
        <video className="ob-intro__video" src={VIDEO.src} muted autoPlay loop playsInline preload="auto" width={(FLY * VIDEO.frame) / VIDEO.orb} height={(FLY * VIDEO.frame) / VIDEO.orb} />
      </div>
    </div>
  );
}
