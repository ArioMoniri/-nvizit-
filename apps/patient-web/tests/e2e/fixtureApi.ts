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
type StateName = "consent" | "department" | "narrative" | "confirm" | "question_1" | "question_2" | "question_3" | "red_core" | "red" | "summary" | "readback" | "research" | "done";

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
  /** Languages `GET /booth/languages` lists; null answers 404 like an older api. */
  languages?: Json[] | null;
  /** The api has no `GET /booth/phrases`, interpret, corrections or staff call (older api): the booth falls back. */
  legacy?: boolean;
  /** Correcting an answer to "yes" raises RED (a correction can raise RED, never clear it). */
  redOnCorrectionYes?: boolean;
  /** Replace fields of the question served at question_1 (typed-tray checks: onset strip, 0–10 scale). */
  firstQuestion?: Json;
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
  /** The api sends the "collected information" panel (`collected`) on the conversation's screens. */
  collected?: boolean;
  /**
   * The booth's presentation settings (`GET /booth/presentation`, on-prem): merged over the registry's
   * defaults with `ui.mode: stage`. Absent: 404, as in the cloud product (the chat view).
   */
  presentation?: Json;
  /** The question at this state was phrased live (`utterance.source: followup`): the colleague asks it. */
  followupAt?: StateName;
}

/** The settings registry's defaults as the presentation endpoint serves them, with the stage view on. */
export const STAGE_PRESENTATION: Json = {
  version: 1,
  host: {
    intro_lines: [
      "Merhaba, hoş geldiniz! Ben Viva.",
      "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.",
      "Bu da ekip arkadaşım Vida. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?",
    ],
  },
  colleague: { mode: "voice_only", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." },
  voice: { rate_default: 1.2, rate_min: 0.8, rate_max: 1.6, rate_step: 0.1, barge_in: true },
  mascot: { enabled: true, clips_enabled: true },
  pen_sound: { enabled: true, volume: 0.15 },
  ui: { mode: "stage" },
  celebrations: { level: "subtle" },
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
  /** The latest `POST /staff-call` (one per minute, else `429 rate_limited`). */
  staffCall: { at: string; reason: string } | null = null;

  constructor(private readonly scenario: Scenario = {}) {
    this.mode = scenario.mode ?? "typed";
    this.language = scenario.language ?? "tr";
    this.phase = scenario.resumeAt ? "session" : "signed_out";
    this.current = scenario.resumeAt ?? "consent";
  }

  /** The scripted state in the session language, the way the multi-language api serves it. */
  /** Narrative turns taken so far (multi-turn scenario). */
  narrativeTurn = 0;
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
    const s: Json = { ...load<Json>(`states/${this.current}.json`), mode: this.mode, language: this.language, staff_call: this.staffCall };
    const ai = this.ai();
    if (ai) s.ai = ai;
    if (this.current === "question_1" && this.scenario.firstQuestion) s.question = { ...(s.question as Json), ...this.scenario.firstQuestion };
    if (this.current === "confirm" && this.scenario.checkQuestion) s.question = load<Json>("states/question_2.json").question;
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
    if (this.scenario.collected) s.collected = collectedFor(this.current, s);
    if (this.scenario.followupAt === this.current) s.utterance = { id: "fu-1", source: "followup", mascot: { state: "checking_notes", video_url: null } };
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
      const list = this.scenario.languages === undefined ? ALL_LANGUAGES : this.scenario.languages;
      if (!list) return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
      return this.json(route, list);
    }
    if (path === "/api/v1/booth/phrases") {
      const lang = url.searchParams.get("lang") as Lang | null;
      if (this.scenario.legacy || !lang || !(lang in DICTS)) return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
      return this.json(route, { lang, phrases: DICTS[lang].chat.phrases });
    }
    if (path === "/api/v1/booth/presentation") {
      const p = this.scenario.presentation;
      if (!p) return this.json(route, NOT_FOUND, 404);
      return this.json(route, { ...STAGE_PRESENTATION, ...p });
    }
    if (path === "/api/v1/tts") return this.json(route, { clip_url: "/api/v1/clips/fixture.mp3" });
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
      // Like services/api: only the current question (`409 question_mismatch`).
      if (sub.split("/")[1] !== q.item_id) return this.json(route, { error: { code: "question_mismatch", message_tr: "Soru değişti.", retryable: false } }, 409);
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
    if (method === "POST" && sub === "staff-call") {
      if (this.scenario.legacy) return this.json(route, NOT_FOUND, 404);
      if (this.staffCall && Date.now() - Date.parse(this.staffCall.at) < 60_000)
        return this.json(route, { error: { code: "rate_limited", message_tr: "Lütfen biraz bekleyip yeniden deneyin.", retryable: true } }, 429);
      this.staffCall = { at: new Date().toISOString(), reason: String(b.reason ?? "patient_request") };
      return this.json(route, { status: "accepted", called_at: this.staffCall.at }, 202);
    }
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
      case "POST answers":
        if (typeof b.item_id === "string" && !b.skipped) this.answered.add(b.item_id);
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
      case "POST research/passage":
        // Like services/api: accepted, voice-converted and stored in the background.
        return this.json(route, { accepted: true }, 202);
      case "POST signature":
        this.current = this.researchAsked ? "research" : "done";
        return this.json(route, load("signature.json"));
      case "GET done":
        return this.json(route, load("done.json"));
      default:
        return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
    }
  }
}

