/**
 * The motivation layer of the stage view as ONE gate (owner decisions 78, 79; pivot/ui5/refs/MOTIVATION.md):
 * every event of the visit goes through `reward()`, which says what may move. Nothing else decides, so no
 * later effect can leak into a case where nothing may celebrate.
 *
 * Hard rules enforced here: nothing celebrates once a red-flag fact was told, in the RED core or after it
 * (the level is forced to `off`; the screen simply becomes quiet, no word, colour or icon tells the
 * patient why); nothing celebrates a skip or an "I do not know"; the reward never depends on WHAT was
 * answered; no points, streaks or scores; no sound; nothing blocks input; in-flow moments last at most
 * 1.6 s and the finish 3 s; reduced motion and low power leave state changes only; one particle effect
 * per section and none within 20 s of the last. Adults get no stars or confetti: light motes at `full`, and at the finish also a lighter burst at `subtle`.
 */
export type Level = "off" | "subtle" | "full";
export type AnswerKind = "given" | "unknown" | "skipped";
export type VisitEvent =
  /** An item was settled with a real answer. */
  | "itemSettled"
  /** An item was passed: skipped, "I do not know", "I am not sure". */
  | "itemSkipped"
  /** A reopened answer was saved again. */
  | "corrected"
  | "sectionDone"
  | "visitDone";

export interface Gate {
  level: Level;
  /** A red-flag fact was told or confirmed in this visit, or the session is in or past the RED core. */
  quiet: boolean;
  /** Reduced motion, or a low-power device. */
  still: boolean;
  /** For `sectionDone`: how the answer that completed the section was given. */
  completedBy?: AnswerKind;
  /** Milliseconds since the last particle effect, or null when there was none. */
  sinceParticles?: number | null;
}

export interface Reward {
  /** The note card: flies to her notepad and on to the journey, shows in place, or is not shown. */
  card: "fly" | "stay" | "none";
  /** The quiet "left empty" chip of a non-answer. */
  skipChip: boolean;
  /** The capsule answers the settled item: a small bump and one shine along the ring. */
  bump: boolean;
  /** The moment in the conversation: the green disc with its one ripple, an ink mark, or only the name. */
  disc: "green" | "ink" | "none";
  ripple: boolean;
  /** The station's tick lands with its spring; otherwise it fades in. */
  stamp: boolean;
  /** Light motes (adults, `full` only): how many. */
  motes: number;
  /** From the first to the last moving frame, ms. */
  ms: number;
}

/** In-flow moments and the finish may not move for longer than this. */
export const MAX_MS = 1600;
export const FINISH_MAX_MS = 3000;
/** No particle effect within this long of the previous one. */
export const PARTICLE_GAP_MS = 20_000;
export const MOTES = 12;
/** The finish at `subtle`: a lighter burst than `full`. */
export const FINISH_SUBTLE_MOTES = 10;

const NOTHING: Reward = { card: "none", skipChip: false, bump: false, disc: "none", ripple: false, stamp: false, motes: 0, ms: 0 };

