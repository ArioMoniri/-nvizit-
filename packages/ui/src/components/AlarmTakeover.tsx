"use client";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

export type AlarmTakeoverProps = {
  title: ReactNode;
  /** What is happening and what will happen next, in plain words. */
  message: ReactNode;
  /** Primary instruction or actions (e.g. call staff button). */
  actions?: ReactNode;
  className?: string;
};

/**
 * RED takeover. Appears immediately with no playful motion (MOTION.md §RED), takes focus,
 * announces itself as an alert dialog. RED is used only here and in alarm badges.
 */
export function AlarmTakeover({ title, message, actions, className }: AlarmTakeoverProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const msgId = useId();
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return (
    <div
      ref={ref}
      className={cx("ov-alarm", className)}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={msgId}
      tabIndex={-1}
    >
      <div className="ov-alarm__inner">
        <span className="ov-alarm__icon">
          <Icon name="alert" size={40} />
        </span>
        <h2 id={titleId} className="ov-alarm__title">
          {title}
        </h2>
        <div id={msgId} className="ov-alarm__message">
          {message}
        </div>
        {actions ? <div className="ov-alarm__actions">{actions}</div> : null}
      </div>
    </div>
  );
}
