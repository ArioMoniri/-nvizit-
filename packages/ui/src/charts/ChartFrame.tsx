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
  return (
    <figure className={cx("ov-chart", className)}>
      <div className="ov-chart__bar">
        {title ? <figcaption className="ov-chart__title">{title}</figcaption> : <figcaption className="ov-sr-only">{ariaLabel}</figcaption>}
        <button
          type="button"
          className="ov-chart__toggle"
          aria-pressed={view === "table"}
          aria-controls={view === "table" ? tableId : undefined}
          onClick={() => setView(view === "table" ? "chart" : "table")}
        >
          {view === "table" ? "Grafik olarak göster" : "Tablo olarak göster"}
        </button>
      </div>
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
    </figure>
  );
}

export const margin = { top: 16, right: 16, bottom: 28, left: 44 };

export const seriesRoles = ["blue", "teal", "indigo", "orange", "pink", "brown", "green"] as const;

export const roleVar = (role: string, part: "" | "-fg" | "-bg" = "") => `var(--c-${role}${part})`;

/** Turkish time-axis label: clock for spans under 36 h, else "9 Ara". */
export function timeTickFormat(spanMs: number) {
  const short = spanMs < 36 * 3600 * 1000;
  const fmt = new Intl.DateTimeFormat("tr-TR", short ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Europe/Istanbul" } : { day: "numeric", month: "short", timeZone: "Europe/Istanbul" });
  return (d: Date | { valueOf(): number }) => fmt.format(new Date(d.valueOf()));
}

export const numTick = (n: { valueOf(): number }) =>
  new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1, notation: Math.abs(n.valueOf()) >= 10000 ? "compact" : "standard" }).format(n.valueOf());

export const toDate = (d: Date | string | number) => (d instanceof Date ? d : new Date(d));

/** Vertical "Şimdi" marker. */
export function NowMarker({ x, top, bottom, label = "Şimdi" }: { x: number; top: number; bottom: number; label?: string }) {
  if (!Number.isFinite(x)) return null;
  return (
    <g className="ov-chart__now">
      <line x1={x} x2={x} y1={top} y2={bottom} />
      <rect x={x - 22} y={top - 14} width={44} height={16} rx={8} />
      <text x={x} y={top - 3} textAnchor="middle">
        {label}
      </text>
    </g>
  );
}
