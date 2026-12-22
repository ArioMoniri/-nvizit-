"use client";
import { forwardRef, type AnchorHTMLAttributes, type ButtonHTMLAttributes, type ReactNode } from "react";

/**
 * The one button of the admin console and panel. Four variants, by weight:
 * - `primary`: the brand blue; one per form or card, the action the screen is for;
 * - `secondary`: an outlined neutral; the alternative next to a primary;
 * - `tertiary`: text only, in the brand colour; quiet paths ("Geri", "İlk kez mi...") and row actions;
 * - `danger`: red on a red tint; anything that closes, deletes or ends something.
 * Sizes `sm` (dense rows, 34 px drawn, 44 px hit area), `md` (44 px) and `lg` (50 px, the sign-in card).
 * `loading` keeps the width, shows a spinner, sets aria-busy and disables the button.
 */
export type ButtonVariant = "primary" | "secondary" | "tertiary" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

type Common = {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Decorative icon before the label; the label carries the meaning. */
  icon?: ReactNode;
  iconAfter?: ReactNode;
  fullWidth?: boolean;
};

export function buttonClass({ variant = "primary", size = "md", fullWidth, className }: Pick<Common, "variant" | "size" | "fullWidth"> & { className?: string }): string {
  return ["ops-btn", `ops-btn--${variant}`, `ops-btn--${size}`, fullWidth ? "ops-btn--full" : null, className].filter(Boolean).join(" ");
}

export type ButtonProps = Common & ButtonHTMLAttributes<HTMLButtonElement> & { loading?: boolean };

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant, size, icon, iconAfter, fullWidth, loading = false, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={buttonClass({ variant, size, fullWidth, className: [loading ? "is-loading" : null, className].filter(Boolean).join(" ") || undefined })}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <span className="ops-btn__spinner" aria-hidden="true" /> : icon ? <span className="ops-btn__icon" aria-hidden="true">{icon}</span> : null}
      <span className="ops-btn__label">{children}</span>
      {iconAfter ? <span className="ops-btn__icon" aria-hidden="true">{iconAfter}</span> : null}
    </button>
  );
});

/** A link that looks like a button (navigation, never an action). */
export function ButtonLink({ variant, size, icon, iconAfter, fullWidth, className, children, ...rest }: Common & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a className={buttonClass({ variant, size, fullWidth, className })} {...rest}>
      {icon ? <span className="ops-btn__icon" aria-hidden="true">{icon}</span> : null}
      <span className="ops-btn__label">{children}</span>
      {iconAfter ? <span className="ops-btn__icon" aria-hidden="true">{iconAfter}</span> : null}
    </a>
  );
}
