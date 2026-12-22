import type { Distance } from "@/lib/vad";

/**
 * Which of her hearing lines fits a verdict on one utterance (the server's `hearing` event, or the
 * booth's own reading when the relay heard nothing). The lines are drafts pending the owner's sign-off
 * (`hearing.prompts`); their keys are phrase ids, so a signed text the api serves replaces the draft.
 */
export type HearingKey = "hearing_far" | "hearing_close" | "hearing_noisy" | "hearing_unclear";

export interface HearingVerdict {
  quality: "good" | "poor";
  distance: Distance;
  reason?: string;
}

export function hearingLine(v: HearingVerdict): HearingKey | null {
  if (v.quality === "good") return null;
  if (v.distance === "close") return "hearing_close";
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
