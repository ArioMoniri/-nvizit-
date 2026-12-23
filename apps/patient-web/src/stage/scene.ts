import { MANIFEST, type ClipInfo, type Manifest, type SceneClipKey } from "./mascot";

/**
 * The booth's last scenes as pure timelines (RB-61, RB-62): what moves, in what order and for how long.
 * The view (stage/useScene.ts, StageStory, Panels) plays a phase by setting `data-scene` on the stage; the
 * stylesheet (scene.css) holds the motion itself, with the durations below passed in as CSS variables, so
 * one number drives both. Every scene ends in the same resting layout as without it (the motion is the way
 * there, never a different place), is skipped by a tap, and under reduced motion or on a weak device is
 * a short fade only.
 *
 * - `print`: Viva gathers her notes, walks to the printer with the stage camera following her, and the
 *   printer prints the story onto a sheet (it waits, warming, until the story is there).
 * - `plane`: approved without research: the sheet folds into a paper plane that flies to the doctor.
 * - `drift`: approved with research: the sheet drifts down like paper in the wind onto the table, and
 *   the camera zooms in for the read-aloud.
 * - `stamp` (#449, decision 211): approved, before the plane or the drift: the round "approved" seal slams
 *   down onto the sheet, then a short sparkle and a star. Under reduced motion it is the fade, then the seal
 *   rests on the sheet.
 */
export type Scene = "print" | "plane" | "drift" | "stamp";
export type Phase = "gather" | "walk" | "print" | "settle" | "fold" | "fly" | "drift" | "land" | "zoom" | "stamp";

export interface Step {
  phase: Phase;
  ms: number;
  /** The phase holds at its start until the view says it may go on (the printer waits for the story). */
  waits?: boolean;
}

export const TIMELINES: Record<Scene, readonly Step[]> = {
  print: [
    // Round 5: as long as her clip needs (it turns to the printer and back at 1.85 times its own speed);
    // with the drift after it this is the whole 6 s budget.
    { phase: "gather", ms: 500 },
    { phase: "walk", ms: 1400 },
    { phase: "print", ms: 1250, waits: true },
    { phase: "settle", ms: 450 },
  ],
  plane: [
    { phase: "fold", ms: 800 },
    { phase: "fly", ms: 900 },
  ],
  drift: [
    { phase: "drift", ms: 1450 },
    { phase: "land", ms: 300 },
    { phase: "zoom", ms: 650 },
  ],
  // About a second: the slam takes the first 40 %, the sparkle and the star the rest.
  stamp: [{ phase: "stamp", ms: 950 }],
};

/** Under reduced motion or on a weak device a scene is one fade of this long. */
export const FADE_MS = 240;
/** The longest a scene pair may move (the printing, then the plane or the drift): the owner's budget is about 6 s. */
export const BUDGET_MS = 6000;

export const sceneMs = (scene: Scene): number => TIMELINES[scene].reduce((a, s) => a + s.ms, 0);

/** Where a scene stands `t` ms after it began: the phase and how far into it (0..1), or `done`. */
export function phaseAt(scene: Scene, t: number): { phase: Phase | "done"; index: number; progress: number } {
  let at = 0;
  const steps = TIMELINES[scene];
  for (let i = 0; i < steps.length; i += 1) {
    const s = steps[i]!;
    if (t < at + s.ms) return { phase: s.phase, index: i, progress: Math.max(0, (t - at) / s.ms) };
    at += s.ms;
  }
  return { phase: "done", index: steps.length, progress: 1 };
}

/** The durations as CSS variables (`--sc-walk: 1100ms`), so the stylesheet moves exactly as long as the clock. */
export function sceneVars(scene: Scene): Record<string, string> {
  return Object.fromEntries(TIMELINES[scene].map((s) => [`--sc-${s.phase}`, `${s.ms}ms`]));
}

/**
 * Mascot and prop clips the scenes use when they are bundled (docs/review/media-quote-rb61-62.md); until
 * then the scenes run on CSS/SVG motion and the existing plates. Each is optional in the clip manifest's
 * `scenes` map and has no fallback of its own: absent, the drawn motion plays.
 */
export type SceneClip = SceneClipKey;

export function sceneClip(key: SceneClip, manifest: Manifest = MANIFEST): ClipInfo | null {
  return manifest.scenes?.[key] ?? null;
}

/**
 * RB-64 (word timings, built on its own branch): while the patient reads a sentence aloud, the api or the
 * on-prem STT may stream when each word was said. Coded against this shape only; with no source, or no
 * event yet, nothing is highlighted word by word (the sentence being read stays in ink, as before).
 * `word_index` counts the words of the sentence being read, split on white space, from 0.
 */
export interface WordTiming {
  word_index: number;
  start_ms: number;
  end_ms: number;
}

export interface WordTimingSource {
  /** Timings for the take of sentence `n`, as they come; the returned function stops them. */
  subscribe(take: { sessionId: string; n: number }, on: (e: WordTiming) => void): () => void;
}

/** No word timings (the default until RB-64 provides a source): no word is highlighted. */
export const NO_WORD_TIMINGS: WordTimingSource = { subscribe: () => () => undefined };

/** How many words of the sentence have been read: one past the furthest word heard so far (0: none). */
export function wordsRead(events: readonly WordTiming[], words: number): number {
  let n = 0;
  for (const e of events) if (Number.isInteger(e.word_index) && e.word_index >= 0 && e.end_ms >= e.start_ms) n = Math.max(n, e.word_index + 1);
  return Math.min(n, words);
}

/** A sentence cut into its words for the word highlight (the same split the timings count by). */
export const wordsOf = (text: string): string[] => text.split(/\s+/u).filter(Boolean);

/**
 * The paper plane's three outlines, drawn in a 120 x 160 box with the same seven points each, so the
 * stylesheet can morph one into the next (CSS `d`): the flat sheet, the top corners folded to the middle,
 * then the plane seen from above with its nose up.
 */
export const PLANE_PATHS = {
  sheet: "M0 0 L60 0 L120 0 L120 80 L120 160 L0 160 L0 80 Z",
  folded: "M30 30 L60 0 L90 30 L120 60 L120 160 L0 160 L0 60 Z",
  plane: "M41 47 L60 0 L79 47 L116 140 L60 118 L4 140 L23 93 Z",
} as const;
/** The plane's shaded wing and centre crease, shown once it has folded. */
export const PLANE_WING = "M60 0 L60 118 L116 140 Z";
