import { scaleLinear } from "@visx/scale";
import { LinePath, AreaClosed } from "@visx/shape";
import { curveMonotoneX } from "@visx/curve";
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
  className?: string;
};

/**
 * Word-sized trend line. Fixed-size SVG (no table toggle: it always sits next to the figure it
 * summarises, and the aria-label carries the trend). Renders a flat dash when there is no data.
 */
export function Sparkline({ data, ariaLabel, width = 120, height = 32, role = "blue", area = true, className }: SparklineProps) {
  const pts = data.filter((n) => Number.isFinite(n));
  const pad = 3;
  if (pts.length < 2) {
    return (
      <svg width={width} height={height} role="img" aria-label={`${ariaLabel}: veri yok`} className={className}>
        <line x1={pad} x2={width - pad} y1={height / 2} y2={height / 2} className="ov-spark__empty" />
      </svg>
    );
  }
  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const x = scaleLinear<number>({ domain: [0, pts.length - 1], range: [pad, width - pad] });
  const y = scaleLinear<number>({ domain: min === max ? [min - 1, max + 1] : [min, max], range: [height - pad, pad] });
  const stroke = `var(--c-${role})`;
  const lastX = x(pts.length - 1);
  const lastY = y(pts[pts.length - 1]!);
  return (
    <svg width={width} height={height} role="img" aria-label={ariaLabel} className={className} style={{ overflow: "visible" }}>
      {area ? (
        <AreaClosed<number>
          data={pts}
          x={(_, i) => x(i)}
          y={(d) => y(d)}
          yScale={y}
          curve={curveMonotoneX}
          style={{ fill: stroke, fillOpacity: 0.12 }}
        />
      ) : null}
      <LinePath<number> data={pts} x={(_, i) => x(i)} y={(d) => y(d)} curve={curveMonotoneX} style={{ stroke, strokeWidth: 2, fill: "none" }} strokeLinecap="round" />
      <circle cx={lastX} cy={lastY} r={3} style={{ fill: stroke }} />
    </svg>
  );
}
