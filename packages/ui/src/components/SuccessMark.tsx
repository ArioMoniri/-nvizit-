"use client";
import { cx } from "../internal/cx";

export type SuccessMarkProps = {
  label: string;
  size?: number;
  /** Show the label next to the mark. */
  showLabel?: boolean;
  className?: string;
};

/**
 * Calm completion moment: ring draws, check strokes in, a soft green glow blooms once.
 * Used for summary approval and signature completion. Static under reduced motion.
 */
export function SuccessMark({ label, size = 72, showLabel = true, className }: SuccessMarkProps) {
  return (
    <div className={cx("ov-success", className)} role="status">
      <svg width={size} height={size} viewBox="0 0 52 52" aria-hidden="true" className="ov-success__svg">
        <circle className="ov-success__glow" cx="26" cy="26" r="24" />
        <circle className="ov-success__ring" cx="26" cy="26" r="23" fill="none" strokeWidth="3" />
        <path className="ov-success__check" d="M15 27l7 7 15-16" fill="none" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className={cx("ov-success__label", !showLabel && "ov-sr-only")}>{label}</span>
    </div>
  );
}
