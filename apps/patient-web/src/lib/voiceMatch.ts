import { parseClinicalInput } from "@onvizit/ui";
import type { Dict, Lang } from "@/i18n";
import { tr } from "@/i18n/tr";
import { fmtNumber as fmtLocal } from "@/i18n/format";
import type { Question, YesNoValue } from "./schemas";

/** Language-aware normalisation (Turkish İ/ı casing) for matching a spoken answer to on-screen choices. */
export function norm(s: string, lang: Lang = "tr"): string {
  return s
    .toLocaleLowerCase(lang === "tr" ? "tr-TR" : lang)
    .replace(/[.,!?;:"'()]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const escape = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Whole-word alternation; `\b` is ASCII-only in JS, so non-ASCII letters need explicit boundaries. */
const words = (lang: Lang, ws: readonly string[]) =>
  new RegExp(`(?:^|\\s)(?:${ws.map((w) => escape(norm(w, lang))).join("|")})(?=\\s|$)`);

/** Yes/no word patterns from the session dictionary, most specific first. */
function yesNo(t: Dict, lang: Lang): [YesNoValue, RegExp][] {
  return [
    ["not_understood", words(lang, t.voice.notUnderstood)],
    ["unknown", words(lang, t.voice.unknown)],
    ["no", words(lang, t.voice.no)],
    ["yes", words(lang, t.voice.yes)],
  ];
}

/**
 * Suggests which button a spoken answer refers to. Only a single unambiguous match is returned;
 * the patient still taps to answer. Nothing here interprets clinical meaning.
 */
export function matchSpoken(q: Question, spoken: string, dict: Dict = tr, lang: Lang = "tr"): string | null {
  const t = norm(spoken, lang);
  if (!t) return null;
  if (q.kind === "yes_no") {
    const hits = yesNo(dict, lang).filter(([, re]) => re.test(t)).map(([v]) => v);
    if (hits.includes("not_understood")) return "not_understood";
    if (hits.includes("unknown")) return q.allow_unknown ? "unknown" : null;
    return hits.length === 1 ? (hits[0] ?? null) : null;
  }
  if (q.kind === "single_choice" || q.kind === "scale") {
    const hits = q.options.filter((o) => t.includes(norm(o.text_tr, lang)));
    return hits.length === 1 ? (hits[0]?.code ?? null) : null;
  }
  return null;
}

/** First number in a transcript ("2,5", "1.000", "1.200,5"), as a string for the number field. */
export function spokenNumber(spoken: string): string | null {
  const m = spoken.match(/\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?/);
  return m ? m[0] : null;
}

/**
 * Turkish: tr-TR reading (comma decimal, dot thousands); null when empty, invalid or ambiguous ("2.5").
 * Other languages: a plain number with either "," or "." as the decimal mark ("37.5", "37,5").
 */
export function parseDecimal(s: string, lang: Lang = "tr"): number | null {
  if (lang !== "tr") {
    const t = s.trim();
    return /^\d+(?:[.,]\d+)?$/.test(t) ? Number(t.replace(",", ".")) : null;
  }
  const r = parseClinicalInput(s);
  return r.kind === "ok" ? r.value : null;
}

export function fmtNumber(n: number, lang: Lang = "tr"): string {
  return fmtLocal(n, lang);
}

/** Option codes that mean "none of these" (content packs use `none` for "Hiçbiri"): exclusive with every other option. */
export const NONE_CODES: ReadonlySet<string> = new Set(["none"]);

/** Multi-choice toggle: picking "Hiçbiri" clears the others; picking any other option clears "Hiçbiri". */
export function toggleMulti(picked: readonly string[], code: string): string[] {
  if (picked.includes(code)) return picked.filter((x) => x !== code);
  if (NONE_CODES.has(code)) return [code];
  return [...picked.filter((x) => !NONE_CODES.has(x)), code];
}
