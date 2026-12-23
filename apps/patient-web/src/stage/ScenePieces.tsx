"use client";
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { PLANE_PATHS, PLANE_WING, sceneClip } from "./scene";

/**
 * The drawn props of the last scenes (RB-61), in the booth's clay look: soft, rounded, lit from the top
 * left, one warm neutral and the jacket's navy, no outline. Decorative (hidden from assistive technology).
 * A bundled printer clip (stage/scene.ts `printer`) replaces the drawing when it exists.
 */
export function Printer() {
  const clip = sceneClip("printer");
  if (clip) {
    return (
      <div className="sg-printer is-clip" aria-hidden="true">
        <video src={clip.file} muted playsInline autoPlay loop preload="auto" disablePictureInPicture />
      </div>
    );
  }
  return (
    <div className="sg-printer" aria-hidden="true">
      <svg viewBox="0 0 320 132" preserveAspectRatio="xMidYMin meet">
        <defs>
          <linearGradient id="sg-pr-body" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#ffffff" />
            <stop offset="0.55" stopColor="#f1efea" />
            <stop offset="1" stopColor="#dedad2" />
          </linearGradient>
          <linearGradient id="sg-pr-top" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#3a4566" />
            <stop offset="1" stopColor="#262e48" />
          </linearGradient>
          <radialGradient id="sg-pr-glint" cx="0.3" cy="0.15" r="0.6">
            <stop offset="0" stopColor="#fff" stopOpacity="0.95" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </radialGradient>
          <filter id="sg-pr-soft" x="-20%" y="-20%" width="140%" height="160%">
            <feGaussianBlur stdDeviation="6" />
          </filter>
        </defs>
        {/* the soft contact shadow under it */}
        <ellipse cx="160" cy="122" rx="140" ry="9" fill="#1d1d1f" opacity="0.16" filter="url(#sg-pr-soft)" />
        {/* the body: one rounded clay block */}
        <rect x="6" y="16" width="308" height="100" rx="30" fill="url(#sg-pr-body)" />
        <rect x="6" y="16" width="308" height="100" rx="30" fill="url(#sg-pr-glint)" />
        {/* the paper slot on top, in the jacket's navy */}
        <rect x="14" y="10" width="292" height="22" rx="11" fill="url(#sg-pr-top)" />
        <rect x="22" y="17" width="276" height="6" rx="3" fill="#141a2c" />
        {/* the front: a soft output tray lip and the status light */}
        <rect x="40" y="70" width="240" height="14" rx="7" fill="#e6e2da" />
        <rect x="40" y="70" width="240" height="5" rx="2.5" fill="#fff" opacity="0.8" />
        <circle className="sg-printer__led" cx="272" cy="46" r="7" />
        <circle cx="270" cy="44" r="2.2" fill="#fff" opacity="0.9" />
        <rect x="200" y="40" width="54" height="12" rx="6" fill="#e3dfd7" />
      </svg>
    </div>
  );
}

/**
 * The paper plane: the printed sheet, drawn over the paper at its place, folds (the outline morphs
 * sheet, folded, plane) and flies off toward the inline end and up with a dotted trail. Web Animations
 * with measured numbers; `skip` (a new number) ends it at once. Calls `onDone` once.
 */
