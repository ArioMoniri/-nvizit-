"use client";
import { scaleLinear } from "@visx/scale";
import { Bar } from "@visx/shape";
import { AxisBottom, AxisLeft } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { ChartFrame, margin, numTick, type ChartBaseProps } from "./ChartFrame";
import type { ColorRole } from "../tokens";

export type HistogramBin = { x0: number; x1: number; count: number };
export type Percentiles = { p50?: number; p95?: number; p99?: number };

export type HistogramProps = ChartBaseProps & {
  bins: ReadonlyArray<HistogramBin>;
  percentiles?: Percentiles;
  unit?: string;
  role?: ColorRole;
  /** Optional reference value (e.g. the current request); drawn like the "Şimdi" marker. */
  now?: number;
};

const pLabels: Array<[keyof Percentiles, string, string, "line" | "dash" | "dot"]> = [
  ["p50", "p50", "ov-chart__pct--50", "line"],
  ["p95", "p95", "ov-chart__pct--95", "dash"],
  ["p99", "p99", "ov-chart__pct--99", "dot"],
];

/** Distribution with p50 / p95 / p99 reference lines (distinguished by dash pattern and label, not colour). */
export function Histogram({ bins, percentiles = {}, unit, role = "teal", now, ...base }: HistogramProps) {
  const sorted = [...bins].sort((a, b) => a.x0 - b.x0);
  const fv = (n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`;
  const total = sorted.reduce((a, b) => a + b.count, 0);
  return (
    <ChartFrame
      {...base}
      isEmpty={sorted.length === 0 || total === 0}
      legend={[
        { label: "Dağılım", role, shape: "swatch" },
        ...pLabels.filter(([k]) => percentiles[k] !== undefined).map(([k, l, , shape]) => ({ label: `${l} = ${fv(percentiles[k]!)}`, role: "text", shape })),
      ]}
      table={() => ({
        columns: ["Aralık", "Adet"],
        rows: [
          ...sorted.map((b) => [`${fv(b.x0)} – ${fv(b.x1)}`, numTick(b.count)]),
          ...pLabels.filter(([k]) => percentiles[k] !== undefined).map(([k, l]) => [l, fv(percentiles[k]!)]),
        ],
      })}
    >
      {(width) => {
        const h = base.height ?? 240;
        const iw = Math.max(10, width - margin.left - margin.right);
        const ih = h - margin.top - margin.bottom;
        const lo = sorted[0]!.x0;
        const hi = sorted[sorted.length - 1]!.x1;
        const x = scaleLinear<number>({ domain: [lo, hi === lo ? lo + 1 : hi], range: [0, iw] });
        const y = scaleLinear<number>({ domain: [0, Math.max(1, ...sorted.map((b) => b.count))], range: [ih, 0], nice: true });
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            {sorted.map((b) => {
              const bx = x(b.x0);
              const bw = Math.max(1, x(b.x1) - bx - 2);
              return (
                <Bar key={`${b.x0}-${b.x1}`} x={bx + 1} y={y(b.count)} width={bw} height={ih - y(b.count)} rx={3} style={{ fill: `var(--c-${role})`, fillOpacity: 0.8 }}>
                  <title>{`${fv(b.x0)} – ${fv(b.x1)}: ${numTick(b.count)}`}</title>
                </Bar>
              );
            })}
            {pLabels.map(([k, l, cls], i) => {
              const v = percentiles[k];
              if (v === undefined) return null;
              const px = x(v);
              return (
                <g key={k} className={`ov-chart__pct ${cls}`}>
                  <line x1={px} x2={px} y1={0} y2={ih} />
                  <text x={px + 4} y={10 + i * 13} textAnchor="start">
                    {`${l} ${fv(v)}`}
                  </text>
                </g>
              );
            })}
            {now !== undefined ? (
              <g className="ov-chart__now">
                <line x1={x(now)} x2={x(now)} y1={0} y2={ih} />
              </g>
            ) : null}
            <AxisLeft scale={y} numTicks={4} hideAxisLine hideTicks tickFormat={numTick} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 80))} hideTicks tickFormat={(n) => fv(Number(n))} axisClassName="ov-chart__axis" />
          </g>
        );
      }}
    </ChartFrame>
  );
}
