"use client";
import { scaleLinear, scaleTime } from "@visx/scale";
import { Area, LinePath } from "@visx/shape";
import { AxisBottom, AxisRight } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { curveMonotoneX } from "@visx/curve";
import { ChartFrame, LineTag, NowMarker, margin, numTick, timeTickFormat, toDate, type ChartBaseProps, type LegendItem } from "./ChartFrame";
import { fmtDateTime } from "../format";
import type { ColorRole } from "../tokens";

export type ForecastActual = { t: Date | string | number; value: number };
export type ForecastPoint = { t: Date | string | number; value: number; lower: number; upper: number; lower80?: number; upper80?: number };
export type ForecastThreshold = {
  value: number;
  /** Name of the line, e.g. "Hedef". The value is appended once (formatted, or `valueLabel`). */
  label: string;
  /** Pre-formatted value, e.g. "%99,5", when the plain number would be wrong for the unit. */
  valueLabel?: string;
  style?: "solid" | "dashed";
  role?: ColorRole | "ink";
};

export type ForecastBandProps = ChartBaseProps & {
  actual: ReadonlyArray<ForecastActual>;
  forecast: ReadonlyArray<ForecastPoint>;
  /** "Şimdi" marker; defaults to the last actual point. The future side is shaded. */
  now?: Date | string | number;
  /** Horizontal reference lines (capacity, safe limit, target). */
  thresholds?: ReadonlyArray<ForecastThreshold>;
  role?: ColorRole;
  unit?: string;
  labels?: { actual: string; forecast: string; interval: string };
  /**
   * The series is a running total (e.g. completed today): it can never fall, so the forecast and
   * its interval are clamped to at least the last actual value and never decrease over time.
   */
  cumulative?: boolean;
};

/** Clamps a cumulative forecast: never below the last actual value, never decreasing. */
export function clampCumulativeForecast<P extends ForecastPoint>(actual: ReadonlyArray<{ value: number }>, forecast: ReadonlyArray<P>): P[] {
  let floor = actual.length ? Math.max(...actual.map((a) => a.value)) : Number.NEGATIVE_INFINITY;
  let lowFloor = floor;
  return forecast.map((p) => {
    const value = Math.max(p.value, floor);
    const lower = Math.max(p.lower, lowFloor);
    floor = value;
    lowFloor = lower;
    const out: P = { ...p, value, lower: Math.min(lower, value), upper: Math.max(p.upper, value) };
    if (p.lower80 !== undefined) out.lower80 = Math.min(Math.max(p.lower80, out.lower), value);
    if (p.upper80 !== undefined) out.upper80 = Math.max(p.upper80, value);
    return out;
  });
}

/** Actual series (solid) continuing into a dotted forecast with its prediction interval (outer = upper/lower, inner = 80 %). */
export function ForecastBand({
  actual,
  forecast,
  now,
  thresholds = [],
  role = "indigo",
  unit,
  labels = { actual: "Gerçekleşen", forecast: "Tahmin", interval: "Güven aralığı" },
  cumulative = false,
  ...base
}: ForecastBandProps) {
  const a = actual.map((d) => ({ ...d, date: toDate(d.t) })).sort((p, q) => p.date.getTime() - q.date.getTime());
  const fSorted = forecast.map((d) => ({ ...d, date: toDate(d.t) })).sort((p, q) => p.date.getTime() - q.date.getTime());
  const f = cumulative ? clampCumulativeForecast(a, fSorted) : fSorted;
  const fv = (n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`;
  const legend: LegendItem[] = [
    { label: labels.actual, role, shape: "line" },
    { label: labels.forecast, role, shape: "dot" },
    { label: labels.interval, role, shape: "band" },
    ...thresholds.map((t) => ({ label: `${t.label} ${t.valueLabel ?? fv(t.value)}`, role: t.role ?? "text", shape: t.style === "dashed" ? ("dash" as const) : ("line" as const) })),
  ];
  return (
    <ChartFrame
      {...base}
      isEmpty={a.length === 0 && f.length === 0}
      legend={legend}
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
        const vals = [...a.map((d) => d.value), ...f.flatMap((d) => [d.lower, d.upper, d.value]), ...thresholds.map((t) => t.value)];
        const lo = Math.min(...vals);
        const hi = Math.max(...vals);
        const pad = (hi - lo) * 0.08 || 1;
        const y = scaleLinear<number>({ domain: [lo - pad, hi + pad], range: [ih, 0], nice: true });
        const last = a[a.length - 1];
        const bridge = last ? [{ date: last.date, value: last.value, lower: last.value, upper: last.value, lower80: last.value, upper80: last.value }, ...f] : f;
        const nowX = now !== undefined ? x(toDate(now)) : last ? x(last.date) : undefined;
        const has80 = f.some((d) => d.lower80 !== undefined && d.upper80 !== undefined);
        const solid = `var(--c-${role})`;
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            {nowX !== undefined ? <NowMarker x={nowX} top={0} bottom={ih} label="Şimdi · tahmin →" shadeAfter={iw} /> : null}
            <Area data={bridge} x={(d) => x(d.date)} y0={(d) => y(d.lower)} y1={(d) => y(d.upper)} curve={curveMonotoneX} style={{ fill: solid, fillOpacity: 0.12 }} />
            {has80 ? (
              <Area data={bridge} x={(d) => x(d.date)} y0={(d) => y(d.lower80 ?? d.value)} y1={(d) => y(d.upper80 ?? d.value)} curve={curveMonotoneX} style={{ fill: solid, fillOpacity: 0.16 }} />
            ) : null}
            {thresholds.map((t) => (
              <g key={t.label} className="ov-chart__threshold" style={{ ["--th" as string]: t.role && t.role !== "ink" ? `var(--c-${t.role})` : "var(--c-text)" }}>
                <line x1={0} x2={iw} y1={y(t.value)} y2={y(t.value)} strokeDasharray={t.style === "dashed" ? "4 4" : undefined} />
                <text x={4} y={y(t.value) - 5}>{`${t.label} ${t.valueLabel ?? numTick(t.value)}`}</text>
              </g>
            ))}
            <LinePath data={a} x={(d) => x(d.date)} y={(d) => y(d.value)} curve={curveMonotoneX} className="ov-chart__line" style={{ stroke: solid }} />
            <LinePath data={bridge} x={(d) => x(d.date)} y={(d) => y(d.value)} curve={curveMonotoneX} className="ov-chart__line ov-chart__line--dot" style={{ stroke: solid }} />
            {last ? <circle cx={x(last.date)} cy={y(last.value)} r={4.5} className="ov-chart__point" style={{ fill: solid }} /> : null}
            {f.length ? <LineTag x={x(f[f.length - 1]!.date)} y={y(f[f.length - 1]!.value) - 14} label={`${labels.forecast} ${numTick(f[f.length - 1]!.value)}`} variant="soft" anchor="end" /> : null}
            <AxisRight scale={y} left={iw} numTicks={4} hideAxisLine hideTicks tickFormat={numTick} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 90))} hideTicks hideAxisLine tickFormat={timeTickFormat(t1 - t0)} axisClassName="ov-chart__axis" />
          </g>
        );
      }}
    </ChartFrame>
  );
}
