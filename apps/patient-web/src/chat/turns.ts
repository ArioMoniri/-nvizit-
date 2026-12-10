/**
 * How an assistant turn is laid out: long turns as a few short bubbles (slow readers), and the sentence
 * that actually asks something in bold. Pure text functions; the spoken text is never changed.
 */

/** A turn longer than this (characters) is split into short bubbles. */
export const SPLIT_AT = 140;
/** Target length of one short bubble. */
const CHUNK = 100;

const QUESTION_END = /[?؟][”"»')\]]*$/u;

/** Sentences: a break after . ! ? ؟ … only where whitespace follows (so "1.5" and “… ağrıyor.” ya da stay whole). */
export function sentences(text: string): string[] {
  return text
    .trim()
    .split(/(?<=[.!?؟…])\s+/u)
    .filter(Boolean);
}

/** The lead-in, the run of question sentences (first one onwards), and anything said after it. */
export function askParts(text: string): { lead: string; ask: string; tail: string } {
  const s = sentences(text);
  const first = s.findIndex((x) => QUESTION_END.test(x));
  if (first < 0) return { lead: text.trim(), ask: "", tail: "" };
  let end = first;
  while (end + 1 < s.length && QUESTION_END.test(s[end + 1]!)) end += 1;
  return { lead: s.slice(0, first).join(" "), ask: s.slice(first, end + 1).join(" "), tail: s.slice(end + 1).join(" ") };
}

/** Short bubbles for a long turn; a run of questions is never split apart. */
export function splitTurn(text: string): string[] {
  const trimmed = text.trim();
  if (trimmed.length <= SPLIT_AT) return [trimmed];
  const { lead, ask, tail } = askParts(trimmed);
  const units = [...sentences(lead), ...(ask ? [ask] : []), ...sentences(tail)];
  if (units.length < 2) return [trimmed];
  const out: string[] = [];
  for (const u of units) {
    const last = out.at(-1);
    if (last !== undefined && last.length + 1 + u.length <= CHUNK) out[out.length - 1] = `${last} ${u}`;
    else out.push(u);
  }
  return out;
}
