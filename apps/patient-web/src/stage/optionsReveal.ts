/**
 * Owner 2026-12-24: a question's answer options come once she has finished asking it, never while she speaks.
 * - At once: her script for the question is over (voice and video ended; a barge-in ends it at once), or no
 *   voice is to be heard (speech not allowed, muted), or the patient is typing.
 * - Else, when no voice sounds for the question (no clip, or it failed): `OPTIONS_AFTER_MS` after its words.
 * - Once shown for a question they stay (a replay or «tekrar» does not hide them).
 */
export const OPTIONS_AFTER_MS = 600;

export interface RevealState {
  scriptDone: boolean;
  maySpeak: boolean;
  muted: boolean;
  typing: boolean;
}

/** Whether the options come now, without waiting. */
export function optionsNow(s: RevealState): boolean {
  return s.scriptDone || !s.maySpeak || s.muted || s.typing;
}

/** Whether a voice is still asking the question (the options wait for it, with no timer). */
export function voiceAsking(phase: string): boolean {
  return phase === "speaking" || phase === "colleague";
}

/** Whether the options are on screen for the question `id`, given the question they were last shown for. */
export function optionsShown(id: string | null, shownFor: string | null, now: boolean): boolean {
  return !id || shownFor === id || now;
}
