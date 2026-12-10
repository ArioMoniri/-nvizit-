import type { ReactNode } from "react";
import { StatusBadge, type Status } from "./StatusBadge";
import { EmptyState } from "./EmptyState";
import { fmtTime } from "../format";
import { cx } from "../internal/cx";

export type FeedEvent = {
  id: string;
  at: Date | string | number;
  title: ReactNode;
  detail?: ReactNode;
  status?: Status;
  statusLabel?: string;
  href?: string;
};

export type EventFeedProps = {
  events: ReadonlyArray<FeedEvent>;
  /** Accessible name of the list. */
  label: string;
  empty?: { title: ReactNode; description: ReactNode };
  className?: string;
};

/** Chronological event list with time, status badge and optional link. */
export function EventFeed({ events, label, empty, className }: EventFeedProps) {
  if (!events.length) {
    return (
      <EmptyState
        compact
        title={empty?.title ?? "Henüz olay yok"}
        description={empty?.description ?? "Sistem bir olay kaydettiğinde burada en yenisi üstte listelenir."}
      />
    );
  }
  return (
    <ol className={cx("ov-feed", className)} aria-label={label}>
      {events.map((e) => {
        const d = new Date(e.at);
        const inner = (
          <>
            <time className="ov-feed__time" dateTime={d.toISOString()}>
              {fmtTime(d)}
            </time>
            <span className="ov-feed__rail" aria-hidden="true" data-status={e.status ?? "neutral"} />
            <span className="ov-feed__body">
              <span className="ov-feed__title">{e.title}</span>
              {e.detail ? <span className="ov-feed__detail">{e.detail}</span> : null}
            </span>
            {e.status && e.statusLabel ? <StatusBadge status={e.status} label={e.statusLabel} size="sm" /> : null}
          </>
        );
        return (
          <li key={e.id} className="ov-feed__item">
            {e.href ? (
              <a className="ov-feed__row ov-feed__row--link" href={e.href}>
                {inner}
              </a>
            ) : (
              <div className="ov-feed__row">{inner}</div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
