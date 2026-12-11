import type { Dict, Lang } from "@/i18n";
import { encouragement, type Encouragement } from "@/lib/journey";
import { toggleMulti } from "@/lib/voiceMatch";
import { departmentName } from "@/lib/localize";
import type { Department, ExtractedFact, Mode, Question, Screen, SessionState } from "@/lib/schemas";

/**
 * The conversation as a pure state machine. Server states and patient turns go in; the transcript, the
 * bubbles still to be "typed" and what the assistant is waiting for come out. Side effects (API calls,
 * speech) live in ChatScreen.
 */

export type Phrases = Dict["chat"]["phrases"];

/** Everything the reducer needs to word a bubble, in the session language. */
export interface Copy {
  t: Dict;
  p: Phrases;
  lang: Lang;
  departments: readonly Department[];
  /** Voice consent: the onboarding mentions the microphone. */
  voice: boolean;
}

/** How a patient turn was given: typed, spoken, both, or a tapped chip. */
export type Via = "typed" | "voice" | "mixed" | "chip";

export type Msg =
  | { id: number; from: "assistant"; text: string; sub?: string | null; help?: string | null; why?: string | null; clip?: string | null; question?: boolean }
  | { id: number; from: "patient"; text: string; via: Via; noted?: string | null; card?: FactCard; reply?: boolean };

/**
 * A finished exchange, collapsed: what was asked, what was written down, and how to fix it. With `q` the
 * question reopens inline (`PUT /answers/{item_id}`); `fix` marks one left for the summary (older api).
 */
export interface FactCard {
  label: string;
  value: string;
  q?: Question;
  fix?: boolean;
  /** Corrected mid-interview; `said` holds the patient's words for the new value. */
  corrected?: boolean;
  said?: string;
}

/** A fact card being corrected: its question is asked again; `resume` is the turn put aside meanwhile. */
export interface Fixing {
  id: number;
  q: Question;
  resume: Ask | null;
  /** The corrected answer, once sent and until the server answers. */
  sent: { label: string; said?: string } | null;
}

/** An answer read back to the patient; only a confirmed one is submitted. */
export interface Pending {
  value: unknown;
  label: string;
  mode: Mode;
  /** The patient's own words behind it ("Sizin sözleriniz: …"); none for a tapped chip. */
  quote?: string;
  /** The server read more from the same words ("6 gündür": amount and unit): send them with the answer. */
  related?: boolean;
}

export interface Candidate {
  value: unknown;
  label: string;
  /** The interpret endpoint found values of other items in the same words (`related`). */
  related?: boolean;
}

export type FactDecision = { fact_id: string; decision: "confirm" | "reject" | "edit"; value?: unknown };

export type Ask =
  | { kind: "department"; choosing: boolean }
  | { kind: "narrative" }
  | { kind: "fact"; fact: ExtractedFact }
  | { kind: "factFix"; fact: ExtractedFact }
  | { kind: "factFixConfirm"; fact: ExtractedFact; text: string }
  | { kind: "question"; q: Question; picked: string[]; more: boolean }
  | { kind: "choose"; q: Question; candidates: Candidate[] }
  | { kind: "confirm"; q: Question; answer: Pending };

export interface ChatState {
  /** Shown transcript, oldest first. */
  msgs: Msg[];
  /** Assistant bubbles still being "typed"; revealed one by one. */
  queue: Msg[];
  /** What the assistant waits for; null while a request is in flight or nothing is asked. */
  ask: Ask | null;
  /** A request is in flight (typing indicator, no chips). */
  waiting: boolean;
  /** The ask put aside while waiting; restored if the request fails. */
  held: Ask | null;
  /** Identity of the last server state handled (screen, item, pending facts). */
  key: string | null;
  screen: Screen | null;
  /** Narrative facts confirmed one at a time; decisions are posted together. */
  facts: { list: ExtractedFact[]; i: number; decisions: FactDecision[] } | null;
  /** A fact card reopened with "Düzelt". */
  fixing: Fixing | null;
  cheer: Encouragement;
  next: number;
}

