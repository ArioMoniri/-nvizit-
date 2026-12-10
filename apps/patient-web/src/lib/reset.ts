import { api } from "./api";

export const NARRATIVE_KEY = "onvizit.narrative";
export const RECORDING_KEY = "onvizit.readback_recording";

/** End of a patient's turn at the booth: drop every cookie and client-side trace, reload to P1. */
export async function resetBooth(): Promise<void> {
  try {
    await api.reset();
  } catch {
    // The cookies expire on their own (10 min idle); never keep the patient's screen up on failure.
  }
  try {
    window.sessionStorage.clear();
    window.localStorage.clear();
  } catch {
    // storage unavailable
  }
  window.location.replace("/");
}
