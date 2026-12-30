import type { Dict, Lang } from "@/i18n";
import { fmtNumber, intlLocale } from "@/i18n/format";
import type { InterpretCandidate, Question } from "@/lib/schemas";
import { fold as foldText, matchSpoken, hasBut, metaIntent, norm, slangYesNo, parseDecimal, spokenNumber } from "@/lib/voiceMatch";
import type { Candidate } from "./model";
import { daysAgo, heightCm, readDate, readDuration, wordNumber, type Duration } from "./spoken";
import { dropScaleEcho } from "@/lib/numbersTr";

/**
 * A tappable example answer under a question. With `value` it is the answer (submitted, or read back on
 * red-flag items); without it the label goes through interpret like the patient's own words.
 */
export interface Chip {
  key: string;
  label: string;
  value?: unknown;
  quiet?: boolean;
}

/** Up to this many options are all shown; longer lists show `EXAMPLE_LIMIT` and "Diğer seçenekler". */
export const OPTIONS_ALL = 8;
export const EXAMPLE_LIMIT = 5;

/** Scale questions without options are 0–10. */
/** The unit word agreeing with `n` in the session language ("2 дня", "3 أيام", "1 day"): the api's `forms` by
 * CLDR plural category (`Intl.PluralRules`), else the signed word. */
export function unitWord(unit: NonNullable<Question["unit"]>, n: number, lang: Lang): string {
  const forms = unit.forms;
  if (!forms) return unit.text_tr;
  const found = Number.isInteger(n) ? new Intl.PluralRules(intlLocale(lang)).select(n) : "other";
  return forms[found] ?? forms.other ?? unit.text_tr;
}

export function isZeroToTen(q: Question): boolean {
  return q.kind === "scale" && q.options.length === 0;
}

/** Small counts (obstetric history) get a stepper. */
export function isStepper(q: Question): boolean {
  return q.kind === "number" && (q.widget === "stepper" || (q.min === 0 && q.max != null && q.max <= 20 && !q.unit));
}

function scaleOptions(q: Question): { code: string; text_tr: string }[] {
  return isZeroToTen(q) ? Array.from({ length: 11 }, (_, i) => ({ code: String(i), text_tr: String(i) })) : q.options;
}

const isDuration = (v: unknown): v is Duration => !!v && typeof v === "object" && "amount" in v && "unit" in v;

/** "28 Kasım 2026" in the session language (Western digits). */
export function dateLabel(iso: string, lang: Lang): string {
  const d = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat(intlLocale(lang), { day: "numeric", month: "long", year: "numeric" }).format(d);
}

/** Label of a submitted value in the patient's language (read-backs and "Not aldım"). */
export function valueLabel(q: Question, value: unknown, t: Dict, lang: Lang): string {
  if (value === "unknown") return q.kind === "date" ? t.chat.dontRemember : t.chat.unknown;
  if (q.kind === "yes_no") {
    if (value === "yes") return t.chat.yes;
    if (value === "no") return t.chat.no;
  }
  if (Array.isArray(value)) return value.map((v) => valueLabel(q, v, t, lang)).join(", ");
  if (isDuration(value)) return value.amount === 0 && value.unit === "day" ? t.chat.today : t.chat.ago(t.chat.units[value.unit](fmtNumber(value.amount, lang)));
  if (q.kind === "date" && typeof value === "string") return dateLabel(value, lang);
  if (q.kind === "number" && typeof value === "number") return `${fmtNumber(value, lang)}${q.unit ? ` ${unitWord(q.unit, value, lang)}` : ""}`;
  const opt = scaleOptions(q).find((o) => o.code === String(value));
  return opt?.text_tr ?? String(value);
}

/**
 * Example chips for a question: a few typical answers, never an exam. The pack's own `examples` win;
 * otherwise choice items list their options, yes/no gets Evet / Hayır, onsets and dates get everyday
 * spans. "Bilmiyorum" ("Hatırlamıyorum" for dates) is always offered when the item allows it.
 */
