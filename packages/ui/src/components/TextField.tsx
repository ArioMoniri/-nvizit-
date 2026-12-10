"use client";
import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

type Common = {
  label: ReactNode;
  hint?: ReactNode;
  /** Error message; sets aria-invalid and is announced. */
  error?: ReactNode;
  size?: "md" | "lg";
};

export type TextFieldProps = Common &
  (
    | ({ multiline?: false } & Omit<InputHTMLAttributes<HTMLInputElement>, "size">)
    | ({ multiline: true; rows?: number } & TextareaHTMLAttributes<HTMLTextAreaElement>)
  );

export function FieldShell({
  id,
  label,
  hint,
  error,
  size = "md",
  className,
  children,
}: Common & { id: string; className?: string; children: ReactNode }) {
  return (
    <div className={cx("ov-field", `ov-field--${size}`, error ? "is-invalid" : null, className)}>
      <label className="ov-field__label" htmlFor={id}>
        {label}
      </label>
      {children}
      {hint ? (
        <p id={`${id}-hint`} className="ov-field__hint">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={`${id}-err`} className="ov-field__error" role="alert">
          <Icon name="alert" size={16} />
          <span>{error}</span>
        </p>
      ) : null}
    </div>
  );
}

export const TextField = forwardRef<HTMLInputElement | HTMLTextAreaElement, TextFieldProps>(function TextField(props, ref) {
  const autoId = useId();
  const { label, hint, error, size = "md", className, id, ...rest } = props as TextFieldProps & { className?: string; id?: string };
  const fieldId = id ?? autoId;
  const describedBy = [hint ? `${fieldId}-hint` : null, error ? `${fieldId}-err` : null].filter(Boolean).join(" ") || undefined;
  return (
    <FieldShell id={fieldId} label={label} hint={hint} error={error} size={size} className={className}>
      {"multiline" in rest && rest.multiline ? (
        (() => {
          const { multiline: _m, ...ta } = rest;
          return (
            <textarea
              ref={ref as React.Ref<HTMLTextAreaElement>}
              id={fieldId}
              className="ov-field__control ov-field__control--multi"
              aria-invalid={error ? true : undefined}
              aria-describedby={describedBy}
              {...ta}
            />
          );
        })()
      ) : (
        (() => {
          const { multiline: _m, ...inp } = rest as { multiline?: false } & InputHTMLAttributes<HTMLInputElement>;
          return (
            <input
              ref={ref as React.Ref<HTMLInputElement>}
              id={fieldId}
              className="ov-field__control"
              aria-invalid={error ? true : undefined}
              aria-describedby={describedBy}
              {...inp}
            />
          );
        })()
      )}
    </FieldShell>
  );
});
