/**
 * Read-along for the booth's "Dinle": which sentence of a text is being spoken at a playback time.
 *
 * `POST /tts` returns only a clip URL (no word timings), so each sentence gets a share of the clip's
 * duration by its spoken length. Digits count extra: the server's number expander reads "100" as
 * "yüz", "38.5" as "otuz sekiz virgül beş". Each sentence also gets a fixed pause for its full stop.
 */

/** A sentence ends at . ! ? … (closing quotes/brackets follow it), before whitespace or the end. */
const END = /[.!?…]+["'”’»)\]]*(?=\s|$)/gu;
const PAUSE = 6;
const DIGIT = 3;

/** The text cut into sentences; joined they give the text back exactly (spaces stay with the sentence before). */
export function splitSentences(text: string): string[] {
  const out: string[] = [];
  let start = 0;
  for (const m of text.matchAll(END)) {
    let end = m.index + m[0].length;
    while (end < text.length && /\s/u.test(text[end]!)) end += 1;
    out.push(text.slice(start, end));
    start = end;
  }
  if (start < text.length) out.push(text.slice(start));
  return out;
}

function weight(sentence: string): number {
  const s = sentence.trim();
  const digits = (s.match(/\d/gu) ?? []).length;
  return s.length - digits + digits * DIGIT + PAUSE;
}

/** Fractions of the clip where each sentence starts, then 1: `[0, …, 1]`, one longer than `sentences`. */
export function sentenceBounds(sentences: readonly string[]): number[] {
  const w = sentences.map(weight);
  const total = w.reduce((a, b) => a + b, 0) || 1;
  const out = [0];
  let acc = 0;
  for (const x of w) {
    acc += x;
    out.push(acc / total);
  }
  out[out.length - 1] = 1;
  return out;
}

/** Index of the sentence spoken at `time` (seconds) of a clip `duration` long; the first while unknown. */
export function sentenceAt(time: number, duration: number, sentences: readonly string[], bounds = sentenceBounds(sentences)): number {
  if (sentences.length === 0) return -1;
  if (!Number.isFinite(duration) || duration <= 0 || !Number.isFinite(time)) return 0;
  const f = Math.min(Math.max(time / duration, 0), 1);
  for (let i = sentences.length - 1; i >= 0; i -= 1) if (f >= bounds[i]!) return i;
  return 0;
}
