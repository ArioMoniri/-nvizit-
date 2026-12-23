"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Card, Checkbox, Icon, InlineError, SignaturePad, Skeleton, SuccessMark, VoiceOrb, usePrefersReducedMotion, type SignatureValue } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { legalFor, speechAllowed } from "@/i18n/legal";
import { DICTS, type Lang } from "@/i18n";
import { api } from "@/lib/api";
import { shortHash } from "@/lib/hash";
import type { Attestation, PatientSummary, SignatureResponse } from "@/lib/schemas";
import { ScreenHead } from "@/components/Shell";
import { AnswerChecklist, answerText } from "@/components/AnswerChecklist";
import { useReadProgress } from "@/hooks/useReadProgress";
import { signaturePng } from "@/lib/signature";
import { useLoad } from "@/hooks/useLoad";
import { applySpeechRate } from "@/lib/speechRate";
import { useRecorder, type Recording } from "@/hooks/useRecorder";
import { errorText } from "@/booth/errors";
import { sentenceAt, sentenceBounds, splitSentences } from "@/lib/readAlong";
import { ReadAlongText } from "@/components/ReadAlongText";
import { LeanAttest } from "@/components/LeanAttest";
import type { ScreenProps } from "@/booth/types";

/**
 * P8 (second half) — readback: the patient reads `readback_text_tr` aloud while it is recorded
 * (only with voice_recording consent), checks the answer checklist and says "Evet, doğru" (or
 * "Düzeltmek istiyorum": the summary is already approved, so it is not changed here and nobody is called),
 * then attestations + finger signature, then the signed receipt.
 */
/** How long "✓ İmzalandı" stays on the button before the signed view (motion2 P4). */
export const SIGNED_HOLD_MS = 700;

/**
 * Where `finish.fixDoctor` (the "Düzeltmek istiyorum" card's line) is signed: the Turkish by owner decision 162,
 * en/ar/ru by owner decision 165 (AI-draft basis of decision 144). A language switched off here shows no extra
 * line, never the Turkish.
 */
export const FIX_DOCTOR_SIGNED: Readonly<Record<Lang, boolean>> = { tr: true, en: true, ar: true, ru: true };

/** The signed correction line for `lang`, or null while its translation is unsigned. */
export function fixDoctorLine(lang: Lang, signed: Readonly<Record<Lang, boolean>> = FIX_DOCTOR_SIGNED): string | null {
  return signed[lang] ? DICTS[lang].finish.fixDoctor : null;
}