export function reward(event: VisitEvent, g: Gate): Reward {
  // After a red flag the level is off for the rest of the visit, whatever the setting says.
  const level: Level = g.quiet ? "off" : g.level;
  const moving = level !== "off" && !g.still;
  const motes = level === "full" && moving && (g.sinceParticles == null || g.sinceParticles >= PARTICLE_GAP_MS) ? MOTES : 0;
  switch (event) {
    case "itemSkipped":
      // Acknowledged, never rewarded: the same at every level. After a red flag not even the chip moves in.
      return { ...NOTHING, skipChip: true, ms: 900 };
    case "itemSettled":
      // The patient must see it was recorded: the card always shows; it travels only when motion is allowed.
      return { ...NOTHING, card: moving ? "fly" : "stay", bump: moving, ms: moving ? 1500 : g.quiet ? 1200 : 900 };
    case "corrected":
      return { ...NOTHING, card: moving ? "fly" : "stay", bump: moving, ms: moving ? 1500 : 900 };
    case "sectionDone": {
      // A section closed by a non-answer, or after a red flag, is only named; the station still ticks.
      if (g.quiet || level === "off" || (g.completedBy !== undefined && g.completedBy !== "given")) return NOTHING;
      return { ...NOTHING, disc: "green", ripple: moving, stamp: moving, motes, ms: moving ? 1200 : 160 };
    }
    case "visitDone":
      if (g.quiet) return { ...NOTHING, disc: "ink", ms: 340 };
      {
        // v1.0.0 (owner, 2026-12-24: "the celebrations do not play"): the finish plays its light motes once at
        // `subtle` too (fewer than at `full`); never after a red flag, never under reduced motion or low power.
        const fin = level === "full" ? motes : moving && level === "subtle" && (g.sinceParticles == null || g.sinceParticles >= PARTICLE_GAP_MS) ? FINISH_SUBTLE_MOTES : 0;
        return { ...NOTHING, disc: "green", stamp: moving, motes: fin, ms: moving ? (fin ? 2700 : 1840) : 160 };
      }
  }
}

/** How an answer was given, from its receipt: skipped (no value), "I do not know", or a real answer. */
export function answerKind(noted: string | null | undefined, value: string | undefined, unknownLabels: readonly string[]): AnswerKind {
  if (!noted && !value) return "skipped";
  return unknownLabels.includes(value ?? noted ?? "") ? "unknown" : "given";
}

/**
 * The ring of the current station: the share of the section's items settled, front-loaded (the first
 * item moves it a quarter of the way, the rest in even steps, the last one to exactly 100) and never
 * backwards: when an answer opens follow-ups the ring holds where it is until the real share catches up.
 */
export function ringFill(done: number, total: number, shown = 0): number {
  if (total <= 0 || done <= 0) return Math.max(0, shown);
  const d = Math.min(done, total);
  const real = d >= total ? 100 : total === 1 ? 100 : 25 + ((d - 1) / (total - 1)) * 75;
  return Math.max(shown, Math.round(real));
}

/**
 * Minutes left as shown: whole minutes rounded up, and only ever falling. `null` shows nothing; 0 is
 * "almost there" (under a minute). A later, larger estimate never raises the figure.
 */
export function minutesShown(previous: number | null, timeLeftS: number | null | undefined): number | null {
  if (timeLeftS == null || !Number.isFinite(timeLeftS)) return previous;
  const now = timeLeftS < 60 ? 0 : Math.ceil(timeLeftS / 60);
  return previous === null ? now : Math.min(previous, now);
}

export interface Mote {
  /** Where it ends, relative to its origin (rem): upward and a little outward. */
  dx: number;
  dy: number;
  /** Seconds before it starts (0 to 0.18). */
  delay: number;
  /** Seconds it travels (0.9 to 1.3). */
  time: number;
  /** rem. */
  size: number;
  /** 0: the completion green at 55 %, 1: white at 70 %, 2: ink at 12 %. */
  tone: number;
}

/** The motes of one burst, the same every time (no randomness): soft discs that rise and fade like dust in light. */
export function motes(count: number): Mote[] {
  return Array.from({ length: count }, (_, i) => {
    const spread = ((i * 5) % count) / Math.max(1, count - 1) - 0.5;
    return {
      dx: Math.round(spread * 7 * 100) / 100,
      dy: -Math.round((3 + ((i * 7) % 4)) * 100) / 100,
      delay: Math.round(((i * 3) % 10) * 0.02 * 100) / 100,
      time: Math.round((0.9 + ((i * 11) % 5) * 0.1) * 100) / 100,
      size: Math.round((0.3 + ((i * 13) % 6) * 0.05) * 100) / 100,
      tone: i % 3,
    };
  });
}
