import type { Dict, Lang } from "@/i18n";
import { encouragement, type Encouragement } from "@/lib/journey";
import { toggleMulti } from "@/lib/voiceMatch";
import { departmentName } from "@/lib/localize";
import type { Department, ExtractedFact, ListEntry, ListReply, Localise, Mode, Question, Screen, SessionState, SiteAsk } from "@/lib/schemas";
import { toldConfirm } from "./answer";
import { replyName, type EntryDraft } from "./entries";
import { READBACK_OLD_FORM } from "./readback";

/**
 * The conversation as a pure state machine. Server states and patient turns go in; the transcript, the
 * bubbles still to be "typed" and what the assistant is waiting for come out. Side effects (API calls,
 * speech) live in ChatScreen. Every assistant word is fixed app text, a signed phrase or a signed pack
 * field: never the patient's own words and never model text.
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
  | { id: number; from: "assistant"; text: string; sub?: string | null; help?: string | null; why?: string | null; clip?: string | null; question?: boolean; silent?: boolean; by?: "vela"; notes?: boolean; ack?: boolean }
  | { id: number; from: "patient"; text: string; via: Via; noted?: string | null; card?: FactCard; reply?: boolean };

/**
 * A finished exchange: what was written down and how to fix it (the receipt under the patient's
 * bubble). With `q` the question reopens inline (`PUT /answers/{item_id}`); `fix` marks one left for
 * the summary (older api).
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

export interface Candidate {
  value: unknown;
  label: string;
}

export type FactDecision = { fact_id: string; decision: "confirm" | "reject" | "edit"; value?: unknown };

/** What the guide says about the current question (never an answer, never confirms anything). */
export type Guide = "why" | "explain" | "repeat" | "unclear";

export type Ask =
  | { kind: "department"; choosing: boolean }
  | { kind: "narrative" }
  | { kind: "narrativeMore"; covered: string[]; left: number | null }
  | { kind: "facts" }
  | { kind: "factEdit"; fact: ExtractedFact }
  /** `plain`: a told-confirm question the patient answered "Hayır" to, now asked as itself (F7). */
  /** `offer` (sim review r25 U1): the second unread reply to this question; the answer buttons are shown, also while typing. */
  | { kind: "question"; q: Question; picked: string[]; more: boolean; plain?: boolean; offer?: boolean }
  | { kind: "choose"; q: Question; candidates: Candidate[]; check?: boolean; heard?: boolean }
  /** A list answer's medicines/allergies/conditions to confirm, correct or type (medicine capture). */
  | { kind: "entries"; q: Question; said: string; display: string; entries: ListEntry[]; voice: boolean; mode: Mode; settled?: EntryDraft[] }
  /** A yes/no reply that named list entries ("metoklioprit"): "Metoklopramid mi?" with "Evet, bu" / "Hayır, düzelteyim". */
  | { kind: "listReply"; q: Question; said: string; reply: ListReply; mode: Mode; fixing: boolean }
  /** The booth's own "where" question (ONVIZIT_SITE_ASK, draft texts): option keys, the ones picked so far. */
  | { kind: "site"; site: SiteAsk; picked: string[] }
  /** RB-58/59/60: the place question (body map or tiles, signed server texts) and the regions picked so far. */
  | { kind: "place"; place: Localise; picked: string[] };

/** Entries the patient confirmed on a yes/no question's card, waiting for their list step (shown there, not asked again). */
export interface Carry {
  said: string;
  drafts: EntryDraft[];
}

/** Narrative facts checked together in one card; `decisions` is set once the patient confirms the card. */
export interface FactsCheck {
  list: ExtractedFact[];
  rejected: string[];
  /** fact_id → the patient's corrected words (shown in the card, sent as an `edit`; never spoken). */
  edits: Record<string, string>;
  decisions: FactDecision[] | null;
}

export interface ChatState {
  /** Pending fact ids already announced (narrative or "Cevabınızdan not aldım"). */
  seenFacts: string[];
  /** Topics whose "X hakkında birkaç şey daha soracağım." lead-in was already said (once per session). */
  aboutSaid?: string[];
  /** Pack revision 23 (extra O-1): the family-block bridge was said (once per session). */
  familyBridged?: boolean;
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
  facts: FactsCheck | null;
  /** A fact card reopened with "Düzelt". */
  fixing: Fixing | null;
  cheer: Encouragement;
  /** The last question asked (for context lead-ins). */
  asked: Question | null;
  next: number;
  /** List item id → entries confirmed on its yes/no question's card (e.g. medicine_list ← current_medicines). */
  carry?: Record<string, Carry>;
  /** A correction of the question's premise was apologised for and posted; the server's answer is awaited. */
  premise?: { item: string; restated?: boolean } | null;
  /** Sim review r25 U1: the question whose replies went unread, and how many in a row. */
  unread?: { item: string; n: number } | null;
  /** The answered count of the last question state seen: an acknowledgement only for a new answer (owner 2026-12-24). */
  answered?: number;
}

export const initialChat: ChatState = { seenFacts: [], msgs: [], queue: [], ask: null, waiting: false, held: null, key: null, screen: null, facts: null, fixing: null, cheer: "start", asked: null, next: 1, carry: {} };

