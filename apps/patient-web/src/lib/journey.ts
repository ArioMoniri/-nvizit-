import type { Screen } from "@/lib/schemas";

/**
 * The patient's journey as three sections (Anlatım → Sorular → Özet), drawn as a segmented
 * progress ring. Pure functions so the ring, milestones and micro-copy stay testable.
 */
export const SECTIONS = ["story", "questions", "summary"] as const;
export type Section = (typeof SECTIONS)[number];

/** Screens that run inside the live-call layout (persistent assistant presence). */
export const CALL_SCREENS: ReadonlySet<Screen> = new Set(["narrative", "confirm", "question"]);

export type Milestone = "story" | "questions" | "approved";

/** Fill of each section, 0..1. `fraction` is the server's question progress. */
export function sectionFill(screen: Screen, fraction: number): Record<Section, number> {
  const f = Number.isFinite(fraction) ? Math.min(1, Math.max(0, fraction)) : 0;
  switch (screen) {
    case "consent":
    case "department":
      return { story: 0, questions: 0, summary: 0 };
    case "narrative":
      return { story: 0.35, questions: 0, summary: 0 };
    case "confirm":
      return { story: 0.75, questions: 0, summary: 0 };
    case "question":
      return { story: 1, questions: f, summary: 0 };
    case "summary":
      return { story: 1, questions: 1, summary: 0.3 };
    case "readback":
      return { story: 1, questions: 1, summary: 0.7 };
    default:
      return { story: 1, questions: 1, summary: 1 };
  }
}

/** Overall journey value 0..1 (equal-weight sections). */
export function journeyValue(fill: Record<Section, number>): number {
  return SECTIONS.reduce((s, k) => s + fill[k], 0) / SECTIONS.length;
}

/** A section milestone is celebrated once, on the forward step that completes it. Never into RED. */
export function milestoneFor(prev: Screen | null, next: Screen): Milestone | null {
  if (!prev || prev === next) return null;
  if ((prev === "narrative" || prev === "confirm") && next === "question") return "story";
  if (prev === "question" && next === "summary") return "questions";
  if (prev === "summary" && next === "readback") return "approved";
  return null;
}

export type Encouragement = "start" | "early" | "half" | "almost";

/** Gentle, never-pressuring micro-copy key for the question phase. */
export function encouragement(answered: number, fraction: number): Encouragement {
  if (answered <= 0 || fraction <= 0) return "start";
  if (fraction >= 0.75) return "almost";
  if (fraction >= 0.45) return "half";
  return "early";
}

/**
 * Thinking beat between an answer and the next question: a short, natural pause that never
 * slows a slow network further. Returns how long to wait after the response arrived.
 */
export const BEAT_MIN_MS = 320;
export const BEAT_MAX_MS = 600;
export function beatDelay(elapsedMs: number, reduced: boolean): number {
  if (reduced) return 0;
  return Math.min(BEAT_MAX_MS, Math.max(0, BEAT_MIN_MS - elapsedMs));
}
