"use client";
import { flushSync } from "react-dom";
import { Children, isValidElement, useCallback, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Button, ChatBubble, Icon, VoiceOrb, usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { speechAllowed } from "@/i18n/legal";
import { api } from "@/lib/api";
import type { ExtractedFact, Question } from "@/lib/schemas";
import { norm } from "@/lib/voiceMatch";
import { Shell } from "@/components/Shell";
import { Dialog } from "@/components/Dialog";
import { CheckDraw } from "@/components/CheckDraw";
import type { ScreenProps } from "@/booth/types";
import { exampleChips, isPartCheck, isStepper, isZeroToTen, toldConfirm, valueLabel, type Chip } from "./answer";
import { DatePick, OnsetStrip, ScaleRow, Stepper, YesNoCells, isOnset } from "./widgets";
import { deptName, factValue, type FactsCheck, type Msg, type Phrases } from "./model";
import { Composer, type ComposerHandle } from "./Composer";
import { EntryChips } from "./EntryChips";
import { ListReplyCard } from "./ListReplyCard";
import { forFixing, hasVague, listKind } from "./entries";
import { askParts, splitTurn } from "./turns";
import { ChatProgress, SpeakerToggle, StopSpeaking } from "./ChatHeader";
import { childModeOf, lowPower, mayCelebrate } from "@/child/childMode";
import { RewardStar } from "@/child/Celebrate";
import { StarPath } from "@/child/StarPath";
import { setAudienceRate } from "@/lib/speechRate";
import { TextSizeToggle } from "@/components/Shell";
import { SpeedControl } from "@/components/SpeedControl";
import { DepartmentPicker } from "@/components/DepartmentPicker";
import { useSpeech } from "./useSpeech";
import { useConversation, type ConversationIo } from "./useConversation";
import { chatTiming } from "./timing";
import { HoldPanel, OrbDock } from "./OrbDock";
import { createPresenceStore } from "@/components/presence";
import { BrandMark } from "@onvizit/ui/brand";
import { CollectedPanel, useWide } from "./CollectedPanel";
import { RedCoreBanner } from "./RedCoreBanner";

/**
 * The conversation page (department → narrative → facts → questions): one assistant card per turn on the
 * start side, the patient's bubbles on the end side, the answers in a tray inside the question's card,
 * one composer. Answers are taken at once with a receipt ("✓ Not aldım", the corrected text, "Düzelt");
 * there is no per-answer check: the narrative's and replies' facts are checked once, together, in the one
 * facts card at the end. The server still decides what comes next.
 */
export default function ChatScreen({
  sessionId,
  state,
  booth,
  act,
  refresh,
  busy,
  voiceAllowed,
  consents,
  presence,
  phrases,
  children,
}: ScreenProps & { phrases: Phrases | null; children?: ReactNode }) {
  const { t, lang } = useI18n();
  const reduced = usePrefersReducedMotion();
  // Cloud: bubbles are spoken by a speech service abroad, only with the AI / abroad consent (owner decision,
  // G14). On the pod the voice is the hospital's own (src/i18n/legal.ts).
  const maySpeak = speechAllowed(consents, booth.deployment);
  const [speakerChoice, setSpeakerOn] = useState(voiceAllowed);
  const speakerOn = maySpeak && speakerChoice;
  const [tired, setTired] = useState(false);
  const composer = useRef<ComposerHandle>(null);
  // What the conversation asks of this page; filled in below, once the voice exists.
  const io = useRef<ConversationIo>({ hush: () => undefined, cancelRecording: () => undefined, focus: () => undefined, tired: () => undefined });
  const convo = useConversation({ sessionId, state, booth, act, refresh, voiceAllowed, phrases }, io, reduced ? chatTiming.reducedTypingMs : chatTiming.typingMs);
  const { chat, dispatch, copy, holding, recording, recordIntake, onRecording, confirmFacts, submit, pick, interpret, answerSite, answerPlace, listYes, submitEntries, chooseDept, booked, others, finishNarrative, onSend, fixFor, skippable } = convo;
  const speech = useSpeech(speakerOn, lang, recording, { sessionId, screen: "question", source: "none" });
  // The orb reads the composer's presence (listening, mic level); a page of its own when none is given.
  const [ownPresence] = useState(createPresenceStore);
  const store = presence ?? ownPresence;
  // RB-47 child mode: everything shown comes from the server's payload (mode, emoji, reward).
  const childMode = childModeOf(state);
  const [kidLowPower] = useState(lowPower);
  const kidEmoji = childMode === "playful" ? (state.question?.decoration?.emoji ?? null) : null;
  // A star pops once after a question whose decoration allowed it, and only while rewards are allowed.
  const [reward, setReward] = useState({ item: state.question?.item_id ?? null, star: state.question?.decoration?.reward === "star", id: 0 });
  if ((state.question?.item_id ?? null) !== reward.item) {
    setReward({ item: state.question?.item_id ?? null, star: state.question?.decoration?.reward === "star", id: reward.star && mayCelebrate(state) ? reward.id + 1 : reward.id });
  }
  const voiceRate = state.presentation?.voice_rate ?? null;
  useEffect(() => {
    setAudienceRate(voiceRate);
    return () => setAudienceRate(null);
  }, [voiceRate]);
  const switchTo = state.answerer?.can_switch ? (state.answerer.options.find((o) => o !== state.answerer?.value) ?? null) : null;

  useEffect(() => {
    io.current = {
      hush: speech.stop,
      cancelRecording: () => composer.current?.cancelRecording(),
      focus: () => composer.current?.focus(),
      tired: () => setTired(true),
    };
  });

  // ... and says it, when the sound is on. A turn is everything said since the patient's last word:
  // a newer turn silences the older one (latest wins), so a quick tapper never hears an old question.
  const spoken = useRef(0);
  const { say, stop: hush } = speech;
  useEffect(() => {
    // Nothing is said during the hold; once ready, only the latest turn is (latest wins).
    if (holding) return;
    let turn = 0;
    for (const m of chat.msgs) {
      if (m.from === "patient") turn += 1;
      if (m.id <= spoken.current) continue;
      spoken.current = m.id;
      // A receipt ("Not aldım: …") is only shown; the voice says the question, not what was noted.
      if (m.from === "assistant" && !m.silent) say({ ...spokenOf(m), turn });
    }
  }, [chat.msgs, say, holding]);


  // Newest message in view.
  const end = useRef<HTMLDivElement>(null);
  const log = useRef<HTMLDivElement>(null);
  // A question whose card (the question and its answers) is taller than the log's view is shown from its TOP, so
  // the patient reads the question before the answers (C-MED, v1.0.1: on a phone the onset card, the body map and
  // the long lists landed on their answers with the question above the view); any other turn: the newest at the end.
  const toLatest = useCallback(() => {
    const lg = log.current;
    const behavior = reduced ? "auto" : "smooth";
    const items = lg?.querySelectorAll<HTMLElement>(".pw-chat__msgs > .pw-chat__item");
    const last = items && items.length ? items[items.length - 1] : undefined;
    // the card: the bubble that asks (a turn may open with a receipt above it), or, when the answers stand in a row of
    // their own (the patient spoke last), the turn just above them
    let card: HTMLElement | null | undefined = last?.querySelector<HTMLElement>(".pw-bubble--answers") ?? last;
    const prev = last?.previousElementSibling;
    if (last?.classList.contains("pw-chat__item--chips") && prev instanceof HTMLElement && prev.classList.contains("pw-chat__item--assistant")) card = prev;
    const asks = !!last && (last.classList.contains("pw-chat__item--chips") || !!last.querySelector(".pw-bubble--answers"));
    if (lg && last && card && asks) {
      const view = lg.getBoundingClientRect();
      const top = card.getBoundingClientRect().top;
      if (last.getBoundingClientRect().bottom - top > lg.clientHeight) {
        lg.scrollTo?.({ top: lg.scrollTop + top - view.top - 8, behavior });
        return;
      }
    }
    end.current?.scrollIntoView?.({ block: "end", behavior });
  }, [reduced]);
  useEffect(() => {
    toLatest();
  }, [chat.msgs.length, chat.queue.length, chat.ask, chat.waiting, toLatest]);
  // Scrolled back to read: a "newest message" button floats above the composer.
  const [away, setAway] = useState(false);
  const onScroll = () => {
    const el = log.current;
    if (el) setAway(el.scrollHeight - el.scrollTop - el.clientHeight > 160);
  };


  const plainChips = !copy || chat.waiting || chat.queue.length > 0 || !chat.ask ? null : renderChips();
  // Child mode: the topic emoji the server sent sits above the answer tray (decorative).
  const chips =
    plainChips && kidEmoji && chat.ask?.kind === "question" ? (
      <div className="kid-tray">
        <span className="kid-emoji" aria-hidden="true">
          {kidEmoji}
        </span>
        {plainChips}
      </div>
    ) : (
      plainChips
    );

  function renderChips(): ReactNode {
    const a = chat.ask;
    if (!a || !copy) return null;
    const c = t.chat;
    const reply = a.kind === "choose" || a.kind === "facts" || a.kind === "narrativeMore" || a.kind === "factEdit";
    const b2 = t.booth2;
    const tap = (label: string, run: () => void) => () => {
      // A tapped answer replaces whatever was being said (WHOOP-style: chips stay usable mid-recording),
      // and the assistant stops talking at once.
      composer.current?.cancelRecording();
      hush();
      echo(reduced, () => {
        dispatch({ type: "patient", text: label, via: "chip", reply });
        run();
      });
    };
    switch (a.kind) {
      case "department":
        if (!a.choosing && booked)
          return (
            <ChipGroup label={c.deptBooked(deptName(booked, lang))}>
              <ChipButton onClick={tap(c.deptYes, () => chooseDept(booked))}>{c.deptYes}</ChipButton>
              {/* Two equal answers: neither is the quiet one (no nudge toward the booked department). */}
              {others.length > 0 ? <ChipButton onClick={tap(c.deptOther, () => dispatch({ type: "deptChoose", copy }))}>{c.deptOther}</ChipButton> : null}
            </ChipGroup>
          );
        return (
          <div className="chatx-answers chatx-answers--dept">
            <DepartmentPicker
              departments={booth.departments}
              lang={lang}
              // Nothing pre-selected: the patient is choosing (the booked one only carries its tag).
              value={null}
              suggested={booked?.code ?? null}
              copy={{ list: c.deptList, search: c.deptSearch, none: c.deptNone, clear: c.deptClear, count: c.deptCount, suggested: c.deptBookedTag }}
              onPick={(d) => tap(deptName(d, lang), () => chooseDept(d))()}
            />
          </div>
        );
      case "narrativeMore":
        return (
          <ChipGroup label={b2.narrativeMore} hint={a.left != null && a.left > 0 ? b2.narrativeLeft(a.left) : null} widget={a.covered.length ? <CoveredChips labels={a.covered} /> : undefined}>
            <ChipButton
              onClick={() => {
                tap(b2.narrativeMoreYes, () => dispatch({ type: "narrativeMore", more: true, copy }))();
                composer.current?.focus();
              }}
            >
              {b2.narrativeMoreYes}
            </ChipButton>
            <ChipButton onClick={tap(b2.narrativeMoreNo, finishNarrative)}>{b2.narrativeMoreNo}</ChipButton>
          </ChipGroup>
        );
      case "facts":
      case "factEdit":
        return chat.facts ? (
          <FactsCard
            facts={chat.facts}
            editing={a.kind === "factEdit" ? a.fact.fact_id : null}
            onToggle={(id) => dispatch({ type: "factsToggle", id })}
            onEdit={(id) => {
              hush();
              dispatch({ type: "factsEdit", id, copy });
              composer.current?.focus();
            }}
            onCancelEdit={() => dispatch({ type: "factsEditCancel" })}
            onYes={tap(chat.facts.rejected.length || Object.keys(chat.facts.edits).length ? b2.factsSave : b2.factsAllYes, () => confirmFacts(chat.facts!))}
          />
        ) : null;
      case "entries":
        return (
          <EntryChips
            key={`${a.q.item_id}:${a.said}`}
            entries={a.entries}
            settled={a.settled}
            kind={listKind(a.q.item_id) ?? "medicines"}
            voice={a.voice}
            onDone={(drafts) => submitEntries(a, drafts)}
            clarify={(entry, mode, history) => api.clarify(sessionId, a.q.item_id, { entry, mode, history })}
            lean={!!booth.features.lean_confirm}
          />
        );
      case "listReply":
        // Revision 14: a vague condition ("kalp", "tiroit") skips "Evet, bu" and asks "Hangisi?" at once.
        return a.fixing || hasVague(a.reply.entries, a.reply.kind) ? (
          <EntryChips
            key={`fix:${a.q.item_id}:${a.said}`}
            entries={a.fixing ? forFixing(a.reply.entries) : a.reply.entries}
            kind={a.reply.kind}
            voice={false}
            onDone={(drafts) => listYes(a, drafts.filter((d) => d.decision !== "dont_know"))}
          />
        ) : (
          <ListReplyCard entries={a.reply.entries} onYes={(drafts) => listYes(a, drafts)} onFix={() => dispatch({ type: "listFix" })} />
        );
      case "choose":
        if (a.check && a.heard) {
          // A number heard with low confidence: "Evet" takes it, "Düzelt" asks for it typed.
          const [offered] = a.candidates;
          return offered ? (
            <ChipGroup label={t.meds.heard}>
              <ChipButton onClick={tap(t.meds.yes, () => pick(a.q, offered.value, offered.label))}>{t.meds.yes}</ChipButton>
              <ChipButton
                quiet
                onClick={() => {
                  hush();
                  dispatch({ type: "typeAnswer", q: a.q, copy });
                  composer.current?.focus();
                }}
              >
                {t.meds.fix}
              </ChipButton>
            </ChipGroup>
          ) : null;
        }
        if (a.check) {
          const [offered] = a.candidates;
          return offered ? (
            <ChipGroup label={c.choose}>
              <ChipButton onClick={tap(c.factYes, () => pick(a.q, offered.value, offered.label))}>{c.factYes}</ChipButton>
              <ChipButton quiet onClick={tap(c.confirmNo, () => dispatch({ type: "retry", q: a.q, copy }))}>{c.confirmNo}</ChipButton>
            </ChipGroup>
          ) : null;
        }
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
      case "site": {
        const sa = t.siteAsk;
        const q = sa.questions[a.site.ask as keyof typeof sa.questions];
        if (!q) return null;
        const label = (k: string) => (q.options as Record<string, string>)[k] ?? k;
        if (!a.site.multiple)
          return (
            <ChipGroup label={t.stage.field}>
              {a.site.options.map((k) => (
                <ChipButton key={k} onClick={tap(label(k), () => void answerSite(a.site.ask, [k]))}>
                  {label(k)}
                </ChipButton>
              ))}
            </ChipGroup>
          );
        return (
          <ChipGroup label={t.stage.field}>
            {a.site.options.map((k) => (
              <ChipButton key={k} pressed={a.picked.includes(k)} onClick={() => dispatch({ type: "siteToggle", key: k })}>
                {label(k)}
              </ChipButton>
            ))}
            {a.picked.length ? (
              <ChipButton onClick={tap(a.picked.map(label).join(", "), () => void answerSite(a.site.ask, a.picked))}>{sa.done}</ChipButton>
            ) : null}
          </ChipGroup>
        );
      }
      case "place": {
        // RB-58/59/60 (off in the cloud product: the server sends no place question there).
        const pl = a.place;
        if (pl.kind === "question")
          return (
            <ChipGroup label={pl.text}>
              {(["yes", "no", "unknown"] as const).map((v) => (
                <ChipButton key={v} onClick={tap(c[v], () => void answerPlace({ area: null, question_id: pl.question_id, value: v }))}>
                  {c[v]}
                </ChipButton>
              ))}
            </ChipGroup>
          );
        const names = new Map(pl.regions.map((r) => [r.code, r.label]));
        return (
          <ChipGroup label={pl.text}>
            {pl.regions.map((r) => (
              <ChipButton key={r.code} pressed={a.picked.includes(r.code)} onClick={() => dispatch({ type: "placeToggle", code: r.code })}>
                {r.label}
              </ChipButton>
            ))}
            {a.picked.length ? (
              <ChipButton onClick={tap(a.picked.map((k) => names.get(k) ?? k).join(", "), () => void answerPlace({ area: pl.area, question_id: null, codes: a.picked }))}>{pl.ui.confirm ?? c.done}</ChipButton>
            ) : null}
          </ChipGroup>
        );
      }
      case "question":
        return <QuestionChips ask={a} fixing={chat.fixing?.q.item_id === a.q.item_id} onCancel={tap(c.fixCancel, () => dispatch({ type: "fixCancel", copy }))} onPick={(ch) => tap(ch.label, () => (ch.value === undefined ? void interpret(a.q, ch.label, "typed") : pick(a.q, ch.value, ch.label)))()} onToggle={(code) => dispatch({ type: "toggle", code })} onMore={() => dispatch({ type: "more" })} onDone={(labels) => tap(labels, () => void submit(a.q, a.picked, labels, "typed"))()} onOther={() => composer.current?.focus()} onRecall={(words) => composer.current?.insert(words)} onConfirmNo={tap(t.chat.no, () => (isPartCheck(a.q) ? pick(a.q, "no", t.chat.no) : dispatch({ type: "confirmNo", q: a.q })))} />;
      default:
        return null;
    }
  }

  const typing = !copy || chat.queue.length > 0 || chat.waiting;
  const lastSaid = [...chat.msgs].reverse().find((m) => m.from === "assistant");
  // The answers sit inside the card that asks (one target); a separate row only if the last word was the patient's.
  const lastMsg = chat.msgs.at(-1);
  const attach = chips && lastMsg?.from === "assistant" ? lastMsg.id : null;
  // Only the latest answer shows "Düzelt" at rest; older ones show it on hover or focus, and any is tapped to fix.
  const latestCard = [...chat.msgs].reverse().find((m) => m.from === "patient" && m.card)?.id ?? null;

  // "Topladığımız bilgiler": shown from the story on (null before a department and on RED).
  const wide = useWide();
  const collected = state.collected && PANEL_SCREENS.has(state.screen) ? state.collected : null;

  return (
    <Shell
      layout="chat"
      center={childMode === "off" ? <ChatProgress state={state} /> : <StarPath state={state} mode={childMode} />}
      right={
        <>
          {speech.speaking != null ? <StopSpeaking onStop={speech.stop} /> : null}
          {state.can_finish_early ? (
            <button type="button" className="pw-textsize glass-pill glass-interactive" disabled={busy} onClick={() => setTired(true)}>
              {t.common.tired}
            </button>
          ) : null}
        </>
      }
    >
      {state.screen === "red_core" ? <RedCoreBanner sessionId={sessionId} state={state} act={act} refresh={refresh} /> : null}
      <div className="cp-layout" data-panel={collected ? (wide ? "side" : "sheet") : undefined}>
      {/* Barge-in: any tap in the conversation (an option, the log, the composer) silences the voice at once. */}
      <section
        className="pw-chat"
        aria-label={t.chat.log}
        onPointerDownCapture={hush}
        data-child-mode={childMode === "off" ? undefined : childMode}
        data-low-power={kidLowPower ? "" : undefined}
      >
        <div className="pw-chat__pane">
        {childMode === "playful" ? <RewardStar id={reward.id} /> : null}
        {collected && !wide ? <CollectedPanel collected={collected} fixFor={fixFor} quiet={speech.speaking != null} /> : null}
        <div className="pw-chat__log" ref={log} onScroll={onScroll}>
          {holding ? <HoldPanel store={store} etaS={state.ai?.eta_s ?? null} queued={chat.msgs.some((m) => m.from === "patient")} /> : null}
          <ol className="pw-chat__msgs" hidden={holding}>
            {turns(chat.msgs).map((g) =>
              g.from === "assistant" ? (
                <li key={g.msgs[0]!.id} className="pw-chat__item pw-chat__item--assistant">
                  <AssistantTurn
                    msgs={g.msgs}
                    speaking={speech.speaking}
                    onReplay={(items) => speech.replay(items)}
                    answers={g.msgs.some((m) => m.id === attach) ? chips : undefined}
                  />
                </li>
              ) : (
                <PatientItem
                  key={g.m.id}
                  m={g.m}
                  onFix={copy && g.m.card && !g.m.card.fix ? () => dispatch({ type: "reopen", id: g.m.id, copy }) : undefined}
                  fixBlocked={chat.waiting || !!chat.fixing}
                  fixing={chat.fixing?.id === g.m.id}
                  quietFix={g.m.id !== latestCard && chat.fixing?.id !== g.m.id}
                />
              ),
            )}
            {typing ? (
              <li className="pw-chat__item pw-chat__item--assistant">
                <ChatBubble role="assistant" speaker={t.chat.assistant} className="chatx-thinking-bubble">
                  {/* A small AI orb instead of words; screen readers still hear "Önvizit yazıyor". */}
                  <span className="chatx-thinking" role="status" aria-label={t.chat.typing}>
                    <VoiceOrb state="thinking" variant="mini" size={40} />
                    <span className="pw-sr-only">{t.chat.typing}</span>
                  </span>
                </ChatBubble>
              </li>
            ) : null}
            {chips && attach === null ? <li className="pw-chat__item pw-chat__item--chips">{chips}</li> : null}
          </ol>
          <div ref={end} className="pw-chat__end" />
        </div>
        {away && !holding ? (
          <button type="button" className="pw-latest" aria-label={t.chatx.latest} onClick={toLatest}>
            <Icon name="chevron-down" size={28} />
          </button>
        ) : null}
        </div>
        {/* Only new assistant bubbles are announced; the patient's own words are not read back to them. */}
        <Announce id={lastSaid && !holding ? lastSaid.id : null} text={lastSaid && !holding ? lastSaid.text : ""} />
        {(voiceAllowed || speakerOn) && !holding ? <OrbDock store={store} voice={speech.speaking != null ? "speaking" : typing ? "thinking" : "idle"} playback={speech.level} onStop={hush} /> : null}
        <Composer
          sessionId={sessionId}
          voice={voiceAllowed}
          record={recordIntake}
          busy={busy || chat.waiting}
          speaking={speech.speaking != null}
          presence={store}
          onBargeIn={hush}
          onSend={onSend}
          onRecording={onRecording}
          handle={composer}
          roomy={chat.ask?.kind === "narrative" || chat.ask?.kind === "narrativeMore"}
          helpers={(close) => (
            <>
              <TextSizeToggle />
              {maySpeak ? <SpeedControl /> : null}
              {maySpeak ? <SpeakerToggle on={speakerOn} onChange={setSpeakerOn} /> : null}
              {switchTo ? (
                // RB-47: the other person takes over (a child gets stuck, the parent goes on); the server records it.
                <button
                  type="button"
                  className="pw-textsize glass-pill glass-interactive"
                  disabled={busy || chat.waiting}
                  onClick={() => {
                    close();
                    hush();
                    void act(async (a) => {
                      const next = await a.answerer(sessionId, switchTo, "menu");
                      // One line says who answers now, then the same question in that person's wording.
                      dispatch({ type: "answerer", note: t.child.switched[switchTo], state: next });
                      return next;
                    });
                  }}
                >
                  <Icon name="retry" size={24} />
                  {t.child.switchTo[switchTo]}
                </button>
              ) : null}
              {skippable ? (
                <button
                  type="button"
                  className="pw-textsize glass-pill glass-interactive"
                  disabled={busy || chat.waiting}
                  onClick={() => {
                    close();
                    hush();
                    void submit(skippable, null, t.chat.skip, "typed", true);
                  }}
                >
                  <Icon name="arrow-right" size={24} />
                  {t.chat.skip}
                </button>
              ) : null}
            </>
          )}
        />
      </section>
      {collected && wide ? <CollectedPanel collected={collected} fixFor={fixFor} quiet={speech.speaking != null} /> : null}
      </div>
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

/** Conversation screens that show the "collected information" panel. */
const PANEL_SCREENS: ReadonlySet<string> = new Set(["narrative", "confirm", "question"]);

/** Help ids are distinct from bubble ids so "Bu ne demek?" shows as its own speaking state. */
const HELP_ID = 1_000_000;

type Assistant = Extract<Msg, { from: "assistant" }>;
type Patient = Extract<Msg, { from: "patient" }>;

/** Consecutive assistant messages are one turn: one card, one replay control, spoken as one queue. */
export function turns(msgs: readonly Msg[]): ({ from: "assistant"; msgs: Assistant[] } | { from: "patient"; m: Patient })[] {
  const out: ({ from: "assistant"; msgs: Assistant[] } | { from: "patient"; m: Patient })[] = [];
  for (const m of msgs) {
    const last = out.at(-1);
    if (m.from === "patient") out.push({ from: "patient", m });
    else if (last?.from === "assistant") last.msgs.push(m);
    else out.push({ from: "assistant", msgs: [m] });
  }
  return out;
}

/**
 * One assistant turn as one card: each message as a line (a very long one as a few paragraphs), the
 * question's sentence dark and bold, its help and "Neden soruyoruz?", one "Tekrar dinle" for the turn,
 * and the answer tray under a hairline when the turn asks.
 */
function AssistantTurn({
  msgs,
  speaking,
  onReplay,
  answers,
}: {
  msgs: Assistant[];
  speaking: number | null;
  onReplay: (items: { id: number; text: string; clip: string | null }[]) => void;
  answers?: ReactNode;
}) {
  const { t } = useI18n();
  const [help, setHelp] = useState(false);
  const q = [...msgs].reverse().find((m) => m.question) ?? null;
  const helpMsg = [...msgs].reverse().find((m) => m.help) ?? null;
  const why = [...msgs].reverse().find((m) => m.why)?.why ?? null;
  const ids: string[] = [];
  const lines = msgs.flatMap((m) =>
    splitTurn(m.text).map((text, i) => {
      const id = `msg-${m.id}-${i}`;
      ids.push(id);
      return { key: id, id, text, sub: null as string | null, m, i };
    }),
  );
  const own = new Set(msgs.flatMap((m) => [m.id, HELP_ID + m.id]));
  const cls = ["pw-bubble", "chatx-turn", q ? "pw-bubble--question" : "", answers ? "pw-bubble--answers" : ""].filter(Boolean).join(" ");
  return (
    <ChatBubble role="assistant" speaker={t.chat.assistant} className={cls}>
      {/* Who speaks, like a quiet name row: the brand mark and the name (the bubble already names it for screen readers). */}
      <span className="chatx-who" aria-hidden="true" data-speaking={speaking != null && own.has(speaking) ? "" : undefined}>
        <BrandMark variant="icon" className="chatx-who__mark" size={26} />
        <span className="chatx-who__name">{t.chat.assistant}</span>
      </span>
      {lines.map((l, n) => (
        <span key={l.key} className="chatx-line">
          <AskText text={l.text} id={l.id} />
          {l.m.sub && (n === lines.length - 1 || lines[n + 1]!.m !== l.m) ? <span className="pw-bubble__sub">{l.m.sub}</span> : null}
        </span>
      ))}
      {help && helpMsg?.help ? <span className="pw-bubble__help">{helpMsg.help}</span> : null}
      {why ? (
        <details className="chatx-why">
          <summary className="chatx-why__summary">
            <Icon name="info" size={20} />
            {t.chatx.whyAsk}
          </summary>
          <span className="chatx-why__body">{why}</span>
        </details>
      ) : null}
      <span className="pw-bubble__tools">
        <button
          type="button"
          className="pw-bubble__tool pw-bubble__tool--icon"
          aria-label={t.chat.replay}
          aria-pressed={speaking != null && own.has(speaking)}
          aria-describedby={ids.join(" ")}
          onClick={() => onReplay(msgs.filter((m) => !m.silent).map(spokenOf))}
        >
          <Icon name="speaker" size={22} />
        </button>
        {helpMsg?.help ? (
          <button
            type="button"
            className="pw-bubble__tool"
            aria-expanded={help}
            onClick={() => {
              setHelp(true);
              onReplay([{ id: HELP_ID + helpMsg.id, text: helpMsg.help!, clip: null }]);
            }}
          >
            <Icon name="info" size={20} />
            {t.chat.help}
          </button>
        ) : null}
      </span>
      {answers}
    </ChatBubble>
  );
}

/**
 * A patient turn in the log. An answer with a receipt is fixed by tapping it (its bubble or receipt), as well as
 * by its "Düzelt" button, which stays a real, focusable button on every receipt (keyboard, screen readers).
 */
function PatientItem({ m, onFix, fixBlocked, fixing, quietFix }: { m: Patient; onFix?: () => void; fixBlocked?: boolean; fixing?: boolean; quietFix?: boolean }) {
  const fix = onFix && !fixBlocked ? onFix : undefined;
  return (
    <li
      className="pw-chat__item pw-chat__item--patient"
      data-fixable={fix ? "" : undefined}
      // The button handles its own click; a tap anywhere else on the answer opens it for fixing.
      onClick={fix ? (e) => !(e.target as HTMLElement).closest("button") && fix() : undefined}
    >
      <PatientBubble m={m} onFix={onFix} fixBlocked={fixBlocked} fixing={fixing} quietFix={quietFix} />
    </li>
  );
}

/**
 * The patient's words, and once an answer is taken a small receipt under them ("✓ Not aldım: …") with a
 * quiet "Düzelt" that reopens the question (`PUT /answers/{item_id}`). `quietFix`: an older answer, its
 * "Düzelt" shown only on hover or keyboard focus (the latest answer's is always shown).
 */
function PatientBubble({ m, onFix, fixBlocked, fixing, quietFix }: { m: Patient; onFix?: () => void; fixBlocked?: boolean; fixing?: boolean; quietFix?: boolean }) {
  const { t } = useI18n();
  const c = m.card;
  return (
    <>
      <ChatBubble role="patient" speaker={t.chat.you} className="pw-bubble">
        <span className="pw-bubble__text">
          {m.via === "voice" || m.via === "mixed" ? <Icon name="mic" size={20} className="pw-bubble__via" /> : null}
          {m.text}
        </span>
        {m.noted != null && !c ? (
          <span className="pw-bubble__noted">
            <CheckDraw size={22} tone="accent" />
            {/* The check says "noted"; words only when the booth read the reply as something else. */}
            {m.noted && m.noted !== m.text ? <Noted value={m.noted} /> : <span className="pw-sr-only">{t.chat.notedPlain}</span>}
          </span>
        ) : null}
      </ChatBubble>
      {c ? (
        <div className={fixing ? "pw-factcard pw-receipt pw-factcard--fixing" : "pw-factcard pw-receipt"} aria-label={c.label} data-quiet-fix={quietFix && onFix && !c.fix ? "" : undefined}>
          <CheckDraw size={22} tone="accent" />
          <span className="pw-receipt__text">
            {c.corrected ? (
              <>
                <span className="pw-factcard__value">{t.chat.noted(c.value)}</span>
                <span className="pw-factcard__corrected">{t.chat.fixed}</span>
                {c.said && norm(c.said, "tr") !== norm(c.value, "tr") ? <span className="pw-factcard__quote">{t.chat.yourWords(c.said)}</span> : null}
              </>
            ) : (
              <span className="pw-factcard__value">{norm(m.text, "tr") === norm(c.value, "tr") ? <span className="pw-sr-only">{t.chat.notedPlain}</span> : <Noted value={c.value} />}</span>
            )}
          </span>
          {c.fix ? (
            <span className="pw-factcard__marked">{t.chat.fixMarked}</span>
          ) : onFix ? (
            <button type="button" className="pw-factcard__fix" aria-label={t.chat.fixLabel(c.label)} disabled={fixBlocked} onClick={onFix}>
              {t.chat.fix}
            </button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

/**
 * The narrative's facts in one card: each row its label and value (the normalised value when there is
 * one; the patient's own words only shown, never spoken), "Düzelt" and "Bunu söylemedim" per row, and one
 * "Evet, hepsi doğru" for all of them.
 */
export function FactsCard({
  facts,
  editing,
  onToggle,
  onEdit,
  onCancelEdit,
  onYes,
}: {
  facts: FactsCheck;
  editing: string | null;
  onToggle: (id: string) => void;
  onEdit: (id: string) => void;
  onCancelEdit: () => void;
  onYes: () => void;
}) {
  const { t } = useI18n();
  const b = t.booth2;
  const row = (f: ExtractedFact) => {
    const removed = facts.rejected.includes(f.fact_id);
    const edited = facts.edits[f.fact_id];
    const value = factValue(f);
    return (
      <li key={f.fact_id} className="chatx-facts__row" data-state={removed ? "removed" : edited !== undefined ? "edited" : editing === f.fact_id ? "editing" : "pending"}>
        <span className="chatx-facts__label">
          {/* Pre-ticked: every row counts as right unless the patient fixes or removes it ("Evet, hepsi doğru"). */}
          {!removed ? <Icon name="check" size={20} className="chatx-facts__tick" aria-hidden="true" /> : null}
          {f.label_tr}
        </span>
        <span className="chatx-facts__value">{edited ?? value}</span>
        {edited !== undefined ? <span className="chatx-facts__note">{t.chat.fixed}</span> : removed ? <span className="chatx-facts__note">{b.factsRemoved}</span> : value !== f.value_tr ? <span className="chatx-facts__quote">{t.chat.yourWords(f.value_tr)}</span> : null}
        <span className="chatx-facts__acts">
          {editing === f.fact_id ? (
            <button type="button" className="pw-chip pw-chip--quiet" onClick={onCancelEdit}>
              {t.chat.fixCancel}
            </button>
          ) : (
            <>
              {!removed ? (
                <button type="button" className="pw-chip pw-chip--quiet" aria-label={t.chat.fixLabel(f.label_tr)} disabled={editing !== null} onClick={() => onEdit(f.fact_id)}>
                  {t.chat.fix}
                </button>
              ) : null}
              <button type="button" className="pw-chip pw-chip--quiet" aria-pressed={removed} disabled={editing !== null} onClick={() => onToggle(f.fact_id)}>
                {removed ? b.factsUndo : t.chat.factNotSaid}
              </button>
            </>
          )}
        </span>
      </li>
    );
  };
  const changed = facts.rejected.length > 0 || Object.keys(facts.edits).length > 0;
  return (
    <div className="chatx-answers chatx-facts" role="group" aria-label={b.factsList}>
      <ul className="chatx-facts__list">{facts.list.map(row)}</ul>
      <div className="ov-btnpair ov-btnpair--single">
        <button type="button" className="ov-btn ov-btn--primary ov-btn--lg" disabled={editing !== null} onClick={onYes}>
          <Icon name="check" size={24} />
          {changed ? b.factsSave : b.factsAllYes}
        </button>
      </div>
    </div>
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
  i,
  onClick,
  children,
}: {
  quiet?: boolean;
  pressed?: boolean;
  /** Position in an example set: a dashed "you could say" chip, faded in after the ones before it. */
  i?: number;
  onClick: () => void;
  children: ReactNode;
}) {
  const cls = ["pw-chip", quiet ? "pw-chip--quiet" : "", i !== undefined ? "chatx-chip" : ""].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} style={i !== undefined ? ({ "--i": i } as CSSProperties) : undefined} aria-pressed={pressed} onClick={onClick}>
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
  onToggle,
  onMore,
  onDone,
  onOther,
  onRecall,
  onConfirmNo,
}: {
  ask: { q: Question; picked: string[]; more: boolean; plain?: boolean };
  /** Correcting an earlier answer: a way back ("Vazgeç"). Skipping lives in the composer's "+". */
  fixing?: boolean;
  onCancel?: () => void;
  onPick: (c: Chip) => void;
  onToggle: (code: string) => void;
  onMore: () => void;
  onDone: (labels: string) => void;
  /** "Başka bir şey": the patient's own words instead (focuses the composer). */
  onOther: () => void;
  /** A recall chip (allergy list, `recall_tr`): its words are added to the patient's answer, never sent. */
  onRecall?: (words: string) => void;
  /** "Hayır" to a told-confirm question (F7): the question itself is asked next. */
  onConfirmNo?: () => void;
}) {
  const { t, lang } = useI18n();
  const { q, picked } = ask;
  // Pack revision 10 (F7): "Anlattığınıza göre: …. Doğru mu?" is answered yes or no; "Evet" is the told value.
  const check = ask.plain ? null : toldConfirm(q);
  if (check && onConfirmNo) {
    // Walkthrough item 11: the answers are named "Yanıtınız", not by the question again (read once, in its bubble).
    return (
      <ChipGroup
        label={t.stage.field}
        hint={null}
        widget={<YesNoCells onPick={(v) => (v === "yes" ? onPick({ key: "yes", label: check.label, value: check.value }) : onConfirmNo())} />}
      >
        <ChipButton quiet i={0} onClick={onOther}>
          <Icon name="keyboard" size={22} />
          {t.chatx.somethingElse}
        </ChipButton>
      </ChipGroup>
    );
  }
  const { chips, hasMore } = exampleChips(q, t, lang, ask.more);
  const multi = q.kind === "multi_choice";
  const recall = q.kind === "free_text" && onRecall ? (q.recall_tr ?? []) : [];
  const hint = multi ? t.chat.chooseAll : q.kind === "number" && !isStepper(q) ? t.chat.numberHint : recall.length ? (q.recall_hint_tr ?? null) : null;
  const labels = chips.filter((c) => picked.includes(String(c.value))).map((c) => c.label).join(", ");
  const answer = (value: unknown) => onPick({ key: "w", label: valueLabel(q, value, t, lang), value });
  let n = 0;
  // Onset strip and yes/no cells replace the option chips (same codes); "Bilmiyorum" stays an escape chip.
  const onset = isOnset(q);
  const yn = q.kind === "yes_no" && !q.examples?.length;
  const widget = onset ? (
    <OnsetStrip q={q} onPick={(code, label) => onPick({ key: code, label, value: code })} />
  ) : yn ? (
    <YesNoCells onPick={(v) => onPick({ key: v, label: v === "yes" ? t.chat.yes : t.chat.no, value: v })} />
  ) : isZeroToTen(q) ? (
    <ScaleRow onPick={answer} />
  ) : isStepper(q) ? (
    <Stepper q={q} onDone={answer} />
  ) : q.kind === "date" ? (
    <DatePick onDone={answer} />
  ) : null;
  const shown = onset || yn ? chips.filter((c) => c.quiet) : chips;
  return (
    <ChipGroup label={t.stage.field} hint={hint} widget={widget}>
      {recall.map((words) => (
        <ChipButton key={`recall:${words}`} i={n++} onClick={() => onRecall?.(words)}>
          {words}
        </ChipButton>
      ))}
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

/**
 * The tapped answer becomes the patient's bubble (motion2 P2): a View Transition morphs the focused
 * chip into the new bubble. Feature detected; reduced motion or no support runs the update directly.
 * The update itself (bubble, then the answer) runs in the same order either way.
 */
function echo(reduced: boolean, update: () => void) {
  const doc = document as Document & { startViewTransition?: (cb: () => void) => { finished: Promise<void> } };
  const chip = document.activeElement instanceof HTMLElement && document.activeElement.closest(".chatx-answers") ? document.activeElement : null;
  if (reduced || !chip || typeof doc.startViewTransition !== "function") return update();
  chip.style.viewTransitionName = "pw-echo";
  const root = document.documentElement;
  const vt = doc.startViewTransition(() => {
    chip.style.viewTransitionName = "";
    root.classList.add("pw-echoing");
    flushSync(update);
  });
  void vt.finished.finally(() => root.classList.remove("pw-echoing"));
}

/** What the narrative covers so far (#32): signed labels as quiet "✓" chips, not buttons. */
function CoveredChips({ labels }: { labels: string[] }) {
  const { t } = useI18n();
  return (
    <ul className="chatx-covered" aria-label={t.booth2.narrativeCovered}>
      {labels.map((l) => (
        <li key={l} className="chatx-covered__chip">
          <Icon name="check" size={20} />
          {l}
        </li>
      ))}
    </ul>
  );
}

/** "Not aldım: X" for screen readers; on screen only X after the check mark (the check already says "noted"). */
function Noted({ value }: { value: string }) {
  const { t } = useI18n();
  return (
    <>
      <span className="pw-sr-only">{t.chat.noted(value)}</span>
      <span aria-hidden="true">{value}</span>
    </>
  );
}

/** How long an announcement stays in the live region; it then leaves, so the page holds each line once. */
export const ANNOUNCE_MS = 4000;

/**
 * Walkthrough item 11: the newest assistant line is said once by a screen reader. The live region holds
 * it only long enough to be announced, then empties: reading the page later finds the line once, in its
 * bubble, not a second time in a hidden copy.
 */
function Announce({ id, text }: { id: number | null; text: string }) {
  const [shown, setShown] = useState<{ id: number | null; on: boolean }>({ id, on: !!text });
  if (shown.id !== id) setShown({ id, on: !!text });
  useEffect(() => {
    if (!shown.on) return;
    const timer = window.setTimeout(() => setShown((s) => ({ ...s, on: false })), ANNOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [shown]);
  return (
    <div className="pw-sr-only" aria-live="polite">
      {shown.on ? text : ""}
    </div>
  );
}
