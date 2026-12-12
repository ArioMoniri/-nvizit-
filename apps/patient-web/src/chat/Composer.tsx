"use client";
import { Fragment, useEffect, useId, useImperativeHandle, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { useStt } from "@/hooks/useStt";
import type { SttWord } from "@/lib/schemas";
import { usePublishPresence, type PresenceStore } from "@/components/presence";
import { mergeDictation, viaOf } from "./compose";
import { Waveform } from "./Waveform";

/** One message from the composer. `audio` holds each dictated segment (intake recording, best effort). */
export interface Outgoing {
  text: string;
  via: "typed" | "voice" | "mixed";
  sttRunId: string | null;
  audio: Promise<Blob | null>[];
  /** Dictated words with their speech-to-text probability (when the relay sends one). */
  words?: SttWord[];
}

/** What the conversation may do to the composer: focus the text box, drop a recording in progress, or add words. */
export interface ComposerHandle {
  focus: () => void;
  cancelRecording: () => void;
  /** Adds words to what is being written or said ("…, Yumuşatıcı"), never sends: the patient still sends or edits. */
  insert: (words: string) => void;
}

/** "deterjan" + "Yumuşatıcı" → "deterjan, Yumuşatıcı"; an empty text takes the words alone. */
export function appendWords(text: string, words: string): string {
  const head = text.trim().replace(/[,;\s]+$/u, "");
  return head ? `${head}, ${words}` : words;
}

/** A single recording ends on its own after this long. */
export const MAX_RECORDING_S = 90;

const words = (s: string) => s.split(/\s+/).filter(Boolean);

/** Browsers without `field-sizing: content` grow the text box by script. */
const fieldSizing = () => typeof CSS !== "undefined" && typeof CSS.supports === "function" && CSS.supports("field-sizing", "content");

/**
 * WhatsApp-style composer: a text field and one round button that is the microphone while the field is
 * empty and "Gönder" once there is text (a smaller mic stays beside it, so typing and speaking mix in one
 * message). While recording the row becomes a capsule: cancel, "Dinliyorum…" with a timer and a live
 * waveform, and a larger stop/confirm button; the live words show above it. Afterwards the text is
 * editable. Without voice consent (or a microphone) it is a plain text composer.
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
  handle,
  roomy = false,
  helpers,
  onBargeIn,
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
  handle?: Ref<ComposerHandle>;
  /** The opening story: a taller field and a gentle "long answers are welcome" line. */
  roomy?: boolean;
  /**
   * Booth helpers behind a "+" at the inline start (text size, read aloud, skip). A function so a
   * helper can close the panel after acting.
   */
  helpers?: (close: () => void) => ReactNode;
  /**
   * The patient takes the floor (starts typing, presses the mic, starts speaking): the assistant's
   * voice stops at once.
   */
  onBargeIn?: () => void;
}) {
  const { t } = useI18n();
  const c = t.chat.composer;
  const x = t.chatx;
  const bargeIn = useRef(onBargeIn);
  useEffect(() => {
    bargeIn.current = onBargeIn;
  });
  const stt = useStt(sessionId, { record, onVoice: () => bargeIn.current?.() });
  const [text, setText] = useState("");
  const [typed, setTyped] = useState(false);
  const [dictated, setDictated] = useState(false);
  /** Text before the microphone opened; the dictation is appended to it. */
  const [base, setBase] = useState("");
  /** After a stop, the last words' final may still arrive: it updates the text until the patient edits. */
  const [late, setLate] = useState<string | null>(null);
  const segments = useRef<Promise<Blob | null>[]>([]);
  const field = useRef<HTMLTextAreaElement>(null);
  /** Focus the text box once it is back (after a cancelled recording). */
  const refocus = useRef(false);
  const live = stt.status === "listening" || stt.status === "connecting";
  const [helpOpen, setHelpOpen] = useState(false);
  const helpId = useId();
  const plus = useRef<HTMLButtonElement>(null);
  const closeHelp = () => setHelpOpen(false);
  // Closing the helpers returns focus to "+" (not on first render).
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !helpOpen) plus.current?.focus();
    wasOpen.current = helpOpen;
  }, [helpOpen]);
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

  /** Throws this recording away (audio and words); what was typed before it stays. */
  const cancelRec = () => {
    sttStop();
    setText(base);
    setLate(null);
    stt.reset();
    refocus.current = true;
  };
  const cancelRef = useRef(cancelRec);
  useEffect(() => {
    cancelRef.current = cancelRec;
  });
  const liveRef = useRef(live);
  useEffect(() => {
    liveRef.current = live;
  });
  useImperativeHandle(
    handle,
    () => ({
      focus: () => field.current?.focus(),
      cancelRecording: () => {
        if (liveRef.current) cancelRef.current();
      },
      insert: (words: string) => {
        if (liveRef.current) {
          setBase((b) => appendWords(b, words));
          return;
        }
        setLate(null);
        setTyped(true);
        setText((t) => appendWords(t, words));
        field.current?.focus();
      },
    }),
    [],
  );

  useEffect(() => {
    if (!live && refocus.current) {
      refocus.current = false;
      field.current?.focus();
    }
  }, [live]);

  // Long recordings end on their own; the text stays for the patient to send.
  useEffect(() => {
    if (stt.status !== "listening") return;
    const id = window.setTimeout(() => stopRef.current(), MAX_RECORDING_S * 1000);
    return () => window.clearTimeout(id);
  }, [stt.status]);

  // Auto-grow fallback where `field-sizing: content` is not supported (the CSS caps the height).
  useLayoutEffect(() => {
    const el = field.current;
    if (!el || fieldSizing()) return;
    el.style.height = "auto";
    if (el.scrollHeight > 0) el.style.height = `${el.scrollHeight}px`;
  }, [text, live]);

  const startRec = () => {
    bargeIn.current?.();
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
    onSend({ text: value, via: viaOf(typed, spoke), sttRunId: spoke ? stt.sttRunId.current : null, audio: segments.current.splice(0), words: spoke ? [...stt.words.current] : undefined });
    setText("");
    setTyped(false);
    setDictated(false);
    setLate(null);
    setBase("");
    stt.reset();
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // An IME (e.g. Arabic, Japanese) uses Enter to commit a word: never send then.
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      send();
    }
  };

  usePublishPresence(presence, stt.status === "listening" ? "listening" : speaking ? "speaking" : "idle", stt.level);

  const note = stt.status === "denied" ? c.micDenied : stt.status === "error" ? c.sttFailed : null;
  const dictation = words(stt.finalText);
  const partial = words(stt.partial);
  const hasText = !!text.trim();
  // After speaking: the words wait for "✓ Gönder" or "✕ Sil" (and stay editable).
  const review = !live && dictated && hasText;
  /** The one round button: the microphone while there is nothing to send. */
  const morphMic = voice && !hasText;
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

  if (live) {
    const label = stt.status === "connecting" ? c.connecting : c.listening;
    return (
      <div className="pw-composer glass-chrome" data-live>
        <div className="pw-composer__row">
          {/* The live words are shown, not announced word by word (the patient is speaking). */}
          <div className="pw-composer__field pw-composer__live" role="textbox" aria-readonly="true" aria-label={c.label} aria-busy={stt.status === "connecting"}>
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
            {!base && dictation.length + partial.length === 0 ? <span className="pw-composer__hint">{label}…</span> : null}
            <span className="pw-live__caret" aria-hidden="true" />
          </div>
        </div>
        <div className="chatx-capsule" role="group" aria-label={x.recording}>
          <button type="button" className="chatx-capsule__cancel" aria-label={x.cancelRecording} onClick={cancelRec}>
            <Icon name="close" size={28} />
          </button>
          <span className="chatx-capsule__mid">
            <span className="chatx-capsule__label">
              <span className="chatx-capsule__dot" aria-hidden="true" />
              {label}…
            </span>
            <Waveform source={stt.analyser} />
            <Elapsed running={stt.status === "listening"} label={x.elapsed} />
          </span>
          <button type="button" className="pw-mic chatx-capsule__stop" aria-pressed="true" aria-label={c.micStop} onClick={() => stopRec()}>
            <Icon name="check" size={38} />
            {stt.status === "listening" ? <span className="pw-mic__level" style={{ transform: `scale(${1 + Math.min(1, stt.level) * 0.25})` }} aria-hidden="true" /> : null}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="pw-composer glass-chrome" data-review={review || undefined} data-roomy={roomy || undefined}>
      {roomy && !review ? (
        <p className="pw-composer__cue" id="pw-composer-cue">
          {t.booth2.narrativeCue}
        </p>
      ) : null}
      {note ? (
        <p className="pw-composer__note" role="status">
          {note}
        </p>
      ) : null}
      {review ? <p className="pw-composer__review">{c.review}</p> : null}
      {helpers && helpOpen ? (
        <div
          id={helpId}
          className="pw-helpers"
          role="group"
          aria-label={t.booth2.helpers}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.stopPropagation();
              closeHelp();
            }
          }}
        >
          {helpers(closeHelp)}
        </div>
      ) : null}
      <div className="pw-composer__row">
        {helpers ? (
          <button
            ref={plus}
            type="button"
            className="pw-plus"
            aria-label={t.booth2.helpers}
            aria-expanded={helpOpen}
            aria-controls={helpOpen ? helpId : undefined}
            onClick={() => setHelpOpen((o) => !o)}
          >
            <Icon name={helpOpen ? "close" : "plus"} size={30} />
          </button>
        ) : null}
        <textarea
          ref={field}
          className="pw-composer__field"
          rows={roomy ? 3 : 1}
          value={text}
          aria-label={c.label}
          aria-describedby={roomy && !review ? "pw-composer-cue" : undefined}
          placeholder={voice ? c.placeholder : c.placeholderTyped}
          autoComplete="off"
          onKeyDown={onKey}
          onChange={(e) => {
            bargeIn.current?.();
            setText(e.target.value);
            setTyped(true);
            setLate(null);
          }}
        />
        {voice && hasText ? (
          <button key="mic" type="button" className="pw-mic chatx-mic--side" aria-pressed="false" aria-label={c.mic} onClick={startRec}>
            <Icon name="mic" size={28} />
          </button>
        ) : null}
        {review ? (
          <button key="clear" type="button" className="pw-clear" onClick={clear}>
            <Icon name="close" size={24} />
            {c.clear}
          </button>
        ) : null}
        {review ? (
          <button key="morph" type="button" className="pw-send pw-send--labelled" disabled={busy} onClick={send}>
            <Icon name="check" size={30} />
            {c.send}
          </button>
        ) : voice ? (
          <button
            key="morph"
            type="button"
            className="chatx-morph"
            data-mode={morphMic ? "mic" : "send"}
            aria-pressed={morphMic ? "false" : undefined}
            aria-label={morphMic ? c.mic : c.send}
            disabled={!morphMic && busy}
            onClick={morphMic ? startRec : send}
          >
            <Icon name="mic" size={34} className="chatx-morph__icon chatx-morph__icon--mic" />
            <Icon name="arrow-up" size={32} className="chatx-morph__icon chatx-morph__icon--send" />
          </button>
        ) : (
          <button key="morph" type="button" className="pw-send" aria-label={c.send} disabled={busy || !hasText} onClick={send}>
            <Icon name="arrow-up" size={30} />
          </button>
        )}
      </div>
    </div>
  );
}

/** m:ss since listening began; only this re-renders each second. */
function Elapsed({ running, label }: { running: boolean; label: string }) {
  const [s, setS] = useState(0);
  useEffect(() => {
    if (!running) return;
    const from = Date.now();
    const id = window.setInterval(() => setS(Math.floor((Date.now() - from) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, [running]);
  return (
    <span className="chatx-capsule__time" role="timer" aria-label={label}>
      {Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}
    </span>
  );
}
