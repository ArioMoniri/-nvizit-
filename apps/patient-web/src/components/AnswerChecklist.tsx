"use client";
import type { CSSProperties, Ref } from "react";
import { Icon } from "@onvizit/ui";
import type { Dict } from "@/i18n";
import type { PatientSummary, SummaryItem } from "@/lib/schemas";

/**
 * What the patient sees for an item: the answer, "Atlandı" for a skip, else the summary status text. A told but
 * unconfirmed fact shows the api's text as it is ("Anlattınız, kontrol edilmedi: Evet"), never a bare value.
 */
export function answerText(it: SummaryItem, t: Dict): string {
  if (it.status === "answered" || it.status === "told_unconfirmed") return it.value_tr;
  if (it.status === "skipped") return t.finish.skipped;
  return t.summary.status[it.status];
}

/** The row mark: a green check for an answer, a quiet dash otherwise. Decorative (the text says it). */
export function ChecklistMark({ ok }: { ok: boolean }) {
  return (
    <span className={ok ? "fin-checklist__mark is-ok" : "fin-checklist__mark"} aria-hidden="true">
      {ok ? <Icon name="check" size={18} /> : "–"}
    </span>
  );
}

/** Row position for the entrance stagger (CSS caps it at 6). */
export const rowIndex = (i: number) => ({ "--i": i }) as CSSProperties;

/**
 * Read-only question/answer checklist (readback): mark at the inline start, the question muted, the
 * answer dark under it. Not colour alone: the text says "Atlandı".
 */
export function AnswerChecklist({
  summary,
  t,
  labelledBy,
  readIndex,
  listRef,
}: {
  summary: PatientSummary;
  t: Dict;
  labelledBy: string;
  /** Reading aid (motion2 P3): rows before it are read, it is the current row. Undefined = static. */
  readIndex?: number;
  listRef?: Ref<HTMLUListElement>;
}) {
  const items = summary.sections.flatMap((s) => s.items);
  const readOf = (i: number) => (readIndex === undefined ? undefined : i < readIndex ? "done" : i === readIndex ? "current" : "pending");
  return (
    <ul ref={listRef} className="fin-checklist" aria-labelledby={labelledBy} data-reading={readIndex === undefined ? undefined : ""}>
      {items.map((it, i) => (
        <li key={it.item_id} className="fin-checklist__row" data-status={it.status} data-read={readOf(i)} style={rowIndex(i)}>
          <ChecklistMark ok={it.status === "answered"} />
          <span className="fin-checklist__text">
            <span className="fin-checklist__q">{it.label_tr}</span>
            <span className="fin-checklist__a">{answerText(it, t)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** "Sırada ne olacak?": a few [muted, strong, muted] lines; the strong words come from the dictionary. */
export function NextSteps({ title, lines, id }: { title: string; lines: readonly (readonly string[])[]; id: string }) {
  return (
    <section className="fin-nextsteps" aria-labelledby={id}>
      <h2 id={id} className="fin-nextsteps__title">
        {title}
      </h2>
      <ul className="fin-nextsteps__list">
        {lines.map(([before = "", strong = "", after = ""], i) => (
          <li key={i}>
            {before}
            <strong>{strong}</strong>
            {after}
          </li>
        ))}
      </ul>
    </section>
  );
}
