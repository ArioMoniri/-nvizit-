"use client";
import { useState, type FocusEvent } from "react";
import { Button, Checkbox, usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { ConsentScope } from "@/lib/schemas";
import { writeConsents } from "@/lib/consents";
import { consentHashes, type ProcessingScope } from "@/lib/consentText";
import { termsVersionFor } from "@/lib/localize";
import { legalFor } from "@/i18n/legal";
import { ScreenHead } from "@/components/Shell";
import { ChecklistMark } from "@/components/AnswerChecklist";
import { DONE_HOLD_MS, hold, StateButton, type StatePhase } from "@/components/StateButton";
import type { ScreenProps } from "@/booth/types";

/**
 * P2 (patient half) — short aydınlatma metni as a checklist ("Tamamını oku" expands) and one explicit,
 * unchecked checkbox per consent scope. Only health data processing is required to continue. The
 * checklist shows exactly the hashed short lines (no extra words), so the consent hash is unchanged.
 * "Devam et" turns into "Kaydediliyor…" and then "✓ Hazırız" in place before the next screen.
 */
export default function ConsentScreen({ sessionId, state, booth, act, busy }: ScreenProps) {
  const { t, lang } = useI18n();
  // The KVKK notice and the hints of the deployment the server says it is (never the patient's choice).
  const legal = legalFor(t, booth.deployment).consent;
  const [health, setHealth] = useState(false);
  const [ai, setAi] = useState(false);
  const [voice, setVoice] = useState(false);
  const [research, setResearch] = useState(false);
  // The research tick only where the server offers research for this session (owner choice B: a test patient's
  // session only with research.allow_test_patients on), so it never does nothing.
  const offerResearch = booth.features.research_enabled && state.research_offered !== false;
  const [open, setOpen] = useState(false);
  const [phase, setPhase] = useState<StatePhase>("idle");
  const reduced = usePrefersReducedMotion();

  const submit = () => {
    const scopes: ConsentScope[] = ["health_data_processing"];
    if (ai) scopes.push("ai_processing_cross_border");
    if (voice) scopes.push("voice_recording");
    if (research && offerResearch) scopes.push("research");
    writeConsents(scopes);
    const processing = scopes.filter((x): x is ProcessingScope => x !== "research");
    setPhase("busy");
    void act(async (api) => {
      const next = await api.consent(sessionId, {
        // Hash of the text in the language it was shown in; the version says which translation.
        terms_version: termsVersionFor(booth.terms_version, lang),
        scopes: processing,
        text_sha256: await consentHashes(processing, booth.deployment, t),
        // The research tick is not a consent (that is asked on its own screen after signing, P9);
        // it only tells the engine to ask. Sent only when ticked, so the body is unchanged otherwise.
        ...(scopes.includes("research") ? { research_interest: true } : {}),
      });
      // A short "✓ Hazırız" beat in place; never before RED.
      if (next.screen !== "red") {
        setPhase("done");
        await hold(reduced ? 0 : DONE_HOLD_MS);
      }
      return next;
    }).then((ok) => {
      if (!ok) setPhase("idle");
    });
  };

  // Walkthrough item 6: a box reached by the keyboard brings its whole card into view, clear of the sticky
  // "Devam et" bar (the page's scroll padding keeps that room), not just the box at its top.
  const reveal = (e: FocusEvent<HTMLInputElement>) => e.currentTarget.closest("label")?.scrollIntoView({ block: "nearest" });

  return (
    <section className="pw-panel" aria-labelledby="consent-title">
      {/* Owner decision 2026-12-26 (bundle 12 item 2): no halo band around the consent card (decision 156's
          panel halo stood only here); the card's own controls keep their focus ring. */}
      <ScreenHead meta={t.consent.meta} title={t.consent.title} body={t.consent.intro} id="consent-title" />
      <div className="pw-terms glass-thick">
        <h2 className="pw-terms__title">{t.consent.textTitle}</h2>
        <div className="pw-terms__body" id="terms-body">
          <ul className="fin-checklist pw-terms__list">
            {legal.short.map((p) => (
              <li key={p} className="fin-checklist__row">
                <ChecklistMark ok />
                <span className="pw-terms__line">{p}</span>
              </li>
            ))}
          </ul>
          {(open ? legal.text : []).map((p) => (
            <p key={p}>{p}</p>
          ))}
        </div>
        <Button variant="ghost" size="lg" aria-expanded={open} aria-controls="terms-body" onClick={() => setOpen(!open)}>
          {open ? t.consent.hideFull : t.consent.readFull}
        </Button>
      </div>
      <div className="pw-stack">
        <Checkbox className="pw-choice glass" onFocus={reveal} checked={health} onChange={(e) => setHealth(e.target.checked)} label={t.consent.scopeHealth} description={legal.scopeHealthHint} required />
        <Checkbox className="pw-choice glass" onFocus={reveal} checked={ai} onChange={(e) => setAi(e.target.checked)} label={t.consent.scopeAi} description={legal.scopeAiHint} />
        <Checkbox className="pw-choice glass" onFocus={reveal} checked={voice} onChange={(e) => setVoice(e.target.checked)} label={t.consent.scopeVoice} description={legal.scopeVoiceHint} />
        {offerResearch ? (
          <Checkbox className="pw-choice glass" onFocus={reveal} checked={research} onChange={(e) => setResearch(e.target.checked)} label={t.consent.scopeResearch} description={t.consent.scopeResearchHint} />
        ) : null}
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <StateButton phase={phase} idle={t.consent.accept} busy={t.booth2.saving} done={t.booth2.ready} disabled={!health || busy} onClick={submit} />
      </div>
    </section>
  );
}
