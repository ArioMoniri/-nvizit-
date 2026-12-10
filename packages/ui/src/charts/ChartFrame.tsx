"use client";
import { useId, useState, type ReactNode } from "react";
import { EmptyState } from "../components/EmptyState";
import { useMeasuredWidth } from "../internal/useMeasure";
import { cx } from "../internal/cx";

export type ChartTable = { columns: ReadonlyArray<string>; rows: ReadonlyArray<ReadonlyArray<ReactNode>> };

export type ChartBaseProps = {
  /** Short description of what the chart shows; read by screen readers. Required. */
  ariaLabel: string;
  /** Optional visible title. */
  title?: ReactNode;
  height?: number;
  /** Fixed width; by default the chart fills its container. */
  width?: number;
  /** Start in table view. */
  defaultView?: "chart" | "table";
  /** Empty-state copy: what appears here and what produces it. */
  empty?: { title: ReactNode; description: ReactNode };
  className?: string;
};

export type LegendItem = { label: string; role?: string; shape?: "swatch" | "line" | "dash" | "dot" | "band" | "marker"; opacity?: number };

type FrameProps = ChartBaseProps & {
  isEmpty: boolean;
  table: () => ChartTable;
  legend?: ReadonlyArray<LegendItem>;
  children: (width: number) => ReactNode;
};

const defaultEmpty = {
  title: "Bu aralıkta veri yok",
  description: "Seçilen zaman aralığında ölçüm kaydedildiğinde grafik burada çizilir.",
};

