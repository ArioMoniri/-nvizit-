"use client";
import { scaleLinear } from "@visx/scale";
import { AxisBottom } from "@visx/axis";
import { ChartFrame, LineTag, margin, numTick, type ChartBaseProps } from "./ChartFrame";
import type { ColorRole } from "../tokens";

export type HistogramBin = { x0: number; x1: number; count: number };
export type Percentiles = { p50?: number; p95?: number; p99?: number };

export type HistogramProps = ChartBaseProps & {
  bins: ReadonlyArray<HistogramBin>;
  percentiles?: Percentiles;
  unit?: string;
  /** Custom tick/tag formatter (e.g. durations as "3:40"). */
  formatValue?: (n: number) => string;
  role?: ColorRole;
  /** Optional reference value (e.g. the current request). */
  now?: number;
};

const pDefs: Array<{ key: keyof Percentiles; cls: string; shape: "line" | "dash" | "dot"; tag: "ink" | "soft" }> = [
  { key: "p50", cls: "ov-chart__pct--50", shape: "line", tag: "ink" },
  { key: "p95", cls: "ov-chart__pct--95", shape: "dash", tag: "soft" },
  { key: "p99", cls: "ov-chart__pct--99", shape: "dot", tag: "soft" },
];

/**
 * Distribution with p50 / p95 / p99 reference lines. Lines differ by dash pattern and carry text tags,
 * so they never rely on colour. Bars in the tail beyond p95 are drawn lighter.
 */
export function Histogram({ bins, percentiles = {}, unit, formatValue, role = "green", now, ...base }: HistogramProps) {
  const sorted = [...bins].sort((a, b) => a.x0 - b.x0);
  const fv = formatValue ?? ((n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`);
  const total = sorted.reduce((a, b) => a + b.count, 0);
  const present = pDefs.filter((p) => percentiles[p.key] !== undefined);
  return (
    <ChartFrame
      {...base}
      isEmpty={sorted.length === 0 || total === 0}
      legend={[{ label: "Dağılım", role, shape: "swatch" }, ...present.map((p) => ({ label: `${p.key} = ${fv(percentiles[p.key]!)}`, role: "text", shape: p.shape }))]}
      table={() => ({
        columns: ["Aralık", "Adet"],
        rows: [...sorted.map((b) => [`${fv(b.x0)} – ${fv(b.x1)}`, numTick(b.count)]), ...present.map((p) => [p.key, fv(percentiles[p.key]!)])],
      })}
    >
      {(width) => {
        const h = base.height ?? 240;
        const m = { ...margin, right: 8, left: 8 };
        const iw = Math.max(10, width - m.left - m.right);
        const ih = h - m.top - m.bottom;
        const lo = sorted[0]!.x0;
        const hi = sorted[sorted.length - 1]!.x1;
        const x = scaleLinear<number>({ domain: [lo, hi === lo ? lo + 1 : hi], range: [0, iw] });
        const y = scaleLinear<number>({ domain: [0, Math.max(1, ...sorted.map((b) => b.count))], range: [ih, 8] });
        const tail = percentiles.p95;
        return (
          <g transform={`translate(${m.left},${m.top})`}>
            {sorted.map((b) => {
              const bx = x(b.x0);
              const bw = Math.max(1, x(b.x1) - bx - 3);
              const inTail = tail !== undefined && b.x0 >= tail;
              return (
                <rect
                  key={`${b.x0}-${b.x1}`}
                  x={bx + 1.5}
                  y={y(b.count)}
                  width={bw}
                  height={ih - y(b.count)}
                  rx={2}
                  style={{ fill: inTail ? "var(--c-text-3)" : `var(--c-${role})`, fillOpacity: inTail ? 0.3 : 1 }}
                >
                  <title>{`${fv(b.x0)} – ${fv(b.x1)}: ${numTick(b.count)}`}</title>
                </rect>
              );
            })}
            <line x1={0} x2={iw} y1={ih} y2={ih} className="ov-chart__baseline" />
            {present.map((p, i) => {
              const v = percentiles[p.key]!;
              const px = x(v);
              const tagY = 4 + i * 22;
              return (
                <g key={p.key} className={`ov-chart__pct ${p.cls}`}>
                  <line x1={px} x2={px} y1={tagY} y2={ih} />
                  <LineTag x={px} y={tagY} label={`${p.key} ${fv(v)}`} variant={p.tag} anchor={px > iw - 70 ? "end" : "middle"} />
                </g>
              );
            })}
            {now !== undefined ? (
              <g className="ov-chart__now">
                <line x1={x(now)} x2={x(now)} y1={0} y2={ih} />
              </g>
            ) : null}
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 80))} hideTicks hideAxisLine tickFormat={(n) => fv(Number(n))} axisClassName="ov-chart__axis" />
          </g>
        );
      }}
    </ChartFrame>
  );
}
