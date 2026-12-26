import { apiUrl } from "@onvizit/ui/runtime";
import { z } from "./zod";
import { DEPLOYMENTS } from "@/i18n/legal";

/** Schemas mirror docs/contracts/api.md (API contract v1). */

/** A clip address from the api (`/api/v1/clips/…`), resolved under the runtime API base (static build). */
const ClipUrl = z.string().transform(apiUrl);

/**
 * Who says a line (owner decisions 103, 104): Viva (the host, on screen) and Vida (her colleague) only in
 * their own cloud voices; Vela, off screen and never animated, in the on-prem voice. Unknown values are Vela's:
 * a voice the booth cannot place is never given to Viva's face.
 */
export const Speaker = z.enum(["viva", "vida", "vela"]).catch("vela");
export type Speaker = z.infer<typeof Speaker>;

export const Department = z.object({
  code: z.string(),
  /** Turkish name: staff screens and the fallback for patients. */
  name_tr: z.string(),
  /** Names in other session languages (`{ en, ar, ru }`); null for a language without a translation. */
  names: z.record(z.string(), z.string().nullable()).optional(),
});
export type Department = z.infer<typeof Department>;

export const QUESTION_KINDS = ["yes_no", "single_choice", "multi_choice", "free_text", "number", "scale", "date", "duration"] as const;
/**
 * `date` answers an ISO day ("2026-11-28"); `duration` is an onset ("3 gün önce"), answered through
 * interpret. A kind this booth does not know yet is asked as free text rather than breaking the session.
 */
export const QuestionKind = z.enum(QUESTION_KINDS).catch("free_text");

/** Typical answers the pack suggests; without `value` the label is read through interpret, like spoken words. */
export const QuestionExample = z.object({ label: z.string(), value: z.unknown().optional() });

export const Question = z.object({
  item_id: z.string(),
  kind: QuestionKind,
  text_tr: z.string(),
  /** The item's signed short label (newer api); the guide names the subject with it. */
  label_tr: z.string().nullable().optional(),
  /** Follow-up context (newer api): `about_label` is a signed label the question is about. */
  context: z.object({ about_label: z.string().nullable().optional() }).passthrough().nullable().optional(),
  /** What the patient already told for an item still asked directly (newer api, sim r3 M6): signed label and value. */
  told: z
    .object({
      label_tr: z.string(),
      value_tr: z.string(),
      /** The told value (an option code, "yes", a number) and its fact (pack revision 10, F7). */
      value: z.unknown().optional(),
      fact_id: z.string().optional(),
    })
    .passthrough()
    .nullable()
    .optional(),
  /**
   * Pack revision 10 (F7): the question as a check of what the story told, from the signed template
   * ("Anlattığınıza göre: {label}: {value}. Doğru mu?"); null or absent: ask `text_tr`. "Evet" answers
   * with `told.value`; "Hayır" asks `text_tr` as usual. No clip (`clip_url` is the question's own).
   */
  confirm_tr: z.string().nullable().optional(),
  help_tr: z.string().nullable().optional().default(null),
  /** Why the item is asked ("Neden soruyoruz?"), only when the pack supplies one; never written by the booth. */
  why_tr: z.string().nullable().optional(),
  /** Owner decision 98: with no `why_tr`, the section of the booth's signed reason (copy `dialogue.why`). */
  why_section: z.enum(["safety", "details", "history", "medicines"]).nullable().catch(null).optional(),
  options: z.array(z.object({ code: z.string(), text_tr: z.string() })).default([]),
  /** `forms`: the unit word by CLDR plural category in the session language ("день", "дня", "дней"). */
  unit: z.object({ code: z.string(), text_tr: z.string(), forms: z.record(z.string(), z.string()).optional() }).nullable().optional().default(null),
  allow_skip: z.boolean().default(false),
  allow_unknown: z.boolean().default(true),
  tier: z.enum(["T0", "T1", "T2"]),
  clip_url: ClipUrl.nullable().optional().default(null),
  /** sha256 of the spoken text (other languages hash "<lang>:<spoken>"); null without a clip. */
  clip_sha256: z.string().nullable().optional(),
  /**
   * Decision A (#481): the Turkish clip key of the same wording (an en/ar/ru question). A line with no lip-sync
   * video of its own borrows the Turkish line's video under its own voice. Null in Turkish.
   */
  video_key_tr: z.string().regex(/^[0-9a-f]{64}$/).nullable().optional().catch(null),
  /** Who asks it (owner decisions 103, 104): `viva` with her own clip or live cloud voice, `vela` off screen. */
  speaker: Speaker.optional(),
  /** Language of the patient texts (the session language). */
  language: z.string().optional(),
  group_id: z.string().nullable().optional().default(null),
  /**
   * Pack revision 41 (owner decision 214, #445): the numbers a yes/no gate opens, asked on the same screen ("Çocuğunuz var mı?" with
   * "Kaç kız, kaç erkek?"). Each number stays its own item: the booth answers the gate, then each number.
   */
  page: z
    .object({
      id: z.string(),
      text_tr: z.string(),
      help_tr: z.string().nullable().optional().default(null),
      items: z.array(z.object({ item_id: z.string(), label_tr: z.string(), min: z.number().nullable().optional(), max: z.number().nullable().optional() })),
    })
    .nullable()
    .optional(),
  /** Plausible range for number questions (engine question dict); null when the item has none. */
  min: z.number().nullable().optional().default(null),
  max: z.number().nullable().optional().default(null),
  /** Red-flag item (newer api); older ones mark red flags as tier T0. */
  red_flag: z.boolean().optional(),
  examples: z.array(QuestionExample).optional(),
  /**
   * The allergy list in dermatology, chest diseases and ENT: exposures people often forget (signed text, session
   * language). A tap only adds the words to the patient's own answer, which they still send or edit.
   */
  recall_tr: z.array(z.string()).nullable().catch(null).optional(),
  recall_hint_tr: z.string().nullable().catch(null).optional(),
  /** Sim review r27 D1: asked again after the patient denied its premise twice: offer the answer buttons. */
  offer_answers: z.boolean().optional().catch(undefined),
  /** A body-place question (`pain_sites`, `skin_sites`) on the stage: the body map's control words (signed overlay). */
  body_map: z.object({ ui: z.record(z.string(), z.string()) }).nullable().optional().catch(undefined),
  /** The spot step after the body-place cards (owner decision 2026-12-26): its signed words. Sent only by a server that
   *  stores the point (`spots` on the answer); absent, the cards answer as before. */
  spot_step: z.object({ ui: z.record(z.string(), z.string()) }).nullable().optional().catch(undefined),
  /** Presentation hint: `pain_scale`, `stepper`, `date_picker`; unknown hints are ignored. */
  widget: z.string().optional(),
  /** RB-47: who the question is worded for (absent: the patient, as before). */
  audience: z.enum(["patient", "parent", "child"]).optional().catch(undefined),
  /** RB-47: the child-mode decoration of this question, from the server's closed vocabulary; null: none. */
  decoration: z.lazy(() => Decoration).nullable().optional().catch(null),
});
export type Question = z.infer<typeof Question>;

