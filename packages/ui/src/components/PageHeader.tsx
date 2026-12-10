import type { ReactNode } from "react";
import { cx } from "../internal/cx";
import type { ModuleName } from "../tokens";

export type PageHeaderProps = {
  /** Small line above the title: date, unit, scope. */
  meta?: ReactNode;
  title: ReactNode;
  /** One-sentence context under the title. */
  subtitle?: ReactNode;
  /** Usually a `SegmentedControl` for the time range. */
  range?: ReactNode;
  /** The single primary action of the page. */
  primaryAction?: ReactNode;
  /** Sets the gradient wash and accent; defaults to the inherited `data-module`. */
  module?: ModuleName;
  children?: ReactNode;
  className?: string;
};

/** Page title block with per-module gradient wash behind it. */
export function PageHeader({ meta, title, subtitle, range, primaryAction, module, children, className }: PageHeaderProps) {
  return (
    <header className={cx("ov-page-header", className)} data-module={module}>
      <div className="ov-page-header__wash" aria-hidden="true" />
      <div className="ov-page-header__row">
        <div className="ov-page-header__text">
          {meta ? <p className="ov-page-header__meta">{meta}</p> : null}
          <h1 className="ov-page-header__title">{title}</h1>
          {subtitle ? <p className="ov-page-header__subtitle">{subtitle}</p> : null}
        </div>
        {range || primaryAction ? (
          <div className="ov-page-header__controls">
            {range}
            {primaryAction}
          </div>
        ) : null}
      </div>
      {children}
    </header>
  );
}
