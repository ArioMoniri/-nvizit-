import type { Lang } from "@/i18n";
import type { Department, RedScript } from "./schemas";

/** Department name for the patient: the api's name in the session language when sent, else Turkish. */
export function departmentName(d: Department, lang: Lang): string {
  return (lang !== "tr" && d.names?.[lang]) || d.name_tr;
}

/**
 * RED texts: `patient` in the session language (what the patient hears and reads) and `staff`, the
 * Turkish copy staff reads, or null when the api sent none for a non-Turkish session.
 */
export function redTexts(red: RedScript, lang: Lang): { patient: string; staff: string | null } {
  const patient = red.text ?? red.text_tr ?? "";
  const staff = red.staff_text_tr ?? (red.text !== undefined ? (red.text_tr ?? null) : lang === "tr" ? patient : null);
  return { patient, staff };
}

/** The consent text version where no setting names one (the pod; the BFF's TERMS_VERSION default). */
export const DEFAULT_TERMS_VERSION = "kvkk-aydinlatma-v2";

/**
 * terms_version recorded with a consent: Turkish keeps the configured version; other languages add
 * `:<lang>` so the ledger says which translation the hashed text was.
 */
export function termsVersionFor(base: string, lang: Lang): string {
  return lang === "tr" ? base : `${base}:${lang}`;
}
