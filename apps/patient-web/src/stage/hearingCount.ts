import { api, ApiError } from "@/lib/api";
import type { HearingKey } from "./hearing";

/** The kind the panel counts for each of her hearing lines (`POST /sessions/{id}/hearing`, issue 396). */
export const HEARING_KIND: Record<HearingKey, "far" | "close" | "noisy" | "unclear"> = {
  hearing_far: "far",
  hearing_close: "close",
  hearing_noisy: "noisy",
  hearing_unclear: "unclear",
  // Too quiet is counted with too far: the panel's kinds are unchanged (the api takes these four).
  hearing_quiet: "far",
};

/** Set once the api answers 404: an api without the count; the booth stops asking for this page's life. */
let absent = false;

/**
 * Count one hearing prompt she said, for the admin panel's "Duyma uyarıları" (per kind and kiosk). Only the
 * kind is sent: no audio, no words, nothing of the patient. Fire and forget: a failure never reaches the
 * patient, and an api that has no such endpoint (404) is not asked again.
 */
export async function countHearing(sessionId: string, key: HearingKey): Promise<void> {
  if (absent) return;
  try {
    await api.hearing(sessionId, HEARING_KIND[key]);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) absent = true;
  }
}

/** Tests: forget that the api had no count. */
export function resetHearingCount(): void {
  absent = false;
}
