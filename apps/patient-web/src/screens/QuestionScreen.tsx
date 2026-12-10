"use client";
import { useEffect, useRef, useState } from "react";
import { AnswerButton, Button, ChatBubble, NumberUnitField, QuestionStage, TextField, Typewriter } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import type { Question } from "@/lib/schemas";
import { fmtNumber, matchSpoken, parseDecimal, spokenNumber } from "@/lib/voiceMatch";
import { Dialog } from "@/components/Dialog";
import { useClip } from "@/hooks/useClip";
import { useStt } from "@/hooks/useStt";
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
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns.length]);
  return (
    <div ref={ref} className="pw-history" aria-label={tr.question.history} role="list">
      {turns.map((t, i) => (
        <div role="listitem" key={`${t.item_id}-${i}`} className="pw-history__turn">
          <ChatBubble role="assistant" className="pw-bubble--compact">
            {t.question}
          </ChatBubble>
          <ChatBubble role="patient" className="pw-bubble--compact pw-bubble--answer">
            <span className="pw-answer-chip">
              <CheckDraw size={20} tone="accent" />
              {t.answer}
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

function QuestionTurn({ sessionId, state, act, busy, mode, pushTurn, q, presence }: ScreenProps & { q: Question }) {
  const clip = useClip();
  const stt = useStt(sessionId);
  const voice = mode === "voice";
  const clientTs = useRef<string | null>(null);
  const [tired, setTired] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const clipStarted = useRef(false);
  const { play } = clip;
  const { start: sttStart } = stt;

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
  const caption = chosen ? tr.presence.answered : orb === "idle" ? (voice ? undefined : tr.presence.typedIdle) : undefined;
  usePublishPresence(presence, orb, orb === "speaking" ? clip.level : stt.level, caption);

  const submit: Submit = (value, label, skipped = false, choice) => {
    clientTs.current ??= new Date().toISOString();
    const ts = clientTs.current;
    stt.stop();
    clip.stop();
    setChosen(choice ?? "__submit");
    void act((api) => api.answer(sessionId, { item_id: q.item_id, value, mode, client_ts: ts, skipped })).then((ok) => {
      if (ok) pushTurn({ item_id: q.item_id, question: q.text_tr, answer: skipped ? tr.question.skipped : label });
      else setChosen(null);
    });
  };

  const spoken = stt.text;
  const suggestion = voice ? matchSpoken(q, spoken) : null;
  const wordCount = q.text_tr.split(/\s+/).filter(Boolean).length;

  return (
    <div className="pw-turn" data-answered={chosen ? "" : undefined}>
      <div className="pw-qcard">
        <p className="pw-dotlabel">{tr.question.meta}</p>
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
            {tr.question.listen}
          </Button>
        ) : null}
      </div>

      {voice ? (
        <div className="pw-voicebar" data-live={stt.status === "listening" || undefined}>
          <span className="pw-voicebar__dot" aria-hidden="true" />
          <div className="pw-voicebar__text">
            {spoken ? (
              <>
                <span className="pw-meta">{tr.question.youSaid}</span>
                <LiveTranscript finalText={stt.finalText} partial={stt.partial} live={stt.status === "listening"} size="body" />
                {suggestion ? <span className="pw-voicebar__hint">{tr.question.heardMatch}</span> : null}
              </>
            ) : (
              <span className="pw-meta" aria-live="polite">
                {stt.status === "denied" ? tr.narrative.micDenied : tr.question.voiceHint}
              </span>
            )}
          </div>
        </div>
      ) : null}

      <Answers q={q} busy={busy} submit={submit} suggestion={suggestion} spoken={voice ? spoken : ""} chosen={chosen} />

      <div className="pw-footer-actions">
        {q.allow_skip ? (
          <Button variant="ghost" size="lg" disabled={busy} onClick={() => submit(null, tr.question.skipped, true)}>
            {tr.common.skip}
          </Button>
        ) : null}
        {state.can_finish_early ? (
          <Button variant="secondary" size="lg" disabled={busy} onClick={() => setTired(true)}>
            {tr.common.tired}
          </Button>
        ) : null}
      </div>

      <Dialog open={tired} title={tr.common.tiredConfirmTitle} onClose={() => setTired(false)}>
        <p className="pw-lead">{tr.common.tiredConfirmBody}</p>
        <div className="pw-actions">
          <Button variant="secondary" size="lg" onClick={() => setTired(false)}>
            {tr.common.tiredConfirmNo}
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
            {tr.common.tiredConfirmYes}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function Answers({ q, busy, submit, suggestion, spoken, chosen }: { q: Question; busy: boolean; submit: Submit; suggestion: string | null; spoken: string; chosen: string | null }) {
  const pick = (c: string) => ({ selected: chosen === c, "data-dim": (chosen != null && chosen !== c) || undefined });
  const unknownBtn = q.allow_unknown ? (
    <AnswerButton className="pw-answer--quiet" {...pick("unknown")} disabled={busy} data-suggested={suggestion === "unknown" || undefined} onClick={() => submit("unknown", tr.question.unknown, false, "unknown")}>
      {tr.question.unknown}
    </AnswerButton>
  ) : null;

  switch (q.kind) {
    case "yes_no": {
      const opts = [
        { v: "yes", l: tr.question.yes },
        { v: "no", l: tr.question.no },
      ];
      return (
        <div className="pw-answers pw-answers--2" role="group" aria-labelledby="q-text">
          {opts.map((o) => (
            <AnswerButton key={o.v} {...pick(o.v)} disabled={busy} data-suggested={suggestion === o.v || undefined} onClick={() => submit(o.v, o.l, false, o.v)}>
              {o.l}
            </AnswerButton>
          ))}
          {unknownBtn}
          <AnswerButton className="pw-answer--quiet" {...pick("not_understood")} disabled={busy} data-suggested={suggestion === "not_understood" || undefined} onClick={() => submit("not_understood", tr.question.notUnderstood, false, "not_understood")}>
            {tr.question.notUnderstood}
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

/** Option codes that mean "none of these": exclusive with every other option. */
const NONE_CODES = new Set(["none"]);

/** Toggles `code`; picking "Hiçbiri" clears the others and picking any other option clears "Hiçbiri". */
export function toggleMulti(picked: string[], code: string): string[] {
  if (picked.includes(code)) return picked.filter((x) => x !== code);
  if (NONE_CODES.has(code)) return [code];
  return [...picked.filter((x) => !NONE_CODES.has(x)), code];
}

function MultiChoice({ q, busy, submit, unknownBtn }: { q: Question; busy: boolean; submit: Submit; unknownBtn: React.ReactNode }) {
  const [picked, setPicked] = useState<string[]>([]);
  const toggle = (c: string) => setPicked((p) => toggleMulti(p, c));
  const labels = q.options.filter((o) => picked.includes(o.code)).map((o) => o.text_tr);
  return (
    <div className="pw-stack">
      <p className="pw-meta">{tr.question.chooseAll}</p>
      <div className="pw-answers pw-answers--2" role="group" aria-labelledby="q-text">
        {q.options.map((o) => (
          <AnswerButton key={o.code} selected={picked.includes(o.code)} disabled={busy} onClick={() => toggle(o.code)}>
            {o.text_tr}
          </AnswerButton>
        ))}
        {unknownBtn}
      </div>
      <div className="pw-actions pw-actionbar">
        <Button variant="primary" size="booth" disabled={picked.length === 0} loading={busy} onClick={() => submit(picked, labels.join(", "))}>
          {tr.question.done}
        </Button>
      </div>
    </div>
  );
}

function NumberAnswer({ q, busy, submit, spoken, unknownBtn }: { q: Question; busy: boolean; submit: Submit; spoken: string; unknownBtn: React.ReactNode }) {
  const [value, setValue] = useState<number | null>(null);
  const [fieldValid, setFieldValid] = useState(true);
  const [confirming, setConfirming] = useState(false);
  const heard = spokenNumber(spoken);
  const [prevHeard, setPrevHeard] = useState<string | null>(null);
  if (heard !== prevHeard) {
    setPrevHeard(heard);
    if (heard) {
      setValue(parseDecimal(heard));
      setFieldValid(true);
    }
  }
  const unit = q.unit?.text_tr ?? "";
  const min = q.min ?? undefined;
  const max = q.max ?? undefined;
  const inRange = value != null && (min === undefined || value >= min) && (max === undefined || value <= max);
  const valid = fieldValid && value != null && Number.isFinite(value) && inRange;
  const shown = valid ? `${fmtNumber(value)}${unit ? `\u00a0${unit}` : ""}` : "";

  if (confirming && valid) {
    return (
      <div className="pw-confirm-card" role="group" aria-labelledby="num-confirm">
        <p className="pw-meta" id="num-confirm">
          {tr.question.confirmTitle}
        </p>
        <p className="pw-confirm-card__value">
          <span className="pw-nowrap">{shown}</span>
        </p>
        <div className="pw-answers pw-answers--2">
          <AnswerButton disabled={busy} onClick={() => submit(value, shown)}>
            {tr.question.confirmYes}
          </AnswerButton>
          <AnswerButton className="pw-answer--quiet" disabled={busy} onClick={() => setConfirming(false)}>
            {tr.question.confirmNo}
          </AnswerButton>
        </div>
      </div>
    );
  }
  return (
    <div className="pw-stack">
      <NumberUnitField size="lg" label={tr.question.numberLabel} value={value} onChange={setValue} onValidityChange={setFieldValid} unit={unit} digits={3} min={min} max={max} />
      <div className="pw-answers pw-answers--2 pw-actionbar">
        {unknownBtn}
        <Button variant="primary" size="booth" disabled={!valid || busy} onClick={() => setConfirming(true)}>
          {tr.common.continue}
        </Button>
      </div>
    </div>
  );
}

function FreeText({ busy, submit, spoken, unknownBtn }: { q: Question; busy: boolean; submit: Submit; spoken: string; unknownBtn: React.ReactNode }) {
  const [text, setText] = useState("");
  const [prevSpoken, setPrevSpoken] = useState("");
  if (spoken !== prevSpoken) {
    setPrevSpoken(spoken);
    if (spoken) setText(spoken);
  }
  return (
    <div className="pw-stack">
      <TextField multiline size="lg" label={tr.question.textLabel} rows={3} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="pw-answers pw-answers--2">
        {unknownBtn}
        <Button variant="primary" size="booth" disabled={!text.trim()} loading={busy} onClick={() => submit(text.trim(), text.trim())}>
          {tr.common.send}
        </Button>
      </div>
    </div>
  );
}
