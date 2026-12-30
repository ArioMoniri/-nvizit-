"use client";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type RefObject } from "react";
import { useI18n } from "@/i18n/context";
import { api, ApiError, type LocaliseAnswer } from "@/lib/api";
import { uploadIntake } from "@/lib/intake";
import type { ConfirmedEntry, Department, Interpretation, Mode, Question, SttWord } from "@/lib/schemas";
import { norm } from "@/lib/voiceMatch";
import type { ScreenProps } from "@/booth/types";
import { candidateOf, confidentLocal, intentOf, isZeroToTen, localCandidates, readNumber, replyYesNo, isPlainYes, isPartCheck, toldConfirm, valueLabel, type Intent } from "./answer";
import { asksConfirm, chatReducer, deptName, factDecisions, factsReady, initialChat, type Ask, type Candidate, type Copy, type FactsCheck, type Phrases } from "./model";
import type { Outgoing } from "./Composer";
import { applyToText, displayName, toConfirmed, type EntryDraft } from "./entries";
import { slowDownOnce } from "@/lib/speechRate";
import { AI_POLL_MS } from "./OrbDock";
import type { FixFor } from "./CollectedPanel";

/** A heard word below this probability is "low confidence" (the api checks it; mirrors its threshold). */
const LOW_STT = 0.6;

/** Errors that mean "this api has no interpret endpoint (yet)": read the answer locally instead. */
const offline = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 405 || e.status === 501 || e.code === "network" || e.status >= 500);

/** The closing question for the doctor (owner decision 106; the api's `closing_question.ASKED_ID`). */
export const CLOSING_QUESTION_ID = "dq-1";
export const isClosingQuestion = (q: { item_id: string }): boolean => q.item_id === CLOSING_QUESTION_ID;

/** What the conversation asks of the view that shows it (the chat page or the stage). */
export interface ConversationIo {
  /** The assistant stops talking at once. */
  hush: () => void;
  /** A recording in progress is dropped (a tapped answer replaces it). */
  cancelRecording: () => void;
  /** The patient is about to use their own words: the text field takes focus. */
  focus: () => void;
  /** "Yoruldum" said in the conversation: the finish-early question opens. */
  tired: () => void;
}

/**
 * The conversation's controller (department → narrative → facts → questions): the pure reducer plus every
 * side effect on the booth API. Views differ (the chat page, the stage with the host); what is asked, what
 * is posted and when is the same for both. The server still decides what comes next.
 */
