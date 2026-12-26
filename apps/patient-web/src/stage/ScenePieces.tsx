"use client";
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { PLANE_FLAPS, PLANE_PATHS, PLANE_WING, SIGNATURE_PATH, TIMELINES, sceneClip } from "./scene";

/**
 * The drawn props of the last scenes (RB-61), in the booth's clay look: soft, rounded, lit from the top
 * left, one warm neutral and the jacket's navy, no outline. Decorative (hidden from assistive technology).
 * A bundled printer clip (stage/scene.ts `printer`) replaces the drawing when it exists.
 */
export function Printer({ wait, done }: { wait?: string; done?: string } = {}) {
  const clip = sceneClip("printer");
  if (clip) {
    return (
      <div className="sg-printer is-clip" aria-hidden="true">
        <video src={clip.file} muted playsInline autoPlay loop preload="auto" disablePictureInPicture />
      </div>
    );
  }
  // v1.0.1 (the owner's reference): no drawn printer. A dark glass pill where the keys will be is the slot: it
  // says it is preparing while it waits for the story, a fill sweeps across it to its done colour with a check,
  // a perforated tear line shows on its top edge, the receipt feeds up out of that edge and the blade cuts it free
  // (scene.css). The pill wears the shared Glisse control material (`gm`, C-UI). Decorative:
  // her words above say the same (aria-hidden), so nothing is read twice.
  return (
    <div className="sg-printer sg-slot" aria-hidden="true" data-testid="printer">
      <div className="sg-printer__body sg-slot__pill gm">
        <span className="sg-slot__fill" />
        <span className="sg-slot__label sg-slot__label--wait">{wait}</span>
        <span className="sg-slot__label sg-slot__label--done">
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">
            <path d="M3.2 8.4 6.5 11.6 12.8 4.8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          {done}
        </span>
        <span className="sg-slot__tear" />
        <span className="sg-slot__blade" />
      </div>
    </div>
  );
}

/** Points along an SVG path (its own units), evenly by length; empty where the browser cannot measure it. */
function samplePath(path: SVGPathElement | null, n: number): { x: number; y: number }[] {
  if (!path || typeof path.getTotalLength !== "function" || typeof path.getPointAtLength !== "function") return [];
  try {
    const len = path.getTotalLength();
    if (!(len > 0)) return [];
    return Array.from({ length: n + 1 }, (_, i) => {
      const p = path.getPointAtLength((len * i) / n);
      return { x: p.x, y: p.y };
    });
  } catch {
    return [];
  }
}

/** A point on the quadratic curve p0, p1, p2 at t, and the curve's heading there (radians). */
function quad(p0: [number, number], p1: [number, number], p2: [number, number], t: number) {
  const u = 1 - t;
  const x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0];
  const y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1];
  const dx = 2 * u * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0]);
  const dy = 2 * u * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1]);
  return { x, y, a: Math.atan2(dy, dx) };
}

/**
 * The paper plane (v1.0.0 redo: the owner found the old one rushed). The printed sheet, drawn over the
 * paper at its place, lifts a little, folds its two top corners to the centre line (first fold, tipped
 * back in perspective, the flaps' backs shaded), then closes its halves along the centre (second fold,
 * turned on its long axis, the wing shaded) into a plane; it rests a beat, then glides away on one smooth
 * ease-in-out arc toward the top corner on the inline end, nose along its path, banking gently (no trail:
 * the owner, v1.0.1). Transforms and opacity only (plus the outline morph); `skip` (a new number) ends
 * it at once. Calls `onDone` once.
 */
