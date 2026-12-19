import type { ChildMode, SessionState } from "@/lib/schemas";

/**
 * RB-47 child mode (docs/design/child-mode.md). Everything here reads the server's payload: the mode, who
 * the words are for, whether a reward may show. The booth never decides these itself.
 */
export function childModeOf(state: Pick<SessionState, "presentation">): ChildMode {
  return state.presentation?.child_mode ?? "off";
}

/** Rewards and the section-complete moment: only in child mode and only while the server allows them. */
export function mayCelebrate(state: Pick<SessionState, "presentation">): boolean {
  return childModeOf(state) !== "off" && state.presentation?.celebrate === true;
}

/** The star path has five steps; the filled ones follow the server's progress and never go back. */
export const STAR_STEPS = 5;
export function starsDone(fraction: number, screen: SessionState["screen"]): number {
  if (screen !== "question" && screen !== "narrative" && screen !== "confirm" && screen !== "department") return STAR_STEPS;
  if (screen !== "question") return 0;
  const f = Number.isFinite(fraction) ? Math.min(1, Math.max(0, fraction)) : 0;
  return Math.min(STAR_STEPS - 1, Math.floor(f * STAR_STEPS));
}

export const LOW_POWER_KEY = "onvizit.low_power";
/**
 * The kiosk's low-power setting: `localStorage["onvizit.low_power"] = "1"` (set once by whoever installs a
 * weak kiosk), or a browser that asks to save data. Child-mode motion is then switched off, like under
 * `prefers-reduced-motion`.
 */
export function lowPower(): boolean {
  if (typeof window === "undefined") return false;
  try {
    if (window.localStorage.getItem(LOW_POWER_KEY) === "1") return true;
  } catch {
    // storage unavailable: fall through to the browser's own hint
  }
  const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  return connection?.saveData === true;
}
