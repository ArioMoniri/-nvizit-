/**
 * What the stage remembers for this patient only (sessionStorage, wiped by `resetBooth`): that the host
 * has introduced herself, that a red-flag fact was told (after which nothing celebrates), and that a
 * research voice recording was made.
 */
const INTRO = "onvizit.stage.intro.";
const QUIET = "onvizit.stage.quiet.";
const RECORDED = "onvizit.stage.recorded.";
const VELA = "onvizit.stage.vela.";

function read(key: string): boolean {
  try {
    return window.sessionStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function write(key: string): void {
  try {
    window.sessionStorage.setItem(key, "1");
  } catch {
    // storage unavailable: the intro may play again after a reload, which is harmless
  }
}

export const stageIntroSeen = (sessionId: string): boolean => typeof window !== "undefined" && read(INTRO + sessionId);
export const markStageIntro = (sessionId: string): void => write(INTRO + sessionId);
/** A red-flag fact was told in this visit: section and finish moments stay plain (no disc, no ring). */
export const toldQuiet = (sessionId: string): boolean => typeof window !== "undefined" && read(QUIET + sessionId);
export const markQuiet = (sessionId: string): void => write(QUIET + sessionId);
/** A voice recording kept for research was made in this visit. */
export const wasRecorded = (sessionId: string): boolean => typeof window !== "undefined" && read(RECORDED + sessionId);
export const markRecorded = (sessionId: string): void => write(RECORDED + sessionId);
/** Vela's signed introduction (`vela_intro`, owner decision 162) was said in this visit (3f.2, #271 item 3). */
export const velaMet = (sessionId: string): boolean => typeof window !== "undefined" && read(VELA + sessionId);
export const markVelaMet = (sessionId: string): void => write(VELA + sessionId);
