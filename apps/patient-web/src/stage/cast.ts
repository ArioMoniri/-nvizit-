/**
 * The booth's three characters on screen (owner addendum 2026-12-22, items 6 and 7). One rule from the
 * `speaker` of a line to what the patient sees, so the voice and the visual always match:
 *
 * - `viva`: the host, on screen: her own figure (lip-synced to her own clips); no badge.
 * - `vida`: her colleague: her figure on video (`colleague.mode: video`: her loops, or her still), else her
 *   card with her tablet (`voice_only`).
 * - `vela`: never seen, on purpose: the voice of every line that has no pre-rendered clip, said by the
 *   on-prem text-to-speech only. A small sound-wave badge on the glass stands in for a face.
 *
 * And the opening: a character is named only while she is seen (or, for Vela, while her badge is up). The
 * signed intro lines are never reworded; what changes is when each plays relative to her appearing.
 */
import type { ColleagueMode, LineSpeaker, Voice } from "./turn";

/** What stands on the stage for a speaker: her figure, her tablet card, or the voice-only sound-wave badge. */
export type CastMark = "figure" | "card" | "wave";

export interface Cast {
  speaker: LineSpeaker;
  mark: CastMark;
}

/** The character behind a voice of the stage's turn (`host`, `colleague`, `vela`). */
export function speakerOf(voice: Voice): LineSpeaker {
  return voice === "vela" ? "vela" : voice === "colleague" ? "vida" : "viva";
}

/** The on-screen mark of a speaker. Vela is always the wave, whatever else is set; Vida is never the wave. */
export function castOf(speaker: LineSpeaker, colleagueMode: ColleagueMode): Cast {
  if (speaker === "vela") return { speaker, mark: "wave" };
  if (speaker === "vida") return { speaker, mark: colleagueMode === "video" ? "figure" : "card" };
  return { speaker: "viva", mark: "figure" };
}

function escape(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Whether `text` names `name` as a word (a Turkish suffix after an apostrophe still counts). */
export function names(text: string, name: string): boolean {
  const n = name.trim();
  if (!n) return false;
  return new RegExp(`(^|[^\\p{L}\\p{N}])${escape(n)}($|[^\\p{L}\\p{N}])`, "iu").test(text);
}

/** The characters an intro line names, other than the host who says it. */
export function introduced(text: string, cast: { vida: string; vela: string }): LineSpeaker[] {
  const out: LineSpeaker[] = [];
  if (names(text, cast.vida)) out.push("vida");
  if (names(text, cast.vela)) out.push("vela");
  return out;
}

/**
 * The opening as it is said: the signed host lines in their order, and Vela's own line (`vela_intro`, a
 * phrase pending the owner's sign-off; empty until then, and then she is not named) right after the line
 * that introduces the colleague, else at the end. Vela says hers herself, live, with her badge.
 */
export function openingLines(
  hostLines: readonly string[],
  velaLine: string | null | undefined,
  cast: { vida: string; vela: string },
): { text: string; speaker: LineSpeaker }[] {
  const out: { text: string; speaker: LineSpeaker }[] = hostLines.map((text) => ({ text, speaker: "viva" as const }));
  const said = velaLine?.replace(/\{name\}/g, cast.vela).trim();
  if (!said) return out;
  const at = out.findIndex((l) => introduced(l.text, cast).includes("vida"));
  out.splice(at < 0 ? out.length : at + 1, 0, { text: said, speaker: "vela" });
  return out;
}
