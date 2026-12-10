"use client";
import { useState } from "react";
import { Button, Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { api, ApiError } from "@/lib/api";
import type { StaffCallInfo } from "@/lib/schemas";
import { Dialog } from "./Dialog";

type Outcome = "sent" | "already" | "sign";

/**
 * "Görevli çağır" on every patient screen. With a patient session it alerts staff
 * (`POST /staff-call`) and then shows the help sign with what happened; `429 rate_limited` means staff
 * were already called. Without a session, or when the call fails, the sign alone asks the patient to wave.
 */
export function StaffCall({ sessionId, called }: { sessionId?: string; called?: StaffCallInfo | null }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [outcome, setOutcome] = useState<Outcome>("sign");
  const isCalled = !!called || outcome !== "sign";

  const call = async () => {
    if (!sessionId) {
      setOpen(true);
      return;
    }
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
    setOpen(true);
  };

  const body = outcome === "sent" ? t.common.callStaffSent : outcome === "already" ? t.common.callStaffAlready : t.common.callStaffBody;

  return (
    <>
      <button
        type="button"
        className={`pw-textsize pw-staffcall glass-pill glass-interactive${isCalled ? " pw-staffcall--called" : ""}`}
        aria-haspopup="dialog"
        aria-busy={sending || undefined}
        disabled={sending}
        onClick={() => void call()}
      >
        <Icon name={isCalled ? "check" : "bell"} size={24} />
        {isCalled ? t.common.callStaffCalled : t.common.callStaff}
      </button>
      <Dialog open={open} title={t.common.callStaffTitle} onClose={() => setOpen(false)}>
        <p className="pw-lead" role="status">
          {body}
        </p>
        <p className="pw-staffcall__sign" lang="tr" dir="ltr">
          {tr.staff.helpWanted}
        </p>
        <div className="pw-actions">
          <Button variant="primary" size="lg" onClick={() => setOpen(false)}>
            {t.common.callStaffBack}
          </Button>
        </div>
      </Dialog>
    </>
  );
}
