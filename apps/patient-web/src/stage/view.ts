import type { Dict, Lang } from "@/i18n";
import type { Collected, CollectedItem, CollectedSection } from "@/lib/schemas";
import { entryText } from "@/chat/CollectedPanel";
import type { Msg } from "@/chat/model";

/**
 * What the stage shows of the conversation, as pure functions of its data: the journey (sections as
 * stations), the notepad's summary (told, changed, skipped, missing, to come) and the history sheet (every answer, editable).
 * Labels and values are the server's signed labels and the patient's own answers; nothing is worded here.
 */

export type StationState = "done" | "cur" | "next";
export interface Station {
  id: string;
  title: string;
  state: StationState;
  /** Share of the section's items told, 0..100. */
  fill: number;
  /** Planned items still to settle in the section. */
  left: number;
}

const complete = (s: CollectedSection) => s.progress.total > 0 && s.progress.done >= s.progress.total;

/**
 * The section being asked now: the one that holds the question on screen (a skip can move the visit into a
 * later section while an earlier one is unfinished); without a question on screen (the story, the check of
 * what was told), the first section with something to check, else the first unfinished one. The journey
 * capsule and the notepad name the same one (RB-62 round 3: the capsule said "Ağrınız" over the aspirin
 * question the notepad had just shown as asked now).
 */
export function currentSectionIndex(sections: readonly CollectedSection[]): number {
  let cur = sections.findIndex((s) => s.items.some((it) => it.status === "asking"));
  if (cur < 0) cur = sections.findIndex((s) => s.items.some((it) => it.status === "to_check"));
  if (cur < 0) cur = sections.findIndex((s) => !complete(s));
  return cur;
}

/** The journey: finished sections, the one asked now (`currentSectionIndex`), and the others to come. */
export function journeyOf(collected: Collected | null | undefined): Station[] {
  const sections = collected?.sections ?? [];
  const cur = currentSectionIndex(sections);
  return sections.map((s, i) => ({
    id: s.section_id,
    title: s.title_tr,
    state: complete(s) ? "done" : i === cur ? "cur" : "next",
    fill: s.progress.total > 0 ? Math.round((Math.min(s.progress.done, s.progress.total) / s.progress.total) * 100) : 0,
    left: Math.max(0, s.progress.total - s.progress.done),
  }));
}

/** Sections that turned complete between two states (the section-complete moment, the station's stamp). */
export function newlyComplete(before: Collected | null | undefined, after: Collected | null | undefined): CollectedSection[] {
  if (!before || !after) return [];
  const was = new Set(before.sections.filter(complete).map((s) => s.section_id));
  const known = new Set(before.sections.map((s) => s.section_id));
  return after.sections.filter((s) => complete(s) && known.has(s.section_id) && !was.has(s.section_id));
}

/** The value of a row as the summary shows it: structured entries, chips, else the text. */
export function itemValue(item: CollectedItem, t: Dict, lang: Lang): string {
  if (item.entries?.length) return item.entries.map((e) => entryText(e, t, lang)).join(", ");
  if (item.chips.length) return item.chips.join(lang === "ar" ? "، " : ", ");
  return item.value_tr?.trim() ?? "";
}

/** Upcoming rows named per section on the notepad (in the asking order); the rest are counted ("+N daha"). */
export const PAD_UPCOMING = 3;

/** One row of the notepad as written: what the patient told, what is being asked now, what was skipped. */
export type PadKind = "told" | "check" | "asking" | "skipped" | "gone";
export interface PadRow {
  item: CollectedItem;
  kind: PadKind;
}
/**
 * A section's state on the notepad. `cur`: the section of the question being asked now (one at most);
 * `open`: a section passed over with something still missing (a skip moved the visit on; told rows still
 * to check), never "asked now"; `done`: complete; `next`: still to come.
 */
export type PadState = "done" | "cur" | "open" | "next";
export interface PadSection {
  id: string;
  title: string;
  state: PadState;
  done: number;
  total: number;
  /**
   * Rows the patient has answered: done plus told and still to check (round 3: "Ağrınız 0/3" over two
   * answers on the same page read as "why is it 0?"). The count on the row is `told/total`, with the
   * rows still to check named beside it.
   */
  told: number;
  /** Every row that is not still to come, in the pack's order. */
  rows: PadRow[];
  /** Signed labels of the next rows to come, in the asking order, and how many more there are. */
  upcoming: string[];
  more: number;
  changed: boolean;
  /** Rows skipped and rows told but still to check (what is missing here). */
  skipped: number;
  check: number;
}
export interface PadSheet {
  done: number;
  total: number;
  sections: PadSection[];
  /** What is still missing in the sections already reached: skipped rows, then rows still to check. */
  gaps: CollectedItem[];
}

const KIND: Partial<Record<CollectedItem["status"], PadKind>> = { done: "told", to_check: "check", asking: "asking", skipped: "skipped", not_needed: "gone" };

/**
 * RB-62, the notepad she holds up: every section in order with its state, what the patient told in each
 * (their own words, as the summary renders them), what is being asked now, what was skipped or is still
 * to check, and what is still to come. Signed labels and the patient's values only; nothing is worded here.
 *
 * The section being asked is the one that holds the question on screen (round 2: a skip can move the visit
 * into a later section while an earlier one is unfinished); without a question on screen (the story, the
 * check of what was told), the first section with something to check, else the first unfinished one.
 * An unfinished section before it reads as `open` (something missing), never as asked now.
 */