export function PaperPlane({ from, ceiling = 0, rtl, skip, onDone, foldMs, holdMs = 0, flyMs }: { from: DOMRect; ceiling?: number; rtl: boolean; skip: number; onDone: () => void; foldMs: number; holdMs?: number; flyMs: number }) {
  const wrap = useRef<HTMLDivElement>(null);
  const anims = useRef<Animation[]>([]);
  const steps = useRef<number[]>([]);
  const stepTo = useRef<((d: string) => void) | null>(null);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  const W = typeof window === "undefined" ? 1280 : window.innerWidth;
  const cx = from.left + from.width / 2;
  const cy = from.top + from.height / 2;
  const side = rtl ? -1 : 1;
  const plane = Math.min(132, Math.max(80, from.width * 0.24));
  // Where it leaves the screen: past the inline end. With no heading above it, past the top corner; else
  // out the side, its whole arc below `ceiling` (the heading's bottom, viewport px; owner v1.0.1): the arc
  // never rises above its end, so the plane (about its own size tall at most) stays clear of the text.
  const tx = (rtl ? -cx - 160 : W - cx + 160) as number;
  const ty = ceiling > 0 ? ceiling + plane * 0.9 + 16 - cy : -cy - 180;
  const kx = plane / from.width;
  const ky = (plane * 4) / 3 / from.height;
  /** The sheet in the hand while it folds: about half the printed one, its own proportions. */
  const hand = Math.min(1, Math.max(200, from.width * 0.5) / from.width, Math.max(240, from.height * 0.5) / from.height);
  // The arc: out and up, bowed below the straight line (a glide, not a throw).
  const p1: [number, number] = [tx * 0.5, ty * 0.3];

  useLayoutEffect(() => {
    const el = wrap.current;
    const path = el?.querySelector<SVGPathElement>(".sg-plane__shape");
    const wing = el?.querySelector<SVGPathElement>(".sg-plane__wing");
    const lines = el?.querySelector<SVGGElement>(".sg-plane__lines");
    const flaps = Array.from(el?.querySelectorAll<SVGPathElement>(".sg-plane__flap") ?? []);
    const crease = el?.querySelector<SVGPathElement>(".sg-plane__crease");
    if (!el || !path || typeof el.animate !== "function") {
      done.current();
      return;
    }
    const io = "cubic-bezier(0.65, 0, 0.35, 1)";
    const P = "perspective(900px)";
    // WebKit cannot animate an SVG path's `d` (v1.0.1 finding: the sheet flew as a card): there the outline
    // steps to each fold's shape at the middle of that fold, under the flaps and the turn that hide it.
    const morphs = typeof CSS !== "undefined" && typeof CSS.supports === "function" && CSS.supports("d", 'path("M0 0")');
    if (!morphs) {
      stepTo.current = (d) => path.setAttribute("d", d);
      steps.current = [
        window.setTimeout(() => path.setAttribute("d", PLANE_PATHS.folded), foldMs * 0.3),
        window.setTimeout(() => path.setAttribute("d", PLANE_PATHS.plane), foldMs * 0.72),
      ];
    }
    const timing = { duration: foldMs, fill: "forwards" as const };
    const fold: Animation[] = [
      el.animate(
        [
          { transform: `${P} rotateX(0deg) rotateY(0deg) scale(1, 1)`, offset: 0, easing: io },
          // lifted off the page
          { transform: `${P} rotateX(0deg) rotateY(0deg) scale(${0.97}, ${0.97})`, offset: 0.12, easing: io },
          // first fold: taken to the hand, tipped back as the corners come in
          { transform: `${P} rotateX(12deg) rotateY(0deg) scale(${hand}, ${hand})`, offset: 0.45, easing: io },
          // the crease is pressed
          { transform: `${P} rotateX(5deg) rotateY(0deg) scale(${hand}, ${hand})`, offset: 0.55, easing: io },
          // second fold: the halves close, turned on the long axis
          { transform: `${P} rotateX(4deg) rotateY(${-side * 34}deg) scale(${kx * 1.15}, ${ky * 1.15})`, offset: 0.85, easing: io },
          { transform: `${P} rotateX(0deg) rotateY(0deg) scale(${kx}, ${ky})`, offset: 1 },
        ],
        timing,
      ),
      ...(morphs ? [path.animate(
        [
          { d: `path("${PLANE_PATHS.sheet}")`, offset: 0, easing: io },
          { d: `path("${PLANE_PATHS.sheet}")`, offset: 0.14, easing: io },
          { d: `path("${PLANE_PATHS.folded}")`, offset: 0.45, easing: io },
          { d: `path("${PLANE_PATHS.folded}")`, offset: 0.55, easing: io },
          { d: `path("${PLANE_PATHS.plane}")`, offset: 0.88 },
          { d: `path("${PLANE_PATHS.plane}")`, offset: 1 },
        ] as Keyframe[],
        timing,
      )] : []),
      // the flaps' backs: shade in as they come over, and go with the second fold
      ...flaps.map((f) => f.animate([{ opacity: 0 }, { opacity: 0, offset: 0.14 }, { opacity: 1, offset: 0.42 }, { opacity: 1, offset: 0.58 }, { opacity: 0, offset: 0.8 }, { opacity: 0 }], timing)),
      ...(crease ? [crease.animate([{ opacity: 0 }, { opacity: 0, offset: 0.4 }, { opacity: 1, offset: 0.55 }, { opacity: 1, offset: 0.8 }, { opacity: 0.6 }], timing)] : []),
      ...(wing ? [wing.animate([{ opacity: 0 }, { opacity: 0, offset: 0.58 }, { opacity: 0.9, offset: 0.86 }, { opacity: 0.75 }], timing)] : []),
      ...(lines ? [lines.animate([{ opacity: 1 }, { opacity: 1, offset: 0.12 }, { opacity: 0, offset: 0.4 }, { opacity: 0 }], timing)] : []),
    ];
    // The glide: sampled along the arc, the nose (up in its own drawing) turned along the path, banking a little.
    const N = 14;
    const kf: Keyframe[] = [];
    for (let i = 0; i <= N; i += 1) {
      const t = i / N;
      const q = quad([0, 0], p1, [tx, ty], t);
      const heading = (q.a * 180) / Math.PI + 90;
      // At rest the nose is up; it turns onto the path over the first fifth.
      const turn = Math.min(1, t / 0.12);
      const ease = turn * turn * (3 - 2 * turn);
      const rot = heading * ease;
      const s = 1 - 0.45 * t * t;
      const bank = 1 - 0.14 * Math.sin(Math.PI * t);
      kf.push({ transform: `translate(${q.x.toFixed(1)}px, ${q.y.toFixed(1)}px) rotate(${rot.toFixed(2)}deg) scale(${(kx * s * bank).toFixed(4)}, ${(ky * s).toFixed(4)})`, opacity: t > 0.85 ? 1 - (t - 0.85) / 0.15 : 1, offset: t });
    }
    const fly = el.animate(kf, { duration: flyMs, delay: foldMs + holdMs, easing: "cubic-bezier(0.32, 0, 0.45, 1)", fill: "forwards" });
    anims.current = [...fold, fly];
    let live = true;
    void fly.finished.then(
      () => live && done.current(),
      () => live && done.current(),
    );
    return () => {
      live = false;
      for (const a of anims.current) a.cancel();
      for (const id of steps.current) window.clearTimeout(id);
    };
    // The plane is laid out once, from where the sheet was.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!skip) return;
    for (const id of steps.current) window.clearTimeout(id);
    stepTo.current?.(PLANE_PATHS.plane);
    for (const a of anims.current) a.finish();
  }, [skip]);

  return (
    <div className="sg-plane" aria-hidden="true">
      <div ref={wrap} className="sg-plane__sheet" style={{ left: from.left, top: from.top, width: from.width, height: from.height }}>
        <svg viewBox="0 0 120 160" preserveAspectRatio="none">
          <defs>
            <linearGradient id="sg-plane-flap" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#ffffff" />
              <stop offset="0.55" stopColor="#f1efea" />
              <stop offset="1" stopColor="#e4e7ef" />
            </linearGradient>
          </defs>
          <path className="sg-plane__shape" d={PLANE_PATHS.sheet} />
          <g className="sg-plane__lines">
            {/* the printed report, abstract: its title, a rule, then lines of words (owner v1.0.1: no grey bars) */}
            <rect className="sg-plane__title" x="12" y="13" width="46" height="5" rx="1.5" />
            <rect className="sg-plane__meta" x="12" y="22" width="30" height="2.6" rx="1.3" />
            <path className="sg-plane__rule" d="M12 30 H108" />
            {PLANE_WORDS.map(([x, y, w]) => (
              <rect key={`${x}-${y}`} x={x} y={y} width={w} height="3" rx="1.5" />
            ))}
            {/* the approved seal and the signature on the sheet (#449) */}
            <ellipse className="sg-plane__seal" cx="98" cy="20" rx="13" ry="10" />
            <path className="sg-plane__sig" d={SIGNATURE_PATH} transform="translate(82 18) scale(0.17)" />
          </g>
          {PLANE_FLAPS.map((f) => (
            <path key={f} className="sg-plane__flap" d={f} fill="url(#sg-plane-flap)" />
          ))}
          <path className="sg-plane__wing" d={PLANE_WING} />
          <path className="sg-plane__crease" d="M60 0 L60 118" />
        </svg>
      </div>
    </div>
  );
}

