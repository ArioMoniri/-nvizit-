"use client";
import { useEffect, useId, useRef, useState } from "react";
import { AnswerButton, Button, ChatBubble, NumberUnitField, QuestionStage, TextField, Typewriter } from "@onvizit/ui";
import { FieldShell } from "@onvizit/ui/components/TextField";
import { useI18n } from "@/i18n/context";
import type { Question } from "@/lib/schemas";
import { fmtNumber, matchSpoken, parseDecimal, spokenNumber, toggleMulti } from "@/lib/voiceMatch";
import { Dialog } from "@/components/Dialog";
import { useClip } from "@/hooks/useClip";
import { useStt } from "@/hooks/useStt";
import { uploadIntake } from "@/lib/intake";
import { CheckDraw } from "@/components/CheckDraw";
import { LiveTranscript } from "@/components/LiveTranscript";
import { usePublishPresence } from "@/components/presence";
import type { ScreenProps, Turn } from "@/booth/types";

type Submit = (value: unknown, label: string, skipped?: boolean, choice?: string) => void;

/** P5 Soru — one question at a time, the conversation so far above it, the assistant in the call bar. */
export default function QuestionScreen(props: ScreenProps) {
  const { state, history } = props;
  const q = state.question;
  if (!q) return null;
  return (
    <section className="pw-chat" aria-labelledby="q-text">
      {history.length > 0 ? <History turns={history} /> : null}
      <QuestionStage stepKey={q.item_id} className="pw-stage">
        <QuestionTurn key={q.item_id} {...props} q={q} />
      </QuestionStage>
    </section>
  );
}

/** Answered questions collapse into compact question → answer pairs; the list scrolls, newest at the bottom. */
function History({ turns }: { turns: Turn[] }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns.length]);
  return (
    <div ref={ref} className="pw-history" aria-label={t.question.history} role="list">
      {turns.map((turn, i) => (
        <div role="listitem" key={`${turn.item_id}-${i}`} className="pw-history__turn">
          <ChatBubble role="assistant" speaker={t.chat.assistant} className="pw-bubble--compact">
            {turn.question}
          </ChatBubble>
          <ChatBubble role="patient" speaker={t.chat.you} className="pw-bubble--compact pw-bubble--answer">
            <span className="pw-answer-chip">
              <CheckDraw size={20} tone="accent" />
              {turn.answer}
            </span>
          </ChatBubble>
        </div>
      ))}
    </div>
  );
}

/** Typewriter pace that ends with the clip: ms per word from the clip length, within calm bounds. */
function syncedInterval(duration: number | null, words: number): number {
  if (!duration || words === 0) return 240;
  return Math.min(420, Math.max(90, ((duration * 1000) / words) * 0.9));
}

