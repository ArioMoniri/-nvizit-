import { createElement, type ReactElement } from "react";

/** All formatting is Turkish (tr-TR) and, for clock values, Europe/Istanbul unless told otherwise. */
export const LOCALE = "tr-TR";
export const TIME_ZONE = "Europe/Istanbul";
export const NBSP = " ";

type DateInput = Date | string | number;
const toDate = (d: DateInput): Date => (d instanceof Date ? d : new Date(d));

export type PercentOptions = {
  /** Fraction digits; defaults to 0. */
  digits?: number;
  /** Input scale: `ratio` (0.82) or `percent` (82). Defaults to `ratio`. */
  scale?: "ratio" | "percent";
};

/** `0.82` → `%82`. Turkish puts the percent sign before the number. */
export function fmtPercent(value: number, opts: PercentOptions = {}): string {
  if (!Number.isFinite(value)) return "—";
  const { digits = 0, scale = "ratio" } = opts;
  const ratio = scale === "percent" ? value / 100 : value;
  return new Intl.NumberFormat(LOCALE, {
    style: "percent",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(ratio);
}

/** `14:20`, 24-hour clock. */
export function fmtTime(value: DateInput, opts: { timeZone?: string; seconds?: boolean } = {}): string {
  const d = toDate(value);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat(LOCALE, {
    hour: "2-digit",
    minute: "2-digit",
    second: opts.seconds ? "2-digit" : undefined,
    hourCycle: "h23",
    timeZone: opts.timeZone ?? TIME_ZONE,
  }).format(d);
}

/** `9 Aralık 2026`. Pass `withWeekday` for `9 Aralık 2026 Çarşamba`. */
export function fmtDate(value: DateInput, opts: { timeZone?: string; withWeekday?: boolean; withYear?: boolean } = {}): string {
  const d = toDate(value);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat(LOCALE, {
    day: "numeric",
    month: "long",
    year: opts.withYear === false ? undefined : "numeric",
    weekday: opts.withWeekday ? "long" : undefined,
    timeZone: opts.timeZone ?? TIME_ZONE,
  }).format(d);
}

/** `9 Aralık 2026 14:20`. */
export function fmtDateTime(value: DateInput, opts: { timeZone?: string } = {}): string {
  return `${fmtDate(value, opts)} ${fmtTime(value, opts)}`;
}

/** Plain number in Turkish style with grouping (`12.480`), for counts. */
export function fmtNumber(value: number, opts: { digits?: number; compact?: boolean } = {}): string {
  if (!Number.isFinite(value)) return "—";
  return new Intl.NumberFormat(LOCALE, {
    maximumFractionDigits: opts.digits ?? 0,
    minimumFractionDigits: opts.digits && opts.digits > 0 ? Math.min(opts.digits, 1) : 0,
    notation: opts.compact ? "compact" : "standard",
  }).format(value);
}

/**
 * Clinical value as text: no digit grouping (`1200 mg`, never `1.200 mg`), decimal comma,
 * number and unit joined by a non-breaking space.
 */
export function fmtClinicalText(value: number, unit?: string, opts: { digits?: number } = {}): string {
  if (!Number.isFinite(value)) return "—";
  const n = new Intl.NumberFormat(LOCALE, {
    useGrouping: false,
    maximumFractionDigits: opts.digits ?? 2,
    minimumFractionDigits: opts.digits ?? 0,
  }).format(value);
  if (!unit) return n;
  if (unit === "%") return `%${n}`;
  return `${n}${NBSP}${unit}`;
}

/** Clinical value wrapped in a `white-space: nowrap` span so number and unit never split across lines. */
export function fmtClinical(value: number, unit?: string, opts: { digits?: number } = {}): ReactElement {
  return createElement(
    "span",
    { className: "ov-nowrap ov-num", style: { whiteSpace: "nowrap" }, "data-unit": unit },
    fmtClinicalText(value, unit, opts),
  );
}

export type DeltaMeaning = "good-up" | "good-down" | "neutral";
export type DeltaTone = "good" | "bad" | "neutral";

/** `+3` → `▲ 3 puan`, `-2` → `▼ 2 puan`, `0` → `= değişmedi`. Direction only; tone comes from `deltaTone`. */
export function fmtDeltaPoints(delta: number, opts: { digits?: number; unit?: string } = {}): string {
  if (!Number.isFinite(delta)) return "—";
  const unit = opts.unit ?? "puan";
  const abs = Math.abs(delta);
  // Thousands grouped like every other figure on a dashboard: `▲ 3.800 ms`.
  const n = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: opts.digits ?? 0 }).format(abs);
  if (Number(n.replace(/\./g, "").replace(",", ".")) === 0) return "= değişmedi";
  return `${delta > 0 ? "▲" : "▼"} ${n}${NBSP}${unit}`;
}