export function PaperPlane({ from, rtl, skip, onDone, foldMs, flyMs }: { from: DOMRect; rtl: boolean; skip: number; onDone: () => void; foldMs: number; flyMs: number }) {
  const wrap = useRef<HTMLDivElement>(null);
  const trail = useRef<SVGPathElement>(null);
  const anims = useRef<Animation[]>([]);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  const W = typeof window === "undefined" ? 1280 : window.innerWidth;
  const H = typeof window === "undefined" ? 900 : window.innerHeight;
  const cx = from.left + from.width / 2;
  const cy = from.top + from.height / 2;
  const side = rtl ? -1 : 1;
  // Where it leaves the screen: past the top corner on the inline end.
  const tx = (rtl ? -cx - 160 : W - cx + 160) as number;
  const ty = -cy - 180;
  const plane = Math.min(120, Math.max(72, from.width * 0.22));
  const kx = plane / from.width;
  /** The sheet in her hand before it folds: about a third of the printed one. */
  const hand = Math.min(from.width, Math.max(160, from.width * 0.42));
  const ky = (plane * 4) / 3 / from.height;

  useLayoutEffect(() => {
    const el = wrap.current;
    const path = el?.querySelector<SVGPathElement>(".sg-plane__shape");
    const wing = el?.querySelector<SVGPathElement>(".sg-plane__wing");
    const lines = el?.querySelector<SVGGElement>(".sg-plane__lines");
    if (!el || !path || typeof el.animate !== "function") {
      done.current();
      return;
    }
    const ease = "cubic-bezier(0.45, 0, 0.25, 1)";
    const fold: Animation[] = [
      // The sheet is taken up to a hand's size first (its own proportions), then folds as it shrinks to the plane.
      el.animate(
        [
          { transform: "none" },
          { transform: `scale(${hand / from.width})`, offset: 0.3 },
          { transform: `scale(${kx * 1.25}, ${ky * 1.25})`, offset: 0.7 },
          { transform: `scale(${kx}, ${ky})` },
        ],
        { duration: foldMs, easing: ease, fill: "forwards" },
      ),
      path.animate([{ d: `path("${PLANE_PATHS.sheet}")` }, { d: `path("${PLANE_PATHS.sheet}")`, offset: 0.3 }, { d: `path("${PLANE_PATHS.folded}")`, offset: 0.62 }, { d: `path("${PLANE_PATHS.plane}")` }] as Keyframe[], { duration: foldMs, easing: ease, fill: "forwards" }),
      ...(wing ? [wing.animate([{ opacity: 0 }, { opacity: 0, offset: 0.75 }, { opacity: 1 }], { duration: foldMs, fill: "forwards" })] : []),
      ...(lines ? [lines.animate([{ opacity: 1 }, { opacity: 1, offset: 0.25 }, { opacity: 0, offset: 0.5 }, { opacity: 0 }], { duration: foldMs, fill: "forwards" })] : []),
    ];
    // The nose turns toward where it goes, it dips once (the throw), then climbs away.
    const rot = side * 52;
    const fly = el.animate(
      [
        { transform: `translate(0px, 0px) rotate(0deg) scale(${kx}, ${ky})`, opacity: 1 },
        { transform: `translate(${-side * 18}px, 14px) rotate(${side * 18}deg) scale(${kx}, ${ky})`, offset: 0.16 },
        { transform: `translate(${tx * 0.45}px, ${ty * 0.25}px) rotate(${rot}deg) scale(${kx * 0.85}, ${ky * 0.85})`, offset: 0.55 },
        { transform: `translate(${tx}px, ${ty}px) rotate(${rot + side * 8}deg) scale(${kx * 0.55}, ${ky * 0.55})`, opacity: 0.9 },
      ],
      { duration: flyMs, delay: foldMs, easing: "cubic-bezier(0.5, 0, 0.75, 0.6)", fill: "forwards" },
    );
    const t = trail.current;
    const len = t?.getTotalLength?.() ?? 0;
    if (t) t.style.strokeDasharray = `${len}`;
    const draw = t
      ? t.animate(
          [
            { strokeDashoffset: len, opacity: 0.55 },
            { strokeDashoffset: 0, opacity: 0.55, offset: 0.8 },
            { strokeDashoffset: 0, opacity: 0 },
          ],
          { duration: flyMs + 200, delay: foldMs + flyMs * 0.12, easing: "cubic-bezier(0.5, 0, 0.75, 0.6)", fill: "both" },
        )
      : null;
    anims.current = [...fold, fly, ...(draw ? [draw] : [])];
    let live = true;
    void fly.finished.then(
      () => live && done.current(),
      () => live && done.current(),
    );
    return () => {
      live = false;
      for (const a of anims.current) a.cancel();
    };
    // The plane is laid out once, from where the sheet was.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (skip) for (const a of anims.current) a.finish();
  }, [skip]);

  // The trail: from the sheet's middle along the same dip and climb, in stage coordinates.
  const d = `M${cx} ${cy} C ${cx - side * 30} ${cy + 26}, ${cx + tx * 0.3} ${cy + ty * 0.1}, ${cx + tx} ${cy + ty}`;
  return (
    <div className="sg-plane" aria-hidden="true">
      <svg className="sg-plane__trail" width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
        <path ref={trail} d={d} />
      </svg>
      <div ref={wrap} className="sg-plane__sheet" style={{ left: from.left, top: from.top, width: from.width, height: from.height }}>
        <svg viewBox="0 0 120 160" preserveAspectRatio="none">
          <path className="sg-plane__shape" d={PLANE_PATHS.sheet} />
          <path className="sg-plane__wing" d={PLANE_WING} />
          <g className="sg-plane__lines">
            {[18, 30, 42, 54, 66, 78, 90, 102, 114, 126].map((y, i) => (
              <rect key={y} x="12" y={y} width={i % 3 === 2 ? 64 : 96} height="4" rx="2" />
            ))}
            {/* the approved seal on the sheet (#449) */}
            <ellipse className="sg-plane__seal" cx="98" cy="20" rx="13" ry="10" />
          </g>
        </svg>
      </div>
    </div>
  );
}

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