export default function ReadbackScreen({ sessionId, refresh, voiceAllowed, mode, consents, booth }: ScreenProps) {
  const { t, lang } = useI18n();
  // Read aloud (and recorded) only in voice mode with voice consent; typed mode reads and confirms.
  const aloud = voiceAllowed && mode === "voice";
  // ONVIZIT_LEAN_CONFIRM: no separate "Evet, doğru" and checkboxes; the statements are shown and made by one
  // "Onaylıyorum ve imzalıyorum" under the full text (still only after reading it, still with "Düzeltmek istiyorum").
  const lean = !!booth.features.lean_confirm;
  const load = useCallback(() => api.summary(sessionId), [sessionId]);
  const { data, error, loading, reload } = useLoad<PatientSummary>(load);
  const rec = useRecorder();
  const [upload, setUpload] = useState<{ state: "idle" | "sending" | "done" | "error"; error?: string }>({ state: "idle" });
  const [att, setAtt] = useState({ read_aloud: false, content_correct: false, kvkk_ack: false });
  const [signature, setSignature] = useState<SignatureValue | null>(null);
  /** idle → signing → signed ("✓ İmzalandı" held for a beat) → the signed view. */
  const [phase, setPhase] = useState<"idle" | "signing" | "signed">("idle");
  const signing = phase === "signing";
  const reduced = usePrefersReducedMotion();
  const [signError, setSignError] = useState<string | null>(null);
  const [signed, setSigned] = useState<SignatureResponse | null>(null);
  // The patient's answer to "Bu bilgiler doğru mu?"; the pad and attestations open on "yes".
  const [choice, setChoice] = useState<"yes" | "fix" | null>(null);
  /** The sentence "Dinle" is reading now (null when not reading). */
  const [spoken, setSpoken] = useState<number | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const rows = (data?.sections ?? []).flatMap((s) => s.items).map((it) => `${it.label_tr} ${answerText(it, t)}`);
  const readIndex = useReadProgress(rows, { aloud, recording: rec.status === "recording", uploaded: upload.state === "done", list });
  useEffect(() => {
    // After the swap, the signed title takes focus (never during the hold).
    if (signed) document.getElementById("signed-title")?.focus();
  }, [signed]);

  if (loading && !data) return <Skeleton variant="card" label={t.common.loading} />;
  if (error && !data) return <InlineError title={error} onRetry={() => void reload()} retryLabel={t.common.retry} />;
  if (!data) return null;

  const sendRecording = async (r: Recording | null = rec.result) => {
    if (!r) return;
    setUpload({ state: "sending" });
    try {
      await api.readback(sessionId, r.blob, data.document_hash, r.durationMs);
      setUpload({ state: "done" });
    } catch (e) {
      setUpload({ state: "error", error: errorText(e, t) });
    }
  };

  const stopAndSend = async () => sendRecording(await rec.stop());

  const readDone = !aloud || upload.state === "done";
  const allAttested = lean || (att.read_aloud && att.content_correct && att.kvkk_ack);
  const canSign = readDone && (lean ? choice !== "fix" : choice === "yes");

  const sign = async () => {
    const png = signaturePng(signature);
    if (!png) return;
    setPhase("signing");
    setSignError(null);
    try {
      const attestations = (Object.keys(att) as Attestation[]).filter((k) => lean || att[k]);
      const done = await api.signature(sessionId, {
        document_hash: data.document_hash,
        attestations,
        signature_png_b64: png,
        signed_at_client: new Date().toISOString(),
      });
      setPhase("signed");
      // One beat of "✓ İmzalandı" in place, then the signed view (no hold under reduced motion).
      window.setTimeout(() => setSigned(done), reduced ? 0 : SIGNED_HOLD_MS);
    } catch (e) {
      setSignError(errorText(e, t));
      setPhase("idle");
    }
  };

  if (signed) {
    return (
      <section className="pw-panel" aria-labelledby="signed-title">
        <div className="pw-success-hero">
          <SuccessMark label={t.readback.signedTitle} showLabel={false} size={112} />
        </div>
        {/* One message under the title: the pack's triage line when there is one, else the stored note. */}
        <ScreenHead meta={t.summary.meta} title={t.readback.signedTitle} body={data.triage.patient_text_tr ? undefined : t.readback.signedBody} id="signed-title" />
        <Card variant="focal" padding="lg" className="glass-thick">
          {data.triage.patient_text_tr ? (
            <p className="pw-lead" role="status">
              {data.triage.patient_text_tr}
            </p>
          ) : null}
          <dl className="pw-dl">
            <div>
              <dt>{t.readback.hashLabel}</dt>
              <dd className="pw-code">{shortHash(data.document_hash)}</dd>
            </div>
            {/* Consents live in this tab's sessionStorage; after a cookie resume in a new tab they are
                unknown to the booth, so the row is left out rather than shown empty. */}
            {consents.length > 0 ? (
              <div>
                <dt>{t.consent.granted}</dt>
                <dd>
                  <ul className="pw-consent-list">
                    {consents.map((c) => (
                      <li key={c}>{legalFor(t, booth.deployment).consent.scopeNames[c]}</li>
                    ))}
                  </ul>
                </dd>
              </div>
            ) : null}
          </dl>
        </Card>
        <div className="pw-actions pw-actionbar glass-pill">
          <Button variant="primary" size="booth" onClick={() => void refresh()}>
            {t.readback.continue}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section className="pw-panel pw-panel--wide" aria-labelledby="rb-title">
      <ScreenHead
        meta={aloud ? t.readback.meta : t.readback.metaTyped}
        title={aloud ? t.readback.title : t.readback.titleTyped}
        body={aloud ? t.readback.body : lean ? t.readback.leanBody : t.readback.noVoiceBody}
        id="rb-title"
      />
      <Card variant="focal" padding="lg" className="glass-thick">
        <ReadAlongText text={data.readback_text_tr} current={spoken} lang={lang} />
        {/* The booth reads the summary aloud before signing (typed or voice); nothing is recorded. The speech
            service is abroad, so "Dinle" is offered only with the AI / abroad consent (owner decision, G3). */}
        {speechAllowed(consents, booth.deployment) ? (
          <ListenButton sessionId={sessionId} text={data.readback_text_tr} disabled={rec.status === "recording"} onSentence={setSpoken} />
        ) : null}
      </Card>

      {aloud ? (
        <div className="pw-call pw-call--compact">
          <VoiceOrb
            size={88}
            showLabel={false}
            level={rec.level}
            state={rec.status === "recording" ? "listening" : "idle"}
            labels={{ listening: t.readback.recording, idle: t.readback.start }}
          />
          <p className="pw-call__status" aria-live="polite">
            {rec.status === "recording"
              ? t.readback.recording
              : upload.state === "sending"
                ? t.readback.uploading
                : upload.state === "done"
                  ? t.readback.uploaded
                  : rec.status === "denied"
                    ? t.readback.micDenied
                    : ""}
          </p>
          {upload.state === "error" ? (
            <InlineError title={upload.error ?? ""} onRetry={() => void sendRecording()} retryLabel={t.common.retry} />
          ) : null}
          <div className="pw-row">
            {rec.status === "recording" ? (
              <Button variant="primary" size="booth" onClick={() => void stopAndSend()}>
                {t.readback.stop}
              </Button>
            ) : upload.state === "done" ? (
              <Button
                variant="ghost"
                size="lg"
                onClick={() => {
                  rec.discard();
                  setUpload({ state: "idle" });
                }}
              >
                {t.readback.redo}
              </Button>
            ) : (
              <Button variant="primary" size="booth" disabled={upload.state === "sending"} onClick={() => void rec.start()}>
                {t.readback.start}
              </Button>
            )}
          </div>
        </div>
      ) : null}

      <section className="fin-answers fin-sumcard" aria-labelledby="fin-answers-title">
        <h2 id="fin-answers-title" className="fin-sumcard__title">
          {t.finish.answersTitle}
        </h2>
        <AnswerChecklist summary={data} t={t} labelledBy="fin-answers-title" readIndex={readIndex} listRef={list} />
        {/* One polite message once every row was read; rows are never announced one by one. */}
        <p className="pw-sr-only" role="status">
          {readIndex !== undefined && rows.length > 0 && readIndex >= rows.length ? t.finish.allReviewed : ""}
        </p>
      </section>

      <div className="fin-confirm" role="group" aria-labelledby="fin-confirm-q">
        <p id="fin-confirm-q" className="fin-confirm__q" hidden={lean}>
          {t.finish.confirmQuestion}
        </p>
        <div className="fin-confirm__choices">
          {/* Equal weight with "Düzeltmek istiyorum": approving is never the emphasised answer. */}
          <Button
            variant="secondary"
            size="booth"
            hidden={lean}
            aria-pressed={choice === "yes"}
            disabled={!readDone}
            onClick={() => {
              setChoice("yes");
              setAtt((a) => ({ ...a, content_correct: true }));
            }}
          >
            {t.finish.confirmYes}
          </Button>
          <Button variant="secondary" size="booth" aria-pressed={choice === "fix"} disabled={!readDone} onClick={() => setChoice("fix")}>
            {t.finish.confirmFix}
          </Button>
        </div>
        <p className="fin-confirm__status" role="status">
          {choice === "yes" ? t.finish.confirmed : ""}
        </p>
        {choice === "fix" ? (
          <Card padding="lg" className="fin-fix glass-thick">
            <h2 className="pw-card-title">{t.finish.fixTitle}</h2>
            <p className="pw-lead">{t.finish.fixBody}</p>
            {fixDoctorLine(lang) ? <p className="pw-lead">{fixDoctorLine(lang)}</p> : null}
            <div className="pw-row">
              <Button variant="ghost" size="lg" onClick={() => setChoice(null)}>
                {t.finish.fixBack}
              </Button>
            </div>
          </Card>
        ) : null}
      </div>

      {lean ? <LeanAttest aloud={aloud} disabled={!canSign} /> : null}
      <fieldset className="pw-fieldset" disabled={!canSign} hidden={lean}>
        <legend className="pw-card-title">{t.readback.attestTitle}</legend>
        <div className="pw-stack">
          <Checkbox className="pw-choice glass" checked={att.read_aloud} onChange={(e) => setAtt({ ...att, read_aloud: e.target.checked })} label={aloud ? t.readback.attestReadAloud : t.readback.attestReadTyped} />
          <Checkbox className="pw-choice glass" checked={att.content_correct} onChange={(e) => setAtt({ ...att, content_correct: e.target.checked })} label={t.readback.attestContent} />
          <Checkbox className="pw-choice glass" checked={att.kvkk_ack} onChange={(e) => setAtt({ ...att, kvkk_ack: e.target.checked })} label={t.readback.attestKvkk} />
        </div>
      </fieldset>

      <SignaturePad
        label={t.readback.signLabel}
        hint={t.finish.signHint}
        clearLabel={t.readback.clearSignature}
        undoLabel={t.finish.undo}
        disabled={!canSign}
        typedLabel={t.readback.typedSignature}
        drawLabel={t.readback.drawSignature}
        typedHint={t.readback.typedSignatureHint}
        onChange={setSignature}
        height={220}
        className="fin-sig"
      />
      <p className="fin-legal">{t.finish.legal}</p>
      {signError ? <InlineError title={signError} onRetry={() => void sign()} retryLabel={t.common.retry} /> : null}
      <div className="pw-actions pw-actionbar glass-pill">
        <Button
          variant="primary"
          size="booth"
          className="pw-signbtn"
          data-phase={phase}
          disabled={phase === "idle" && (!canSign || !allAttested || !signature)}
          loading={signing}
          aria-disabled={phase === "signed" || undefined}
          onClick={() => phase === "idle" && void sign()}
        >
          {/* Labels share one grid cell, so the width never changes; only the active one is read. */}
          <span className="pw-signbtn__labels">
            <span data-active={phase === "idle"} aria-hidden={phase !== "idle"}>
              {lean ? t.readback.leanSign : t.readback.sign}
            </span>
            <span data-active={phase === "signing"} aria-hidden={phase !== "signing"}>
              {t.readback.signing}…
            </span>
            <span data-active={phase === "signed"} aria-hidden={phase !== "signed"}>
              <Icon name="check" size={26} className="pw-signbtn__check" />
              {t.finish.signedButton}
            </span>
          </span>
        </Button>
        <p className="pw-sr-only" role="status">
          {phase === "signing" ? `${t.readback.signing}…` : phase === "signed" ? t.finish.signedButton : ""}
        </p>
      </div>
    </section>
  );
}

/**
 * "Dinle": the booth reads the summary aloud (dynamic TTS in the session language). Only played, never
 * recorded; it stops when the patient starts their own recorded read-back, leaves, or taps "Durdur".
 * The api speaks its own copy of the read-back (`text` only paces the read-along highlight).
 */
export function ListenButton({
  sessionId,
  text,
  disabled,
  onSentence,
}: {
  sessionId: string;
  text: string;
  disabled?: boolean;
  onSentence?: (index: number | null) => void;
}) {
  const { t } = useI18n();
  const [state, setState] = useState<"idle" | "loading" | "playing" | "failed">("idle");
  const audio = useRef<HTMLAudioElement | null>(null);
  const abort = useRef<AbortController | null>(null);
  // Read-along: the sentence at the playback time, estimated from the clip's duration (no timings from /tts).
  const sentences = useMemo(() => splitSentences(text), [text]);
  const bounds = useMemo(() => sentenceBounds(sentences), [sentences]);
  const follow = useRef(onSentence);
  useEffect(() => {
    follow.current = onSentence;
  }, [onSentence]);
  const mark = useCallback((i: number | null) => follow.current?.(i), []);
  // Stops the sound; the state follows from the audio's own pause/abort events (never set inside an effect).
  const halt = useCallback(() => {
    abort.current?.abort();
    abort.current = null;
    audio.current?.pause();
    audio.current = null;
    mark(null);
  }, [mark]);
  useEffect(() => halt, [halt]);
  useEffect(() => {
    if (disabled) halt();
  }, [disabled, halt]);
  const play = async () => {
    const ctl = new AbortController();
    abort.current = ctl;
    setState("loading");
    try {
      const r = await api.summaryTts(sessionId, ctl.signal);
      if (ctl.signal.aborted) return setState("idle");
      if (!r.clip_url) throw new Error("no clip");
      const a = new Audio(r.clip_url);
      applySpeechRate(a);
      audio.current = a;
      a.onended = () => {
        audio.current = null;
        setState("idle");
        mark(null);
      };
      a.onpause = () => {
        setState("idle");
        mark(null);
      };
      a.ontimeupdate = () => {
        if (audio.current === a) mark(sentenceAt(a.currentTime, a.duration, sentences, bounds));
      };
      await a.play();
      if (audio.current === a) {
        setState("playing");
        // Follow the clip every frame while it plays: `timeupdate` fires only about every 250 ms, which can
        // skip a short sentence entirely (it stays as the fallback where frames are throttled).
        const tick = () => {
          if (audio.current !== a || a.paused || a.ended) return;
          mark(sentenceAt(a.currentTime, a.duration, sentences, bounds));
          requestAnimationFrame(tick);
        };
        tick();
      }
    } catch {
      setState(ctl.signal.aborted ? "idle" : "failed");
    }
  };
  const stop = () => {
    halt();
    setState("idle");
  };
  const busy = state === "loading" || state === "playing";
  return (
    <div className="pw-listen">
      <Button
        variant="secondary"
        size="booth"
        className="pw-listen__btn"
        disabled={disabled}
        aria-pressed={busy}
        icon={<Icon name={busy ? "stop" : "speaker"} size={22} aria-hidden="true" />}
        onClick={() => (busy ? stop() : void play())}
      >
        {busy ? t.readback.listenStop : t.readback.listen}
      </Button>
      <p className="pw-listen__hint" aria-live="polite">
        {state === "failed" ? t.readback.listenFailed : t.readback.listenHint}
      </p>
    </div>
  );
}
