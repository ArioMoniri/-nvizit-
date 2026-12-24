import { parseClinicalInput } from "@onvizit/ui";
import type { Dict, Lang } from "@/i18n";
import { tr } from "@/i18n/tr";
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

export type MetaIntent = "why_asked" | "not_understood" | "repeat" | "stop" | "remaining";

/** Meta replies (mirrors the server's deterministic reader: tr incl. ASCII, en, ru, ar basics). */
const META: [MetaIntent, readonly string[]][] = [
  ["why_asked", ["ne alakası var", "ne alaka", "alakası yok", "ne ilgisi var", "ilgisi yok", "neden soruyorsunuz", "neden soruyorsun", "niye soruyorsunuz", "niye soruyorsun", "niye soruyosun", "neden sordunuz", "why are you asking", "why do you ask", "what does that have to do", "зачем вы спрашиваете", "при чем тут", "причем тут", "لماذا تسأل", "ما علاقة"]],
  ["not_understood", ["ne soruyorsun", "ne soruyorsunuz", "ne soruyosun", "neyi soruyorsun", "neyi soruyorsunuz", "what are you asking", "что вы спрашиваете", "ماذا تسأل", "anlamadım", "anlayamadım", "anlamıyorum", "ne demek", "nasıl yani", "hangisi ne", "what do you mean", "i don't understand", "don't understand", "не понимаю", "не понял", "не поняла", "لم أفهم", "لا أفهم"]],
  ["repeat", ["tekrar eder misiniz", "tekrar eder misin", "bir daha söyler misiniz", "ne dediniz", "say that again", "повторите", "ещё раз"]],
  ["stop", ["yoruldum", "bitirmek istiyorum", "i want to stop", "хватит", "تعبت"]],
  // Pack revision 15 (sign-off item 18): "how many questions are left?", answered with the estimate.
  ["remaining", ["kaç soru kaldı", "daha kaç soru var", "daha çok soru var mı", "daha soru var mı", "çok soru kaldı mı", "how many questions are left", "how many more questions", "сколько вопросов осталось", "كم سؤالا بقي", "كم سؤالًا بقي"]],
];
const META_RE: [MetaIntent, RegExp][] = META.map(([k, ws]) => [k, words("tr", ws)]);

/**
 * A reply about the conversation ("why are you asking this?", "what does that mean?", "repeat",
 * "stop"): never an answer and never a yes to a read-back. A lone "?" is not understood.
 */
export function metaIntent(spoken: string, lang: Lang = "tr"): MetaIntent | null {
  if (/[?¿؟]/.test(spoken) && /^[\s?¿؟]+$/.test(spoken)) return "not_understood";
  const t = fold(spoken, lang);
  if (!t) return null;
  for (const [k, re] of META_RE) {
    if (!re.test(t)) continue;
    // C-MED gate (3f.2e): "anlamadım ama göğsüm ağrıyor" carries a symptom: the server reads it (reader,
    // red flags), never a local re-ask. Only a reply that is the phrase plus fillers is not understood.
    if (k === "not_understood" && t.replace(new RegExp(re.source, "g"), " ").split(" ").some((w) => w && !CLARIFY_FILLER.has(w))) return null;
    return k;
  }
  return null;
}

const CLARIFY_FILLER = new Set(
  "ama ve de da ki ya yani acaba pardon efendim hocam abla abi soru soruyu bu bunu şu şunu o onu tam biraz bir bi ben beni sizi seni hiç tekrar daha lütfen şey but and sorry please the question this that но и простите вопрос"
    .split(" ")
    .map((w) => fold(w)),
);

/**
 * Turkish everyday yes/no ("he", "hıhı", "aynen", "tabi", "olur" / "yok", "yoo", "hayır", "değil", "yok
 * yok"), read locally for a pending check (the end-of-interview facts card, "anything else?"), where
 * `/interpret` is not available (409 outside the question screen). Only a whole short reply counts: at
 * most three words, every word a yes word or every word a no word, and no "ama"/"ancak" (a reply with a
 * "but" is never a plain yes). Letters are folded, so "hayir" and "HII HI" read too; a stretched vowel
 * ("heee", "yooo", "evettt") is squeezed first.
 */
const SLANG_YES = new Set(["evet", "he", "hee", "hı", "hıhı", "hıı", "ıhı", "aynen", "tabi", "tabii", "tabiki", "tabii ki", "olur", "tamam", "doğru", "elbette", "yes", "yeah", "yep", "да", "ага", "نعم", "أيوه", "اي"]);
const SLANG_NO = new Set(["hayır", "yok", "yoo", "yo", "değil", "olmaz", "no", "nope", "нет", "не", "لا"]);
const BUT = new Set(["ama", "ancak", "fakat", "lakin", "but", "но", "لكن"].map((w) => fold(w)));
const squeeze = (w: string) => w.replace(/(\p{L})\1{2,}/gu, "$1$1");
const SLANG_YES_F = new Set([...SLANG_YES].flatMap((w) => [fold(w), squeeze(fold(w))]));
const SLANG_NO_F = new Set([...SLANG_NO].flatMap((w) => [fold(w), squeeze(fold(w))]));

/** The reply has a "but" ("ama", "ancak"): it is never a plain yes or no to a check. */
export function hasBut(spoken: string, lang: Lang = "tr"): boolean {
  return fold(spoken, lang).split(" ").some((w) => BUT.has(w));
}

export function slangYesNo(spoken: string, lang: Lang = "tr"): "yes" | "no" | null {
  const said = fold(spoken, lang);
  if (!said) return null;
  const ws = said.split(" ").filter(Boolean);
  if (ws.length === 0 || ws.length > 3 || ws.some((w) => BUT.has(w))) return null;
  // "tabii ki", "hı hı": a two-word form is one word.
  const joined = ws.join(" ");
  const one = (set: Set<string>) => set.has(joined) || set.has(squeeze(joined)) || set.has(ws.join("")) || ws.every((w) => set.has(w) || set.has(squeeze(w)));
  const yes = one(SLANG_YES_F);
  const no = one(SLANG_NO_F);
  return yes === no ? null : yes ? "yes" : "no";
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

/** Option codes that mean "none of these" (content packs use `none` for "Hiçbiri"): exclusive with every other option. */
export const NONE_CODES: ReadonlySet<string> = new Set(["none"]);

/** Multi-choice toggle: picking "Hiçbiri" clears the others; picking any other option clears "Hiçbiri". */
export function toggleMulti(picked: readonly string[], code: string): string[] {
  if (picked.includes(code)) return picked.filter((x) => x !== code);
  if (NONE_CODES.has(code)) return [code];
  return [...picked.filter((x) => !NONE_CODES.has(x)), code];
}
