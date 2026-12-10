"use client";
import { Children, isValidElement, useCallback, useEffect, useId, useMemo, useReducer, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Button, ChatBubble, Icon, usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import { uploadIntake } from "@/lib/intake";
import { isRedFlag, type Department, type Mode, type Question } from "@/lib/schemas";
import { norm } from "@/lib/voiceMatch";
import { Shell } from "@/components/Shell";
import { Dialog } from "@/components/Dialog";
import { CheckDraw } from "@/components/CheckDraw";
import type { ScreenProps } from "@/booth/types";
import { candidateOf, exampleChips, isStepper, isZeroToTen, localCandidates, readNumber, replyYesNo, valueLabel, type Chip } from "./answer";
import { readDate } from "./spoken";
import { DatePick, OnsetStrip, ScaleRow, Stepper, YesNoCells, isOnset } from "./widgets";
import { chatReducer, deptName, factsReady, initialChat, type Candidate, type Copy, type Msg, type Pending, type Phrases } from "./model";
import { Composer, type ComposerHandle, type Outgoing } from "./Composer";
import { askParts, splitTurn } from "./turns";
import { ChatProgress, SpeakerToggle } from "./ChatHeader";
import { StaffCall } from "@/components/StaffCall";
import { useSpeech } from "./useSpeech";
import { chatTiming } from "./timing";

/** Errors that mean "this api has no interpret endpoint (yet)": read the answer locally instead. */
const offline = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 405 || e.status === 501 || e.code === "network" || e.status >= 500);

/**
 * The conversation page (department → narrative → facts → questions): assistant bubbles on the start side,
 * the patient's on the end side, the answers in a tray inside the question's own card, one composer.
 * Every answer is read back and only a confirmed one is submitted. The server still decides what comes next.
 */
