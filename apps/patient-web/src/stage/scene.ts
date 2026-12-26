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
 *   printer prints the story onto a sheet (it waits, warming, until the story is there). Only with her own
 *   rendered printer clips (none ship: v1.0.1 retired them).
 * - `feed` (v1.0.1, the owner's reference: no drawn printer): a dark glass pill rises where the keys will be
 *   and is the slot. It waits, warming, until the story is there (`print` holds); then a fill sweeps across it
 *   and it turns to its done colour with a check, a perforated tear line shows on its top edge, and the sheet
 *   feeds up out of it line by line in seven small steps, a thermal receipt with a torn top (`print`); a cutter
 *   snaps it free along the slot, a small jolt and its torn bottom edge (`cut`); it lifts clear with a tilt and
 *   a soft overshoot, and the pill gives way to the keys (`settle`). About 3.5 s, matched to the owner's
 *   reference; transforms, opacity and clip-path only.
 * - `plane`: approved without research: the sheet folds into a paper plane that flies to the doctor.
 * - `drift`: approved with research: the sheet drifts down like paper in the wind onto the table, and
 *   the camera zooms in for the read-aloud.
 * - `stamp` (#449, decision 211; redone for v1.0.0 by the owner's word, "too fast"): approved, before the
 *   plane or the drift: a pen comes in and signs the sheet with one unhurried stroke, lifts away, and the
 *   round "approved" seal settles softly beside the signature (`sign`, `seal`), then a still beat (`rest`).
 *   Under reduced motion it is the fade, then the seal and the signature rest on the sheet.
 * - `plane` is two folds with perspective and shading (`fold`), a beat in the hand (`hold`), then a gentle
 *   ease-in-out arc off the screen with a soft trail (`fly`). Sign + plane together: about 4.9 s.
 */
export type Scene = "print" | "feed" | "plane" | "drift" | "stamp";
export type Phase = "gather" | "walk" | "print" | "cut" | "settle" | "fold" | "hold" | "fly" | "drift" | "land" | "zoom" | "sign" | "seal" | "rest";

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
  // v1.0.1 redo (owner's reference, measured frame by frame: notes c-paper-ref-timing.md): the pill rises, then
  // (once the story is there) the sweep, the check and the receipt's stepped feed (print); the cutter snaps it
  // free at the slot (cut); it lifts with a tilt and settles (settle). Each within 10% of the reference.
  feed: [
    { phase: "gather", ms: 200 },
    { phase: "print", ms: 2280, waits: true },
    { phase: "cut", ms: 540 },
    { phase: "settle", ms: 440 },
  ],
  // v1.0.0 redo: two folds (the corners in, then the halves), a beat, then the arc away.
  plane: [
    { phase: "fold", ms: 1200 },
    { phase: "hold", ms: 200 },
    { phase: "fly", ms: 1600 },
  ],
  drift: [
    { phase: "drift", ms: 1450 },
    { phase: "land", ms: 300 },
    { phase: "zoom", ms: 650 },
  ],
  // v1.0.0 redo: the pen signs (about 1.1 s of stroke), lifts away while the seal settles, then a still beat.
  stamp: [
    { phase: "sign", ms: 1150 },
    { phase: "seal", ms: 450 },
    { phase: "rest", ms: 250 },
  ],
};

/** Under reduced motion or on a weak device a scene is one fade of this long. */
export const FADE_MS = 240;
/** The longest a scene pair may move (the printing, then the plane or the drift): the owner's budget is about 6 s. */
export const BUDGET_MS = 6000;
/** The end of the visit (sign, fold, fly) is unhurried: the owner's brief is about 4 to 6 s in all. */
export const END_MIN_MS = 4000;
export const END_MAX_MS = 6000;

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

/**
 * The printer scene renders the owner turned down (v1.0.1): never played, so the drawn printer stands in for them.
 * A new render at the same paths replaces the drawn printer only when its manifest entry names its own sha256,
 * one not listed here; an entry that names none is the old render.
 */
export const RETIRED_PRINTER_SHAS: ReadonlySet<string> = new Set([
  "ea528c83317f92f2aa7fcc889343ff9ea44e35e02b8f14d87e8904ca77a3950c", // walk-to-printer.mp4, first render
  "27f1d504aee9494fa0f93381b4ad50b50559ec407da3e6bca40f9353886c6581", // at-printer.mp4, first render
]);
/** Viva's own printer-scene clips (her walk and her wait; the printer itself is not in them). */
const PRINTER_SCENES: ReadonlySet<string> = new Set(["walk_to_printer", "at_printer"]);

export function sceneClip(key: SceneClip, manifest: Manifest = MANIFEST): ClipInfo | null {
  // Owner decision (v1.0.1): the drawn printer only. A rendered printer object never plays, whatever its sha256.
  if (key === "printer") return null;
  const c = manifest.scenes?.[key] ?? null;
  if (c && PRINTER_SCENES.has(key) && (!c.sha256 || RETIRED_PRINTER_SHAS.has(c.sha256))) return null;
  return c;
}

/**
 * RB-64 word timings: while the patient reads a sentence aloud at the table, a source sends when each word
 * is reached (the reading guide of stage/readAlong.ts, from the api's `story-align`). With no source, or no
 * event yet, nothing is highlighted word by word (the sentence being read stays marked, as before).
 * `word_index` counts the words of the sentence being read, split on white space, from 0.
 */
export interface WordTiming {
  word_index: number;
  start_ms: number;
  end_ms: number;
}

export interface WordTimingSource {
  /** Timings for the take of sentence `n` (its text and the story's hash), as they come; the returned function stops them. */
  subscribe(take: { sessionId: string; n: number; storySha256?: string; text?: string }, on: (e: WordTiming) => void): () => void;
}

/** No word timings: no word is highlighted at the table. */
export const NO_WORD_TIMINGS: WordTimingSource = { subscribe: () => () => undefined };

/** How many words of the sentence have been read: one past the furthest word heard so far (0: none). */
export function wordsRead(events: readonly WordTiming[], words: number): number {
  let n = 0;
  for (const e of events) if (Number.isInteger(e.word_index) && e.word_index >= 0 && e.end_ms >= e.start_ms) n = Math.max(n, e.word_index + 1);
  return Math.min(n, words);
}

export { wordsOf } from "./readAlong";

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
/** The first fold's two corner flaps (each top corner laid over to the centre line), shaded as their backs. */
export const PLANE_FLAPS = ["M0 60 L60 0 L60 60 Z", "M120 60 L60 0 L60 60 Z"] as const;
/**
 * The signature: one flowing stroke, no letters (nothing to read, nothing to translate), in a 200 x 80 box.
 * The pen's nib follows it as it is drawn.
 */
export const SIGNATURE_PATH =
  "M8 58 C 16 26, 30 20, 32 40 C 34 62, 22 70, 24 52 C 26 34, 46 32, 50 50 C 54 66, 60 64, 64 44 C 66 32, 72 32, 72 46 C 72 60, 80 66, 88 48 C 92 38, 98 32, 100 46 C 102 60, 94 70, 92 58 C 90 46, 110 40, 120 48 C 128 54, 136 52, 146 38 C 128 72, 64 72, 30 66";
