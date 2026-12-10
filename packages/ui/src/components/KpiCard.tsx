import type { ReactNode } from "react";
import { Card } from "./Card";
import { Sparkline } from "../charts/Sparkline";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";
import type { ColorRole } from "../tokens";

export type KpiCardProps = {
  label: ReactNode;
  value: ReactNode;
  /** Comparison or explanation line, e.g. a formatted delta. */
  context?: ReactNode;
  /** Recent values for the sparkline (oldest first). */
  trend?: ReadonlyArray<number>;
  /** Spoken description of the trend for the sparkline. */
  trendLabel?: string;
  trendRole?: ColorRole;
  /** Makes the whole card a link to the detail page. */
  href?: string;
  status?: ReactNode;
  className?: string;
};

export function KpiCard({ label, value, context, trend, trendLabel, trendRole = "blue", href, status, className }: KpiCardProps) {
  const body = (
    <>
      <div className="ov-kpi__top">
        <span className="ov-kpi__label">{label}</span>
        {status}
        {href ? <Icon name="chevron-right" size={18} className="ov-kpi__chev" /> : null}
      </div>
      <div className="ov-kpi__value">{value}</div>
      {context ? <div className="ov-kpi__context">{context}</div> : null}
      {trend && trend.length > 1 ? (
        <div className="ov-kpi__spark">
          <Sparkline data={trend} ariaLabel={trendLabel ?? "Eğilim"} role={trendRole} height={36} />
        </div>
      ) : null}
    </>
  );
  return (
    <Card className={cx("ov-kpi", href && "ov-kpi--link", className)} padding="md">
      {href ? (
        <a className="ov-kpi__link" href={href}>
          {body}
        </a>
      ) : (
        body
      )}
    </Card>
  );
}
