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

/**
 * `norm` plus diacritic folding, so answers typed without Turkish letters still match:
 * "birkac gun once" = "Birkaç gün önce", "hayir" = "Hayır", "ACIYOR" = "acıyor". Fold both sides.
 */
export function fold(s: string, lang: Lang = "tr"): string {
  return norm(s, lang).normalize("NFKD").replace(/\p{M}/gu, "").replace(/ı/g, "i");
}

const escape = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Whole-word alternation; `\b` is ASCII-only in JS, so non-ASCII letters need explicit boundaries. */
const words = (lang: Lang, ws: readonly string[]) =>
  new RegExp(`(?:^|\\s)(?:${ws.map((w) => escape(fold(w, lang))).join("|")})(?=\\s|$)`);

export type MetaIntent = "why_asked" | "not_understood" | "repeat" | "call_staff" | "stop";

/** Meta replies (mirrors the server's deterministic reader: tr incl. ASCII, en, ru, ar basics). */
const META: [MetaIntent, readonly string[]][] = [
  ["why_asked", ["ne alakası var", "ne alaka", "alakası yok", "ne ilgisi var", "ilgisi yok", "neden soruyorsunuz", "neden soruyorsun", "niye soruyorsunuz", "niye soruyorsun", "niye soruyosun", "neden sordunuz", "why are you asking", "why do you ask", "what does that have to do", "зачем вы спрашиваете", "при чем тут", "причем тут", "لماذا تسأل", "ما علاقة"]],
  ["not_understood", ["anlamadım", "anlayamadım", "anlamıyorum", "ne demek", "nasıl yani", "hangisi ne", "what do you mean", "i don't understand", "don't understand", "не понимаю", "не понял", "не поняла", "لم أفهم", "لا أفهم"]],
  ["repeat", ["tekrar eder misiniz", "tekrar eder misin", "bir daha söyler misiniz", "ne dediniz", "say that again", "повторите", "ещё раз"]],
  ["call_staff", ["görevli", "yardım istiyorum", "yardım edin", "i need help", "call staff", "позовите", "помогите", "ساعدني"]],
  ["stop", ["yoruldum", "bitirmek istiyorum", "i want to stop", "хватит", "تعبت"]],
];
const META_RE: [MetaIntent, RegExp][] = META.map(([k, ws]) => [k, words("tr", ws)]);

/**
 * A reply about the conversation ("why are you asking this?", "what does that mean?", "repeat", "call
 * staff", "stop"): never an answer and never a yes to a read-back. A lone "?" is not understood.
 */
export function metaIntent(spoken: string, lang: Lang = "tr"): MetaIntent | null {
  if (/[?¿؟]/.test(spoken) && /^[\s?¿؟]+$/.test(spoken)) return "not_understood";
  const t = fold(spoken, lang);
  if (!t) return null;
  for (const [k, re] of META_RE) if (re.test(t)) return k;
  return null;
}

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
  if (metaIntent(spoken, lang)) return q.kind === "yes_no" ? "not_understood" : null;
  const t = fold(spoken, lang);
  if (!t) return null;
  if (q.kind === "yes_no") {
    const hits = yesNo(dict, lang).filter(([, re]) => re.test(t)).map(([v]) => v);
    if (hits.includes("not_understood")) return "not_understood";
    if (hits.includes("unknown")) return q.allow_unknown ? "unknown" : null;
    return hits.length === 1 ? (hits[0] ?? null) : null;
  }
  if (q.kind === "single_choice" || q.kind === "scale") {
    const hits = q.options.filter((o) => t.includes(fold(o.text_tr, lang)));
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
