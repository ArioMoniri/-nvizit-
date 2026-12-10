"use client";
import { useCallback, useState } from "react";
import { Button, Card, Checkbox, InlineError, SignaturePad, Skeleton, SuccessMark, VoiceOrb, type SignatureValue } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { api } from "@/lib/api";
import { shortHash } from "@/lib/hash";
import { RECORDING_KEY } from "@/lib/reset";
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

  if (loading && !data) return <Skeleton variant="card" label={tr.common.loading} />;
  if (error && !data) return <InlineError title={error} onRetry={() => void reload()} retryLabel={tr.common.retry} />;
  if (!data) return null;

  const sendRecording = async (r: Recording | null = rec.result) => {
    if (!r) return;
    setUpload({ state: "sending" });
    try {
      const res = await api.readback(sessionId, r.blob, data.document_hash, r.durationMs);
      try {
        window.sessionStorage.setItem(RECORDING_KEY, res.recording_id);
      } catch {
        // storage unavailable; research step then sends no recording id
      }
      setUpload({ state: "done" });
    } catch (e) {
      setUpload({ state: "error", error: errorText(e) });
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
      setSignError(errorText(e));
    } finally {
      setSigning(false);
    }
  };

  if (signed) {
    return (
      <section className="pw-panel" aria-labelledby="signed-title">
        <div className="pw-success-hero">
          <SuccessMark label={tr.readback.signedTitle} showLabel={false} size={112} />
        </div>
        {/* The triage line already says where the summary went; do not repeat "iletildi" above it. */}
        <ScreenHead meta={tr.summary.meta} title={tr.readback.signedTitle} body={data.triage.patient_text_tr ? undefined : tr.readback.signedBody} id="signed-title" />
        <Card variant="focal" padding="lg">
          {data.triage.patient_text_tr ? (
            <p className="pw-lead" role="status">
              {data.triage.patient_text_tr}
            </p>
          ) : null}
          <dl className="pw-dl">
            <div>
              <dt>{tr.readback.hashLabel}</dt>
              <dd className="pw-code">{shortHash(data.document_hash)}</dd>
            </div>
            {/* Consents live in this tab's sessionStorage; after a cookie resume in a new tab they are
                unknown to the booth, so the row is left out rather than shown empty. */}
            {consents.length > 0 ? (
              <div>
                <dt>{tr.consent.granted}</dt>
                <dd>
                  <ul className="pw-consent-list">
                    {consents.map((c) => (
                      <li key={c}>{tr.consent.scopeNames[c]}</li>
                    ))}
                  </ul>
                </dd>
              </div>
            ) : null}
          </dl>
        </Card>
        <div className="pw-actions pw-actionbar">
          <Button variant="primary" size="booth" onClick={() => void refresh()}>
            {tr.readback.continue}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section className="pw-panel pw-panel--wide" aria-labelledby="rb-title">
      <ScreenHead
        meta={aloud ? tr.readback.meta : tr.readback.metaTyped}
        title={aloud ? tr.readback.title : tr.readback.titleTyped}
        body={aloud ? tr.readback.body : tr.readback.noVoiceBody}
        id="rb-title"
      />
      <Card variant="focal" padding="lg">
        <p className="pw-readback-text" lang="tr">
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
            labels={{ listening: tr.readback.recording, idle: tr.readback.start }}
          />
          <p className="pw-call__status" aria-live="polite">
            {rec.status === "recording"
              ? tr.readback.recording
              : upload.state === "sending"
                ? tr.readback.uploading
                : upload.state === "done"
                  ? tr.readback.uploaded
                  : rec.status === "denied"
                    ? tr.readback.micDenied
                    : ""}
          </p>
          {upload.state === "error" ? (
            <InlineError title={upload.error ?? ""} onRetry={() => void sendRecording()} retryLabel={tr.common.retry} />
          ) : null}
          <div className="pw-row">
            {rec.status === "recording" ? (
              <Button variant="primary" size="booth" onClick={() => void stopAndSend()}>
                {tr.readback.stop}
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
                {tr.readback.redo}
              </Button>
            ) : (
              <Button variant="primary" size="booth" disabled={upload.state === "sending"} onClick={() => void rec.start()}>
                {tr.readback.start}
              </Button>
            )}
          </div>
        </div>
      ) : null}

      <fieldset className="pw-fieldset" disabled={!readDone}>
        <legend className="pw-card-title">{tr.readback.attestTitle}</legend>
        <div className="pw-stack">
          <Checkbox checked={att.read_aloud} onChange={(e) => setAtt({ ...att, read_aloud: e.target.checked })} label={aloud ? tr.readback.attestReadAloud : tr.readback.attestReadTyped} />
          <Checkbox checked={att.content_correct} onChange={(e) => setAtt({ ...att, content_correct: e.target.checked })} label={tr.readback.attestContent} />
          <Checkbox checked={att.kvkk_ack} onChange={(e) => setAtt({ ...att, kvkk_ack: e.target.checked })} label={tr.readback.attestKvkk} />
        </div>
      </fieldset>

      <SignaturePad
        label={tr.readback.signLabel}
        hint={tr.readback.signHint}
        clearLabel={tr.readback.clearSignature}
        typedLabel={tr.readback.typedSignature}
        drawLabel={tr.readback.drawSignature}
        onChange={setSignature}
        height={220}
      />
      {signError ? <InlineError title={signError} onRetry={() => void sign()} retryLabel={tr.common.retry} /> : null}
      <div className="pw-actions pw-actionbar">
        <Button variant="primary" size="booth" disabled={!readDone || !allAttested || !signature} loading={signing} onClick={() => void sign()}>
          {signing ? tr.readback.signing : tr.readback.sign}
        </Button>
      </div>
    </section>
  );
}
