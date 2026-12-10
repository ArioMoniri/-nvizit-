"use client";
import { useMemo, useState } from "react";
import { Button, Card, TextField } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { ExtractedFact } from "@/lib/schemas";
import { highlight } from "@/lib/highlight";
import { ScreenHead } from "@/components/Shell";
import { NARRATIVE_KEY } from "@/lib/reset";
import { usePublishPresence } from "@/components/presence";
import type { ScreenProps } from "@/booth/types";

type Decision = { decision: "reject" } | { decision: "edit"; text: string };

function readNarrative(): string {
  try {
    return window.sessionStorage.getItem(NARRATIVE_KEY) ?? "";
  } catch {
    return "";
  }
}

/**
 * P6 Doğrulama — extracted facts shown once as a compact checklist with source spans highlighted.
 * One tap confirms all; per-item fix. Facts left untouched fold into the final summary approval.
 */
export default function ConfirmScreen({ sessionId, state, act, busy, presence }: ScreenProps) {
  const { t } = useI18n();
  usePublishPresence(presence, "idle", 0, t.presence.confirmIdle);
  const facts = state.pending_confirmations;
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [focus, setFocus] = useState<string | null>(null);
  const [narrative] = useState(readNarrative);

  const allSpans = useMemo(() => facts.flatMap((f) => (f.source_text_ref === "narrative" || !f.source_text_ref ? f.spans : [])), [facts]);
  const focusFact = facts.find((f) => f.fact_id === focus);
  const runs = useMemo(() => highlight(narrative, allSpans, focusFact?.spans ?? []), [narrative, allSpans, focusFact]);

  type Payload = { fact_id: string; decision: "confirm" | "reject" | "edit"; value?: unknown };
  const payload = (confirmRest: boolean): Payload[] =>
    facts.flatMap((f): Payload[] => {
      const d = decisions[f.fact_id];
      if (d?.decision === "reject") return [{ fact_id: f.fact_id, decision: "reject" }];
      if (d?.decision === "edit") return [{ fact_id: f.fact_id, decision: "edit", value: { text: d.text } }];
      return confirmRest ? [{ fact_id: f.fact_id, decision: "confirm" }] : [];
    });

  const send = (confirmRest: boolean) => void act((api) => api.confirmations(sessionId, payload(confirmRest)));

  const startEdit = (f: ExtractedFact) => {
    setEditing(f.fact_id);
    const d = decisions[f.fact_id];
    setDraft(d?.decision === "edit" ? d.text : f.value_tr);
  };

  if (facts.length === 0) {
    return (
      <section className="pw-panel" aria-labelledby="confirm-title">
        <ScreenHead meta={t.confirm.meta} title={t.confirm.title} body={t.confirm.none} id="confirm-title" />
        <div className="pw-actions pw-actionbar glass-pill">
          <Button variant="primary" size="booth" loading={busy} onClick={() => send(true)}>
            {t.common.continue}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section className="pw-panel pw-panel--wide" aria-labelledby="confirm-title">
      <ScreenHead meta={t.confirm.meta} title={t.confirm.title} body={t.confirm.body} id="confirm-title" />
      <div className="pw-confirm">
        <Card variant="focal" padding="md" className="pw-confirm__list glass-thick">
          <ul className="pw-checklist">
            {facts.map((f, i) => {
              const d = decisions[f.fact_id];
              return (
                <li key={f.fact_id} className={d ? `is-${d.decision}` : undefined} style={{ ["--i" as string]: i }} onPointerEnter={() => setFocus(f.fact_id)} onFocus={() => setFocus(f.fact_id)}>
                  {editing === f.fact_id ? (
                    <form
                      className="pw-inline-edit"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (draft.trim()) setDecisions({ ...decisions, [f.fact_id]: { decision: "edit", text: draft.trim() } });
                        setEditing(null);
                      }}
                    >
                      <TextField size="lg" label={t.confirm.editLabel(f.label_tr)} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
                      <div className="pw-row">
                        <Button variant="ghost" size="lg" onClick={() => setEditing(null)}>
                          {t.common.cancel}
                        </Button>
                        <Button type="submit" variant="primary" size="lg">
                          {t.common.save}
                        </Button>
                      </div>
                    </form>
                  ) : (
                    <>
                      <div className="pw-checklist__text">
                        <span className="pw-checklist__label">{f.label_tr}</span>
                        <span className="pw-checklist__value">{d?.decision === "edit" ? d.text : f.value_tr}</span>
                        {d ? <span className="pw-checklist__state">{d.decision === "reject" ? t.confirm.rejected : t.confirm.edited}</span> : null}
                      </div>
                      <div className="pw-row">
                        {d ? (
                          <Button variant="ghost" size="lg" onClick={() => { const n = { ...decisions }; delete n[f.fact_id]; setDecisions(n); }}>
                            {t.confirm.undo}
                          </Button>
                        ) : (
                          <>
                            <Button variant="secondary" size="lg" onClick={() => startEdit(f)} aria-label={`${t.confirm.fix}: ${f.label_tr}`}>
                              {t.confirm.fix}
                            </Button>
                            <Button variant="ghost" size="lg" onClick={() => setDecisions({ ...decisions, [f.fact_id]: { decision: "reject" } })} aria-label={`${t.confirm.wrong}: ${f.label_tr}`}>
                              {t.confirm.wrong}
                            </Button>
                          </>
                        )}
                      </div>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </Card>
        {narrative ? (
          <figure className="pw-source glass">
            <figcaption className="pw-meta pw-dotlabel">{t.confirm.sourceLabel}</figcaption>
            <p>
              {runs.map((r, i) =>
                r.mark ? (
                  <mark key={i} className={r.active ? "is-active" : undefined}>
                    {r.t}
                  </mark>
                ) : (
                  <span key={i}>{r.t}</span>
                ),
              )}
            </p>
          </figure>
        ) : null}
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant="ghost" size="lg" disabled={busy} onClick={() => send(false)}>
          {t.confirm.later}
        </Button>
        <Button variant="primary" size="booth" loading={busy} onClick={() => send(true)}>
          {/* Once anything is marked wrong or fixed, "Hepsi doğru" is no longer true. */}
          {Object.keys(decisions).length > 0 ? t.confirm.proceed : t.confirm.allCorrect}
        </Button>
      </div>
    </section>
  );
}
