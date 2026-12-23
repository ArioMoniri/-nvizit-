import { credentialsMode } from "@onvizit/ui/runtime";
import { api, ApiError } from "@/lib/api";

/**
 * #425: a voice that could not be heard goes to the admin's "Kiosk hataları" page (`POST /booth/errors`, ids
 * and codes only), so a pod whose clips answer 503 is seen the first time, not from a patient's word. One
 * report per cause and address kind every half minute: a broken pod cannot flood the table (the api limits a
 * kiosk to 20 reports a minute anyway).
 *
 * `clip_unplayable`: a stored clip did not play (its HTTP status is looked up for the report);
 * `audio_unplayable`: a live clip did not play; `tts_failed`: live speech did not answer;
 * `audio_blocked`: the browser refused the sound twice (no touch); `audio_silent`: the line stayed silent.
 */
export type VoiceFailure = "clip_unplayable" | "audio_unplayable" | "tts_failed" | "audio_blocked" | "audio_silent";

const EVERY_MS = 30_000;
const last = new Map<string, number>();

/** The address as the report keeps it: the path only (no query, no host). */
function pathOf(url: string): string {
  if (typeof window !== "undefined") {
    try {
      return new URL(url, window.location.href).pathname;
    } catch {
      return "/api/v1/clips";
    }
  }
  // No page (tests, server render): the path of the address as written, without scheme, host or query.
  const path = url.replace(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]*/i, "").split(/[?#]/, 1)[0] ?? "";
  return path.startsWith("/") ? path : "/api/v1/clips";
}

export function reportVoiceFailure(code: VoiceFailure, url: string, method: "GET" | "POST", err: unknown, lookUp = false): void {
  const path = pathOf(url);
  const kind = `${code}:${path.startsWith("/api/v1/clips/") ? "clip" : path}`;
  const now = Date.now();
  if ((last.get(kind) ?? -Infinity) > now - EVERY_MS) return;
  last.set(kind, now);
  void (async () => {
    let status = err instanceof ApiError ? err.status : 0;
    if (lookUp && status === 0 && typeof fetch === "function") {
      // The media element does not say why: one plain request of the same address does (404, 503, ...).
      try {
        status = (await fetch(url, { credentials: credentialsMode(), cache: "no-store" })).status;
      } catch {
        status = 0;
      }
    }
    await api.reportError({ error_class: "client", endpoint: path, method, code, status: status >= 200 && status <= 599 ? status : 0 });
  })().catch(() => undefined);
}

/** Tests only. */
export function resetVoiceReportsForTests(): void {
  last.clear();
}
