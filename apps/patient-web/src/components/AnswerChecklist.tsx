"use client";
import { Icon } from "@onvizit/ui";
import type { Dict } from "@/i18n";
import type { PatientSummary, SummaryItem } from "@/lib/schemas";

/** What the patient sees for an item: the answer, "Atlandı" for a skip, else the summary status text. */
export function answerText(it: SummaryItem, t: Dict): string {
  if (it.status === "answered") return it.value_tr;
  if (it.status === "skipped") return t.finish.skipped;
  return t.summary.status[it.status];
}

/**
 * Read-only question/answer checklist (readback): bold question, answer under it, a trailing check for
 * an answer and a quiet dash for anything not answered. Not colour alone: the text says "Atlandı".
 */
export function AnswerChecklist({ summary, t, labelledBy }: { summary: PatientSummary; t: Dict; labelledBy: string }) {
  return (
    <ul className="fin-checklist" aria-labelledby={labelledBy}>
      {summary.sections.flatMap((s) =>
        s.items.map((it) => {
          const answered = it.status === "answered";
          return (
            <li key={it.item_id} className="fin-checklist__row" data-status={it.status}>
              <span className="fin-checklist__q">{it.label_tr}</span>
              <span className="fin-checklist__a">{answerText(it, t)}</span>
              <span className={answered ? "fin-checklist__mark is-ok" : "fin-checklist__mark"} aria-hidden="true">
                {answered ? <Icon name="check" size={20} /> : "–"}
              </span>
            </li>
          );
        }),
      )}
    </ul>
  );
}