export type ChatEvent =
  | { type: "server"; state: SessionState; copy: Copy }
  | { type: "reveal" }
  | { type: "patient"; text: string; via: Via; reply?: boolean }
  | { type: "say"; text: string }
  /** RB-47: the answerer changed from the menu: one line says so, then the question in the new wording. */
  | { type: "answerer"; note: string; state: SessionState }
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
  | { type: "choose"; q: Question; candidates: Candidate[]; copy: Copy }
  | { type: "clarify"; q: Question; copy: Copy; text?: string }
  | { type: "guide"; q: Question; guide: Guide; copy: Copy }
  | { type: "whyCheck"; q: Question; candidate: Candidate; copy: Copy }
  | { type: "toldCheck"; q: Question; candidate: Candidate; text: string }
  | { type: "entries"; q: Question; said: string; display: string; entries: ListEntry[]; mode: Mode; copy: Copy }
  | { type: "heardCheck"; q: Question; candidate: Candidate; copy: Copy }
  | { type: "listReply"; q: Question; said: string; reply: ListReply; mode: Mode; copy: Copy }
  | { type: "listFix" }
  | { type: "carry"; itemId: string; said: string; drafts: EntryDraft[] }
  | { type: "typeAnswer"; q: Question; copy: Copy }
  | { type: "retry"; q: Question; copy: Copy }
  | { type: "toggle"; code: string }
  | { type: "more" }
  | { type: "narrativeMore"; more: boolean; copy: Copy }
  | { type: "factsToggle"; id: string }
  | { type: "factsEdit"; id: string; copy: Copy }
  | { type: "factsEditText"; text: string; copy: Copy }
  | { type: "factsEditCancel" }
  | { type: "factsHint"; copy: Copy }
  | { type: "factsConfirm" }
  /** "Hayır" to a told-confirm question (pack revision 10, F7): the question itself is asked. */
  | { type: "confirmNo"; q: Question }
  /** The patient corrected the question's premise (api `premise_denied`): the apology, then the server decides. */
  | { type: "premise"; q: Question; noted: string[]; skip: boolean; copy: Copy; restated?: boolean; siteLabel?: string | null; confirm?: boolean }
  /** A tap on an option of the booth's "where" question with several answers. */
  | { type: "siteToggle"; key: string }
  | { type: "placeToggle"; code: string }
  | { type: "placeSet"; codes: string[] }
  /**
   * Owner decisions 98, 99, 103: a side question ("bu ciddi mi?") or an off-topic remark: Vela's reply (the
   * signed line, or the pod's checked variation), never an answer, then the same question again.
   */
  /** `candidate` (sim review r25 D4): the answer said beside the side question, read back to confirm. */
  | { type: "side"; q: Question; text: string; copy: Copy; candidate?: Candidate; returns?: boolean }
  /** "karnım ağrıyor dedim zaten": acknowledged, then the same question (never "Sizi tam anlayamadım"). */
  | { type: "restated"; q: Question; copy: Copy };

/** Screens shown as the conversation. */
export const CHAT_SCREENS: ReadonlySet<Screen> = new Set(["department", "narrative", "confirm", "question", "red_core"]);
/** Screens that ask one question answered through `POST /answers`: the interview and the RED core. */
export const ASKING_SCREENS: ReadonlySet<Screen> = new Set(["question", "red_core"]);

/** Same key, same turn: a repeated state (e.g. after POST /mode) adds nothing. */
export function stateKey(s: SessionState): string {
  return [s.screen, s.question?.item_id ?? "", s.pending_confirmations.map((f) => f.fact_id).join(","), s.site_ask?.ask ?? "", s.localise ? `${s.localise.kind}:${s.localise.area ?? s.localise.question_id ?? ""}` : ""].join("|");
}

/** Facts worth asking about: only those with evidence in what the patient said. */
export function factsToConfirm(facts: readonly ExtractedFact[]): ExtractedFact[] {
  // Kit 3f.2 (C-SIM finding 3, both triggers): on the end check the server waits on EVERY pending fact it
  // sends (its screen stays "confirm" until each is decided), so the card shows every one. Filtering them by
  // origin or spans dropped answers read with a check (origin answer_check) and facts read from a free-text
  // answer ("3 kilo galiba": origin narrative, no spans): no row, no key, "Evet, hepsi doğru" posted nothing
  // for them and the visit could never finish.
  return [...facts];
}

/** The told facts with story evidence, for the "Not aldım: …" chips of the narrative step only. */
export function factsWithEvidence(facts: readonly ExtractedFact[]): ExtractedFact[] {
  // Narrative facts need evidence; reply facts (#32, origin "reply") and facts a history answer implied
  // (R2-M7, "Yüksek tansiyon" → hypertension) have no span and are named too.
  return facts.filter((f) => f.origin === "reply" || f.origin === "implied" || (f.spans.length > 0 && (f.source_text_ref === undefined || f.source_text_ref === "narrative")));
}

/** What a fact card row shows: the normalised value when the extraction lane gives one, else its own text. */
export function factValue(f: ExtractedFact): string {
  return f.value_normalized_tr?.trim() || f.value_tr;
}

/** First letter lower-cased for read-backs ("Yani evet, …"), unless the label starts with an acronym. */
export function lowerFirst(s: string, lang: Lang): string {
  const [a = "", b = ""] = [...s];
  if (!a || (b && b.toLocaleUpperCase(lang) === b && b.toLocaleLowerCase(lang) !== b)) return s;
  return a.toLocaleLowerCase(lang) + s.slice(a.length);
}

/**
 * What a read-back restates (sim review r12 C1): for a yes/no, the item's signed label (session language)
 * with the answer, "aşırı uyku hâli ya da kafa karışıklığı — Hayır", so a bare "Yani hayır" never stands
 * alone; without a label, or for any other kind, the answer as before. Only the signed label and the
 * answer's own label: no new wording.
 */
export function readBackAnswer(q: Question, candidate: Candidate, lang: Lang): string {
  const label = q.label_tr?.trim();
  if (q.kind !== "yes_no" || !label) return lowerFirst(candidate.label, lang);
  return `${lowerFirst(label, lang)} — ${candidate.label}`;
}

