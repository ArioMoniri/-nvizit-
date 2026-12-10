"use client";
import { useCallback, useState } from "react";
import { Button, Card, Checkbox, InlineError, SignaturePad, Skeleton, SuccessMark, VoiceOrb, type SignatureValue } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api } from "@/lib/api";
import { shortHash } from "@/lib/hash";
import type { Attestation, PatientSummary, SignatureResponse } from "@/lib/schemas";
import { ScreenHead } from "@/components/Shell";
import { signaturePng } from "@/lib/signature";
import { useLoad } from "@/hooks/useLoad";
import { useRecorder, type Recording } from "@/hooks/useRecorder";
import { errorText } from "@/booth/errors";
import type { ScreenProps } from "@/booth/types";

/**
 * P8 (second half) — readback: the patient reads `readback_text_tr` aloud while it is recorded
 * (only with voice_recording consent), then attestations + finger signature, then the signed receipt.
 */
export default function ReadbackScreen({ sessionId, refresh, voiceAllowed, mode, consents }: ScreenProps) {
  const { t, lang } = useI18n();
  // Read aloud (and recorded) only in voice mode with voice consent; typed mode reads and confirms.
  const aloud = voiceAllowed && mode === "voice";
  const load = useCallback(() => api.summary(sessionId), [sessionId]);
  const { data, error, loading, reload } = useLoad<PatientSummary>(load);
  const rec = useRecorder();
  const [upload, setUpload] = useState<{ state: "idle" | "sending" | "done" | "error"; error?: string }>({ state: "idle" });
  const [att, setAtt] = useState({ read_aloud: false, content_correct: false, kvkk_ack: false });
  const [signature, setSignature] = useState<SignatureValue | null>(null);
  const [signing, setSigning] = useState(false);
  const [signError, setSignError] = useState<string | null>(null);
  const [signed, setSigned] = useState<SignatureResponse | null>(null);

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
  const allAttested = att.read_aloud && att.content_correct && att.kvkk_ack;

  const sign = async () => {
    const png = signaturePng(signature);
    if (!png) return;
    setSigning(true);
    setSignError(null);
    try {
      const attestations = (Object.keys(att) as Attestation[]).filter((k) => att[k]);
      setSigned(
        await api.signature(sessionId, {
          document_hash: data.document_hash,
          attestations,
          signature_png_b64: png,
          signed_at_client: new Date().toISOString(),
        }),
      );
    } catch (e) {
      setSignError(errorText(e, t));
    } finally {
      setSigning(false);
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
                      <li key={c}>{t.consent.scopeNames[c]}</li>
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
        body={aloud ? t.readback.body : t.readback.noVoiceBody}
        id="rb-title"
      />
      <Card variant="focal" padding="lg" className="glass-thick">
        <p className="pw-readback-text" lang={lang}>
          {data.readback_text_tr}
        </p>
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

      <fieldset className="pw-fieldset" disabled={!readDone}>
        <legend className="pw-card-title">{t.readback.attestTitle}</legend>
        <div className="pw-stack">
          <Checkbox className="pw-choice glass" checked={att.read_aloud} onChange={(e) => setAtt({ ...att, read_aloud: e.target.checked })} label={aloud ? t.readback.attestReadAloud : t.readback.attestReadTyped} />
          <Checkbox className="pw-choice glass" checked={att.content_correct} onChange={(e) => setAtt({ ...att, content_correct: e.target.checked })} label={t.readback.attestContent} />
          <Checkbox className="pw-choice glass" checked={att.kvkk_ack} onChange={(e) => setAtt({ ...att, kvkk_ack: e.target.checked })} label={t.readback.attestKvkk} />
        </div>
      </fieldset>

      <SignaturePad
        label={t.readback.signLabel}
        hint={t.readback.signHint}
        clearLabel={t.readback.clearSignature}
        typedLabel={t.readback.typedSignature}
        drawLabel={t.readback.drawSignature}
        typedHint={t.readback.typedSignatureHint}
        onChange={setSignature}
        height={220}
      />
      {signError ? <InlineError title={signError} onRetry={() => void sign()} retryLabel={t.common.retry} /> : null}
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant="primary" size="booth" disabled={!readDone || !allAttested || !signature} loading={signing} onClick={() => void sign()}>
          {signing ? t.readback.signing : t.readback.sign}
        </Button>
      </div>
    </section>
  );
}
