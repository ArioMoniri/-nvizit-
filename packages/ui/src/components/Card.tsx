import type { ElementType, HTMLAttributes, ReactNode } from "react";
import { cx } from "../internal/cx";
import { Icon, type IconName } from "../internal/icons";
import type { ColorRole } from "../tokens";

export type CardProps = HTMLAttributes<HTMLElement> & {
  /** `focal` is the one hero card on a page. */
  variant?: "default" | "focal" | "inset" | "alarm";
  padding?: "none" | "sm" | "md" | "lg";
  as?: ElementType;
  children?: ReactNode;
};

/** Squircle surface: 22px radius with `corner-shape: squircle`, 1px hairline, very soft shadow. */
export function Card({ variant = "default", padding = "md", as: As = "div", className, children, ...rest }: CardProps) {
  return (
    <As className={cx("ov-card", `ov-card--${variant}`, `ov-pad--${padding}`, className)} {...rest}>
      {children}
    </As>
  );
}

export type CardTone = ColorRole | "accent" | "neutral";

export type CardHeaderProps = {
  /** Small coloured label top-left, e.g. "Sevkiyat". */
  label?: ReactNode;
  icon?: IconName;
  tone?: CardTone;
  /** Grey meta top-right, e.g. "14:20" or "Bugün". */
  meta?: ReactNode;
  /** Makes the meta a link with a chevron. */
  metaHref?: string;
  /** Sentence headline under the label (17 px / 700). */
  title?: ReactNode;
  /** Extra control on the right (instead of or after meta). */
  action?: ReactNode;
  id?: string;
};

/** Card header anatomy: icon + coloured label left, grey meta right, optional sentence headline below. */
export function CardHeader({ label, icon, tone = "accent", meta, metaHref, title, action, id }: CardHeaderProps) {
  const metaNode = meta ? (
    metaHref ? (
      <a className="ov-card__meta ov-card__meta--link" href={metaHref}>
        {meta}
        <Icon name="chevron-right" size={14} />
      </a>
    ) : (
      <span className="ov-card__meta">{meta}</span>
    )
  ) : null;
  return (
    <div className="ov-card__header">
      {label || metaNode || action ? (
        <div className="ov-card__top">
          {label ? (
            <span className="ov-card__label" data-tone={tone}>
              {icon ? <Icon name={icon} size={15} /> : null}
              {label}
            </span>
          ) : (
            <span />
          )}
          <span className="ov-card__right">
            {metaNode}
            {action}
          </span>
        </div>
      ) : null}
      {title ? (
        <h3 className="ov-card__title" id={id}>
          {title}
        </h3>
      ) : null}
    </div>
  );
}
