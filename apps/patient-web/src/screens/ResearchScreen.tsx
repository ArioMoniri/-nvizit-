"use client";
import { useState } from "react";
import { Button, Card, Checkbox, InlineError } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { api } from "@/lib/api";
import { RECORDING_KEY } from "@/lib/reset";
import { researchText, sha256Hex } from "@/lib/consentText";
import { ScreenHead } from "@/components/Shell";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";

function readRecordingId(): string | null {
  try {
    return window.sessionStorage.getItem(RECORDING_KEY);
  } catch {
    return null;
  }
}

/**
 * P9 Araştırma — only reached when the server returns screen=research (flag on + ethics approval).
 * Separate consent, fixed reading passage, withdrawal code.
 */
export default function ResearchScreen({ sessionId, booth, refresh }: ScreenProps) {
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState<"join" | "decline" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [code, setCode] = useState<string | null>(null);

  const send = async (consent: boolean) => {
    setBusy(consent ? "join" : "decline");
    setError(null);
    try {
      const res = await api.research(sessionId, {
        consent,
        recording_id: consent ? readRecordingId() : null,
        terms_version: consent ? booth.terms_version : null,
        text_sha256: consent ? await sha256Hex(researchText()) : null,
      });
      if (consent) setCode(res.withdrawal_code);
      else await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  if (code) {
    return (
      <section className="pw-panel" aria-labelledby="res-done">
        <ScreenHead meta={tr.research.meta} title={tr.research.withdrawalTitle} body={tr.research.withdrawalBody} id="res-done" />
        <Card variant="focal" padding="lg">
          <p className="pw-code pw-code--xl">{code}</p>
        </Card>
        <div className="pw-actions">
          <Button variant="primary" size="booth" onClick={() => void refresh()}>
            {tr.common.continue}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section className="pw-panel" aria-labelledby="res-title">
      <ScreenHead meta={tr.research.meta} title={tr.research.title} body={tr.research.body} id="res-title" />
      <Card padding="lg">
        <h2 className="pw-card-title">{tr.research.passageTitle}</h2>
        <p className="pw-readback-text">{tr.research.passage}</p>
      </Card>
      <Checkbox checked={agree} onChange={(e) => setAgree(e.target.checked)} label={tr.research.consent} />
      {error ? <InlineError title={tr.common.errorGeneric} reason={error} /> : null}
      <div className="pw-actions">
        <Button variant="ghost" size="lg" loading={busy === "decline"} disabled={busy !== null} onClick={() => void send(false)}>
          {tr.research.decline}
        </Button>
        <Button variant="primary" size="booth" loading={busy === "join"} disabled={!agree || busy !== null} onClick={() => void send(true)}>
          {tr.research.join}
        </Button>
      </div>
    </section>
  );
}