export function exampleChips(q: Question, t: Dict, lang: Lang, more = false, today: Date = new Date()): { chips: Chip[]; hasMore: boolean } {
  const chips: Chip[] = [];
  let hasMore = false;
  if (q.examples?.length) {
    q.examples.forEach((e, i) => chips.push({ key: `ex${i}`, label: e.label, value: e.value }));
  } else if (q.kind === "yes_no") {
    chips.push({ key: "yes", label: t.chat.yes, value: "yes" }, { key: "no", label: t.chat.no, value: "no" });
  } else if (q.kind === "single_choice" || q.kind === "multi_choice" || (q.kind === "scale" && !isZeroToTen(q))) {
    const shown = more || q.options.length <= OPTIONS_ALL ? q.options : q.options.slice(0, EXAMPLE_LIMIT);
    hasMore = shown.length < q.options.length;
    for (const o of shown) chips.push({ key: o.code, label: o.text_tr, value: o.code });
  } else if (q.kind === "duration") {
    t.chat.onsetExamples.forEach((label, i) => chips.push({ key: `on${i}`, label }));
  } else if (q.kind === "date") {
    const spans: Duration[] = [
      { amount: 1, unit: "week" },
      { amount: 2, unit: "week" },
      { amount: 1, unit: "month" },
    ];
    for (const d of spans) chips.push({ key: `${d.amount}${d.unit}`, label: valueLabel(q, d, t, lang), value: daysAgo(today, d) });
  }
  if (q.allow_unknown && !chips.some((c) => c.value === "unknown")) chips.push({ key: "unknown", label: q.kind === "date" ? t.chat.dontRemember : t.chat.unknown, value: "unknown", quiet: true });
  return { chips, hasMore };
}

/**
 * Value of a candidate from the interpret endpoint: the option code, else the typed value. Shown and read
 * back as what the answer stores when the server says it ("1 hafta önce", never only the option "Birkaç
 * hafta önce" for "bi hafta oldu": sim review r23 m6).
 */
export function candidateOf(c: InterpretCandidate): Candidate {
  return { value: c.code ?? c.value, label: c.said_label?.trim() || c.label };
}

/**
 * The patient's own number, read deterministically ("100", "37,5", "yedi", "bir yetmiş beş" for a height
 * in cm); null when there is none or it is ambiguous ("2.5" in Turkish).
 */
export function readNumber(q: Question, text: string, lang: Lang): { value: number; inRange: boolean } | null {
  // A 0–10 score is read without the scale said back ("sıfır ile on arasında yedi", "10 üzerinden 7"),
  // its words and digits as one (lib/numbersTr.ts).
  if (lang === "tr" && q.kind === "scale") text = dropScaleEcho(text);
  const digits = spokenNumber(text);
  const words = digits ? null : wordNumber(text, lang);
  let n = digits ? parseDecimal(digits, lang) : words && Number.isFinite(words.value) ? words.value : null;
  if (q.unit?.code === "cm") n = heightCm(n, words);
  if (n == null || !Number.isFinite(n)) return null;
  const inRange = (q.min == null || n >= q.min) && (q.max == null || n <= q.max);
  return { value: n, inRange };
}

/**
 * Offline reading of a free-text answer, used only when the interpret endpoint is unavailable (older api).
 * Whole-word matches against the item's own options; every result is still read back for confirmation.
 */
export function localCandidates(q: Question, text: string, t: Dict, lang: Lang, today: Date = new Date()): Candidate[] {
  if (q.kind === "number" || isZeroToTen(q)) {
    const n = readNumber(isZeroToTen(q) ? { ...q, min: 0, max: 10 } : q, text, lang);
    return n?.inRange ? [{ value: n.value, label: valueLabel(q, n.value, t, lang) }] : [];
  }
  if (q.kind === "duration") {
    const d = readDuration(text, lang);
    return d ? [{ value: d, label: valueLabel(q, d, t, lang) }] : [];
  }
  if (q.kind === "date") {
    const iso = readDate(text, lang, today);
    return iso ? [{ value: iso, label: valueLabel(q, iso, t, lang) }] : [];
  }
  if (q.kind === "multi_choice") {
    const said = ` ${norm(text, lang)} `;
    return q.options.filter((o) => said.includes(` ${norm(o.text_tr, lang)} `)).map((o) => ({ value: o.code, label: o.text_tr }));
  }
  const hit = matchSpoken(q, text, t, lang);
  if (!hit || hit === "not_understood") return [];
  return [{ value: hit, label: valueLabel(q, hit, t, lang) }];
}

const YES_NO: Question = { item_id: "_", kind: "yes_no", text_tr: "", help_tr: null, options: [], unit: null, allow_skip: false, allow_unknown: false, tier: "T2", clip_url: null, group_id: null, min: null, max: null };

/** Yes/no reading of a reply to a read-back ("evet", "yok, öyle değil"); null when it is anything else. */
/**
 * Pack revision 10 (F7): the told value a question checks ("Anlattığınıza göre: …. Doğru mu?"), or null
 * when the question is asked as itself. "Evet" answers with this value; "Hayır" asks the question.
 */
export function toldConfirm(q: Question): { value: unknown; label: string } | null {
  const told = q.told;
  if (!q.confirm_tr?.trim() || !told || told.value === undefined || told.value === null) return null;
  return { value: told.value, label: told.value_tr };
}

