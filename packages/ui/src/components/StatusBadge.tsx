import type { HTMLAttributes } from "react";
import { cx } from "../internal/cx";
import { Icon, type IconName } from "../internal/icons";
import type { ColorRole } from "../tokens";

export type Status = "ok" | "waiting" | "alarm" | "info" | "platform" | "archive" | "action" | "hospital" | "neutral";

export const statusStyle: Record<Status, { role: ColorRole | null; icon: IconName }> = {
  ok: { role: "green", icon: "check" },
  waiting: { role: "orange", icon: "clock" },
  alarm: { role: "red", icon: "alert" },
  info: { role: "teal", icon: "info" },
  platform: { role: "indigo", icon: "platform" },
  archive: { role: "brown", icon: "archive" },
  action: { role: "blue", icon: "arrow-right" },
  hospital: { role: "pink", icon: "hospital" },
  neutral: { role: null, icon: "dot" },
};

export type StatusBadgeProps = HTMLAttributes<HTMLSpanElement> & {
  status: Status;
  /** Visible label. Always required: colour is never the only signal. */
  label: string;
  size?: "sm" | "md";
  /** Solid fill instead of tint; used for RED takeovers. */
  solid?: boolean;
};

/** Icon + label + colour. RED (`alarm`) is reserved for alarms. */
export function StatusBadge({ status, label, size = "md", solid, className, ...rest }: StatusBadgeProps) {
  const s = statusStyle[status];
  return (
    <span
      className={cx("ov-badge", `ov-badge--${size}`, solid && "ov-badge--solid", className)}
      data-role={s.role ?? "neutral"}
      data-status={status}
      {...rest}
    >
      <Icon name={s.icon} size={size === "sm" ? 14 : 16} />
      <span>{label}</span>
    </span>
  );
}