/**
 * RB-47 child mode (docs/design/child-mode.md). The server decides every decoration: the booth shows the
 * emoji it is sent for the topic and nothing of its own. An emoji is shown only if it is on the safe list.
 */
export const CHILD_EMOJI = ["💬", "📅", "🙂", "🎂", "🧒", "🌡️", "👂", "😷", "🩹", "🤢", "🤕", "😴", "🍎", "🥤", "🌬️", "💊", "🤧", "🛡️"] as const;
export const Decoration = z.object({
  topic: z.string().nullable().optional().default(null),
  emoji: z.string().nullable().optional().default(null).transform((e) => (e && (CHILD_EMOJI as readonly string[]).includes(e) ? e : null)),
  reward: z.enum(["star", "none"]).catch("none").default("none"),
  mascot_expression: z.enum(["smile", "calm", "care", "clap"]).catch("calm").default("calm"),
});
export type Decoration = z.infer<typeof Decoration>;
export const AnswererRole = z.enum(["parent", "child"]);
export type AnswererRole = z.infer<typeof AnswererRole>;
/** Who answers in a paediatric visit; `required`: the choice screen comes first. */
export const AnswererState = z.object({
  value: AnswererRole.nullable().optional().default(null),
  required: z.boolean().default(false),
  options: z.array(AnswererRole).default([]),
  age_band: z.enum(["unknown", "none", "playful", "teen"]).catch("unknown").default("unknown"),
  age_source: z.enum(["appointment", "answer"]).nullable().optional().catch(null),
  can_switch: z.boolean().default(false),
});
export type AnswererState = z.infer<typeof AnswererState>;
export const ChildMode = z.enum(["off", "playful", "teen"]);
export type ChildMode = z.infer<typeof ChildMode>;
export const ChildPresentation = z.object({
  child_mode: ChildMode.catch("off").default("off"),
  audience: z.enum(["patient", "parent", "child"]).catch("patient").default("patient"),
  /** The speaking rate for a child (pitch kept); null: the booth's own rate. */
  voice_rate: z.number().min(0.5).max(2).nullable().optional().catch(null),
  /** Rewards and the section-complete moment are allowed (never once a red-flag fact was told). */
  celebrate: z.boolean().catch(false).default(false),
  /** `celebrations.level` for this session (playful: full, teen: subtle, off after a red-flag fact); null outside child mode. */
  celebration_level: z.enum(["off", "subtle", "full"]).nullable().optional().catch(null),
  /** The mascot expression of the cheer: `clap` (the child cheer clip) only when playful at full; unknown values are dropped. */
  cheer_expression: z.enum(["clap"]).nullable().optional().catch(null),
  /** The opening question in the child's wording (approved overlay only); null: the booth's signed phrase. */
  narrative_prompt_tr: z.string().nullable().optional().catch(null),
  narrative_help_tr: z.string().nullable().optional().catch(null),
});
export type ChildPresentation = z.infer<typeof ChildPresentation>;
export const ParentCheck = z.object({ required: z.boolean().default(false), item_ids: z.array(z.string()).default([]) });
export type ParentCheck = z.infer<typeof ParentCheck>;

/** `POST /sessions/{id}/answers/{item_id}/interpret`: what the patient's own words may mean, never applied unconfirmed. */
export const InterpretCandidate = z
  .object({
    code: z.string().nullable().optional(),
    value: z.unknown().optional(),
    label: z.string(),
    quote: z.string().optional(),
    /** Ask an explicit yes/no before using it (always true for red-flag items). */
    confirm_explicitly: z.boolean().optional(),
    /** confident: read unambiguously by the deterministic reader; needs_check (or anything else): ask. */
    confidence: z.enum(["confident", "needs_check"]).catch("needs_check").optional(),
    /** Other items the same words state ("6 gündür" → onset_unit, onset_amount); candidates too. */
    related: z.array(z.object({ item_id: z.string(), value: z.unknown() })).catch([]).optional(),
    /** Sim review r23 m6: the reading as the summary will show it once stored ("1 hafta önce" for "bi hafta oldu"), when more exact than `label`. */
    said_label: z.string().optional().catch(undefined),
  })
  .refine((c) => c.code != null || c.value != null, { message: "candidate without code or value" });
export type InterpretCandidate = z.infer<typeof InterpretCandidate>;
/** A dose unit of a list entry (the booth names it in the session language). */
export const EntryUnit = z.enum(["mg", "mcg", "g", "ml", "unit", "tablet", "capsule", "drop", "puff"]);
export type EntryUnit = z.infer<typeof EntryUnit>;
/** How often, as the patient said it ("günde 2", "sabah akşam", "aç karnına"). */
export const EntryFrequency = z.object({
  times: z.number().int().nullable().optional().default(null),
  per: z.enum(["day", "week", "month"]).nullable().catch(null).optional().default(null),
  when: z.array(z.enum(["morning", "noon", "evening", "bedtime"])).catch([]).optional().default([]),
  food: z.enum(["fasting", "with_food", "before_meal", "after_meal"]).nullable().catch(null).optional().default(null),
  as_needed: z.boolean().catch(false).optional().default(false),
  every_other_day: z.boolean().catch(false).optional().default(false),
});
export type EntryFrequency = z.infer<typeof EntryFrequency>;
/**
 * One medicine, drug allergy or condition the api read from a list answer against its signed lexicon.
 * ok: matched; check: "Bunu doğru mu duydum?"; unknown: no name (a class word, "adını bilmiyorum").
 * Never stored as heard: the patient confirms, corrects or types each before the answer is sent.
 */
