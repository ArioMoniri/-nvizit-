"use client";
import { useCallback, useState } from "react";
import { Button, Card, InlineError, Skeleton, StatusBadge, TextField } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api } from "@/lib/api";
import type { PatientSummary, SummaryItem } from "@/lib/schemas";
import { ScreenHead } from "@/components/Shell";
import { answerText } from "@/components/AnswerChecklist";
import { useClip } from "@/hooks/useClip";
import { useLoad } from "@/hooks/useLoad";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";

/** P8 Özetiniz — patient-view summary; approve all at once or fix any item inline. */
export default function SummaryScreen({ sessionId, act, busy, phrases }: ScreenProps) {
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
      <div className="pw-sections">
        {data.sections.map((s) => (
          <Card key={s.section_id} as="section" padding="md" aria-labelledby={`sec-${s.section_id}`} className="pw-section glass-thick">
            <div className="pw-section__head">
              <h2 id={`sec-${s.section_id}`} className="pw-card-title">
                {s.title_tr}
              </h2>
              {s.approved ? (
                <StatusBadge status="ok" label={t.summary.sectionApproved} />
              ) : null}
            </div>
            <ul className="pw-summary-items">
              {s.items.map((it) => (
                <li key={it.item_id}>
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
                      className="pw-summary-item"
                      onClick={() => {
                        setEditing(it.item_id);
                        setDraft(it.status === "answered" ? it.value_tr : "");
                        setEditError(null);
                      }}
                    >
                      <span className="pw-summary-item__label">
                        {it.label_tr}
                        {data.unconfirmed.includes(it.item_id) || it.confirmed === false ? (
                          <span className="pw-summary-item__unconfirmed">· {t.summary.unconfirmed}</span>
                        ) : null}
                      </span>
                      {it.status === "answered" ? (
                        <span className="pw-summary-item__value">{it.value_tr}</span>
                      ) : (
                        <span className="pw-summary-item__status">{answerText(it, t)}</span>
                      )}
                      <span className="pw-summary-item__edit">
                        {t.summary.edit}
                      </span>
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <Button
          variant="primary"
          size="booth"
          loading={busy}
          disabled={editing !== null}
          onClick={() => {
            clip.stop();
            void act((a) => a.approveSummary(sessionId, "all", data.document_hash));
          }}
        >
          {t.summary.approveAll}
        </Button>
      </div>
    </section>
  );
}
