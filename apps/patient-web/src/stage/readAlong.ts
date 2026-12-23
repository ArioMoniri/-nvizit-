import type { WordTiming, WordTimingSource } from "./scene";

/**
 * RB-64b, the word lit while the story is read (docs/contracts/onprem-v1.md section 4.3):
 *
 * - read back to the patient (the story screen): the voice's own clock. The hospital's speech service
 *   answers with audio only (section 7.1), so the words are shared out over the clip by their syllables
 *   (`spread`) and the word lit is the one the clip has reached (`wordAt`). The clip's position is media
 *   time, so the patient's voice speed (its playback rate) is followed as it is, even when changed mid-line.
 * - read aloud by the patient at the table (research): a reading guide (`readingGuide`). The api's
 *   `POST /sessions/{id}/research/story-align` gives the words' times over the length the sentence takes
 *   at the patient's voice speed (`readingMs`); without an answer the same sharing is done here.
 *
 * `spread` mirrors the api's proportional alignment (services/api/src/onvizit_api/research_timing.py), so a
 * guide made here and one made there light the same words at the same times. With no clock (no clip
 * position, no guide) nothing is lit word by word: the sentence being read stays marked as a whole.
 */

/** A sentence cut into its words for the word highlight (the same split the timings count by). */
export const wordsOf = (text: string): string[] => text.split(/\s+/u).filter(Boolean);

/** Syllables a patient reads aloud per second at voice speed 1.0 (a calm reading pace, slower than speech). */
export const READ_SYLLABLES_PER_S = 3.5;

const TR = { İ: "i", I: "ı" } as const;
/** Vowels of the booth's languages once accents are dropped: Turkish and English, Russian, Arabic long vowels. */
const VOWEL = /[aeıiouаеиоуыэюяاوي]/u;

/** A word as it is matched and counted: Turkish lower case, letters and digits only, no accents but ı. */
export function normal(word: string): string {
  const lowered = word.replace(/[İI]/gu, (c) => TR[c as keyof typeof TR]).toLowerCase();
  return lowered
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/[^\p{L}\p{N}]/gu, "");
}

/** How long a word takes to say, in syllables: one per vowel, two per digit (said as a number word), at least one. */
export function syllables(word: string): number {
  let n = 0;
  for (const ch of normal(word)) n += /\p{N}/u.test(ch) ? 2 : VOWEL.test(ch) ? 1 : 0;
  return Math.max(1, n);
}

/** The pause a reader makes after a word, in syllables: a comma one, the end of a sentence two. */
export function pauseAfter(word: string): number {
  if (/[.!?…]["'”’)»]*$/u.test(word)) return 2;
  if (/[,;:]["'”’)»]*$/u.test(word)) return 1;
  return 0;
}

/** Each word's share of the time it takes to read the words aloud. */
export function readingWeights(words: readonly string[]): number[] {
  return words.map((w) => syllables(w) + pauseAfter(w));
}

/** `[0, durationMs)` shared out over the words by their weights, in order (the api's proportional alignment). */
export function spread(words: readonly string[], durationMs: number): WordTiming[] {
  const weights = readingWeights(words);
  const total = weights.reduce((a, b) => a + b, 0) || 1;
  const d = Math.max(0, durationMs);
  const out: WordTiming[] = [];
  let at = 0;
  weights.forEach((w, i) => {
    const next = at + (d * w) / total;
    out.push({ word_index: i, start_ms: Math.round(at), end_ms: Math.round(next) });
    at = next;
  });
  return out;
}

/** The word being said `ms` into the timings: the last that has started; -1 before the first. */
export function wordAt(timings: readonly WordTiming[], ms: number): number {
  let at = -1;
  for (const t of timings) if (t.start_ms <= ms && t.word_index > at) at = t.word_index;
  return at;
}

/** Timings of a clip (media time) as they fall on the wall clock when it plays at `rate`. */
export function atRate(timings: readonly WordTiming[], rate: number): WordTiming[] {
  const r = Number.isFinite(rate) && rate > 0 ? rate : 1;
  return timings.map((t) => ({ word_index: t.word_index, start_ms: Math.round(t.start_ms / r), end_ms: Math.round(t.end_ms / r) }));
}

/** How long reading the words aloud takes at voice speed `rate` (the guide's length). */
export function readingMs(words: readonly string[], rate: number): number {
  const r = Number.isFinite(rate) && rate > 0 ? rate : 1;
  const total = readingWeights(words).reduce((a, b) => a + b, 0);
  return Math.round((total / (READ_SYLLABLES_PER_S * r)) * 1000);
}

/** The api's `story-align` answer, as far as the guide reads it. */
export interface Aligned {
  words: WordTiming[];
}

export interface GuideDeps {
  /** `POST /sessions/{id}/research/story-align`; a refusal or a failure falls back to `spread` here. */
  align: (sessionId: string, body: { story_sha256: string; n: number; duration_ms: number }) => Promise<Aligned>;
  /** The patient's voice speed now. */
  rate: () => number;
  now?: () => number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
}

/**
 * The reading guide at the table: when a take starts, each word of the sentence is lit at the time the
 * alignment gives it, over the time the sentence takes at the patient's voice speed. One request a take;
 * stopped (the take ends) it lights nothing more.
 */
export function readingGuide(deps: GuideDeps): WordTimingSource {
  const now = deps.now ?? (() => performance.now());
  const setTimer = deps.setTimer ?? ((fn: () => void, ms: number) => window.setTimeout(fn, ms));
  const clearTimer = deps.clearTimer ?? ((id: unknown) => window.clearTimeout(id as number));
  return {
    subscribe(take, on) {
      const words = wordsOf(take.text ?? "");
      if (!words.length || !take.storySha256) return () => undefined;
      const started = now();
      const duration = readingMs(words, deps.rate());
      const timers: unknown[] = [];
      let live = true;
      const play = (timed: readonly WordTiming[]) => {
        if (!live) return;
        for (const w of timed) {
          if (!Number.isInteger(w.word_index) || w.word_index < 0 || w.word_index >= words.length) continue;
          timers.push(setTimer(() => live && on(w), Math.max(0, w.start_ms - (now() - started))));
        }
      };
      deps.align(take.sessionId, { story_sha256: take.storySha256, n: take.n, duration_ms: duration }).then(
        (r) => play(r.words.length ? r.words : spread(words, duration)),
        () => play(spread(words, duration)),
      );
      return () => {
        live = false;
        timers.forEach(clearTimer);
      };
    },
  };
}
