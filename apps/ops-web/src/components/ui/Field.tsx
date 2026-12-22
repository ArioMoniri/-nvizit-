"use client";
import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";

/**
 * A labelled form field: label above, control, then a hint and an inline error. The error is plain
 * text tied to the control with aria-describedby (the form's own live region announces it).
 */
export function Field({ id, label, hint, error, className, children }: { id: string; label: ReactNode; hint?: ReactNode; error?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <div className={["ops-field", error ? "is-invalid" : null, className].filter(Boolean).join(" ")}>
      <label className="ops-field__label" htmlFor={id}>
        {label}
      </label>
      {children}
      {hint ? (
        <p className="ops-field__hint" id={`${id}-hint`}>
          {hint}
        </p>
      ) : null}
      {error ? (
        <p className="ops-field__error" id={`${id}-err`}>
          {error}
        </p>
      ) : null}
    </div>
  );
}

/** The ids a control inside {@link Field} should name in aria-describedby. */
export const describedBy = (id: string, { hint, error }: { hint?: unknown; error?: unknown }) => [hint ? `${id}-hint` : null, error ? `${id}-err` : null].filter(Boolean).join(" ") || undefined;

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={["ops-input", className].filter(Boolean).join(" ")} {...rest} />;
});
