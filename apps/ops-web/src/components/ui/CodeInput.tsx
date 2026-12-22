"use client";
import { useState, type InputHTMLAttributes } from "react";

const LENGTH = 6;

/**
 * The six digits of a one-time code, drawn as six boxes. It is one real input underneath (one label,
 * one value, the platform's one-time-code autofill and paste), so a pasted "123 456" or "123-456" lands
 * whole: everything but digits is dropped and the rest cut at six.
 */
export function CodeInput({
  id,
  value,
  onChange,
  className,
  ...rest
}: { id: string; value: string; onChange: (digits: string) => void } & Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "id">) {
  const [focused, setFocused] = useState(false);
  const toEnd = (el: HTMLInputElement) => {
    const n = el.value.length;
    if (el.selectionStart !== n || el.selectionEnd !== n) el.setSelectionRange(n, n);
  };
  const active = Math.min(value.length, LENGTH - 1);
  return (
    <span className={["ops-otp", focused ? "is-focused" : null, className].filter(Boolean).join(" ")}>
      <input
        id={id}
        className="ops-otp__input"
        type="text"
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]{6}"
        spellCheck={false}
        required
        value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, LENGTH))}
        onFocus={(e) => {
          setFocused(true);
          toEnd(e.currentTarget);
        }}
        onBlur={() => setFocused(false)}
        onSelect={(e) => toEnd(e.currentTarget)}
        {...rest}
      />
      <span className="ops-otp__cells" aria-hidden="true">
        {Array.from({ length: LENGTH }, (_, i) => (
          <span key={i} className={["ops-otp__cell", value[i] ? "is-filled" : null, focused && i === active ? "is-active" : null].filter(Boolean).join(" ")}>
            {value[i] ?? ""}
          </span>
        ))}
      </span>
    </span>
  );
}