export const ListEntry = z.object({
  said: z.string(),
  /** The words of the name itself ("metformil", "tansiyon hapı"): what a correction replaces in the text. */
  heard: z.string().catch("").optional().default(""),
  name: z.string().nullable(),
  ingredient: z.string().nullable().optional().default(null),
  code: z.string().nullable().optional().default(null),
  dose: z.number().nullable().optional().default(null),
  unit: EntryUnit.nullable().catch(null).optional().default(null),
  frequency: EntryFrequency.nullable().catch(null).optional().default(null),
  match: z.enum(["exact", "fuzzy", "unknown"]).catch("unknown"),
  score: z.number().catch(0),
  status: z.enum(["ok", "check", "unknown"]).catch("check"),
  reason: z.string().nullable().optional().default(null),
  drug_class: z.string().nullable().optional().default(null),
  suggestions: z.array(z.string()).catch([]).optional().default([]),
  /** An ICD-10 code the patient typed or said ("E11"); conditions only. */
  icd: z.string().nullable().catch(null).optional().default(null),
  /**
   * Medicine clarification (newer api, ONVIZIT_MED_CLARIFY): "dig" (anything but an exact, unambiguous hit:
   * lexicon names to pick, then "what is it for?"), "verify" (an exact hit: "what is it for?" after "Evet").
   */
  clarify: z.enum(["dig", "verify"]).nullable().catch(null).optional().default(null),
  /** Allergy list: food | environment | contact | drug_class | other (staff only; never shown as a word). */
  category: z.string().nullable().catch(null).optional().default(null),
  /** Allergy list: the lexicon name with the patient's own word ("Domates (pamador)"), what the chip shows. */
  display: z.string().nullable().catch(null).optional().default(null),
});
export type ListEntry = z.infer<typeof ListEntry>;

export const CLARIFY_QUESTIONS = ["indication", "prescriber", "times", "timing", "dose", "appearance", "duration"] as const;
export type ClarifyQuestion = (typeof CLARIFY_QUESTIONS)[number];
/** One tap of a medicine's clarification (sent back with every step and with the answer). */
export type ClarifyTap =
  | { step: "options"; offered: string[]; answer: string }
  | { step: "question"; id: ClarifyQuestion; answer: string | Record<string, unknown> };
/** The next step of a medicine's clarification: names to pick, a question (codes per row) or the end. */
export const ClarifyStep = z.object({
  kind: z.enum(["options", "question", "done"]),
  options: z.array(z.object({ name: z.string(), ingredient: z.string() })).catch([]).default([]),
  question: z.enum(CLARIFY_QUESTIONS).nullable().catch(null).default(null),
  choices: z.record(z.string(), z.array(z.string())).catch({}).default({}),
  outcome: z.enum(["picked", "dont_know", "mismatch", "cap", "exhausted"]).nullable().catch(null).default(null),
  turn: z.number().catch(0).default(0),
  max_turns: z.number().catch(5).default(5),
  result: z
    .object({
      outcome: z.enum(["picked", "dont_know", "mismatch", "cap", "exhausted"]),
      name: z.string().nullable().default(null),
      ingredient: z.string().nullable().default(null),
    })
    .nullable()
    .catch(null)
    .default(null),
});
export type ClarifyStep = z.infer<typeof ClarifyStep>;
/**
 * A yes/no reply that is only list entries ("metoklioprit" to "Düzenli kullandığınız bir ilaç var mı?",
 * "E11" to the long-term illness question): offered as "Metoklopramid mi?". Nothing counts until the
 * patient taps "Evet, bu"; the yes is posted then and the entries wait for the list step
 * (`list_item_id`; null for a single-diagnosis item, whose yes is all there is).
 */
export const ListReply = z.object({
  list_item_id: z.string().nullable().catch(null).default(null),
  kind: z.enum(["medicines", "allergies", "conditions"]).catch("medicines"),
  entries: z
    .array(z.unknown())
    .catch([])
    .transform((list) =>
      list.flatMap((e) => {
        const r = ListEntry.safeParse(e);
        return r.success ? [r.data] : [];
      }),
    ),
  lexicon_version: z.string().nullable().catch(null).optional(),
  source: z.enum(["rules", "llm"]).catch("rules").optional(),
});
export type ListReply = z.infer<typeof ListReply>;
/** A list entry as the patient left it, sent with `POST /answers`. */
/** The spot step's point for one body-place card (owner decision 2026-12-26, C-MED): `code` is the card the patient
 *  picked (the answer's own value, the only input to red flags, routing and the summary); the leaf rolls up to it; x, y
 *  are fractions of the face's drawing (3 decimals) for the clinician's dot. */
export type SpotPoint = { code: string; leaf: string; face: string; x: number; y: number; box: [number, number, number, number] } | { code: string; skipped: true };

export interface ConfirmedEntry {
  said: string | null;
  name: string | null;
  ingredient: string | null;
  code: string | null;
  dose: number | null;
  unit: EntryUnit | null;
  frequency: EntryFrequency | null;
  match: ListEntry["match"];
  score: number;
  icd?: string | null;
  /** picked: a lexicon name tapped on a clarification card that fits what the patient said it is for. */
  decision: "confirmed" | "corrected" | "typed" | "dont_know" | "picked";
  /** The clarification's taps: the api recomputes the result from them (never takes it from the booth). */
  clarify?: { mode: "dig" | "verify"; heard: string | null; status: ListEntry["status"]; reason: string | null; drug_class: string | null; history: ClarifyTap[] };
}
/** A heard word and its speech-to-text probability (0..1; absent from older relays). */
export interface SttWord {
  w: string;
  p?: number;
}

