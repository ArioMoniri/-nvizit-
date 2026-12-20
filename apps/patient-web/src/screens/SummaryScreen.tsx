"use client";
import { useCallback, useState } from "react";
import { Button, InlineError, Skeleton, StatusBadge, TextField } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api } from "@/lib/api";
import type { PatientSummary, SummaryItem } from "@/lib/schemas";
import { ScreenHead } from "@/components/Shell";
import { answerText, ChecklistMark, NextSteps, rowIndex } from "@/components/AnswerChecklist";
import { useClip } from "@/hooks/useClip";
import { useLoad } from "@/hooks/useLoad";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";
import { ParentCheck } from "@/child/ParentCheck";

/** P8 Özetiniz — patient-view summary as one checklist card; approve all at once or fix any item inline. */
export default function SummaryScreen({ sessionId, state, act, busy, phrases }: ScreenProps) {
  const { t } = useI18n();
  const load = useCallback(() => api.summary(sessionId), [sessionId]);
  const { data, setData, error, loading, reload } = useLoad<PatientSummary>(load);
  const clip = useClip();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  if (loading && !data) return <Skeleton variant="card" label={t.common.loading} />;
  if (error && !data) return <InlineError title={error} onRetry={() => void reload()} retryLabel={t.common.retry} />;
  if (!data) return null;

  const clips = data.sections.map((s) => s.clip_url).filter((u): u is string => !!u);
  // RB-47: a parent confirms the child's red-flag, medicine and allergy answers before the summary is approved.
  const parentCheck = state.parent_check?.required ? state.parent_check : null;
  let row = 0;

  const saveEdit = async (item: SummaryItem) => {
    if (!draft.trim()) return;
    setSaving(true);
    setEditError(null);
    try {
      setData(await api.editSummary(sessionId, item.item_id, draft.trim()));
      setEditing(null);
    } catch (e) {
      setEditError(errorText(e, t));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="pw-panel pw-panel--wide" aria-labelledby="sum-title">
      <ScreenHead meta={t.summary.meta} title={t.summary.title} body={`${(phrases ?? t.chat.phrases).summary_intro} ${t.summary.fixHint}`} id="sum-title" />
      {clips.length > 0 ? (
        <div className="pw-row">
          <Button variant="secondary" size="lg" onClick={() => (clip.playing ? clip.stop() : clip.play(clips))}>
            {clip.playing ? t.summary.stopReading : t.summary.readToMe}
          </Button>
        </div>
      ) : null}
      {parentCheck ? <ParentCheck summary={data} itemIds={parentCheck.item_ids} busy={busy} onConfirm={() => void act((a) => a.parentCheck(sessionId))} /> : null}
      {/* One card, one column: section headers, then rows of [mark] [question / answer] [Düzelt]. */}
      <div className="fin-sumcard">
        {data.sections.map((s) => (
          <section key={s.section_id} aria-labelledby={`sec-${s.section_id}`} className="fin-sumcard__section">
            <div className="fin-sumcard__head">
              <h2 id={`sec-${s.section_id}`} className="fin-sumcard__title">
                {s.title_tr}
              </h2>
              {s.approved ? (
                <StatusBadge status="ok" label={t.summary.sectionApproved} />
              ) : null}
            </div>
            <ul className="fin-checklist">
              {s.items.map((it) => (
                <li key={it.item_id} className="fin-checklist__row fin-checklist__row--edit" data-status={it.status} style={rowIndex(row++)}>
                  {editing === it.item_id ? (
                    <form
                      className="pw-inline-edit"
                      onSubmit={(e) => {
                        e.preventDefault();
                        void saveEdit(it);
                      }}
                    >
                      <TextField size="lg" label={t.summary.editLabel(it.label_tr)} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
                      {editError ? <p className="pw-field__error" role="alert">{editError}</p> : null}
                      <div className="ov-btnpair">
                        <Button variant="quiet" size="lg" onClick={() => setEditing(null)}>
                          {t.common.cancel}
                        </Button>
                        <Button type="submit" variant="primary" size="lg" loading={saving}>
                          {t.common.save}
                        </Button>
                      </div>
                    </form>
                  ) : (
                    <button
                      type="button"
                      className="fin-sumrow"
                      onClick={() => {
                        setEditing(it.item_id);
                        setDraft(it.status === "answered" ? it.value_tr : "");
                        setEditError(null);
                      }}
                    >
                      <ChecklistMark ok={it.status === "answered"} />
                      <span className="fin-checklist__text">
                        <span className="fin-checklist__q">
                          {it.label_tr}
                          {it.status !== "told_unconfirmed" && (data.unconfirmed.includes(it.item_id) || it.confirmed === false) ? (
                            <span className="fin-checklist__unconfirmed"> · {t.summary.unconfirmed}</span>
                          ) : null}
                        </span>
                        <span className="fin-checklist__a">{answerText(it, t)}</span>
                      </span>
                      <span className="fin-checklist__edit">{t.summary.edit}</span>
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        ))}
        <NextSteps title={t.booth2.nextTitle} lines={t.booth2.nextSummary} id="sum-next" />
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <Button
          variant="primary"
          size="booth"
          loading={busy}
          disabled={editing !== null || parentCheck !== null}
          aria-describedby={parentCheck ? "sum-parent-pending" : undefined}
          onClick={() => {
            clip.stop();
            void act((a) => a.approveSummary(sessionId, "all", data.document_hash));
          }}
        >
          {t.summary.approveAll}
        </Button>
        {parentCheck ? (
          <p id="sum-parent-pending" className="pw-sr-only">
            {t.child.parentCheck.pending}
          </p>
        ) : null}
      </div>
    </section>
  );
}
