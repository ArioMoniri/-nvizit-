import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import type { Page, Route } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { en } from "../../src/i18n/en";
import { ru } from "../../src/i18n/ru";
import { tr } from "../../src/i18n/tr";

/**
 * Recorded-fixture booth API. Intercepts the browser's same-origin calls (`/bff/*`, `/api/v1/*`)
 * and answers from tests/fixtures, advancing a small scripted session the way services/api does.
 */

const dir = fileURLToPath(new URL("../fixtures/", import.meta.url));
const load = <T = unknown>(name: string): T => JSON.parse(readFileSync(`${dir}${name}`, "utf8")) as T;

type Json = Record<string, unknown>;
type StateName = "consent" | "department" | "narrative" | "confirm" | "question_1" | "question_2" | "question_3" | "red_core" | "red" | "summary" | "readback" | "story" | "research" | "done";

export interface Recorded {
  method: string;
  path: string;
  body: unknown;
}

export interface Scenario {
  /**
   * Answering "yes" to the first question triggers the RED rule: staff are alerted and, like services/api, the
   * RED core comes first (one core question here), then the RED screen once it is answered or stopped.
   */
  redOnFirstYes?: boolean;
  /** Start already signed in with a running session at this state (resume). */
  resumeAt?: StateName;
  mode?: "voice" | "typed";
  /** Booth has research switched on (enables intake audio recording). */
  research?: boolean;
  /** Skip the interview after consent (the full-flow test covers it): the next state is this one. */
  afterConsent?: StateName;
  /** Booth has fewer confirmation taps switched on (ONVIZIT_LEAN_CONFIRM). */
  lean?: boolean;
  /** Session language of a resumed session (a started one takes the start-session body's). */
  language?: Lang;
  /** The api has no `GET /booth/phrases`, interpret or corrections (older api): the booth falls back. */
  legacy?: boolean;
  /** Correcting an answer to "yes" raises RED (a correction can raise RED, never clear it). */
  redOnCorrectionYes?: boolean;
  /** Replace fields of the question served at question_1 (typed-tray checks: onset strip, 0–10 scale). */
  firstQuestion?: Json;
  /** A paediatric visit asks `firstQuestion` (not the scripted ear question) on question_1. */
  childAsksFirstQuestion?: boolean;
  /** Replace fields of the question served at question_2 (kit 3f.2: two yes/no questions in a row). */
  secondQuestion?: Json;
  /** Replace the end check's pending facts (kit 3f.2, C-SIM finding 3: answers read with a check, no spans). */
  confirmFacts?: Json[];
  /** Multi-turn narrative (#32): the narrative stays open for up to this many turns, until `done: true`. */
  narrativeTurns?: number;
  /** Departments the booth context lists (staff picker, patient picker); default: the fixture's three. */
  departments?: Json[];
  /** No booked department: the patient picks one straight away. */
  unbooked?: boolean;
  /** The end check (`confirm`) carries the outstanding question, so a reply to it can go through interpret. */
  checkQuestion?: boolean;
  /**
   * The model lane (`ai` on the session state, services/api #GPU): absent by default (older api). With
   * `warmPolls` the state says `warming` (with `eta_s`) for that many `GET state` polls, then `ready`; a
   * narrative posted while warming is queued and taken once ready (the state moves on to the check).
   */
  ai?: "ready" | "unavailable" | { warmPolls: number; eta_s?: number | null };
  /** Clips are real (a short silent WAV) instead of 404, so the booth's player stays "speaking". */
  clips?: boolean;
  /**
   * Letter timing of the clips (`/api/v1/clips/<sha>.align.json`, services/inference voice/alignment.py):
   * `POST /tts` then answers with a content-addressed clip and this file is its timing. Absent: no file (404),
   * the booth estimates it.
   */
  alignment?: Json;
  /** The api sends the "collected information" panel (`collected`) on the conversation's screens. */
  collected?: boolean;
  /** Items of that panel the patient skipped (status `skipped`, no value): RB-62's notepad shows them as missing. */
  collectedSkipped?: string[];
  /**
   * RB-47: a paediatric visit with child mode on. `age` gives the band the way services/api does (6 to 12
   * playful, 13 to 17 teen); `answerer` starts with the choice already made (a resumed session).
   */
  child?: { age: number; answerer?: "parent" | "child"; confirmWithParent?: boolean };
  /**
   * The booth's presentation settings (`GET /booth/presentation`, on-prem): merged over the registry's
   * defaults with `ui.mode: stage`. Absent: 404, as in the cloud product (the chat view).
   */
  presentation?: Json;
  /** The question at this state was phrased live (`utterance.source: followup`): the colleague asks it. */
  followupAt?: StateName;
  /** RB-58/59: the place question (body map) at question_1, from tests/fixtures/localise.json, until answered. */
  localise?: "head" | "body" | "abdomen" | "hand" | "foot" | "leg" | "arm" | "neck" | "lower_back" | "face" | "upper_back" | "chest" | "all" | "handsigned" | "allsigned";
  /** The follow-up has Vida's cached clip (default); false: no clip, so Vela asks it. */
  followupClip?: boolean;
  /**
   * Owner decision 177: the question at this state is one of the department's prepared follow-up questions,
   * asked by Vida (`question.speaker: vida`) with his own clip of it.
   */
  vidaAt?: StateName;
}

