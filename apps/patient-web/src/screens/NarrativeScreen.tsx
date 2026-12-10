"use client";
import { useEffect, useState } from "react";
import { Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { ScreenHead } from "@/components/Shell";
import { TextArea } from "@/components/Fields";
import { Typewriter } from "@/components/Typewriter";
import { VoiceOrb } from "@/components/VoiceOrb";
import { useStt } from "@/hooks/useStt";
import { NARRATIVE_KEY } from "@/lib/reset";
import type { ScreenProps } from "@/booth/types";

export const NARRATIVE_SECONDS = 90;

/** P4 Anlatın — ~90 s open narrative, live transcript (voice) or a text box (typed). */
export default function NarrativeScreen({ sessionId, act, busy, mode }: ScreenProps) {
  const stt = useStt(sessionId);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(NARRATIVE_SECONDS);
  const [empty, setEmpty] = useState(false);
  const live = stt.status === "listening" || stt.status === "connecting";
  const voice = mode === "voice" && stt.status !== "denied";
  const { stop: sttStop } = stt;

  useEffect(() => {
    if (stt.status !== "listening") return;
    const t = window.setInterval(() => setSecondsLeft((s) => Math.max(0, s - 1)), 1000);
    return () => window.clearInterval(t);
  }, [stt.status]);

  useEffect(() => {
    if (secondsLeft === 0 && live) {
      setText(sttStop().text);
      setEditing(true);
    }
  }, [secondsLeft, live, sttStop]);

  const finishListening = () => {
    setText(stt.stop().text);
    setEditing(true);
  };

  const submit = () => {
    const value = (live ? stt.stop().text : text).trim();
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
    void act((api) =>
      api.narrative(sessionId, { text: value, source: usedVoice ? "voice" : "typed", stt_run_id: usedVoice ? stt.sttRunId.current : null }),
    );
  };

  const orbState = stt.status === "listening" ? "listening" : stt.status === "connecting" ? "connecting" : "idle";
  const orbLabel = stt.status === "listening" ? tr.narrative.listening : stt.status === "connecting" ? tr.narrative.connecting : tr.narrative.paused;

  return (
    <section className="pw-panel" aria-labelledby="narr-title">
      <ScreenHead meta={tr.narrative.meta} title={tr.narrative.title} body={voice ? tr.narrative.hintVoice : tr.narrative.hintTyped} id="narr-title" />

      {voice && !editing ? (
        <div className="pw-call">
          <div className="pw-call__orb">
            <VoiceOrb level={stt.level} state={orbState} label={orbLabel} />
            <p className="pw-call__status" aria-live="polite">
              {orbLabel}
              {stt.status === "listening" ? <span className="pw-call__timer"> · {tr.narrative.timeLeft(secondsLeft)}</span> : null}
            </p>
          </div>
          <div className="pw-transcript" aria-label={tr.narrative.transcriptLabel} role="log" aria-live="polite">
            {stt.text ? <Typewriter text={stt.text} /> : <p className="pw-transcript__empty">{tr.narrative.transcriptLabel}</p>}
          </div>
          {stt.status === "error" ? (
            <p className="pw-notice" role="alert">
              {tr.narrative.sttFailed}
            </p>
          ) : null}
          <div className="pw-actions">
            {live ? (
              <Button variant="primary" size="booth" onClick={finishListening}>
                {tr.narrative.stop}
              </Button>
            ) : (
              <>
                {stt.text ? (
                  <Button variant="secondary" size="lg" onClick={() => { setText(stt.text); setEditing(true); }}>
                    {tr.narrative.editTranscript}
                  </Button>
                ) : null}
                <Button variant="primary" size="booth" onClick={() => void stt.start()}>
                  {tr.narrative.start}
                </Button>
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="pw-stack">
          {mode === "voice" && stt.status === "denied" ? (
            <p className="pw-notice" role="status">
              {tr.narrative.micDenied}
            </p>
          ) : null}
          <TextArea
            label={editing ? tr.narrative.transcriptLabel : tr.narrative.textLabel}
            rows={6}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setEmpty(false);
            }}
          />
          {empty ? (
            <p className="pw-field__error" role="alert">
              {tr.narrative.empty}
            </p>
          ) : null}
          <div className="pw-actions">
            <Button variant="primary" size="booth" loading={busy} onClick={submit}>
              {tr.narrative.submit}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
