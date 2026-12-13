import { ApiError } from "@/lib/api";
import { DICTS, isLang, type Dict } from "@/i18n";
import { tr } from "@/i18n/tr";

/**
 * Patient-safe error text in the screen's language: the server's `message` when it is in that language
 * (non-Turkish sessions), its Turkish `message_tr` on Turkish screens, else a calm generic line.
 */
export function errorText(e: unknown, t: Dict = tr): string {
  if (e instanceof ApiError) {
    const p = e.patient;
    if (p && isLang(p.language) && DICTS[p.language] === t) return p.text;
    if (e.messageTr && t === tr) return e.messageTr;
    if (e.code === "network") return t.common.errorNetwork;
    if (e.status === 401) return t.common.sessionExpired;
  }
  return t.common.errorGeneric;
}

/**
 * Sim review r11 (M1): a server error the api marks not retryable (an unexpected failure, `retryable:
 * false`) is not offered again; the patient is offered the staff call (the existing "Görevli çağır").
 */
export function needsStaff(e: unknown): boolean {
  return e instanceof ApiError && e.status >= 500 && !e.retryable;
}
