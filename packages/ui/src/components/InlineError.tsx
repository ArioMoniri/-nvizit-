"use client";
import type { ReactNode } from "react";
import { Icon } from "../internal/icons";
import { Button } from "./Button";
import { cx } from "../internal/cx";

export type InlineErrorProps = {
  /** Plain-language reason, e.g. "Veriler 14:20'den beri güncellenemedi." Omit when the title says it all. */
  reason?: ReactNode;
  title?: ReactNode;
  onRetry?: () => void;
  retryLabel?: string;
  retrying?: boolean;
  className?: string;
};

/** Error in place of the content that failed: reason + retry. Uses orange, not RED (RED is for clinical alarms). */
export function InlineError({ reason, title = "Yüklenemedi", onRetry, retryLabel = "Tekrar dene", retrying, className }: InlineErrorProps) {
  return (
    <div className={cx("ov-inline-error", className)} role="alert">
      <span className="ov-inline-error__icon">
        <Icon name="alert" size={20} />
      </span>
      <div className="ov-inline-error__body">
        <p className="ov-inline-error__title">{title}</p>
        {reason != null && reason !== "" && reason !== title ? <p className="ov-inline-error__reason">{reason}</p> : null}
      </div>
      {onRetry ? (
        <Button variant="secondary" onClick={onRetry} loading={retrying} icon={<Icon name="retry" size={18} />}>
          {retryLabel}
        </Button>
      ) : null}
    </div>
  );
}
