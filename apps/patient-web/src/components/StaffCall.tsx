"use client";
import { useState } from "react";
import { Button, Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { api, ApiError } from "@/lib/api";
import type { StaffCallInfo } from "@/lib/schemas";
import { Dialog } from "./Dialog";

type Outcome = "sent" | "already" | "sign";
type Phase = "closed" | "confirm" | "result";

/**
 * "Görevli çağır" on every patient screen. With a patient session, a bottom sheet asks first
 * ("Bir görevli çağrılsın mı?") so a stray tap calls nobody; "Evet, çağır" alerts staff
 * (`POST /staff-call`) and shows the help sign with what happened (`429 rate_limited` = already called).
 * Then a solid "Görevli geliyor" pill stays until the session moves to another screen (`screen`).
 * Without a session, or when the call fails, the sign alone asks the patient to wave.
 * `variant="inline"`: the same flow from a button inside a screen (e.g. readback "Düzeltmek istiyorum").
 */
export function StaffCall({
  sessionId,
  called,
  screen,
  variant = "header",
  label,
  onCalled,
  openKey = 0,
}: {
  sessionId?: string;
  called?: StaffCallInfo | null;
  /** The current screen: the pill clears once the session moves on. Omitted: the pill stays. */
  screen?: string;
  variant?: "header" | "inline";
  /** Inline button text (defaults to "Görevli çağır"). */
  label?: string;
  /** After staff were told (sent or already), e.g. to refresh the session state. */
  onCalled?: () => void;
  /** Bump to open the sheet from outside (the patient asked for staff in the conversation). */
  openKey?: number;
}) {
  const { t } = useI18n();
  const here = screen ?? "*";
  const [phase, setPhase] = useState<Phase>("closed");
  const [sending, setSending] = useState(false);
  const [outcome, setOutcome] = useState<Outcome>("sign");
  // The screen on which staff were (last) told; the pill shows only there.
  const [calledOn, setCalledOn] = useState<string | null>(called ? here : null);
  const [seenCall, setSeenCall] = useState(called?.at ?? null);
  if ((called?.at ?? null) !== seenCall) {
    setSeenCall(called?.at ?? null);
    if (called) setCalledOn(here);
  }
  const coming = calledOn === here;
  const [seenKey, setSeenKey] = useState(openKey);
  if (openKey !== seenKey) {
    setSeenKey(openKey);
    if (openKey > 0 && phase === "closed") setPhase(!sessionId ? "result" : coming && variant === "header" ? "result" : "confirm");
    if (openKey > 0 && phase === "closed" && (!sessionId || (coming && variant === "header"))) setOutcome(!sessionId ? "sign" : "already");
  }

  const send = async () => {
    if (!sessionId) return;
    setSending(true);
    let next: Outcome = "sign";
    try {
      await api.staffCall(sessionId);
      next = "sent";
    } catch (e) {
      if (e instanceof ApiError && e.status === 429) next = "already";
    } finally {
      setSending(false);
    }
    setOutcome((prev) => (next === "sign" && prev !== "sign" ? prev : next));
    if (next !== "sign") {
      setCalledOn(here);
      onCalled?.();
    }
    setPhase("result");
  };

  const open = () => {
    if (!sessionId) {
      setOutcome("sign");
      setPhase("result");
    } else if (coming && variant === "header") {
      // Staff already know: say so, without calling again by itself.
      setOutcome("already");
      setPhase("result");
    } else {
      setPhase("confirm");
    }
  };

  const body = outcome === "sent" ? t.common.callStaffSent : outcome === "already" ? t.common.callStaffAlready : t.common.callStaffBody;
  const pill = variant === "header" && coming;

  return (
    <>
      {variant === "inline" ? (
        <Button variant="secondary" size="lg" aria-haspopup="dialog" loading={sending} onClick={open}>
          {label ?? t.common.callStaff}
        </Button>
      ) : (
        <button
          type="button"
          className={`pw-textsize pw-staffcall fin-staffpill${pill ? " fin-staffpill--coming" : ""}`}
          aria-haspopup="dialog"
          aria-busy={sending || undefined}
          disabled={sending}
          onClick={open}
        >
          {pill ? <span className="fin-staffpill__dot" aria-hidden="true" /> : <Icon name="bell" size={24} />}
          {pill ? t.finish.staffComing : t.common.callStaff}
        </button>
      )}
      <Dialog
        open={phase !== "closed"}
        title={phase === "confirm" ? t.finish.staffConfirmTitle : t.common.callStaffTitle}
        onClose={() => setPhase("closed")}
        variant="sheet"
      >
        {phase === "confirm" ? (
          <>
            <p key="confirm" className="pw-lead fin-sheet__swap" data-phase="confirm">
              {t.finish.staffConfirmBody}
            </p>
            <div className="ov-btnpair fin-sheet__actions">
              <Button variant="quiet" size="lg" onClick={() => setPhase("closed")} disabled={sending}>
                {t.common.cancel}
              </Button>
              <Button variant="primary" size="lg" loading={sending} onClick={() => void send()}>
                {t.finish.staffConfirmYes}
              </Button>
            </div>
          </>
        ) : (
          <>
            <p key="result" className="pw-lead fin-sheet__swap" data-phase="result" role="status">
              {body}
            </p>
            {/* Staff were told: a green status (not a button). Not told: a dark sign to show to anyone nearby. */}
            <p className="pw-staffcall__sign" data-tone={outcome === "sign" ? "ink" : "ok"} lang="tr" dir="ltr">
              {outcome === "sign" ? null : <Icon name="check" size={30} />}
              {tr.staff.helpWanted}
            </p>
            <div className={sessionId && outcome === "already" ? "ov-btnpair fin-sheet__actions" : "ov-btnpair ov-btnpair--single fin-sheet__actions"}>
              {sessionId && outcome === "already" ? (
                <Button variant="quiet" size="lg" loading={sending} onClick={() => void send()}>
                  {t.finish.staffAgain}
                </Button>
              ) : null}
              <Button variant="primary" size="lg" onClick={() => setPhase("closed")}>
                {t.common.callStaffBack}
              </Button>
            </div>
          </>
        )}
      </Dialog>
    </>
  );
}
