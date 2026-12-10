"use client";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { motion } from "motion/react";
import { usePrefersReducedMotion } from "../motion";
import { motion as m } from "../tokens";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

export type AnswerButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onAnimationStart" | "onDrag" | "onDragStart" | "onDragEnd" | "onDragEnter" | "onDragLeave" | "onDragOver" | "onDrop" | "onAnimationEnd" | "onAnimationIteration"> & {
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

/** Large booth answer (min 72 px). Selection confirms with a single gentle scale beat and a check. */
export const AnswerButton = forwardRef<HTMLButtonElement, AnswerButtonProps>(function AnswerButton(
  { selected = false, description, leading, shortcut, className, children, type = "button", ...rest },
  ref,
) {
  const reduced = usePrefersReducedMotion();
  return (
    <motion.button
      ref={ref}
      type={type}
      aria-pressed={selected}
      className={cx("ov-answer", selected && "is-selected", className)}
      animate={selected && !reduced ? { scale: [1, 1.02, 1] } : { scale: 1 }}
      transition={{ duration: reduced ? 0 : m.dur2 * 1.4, ease: m.easeOut }}
      whileTap={reduced ? undefined : { scale: 0.985 }}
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
    </motion.button>
  );
});
