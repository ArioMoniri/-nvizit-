import type { ReactNode } from "react";
import { fmtDateTime, fmtRelativeAge } from "../format";
import { cx } from "../internal/cx";

export type SourceFooterProps = {
  /** Where the figures come from, e.g. "Önvizit olay deposu · Prometheus". */
  source: ReactNode;
  updatedAt: Date | string | number;
  /** Reference time for the relative age (pass the server clock for deterministic renders). */
  now?: Date | string | number;
  /** Age (ms) after which the timestamp is shown as stale (orange). */
  staleAfterMs?: number;
  className?: string;
};

/** Required on every data page: source and last update. */
export function SourceFooter({ source, updatedAt, now, staleAfterMs, className }: SourceFooterProps) {
  const updated = new Date(updatedAt);
  const ref = now !== undefined ? new Date(now) : new Date();
  const stale = staleAfterMs !== undefined && ref.getTime() - updated.getTime() > staleAfterMs;
  return (
    <footer className={cx("ov-source", className)}>
      <span>
        <span className="ov-source__k">Kaynak:</span> {source}
      </span>
      <span aria-hidden="true" className="ov-source__sep">
        ·
      </span>
      <span className={cx(stale && "ov-source__stale")}>
        <span className="ov-source__k">Son güncelleme:</span>{" "}
        <time dateTime={updated.toISOString()} title={fmtDateTime(updated)} suppressHydrationWarning>
          {fmtRelativeAge(updated, ref)}
        </time>
        {stale ? " (güncel değil)" : null}
      </span>
    </footer>
  );
}