export function padSheetOf(collected: Collected | null | undefined): PadSheet {
  const all = collected?.sections ?? [];
  const cur = currentSectionIndex(all);
  const sections = all.map((s, i): PadSection => {
    const next = s.items
      .map((item, n) => ({ item, n }))
      .filter(({ item }) => item.status === "upcoming")
      .sort((a, b) => (a.item.rank ?? Number.MAX_SAFE_INTEGER) - (b.item.rank ?? Number.MAX_SAFE_INTEGER) || a.n - b.n)
      .map(({ item }) => item.label_tr);
    const rows = s.items.flatMap((item) => (KIND[item.status] ? [{ item, kind: KIND[item.status]! }] : []));
    const state: PadState = complete(s) ? "done" : i === cur ? "cur" : cur >= 0 && i < cur ? "open" : "next";
    const done = Math.min(s.progress.done, s.progress.total);
    const check = rows.filter((r) => r.kind === "check").length;
    return {
      id: s.section_id,
      title: s.title_tr,
      state,
      done,
      total: s.progress.total,
      told: Math.min(s.progress.total, done + check),
      rows,
      upcoming: next.slice(0, PAD_UPCOMING),
      more: Math.max(0, next.length - PAD_UPCOMING),
      changed: rows.some((r) => !!r.item.previous_value_tr),
      skipped: rows.filter((r) => r.kind === "skipped").length,
      check,
    };
  });
  const reached = sections.filter((s) => s.state !== "next");
  const gaps = [...reached.flatMap((s) => s.rows.filter((r) => r.kind === "skipped")), ...reached.flatMap((s) => s.rows.filter((r) => r.kind === "check"))].map((r) => r.item);
  const p = collected?.progress;
  return { done: p ? Math.min(p.done, p.total) : 0, total: p?.total ?? 0, sections, gaps };
}

/** Whole minutes left, from the server's estimate; null when it gives none. */
export function minutesLeft(timeLeftS: number | null | undefined): number | null {
  if (timeLeftS == null || !Number.isFinite(timeLeftS)) return null;
  return Math.max(1, Math.ceil(timeLeftS / 60));
}

export interface HistoryTurn {
  /** The patient message's id (what "Düzelt" reopens). */
  id: number;
  question: string;
  /** The answer as noted (the patient's words, or the option they chose). */
  answer: string;
  /** The value before a correction, struck through beside the new one. */
  previous: string | null;
  itemId: string | null;
  editable: boolean;
  corrected: boolean;
  /** Who asked this question from off screen (the colleague's or Vela's name); null: the host. */
  askedBy: string | null;
  section: string | null;
}

/**
 * The conversation so far as question → answer turns, oldest first. A reply to a read-back ("Evet, doğru")
 * is not a turn. `previous` holds, per patient message, the value it had before it was corrected;
 * `askedBy` the item ids asked from off screen, with the name of who asked (owner decisions 103, 104).
 */
export function historyOf(msgs: readonly Msg[], collected: Collected | null | undefined, previous: ReadonlyMap<number, string>, askedBy: ReadonlyMap<string, string>): HistoryTurn[] {
  const sectionOf = new Map<string, string>();
  for (const s of collected?.sections ?? []) for (const it of s.items) sectionOf.set(it.item_id, s.title_tr);
  const out: HistoryTurn[] = [];
  let asked = "";
  for (const m of msgs) {
    if (m.from === "assistant") {
      if (!m.silent) asked = m.text;
      continue;
    }
    if (m.reply) continue;
    const card = m.card;
    const itemId = card?.q?.item_id ?? null;
    // A turn is an answer with its receipt, or words taken without one (the story, the department). The
    // words of a correction are not a turn of their own: they show on the answer they corrected.
    if (!card && m.noted !== "") continue;
    out.push({
      id: m.id,
      question: card?.label ?? asked,
      answer: card?.value || m.text,
      previous: card?.corrected ? (previous.get(m.id) ?? null) : null,
      itemId,
      editable: !!card?.q && !card.fix,
      corrected: !!card?.corrected,
      askedBy: (itemId && askedBy.get(itemId)) || null,
      section: itemId ? (sectionOf.get(itemId) ?? null) : null,
    });
  }
  return out;
}

/** How long a line takes to say when there is no voice to time it by (ms, at natural speed). */
export function readingMs(text: string): number {
  return 340 + [...text].length * 41;
}

/** Words lit so far for a line `fraction` (0..1) said. */
export function litWords(count: number, fraction: number): number {
  return Math.max(0, Math.min(count, Math.ceil(count * fraction)));
}

/**
 * How the answer that completed a section was given, read from what changed in it: skipped, "I do not
 * know" (one of `unknownLabels`), or a real answer. A section finished by a non-answer is not celebrated.
 */
export function completingAnswer(before: Collected | null | undefined, section: CollectedSection, unknownLabels: readonly string[]): "given" | "unknown" | "skipped" {
  const was = new Map((before?.sections.find((s) => s.section_id === section.section_id)?.items ?? []).map((it) => [it.item_id, it]));
  const changed = section.items.filter((it) => was.get(it.item_id)?.status !== it.status);
  if (changed.some((it) => it.status === "skipped")) return "skipped";
  if (changed.some((it) => it.status === "done" && unknownLabels.includes(it.value_tr?.trim() ?? ""))) return "unknown";
  return "given";
}