/**
 * C-SIM verify-5 finding 13 (C-MED ruling): the check of a part the story told («… 20 dakikadan uzun sürdüğünü
 * söylediniz. Dinlenirken mi başladı?») asks a question of its own, so its "Hayır" is the answer "no" (no re-ask
 * of the signed question). Every other told check keeps the re-ask (F7).
 */
export function isPartCheck(q: Question): boolean {
  return !!q.told?.part && q.kind === "yes_no" && toldConfirm(q) !== null;
}

export function replyYesNo(text: string, t: Dict, lang: Lang): "yes" | "no" | null {
  // "Evet ama …" is not a plain yes: it is left to the hint (or the api's reading).
  if (hasBut(text, lang)) return null;
  // Everyday short forms first ("he", "hıhı", "aynen", "yok yok"): read here, never sent to interpret.
  const slang = slangYesNo(text, lang);
  if (slang) return slang;
  const hit = matchSpoken(YES_NO, text, t, lang);
  return hit === "yes" || hit === "no" ? hit : null;
}

/** The session language's plain yes word alone ("evet", "yes", "да", "نعم"): the first of `t.voice.yes`. */
export function isPlainYes(text: string, t: Dict, lang: Lang): boolean {
  const said = fold(text, lang);
  return !!said && said === fold(t.voice.yes[0] ?? "", lang);
}

/** Lower case, punctuation off and Turkish letters folded ("Başım" → "basim"); shared with voiceMatch (#31). */
export const fold = (text: string, lang: Lang): string => foldText(text, lang);

/**
 * A direct answer the booth can take at once (no read-back): an option or example label said exactly
 * (letters folded), an exact yes/no/unknown word, or a number, date or span read deterministically and
 * in range. Anything looser goes through interpret and the check card.
 */
const NEGATIONS = ["degil", "not", "no", "ليس", "لا", "не", "нет"];

export function confidentLocal(q: Question, text: string, t: Dict, lang: Lang, today: Date = new Date()): Candidate | null {
  const said = fold(text, lang);
  if (!said) return null;
  if (q.allow_unknown && t.voice.unknown.some((w) => fold(w, lang) === said)) return { value: "unknown", label: valueLabel(q, "unknown", t, lang) };
  if (q.kind === "yes_no" && !q.examples?.length) {
    if (t.voice.yes.some((w) => fold(w, lang) === said)) return { value: "yes", label: t.chat.yes };
    if (t.voice.no.some((w) => fold(w, lang) === said)) return { value: "no", label: t.chat.no };
    return null;
  }
  if (q.kind === "number" || isZeroToTen(q) || q.kind === "date" || q.kind === "duration") {
    // Only a short, plain reply ("100", "yüz miligram", "3 gün önce"); a sentence or a negation
    // ("100 tane değil, 100 miligram") is left to interpret and the check card.
    const words = said.split(/[^\p{L}\p{N}.]+/u).filter(Boolean);
    if (words.length > 4 || words.some((w) => NEGATIONS.includes(w))) return null;
    const [c] = localCandidates(q, text, t, lang, today);
    return c ?? null;
  }
  for (const e of q.examples ?? []) if (e.value !== undefined && fold(e.label, lang) === said) return { value: e.value, label: e.label };
  if (q.kind === "single_choice" || q.kind === "scale") {
    const o = q.options.find((x) => fold(x.text_tr, lang) === said);
    return o ? { value: o.code, label: o.text_tr } : null;
  }
  return null;
}

/** A request about the question rather than an answer ("ne demek?", "neden soruyorsunuz?"). */
export type Intent = "why_asked" | "not_understood" | "repeat" | "stop" | "off_topic" | "remaining";

const INTENTS = { why: "why_asked", notUnderstood: "not_understood", repeat: "repeat", stop: "stop" } as const;

/** The api's `intent` when it sends one; else a short reply that is one of the fixed phrases, read locally. */
export function intentOf(text: string, t: Dict, lang: Lang, api?: string | null): Intent | null {
  if (api && ([...Object.values(INTENTS), "off_topic"] as string[]).includes(api)) return api as Intent;
  const said = fold(text, lang);
  if (!said || said.split(" ").length > 6) return null;
  for (const [k, v] of Object.entries(INTENTS)) {
    const words = t.booth2.guide.intents[k as keyof typeof INTENTS];
    if (words.some((w) => fold(w, lang) === said)) return v;
  }
  // The shared reader's meta phrases (mirrors the server's deterministic reader), short replies only.
  return metaIntent(text, lang);
}
