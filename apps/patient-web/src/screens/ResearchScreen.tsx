"use client";
import { useState } from "react";
import { Button, Card, Checkbox, InlineError } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api } from "@/lib/api";
import { researchText, sha256Hex } from "@/lib/consentText";
import { termsVersionFor } from "@/lib/localize";
import { ScreenHead } from "@/components/Shell";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";

/**
 * P9 Araştırma — only reached when the server returns screen=research (flag on + ethics approval).
 * Separate consent (what is kept: anonymised transcript + voice-anonymised audio), withdrawal code.
 */
export default function ResearchScreen({ sessionId, booth, refresh }: ScreenProps) {
  const { t, lang } = useI18n();
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState<"join" | "decline" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [code, setCode] = useState<string | null>(null);

  const send = async (join: boolean) => {
    setBusy(join ? "join" : "decline");
    setError(null);
    try {
      const res = await api.research(
        sessionId,
        join ? { consent: true, terms_version: termsVersionFor(booth.terms_version, lang), text_sha256: await sha256Hex(researchText(t)) } : { consent: false },
      );
      if (join && res.withdrawal_code) setCode(res.withdrawal_code);
      else await refresh();
    } catch (e) {
      setError(errorText(e, t));
    } finally {
      setBusy(null);
    }
  };

  if (code) {
    return (
      <section className="pw-panel" aria-labelledby="res-done">
        <ScreenHead meta={t.research.meta} title={t.research.withdrawalTitle} body={t.research.withdrawalBody} id="res-done" />
        <Card variant="focal" padding="lg" className="glass-thick">
          <p className="pw-code pw-code--xl">{code}</p>
        </Card>
        <div className="pw-actions">
          <Button variant="primary" size="booth" onClick={() => void refresh()}>
            {t.common.continue}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section className="pw-panel" aria-labelledby="res-title">
      <ScreenHead meta={t.research.meta} title={t.research.title} body={t.research.body} id="res-title" />
      <Card padding="lg" className="glass-thick">
        <h2 className="pw-card-title">{t.research.detailsTitle}</h2>
        <ul className="pw-research-list">
          {t.research.details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      </Card>
      <Checkbox className="pw-choice glass" checked={agree} onChange={(e) => setAgree(e.target.checked)} label={t.research.consent} />
      {error ? <InlineError title={error} /> : null}
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant="ghost" size="lg" loading={busy === "decline"} disabled={busy !== null} onClick={() => void send(false)}>
          {t.research.decline}
        </Button>
        <Button variant="primary" size="booth" loading={busy === "join"} disabled={!agree || busy !== null} onClick={() => void send(true)}>
          {t.research.join}
        </Button>
      </div>
    </section>
  );
}