export function useConversation(
  { sessionId, state, booth, act, refresh, voiceAllowed, phrases }: Pick<ScreenProps, "sessionId" | "state" | "booth" | "act" | "refresh" | "voiceAllowed"> & { phrases: Phrases | null },
  io: RefObject<ConversationIo>,
  /** How long a queued assistant line is "typed" before it shows. */
  typingMs: number,
) {
  const { t, lang } = useI18n();
  const [chat, dispatch] = useReducer(chatReducer, initialChat);
  const [recording, setRecording] = useState(false);
  const recordIntake = voiceAllowed && booth.features.research_enabled;
  // The model is still starting at the opening story: a calm hold; the server queues what is said.
  // Once the session's wait ended (`late_read` pending, sim review r7 C2) the booth goes on, never holds again.
  const holding = state.ai?.state === "warming" && !state.ai.late_read && state.screen === "narrative";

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
    const id = window.setTimeout(() => dispatch({ type: "reveal" }), typingMs);
    return () => window.clearTimeout(id);
  }, [chat.queue, typingMs]);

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
  const premise = async (q: Question, text: string, mode: Mode, read: { skip: boolean; noted: string[]; restated?: boolean; site_label?: string | null; confirm?: boolean }) => {
    if (!copy) return;
    dispatch({ type: "premise", q, noted: read.noted, skip: read.skip, copy, restated: read.restated, siteLabel: read.site_label, confirm: read.confirm });
    const ok = await act((a) => a.answer(sessionId, { item_id: q.item_id, value: null, mode, client_ts: new Date().toISOString(), skipped: false, premise: true, text: text.trim().slice(0, 2000) }));
    if (!ok) dispatch({ type: "settled" });
  };

  /** The booth's "where" question answered (ONVIZIT_SITE_ASK): the server records the told site and goes on. */
  const answerSite = async (ask: string, keys: string[]) => {
    dispatch({ type: "wait" });
    const ok = await act((a) => a.site(sessionId, ask, keys));
    if (!ok) dispatch({ type: "settled" });
  };

  /** RB-58/59/60: the place question answered (a tap, words, "not sure" or a yes/no); the server goes on. */
  const answerPlace = async (body: LocaliseAnswer) => {
    dispatch({ type: "wait" });
    const ok = await act((a) => a.localise(sessionId, body));
    if (!ok) dispatch({ type: "settled" });
  };

  /** A tapped answer is the patient's own choice: taken at once (a receipt with "Düzelt" follows). */
  const pick = (q: Question, value: unknown, label: string) => {
    if (copy) void submit(q, value, label, "typed");
  };

  /**
   * Owner decisions 98, 99: a side question ("bu ciddi mi?", "ilacımı içebilir miyim?"), an off-topic remark
   * or a restated complaint is no answer: Vela's reply (the off-screen voice, never Vida) (the pod's checked variation, else the signed
   * line) or the acknowledgement, then the same question. True when the reply was handled here.
   */
  const sideReply = (q: Question, r: Interpretation): boolean => {
    if (!copy) return false;
    if (r.intent === "restated") {
      dispatch({ type: "settled" });
      dispatch({ type: "restated", q, copy });
      return true;
    }
    const side = r.side;
    if (!side || (r.intent !== "side_question" && r.intent !== "off_topic")) return false;
    const signed = (copy.t.dialogue as Record<string, unknown>)[side.phrase_id];
    const line = (lang === "tr" && side.text?.trim()) || (typeof signed === "string" ? signed : copy.t.dialogue.side_reply_1);
    dispatch({ type: "settled" });
    // Sim review r25 D4: an answer said beside the side question is read back to confirm, never dropped.
    const [only] = r.intent === "side_question" && r.candidates.length === 1 ? r.candidates : [];
    const returns = side.phrase_id !== "off_topic_redirect";
    dispatch({ type: "side", q, text: line, copy, returns, ...(only ? { candidate: candidateOf(only) } : {}) });
    return true;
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
      case "remaining": {
        // Pack revision 15 (sign-off item 18): the estimate of the questions left, then the same question.
        const left = state.progress.estimated_total - state.progress.answered;
        return dispatch({ type: "clarify", q, copy, text: left > 0 ? t.chat.remaining(left) : t.chat.fewLeft });
      }
      case "stop":
        if (state.can_finish_early) {
          dispatch({ type: "settled" });
          return io.current.tired();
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
  // `checkShown`: the reply is to the check of a told "no" ("Anlattığınıza göre ateş yok, doğru mu?"); the
  // server reads it (a yes word there is the told "no"), never the local exact-word catch.
  const interpret = async (q: Question, text: string, mode: Mode, words?: SttWord[], checkShown = false) => {
    if (!copy) return;
    // Kit 3f.2d (C-SIM finding 5): the closing question for the doctor (owner decision 106) is never read: its
    // words are never a clinical answer, a guide request or a side question, and /interpret serves only the
    // engine's own question (409 question_mismatch for it). They go straight to /answers, which keeps them for
    // the summary board and the pre-visit record ("yok" and the like are read there as nothing to ask).
    if (isClosingQuestion(q)) return void submit(q, text, text, mode, false, text);
    const local = intentOf(text, t, lang);
    // "yok. ne alakası var" may carry an answer: the api reads it (R2-C3); every other intent is local.
    const current = q.item_id === state.question?.item_id;
    if (local && !(local === "why_asked" && current && q.kind !== "free_text")) return onIntent(q, local);
    if (q.kind === "free_text") return freeText(q, text, mode, words);
    // A number heard with low confidence is never taken locally: the api reads it and it is checked.
    const unsureHeard = mode === "voice" && !!words?.some((w) => (w.p ?? 1) < LOW_STT);
    const sure = unsureHeard || checkShown ? null : confidentLocal(q, text, t, lang);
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
        const r = await api.interpret(sessionId, q.item_id, text, mode === "voice" ? words : undefined, checkShown);
        heardUnsure = !!r.stt_unsure;
        if (r.intent === "premise_denied" && r.premise) return void premise(q, text, mode, r.premise);
        if (sideReply(q, r)) return;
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
        if (sideReply(q, r)) return;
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
    io.current.cancelRecording();
    io.current.hush();
    // Nothing left after "Hayır, düzelteyim" (every name "Bilmiyorum"): no yes is taken; the question again.
    if (!drafts.length) return dispatch({ type: "clarify", q: a.q, copy: copy! });
    const target = a.reply.list_item_id;
    if (target && drafts.length) dispatch({ type: "carry", itemId: target, said: applyToText(a.said, drafts), drafts });
    const names = drafts.map((d) => (d.name ? displayName(d.name, lang) : d.entry.heard || d.entry.said)).join(", ");
    void submit(a.q, "yes", names ? `${t.chat.yes} · ${names}` : t.chat.yes, a.mode, false, a.said);
  };

  /** The list as the patient left it: the text with their corrections, the entries for staff. */
  const submitEntries = (a: Extract<NonNullable<typeof chat.ask>, { kind: "entries" }>, drafts: EntryDraft[]) => {
    io.current.cancelRecording();
    io.current.hush();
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
    io.current.hush();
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
      case "place": {
        // RB-58/59/60: the spoken or typed place ("sağ şakağımda", "iki tarafı da") is read by the server; a yes/no
        // answers a question the place opened, or confirms a told place.
        const pl = a.place;
        if (pl.kind === "question") {
          if (yn) void answerPlace({ area: null, question_id: pl.question_id, value: yn });
          return;
        }
        void answerPlace({ area: pl.area, question_id: null, text: m.text });
        return;
      }
      case "entries":
      case "listReply":
        // New words while the list is being checked: read as the answer again.
        void interpret(a.q, m.text, mode, m.words);
        return;
      case "question": {
        // Pack revision 10 (F7): a told-confirm question. "Evet" takes the told value, "Hayır" asks the
        // question itself; any other words are read as the answer to the question.
        const check = asksConfirm(a, a.q) && !intent ? toldConfirm(a.q) : null;
        // Review of pack revision 22 (SC8): the check of a told "no" is decided locally only by the plain
        // yes word ("evet"); dialect and other yes words ("he", "var", "aynen öyle") go to the server.
        const absent = !!check && a.q.kind === "yes_no" && check.value === "no";
        const plainYes = !absent || isPlainYes(m.text, t, lang);
        if (check && local === "yes" && plainYes) return void submit(a.q, check.value, check.label, mode, false, m.text);
        if (check && local === "no") return isPartCheck(a.q) ? void submit(a.q, "no", t.chat.no, mode, false, m.text) : dispatch({ type: "confirmNo", q: a.q });
        void interpret(a.q, m.text, mode, m.words, absent);
        return;
      }
    }
  };

  /** "Düzelt" from the panel reuses the conversation's own fixes: a receipt's question, or the end-check edit. */
  const fixFor: FixFor = (item) => {
    if (!copy || chat.waiting || chat.fixing) return null;
    if (item.status === "done") {
      const m = [...chat.msgs].reverse().find((x) => x.from === "patient" && x.card?.q?.item_id === item.item_id);
      if (!m || m.from !== "patient" || !m.card || m.card.fix) return null;
      return () => {
        io.current.hush();
        dispatch({ type: "reopen", id: m.id, copy });
      };
    }
    if (item.status === "to_check" && chat.ask?.kind === "facts" && chat.facts && !chat.facts.decisions) {
      const fact = chat.facts.list.find((f) => f.item_id === item.item_id);
      if (!fact) return null;
      return () => {
        io.current.hush();
        dispatch({ type: "factsEdit", id: fact.fact_id, copy });
        io.current.focus();
      };
    }
    return null;
  };
  // "Soruyu geç": only for the question being asked, never while correcting.
  const skippable = chat.ask?.kind === "question" && chat.ask.q.allow_skip && !chat.fixing ? chat.ask.q : null;

  return { chat, dispatch, copy, holding, recording, recordIntake, onRecording, confirmFacts, submit, pick, interpret, answerSite, answerPlace, listYes, submitEntries, chooseDept, booked, others, finishNarrative, onSend, fixFor, skippable };
}

export type Conversation = ReturnType<typeof useConversation>;
export type AskOf<K extends Ask["kind"]> = Extract<Ask, { kind: K }>;