/** 2 s of 8 kHz 8-bit mono silence: a real, playable clip. */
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
 * The "collected information" panel as services/api builds it for the scripted kardiyoloji session (Turkish
 * signed labels, values as the summary renders them); null off the conversation's screens and on RED.
 */
export function collectedFor(current: StateName, s: Json): Json | null {
  if (!["narrative", "confirm", "question_1", "question_2", "question_3"].includes(current)) return null;
  const asking = ((s.question as Json | null)?.item_id as string | undefined) ?? null;
  const step = current === "question_1" ? 1 : current === "question_2" ? 2 : current === "question_3" ? 3 : current === "confirm" ? 4 : 0;
  type Row = { item_id: string; label_tr: string; value_tr: string | null; chips?: string[]; at: number; told?: boolean };
  const sections: { section_id: string; title_tr: string; rows: Row[] }[] = [
    {
      section_id: "complaint",
      title_tr: "Şikâyetiniz",
      rows: [
        { item_id: "chief_complaint", label_tr: "Ana şikâyet", value_tr: "Göğsümde baskı var, merdiven çıkınca artıyor", at: 1 },
        { item_id: "onset", label_tr: "Başlangıç zamanı", value_tr: "2 gün önce", at: 1 },
        { item_id: "cp_radiation_arm", label_tr: "Kola yayılan ağrı", value_tr: "Hayır", at: 2 },
      ],
    },
    {
      section_id: "pain",
      title_tr: "Ağrınız",
      rows: [
        { item_id: "chest_pain", label_tr: "Göğüs ağrısı", value_tr: "Evet", at: 5, told: true },
        { item_id: "exertional", label_tr: "Eforla artan ağrı", value_tr: "Evet", at: 5, told: true },
        { item_id: "pain_score", label_tr: "Ağrı şiddeti", value_tr: null, at: 9 },
      ],
    },
    {
      section_id: "medications",
      title_tr: "İlaçlarınız ve alerjileriniz",
      rows: [
        { item_id: "current_medicines", label_tr: "Düzenli kullanılan ilaç", value_tr: "Evet", at: 1 },
        { item_id: "med_aspirin_dose", label_tr: "Aspirin dozu", value_tr: "100 mg", at: 3 },
        { item_id: "allergies", label_tr: "Alerji", value_tr: "Evet", at: 2 },
        { item_id: "allergy_kinds", label_tr: "Alerji türü", value_tr: "Penisilin, Polen", chips: ["Penisilin", "Polen"], at: 2 },
      ],
    },
    {
      section_id: "history",
      title_tr: "Sağlık bilgileriniz",
      rows: [
        { item_id: "assoc_symptoms", label_tr: "Eşlik eden belirtiler", value_tr: null, at: 4 },
        { item_id: "hypertension", label_tr: "Yüksek tansiyon", value_tr: null, at: 9 },
      ],
    },
  ];
  let done = 0;
  let total = 0;
  const out = sections.map((sec) => {
    const items = sec.rows.map((r) => {
      const status = r.item_id === asking ? "asking" : r.told && step >= 4 ? "to_check" : r.at <= step && !r.told ? "done" : "upcoming";
      return { item_id: r.item_id, label_tr: r.label_tr, value_tr: status === "done" || status === "to_check" ? r.value_tr : null, status, chips: status === "done" ? (r.chips ?? []) : [] };
    });
    const d = items.filter((i) => i.status === "done").length;
    done += d;
    total += items.length;
    return { section_id: sec.section_id, title_tr: sec.title_tr, items, progress: { done: d, total: items.length } };
  });
  return { language: "tr", sections: out, progress: { done, total } };
}
