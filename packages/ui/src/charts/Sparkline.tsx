import type { ColorRole } from "../tokens";

export type SparklineProps = {
  data: ReadonlyArray<number>;
  /** Spoken summary, e.g. "Son 7 gün: 31'den 42'ye yükseldi". */
  ariaLabel: string;
  width?: number;
  height?: number;
  role?: ColorRole;
  /** Fill the area under the line. */
  area?: boolean;
  /** `bars`: tiny column chart, last bar in full colour (KPI cards). */
  variant?: "line" | "bars";
  className?: string;
};

/** Monotone cubic (Fritsch–Carlson) path through points; no overshoot, so a trend never shows a fake peak. */
function monotonePath(xs: number[], ys: number[]): string {
  const n = xs.length;
  if (n < 2) return "";
  const d: number[] = [];
  const s: number[] = [];
  for (let i = 0; i < n - 1; i++) s.push((ys[i + 1]! - ys[i]!) / (xs[i + 1]! - xs[i]! || 1));
  d.push(s[0]!);
  for (let i = 1; i < n - 1; i++) d.push(s[i - 1]! * s[i]! <= 0 ? 0 : (s[i - 1]! + s[i]!) / 2);
  d.push(s[n - 2]!);
  for (let i = 0; i < n - 1; i++) {
    if (s[i] === 0) {
      d[i] = 0;
      d[i + 1] = 0;
      continue;
    }
    const a = d[i]! / s[i]!;
    const b = d[i + 1]! / s[i]!;
    const h = a * a + b * b;
    if (h > 9) {
      const t = 3 / Math.sqrt(h);
      d[i] = t * a * s[i]!;
      d[i + 1] = t * b * s[i]!;
    }
  }
  let p = `M${xs[0]},${ys[0]}`;
  for (let i = 0; i < n - 1; i++) {
    const dx = (xs[i + 1]! - xs[i]!) / 3;
    p += ` C${xs[i]! + dx},${ys[i]! + d[i]! * dx} ${xs[i + 1]! - dx},${ys[i + 1]! - d[i + 1]! * dx} ${xs[i + 1]},${ys[i + 1]}`;
  }
  return p;
}

/**
 * Word-sized trend line. Dependency-free SVG (no visx) so KPI cards stay light. No table toggle:
 * it always sits next to the figure it summarises and the aria-label carries the trend.
 */
export function Sparkline({ data, ariaLabel, width = 120, height = 32, role = "blue", area = true, variant = "line", className }: SparklineProps) {
  const pts = data.filter((n) => Number.isFinite(n));
  const pad = 3;
  if (pts.length < 2) {
    return (
      <svg width={width} height={height} role="img" aria-label={`${ariaLabel}: veri yok`} className={className}>
        <line x1={pad} x2={width - pad} y1={height / 2} y2={height / 2} className="ov-spark__empty" />
      </svg>
    );
  }
  if (variant === "bars") {
    const max = Math.max(...pts, 0);
    const n = pts.length;
    const gap = 2;
    const bw = Math.max(2, (width - gap * (n - 1)) / n);
    return (
      <svg width={width} height={height} role="img" aria-label={ariaLabel} className={className}>
        {pts.map((v, i) => {
          const h = max > 0 ? Math.max(3, (v / max) * height) : 3;
          const last = i === n - 1;
          return (
            <rect
              key={i}
              x={i * (bw + gap)}
              y={height - h}
              width={bw}
              height={h}
              rx={Math.min(2, bw / 2)}
              style={{ fill: last ? `var(--c-${role})` : "var(--c-text-3)", fillOpacity: last ? 1 : 0.22 }}
            />
          );
        })}
      </svg>
    );
  }
  let min = Math.min(...pts);
  let max = Math.max(...pts);
  if (min === max) {
    min -= 1;
    max += 1;
  }
  const xs = pts.map((_, i) => pad + (i / (pts.length - 1)) * (width - 2 * pad));
  const ys = pts.map((v) => height - pad - ((v - min) / (max - min)) * (height - 2 * pad));
  const line = monotonePath(xs, ys);
  const stroke = `var(--c-${role})`;
  return (
    <svg width={width} height={height} role="img" aria-label={ariaLabel} className={className} style={{ overflow: "visible" }}>
      {area ? <path d={`${line} L${xs[xs.length - 1]},${height - pad} L${xs[0]},${height - pad} Z`} style={{ fill: stroke, fillOpacity: 0.12 }} /> : null}
      <path d={line} style={{ stroke, strokeWidth: 2, fill: "none", strokeLinecap: "round" }} />
      <circle cx={xs[xs.length - 1]} cy={ys[ys.length - 1]} r={3} style={{ fill: stroke }} />
    </svg>
  );
}