export default function ChatScreen({
  sessionId,
  state,
  booth,
  act,
  busy,
  voiceAllowed,
  presence,
  phrases,
  children,
}: ScreenProps & { phrases: Phrases | null; children?: ReactNode }) {
  const { t, lang } = useI18n();
  const reduced = usePrefersReducedMotion();
  const [chat, dispatch] = useReducer(chatReducer, initialChat);
  const [speakerOn, setSpeakerOn] = useState(voiceAllowed);
  const [recording, setRecording] = useState(false);
  const [tired, setTired] = useState(false);
  const speech = useSpeech(speakerOn, lang, recording);
  const recordIntake = voiceAllowed && booth.features.research_enabled;
  const composer = useRef<ComposerHandle>(null);

  const copy = useMemo<Copy | null>(
    () => (phrases ? { t, p: phrases, lang, departments: booth.departments, voice: voiceAllowed } : null),
    [t, phrases, lang, booth.departments, voiceAllowed],
  );
  const copyRef = useRef(copy);
  useEffect(() => {
    copyRef.current = copy;
  });

  // Every server state is a turn of the conversation (once the phrases are known).
  useEffect(() => {
    if (copy) dispatch({ type: "server", state, copy });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a new state, not new copy, makes a turn
  }, [state, copy === null]);

  // The assistant "types" each queued bubble for a moment, then shows it.
  useEffect(() => {
    if (chat.queue.length === 0) return;
    const id = window.setTimeout(() => dispatch({ type: "reveal" }), reduced ? chatTiming.reducedTypingMs : chatTiming.typingMs);
    return () => window.clearTimeout(id);
  }, [chat.queue, reduced]);

  // ... and says it, when the sound is on.
  const spoken = useRef(0);
  const { say } = speech;
  useEffect(() => {
    for (const m of chat.msgs) {
      if (m.id <= spoken.current) continue;
      spoken.current = m.id;
      if (m.from === "assistant") say(spokenOf(m));
    }
  }, [chat.msgs, say]);

  // All narrative facts answered: post the decisions together, once.
  const postedFacts = useRef<string | null>(null);
  useEffect(() => {
    if (!factsReady(chat) || !chat.facts || postedFacts.current === chat.key) return;
    postedFacts.current = chat.key;
    const decisions = chat.facts.decisions;
    void act((a) => a.confirmations(sessionId, decisions));
  }, [chat, act, sessionId]);

  // Newest message in view.
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end", behavior: reduced ? "auto" : "smooth" });
  }, [chat.msgs.length, chat.queue.length, chat.ask, chat.waiting, reduced]);

  // The first time the patient speaks, the session is a voice session (read-back aloud later).
  const modeSent = useRef(false);
  const onRecording = useCallback(
    (on: boolean) => {
      setRecording(on);
      if (on && voiceAllowed && state.mode !== "voice" && !modeSent.current) {
        modeSent.current = true;
        void api.mode(sessionId, "voice").catch(() => undefined);
      }
    },
    [voiceAllowed, state.mode, sessionId],
  );

  // One client_ts per item, so a retried answer stays idempotent (a Map that lives as long as the page).
  const [timestamps] = useState(() => new Map<string, string>());
  const submit = async (q: Question, value: unknown, label: string, mode: Mode, skipped = false, said?: string) => {
    if (chat.fixing && chat.fixing.q.item_id === q.item_id && !skipped) {
      await correct(q, value, label, mode, said);
      return;
    }
    const ts = timestamps.get(q.item_id) ?? new Date().toISOString();
    timestamps.set(q.item_id, ts);
    dispatch({ type: "wait" });
    const ok = await act((a) => a.answer(sessionId, { item_id: q.item_id, value, mode, client_ts: ts, skipped }));
    dispatch(ok ? { type: "noted", label: skipped ? null : label, q } : { type: "settled" });
  };

  /**
   * A corrected answer ("Düzelt" on a fact card): `PUT /answers/{item_id}`, then the returned state decides
   * (it may be RED: a correction can raise RED, never clear it). An api without corrections (404/405)
   * leaves the fix for the summary.
   */
  const correct = async (q: Question, value: unknown, label: string, mode: Mode, said?: string) => {
    if (!copy) return;
    const ts = new Date().toISOString();
    dispatch({ type: "fixSent", label, said });
    let unavailable = false;
    const ok = await act(async (a) => {
      try {
        return await a.correctAnswer(sessionId, q.item_id, { value, mode, client_ts: ts });
      } catch (e) {
        if (e instanceof ApiError && (e.status === 404 || e.status === 405)) {
          unavailable = true;
          return state;
        }
        throw e;
      }
    });
    if (unavailable) dispatch({ type: "fixUnavailable", copy });
    else if (!ok) dispatch({ type: "settled" });
  };

  /** A tapped example: red-flag items are always read back first; others are the patient's explicit answer. */
  /** Read back before sending: red-flag items, and every correction of an earlier answer. */
  const mustConfirm = (q: Question) => isRedFlag(q) || chat.fixing?.q.item_id === q.item_id;
  const pick = (q: Question, value: unknown, label: string) => {
    if (!copy) return;
    if (mustConfirm(q)) dispatch({ type: "confirm", q, answer: { value, label, mode: "typed" }, copy, choice: true });
    else void submit(q, value, label, "typed");
  };

  /** The patient's own words for a question: read, then read back. Never submitted unconfirmed. */
  const interpret = async (q: Question, text: string, mode: Mode) => {
    if (!copy) return;
    if (q.kind === "free_text") {
      if (mustConfirm(q)) dispatch({ type: "confirm", q, answer: { value: text, label: text, mode, quote: text }, copy, choice: false });
      else void submit(q, text, text, mode);
      return;
    }
    if (q.kind === "date") {
      const iso = readDate(text, lang);
      if (iso) {
        dispatch({ type: "confirm", q, answer: { value: iso, label: valueLabel(q, iso, t, lang), mode, quote: text }, copy, choice: false });
        return;
      }
    }
    if (q.kind === "number" || isZeroToTen(q)) {
      const n = readNumber(isZeroToTen(q) ? { ...q, min: 0, max: 10 } : q, text, lang);
      if (n && !n.inRange && q.min != null && q.max != null) {
        dispatch({ type: "clarify", q, copy, text: t.chat.numberRange(valueLabel(q, q.min, t, lang), valueLabel(q, q.max, t, lang)) });
        return;
      }
      if (n?.inRange) {
        dispatch({ type: "confirm", q, answer: { value: n.value, label: valueLabel(q, n.value, t, lang), mode, quote: text }, copy, choice: false });
        return;
      }
    }
    let found: Candidate[];
    if (q.item_id !== state.question?.item_id) {
      // A correction of an earlier answer: interpret serves the current question only (409
      // question_mismatch), so the words are read locally, and read back all the same.
      found = localCandidates(q, text, t, lang);
    } else {
      dispatch({ type: "wait" });
      try {
        found = (await api.interpret(sessionId, q.item_id, text)).candidates.map(candidateOf);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          dispatch({ type: "settled" });
          return;
        }
        found = offline(e) || (e instanceof ApiError && e.code === "question_mismatch") ? localCandidates(q, text, t, lang) : [];
      }
    }
    if (found.length === 0) dispatch({ type: "clarify", q, copy });
    else if (q.kind === "multi_choice")
      dispatch({ type: "confirm", q, answer: { value: found.map((c) => c.value), label: found.map((c) => c.label).join(", "), mode, quote: text }, copy, choice: false });
    else if (found.length === 1) dispatch({ type: "confirm", q, answer: { ...found[0]!, mode, quote: text }, copy, choice: false });
    else dispatch({ type: "choose", q, candidates: found, copy });
  };

  const chooseDept = (d: Department) => {
    dispatch({ type: "wait" });
    void act((a) => a.department(sessionId, d.code)).then((ok) => dispatch(ok ? { type: "noted", label: null } : { type: "settled" }));
  };

  const booked = state.booked_department ?? state.department;
  const others = booth.departments.filter((d) => d.code !== booked?.code);

  const onSend = (m: Outgoing) => {
    const a = chat.ask;
    if (!copy) return;
    const yn = replyYesNo(m.text, t, lang);
    // A yes/no to a read-back is a reply; other words are a new answer.
    dispatch({ type: "patient", text: m.text, via: m.via, reply: a?.kind === "confirm" && yn !== null });
    const mode: Mode = m.via === "typed" ? "typed" : "voice";
    if (recordIntake && m.via !== "typed" && (state.screen === "narrative" || state.screen === "question" || state.screen === "confirm"))
      for (const audio of m.audio) void uploadIntake(sessionId, audio);
    if (!a) return;
    switch (a.kind) {
      case "department": {
        const said = norm(m.text, lang);
        const named = booth.departments.filter((d) => said.includes(norm(deptName(d, lang), lang)));
        if (named.length === 1) chooseDept(named[0]!);
        else if (!a.choosing && booked && yn === "yes") chooseDept(booked);
        else if (!a.choosing && yn === "no" && others.length > 0) dispatch({ type: "deptChoose", copy });
        else dispatch({ type: "deptPick", copy });
        return;
      }
      case "narrative": {
        dispatch({ type: "wait" });
        const voice = m.via !== "typed" && !!m.sttRunId;
        void act((api) => api.narrative(sessionId, { text: m.text, source: voice ? "voice" : "typed", stt_run_id: voice ? m.sttRunId : null })).then((ok) =>
          dispatch(ok ? { type: "noted", label: null } : { type: "settled" }),
        );
        return;
      }
      case "fact":
        if (yn === "yes") dispatch({ type: "factDecide", decision: "confirm", copy });
        else if (yn === "no") dispatch({ type: "factFix", copy });
        else dispatch({ type: "factFixText", text: m.text, copy });
        return;
      case "factFix":
        dispatch({ type: "factFixText", text: m.text, copy });
        return;
      case "factFixConfirm":
        if (yn === "yes") dispatch({ type: "factFixed", copy });
        else if (yn === "no") dispatch({ type: "factFix", copy });
        else dispatch({ type: "factFixText", text: m.text, copy });
        return;
      case "confirm":
        if (yn === "yes") void submit(a.q, a.answer.value, a.answer.label, a.answer.mode, false, a.answer.quote);
        else if (yn === "no") dispatch({ type: "retry", q: a.q, copy });
        else void interpret(a.q, m.text, mode);
        return;
      case "question":
      case "choose":
        void interpret(a.q, m.text, mode);
        return;
    }
  };

  const chips = !copy || chat.waiting || chat.queue.length > 0 || !chat.ask ? null : renderChips();

  function renderChips(): ReactNode {
    const a = chat.ask;
    if (!a || !copy) return null;
    const c = t.chat;
    const reply = a.kind === "confirm" || a.kind === "choose";
    const tap = (label: string, run: () => void) => () => {
      // A tapped answer replaces whatever was being said (WHOOP-style: chips stay usable mid-recording).
      composer.current?.cancelRecording();
      dispatch({ type: "patient", text: label, via: "chip", reply });
      run();
    };
    switch (a.kind) {
      case "department":
        if (!a.choosing && booked)
          return (
            <ChipGroup label={c.deptBooked(deptName(booked, lang))}>
              <ChipButton onClick={tap(c.deptYes, () => chooseDept(booked))}>{c.deptYes}</ChipButton>
              {others.length > 0 ? <ChipButton quiet onClick={tap(c.deptOther, () => dispatch({ type: "deptChoose", copy }))}>{c.deptOther}</ChipButton> : null}
            </ChipGroup>
          );
        return (
          <ChipGroup label={c.deptChoose}>
            {(booked ? [booked, ...others] : others).map((d) => (
              <ChipButton key={d.code} onClick={tap(deptName(d, lang), () => chooseDept(d))}>
                {deptName(d, lang)}
              </ChipButton>
            ))}
          </ChipGroup>
        );
      case "fact":
        return (
          <ChipGroup label={c.factCheck(a.fact.label_tr, a.fact.value_tr)}>
            <ChipButton onClick={tap(c.factYes, () => dispatch({ type: "factDecide", decision: "confirm", copy }))}>{c.factYes}</ChipButton>
            <ChipButton onClick={tap(c.factFix, () => dispatch({ type: "factFix", copy }))}>{c.factFix}</ChipButton>
            <ChipButton quiet onClick={tap(c.factNotSaid, () => dispatch({ type: "factDecide", decision: "reject", copy }))}>{c.factNotSaid}</ChipButton>
          </ChipGroup>
        );
      case "factFixConfirm":
        return (
          <ChipGroup label={c.factFixConfirm(a.text)}>
            <ChipButton onClick={tap(c.confirmYes, () => dispatch({ type: "factFixed", copy }))}>{c.confirmYes}</ChipButton>
            <ChipButton quiet onClick={tap(c.confirmNo, () => dispatch({ type: "factFix", copy }))}>{c.confirmNo}</ChipButton>
          </ChipGroup>
        );
      case "confirm":
        return (
          <ConfirmCard
            answer={a.answer}
            onYes={tap(c.confirmYes, () => void submit(a.q, a.answer.value, a.answer.label, a.answer.mode, false, a.answer.quote))}
            onFix={tap(c.fix, () => dispatch({ type: "retry", q: a.q, copy }))}
          />
        );
      case "choose":
        return (
          <ChipGroup label={c.choose}>
            {a.candidates.map((cand, i) => (
              <ChipButton key={i} onClick={tap(cand.label, () => pick(a.q, cand.value, cand.label))}>
                {cand.label}
              </ChipButton>
            ))}
            <ChipButton quiet onClick={tap(c.confirmNo, () => dispatch({ type: "retry", q: a.q, copy }))}>{c.confirmNo}</ChipButton>
          </ChipGroup>
        );
      case "question":
        return <QuestionChips ask={a} fixing={chat.fixing?.q.item_id === a.q.item_id} onCancel={tap(c.fixCancel, () => dispatch({ type: "fixCancel", copy }))} onPick={(ch) => tap(ch.label, () => (ch.value === undefined ? void interpret(a.q, ch.label, "typed") : pick(a.q, ch.value, ch.label)))()} onSkip={tap(c.skip, () => void submit(a.q, null, c.skip, "typed", true))} onToggle={(code) => dispatch({ type: "toggle", code })} onMore={() => dispatch({ type: "more" })} onDone={(labels) => tap(labels, () => (mustConfirm(a.q) ? pick(a.q, a.picked, labels) : void submit(a.q, a.picked, labels, "typed")))()} onOther={() => composer.current?.focus()} />;
      default:
        return null;
    }
  }

  const typing = !copy || chat.queue.length > 0 || chat.waiting;
  const lastSaid = [...chat.msgs].reverse().find((m) => m.from === "assistant");
  // The answers sit inside the card that asks (one target); a separate row only if the last word was the patient's.
  const lastMsg = chat.msgs.at(-1);
  const attach = chips && lastMsg?.from === "assistant" ? lastMsg.id : null;

  return (
    <Shell
      layout="chat"
      textToggle
      center={<ChatProgress state={state} />}
      right={
        <>
          <SpeakerToggle on={speakerOn} onChange={setSpeakerOn} speaking={speech.speaking != null} onStop={speech.stop} />
          <StaffCall sessionId={sessionId} called={state.staff_call} />
          {state.can_finish_early ? (
            <button type="button" className="pw-textsize glass-pill glass-interactive" disabled={busy} onClick={() => setTired(true)}>
              {t.common.tired}
            </button>
          ) : null}
        </>
      }
    >
      <section className="pw-chat" aria-label={t.chat.log}>
        <div className="pw-chat__log">
          <ol className="pw-chat__msgs">
            {chat.msgs.map((m) => (
              <li key={m.id} className={`pw-chat__item pw-chat__item--${m.from}`}>
                <Bubble
                  m={m}
                  speaking={speech.speaking === m.id}
                  onReplay={(item) => speech.replay(item)}
                  onFix={copy && m.from === "patient" && m.card && !m.card.fix ? () => dispatch({ type: "reopen", id: m.id, copy }) : undefined}
                  fixBlocked={chat.waiting || !!chat.fixing}
                  fixing={chat.fixing?.id === m.id}
                  answers={m.id === attach ? chips : undefined}
                />
              </li>
            ))}
            {typing ? (
              <li className="pw-chat__item pw-chat__item--assistant">
                <ChatBubble role="assistant" speaker={t.chat.assistant} className="chatx-thinking-bubble">
                  {/* Shimmer text, not dots: readable at AA contrast on every frame. */}
                  <span className="chatx-thinking" role="status" aria-label={t.chat.typing}>
                    {t.chat.typing}
                  </span>
                </ChatBubble>
              </li>
            ) : null}
            {chips && attach === null ? <li className="pw-chat__item pw-chat__item--chips">{chips}</li> : null}
          </ol>
          <div ref={end} className="pw-chat__end" />
        </div>
        {/* Only new assistant bubbles are announced; the patient's own words are not read back to them. */}
        <div className="pw-sr-only" aria-live="polite">
          {lastSaid ? lastSaid.text : ""}
        </div>
        <Composer
          sessionId={sessionId}
          voice={voiceAllowed}
          record={recordIntake}
          busy={busy || chat.waiting}
          speaking={speech.speaking != null}
          presence={presence}
          onSend={onSend}
          onRecording={onRecording}
          handle={composer}
        />
      </section>
      {children}
      <Dialog open={tired} title={t.common.tiredConfirmTitle} onClose={() => setTired(false)}>
        <p className="pw-lead">{t.common.tiredConfirmBody}</p>
        <div className="ov-btnpair">
          <Button variant="quiet" size="lg" onClick={() => setTired(false)}>
            {t.common.tiredConfirmNo}
          </Button>
          <Button
            variant="primary"
            size="lg"
            loading={busy}
            onClick={() => {
              setTired(false);
              if (phrases) dispatch({ type: "say", text: phrases.fatigue_ok });
              void act((a) => a.finishEarly(sessionId, "tired"));
            }}
          >
            {t.common.tiredConfirmYes}
          </Button>
        </div>
      </Dialog>
    </Shell>
  );
}

