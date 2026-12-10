"use client";
import { useCallback, useEffect, useState } from "react";
import { Button, Card, SuccessMark } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { fmtDayMonth, fmtTime } from "@/i18n/format";
import { api } from "@/lib/api";
import type { DoneInfo, PatientSummary } from "@/lib/schemas";
import { resetBooth } from "@/lib/reset";
import { ScreenHead } from "@/components/Shell";
import { answerText } from "@/components/AnswerChecklist";
import { departmentName } from "@/lib/localize";
import { useLoad } from "@/hooks/useLoad";
import type { ScreenProps } from "@/booth/types";

/** The arrival sequence runs first; the auto-return countdown starts after it. */
export const DONE_LEAD_MS = 900;
export const DONE_RESET_S = 45;
/** Seconds left at which the countdown is announced to screen readers (politely, not every second). */
export const DONE_ANNOUNCE_AT: readonly number[] = [30, 15, 5];

/** The announced line: set at the start and at each `DONE_ANNOUNCE_AT` mark, unchanged in between. */
export function doneAnnouncement(left: number): number {
  return [DONE_RESET_S, ...DONE_ANNOUNCE_AT].filter((m) => m >= left).at(-1) ?? left;
}

/**
 * Summary first: GET /done closes the session and ends the booth cookie, after which /summary is refused.
 * Either part may fail; the screen still thanks the patient and resets.
 */
async function loadDone(sessionId: string): Promise<{ summary: PatientSummary | null; info: DoneInfo | null }> {
  const summary = await api.summary(sessionId).catch(() => null);
  const info = await api.done(sessionId).catch(() => null);
  return { summary, info };
}

/** Read-only signed summary in large text. The summary is only shown here; it is sent nowhere. */
function SummaryDocument({ summary }: { summary: PatientSummary }) {
  const { t } = useI18n();
  return (
    <section className="pw-done__summary glass-thick" aria-labelledby="done-summary">
      <h2 id="done-summary" className="pw-card-title">
        {t.done.summaryTitle}
      </h2>
      {summary.sections.map((s) => (
        <Card key={s.section_id} padding="md" className="pw-section">
          <h3 className="pw-card-title">{s.title_tr}</h3>
          <dl className="pw-dl pw-done__items">
            {s.items.map((it) => (
              <div key={it.item_id}>
                <dt>{it.label_tr}</dt>
                <dd>{answerText(it, t)}</dd>
              </div>
            ))}
          </dl>
        </Card>
      ))}
    </section>
  );
}

/**
 * Auto-return ring inside "Kapat": the arc empties as the 45 s run out. Decorative (the countdown is in
 * text and announced politely); under reduced motion the arc is hidden and only the number changes.
 */
function CountdownRing({ left }: { left: number }) {
  return (
    <span className="fin-ring" aria-hidden="true" data-left={left}>
      <svg viewBox="0 0 48 48" width="40" height="40" focusable="false">
        <circle className="fin-ring__track" cx="24" cy="24" r="20" pathLength={1} />
        <circle className="fin-ring__arc" cx="24" cy="24" r="20" pathLength={1} style={{ strokeDashoffset: 1 - left / DONE_RESET_S }} />
      </svg>
      <span className="fin-ring__n">{left}</span>
    </span>
  );
}

/**
 * P10 Bitti — "all set": what happens next (visit time/place, wait), the patient's own summary, then a
 * full reset to P1 after 45 s (or at once with "Kapat"). Personal by department only: the booth never
 * holds the patient's name on patient screens, and nothing here is spoken.
 */
export default function DoneScreen({ sessionId, phrases, state }: ScreenProps) {
  const { t, lang } = useI18n();
  const load = useCallback(() => loadDone(sessionId), [sessionId]);
  const { data: loaded } = useLoad(load);
  const data = loaded?.info ?? null;
  const [left, setLeft] = useState(DONE_RESET_S);

  useEffect(() => {
    // Time starts running only once the patient has seen where to go (motion2 P7).
    let t = 0;
    const lead = window.setTimeout(() => {
      t = window.setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    }, DONE_LEAD_MS);
    return () => {
      window.clearTimeout(lead);
      window.clearInterval(t);
    };
  }, []);

  useEffect(() => {
    if (left === 0) void resetBooth();
  }, [left]);

  return (
    <section className="pw-panel pw-done" aria-labelledby="done-title">
      <div className="pw-success-hero">
        <SuccessMark label={t.done.title} showLabel={false} size={96} />
      </div>
      <ScreenHead
        meta={t.finish.doneEyebrow}
        title={t.done.title}
        body={state.department ? t.finish.doneLead(departmentName(state.department, lang)) : t.done.body}
        id="done-title"
      />
      <section className="fin-next glass-thick" aria-labelledby="fin-next-title">
        <h2 id="fin-next-title" className="fin-next__title">
          {t.finish.nextTitle}
        </h2>
        <p className="pw-lead">{`${(phrases ?? t.chat.phrases).closing} ${t.done.wait}`}</p>
        {data && (data.visit_time || data.location_tr) ? (
          <dl className="pw-dl pw-done__visit-facts">
            {data.visit_time ? (
              <div>
                <dt>{t.done.visitTime}</dt>
                <dd className="pw-figure">
                  {fmtTime(data.visit_time, lang)} <span className="pw-figure__sub">{fmtDayMonth(data.visit_time, lang)}</span>
                </dd>
              </div>
            ) : null}
            {data.location_tr ? (
              <div>
                <dt>{t.done.location}</dt>
                <dd className="pw-figure">{data.location_tr}</dd>
              </div>
            ) : null}
          </dl>
        ) : null}
      </section>
      {loaded?.summary && loaded.summary.sections.length > 0 ? <SummaryDocument summary={loaded.summary} /> : null}
      <p className="pw-meta pw-done__countdown" aria-hidden="true">
        {t.done.reset(left)}
      </p>
      <p className="pw-sr-only" aria-live="polite" aria-atomic="true">
        {t.done.reset(doneAnnouncement(left))}
      </p>
      <div className="pw-actions">
        <Button variant="primary" size="booth" className="fin-finish" icon={<CountdownRing left={left} />} onClick={() => void resetBooth()}>
          {t.done.finish}
        </Button>
      </div>
    </section>
  );
}
