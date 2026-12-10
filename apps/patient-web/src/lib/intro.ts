/**
 * "How it works" intro, seen once per patient session. Kept in sessionStorage, which `resetBooth`
 * wipes, so the next patient always gets it.
 */
export const INTRO_KEY_PREFIX = "onvizit.intro.";

export function introSeen(sessionId: string): boolean {
  try {
    return window.sessionStorage.getItem(INTRO_KEY_PREFIX + sessionId) === "1";
  } catch {
    return false;
  }
}

export function markIntroSeen(sessionId: string): void {
  try {
    window.sessionStorage.setItem(INTRO_KEY_PREFIX + sessionId, "1");
  } catch {
    // storage unavailable: the intro may show again after a reload, which is harmless
  }
}
