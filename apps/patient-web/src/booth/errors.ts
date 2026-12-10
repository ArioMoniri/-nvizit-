import { ApiError } from "@/lib/api";
import { tr } from "@/i18n/tr";

/** Patient-safe error text: the server's message_tr when present, otherwise a calm generic line. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.messageTr) return e.messageTr;
    if (e.code === "network") return tr.common.errorNetwork;
    if (e.status === 401) return tr.common.sessionExpired;
  }
  return tr.common.errorGeneric;
}
