"use client";
import { useEffect, useMemo, useState } from "react";
import { Button, Card, Checkbox, InlineError, VoiceOrb } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api } from "@/lib/api";
import { passageConsentText, researchApproved, researchText, sha256Hex } from "@/lib/consentText";
import { termsVersionFor } from "@/lib/localize";
import { legalFor } from "@/i18n/legal";
import { PASSAGE_ID, PASSAGE_VERSION, passageLineAt, passageLines } from "@/lib/researchPassage";
import { ScreenHead } from "@/components/Shell";
import { ReadAlongText } from "@/components/ReadAlongText";
import { useRecorder } from "@/hooks/useRecorder";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";
import { markRecorded } from "@/stage/session";
import { dropTakes, sendTakes } from "@/lib/storyTakes";

/**
 * P9 Araştırma — only reached when the server returns screen=research (flag on + ethics approval).
 * Separate consent (what is kept: anonymised transcript + voice-anonymised audio), withdrawal code.
 * An optional second line (unticked, its own text hash) adds the read-aloud passage step before the code.
 */
export default function ResearchScreen({
  sessionId,
  booth,
  refresh,
  invite,
  even = false,
}: ScreenProps & {
  /** The stage view's invitation (owner decision 80), shown just above the signed consent text, which is unchanged. */
  invite?: string;
  /** Both answers the same size and weight, nothing pre-selected (the stage view). */
  even?: boolean;
}) {
  const { t, lang } = useI18n();
  // What is kept, as the deployment the server says it is does it (the pod keeps the voice as recorded).
  const legal = legalFor(t, booth.deployment).research;
  const [agree, setAgree] = useState(false);
  const [passage, setPassage] = useState(false);
  const [busy, setBusy] = useState<"join" | "decline" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [code, setCode] = useState<string | null>(null);
  /** The passage step runs between the answer and the code; done when sent or skipped. */
  const [passageDone, setPassageDone] = useState(false);
  /**
   * Whether the text shown is the signed one (its revision's `approved_sha256`). Joining is offered only then: an
   * unsigned edit, or an older text after a new revision, is refused. Declining always works.
   */
  const [approved, setApproved] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    void researchApproved(booth.deployment, t).then((ok) => {
      if (live) setApproved(ok);
    });
    return () => {
      live = false;
    };
  }, [booth.deployment, t]);

  const send = async (join: boolean) => {
    setBusy(join ? "join" : "decline");
    setError(null);
    try {
      if (join && !(await researchApproved(booth.deployment, t))) throw new Error("research text not signed");
      const body = join
        ? {
            consent: true,
            terms_version: termsVersionFor(booth.terms_version, lang),
            text_sha256: await sha256Hex(researchText(booth.deployment, t)),
            ...(passage ? { passage_consent: true, passage_text_sha256: await sha256Hex(passageConsentText(booth.deployment, t)) } : {}),
          }
        : { consent: false };
      const res = await api.research(sessionId, body);
      const code = join ? res.withdrawal_code : null;
      if (code) {
        // The pod's story read aloud on the story screen (RB-37): sent now, with the code, then dropped.
        const sent = await sendTakes(sessionId, (story_sha256, take) => api.researchStoryChunk(sessionId, take.blob, { withdrawal_code: code, story_sha256, n: take.n }));
        if (sent > 0) markRecorded(sessionId);
        setCode(code);
      } else {
        dropTakes(sessionId);
        await refresh();
      }
    } catch (e) {
      setError(errorText(e, t));
    } finally {
      setBusy(null);
    }
  };

  if (code && passage && !passageDone) {
    return <PassageStep sessionId={sessionId} code={code} onDone={() => setPassageDone(true)} />;
  }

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
          {legal.details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      </Card>
      {invite ? (
        <p className="pw-lead" data-research-invite>
          {invite}
        </p>
      ) : null}
      <Checkbox
        className="pw-choice glass"
        checked={agree}
        onChange={(e) => {
          setAgree(e.target.checked);
          // The passage line hangs on the research consent.
          if (!e.target.checked) setPassage(false);
        }}
        label={legal.consent}
      />
      <Checkbox
        className="pw-choice glass"
        checked={passage}
        disabled={!agree}
        onChange={(e) => setPassage(e.target.checked)}
        label={t.research.passageConsent}
        description={legal.passageConsentHint}
      />
      {error ? <InlineError title={error} /> : null}
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant={even ? "secondary" : "ghost"} size={even ? "booth" : "lg"} loading={busy === "decline"} disabled={busy !== null} onClick={() => void send(false)}>
          {t.research.decline}
        </Button>
        <Button variant={even ? "secondary" : "primary"} size="booth" loading={busy === "join"} disabled={!agree || approved !== true || busy !== null} onClick={() => void send(true)}>
          {t.research.join}
        </Button>
      </div>
    </section>
  );
}