/** The pen that signs (clay look: the jacket's navy barrel, a warm metal nib). Its nib is at (0, 0), pointing down. */
function Pen() {
  return (
    <svg className="sg-pen__svg" viewBox="-12 -124 24 130" width="24" height="130" overflow="visible" focusable="false">
      <defs>
        <linearGradient id="sg-pen-barrel" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#3a4566" />
          <stop offset="1" stopColor="#262e48" />
        </linearGradient>
        <linearGradient id="sg-pen-metal" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.55" stopColor="#f1efea" />
          <stop offset="1" stopColor="#dedad2" />
        </linearGradient>
      </defs>
      <path d="M0 0 L-4.5 -13 Q0 -16 4.5 -13 Z" fill="url(#sg-pen-metal)" />
      <circle cx="0" cy="-1.2" r="1.1" fill="#262e48" />
      <rect x="-5" y="-31" width="10" height="19" rx="4.5" fill="#141a2c" />
      <rect x="-7" y="-114" width="14" height="86" rx="7" fill="url(#sg-pen-barrel)" />
      <rect x="-7" y="-40" width="14" height="4.5" rx="2.25" fill="url(#sg-pen-metal)" />
      <rect x="-4.6" y="-108" width="3" height="64" rx="1.5" fill="#fff" opacity="0.32" />
      <rect x="5" y="-110" width="3.6" height="42" rx="1.8" fill="url(#sg-pen-metal)" />
      <circle cx="-2.5" cy="-109" r="1.6" fill="#fff" opacity="0.8" />
    </svg>
  );
}

