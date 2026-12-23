"use client";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n/context";
import { GlassButton, GlassNotice } from "./GlassUi";
import type { TcAction, TcState } from "./tcErrors";

/**
 * One T.C. error state on the glass + squircle system: the title, what to do next, and its actions
 * ("Numarayı düzelt", "Tekrar dene", "Baştan yaz", "Numarayı yeniden tuşla"). "Görevliye başvurun" is said in
 * the text only: there is no staff call here. After a `429` "Tekrar dene" waits out `Retry-After`, counting
 * down in the sentence. The api's code is never shown (it is in the booth event log, `data-trace` only).
 * Keyed by the trace id: a new state is a new card (its countdown starts afresh).
 */
export function TcNotice({ state, trace, onAction }: { state: TcState; trace: string; onAction: (a: TcAction) => void }) {
  const { t } = useI18n();
  const e = t.boothErrors.tc;
  const [left, setLeft] = useState(state.wait ?? 0);
  useEffect(() => {
    if (!state.wait) return;
    const until = Date.now() + state.wait * 1000;
    const id = window.setInterval(() => {
      const s = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      setLeft(s);
      if (s === 0) window.clearInterval(id);
    }, 1000);
    return () => window.clearInterval(id);
  }, [state]);
  const waiting = state.wait != null && left > 0;
  const body = state.outcome === "rateLimited" ? (waiting ? e.rateLimited.body(left) : e.rateLimitedNow) : state.body;
  const label: Record<TcAction, string> = { fix: e.fix, retry: e.retry, clear: e.clear, again: e.again };
  return (
    <GlassNotice
      surface={false}
      className="sg-tcerr"
      data-outcome={state.outcome}
      data-trace={trace}
      title={state.title}
      body={body}
      hint={state.hint}
      actions={
        state.actions.length ? (
          <>
            {state.actions.map((a, i) => (
              <GlassButton
                key={a}
                tone={i === 0 ? "primary" : "quiet"}
                data-action={a}
                aria-disabled={a === "retry" && waiting ? true : undefined}
                onClick={() => {
                  if (a === "retry" && waiting) return;
                  onAction(a);
                }}
              >
                {label[a]}
              </GlassButton>
            ))}
          </>
        ) : undefined
      }
    />
  );
}
