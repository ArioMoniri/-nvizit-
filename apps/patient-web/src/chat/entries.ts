import type { Dict, Lang } from "@/i18n";
import { fmtNumber } from "@/i18n/format";
import type { ClarifyTap, ConfirmedEntry, EntryFrequency, ListEntry } from "@/lib/schemas";
import type { ClarifyOutcome } from "./MedicineClarify";

/**
 * Medicine, allergy and condition lists (medicine capture). The api reads the patient's list answer into
 * entries against its signed lexicon; the booth shows each as a chip and never stores an entry silently: a
 * matched (`ok`) or unsure (`check`) name is confirmed or corrected, a nameless one (`unknown`) is typed or
 * skipped with "Bilmiyorum". The answer's value stays the patient's text (with their corrections); the entries ride
 * along for staff. Every word shown here is fixed catalogue copy or the patient's own / the lexicon's name.
 */

export type ListKind = "medicines" | "allergies" | "conditions";

const LISTS: Record<string, ListKind> = {
  medicine_list: "medicines",
  current_medications: "medicines",
  allergy_list: "allergies",
  chronic_illness_list: "conditions",
};

export function listKind(itemId: string): ListKind | null {
  return LISTS[itemId] ?? null;
}

/** An entry as the patient is leaving it: `decision` null until confirmed, corrected, typed or skipped. */
export interface EntryDraft {
  entry: ListEntry;
  decision: ConfirmedEntry["decision"] | null;
  /** The name to keep (the lexicon's, a tapped suggestion or what the patient typed); null when unknown. */
  name: string | null;
  /** Medicine clarification: the taps and how it ended (sent with the answer; the api recomputes it). */
  clarify?: ClarifyOutcome;
}

/** An options chip: "Glifor (metformin)"; an ingredient shown alone when it is the name. */
export function optionLabel(o: { name: string; ingredient: string }): string {
  return o.name.toLocaleLowerCase("tr") === o.ingredient.toLocaleLowerCase("tr") ? o.name : `${o.name} (${o.ingredient})`;
}

/** The answers of a clarification by question (the last one wins; "Bilmiyorum" left out). */
function clarifyAnswers(history: readonly ClarifyTap[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const h of history) if (h.step === "question" && h.answer !== "unknown") out[h.id] = h.answer;
  return out;
}

/**
 * What the patient told about a medicine, in the session language, for the answer's text (read back and in
 * the summary): "Ne için: Tansiyon; Günde 1; sabah, aç karnına; Yazan: Kardiyoloji". Catalogue words only;
 * the dose as the patient typed it.
 */
export function clarifyNote(history: readonly ClarifyTap[], t: Dict): string {
  const c = t.medClarify;
  const a = clarifyAnswers(history);
  const parts: string[] = [];
  const pick = <T extends Record<string, string>>(table: T, code: unknown): string | null => (typeof code === "string" && code in table ? table[code as keyof T]! : null);
  const use = pick(c.indication, a.indication);
  if (use) parts.push(`${c.usedFor}: ${use}`);
  const times = pick(c.times, a.times);
  if (times) parts.push(times);
  const timing = a.timing as { when?: string[]; food?: string | null } | undefined;
  if (timing) {
    const words = [...(timing.when ?? []).map((w) => pick(t.meds.when, w)), pick(t.meds.food, timing.food)].filter(Boolean);
    if (words.length) parts.push(words.join(", "));
  }
  const dose = a.dose as { text?: string } | undefined;
  if (dose?.text) parts.push(dose.text);
  const look = a.appearance as { shape?: string | null; colour?: string | null } | undefined;
  if (look) {
    const words = [pick(c.shape, look.shape), pick(c.colour, look.colour)].filter(Boolean);
    if (words.length) parts.push(words.join(", "));
  }
  const by = pick(c.prescriber, a.prescriber);
  if (by) parts.push(`${c.prescribedBy}: ${by}`);
  const since = pick(c.duration, a.duration);
  if (since) parts.push(since);
  return parts.join("; ");
}

/**
 * Every entry waits for the patient, a matched (`ok`) one too: it is shown with "Evet" pre-selected and
 * "Düzelt", and is "confirmed" only on the patient's tap. Staff read "hasta onayladı" as exactly that
 * (sim review r5 R5-C2: "şeker babam var" was a Diyabet confirmed without being shown).
 */
