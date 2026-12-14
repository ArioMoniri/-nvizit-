"use client";
import { useState, type MouseEvent } from "react";
import { scaleLinear, scaleTime } from "@visx/scale";
import { AreaClosed, LinePath } from "@visx/shape";
import { AxisBottom, AxisRight } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { curveMonotoneX } from "@visx/curve";
import { ChartFrame, NowMarker, margin, numTick, seriesRoles, timeTickFormat, toDate, uniqueTimeTicks, type ChartBaseProps } from "./ChartFrame";
import { fmtDateTime } from "../format";
import type { ColorRole } from "../tokens";

export type TimeSeriesPoint = { t: Date | string | number; value: number | null };
export type TimeSeriesLine = { key: string; label: string; role?: ColorRole; points: ReadonlyArray<TimeSeriesPoint> };

export type TimeSeriesProps = ChartBaseProps & {
  series: ReadonlyArray<TimeSeriesLine>;
  /** Fill under each line (Grafana-style area). */
  area?: boolean;
  now?: Date | string | number;
  /** Unit appended to values in the axis-free places (tooltip, table): "ms", "oturum". */
  unit?: string;
  /** Overrides value formatting (e.g. percentages). Used in the tooltip, table and right axis. */
  formatValue?: (v: number) => string;
  /** Y axis starts at zero unless the data goes below it. */
  yMax?: number;
};

type Row = { date: Date; values: Record<string, number | null> };

/**
 * Line / area chart for operational time series (latency percentiles, error rate, sessions).
 * Gaps (null) break the line instead of being drawn as zero. Hovering shows a crosshair and a tooltip
 * with every series' value at that time; the table view carries the same numbers for keyboard and
 * screen-reader users.
 */