/** What a bubble says aloud: the text, plus its spoken examples (a stored clip covers only the text). */
function spokenOf(m: Extract<Msg, { from: "assistant" }>) {
  return m.clip ? { id: m.id, text: m.text, clip: m.clip } : { id: m.id, text: m.sub ? `${m.text} ${m.sub}` : m.text, clip: null };
}

/** Help ids are distinct from bubble ids so "Bu ne demek?" shows as its own speaking state. */
const HELP_ID = 1_000_000;

function Bubble({
  m,
  speaking,
  onReplay,
  onFix,
  fixBlocked,
  fixing,
  answers,
}: {
  m: Msg;
  speaking: boolean;
  onReplay: (item: { id: number; text: string; clip: string | null }) => void;
  onFix?: () => void;
  fixBlocked?: boolean;
  fixing?: boolean;
  /** The answer tray for this (last) question: rendered inside the card, under a hairline. */
  answers?: ReactNode;
}) {
  const { t } = useI18n();
  const [help, setHelp] = useState(false);
  if (m.from === "assistant") {
    // A long turn reads as a few short bubbles; tools, examples and help sit on the last one.
    const parts = splitTurn(m.text);
    const ids = parts.map((_, i) => `msg-${m.id}-${i}`);
    const cls = (last: boolean) =>
      [m.question && last ? "pw-bubble pw-bubble--question" : "pw-bubble", parts.length > 1 ? "chatx-part" : "", last && answers ? "pw-bubble--answers" : ""].filter(Boolean).join(" ");
    return (
      <>
        {parts.slice(0, -1).map((p, i) => (
          <ChatBubble key={i} role="assistant" speaker={t.chat.assistant} className={cls(false)}>
            <AskText text={p} id={ids[i]!} />
          </ChatBubble>
        ))}
        <ChatBubble role="assistant" speaker={t.chat.assistant} className={cls(true)}>
          <AskText text={parts.at(-1)!} id={ids.at(-1)!} />
          {m.sub ? <span className="pw-bubble__sub">{m.sub}</span> : null}
          {help && m.help ? <span className="pw-bubble__help">{m.help}</span> : null}
          {m.why ? (
            <details className="chatx-why">
              <summary className="chatx-why__summary">
                <Icon name="info" size={20} />
                {t.chatx.whyAsk}
              </summary>
              <span className="chatx-why__body">{m.why}</span>
            </details>
          ) : null}
          <span className="pw-bubble__tools">
            <button
              type="button"
              className="pw-bubble__tool pw-bubble__tool--icon"
              aria-label={t.chat.replay}
              aria-pressed={speaking}
              aria-describedby={ids.join(" ")}
              onClick={() => onReplay(spokenOf(m))}
            >
              <Icon name="speaker" size={22} />
            </button>
            {m.help ? (
              <button
                type="button"
                className="pw-bubble__tool"
                aria-expanded={help}
                onClick={() => {
                  setHelp(true);
                  onReplay({ id: HELP_ID + m.id, text: m.help!, clip: null });
                }}
              >
                <Icon name="info" size={20} />
                {t.chat.help}
              </button>
            ) : null}
          </span>
          {answers}
        </ChatBubble>
      </>
    );
  }
  if (m.card) {
    const c = m.card;
    const words = c.corrected ? c.said : m.text;
    const said = !!words && norm(words, "tr") !== norm(c.value, "tr");
    return (
      <div className={fixing ? "pw-factcard pw-factcard--fixing" : "pw-factcard"}>
        <span className="pw-factcard__label">{c.label}</span>
        <span className="pw-factcard__value">
          <CheckDraw size={24} tone="accent" />
          {c.value}
          {c.corrected ? <span className="pw-factcard__corrected">{t.chat.fixed}</span> : null}
        </span>
        {said ? (
          <span className="pw-factcard__quote">
            {!c.corrected && (m.via === "voice" || m.via === "mixed") ? <Icon name="mic" size={18} /> : null}
            {t.chat.yourWords(words)}
          </span>
        ) : null}
        {c.fix ? (
          <span className="pw-factcard__marked">{t.chat.fixMarked}</span>
        ) : onFix ? (
          <button type="button" className="pw-factcard__fix" aria-label={t.chat.fixLabel(c.label)} disabled={fixBlocked} onClick={onFix}>
            {t.chat.fix}
          </button>
        ) : null}
      </div>
    );
  }
  return (
    <ChatBubble role="patient" speaker={t.chat.you} className="pw-bubble">
      <span className="pw-bubble__text">
        {m.via === "voice" || m.via === "mixed" ? <Icon name="mic" size={20} className="pw-bubble__via" /> : null}
        {m.text}
      </span>
      {m.noted != null ? (
        <span className="pw-bubble__noted">
          <CheckDraw size={22} tone="accent" />
          {m.noted && m.noted !== m.text ? t.chat.noted(m.noted) : t.chat.notedPlain}
        </span>
      ) : null}
    </ChatBubble>
  );
}

