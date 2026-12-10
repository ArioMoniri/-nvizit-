import type { ReactNode } from "react";
import { statusStyle, type Status } from "./StatusBadge";
import { EmptyState } from "./EmptyState";
import { Icon } from "../internal/icons";
import { fmtTime } from "../format";
import { cx } from "../internal/cx";

export type FeedEvent = {
  id: string;
  at: Date | string | number;
  title: ReactNode;
  detail?: ReactNode;
  status?: Status;
  /** Spoken/tooltip status, e.g. "Uyarı". Required for the icon to be announced. */
  statusLabel?: string;
  href?: string;
};

export type EventFeedProps = {
  events: ReadonlyArray<FeedEvent>;
  /** Accessible name of the list. Also shown as the small uppercase heading unless `showHeading` is false. */
  label: string;
  showHeading?: boolean;
  empty?: { title: ReactNode; description: ReactNode };
  className?: string;
};

/** "Olay akışı": time · bold event · grey sub-line · status icon in a circle (icon shape + label, not colour alone). */
export function EventFeed({ events, label, showHeading = true, empty, className }: EventFeedProps) {
  const heading = showHeading ? <p className="ov-feed__heading">{label}</p> : null;
  if (!events.length) {
    return (
      <div className={className}>
        {heading}
        <EmptyState
          compact
          title={empty?.title ?? "Henüz olay yok"}
          description={empty?.description ?? "Sistem bir olay kaydettiğinde burada en yenisi üstte listelenir."}
        />
      </div>
    );
  }
  return (
    <div className={cx("ov-feed-wrap", className)}>
      {heading}
      <ol className="ov-feed" aria-label={label}>
        {events.map((e) => {
          const d = new Date(e.at);
          const s = e.status ? statusStyle[e.status] : null;
          const inner = (
            <>
              <time className="ov-feed__time" dateTime={d.toISOString()}>
                {fmtTime(d)}
              </time>
              <span className="ov-feed__body">
                <span className="ov-feed__title">{e.title}</span>
                {e.detail ? <span className="ov-feed__detail">{e.detail}</span> : null}
              </span>
              {s ? (
                <span className="ov-feed__status" data-role={s.role ?? "neutral"} title={e.statusLabel}>
                  <Icon name={s.icon} size={13} strokeWidth={2.4} />
                  {e.statusLabel ? <span className="ov-sr-only">{e.statusLabel}</span> : null}
                </span>
              ) : null}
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
    </div>
  );
}
