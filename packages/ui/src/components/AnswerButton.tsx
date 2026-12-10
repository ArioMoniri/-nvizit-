"use client";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

export type AnswerButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** Whether this answer is the chosen one (aria-pressed). */
  selected?: boolean;
  /** Secondary line under the answer. */
  description?: ReactNode;
  /** Leading glyph (emoji not allowed: use an icon or a short number). */
  leading?: ReactNode;
  /** Keyboard shortcut shown on the right, e.g. "1". */
  shortcut?: string;
  children: ReactNode;
};

/**
 * Large booth answer chip (min 72 px) on the liquid glass material. Selection fills it with the
 * accent and shows a check (state never by colour alone), with a single gentle scale beat (CSS only).
 */
export const AnswerButton = forwardRef<HTMLButtonElement, AnswerButtonProps>(function AnswerButton(
  { selected = false, description, leading, shortcut, className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-pressed={selected}
      className={cx("ov-answer", "glass", selected && "is-selected", className)}
      {...rest}
    >
      {leading ? <span className="ov-answer__leading">{leading}</span> : null}
      <span className="ov-answer__text">
        <span className="ov-answer__label">{children}</span>
        {description ? <span className="ov-answer__desc">{description}</span> : null}
      </span>
      <span className="ov-answer__mark" aria-hidden="true">
        {selected ? <Icon name="check" size={22} /> : shortcut ? <kbd className="ov-kbd">{shortcut}</kbd> : null}
      </span>
    </button>
  );
});
