"use client";
import { useId, type CSSProperties } from "react";
import { ORB } from "./palette";
import { BrandOrb, type OrbTone } from "./BrandOrb";

/*
 * Geometry of the Ö (owner decision 156, "direction D"), in hundredths of an em: the orb is the body of the
 * Ö, 0.74 em across, sitting on the baseline; two 0.15 em orbs are the dots, 0.34 em apart, their bottoms
 * 0.07 em above the body. The rest of the word is Manrope 700, tracked -0.02 em. No symbol beside the word.
 */
const BODY = 74;
const DOT = 15;
const DOT_GAP = 34;
const GLYPH_H = 96;

export type BrandMarkVariant = "wordmark" | "glyph" | "icon";

export type BrandMarkProps = {
  /**
   * `wordmark`: Ö-orb + "nvizit" (the logo); `glyph`: the Ö alone (orb and its two dots); `icon`: the orb
   * alone (app icon, favicon).
   */
  variant?: BrandMarkVariant;
  /** `wordmark`: the font size in px. `glyph`, `icon`: the height in px. */
  size?: number;
  /** The orb of the wordmark or glyph turns (BrandOrb); otherwise a static SVG. */
  live?: boolean;
  tone?: OrbTone;
  className?: string;
  style?: CSSProperties;
  /** Accessible name of a glyph or icon that stands alone (wordmarks are always named "Önvizit"). */
  title?: string;
};

/** The static orb body: a pearl with mint, teal, lilac, pink and aqua pools, a specular spot, depth and rim. */
export function OrbBodySvg({ id, cx, cy, r, simple = false }: { id: string; cx: number; cy: number; r: number; simple?: boolean }) {
  const pool = (key: string, x: number, y: number, rad: number, color: string, alpha = 1, edge = 0.7) => (
    <radialGradient id={`${id}-${key}`} cx={x} cy={y} r={rad}>
      <stop offset="0" stopColor={color} stopOpacity={alpha} />
      <stop offset={edge} stopColor={color} stopOpacity="0" />
    </radialGradient>
  );
  const fill = (key: string) => <circle cx={cx} cy={cy} r={r} fill={`url(#${id}-${key})`} />;
  return (
    <g>
      <defs>
        <linearGradient id={`${id}-base`} x1="0.12" y1="0.08" x2="0.88" y2="0.92">
          <stop offset="0" stopColor={ORB.mint} />
          <stop offset="0.4" stopColor={ORB.aqua} />
          <stop offset="0.7" stopColor={ORB.lilac} />
          <stop offset="1" stopColor={ORB.pink} />
        </linearGradient>
        {pool("pearl", 0.36, 0.32, 0.42, ORB.pearl, 0.9, 0.72)}
        {simple ? null : (
          <>
            {pool("teal", 0.8, 0.34, 0.44, ORB.teal)}
            {pool("lilac", 0.18, 0.46, 0.45, ORB.lilac, 1, 0.72)}
            {pool("pink", 0.44, 0.88, 0.45, ORB.pink, 1, 0.72)}
            {pool("aqua", 0.76, 0.78, 0.42, ORB.aqua)}
            {pool("mint", 0.56, 0.08, 0.43, ORB.mint, 1, 0.72)}
            {pool("spec", 0.36, 0.24, 0.13, "#FFFFFF", 0.95, 1)}
            <radialGradient id={`${id}-depth`} cx="0.5" cy="0.5" r="0.5">
              <stop offset="0.7" stopColor={ORB.depth} stopOpacity="0" />
              <stop offset="0.9" stopColor={ORB.depth} stopOpacity="0.13" />
              <stop offset="0.97" stopColor={ORB.depth} stopOpacity="0" />
            </radialGradient>
            {pool("shade", 0.62, 0.68, 0.3, ORB.depth, 0.16, 0.72)}
          </>
        )}
      </defs>
      <circle cx={cx} cy={cy} r={r} fill={`url(#${id}-base)`} />
      {simple ? null : (
        <>
          {fill("teal")}
          {fill("lilac")}
          {fill("pink")}
          {fill("aqua")}
          {fill("mint")}
        </>
      )}
      {fill("pearl")}
      {simple ? null : (
        <>
          {fill("shade")}
          {fill("depth")}
          {fill("spec")}
        </>
      )}
      <circle cx={cx} cy={cy} r={r - 0.75} fill="none" stroke="#FFFFFF" strokeOpacity="0.75" strokeWidth="1.5" />
    </g>
  );
}

