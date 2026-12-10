import type { Dict, Lang } from "@/i18n";
import { fmtNumber } from "@/i18n/format";
import type { InterpretCandidate, Question } from "@/lib/schemas";
import { matchSpoken, norm, parseDecimal, spokenNumber } from "@/lib/voiceMatch";
import type { Candidate } from "./model";

/** A tappable example answer under a question. `value` is what is submitted. */
export interface Chip {
  key: string;
  label: string;
  value: unknown;
  quiet?: boolean;
}

/** Shown before "Diğer seçenekler" when a question has many options. */
export const EXAMPLE_LIMIT = 5;

/** Scale questions without options are 0–10. */
function scaleOptions(q: Question): { code: string; text_tr: string }[] {
  return q.options.length > 0 ? q.options : Array.from({ length: 11 }, (_, i) => ({ code: String(i), text_tr: String(i) }));
}

/** Label of a submitted value in the patient's language (for read-backs and "noted"). */
export function valueLabel(q: Question, value: unknown, t: Dict, lang: Lang): string {
  if (q.kind === "yes_no" || value === "unknown") {
    if (value === "yes") return t.chat.yes;
    if (value === "no") return t.chat.no;
    if (value === "unknown") return t.chat.unknown;
  }
  if (Array.isArray(value)) return value.map((v) => valueLabel(q, v, t, lang)).join(", ");
  if (q.kind === "number" && typeof value === "number") return `${fmtNumber(value, lang)}${q.unit ? ` ${q.unit.text_tr}` : ""}`;
  const opt = scaleOptions(q).find((o) => o.code === String(value));
  return opt?.text_tr ?? String(value);
}

/**
 * Example chips for a question: never the whole answer space as an exam, a few typical answers. Choice
 * items list their options (more behind "Diğer seçenekler"); yes/no gets Evet / Hayır; numbers and free
 * text have none. "Bilmiyorum" is offered whenever the item allows it.
 */
export function exampleChips(q: Question, t: Dict, more = false): { chips: Chip[]; hasMore: boolean } {
  const chips: Chip[] = [];
  let hasMore = false;
  if (q.kind === "yes_no") {
    chips.push({ key: "yes", label: t.chat.yes, value: "yes" }, { key: "no", label: t.chat.no, value: "no" });
  } else if (q.kind === "single_choice" || q.kind === "multi_choice" || q.kind === "scale") {
    const opts = scaleOptions(q);
    const scale = q.kind === "scale" && q.options.length === 0;
    const shown = more || scale || opts.length <= EXAMPLE_LIMIT + 1 ? opts : opts.slice(0, EXAMPLE_LIMIT);
    hasMore = shown.length < opts.length;
    for (const o of shown) chips.push({ key: o.code, label: o.text_tr, value: scale ? Number(o.code) : o.code });
  }
  if (q.allow_unknown && q.kind !== "multi_choice") chips.push({ key: "unknown", label: t.chat.unknown, value: "unknown", quiet: true });
  return { chips, hasMore };
}

/** Value of a candidate from the interpret endpoint: the option code, else the typed value. */
export function candidateOf(c: InterpretCandidate): Candidate {
  return { value: c.code ?? c.value, label: c.label };
}

/**
 * The patient's own number, read deterministically ("100", "37,5", "1.000"); null when there is none or it
 * is ambiguous ("2.5" in Turkish). Out-of-range numbers come back with `inRange: false`.
 */
export function readNumber(q: Question, text: string, lang: Lang): { value: number; inRange: boolean } | null {
  const raw = spokenNumber(text) ?? text.trim();
  const n = parseDecimal(raw, lang);
  if (n == null || !Number.isFinite(n)) return null;
  const inRange = (q.min == null || n >= q.min) && (q.max == null || n <= q.max);
  return { value: n, inRange };
}

/**
 * Offline reading of a free-text answer, used only when the interpret endpoint is unavailable (older api).
 * Whole-word matches against the item's own options; every result is still read back for confirmation.
 */
export function localCandidates(q: Question, text: string, t: Dict, lang: Lang): Candidate[] {
  if (q.kind === "number") {
    const n = readNumber(q, text, lang);
    return n?.inRange ? [{ value: n.value, label: valueLabel(q, n.value, t, lang) }] : [];
  }
  if (q.kind === "multi_choice") {
    const said = ` ${norm(text, lang)} `;
    return q.options.filter((o) => said.includes(` ${norm(o.text_tr, lang)} `)).map((o) => ({ value: o.code, label: o.text_tr }));
  }
  const hit = matchSpoken(q, text, t, lang);
  if (!hit || hit === "not_understood") return [];
  const value = q.kind === "scale" && q.options.length === 0 ? Number(hit) : hit;
  return [{ value, label: valueLabel(q, value, t, lang) }];
}

/** Yes/no reading of a reply to a read-back ("evet", "yok, öyle değil"); null when it is anything else. */
export function replyYesNo(text: string, t: Dict, lang: Lang): "yes" | "no" | null {
  const q = { item_id: "_", kind: "yes_no", text_tr: "", help_tr: null, options: [], unit: null, allow_skip: false, allow_unknown: false, tier: "T2", clip_url: null, group_id: null, min: null, max: null } as const;
  const hit = matchSpoken(q, text, t, lang);
  return hit === "yes" || hit === "no" ? hit : null;
}