export const initialChat: ChatState = { msgs: [], queue: [], ask: null, waiting: false, held: null, key: null, screen: null, facts: null, fixing: null, cheer: "start", next: 1 };

export type ChatEvent =
  | { type: "server"; state: SessionState; copy: Copy }
  | { type: "reveal" }
  | { type: "patient"; text: string; via: Via; reply?: boolean }
  | { type: "say"; text: string }
  | { type: "wait" }
  | { type: "settled" }
  | { type: "noted"; label: string | null; q?: Question }
  | { type: "fixLater"; id: number; copy: Copy }
  | { type: "reopen"; id: number; copy: Copy }
  | { type: "fixCancel"; copy: Copy }
  | { type: "fixSent"; label: string; said?: string }
  | { type: "fixUnavailable"; copy: Copy }
  | { type: "deptChoose"; copy: Copy }
  | { type: "deptPick"; copy: Copy }
  | { type: "confirm"; q: Question; answer: Pending; copy: Copy; choice: boolean }
  | { type: "choose"; q: Question; candidates: Candidate[]; copy: Copy }
  | { type: "clarify"; q: Question; copy: Copy; text?: string }
  | { type: "retry"; q: Question; copy: Copy }
  | { type: "toggle"; code: string }
  | { type: "more" }
  | { type: "factDecide"; decision: "confirm" | "reject"; copy: Copy }
  | { type: "factFix"; copy: Copy }
  | { type: "factFixText"; text: string; copy: Copy }
  | { type: "factFixed"; copy: Copy };

/** Screens shown as the conversation. */
export const CHAT_SCREENS: ReadonlySet<Screen> = new Set(["department", "narrative", "confirm", "question"]);

/** Same key, same turn: a repeated state (e.g. after POST /mode) adds nothing. */
export function stateKey(s: SessionState): string {
  return [s.screen, s.question?.item_id ?? "", s.pending_confirmations.map((f) => f.fact_id).join(",")].join("|");
}

/** Facts worth asking about: only those with evidence in what the patient said. */
export function factsToConfirm(facts: readonly ExtractedFact[]): ExtractedFact[] {
  return facts.filter((f) => f.spans.length > 0 && (f.source_text_ref === undefined || f.source_text_ref === "narrative"));
}

/** First letter lower-cased for read-backs ("Yani evet, …"), unless the label starts with an acronym. */
export function lowerFirst(s: string, lang: Lang): string {
  const [a = "", b = ""] = [...s];
  if (!a || (b && b.toLocaleUpperCase(lang) === b && b.toLocaleLowerCase(lang) !== b)) return s;
  return a.toLocaleLowerCase(lang) + s.slice(a.length);
}

function bubble(st: ChatState, text: string, extra: Partial<Extract<Msg, { from: "assistant" }>> = {}): [ChatState, Msg] {
  return [{ ...st, next: st.next + 1 }, { id: st.next, from: "assistant", text, ...extra }];
}

/** Queues assistant bubbles (typed out one by one by the view). */
function say(st: ChatState, ...items: (string | Partial<Extract<Msg, { from: "assistant" }>> & { text: string })[]): ChatState {
  let s = st;
  const out: Msg[] = [];
  for (const it of items) {
    const [n, m] = typeof it === "string" ? bubble(s, it) : bubble(s, it.text, it);
    s = n;
    out.push(m);
  }
  return { ...s, queue: [...s.queue, ...out] };
}

function questionAsk(q: Question): Ask {
  return { kind: "question", q, picked: [], more: false };
}

function askDepartment(st: ChatState, state: SessionState, copy: Copy): ChatState {
  const booked = state.booked_department ?? state.department;
  if (booked) return { ...say(st, copy.t.chat.deptBooked(deptName(booked, copy.lang))), ask: { kind: "department", choosing: false } };
  if (copy.departments.length === 0) return { ...say(st, copy.p.staff_coming), ask: null };
  return { ...say(st, copy.t.chat.deptChoose), ask: { kind: "department", choosing: true } };
}