/** The host's default intro (Turkish), as the settings registry has it. */
const HOST_INTRO_TR = [
  "Merhaba, hoş geldiniz! Ben Viva.",
  "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.",
  "Bu da ekip arkadaşım Vida. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?",
];
/** The signed en/ar/ru lines of the host and the colleague (owner decision 144), as `settings_registry` has them. */
const HOST_LINES: Record<"en" | "ar" | "ru", { intro: Record<string, string>; handover_line: string; return_line: string }> = {
  en: {
    intro: {
      "Merhaba, hoş geldiniz! Ben Viva.": "Hello, welcome! I'm Viva.",
      "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.": "Until your doctor calls you, let's have a little chat together. You tell me and I take notes, so your doctor does not have to ask everything again from the start.",
      "Bu da ekip arkadaşım Vida. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?": "And this is my teammate Vida. If a question comes to his mind along the way, he will step in, so don't be surprised. Shall we begin if you are ready?",
    },
    handover_line: "My colleague has a question for you.",
    return_line: "Thank you, I have noted that. Let's continue.",
  },
  ar: {
    intro: {
      "Merhaba, hoş geldiniz! Ben Viva.": "مرحبًا، أهلًا وسهلًا بكم! أنا فيفا.",
      "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.": "إلى أن يناديكم طبيبكم، لنتحدث قليلًا معًا. تحدثوا أنتم وأنا أدوّن الملاحظات، حتى لا يضطر طبيبكم إلى أن يسأل عن كل شيء من البداية.",
      "Bu da ekip arkadaşım Vida. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?": "وهذا زميلي في الفريق Vida. إذا خطر له سؤال في أثناء ذلك فسيتدخل، فلا تتفاجؤوا. هل نبدأ إن كنتم مستعدين؟",
    },
    handover_line: "لدى زميلي سؤال لكم.",
    return_line: "شكرًا، دوّنت ذلك. لنتابع.",
  },
  ru: {
    intro: {
      "Merhaba, hoş geldiniz! Ben Viva.": "Здравствуйте, добро пожаловать! Я Вива.",
      "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.": "Пока Ваш врач Вас не вызвал, давайте немного побеседуем. Вы рассказываете, а я записываю, чтобы врачу не пришлось расспрашивать обо всём заново.",
      "Bu da ekip arkadaşım Vida. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?": "А это мой коллега Vida. Если у него по ходу возникнет вопрос, он вмешается, не удивляйтесь. Если Вы готовы, начнём?",
    },
    handover_line: "У моего коллеги есть к Вам вопрос.",
    return_line: "Спасибо, я записала. Продолжим.",
  },
};
/**
 * `languages` as `settings_registry.presentation` serves it: the host's Turkish intro lines in each other booth
 * language (a line with no signed translation left out), so a scenario's own `host.intro_lines` (none: no intro)
 * holds in every language, as on the api.
 */
function hostLanguages(intro: unknown): Json {
  const lines = Array.isArray(intro) ? (intro as string[]) : [];
  return Object.fromEntries(
    (Object.keys(HOST_LINES) as (keyof typeof HOST_LINES)[]).map((lang) => {
      const own = HOST_LINES[lang];
      return [lang, { intro_lines: lines.flatMap((l) => (own.intro[l] ? [own.intro[l]] : [])), handover_line: own.handover_line, return_line: own.return_line }];
    }),
  );
}

/** The settings registry's defaults as the presentation endpoint serves them, with the stage view on. */
export const STAGE_PRESENTATION: Json = {
  version: 1,
  host: { intro_lines: HOST_INTRO_TR },
  languages: hostLanguages(HOST_INTRO_TR),
  colleague: { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." },
  voice: { rate_default: 1.2, rate_min: 0.8, rate_max: 1.6, rate_step: 0.1, barge_in: true, confirm_heard: true, answer_max_s: 20 },
  mascot: { enabled: true, clips_enabled: true },
  pen_sound: { enabled: true, volume: 0.15 },
  ui: { mode: "stage" },
  celebrations: { level: "subtle" },
  stage: { icon_animations: false },
  reports: { enabled: true },
  // Owner decision 162: the hearing hint and lines are signed, `hearing.prompts` on at install.
  hearing: { prompts: true },
};

const PEDIATRI = { code: "pediatri", name_tr: "Çocuk Sağlığı ve Hastalıkları (Pediatri)" };
type Worded = { text: string; help?: string | null; options?: Record<string, string> };
/** The scripted paediatric questions: signed text, the parent wording and the child wording of the overlay. */
const CHILD_QUESTIONS: Record<string, { base: Json; parent: Worded; child: Worded; topic: string | null; emoji: string | null; serious?: boolean }> = {
  question_1: {
    base: { item_id: "ear_side", kind: "single_choice", label_tr: "Hangi kulak", tier: "T2", allow_skip: false, allow_unknown: true, unit: null, group_id: null, clip_url: null, help_tr: null, options: [{ code: "sag", text_tr: "Sağ kulağı" }, { code: "sol", text_tr: "Sol kulağı" }, { code: "iki", text_tr: "İki kulağı da" }] },
    parent: { text: "Çocuğunuzun hangi kulağı ağrıyor?" },
    child: { text: "Hangi kulağın ağrıyor?", options: { sag: "Sağ kulağım", sol: "Sol kulağım", iki: "İkisi de" } },
    topic: "ear",
    emoji: "👂",
  },
  question_2: {
    base: { item_id: "child_breathing_difficulty", kind: "yes_no", label_tr: "Nefes almada zorluk", tier: "T0", red_flag: true, allow_skip: false, allow_unknown: true, unit: null, group_id: null, clip_url: null, help_tr: null, options: [] },
    parent: { text: "Çocuğunuz nefes almakta zorlanıyor mu, ya da nefes alırken kaburgaların arası içeri çekiliyor mu?" },
    child: { text: "Nefes almakta zorlanıyor musun, ya da nefes alırken kaburgalarının arası içeri çekiliyor mu?" },
    topic: null,
    emoji: null,
    serious: true,
  },
  question_3: {
    base: { item_id: "current_medicines", kind: "yes_no", label_tr: "Düzenli kullanılan ilaç", tier: "T0", allow_skip: false, allow_unknown: true, unit: null, group_id: null, clip_url: null, help_tr: null, options: [] },
    parent: { text: "Çocuğunuzun her gün ya da düzenli kullandığı bir ilaç var mı?" },
    child: { text: "Her gün ya da düzenli kullandığın bir ilaç var mı?" },
    topic: "medicine",
    emoji: "💊",
  },
};

const NOT_FOUND = { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } };
/** Screens on which `PUT /answers/{item_id}` is allowed (services/api). */
const CORRECTABLE = new Set(["narrative", "confirm", "question", "red_core", "red"]);

