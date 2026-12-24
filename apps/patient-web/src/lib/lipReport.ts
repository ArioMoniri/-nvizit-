import { api } from "@/lib/api";

/**
 * Why a line of Viva's played without its lip-synced video (owner: "lip-synced clips don't play"). The booth
 * says it, so a pod is diagnosed from the admin's "Kiosk hataları" page (`POST /booth/errors`, codes only, no
 * text) and from the kiosk's console, not guessed from outside.
 *
 * Reported to the admin (a pod fault): `lip_no_index` the pod's `/media/mascot/lines/index.json` is missing or
 * unreadable; `lip_key_mismatch` the voice that played is not the clip the video was made for; `lip_late` the
 * video could not follow the voice in time (`LATE_MS`); `lip_load_error` the video file did not load (its HTTP
 * status is looked up). Console only (expected on any pod): `lip_not_in_index` the line has no video yet;
 * `lip_stale` its voice was regenerated after the video was made (owner decision 110).
 */
export type LipFallback = "no_index" | "key_mismatch" | "late" | "load_error" | "not_in_index" | "stale";

const TO_ADMIN: ReadonlySet<LipFallback> = new Set(["no_index", "key_mismatch", "late", "load_error"]);
const EVERY_MS = 30_000;
const last = new Map<LipFallback, number>();
export const LINES_ENDPOINT = "/media/mascot/lines";

/** `key` is the line's clip-key prefix (12 hex, never the text) for the console; `url` a video to look up. */
export function reportLipFallback(reason: LipFallback, key?: string | null, url?: string): void {
  if (typeof console !== "undefined") console.info(`[viva-lips] line video not played: ${reason}${key ? ` ${key.slice(0, 12)}` : ""}`);
  if (!TO_ADMIN.has(reason)) return;
  const now = Date.now();
  // A booth without the folder (the cloud product) has no index by design: said once a page, not every line.
  if (last.has(reason) && (reason === "no_index" || (last.get(reason) ?? -Infinity) > now - EVERY_MS)) return;
  last.set(reason, now);
  void (async () => {
    let status = 0;
    if (url && typeof fetch === "function") {
      try {
        status = (await fetch(url, { method: "HEAD", cache: "no-store", credentials: "same-origin" })).status;
      } catch {
        status = 0;
      }
    }
    await api.reportError({ error_class: "client", endpoint: LINES_ENDPOINT, method: "GET", code: `lip_${reason}`, status: status >= 200 && status <= 599 ? status : 0 });
  })().catch(() => undefined);
}

/** Tests only. */
export function resetLipReportsForTests(): void {
  last.clear();
}
