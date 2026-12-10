import type { ReactNode } from "react";
import { deltaTone, describeDelta, fmtDeltaPoints, type DeltaMeaning } from "../format";
import { EmptyState } from "./EmptyState";
import { cx } from "../internal/cx";

export type CompareRow = {
  id: string;
  label: ReactNode;
  /** Current value (drawn as an inline bar against `max`). */
  value: number;
  /** Already-formatted current value. */
  display: ReactNode;
  /** Signed change in points versus the comparison period. */
  delta?: number;
};

export type CompareTableProps = {
  caption: ReactNode;
  rows: ReadonlyArray<CompareRow>;
  /** Whether a rise is good (`good-up`) or bad (`good-down`). Decides colour, not the arrow. */
  meaning: DeltaMeaning;
  columns?: { label: string; value: string; delta: string };
  /** Bar scale maximum; defaults to the largest value. */
  max?: number;
  deltaUnit?: string;
  className?: string;
};

export function CompareTable({
  caption,
  rows,
  meaning,
  columns = { label: "Birim", value: "Değer", delta: "Değişim" },
  max,
  deltaUnit = "puan",
  className,
}: CompareTableProps) {
  if (!rows.length) {
    return <EmptyState compact title={caption} description="Karşılaştırılacak dönemde kayıt oluştuğunda satırlar burada görünür." />;
  }
  const top = max ?? Math.max(...rows.map((r) => r.value), 0);
  return (
    <table className={cx("ov-compare", className)}>
      <caption className="ov-compare__caption">{caption}</caption>
      <thead>
        <tr>
          <th scope="col">{columns.label}</th>
          <th scope="col" className="ov-compare__num">
            {columns.value}
          </th>
          <th scope="col" className="ov-compare__num">
            {columns.delta}
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const pct = top > 0 ? Math.max(0, Math.min(1, r.value / top)) : 0;
          const tone = r.delta === undefined ? "neutral" : deltaTone(r.delta, meaning);
          return (
            <tr key={r.id}>
              <th scope="row">{r.label}</th>
              <td className="ov-compare__num">
                <span className="ov-compare__cell">
                  <span className="ov-compare__bar" aria-hidden="true">
                    <span style={{ width: `${pct * 100}%` }} />
                  </span>
                  <span className="ov-compare__value">{r.display}</span>
                </span>
              </td>
              <td className="ov-compare__num">
                {r.delta === undefined ? (
                  <span className="ov-delta" data-tone="neutral">
                    —
                  </span>
                ) : (
                  <span className="ov-delta" data-tone={tone}>
                    <span aria-hidden="true">{fmtDeltaPoints(r.delta, { unit: deltaUnit })}</span>
                    <span className="ov-sr-only">
                      {describeDelta(r.delta, { unit: deltaUnit })}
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
