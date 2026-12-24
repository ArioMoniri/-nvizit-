"use client";
import { useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { useOrbMotion } from "./frameGuard";
import { ORB } from "./palette";

/*
 * The halo of the login and onboarding pages (owner decision 156): an iridescent glow behind the main
 * card with a slowly shifting tint (teal → lilac → pearl → aqua) and an irregular, living edge. The edge is
 * an SVG path that morphs between four organic outlines (same commands, so they interpolate); the tint is
 * the gradient's colours and angle. No blur: the softness is three nested layers at falling opacity. Under
 * reduced motion or a slow screen it is drawn once, still. Never during the interview.
 */

const BOX = 200;
const POINTS = 16;

/** The halo's band (the part outside the card) as a fraction of the half-width and half-height. */
export type Band = { x: number; y: number };
const DEFAULT_BAND: Band = { x: 0.12, y: 0.12 };

/**
 * A closed, smooth outline in the band around a rounded rectangle: `depth` 0 is the card's edge, 1 the
 * band's outer edge; `wobble` (a fraction of the band) moves it in and out, shaped by `seed`.
 */
export function haloPath(seed: number, depth = 0.7, wobble = 0.3, band: Band = DEFAULT_BAND): string {
  const pts: [number, number][] = [];
  for (let i = 0; i < POINTS; i += 1) {
    const a = (i / POINTS) * Math.PI * 2;
    const c = Math.cos(a);
    const s = Math.sin(a);
    // A superellipse (n = 8) hugs the card's rounded rectangle.
    const n = 8;
    const sx = Math.sign(c) * Math.abs(c) ** (2 / n);
    const sy = Math.sign(s) * Math.abs(s) ** (2 / n);
    const w = Math.sin(3 * a + seed * 1.7) * 0.6 + Math.sin(5 * a + seed * 2.9) * 0.4;
    const k = Math.min(1, Math.max(0.05, depth + wobble * w));
    pts.push([BOX / 2 + (BOX / 2) * (1 - band.x * (1 - k)) * sx, BOX / 2 + (BOX / 2) * (1 - band.y * (1 - k)) * sy]);
  }
  // Closed Catmull-Rom through the points, as cubic Béziers.
  const at = (i: number) => pts[(i + POINTS) % POINTS]!;
  const f = (v: number) => v.toFixed(2);
  let d = `M${f(pts[0]![0])} ${f(pts[0]![1])}`;
  for (let i = 0; i < POINTS; i += 1) {
    const [x0, y0] = at(i - 1);
    const [x1, y1] = at(i);
    const [x2, y2] = at(i + 1);
    const [x3, y3] = at(i + 2);
    d += `C${f(x1 + (x2 - x0) / 6)} ${f(y1 + (y2 - y0) / 6)} ${f(x2 - (x3 - x1) / 6)} ${f(y2 - (y3 - y1) / 6)} ${f(x2)} ${f(y2)}`;
  }
  return `${d}Z`;
}

const SEEDS = [0, 1.3, 2.6, 3.9];
const morph = (depth: number, wobble: number, band: Band) => [...SEEDS, SEEDS[0]!].map((s) => haloPath(s, depth, wobble, band)).join(";");
const LAYERS = [
  { key: "haze", depth: 0.92, wobble: 0.08, dur: 19, opacity: 0.4 },
  { key: "mid", depth: 0.62, wobble: 0.3, dur: 15, opacity: 0.55 },
  { key: "rim", depth: 0.38, wobble: 0.34, dur: 13, opacity: 0.9 },
] as const;
const SPLINES = Array(4).fill(".45 0 .55 1").join(";");
const TINT = [ORB.teal, ORB.lilac, ORB.pearl, ORB.aqua, ORB.teal].join(";");

export type OrbHaloProps = {
  className?: string;
  style?: CSSProperties;
  /** Hold still whatever the motion setting. */
  still?: boolean;
  /** Only the band outside the box shows (default). `false`: the glow also lies under the box (a flat keypad). */
  hollow?: boolean;
  /**
   * `living` (default): the irregular, morphing edge. `panel`: a clean squircle panel with one consistent
   * radius, a slowly turning tint and a subtle edge light (the booth's keypad panel, owner feedback on the
   * T.C. screen): no morphing outline, no doubled border.
   */
  shape?: "living" | "panel";
};

/**
 * Place it inside a positioned box, before the card: it fills the box plus `--ob-halo-out` (28 px) on every
 * side and sits behind (z-index -1 in an isolated stack). Decorative: aria-hidden.
 */
export function OrbHalo({ className, style, still, hollow = true, shape = "living" }: OrbHaloProps) {
  const id = `oh${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const motion = useOrbMotion();
  if (shape === "panel") {
    const live = !still && motion === "full";
    // The tint turns with a transform (compositor only); the panel's shape and its edge light are painted once.
    return (
      <span className={className ? `ob-halo ${className}` : "ob-halo"} data-shape="panel" data-still={live ? undefined : ""} data-hollow={hollow ? "" : undefined} style={style} aria-hidden="true">
        <i className="ob-halo__tint" />
        <i className="ob-halo__edge" />
      </span>
    );
  }
  return <LivingHalo id={id} motion={motion} className={className} style={style} still={still} hollow={hollow} />;
}

function LivingHalo({ id, motion, className, style, still, hollow }: { id: string; motion: "full" | "still"; className?: string; style?: CSSProperties; still?: boolean; hollow: boolean }) {
  const box = useRef<HTMLSpanElement>(null);
  const [band, setBand] = useState<Band>(DEFAULT_BAND);
  // The band is fixed in px (--ob-halo-out), so its share of the box follows the box's size.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => {
      const r = el.getBoundingClientRect();
      const out = parseFloat(getComputedStyle(el).getPropertyValue("--ob-halo-out")) || 28;
      if (r.width < 1 || r.height < 1) return;
      const next = { x: Math.min(0.6, (2 * out) / r.width), y: Math.min(0.6, (2 * out) / r.height) };
      setBand((b) => (Math.abs(b.x - next.x) < 0.002 && Math.abs(b.y - next.y) < 0.002 ? b : next));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const live = !still && motion === "full";
  const stops = [0, 0.5, 1];
  return (
    <span ref={box} className={className ? `ob-halo ${className}` : "ob-halo"} data-still={live ? undefined : ""} data-hollow={hollow ? "" : undefined} style={style} aria-hidden="true">
      <svg viewBox={`0 0 ${BOX} ${BOX}`} preserveAspectRatio="none" focusable="false">
        <defs>
          <linearGradient id={`${id}-tint`} x1="0" y1="0" x2="1" y2="1" gradientTransform="rotate(0 .5 .5)">
            {stops.map((o, i) => (
              <stop key={o} offset={o} stopColor={[ORB.teal, ORB.lilac, ORB.pearl][i]}>
                {live ? <animate attributeName="stop-color" values={TINT} dur="24s" begin={`-${i * 8}s`} repeatCount="indefinite" /> : null}
              </stop>
            ))}
            {live ? <animateTransform attributeName="gradientTransform" type="rotate" from="0 .5 .5" to="360 .5 .5" dur="36s" repeatCount="indefinite" /> : null}
          </linearGradient>
        </defs>
        {LAYERS.map((l, i) => (
          <path key={l.key} className={`ob-halo__${l.key}`} d={haloPath(SEEDS[0]!, l.depth, l.wobble, band)} fill={l.key === "rim" ? "none" : `url(#${id}-tint)`} stroke={l.key === "rim" ? `url(#${id}-tint)` : undefined} strokeWidth={l.key === "rim" ? 2 : undefined} vectorEffect={l.key === "rim" ? "non-scaling-stroke" : undefined} opacity={l.opacity}>
            {live ? <animate attributeName="d" values={morph(l.depth, l.wobble, band)} dur={`${l.dur}s`} begin={`-${i * 4}s`} repeatCount="indefinite" calcMode="spline" keyTimes="0;.25;.5;.75;1" keySplines={SPLINES} /> : null}
          </path>
        ))}
      </svg>
    </span>
  );
}
