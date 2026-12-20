import type { Dict, Lang } from "@/i18n";
import type { Collected, CollectedItem, CollectedSection } from "@/lib/schemas";
import { entryText } from "@/chat/CollectedPanel";
import type { Msg } from "@/chat/model";

/**
 * What the stage shows of the conversation, as pure functions of its data: the journey (sections as
 * stations), the summary sheet (told, changed, missing) and the history sheet (every answer, editable).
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

/** The journey: finished sections, the one in progress (the first unfinished), and those to come. */
export function journeyOf(collected: Collected | null | undefined): Station[] {
  const sections = collected?.sections ?? [];
  const cur = sections.findIndex((s) => !complete(s));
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
  if (item.chips.length) return item.chips.join(", ");
  return item.value_tr?.trim() ?? "";
}

export interface SummarySection {
  id: string;
  title: string;
  state: StationState;
  /** Told rows (done, to check). */
  told: CollectedItem[];
  /** Questions the patient's own words made unnecessary. */
  dropped: CollectedItem[];
  /** Signed labels of what is still to come in this section (the next three). */
  missing: string[];
  /** Something here was corrected: the section opens by itself. */
  changed: boolean;
}

export function summaryOf(collected: Collected | null | undefined): SummarySection[] {
  const stations = journeyOf(collected);
  return (collected?.sections ?? []).map((s, i) => {
    const told = s.items.filter((it) => it.status === "done" || it.status === "to_check");
    const upcoming = s.items
      .filter((it) => it.status === "asking" || it.status === "upcoming")
      .sort((a, b) => (a.status === "asking" ? -1 : b.status === "asking" ? 1 : (a.rank ?? 99) - (b.rank ?? 99)));
    return {
      id: s.section_id,
      title: s.title_tr,
      state: stations[i]!.state,
      told,
      dropped: s.items.filter((it) => it.status === "not_needed"),
      missing: upcoming.slice(0, 3).map((it) => it.label_tr),
      changed: told.some((it) => !!it.previous_value_tr),
    };
  });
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
