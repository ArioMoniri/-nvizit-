"use client";
import { useState } from "react";
import { Button, Checkbox } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { ConsentScope } from "@/lib/schemas";
import { writeConsents } from "@/lib/consents";
import { consentHashes, type ProcessingScope } from "@/lib/consentText";
import { termsVersionFor } from "@/lib/localize";
import { ScreenHead } from "@/components/Shell";
import type { ScreenProps } from "@/booth/types";

/**
 * P2 (patient half) — short aydınlatma metni ("Tamamını oku" expands) and one explicit, unchecked
 * checkbox per consent scope. Only health data processing is required to continue.
 */
export default function ConsentScreen({ sessionId, booth, act, busy }: ScreenProps) {
  const { t, lang } = useI18n();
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
    const processing = scopes.filter((x): x is ProcessingScope => x !== "research");
    void act(async (api) =>
      api.consent(sessionId, {
        // Hash of the text in the language it was shown in; the version says which translation.
        terms_version: termsVersionFor(booth.terms_version, lang),
        scopes: processing,
        text_sha256: await consentHashes(processing, t),
      }),
    );
  };

  return (
    <section className="pw-panel" aria-labelledby="consent-title">
      <ScreenHead meta={t.consent.meta} title={t.consent.title} body={t.consent.intro} id="consent-title" />
      <div className="pw-terms glass-thick">
        <h2 className="pw-terms__title">{t.consent.textTitle}</h2>
        <div className="pw-terms__body" id="terms-body">
          {[...t.consent.short, ...(open ? t.consent.text : [])].map((p) => (
            <p key={p}>{p}</p>
          ))}
        </div>
        <Button variant="ghost" size="lg" aria-expanded={open} aria-controls="terms-body" onClick={() => setOpen(!open)}>
          {open ? t.consent.hideFull : t.consent.readFull}
        </Button>
      </div>
      <div className="pw-stack">
        <Checkbox className="pw-choice glass" checked={health} onChange={(e) => setHealth(e.target.checked)} label={t.consent.scopeHealth} description={t.consent.scopeHealthHint} required />
        <Checkbox className="pw-choice glass" checked={ai} onChange={(e) => setAi(e.target.checked)} label={t.consent.scopeAi} description={t.consent.scopeAiHint} />
        <Checkbox className="pw-choice glass" checked={voice} onChange={(e) => setVoice(e.target.checked)} label={t.consent.scopeVoice} description={t.consent.scopeVoiceHint} />
        {booth.features.research_enabled ? (
          <Checkbox className="pw-choice glass" checked={research} onChange={(e) => setResearch(e.target.checked)} label={t.consent.scopeResearch} description={t.consent.scopeResearchHint} />
        ) : null}
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant="primary" size="booth" disabled={!health} loading={busy} onClick={submit}>
          {t.consent.accept}
        </Button>
      </div>
    </section>
  );
}