/**
 * The read-back sentence of an answer (pack revision 20, sign-off item 10; sim review r23 m6: "Yani Hayır,
 * doğru mu?" on "… azaldı mı?" could be confirmed with the opposite meaning). A yes or no to a yes/no
 * question names the fact: the signed prefix, the item's signed label (first letter in lower case) and the
 * signed ending, "Yani bebek hareketlerinde azalma yok, doğru mu?". The approved frame is Turkish. Every
 * other case keeps the form it had: another question kind, "Bilmiyorum", no signed label, another session
 * language, and the labels that do not read as a sentence in the frame (`READBACK_OLD_FORM`).
 */
export function readBack(q: Question, candidate: Candidate, copy: Pick<Copy, "t" | "p" | "lang">): string {
  const { t, p, lang } = copy;
  const label = q.label_tr?.trim();
  const ending = (candidate.value === "yes" ? p.confirm_present_ending : candidate.value === "no" ? p.confirm_absent_ending : "")?.trim();
  if (lang === "tr" && q.kind === "yes_no" && label && ending && !READBACK_OLD_FORM.has(q.item_id)) {
    return `${p.confirm_prefix} ${lowerFirst(label, lang)} ${ending}`;
  }
  return t.chat.confirmAnswer(p.confirm_prefix, readBackAnswer(q, candidate, lang));
}

function bubble(st: ChatState, text: string, extra: Partial<Extract<Msg, { from: "assistant" }>> = {}): [ChatState, Msg] {
  return [{ ...st, next: st.next + 1 }, { id: st.next, from: "assistant", text, ...extra }];
}

/** Queues assistant bubbles (typed out one by one by the view, shown as one card per turn). */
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

/** The place question's lines: Viva's clips where the api sent them, else Vela live (decision 103). */
export function localiseLines(lz: Localise): (Partial<Extract<Msg, { from: "assistant" }>> & { text: string })[] {
  const viva = lz.speaker === "viva" && !!lz.clip_url;
  if (!viva) return [{ text: lz.text, by: "vela", ...(lz.help ? { sub: lz.help } : {}) }];
  const help = !lz.help ? [] : lz.help_speaker === "viva" && lz.help_clip_url ? [{ text: lz.help, clip: lz.help_clip_url, notes: true }] : [{ text: lz.help, by: "vela" as const }];
  return [{ text: lz.text, clip: lz.clip_url, notes: true }, ...help];
}

function questionAsk(q: Question, plain = false): Ask {
  return plain ? { kind: "question", q, picked: [], more: false, plain } : { kind: "question", q, picked: [], more: false };
}

/** The question is asked as a check of what the story told (F7), not answered "Hayır" to yet. */
export function asksConfirm(ask: Ask | null, q: Question): boolean {
  return !!toldConfirm(q) && !(ask?.kind === "question" && ask.q.item_id === q.item_id && ask.plain);
}

function askDepartment(st: ChatState, state: SessionState, copy: Copy): ChatState {
  const booked = state.booked_department ?? state.department;
  if (booked) return { ...say(st, copy.t.chat.deptBooked(deptName(booked, copy.lang))), ask: { kind: "department", choosing: false } };
  if (copy.departments.length === 0) return { ...say(st, copy.p.staff_coming), ask: null };
  return { ...say(st, copy.t.chat.deptChoose), ask: { kind: "department", choosing: true } };
}

/** Department name in the session language (`names`), Turkish otherwise. */
export const deptName = departmentName;

/**
 * The question asked as a bubble (with its help and spoken clip). A told-confirm question (pack revision
 * 10, F7) is asked with its signed check text instead, without the question's clip (spoken on demand).
 */
function questionBubble(st: ChatState, q: Question, plain = false): ChatState {
  const check = !plain && toldConfirm(q) ? q.confirm_tr!.trim() : null;
  if (check) return { ...say(st, { text: check, question: true, ...(q.why_tr ? { why: q.why_tr } : {}) }), asked: q };
  return { ...say(st, { text: q.text_tr, help: q.help_tr, clip: q.clip_url, question: true, ...(q.why_tr ? { why: q.why_tr } : {}) }), asked: q };
}

/** The last question asked is this one, in the same words (the server sent no clarify text). */
function sameQuestion(asked: Question | null, q: Question): boolean {
  return !!asked && asked.item_id === q.item_id && asked.text_tr === q.text_tr;
}

/** The question's signed short label for the guide (Turkish sessions only: the label is Turkish). */
function subject(q: Question, copy: Copy): string | null {
  const l = q.label_tr?.trim();
  return l && copy.lang === "tr" ? l : null;
}

/**
 * Why the question is asked (owner decision 98): the item's signed reason, else the signed reason of its
 * section (`why_section`), else the booth's general line. Never written by the booth.
 */
function whyText(q: Question, copy: Copy): string {
  return q.why_tr?.trim() || (q.why_section ? copy.t.dialogue.why[q.why_section] : "") || copy.t.booth2.guide.why;
}

/** A reply that is not an answer, then the same question again (its chips stay as they were). */
function sayThenAsk(st: ChatState, q: Question, lines: (string | (Partial<Extract<Msg, { from: "assistant" }>> & { text: string }))[]): ChatState {
  const plain = !asksConfirm(st.ask ?? st.held, q) && !!toldConfirm(q);
  const s = questionBubble(say(st, ...lines), q, plain);
  return { ...s, waiting: false, held: null, ask: questionAsk(q, plain) };
}

/**
 * The guide: a short, fixed reply about the current question, then the question (or its chips) again.
 * Text is app i18n plus the question's signed fields; it never answers, advises or reasons.
 */
