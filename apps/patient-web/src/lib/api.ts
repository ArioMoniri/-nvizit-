import { apiUrl, credentialsMode, wsUrl } from "@onvizit/ui/runtime";
import { z } from "./zod";
import type { Lang } from "@/i18n";
import type { Reading } from "./readingLog";
import { Presentation } from "./presentation";
import { traceHeaders } from "./trace";
import {
  ApiErrorBody,
  BoothContext,
  ClarifyStep,
  DoneInfo,
  IntakeRecordingResponse,
  Interpretation,
  LanguageList,
  LookupResponse,
  PatientSummary,
  PhraseList,
  ReadbackResponse,
  ResearchPassageResponse,
  ResearchReadalongResponse,
  ResearchResponse,
  SessionState,
  SignatureResponse,
  StartSessionResponse,
  StoryAlign,
  StoryView,
  TtsResponse,
  type Attestation,
  type ClarifyTap,
  type ConfirmedEntry,
  type SpotPoint,
  type ConsentScope,
  type ListEntry,
  type Mode,
  type SttWord,
} from "./schemas";

/**
 * Typed client for the booth API (docs/contracts/api.md, v1).
 * The browser talks to its own origin by default: `/api/v1/*` is proxied to services/api and `/bff/*`
 * is answered by the Next.js BFF (server mode) or by the gateway (static build). A static build may be
 * pointed elsewhere by `/runtime-config.json` (see `@onvizit/ui/runtime`); paths here stay rooted.
 */

export const API_PREFIX = "/api/v1";

/** The answer to the booth's place question (RB-58/59/60). */
export interface LocaliseAnswer {
  area: string | null;
  question_id: string | null;
  codes?: string[];
  text?: string;
  not_sure?: boolean;
  value?: "yes" | "no" | "unknown";
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryable: boolean;
  readonly messageTr: string | null;
  /** The patient's text in the session language (`message`, non-Turkish sessions) and its language. */
  readonly patient: { text: string; language: string } | null;
  /** `value_out_of_range` (owner report 2026-12): the item's own bounds the server refused the number by. */
  readonly bounds: { min: number; max: number } | null;
  /** `429`: the seconds the api's `Retry-After` asks the booth to wait; null otherwise. */
  retryAfter: number | null = null;
  /** The admin panel's reference code of this error (`B-7K3Q`, "Kiosk hataları"); null when the answer had none. */
  reference: string | null = null;

  constructor(
    status: number,
    code: string,
    messageTr: string | null,
    retryable: boolean,
    patient: { text: string; language: string } | null = null,
    bounds: { min: number; max: number } | null = null,
  ) {
    super(code);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.messageTr = messageTr;
    this.retryable = retryable;
    this.patient = patient;
    this.bounds = bounds;
  }
}

type Fetcher = typeof fetch;

/** A reference code as the api makes it: `B-` and four Crockford base32 characters. */
export const REFERENCE = /^B-[0-9A-HJKMNP-TV-Z]{4}$/;
/**
 * The stored clip of one signed T.C.-screen line, by phrase key, before any session (#425; the pod's
 * `GET /booth/phrase-clips/{key}`, no free text): 404 where the pod has no clip of it.
 */
export function phraseClipUrl(key: string, language: string): string {
  return apiUrl(`${API_PREFIX}/booth/phrase-clips/${encodeURIComponent(key)}?language=${encodeURIComponent(language)}`);
}

/** What the booth reports when no server answer carried a reference (services/api routes_kiosk_errors). */
export type BoothErrorReport = { error_class: "network" | "client"; endpoint: string; method: "GET" | "POST"; code: string; status: number };

async function parseError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  const parsed = ApiErrorBody.safeParse(body);
  if (parsed.success) {
    const e = parsed.data.error;
    const patient = e.message && e.language ? { text: e.message, language: e.language } : null;
    const [min, max] = [Number(e.min), Number(e.max)];
    const bounds = e.min != null && e.max != null && Number.isFinite(min) && Number.isFinite(max) ? { min, max } : null;
    const err = withRetryAfter(new ApiError(res.status, e.code, e.message_tr, e.retryable, patient, bounds), res);
    err.reference = e.reference && REFERENCE.test(e.reference) ? e.reference : null;
    return err;
  }
  return withRetryAfter(new ApiError(res.status, `http_${res.status}`, null, res.status >= 500 || res.status === 429), res);
}