/**
 * One short bubble's text with its closing question in bold (WHOOP-style); a bubble that is all question
 * is bold as a whole. A turn that goes on after its question stays plain. The bold part is a
 * `.pw-bubble__text` of its own, so either part can be found by its text. Emphasis comes from this
 * structure only (lead-in muted, question dark), never from edited pack text.
 */
function AskText({ text, id }: { text: string; id: string }) {
  const { lead, ask, tail } = askParts(text);
  if (!ask || tail)
    return (
      <span className="pw-bubble__text" id={id}>
        {text}
      </span>
    );
  if (!lead)
    return (
      <span className="pw-bubble__text chatx-ask" id={id}>
        {text}
      </span>
    );
  return (
    <span className="pw-bubble__text chatx-mixed" id={id}>
      {`${lead} `}
      <strong className="pw-bubble__text chatx-ask">{ask}</strong>
    </span>
  );
}

/** "Yani …, doğru mu?" in the card's tray: the answer, the patient's own words, then the quiet + primary pair. */
function ConfirmCard({ answer, onYes, onFix }: { answer: Pending; onYes: () => void; onFix: () => void }) {
  const { t } = useI18n();
  return (
    <div className="chatx-answers pw-confirm" role="group" aria-label={t.chat.confirmYes}>
      <p className="pw-confirm__answer">{answer.label}</p>
      {answer.quote && answer.quote !== answer.label ? <p className="pw-confirm__quote">{t.chat.yourWords(answer.quote)}</p> : null}
      <div className="ov-btnpair">
        <button type="button" className="ov-btn ov-btn--quiet ov-btn--lg" onClick={onFix}>
          {t.chat.fix}
        </button>
        <button type="button" className="ov-btn ov-btn--primary ov-btn--lg" onClick={onYes}>
          <Icon name="check" size={24} />
          {t.chat.confirmYes}
        </button>
      </div>
    </div>
  );
}

