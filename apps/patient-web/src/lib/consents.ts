import { CONSENT_SCOPES, type ConsentScope } from "./schemas";

/**
 * Consents granted on P2, kept for this patient's session only (sessionStorage, wiped at reset)
 * so the booth can hide voice mode and list the consents on the signed summary.
 */
export const CONSENTS_KEY = "onvizit.consents";

export function readConsents(): ConsentScope[] | null {
  try {
    const raw = window.sessionStorage.getItem(CONSENTS_KEY);
    if (!raw) return null;
    const v: unknown = JSON.parse(raw);
    return Array.isArray(v) ? v.filter((x): x is ConsentScope => (CONSENT_SCOPES as readonly string[]).includes(x)) : null;
  } catch {
    return null;
  }
}

export function writeConsents(scopes: ConsentScope[]): void {
  try {
    window.sessionStorage.setItem(CONSENTS_KEY, JSON.stringify(scopes));
  } catch {
    // storage unavailable: voice stays hidden (safe default)
  }
}
