"use client";
import { scaleLinear, scaleTime } from "@visx/scale";
import { AreaStack } from "@visx/shape";
import { AxisBottom, AxisLeft } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { curveMonotoneX } from "@visx/curve";
import { ChartFrame, NowMarker, margin, numTick, seriesRoles, timeTickFormat, toDate, type ChartBaseProps } from "./ChartFrame";
import { fmtDateTime } from "../format";
import type { ColorRole } from "../tokens";

export type StackSeries = { key: string; label: string; role?: ColorRole };
export type StackDatum = { t: Date | string | number; values: Readonly<Record<string, number>> };

export type StackedAreaProps = ChartBaseProps & {
  data: ReadonlyArray<StackDatum>;
  series: ReadonlyArray<StackSeries>;
  now?: Date | string | number;
  unit?: string;
};

/** Composition over time. Series colours follow roles (never RED); each band is also labelled in the legend and table. */
export function StackedArea({ data, series, now, unit, ...base }: StackedAreaProps) {
  const rows = data.map((d) => ({ date: toDate(d.t), ...Object.fromEntries(series.map((s) => [s.key, d.values[s.key] ?? 0])) })) as Array<{ date: Date } & Record<string, number>>;
  rows.sort((p, q) => p.date.getTime() - q.date.getTime());
  const roleOf = (i: number) => series[i]?.role ?? seriesRoles[i % seriesRoles.length]!;
  const fv = (n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`;
  return (
    <ChartFrame
      {...base}
      isEmpty={rows.length === 0 || series.length === 0}
      legend={series.map((s, i) => ({ label: s.label, role: roleOf(i), shape: "swatch" as const }))}
      table={() => ({
        columns: ["Zaman", ...series.map((s) => s.label), "Toplam"],
        rows: rows.map((r) => [fmtDateTime(r.date), ...series.map((s) => fv(r[s.key] ?? 0)), fv(series.reduce((acc, s) => acc + (r[s.key] ?? 0), 0))]),
      })}
    >
      {(width) => {
        const h = base.height ?? 240;
        const iw = Math.max(10, width - margin.left - margin.right);
        const ih = h - margin.top - margin.bottom;
        const t0 = rows[0]!.date.getTime();
        const t1 = rows[rows.length - 1]!.date.getTime();
        const x = scaleTime<number>({ domain: [new Date(t0), new Date(t1 === t0 ? t0 + 1 : t1)], range: [0, iw] });
        const totals = rows.map((r) => series.reduce((acc, s) => acc + (r[s.key] ?? 0), 0));
        const y = scaleLinear<number>({ domain: [0, Math.max(1, ...totals)], range: [ih, 0], nice: true });
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            <AreaStack
              keys={series.map((s) => s.key)}
              data={rows}
              x={(d) => x(d.data.date)}
              y0={(d) => y(d[0])}
              y1={(d) => y(d[1])}
              curve={curveMonotoneX}
            >
              {({ stacks, path }) =>
                stacks.map((stack, i) => (
                  <path
                    key={String(stack.key)}
                    d={path(stack) ?? ""}
                    style={{ fill: `var(--c-${roleOf(i)})`, fillOpacity: 0.78, stroke: "var(--c-surface)", strokeWidth: 1 }}
                  />
                ))
              }
            </AreaStack>
            <AxisLeft scale={y} numTicks={4} hideAxisLine hideTicks tickFormat={numTick} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 90))} hideTicks tickFormat={timeTickFormat(t1 - t0)} axisClassName="ov-chart__axis" />
            {now !== undefined ? <NowMarker x={x(toDate(now))} top={0} bottom={ih} /> : null}
          </g>
        );
      }}
    </ChartFrame>
  );
}