const DICTS = { tr, en, ar, ru } as const;

/** Patient spellings the api's normaliser corrects (services/api `display`), as recorded on staging. */
const DISPLAY: Record<string, string> = {
  "basim catliyo": "başım çatlıyor",
  "basim agriyo": "başım ağrıyor",
  "midem bulaniyo": "midem bulanıyor",
};

/** Whole-reply yes/no words (services/api `yes_no_reply`): set only when the reply is nothing else. */
const YES_WORDS = new Set(["evet", "he", "hee", "hı hı", "hıhı", "aynen", "tamam", "olur", "doğru", "evet doğru", "yes", "да", "نعم"]);
const NO_WORDS = new Set(["hayır", "hayir", "yok", "yoo", "yo", "değil", "hayır değil", "no", "нет", "لا"]);

/** The reply in proper spelling: the recorded correction, else the patient's words, trimmed. */
export function displayOf(text: string): string {
  const t = text.trim().replace(/\s+/g, " ");
  return DISPLAY[t.toLocaleLowerCase("tr-TR")] ?? t;
}

export function yesNoOf(text: string): "yes" | "no" | null {
  const t = text.toLocaleLowerCase("tr-TR").replace(/[.,!?]/g, " ").replace(/\s+/g, " ").trim();
  if (!t || t.split(" ").length > 3) return null;
  return YES_WORDS.has(t) ? "yes" : NO_WORDS.has(t) ? "no" : null;
}

/**
 * Stand-in for the api's interpret endpoint: whole-word yes/no words, digits and option names. Like
 * the real one it only proposes; the booth reads every candidate back before anything is submitted.
 */
function interpret(q: Json, text: string, lang: Lang): Json[] {
  const d = DICTS[lang];
  const said = ` ${text.toLocaleLowerCase(lang).replace(/[.,!?]/g, " ")} `;
  const has = (w: string) => said.includes(` ${w.toLocaleLowerCase(lang)} `);
  const quote = text;
  if (q.kind === "yes_no") {
    if (d.voice.unknown.some(has)) return [{ code: "unknown", label: d.chat.unknown, quote }];
    if (d.voice.no.some(has)) return [{ code: "no", label: d.chat.no, quote }];
    if (d.voice.yes.some(has)) return [{ code: "yes", label: d.chat.yes, quote }];
    return [];
  }
  if (q.kind === "number") {
    const n = /\d+(?:[.,]\d+)?/.exec(text)?.[0];
    return n ? [{ value: Number(n.replace(",", ".")), label: `${n} ${(q.unit as Json | null)?.text_tr ?? ""}`.trim(), quote }] : [];
  }
  if (q.kind === "free_text") {
    const display = displayOf(text);
    return display ? [{ value: display, label: display, quote }] : [];
  }
  const options = (q.options as { code: string; text_tr: string }[] | undefined) ?? [];
  return options.filter((o) => has(o.text_tr)).map((o) => ({ code: o.code, label: o.text_tr, quote }));
}

export type Lang = "tr" | "en" | "ar" | "ru";

export const ALL_LANGUAGES: Json[] = [
  { code: "tr", name: "Türkçe", dir: "ltr", reviewed: true },
  { code: "en", name: "English", dir: "ltr", reviewed: false },
  { code: "ar", name: "العربية", dir: "rtl", reviewed: false },
  { code: "ru", name: "Русский", dir: "ltr", reviewed: false },
];

interface Overlay {
  department_names: Record<string, string>;
  questions: Record<string, Json>;
  red: Json;
}

export class FixtureApi {
  phase: "signed_out" | "staff" | "session";
  current: StateName;
  summary = load<Json>("summary.json");
  readonly calls: Recorded[] = [];
  private mode: "voice" | "typed";
  /** The department staff picked on P2 (`booked_department` of the start-session body). */
  private booked: string | null | undefined = undefined;
  language: Lang;
  /** Items with an answer (a correction needs one: `409 not_answered`). */
  readonly answered = new Set<string>();
  /**
   * Like services/api: the consent's `research_interest`, while research is on, makes the session go to
   * the research screen after signing instead of straight to done.
   */
  researchAsked = false;
  /** RB-47: who answers now, whether a red-flag fact was told and whether the parent check is done. */
  answerer: "parent" | "child" | null = null;
  redTold = false;
  parentChecked = false;

  constructor(private readonly scenario: Scenario = {}) {
    this.mode = scenario.mode ?? "typed";
    this.language = scenario.language ?? "tr";
    this.phase = scenario.resumeAt ? "session" : "signed_out";
    this.current = scenario.resumeAt ?? "consent";
    this.answerer = scenario.child?.answerer ?? null;
  }

