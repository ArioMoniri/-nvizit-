"use client";
import { flushSync } from "react-dom";
import { Children, isValidElement, useCallback, useEffect, useId, useMemo, useReducer, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Button, ChatBubble, Icon, VoiceOrb, usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import { uploadIntake } from "@/lib/intake";
import type { ConfirmedEntry, Department, ExtractedFact, Mode, Question, SttWord } from "@/lib/schemas";
import { norm } from "@/lib/voiceMatch";
import { Shell } from "@/components/Shell";
import { Dialog } from "@/components/Dialog";
import { CheckDraw } from "@/components/CheckDraw";
import type { ScreenProps } from "@/booth/types";
import { candidateOf, confidentLocal, exampleChips, intentOf, isStepper, isZeroToTen, localCandidates, readNumber, replyYesNo, toldConfirm, valueLabel, type Chip, type Intent } from "./answer";
import { DatePick, OnsetStrip, ScaleRow, Stepper, YesNoCells, isOnset } from "./widgets";
import { asksConfirm, chatReducer, deptName, factDecisions, factValue, factsReady, initialChat, type Candidate, type Copy, type FactsCheck, type Msg, type Phrases } from "./model";
import { Composer, type ComposerHandle, type Outgoing } from "./Composer";
import { EntryChips } from "./EntryChips";
import { ListReplyCard } from "./ListReplyCard";
import { applyToText, displayName, forFixing, hasVague, listKind, toConfirmed, type EntryDraft } from "./entries";
import { askParts, splitTurn } from "./turns";
import { ChatProgress, SpeakerToggle, StopSpeaking } from "./ChatHeader";
import { childModeOf, lowPower, mayCelebrate } from "@/child/childMode";
import { RewardStar } from "@/child/Celebrate";
import { StarPath } from "@/child/StarPath";
import { setAudienceRate } from "@/lib/speechRate";
import { TextSizeToggle } from "@/components/Shell";
import { SpeedControl } from "@/components/SpeedControl";
import { slowDownOnce } from "@/lib/speechRate";
import { StaffCall } from "@/components/StaffCall";
import { DepartmentPicker } from "@/components/DepartmentPicker";
import { useSpeech } from "./useSpeech";
import { chatTiming } from "./timing";
import { AI_POLL_MS, HoldPanel, OrbDock } from "./OrbDock";
import { createPresenceStore } from "@/components/presence";
import { BrandMark } from "@/components/BrandMark";
import { CollectedPanel, useWide, type FixFor } from "./CollectedPanel";
import { RedCoreBanner } from "./RedCoreBanner";

/** A heard word below this probability is "low confidence" (the api checks it; mirrors its threshold). */
const LOW_STT = 0.6;

/** Errors that mean "this api has no interpret endpoint (yet)": read the answer locally instead. */
const offline = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 405 || e.status === 501 || e.code === "network" || e.status >= 500);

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
  const [chat, dispatch] = useReducer(chatReducer, initialChat);
  // Bubbles are spoken by a speech service abroad: only with the AI / abroad consent (owner decision, G14).
  const speechAllowed = consents.includes("ai_processing_cross_border");
  const [speakerChoice, setSpeakerOn] = useState(voiceAllowed);
  const speakerOn = speechAllowed && speakerChoice;
  const [recording, setRecording] = useState(false);
  const [tired, setTired] = useState(false);
  // Bumped to open the staff-call sheet from the conversation ("görevli çağırın").
  const [staffAsk, setStaffAsk] = useState(0);
  const speech = useSpeech(speakerOn, lang, recording);
  const recordIntake = voiceAllowed && booth.features.research_enabled;
  const composer = useRef<ComposerHandle>(null);
  // The orb reads the composer's presence (listening, mic level); a page of its own when none is given.
  const [ownPresence] = useState(createPresenceStore);
  const store = presence ?? ownPresence;
  // The model is still starting at the opening story: a calm hold; the server queues what is said.
  // Once the session's wait ended (`late_read` pending, sim review r7 C2) the booth goes on, never holds again.
  const holding = state.ai?.state === "warming" && !state.ai.late_read && state.screen === "narrative";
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

  // While warming, ask again now and then; `ready` (or `unavailable`: go on without it) ends the hold.
  useEffect(() => {
    if (!holding) return;
    const id = window.setInterval(() => void refresh(), AI_POLL_MS);
    return () => window.clearInterval(id);
  }, [holding, refresh]);

  // Narrative without facts to check: nothing to decide, tell the server so (once).
  const postedFacts = useRef<string | null>(null);
  useEffect(() => {
    if (!factsReady(chat) || chat.facts?.list.length || postedFacts.current === chat.key) return;
    postedFacts.current = chat.key;
    void act((a) => a.confirmations(sessionId, []));
  }, [chat, act, sessionId]);

  /** "Evet, hepsi doğru": every decision in one confirmations call; nothing counted before it. */
  const confirmFacts = (f: FactsCheck) => {
    const decisions = factDecisions(f);
    dispatch({ type: "factsConfirm" });
    void act((a) => a.confirmations(sessionId, decisions)).then((ok) => !ok && dispatch({ type: "settled" }));
  };

  // Newest message in view.
  const end = useRef<HTMLDivElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const toLatest = useCallback(() => end.current?.scrollIntoView?.({ block: "end", behavior: reduced ? "auto" : "smooth" }), [reduced]);
  useEffect(() => {
    toLatest();
  }, [chat.msgs.length, chat.queue.length, chat.ask, chat.waiting, toLatest]);
  // Scrolled back to read: a "newest message" button floats above the composer.
  const [away, setAway] = useState(false);
  const onScroll = () => {
    const el = log.current;
    if (el) setAway(el.scrollHeight - el.scrollTop - el.clientHeight > 160);
  };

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
  /**
   * The words of replies the reader could not read, per question (sim review r7, R7-M1): sent once with
   * that question's answer as `earlier_text`, which the server reads for not knowing ("ben
   * bilmemek", then "hiçbiri" implies no "no") and, since sim review r12, for the told facts and
   * medicines it volunteers and the staff-only residue; never as the answer.
   */
  const [unread] = useState(() => new Map<string, string>());
  /**
   * Owner report 2026-12 ("age 567: ask again"): the server refused a number outside the item's own
   * bounds (422 `value_out_of_range`, every path: typed, voice, a tapped candidate, the RED core). The
   * same question is asked again with the signed "between {min} and {max}" message; nothing is recorded.
   */
  const rangeRefused = (q: Question, e: unknown): { text?: string } | null => {
    if (!(e instanceof ApiError) || e.code !== "value_out_of_range") return null;
    const min = e.bounds?.min ?? q.min;
    const max = e.bounds?.max ?? q.max;
    return min != null && max != null ? { text: t.chat.numberRange(valueLabel(q, min, t, lang), valueLabel(q, max, t, lang)) } : {};
  };
  const submit = async (q: Question, value: unknown, label: string, mode: Mode, skipped = false, said?: string, entries?: ConfirmedEntry[]) => {
    if (chat.fixing && chat.fixing.q.item_id === q.item_id && !skipped) {
      await correct(q, value, label, mode, said);
      return;
    }
    const ts = timestamps.get(q.item_id) ?? new Date().toISOString();
    timestamps.set(q.item_id, ts);
    dispatch({ type: "wait" });
    // The patient's own words go along (never a chip label), so the reply can fill other items (#32).
    const text = !skipped && said?.trim() ? said.trim().slice(0, 2000) : undefined;
    const earlier = !skipped ? unread.get(q.item_id) : undefined;
    let range: { text?: string } | null = null;
    const ok = await act(async (a) => {
      try {
        return await a.answer(sessionId, { item_id: q.item_id, value, mode, client_ts: ts, skipped, ...(text ? { text } : {}), ...(entries?.length && !skipped ? { entries } : {}), ...(earlier ? { earlier_text: earlier } : {}) });
      } catch (e) {
        range = rangeRefused(q, e);
        if (range) return state;
        throw e;
      }
    });
    if (range && copy) return dispatch({ type: "clarify", q, copy, ...(range as { text?: string }) });
    if (ok) unread.delete(q.item_id);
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
    let range: { text?: string } | null = null;
    const ok = await act(async (a) => {
      try {
        return await a.correctAnswer(sessionId, q.item_id, { value, mode, client_ts: ts });
      } catch (e) {
        if (e instanceof ApiError && (e.status === 404 || e.status === 405)) {
          unavailable = true;
          return state;
        }
        range = rangeRefused(q, e);
        if (range) return state;
        throw e;
      }
    });
    if (range) dispatch({ type: "clarify", q, copy, ...(range as { text?: string }) });
    else if (unavailable) dispatch({ type: "fixUnavailable", copy });
    else if (!ok) dispatch({ type: "settled" });
  };

  /**
   * The reader abstained (sim review r4, R4-M1): `not_understood` is posted, never an answer (P2), so the
   * server asks the same item with its signed clarify text where the pack has one; the reducer never
   * shows the same wording twice (the choices or typing are offered instead). A fresh client_ts each
   * time: the per-item one stays for the real answer (idempotency key). The words are not sent.
   */
  const notUnderstood = async (q: Question, mode: Mode) => {
    if (!copy) return;
    dispatch({ type: "wait" });
    const ok = await act((a) => a.answer(sessionId, { item_id: q.item_id, value: "not_understood", mode, client_ts: new Date().toISOString(), skipped: false }));
    if (!ok) dispatch({ type: "clarify", q, copy });
  };

  /**
   * The patient corrected the question's premise ("basim agriyo dedim belim degil" to "Bel ağrınızla
   * birlikte …", live booth 2026-12-12): the apology at once, then the words go with `premise: true`; the
   * server reads them again, records what they tell (checked at the end) and passes the question over or
   * keeps it (a red flag it may not skip). A fresh client_ts: the per-item one stays for a real answer.
   */
  const premise = async (q: Question, text: string, mode: Mode, read: { skip: boolean; noted: string[]; restated?: boolean; site_label?: string | null }) => {
    if (!copy) return;
    dispatch({ type: "premise", q, noted: read.noted, skip: read.skip, copy, restated: read.restated, siteLabel: read.site_label });
    const ok = await act((a) => a.answer(sessionId, { item_id: q.item_id, value: null, mode, client_ts: new Date().toISOString(), skipped: false, premise: true, text: text.trim().slice(0, 2000) }));
    if (!ok) dispatch({ type: "settled" });
  };

  /** The booth's "where" question answered (ONVIZIT_SITE_ASK): the server records the told site and goes on. */
  const answerSite = async (ask: string, keys: string[]) => {
    dispatch({ type: "wait" });
    const ok = await act((a) => a.site(sessionId, ask, keys));
    if (!ok) dispatch({ type: "settled" });
  };

  /** A tapped answer is the patient's own choice: taken at once (a receipt with "Düzelt" follows). */
  const pick = (q: Question, value: unknown, label: string) => {
    if (copy) void submit(q, value, label, "typed");
  };

  /** "Ne demek?", "Neden soruyorsunuz?": a request about the question, never an answer or a confirmation. */
  const onIntent = (q: Question, intent: Intent) => {
    if (!copy) return;
    switch (intent) {
      case "why_asked":
        return dispatch({ type: "guide", q, guide: "why", copy });
      case "not_understood":
        // The first "I did not understand" or "say it again" also slows the voice one stop (once, RB-31).
        slowDownOnce();
        return dispatch({ type: "guide", q, guide: "explain", copy });
      case "repeat":
        slowDownOnce();
        return dispatch({ type: "guide", q, guide: "repeat", copy });
      case "off_topic":
        return dispatch({ type: "guide", q, guide: "unclear", copy });
      case "call_staff":
        dispatch({ type: "guide", q, guide: "repeat", copy });
        return setStaffAsk((n) => n + 1);
      case "remaining": {
        // Pack revision 15 (sign-off item 18): the estimate of the questions left, then the same question.
        const left = state.progress.estimated_total - state.progress.answered;
        return dispatch({ type: "clarify", q, copy, text: left > 0 ? t.chat.remaining(left) : t.chat.fewLeft });
      }
      case "stop":
        if (state.can_finish_early) {
          dispatch({ type: "settled" });
          return setTired(true);
        }
        return dispatch({ type: "guide", q, guide: "repeat", copy });
    }
  };

  /**
   * The patient's own words for a question. A request about the question goes to the guide; an answer
   * is taken at once with a "✓ Not aldım · Düzelt" receipt, never a "Yani …, doğru mu?" read-back: a
   * direct one (exact option, yes/no word, number, date, free text, or the api's `confident`) and a
   * needs_check one alike; the patient checks everything once, on the summary at the end. Only a red
   * flag read from loose words is asked again with its options (never taken unchecked, never a loop).
   */
  const interpret = async (q: Question, text: string, mode: Mode, words?: SttWord[]) => {
    if (!copy) return;
    const local = intentOf(text, t, lang);
    // "yok. ne alakası var" may carry an answer: the api reads it (R2-C3); every other intent is local.
    const current = q.item_id === state.question?.item_id;
    if (local && !(local === "why_asked" && current && q.kind !== "free_text")) return onIntent(q, local);
    if (q.kind === "free_text") return freeText(q, text, mode, words);
    // A number heard with low confidence is never taken locally: the api reads it and it is checked.
    const unsureHeard = mode === "voice" && !!words?.some((w) => (w.p ?? 1) < LOW_STT);
    const sure = unsureHeard ? null : confidentLocal(q, text, t, lang);
    if (sure) return void submit(q, sure.value, sure.label, mode, false, text);
    if (q.kind === "number" || isZeroToTen(q)) {
      const n = readNumber(isZeroToTen(q) ? { ...q, min: 0, max: 10 } : q, text, lang);
      if (n && !n.inRange && q.min != null && q.max != null) {
        dispatch({ type: "clarify", q, copy, text: t.chat.numberRange(valueLabel(q, q.min, t, lang), valueLabel(q, q.max, t, lang)) });
        return;
      }
    }
    let found: Candidate[];
    let redFlag = false;
    // The server's reader saw the words (no local fallback): an empty reading is its abstention.
    let read = false;
    let heardUnsure = false;
    if (q.item_id !== state.question?.item_id) {
      // A correction of an earlier answer: interpret serves the current question only (409
      // question_mismatch), so the words are read locally and checked in the card.
      found = localCandidates(q, text, t, lang);
    } else {
      dispatch({ type: "wait" });
      try {
        const r = await api.interpret(sessionId, q.item_id, text, mode === "voice" ? words : undefined);
        heardUnsure = !!r.stt_unsure;
        if (r.intent === "premise_denied" && r.premise) return void premise(q, text, mode, r.premise);
        const intent = intentOf(text, t, lang, r.intent);
        if (intent) {
          dispatch({ type: "settled" });
          // A clear answer said with "why are you asking?": offer it back, never the same question again.
          const [only] = r.candidates;
          if (intent === "why_asked" && only && r.candidates.length === 1) return dispatch({ type: "whyCheck", q, candidate: candidateOf(only), copy });
          return onIntent(q, intent);
        }
        // "dedim ya …" about what the story told (r10 M7): the told-check, never the same question again.
        const [told] = r.candidates;
        if (r.told_check && told && r.candidates.length === 1) {
          dispatch({ type: "settled" });
          return dispatch({ type: "toldCheck", q, candidate: candidateOf(told), text: r.told_check });
        }
        found = r.candidates.map(candidateOf);
        read = true;
        // "metoklioprit" to the medicine question: yes plus that name, checked on a card first (never taken
        // unseen; a "no" reading is never turned into this).
        const named = r.list_reply;
        if (q.kind === "yes_no" && named?.entries.length && found.every((c) => c.value === "yes")) {
          return dispatch({ type: "listReply", q, said: text, reply: named, mode, copy });
        }
        // Red flags are always needs_check (#31): loose words are never taken for them.
        redFlag = r.candidates.some((c) => c.confirm_explicitly);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          dispatch({ type: "settled" });
          return;
        }
        if (local) {
          dispatch({ type: "settled" });
          return onIntent(q, local);
        }
        found = offline(e) || (e instanceof ApiError && e.code === "question_mismatch") ? localCandidates(q, text, t, lang) : [];
      }
    }
    const multi = q.kind === "multi_choice";
    const answer: Candidate | null = found.length === 0 ? null : multi ? { value: found.map((c) => c.value), label: found.map((c) => c.label).join(", ") } : found.length === 1 ? found[0]! : null;
    if (found.length === 0 && read) unread.set(q.item_id, [unread.get(q.item_id), text.trim()].filter(Boolean).join(" ").slice(-2000));
    if (found.length === 0 && read && q.kind === "yes_no") void notUnderstood(q, mode);
    else if (found.length === 0 || (answer && redFlag)) dispatch({ type: "clarify", q, copy });
    else if (answer && heardUnsure && !multi) dispatch({ type: "heardCheck", q, candidate: answer, copy });
    else if (answer) void submit(q, answer.value, answer.label, mode, false, text);
    else dispatch({ type: "choose", q, candidates: found, copy });
  };

  /**
   * Free text: interpret returns the corrected text (candidate label, else `display`); that is what the
   * receipt shows and what is posted as `value`, the patient's exact words only as `text`. Without
   * interpret (offline, older api) the raw words are posted and the receipt says just "Not aldım".
   */
  const freeText = async (q: Question, text: string, mode: Mode, words?: SttWord[]) => {
    let label = text;
    if (q.item_id === state.question?.item_id) {
      dispatch({ type: "wait" });
      try {
        const r = await api.interpret(sessionId, q.item_id, text, mode === "voice" ? words : undefined);
        const intent = intentOf(text, t, lang, r.intent);
        if (intent) {
          dispatch({ type: "settled" });
          return onIntent(q, intent);
        }
        label = r.candidates[0]?.label.trim() || r.display?.trim() || text;
        // A list answer (medicines, allergies, conditions): no entry is stored unseen, a matched one
        // neither; the patient confirms, corrects or types each first (sim review r5 R5-C2).
        if (r.entries?.length && copy) return dispatch({ type: "entries", q, said: text, display: label, entries: r.entries, mode, copy });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          dispatch({ type: "settled" });
          return;
        }
      }
    }
    void submit(q, label, label, mode, false, text);
  };

  /**
   * "Evet, bu" on a reply card: the yes is posted exactly as a tapped "Evet" (with the patient's words), and the
   * confirmed entries wait for the list step, which shows them instead of asking again.
   */
  const listYes = (a: Extract<NonNullable<typeof chat.ask>, { kind: "listReply" }>, drafts: EntryDraft[]) => {
    composer.current?.cancelRecording();
    hush();
    // Nothing left after "Hayır, düzelteyim" (every name "Bilmiyorum"): no yes is taken; the question again.
    if (!drafts.length) return dispatch({ type: "clarify", q: a.q, copy: copy! });
    const target = a.reply.list_item_id;
    if (target && drafts.length) dispatch({ type: "carry", itemId: target, said: applyToText(a.said, drafts), drafts });
    const names = drafts.map((d) => (d.name ? displayName(d.name, lang) : d.entry.heard || d.entry.said)).join(", ");
    void submit(a.q, "yes", names ? `${t.chat.yes} · ${names}` : t.chat.yes, a.mode, false, a.said);
  };

  /** The list as the patient left it: the text with their corrections, the entries for staff. */
  const submitEntries = (a: Extract<NonNullable<typeof chat.ask>, { kind: "entries" }>, drafts: EntryDraft[]) => {
    composer.current?.cancelRecording();
    hush();
    const value = applyToText(a.display, drafts, t);
    // The list step held only what the yes/no card carried: the patient's tap gets its own bubble (and receipt).
    if (a.settled?.length && !a.entries.length) dispatch({ type: "patient", text: value, via: "chip" });
    void submit(a.q, value, value, a.mode, false, a.said, toConfirmed(drafts));
  };

  /**
   * A reply while a check is pending: yes/no read locally, else by the api's `yes_no` (only set when the
   * whole reply is a yes/no word: "he", "aynen", "yoo"). Never an answer to the current question.
   */
  const checkReply = async (text: string): Promise<"yes" | "no" | null> => {
    const q = state.question;
    if (!q || text.trim().split(/\s+/).length > 3) return null;
    try {
      const r = await api.interpret(sessionId, q.item_id, text);
      return r.yes_no === "yes" || r.yes_no === "no" ? r.yes_no : null;
    } catch {
      return null;
    }
  };

  const chooseDept = (d: Department) => {
    dispatch({ type: "wait" });
    void act((a) => a.department(sessionId, d.code)).then((ok) => dispatch(ok ? { type: "noted", label: null } : { type: "settled" }));
  };

  const booked = state.booked_department ?? state.department;
  const others = booth.departments.filter((d) => d.code !== booked?.code);

  const sendNarrative = (m: Outgoing) => {
    dispatch({ type: "wait" });
    const voice = m.via !== "typed" && !!m.sttRunId;
    void act((api) => api.narrative(sessionId, { text: m.text, source: voice ? "voice" : "typed", stt_run_id: voice ? m.sttRunId : null })).then((ok) =>
      dispatch(ok ? { type: "noted", label: null } : { type: "settled" }),
    );
  };

  /** "Hayır, devam edelim" after a narrative turn (multi-turn narrative api). */
  const finishNarrative = () => {
    if (!copy) return;
    dispatch({ type: "narrativeMore", more: false, copy });
    void act((a) => a.narrativeDone(sessionId)).then((ok) => !ok && dispatch({ type: "settled" }));
  };

  const onSend = async (m: Outgoing) => {
    const a = chat.ask;
    if (!copy) return;
    // The patient spoke: the assistant stops talking at once.
    hush();
    // "Ne alakası var?" is a question back, never a yes (it contains "var").
    const intent = intentOf(m.text, t, lang);
    const pending = a?.kind === "facts" || a?.kind === "narrativeMore" || (a?.kind === "choose" && !!a.check);
    const local = intent ? null : replyYesNo(m.text, t, lang);
    // A yes/no to a read-back is a reply; other words are a new answer.
    dispatch({ type: "patient", text: m.text, via: m.via, reply: pending && local !== null });
    const yn = local ?? (pending && !intent ? await checkReply(m.text) : null);
    const mode: Mode = m.via === "typed" ? "typed" : "voice";
    if (recordIntake && m.via !== "typed" && (state.screen === "narrative" || state.screen === "question" || state.screen === "red_core" || state.screen === "confirm"))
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
      case "narrative":
        sendNarrative(m);
        return;
      case "narrativeMore":
        if (yn === "yes") dispatch({ type: "narrativeMore", more: true, copy });
        else if (yn === "no") finishNarrative();
        else {
          // More of the story straight away.
          dispatch({ type: "narrativeMore", more: true, copy });
          sendNarrative(m);
        }
        return;
      case "facts":
        if (yn === "yes" && chat.facts) confirmFacts(chat.facts);
        else dispatch({ type: "factsHint", copy });
        return;
      case "factEdit":
        dispatch({ type: "factsEditText", text: m.text, copy });
        return;
      case "choose": {
        // "Yani hayır, doğru mu?" (R2-C3): a yes takes the offered answer, a no asks again.
        const [offered] = a.candidates;
        if (a.check && offered && yn === "yes") return pick(a.q, offered.value, offered.label);
        if (a.check && yn === "no") return dispatch({ type: a.heard ? "typeAnswer" : "retry", q: a.q, copy });
        void interpret(a.q, m.text, mode, m.words);
        return;
      }
      case "site":
        // Words instead of a tap: the options stay (a tap answers; the next question's reply is read too).
        return;
      case "entries":
      case "listReply":
        // New words while the list is being checked: read as the answer again.
        void interpret(a.q, m.text, mode, m.words);
        return;
      case "question": {
        // Pack revision 10 (F7): a told-confirm question. "Evet" takes the told value, "Hayır" asks the
        // question itself; any other words are read as the answer to the question.
        const check = asksConfirm(a, a.q) && !intent ? toldConfirm(a.q) : null;
        if (check && local === "yes") return void submit(a.q, check.value, check.label, mode, false, m.text);
        if (check && local === "no") return dispatch({ type: "confirmNo", q: a.q });
        void interpret(a.q, m.text, mode, m.words);
        return;
      }
    }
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
              {others.length > 0 ? <ChipButton quiet onClick={tap(c.deptOther, () => dispatch({ type: "deptChoose", copy }))}>{c.deptOther}</ChipButton> : null}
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
            <ChipGroup label={q.text}>
              {a.site.options.map((k) => (
                <ChipButton key={k} onClick={tap(label(k), () => void answerSite(a.site.ask, [k]))}>
                  {label(k)}
                </ChipButton>
              ))}
            </ChipGroup>
          );
        return (
          <ChipGroup label={q.text}>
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
      case "question":
        return <QuestionChips ask={a} fixing={chat.fixing?.q.item_id === a.q.item_id} onCancel={tap(c.fixCancel, () => dispatch({ type: "fixCancel", copy }))} onPick={(ch) => tap(ch.label, () => (ch.value === undefined ? void interpret(a.q, ch.label, "typed") : pick(a.q, ch.value, ch.label)))()} onToggle={(code) => dispatch({ type: "toggle", code })} onMore={() => dispatch({ type: "more" })} onDone={(labels) => tap(labels, () => void submit(a.q, a.picked, labels, "typed"))()} onOther={() => composer.current?.focus()} onRecall={(words) => composer.current?.insert(words)} onConfirmNo={tap(t.chat.no, () => dispatch({ type: "confirmNo", q: a.q }))} />;
      default:
        return null;
    }
  }

  const typing = !copy || chat.queue.length > 0 || chat.waiting;
  const lastSaid = [...chat.msgs].reverse().find((m) => m.from === "assistant");
  // "Soruyu geç" lives in the composer's "+" (P7): only for the question being asked, never while correcting.
  const skippable = chat.ask?.kind === "question" && chat.ask.q.allow_skip && !chat.fixing ? chat.ask.q : null;
  // The answers sit inside the card that asks (one target); a separate row only if the last word was the patient's.
  const lastMsg = chat.msgs.at(-1);
  const attach = chips && lastMsg?.from === "assistant" ? lastMsg.id : null;
  // Only the latest answer shows "Düzelt" at rest; older ones show it on hover or focus, and any is tapped to fix.
  const latestCard = [...chat.msgs].reverse().find((m) => m.from === "patient" && m.card)?.id ?? null;

  // "Topladığımız bilgiler": shown from the story on (null before a department and on RED).
  const wide = useWide();
  const collected = state.collected && PANEL_SCREENS.has(state.screen) ? state.collected : null;
  /** "Düzelt" from the panel reuses the conversation's own fixes: a receipt's question, or the end-check edit. */
  const fixFor: FixFor = (item) => {
    if (!copy || chat.waiting || chat.fixing) return null;
    if (item.status === "done") {
      const m = [...chat.msgs].reverse().find((x) => x.from === "patient" && x.card?.q?.item_id === item.item_id);
      if (!m || m.from !== "patient" || !m.card || m.card.fix) return null;
      return () => {
        hush();
        dispatch({ type: "reopen", id: m.id, copy });
      };
    }
    if (item.status === "to_check" && chat.ask?.kind === "facts" && chat.facts && !chat.facts.decisions) {
      const fact = chat.facts.list.find((f) => f.item_id === item.item_id);
      if (!fact) return null;
      return () => {
        hush();
        dispatch({ type: "factsEdit", id: fact.fact_id, copy });
        composer.current?.focus();
      };
    }
    return null;
  };

  return (
    <Shell
      layout="chat"
      center={childMode === "off" ? <ChatProgress state={state} /> : <StarPath state={state} mode={childMode} />}
      right={
        <>
          {speech.speaking != null ? <StopSpeaking onStop={speech.stop} /> : null}
          {/* On the RED core staff are already called: the banner holds "stop and wait" and the staff sign-in. */}
          {state.screen === "red_core" ? null : <StaffCall sessionId={sessionId} called={state.staff_call} openKey={staffAsk} />}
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
        <div className="pw-sr-only" aria-live="polite">
          {lastSaid && !holding ? lastSaid.text : ""}
        </div>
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
              {speechAllowed ? <SpeedControl /> : null}
              {speechAllowed ? <SpeakerToggle on={speakerOn} onChange={setSpeakerOn} /> : null}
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
        <BrandMark className="chatx-who__mark" size={26} />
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
function FactsCard({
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
    const label = q.confirm_tr ?? q.text_tr;
    return (
      <ChipGroup
        label={label}
        hint={null}
        widget={<YesNoCells label={label} onPick={(v) => (v === "yes" ? onPick({ key: "yes", label: check.label, value: check.value }) : onConfirmNo())} />}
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
