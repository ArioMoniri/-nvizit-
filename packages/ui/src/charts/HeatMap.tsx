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

export type HeatTick = { column: string; x: number; label: string; anchor: "start" | "middle" | "end"; now: boolean };

/** Approximate advance of one 10 px column-label glyph (bold, the widest case). */
const TICK_CHAR_PX = 6.6;
const TICK_GAP_PX = 6;

/**
 * Column labels that never overlap: every `step`-th column plus the current one ("14 · Şimdi"),
 * whose wider label is kept inside the plot and wins over any regular tick it would touch.
 */
export function heatColumnTicks(
  columns: ReadonlyArray<string>,
  now: string | undefined,
  center: (c: string) => number,
  step: number,
  bounds: { left: number; right: number },
  charPx = TICK_CHAR_PX,
): HeatTick[] {
  const span = (x: number, w: number, anchor: HeatTick["anchor"]) =>
    anchor === "start" ? [x, x + w] : anchor === "end" ? [x - w, x] : [x - w / 2, x + w / 2];
  let nowTick: HeatTick | null = null;
  let nowSpan: number[] | null = null;
  if (now !== undefined && columns.includes(now)) {
    const label = `${now} · Şimdi`;
    const w = label.length * charPx;
    let x = center(now);
    let anchor: HeatTick["anchor"] = "middle";
    if (x + w / 2 > bounds.right) {
      x = bounds.right;
      anchor = "end";
    } else if (x - w / 2 < bounds.left) {
      x = bounds.left;
      anchor = "start";
    }
    nowTick = { column: now, x, label, anchor, now: true };
    nowSpan = span(x, w, anchor);
  }
  const ticks: HeatTick[] = [];
  columns.forEach((c, j) => {
    if (c === now) {
      if (nowTick) ticks.push(nowTick);
      return;
    }
    if (j % step !== 0) return;
    const x = center(c);
    const [l, r] = span(x, c.length * charPx, "middle") as [number, number];
    if (nowSpan && r + TICK_GAP_PX > nowSpan[0]! && l - TICK_GAP_PX < nowSpan[1]!) return;
    ticks.push({ column: c, x, label: c, anchor: "middle", now: false });
  });
  return ticks;
}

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
        { label: `az · ${fv(min)}`, role, shape: "swatch", opacity: 0.15 },
        { label: `çok · ${fv(max)}`, role, shape: "swatch" },
      ]}
      table={() => ({
        columns: [rowHeader, ...columns],
        rows: rows.map((r, i) => [r, ...columns.map((_, j) => fv(values[i]?.[j] ?? null))]),
      })}
    >
      {(width) => {
        const h = base.height ?? Math.max(120, rows.length * 30 + 44);
        const top = 22;
        const x = scaleBand<string>({ domain: [...columns], range: [labelWidth, width - 4], padding: 0.14 });
        const y = scaleBand<string>({ domain: [...rows], range: [top, h - 4], padding: 0.14 });
        const step = Math.max(1, Math.ceil(columns.length / Math.max(1, Math.floor((width - labelWidth) / 36))));
        return (
          <g className="ov-heat">
            {heatColumnTicks(columns, now, (c) => (x(c) ?? 0) + x.bandwidth() / 2, step, { left: labelWidth, right: width - 4 }).map((t) => (
              <text key={t.column} x={t.x} y={14} textAnchor={t.anchor} className={t.now ? "ov-heat__col ov-heat__col--now" : "ov-heat__col"}>
                {t.label}
              </text>
            ))}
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
                      rx={3}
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