  /** RB-47: the state as services/api renders it for a paediatric visit with child mode on. */
  private childState(s: Json): Json {
    const child = this.scenario.child;
    if (!child) return s;
    const band = child.age < 6 ? "none" : child.age <= 12 ? "playful" : "teen";
    const options = band === "none" ? ["parent"] : ["parent", "child"];
    const red = s.screen === "red_core" || s.screen === "red";
    const mode = red || this.answerer !== "child" || band === "none" ? "off" : band;
    s.department = PEDIATRI;
    s.booked_department = PEDIATRI;
    s.answerer = {
      value: this.answerer,
      required: this.answerer === null && s.screen === "narrative" && options.length > 1,
      options,
      age_band: band,
      age_source: "appointment",
      can_switch: this.answerer !== null && options.length > 1 && ["narrative", "confirm", "question", "summary"].includes(String(s.screen)),
    };
    s.presentation = {
      child_mode: mode,
      audience: red && this.answerer ? "parent" : (this.answerer ?? "patient"),
      voice_rate: mode === "off" ? null : 1.0,
      celebrate: mode !== "off" && !this.redTold,
      celebration_level: mode === "off" ? null : this.redTold ? "off" : mode === "playful" ? "full" : "subtle",
      cheer_expression: mode === "playful" && !this.redTold ? "clap" : null,
      narrative_prompt_tr: this.answerer === "child" && s.screen === "narrative" ? "Bugün seni buraya ne getirdi? Kendi sözlerinle anlatabilirsin." : null,
      narrative_help_tr: this.answerer === "child" && s.screen === "narrative" ? "Seni en çok ne rahatsız ediyorsa onunla başla, acele etme." : null,
    };
    const rows = (this.summary.sections as { items: { item_id: string }[] }[]).flatMap((x) => x.items).slice(0, 2);
    const pending = child.confirmWithParent === false || this.parentChecked || this.answerer !== "child" ? [] : rows.map((r) => r.item_id);
    s.parent_check = child.confirmWithParent === false ? null : { required: pending.length > 0 && s.screen === "summary", item_ids: pending };
    const scripted = CHILD_QUESTIONS[this.current];
    if (scripted && s.screen === "question") {
      const worded = this.answerer === "child" ? scripted.child : scripted.parent;
      const base = scripted.base as Json & { options: { code: string; text_tr: string }[] };
      s.question = {
        ...base,
        text_tr: worded.text,
        options: base.options.map((o) => ({ ...o, text_tr: worded.options?.[o.code] ?? o.text_tr })),
        audience: this.answerer ?? "patient",
        decoration:
          mode === "off"
            ? null
            : mode === "teen" || scripted.serious
              ? { topic: null, emoji: null, reward: "none", mascot_expression: scripted.serious ? "care" : "calm" }
              : { topic: scripted.topic, emoji: scripted.emoji, reward: "star", mascot_expression: "smile" },
      };
    }
    return s;
  }

  /** The scripted state in the session language, the way the multi-language api serves it. */
  /** Narrative turns taken so far (multi-turn scenario). */
  narrativeTurn = 0;
  /** RB-58/59: the place question was answered (POST localise). */
  localised = false;
  /** `GET state` polls answered so far (the warming scenario counts them). */
  statePolls = 0;
  /** Narrative texts the server queued while the model was warming. */
  readonly queuedNarrative: string[] = [];

  /** `ai` as the api would send it now (undefined: the field is absent). */
  ai(): Json | undefined {
    const a = this.scenario.ai;
    if (!a) return undefined;
    if (a === "ready" || a === "unavailable") return { state: a, eta_s: null };
    return this.statePolls < a.warmPolls ? { state: "warming", eta_s: a.eta_s === undefined ? 300 : a.eta_s } : { state: "ready", eta_s: null };
  }

  private warming(): boolean {
    return this.ai()?.state === "warming";
  }

  state(): Json {
    const s: Json = { ...load<Json>(`states/${this.current}.json`), mode: this.mode, language: this.language };
    const ai = this.ai();
    if (ai) s.ai = ai;
    if (this.current === "question_1" && this.scenario.firstQuestion) s.question = { ...(s.question as Json), ...this.scenario.firstQuestion };
    if (this.current === "question_2" && this.scenario.secondQuestion) s.question = { ...(s.question as Json), ...this.scenario.secondQuestion };
    if (this.current === "confirm" && this.scenario.checkQuestion) s.question = load<Json>("states/question_2.json").question;
    if (this.current === "confirm" && this.scenario.confirmFacts) s.pending_confirmations = this.scenario.confirmFacts;
    if (this.scenario.unbooked || this.booked === null) {
      s.booked_department = null;
      if (this.current === "department") s.department = null;
    }
    else if (this.booked) s.booked_department = this.departments().find((d) => d.code === this.booked) ?? { code: this.booked, name_tr: this.booked };
    if (this.current === "narrative" && this.scenario.narrativeTurns)
      s.narrative = {
        open: true,
        turns: this.narrativeTurn,
        max_turns: this.scenario.narrativeTurns,
        time_left_s: 120,
        closed_reason: null,
        covered: this.narrativeTurn ? [{ item_id: "chief_complaint", label_tr: "Göğüs ağrısı", status: "pending" }, { item_id: "onset", label_tr: "Ne zamandır", status: "pending" }] : [],
      };
    if (this.scenario.collected) s.collected = collectedFor(this.current, s, this.scenario.collectedSkipped, !!this.scenario.child);
    this.childState(s);
    if (this.current === "question_1" && this.scenario.child && this.scenario.childAsksFirstQuestion && this.scenario.firstQuestion) s.question = { ...(s.question as Json), ...this.scenario.firstQuestion, audience: this.answerer ?? "patient", decoration: null };
    if (this.current === "question_1" && this.scenario.localise && !this.localised) {
      s.localise = load<Record<string, Json>>("localise.json")[`${this.scenario.localise}_${this.language === "ar" ? "ar" : "tr"}`];
      s.question = null;
    }
    if (this.scenario.followupAt === this.current) {
      s.utterance = { id: "fu-1", source: "followup", mascot: { state: "checking_notes", video_url: null } };
      // Vida speaks only his own cached clips (owner decision 103): the follow-up comes with one unless the
      // scenario asks for a follow-up without it (then Vela asks it).
      if (s.question && this.scenario.followupClip !== false) s.question = { ...(s.question as Json), clip_url: "/api/v1/clips/vida-followup.mp3" };
    }
    if (this.scenario.vidaAt === this.current && s.question) s.question = { ...(s.question as Json), speaker: "vida", clip_url: "/api/v1/clips/vida-prepared.mp3" };
    // The api sends the patient's script and a Turkish copy for staff.
    if (s.red) s.red = { ...(s.red as Json), staff_text_tr: (s.red as Json).text_tr, language: this.language };
    if (this.language === "tr") return s;
    const o = load<Overlay>(`i18n/${this.language}.json`);
    const dept = (d: unknown) => (d ? { ...(d as Json), names: { [this.language]: o.department_names[(d as Json).code as string] } } : d);
    s.department = dept(s.department);
    s.booked_department = dept(s.booked_department);
    const q = s.question as Json | null;
    if (q) s.question = { ...q, ...o.questions[q.item_id as string] };
    if (s.red) s.red = { ...(s.red as Json), ...o.red };
    return s;
  }

