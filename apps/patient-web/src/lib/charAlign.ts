/**
 * Letter-level read-along: when each letter of a spoken line is said (services/inference voice/alignment.py).
 *
 * Every clip's timing has a source, kept with it and in the research reading data:
 * - `provider`: the cloud voice's own letter times, returned with the clip and kept next to it
 *   (`/api/v1/clips/<sha>.align.json`);
 * - `forced`: computed offline in the bundle build for clips rendered before (a CTC aligner over the audio);
 * - `estimated`: neither exists (the on-prem voice answers with audio only): the clip's length is shared out
 *   over the letters here, vowels weighing most (a Turkish syllable is one vowel). `ESTIMATE` and `estimate`
 *   are the api's `alignment.estimate` exactly; both are tested on the same fixture.
 *
 * The times are for the spoken text (digits as words: "20" is "yirmi"); `project` puts them on the text the
 * screen shows, word by word, so the letters lit are the ones on screen.
 */

export type AlignmentSource = "provider" | "forced" | "estimated";

export interface CharTiming {
  source: AlignmentSource;
  /** The text the times are for, one start and end (ms of media time) per UTF-16 unit. */
  text: string;
  starts: number[];
  ends: number[];
}

/** The estimate's weights, as `services/inference/src/onvizit_inference/voice/alignment.py`. */
export const ESTIMATE = {
  vowel: 1.6,
  consonant: 1.0,
  space: 0.4,
  comma: 3.0,
  stop: 5.0,
  leadShare: 0.03,
  leadMaxMs: 120,
  tailShare: 0.05,
  tailMaxMs: 250,
} as const;

const VOWELS = new Set("aeıiouöüâîûаеёиоуыэюяاوي");
const TR_LOWER: Record<string, string> = { İ: "i", I: "ı" };

export function charWeight(ch: string): number {
  if (/\s/u.test(ch)) return ESTIMATE.space;
  if (",;:—–".includes(ch)) return ESTIMATE.comma;
  if (".!?…".includes(ch)) return ESTIMATE.stop;
  const low = TR_LOWER[ch] ?? ch.toLowerCase();
  if (VOWELS.has(low)) return ESTIMATE.vowel;
  if (/[\p{L}\p{N}]/u.test(ch)) return ESTIMATE.consonant;
  return 0;
}

/** Letter times shared out over a clip `durationMs` long (`estimated`). */
export function estimate(text: string, durationMs: number): CharTiming {
  const d = Math.max(0, Number.isFinite(durationMs) ? durationMs : 0);
  const lead = Math.min(ESTIMATE.leadMaxMs, d * ESTIMATE.leadShare);
  const tail = Math.min(ESTIMATE.tailMaxMs, d * ESTIMATE.tailShare);
  const span = Math.max(0, d - lead - tail);
  const weights = Array.from(text, charWeight);
  // Python sums the weights in the same order: the same total, to the last bit.
  const total = weights.reduce((a, b) => a + b, 0) || 1;
  const starts: number[] = [];
  const ends: number[] = [];
  let at = lead;
  for (const w of weights) {
    const next = at + (span * w) / total;
    starts.push(Math.floor(at));
    ends.push(Math.max(Math.floor(at), Math.floor(next)));
    at = next;
  }
  return { source: "estimated", text, starts, ends };
}

/** A clip's timing file (`<sha>.align.json`), or null when it is not one. */
export function parseAlignment(body: unknown): CharTiming | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (b.format !== "onvizit.char-alignment" || b.version !== 1) return null;
  const { text, starts_ms: starts, ends_ms: ends, source } = b;
  if (typeof text !== "string" || !Array.isArray(starts) || !Array.isArray(ends)) return null;
  if (source !== "provider" && source !== "forced" && source !== "estimated") return null;
  const n = text.length;
  if (!n || starts.length !== n || ends.length !== n) return null;
  if (![...starts, ...ends].every((v) => typeof v === "number" && Number.isFinite(v) && v >= 0)) return null;
  for (let i = 1; i < n; i += 1) if ((starts[i] as number) < (starts[i - 1] as number)) return null;
  return { source, text, starts: starts as number[], ends: ends as number[] };
}

/** Where a clip's timing file is: next to the clip, same name, `.align.json`. */
export function alignmentUrl(clipUrl: string): string | null {
  const m = /^(.*\/[0-9a-f]{64})\.mp3(?:\?.*)?$/u.exec(clipUrl);
  return m ? `${m[1]}.align.json` : null;
}

