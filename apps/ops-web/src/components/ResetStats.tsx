"use client";
import { Button } from "@/components/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useState } from "react";
import type { StatsGroup, StatsReset } from "@/lib/types";
import { sendOps, type OpsError } from "@/lib/useOps";

export function resetText(reset: StatsReset | undefined): string {
  if (!reset) return "Son sıfırlama: hiç sıfırlanmadı";
  const who = reset.approved_by ? `${reset.requested_by} · onay ${reset.approved_by}` : reset.requested_by;
  return `Son sıfırlama: ${fmtDateTime(reset.reset_at)} (${who})`;
}

/** "Son sıfırlama: …" and a four-eyes "İstatistikleri sıfırla". A reset records a baseline (time and
 * who); raw events and the audit log are never deleted. */
export function ResetStats({ group, reset }: { group: StatsGroup; reset: StatsReset | undefined }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const send = async () => {
    setConfirming(false);
    setBusy(true);
    setMessage(null);
    try {
      await sendOps("POST", `stats/${group}/reset`);
      setMessage({ ok: true, text: "Sıfırlama onaya gönderildi. Başka bir platform operatörü 15 dakika içinde onaylamalı." });
    } catch (e) {
      setMessage({ ok: false, text: (e as OpsError).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="ops-reset">
      <p className="ops-sub">{resetText(reset)}</p>
      {confirming ? (
        <div className="ops-confirm" role="group" aria-label="İstatistikler sıfırlansın mı?">
          <p className="ops-confirm__title">İstatistikler sıfırlansın mı?</p>
          <p className="ops-sub">Sayaçlar onay anından itibaren yeniden başlar. Ham kayıtlar ve denetim kaydı silinmez.</p>
          <div className="ops-actions">
            <Button variant="danger" onClick={send} disabled={busy}>
              Evet, sıfırla
            </Button>
            <Button variant="tertiary" onClick={() => setConfirming(false)}>
              Vazgeç
            </Button>
          </div>
        </div>
      ) : (
        <Button variant="tertiary" onClick={() => setConfirming(true)} loading={busy}>
          İstatistikleri sıfırla
        </Button>
      )}
      {message ? (
        <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
          {message.text}
        </p>
      ) : null}
    </div>
  );
}
