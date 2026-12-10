"use client";
import { useCallback, useEffect, useState } from "react";
import { Button, Card, SuccessMark } from "@onvizit/ui";
import { fmtDate, fmtTime } from "@onvizit/ui/format";
import { tr } from "@/i18n/tr";
import { api } from "@/lib/api";
import type { DoneInfo } from "@/lib/schemas";
import { resetBooth } from "@/lib/reset";
import { ScreenHead } from "@/components/Shell";
import { useLoad } from "@/hooks/useLoad";
import type { ScreenProps } from "@/booth/types";

export const DONE_RESET_S = 45;
/** Seconds left at which the countdown is announced to screen readers (politely, not every second). */
export const DONE_ANNOUNCE_AT: readonly number[] = [30, 15, 5];

/** The announced line: set at the start and at each `DONE_ANNOUNCE_AT` mark, unchanged in between. */
export function doneAnnouncement(left: number): number {
  return [DONE_RESET_S, ...DONE_ANNOUNCE_AT].filter((m) => m >= left).at(-1) ?? left;
}

/** P10 Bitti — visit time/location, then a full reset to P1 after 45 s (or at once with "Kapat"). */
export default function DoneScreen({ sessionId }: ScreenProps) {
  const load = useCallback(() => api.done(sessionId), [sessionId]);
  const { data } = useLoad<DoneInfo>(load);
  const [left, setLeft] = useState(DONE_RESET_S);

  useEffect(() => {
    const t = window.setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => window.clearInterval(t);
  }, []);

  useEffect(() => {
    if (left === 0) void resetBooth();
  }, [left]);

  return (
    <section className="pw-panel pw-done" aria-labelledby="done-title">
      <div className="pw-success-hero">
        <SuccessMark label={tr.done.title} showLabel={false} size={96} />
      </div>
      <ScreenHead title={tr.done.title} body={tr.done.body} id="done-title" />
      {data && (data.visit_time || data.location_tr) ? (
        <Card variant="focal" padding="lg">
          <dl className="pw-dl">
            {data.visit_time ? (
              <div>
                <dt>{tr.done.visitTime}</dt>
                <dd className="pw-figure">
                  {fmtTime(data.visit_time)} <span className="pw-figure__sub">{fmtDate(data.visit_time, { withYear: false })}</span>
                </dd>
              </div>
            ) : null}
            {data.location_tr ? (
              <div>
                <dt>{tr.done.location}</dt>
                <dd className="pw-figure">{data.location_tr}</dd>
              </div>
            ) : null}
          </dl>
        </Card>
      ) : null}
      <p className="pw-meta pw-done__countdown" aria-hidden="true">
        {tr.done.reset(left)}
      </p>
      <p className="pw-sr-only" aria-live="polite" aria-atomic="true">
        {tr.done.reset(doneAnnouncement(left))}
      </p>
      <div className="pw-actions">
        <Button variant="primary" size="booth" onClick={() => void resetBooth()}>
          {tr.done.finish}
        </Button>
      </div>
    </section>
  );
}
