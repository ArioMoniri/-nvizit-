import type { ReactNode } from "react";
import { SECTIONS, type Section } from "@/lib/journey";

export interface ProgressRingProps {
  fill: Record<Section, number>;
  /** Overall 0..1, exposed to assistive tech. */
  value: number;
  label: string;
  valueText: string;
  size?: number;
  children?: ReactNode;
}

const GAP = 0.035; // fraction of the circle left empty between sections

/**
 * Segmented journey ring (Anlatım · Sorular · Özet), Oura-style. Each section fills with a CSS
 * transition; a completed section gets a soft glow once. The assistant presence sits inside.
 */
export function ProgressRing({ fill, value, label, valueText, size = 132, children }: ProgressRingProps) {
  const stroke = 8;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const seg = c / SECTIONS.length;
  const len = seg - c * GAP;
  return (
    <div
      className="pw-ring"
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(value * 100)}
      aria-valuetext={valueText}
      style={{ width: size, height: size }}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" className="pw-ring__svg">
        {SECTIONS.map((s, i) => {
          const f = Math.min(1, Math.max(0, fill[s]));
          const offset = -(i * seg + (c * GAP) / 2);
          return (
            <g key={s} data-section={s} className={f >= 1 ? "pw-ring__seg is-done" : "pw-ring__seg"}>
              <circle className="pw-ring__track" cx={size / 2} cy={size / 2} r={r} strokeWidth={stroke} strokeDasharray={`${len} ${c}`} strokeDashoffset={offset} />
              <circle
                className="pw-ring__fill"
                cx={size / 2}
                cy={size / 2}
                r={r}
                strokeWidth={stroke}
                style={{ strokeDasharray: `${len * f} ${c}`, opacity: f > 0 ? 1 : 0 }}
                strokeDashoffset={offset}
              />
            </g>
          );
        })}
      </svg>
      <div className="pw-ring__inner" aria-hidden="true">
        {children}
      </div>
    </div>
  );
}
