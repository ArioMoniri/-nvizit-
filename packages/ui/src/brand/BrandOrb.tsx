"use client";
import type { CSSProperties } from "react";
import { useOrbMotion } from "./frameGuard";

export type OrbTone = "light" | "dark";

export type BrandOrbProps = {
  /** Diameter in px. Under 90 px the membrane and the glow drop; at 24 px and under it is the body and rim only. */
  size: number;
  tone?: OrbTone;
  /** Hold still whatever the motion setting (a printed or icon use). */
  still?: boolean;
  /** Where in the 24 s loop it starts (ms), so two orbs side by side never turn in step. */
  phase?: number;
  className?: string;
  style?: CSSProperties;
};

/** The size tier of an orb of `size` px. */
export function orbTier(size: number): "full" | "small" | "tiny" {
  return size <= 24 ? "tiny" : size < 90 ? "small" : "full";
}

/**
 * The animated Önvizit orb (owner decision 156): an iridescent pearl built from CSS gradients only (no
 * WebGL, no `filter: blur`). Two uneven bodies turn against each other so the outline wobbles; only
 * `transform: rotate` animates, so it runs on the compositor. Still under reduced motion and when the frame
 * guard found the screen slow. Decorative: always aria-hidden.
 */
export function BrandOrb({ size, tone = "light", still, phase, className, style }: BrandOrbProps) {
  const motion = useOrbMotion();
  const delay = phase ? { animationDelay: `-${Math.round(phase)}ms` } : undefined;
  return (
    <span
      className={className ? `ob-orb ${className}` : "ob-orb"}
      data-tier={orbTier(size)}
      data-tone={tone}
      data-still={still || motion === "still" ? "" : undefined}
      style={{ "--ob-size": `${size}px`, ...style } as CSSProperties}
      aria-hidden="true"
    >
      <i className="ob-orb__glow" />
      <i className="ob-orb__a" style={delay} />
      <i className="ob-orb__b" style={delay} />
      <i className="ob-orb__c" style={delay} />
      <i className="ob-orb__gloss" />
    </span>
  );
}