/** The six sparkle streaks around the seal (angles in degrees), drawn from just outside its ring outward. */
const STREAKS = [-150, -100, -40, 20, 80, 140];

/**
 * The "approved" stamp (#449, decision 211): our own round seal in the booth's blue, in the manner of a
 * rubber stamp (a double ring, the band across with the word, small stars), drawn as SVG and moved by the
 * Web Animations API (no Lottie file, no player: the pod is offline and the reference animation's licence
 * would bind a recolour). It slams down from about twice its size to its resting tilt (-14 degrees), the
 * sheet gives under it once, an ink ring spreads, short streaks spark out and a star twinkles. The word
 * is the signed "approved" line of the summary (no new words). `play` false: it rests in place (after the
 * scene, or under reduced motion, where `still` makes it one fade). `skip` (a new number) ends it at once.
 * Decorative: the decision itself is announced by the page.
 */
export function ApprovedStamp({ word, play, still, skip, ms, sheetRef }: { word: string; play: boolean; still: boolean; skip: number; ms: number; sheetRef?: RefObject<HTMLElement | null> }) {
  const el = useRef<HTMLDivElement>(null);
  const anims = useRef<Animation[]>([]);
  useLayoutEffect(() => {
    const c = el.current;
    if (!c || !play || typeof c.animate !== "function") return;
    const all = { duration: ms, fill: "both" as const };
    const seal = c.querySelector<SVGGElement>(".sg-stamp__seal");
    const ring = c.querySelector<SVGCircleElement>(".sg-stamp__ink");
    const streaks = Array.from(c.querySelectorAll<SVGLineElement>(".sg-stamp__streak"));
    const star = c.querySelector<SVGPathElement>(".sg-stamp__star");
    const sheet = sheetRef?.current;
    if (still) {
      anims.current = [c.animate([{ opacity: 0 }, { opacity: 1 }], { ...all, easing: "linear" })];
    } else {
      const hit = 0.32;
      anims.current = [
        // The slam: from about twice its size, turning to its tilt, faster as it comes down; a small bounce.
        c.animate(
          [
            { opacity: 0, transform: "scale(2.1) rotate(-4deg)", offset: 0, easing: "cubic-bezier(0.55, 0, 0.9, 0.4)" },
            { opacity: 1, transform: "scale(2.05) rotate(-5deg)", offset: 0.08, easing: "cubic-bezier(0.6, 0, 0.95, 0.5)" },
            { opacity: 1, transform: "scale(0.9) rotate(-14deg)", offset: hit, easing: "cubic-bezier(0.2, 0.9, 0.3, 1)" },
            { opacity: 1, transform: "scale(1.05) rotate(-14deg)", offset: hit + 0.1, easing: "cubic-bezier(0.4, 0, 0.3, 1)" },
            { opacity: 1, transform: "scale(1) rotate(-14deg)", offset: hit + 0.22 },
            { opacity: 1, transform: "scale(1) rotate(-14deg)", offset: 1 },
          ],
          all,
        ),
        ...(seal ? [seal.animate([{ opacity: 0.55 }, { opacity: 0.55, offset: hit - 0.01 }, { opacity: 1, offset: hit + 0.04 }, { opacity: 0.94, offset: 1 }], all)] : []),
        ...(ring
          ? [
              ring.animate(
                [
                  { opacity: 0, transform: "scale(0.92)", offset: 0 },
                  { opacity: 0, transform: "scale(0.92)", offset: hit },
                  { opacity: 0.45, transform: "scale(1)", offset: hit + 0.03 },
                  { opacity: 0, transform: "scale(1.45)", offset: hit + 0.4, easing: "cubic-bezier(0.2, 0.6, 0.3, 1)" },
                  { opacity: 0, transform: "scale(1.45)", offset: 1 },
                ],
                all,
              ),
            ]
          : []),
        ...streaks.map((s, i) =>
          s.animate(
            [
              { opacity: 0, strokeDashoffset: 1, offset: 0 },
              { opacity: 0, strokeDashoffset: 1, offset: hit + 0.02 + i * 0.012 },
              { opacity: 1, strokeDashoffset: 0, offset: hit + 0.16 + i * 0.012, easing: "cubic-bezier(0.2, 0.8, 0.3, 1)" },
              { opacity: 0, strokeDashoffset: -1, offset: hit + 0.38 + i * 0.012 },
              { opacity: 0, strokeDashoffset: -1, offset: 1 },
            ],
            all,
          ),
        ),
        ...(star
          ? [
              star.animate(
                [
                  { opacity: 0, transform: "scale(0) rotate(-60deg)", offset: 0 },
                  { opacity: 0, transform: "scale(0) rotate(-60deg)", offset: hit + 0.2 },
                  { opacity: 1, transform: "scale(1.25) rotate(10deg)", offset: hit + 0.38, easing: "cubic-bezier(0.2, 0.9, 0.3, 1.2)" },
                  { opacity: 1, transform: "scale(1) rotate(0deg)", offset: hit + 0.5 },
                  { opacity: 1, transform: "scale(0.9) rotate(0deg)", offset: 1 },
                ],
                all,
              ),
            ]
          : []),
        // The sheet gives once under the blow.
        ...(sheet && typeof sheet.animate === "function"
          ? [
              sheet.animate(
                [
                  { transform: "none", offset: 0 },
                  { transform: "none", offset: hit - 0.01 },
                  { transform: "translateY(0.22rem) scale(0.992)", offset: hit + 0.03 },
                  { transform: "none", offset: hit + 0.16, easing: "cubic-bezier(0.3, 0, 0.3, 1)" },
                  { transform: "none", offset: 1 },
                ],
                { duration: ms },
              ),
            ]
          : []),
      ];
    }
    return () => {
      for (const a of anims.current) a.cancel();
      anims.current = [];
    };
    // Once per stamp.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [play]);
  useEffect(() => {
    if (skip) for (const a of anims.current) a.finish();
  }, [skip]);

  // The word fits the band: shorter words keep the full size, a long one (Russian) is set smaller.
  const size = Math.min(30, 168 / Math.max(1, word.length * 0.64));
  return (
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
        {STREAKS.map((a) => {
          const r = (a * Math.PI) / 180;
          return <line key={a} className="sg-stamp__streak" x1={100 + Math.cos(r) * 108} y1={100 + Math.sin(r) * 108} x2={100 + Math.cos(r) * 128} y2={100 + Math.sin(r) * 128} pathLength={1} />;
        })}
        <path className="sg-stamp__star" d={starPath(186, 18, 16, 0.38)} />
      </svg>
    </div>
  );
}
