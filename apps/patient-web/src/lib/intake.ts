import { api } from "./api";

/**
 * Uploads one spoken utterance to `/recordings/intake`. Best effort: any failure (no audio,
 * consent_required, invalid_screen, network) is swallowed and never blocks the interview.
 */
export async function uploadIntake(sessionId: string, audio: Promise<Blob | null>): Promise<void> {
  try {
    const blob = await audio;
    if (!blob || blob.size === 0) return;
    await api.intakeRecording(sessionId, blob);
  } catch {
    // best effort
  }
}
