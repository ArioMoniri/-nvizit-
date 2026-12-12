/**
 * Research "read this short passage aloud": the fixed passage, its id and version, and the read-along guide.
 *
 * The text lives in the dictionaries (`research.passage.lines`, one sentence per line, one passage per
 * language). DRAFT — not signed: the version carries "draft" until the owner signs the passage texts with
 * the research consent wording. Changing a text means a new version, so recordings stay comparable.
 */
import type { Dict } from "@/i18n";
import { sentenceAt, sentenceBounds } from "@/lib/readAlong";

/** Sent with the recording; the api stores it with the passage (`kind: "passage"`). */
export const PASSAGE_ID = "everyday-1";
export const PASSAGE_VERSION = "1-draft";
/** About how long the passage takes to read aloud; paces the line-by-line guide. */
export const PASSAGE_SECONDS = 30;

export function passageLines(t: Dict): readonly string[] {
  return t.research.passage.lines;
}

/** The line to highlight `elapsedMs` into the recording: each line gets a share of ~30 s by its length; the last one stays. */
export function passageLineAt(elapsedMs: number, lines: readonly string[]): number {
  return sentenceAt(elapsedMs / 1000, PASSAGE_SECONDS, lines, sentenceBounds(lines));
}