function withRetryAfter(err: ApiError, res: Response): ApiError {
  const s = Number(res.headers?.get?.("Retry-After"));
  if (Number.isFinite(s) && s > 0) err.retryAfter = Math.min(3600, Math.ceil(s));
  return err;
}

async function request<S extends z.ZodTypeAny>(
  fetcher: Fetcher,
  path: string,
  schema: S,
  init?: RequestInit,
): Promise<z.infer<S>> {
  let res: Response;
  try {
    res = await fetcher(apiUrl(path), {
      credentials: credentialsMode(),
      cache: "no-store",
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
        ...traceHeaders(),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError(0, "network", null, true);
  }
  if (!res.ok) throw await parseError(res);
  let json: unknown;
  try {
    json = await res.json();
  } catch {
    throw new ApiError(res.status, "invalid_json", null, true);
  }
  const parsed = schema.safeParse(json);
  if (!parsed.success) throw new ApiError(res.status, "invalid_response", null, false);
  return parsed.data;
}

/** RB-57: one latency the booth measured for a line. */
export type LineTiming = { route: "clip" | "live_tts" | "stt" | "silent"; ms: number; item_id?: string | null; wording_id?: string | null; clip_id?: string | null; speaker?: "viva" | "vida" | "vela" | null; cached?: boolean | null };
/** The reasons of the "Sorun bildir" sheet, in the order it lists them (the api also takes an older booth's two). */
/** The reasons the api takes (migration 0029); ``question`` and ``media`` are the signed booth's. */
export const REPORT_REASONS = ["no_sound", "pronunciation", "not_understood", "misheard", "slow", "display", "other", "question", "media"] as const;
/** The reasons the booth offers: owner decision 121's signed set only (#328's newer ones wait on the owner's sign-off, 2026-12-24). */
export const REPORT_CATEGORIES = ["pronunciation", "question", "media", "other"] as const;
export type ReportCategory = (typeof REPORT_CATEGORIES)[number];
export type LineReport = {
  category: ReportCategory;
  item_id?: string | null;
  wording_id?: string | null;
  clip_id?: string | null;
  live: boolean;
  speaker?: "viva" | "vida" | "vela" | null;
  note?: string | null;
  /** The booth screen the report was sent from, and the booth build. */
  screen?: string;
  app_version?: string;
};

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
const enc = encodeURIComponent;

/** The entry fields the clarify endpoint reads. */
function clarifyEntry(e: ListEntry) {
  return { said: e.said, heard: e.heard, name: e.name, ingredient: e.ingredient, status: e.status, match: e.match, reason: e.reason, drug_class: e.drug_class, dose: e.dose, frequency: e.frequency };
}

export function createApi(fetcher: Fetcher = (...a) => fetch(...a)) {
  const s = (id: string) => `${API_PREFIX}/sessions/${enc(id)}`;
  return {
    /** BFF: staff sign-in status, current patient session (cookie), feature flags. */
    context: () => request(fetcher, "/bff/context", BoothContext),
    /** BFF: clears booth cookies (P10 reset, idle timeout, RED acknowledged). */
    reset: () => request(fetcher, "/bff/reset", z.object({ ok: z.literal(true) }), { method: "POST" }),
    /** services/api ends the session of the booth cookie sent (RB-66). The pod has no BFF: this is its reset. */
    endBooth: () => request(fetcher, `${API_PREFIX}/booth/reset`, z.object({ ok: z.literal(true) }), { method: "POST" }),

    /** Enabled session languages, in order (staff picks one on P2). */
    languages: () => request(fetcher, `${API_PREFIX}/booth/languages`, LanguageList),
    /** Assistant phrases in `lang`; 404 on an older api (the dictionary is used then). */
    phrases: (lang: Lang) => request(fetcher, `${API_PREFIX}/booth/phrases?lang=${enc(lang)}`, PhraseList),
    /** What the booth shows by setting (on-prem; 404 elsewhere: the booth keeps its defaults). */
    presentation: () => request(fetcher, `${API_PREFIX}/booth/presentation`, Presentation),
    /** An error no answer carried (no connection, an unreadable answer): the api records it and gives its
     *  reference code (`201 {reference}`); null when this report does not get through either. Ids and codes only. */
    reportError: async (b: BoothErrorReport): Promise<string | null> => {
      try {
        const res = await fetcher(apiUrl(`${API_PREFIX}/booth/errors`), {
          method: "POST",
          credentials: credentialsMode(),
          cache: "no-store",
          headers: { Accept: "application/json", "Content-Type": "application/json" },
          body: JSON.stringify({ ...b, code: /^[a-z0-9_]{1,64}$/.test(b.code) ? b.code : "other" }),
        });
        if (!res.ok) return null;
        const ref = ((await res.json()) as { reference?: unknown }).reference;
        return typeof ref === "string" && REFERENCE.test(ref) ? ref : null;
      } catch {
        return null;
      }
    },
    /** TC in, today's appointment(s) out for the verification screen (on-prem, onprem-v1 section 5.3). */
    lookup: (tc: string) => request(fetcher, `${API_PREFIX}/booth/lookup`, LookupResponse, post({ tc })),
    /** "This is not me" on the verification screen: the ticket is deleted, nothing is created (204). */
    lookupReject: async (lookupId: string): Promise<void> => {
      try {
        await fetcher(apiUrl(`${API_PREFIX}/booth/lookup/${enc(lookupId)}/reject`), { method: "POST", credentials: credentialsMode(), cache: "no-store", headers: traceHeaders() });
      } catch {
        // The ticket expires on its own; the screen goes back to the number either way.
      }
    },
    /** On the pod: the patient confirmed the verification screen; the kiosk that looked them up is the
     *  credential (onprem-v1 section 5.4). `410 lookup_expired`, `422 choice_unknown | department_unavailable`,
     *  `409 previsit_busy | previsit_exists | previsit_done` (`previsit_exists` is answered with
     *  `on_existing: "restart"`; `previsit_done`, a completed pre-visit, ends there). `consent_sha256`: the
     *  hashes of the consent texts shown now, so a session given back after a reset asks again if they changed. */
    startFromLookup: (b: { lookup_id: string; choice_id: string; on_existing?: "restart"; language: Lang; mode: Mode; consent_sha256?: Record<string, string> }) =>
      request(fetcher, `${API_PREFIX}/booth/sessions`, StartSessionResponse, post({ ...b, confirmed: true, on_existing: b.on_existing ?? null })),
    /** `booked_department`: the department code staff picked on P2, or null (the patient chooses). */
    startSession: (b: { first_name: string; last_name: string; protocol_no: string; language: Lang; booked_department: string | null }) =>
      request(fetcher, `${API_PREFIX}/booth/sessions`, StartSessionResponse, post(b)),
    state: (id: string) => request(fetcher, `${s(id)}/state`, SessionState),
    consent: (
      id: string,
      b: {
        terms_version: string;
        scopes: ConsentScope[];
        text_sha256: Record<string, string>;
        /** "Ask me about research": a wish, never a consent; the research screen follows signing. */
        research_interest?: boolean;
      },
    ) =>
      request(fetcher, `${s(id)}/consent`, SessionState, post(b)),
    department: (id: string, code: string) =>
      request(fetcher, `${s(id)}/department`, SessionState, post({ code })),
    narrative: (id: string, b: { text: string; source: "typed" | "voice"; stt_run_id: string | null }) =>
      request(fetcher, `${s(id)}/narrative`, SessionState, post(b)),
    /** Multi-turn narrative (#32): "Bu kadar, başka yok" ends the narrative (`done: true`). */
    narrativeDone: (id: string) => request(fetcher, `${s(id)}/narrative`, SessionState, post({ done: true, source: "typed" })),
    confirmations: (
      id: string,
      decisions: { fact_id: string; decision: "confirm" | "reject" | "edit"; value?: unknown }[],
    ) => request(fetcher, `${s(id)}/confirmations`, SessionState, post({ decisions })),
    /** `text`: the patient's own words for this reply (typed or the STT transcript), so it can fill other items. */
    /** `entries` (list items): the medicines/allergies/conditions as the patient confirmed, corrected or typed them. */
    /** `premise`: `text` is a correction of the question's premise; the server reads it again and decides. */
    answer: (id: string, b: { item_id: string; value: unknown; mode: Mode; client_ts: string; skipped: boolean; text?: string | null; entries?: ConfirmedEntry[]; spots?: SpotPoint[]; earlier_text?: string; premise?: boolean }) =>
      request(fetcher, `${s(id)}/answers`, SessionState, post(b)),
    /** Replaces an answer the patient already confirmed (mid-interview "Düzelt"); RED stays latched. */
    correctAnswer: (id: string, item_id: string, b: { value: unknown; mode: Mode; client_ts: string }) =>
      request(fetcher, `${s(id)}/answers/${enc(item_id)}`, SessionState, { method: "PUT", body: JSON.stringify(b) }),
    /** RED core: the patient stops the questions to wait for staff; the booth goes to the RED screen. */
    stopRedCore: (id: string) => request(fetcher, `${s(id)}/red/core/stop`, SessionState, post({})),
    /** RB-57: latencies measured for lines (ids and milliseconds only), kept in the session's anonymised trace. */
    timings: (id: string, samples: LineTiming[]) => request(fetcher, `${s(id)}/timings`, z.object({ accepted: z.number() }), post({ samples })),
    /** RB-57: a problem with the line just spoken: the line's ids and an optional short note (de-identified by the api). */
    /** Issue 396 (#353): one hearing prompt the booth showed, counted for the panel's İzleme; no audio, no words. */
    hearing: (id: string, kind: "far" | "close" | "noisy" | "unclear") => request(fetcher, `${s(id)}/hearing`, z.object({ counted: z.literal(true) }), post({ kind })),
    lineReport: (id: string, b: LineReport) => request(fetcher, `${s(id)}/line-reports`, z.object({ reported: z.literal(true) }), post(b)),
    /** Candidate readings of a free-text answer; the booth confirms one with the patient before `answer`. */
    // `checkShown`: the question was shown as the check of a told "no" (review of pack revision 22, SC8).
    interpret: (id: string, item_id: string, text: string, sttWords?: readonly SttWord[], checkShown = false) =>
      request(
        fetcher,
        `${s(id)}/answers/${enc(item_id)}/interpret`,
        Interpretation,
        post({ text, ...(sttWords?.length ? { stt_words: sttWords.slice(-400) } : {}), ...(checkShown ? { check_shown: true } : {}) }),
      ),
    /** The next step of clarifying one medicine of a list answer (names to pick, a question, or the end). */
    clarify: (id: string, item_id: string, b: { entry: ListEntry; mode: "dig" | "verify"; history: readonly ClarifyTap[] }) =>
      request(fetcher, `${s(id)}/answers/${enc(item_id)}/clarify`, ClarifyStep, post({ ...b, entry: clarifyEntry(b.entry) })),
    /** The booth's "where" question answered (ONVIZIT_SITE_ASK): the tapped option keys. */
    site: (id: string, ask: string, keys: string[]) => request(fetcher, `${s(id)}/site`, SessionState, post({ ask, keys })),
    /** RB-58/59/60: the place question answered: tapped codes, the patient's words, "not sure", or a yes/no. */
    localise: (id: string, body: LocaliseAnswer) => request(fetcher, `${s(id)}/localise`, SessionState, post(body)),
    finishEarly: (id: string, reason: "tired" | "other") =>
      request(fetcher, `${s(id)}/finish-early`, SessionState, post({ reason })),
    mode: (id: string, mode: Mode) => request(fetcher, `${s(id)}/mode`, SessionState, post({ mode })),
    /** RB-47: who answers in a paediatric visit (the choice at the start, a switch from the menu, the parent check). */
    answerer: (id: string, answerer: "parent" | "child", reason: "start" | "menu" | "parent_check") =>
      request(fetcher, `${s(id)}/answerer`, SessionState, post({ answerer, reason })),
    /** RB-47: a parent confirms the child's red-flag, medicine and allergy answers as they stand. */
    parentCheck: (id: string) => request(fetcher, `${s(id)}/parent-check`, SessionState, post({})),
    summary: (id: string) => request(fetcher, `${s(id)}/summary`, PatientSummary),
    editSummary: (id: string, item_id: string, value: unknown) =>
      request(fetcher, `${s(id)}/summary/edits`, PatientSummary, post({ item_id, value })),
    approveSummary: (id: string, section_ids: string[] | "all", document_hash: string) =>
      request(fetcher, `${s(id)}/summary/approve`, SessionState, post({ section_ids, document_hash })),
    readback: (id: string, audio: Blob, document_hash: string, duration_ms: number) => {
      const fd = new FormData();
      fd.append("audio", audio, "readback.webm");
      fd.append("document_hash", document_hash);
      fd.append("duration_ms", String(Math.round(duration_ms)));
      return request(fetcher, `${s(id)}/readback`, ReadbackResponse, { method: "POST", body: fd });
    },
    signature: (
      id: string,
      b: { document_hash: string; attestations: Attestation[]; signature_png_b64: string; signed_at_client: string },
    ) => request(fetcher, `${s(id)}/signature`, SignatureResponse, post(b)),
    /** One spoken utterance of the interview (voice_recording consent); raw audio body, best effort. */
    intakeRecording: (id: string, audio: Blob) =>
      request(fetcher, `${s(id)}/recordings/intake`, IntakeRecordingResponse, {
        method: "POST",
        body: audio,
        // The API takes audio/webm or audio/ogg; drop codec parameters.
        headers: { "Content-Type": audio.type.startsWith("audio/ogg") ? "audio/ogg" : "audio/webm" },
      }),
    research: (
      id: string,
      b: { consent: boolean; terms_version?: string; text_sha256?: string; passage_consent?: boolean; passage_text_sha256?: string },
    ) => request(fetcher, `${s(id)}/research`, ResearchResponse, post(b)),
    /** The read-aloud passage after the research answer; the withdrawal code just shown proves the record. */
    researchPassage: (
      id: string,
      audio: Blob,
      b: { withdrawal_code: string; passage_id: string; passage_version: string; duration_ms: number },
    ) => {
      const fd = new FormData();
      fd.append("audio", audio, "passage.webm");
      fd.append("withdrawal_code", b.withdrawal_code);
      fd.append("passage_id", b.passage_id);
      fd.append("passage_version", b.passage_version);
      fd.append("duration_ms", String(Math.round(b.duration_ms)));
      return request(fetcher, `${s(id)}/research/passage`, ResearchPassageResponse, { method: "POST", body: fd });
    },
    done: (id: string) => request(fetcher, `${s(id)}/done`, DoneInfo),
    /** The pod's story read-back (`409 story_not_ready` while it is being written). */
    story: (id: string) => request(fetcher, `${s(id)}/story`, StoryView),
    /** The patient's decision on the story they heard; `409 story_changed` when it changed since. */
    storyDecision: (id: string, decision: "approved" | "not_approved", story_sha256: string) =>
      request(fetcher, `${s(id)}/story/decision`, SessionState, post({ decision, story_sha256 })),
    /** The word times of sentence `n` for the reading guide at the table (RB-64); nothing is stored. */
    storyAlign: (id: string, b: { story_sha256: string; n: number; duration_ms: number }) =>
      request(fetcher, `${s(id)}/research/story-align`, StoryAlign, post(b)),
    /** One story sentence the patient read aloud for research on the pod (16 kHz mono WAV), sent after
     *  they joined with the withdrawal code (RB-37). */
    researchStoryChunk: (id: string, wav: Blob, b: { withdrawal_code: string; story_sha256: string; n: number }) => {
      const fd = new FormData();
      fd.append("audio", wav, `${String(b.n).padStart(3, "0")}.wav`);
      fd.append("withdrawal_code", b.withdrawal_code);
      fd.append("story_sha256", b.story_sha256);
      fd.append("n", String(b.n));
      return request(fetcher, `${s(id)}/research/story-chunks`, ResearchPassageResponse, { method: "POST", body: fd });
    },
    /** How the lines read aloud were listened to (research reading data, lib/readingLog.ts), sent only
     *  after the patient joined the research, with the withdrawal code (403 without the consent). */
    researchReadalong: (id: string, b: { withdrawal_code: string; readings: Reading[] }) =>
      request(fetcher, `${s(id)}/research/readalong`, ResearchReadalongResponse, post(b)),
    /** Spoken clip for `text` in `language` (`text_tr` is the api's historical field name). `speaker: "vela"`:
     *  the line has no playable pre-rendered clip, so it is said live by Vela with the on-prem voice. `live`:
     *  the stored clip of this text could not be played here, so it is spoken live (#425). */
    tts: (text: string, language: Lang, signal?: AbortSignal, speaker?: "vela", live = false) =>
      request(fetcher, `${API_PREFIX}/tts`, TtsResponse, { ...post({ text_tr: text, language, ...(speaker ? { speaker } : {}), ...(live ? { live: true } : {}) }), ...(signal ? { signal } : {}) }),
    /** "Dinle": the read-back spoken in the session language. The api builds the text itself and refuses
     *  without the AI / abroad consent (403 `consent_required`), so the booth sends no text here. */
    summaryTts: (id: string, signal?: AbortSignal) =>
      request(fetcher, `${s(id)}/summary/tts`, TtsResponse, { ...post({}), ...(signal ? { signal } : {}) }),
    sttUrl: (id: string, origin: string) => wsUrl(`${s(id)}/stt`, origin),
  };
}

export type Api = ReturnType<typeof createApi>;
export const api: Api = createApi();