/** Department name in the session language (`names`), Turkish otherwise. */
export const deptName = departmentName;

function factBubble(st: ChatState, f: ExtractedFact, copy: Copy): ChatState {
  return say(st, copy.t.chat.factCheck(f.label_tr, lowerFirst(f.value_tr, copy.lang)));
}

/** The next fact to confirm, or no ask once every fact has a decision (ChatScreen posts them). */
function nextFact(st: ChatState, copy: Copy): ChatState {
  const f = st.facts;
  if (!f) return st;
  const fact = f.list[f.i];
  if (!fact) return { ...say(st, copy.p.ack_short_2), ask: null, waiting: true };
  return { ...factBubble(st, fact, copy), ask: { kind: "fact", fact } };
}

/** The question asked as a bubble (with its help and spoken clip). */
function questionBubble(st: ChatState, q: Question): ChatState {
  return say(st, { text: q.text_tr, help: q.help_tr, clip: q.clip_url, question: true, ...(q.why_tr ? { why: q.why_tr } : {}) });
}

/** The index of the patient's latest answer (not a "Evet, doğru" reply), or -1. */
function lastAnswer(msgs: readonly Msg[], after = 0): number {
  for (let i = msgs.length - 1; i >= 0; i -= 1) {
    const m = msgs[i]!;
    if (m.id <= after) return -1;
    if (m.from === "patient" && !m.reply && !m.card) return i;
  }
  return -1;
}

/** The server took a correction: the card shows the new value, the patient's new words get their ✓. */
function applyFix(st: ChatState, f: Fixing, sent: NonNullable<Fixing["sent"]>, copy: Copy): ChatState {
  const msgs = st.msgs.map((m) =>
    m.id === f.id && m.from === "patient" && m.card ? { ...m, card: { ...m.card, value: sent.label, corrected: true, fix: false, said: sent.said } } : m,
  );
  const i = lastAnswer(msgs, f.id);
  const m = msgs[i];
  if (m && m.from === "patient") msgs[i] = { ...m, noted: sent.label };
  return say({ ...st, msgs, fixing: null }, copy.t.chat.fixDone);
}

/** Back to the turn that was put aside for the correction. */
function resumeAfterFix(st: ChatState, resume: Ask | null, fallback: Ask | null, copy: Copy): ChatState {
  const ask = resume ?? fallback;
  let s = say(st, copy.t.chat.fixBack);
  if (ask?.kind === "question") s = questionBubble(s, ask.q);
  return { ...s, waiting: false, held: null, ask };
}

function onServer(st0: ChatState, state: SessionState, copy: Copy): ChatState {
  const key = stateKey(state);
  const { t, p } = copy;
  let st = st0;
  const f = st.fixing;
  if (f?.sent && st.waiting) {
    // The answer to a correction (PUT): same turn → back to it; a new turn (eligibility changed) → go on.
    st = applyFix(st, f, f.sent, copy);
    if (key === st.key) return resumeAfterFix(st, f.resume, lastAsk(st, state, copy), copy);
  }
  if (key === st.key) {
    // The server kept us on the same turn (answer not taken): ask again, kindly.
    if (!st.waiting) return st;
    const q = state.question;
    if (state.screen === "question" && q) return { ...say(st, p.clarify), waiting: false, held: null, ask: questionAsk(q) };
    return { ...st, waiting: false, held: null, ask: lastAsk(st, state, copy) };
  }
  const prev = st.screen;
  let s: ChatState = { ...st, key, screen: state.screen, waiting: false, ask: null, held: null, fixing: null };
  if (st.key === null) {
    if (state.screen === "department" || state.screen === "narrative") s = say(s, p.greeting, p.how_it_works, copy.voice ? p.voice_or_type : t.chat.typeOnly);
    else if (CHAT_SCREENS.has(state.screen)) s = say(s, t.chat.resume);
  }
  switch (state.screen) {
    case "department":
      return askDepartment(s, state, copy);
    case "narrative":
      return { ...say(s, t.chat.notEmergency, { text: p.narrative_prompt, sub: t.chat.narrativeExamples }), ask: { kind: "narrative" } };
    case "confirm": {
      if (prev === "narrative") s = say(s, p.ack_short_1);
      const list = factsToConfirm(state.pending_confirmations);
      s = { ...s, facts: { list, i: 0, decisions: [] } };
      if (list.length === 0) return { ...s, waiting: true };
      return nextFact(say(s, t.chat.factIntro), copy);
    }
    case "question": {
      const q = state.question;
      if (!q) return s;
      const level = encouragement(state.progress.answered, state.progress.fraction);
      if (prev && prev !== "question") {
        if (prev === "narrative") s = say(s, p.ack_short_1);
        s = say(s, p.transition_questions);
      } else if (prev === "question" && level !== st.cheer && (level === "half" || level === "almost")) {
        s = say(s, t.chat.cheer[level]);
      }
      s = questionBubble(s, q);
      return { ...s, cheer: level, ask: questionAsk(q) };
    }
    default:
      return s;
  }
}