export const Interpretation = z.object({
  item_id: z.string().optional(),
  language: z.string().optional(),
  /** Candidates the booth cannot use (no code or value) are dropped, not fatal. */
  candidates: z
    .array(z.unknown())
    .default([])
    .transform((list) => list.flatMap((c) => {
      const r = InterpretCandidate.safeParse(c);
      return r.success ? [r.data] : [];
    })),
  source: z.string().optional(),
  /** A reply about the conversation instead of an answer: never an answer, never a confirmation. */
  intent: z.enum(["why_asked", "not_understood", "repeat", "stop", "off_topic", "premise_denied", "side_question", "restated"]).nullable().catch(null).optional(),
  /**
   * Owner decisions 98, 99: with `intent` `side_question` ("bu ciddi mi?") or `off_topic` ("Fenerbahçe maçı"),
   * the booth's reply: the signed line `phrase_id` (copy `dialogue`), or the pod's checked variation `text`
   * (Turkish). It guides to the doctor and never answers; Vela says it, then the same question.
   */
  side: z
    .object({
      topic: z.enum(["doctor", "medicine", "wait", "off_topic"]),
      phrase_id: z.string(),
      text: z.string().nullable().catch(null).default(null),
      source: z.enum(["signed", "model"]).catch("signed"),
      /** Owner decision 103: who says it: Vela, the off-screen voice (never Vida). */
      speaker: z.literal("vela").catch("vela").default("vela"),
    })
    .nullable()
    .catch(null)
    .optional(),
  /**
   * With `intent: "premise_denied"` (live booth 2026-12-12): the patient corrects the question's premise
   * ("basim agriyo dedim belim degil" to "Bel ağrınızla birlikte …"). `skip`: posting the words with
   * `premise: true` passes the question over (else it is asked again); `noted`: signed labels of what the
   * words tell. Missing on older servers.
   */
  premise: z
    .object({
      skip: z.boolean(),
      noted: z.array(z.string()).catch([]),
      /** ONVIZIT_SITE_ASK only: the words restate what was told ("dedim ya … başta"); the site's neutral label. */
      restated: z.boolean().catch(false).default(false),
      site_label: z.string().nullable().catch(null).default(null),
      /** Owner decision 105: the denial contradicts the patient's own earlier yes: Vela's one check comes next. */
      confirm: z.boolean().catch(false).default(false),
    })
    .nullable()
    .catch(null)
    .optional(),
  needs_confirmation: z.boolean().default(true),
  /** The patient's reply in proper spelling ("basim catliyo" → "başım çatlıyor"): the only form shown or spoken. */
  display: z.string().nullable().catch(null).optional(),
  /** Set only when the whole reply is a yes/no word ("he", "aynen", "yoo"): the reply to a pending check. */
  yes_no: z.enum(["yes", "no", "unknown"]).nullable().catch(null).optional(),
  /**
   * The reader gave no answer on purpose (a negated verb that is the symptom, an event told beside "şu an
   * yok", "dedim ya" with more words, "şimdi yok" to a "… oldu mu?" question, a relative's history
   * "babam şeker var", a negated or untold option "şeker hastalığı yok"): no candidates, and no model or
   * keyword reading was tried. The booth asks again; missing on older servers.
   */
  abstain: z
    .enum(["symptom_negation", "episodic", "said_before", "past_event", "other_person", "negated_option", "question", "partial_option", "conflicting_options", "mixed_parts", "premise_correction"])
    .nullable()
    .catch(null)
    .optional(),
  /**
   * The reply restates the answer to another item answered earlier ("ateş yok dedim" at a later question):
   * surfaced only, never applied by the server. The booth ignores it for now (follow-up: offer the
   * end-check edit for that item). Missing on older servers.
   */
  correction: z
    .object({ item_id: z.string(), value: z.enum(["yes", "no"]) })
    .nullable()
    .catch(null)
    .optional(),
  /**
   * Sim review r10 M7: "dedim ya terliyorum" where the story already named the item: the signed
   * told-confirm text ("Anlattığınıza göre: …: Evet. Doğru mu?") to put instead of the same question
   * again, with its one candidate taken only on "Evet, doğru". Missing on older servers.
   */
  told_check: z.string().nullable().catch(null).optional(),
  /**
   * Older draft of the contract (top-level flag); the final contract (#31) sets `confidence` per
   * candidate. "confident" = taken at once with a receipt; anything else = the check card.
   */
  confidence: z.string().optional(),
  /** List items (medicine_list, allergy_list, chronic_illness_list): what the words name, each to check. */
  entries: z
    .array(z.unknown())
    .nullable()
    .catch(null)
    .optional()
    .transform((list) =>
      list == null
        ? null
        : list.flatMap((e) => {
            const r = ListEntry.safeParse(e);
            return r.success ? [r.data] : [];
          }),
    ),
  lexicon_version: z.string().nullable().catch(null).optional(),
  /** A number heard with low speech-to-text confidence: ask "Bunu doğru mu duydum?" and offer typing. */
  stt_unsure: z.boolean().catch(false).optional(),
  /** Yes/no items: the reply named list entries (yes plus these, to confirm); null or missing otherwise. */
  list_reply: ListReply.nullable().catch(null).optional(),
});
export type Interpretation = z.infer<typeof Interpretation>;

/** `GET /booth/phrases?lang=xx`: fixed assistant phrases in the session language. */
export const PhraseList = z.object({ lang: z.string(), phrases: z.record(z.string(), z.string()) });
export type PhraseList = z.infer<typeof PhraseList>;

export const Span = z.object({ start: z.number().int(), end: z.number().int() });

export const ExtractedFact = z.object({
  fact_id: z.string(),
  item_id: z.string(),
  label_tr: z.string(),
  value_tr: z.string(),
  /** The value in plain, correctly spelled words (newer extraction lane), e.g. "başım ağrıyor". */
  value_normalized_tr: z.string().nullable().optional(),
  value: z.unknown().optional(),
  spans: z.array(Span).default([]),
  source_text_ref: z.string().optional(),
  /** "reply": noticed in a question-phase reply (deferred to the batched check); "implied": stated by a
   *  history answer (no story span); else the narrative. */
  origin: z.string().nullable().optional(),
});
export type ExtractedFact = z.infer<typeof ExtractedFact>;