/** The Ö as one static SVG: the body and its two dots (viewBox 74 × 96, hundredths of an em). */
function GlyphSvg({ id, height, title }: { id: string; height: number; title?: string }) {
  const named = title ? { role: "img", "aria-label": title } : { "aria-hidden": true };
  const dotY = DOT / 2;
  return (
    <svg className="ob-glyph" viewBox={`0 0 ${BODY} ${GLYPH_H}`} height={height} width={(height * BODY) / GLYPH_H} focusable="false" {...named}>
      <OrbBodySvg id={`${id}-b`} cx={BODY / 2} cy={GLYPH_H - BODY / 2} r={BODY / 2} />
      <OrbBodySvg id={`${id}-l`} cx={BODY / 2 - DOT_GAP / 2} cy={dotY} r={DOT / 2} simple />
      <OrbBodySvg id={`${id}-r`} cx={BODY / 2 + DOT_GAP / 2} cy={dotY} r={DOT / 2} simple />
    </svg>
  );
}

/** The orb alone (app icon): simplified at favicon sizes. */
function IconSvg({ id, size, title }: { id: string; size: number; title?: string }) {
  const named = title ? { role: "img", "aria-label": title } : { "aria-hidden": true };
  return (
    <svg className="ob-icon" viewBox="0 0 74 74" width={size} height={size} focusable="false" {...named}>
      <OrbBodySvg id={id} cx={37} cy={37} r={37} simple={size <= 32} />
    </svg>
  );
}

/**
 * The Önvizit logo (owner decision 156): the iridescent orb is the body of the Ö. Static by default (an
 * SVG: headers, icons, print); `live` turns the orb (BrandOrb). Önvizit's own mark; the Vivax mark is
 * the company's and stays as it is wherever it is shown.
 */
export function BrandMark({ variant = "glyph", size = 32, live = false, tone = "light", className, style, title }: BrandMarkProps) {
  const id = `ob${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  if (variant === "icon") {
    return (
      <span className={className ? `ob-mark ${className}` : "ob-mark"} data-variant="icon" style={style}>
        {live ? <BrandOrb size={size} tone={tone} /> : <IconSvg id={id} size={size} title={title} />}
      </span>
    );
  }
  if (variant === "glyph") {
    return (
      <span className={className ? `ob-mark ${className}` : "ob-mark"} data-variant="glyph" data-tone={tone} style={{ "--ob-fs": `${size / 0.96}px`, ...style } as CSSProperties}>
        {live ? <LiveO tone={tone} fs={size / 0.96} /> : <GlyphSvg id={id} height={size} title={title} />}
      </span>
    );
  }
  return (
    <span className={className ? `ob-wm ${className}` : "ob-wm"} data-tone={tone} role="img" aria-label="Önvizit" style={{ "--ob-fs": `${size}px`, ...style } as CSSProperties}>
      {live ? <LiveO tone={tone} fs={size} /> : <GlyphSvg id={id} height={size * 0.96} />}
      <span className="ob-wm__rest" aria-hidden="true">
        nvizit
      </span>
    </span>
  );
}

/** The Ö with turning orbs: the body and two tiny dot orbs (phases apart, so they never turn in step). */
function LiveO({ tone, fs }: { tone: OrbTone; fs: number }) {
  return (
    <span className="ob-o" aria-hidden="true">
      <span className="ob-o__dot ob-o__dot--l">
        <BrandOrb size={fs * 0.15} tone={tone} phase={3000} />
      </span>
      <span className="ob-o__dot ob-o__dot--r">
        <BrandOrb size={fs * 0.15} tone={tone} phase={9000} />
      </span>
      <span className="ob-o__body">
        <BrandOrb size={fs * 0.74} tone={tone} />
      </span>
    </span>
  );
}