export function TimeSeries({ series, area = false, now, unit, formatValue, yMax, ...base }: TimeSeriesProps) {
  const [hover, setHover] = useState<number | null>(null);
  const byTime = new Map<number, Row>();
  for (const s of series) {
    for (const p of s.points) {
      const date = toDate(p.t);
      const k = date.getTime();
      const row = byTime.get(k) ?? { date, values: {} };
      row.values[s.key] = p.value === null || !Number.isFinite(p.value) ? null : p.value;
      byTime.set(k, row);
    }
  }
  const rows = [...byTime.values()].sort((a, b) => a.date.getTime() - b.date.getTime());
  const roleOf = (i: number) => series[i]?.role ?? seriesRoles[i % seriesRoles.length]!;
  const fv = (n: number) => (formatValue ? formatValue(n) : `${numTick(n)}${unit ? ` ${unit}` : ""}`);
  const cell = (v: number | null | undefined) => (v === null || v === undefined ? "—" : fv(v));
  const hasValue = rows.some((r) => Object.values(r.values).some((v) => v !== null));
  return (
    <ChartFrame
      {...base}
      isEmpty={!hasValue || series.length === 0}
      legend={series.map((s, i) => ({ label: s.label, role: roleOf(i), shape: area ? ("swatch" as const) : ("line" as const) }))}
      table={() => ({
        columns: ["Zaman", ...series.map((s) => s.label)],
        rows: rows.map((r) => [fmtDateTime(r.date), ...series.map((s) => cell(r.values[s.key]))]),
      })}
    >
      {(width) => {
        const h = base.height ?? 240;
        const iw = Math.max(10, width - margin.left - margin.right);
        const ih = h - margin.top - margin.bottom;
        const t0 = rows[0]!.date.getTime();
        const t1 = rows[rows.length - 1]!.date.getTime();
        const x = scaleTime<number>({ domain: [new Date(t0), new Date(t1 === t0 ? t0 + 1 : t1)], range: [0, iw] });
        const all = rows.flatMap((r) => Object.values(r.values).filter((v): v is number => v !== null));
        const lo = Math.min(0, ...all);
        const hi = Math.max(yMax ?? 0, ...all, lo + 1e-9);
        const y = scaleLinear<number>({ domain: [lo, hi === lo ? lo + 1 : hi], range: [ih, 0], nice: true });
        const tickFmt = timeTickFormat(t1 - t0);
        const ticks = uniqueTimeTicks(x, Math.max(2, Math.floor(iw / 90)), tickFmt);
        const onMove = (e: MouseEvent<SVGRectElement>) => {
          const box = e.currentTarget.getBoundingClientRect();
          const px = Math.min(iw, Math.max(0, e.clientX - box.left));
          const t = x.invert(px).getTime();
          let best = 0;
          for (let i = 1; i < rows.length; i++) {
            if (Math.abs(rows[i]!.date.getTime() - t) < Math.abs(rows[best]!.date.getTime() - t)) best = i;
          }
          setHover(best);
        };
        const hr = hover === null ? null : rows[Math.min(hover, rows.length - 1)]!;
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            {series.map((s, i) => {
              const pts = rows.map((r) => ({ date: r.date, value: r.values[s.key] ?? null }));
              const defined = (d: { value: number | null }) => d.value !== null;
              const style = { stroke: `var(--c-${roleOf(i)})` };
              return (
                <g key={s.key}>
                  {area ? (
                    <AreaClosed
                      data={pts}
                      x={(d) => x(d.date)}
                      y={(d) => y(d.value ?? 0)}
                      yScale={y}
                      defined={defined}
                      curve={curveMonotoneX}
                      className="ov-chart__area"
                      style={{ fill: `var(--c-${roleOf(i)})`, fillOpacity: 0.14 }}
                    />
                  ) : null}
                  <LinePath data={pts} x={(d) => x(d.date)} y={(d) => y(d.value ?? 0)} defined={defined} curve={curveMonotoneX} className="ov-chart__line" style={style} />
                </g>
              );
            })}
            <AxisRight scale={y} left={iw} numTicks={4} hideAxisLine hideTicks tickFormat={(n) => (formatValue ? formatValue(n.valueOf()) : numTick(n))} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} tickValues={ticks} hideTicks hideAxisLine tickFormat={tickFmt} axisClassName="ov-chart__axis" />
            {now !== undefined ? <NowMarker x={x(toDate(now))} top={0} bottom={ih} /> : null}
            {hr ? <HoverTip x={x(hr.date)} ih={ih} iw={iw} title={fmtDateTime(hr.date)} lines={series.map((s, i) => ({ label: s.label, role: roleOf(i), value: cell(hr.values[s.key]), y: hr.values[s.key] == null ? null : y(hr.values[s.key]!) }))} /> : null}
            <rect className="ov-chart__hover" x={0} y={0} width={iw} height={ih} fill="transparent" onMouseMove={onMove} onMouseLeave={() => setHover(null)} />
          </g>
        );
      }}
    </ChartFrame>
  );
}

function HoverTip({ x, ih, iw, title, lines }: { x: number; ih: number; iw: number; title: string; lines: Array<{ label: string; role: string; value: string; y: number | null }> }) {
  const longest = Math.max(title.length, ...lines.map((l) => l.label.length + l.value.length + 2));
  const w = longest * 6.4 + 24;
  const h = 22 + lines.length * 16;
  const left = x + 10 + w > iw ? x - 10 - w : x + 10;
  return (
    <g className="ov-chart__tip-layer" pointerEvents="none">
      <line className="ov-chart__crosshair" x1={x} x2={x} y1={0} y2={ih} />
      {lines.map((l) => (l.y === null ? null : <circle key={l.label} cx={x} cy={l.y} r={3.5} className="ov-chart__point" style={{ fill: `var(--c-${l.role})` }} />))}
      <g className="ov-chart__tip" transform={`translate(${left},4)`}>
        <rect width={w} height={h} rx={6} />
        <text x={10} y={15} className="ov-chart__tip-title">
          {title}
        </text>
        {lines.map((l, i) => (
          <g key={l.label} transform={`translate(10,${30 + i * 16})`}>
            <rect y={-7} width={8} height={8} rx={2} style={{ fill: `var(--c-${l.role})` }} />
            <text x={14}>{`${l.label}: ${l.value}`}</text>
          </g>
        ))}
      </g>
    </g>
  );
}