/** Multi-turn narrative (#32): turns, limits in force and the items the patient's words cover so far. */
export const NarrativeState = z.object({
  open: z.boolean(),
  turns: z.number().int().default(0),
  max_turns: z.number().int().default(1),
  time_left_s: z.number().nullable().optional(),
  closed_reason: z.string().nullable().optional(),
  /** RB-22: the next signed follow prompt, asked instead of "anything else?" (null: none). */
  follow_prompt: z.object({ n: z.number().int(), text_tr: z.string() }).nullable().optional().catch(null),
  /** Signed labels in the session language; never model text. */
  covered: z
    .array(z.object({ item_id: z.string(), label_tr: z.string(), status: z.string().optional() }))
    .catch([])
    .default([]),
});

export const Screen = z.enum([
  "consent",
  "department",
  "narrative",
  "confirm",
  "question",
  // RED core (owner instruction 2026-12-12): staff are already alerted; a few core questions before "red".
  "red_core",
  "red",
  "summary",
  "readback",
  // The pod: the patient's story read back for approval (onprem-v1 section 10.6).
  "story",
  "research",
  "done",
]);
export type Screen = z.infer<typeof Screen>;

export const Mode = z.enum(["voice", "typed"]);
export type Mode = z.infer<typeof Mode>;

/** One staff handoff line: an item's Turkish label and value (`told_unconfirmed` = told, not confirmed). */
export const StaffEntry = z.object({
  item_id: z.string(),
  label_tr: z.string().nullable().optional().default(null),
  value_tr: z.string().nullable().optional().default(null),
  status: z.string().nullable().optional().default(null),
});
export type StaffEntry = z.infer<typeof StaffEntry>;

/**
 * A red flag said in the story, for staff. `said_tr` (sim review r8 F19, neurological red flags): the patient's own
 * sentences with their time words ("bu sabah … 15 dakika sürdü"), standard spelling, never model text.
 */
export const StaffAlert = z.object({
  item_id: z.string(),
  label_tr: z.string().nullable().optional().default(null),
  said_tr: z.string().nullable().optional().default(null),
});
export type StaffAlert = z.infer<typeof StaffAlert>;

/**
 * Staff-only handoff on RED (always Turkish, never patient-facing, never signed): the RED rule and its items,
 * the complaint, medicines, age/sex, every told but unconfirmed fact, the red-flag mention that closed the story,
 * story/answer conflicts and the patient's stated fears. Absent on an older api; an unreadable block is dropped (the RED screen stays up).
 */
export const StaffHandoff = z.object({
  level: z.string().nullable().optional().default(null),
  trigger: z.object({ rule_id: z.string().nullable(), items: z.array(StaffEntry).default([]) }).nullable().optional().default(null),
  complaint: StaffEntry.nullable().optional().default(null),
  medicines: z.array(StaffEntry).default([]),
  age: StaffEntry.nullable().optional().default(null),
  sex: StaffEntry.nullable().optional().default(null),
  told: z.array(StaffEntry).default([]),
  narrative_alert: z.array(StaffAlert).default([]),
  /** Sim review r8 F2: every red flag the story told as "yes" (not answered "no"), one row each. */
  story_red_flags: z.array(StaffAlert).default([]),
  conflicts: z
    .array(
      z.object({
        item_id: z.string(),
        label_tr: z.string().nullable().optional().default(null),
        said: z.string(),
        answer_tr: z.string().nullable().optional().default(null),
        text_tr: z.string(),
      }),
    )
    .default([]),
  /** Fears the patient stated in the story ("bu tümör mü?"), staff only (sim review r3 m4). */
  concerns: z.array(z.object({ label_tr: z.string().optional(), text_tr: z.string() })).default([]),
  /**
   * Static prompts for staff (round-4 sign-off A14, SIGNOFF.md revision 8): on a RED from dahiliye or
   * gastroenteroloji, "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun". Turkish, staff only.
   */
  prompts: z
    .array(z.object({ code: z.string(), text_tr: z.string() }))
    .catch([])
    .optional()
    .default([]),
  /** RED core (owner instruction 2026-12-12): each core item, its answer or "Sorulmadı, lütfen hastaya sorun". */
  core: z.array(StaffEntry).catch([]).default([]),
  core_status: z.enum(["asking", "done", "patient_stop", "staff_arrived", "time_limit"]).nullable().optional().catch(null).default(null),
  /** Pack revision 11 ("shorten the core"): examination-page items the booth never asks, "Doktor tamamlar". */
  doctor_completes: z.array(StaffEntry).catch([]).default([]),
  /** Structured medicine / allergy / condition lists ("Glifor (metformin) 1000 mg · günde 2 kez", "hasta yazdı"). */
  lists: z
    .array(
      z.object({
        item_id: z.string(),
        label_tr: z.string().nullable().optional().default(null),
        entries: z.array(z.object({ line_tr: z.string(), decision_tr: z.string() })).default([]),
      }),
    )
    .catch([])
    .optional()
    .default([]),
});
export type StaffHandoff = z.infer<typeof StaffHandoff>;

/**
 * The RED core (screen `red_core`, newer api): when it began, the seconds left before the api ends it (the
 * booth reads the state again then), the question budget and why it ended early. Absent on an older api.
 */
/**
 * The booth's own "where" question (ONVIZIT_SITE_ASK, default off; live bug 2026-12-12): keys only, the texts
 * are the booth's draft i18n (`siteAsk`). Absent on an older api and with the flag off.
 */
export const SiteAsk = z.object({
  ask: z.string(),
  options: z.array(z.string()),
  multiple: z.boolean().default(false),
});
export type SiteAsk = z.infer<typeof SiteAsk>;

/**
 * RB-58/59/60 (settings `localisation.*`, on; signed texts only, decision 123): the booth's place question. `kind`:
 * `place` | `side` | `check` (a place the story told, preselected) | `question` (a yes/no question the place
 * opened). `map`: offer the body map. Every word (question, region names, the map's labels in `ui`) is the
 * server's, in the session's language. Absent on an older api and while switched off.
 */
