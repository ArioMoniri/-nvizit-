import type { ElementType, HTMLAttributes, ReactNode } from "react";
import { cx } from "../internal/cx";

export type CardProps = HTMLAttributes<HTMLElement> & {
  /** `focal` is the one hero card on a page: larger padding, accent hairline. */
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

export function CardHeader({ title, meta, action, id }: { title: ReactNode; meta?: ReactNode; action?: ReactNode; id?: string }) {
  return (
    <div className="ov-card__header">
      <div>
        {meta ? <p className="ov-meta">{meta}</p> : null}
        <h3 className="ov-card__title" id={id}>
          {title}
        </h3>
      </div>
      {action ? <div className="ov-card__action">{action}</div> : null}
    </div>
  );
}