/** Shared chart chrome: optional title, chart ⇄ table toggle, legend, empty state. */
export function ChartFrame({ ariaLabel, title, height = 240, width, defaultView = "chart", empty, className, isEmpty, table, legend, children }: FrameProps) {
  const [view, setView] = useState(defaultView);
  const [ref, measured] = useMeasuredWidth<HTMLDivElement>(width ?? 640);
  const w = width ?? measured;
  const tableId = useId();
  if (isEmpty) {
    return (
      <figure className={cx("ov-chart", className)} aria-label={ariaLabel}>
        {title ? <figcaption className="ov-chart__title">{title}</figcaption> : null}
        <EmptyState compact title={empty?.title ?? defaultEmpty.title} description={empty?.description ?? defaultEmpty.description} />
      </figure>
    );
  }
  const t = view === "table" ? table() : null;
  const toggle = (
    <button
      type="button"
      className="ov-chart__toggle"
      aria-pressed={view === "table"}
      aria-controls={view === "table" ? tableId : undefined}
      onClick={() => setView(view === "table" ? "chart" : "table")}
    >
      {view === "table" ? "Grafik olarak göster" : "Tablo olarak göster"}
    </button>
  );
  return (
    <figure className={cx("ov-chart", className)}>
      {title ? (
        <div className="ov-chart__bar">
          <figcaption className="ov-chart__title">{title}</figcaption>
          {toggle}
        </div>
      ) : (
        <figcaption className="ov-sr-only">{ariaLabel}</figcaption>
      )}
      {t ? (
        <div className="ov-chart__table-wrap" id={tableId}>
          <table className="ov-chart__table">
            <caption className="ov-sr-only">{ariaLabel}</caption>
            <thead>
              <tr>
                {t.columns.map((c, i) => (
                  <th key={i} scope="col">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {t.rows.map((r, i) => (
                <tr key={i}>
                  {r.map((cell, j) =>
                    j === 0 ? (
                      <th key={j} scope="row">
                        {cell}
                      </th>
                    ) : (
                      <td key={j}>{cell}</td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={ref} className="ov-chart__plot" style={{ height }}>
          <svg width={w} height={height} role="img" aria-label={ariaLabel} className="ov-chart__svg">
            {children(w)}
          </svg>
        </div>
      )}
      <div className="ov-chart__foot">
        {legend && legend.length && !t ? (
          <ul className="ov-chart__legend" aria-label="Gösterge">
            {legend.map((l) => (
              <li key={l.label} data-role={l.role}>
                <span className={cx("ov-chart__key", `ov-chart__key--${l.shape ?? "swatch"}`)} style={l.opacity !== undefined ? { opacity: l.opacity } : undefined} aria-hidden="true" />
                {l.label}
              </li>
            ))}
          </ul>
        ) : null}
        {title ? null : toggle}
      </div>
    </figure>
  );
}

export const margin = { top: 24, right: 36, bottom: 26, left: 4 };

export const seriesRoles = ["teal", "green", "orange", "indigo", "blue", "pink", "brown"] as const;

export const roleVar = (role: string, part: "" | "-fg" | "-bg" = "") => `var(--c-${role}${part})`;

/** Turkish time-axis label: clock for spans under 36 h, else "9 Ara". */
export function timeTickFormat(spanMs: number) {
  const short = spanMs < 36 * 3600 * 1000;
  const fmt = new Intl.DateTimeFormat("tr-TR", short ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Europe/Istanbul" } : { day: "numeric", month: "short", timeZone: "Europe/Istanbul" });
  return (d: Date | { valueOf(): number }) => fmt.format(new Date(d.valueOf()));
}

/**
 * Time ticks whose labels are all different: at short spans the scale's sub-minute ticks would
 * repeat "14:16" twice; a tick is kept only when its label differs from every kept one.
 */
export function uniqueTimeTicks(scale: { ticks: (n: number) => Date[] }, count: number, format: (d: Date) => string): Date[] {
  const seen = new Set<string>();
  return scale.ticks(count).filter((d) => {
    const label = format(d);
    if (seen.has(label)) return false;
    seen.add(label);
    return true;
  });
}

export const numTick = (n: { valueOf(): number }) =>
  new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1, notation: Math.abs(n.valueOf()) >= 10000 ? "compact" : "standard" }).format(n.valueOf());

export const toDate = (d: Date | string | number) => (d instanceof Date ? d : new Date(d));

/** Vertical "Şimdi" marker. */
export function NowMarker({ x, top, bottom, label = "Şimdi", shadeAfter }: { x: number; top: number; bottom: number; label?: string; shadeAfter?: number }) {
  if (!Number.isFinite(x)) return null;
  return (
    <g className="ov-chart__now">
      {shadeAfter !== undefined && shadeAfter > x ? <rect className="ov-chart__future" x={x} y={top} width={shadeAfter - x} height={bottom - top} /> : null}
      <line x1={x} x2={x} y1={top} y2={bottom} />
      <text x={x + 5} y={top + 10} textAnchor="start" className="ov-chart__now-label">
        {label}
      </text>
    </g>
  );
}

/** Vertical event marker ("▾ Vardiya değişimi"), labelled in text so it never relies on colour. */
export function EventMarker({ x, top, bottom, label, role = "indigo" }: { x: number; top: number; bottom: number; label: string; role?: string }) {
  if (!Number.isFinite(x)) return null;
  return (
    <g className="ov-chart__event" style={{ ["--ev" as string]: `var(--c-${role})`, ["--ev-fg" as string]: `var(--c-${role}-fg)` }}>
      <line x1={x} x2={x} y1={top} y2={bottom} />
      <text x={x + 3} y={top - 4} textAnchor="start">{`▾ ${label}`}</text>
    </g>
  );
}

/** Small pill tag for reference lines (p50, kesim, kapasite). */
export function LineTag({ x, y, label, variant = "ink", anchor = "middle" }: { x: number; y: number; label: string; variant?: "ink" | "soft"; anchor?: "start" | "middle" | "end" }) {
  const w = label.length * 6 + 12;
  const rx = anchor === "middle" ? x - w / 2 : anchor === "end" ? x - w : x;
  return (
    <g className={`ov-chart__tag ov-chart__tag--${variant}`}>
      <rect x={rx} y={y - 9} width={w} height={18} rx={9} />
      <text x={rx + w / 2} y={y + 3.5} textAnchor="middle">
        {label}
      </text>
    </g>
  );
}