/** Re-arms the current turn after a failed request (the error toast says what happened). */
function lastAsk(st: ChatState, state: SessionState, copy: Copy): Ask | null {
  if (state.screen === "department") return { kind: "department", choosing: !(state.booked_department ?? state.department) || copy.departments.length === 0 };
  if (state.screen === "narrative") return { kind: "narrative" };
  if (state.screen === "question" && state.question) return questionAsk(state.question);
  const fact = st.facts?.list[st.facts.i];
  return fact ? { kind: "fact", fact } : null;
}

/** Shows every queued bubble at once (the patient spoke up while the assistant was still "typing"). */
function flush(st: ChatState): ChatState {
  return st.queue.length ? { ...st, msgs: [...st.msgs, ...st.queue], queue: [] } : st;
}

export function chatReducer(st: ChatState, e: ChatEvent): ChatState {
  switch (e.type) {
    case "server":
      return onServer(st, e.state, e.copy);
    case "reveal": {
      const [first, ...rest] = st.queue;
      return first ? { ...st, msgs: [...st.msgs, first], queue: rest } : st;
    }
    case "patient": {
      const s = flush(st);
      const m: Msg = { id: s.next, from: "patient", text: e.text, via: e.via, ...(e.reply ? { reply: true } : {}) };
      return { ...s, next: s.next + 1, msgs: [...s.msgs, m] };
    }
    case "say":
      return say(st, e.text);
    case "wait":
      return { ...st, waiting: true, held: st.ask ?? st.held, ask: null };
    case "settled":
      // A request failed: the turn comes back as it was (the error toast says what happened).
      return { ...st, waiting: false, ask: st.ask ?? st.held, held: null, fixing: st.fixing ? { ...st.fixing, sent: null } : null };
    case "noted": {
      // The answer itself, not the "Evet, doğru" that confirmed it.
      const i = lastAnswer(st.msgs);
      const m = st.msgs[i];
      if (!m || m.from !== "patient") return st;
      const msgs = [...st.msgs];
      msgs[i] = { ...m, noted: e.label ?? "", card: e.q && e.label ? { label: e.q.text_tr, value: e.label, q: e.q } : m.card };
      return { ...st, msgs };
    }
    case "fixLater": {
      const msgs = st.msgs.map((m) => (m.id === e.id && m.from === "patient" && m.card ? { ...m, card: { ...m.card, fix: true } } : m));
      return say({ ...st, msgs }, e.copy.t.chat.fixLater);
    }
    case "reopen": {
      // "Düzelt" on a fact card: its question again, inline; the current turn waits.
      const card = st.msgs.find((m) => m.id === e.id);
      if (st.waiting || st.fixing || !card || card.from !== "patient" || !card.card) return st;
      if (!card.card.q) return chatReducer(st, { type: "fixLater", id: e.id, copy: e.copy });
      const q = card.card.q;
      const s = questionBubble(say(flush(st), e.copy.t.chat.fixReopen), q);
      return { ...s, ask: questionAsk(q), fixing: { id: e.id, q, resume: st.ask, sent: null } };
    }
    case "fixCancel": {
      const f = st.fixing;
      if (!f || st.waiting) return st;
      return resumeAfterFix({ ...st, fixing: null }, f.resume, null, e.copy);
    }
    case "fixSent":
      return st.fixing ? { ...st, waiting: true, held: st.ask ?? st.held, ask: null, fixing: { ...st.fixing, sent: { label: e.label, said: e.said } } } : st;
    case "fixUnavailable": {
      // An api without corrections: the answer is fixed in the summary, as before.
      const f = st.fixing;
      if (!f) return st;
      const s = chatReducer({ ...st, fixing: null }, { type: "fixLater", id: f.id, copy: e.copy });
      return { ...s, waiting: false, held: null, ask: f.resume };
    }
    case "deptChoose":
      return { ...say(st, e.copy.t.chat.deptChoose), ask: { kind: "department", choosing: true } };
    case "deptPick":
      return { ...say(st, e.copy.t.chat.deptPick), ask: st.ask };
    case "confirm": {
      const { t, p, lang } = e.copy;
      // "Yani terleme, bulantı, doğru mu?": each listed answer reads as part of the sentence.
      const spoken = e.answer.label
        .split(", ")
        .map((l) => lowerFirst(l, lang))
        .join(", ");
      const text = e.choice ? t.chat.confirmChoice(e.answer.label) : t.chat.confirmAnswer(p.confirm_prefix, spoken);
      return { ...say(st, text), waiting: false, ask: { kind: "confirm", q: e.q, answer: e.answer } };
    }
    case "choose":
      return { ...say(st, e.copy.t.chat.choose), waiting: false, ask: { kind: "choose", q: e.q, candidates: e.candidates } };
    case "clarify":
      return { ...say(st, e.text ?? e.copy.p.clarify), waiting: false, ask: questionAsk(e.q) };
    case "retry":
      return { ...say(st, e.copy.t.chat.retry), waiting: false, ask: questionAsk(e.q) };
    case "toggle": {
      const a = st.ask;
      if (a?.kind !== "question") return st;
      return { ...st, ask: { ...a, picked: toggleMulti(a.picked, e.code) } };
    }
    case "more": {
      const a = st.ask;
      return a?.kind === "question" ? { ...st, ask: { ...a, more: true } } : st;
    }
    case "factDecide": {
      const a = st.ask;
      if (a?.kind !== "fact" || !st.facts) return st;
      const facts = { ...st.facts, i: st.facts.i + 1, decisions: [...st.facts.decisions, { fact_id: a.fact.fact_id, decision: e.decision }] };
      return nextFact({ ...st, facts }, e.copy);
    }
    case "factFix": {
      const a = st.ask;
      if (a?.kind !== "fact" && a?.kind !== "factFixConfirm") return st;
      return { ...say(st, e.copy.t.chat.factFixPrompt), ask: { kind: "factFix", fact: a.fact } };
    }
    case "factFixText": {
      const a = st.ask;
      if (a?.kind !== "fact" && a?.kind !== "factFix" && a?.kind !== "factFixConfirm") return st;
      return { ...say(st, e.copy.t.chat.factFixConfirm(e.text)), ask: { kind: "factFixConfirm", fact: a.fact, text: e.text } };
    }
    case "factFixed": {
      const a = st.ask;
      if (a?.kind !== "factFixConfirm" || !st.facts) return st;
      const d: FactDecision = { fact_id: a.fact.fact_id, decision: "edit", value: { text: a.text } };
      return nextFact({ ...st, facts: { ...st.facts, i: st.facts.i + 1, decisions: [...st.facts.decisions, d] } }, e.copy);
    }
  }
}

/** All facts decided and not yet posted. */
export function factsReady(st: ChatState): boolean {
  return st.screen === "confirm" && !!st.facts && st.facts.i >= st.facts.list.length;
}
