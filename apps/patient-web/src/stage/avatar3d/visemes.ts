/**
 * 3D Viva demo (off by default): the mouth shapes of a spoken line.
 *
 * The 15 Oculus visemes are the names a rigged head carries as morph targets (`viseme_aa` ...). A Turkish line is
 * written almost as it is said (one letter, one sound), so its visemes come from its text; their timing comes from
 * the line's own audio: its loudness envelope, decoded once from the same clip the voice plays (precomputed, no
 * microphone, no live analysis needed), places each phrase on a stretch of sound. While the line plays the mouth
 * follows the voice element's clock, so it can neither lead nor drift (lib/voiceClock).
 */

export const VISEMES = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "I", "O", "U"] as const;
export type Viseme = (typeof VISEMES)[number];

/** Turkish letters to visemes. ğ lengthens the vowel before it; letters not listed are not spoken. */
const LETTER: Record<string, Viseme> = {
  a: "aa", â: "aa", e: "E", ı: "I", i: "I", î: "I", o: "O", ö: "O", u: "U", û: "U", ü: "U",
  b: "PP", p: "PP", m: "PP", f: "FF", v: "FF", t: "DD", d: "DD", n: "nn", l: "nn", r: "RR",
  s: "SS", z: "SS", ş: "CH", c: "CH", ç: "CH", j: "CH", k: "kk", g: "kk", h: "kk", y: "I",
  q: "kk", w: "U", x: "kk",
  // Russian (Cyrillic): spoken close to how it is written; unstressed о is left as о.
  а: "aa", я: "aa", о: "O", ё: "O", у: "U", ю: "U", ы: "I", и: "I", й: "I", е: "E", э: "E",
  б: "PP", п: "PP", м: "PP", ф: "FF", в: "FF", т: "DD", д: "DD", н: "nn", л: "nn", р: "RR",
  с: "SS", з: "SS", ц: "SS", ш: "CH", ж: "CH", щ: "CH", ч: "CH", к: "kk", г: "kk", х: "kk",
  // Arabic: consonants and long vowels; short vowels are rarely written (see arabicVowels).
  "\u0627": "aa", "\u0622": "aa", "\u0623": "aa", "\u0625": "I", "\u0649": "aa", "\u0629": "aa", "\u0648": "U", "\u064A": "I",
  "\u0628": "PP", "\u0645": "PP", "\u0641": "FF", "\u062B": "TH", "\u0630": "TH", "\u0638": "TH",
  "\u062A": "DD", "\u062F": "DD", "\u0637": "DD", "\u0636": "DD", "\u0646": "nn", "\u0644": "nn", "\u0631": "RR",
  "\u0633": "SS", "\u0632": "SS", "\u0635": "SS", "\u0634": "CH", "\u062C": "CH",
  "\u0643": "kk", "\u0642": "kk", "\u062E": "kk", "\u063A": "kk", "\u0647": "kk", "\u062D": "kk", "\u0639": "aa",
  // Arabic short-vowel marks, when a text carries them.
  "\u064E": "aa", "\u0650": "I", "\u064F": "U",
};

const AR_LONG = new Set(["\u0627", "\u0622", "\u0649", "\u0629", "\u0648", "\u064A"]);
const AR_MARKS = /[\u064B-\u0652]/;

/**
 * Arabic text is mostly written without its short vowels: after a consonant not followed by a long vowel or a
 * vowel mark, a short "a" is put in, so the mouth opens between consonants as the voice does. A text that carries
 * its marks is left as written.
 */
export function arabicVowels(text: string): string {
  if (!/[\u0600-\u06FF]/.test(text) || AR_MARKS.test(text)) return text;
  const chars = [...text];
  let out = "";
  chars.forEach((ch, i) => {
    out += ch;
    const v = LETTER[ch];
    const next = chars[i + 1] ?? "";
    if (v && /[\u0600-\u06FF]/.test(ch) && !AR_LONG.has(ch) && next !== "" && /[\u0600-\u06FF]/.test(next) && !AR_LONG.has(next)) out += "\u064E";
  });
  return out;
}
const VOWEL: ReadonlySet<Viseme> = new Set<Viseme>(["aa", "E", "I", "O", "U"]);
const STOP: ReadonlySet<Viseme> = new Set<Viseme>(["PP", "DD", "kk"]);

export interface Segment {
  /** Seconds from the start of the clip. */
  t0: number;
  t1: number;
  v: Viseme;
}

interface Token {
  v: Viseme | "pause";
  /** Relative length. */
  w: number;
}

/** The line's sounds, with relative lengths; a comma is a short pause, a full stop a longer one. */
export function tokens(text: string): Token[] {
  const out: Token[] = [];
  const s = arabicVowels(text).toLocaleLowerCase("tr-TR");
  for (const ch of s) {
    if (ch === "ğ") {
      const last = out[out.length - 1];
      if (last && last.v !== "pause" && VOWEL.has(last.v)) last.w += 0.6;
      continue;
    }
    const v = LETTER[ch];
    if (v) {
      const last = out[out.length - 1];
      // A doubled letter is one longer sound.
      if (last && last.v === v) last.w += 0.5;
      else out.push({ v, w: VOWEL.has(v) ? 1 : STOP.has(v) ? 0.55 : 0.7 });
      continue;
    }
    if (/[.!?…]/.test(ch)) out.push({ v: "pause", w: 3 });
    else if (/[,;:—–]/.test(ch)) out.push({ v: "pause", w: 1.6 });
  }
  while (out[0]?.v === "pause") out.shift();
  while (out[out.length - 1]?.v === "pause") out.pop();
  return out;
}

