import type { Distance } from "@/lib/vad";

/**
 * Which of her hearing lines fits a verdict on one utterance (the server's `hearing` event, or the
 * booth's own reading when the relay heard nothing). The lines are signed (owner decision 162; `hearing.prompts`)
 * and are phrase ids of content/phrases, so the api serves the same signed text.
 */
export type HearingKey = "hearing_far" | "hearing_close" | "hearing_noisy" | "hearing_unclear" | "hearing_quiet";

export interface HearingVerdict {
  quality: "good" | "poor";
  distance: Distance;
  reason?: string;
}

export function hearingLine(v: HearingVerdict): HearingKey | null {
  if (v.quality === "good") return null;
  if (v.distance === "close") return "hearing_close";
  // A voice too quiet to transcribe (the relay's own verdict, reason `quiet`, owner approval 2026-12-26): she asks
  // the patient to speak up. A far voice for another reason (a noisy room at a modest level) is still "closer".
  if (v.reason === "quiet") return "hearing_quiet";
  if (v.distance === "far") return "hearing_far";
  if (v.reason === "low_confidence") return "hearing_unclear";
  if (v.reason === "noisy") return "hearing_noisy";
  // A voice that kept dropping out reads, to the patient, as being too far.
  return "hearing_far";
}

/** The distance hint of the listening bar, or null when there is nothing to say. */
export function distanceHint(v: HearingVerdict | null): Exclude<Distance, "good"> | null {
  return v && v.distance !== "good" ? v.distance : null;
}

/** Why the microphone shows its «!» mark (owner request 2026-12-24): the verdict's own cause, so the mark is
 * never shown without a reason. Too loud or clipped: `close`; too quiet: `far`; a clear level over too much
 * noise: `noisy`. A good verdict, or none: no reason (and no mark). */
export type PoorReason = "poorClose" | "poorFar" | "poorNoisy";
export function poorReason(v: HearingVerdict | null): PoorReason | null {
  if (!v || v.quality !== "poor") return null;
  return v.distance === "close" ? "poorClose" : v.distance === "far" ? "poorFar" : "poorNoisy";
}
