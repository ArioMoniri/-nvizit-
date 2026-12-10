"use client";
import { useEffect, useRef, useState } from "react";
import { AnswerButton, Button, ChatBubble, NumberUnitField, ProgressHonest, QuestionStage, TextField, Typewriter, VoiceOrb } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import type { Question } from "@/lib/schemas";
import { fmtNumber, matchSpoken, parseDecimal, spokenNumber } from "@/lib/voiceMatch";
import { Dialog } from "@/components/Dialog";
import { useClip } from "@/hooks/useClip";
import { useStt } from "@/hooks/useStt";
import type { ScreenProps } from "@/booth/types";

type Submit = (value: unknown, label: string, skipped?: boolean) => void;

/** P5 Soru — one question per screen, conversational history above, honest progress below. */
export default function QuestionScreen(props: ScreenProps) {
  const { state, history } = props;
  const q = state.question;
  if (!q) return null;
  const minutes = state.time_left_s != null ? Math.max(1, Math.ceil(state.time_left_s / 60)) : null;
  return (
    <section className="pw-chat" aria-labelledby="q-text">
      {history.length > 0 ? (
        <div className="pw-chat__history" aria-label={tr.question.history} role="list">
          {history.slice(-3).map((t, i) => (
            <div role="listitem" key={`${t.item_id}-${i}`} className="pw-chat__turn">
              <ChatBubble role="assistant" className="pw-bubble--compact">
                {t.question}
              </ChatBubble>
              <ChatBubble role="patient" className="pw-bubble--compact">
                {t.answer}
              </ChatBubble>
            </div>
          ))}
        </div>
      ) : null}
      <QuestionStage stepKey={q.item_id}>
        <QuestionTurn key={q.item_id} {...props} q={q} />
      </QuestionStage>
      <ProgressHonest
        variant="bar"
        value={state.progress.fraction}
        resetKey={state.session_id}
        label={tr.question.progressLabel}
        valueText={tr.question.progress(state.progress.answered, state.progress.estimated_total)}
        caption={minutes != null ? tr.question.timeLeft(minutes) : undefined}
      />
    </section>
  );
}

function QuestionTurn({ sessionId, state, act, busy, mode, pushTurn, q }: ScreenProps & { q: Question }) {
  const clip = useClip();
  const stt = useStt(sessionId);
  const voice = mode === "voice";
  const clientTs = useRef<string | null>(null);
  const [tired, setTired] = useState(false);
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

  const submit: Submit = (value, label, skipped = false) => {
    clientTs.current ??= new Date().toISOString();
    const ts = clientTs.current;
    stt.stop();
    clip.stop();
    void act((api) => api.answer(sessionId, { item_id: q.item_id, value, mode, client_ts: ts, skipped })).then((ok) => {
      if (ok) pushTurn({ item_id: q.item_id, question: q.text_tr, answer: skipped ? tr.question.skipped : label });
    });
  };

  const spoken = stt.text;
  const suggestion = voice ? matchSpoken(q, spoken) : null;

  return (
    <div className="pw-turn">
      <ChatBubble role="assistant" className="pw-bubble--question">
        <h1 id="q-text" className="pw-question" tabIndex={-1}>
          {voice ? <Typewriter as="span" size="display" text={q.text_tr} /> : <span aria-live="polite">{q.text_tr}</span>}
        </h1>
        {q.help_tr ? <p className="pw-question__help">{q.help_tr}</p> : null}
        {q.clip_url ? (
          <Button variant="ghost" size="lg" onClick={() => (clip.playing ? clip.stop() : clip.play(q.clip_url ?? ""))}>
            {tr.question.listen}
          </Button>
        ) : null}
      </ChatBubble>

      {voice ? (
        <div className="pw-voicebar">
          <VoiceOrb
            size={72}
            showLabel={false}
            level={stt.level}
            state={clip.playing ? "speaking" : stt.status === "listening" ? "listening" : stt.status === "connecting" ? "thinking" : "idle"}
            labels={{ listening: tr.narrative.listening, idle: tr.question.voiceHint }}
          />
          <div className="pw-voicebar__text" aria-live="polite">
            {spoken ? (
              <>
                <span className="pw-meta">{tr.question.youSaid}</span>
                <Typewriter text={spoken} size="body" streaming={stt.status === "listening"} />
                {suggestion ? <span className="pw-voicebar__hint">{tr.question.heardMatch}</span> : null}
              </>
            ) : (
              <span className="pw-meta">{stt.status === "denied" ? tr.narrative.micDenied : tr.question.voiceHint}</span>
            )}
          </div>
        </div>
      ) : null}

      <Answers q={q} busy={busy} submit={submit} suggestion={suggestion} spoken={voice ? spoken : ""} />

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

function Answers({ q, busy, submit, suggestion, spoken }: { q: Question; busy: boolean; submit: Submit; suggestion: string | null; spoken: string }) {
  const unknownBtn = q.allow_unknown ? (
    <AnswerButton className="pw-answer--quiet" disabled={busy} data-suggested={suggestion === "unknown" || undefined} onClick={() => submit("unknown", tr.question.unknown)}>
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
            <AnswerButton key={o.v} disabled={busy} data-suggested={suggestion === o.v || undefined} onClick={() => submit(o.v, o.l)}>
              {o.l}
            </AnswerButton>
          ))}
          {unknownBtn}
          <AnswerButton className="pw-answer--quiet" disabled={busy} data-suggested={suggestion === "not_understood" || undefined} onClick={() => submit("not_understood", tr.question.notUnderstood)}>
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
              disabled={busy}
              data-suggested={suggestion === o.code || undefined}
              onClick={() => submit(q.kind === "scale" && q.options.length === 0 ? Number(o.code) : o.code, o.text_tr)}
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
  const [picked, setPicked] = useState<string[]>([]);
  const toggle = (c: string) => setPicked((p) => (p.includes(c) ? p.filter((x) => x !== c) : [...p, c]));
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
      <div className="pw-actions">
        <Button variant="primary" size="booth" disabled={picked.length === 0} loading={busy} onClick={() => submit(picked, labels.join(", "))}>
          {tr.question.done}
        </Button>
      </div>
    </div>
  );
}

function NumberAnswer({ q, busy, submit, spoken, unknownBtn }: { q: Question; busy: boolean; submit: Submit; spoken: string; unknownBtn: React.ReactNode }) {
  const [value, setValue] = useState<number | null>(null);
  const [confirming, setConfirming] = useState(false);
  const heard = spokenNumber(spoken);
  const [prevHeard, setPrevHeard] = useState<string | null>(null);
  if (heard !== prevHeard) {
    setPrevHeard(heard);
    if (heard) setValue(parseDecimal(heard));
  }
  const unit = q.unit?.text_tr ?? "";
  const valid = value != null && Number.isFinite(value);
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
      <NumberUnitField size="lg" label={tr.question.numberLabel} value={value} onChange={setValue} unit={unit} digits={3} />
      <div className="pw-answers pw-answers--2">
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
