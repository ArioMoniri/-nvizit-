"use client";
/**
 * The one filter bar of the Görüşmeler group (on-site spec 7983156093 C5): a date range (with the presets
 * "Son 24 saat", "Son 7 gün", "Son 30 gün"), the department and red, the same on Kayıtlar, Görüşme izleri,
 * Katılım ve bırakma and Araştırma dışa aktarımı. It is a plain GET form, so the filter is the page address;
 * the last one applied is kept in this tab (sessionStorage) and the side menu's links of the group carry it,
 * so moving between the four pages keeps the same range. Never a T.C. number or a name: days, a department
 * code and red only.
 */
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { useI18n } from "./i18n";

export const VISIT_PAGES: ReadonlyArray<string> = ["kayitlar", "izler", "katilim", "arastirma"];
/** The address names the bar owns. */
export const VISIT_KEYS = ["from", "to", "department", "red"] as const;
const STORE_KEY = "onvizit.admin.visitFilter";

export type Preset = "24h" | "7d" | "30d" | "custom";

/** `YYYY-MM-DD` of this browser's calendar day `days` before `now`. */
export function dayBefore(now: Date, days: number): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** The days a preset stands for. "Son 24 saat" is yesterday and today: the filters work in whole days. */
export function presetRange(preset: Exclude<Preset, "custom">, now: Date = new Date()): { from: string; to: string } {
  const back = preset === "24h" ? 1 : preset === "7d" ? 6 : 29;
  return { from: dayBefore(now, back), to: dayBefore(now, 0) };
}

/** Which preset a from/to pair is, or "custom". */
export function presetOf(from: string, to: string, now: Date = new Date()): Preset {
  for (const p of ["24h", "7d", "30d"] as const) {
    const r = presetRange(p, now);
    if (r.from === from && r.to === to) return p;
  }
  return "custom";
}

/** The filter last applied in this tab, as an address query (`?from=…&to=…`), or "". */
export function visitQuery(): string {
  try {
    const raw = window.sessionStorage.getItem(STORE_KEY);
    if (!raw) return "";
    const q = new URLSearchParams(raw);
    const out = new URLSearchParams();
    for (const k of VISIT_KEYS) {
      const v = q.get(k);
      if (v && (k === "red" ? v === "true" || v === "false" : /^[\w-]{1,64}$/.test(v))) out.set(k, v);
    }
    const s = out.toString();
    return s ? `?${s}` : "";
  } catch {
    return "";
  }
}

export function rememberVisitFilter(values: Partial<Record<(typeof VISIT_KEYS)[number], string>>): void {
  const q = new URLSearchParams();
  for (const k of VISIT_KEYS) if (values[k]) q.set(k, values[k]!);
  try {
    window.sessionStorage.setItem(STORE_KEY, q.toString());
  } catch {
    // private mode: the filter lasts for this page only
  }
}

type Props = {
  action: string;
  from: string;
  to: string;
  department?: string;
  /** The departments to choose from; leave out for a page without a department filter. */
  departments?: ReadonlyArray<{ code: string; name?: string | null }>;
  /** The red filter ("" any, "true", "false"); leave out for a page without one. */
  red?: string;
  /** The page's own extra fields, inside the same form. */
  children?: ReactNode;
  /** A page that filters in the browser instead of by address (Araştırma's range download). */
  onApply?: (values: { from: string; to: string }) => void;
};

export function VisitFilterBar({ action, from, to, department, departments, red, children, onApply }: Props) {
  const { t } = useI18n();
  const ids = useId();
  const [range, setRange] = useState({ from, to });
  const preset = range.from && range.to ? presetOf(range.from, range.to) : "custom";
  const choose = (p: Preset) => {
    if (p !== "custom") setRange(presetRange(p));
  };
  const submit = (e: FormEvent<HTMLFormElement>) => {
    const data = new FormData(e.currentTarget);
    const values = Object.fromEntries(VISIT_KEYS.map((k) => [k, String(data.get(k) ?? "")]));
    rememberVisitFilter(values);
    if (onApply) {
      e.preventDefault();
      onApply({ from: values.from ?? "", to: values.to ?? "" });
    }
  };
  return (
    <form className="onp-vfilter" method="get" action={action} role="search" aria-label={t("filter.bar")} onSubmit={submit}>
      <label className="onp-vfilter__field">
        <span>{t("filter.range")}</span>
        <select className="ov-input" value={preset} onChange={(e) => choose(e.currentTarget.value as Preset)} aria-describedby={`${ids}-n`}>
          <option value="24h">{t("filter.range.24h")}</option>
          <option value="7d">{t("filter.range.7d")}</option>
          <option value="30d">{t("filter.range.30d")}</option>
          <option value="custom">{t("filter.range.custom")}</option>
        </select>
      </label>
      <label className="onp-vfilter__field">
        <span>{t("filter.from")}</span>
        <input className="ov-input" type="date" name="from" value={range.from} onChange={(e) => {
            // Read now: the event is not there any more when the update runs.
            const value = e.currentTarget.value;
            setRange((r) => ({ ...r, from: value }));
          }} />
      </label>
      <label className="onp-vfilter__field">
        <span>{t("filter.to")}</span>
        <input className="ov-input" type="date" name="to" value={range.to} onChange={(e) => {
            // Read now: the event is not there any more when the update runs.
            const value = e.currentTarget.value;
            setRange((r) => ({ ...r, to: value }));
          }} />
      </label>
      {departments ? (
        <label className="onp-vfilter__field">
          <span>{t("filter.department")}</span>
          <select className="ov-input" name="department" defaultValue={department ?? ""}>
            <option value="">{t("filter.department.all")}</option>
            {departments.map((d) => (
              <option key={d.code} value={d.code}>
                {d.name ?? d.code}
              </option>
            ))}
            {department && !departments.some((d) => d.code === department) ? <option value={department}>{department}</option> : null}
          </select>
        </label>
      ) : null}
      {red !== undefined ? (
        <label className="onp-vfilter__field">
          <span>{t("filter.red")}</span>
          <select className="ov-input" name="red" defaultValue={red}>
            <option value="">{t("filter.red.all")}</option>
            <option value="true">{t("filter.red.only")}</option>
            <option value="false">{t("filter.red.none")}</option>
          </select>
        </label>
      ) : null}
      {children}
      <button type="submit" className="ops-btn ops-btn--primary ops-btn--sm onp-vfilter__go">
        {t("filter.apply")}
      </button>
      <p className="onp-vfilter__note" id={`${ids}-n`}>
        {t("filter.note")}
      </p>
    </form>
  );
}
