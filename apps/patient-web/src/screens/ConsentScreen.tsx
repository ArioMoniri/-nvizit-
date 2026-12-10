"use client";
import { useState } from "react";
import { Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import type { ConsentScope } from "@/lib/schemas";
import { writeConsents } from "@/lib/consents";
import { ScreenHead } from "@/components/Shell";
import { Checkbox } from "@/components/Fields";
import type { ScreenProps } from "@/booth/types";

/**
 * P2 (patient half) — short aydınlatma metni ("Tamamını oku" expands) and one explicit, unchecked
 * checkbox per consent scope. Only health data processing is required to continue.
 */
export default function ConsentScreen({ sessionId, booth, act, busy }: ScreenProps) {
  const [health, setHealth] = useState(false);
  const [ai, setAi] = useState(false);
  const [voice, setVoice] = useState(false);
  const [research, setResearch] = useState(false);
  const [open, setOpen] = useState(false);

  const submit = () => {
    const scopes: ConsentScope[] = ["health_data_processing"];
    if (ai) scopes.push("ai_processing_cross_border");
    if (voice) scopes.push("voice_recording");
    if (research && booth.features.research_enabled) scopes.push("research");
    writeConsents(scopes);
    void act((api) => api.consent(sessionId, { terms_version: booth.terms_version, scopes }));
  };

  return (
    <section className="pw-panel" aria-labelledby="consent-title">
      <ScreenHead meta={tr.consent.meta} title={tr.consent.title} body={tr.consent.intro} id="consent-title" />
      <div className="pw-terms">
        <h2 className="pw-terms__title">{tr.consent.textTitle}</h2>
        <div className="pw-terms__body" id="terms-body">
          {[...tr.consent.short, ...(open ? tr.consent.text : [])].map((p) => (
            <p key={p}>{p}</p>
          ))}
        </div>
        <Button variant="ghost" size="lg" aria-expanded={open} aria-controls="terms-body" onClick={() => setOpen(!open)}>
          {open ? tr.consent.hideFull : tr.consent.readFull}
        </Button>
      </div>
      <div className="pw-stack">
        <Checkbox checked={health} onChange={setHealth} hint={tr.consent.scopeHealthHint} required>
          {tr.consent.scopeHealth}
        </Checkbox>
        <Checkbox checked={ai} onChange={setAi} hint={tr.consent.scopeAiHint}>
          {tr.consent.scopeAi}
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
        <Button variant="primary" size="booth" disabled={!health} loading={busy} onClick={submit}>
          {tr.consent.accept}
        </Button>
      </div>
    </section>
  );
}
