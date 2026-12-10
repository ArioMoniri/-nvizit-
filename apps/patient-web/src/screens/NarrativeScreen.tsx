"use client";
import { useEffect, useRef, useState } from "react";
import { Button, TextField } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { ScreenHead } from "@/components/Shell";
import { LiveTranscript } from "@/components/LiveTranscript";
import { usePublishPresence } from "@/components/presence";
import { useStt } from "@/hooks/useStt";
import { NARRATIVE_KEY } from "@/lib/reset";
import { uploadIntake } from "@/lib/intake";
import type { ScreenProps } from "@/booth/types";

export const NARRATIVE_SECONDS = 90;

/** P4 Anlatın — ~90 s open narrative, live transcript (voice) or a text box (typed). */
export default function NarrativeScreen({ sessionId, booth, act, busy, mode, voiceAllowed, presence }: ScreenProps) {
  const { t } = useI18n();
  // Raw audio is only useful (and only accepted) when research is on; it is deleted unless the patient joins.
  const recordIntake = voiceAllowed && booth.features.research_enabled;
  // Record what is spoken only with voice_recording consent.
  const stt = useStt(sessionId, { record: recordIntake });
  // Audio of each listening segment, uploaded only once the narrative is sent as voice.
  const segments = useRef<Promise<Blob | null>[]>([]);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  /** The patient has typed in the box: late transcript finals no longer overwrite it. */
  const [touched, setTouched] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(NARRATIVE_SECONDS);
  const secondsLeftRef = useRef(NARRATIVE_SECONDS);
  const [empty, setEmpty] = useState(false);
  const live = stt.status === "listening" || stt.status === "connecting";
  const voice = mode === "voice" && stt.status !== "denied";
  const { stop: sttStop } = stt;

  const finishListening = () => {
    const r = sttStop();
    segments.current.push(r.audio);
    setText(r.text);
    setEditing(true);
  };
  const finishRef = useRef(finishListening);
  useEffect(() => {
    finishRef.current = finishListening;
  });

  // The final of the last words can arrive just after "Bitirdim"; show it until the patient types.
  const lateFinal = editing && !touched && !live ? stt.finalText : null;
  const [seenFinal, setSeenFinal] = useState<string | null>(null);
  if (lateFinal !== seenFinal) {
    setSeenFinal(lateFinal);
    if (lateFinal && lateFinal !== text) setText(lateFinal);
  }

  // Switching to "Yazılı" ends listening.
  const switchedToTyped = mode !== "voice" && live;
  useEffect(() => {
    if (switchedToTyped) segments.current.push(sttStop().audio);
  }, [switchedToTyped, sttStop]);
  // Anything heard before the switch seeds the empty text box; it never replaces typing.
  if (mode !== "voice" && !touched && !text && stt.finalText) setText(stt.finalText);

  // ~90 s budget: the countdown runs while listening and ends the recording at zero.
  useEffect(() => {
    if (stt.status !== "listening") return;
    const endsAt = Date.now() + secondsLeftRef.current * 1000;
    const t = window.setInterval(() => {
      const left = Math.max(0, Math.round((endsAt - Date.now()) / 1000));
      secondsLeftRef.current = left;
      setSecondsLeft(left);
      if (left === 0) finishRef.current();
    }, 1000);
    return () => window.clearInterval(t);
  }, [stt.status]);

  const submit = () => {
    // The text box wins whenever it is shown (typed mode, or the transcript being edited); the live
    // transcript only when the patient sends straight from listening.
    let value = text;
    if (live) {
      const r = stt.stop();
      segments.current.push(r.audio);
      if (voice && !editing) value = r.text;
    }
    value = value.trim();
    if (!value) {
      setEmpty(true);
      return;
    }
    try {
      window.sessionStorage.setItem(NARRATIVE_KEY, value);
    } catch {
      // storage unavailable; P6 then shows facts without the transcript
    }
    const usedVoice = mode === "voice" && !!stt.sttRunId.current;
    if (usedVoice && recordIntake) for (const a of segments.current.splice(0)) void uploadIntake(sessionId, a);
    void act((api) =>
      api.narrative(sessionId, { text: value, source: usedVoice ? "voice" : "typed", stt_run_id: usedVoice ? stt.sttRunId.current : null }),
    );
  };

  const orbState = stt.status === "listening" ? "listening" : stt.status === "connecting" ? "thinking" : "idle";
  const orbLabel = stt.status === "listening" ? t.narrative.listening : stt.status === "connecting" ? t.narrative.connecting : t.narrative.paused;
  usePublishPresence(presence, orbState, stt.level, orbState === "idle" ? (voice && !editing ? t.presence.narrativeIdle : t.presence.typedIdle) : orbLabel);

  return (
    <section className="pw-panel" aria-labelledby="narr-title">
      <ScreenHead meta={t.narrative.meta} title={t.narrative.title} body={voice ? t.narrative.hintVoice : t.narrative.hintTyped} id="narr-title" />

      {voice && !editing ? (
        <div className="pw-call">
          <div className="pw-transcript glass-thick" data-live={live || undefined} aria-label={t.narrative.transcriptLabel} role="region">
            <div className="pw-transcript__head">
              <span className="pw-dotlabel pw-transcript__status">{orbLabel}</span>
              {stt.status === "listening" ? (
                <span className="pw-call__timer" aria-live="off">
                  {t.narrative.timeLeft(secondsLeft)}
                </span>
              ) : null}
            </div>
            <LiveTranscript finalText={stt.finalText} partial={stt.partial} live={live} placeholder={live ? undefined : t.narrative.transcriptLabel} />
          </div>
          {stt.status === "error" ? (
            <p className="pw-notice" role="alert">
              {t.narrative.sttFailed}
            </p>
          ) : null}
          <div className="pw-actions">
            {live ? (
              <Button variant="primary" size="booth" onClick={finishListening}>
                {t.narrative.stop}
              </Button>
            ) : (
              <>
                {stt.text ? (
                  <Button variant="secondary" size="lg" onClick={() => { setText(stt.text); setEditing(true); }}>
                    {t.narrative.editTranscript}
                  </Button>
                ) : null}
                <Button variant="primary" size="booth" onClick={() => void stt.start()}>
                  {t.narrative.start}
                </Button>
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="pw-stack pw-compose glass-thick">
          {mode === "voice" && stt.status === "denied" ? (
            <p className="pw-notice" role="status">
              {t.narrative.micDenied}
            </p>
          ) : null}
          <TextField
            multiline
            size="lg"
            label={editing ? t.narrative.transcriptLabel : t.narrative.textLabel}
            rows={6}
            value={text}
            error={empty ? t.narrative.empty : undefined}
            onChange={(e) => {
              setText(e.target.value);
              setTouched(true);
              setEmpty(false);
            }}
          />
          <div className="pw-actions">
            <Button variant="primary" size="booth" loading={busy} onClick={submit}>
              {t.narrative.submit}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