export const LocaliseRegion = z.object({ code: z.string(), label: z.string(), view: z.string(), side: z.string(), zone: z.number().int().nullable().optional() });
export type LocaliseRegion = z.infer<typeof LocaliseRegion>;
export const Localise = z.object({
  kind: z.enum(["place", "side", "check", "question", "kramer", "burns"]),
  area: z.string().nullable().default(null),
  question_id: z.string().nullable().default(null),
  text: z.string(),
  help: z.string().nullable().default(null),
  regions: z.array(LocaliseRegion).default([]),
  preset: z.array(z.string()).default([]),
  view: z.string().default("front"),
  side: z.string().nullable().default(null),
  multiple: z.boolean().default(true),
  map: z.boolean().default(false),
  ui: z.record(z.string(), z.string()).default({}),
  /** Owner decision 135: the body map's finer hand and foot names, sent only once the owner signs them (the draft
   *  words of the localisation overlay); until then the map shows the signed broader names. */
  fine: z.array(z.object({ code: z.string(), label: z.string() })).default([]).catch([]),
  speaker: z.string().default("vela"),
  /** Owner decision 103: Viva's rendered clip of `text` (null: Vela says it live); `help_*` the same for `help`. */
  clip_url: z.string().nullable().default(null),
  help_speaker: z.string().nullable().default(null),
  help_clip_url: z.string().nullable().default(null),
});
export type Localise = z.infer<typeof Localise>;

export const RedCore = z.object({
  started_at: z.string(),
  time_cap_s: z.number().nonnegative(),
  time_left_s: z.number().nonnegative(),
  max_questions: z.number().nullable().optional().default(null),
  asked: z.number().default(0),
  closed_reason: z.string().nullable().optional().default(null),
});

/**
 * RED script. Older api: `text_tr` only (Turkish sessions). Multi-language api: the patient's script in the
 * session language (`text`, or `text_tr` like every other patient field) plus a Turkish copy for staff
 * (`text_tr` beside `text`, or `staff_text_tr`). See `redTexts`.
 */
export const RedScript = z
  .object({
    script_id: z.string(),
    text: z.string().optional(),
    text_tr: z.string().optional(),
    staff_text_tr: z.string().optional(),
    language: z.string().optional(),
    clip_url: ClipUrl.nullable().optional().default(null),
    staff_handoff: StaffHandoff.nullable().optional().catch(null),
  })
  .refine((r) => r.text !== undefined || r.text_tr !== undefined, { message: "red script text missing" });
export type RedScript = z.infer<typeof RedScript>;

/**
 * The model lane behind the interview (GPU): `warming` while it starts (the booth shows a calm hold and
 * the narrative is queued by the server), `unavailable` when the booth goes on without it. Absent on an
 * older api; an unreadable value is treated as absent (the booth just carries on).
 */
export const AiState = z.object({
  state: z.enum(["ready", "warming", "unavailable"]),
  eta_s: z.number().nonnegative().nullable().optional().default(null),
  // The session's wait already ended while the GPU still warms; the server may still read the story
  // later (sim review r7 C2). Not a hold: the booth goes on as with `unavailable`.
  late_read: z.enum(["pending"]).nullable().optional(),
});

/** One end-check edit as the server read it (`POST /confirmations` only; sim round 2, R2-M1). */
export const EditResult = z.object({
  fact_id: z.string(),
  item_id: z.string(),
  /** `noted` (sim review r7, R7-M6): the words read as the value the fact already held; kept, value unchanged. */
  status: z.enum(["applied", "noted", "needs_clarification"]),
  value: z.unknown().optional(),
  /** The value read, for "Şöyle anladım: …" (Turkish option texts). */
  value_tr: z.string().nullable().optional().default(null),
  /** The patient's words no option explains (kept by the server as a note). */
  unmatched: z.array(z.string()).catch([]).default([]),
  noted: z.boolean().catch(false).default(false),
});

/**
 * A structured medicine from the medicine-capture work (newer api, optional): shown as a chip ("Aspirin 100 mg").
 * Unknown shapes are dropped; the row then shows its text value.
 */
/**
 * One medicine (allergy, condition) of a list answer in the panel, as the patient confirmed, corrected or
 * typed it. The api sends the dose as a number with a unit code and the frequency structured (worded here in
 * the session language); a ready string is also accepted.
 */
export const CollectedEntry = z.object({
  name: z.string(),
  dose: z.union([z.number(), z.string()]).nullable().optional(),
  unit: EntryUnit.nullable().catch(null).optional(),
  frequency: z.union([EntryFrequency, z.string()]).nullable().catch(null).optional(),
  status: z.enum(["confirmed", "corrected", "typed", "picked"]).optional().catch(undefined),
});
export type CollectedEntry = z.infer<typeof CollectedEntry>;

export const COLLECTED_STATUSES = ["done", "to_check", "asking", "upcoming", "skipped", "not_needed"] as const;
export const CollectedStatus = z.enum(COLLECTED_STATUSES);

const CollectedProgress = z.object({ done: z.number().int().nonnegative(), total: z.number().int().nonnegative() });

/** One row of the "collected information" panel: signed label, the value as `/summary` renders it, a status. */
export const CollectedItem = z.object({
  item_id: z.string(),
  label_tr: z.string(),
  value_tr: z.string().nullable().optional().default(null),
  status: CollectedStatus,
  /** A multi-choice value's option texts (signed pack text). */
  chips: z.array(z.string()).catch([]).default([]),
  entries: z
    .array(z.unknown())
    .transform((list) => list.flatMap((e) => {
      const r = CollectedEntry.safeParse(e);
      return r.success ? [r.data] : [];
    }))
    .optional()
    .catch(undefined),
  /** What the latest turn changed, for one state (absent otherwise): why a row is `not_needed`… */
  reason: z.enum(["covered_by", "out_of_scope"]).optional().catch(undefined),
  /** …and the signed label of the answer that covers it. */
  by_label: z.string().optional().catch(undefined),
  /** An upcoming row the turn's answer or story fact opened, with that told item's signed label. */
  added: z.boolean().optional().catch(undefined),
  added_by_label: z.string().optional().catch(undefined),
  /** A corrected answer's old value (shown struck through beside the new one). */
  previous_value_tr: z.string().optional().catch(undefined),
  /** An upcoming row's place in the asking order (0 first). */
  rank: z.number().int().nonnegative().optional().catch(undefined),
});
export type CollectedItem = z.infer<typeof CollectedItem>;

export const CollectedSection = z.object({
  section_id: z.string(),
  title_tr: z.string(),
  items: z.array(CollectedItem),
  progress: CollectedProgress,
});
export type CollectedSection = z.infer<typeof CollectedSection>;

