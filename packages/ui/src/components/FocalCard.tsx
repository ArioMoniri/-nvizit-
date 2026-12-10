import type { ReactNode } from "react";
import { Card } from "./Card";
import { cx } from "../internal/cx";
import type { ColorRole } from "../tokens";

export type HighlightTone = ColorRole | "accent";

/** Emphasised phrase inside a FocalCard headline. Weight + colour, never colour alone. */
export function Highlight({ tone = "accent", children }: { tone?: HighlightTone; children: ReactNode }) {
  return (
    <strong className="ov-highlight" data-tone={tone}>
      {children}
    </strong>
  );
}

export type FocalKpi = { label: ReactNode; value: ReactNode; context?: ReactNode };

export type FocalCardProps = {
  meta?: ReactNode;
  /** A full sentence, e.g. <>Bugün <Highlight>42 ön görüşme</Highlight> tamamlandı.</> */
  headline: ReactNode;
  kpis?: ReadonlyArray<FocalKpi>;
  chart?: ReactNode;
  footer?: ReactNode;
  className?: string;
};

/** The page's one hero card: sentence headline, KPI trio, chart slot. */
export function FocalCard({ meta, headline, kpis, chart, footer, className }: FocalCardProps) {
  return (
    <Card variant="focal" padding="lg" as="section" className={cx("ov-focal", className)}>
      {meta ? <p className="ov-meta">{meta}</p> : null}
      <h2 className="ov-focal__headline">{headline}</h2>
      {kpis && kpis.length ? (
        <dl className="ov-focal__kpis">
          {kpis.map((k, i) => (
            <div key={i} className="ov-focal__kpi">
              <dt className="ov-meta">{k.label}</dt>
              <dd className="ov-focal__kpi-value">{k.value}</dd>
              {k.context ? <dd className="ov-focal__kpi-context">{k.context}</dd> : null}
            </div>
          ))}
        </dl>
      ) : null}
      {chart ? <div className="ov-focal__chart">{chart}</div> : null}
      {footer}
    </Card>
  );
}
