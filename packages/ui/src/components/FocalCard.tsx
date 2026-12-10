import type { ReactNode } from "react";
import { Card, CardHeader, type CardTone } from "./Card";
import { cx } from "../internal/cx";
import type { IconName } from "../internal/icons";
import type { ColorRole } from "../tokens";

export type HighlightTone = ColorRole | "accent";

/** Emphasised phrase inside a headline: the key number in the accent colour, weight 800. */
export function Highlight({ tone = "accent", children }: { tone?: HighlightTone; children: ReactNode }) {
  return (
    <strong className="ov-highlight" data-tone={tone}>
      {children}
    </strong>
  );
}

export type FocalKpi = {
  label: ReactNode;
  value: ReactNode;
  /** Small grey unit after the number ("sipariş", "yatak", "17:00"). */
  unit?: ReactNode;
  context?: ReactNode;
  /** Dot colour before the label; `ink` = neutral reference value. */
  tone?: CardTone | "ink";
  /** Line style key instead of a dot (e.g. a dashed target line). */
  marker?: "dot" | "dash" | "band";
};

export type FocalCardProps = {
  /** Small coloured header label, e.g. "Sevkiyat". */
  label?: ReactNode;
  icon?: IconName;
  tone?: CardTone;
  /** Grey meta top-right, e.g. "14:20". */
  meta?: ReactNode;
  metaHref?: string;
  /** One sentence, e.g. <>Bu hızla 17:00'de <Highlight>112 sipariş</Highlight> çıkacak.</> */
  headline: ReactNode;
  kpis?: ReadonlyArray<FocalKpi>;
  chart?: ReactNode;
  footer?: ReactNode;
  className?: string;
};

/** The page's one hero card: label row, sentence headline, KPI trio, chart slot. */
export function FocalCard({ label, icon, tone = "accent", meta, metaHref, headline, kpis, chart, footer, className }: FocalCardProps) {
  return (
    <Card variant="focal" padding="lg" as="section" className={cx("ov-focal", className)}>
      <CardHeader label={label} icon={icon} tone={tone} meta={meta} metaHref={metaHref} />
      <h2 className="ov-focal__headline">{headline}</h2>
      {kpis && kpis.length ? (
        <dl className="ov-focal__kpis">
          {kpis.map((k, i) => (
            <div key={i} className="ov-focal__kpi">
              <dt className="ov-focal__kpi-label" data-tone={k.tone ?? "neutral"}>
                <span className={`ov-focal__key ov-focal__key--${k.marker ?? "dot"}`} aria-hidden="true" />
                {k.label}
              </dt>
              <dd className="ov-focal__kpi-value" data-tone={k.tone ?? "neutral"}>
                <span className="ov-focal__num">{k.value}</span>
                {k.unit ? <span className="ov-unit">{k.unit}</span> : null}
              </dd>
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