/**
 * The answer tray: an optional visible hint (also its description), an optional widget, the options,
 * and the escape answers ("Bilmiyorum", "Başka bir şey") on a row of their own.
 */
function ChipGroup({ label, hint, widget, children }: { label: string; hint?: string | null; widget?: ReactNode; children: ReactNode }) {
  const id = useId();
  const items = Children.toArray(children);
  const quiet = (c: ReactNode) => isValidElement<{ quiet?: boolean }>(c) && !!c.props.quiet;
  const main = items.filter((c) => !quiet(c));
  const escape = items.filter(quiet);
  return (
    <div className="chatx-answers" role="group" aria-label={label} aria-describedby={hint ? id : undefined}>
      {hint ? (
        <p className="chatx-answers__hint" id={id}>
          {hint}
        </p>
      ) : null}
      {widget}
      {main.length > 0 ? <div className="chatx-answers__opts">{main}</div> : null}
      {escape.length > 0 ? <div className="chatx-answers__escape">{escape}</div> : null}
    </div>
  );
}

function ChipButton({
  quiet,
  pressed,
  disabled,
  i,
  onClick,
  children,
}: {
  quiet?: boolean;
  pressed?: boolean;
  disabled?: boolean;
  /** Position in an example set: a dashed "you could say" chip, faded in after the ones before it. */
  i?: number;
  onClick: () => void;
  children: ReactNode;
}) {
  const cls = ["pw-chip", quiet ? "pw-chip--quiet" : "", i !== undefined ? "chatx-chip" : ""].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} style={i !== undefined ? ({ "--i": i } as CSSProperties) : undefined} aria-pressed={pressed} disabled={disabled} onClick={onClick}>
      {pressed ? <Icon name="check" size={22} /> : null}
      {children}
    </button>
  );
}

