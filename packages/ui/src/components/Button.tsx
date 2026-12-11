"use client";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { cx } from "../internal/cx";

export type ButtonVariant = "primary" | "accent" | "secondary" | "quiet" | "ghost" | "danger";

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: "md" | "lg" | "booth";
  /** Icon placed before the label. Decorative; the label carries meaning. */
  icon?: ReactNode;
  iconAfter?: ReactNode;
  /** Shows a spinner, keeps width, sets aria-busy and disables the button. */
  loading?: boolean;
  fullWidth?: boolean;
};

/**
 * Minimum target 44 × 44 px (`booth` size: 72 px). `primary` is near-black ink (one per page),
 * `accent` uses the module colour, `quiet` is the soft partner of `primary` in a `.ov-btnpair`,
 * `danger` is RED and reserved for alarm actions.
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", icon, iconAfter, loading = false, fullWidth, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={cx("ov-btn", `ov-btn--${variant}`, `ov-btn--${size}`, fullWidth && "ov-btn--full", loading && "is-loading", className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <span className="ov-spinner" aria-hidden="true" /> : icon ? <span className="ov-btn__icon">{icon}</span> : null}
      <span className="ov-btn__label">{children}</span>
      {iconAfter ? <span className="ov-btn__icon">{iconAfter}</span> : null}
    </button>
  );
});
