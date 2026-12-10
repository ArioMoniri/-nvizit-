"use client";
import { useRef } from "react";
import { fmtPercent } from "../format";
import { cx } from "../internal/cx";
import { Icon } from "../internal/icons";

export type ProgressHonestProps = {
  /** Completed amount. With `max` omitted this is a ratio 0..1. */
  value: number;
  max?: number;
  /** Accessible name, e.g. "Ön görüşme ilerlemesi". */
  label: string;
  /** Spoken/visible value text; defaults to "%62". */
  valueText?: string;
  variant?: "ring" | "bar";
  size?: number;
  /** Second line under the ring/bar, e.g. "Yaklaşık 3 dakika kaldı". Only state what is known. */
  caption?: string;
  /** Changing this starts a new monotone run (e.g. a new session id). */
  resetKey?: string | number;
  showValue?: boolean;
  className?: string;
};

const clamp01 = (n: number) => (Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : 0);

/**
 * Honest progress: shows only real completion and never moves backwards within a run.
 * If the plan grows (more questions), the ring holds still until real progress passes it.
 */
export function ProgressHonest({ value, max, label, valueText, variant = "ring", size = 56, caption, resetKey, showValue = true, className }: ProgressHonestProps) {
  const ratio = clamp01(max ? value / max : value);
  const high = useRef<{ key: ProgressHonestProps["resetKey"]; v: number }>({ key: resetKey, v: 0 });
  if (high.current.key !== resetKey) high.current = { key: resetKey, v: 0 };
  if (ratio > high.current.v) high.current.v = ratio;
  const shown = high.current.v;
  const done = shown >= 1;
  const text = valueText ?? fmtPercent(shown);

  const common = {
    role: "progressbar" as const,
    "aria-label": label,
    "aria-valuemin": 0,
    "aria-valuemax": 100,
    "aria-valuenow": Math.round(shown * 100),
    "aria-valuetext": text,
  };

  if (variant === "bar") {
    return (
      <div className={cx("ov-progress-bar", done && "is-complete", className)}>
        <div className="ov-progress-bar__head">
          <span className="ov-meta">{label}</span>
          {showValue ? <span className="ov-progress-bar__value">{text}</span> : null}
        </div>
        <div className="ov-progress-bar__track" {...common}>
          <span className="ov-progress-bar__fill" style={{ transform: `scaleX(${shown})` }} />
        </div>
        {caption ? <p className="ov-progress__caption">{caption}</p> : null}
      </div>
    );
  }

  const stroke = Math.max(4, Math.round(size / 9));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return (
    <div className={cx("ov-progress-ring", done && "is-complete", className)}>
      <div className="ov-progress-ring__dial" style={{ width: size, height: size }} {...common}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
          <circle className="ov-progress-ring__track" cx={size / 2} cy={size / 2} r={r} strokeWidth={stroke} fill="none" />
          <circle
            className="ov-progress-ring__fill"
            cx={size / 2}
            cy={size / 2}
            r={r}
            strokeWidth={stroke}
            fill="none"
            strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={c * (1 - shown)}
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        </svg>
        <span className="ov-progress-ring__center" aria-hidden="true">
          {done ? <Icon name="check" size={Math.round(size * 0.4)} className="ov-progress-ring__check" /> : showValue && size >= 48 ? text : null}
        </span>
      </div>
      {caption ? <p className="ov-progress__caption">{caption}</p> : null}
    </div>
  );
}