/**
 * The patient's live "collected information" panel (display only, never signed, never triage). Null before a
 * department and on RED; absent on an older api. An unreadable block hides the panel, never the session.
 */
export const Collected = z.object({
  language: z.string().optional(),
  sections: z.array(CollectedSection),
  progress: CollectedProgress,
});
export type Collected = z.infer<typeof Collected>;

export const SessionState = z.object({
  session_id: z.string(),
  screen: Screen,
  department: Department.nullable().optional().default(null),
  booked_department: Department.nullable().optional().default(null),
  progress: z.object({
    answered: z.number(),
    estimated_total: z.number(),
    fraction: z.number().min(0).max(1),
  }),
  time_left_s: z.number().nullable().optional().default(null),
  mode: Mode,
  /** Session language (BCP 47 primary tag); absent on an older api, which is Turkish only. */
  language: z.string().optional().default("tr"),
  question: Question.nullable().optional().default(null),
  red: RedScript.nullable().optional().default(null),
  pending_confirmations: z.array(ExtractedFact).default([]),
  can_finish_early: z.boolean().default(false),
  /** Scopes granted on this session (server truth, survives a cookie resume). */
  consents: z.array(z.string()).default([]),
  /** Whether this session is offered research (off for a test patient's session unless the pod allows it);
   * absent on an older api, which decides by the booth's research switch alone. */
  research_offered: z.boolean().optional().catch(undefined),
  /** Absent on an older api (single-turn narrative). */
  narrative: NarrativeState.nullable().optional().catch(null),
  /** Items a reply already mentioned; they wait for the batched check and are not asked again. */
  deferred: z.array(z.string()).catch([]).default([]),
  ai: AiState.optional().catch(undefined),
  collected: Collected.nullable().optional().catch(null),
  red_core: RedCore.nullable().optional().catch(null),
  site_ask: SiteAsk.nullable().optional().catch(null),
  localise: Localise.nullable().optional().catch(null),
  /** RB-47: who answers in a paediatric visit, child mode and the parent check; null or absent everywhere else. */
  answerer: AnswererState.nullable().optional().catch(null),
  presentation: ChildPresentation.nullable().optional().catch(null),
  parent_check: ParentCheck.nullable().optional().catch(null),
  /** The spoken line's source and mascot hints (on-prem, newer api); absent otherwise. */
  utterance: z.lazy(() => Utterance).nullable().optional().catch(null),
  /** Pack revision 22 (sign-off item SC7): `proxy` when a relative types for the patient; absent on an older api. */
  informant: z.enum(["patient", "proxy"]).optional().catch(undefined),
  /** Only on the `POST /confirmations` reply (absent on an older api, which refused the batch with 422). */
  edit_results: z.array(EditResult).optional().catch(undefined),
});
export type SessionState = z.infer<typeof SessionState>;

export const StartSessionResponse = z.object({
  session_id: z.string(),
  resume_until: z.string(),
  state: SessionState,
  /** Site N6, the pod: the language asked for is not installed or offered on this server; the session is in Turkish. */
  language_fallback: z.string().nullable().optional(),
});
export type StartSessionResponse = z.infer<typeof StartSessionResponse>;

/** `told_unconfirmed` (sim review r8 F2): told in the story or a reply, never confirmed; `value_tr` carries the
 * api's "Anlattınız, kontrol edilmedi: <value>" in the session language. Never an answer. */
export const SummaryItemStatus = z.enum(["answered", "not_asked", "unknown", "skipped", "told_unconfirmed"]);

export const SummaryItem = z.object({
  item_id: z.string(),
  label_tr: z.string(),
  value_tr: z.string(),
  status: SummaryItemStatus,
  evidence: z.array(z.object({ kind: z.string(), ref: z.string() })).default([]),
  /** Where the answer came from (answered and unknown items). */
  source: z.enum(["narrative", "answer", "implied"]).optional(),
  confirmed: z.boolean().optional(),
});
export type SummaryItem = z.infer<typeof SummaryItem>;

export const SummarySection = z.object({
  section_id: z.string(),
  title_tr: z.string(),
  items: z.array(SummaryItem),
  approved: z.boolean(),
  clip_url: ClipUrl.nullable().optional().default(null),
});

export const TriageLevel = z.enum(["GREEN", "YELLOW", "RED"]);

export const PatientSummary = z.object({
  sections: z.array(SummarySection),
  readback_text_tr: z.string(),
  triage: z.object({ level: TriageLevel, patient_text_tr: z.string() }),
  language: z.string().optional(),
  /** Facts still awaiting the patient's confirmation. */
  unconfirmed: z.array(z.string()).default([]),
  document_hash: z.string(),
});
export type PatientSummary = z.infer<typeof PatientSummary>;

export const ReadbackResponse = z.object({
  recording_id: z.string(),
  transcript_match: z.number().min(0).max(1),
});
export type ReadbackResponse = z.infer<typeof ReadbackResponse>;

export const IntakeRecordingResponse = z.object({ recording_id: z.string() });
export type IntakeRecordingResponse = z.infer<typeof IntakeRecordingResponse>;

export const SignatureResponse = z.object({
  signed_document_id: z.string(),
  server_signature: z.string(),
  key_id: z.string(),
});
export type SignatureResponse = z.infer<typeof SignatureResponse>;

export const ResearchResponse = z.object({ withdrawal_code: z.string().nullable() });
export type ResearchResponse = z.infer<typeof ResearchResponse>;
export const ResearchPassageResponse = z.object({ accepted: z.boolean() });
export type ResearchPassageResponse = z.infer<typeof ResearchPassageResponse>;

/** `POST /sessions/{id}/research/readalong`: how many readings were kept. */
export const ResearchReadalongResponse = z.object({ stored: z.number() });

export const DoneInfo = z.object({
  visit_time: z.string().nullable(),
  location_tr: z.string().nullable(),
});
export type DoneInfo = z.infer<typeof DoneInfo>;

export const SttMessage = z.object({
  type: z.enum(["partial", "final"]),
  text: z.string(),
  /** `p`: the word's probability (0..1), from relays that have it; a low one asks the patient to check. */
  words: z
    .array(z.object({ w: z.string(), start_ms: z.number().nullable(), end_ms: z.number().nullable(), p: z.number().min(0).max(1).optional() }))
    .default([]),
  stt_run_id: z.string(),
});
export type SttMessage = z.infer<typeof SttMessage>;

