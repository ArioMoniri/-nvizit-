"use client";
import { useId, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";

export function TextField({
  label,
  error,
  hint,
  className,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string | null; hint?: string }) {
  const id = useId();
  return (
    <div className={["pw-field", className].filter(Boolean).join(" ")}>
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-invalid={!!error || undefined} aria-describedby={error || hint ? `${id}-d` : undefined} {...rest} />
      {error || hint ? (
        <p id={`${id}-d`} className={error ? "pw-field__error" : "pw-field__hint"}>
          {error ?? hint}
        </p>
      ) : null}
    </div>
  );
}

export function TextArea({ label, className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string }) {
  const id = useId();
  return (
    <div className={["pw-field", className].filter(Boolean).join(" ")}>
      <label htmlFor={id}>{label}</label>
      <textarea id={id} {...rest} />
    </div>
  );
}

export function Checkbox({
  checked,
  onChange,
  children,
  hint,
  required,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  children: ReactNode;
  hint?: string;
  required?: boolean;
}) {
  const id = useId();
  return (
    <div className="pw-check">
      <input id={id} type="checkbox" checked={checked} required={required} aria-describedby={hint ? `${id}-h` : undefined} onChange={(e) => onChange(e.target.checked)} />
      <label htmlFor={id}>
        <span className="pw-check__box" aria-hidden="true" />
        <span className="pw-check__text">{children}</span>
      </label>
      {hint ? (
        <p id={`${id}-h`} className="pw-check__hint">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

/** Number + unit; digits only, no grouping. The unit sits in a nowrap span. */
export function NumberUnitField({
  label,
  value,
  onChange,
  unit,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  unit: string | null;
}) {
  const id = useId();
  return (
    <div className="pw-field pw-number">
      <label htmlFor={id}>{label}</label>
      <div className="pw-number__row">
        <input
          id={id}
          inputMode="decimal"
          autoComplete="off"
          value={value}
          onChange={(e) => onChange(e.target.value.replace(/[^0-9,.]/g, ""))}
        />
        {unit ? <span className="pw-number__unit">{unit}</span> : null}
      </div>
    </div>
  );
}
