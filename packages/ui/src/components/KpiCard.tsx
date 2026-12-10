import type { ReactNode } from "react";
import { Card, CardHeader, type CardTone } from "./Card";
import { Sparkline } from "../charts/Sparkline";
import { cx } from "../internal/cx";
import type { IconName } from "../internal/icons";
import type { ColorRole } from "../tokens";

export type KpiCardProps = {
  /** Coloured header label, e.g. "Raf doluluğu". */
  label: ReactNode;
  icon?: IconName;
  tone?: CardTone;
  /** Grey meta top-right ("Şimdi", "Bugün"); with `href` it gets a chevron. */
  meta?: ReactNode;
  value: ReactNode;
  /** Small grey unit after the value ("SKU", "dk", "/ 18"). */
  unit?: ReactNode;
  /** Grey line under the value; put a `Delta` here for signed changes. */
  context?: ReactNode;
  /** Recent values (oldest first), drawn as a tiny bar sparkline bottom-right. */
  trend?: ReadonlyArray<number>;
  trendLabel?: string;
  trendRole?: ColorRole;
  trendVariant?: "bars" | "line";
  /** Links the whole card to its detail page. */
  href?: string;
  status?: ReactNode;
  className?: string;
};

export function KpiCard({
  label,
  icon,
  tone = "accent",
  meta,
  value,
  unit,
  context,
  trend,
  trendLabel,
  trendRole,
  trendVariant = "bars",
  href,
  status,
  className,
}: KpiCardProps) {
  const role = trendRole ?? (tone !== "accent" && tone !== "neutral" ? tone : "blue");
  const body = (
    <>
      <CardHeader label={label} icon={icon} tone={tone} meta={meta} action={status} />
      <div className="ov-kpi__row">
        <div className="ov-kpi__main">
          <div className="ov-kpi__value">
            <span>{value}</span>
            {unit ? <span className="ov-unit">{unit}</span> : null}
          </div>
          {context ? <div className="ov-kpi__context">{context}</div> : null}
        </div>
        {trend && trend.length > 1 ? (
          <div className="ov-kpi__spark">
            <Sparkline data={trend} ariaLabel={trendLabel ?? "Eğilim"} role={role} variant={trendVariant} width={trendVariant === "bars" ? 52 : 96} height={30} />
          </div>
        ) : null}
      </div>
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