export function initialDrafts(entries: readonly ListEntry[], settled: readonly EntryDraft[] = []): EntryDraft[] {
  // Entries the patient already confirmed on the yes/no question's card come first, settled (shown, not asked again).
  return [...settled, ...entries.map((entry) => ({ entry, decision: null, name: entry.name }))];
}

/**
 * ONVIZIT_LEAN_CONFIRM: an entry shown already accepted (still with "Düzelt"), kept with the list's one
 * "Tamam, devam": an exact, sure lexicon hit of a medicine or an allergy, heard as its own name. Never a
 * condition (sim review r5 R5-C2: "şeker babam var" read as the patient's diabetes), never a dialect word shown
 * beside the lexicon name, never an entry the medicine clarification asks about (it asks "Ne için?" instead).
 */
export function recognised(e: ListEntry, kind: ListKind): boolean {
  if (kind === "conditions" || e.status !== "ok" || e.match !== "exact" || !e.name || e.clarify) return false;
  return !e.display || e.display === e.name;
}

export function pending(drafts: readonly EntryDraft[]): boolean {
  return drafts.some((d) => d.decision === null);
}

/** "metformin" → "Metformin" (brands keep their own spelling). */
export function displayName(name: string, lang: Lang): string {
  const first = name.charAt(0);
  return (lang === "tr" ? first.toLocaleUpperCase("tr") : first.toUpperCase()) + name.slice(1);
}

/** "günde 2 · sabah, akşam · aç karnına" in the session language. */
export function freqLabel(f: EntryFrequency | null | undefined, t: Dict, lang: Lang): string | null {
  if (!f) return null;
  const m = t.meds;
  const parts: string[] = [];
  const n = f.times != null ? fmtNumber(f.times, lang) : null;
  if (f.per && n) parts.push(f.per === "day" ? m.perDay(n) : f.per === "week" ? m.perWeek(n) : m.perMonth(n));
  else if (f.per) parts.push(f.per === "day" ? m.daily : f.per === "week" ? m.weekly : m.monthly);
  if (f.every_other_day) parts.push(m.everyOtherDay);
  if (f.when.length) parts.push(f.when.map((w) => m.when[w]).join(", "));
  if (f.food) parts.push(m.food[f.food]);
  if (f.as_needed) parts.push(m.asNeeded);
  return parts.length ? parts.join(" · ") : null;
}

/** The chip's text: "Metformin 1000 mg · günde 2"; a nameless entry shows the patient's own words. */
export function entryLabel(d: EntryDraft, t: Dict, lang: Lang): string {
  const e = d.entry;
  // An allergen keeps the patient's own word beside the lexicon name ("Domates (pamador)").
  const name = d.name ? (d.name === e.name && e.display ? e.display : displayName(d.name, lang)) : e.heard || e.said;
  const dose = e.dose != null ? `${fmtNumber(e.dose, lang)}${e.unit ? ` ${t.meds.units[e.unit]}` : ""}` : "";
  const freq = freqLabel(e.frequency, t, lang);
  // An ICD-10 code the patient gave goes with the condition ("Diyabet · E11"), never instead of it.
  const icd = e.icd && name.toLocaleUpperCase("tr") !== e.icd ? e.icd : null;
  return [[name, dose].filter(Boolean).join(" "), freq, icd].filter(Boolean).join(" · ");
}

/** The name a reply card asks about: the lexicon's (or, unverified, the patient's own words). */
export function replyName(e: ListEntry, lang: Lang): string {
  return e.name ? displayName(e.name, lang) : e.heard || e.said;
}

/**
 * "Evet, bu" on a reply card: every entry as the patient confirmed it. A lexicon name is "confirmed"; the
 * patient's own words (unverified, or an ICD-10 code the table does not map) are "typed", their words as
 * the name. Never called without the patient's tap (P2).
 */
export function confirmedReply(entries: readonly ListEntry[]): EntryDraft[] {
  return entries.map((entry) =>
    entry.name ? { entry, decision: "confirmed", name: entry.name } : { entry, decision: "typed", name: (entry.heard || entry.said).slice(0, 120) },
  );
}

/** "Hayır, düzelteyim": the entries opened for correcting (a lexicon name gets "Düzelt", the rest a field). */
export function forFixing(entries: readonly ListEntry[]): ListEntry[] {
  return entries.map((e) => (e.name ? { ...e, status: "check" as const, suggestions: e.suggestions.length ? e.suggestions : [e.name] } : { ...e, status: "unknown" as const }));
}

