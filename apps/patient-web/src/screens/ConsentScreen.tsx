"use client";
import { useState } from "react";
import { Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import type { ConsentScope } from "@/lib/schemas";
import { ScreenHead } from "@/components/Shell";
import { Checkbox } from "@/components/Fields";
import type { ScreenProps } from "@/booth/types";

/** P2 (second half) — KVKK aydınlatma metni and consent scopes, then the screen goes to the patient. */
export default function ConsentScreen({ sessionId, booth, act, busy }: ScreenProps) {
  const [care, setCare] = useState(false);
  const [voice, setVoice] = useState(false);
  const [research, setResearch] = useState(false);
  const [open, setOpen] = useState(false);

  const submit = () => {
    const scopes: ConsentScope[] = ["care"];
    if (voice) scopes.push("voice_recording");
    if (research && booth.features.research_enabled) scopes.push("research");
    void act((api) => api.consent(sessionId, { terms_version: booth.terms_version, scopes }));
  };

  return (
    <section className="pw-panel" aria-labelledby="consent-title">
      <ScreenHead meta={tr.consent.meta} title={tr.consent.title} body={tr.consent.handOver} id="consent-title" />
      <div className="pw-terms">
        <h2 className="pw-terms__title">{tr.consent.textTitle}</h2>
        <div className={open ? "pw-terms__body is-open" : "pw-terms__body"} id="terms-body">
          {(open ? tr.consent.text : tr.consent.text.slice(0, 2)).map((p) => (
            <p key={p}>{p}</p>
          ))}
        </div>
        <Button variant="ghost" size="lg" aria-expanded={open} aria-controls="terms-body" onClick={() => setOpen(!open)}>
          {open ? tr.consent.hideFull : tr.consent.readFull}
        </Button>
      </div>
      <div className="pw-stack">
        <Checkbox checked={care} onChange={setCare} hint={tr.consent.scopeCareHint} required>
          {tr.consent.scopeCare}
        </Checkbox>
        <Checkbox checked={voice} onChange={setVoice} hint={tr.consent.scopeVoiceHint}>
          {tr.consent.scopeVoice}
        </Checkbox>
        {booth.features.research_enabled ? (
          <Checkbox checked={research} onChange={setResearch} hint={tr.consent.scopeResearchHint}>
            {tr.consent.scopeResearch}
          </Checkbox>
        ) : null}
      </div>
      <div className="pw-actions">
        <Button variant="primary" size="booth" disabled={!care} loading={busy} onClick={submit}>
          {tr.consent.accept}
        </Button>
      </div>
    </section>
  );
}