/**
 * "Bu kısa metni sesli okur musunuz?": the fixed passage in large type, highlighted line by line while
 * recording (a pace guide only). Start → Stop → Send or Re-record; Skip is always there and changes
 * nothing in care. Only the final take is sent; the api voice-converts it before anything is stored.
 */
function PassageStep({ sessionId, code, onDone }: { sessionId: string; code: string; onDone: () => void }) {
  const { t, lang } = useI18n();
  const p = t.research.passage;
  const lines = passageLines(t);
  const text = useMemo(() => lines.join(" "), [lines]);
  const rec = useRecorder();
  const [line, setLine] = useState(0);
  const [upload, setUpload] = useState<{ state: "idle" | "sending" | "error"; error?: string }>({ state: "idle" });
  const recording = rec.status === "recording";

  useEffect(() => {
    if (!recording) return;
    const started = performance.now();
    const id = window.setInterval(() => setLine(passageLineAt(performance.now() - started, lines)), 250);
    return () => window.clearInterval(id);
  }, [recording, lines]);

  const start = () => {
    setLine(0);
    setUpload({ state: "idle" });
    void rec.start();
  };

  const sendTake = async () => {
    const take = rec.result;
    if (!take) return;
    setUpload({ state: "sending" });
    try {
      await api.researchPassage(sessionId, take.blob, {
        withdrawal_code: code,
        passage_id: PASSAGE_ID,
        passage_version: PASSAGE_VERSION,
        duration_ms: take.durationMs,
      });
      // A research voice recording was made in this visit: the stage's finish thanks for it (only then).
      markRecorded(sessionId);
      onDone();
    } catch (e) {
      setUpload({ state: "error", error: errorText(e, t) });
    }
  };

  const skip = async () => {
    if (recording) await rec.stop();
    rec.discard();
    onDone();
  };

  const status = recording
    ? p.recording
    : upload.state === "sending"
      ? p.uploading
      : rec.status === "denied" || rec.status === "error"
        ? p.micDenied
        : rec.result
          ? p.recorded
          : "";

  return (
    <section className="pw-panel pw-panel--wide" aria-labelledby="res-passage">
      <ScreenHead meta={t.research.meta} title={p.title} body={p.body} id="res-passage" />
      <Card variant="focal" padding="lg" className="glass-thick" role="region" aria-label={p.textLabel}>
        <ReadAlongText text={text} current={recording ? line : null} lang={lang} className="pw-passage" />
      </Card>
      <div className="pw-call pw-call--compact">
        <VoiceOrb
          size={88}
          showLabel={false}
          level={rec.level}
          state={recording ? "listening" : "idle"}
          labels={{ listening: p.recording, idle: p.start }}
        />
        <p className="pw-call__status" aria-live="polite">
          {status}
        </p>
        {upload.state === "error" ? <InlineError title={upload.error ?? ""} onRetry={() => void sendTake()} retryLabel={t.common.retry} /> : null}
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant="ghost" size="lg" disabled={upload.state === "sending"} onClick={() => void skip()}>
          {p.skip}
        </Button>
        {recording ? (
          <Button variant="primary" size="booth" onClick={() => void rec.stop()}>
            {p.stop}
          </Button>
        ) : rec.result ? (
          <>
            <Button variant="secondary" size="lg" disabled={upload.state === "sending"} onClick={start}>
              {p.redo}
            </Button>
            <Button variant="primary" size="booth" loading={upload.state === "sending"} disabled={upload.state === "sending"} onClick={() => void sendTake()}>
              {p.send}
            </Button>
          </>
        ) : (
          <Button variant="primary" size="booth" onClick={start}>
            {p.start}
          </Button>
        )}
      </div>
    </section>
  );
}
