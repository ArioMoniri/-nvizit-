"use client";
import { Fragment, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { useStt } from "@/hooks/useStt";
import { usePublishPresence, type PresenceStore } from "@/components/presence";
import { mergeDictation, viaOf } from "./compose";

/** One message from the composer. `audio` holds each dictated segment (intake recording, best effort). */
export interface Outgoing {
  text: string;
  via: "typed" | "voice" | "mixed";
  sttRunId: string | null;
  audio: Promise<Blob | null>[];
}

/** A single recording ends on its own after this long. */
export const MAX_RECORDING_S = 90;

const words = (s: string) => s.split(/\s+/).filter(Boolean);

/**
 * WhatsApp-style composer: a text field, a large mic button and a send button. While recording the live
 * transcript fills the field (partial words soft); afterwards the text is editable. Typing and speaking
 * mix freely in one message. Without voice consent (or a microphone) it is a plain text composer.
 */
export function Composer({
  sessionId,
  voice,
  record,
  busy,
  speaking,
  presence,
  onSend,
  onRecording,
}: {
  sessionId: string;
  /** voice_recording consent: the mic is offered. */
  voice: boolean;
  /** Keep each dictated segment's audio (research intake). */
  record: boolean;
  /** A reply is on its way: sending waits, typing does not. */
  busy: boolean;
  /** The assistant is speaking (presence only). */
  speaking: boolean;
  presence?: PresenceStore;
  onSend: (m: Outgoing) => void;
  onRecording: (on: boolean) => void;
}) {
  const { t } = useI18n();
  const c = t.chat.composer;
  const stt = useStt(sessionId, { record });
  const [text, setText] = useState("");
  const [typed, setTyped] = useState(false);
  const [dictated, setDictated] = useState(false);
  /** Text before the microphone opened; the dictation is appended to it. */
  const [base, setBase] = useState("");
  /** After a stop, the last words' final may still arrive: it updates the text until the patient edits. */
  const [late, setLate] = useState<string | null>(null);
  const segments = useRef<Promise<Blob | null>[]>([]);
  const field = useRef<HTMLTextAreaElement>(null);
  const live = stt.status === "listening" || stt.status === "connecting";
  const { stop: sttStop } = stt;

  const [seenFinal, setSeenFinal] = useState(stt.finalText);
  if (stt.finalText !== seenFinal) {
    setSeenFinal(stt.finalText);
    if (late !== null && !live) setText(mergeDictation(late, stt.finalText));
  }

  const onRecRef = useRef(onRecording);
  useEffect(() => {
    onRecRef.current = onRecording;
  });
  useEffect(() => onRecRef.current(live), [live]);

  const stopRec = () => {
    const r = sttStop();
    segments.current.push(r.audio);
    setText(mergeDictation(base, r.text));
    if (r.text) setDictated(true);
    setLate(base);
    return { text: mergeDictation(base, r.text), dictated: dictated || !!r.text };
  };
  const stopRef = useRef(stopRec);
  useEffect(() => {
    stopRef.current = stopRec;
  });

  // Long recordings end on their own; the text stays for the patient to send.
  useEffect(() => {
    if (stt.status !== "listening") return;
    const id = window.setTimeout(() => stopRef.current(), MAX_RECORDING_S * 1000);
    return () => window.clearTimeout(id);
  }, [stt.status]);

  const startRec = () => {
    setBase(text);
    setLate(null);
    stt.reset();
    void stt.start();
  };

  const send = () => {
    if (busy) return;
    let value = text;
    let spoke = dictated;
    if (live) ({ text: value, dictated: spoke } = stopRec());
    value = value.trim();
    if (!value) return;
    onSend({ text: value, via: viaOf(typed, spoke), sttRunId: spoke ? stt.sttRunId.current : null, audio: segments.current.splice(0) });
    setText("");
    setTyped(false);
    setDictated(false);
    setLate(null);
    setBase("");
    stt.reset();
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  };

  usePublishPresence(presence, stt.status === "listening" ? "listening" : speaking ? "speaking" : "idle", stt.level);

  const note = stt.status === "denied" ? c.micDenied : stt.status === "error" ? c.sttFailed : null;
  const dictation = words(stt.finalText);
  const partial = words(stt.partial);
  const canSend = !busy && (live ? !!(text.trim() || stt.text) : !!text.trim());
  // After speaking: the words wait for "✓ Gönder" or "✕ Sil" (and stay editable).
  const review = !live && dictated && !!text.trim();
  const clear = () => {
    setText("");
    setTyped(false);
    setDictated(false);
    setLate(null);
    setBase("");
    segments.current = [];
    stt.reset();
    field.current?.focus();
  };

  return (
    <div className="pw-composer glass-chrome" data-live={live || undefined} data-review={review || undefined}>
      {note ? (
        <p className="pw-composer__note" role="status">
          {note}
        </p>
      ) : null}
      {review ? <p className="pw-composer__review">{c.review}</p> : null}
      <div className="pw-composer__row">
        {live ? (
          <div className="pw-composer__field pw-composer__live" role="textbox" aria-readonly="true" aria-label={c.label} aria-live="polite" aria-busy={stt.status === "connecting"}>
            {base ? (
              <>
                <span className="pw-live__w is-final">{base}</span>{" "}
              </>
            ) : null}
            {dictation.map((w, i) => (
              <Fragment key={`f${i}`}>
                <span className="pw-live__w is-final">{w}</span>{" "}
              </Fragment>
            ))}
            {partial.map((w, i) => (
              <Fragment key={`p${dictation.length + i}`}>
                <span className="pw-live__w is-partial">{w}</span>{" "}
              </Fragment>
            ))}
            {!base && dictation.length + partial.length === 0 ? <span className="pw-composer__hint">{stt.status === "connecting" ? c.connecting : c.listening}…</span> : null}
            <span className="pw-live__caret" aria-hidden="true" />
          </div>
        ) : (
          <textarea
            ref={field}
            className="pw-composer__field"
            rows={1}
            value={text}
            aria-label={c.label}
            placeholder={voice ? c.placeholder : c.placeholderTyped}
            autoComplete="off"
            onKeyDown={onKey}
            onChange={(e) => {
              setText(e.target.value);
              setTyped(true);
              setLate(null);
            }}
          />
        )}
        {voice ? (
          <button
            type="button"
            className="pw-mic"
            aria-pressed={live}
            aria-label={live ? c.micStop : c.mic}
            onClick={() => (live ? stopRec() : startRec())}
          >
            <Icon name={live ? "stop" : "mic"} size={34} />
            {stt.status === "listening" ? <span className="pw-mic__level" style={{ transform: `scale(${1 + Math.min(1, stt.level) * 0.35})` }} aria-hidden="true" /> : null}
          </button>
        ) : null}
        {review ? (
          <button type="button" className="pw-clear" onClick={clear}>
            <Icon name="close" size={24} />
            {c.clear}
          </button>
        ) : null}
        <button type="button" className={review ? "pw-send pw-send--labelled" : "pw-send"} aria-label={review ? undefined : c.send} disabled={!canSend} onClick={send}>
          <Icon name={review ? "check" : "arrow-up"} size={30} />
          {review ? c.send : null}
        </button>
      </div>
      {live ? (
        <p className="pw-composer__status pw-dotlabel" aria-hidden="true">
          {stt.status === "connecting" ? c.connecting : c.listening}
        </p>
      ) : null}
    </div>
  );
}