export function guideReply(st: ChatState, q: Question, g: Guide, copy: Copy): ChatState {
  const { t, p, lang } = copy;
  const gd = t.booth2.guide;
  const label = subject(q, copy);
  const plain = !asksConfirm(st.ask ?? st.held, q) && !!toldConfirm(q);
  let s = st;
  switch (g) {
    case "why":
      s = questionBubble(say(s, whyText(q, copy)), q, plain);
      break;
    case "explain": {
      const help = q.help_tr?.trim() || null;
      const text = label ? gd.explain(lowerFirst(label, lang), help) : help;
      s = text ? say(s, text) : questionBubble(s, q, plain);
      break;
    }
    case "repeat":
      s = questionBubble(s, q, plain);
      break;
    case "unclear": {
      // Sim review r25 U1: from the second unread reply in a row the answer buttons are offered (the line
      // below already says "Aşağıdan seçebilir …"); the stage dock shows them even while typing.
      const n = st.unread?.item === q.item_id ? st.unread.n + 1 : 1;
      // "Biraz daha anlatır mısınız?" only where the patient's own words are the answer.
      s = say({ ...s, unread: { item: q.item_id, n } }, q.kind === "free_text" ? p.clarify : label ? gd.unclear(label) : gd.unclearPlain);
      // Sim review r4 (R4-M1): a new wording (the signed clarify text) is asked; the same question word
      // for word never is: it is still on screen, and the line above offers its choices or typing.
      if (!sameQuestion(st.asked, q)) s = questionBubble(s, q, plain);
      if (n >= 2 && q.kind !== "free_text") return { ...s, waiting: false, held: null, ask: { ...questionAsk(q, plain), offer: true } as Ask };
      break;
    }
  }
  return { ...s, waiting: false, held: null, ask: questionAsk(q, plain) };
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
  if (ask?.kind === "question") s = questionBubble(s, ask.q, !!ask.plain);
  return { ...s, waiting: false, held: null, ask };
}

/**
 * After a narrative turn the server stayed on the narrative: what was noted, then "anything else?", or the
 * signed follow prompt the server offers (RB-22), answered in the patient's own words like the first one.
 */
function narrativeMore(st: ChatState, state: SessionState, copy: Copy): ChatState {
  const b = copy.t.booth2;
  const n = state.narrative;
  // #32: the covered items' signed labels (shown as chips); an api without them: the pending facts' labels.
  const covered = [...new Set((n?.covered.length ? n.covered.map((c) => c.label_tr) : factsWithEvidence(state.pending_confirmations).map((f) => f.label_tr)).map((l) => l.trim()).filter(Boolean))];
  // A "Not aldım: …" receipt is shown, never spoken: the voice goes straight to the next question.
  let s = covered.length ? say(st, { text: b.narrativeNoted(covered.join(", ")), silent: true }) : say(st, copy.p.ack_short_1);
  if (n?.follow_prompt) return { ...say(s, { text: n.follow_prompt.text_tr }), waiting: false, held: null, ask: { kind: "narrative" } };
  s = say(s, b.narrativeMore);
  const left = n && n.max_turns > 1 ? Math.max(0, n.max_turns - n.turns) : null;
  return { ...s, waiting: false, held: null, ask: { kind: "narrativeMore", covered, left } };
}

/** Facts a question-phase reply already filled (#32): "Cevabınızdan not aldım: …", checked at the end. */
function replyNoted(st: ChatState, state: SessionState, copy: Copy): ChatState {
  const fresh = state.pending_confirmations.filter((f) => !st.seenFacts.includes(f.fact_id) && (f.origin === "reply" || state.deferred.includes(f.item_id)));
  const seenFacts = [...st.seenFacts, ...state.pending_confirmations.map((f) => f.fact_id).filter((id) => !st.seenFacts.includes(id))];
  const labels = [...new Set(fresh.map((f) => f.label_tr.trim()).filter(Boolean))];
  const s = { ...st, seenFacts };
  return labels.length ? say(s, { text: copy.t.booth2.replyNoted(labels.join(", ")), silent: true }) : s;
}

/** Pack revision 23 (sign-off items H1 to H8, P1 and P3): the family block's items, in every pack. */
const FAMILY_BLOCK = new Set([
  "siblings_sisters",
  "siblings_brothers",
  "children_any",
  "children_daughters",
  "children_sons",
  "children_health",
  "children_health_list",
  "family_history",
  "family_history_detail",
]);

/** Lead-ins before a question: a short acknowledgement now and then, the follow-up's subject, onset context. */
function leadIns(st: ChatState, prevQ: Question | null, q: Question, copy: Copy, opened = false): ChatState {
  const gd = copy.t.booth2.guide;
  let s = st;
  const about = q.context?.about_label?.trim();
  const told = q.told;
  // Pack revision 10 (F7): the told-confirm text is the check itself; no lead-in before it.
  if (toldConfirm(q)) return s;
  // Pack revision 23 (extra O-1): the signed bridge, once, before the first question of the family block.
  if (FAMILY_BLOCK.has(q.item_id) && !s.familyBridged && copy.p.family_bridge?.trim())
    s = { ...say(s, copy.p.family_bridge.trim()), familyBridged: true };
  // Sim r3 M6: an item the patient already told but that is still asked directly (a red flag) is a check.
  if (told?.label_tr.trim() && told.value_tr.trim()) s = say(s, gd.told(told.label_tr.trim(), told.value_tr.trim()));
  // Once per topic per session: "Ana şikâyet hakkında birkaç şey daha soracağım." is said the first time
  // the topic comes up, never again when its follow-ups resume after other questions.
  // Owner finding 15 (kit 3f.1): right after "Şimdi size birkaç kısa soru soracağım." (`opened`) the topic's
  // lead-in is not said as well: one preamble, never two in a row. The topic counts as introduced.
  else if (about && about !== prevQ?.context?.about_label?.trim() && !(s.aboutSaid ?? []).includes(about))
    s = opened ? { ...s, aboutSaid: [...(s.aboutSaid ?? []), about] } : { ...say(s, gd.about(about)), aboutSaid: [...(s.aboutSaid ?? []), about] };
  else if (prevQ?.kind === "multi_choice" && /^onset_(unit|amount)$/.test(q.item_id)) s = say(s, gd.onsetContext);
  return s;
}

