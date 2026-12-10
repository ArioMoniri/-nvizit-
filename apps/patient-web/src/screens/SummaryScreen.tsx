"use client";
import { useCallback, useState } from "react";
import { Button, Card, InlineError, Skeleton, StatusBadge, TextField } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { api } from "@/lib/api";
import type { PatientSummary, SummaryItem } from "@/lib/schemas";
import { ScreenHead } from "@/components/Shell";
import { useClip } from "@/hooks/useClip";
import { useLoad } from "@/hooks/useLoad";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";

/** P8 Özetiniz — patient-view summary; approve all at once or fix any item inline. */
export default function SummaryScreen({ sessionId, act, busy }: ScreenProps) {
  const load = useCallback(() => api.summary(sessionId), [sessionId]);
  const { data, setData, error, loading, reload } = useLoad<PatientSummary>(load);
  const clip = useClip();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  if (loading && !data) return <Skeleton variant="card" label={tr.common.loading} />;
  if (error && !data) return <InlineError title={error} onRetry={() => void reload()} retryLabel={tr.common.retry} />;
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
      setEditError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="pw-panel pw-panel--wide" aria-labelledby="sum-title">
      <ScreenHead meta={tr.summary.meta} title={tr.summary.title} body={tr.summary.body} id="sum-title" />
      {clips.length > 0 ? (
        <div className="pw-row">
          <Button variant="secondary" size="lg" onClick={() => (clip.playing ? clip.stop() : clip.play(clips))}>
            {clip.playing ? tr.summary.stopReading : tr.summary.readToMe}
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
                <StatusBadge status="ok" label={tr.summary.sectionApproved} />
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
                      <TextField size="lg" label={tr.summary.editLabel(it.label_tr)} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
                      {editError ? <p className="pw-field__error" role="alert">{editError}</p> : null}
                      <div className="pw-row">
                        <Button variant="ghost" size="lg" onClick={() => setEditing(null)}>
                          {tr.common.cancel}
                        </Button>
                        <Button type="submit" variant="primary" size="lg" loading={saving}>
                          {tr.common.save}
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
                      <span className="pw-summary-item__label">{it.label_tr}</span>
                      {it.status === "answered" ? (
                        <span className="pw-summary-item__value">{it.value_tr}</span>
                      ) : (
                        <span className="pw-summary-item__status">{tr.summary.status[it.status]}</span>
                      )}
                      <span className="pw-summary-item__edit">
                        {tr.summary.edit}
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
          {tr.summary.approveAll}
        </Button>
      </div>
    </section>
  );
}