/** Example answers under a question: optional, the patient may just say it in their own words. */
function QuestionChips({
  ask,
  fixing,
  onCancel,
  onPick,
  onSkip,
  onToggle,
  onMore,
  onDone,
  onOther,
}: {
  ask: { q: Question; picked: string[]; more: boolean };
  /** Correcting an earlier answer: no skipping, and a way back ("Vazgeç"). */
  fixing?: boolean;
  onCancel?: () => void;
  onPick: (c: Chip) => void;
  onSkip: () => void;
  onToggle: (code: string) => void;
  onMore: () => void;
  onDone: (labels: string) => void;
  /** "Başka bir şey": the patient's own words instead (focuses the composer). */
  onOther: () => void;
}) {
  const { t, lang } = useI18n();
  const { q, picked } = ask;
  const { chips, hasMore } = exampleChips(q, t, lang, ask.more);
  const multi = q.kind === "multi_choice";
  const hint = multi ? t.chat.chooseAll : q.kind === "number" && !isStepper(q) ? t.chat.numberHint : null;
  const labels = chips.filter((c) => picked.includes(String(c.value))).map((c) => c.label).join(", ");
  const answer = (value: unknown) => onPick({ key: "w", label: valueLabel(q, value, t, lang), value });
  let n = 0;
  // Onset strip and yes/no cells replace the option chips (same codes); "Bilmiyorum" stays an escape chip.
  const onset = isOnset(q);
  const yn = q.kind === "yes_no" && !q.examples?.length;
  const widget = onset ? (
    <OnsetStrip q={q} onPick={(code, label) => onPick({ key: code, label, value: code })} />
  ) : yn ? (
    <YesNoCells label={q.text_tr} onPick={(v) => onPick({ key: v, label: v === "yes" ? t.chat.yes : t.chat.no, value: v })} />
  ) : isZeroToTen(q) ? (
    <ScaleRow label={q.text_tr} onPick={answer} />
  ) : isStepper(q) ? (
    <Stepper q={q} onDone={answer} />
  ) : q.kind === "date" ? (
    <DatePick onDone={answer} />
  ) : null;
  const shown = onset || yn ? chips.filter((c) => c.quiet) : chips;
  return (
    <ChipGroup label={q.text_tr} hint={hint} widget={widget}>
      {shown.map((c) =>
        multi && c.value !== "unknown" ? (
          <ChipButton key={c.key} i={n++} pressed={picked.includes(String(c.value))} onClick={() => onToggle(String(c.value))}>
            {c.label}
          </ChipButton>
        ) : (
          <ChipButton key={c.key} i={n++} quiet={c.quiet} onClick={() => onPick(c)}>
            {c.label}
          </ChipButton>
        ),
      )}
      {hasMore ? (
        <ChipButton quiet i={n++} onClick={onMore}>
          {t.chat.more}
        </ChipButton>
      ) : null}
      {q.allow_skip && !fixing ? (
        <ChipButton quiet i={n++} onClick={onSkip}>
          {t.chat.skip}
        </ChipButton>
      ) : null}
      {fixing && onCancel ? (
        <ChipButton quiet i={n++} onClick={onCancel}>
          {t.chat.fixCancel}
        </ChipButton>
      ) : null}
      {multi ? (
        <button type="button" className="pw-chip pw-chip--primary" disabled={picked.length === 0} onClick={() => onDone(labels)}>
          {t.chat.done}
        </button>
      ) : null}
      <ChipButton quiet i={n++} onClick={onOther}>
        <Icon name="keyboard" size={22} />
        {t.chatx.somethingElse}
      </ChipButton>
    </ChipGroup>
  );
}