/** Stretches of sound (seconds) in a loudness envelope sampled every `step` seconds. */
export function voiced(env: ArrayLike<number>, step: number, opts: { gap?: number; min?: number } = {}): [number, number][] {
  const gap = opts.gap ?? 0.16;
  const min = opts.min ?? 0.06;
  let peak = 0;
  for (let i = 0; i < env.length; i++) peak = Math.max(peak, env[i]!);
  if (peak <= 0) return [];
  const on = peak * 0.12;
  const runs: [number, number][] = [];
  let start = -1;
  for (let i = 0; i <= env.length; i++) {
    const loud = i < env.length && env[i]! >= on;
    if (loud && start < 0) start = i;
    if (!loud && start >= 0) {
      runs.push([start * step, i * step]);
      start = -1;
    }
  }
  // Quiet moments shorter than a pause belong to the speech around them.
  const merged: [number, number][] = [];
  for (const r of runs) {
    const last = merged[merged.length - 1];
    if (last && r[0] - last[1] < gap) last[1] = r[1];
    else merged.push([r[0], r[1]]);
  }
  return merged.filter(([a, b]) => b - a >= min);
}

/** Lays tokens out from `t0` to `t1` by their relative lengths. */
function layout(list: Token[], t0: number, t1: number, out: Segment[]): void {
  const total = list.reduce((n, t) => n + t.w, 0);
  if (total <= 0 || t1 <= t0) return;
  let t = t0;
  for (const tok of list) {
    const d = ((t1 - t0) * tok.w) / total;
    if (tok.v !== "pause") out.push({ t0: t, t1: t + d, v: tok.v });
    t += d;
  }
}

/**
 * The line's viseme timeline. With the clip's envelope, each phrase (text between pauses) goes on a stretch of
 * sound when their counts match, else the whole line is spread over the sound from its first to its last loud
 * moment. Without an envelope, over the clip's length less a short lead-in and tail.
 */
export function timeline(text: string, duration: number, env?: { data: ArrayLike<number>; step: number }): Segment[] {
  const list = tokens(text);
  const out: Segment[] = [];
  if (list.length === 0 || !(duration > 0)) return out;
  const runs = env ? voiced(env.data, env.step) : [];
  const phrases: Token[][] = [[]];
  for (const tok of list) {
    if (tok.v === "pause") phrases.push([]);
    else phrases[phrases.length - 1]!.push(tok);
  }
  const spoken = phrases.filter((p) => p.length > 0);
  if (runs.length > 0 && runs.length === spoken.length) {
    spoken.forEach((p, i) => layout(p, runs[i]![0], runs[i]![1], out));
    return out;
  }
  const t0 = runs.length > 0 ? runs[0]![0] : Math.min(0.06, duration * 0.05);
  const t1 = runs.length > 0 ? runs[runs.length - 1]![1] : Math.max(t0, duration - Math.min(0.12, duration * 0.08));
  layout(list, t0, t1, out);
  return out;
}

/** Index of the segment at or before `t` (binary search), -1 before the first. */
function at(segs: readonly Segment[], t: number): number {
  let lo = 0;
  let hi = segs.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (segs[mid]!.t0 <= t) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}

/** How long (seconds) one mouth shape blends into the next (coarticulation). */
export const BLEND_S = 0.07;

/**
 * Viseme weights at time `t`: the shape of the sound now, blended in from the one before over `BLEND_S`; closed
 * (`sil`) in the gaps. The weights sum to 1.
 */
export function weightsAt(segs: readonly Segment[], t: number): Partial<Record<Viseme, number>> {
  const i = at(segs, t);
  if (i < 0) return { sil: 1 };
  const cur = segs[i]!;
  // In a gap after a sound: it closes over the blend time.
  if (t >= cur.t1) {
    const k = Math.min(1, (t - cur.t1) / BLEND_S);
    return k >= 1 ? { sil: 1 } : { [cur.v]: 1 - k, sil: k };
  }
  const prev = segs[i - 1];
  const from: Viseme = prev && cur.t0 - prev.t1 < BLEND_S ? prev.v : "sil";
  const k = Math.min(1, (t - cur.t0) / BLEND_S);
  if (k >= 1 || from === cur.v) return { [cur.v]: 1 };
  return { [from]: 1 - k, [cur.v]: k };
}

/** Root-mean-square loudness of mono samples, every `step` seconds. */
export function envelope(samples: Float32Array, rate: number, step = 0.01): Float32Array {
  const n = Math.max(1, Math.floor(rate * step));
  const out = new Float32Array(Math.ceil(samples.length / n));
  for (let i = 0; i < out.length; i++) {
    let sum = 0;
    const end = Math.min(samples.length, (i + 1) * n);
    for (let j = i * n; j < end; j++) sum += samples[j]! * samples[j]!;
    out[i] = Math.sqrt(sum / Math.max(1, end - i * n));
  }
  return out;
}
