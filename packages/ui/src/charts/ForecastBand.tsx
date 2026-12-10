"use client";
import { scaleLinear, scaleTime } from "@visx/scale";
import { Area, LinePath } from "@visx/shape";
import { AxisBottom, AxisLeft } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { curveMonotoneX } from "@visx/curve";
import { ChartFrame, NowMarker, margin, numTick, timeTickFormat, toDate, type ChartBaseProps } from "./ChartFrame";
import { fmtDateTime } from "../format";

export type ForecastActual = { t: Date | string | number; value: number };
export type ForecastPoint = { t: Date | string | number; value: number; lower: number; upper: number };

export type ForecastBandProps = ChartBaseProps & {
  actual: ReadonlyArray<ForecastActual>;
  forecast: ReadonlyArray<ForecastPoint>;
  /** "Şimdi" marker; defaults to the last actual point. */
  now?: Date | string | number;
  unit?: string;
  labels?: { actual: string; forecast: string; interval: string };
};

/** Actual series (solid) continuing into a dashed forecast with its prediction interval. */
export function ForecastBand({ actual, forecast, now, unit, labels = { actual: "Gerçekleşen", forecast: "Tahmin", interval: "Tahmin aralığı" }, ...base }: ForecastBandProps) {
  const a = actual.map((d) => ({ ...d, date: toDate(d.t) })).sort((p, q) => p.date.getTime() - q.date.getTime());
  const f = forecast.map((d) => ({ ...d, date: toDate(d.t) })).sort((p, q) => p.date.getTime() - q.date.getTime());
  const fv = (n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`;
  return (
    <ChartFrame
      {...base}
      isEmpty={a.length === 0 && f.length === 0}
      legend={[
        { label: labels.actual, role: "indigo", shape: "line" },
        { label: labels.forecast, role: "indigo", shape: "dash" },
        { label: labels.interval, role: "indigo", shape: "band" },
      ]}
      table={() => ({
        columns: ["Zaman", labels.actual, labels.forecast, labels.interval],
        rows: [
          ...a.map((d) => [fmtDateTime(d.date), fv(d.value), "—", "—"]),
          ...f.map((d) => [fmtDateTime(d.date), "—", fv(d.value), `${fv(d.lower)} – ${fv(d.upper)}`]),
        ],
      })}
    >
      {(width) => {
        const h = base.height ?? 240;
        const iw = Math.max(10, width - margin.left - margin.right);
        const ih = h - margin.top - margin.bottom;
        const times = [...a, ...f].map((d) => d.date.getTime());
        const t0 = Math.min(...times);
        const t1 = Math.max(...times);
        const x = scaleTime<number>({ domain: [new Date(t0), new Date(t1 === t0 ? t0 + 1 : t1)], range: [0, iw] });
        const vals = [...a.map((d) => d.value), ...f.flatMap((d) => [d.lower, d.upper, d.value])];
        const lo = Math.min(0, ...vals);
        const hi = Math.max(...vals);
        const y = scaleLinear<number>({ domain: [lo, hi === lo ? lo + 1 : hi], range: [ih, 0], nice: true });
        const last = a[a.length - 1];
        const bridge = last ? [{ date: last.date, value: last.value, lower: last.value, upper: last.value }, ...f] : f;
        const nowX = now !== undefined ? x(toDate(now)) : last ? x(last.date) : undefined;
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            <Area data={bridge} x={(d) => x(d.date)} y0={(d) => y(d.lower)} y1={(d) => y(d.upper)} curve={curveMonotoneX} style={{ fill: "var(--c-indigo)", fillOpacity: 0.14 }} />
            <LinePath data={a} x={(d) => x(d.date)} y={(d) => y(d.value)} curve={curveMonotoneX} className="ov-chart__line" style={{ stroke: "var(--c-indigo)" }} />
            <LinePath data={bridge} x={(d) => x(d.date)} y={(d) => y(d.value)} curve={curveMonotoneX} className="ov-chart__line ov-chart__line--dash" style={{ stroke: "var(--c-indigo)" }} />
            <AxisLeft scale={y} numTicks={4} hideAxisLine hideTicks tickFormat={numTick} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 90))} hideTicks tickFormat={timeTickFormat(t1 - t0)} axisClassName="ov-chart__axis" />
            {nowX !== undefined ? <NowMarker x={nowX} top={0} bottom={ih} /> : null}
          </g>
        );
      }}
    </ChartFrame>
  );
}
