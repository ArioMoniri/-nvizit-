import type { ReactNode } from "react";
import { Icon, type IconName } from "../internal/icons";
import { cx } from "../internal/cx";

export type EmptyStateProps = {
  /** What appears here, e.g. "Bugünkü ön görüşmeler". */
  title: ReactNode;
  /** What produces it, e.g. "Hasta kabul kioskunda görüşme tamamlandığında burada listelenir." */
  description: ReactNode;
  action?: ReactNode;
  icon?: IconName;
  compact?: boolean;
  className?: string;
};

export function EmptyState({ title, description, action, icon = "inbox", compact, className }: EmptyStateProps) {
  return (
    <div className={cx("ov-empty", compact && "ov-empty--compact", className)}>
      <span className="ov-empty__icon">
        <Icon name={icon} size={compact ? 20 : 28} />
      </span>
      <p className="ov-empty__title">{title}</p>
      <p className="ov-empty__desc">{description}</p>
      {action ? <div className="ov-empty__action">{action}</div> : null}
    </div>
  );
}
