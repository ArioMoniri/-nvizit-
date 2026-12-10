"use client";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { FieldShell } from "./TextField";
import { LOCALE } from "../format";

export type NumberUnitFieldProps = {
  label: ReactNode;
  /** Unit shown inside the field, e.g. "°C", "mmHg", "kg". */
  unit: string;
  value: number | null;
  /** Receives the parsed number, or null when the text is empty, invalid, ambiguous or out of range. */
  onChange: (value: number | null) => void;
  /** Called with false whenever the field shows an error (so the parent can disable "Devam"). */
  onValidityChange?: (valid: boolean) => void;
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
  /** Validation messages; Turkish defaults (`NUMBER_MESSAGES_TR`). */
  messages?: Partial<NumberUnitMessages>;
};

/** Texts the field shows; `fmt` numbers are already formatted (decimal comma, no grouping). */
export type NumberUnitMessages = {
  invalid: string;
  ambiguous: (suggestion: string) => string;
  between: (min: string, max: string) => string;
  atLeast: (min: string) => string;
  atMost: (max: string) => string;
  use: (suggestion: string) => string;
};

export const NUMBER_MESSAGES_TR: NumberUnitMessages = {
  invalid: "Lütfen yalnızca sayı girin (örneğin 37,5).",
  ambiguous: (s) => `Ondalık için virgül kullanın. ${s} mi demek istediniz?`,
  between: (min, max) => `Değer ${min} ile ${max} arasında olmalı.`,
  atLeast: (min) => `Değer en az ${min} olmalı.`,
  atMost: (max) => `Değer en fazla ${max} olmalı.`,
  use: (s) => `${s} kullan`,
};

const toText = (n: number | null, digits: number) =>
  n === null || !Number.isFinite(n)
    ? ""
    : new Intl.NumberFormat(LOCALE, { useGrouping: false, maximumFractionDigits: digits }).format(n);

export type ClinicalParse =
  | { kind: "empty" }
  | { kind: "ok"; value: number }
  /** Not a number at all. */
  | { kind: "invalid" }
  /** A dot that cannot be a tr-TR thousands separator (e.g. "37.5"); `suggestion` is the decimal reading to confirm. */
  | { kind: "ambiguous"; suggestion: number };

/**
 * Parses a number typed in tr-TR: the comma is the decimal separator and the dot groups thousands
 * ("1.000" is one thousand, "1.200,5" is 1200.5, "37,5" is 37.5). A dot that is not a valid
 * thousands separator ("37.5", "0.500") is ambiguous and must be confirmed, never guessed.
 */
export function parseClinicalInput(raw: string): ClinicalParse {
  const s = raw.trim().replace(/[\s\u00a0\u202f]/g, "");
  if (!s) return { kind: "empty" };
  if (/^-?\d+(,\d+)?$/.test(s)) return { kind: "ok", value: Number(s.replace(",", ".")) };
  // Thousands grouped with dots: 1–3 leading digits (not a lone 0), then groups of exactly three.
  if (/^-?[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/.test(s)) return { kind: "ok", value: Number(s.replace(/\./g, "").replace(",", ".")) };
  if (/^-?\d+\.\d+$/.test(s)) return { kind: "ambiguous", suggestion: Number(s) };
  return { kind: "invalid" };
}

/** tr-TR number parsing (see `parseClinicalInput`): null when empty, NaN when invalid or ambiguous. */
export function parseClinicalNumber(raw: string): number | null {
  const r = parseClinicalInput(raw);
  if (r.kind === "empty") return null;
  return r.kind === "ok" ? r.value : Number.NaN;
}

/** Clinical number entry: no digit grouping shown, decimal comma, number + unit kept on one line.
 *  Invalid, ambiguous or out-of-range text reports `null` (and `onValidityChange(false)`) so the
 *  parent never keeps a stale value behind a visible error. */
export function NumberUnitField({ label, unit, value, onChange, onValidityChange, min, max, digits = 1, hint, error, size = "md", id, name, required, className, messages }: NumberUnitFieldProps) {
  const m = { ...NUMBER_MESSAGES_TR, ...messages };
  const autoId = useId();
  const fieldId = id ?? autoId;
  const [text, setText] = useState(() => toText(value, digits));
  const [localError, setLocalError] = useState<string | null>(null);
  const [suggestion, setSuggestion] = useState<number | null>(null);
  const emitted = useRef<number | null>(value);

  useEffect(() => {
    // Only resync when the controlled value changes from outside (not our own emissions).
    if (value === emitted.current) return;
    emitted.current = value;
    setText(toText(value, digits));
    setLocalError(null);
    setSuggestion(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, digits]);

  const emit = (n: number | null, valid: boolean) => {
    emitted.current = n;
    onChange(n);
    onValidityChange?.(valid);
  };

  const commit = (raw: string) => {
    setText(raw);
    const r = parseClinicalInput(raw);
    setSuggestion(r.kind === "ambiguous" ? r.suggestion : null);
    if (r.kind === "empty") {
      setLocalError(null);
      emit(null, !required);
    } else if (r.kind === "invalid") {
      setLocalError(m.invalid);
      emit(null, false);
    } else if (r.kind === "ambiguous") {
      setLocalError(m.ambiguous(toText(r.suggestion, digits)));
      emit(null, false);
    } else if ((min !== undefined && r.value < min) || (max !== undefined && r.value > max)) {
      setLocalError(rangeMessage(m, min, max, digits));
      emit(null, false);
    } else {
      setLocalError(null);
      emit(r.value, true);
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
      {suggestion !== null && !error ? (
        <button type="button" className="ov-numunit__suggest" onClick={() => commit(toText(suggestion, Math.max(digits, 3)))}>
          {m.use(toText(suggestion, Math.max(digits, 3)))}
        </button>
      ) : null}
    </FieldShell>
  );
}

function rangeMessage(m: NumberUnitMessages, min: number | undefined, max: number | undefined, digits: number): string {
  const f = (n: number) => toText(n, digits);
  if (min !== undefined && max !== undefined) return m.between(f(min), f(max));
  if (min !== undefined) return m.atLeast(f(min));
  return m.atMost(f(max ?? 0));
}