/** The fold's text: words of varied length on each line, ragged at the end, a short last line per block. */
const PLANE_WORDS: ReadonlyArray<readonly [number, number, number]> = (() => {
  const pattern = [14, 9, 18, 7, 12, 16, 10, 6, 15, 11, 8, 13, 17, 9];
  const out: Array<readonly [number, number, number]> = [];
  let k = 0;
  const ys = [38, 46, 54, 62, 74, 82, 90, 98, 110, 118, 126];
  ys.forEach((y, row) => {
    const short = row === 3 || row === 7 || row === 10;
    const end = short ? 64 : 108 - (row % 3) * 6;
    let x = 12;
    while (true) {
      const w = pattern[k % pattern.length] ?? 10;
      k += 1;
      if (x + w > end) break;
      out.push([x, y, w] as const);
      x += w + 3;
    }
  });
  return out;
})();

/** A five-point star centred on (cx, cy) with outer radius r, as a path. */
function starPath(cx: number, cy: number, r: number, inner = 0.45): string {
  const pts: string[] = [];
  for (let i = 0; i < 10; i += 1) {
    const a = (Math.PI / 5) * i - Math.PI / 2;
    const rr = i % 2 ? r * inner : r;
    pts.push(`${(cx + Math.cos(a) * rr).toFixed(2)} ${(cy + Math.sin(a) * rr).toFixed(2)}`);
  }
  return `M${pts.join(" L")} Z`;
}

/**
 * The "approved" stamp (#449, decision 211): our own round seal in the booth's blue, in the manner of a
 * rubber stamp (a double ring, the band across with the word, small stars), drawn as SVG and moved by the
 * Web Animations API (no Lottie file, no player: the pod is offline and the reference animation's licence
 * would bind a recolour). v1.0.0 redo (the owner: "too fast"): first a pen comes in and signs the sheet
 * with one unhurried stroke along a path (the nib follows the ink), lifts away, and then the seal settles
 * softly over the signature to its resting tilt (-14 degrees) with one faint ink ring; no slam. The word
 * is the signed "approved" line of the summary (no new words). `play` false: it rests in place (after the
 * scene, or under reduced motion, where `still` makes it one fade). `skip` (a new number) ends it at once.
 * Decorative: the decision itself is announced by the page.
 */
