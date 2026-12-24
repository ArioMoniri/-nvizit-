import type { Dict, Lang } from "@/i18n";
import { ApiError } from "@/lib/api";

/**
 * Owner decision 168 (2026-12-23) on this kit: the T.C. lines the patient can act on stay (the number looks
 * wrong, no appointment found, time ran out, the appointment is gone); every failure the patient cannot fix —
 * too many attempts, connection, server or start failure, another department, open on another booth, the
 * kiosk refused, anything unknown — shows one calm screen: "Şu anda devam edemiyoruz." / "Lütfen bir
 * görevliye başvurun.", a large "Başa dön", a small "Kod: {kod}" line with the admin panel's reference code
 * ("Kiosk hataları"), and a return to the start after 30 s. No staff call; no code, count, status or English.
 */
export const HALT_RETURN_S = 30;

export type LookupRoute = "invalid" | "notFound" | "halt";
export type StartRoute = "exists" | "busy" | "completed" | "expired" | "gone" | "halt";

/** The lookup's refusal: the signed line the patient can act on, or the calm screen. */
export function lookupRoute(e: unknown): LookupRoute {
  const code = e instanceof ApiError ? e.code : "";
  if (code === "tc_invalid") return "invalid";
  if (code === "lookup_no_result") return "notFound";
  return "halt";
}

/** The session start's refusal: a filled pre-visit, the signed lines that send back to the number, or the calm screen. */
export function startRoute(e: unknown): StartRoute {
  const code = e instanceof ApiError ? e.code : "";
  // One pre-visit per appointment: a completed one (its line and "Başa dön" only); a reopened one asks first.
  if (code === "previsit_done") return "completed";
  if (code === "previsit_exists") return "exists";
  // Open on another booth (a reset booth or a new cookie): offered to go on here, never a dead end (kit 3f.2).
  if (code === "previsit_busy") return "busy";
  if (code === "lookup_expired") return "expired";
  if (code === "choice_unknown" || code === "not_found") return "gone";
  return "halt";
}

/** Decision 168 signed the Turkish lines only; en/ar/ru are drafts held for the owner and never shown. */
export const BOOTH_ERRORS_SIGNED_168: Readonly<Record<string, number>> = { "halt.title": 168, "halt.body": 168, "halt.home": 168, "halt.code": 168, completed: 168 };
export const SIGNED_168_LANGS: ReadonlySet<Lang> = new Set<Lang>(["tr"]);

export function haltSigned(key: string, lang: Lang): boolean {
  return SIGNED_168_LANGS.has(lang) && Object.hasOwn(BOOTH_ERRORS_SIGNED_168, key);
}

export interface HaltLines {
  title: string;
  body: string;
  home: string;
  code: (k: string) => string;
}

/**
 * The calm screen's lines in `lang`. Until the owner signs the en/ar/ru drafts, those screens show signed lines
 * of this kit closest in meaning, in their own language: "Something small went wrong…" (`common.errorGeneric`),
 * "Please tell a staff member" (`red.title`), "Start again" (`stage.onboarding.restart`) and the code alone.
 */
export function haltLines(t: Dict, lang: Lang): HaltLines {
  const h = t.boothErrors.halt;
  if (["title", "body", "home", "code"].every((k) => haltSigned(`halt.${k}`, lang))) return h;
  return { title: t.common.errorGeneric, body: t.red.title, home: t.stage.onboarding.restart, code: (k) => k };
}

/** A completed pre-visit for the same appointment: decision 168's line where it is signed, else the signed `exists` line. */
export function completedLine(t: Dict, lang: Lang): string {
  return haltSigned("completed", lang) ? t.boothErrors.completed : t.stage.onboarding.exists;
}

/** The booth's own report when no server answer carried a reference (`POST /booth/errors`). */
export function reportOf(e: unknown, endpoint: string): { reference: string | null; report: { error_class: "network" | "client"; endpoint: string; method: "POST"; code: string; status: number } | null } {
  if (e instanceof ApiError && e.reference) return { reference: e.reference, report: null };
  const code = e instanceof ApiError ? e.code : "client_error";
  const status = e instanceof ApiError ? e.status : 0;
  return { reference: null, report: { error_class: code === "network" ? "network" : "client", endpoint, method: "POST", code, status } };
}
