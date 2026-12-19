"use client";
import { Button } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { answerText } from "@/components/AnswerChecklist";
import type { PatientSummary } from "@/lib/schemas";

/**
 * The parent check (`child.confirm_with_parent`): the child's red-flag, medicine and allergy answers, for a
 * parent to read before the summary is approved. "Hepsi doğru" confirms them as they stand; a wrong one is
 * corrected in the summary below, through its own edit path.
 */
export function ParentCheck({ summary, itemIds, busy, onConfirm }: { summary: PatientSummary; itemIds: readonly string[]; busy: boolean; onConfirm: () => void }) {
  const { t } = useI18n();
  const rows = summary.sections.flatMap((s) => s.items).filter((it) => itemIds.includes(it.item_id));
  return (
    <section className="kid-parentcheck" aria-labelledby="kid-parentcheck-title">
      <h2 id="kid-parentcheck-title" className="kid-parentcheck__title">
        {t.child.parentCheck.title}
      </h2>
      <p className="kid-parentcheck__lead">{t.child.parentCheck.lead}</p>
      <ul className="kid-parentcheck__list">
        {rows.map((it) => (
          <li key={it.item_id} className="kid-parentcheck__row">
            <span className="kid-parentcheck__q">{it.label_tr}</span>
            <span className="kid-parentcheck__a">{answerText(it, t)}</span>
          </li>
        ))}
      </ul>
      <div className="pw-actions">
        <Button variant="primary" size="booth" loading={busy} onClick={onConfirm}>
          {t.child.parentCheck.confirm}
        </Button>
      </div>
    </section>
  );
}