export function ApprovedStamp({ word, play, still, skip, ms }: { word: string; play: boolean; still: boolean; skip: number; ms: number; sheetRef?: RefObject<HTMLElement | null> }) {
  const el = useRef<HTMLDivElement>(null);
  const sign = useRef<HTMLDivElement>(null);
  const anims = useRef<Animation[]>([]);
  useLayoutEffect(() => {
    const c = el.current;
    const box = sign.current;
    if (!c || !play || typeof c.animate !== "function") return;
    const ink = box?.querySelector<SVGPathElement>(".sg-sign__ink") ?? null;
    const pen = box?.querySelector<HTMLDivElement>(".sg-pen") ?? null;
    const ring = c.querySelector<SVGCircleElement>(".sg-stamp__ink");
    const seal = c.querySelector<SVGGElement>(".sg-stamp__seal");
    const all = { duration: ms, fill: "both" as const };
    if (still) {
      anims.current = [c.animate([{ opacity: 0 }, { opacity: 1 }], { ...all, easing: "linear" }), ...(box ? [box.animate([{ opacity: 0 }, { opacity: 1 }], { ...all, easing: "linear" })] : [])];
      return;
    }
    // The clock: the pen signs over `sign`, the seal settles over `seal`, then the `rest` beat (stage/scene.ts).
    const signMs = TIMELINES.stamp.find((x) => x.phase === "sign")?.ms ?? ms * 0.6;
    const sealMs = TIMELINES.stamp.find((x) => x.phase === "seal")?.ms ?? ms * 0.25;
    const o = (t: number) => Math.min(1, Math.max(0, t / ms));
    const inAt = o(signMs * 0.15);
    const outAt = o(signMs * 0.85);
    const stroke = "cubic-bezier(0.45, 0.05, 0.35, 1)";
    const list: Animation[] = [];
    if (box) list.push(box.animate([{ opacity: 1 }, { opacity: 1 }], all));
    if (ink) list.push(ink.animate([{ strokeDashoffset: 1, offset: 0 }, { strokeDashoffset: 1, offset: inAt, easing: stroke }, { strokeDashoffset: 0, offset: outAt }, { strokeDashoffset: 0, offset: 1 }], all));
    if (pen && box) {
      // The nib follows the ink: the path sampled into the box's pixels, on the same curve as the stroke.
      const k = box.getBoundingClientRect().width / 200;
      const pts = samplePath(ink, 24).map((p) => ({ x: p.x * k, y: p.y * k }));
      const first = pts[0] ?? { x: 0, y: 0 };
      const last = pts[pts.length - 1] ?? first;
      const at = (p: { x: number; y: number }, r = 152) => `translate(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px) rotate(${r}deg)`;
      const enter = "cubic-bezier(0.33, 0, 0.2, 1)";
      const kf: Keyframe[] = [
        { opacity: 0, transform: `translate(${(first.x + 40).toFixed(1)}px, ${(first.y + 34).toFixed(1)}px) rotate(160deg)`, offset: 0, easing: enter },
        { opacity: 1, transform: at(first), offset: inAt },
      ];
      // Along the stroke the pen moves with the ink's own easing (the stroke is linear in the samples, eased as a whole).
      // Sampling the eased progress keeps the nib on the drawn end of the line.
      const ease = (t: number) => {
        // cubic-bezier(0.45, 0.05, 0.35, 1) solved numerically
        let lo = 0;
        let hi = 1;
        for (let i = 0; i < 24; i += 1) {
          const m = (lo + hi) / 2;
          const x = 3 * (1 - m) * (1 - m) * m * 0.45 + 3 * (1 - m) * m * m * 0.35 + m * m * m;
          if (x < t) lo = m;
          else hi = m;
        }
        const m = (lo + hi) / 2;
        return 3 * (1 - m) * (1 - m) * m * 0.05 + 3 * (1 - m) * m * m * 1 + m * m * m;
      };
      if (pts.length > 1) {
        const steps = 24;
        for (let i = 1; i < steps; i += 1) {
          const tt = i / steps;
          const pos = ease(tt) * (pts.length - 1);
          const j = Math.min(pts.length - 2, Math.floor(pos));
          const f = pos - j;
          const p = { x: pts[j]!.x + (pts[j + 1]!.x - pts[j]!.x) * f, y: pts[j]!.y + (pts[j + 1]!.y - pts[j]!.y) * f };
          kf.push({ opacity: 1, transform: at(p, 152 + Math.sin(tt * Math.PI * 3) * 3), offset: inAt + (outAt - inAt) * tt });
        }
      }
      kf.push({ opacity: 1, transform: at(last), offset: outAt, easing: enter });
      kf.push({ opacity: 0, transform: `translate(${(last.x + 34).toFixed(1)}px, ${(last.y + 30).toFixed(1)}px) rotate(160deg)`, offset: Math.min(1, outAt + o(signMs * 0.15 + sealMs * 0.3)) });
      kf.push({ opacity: 0, transform: `translate(${(last.x + 34).toFixed(1)}px, ${(last.y + 30).toFixed(1)}px) rotate(160deg)`, offset: 1 });
      list.push(pen.animate(kf, all));
    }
    // The seal settles softly once the signature is down: no slam, no sparkle.
    const s0 = o(signMs);
    const s1 = o(signMs + sealMs);
    const settle = "cubic-bezier(0.22, 1, 0.36, 1)";
    list.push(
      c.animate(
        [
          { opacity: 0, transform: "scale(1.12) rotate(-9deg)", offset: 0 },
          { opacity: 0, transform: "scale(1.12) rotate(-9deg)", offset: s0, easing: settle },
          { opacity: 1, transform: "scale(0.995) rotate(-14deg)", offset: s0 + (s1 - s0) * 0.7 },
          { opacity: 1, transform: "scale(1) rotate(-14deg)", offset: s1 },
          { opacity: 1, transform: "scale(1) rotate(-14deg)", offset: 1 },
        ],
        all,
      ),
    );
    if (seal) list.push(seal.animate([{ opacity: 0.55, offset: 0 }, { opacity: 0.55, offset: s0 }, { opacity: 0.94, offset: s1 }, { opacity: 0.94, offset: 1 }], all));
    if (ring)
      list.push(
        ring.animate(
          [
            { opacity: 0, transform: "scale(1)", offset: 0 },
            { opacity: 0, transform: "scale(1)", offset: s0 + (s1 - s0) * 0.3 },
            { opacity: 0.25, transform: "scale(1.08)", offset: s0 + (s1 - s0) * 0.6 },
            { opacity: 0, transform: "scale(1.2)", offset: s1 },
            { opacity: 0, transform: "scale(1.2)", offset: 1 },
          ],
          all,
        ),
      );
    anims.current = list;
    return () => {
      for (const a of anims.current) a.cancel();
      anims.current = [];
    };
    // Once per signing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [play]);
  useEffect(() => {
    if (skip) for (const a of anims.current) a.finish();
  }, [skip]);

  // The word fits the band: shorter words keep the full size, a long one (Russian) is set smaller.
  const size = Math.min(30, 168 / Math.max(1, word.length * 0.64));
  return (
    <>
    <div ref={sign} className="sg-sign" aria-hidden="true" data-testid="signature" data-play={play || undefined}>
      <svg viewBox="0 0 200 80" focusable="false">
        <path className="sg-sign__ink" d={SIGNATURE_PATH} pathLength={1} />
      </svg>
      {play && !still ? (
        <div className="sg-pen">
          <Pen />
        </div>
      ) : null}
    </div>
    <div ref={el} className="sg-stamp" aria-hidden="true" data-testid="approved-stamp" data-play={play || undefined}>
      <svg viewBox="-30 -30 260 260" focusable="false">
        <defs>
          {/* a rubber stamp's ink: worn in places */}
          <filter id="sg-stamp-ink" x="-5%" y="-5%" width="110%" height="110%">
            <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="7" result="n" />
            <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -1.1 1.5" result="m" />
            <feComposite in="SourceGraphic" in2="m" operator="in" />
          </filter>
        </defs>
        <circle className="sg-stamp__ink" cx="100" cy="100" r="96" />
        <g className="sg-stamp__seal" filter="url(#sg-stamp-ink)">
          <circle cx="100" cy="100" r="92" fill="none" strokeWidth="7" />
          <circle cx="100" cy="100" r="80" fill="none" strokeWidth="2.5" />
          {[-28, 0, 28].map((dx) => (
            <path key={dx} d={starPath(100 + dx, 50 + Math.abs(dx) * 0.18, dx ? 7 : 9)} className="sg-stamp__fill" />
          ))}
          {[-28, 0, 28].map((dx) => (
            <path key={`b${dx}`} d={starPath(100 + dx, 150 - Math.abs(dx) * 0.18, dx ? 7 : 9)} className="sg-stamp__fill" />
          ))}
          <rect x="-6" y="76" width="212" height="48" rx="6" className="sg-stamp__band" />
          <text x="100" y="101" textAnchor="middle" dominantBaseline="central" fontSize={size} className="sg-stamp__word">
            {word}
          </text>
        </g>
      </svg>
    </div>
    </>
  );
}
