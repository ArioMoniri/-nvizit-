"use client";
import { scaleBand } from "@visx/scale";
import { ChartFrame, numTick, type ChartBaseProps } from "./ChartFrame";
import type { ColorRole } from "../tokens";

export type HeatMapProps = ChartBaseProps & {
  /** Row labels (e.g. weekdays). */
  rows: ReadonlyArray<string>;
  /** Column labels (e.g. hours). */
  columns: ReadonlyArray<string>;
  /** values[row][col]; `null` means no measurement (drawn hatched, not as zero). */
  values: ReadonlyArray<ReadonlyArray<number | null>>;
  /** Highlights the current column ("Şimdi"). */
  now?: string;
  role?: ColorRole;
  unit?: string;
  /** Row label column width in px. */
  labelWidth?: number;
  /** Header of the row-label column in the table view. */
  rowHeader?: string;
};

/** Single-hue sequential heat map; intensity = opacity of the role colour. Exact values live in the table view and tooltips. */
export function HeatMap({ rows, columns, values, now, role = "indigo", unit, labelWidth = 56, rowHeader = "Satır", ...base }: HeatMapProps) {
  const flat = values.flat().filter((v): v is number => v !== null && Number.isFinite(v));
  const min = flat.length ? Math.min(...flat) : 0;
  const max = flat.length ? Math.max(...flat) : 0;
  const fv = (n: number | null) => (n === null ? "ölçüm yok" : `${numTick(n)}${unit ? ` ${unit}` : ""}`);
  const intensity = (v: number) => (max === min ? 0.6 : 0.1 + 0.9 * ((v - min) / (max - min)));
  return (
    <ChartFrame
      {...base}
      height={base.height ?? Math.max(120, rows.length * 30 + 44)}
      isEmpty={flat.length === 0}
      legend={[
        { label: `Düşük (${fv(min)})`, role, shape: "swatch", opacity: 0.15 },
        { label: `Yüksek (${fv(max)})`, role, shape: "swatch" },
      ]}
      table={() => ({
        columns: [rowHeader, ...columns],
        rows: rows.map((r, i) => [r, ...columns.map((_, j) => fv(values[i]?.[j] ?? null))]),
      })}
    >
      {(width) => {
        const h = base.height ?? Math.max(120, rows.length * 30 + 44);
        const top = 22;
        const x = scaleBand<string>({ domain: [...columns], range: [labelWidth, width - 4], padding: 0.08 });
        const y = scaleBand<string>({ domain: [...rows], range: [top, h - 4], padding: 0.08 });
        const step = Math.max(1, Math.ceil(columns.length / Math.max(1, Math.floor((width - labelWidth) / 36))));
        return (
          <g className="ov-heat">
            {columns.map((c, j) =>
              j % step === 0 || c === now ? (
                <text key={c} x={(x(c) ?? 0) + x.bandwidth() / 2} y={14} textAnchor="middle" className={c === now ? "ov-heat__col ov-heat__col--now" : "ov-heat__col"}>
                  {c === now ? `${c} · Şimdi` : c}
                </text>
              ) : null,
            )}
            {rows.map((r, i) => (
              <g key={r}>
                <text x={labelWidth - 8} y={(y(r) ?? 0) + y.bandwidth() / 2} dominantBaseline="middle" textAnchor="end" className="ov-heat__row">
                  {r}
                </text>
                {columns.map((c, j) => {
                  const v = values[i]?.[j] ?? null;
                  const cx = x(c) ?? 0;
                  const cy = y(r) ?? 0;
                  return (
                    <rect
                      key={c}
                      x={cx}
                      y={cy}
                      width={x.bandwidth()}
                      height={y.bandwidth()}
                      rx={4}
                      className={v === null ? "ov-heat__cell ov-heat__cell--na" : "ov-heat__cell"}
                      style={v === null ? undefined : { fill: `var(--c-${role})`, fillOpacity: intensity(v) }}
                    >
                      <title>{`${r} · ${c}: ${fv(v)}`}</title>
                    </rect>
                  );
                })}
              </g>
            ))}
            {now && x(now) !== undefined ? (
              <rect x={(x(now) ?? 0) - 2} y={top - 2} width={x.bandwidth() + 4} height={h - top - 2} rx={6} className="ov-heat__now" />
            ) : null}
          </g>
        );
      }}
    </ChartFrame>
  );
}