/** The letter being said `ms` into the clip: the last that has started; -1 before the first. */
export function charAt(timing: Pick<CharTiming, "starts">, ms: number): number {
  const s = timing.starts;
  let lo = 0;
  let hi = s.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if ((s[mid] as number) <= ms) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

// ---- putting the spoken text's times on the shown text ----------------------------------------------------

const isLetter = (ch: string) => /[\p{L}\p{N}]/u.test(ch);

/** A word as matched: Turkish lower case, letters and digits only, accents kept. */
function norm(word: string): string {
  return Array.from(word, (c) => TR_LOWER[c] ?? c.toLowerCase())
    .join("")
    .replace(/[^\p{L}\p{N}]/gu, "");
}

interface Word {
  start: number;
  end: number; // exclusive
  key: string;
}

function wordsIn(text: string): Word[] {
  const out: Word[] = [];
  for (const m of text.matchAll(/\S+/gu)) {
    const key = norm(m[0]);
    if (key) out.push({ start: m.index, end: m.index + m[0].length, key });
  }
  return out;
}

/** Longest common subsequence of two word lists: pairs (shown index, spoken index), in order. */
function matchWords(a: readonly Word[], b: readonly Word[]): [number, number][] {
  const n = a.length;
  const m = b.length;
  const dp = new Uint16Array((n + 1) * (m + 1));
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      dp[i * (m + 1) + j] = a[i]!.key === b[j]!.key ? dp[(i + 1) * (m + 1) + j + 1]! + 1 : Math.max(dp[(i + 1) * (m + 1) + j]!, dp[i * (m + 1) + j + 1]!);
    }
  }
  const pairs: [number, number][] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (a[i]!.key === b[j]!.key) {
      pairs.push([i, j]);
      i += 1;
      j += 1;
    } else if (dp[(i + 1) * (m + 1) + j]! >= dp[i * (m + 1) + j + 1]!) i += 1;
    else j += 1;
  }
  return pairs;
}

/**
 * The timing of `spoken` put on `shown`: a word on screen that is the spoken word (case and punctuation
 * aside) takes its letters' times one for one; words that differ ("20" said as "yirmi") share the time of
 * the spoken words between their matched neighbours, by length. A space or a mark takes the time of the
 * next letter, so the highlight never runs ahead of the voice.
 */
export function project(timing: CharTiming, shown: string): CharTiming {
  if (timing.text === shown) return timing;
  const n = shown.length;
  const starts = new Array<number>(n).fill(Number.NaN);
  const ends = new Array<number>(n).fill(Number.NaN);
  const a = wordsIn(shown);
  const b = wordsIn(timing.text);
  const end = timing.ends.length ? Math.max(...timing.ends) : 0;
  const setWord = (w: Word, from: number, to: number) => {
    const letters = [...Array(w.end - w.start).keys()].map((k) => w.start + k).filter((k) => isLetter(shown[k]!));
    letters.forEach((k, q) => {
      starts[k] = from + ((to - from) * q) / Math.max(1, letters.length);
      ends[k] = from + ((to - from) * (q + 1)) / Math.max(1, letters.length);
    });
  };
  const copyWord = (w: Word, v: Word) => {
    const src = [...Array(v.end - v.start).keys()].map((k) => v.start + k).filter((k) => isLetter(timing.text[k]!));
    const dst = [...Array(w.end - w.start).keys()].map((k) => w.start + k).filter((k) => isLetter(shown[k]!));
    dst.forEach((k, q) => {
      const s = src[Math.min(src.length - 1, Math.round((q * src.length) / Math.max(1, dst.length)))]!;
      starts[k] = timing.starts[s]!;
      ends[k] = timing.ends[s]!;
    });
  };
  const pairs = matchWords(a, b);
  const spanOf = (j0: number, j1: number): [number, number] => {
    // the time from spoken word j0 up to (not including) spoken word j1
    const from = j0 < b.length ? timing.starts[b[j0]!.start]! : end;
    const to = j1 < b.length ? timing.starts[b[j1]!.start]! : end;
    return [from, Math.max(from, to)];
  };
  let pi = 0;
  let prevA = -1;
  let prevB = -1;
  const fill = (a0: number, a1: number, b0: number, b1: number) => {
    // shown words a0..a1-1 have no match: they share the spoken words b0..b1-1 by length
    if (a0 >= a1) return;
    const [from, to] = spanOf(b0, b1);
    const len = a.slice(a0, a1).reduce((x, w) => x + w.key.length, 0) || 1;
    let at = from;
    for (let k = a0; k < a1; k += 1) {
      const d = ((to - from) * a[k]!.key.length) / len;
      setWord(a[k]!, at, at + d);
      at += d;
    }
  };
  for (; pi <= pairs.length; pi += 1) {
    const [ai, bi] = pi < pairs.length ? pairs[pi]! : [a.length, b.length];
    fill(prevA + 1, ai, prevB + 1, bi);
    if (pi < pairs.length) copyWord(a[ai]!, b[bi]!);
    prevA = ai;
    prevB = bi;
  }
  // spaces and marks start with the next letter
  let next = end;
  for (let k = n - 1; k >= 0; k -= 1) {
    if (Number.isNaN(starts[k]!)) {
      starts[k] = next;
      ends[k] = next;
    } else next = starts[k]!;
  }
  for (let k = 1; k < n; k += 1) starts[k] = Math.max(starts[k]!, starts[k - 1]!);
  return { source: timing.source, text: shown, starts: starts.map(Math.round), ends: ends.map((e, k) => Math.max(Math.round(e), Math.round(starts[k]!))) };
}