  /** The departments the booth context lists. */
  departments(): Json[] {
    return this.scenario.departments ?? (load<Json>("context_staff.json").departments as Json[]);
  }

  /** The booth was given back a session left mid-way (onprem-v1 section 5.4, `resumed: true`): its next
   *  reads are that session at `at`. */
  resumeTo(at: StateName): void {
    this.phase = "session";
    this.current = at;
  }

  posts(path: string): unknown[] {
    return this.calls.filter((c) => c.method === "POST" && c.path.endsWith(path)).map((c) => c.body);
  }

  puts(path: string): unknown[] {
    return this.calls.filter((c) => c.method === "PUT" && c.path.endsWith(path)).map((c) => c.body);
  }

  async install(page: Page): Promise<void> {
    await page.route("**/bff/**", (route) => this.handle(route));
    await page.route("**/api/v1/**", (route) => this.handle(route));
  }

  private json(route: Route, body: unknown, status = 200) {
    return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  }

  private async handle(route: Route): Promise<void> {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();
    let body: unknown = null;
    const ct = req.headers()["content-type"] ?? "";
    if ((method === "POST" || method === "PUT") && ct.includes("application/json")) body = req.postDataJSON();
    // Multipart uploads (read-back, research passage): the raw form, to check its fields.
    else if (method === "POST" && ct.includes("multipart/form-data")) body = { multipart: req.postDataBuffer()?.toString("latin1") ?? "" };
    this.calls.push({ method, path, body });

    if (path === "/bff/context") {
      const name = this.phase === "signed_out" ? "context_signed_out.json" : this.phase === "staff" ? "context_staff.json" : "context_session.json";
      const ctx = load<Json>(name);
      if (this.scenario.research) ctx.features = { ...(ctx.features as Json), research_enabled: true };
      if (this.scenario.lean) ctx.features = { ...(ctx.features as Json), lean_confirm: true };
      if (this.scenario.departments) ctx.departments = this.scenario.departments;
      return this.json(route, ctx);
    }
    if (path === "/bff/auth/login") {
      // Staff identity provider round trip, condensed: signed in, back to the booth.
      this.phase = "staff";
      return route.fulfill({ status: 303, headers: { location: "/" } });
    }
    if (path === "/bff/reset") {
      this.phase = "signed_out";
      this.current = "consent";
      return this.json(route, { ok: true });
    }
    if (path === "/api/v1/booth/languages") {
      return this.json(route, ALL_LANGUAGES);
    }
    if (path === "/api/v1/booth/phrases") {
      const lang = url.searchParams.get("lang") as Lang | null;
      if (this.scenario.legacy || !lang || !(lang in DICTS)) return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
      return this.json(route, { lang, phrases: DICTS[lang].chat.phrases });
    }
    if (path === "/api/v1/booth/presentation") {
      const p = this.scenario.presentation;
      if (!p) return this.json(route, NOT_FOUND, 404);
      const host = (p.host as Json | undefined) ?? (STAGE_PRESENTATION.host as Json);
      return this.json(route, { ...STAGE_PRESENTATION, languages: hostLanguages(host.intro_lines), ...p });
    }
    if (path === "/api/v1/tts") return this.json(route, { clip_url: this.scenario.alignment ? `/api/v1/clips/${ALIGNED_CLIP}.mp3` : "/api/v1/clips/fixture.mp3" });
    if (path.endsWith(".align.json")) return this.scenario.alignment ? this.json(route, this.scenario.alignment) : route.fulfill({ status: 404, body: "" });
    if (path.startsWith("/api/v1/clips/")) return this.scenario.clips ? route.fulfill({ status: 200, contentType: "audio/wav", body: silentWav() }) : route.fulfill({ status: 404, body: "" });
    if (path === "/api/v1/booth/sessions") {
      const lang = (body as Json | null)?.language;
      this.language = lang === "en" || lang === "ar" || lang === "ru" ? lang : "tr";
      const booked = (body as Json | null)?.booked_department;
      this.booked = typeof booked === "string" ? booked : booked === null ? null : undefined;
      this.phase = "session";
      this.current = "consent";
      return this.json(route, { ...load<Json>("start_session.json"), state: this.state() }, 201);
    }

    const m = path.match(/^\/api\/v1\/sessions\/[^/]+\/(.+)$/);
    if (!m) return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
    const sub = m[1]!;
    const b = (body ?? {}) as Json;
    if (method === "POST" && /^answers\/[^/]+\/interpret$/.test(sub)) {
      if (this.scenario.legacy) return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
      const q = (this.state().question ?? {}) as Json;
      // Like services/api: only the current engine question (`409 question_mismatch`); the closing question for
      // the doctor (dq-1, owner decision 106) is never one, so it is always refused (C-SIM finding 5).
      if (sub.split("/")[1] !== q.item_id || q.item_id === "dq-1") return this.json(route, { error: { code: "question_mismatch", message_tr: "Soru değişti.", retryable: false } }, 409);
      const text = String(b.text ?? "");
      // Like services/api: `display` is the reply in proper spelling (the only form shown); `yes_no` is set
      // only when the whole reply is a yes/no word ("he", "aynen", "yoo"), for a check that is pending.
      return this.json(route, { candidates: interpret(q, text, this.language), needs_confirmation: true, display: displayOf(text), yes_no: yesNoOf(text) });
    }
    if (method === "PUT" && /^answers\/[^/]+$/.test(sub)) {
      if (this.scenario.legacy) return this.json(route, NOT_FOUND, 404);
      const item = decodeURIComponent(sub.slice("answers/".length));
      const screen = String(load<Json>(`states/${this.current}.json`).screen);
      if (!CORRECTABLE.has(screen)) return this.json(route, { error: { code: "invalid_screen", message_tr: "Bu adım şu an yapılamaz.", retryable: false } }, 409);
      if (!this.answered.has(item)) return this.json(route, { error: { code: "not_answered", message_tr: "Bu soru henüz yanıtlanmadı.", retryable: false } }, 409);
      if (this.scenario.redOnCorrectionYes && b.value === "yes") this.current = "red_core";
      return this.json(route, this.state());
    }
    if (method === "POST" && sub === "localise") {
      if (!this.scenario.localise || this.localised) return this.json(route, { error: { code: "localise_not_open", message_tr: "Bu adım şu an yapılamaz.", retryable: false } }, 409);
      this.localised = true;
      return this.json(route, this.state());
    }
    // RB-57: line timings and line reports (ids only), like services/api.
    if (method === "POST" && sub === "timings") return this.json(route, { accepted: Array.isArray(b.samples) ? b.samples.length : 0 }, 202);
    if (method === "POST" && sub === "line-reports") return this.json(route, { reported: true }, 201);
    // Issue 396: one hearing prompt, counted by kind (the panel's İzleme).
    if (method === "POST" && sub === "hearing") return this.json(route, { counted: true }, 202);
    if (method === "POST" && sub === "red/core/stop") {
      // Like services/api: the core ends at once (idempotent on the RED screen).
      if (this.current === "red_core") this.current = "red";
      if (this.current !== "red") return this.json(route, { error: { code: "invalid_screen", message_tr: "Bu adım şu an yapılamaz.", retryable: false } }, 409);
      return this.json(route, this.state());
    }
    switch (`${method} ${sub}`) {
      case "GET state":
        if (this.warming()) {
          this.statePolls += 1;
          // Ready now: the queued story is taken, the server moves on to the check.
          if (!this.warming() && this.queuedNarrative.length && this.current === "narrative") this.current = "confirm";
        }
        return this.json(route, this.state());
      case "POST consent":
        this.researchAsked = b.research_interest === true && this.scenario.research === true;
        this.current = this.scenario.afterConsent ?? "department";
        return this.json(route, this.state());
      case "POST department":
        this.current = "narrative";
        return this.json(route, this.state());
      case "POST narrative":
        if (this.scenario.child && this.answerer === null && this.scenario.child.age >= 6)
          return this.json(route, { error: { code: "answerer_required", message_tr: "Önce soruları kimin yanıtlayacağını seçin.", retryable: false } }, 409);
        if (this.warming()) {
          // The model is still starting: the server keeps the words and stays on the narrative.
          this.queuedNarrative.push(String(b.text ?? ""));
          return this.json(route, this.state());
        }
        if (this.scenario.narrativeTurns && !b.done && ++this.narrativeTurn < this.scenario.narrativeTurns) return this.json(route, this.state());
        this.current = "confirm";
        return this.json(route, this.state());
      case "POST confirmations":
        this.current = "question_1";
        return this.json(route, this.state());
      case "POST mode":
        this.mode = b.mode === "voice" ? "voice" : "typed";
        return this.json(route, this.state());
      case "POST answerer":
        // Like services/api: 404 outside a paediatric visit with child mode on; the choice is recorded.
        if (!this.scenario.child) return this.json(route, { error: { code: "answerer_not_applicable", message_tr: "Bu görüşmede yanıtlayan seçilmez.", retryable: false } }, 404);
        this.answerer = b.answerer === "child" ? "child" : "parent";
        return this.json(route, this.state());
      case "POST parent-check":
        this.parentChecked = true;
        this.answerer = "parent";
        return this.json(route, this.state());
      case "POST answers":
        if (typeof b.item_id === "string" && !b.skipped) this.answered.add(b.item_id);
        if (this.scenario.child && b.item_id === "child_breathing_difficulty" && b.value !== "no") this.redTold = true;
        if (this.current === "red_core") this.current = "red";
        else if (this.current === "question_1") this.current = this.scenario.redOnFirstYes && b.value === "yes" ? "red_core" : "question_2";
        else if (this.current === "question_2") this.current = "question_3";
        else if (this.current === "question_3") this.current = "summary";
        return this.json(route, this.state());
      case "POST finish-early":
        this.current = "summary";
        return this.json(route, this.state());
      case "GET summary":
        return this.json(route, this.summary);
      case "POST summary/edits": {
        const sections = (this.summary.sections as { items: Json[] }[]).map((s) => ({
          ...s,
          items: s.items.map((it) => (it.item_id === b.item_id ? { ...it, value_tr: String(b.value), status: "answered" } : it)),
        }));
        this.summary = { ...this.summary, sections, document_hash: "4b1e0c9d7a2f5e8b3c6d9a0f1e4b7c2d5a8f0e3b6c9d2a5f8e1b4c7d0a3f6e9b" };
        return this.json(route, this.summary);
      }
      case "POST summary/approve":
        if (this.scenario.child && this.answerer === "child" && this.scenario.child.confirmWithParent !== false && !this.parentChecked)
          return this.json(route, { error: { code: "parent_check_required", message_tr: "Önce bir ebeveynin çocuğun yanıtlarını kontrol etmesi gerekiyor.", retryable: false } }, 409);
        this.current = "readback";
        return this.json(route, this.state());
      case "POST summary/tts":
        return this.json(route, { clip_url: "/api/v1/clips/fixture.mp3" });
      case "POST readback":
        return this.json(route, { recording_id: "0193a1b2-0003-7000-8000-000000000001", transcript_match: 0.94 });
      case "POST recordings/intake":
        return this.json(route, { recording_id: `0193a1b2-0005-7000-8000-${String(this.posts("/recordings/intake").length).padStart(12, "0")}` }, 201);
      case "POST research":
        this.current = "done";
        return this.json(route, { withdrawal_code: b.consent === true ? "K7QM-2XRP-9DTA" : null });
      case "POST research/readalong":
        // Like services/api: only with the code the research answer just gave.
        return b.withdrawal_code === "K7QM-2XRP-9DTA"
          ? this.json(route, { stored: Array.isArray(b.readings) ? b.readings.length : 0 }, 202)
          : this.json(route, { error: { code: "research_consent_required", message_tr: "Araştırma onayı yok.", retryable: false } }, 403);
      case "POST research/passage":
        // Like services/api: accepted, voice-converted and stored in the background.
        return this.json(route, { accepted: true }, 202);
      case "POST signature":
        this.current = this.researchAsked ? "research" : "done";
        return this.json(route, load("signature.json"));
      case "GET done":
        return this.json(route, load("done.json"));
      case "GET story":
        // The pod's story read-back (flow 2): served on the story screen and after it, in the session language
        // (the api builds it from the signed template lines in that language).
        return this.json(route, { ...load<Json>(this.language === "tr" ? "story.json" : `story_${this.language}.json`), language: this.language });
      case "POST story/decision":
        // Like the engine: the decision ends the questions; research follows when the patient ticked it.
        this.current = this.scenario.research ? "research" : "done";
        return this.json(route, this.state());
      case "POST research/story-chunks":
        return this.json(route, { accepted: true }, 202);
      default:
        return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
    }
  }
}

