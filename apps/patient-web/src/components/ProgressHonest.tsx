"use client";
import { useRef } from "react";

export type ProgressHonestProps = {
  fraction: number;
  label: string;
  detail?: string;
};

/** Monotone progress: never renders a smaller value than it has shown before. */
export function ProgressHonest({ fraction, label, detail }: ProgressHonestProps) {
  const max = useRef(0);
  const f = Math.max(max.current, Math.max(0, Math.min(1, fraction)));
  max.current = f;
  const pct = Math.round(f * 100);
  return (
    <div className="pw-progress">
      <div className="pw-progress__text">
        <span>{label}</span>
        {detail ? <span className="pw-progress__detail">{detail}</span> : null}
      </div>
      <div className="pw-progress__track" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-valuetext={detail ? `${label}. ${detail}` : label}>
        <span className="pw-progress__fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