/**
 * The hearing service's verdict on one utterance (`{"type": "hearing"}`, sent after its final to a booth
 * that asked for it; services/inference voice/hearing.py). Numbers and words only.
 */
export const SttHearing = z.object({
  type: z.literal("hearing"),
  stt_run_id: z.string(),
  utterance: z.number().int(),
  rms_dbfs: z.number(),
  noise_dbfs: z.number(),
  snr_db: z.number(),
  clipping_pct: z.number(),
  speech_ratio: z.number(),
  speech_ms: z.number().optional(),
  confidence: z.number().min(0).max(1).nullable(),
  quality: z.enum(["good", "poor"]),
  distance: z.enum(["far", "good", "close"]),
  reason: z.enum(["ok", "clipped", "loud", "quiet", "noisy", "choppy", "low_confidence"]),
});
export type SttHearing = z.infer<typeof SttHearing>;

/** A spoken line and who speaks it (owner decision 103); an answer without `speaker` is Viva's own voice. */
export const TtsResponse = z.object({ clip_url: ClipUrl, speaker: Speaker.optional() });

export const ApiErrorBody = z.object({
  error: z.object({
    code: z.string(),
    message_tr: z.string(),
    /** Patient text in the session language (non-Turkish sessions, patient routes). */
    message: z.string().optional(),
    language: z.string().optional(),
    retryable: z.boolean(),
    /** `value_out_of_range` (owner report 2026-12): the item's own bounds, as strings. */
    min: z.union([z.string(), z.number()]).optional(),
    max: z.union([z.string(), z.number()]).optional(),
    /** The admin panel's reference code of a booth error ("Kiosk hataları"). */
    reference: z.string().optional(),
  }),
});

/** `GET /booth/languages`: enabled session languages, in order; `name` is the language's own name. */
export const LanguageInfo = z.object({
  code: z.string(),
  name: z.string(),
  dir: z.enum(["ltr", "rtl"]).default("ltr"),
  reviewed: z.boolean().default(true),
});
export type LanguageInfo = z.infer<typeof LanguageInfo>;
export const LanguageList = z.array(LanguageInfo);

/** BFF-only: who is at the booth right now. Not part of services/api. */
export const BoothContext = z.object({
  staff: z.object({ display_name: z.string() }).nullable(),
  session_id: z.string().nullable(),
  /** `lean_confirm`: fewer confirmation taps (ONVIZIT_LEAN_CONFIRM, default on; signed 2026-12-12). */
  features: z.object({ research_enabled: z.boolean(), lean_confirm: z.boolean().optional() }),
  terms_version: z.string(),
  departments: z.array(Department).default([]),
  /**
   * The server's deployment profile (the BFF's ONVIZIT_DEPLOYMENT; on the pod, `GET /booth/presentation`).
   * It picks the legal texts (src/i18n/legal.ts); an older BFF without it is the cloud product.
   */
  deployment: z.enum(DEPLOYMENTS).catch("cloud").default("cloud"),
});
export type BoothContext = z.infer<typeof BoothContext>;

export const CONSENT_SCOPES = ["health_data_processing", "ai_processing_cross_border", "voice_recording", "research"] as const;
export type ConsentScope = (typeof CONSENT_SCOPES)[number];
export type Attestation = "read_aloud" | "content_correct" | "kvkk_ack";
export type YesNoValue = "yes" | "no" | "unknown" | "not_understood";

/** `POST /booth/lookup` (on-prem, onprem-v1 section 5.3): the day's appointments for the verification screen. */
export const LookupAppointment = z.object({
  choice_id: z.string(),
  display_name: z.string(),
  sex: z.string().nullable().optional().default(null),
  age_years: z.number().nullable().optional().default(null),
  department: z.string(),
  doctor: z.string().nullable().optional().default(null),
  date: z.string(),
  time: z.string().nullable().optional().default(null),
  existing: z.object({ status: z.string() }).passthrough().nullable().optional().catch(null),
});
export type LookupAppointment = z.infer<typeof LookupAppointment>;
export const LookupResponse = z.object({ lookup_id: z.string(), expires_at: z.string().optional(), appointments: z.array(LookupAppointment).min(1) });
export type LookupResponse = z.infer<typeof LookupResponse>;

/** `GET /sessions/{id}/story` (pod, onprem-v1 section 10.6): the patient's own story, sentence by sentence. */
export const StoryView = z.object({
  story_sha256: z.string(),
  text: z.string(),
  sentences: z.array(z.object({ n: z.number(), text: z.string(), fact_ids: z.array(z.string()) })),
  decision: z.enum(["approved", "not_approved"]).nullable(),
  can_decide: z.boolean(),
  /** The questions the patient typed for the doctor, as stored, in the visit's language (owner decision). */
  patient_questions: z.array(z.string()).catch([]).default([]),
});
export type StoryView = z.infer<typeof StoryView>;

/** `POST /sessions/{id}/research/story-align` (RB-64): the times of the words of one sentence for the highlight. */
export const StoryAlign = z.object({
  n: z.number(),
  source: z.string(),
  words_read: z.number(),
  words: z.array(z.object({ word_index: z.number().int(), start_ms: z.number(), end_ms: z.number() })),
});
export type StoryAlign = z.infer<typeof StoryAlign>;

/**
 * The line spoken now, as the api describes it (onprem-v1 section 7.3). `source: "followup"` is a question
 * the model phrased live: Vela asks it, off screen (`speaker`, owner decisions 103, 104). Absent on an api
 * that does not send it.
 */
export const Utterance = z.object({
  id: z.string().optional(),
  /** `side`: owner decisions 103-105, a line Vela says (off screen, never Vida): the check of an earlier yes. */
  source: z.enum(["signed", "followup", "story", "side"]).catch("signed"),
  speaker: Speaker.optional(),
  text: z.string().optional(),
  mascot: z.object({ state: z.string().optional(), video_url: z.string().nullable().optional() }).passthrough().nullable().optional().catch(null),
});
export type Utterance = z.infer<typeof Utterance>;
