"use client";
import { scaleLinear, scaleTime } from "@visx/scale";
import { Area, LinePath } from "@visx/shape";
import { AxisBottom, AxisLeft } from "@visx/axis";
import { GridRows } from "@visx/grid";
import { curveMonotoneX } from "@visx/curve";
import { ChartFrame, NowMarker, margin, numTick, timeTickFormat, toDate, type ChartBaseProps } from "./ChartFrame";
import { fmtDateTime } from "../format";

export type AnomalyPoint = { t: Date | string | number; value: number; lower: number; upper: number };

export type AnomalyBandProps = ChartBaseProps & {
  data: ReadonlyArray<AnomalyPoint>;
  /** Draws the "Şimdi" marker at this time. */
  now?: Date | string | number;
  unit?: string;
  formatValue?: (n: number) => string;
  labels?: { value: string; band: string; anomaly: string };
};

/** Observed series inside its expected band; points outside the band get an orange diamond marker. */
export function AnomalyBand({ data, now, unit, formatValue, labels = { value: "Gözlenen", band: "Beklenen aralık", anomaly: "Olağandışı" }, ...base }: AnomalyBandProps) {
  const rows = data.map((d) => ({ ...d, date: toDate(d.t) })).sort((a, b) => a.date.getTime() - b.date.getTime());
  const fv = formatValue ?? ((n: number) => `${numTick(n)}${unit ? ` ${unit}` : ""}`);
  const outside = (d: AnomalyPoint) => d.value < d.lower || d.value > d.upper;
  return (
    <ChartFrame
      {...base}
      isEmpty={rows.length === 0}
      legend={[
        { label: labels.value, role: "blue", shape: "line" },
        { label: labels.band, role: "blue", shape: "band" },
        { label: labels.anomaly, role: "orange", shape: "marker" },
      ]}
      table={() => ({
        columns: ["Zaman", labels.value, labels.band, "Durum"],
        rows: rows.map((d) => [fmtDateTime(d.date), fv(d.value), `${fv(d.lower)} – ${fv(d.upper)}`, outside(d) ? labels.anomaly : "Aralıkta"]),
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
        return (
          <g transform={`translate(${margin.left},${margin.top})`}>
            <GridRows scale={y} width={iw} numTicks={4} className="ov-chart__grid" />
            <Area data={rows} x={(d) => x(d.date)} y0={(d) => y(d.lower)} y1={(d) => y(d.upper)} curve={curveMonotoneX} className="ov-chart__band" style={{ fill: "var(--c-blue)", fillOpacity: 0.14 }} />
            <LinePath data={rows} x={(d) => x(d.date)} y={(d) => y(d.value)} curve={curveMonotoneX} className="ov-chart__line" style={{ stroke: "var(--c-blue)" }} />
            {rows.filter(outside).map((d) => {
              const cx = x(d.date);
              const cy = y(d.value);
              return (
                <path
                  key={d.date.getTime()}
                  d={`M${cx},${cy - 6} L${cx + 6},${cy} L${cx},${cy + 6} L${cx - 6},${cy} Z`}
                  className="ov-chart__anomaly"
                  style={{ fill: "var(--c-orange)", stroke: "var(--c-surface)" }}
                >
                  <title>{`${labels.anomaly}: ${fv(d.value)} · ${fmtDateTime(d.date)}`}</title>
                </path>
              );
            })}
            <AxisLeft scale={y} numTicks={4} hideAxisLine hideTicks tickFormat={numTick} axisClassName="ov-chart__axis" />
            <AxisBottom scale={x} top={ih} numTicks={Math.max(2, Math.floor(iw / 90))} hideTicks tickFormat={timeTickFormat(t1 - t0)} axisClassName="ov-chart__axis" />
            {nowDate ? <NowMarker x={x(nowDate)} top={0} bottom={ih} /> : null}
          </g>
        );
      }}
    </ChartFrame>
  );
}
