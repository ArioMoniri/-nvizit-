"use client";
import { useEffect, useId, useState, type ReactNode } from "react";
import { FieldShell } from "./TextField";
import { LOCALE } from "../format";

export type NumberUnitFieldProps = {
  label: ReactNode;
  /** Unit shown inside the field, e.g. "°C", "mmHg", "kg". */
  unit: string;
  value: number | null;
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  /** Maximum fraction digits accepted and shown. */
  digits?: number;
  hint?: ReactNode;
  error?: ReactNode;
  size?: "md" | "lg";
  id?: string;
  name?: string;
  required?: boolean;
  className?: string;
};

const toText = (n: number | null, digits: number) =>
  n === null || !Number.isFinite(n)
    ? ""
    : new Intl.NumberFormat(LOCALE, { useGrouping: false, maximumFractionDigits: digits }).format(n);

/** Parses Turkish (comma) or dot decimals; rejects grouping. */
export function parseClinicalNumber(raw: string): number | null {
  const s = raw.trim().replace(/\s/g, "").replace(",", ".");
  if (!s) return null;
  if (!/^-?\d+(\.\d+)?$/.test(s)) return Number.NaN;
  return Number(s);
}

/** Clinical number entry: no digit grouping, decimal comma, number + unit kept on one line. */
export function NumberUnitField({ label, unit, value, onChange, min, max, digits = 1, hint, error, size = "md", id, name, required, className }: NumberUnitFieldProps) {
  const autoId = useId();
  const fieldId = id ?? autoId;
  const [text, setText] = useState(() => toText(value, digits));
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    const parsed = parseClinicalNumber(text);
    if (parsed !== value) setText(toText(value, digits));
    // Only resync when the controlled value changes from outside.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, digits]);

  const commit = (raw: string) => {
    setText(raw);
    const n = parseClinicalNumber(raw);
    if (n === null) {
      setLocalError(null);
      onChange(null);
    } else if (Number.isNaN(n)) {
      setLocalError("Lütfen yalnızca sayı girin (örneğin 37,5).");
    } else if ((min !== undefined && n < min) || (max !== undefined && n > max)) {
      setLocalError(`Değer ${toText(min ?? n, digits)} ile ${toText(max ?? n, digits)} arasında olmalı.`);
      onChange(n);
    } else {
      setLocalError(null);
      onChange(n);
    }
  };

  const shownError = error ?? localError;
  const describedBy = [hint ? `${fieldId}-hint` : null, shownError ? `${fieldId}-err` : null, `${fieldId}-unit`].filter(Boolean).join(" ");
  return (
    <FieldShell id={fieldId} label={label} hint={hint} error={shownError} size={size} className={className}>
      <div className="ov-numunit">
        <input
          id={fieldId}
          name={name}
          className="ov-field__control ov-numunit__input"
          inputMode="decimal"
          autoComplete="off"
          required={required}
          value={text}
          aria-invalid={shownError ? true : undefined}
          aria-describedby={describedBy}
          onChange={(e) => commit(e.target.value)}
        />
        <span id={`${fieldId}-unit`} className="ov-numunit__unit" style={{ whiteSpace: "nowrap" }}>
          {unit}
        </span>
      </div>
    </FieldShell>
  );
}
