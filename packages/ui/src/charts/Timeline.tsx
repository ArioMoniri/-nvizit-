"use client";
import { useId } from "react";
import { scaleBand, scaleTime } from "@visx/scale";
import { AxisBottom } from "@visx/axis";
import { ChartFrame, NowMarker, timeTickFormat, toDate, type ChartBaseProps } from "./ChartFrame";
import { statusStyle, type Status } from "../components/StatusBadge";
import { fmtDateTime, fmtDuration } from "../format";

export type TimelineItem = {
  id: string;
  /** Row the bar sits on (e.g. room, lane, service). */
  lane: string;
  label: string;
  start: Date | string | number;
  /** Omit for an item still running; it extends to `now`. */
  end?: Date | string | number;
  status?: Status;
  statusLabel?: string;
};

export type TimelineProps = ChartBaseProps & {
  items: ReadonlyArray<TimelineItem>;
  now?: Date | string | number;
  /** Explicit window; defaults to the items' extent. */
  domain?: [Date | string | number, Date | string | number];
  laneWidth?: number;
};

/** Gantt-style lanes. Status is carried by colour + a pattern (running items are striped) + the table/tooltip label. */
export function Timeline({ items, now, domain, laneWidth = 96, ...base }: TimelineProps) {
  const stripeId = `ov-tl-${useId().replace(/:/g, "")}`;
  const nowDate = now !== undefined ? toDate(now) : undefined;
  const rows = items.map((it) => {
    const s = toDate(it.start);
    const e = it.end !== undefined ? toDate(it.end) : nowDate ?? s;
    return { ...it, s, e, running: it.end === undefined };
  });
  const lanes = Array.from(new Set(rows.map((r) => r.lane)));
  const h = base.height ?? Math.max(120, lanes.length * 40 + 52);
  return (
    <ChartFrame
      {...base}
      height={h}
      isEmpty={rows.length === 0}
      table={() => ({
        columns: ["Satır", "İş", "Başlangıç", "Bitiş", "Süre", "Durum"],
        rows: rows.map((r) => [
          r.lane,
          r.label,
          fmtDateTime(r.s),
          r.running ? "Sürüyor" : fmtDateTime(r.e),
          fmtDuration(r.e.getTime() - r.s.getTime()),
          r.statusLabel ?? (r.running ? "Sürüyor" : "Tamamlandı"),
        ]),
      })}
    >
      {(width) => {
        const top = 20;
        const bottom = 28;
        const [d0, d1] = domain
          ? [toDate(domain[0]).getTime(), toDate(domain[1]).getTime()]
          : [Math.min(...rows.map((r) => r.s.getTime())), Math.max(...rows.map((r) => r.e.getTime()), nowDate?.getTime() ?? 0)];
        const x = scaleTime<number>({ domain: [new Date(d0), new Date(d1 === d0 ? d0 + 60000 : d1)], range: [laneWidth, width - 12] });
        const y = scaleBand<string>({ domain: lanes, range: [top, h - bottom], padding: 0.28 });
        return (
          <g className="ov-timeline">
            <defs>
              <pattern id={stripeId} width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="4" height="8" className="ov-timeline__stripe" />
              </pattern>
            </defs>
            {lanes.map((l) => (
              <g key={l}>
                <line x1={laneWidth} x2={width - 12} y1={(y(l) ?? 0) + y.bandwidth() / 2} y2={(y(l) ?? 0) + y.bandwidth() / 2} className="ov-timeline__lane" />
                <text x={laneWidth - 10} y={(y(l) ?? 0) + y.bandwidth() / 2} dominantBaseline="middle" textAnchor="end" className="ov-heat__row">
                  {l}
                </text>
              </g>
            ))}
            {rows.map((r) => {
              const role = statusStyle[r.status ?? "action"].role ?? "blue";
              const bx = x(r.s);
              const bw = Math.max(4, x(r.e) - bx);
              const by = y(r.lane) ?? 0;
              return (
                <g key={r.id}>
                  <rect x={bx} y={by} width={bw} height={y.bandwidth()} rx={Math.min(8, y.bandwidth() / 2)} style={{ fill: `var(--c-${role})` }}>
                    <title>{`${r.lane} · ${r.label}: ${fmtDateTime(r.s)} – ${r.running ? "sürüyor" : fmtDateTime(r.e)}${r.statusLabel ? ` · ${r.statusLabel}` : ""}`}</title>
                  </rect>
                  {r.running ? <rect x={bx} y={by} width={bw} height={y.bandwidth()} rx={Math.min(8, y.bandwidth() / 2)} fill={`url(#${stripeId})`} pointerEvents="none" /> : null}
                </g>
              );
            })}
            <AxisBottom scale={x} top={h - bottom} numTicks={Math.max(2, Math.floor((width - laneWidth) / 90))} hideTicks hideAxisLine tickFormat={timeTickFormat(d1 - d0)} axisClassName="ov-chart__axis" />
            {nowDate ? <NowMarker x={x(nowDate)} top={top - 2} bottom={h - bottom} /> : null}
          </g>
        );
      }}
    </ChartFrame>
  );
}
