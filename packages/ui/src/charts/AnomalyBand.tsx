"use client";
import { scaleLinear, scaleTime } from "@visx/scale";
import { Area, LinePath } from "@visx/shape";
import { AxisBottom, AxisRight } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { curveMonotoneX } from "@visx/curve";
import { ChartFrame, EventMarker, NowMarker, margin, numTick, timeTickFormat, toDate, type ChartBaseProps } from "./ChartFrame";
import { fmtDateTime } from "../format";
import type { ColorRole } from "../tokens";

export type AnomalyPoint = { t: Date | string | number; value: number; lower: number; upper: number };
export type ChartEvent = { t: Date | string | number; label: string; role?: ColorRole };

export type AnomalyBandProps = ChartBaseProps & {
  data: ReadonlyArray<AnomalyPoint>;
  /** Draws the "Şimdi" marker at this time. */
  now?: Date | string | number;
  /** Labelled vertical markers (deploys, shift changes, incidents). */
  events?: ReadonlyArray<ChartEvent>;
  /** Colour of the observed series. Out-of-band points are always RED (they are alarms). */
  role?: ColorRole;
  unit?: string;
  formatValue?: (n: number) => string;
  labels?: { value: string; band: string; anomaly: string };
};

/** Observed series inside its expected band (neutral grey); out-of-band points get a red ringed dot and a shaded window. */
export function AnomalyBand({ data, now, events = [], role = "orange", unit, formatValue, labels = { value: "Gerçekleşen", band: "Beklenen bant", anomaly: "Anomali" }, ...base }: AnomalyBandProps) {
  const rows = data.map((d) => ({ ...d, date: toDate(d.t) })).sort((a, b) => a.date.getTime() - b.date.getTime());
  const fv = formatValue ?? ((n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`);
  const outside = (d: AnomalyPoint) => d.value < d.lower || d.value > d.upper;
  return (
    <ChartFrame
      {...base}
      isEmpty={rows.length === 0}
      legend={[
        { label: labels.value, role, shape: "line" },
        { label: labels.band, role: "neutral", shape: "band" },
        { label: labels.anomaly, role: "red", shape: "marker" },
      ]}
      table={() => ({
        columns: ["Zaman", labels.value, labels.band, "Durum"],
        rows: rows.map((d) => [fmtDateTime(d.date), fv(d.value), `${fv(d.lower)} – ${fv(d.upper)}`, outside(d) ? labels.anomaly : "Bant içinde"]),
      })}
    >
      {(width) => {
        const h = base.height ?? 240;
        const iw = Math.max(10, width - margin.left - margin.right);
        const ih = h - margin.top - margin.bottom;
        const t0 = rows[0]!.date.getTime();
        const t1 = rows[rows.length - 1]!.date.getTime();
        const x = scaleTime<number>({ domain: [new Date(t0), new Date(t1 === t0 ? t0 + 1 : t1)], range: [0, iw] });
        const lo = Math.min(...rows.map((d) => Math.min(d.lower, d.value)));
        const hi = Math.max(...rows.map((d) => Math.max(d.upper, d.value)));
        const y = scaleLinear<number>({ domain: [lo, hi === lo ? lo + 1 : hi], range: [ih, 0], nice: true });
        const nowDate = now !== undefined ? toDate(now) : undefined;
        const step = rows.length > 1 ? (x(rows[1]!.date) - x(rows[0]!.date)) / 2 : 4;
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            {rows.filter(outside).map((d) => (
              <rect key={`w${d.date.getTime()}`} x={x(d.date) - step} y={0} width={step * 2} height={ih} className="ov-chart__anomaly-window" />
            ))}
            <Area data={rows} x={(d) => x(d.date)} y0={(d) => y(d.lower)} y1={(d) => y(d.upper)} curve={curveMonotoneX} className="ov-chart__band ov-chart__band--neutral" />
            <LinePath data={rows} x={(d) => x(d.date)} y={(d) => y(d.value)} curve={curveMonotoneX} className="ov-chart__line" style={{ stroke: `var(--c-${role})` }} />
            {events.map((e) => (
              <EventMarker key={`${e.label}-${toDate(e.t).getTime()}`} x={x(toDate(e.t))} top={0} bottom={ih} label={e.label} role={e.role ?? "indigo"} />
            ))}
            {rows.filter(outside).map((d) => (
              <circle key={d.date.getTime()} cx={x(d.date)} cy={y(d.value)} r={4.5} className="ov-chart__anomaly">
                <title>{`${labels.anomaly}: ${fv(d.value)} · ${fmtDateTime(d.date)}`}</title>
              </circle>
            ))}
            <AxisRight scale={y} left={iw} numTicks={4} hideAxisLine hideTicks tickFormat={numTick} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 90))} hideTicks hideAxisLine tickFormat={timeTickFormat(t1 - t0)} axisClassName="ov-chart__axis" />
            {nowDate ? <NowMarker x={x(nowDate)} top={0} bottom={ih} /> : null}
          </g>
        );
      }}
    </ChartFrame>
  );
}