/**
 * The reply to the facts card (sim round 2, R2-M1): each edit read back ("Şöyle anladım: …", the words
 * no option explains); an edit the server could not read stays pending and the card opens again with
 * what is left to check. Null when there is nothing to read back.
 */
function editReadBack(st: ChatState, state: SessionState, copy: Copy): ChatState | null {
  const results = state.edit_results ?? [];
  if (!results.length || !st.facts?.decisions) return null;
  const { t } = copy;
  let s: ChatState = st;
  for (const r of results) {
    const label = st.facts.list.find((f) => f.fact_id === r.fact_id)?.label_tr ?? r.item_id;
    const read = r.status === "applied" || r.status === "noted";
    s = say(s, read ? t.booth2.editRead(label, r.value_tr ?? "", r.unmatched, r.noted) : t.booth2.editUnclear(label));
  }
  if (state.screen !== "confirm") return { ...s, facts: null };
  const list = factsToConfirm(state.pending_confirmations);
  return {
    ...s,
    key: stateKey(state),
    screen: "confirm",
    waiting: list.length === 0,
    held: null,
    fixing: null,
    facts: { list, rejected: [], edits: {}, decisions: list.length ? null : [] },
    ask: list.length ? { kind: "facts" } : null,
  };
}

function onServer(st0: ChatState, state: SessionState, copy: Copy): ChatState {
  const key = stateKey(state);
  const { t, p } = copy;
  let st = st0;
  const readBack = editReadBack(st, state, copy);
  if (readBack && state.screen === "confirm") return readBack;
  if (readBack) st = readBack;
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
    if (st.premise && ASKING_SCREENS.has(state.screen) && q?.item_id === st.premise.item) {
      // After a correction the apology already said why the question stays: no "Sizi tam anlayamadım";
      // a new (clarify) wording is asked, the same wording is not (it is still on screen).
      // A restatement's "Şimdi şu soruyu soruyorum:" is followed by the question itself (doctor panel 5).
      const s = sameQuestion(st.asked, q) && !st.premise.restated ? st : questionBubble(st, q);
      // Sim review r27 D1: a red flag whose premise was denied twice is not asked plainly a third time: the
      // server marks it (`offer_answers`) and its answer buttons are offered, as after two unread replies.
      const ask = q.offer_answers && q.kind !== "free_text" ? ({ ...questionAsk(q), offer: true } as Ask) : questionAsk(q);
      return { ...s, premise: null, waiting: false, held: null, ask };
    }
    if (ASKING_SCREENS.has(state.screen) && q) return guideReply(st, q, "unclear", copy);
    if (state.screen === "narrative") return narrativeMore(st, state, copy);
    return { ...st, waiting: false, held: null, ask: lastAsk(st, state, copy) };
  }
  // A new turn: the unread count (sim review r25 U1) starts again.
  if (st.unread) st = { ...st, unread: null };
  const prev = st.screen;
  const prevQ = st.asked;
  const corrected = !!st.premise;
  let s: ChatState = { ...st, key, screen: state.screen, waiting: false, ask: null, held: null, fixing: null, premise: null };
  if (st.key === null) {
    if (state.screen === "department" || state.screen === "narrative") s = say(s, p.greeting, p.how_it_works, copy.voice ? p.voice_or_type : t.chat.typeOnly);
    else if (CHAT_SCREENS.has(state.screen)) s = say(s, t.chat.resume);
  }
  switch (state.screen) {
    case "department":
      return askDepartment(s, state, copy);
    case "narrative":
      // A multi-turn narrative (newer api): the server stays here after a turn.
      if (prev === "narrative" && st.waiting) return narrativeMore(s, state, copy);
      // RB-22 (owner decision 111): the story opened again after the red flags for the background prompt.
      if (prev && prev !== "narrative" && state.narrative?.follow_prompt) return { ...say(s, { text: state.narrative.follow_prompt.text_tr }), ask: { kind: "narrative" } };
      // RB-47: a child is asked the opening question in the child's wording when the server sends one.
      if (state.presentation?.narrative_prompt_tr)
        return { ...say(s, { text: state.presentation.narrative_prompt_tr, ...(state.presentation.narrative_help_tr ? { sub: state.presentation.narrative_help_tr } : {}) }), ask: { kind: "narrative" } };
      return { ...say(s, t.chat.notEmergency, { text: p.narrative_prompt, sub: t.chat.narrativeExamples }), ask: { kind: "narrative" } };
    case "confirm": {
      // One card for every fact: the patient checks them together; nothing counts until confirmed.
      const list = factsToConfirm(state.pending_confirmations);
      s = { ...s, facts: { list, rejected: [], edits: {}, decisions: list.length ? null : [] } };
      if (list.length === 0) return { ...s, waiting: true };
      return { ...say(s, t.booth2.factsIntro), ask: { kind: "facts" } };
    }
    case "question":
    case "red_core": {
      if (state.localise && state.screen === "question") {
        // RB-58/59/60: the place of the pain (or a question it opened) before the next question. Its words are
        // the signed server texts. Decision 103: with Viva's rendered clip she says it (her lip-sync video, else
        // her note pose); without one the off-screen voice says it live. The same for the help line.
        const lz = state.localise;
        if (prev && prev !== "question") s = say(s, p.transition_questions);
        return { ...say(s, ...localiseLines(lz)), ask: { kind: "place", place: lz, picked: [...lz.preset] } };
      }
      const q = state.question;
      if (!q) return s;
      const level = encouragement(state.progress.answered, state.progress.fraction);
      // Owner 2026-12-24 («Anladım» at unrelated moments): an acknowledgement only for a new answer to the
      // question just asked: the count went up and a different question follows. A state sent again for the
      // same question (a poll, a reopen, a side reply, a barge-in) says nothing.
      const freshAnswer = st.answered !== undefined && state.progress.answered > st.answered && !!prevQ && prevQ.item_id !== q.item_id;
      // C-MED (v1.0.1 gate): never a "thanks" after a red-flag answer or before a red-flag question: the next red
      // question (or the RED script) comes straight away (a thanks after «göğsüm sıkışıyor» sounds dismissive).
      const redTurn = isRedFlag(q) || (!!prevQ && isRedFlag(prevQ));
      s = { ...s, answered: state.progress.answered };
      const before = s.msgs.length + s.queue.length;
      const red = state.screen === "red_core";
      let opened = false;
      // After a correction the apology said what was noted: its told facts are not announced again.
      s = prev === state.screen && !corrected ? replyNoted(s, state, copy) : { ...s, seenFacts: [...new Set([...s.seenFacts, ...state.pending_confirmations.map((f) => f.fact_id)])] };
      const noted = s.msgs.length + s.queue.length > before;
      if (red) {
        // RED core: staff are already on the way (the banner stays up); said once, never any cheering.
        // Pack revision 20 (sign-off item 11): then the signed bridging sentence, once, before the first
        // core question: why the questions go on, and that stopping is allowed.
        // Pack revision 22 (sign-off item SC7): in a relative's session the bridge speaks of the patient.
        const bridge = (state.informant === "proxy" ? p.red_core_bridge_proxy : p.red_core_bridge)?.trim();
        if (prev !== "red_core") s = say(s, t.redCore.banner, ...(bridge ? [bridge] : []));
      } else if (corrected) {
        // No cheer or acknowledgement right after the apology.
      } else if (prev && prev !== "question") {
        s = say(s, p.transition_questions);
        opened = true;
      } else if (prev === "question" && level !== st.cheer && (level === "half" || level === "almost")) {
        s = say(s, t.chat.cheer[level]);
      } else if (!noted && prev === "question" && freshAnswer && !redTurn && state.progress.answered % 3 === 1) {
        // A brief acknowledgement now and then (never every turn, never echoing the answer).
        const acks = t.booth2.guide.acks;
        // `ack`: the stage drops it when the host says the return line after her colleague's question (owner
        // 2026-12-26: «Teşekkürler» said twice, once by Viva and once by Vela).
        s = say(s, { text: acks[Math.floor(state.progress.answered / 3) % acks.length]!, ack: true });
      }
      if (state.site_ask && !red) {
        // ONVIZIT_SITE_ASK (draft texts): where the complaint is, before the question (live bug 2026-12-12).
        const text = copy.t.siteAsk.questions[state.site_ask.ask as keyof Dict["siteAsk"]["questions"]]?.text;
        if (text) return { ...say(s, { text, sub: copy.t.siteAsk.help }), cheer: level, ask: { kind: "site", site: state.site_ask, picked: [] } };
      }
      const carried = s.carry?.[q.item_id];
      if (carried && carried.drafts.length) {
        // The list step after "Evet, bu" on the yes/no card: what was confirmed there is shown, not asked again.
        s = say(leadIns(s, prevQ, q, copy), copy.t.listReply.carried(copy.t.meds.done));
        return { ...s, asked: q, cheer: level, ask: { kind: "entries", q, said: carried.said, display: carried.said, entries: [], voice: false, mode: "typed", settled: carried.drafts } };
      }
      s = questionBubble(leadIns(s, prevQ, q, copy, opened), q);
      return { ...s, cheer: level, ask: questionAsk(q) };
    }
    default:
      return s;
  }
}

