import type { ReactNode } from "react";
import { fmtDateTime, fmtRelativeAge, fmtTime, locativeSuffix } from "../format";
import { cx } from "../internal/cx";

export type SourceFooterProps = {
  /** Where the figures come from, e.g. "WMS · HBYS". */
  source: ReactNode;
  updatedAt: Date | string | number;
  /** Reference time for staleness and the relative-age tooltip (pass the server clock for deterministic renders). */
  now?: Date | string | number;
  /** Age (ms) after which the timestamp is flagged as not current (orange, with words). */
  staleAfterMs?: number;
  className?: string;
};

/** Required on every data page: "Kaynak: WMS · 14:20:05'te güncellendi". */
export function SourceFooter({ source, updatedAt, now, staleAfterMs, className }: SourceFooterProps) {
  const updated = new Date(updatedAt);
  const ref = now !== undefined ? new Date(now) : new Date();
  const stale = staleAfterMs !== undefined && ref.getTime() - updated.getTime() > staleAfterMs;
  const clock = fmtTime(updated, { seconds: true });
  return (
    <footer className={cx("ov-source", className)}>
      Kaynak: {source} ·{" "}
      <time dateTime={updated.toISOString()} title={`${fmtDateTime(updated)} · ${fmtRelativeAge(updated, ref)}`} suppressHydrationWarning className={cx(stale && "ov-source__stale")}>
        {clock}
        {locativeSuffix(clock)} güncellendi
        {stale ? " · güncel değil" : null}
      </time>
    </footer>
  );
}
