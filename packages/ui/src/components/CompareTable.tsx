import type { ReactNode } from "react";
import { deltaTone, describeDelta, fmtDeltaPoints, type DeltaMeaning } from "../format";
import { EmptyState } from "./EmptyState";
import { statusStyle, type Status } from "./StatusBadge";
import { cx } from "../internal/cx";

export type CompareRow = {
  id: string;
  label: ReactNode;
  /** Grey line under the label. */
  sublabel?: ReactNode;
  /** Current value (drawn as a thin inline bar against `max`). */
  value: number;
  /** Already-formatted current value. */
  display: ReactNode;
  /** Already-formatted comparison-period value. */
  previous?: ReactNode;
  /** Signed change in points versus the comparison period. */
  delta?: number;
  /** Bar colour by status (e.g. `waiting` near threshold, `alarm` over it); default accent. */
  status?: Status;
};

export type CompareTableProps = {
  caption: ReactNode;
  /** Hide the caption visually (keep it for screen readers) when a CardHeader already titles the table. */
  hideCaption?: boolean;
  rows: ReadonlyArray<CompareRow>;
  /** Whether a rise is good (`good-up`) or bad (`good-down`). Decides colour, not the arrow. */
  meaning: DeltaMeaning;
  columns?: { label: string; bar?: string; value: string; previous?: string; delta: string };
  /** Bar scale maximum; defaults to the largest value. */
  max?: number;
  deltaUnit?: string;
  /**
   * Screen-reader text for a delta. Defaults to a change over time (`3 puan arttı`); pass this when
   * the delta is a difference to a reference instead (e.g. headroom to a timeout).
   */
  describeDelta?: (delta: number) => string;
  className?: string;
};

export function CompareTable({
  caption,
  hideCaption,
  rows,
  meaning,
  columns = { label: "Birim", bar: "Oran", value: "Bu dönem", previous: "Önceki", delta: "Değişim" },
  max,
  deltaUnit = "puan",
  describeDelta: describe,
  className,
}: CompareTableProps) {
  if (!rows.length) {
    return <EmptyState compact title={caption} description="Karşılaştırılacak dönemde kayıt oluştuğunda satırlar burada görünür." />;
  }
  const top = max ?? Math.max(...rows.map((r) => r.value), 0);
  const hasPrev = rows.some((r) => r.previous !== undefined);
  return (
    <table className={cx("ov-compare", className)}>
      <caption className={hideCaption ? "ov-sr-only" : "ov-compare__caption"}>{caption}</caption>
      <thead>
        <tr>
          <th scope="col">{columns.label}</th>
          <th scope="col" className="ov-compare__barcol">
            {columns.bar ?? ""}
            {columns.bar ? null : <span className="ov-sr-only">Oran</span>}
          </th>
          <th scope="col" className="ov-compare__num">
            {columns.value}
          </th>
          {hasPrev ? (
            <th scope="col" className="ov-compare__num">
              {columns.previous ?? "Önceki"}
            </th>
          ) : null}
          <th scope="col" className="ov-compare__num">
            {columns.delta}
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const pct = top > 0 ? Math.max(0, Math.min(1, r.value / top)) : 0;
          const tone = r.delta === undefined ? "neutral" : deltaTone(r.delta, meaning);
          const role = r.status ? statusStyle[r.status].role : null;
          return (
            <tr key={r.id}>
              <th scope="row">
                <span className="ov-compare__label">{r.label}</span>
                {r.sublabel ? <span className="ov-compare__sub">{r.sublabel}</span> : null}
              </th>
              <td className="ov-compare__barcol">
                <span className="ov-compare__bar" aria-hidden="true">
                  <span style={{ width: `${pct * 100}%`, background: role ? `var(--c-${role})` : undefined }} />
                </span>
              </td>
              <td className="ov-compare__num ov-compare__value">{r.display}</td>
              {hasPrev ? <td className="ov-compare__num ov-compare__prev">{r.previous ?? "—"}</td> : null}
              <td className="ov-compare__num">
                {r.delta === undefined ? (
                  <span className="ov-delta" data-tone="neutral">
                    —
                  </span>
                ) : (
                  <span className="ov-delta" data-tone={tone}>
                    <span aria-hidden="true">{fmtDeltaPoints(r.delta, { unit: deltaUnit })}</span>
                    <span className="ov-sr-only">
                      {describe ? describe(r.delta) : describeDelta(r.delta, { unit: deltaUnit })}
                      {tone === "good" ? ", olumlu" : tone === "bad" ? ", olumsuz" : ""}
                    </span>
                  </span>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
