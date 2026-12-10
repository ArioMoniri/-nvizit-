import type { Screen } from "@/lib/schemas";

/**
 * The patient's journey as three sections (Anlatım → Sorular → Özet), shown as three bars in the
 * conversation header. Pure functions so progress, milestones and micro-copy stay testable.
 */
export const SECTIONS = ["story", "questions", "summary"] as const;
export type Section = (typeof SECTIONS)[number];

export type Milestone = "questions" | "approved";

/** Fill of each section, 0..1. `fraction` is the server's question progress. */
export function sectionFill(screen: Screen, fraction: number): Record<Section, number> {
  const f = Number.isFinite(fraction) ? Math.min(1, Math.max(0, fraction)) : 0;
  switch (screen) {
    case "consent":
      return { story: 0, questions: 0, summary: 0 };
    case "department":
      return { story: 0.1, questions: 0, summary: 0 };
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

/**
 * A section milestone is celebrated once, on the forward step that completes it. Never into RED. Inside
 * the conversation the assistant says it in a bubble instead.
 */
export function milestoneFor(prev: Screen | null, next: Screen): Milestone | null {
  if (!prev || prev === next) return null;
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