/** A red-flag item (newer api: `red_flag`; older ones mark red flags as tier T0). */
function isRedFlag(q: Question): boolean {
  return q.red_flag === true || q.tier === "T0";
}

/** Re-arms the current turn after a failed request (the error toast says what happened). */
function lastAsk(st: ChatState, state: SessionState, copy: Copy): Ask | null {
  if (state.screen === "department") return { kind: "department", choosing: !(state.booked_department ?? state.department) || copy.departments.length === 0 };
  if (state.screen === "narrative") return { kind: "narrative" };
  if (ASKING_SCREENS.has(state.screen) && state.question) return questionAsk(state.question);
  return st.facts && st.facts.list.length ? { kind: "facts" } : null;
}

/** Shows every queued bubble at once (the patient spoke up while the assistant was still "typing"). */
function flush(st: ChatState): ChatState {
  return st.queue.length ? { ...st, msgs: [...st.msgs, ...st.queue], queue: [] } : st;
}

/** The decisions of the facts card: rejected, corrected (the patient's words), else confirmed. */
export function factDecisions(f: FactsCheck): FactDecision[] {
  return f.list.map((x) =>
    f.rejected.includes(x.fact_id)
      ? { fact_id: x.fact_id, decision: "reject" }
      : f.edits[x.fact_id] !== undefined
        ? { fact_id: x.fact_id, decision: "edit", value: { text: f.edits[x.fact_id] } }
        : { fact_id: x.fact_id, decision: "confirm" },
  );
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
    case "answerer": {
      const q = e.state.question;
      const s = say(st, e.note);
      if (!q || !ASKING_SCREENS.has(e.state.screen)) return s;
      return { ...questionBubble(s, q), waiting: false, held: null, ask: questionAsk(q) };
    }
    case "wait":
      return { ...st, waiting: true, held: st.ask ?? st.held, ask: null };
    case "settled":
      // A request failed: the turn comes back as it was (the error toast says what happened).
      return {
        ...st,
        premise: null,
        waiting: false,
        ask: st.ask ?? st.held,
        held: null,
        fixing: st.fixing ? { ...st.fixing, sent: null } : null,
        // A failed confirmations call: the card is open again and can be confirmed again.
        facts: st.facts?.decisions && st.facts.list.length && (st.ask ?? st.held)?.kind === "facts" ? { ...st.facts, decisions: null } : st.facts,
      };
    case "noted": {
      // The answer itself, not the "Evet, doğru" that confirmed it: it gets the receipt.
      // A list step's carried entries are spent once its answer is taken.
      const carry = e.q && st.carry?.[e.q.item_id] ? Object.fromEntries(Object.entries(st.carry).filter(([k]) => k !== e.q!.item_id)) : st.carry;
      const i = lastAnswer(st.msgs);
      const m = st.msgs[i];
      if (!m || m.from !== "patient") return { ...st, carry };
      const msgs = [...st.msgs];
      msgs[i] = { ...m, noted: e.label ?? "", card: e.q && e.label ? { label: e.q.text_tr, value: e.label, q: e.q } : m.card };
      return { ...st, msgs, carry };
    }
    case "fixLater": {
      const msgs = st.msgs.map((m) => (m.id === e.id && m.from === "patient" && m.card ? { ...m, card: { ...m.card, fix: true } } : m));
      return say({ ...st, msgs }, e.copy.t.chat.fixLater);
    }
    case "reopen": {
      // "Düzelt" on a receipt: its question again, inline; the current turn waits.
      const card = st.msgs.find((m) => m.id === e.id);
      if (st.waiting || st.fixing || !card || card.from !== "patient" || !card.card) return st;
      if (!card.card.q) return chatReducer(st, { type: "fixLater", id: e.id, copy: e.copy });
      const q = card.card.q;
      const s = questionBubble(say(flush(st), e.copy.t.chat.fixReopen), q, true);
      return { ...s, ask: questionAsk(q, !!toldConfirm(q)), fixing: { id: e.id, q, resume: st.ask, sent: null } };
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
    case "choose":
      return { ...say(st, e.copy.t.chat.choose), waiting: false, ask: { kind: "choose", q: e.q, candidates: e.candidates } };
    case "clarify":
      return e.text ? { ...say(st, e.text), waiting: false, held: null, ask: questionAsk(e.q) } : guideReply(st, e.q, "unclear", e.copy);
    case "guide":
      return guideReply(st, e.q, e.guide, e.copy);
    case "premise": {
      // "basim agriyo dedim belim degil" to "Bel ağrınızla birlikte …": fixed phrases only (the noted
      // items' signed labels fill {said}), never the patient's words; the server's answer decides what's next.
      const { p } = e.copy;
      const noted = e.noted.map((l) => l.trim()).filter(Boolean);
      const label = e.siteLabel?.trim();
      // ONVIZIT_SITE_ASK (doctor panel 5, draft): a restatement ("dedim ya … başta") is acknowledged with the
      // site's neutral label (never the patient's words), then the same question again.
      const lines = e.restated
        ? [label ? e.copy.t.siteAsk.restateNoted.replace("{said}", lowerFirst(label, e.copy.lang)) : e.copy.t.siteAsk.restatePlain, e.copy.t.siteAsk.restateReturn]
        : e.confirm
          ? // Owner decision 105: the apology, then Vela's check of the earlier yes (the server's next question).
            [p.correction_ack]
          : [p.correction_ack, ...(noted.length ? [p.correction_noted.replace("{said}", noted.join(", "))] : []), e.skip ? p.correction_skip : p.correction_still_ask];
      const s = say(st, lines.join(" "));
      return { ...s, waiting: true, held: st.ask ?? st.held, ask: null, premise: { item: e.q.item_id, restated: !!e.restated } };
    }
    case "side": {
      if (e.candidate) {
        // Sim review r25 D4: "evet yanıyo, kanser mi bu?": Vela's line, then the answer read back to confirm.
        const s = say(st, { text: e.text, by: "vela" }, readBack(e.q, e.candidate, e.copy));
        return { ...s, waiting: false, held: null, ask: { kind: "choose", q: e.q, candidates: [e.candidate], check: true } };
      }
      // Sim review r25 M3: the off-topic redirect already returns to the questions ("… sorularımıza
      // dönelim"): no second "Şimdi sorumuza dönelim." after it (`returns: false`).
      return sayThenAsk(st, e.q, e.returns === false ? [{ text: e.text, by: "vela" }] : [{ text: e.text, by: "vela" }, e.copy.t.dialogue.side_return]);
    }
    case "restated":
      return sayThenAsk(st, e.q, [e.copy.t.dialogue.restate_ack]);
    case "placeToggle": {
      const a = st.ask;
      if (a?.kind !== "place") return st;
      const single = a.place.kind === "side" ? false : !a.place.multiple;
      const picked = a.picked.includes(e.code) ? a.picked.filter((k) => k !== e.code) : single ? [e.code] : [...a.picked, e.code];
      return { ...st, ask: { ...a, picked } };
    }
    case "placeSet": {
      const a = st.ask;
      // the body map sets its whole selection: a place question, or a pack's body-place question (pain_sites)
      return a?.kind === "place" || a?.kind === "question" ? { ...st, ask: { ...a, picked: e.codes } } : st;
    }
    case "siteToggle": {
      const a = st.ask;
      if (a?.kind !== "site") return st;
      const picked = a.picked.includes(e.key) ? a.picked.filter((k) => k !== e.key) : [...a.picked, e.key];
      return { ...st, ask: { ...a, picked } };
    }
    case "confirmNo":
      // The told value is not confirmed: the question as itself, answered like any other (F7).
      return { ...questionBubble(st, e.q, true), waiting: false, held: null, ask: questionAsk(e.q, true) };
    case "whyCheck": {
      // "yok. ne alakası var": the reason, then the answer read back (`readBack`: "Yani … yok, doğru mu?") instead
      // of the same question again (sim-review r2, R2-C3). Taken only on an explicit "Evet, doğru".
      const s = say(st, whyText(e.q, e.copy), readBack(e.q, e.candidate, e.copy));
      return { ...s, waiting: false, held: null, ask: { kind: "choose", q: e.q, candidates: [e.candidate], check: true } };
    }
    case "toldCheck": {
      // "dedim ya terliyorum" (r10 M7): the signed told-confirm text from the server, then the answer
      // taken only on an explicit "Evet, doğru" (P2); never the same question again.
      const s = say(st, e.text);
      return { ...s, waiting: false, held: null, ask: { kind: "choose", q: e.q, candidates: [e.candidate], check: true } };
    }
    case "retry":
      return { ...say(st, e.copy.t.chat.retry), waiting: false, ask: questionAsk(e.q) };
    case "entries": {
      // Spoken replies with an unsure name: the fixed prompt asks for typing (said by the booth's voice);
      // every name matched: "please look" (each is still confirmed by a tap).
      const voice = e.mode === "voice";
      const unsure = e.entries.some((x) => x.status !== "ok");
      const s = say(st, voice && unsure ? e.copy.t.meds.voicePrompt : e.copy.t.meds.checkIntro);
      // More words at a list step that already holds entries from the yes/no card: added, the card's kept.
      const carried = st.carry?.[e.q.item_id];
      const said = carried ? [carried.said, e.said].filter(Boolean).join(", ") : e.said;
      const display = carried ? [carried.said, e.display].filter(Boolean).join(", ") : e.display;
      return { ...s, waiting: false, held: null, ask: { kind: "entries", q: e.q, said, display, entries: e.entries, voice, mode: e.mode, ...(carried ? { settled: carried.drafts } : {}) } };
    }
    case "listReply": {
      // "metoklioprit" to the medicine question: "Metoklopramid mi?" (one name) or "Bunları mı demek istediniz?".
      const m = e.copy.t.listReply;
      const [only] = e.reply.entries;
      const text = e.reply.entries.length === 1 && only ? m.one(replyName(only, e.copy.lang)) : m.many;
      const s = say(st, text);
      return { ...s, waiting: false, held: null, ask: { kind: "listReply", q: e.q, said: e.said, reply: e.reply, mode: e.mode, fixing: false } };
    }
    case "listFix":
      return st.ask?.kind === "listReply" ? { ...st, ask: { ...st.ask, fixing: true } } : st;
    case "carry":
      return { ...st, carry: { ...st.carry, [e.itemId]: { said: e.said, drafts: e.drafts } } };
    case "heardCheck": {
      // A number heard with low speech-to-text confidence: read back, taken only on "Evet".
      const s = say(st, e.copy.t.meds.numberCheck(e.candidate.label));
      return { ...s, waiting: false, held: null, ask: { kind: "choose", q: e.q, candidates: [e.candidate], check: true, heard: true } };
    }
    case "typeAnswer":
      return { ...say(st, e.copy.t.meds.numberType), waiting: false, held: null, ask: questionAsk(e.q) };
    case "toggle": {
      const a = st.ask;
      if (a?.kind !== "question") return st;
      return { ...st, ask: { ...a, picked: toggleMulti(a.picked, e.code) } };
    }
    case "more": {
      const a = st.ask;
      return a?.kind === "question" ? { ...st, ask: { ...a, more: true } } : st;
    }
    case "narrativeMore":
      if (st.ask?.kind !== "narrativeMore") return st;
      return e.more ? { ...say(st, e.copy.t.booth2.narrativeListen), ask: { kind: "narrative" } } : { ...st, waiting: true, held: st.ask, ask: null };
    case "factsToggle": {
      const f = st.facts;
      if (!f || f.decisions || (st.ask?.kind !== "facts" && st.ask?.kind !== "factEdit")) return st;
      const rejected = f.rejected.includes(e.id) ? f.rejected.filter((x) => x !== e.id) : [...f.rejected, e.id];
      return { ...st, facts: { ...f, rejected } };
    }
    case "factsEdit": {
      const fact = st.facts?.list.find((x) => x.fact_id === e.id);
      if (!fact || st.facts?.decisions || st.ask?.kind !== "facts") return st;
      return { ...say(st, e.copy.t.chat.factFixPrompt), ask: { kind: "factEdit", fact } };
    }
    case "factsEditText": {
      const a = st.ask;
      const f = st.facts;
      if (a?.kind !== "factEdit" || !f) return st;
      const rejected = f.rejected.filter((x) => x !== a.fact.fact_id);
      return { ...say(st, e.copy.t.booth2.factsAgain), facts: { ...f, rejected, edits: { ...f.edits, [a.fact.fact_id]: e.text } }, ask: { kind: "facts" } };
    }
    case "factsEditCancel":
      return st.ask?.kind === "factEdit" ? { ...st, ask: { kind: "facts" } } : st;
    case "factsHint":
      return st.ask?.kind === "facts" ? say(st, e.copy.t.booth2.factsHint) : st;
    case "factsConfirm": {
      const f = st.facts;
      if (!f || f.decisions || st.ask?.kind !== "facts") return st;
      return { ...st, facts: { ...f, decisions: factDecisions(f) }, ask: null, waiting: true, held: { kind: "facts" } };
    }
  }
}

/** The facts card was confirmed and its decisions are not yet posted. */
export function factsReady(st: ChatState): boolean {
  return st.screen === "confirm" && !!st.facts?.decisions;
}