// ---- what the highlight shows -----------------------------------------------------------------------------

/** How far ahead of the voice the "now" letters reach (the letters being said this instant). */
export const NOW_AHEAD_MS = 90;

/** The most a frame's letters are drawn ahead of the clock for the moment the frame is shown (one frame at 20 fps). */
export const PRESENT_MAX_MS = 50;

/**
 * The media time a frame's letters should stand for: a frame is worked out when it starts and seen when it is
 * shown, about one frame later, so the letters are drawn for that moment (the clip's time plus the last frame's
 * length, at the voice speed, never more than PRESENT_MAX_MS of wall time, never past the clip's end). The first
 * frame, with no frame before it, is drawn for the clock as it is.
 */
export function presentMs(ms: number, frameMs: number | null, rate: number, durationMs: number): number {
  if (frameMs === null || !(frameMs > 0)) return ms;
  const ahead = Math.min(frameMs, PRESENT_MAX_MS) * Math.max(0, rate);
  return Number.isFinite(durationMs) && durationMs > 0 ? Math.min(durationMs, ms + ahead) : ms + ahead;
}

/**
 * presentMs over a reading, never going back: a short frame after a long one would otherwise draw an earlier time
 * than the frame before and step the letters back. It goes back only when the clip itself does (a seek, a replay).
 */
export function presentClock(): (ms: number, frameMs: number | null, rate: number, durationMs: number) => number {
  let lastMs = -Infinity;
  let lastShown = -Infinity;
  return (ms, frameMs, rate, durationMs) => {
    const shown = presentMs(ms, frameMs, rate, durationMs);
    const out = ms < lastMs ? shown : Math.max(shown, lastShown);
    lastMs = ms;
    lastShown = out;
    return out;
  };
}

export interface ReadPosition {
  /** The letter being said (-1 before the first). */
  char: number;
  /** The letters said in the next instant: [first, last] (inclusive). */
  now: [number, number];
  /** The word being said: [start, end) in the shown text, or null in a pause before the first word. */
  word: [number, number] | null;
  /** The sentence being said. */
  sentence: number;
  /** The media time (ms) this position is for. */
  ms: number;
}

/** Word spans [start, end) of a text (the same split as `project`). */
export function wordSpans(text: string): [number, number][] {
  return Array.from(text.matchAll(/\S+/gu), (m) => [m.index, m.index + m[0].length] as [number, number]);
}

/** Where the voice is in `timing` at `ms`, against the sentence starts `sentenceStarts` (char offsets). */
export function positionAt(timing: CharTiming, ms: number, spans: readonly [number, number][], sentenceStarts: readonly number[]): ReadPosition {
  const char = charAt(timing, ms);
  const ahead = Math.max(char, charAt(timing, ms + NOW_AHEAD_MS));
  let word: [number, number] | null = null;
  for (const s of spans) {
    if (s[0] <= Math.max(0, char) && Math.max(0, char) < s[1]) word = s;
    if (s[0] > char) break;
  }
  if (!word && char >= 0) word = [...spans].reverse().find((s) => s[1] <= char) ?? null;
  let sentence = 0;
  for (let i = 0; i < sentenceStarts.length; i += 1) if ((sentenceStarts[i] as number) <= Math.max(0, char)) sentence = i;
  // Before the voice reaches the first letter nothing is being said: no letter lit (the look-ahead reached letter 0
  // up to NOW_AHEAD_MS early, before the clip had started saying it; C-MED v1.0.1 gate, readalong right-letter).
  return { char, now: char < 0 ? [0, -1] : [char, ahead], word, sentence, ms };
}

/** The media time (ms) a sentence starts at: its first letter's start. */
export function sentenceStartMs(timing: CharTiming, firstChar: number): number {
  for (let k = firstChar; k < timing.text.length; k += 1) if (isLetter(timing.text[k]!)) return timing.starts[k]!;
  return timing.starts[firstChar] ?? 0;
}