/** Revision 14: a vague condition ("kalp", "tiroit") the patient is asked to name ("Hangisi?"). */
export function hasVague(entries: readonly ListEntry[], kind: ListKind): boolean {
  return kind === "conditions" && entries.some((e) => e.reason === "vague" && e.status === "check");
}

/** What `POST /answers` carries as `entries`. */
export function toConfirmed(drafts: readonly EntryDraft[]): ConfirmedEntry[] {
  return drafts.map((d) => ({
    said: d.entry.said || null,
    name: d.decision === "dont_know" ? null : d.name,
    // A changed name loses the lexicon's ingredient; the api finds it again for a lexicon name.
    ingredient: d.name === d.entry.name ? d.entry.ingredient : null,
    code: d.name === d.entry.name ? d.entry.code : null,
    dose: d.entry.dose,
    unit: d.entry.unit,
    frequency: d.entry.frequency,
    match: d.entry.match,
    score: d.entry.score,
    ...(d.entry.icd ? { icd: d.entry.icd } : {}),
    decision: d.decision ?? "dont_know",
    ...(d.clarify
      ? {
          clarify: {
            mode: d.clarify.mode,
            heard: d.entry.heard || null,
            status: d.entry.status,
            reason: d.entry.reason,
            drug_class: d.entry.drug_class,
            history: d.clarify.history,
          },
        }
      : {}),
  }));
}

const FOLD: Record<string, string> = { ı: "i", ş: "s", ğ: "g", ç: "c", ö: "o", ü: "u", â: "a", î: "i", û: "u" };

/** Lower case with Turkish letters folded, one character for one (positions stay the same). */
function foldSameLength(text: string): string {
  return text.split("").map((ch) => {
    const low = ch.toLocaleLowerCase("tr").charAt(0) || ch;
    return FOLD[low] ?? low;
  }).join("");
}

/**
 * The answer's text with the patient's corrections: a corrected name replaces what was heard
 * ("metformil" → "metformin"), a typed name goes next to the words it names ("tansiyon hapı (Beloc)"), a
 * confirmed allergen heard as another word gets the lexicon name with that word ("pamador" → "Domates (pamador)").
 * A name not found in the text is added at the end.
 */
export function applyToText(display: string, drafts: readonly EntryDraft[], t?: Dict): string {
  let text = display;
  const extra: string[] = [];
  for (const d of drafts) {
    // A clarified medicine: the lexicon name with the patient's words ("Glifor (glif)"), or the words with what
    // the patient told about it ("beyaz küçük hap (Ne için: Tansiyon; …)"), so the read-back and summary carry it.
    const note = d.clarify && t ? clarifyNote(d.clarify.history, t) : "";
    const clarified = d.clarify && (d.decision === "picked" || note);
    // A confirmed allergen heard as another word ("pamador") is kept as the lexicon name with that word.
    const named =
      !clarified && d.decision === "confirmed" && d.name && d.name === d.entry.name && d.entry.display && d.entry.display !== d.entry.name;
    if (!clarified && ((d.decision !== "corrected" && d.decision !== "typed" && !named) || !d.name)) continue;
    const heard = d.entry.heard || d.entry.said;
    const at = heard ? foldSameLength(text).indexOf(foldSameLength(heard)) : -1;
    const words = at >= 0 ? text.slice(at, at + heard.length) : "";
    if (named && at < 0) continue;
    const inner = (said: string) => [said, note].filter(Boolean).join("; ");
    const put = clarified
      ? d.name && d.name.toLocaleLowerCase("tr") !== words.toLocaleLowerCase("tr")
        ? `${d.name} (${inner(words)})`
        : note
          ? `${words || d.name || ""} (${note})`
          : words
      : named
        ? `${d.name} (${words})`
        : d.decision === "corrected"
          ? d.name!
          : `${words} (${d.name})`;
    if (clarified && at < 0) {
      extra.push(d.name ? `${d.name}${note ? ` (${note})` : ""}` : `${heard}${note ? ` (${note})` : ""}`);
      continue;
    }
    if (at >= 0) text = text.slice(0, at) + put + text.slice(at + heard.length);
    else extra.push(d.name!);
  }
  return [text, ...extra].filter((s) => s.trim()).join(", ");
}