/** 2 s of 8 kHz 8-bit mono silence: a real, playable clip. */
/** The content address of the clip whose timing `Scenario.alignment` is. */
export const ALIGNED_CLIP = "3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3";

function silentWav(): Buffer {
  const n = 16_000;
  const head = Buffer.alloc(44);
  head.write("RIFF", 0);
  head.writeUInt32LE(36 + n, 4);
  head.write("WAVEfmt ", 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20);
  head.writeUInt16LE(1, 22);
  head.writeUInt32LE(8000, 24);
  head.writeUInt32LE(8000, 28);
  head.writeUInt16LE(1, 32);
  head.writeUInt16LE(8, 34);
  head.write("data", 36);
  head.writeUInt32LE(n, 40);
  return Buffer.concat([head, Buffer.alloc(n, 128)]);
}

export const narrativeText = readFileSync(`${dir}narrative.txt`, "utf8");


/**
 * The "collected information" panel as services/api builds it for the scripted kardiyoloji session: signed
 * labels and section titles in the session language (the api reads them from the pack translation, here
 * a test table in the same words where the signed Arabic pack has them), values as the summary renders
 * them (an option in the session language, the patient's own words as typed); null off the conversation's
 * screens and on RED. Facts told in the story wait for the patient's check (`to_check`) from the moment
 * they are told, as in the api (build_collected: a pending fact), never as still to come.
 */
