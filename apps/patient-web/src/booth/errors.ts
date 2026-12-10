import { ApiError } from "@/lib/api";
import type { Dict } from "@/i18n";
import { tr } from "@/i18n/tr";

/**
 * Patient-safe error text in the screen's language. The server's `message_tr` is Turkish, so it is
 * shown only on Turkish screens; other languages get a calm generic line from their dictionary.
 */
export function errorText(e: unknown, t: Dict = tr): string {
  if (e instanceof ApiError) {
    if (e.messageTr && t === tr) return e.messageTr;
    if (e.code === "network") return t.common.errorNetwork;
    if (e.status === 401) return t.common.sessionExpired;
  }
  return t.common.errorGeneric;
}