/** Colour a delta by what it means, not by its direction. */
export function deltaTone(delta: number, meaning: DeltaMeaning): DeltaTone {
  if (!Number.isFinite(delta) || delta === 0 || meaning === "neutral") return "neutral";
  const up = delta > 0;
  return (meaning === "good-up") === up ? "good" : "bad";
}

/** Screen-reader sentence for a change over time: `3 puan arttı`, `3.800 ms azaldı`. */
export function describeDelta(delta: number, opts: { digits?: number; unit?: string } = {}): string {
  const unit = opts.unit ?? "puan";
  if (!Number.isFinite(delta) || delta === 0) return "değişmedi";
  const n = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: opts.digits ?? 0 }).format(Math.abs(delta));
  return `${n} ${unit} ${delta > 0 ? "arttı" : "azaldı"}`;
}

/** `az önce`, `3 dk. önce`, `2 sa. önce`, `dün`, `5 gün önce`; falls back to `fmtDate` beyond 30 days. */
export function fmtRelativeAge(value: DateInput, now: DateInput = new Date()): string {
  const d = toDate(value);
  const n = toDate(now);
  if (Number.isNaN(d.getTime()) || Number.isNaN(n.getTime())) return "—";
  const sec = Math.round((d.getTime() - n.getTime()) / 1000);
  const abs = Math.abs(sec);
  if (abs < 45) return sec <= 0 ? "az önce" : "birazdan";
  const rtf = new Intl.RelativeTimeFormat(LOCALE, { numeric: "auto", style: "short" });
  if (abs < 3600) return rtf.format(Math.round(sec / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(sec / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(sec / 86400), "day");
  return fmtDate(d);
}

/** Duration in a compact Turkish form: `4 dk 20 sn`, `1 sa 5 dk`. */
export function fmtDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s}${NBSP}sn`;
  const m = Math.floor(s / 60);
  const rs = s % 60;
  if (m < 60) return rs ? `${m}${NBSP}dk ${rs}${NBSP}sn` : `${m}${NBSP}dk`;
  const h = Math.floor(m / 60);
  const rm = m % 60;
  return rm ? `${h}${NBSP}sa ${rm}${NBSP}dk` : `${h}${NBSP}sa`;
}

/**
 * Turkish locative suffix for a number or clock string as it is read aloud:
 * `14:20:05` → `'te` (beş), `14:20` → `'de` (yirmi), `14:30` → `'da` (otuz), `14:00` → `'te` (on dört), `100` → `'de` (yüz).
 */
export function locativeSuffix(value: string | number): string {
  let s = String(value).trim();
  if (s.includes(":")) {
    const parts = s.split(":");
    while (parts.length > 1 && /^0+$/.test(parts[parts.length - 1]!)) parts.pop();
    s = String(Number(parts[parts.length - 1]));
  }
  const digits = s.replace(/\D/g, "").replace(/^0+(?=\d)/, "");
  if (!digits || digits === "0") return "'da";
  const units: Record<string, string> = { "1": "'de", "2": "'de", "3": "'te", "4": "'te", "5": "'te", "6": "'da", "7": "'de", "8": "'de", "9": "'da" };
  const tens: Record<string, string> = { "1": "'da", "2": "'de", "3": "'da", "4": "'ta", "5": "'de", "6": "'ta", "7": "'te", "8": "'de", "9": "'da" };
  const last = digits.slice(-1);
  if (last !== "0") return units[last]!;
  const t = digits.length > 1 ? digits.slice(-2, -1) : "0";
  if (t !== "0") return tens[t]!;
  // ...00 reads "yüz", ...000 "bin", million "milyon": all take 'de except milyon/milyar ('da).
  if (/0{6}$/.test(digits)) return "'da";
  return "'de";
}