export function collectedFor(current: StateName, s: Json, skipped: readonly string[] = [], child = false): Json | null {
  if (!["narrative", "confirm", "question_1", "question_2", "question_3"].includes(current)) return null;
  const asking = ((s.question as Json | null)?.item_id as string | undefined) ?? null;
  const step = current === "question_1" ? 1 : current === "question_2" ? 2 : current === "question_3" ? 3 : current === "confirm" ? 4 : 0;
  const ar = s.language === "ar";
  // A paediatric visit: the signed child pack's titles (common_cocuk: "Çocuğunuzun şikâyeti", "شكوى طفلكم").
  // The child pack has no adult "Ağrınız" section (round 3: "Ağrınız" / "الألم لديكم" read as the mother's
  // own pain): its place is taken by the signed paediatri ear module ("Kulak ağrısı", "ألم الأذن"), with
  // its signed labels, and the child's complaint in a parent's words.
  const kid: Record<string, [string, string]> = { complaint: ["Çocuğunuzun şikâyeti", "شكوى طفلكم"], pain: ["Kulak ağrısı", "ألم الأذن"], medications: ["İlaçları ve alerjileri", "الأدوية والحساسية"], history: ["Çocuğunuzun sağlık bilgileri", "معلومات طفلكم الصحية"] };
  const kidRows: Record<string, { label: [string, string]; value?: [string, string] }> = {
    chief_complaint: { label: ["Ana şikâyet", "الشكوى الرئيسية"], value: ["İki gündür kulağı ağrıyor, geceleri uyanıyor", "أذنه تؤلمه منذ يومين، ويستيقظ في الليل"] },
    chest_pain: { label: ["Kulak ağrısı", "ألم الأذن"] },
    exertional: { label: ["Kulak akıntısı", "إفرازات من الأذن"] },
    pain_score: { label: ["Hangi kulak", "الأذن المصابة"] },
    // Round 4: no adult row under a child's ear pain (the Arabic child answers showed "pain spreading to the
    // arm" under "his ear has hurt for two days"): the child pack's own rows in their place.
    cp_radiation_arm: { label: ["Ateş", "الحمى"] },
    med_aspirin_dose: { label: ["Ateş düşürücü dozu", "جرعة خافض الحرارة"] },
    hypertension: { label: ["Aşıları", "التطعيمات"] },
  };
  type Row = { item_id: string; label_tr: string; value_tr: string | null; chips?: string[]; at: number; told?: boolean; ar: { label: string; value?: string; chips?: string[] } };
  const sections: { section_id: string; title_tr: string; title_ar: string; rows: Row[] }[] = [
    {
      section_id: "complaint",
      title_tr: "Şikâyetiniz",
      title_ar: "شكواكم",
      rows: [
        { item_id: "chief_complaint", label_tr: "Ana şikâyet", value_tr: "Göğsümde baskı var, merdiven çıkınca artıyor", at: 1, ar: { label: "الشكوى الرئيسية", value: "أشعر بضغط في صدري، ويزداد عندما أصعد الدرج" } },
        { item_id: "onset", label_tr: "Başlangıç zamanı", value_tr: "2 gün önce", at: 1, ar: { label: "وقت البدء", value: "قبل يومين" } },
        { item_id: "cp_radiation_arm", label_tr: "Kola yayılan ağrı", value_tr: "Hayır", at: 2, ar: { label: "ألم يمتد إلى الذراع", value: "لا" } },
      ],
    },
    {
      section_id: "pain",
      title_tr: "Ağrınız",
      title_ar: "الألم لديكم",
      rows: [
        { item_id: "chest_pain", label_tr: "Göğüs ağrısı", value_tr: "Evet", at: 5, told: true, ar: { label: "ألم الصدر", value: "نعم" } },
        { item_id: "exertional", label_tr: "Eforla artan ağrı", value_tr: "Evet", at: 5, told: true, ar: { label: "ألم يزداد مع الجهد", value: "نعم" } },
        { item_id: "pain_score", label_tr: "Ağrı şiddeti", value_tr: null, at: 9, ar: { label: "درجة الألم" } },
      ],
    },
    {
      section_id: "medications",
      title_tr: "İlaçlarınız ve alerjileriniz",
      title_ar: "أدويتكم والحساسية لديكم",
      rows: [
        { item_id: "current_medicines", label_tr: "Düzenli kullanılan ilaç", value_tr: "Evet", at: 1, ar: { label: "دواء يُستخدم بانتظام", value: "نعم" } },
        { item_id: "med_aspirin_dose", label_tr: "Aspirin dozu", value_tr: "100 mg", at: 3, ar: { label: "جرعة الأسبرين" } },
        { item_id: "allergies", label_tr: "Alerji", value_tr: "Evet", at: 2, ar: { label: "الحساسية", value: "نعم" } },
        { item_id: "allergy_kinds", label_tr: "Alerji türü", value_tr: "Penisilin, Polen", chips: ["Penisilin", "Polen"], at: 2, ar: { label: "نوع الحساسية", value: "البنسلين، حبوب اللقاح", chips: ["البنسلين", "حبوب اللقاح"] } },
      ],
    },
    {
      section_id: "history",
      title_tr: "Sağlık bilgileriniz",
      title_ar: "معلوماتكم الصحية",
      rows: [
        { item_id: "assoc_symptoms", label_tr: "Eşlik eden belirtiler", value_tr: null, at: 4, ar: { label: "أعراض مصاحبة" } },
        { item_id: "hypertension", label_tr: "Yüksek tansiyon", value_tr: null, at: 9, ar: { label: "ارتفاع ضغط الدم" } },
      ],
    },
  ];
  let done = 0;
  let total = 0;
  const out = sections.map((sec) => {
    const items = sec.rows.map((r) => {
      const status = r.item_id === asking ? "asking" : skipped.includes(r.item_id) ? "skipped" : r.told && step >= 1 ? "to_check" : r.at <= step && !r.told ? "done" : "upcoming";
      const k = child ? kidRows[r.item_id] : undefined;
      const value = k?.value ? k.value[ar ? 1 : 0] : ar ? (r.ar.value ?? r.value_tr) : r.value_tr;
      const chips = ar ? (r.ar.chips ?? r.chips) : r.chips;
      const label = k ? k.label[ar ? 1 : 0] : ar ? r.ar.label : r.label_tr;
      return { item_id: r.item_id, label_tr: label, value_tr: status === "done" || status === "to_check" ? value : null, status, chips: status === "done" ? (chips ?? []) : [] };
    });
    const d = items.filter((i) => i.status === "done").length;
    done += d;
    total += items.length;
    const title = child && kid[sec.section_id] ? kid[sec.section_id]![ar ? 1 : 0] : ar ? sec.title_ar : sec.title_tr;
    return { section_id: sec.section_id, title_tr: title, items, progress: { done: d, total: items.length } };
  });
  return { language: ar ? "ar" : "tr", sections: out, progress: { done, total } };
}