function QuestionTurn({ sessionId, state, booth, act, busy, mode, voiceAllowed, pushTurn, q, presence }: ScreenProps & { q: Question }) {
  const { t, lang } = useI18n();
  const clip = useClip();
  const recordIntake = voiceAllowed && booth.features.research_enabled;
  const stt = useStt(sessionId, { record: recordIntake });
  const voice = mode === "voice";
  const clientTs = useRef<string | null>(null);
  const [tired, setTired] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const clipStarted = useRef(false);
  const { play } = clip;
  const { start: sttStart, stop: sttStop } = stt;
  const listening = stt.status === "listening" || stt.status === "connecting";

  // Switching to "Yazılı" ends listening at once.
  useEffect(() => {
    if (!voice && listening) sttStop();
  }, [voice, listening, sttStop]);

  // Voice mode: play the scripted clip, then listen for the answer.
  useEffect(() => {
    if (!voice) return;
    if (q.clip_url && !clipStarted.current) {
      clipStarted.current = true;
      play(q.clip_url);
      return;
    }
    if (!clip.playing) void sttStart();
  }, [voice, q.clip_url, clip.playing, play, sttStart]);

  const orb = clip.playing ? "speaking" : stt.status === "listening" ? "listening" : stt.status === "connecting" ? "thinking" : "idle";
  const caption = chosen ? t.presence.answered : orb === "idle" ? (voice ? undefined : t.presence.typedIdle) : undefined;
  usePublishPresence(presence, orb, orb === "speaking" ? clip.level : stt.level, caption);

  const submit: Submit = (value, label, skipped = false, choice) => {
    clientTs.current ??= new Date().toISOString();
    const ts = clientTs.current;
    const heard = stt.stop();
    // Upload the utterance only if the patient actually spoke (not for a silent tap/typed answer).
    if (voice && recordIntake && heard.text) void uploadIntake(sessionId, heard.audio);
    clip.stop();
    setChosen(choice ?? "__submit");
    void act((api) => api.answer(sessionId, { item_id: q.item_id, value, mode, client_ts: ts, skipped })).then((ok) => {
      if (ok) pushTurn({ item_id: q.item_id, question: q.text_tr, answer: skipped ? t.question.skipped : label });
      else setChosen(null);
    });
  };

  const spoken = stt.text;
  const suggestion = voice ? matchSpoken(q, spoken, t, lang) : null;
  const wordCount = q.text_tr.split(/\s+/).filter(Boolean).length;

  return (
    <div className="pw-turn" data-answered={chosen ? "" : undefined}>
      <div className="pw-qcard glass-thick">
        <p className="pw-dotlabel">{t.question.meta}</p>
        <h1 id="q-text" className="pw-question" tabIndex={-1}>
          {voice ? (
            <Typewriter
              as="span"
              size="display"
              text={q.text_tr}
              wordIntervalMs={syncedInterval(clip.duration, wordCount)}
              spokenIndex={clip.playing ? Math.min(wordCount - 1, Math.floor(clip.progress * wordCount)) : undefined}
            />
          ) : (
            <span className="pw-question__text" aria-live="polite">
              {q.text_tr}
            </span>
          )}
        </h1>
        {q.help_tr ? <p className="pw-question__help">{q.help_tr}</p> : null}
        {q.clip_url ? (
          <Button variant="ghost" size="lg" onClick={() => (clip.playing ? clip.stop() : clip.play(q.clip_url ?? ""))}>
            {t.question.listen}
          </Button>
        ) : null}
      </div>

      {voice ? (
        <div className="pw-voicebar glass" data-live={stt.status === "listening" || undefined}>
          <span className="pw-voicebar__dot" aria-hidden="true" />
          <div className="pw-voicebar__text">
            {spoken ? (
              <>
                <span className="pw-meta">{t.question.youSaid}</span>
                <LiveTranscript finalText={stt.finalText} partial={stt.partial} live={stt.status === "listening"} size="body" />
                {suggestion ? <span className="pw-voicebar__hint">{t.question.heardMatch}</span> : null}
              </>
            ) : (
              <span className="pw-meta" aria-live="polite">
                {stt.status === "denied" ? t.narrative.micDenied : stt.status === "error" ? t.narrative.sttFailed : t.question.voiceHint}
              </span>
            )}
          </div>
        </div>
      ) : null}

      <Answers q={q} busy={busy} submit={submit} suggestion={suggestion} spoken={voice ? spoken : ""} chosen={chosen} />

      <div className="pw-footer-actions">
        {q.allow_skip ? (
          <Button variant="ghost" size="lg" disabled={busy} onClick={() => submit(null, t.question.skipped, true)}>
            {t.common.skip}
          </Button>
        ) : null}
        {state.can_finish_early ? (
          <Button variant="secondary" size="lg" className="glass-pill glass-interactive" disabled={busy} onClick={() => setTired(true)}>
            {t.common.tired}
          </Button>
        ) : null}
      </div>

      <Dialog open={tired} title={t.common.tiredConfirmTitle} onClose={() => setTired(false)}>
        <p className="pw-lead">{t.common.tiredConfirmBody}</p>
        <div className="pw-actions">
          <Button variant="secondary" size="lg" onClick={() => setTired(false)}>
            {t.common.tiredConfirmNo}
          </Button>
          <Button
            variant="primary"
            size="lg"
            loading={busy}
            onClick={() => {
              setTired(false);
              stt.stop();
              clip.stop();
              void act((api) => api.finishEarly(sessionId, "tired"));
            }}
          >
            {t.common.tiredConfirmYes}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function Answers({ q, busy, submit, suggestion, spoken, chosen }: { q: Question; busy: boolean; submit: Submit; suggestion: string | null; spoken: string; chosen: string | null }) {
  const { t } = useI18n();
  const pick = (c: string) => ({ selected: chosen === c, "data-dim": (chosen != null && chosen !== c) || undefined });
  const unknownBtn = q.allow_unknown ? (
    <AnswerButton className="pw-answer--quiet" {...pick("unknown")} disabled={busy} data-suggested={suggestion === "unknown" || undefined} onClick={() => submit("unknown", t.question.unknown, false, "unknown")}>
      {t.question.unknown}
    </AnswerButton>
  ) : null;

  switch (q.kind) {
    case "yes_no": {
      const opts = [
        { v: "yes", l: t.question.yes },
        { v: "no", l: t.question.no },
      ];
      return (
        <div className="pw-answers pw-answers--2" role="group" aria-labelledby="q-text">
          {opts.map((o) => (
            <AnswerButton key={o.v} {...pick(o.v)} disabled={busy} data-suggested={suggestion === o.v || undefined} onClick={() => submit(o.v, o.l, false, o.v)}>
              {o.l}
            </AnswerButton>
          ))}
          {unknownBtn}
          <AnswerButton className="pw-answer--quiet" {...pick("not_understood")} disabled={busy} data-suggested={suggestion === "not_understood" || undefined} onClick={() => submit("not_understood", t.question.notUnderstood, false, "not_understood")}>
            {t.question.notUnderstood}
          </AnswerButton>
        </div>
      );
    }
    case "single_choice":
    case "scale": {
      const options =
        q.options.length > 0 ? q.options : Array.from({ length: 11 }, (_, i) => ({ code: String(i), text_tr: String(i) }));
      return (
        <div className={q.kind === "scale" && q.options.length === 0 ? "pw-answers pw-answers--scale" : "pw-answers pw-answers--2"} role="group" aria-labelledby="q-text">
          {options.map((o) => (
            <AnswerButton
              key={o.code}
              {...pick(o.code)}
              disabled={busy}
              data-suggested={suggestion === o.code || undefined}
              onClick={() => submit(q.kind === "scale" && q.options.length === 0 ? Number(o.code) : o.code, o.text_tr, false, o.code)}
            >
              {o.text_tr}
            </AnswerButton>
          ))}
          {unknownBtn}
        </div>
      );
    }
    case "multi_choice":
      return <MultiChoice q={q} busy={busy} submit={submit} unknownBtn={unknownBtn} />;
    case "number":
      return <NumberAnswer key={q.item_id} q={q} busy={busy} submit={submit} spoken={spoken} unknownBtn={unknownBtn} />;
    case "free_text":
      return <FreeText q={q} busy={busy} submit={submit} spoken={spoken} unknownBtn={unknownBtn} />;
  }
}

function MultiChoice({ q, busy, submit, unknownBtn }: { q: Question; busy: boolean; submit: Submit; unknownBtn: React.ReactNode }) {
  const { t } = useI18n();
  const [picked, setPicked] = useState<string[]>([]);
  const toggle = (c: string) => setPicked((p) => toggleMulti(p, c));
  const labels = q.options.filter((o) => picked.includes(o.code)).map((o) => o.text_tr);
  return (
    <div className="pw-stack">
      <p className="pw-meta">{t.question.chooseAll}</p>
      <div className="pw-answers pw-answers--2" role="group" aria-labelledby="q-text">
        {q.options.map((o) => (
          <AnswerButton key={o.code} selected={picked.includes(o.code)} disabled={busy} onClick={() => toggle(o.code)}>
            {o.text_tr}
          </AnswerButton>
        ))}
        {unknownBtn}
      </div>
      <div className="pw-actions pw-actionbar glass-pill">
        <Button variant="primary" size="booth" disabled={picked.length === 0} loading={busy} onClick={() => submit(picked, labels.join(", "))}>
          {t.question.done}
        </Button>
      </div>
    </div>
  );
}

function NumberAnswer({ q, busy, submit, spoken, unknownBtn }: { q: Question; busy: boolean; submit: Submit; spoken: string; unknownBtn: React.ReactNode }) {
  const { t, lang } = useI18n();
  const [value, setValue] = useState<number | null>(null);
  const [fieldValid, setFieldValid] = useState(true);
  const [confirming, setConfirming] = useState(false);
  const heard = spokenNumber(spoken);
  const [prevHeard, setPrevHeard] = useState<string | null>(null);
  if (heard !== prevHeard) {
    setPrevHeard(heard);
    if (heard) {
      setValue(parseDecimal(heard, lang));
      setFieldValid(true);
    }
  }
  const unit = q.unit?.text_tr ?? "";
  const min = q.min ?? undefined;
  const max = q.max ?? undefined;
  const inRange = value != null && (min === undefined || value >= min) && (max === undefined || value <= max);
  const valid = fieldValid && value != null && Number.isFinite(value) && inRange;
  const shown = valid ? `${fmtNumber(value, lang)}${unit ? `\u00a0${unit}` : ""}` : "";

  if (confirming && valid) {
    return (
      <div className="pw-confirm-card glass-thick" role="group" aria-labelledby="num-confirm">
        <p className="pw-meta" id="num-confirm">
          {t.question.confirmTitle}
        </p>
        <p className="pw-confirm-card__value">
          <span className="pw-nowrap">{shown}</span>
        </p>
        <div className="pw-answers pw-answers--2">
          <AnswerButton disabled={busy} onClick={() => submit(value, shown)}>
            {t.question.confirmYes}
          </AnswerButton>
          <AnswerButton className="pw-answer--quiet" disabled={busy} onClick={() => setConfirming(false)}>
            {t.question.confirmNo}
          </AnswerButton>
        </div>
      </div>
    );
  }
  return (
    <div className="pw-stack">
      {lang === "tr" ? (
        <NumberUnitField size="lg" label={t.question.numberLabel} value={value} onChange={setValue} onValidityChange={setFieldValid} unit={unit} digits={3} min={min} max={max} />
      ) : (
        <PlainNumberField label={t.question.numberLabel} error={t.question.numberInvalid} unit={unit} value={value} onChange={setValue} onValidityChange={setFieldValid} />
      )}
      <div className="pw-answers pw-answers--2 pw-actionbar glass-pill">
        {unknownBtn}
        <Button variant="primary" size="booth" disabled={!valid || busy} onClick={() => setConfirming(true)}>
          {t.common.continue}
        </Button>
      </div>
    </div>
  );
}

function FreeText({ busy, submit, spoken, unknownBtn }: { q: Question; busy: boolean; submit: Submit; spoken: string; unknownBtn: React.ReactNode }) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [prevSpoken, setPrevSpoken] = useState("");
  if (spoken !== prevSpoken) {
    setPrevSpoken(spoken);
    if (spoken) setText(spoken);
  }
  return (
    <div className="pw-stack">
      <TextField multiline size="lg" label={t.question.textLabel} rows={3} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="pw-answers pw-answers--2">
        {unknownBtn}
        <Button variant="primary" size="booth" disabled={!text.trim()} loading={busy} onClick={() => submit(text.trim(), text.trim())}>
          {t.common.send}
        </Button>
      </div>
    </div>
  );
}

/**
 * Number entry for non-Turkish sessions: "37.5" and "37,5" both mean 37.5 (NumberUnitField reads tr-TR
 * only, where "37.5" is ambiguous, and its messages are Turkish). Range checks stay with the caller.
 */
function PlainNumberField({
  label,
  error,
  unit,
  value,
  onChange,
  onValidityChange,
}: {
  label: string;
  error: string;
  unit: string;
  value: number | null;
  onChange: (v: number | null) => void;
  onValidityChange: (valid: boolean) => void;
}) {
  const { lang } = useI18n();
  const id = useId();
  const [text, setText] = useState(() => (value == null ? "" : fmtNumber(value, lang)));
  const [prev, setPrev] = useState(value);
  if (value !== prev) {
    setPrev(value);
    // A spoken number arrived: show it, unless the text already reads as that value.
    if (value != null && parseDecimal(text, lang) !== value) setText(fmtNumber(value, lang));
  }
  const invalid = text.trim() !== "" && parseDecimal(text, lang) == null;
  return (
    <FieldShell id={id} label={label} error={invalid ? error : undefined} size="lg">
      <div className="ov-numunit">
        <input
          id={id}
          className="ov-field__control ov-numunit__input"
          inputMode="decimal"
          autoComplete="off"
          dir="ltr"
          value={text}
          aria-invalid={invalid || undefined}
          aria-describedby={[invalid ? `${id}-err` : null, `${id}-unit`].filter(Boolean).join(" ")}
          onChange={(e) => {
            const raw = e.target.value;
            const n = parseDecimal(raw, lang);
            setText(raw);
            setPrev(n);
            onChange(n);
            onValidityChange(raw.trim() === "" || n != null);
          }}
        />
        <span id={`${id}-unit`} className="ov-numunit__unit" style={{ whiteSpace: "nowrap" }}>
          {unit}
        </span>
      </div>
    </FieldShell>
  );
}
