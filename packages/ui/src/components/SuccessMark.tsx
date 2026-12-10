"use client";
import type { CSSProperties } from "react";
import { cx } from "../internal/cx";

export type SuccessMarkProps = {
  label: string;
  size?: number;
  /** Show the label next to the mark. */
  showLabel?: boolean;
  className?: string;
};

const BURST = [0, 1, 2, 3, 4, 5, 6, 7];

/**
 * Calm completion moment: ring draws, check strokes in, a soft green glow blooms once and eight small
 * dots drift out and fade (a soft burst, never confetti). Static under reduced motion (no dots).
 * Draw-on and burst after honestui "Success Check" on 21st.dev (MIT); CSS-only re-implementation.
 */
export function SuccessMark({ label, size = 72, showLabel = true, className }: SuccessMarkProps) {
  return (
    <div className={cx("ov-success", className)} role="status">
      <svg width={size} height={size} viewBox="0 0 52 52" aria-hidden="true" className="ov-success__svg">
        <circle className="ov-success__glow" cx="26" cy="26" r="24" />
        <g className="ov-success__burst">
          {BURST.map((i) => (
            <circle key={i} cx="26" cy="26" r="1.8" style={{ "--i": i } as CSSProperties} />
          ))}
        </g>
        <circle className="ov-success__ring" cx="26" cy="26" r="23" fill="none" strokeWidth="3" />
        <path className="ov-success__check" d="M15 27l7 7 15-16" fill="none" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className={cx("ov-success__label", !showLabel && "ov-sr-only")}>{label}</span>
    </div>
  );
}
